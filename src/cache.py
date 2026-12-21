"""Maintain bounded signal identity and momentum state across runs.

The cache deliberately stores only small, structured metadata.  It supports
both a disposable local file and the machine-owned Google Sheets worksheet
used by production, while protecting existing state from failed reads.
"""

import json
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.constants import (
    CACHE_DIR_NAME,
    ISO_DATE_FORMAT,
    SIGNAL_CACHE_BACKEND_FILE,
    SIGNAL_CACHE_BACKEND_SHEETS,
    SIGNAL_STATE_FILENAME,
    TEXT_ENCODING,
)
from config.settings import settings
from src.models import RawSignal

CACHE_LOGGER_NAME = "OpportunityRadar.Cache"
RISING_MOMENTUM_MIN_SEEN_COUNT = 2
MOMENTUM_NEW = "new"
MOMENTUM_RISING = "rising"
# The cache stores structured identity/momentum metadata only — never
# raw titles, bodies, URLs, or other noisy scraped content — so it
# stays small. Anything outside this field set is dropped on load/save.
STRUCTURED_ENTRY_FIELDS = (
    "first_seen",
    "last_seen",
    "seen_count",
    "track",
    "source",
)
MAX_STRUCTURED_TEXT_CHARS = 80
# Google Sheets backend layout: one machine-owned worksheet, one row per
# signal, header row first. The last-column letter must match the number
# of columns in SIGNAL_STATE_COLUMNS.
SIGNAL_STATE_COLUMNS = ("signal_id",) + STRUCTURED_ENTRY_FIELDS
SIGNAL_STATE_FIRST_COLUMN_LETTER = "A"
SIGNAL_STATE_LAST_COLUMN_LETTER = "F"
SIGNAL_STATE_HEADER_ROW_COUNT = 1
SIGNAL_STATE_PROTECTION_DESCRIPTION = (
    "Machine-owned Opportunity-Radar signal state. "
    "Do not edit, sort, or insert rows manually."
)
SIGNAL_STATE_METADATA_FIELDS = (
    "sheets(properties(sheetId,title),"
    "protectedRanges(description,warningOnly,range))"
)
logger = logging.getLogger(CACHE_LOGGER_NAME)


class SignalStateLoadError(Exception):
    """Stored signal state could not be read safely.

    Raised instead of returning an empty state so a failed read can
    never be followed by a save that overwrites good stored state.
    """


def _parse_seen_date(value: Any) -> Optional[date]:
    """Parse a stored first/last-seen value (date or legacy datetime)."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _structured_entry(raw: Any) -> Optional[Dict[str, Any]]:
    """Return only the structured fields of one entry, or None if noisy.

    Entries without parseable seen-dates are dropped rather than kept
    forever, and free-text fields are truncated to a short label.
    """
    if not isinstance(raw, dict):
        return None
    first_seen = _parse_seen_date(raw.get("first_seen"))
    last_seen = _parse_seen_date(raw.get("last_seen"))
    if first_seen is None or last_seen is None:
        return None
    try:
        seen_count = max(1, int(raw.get("seen_count", 1)))
    except (TypeError, ValueError):
        seen_count = 1
    entry: Dict[str, Any] = {
        "first_seen": first_seen.strftime(ISO_DATE_FORMAT),
        "last_seen": last_seen.strftime(ISO_DATE_FORMAT),
        "seen_count": seen_count,
    }
    for field_name in ("track", "source"):
        value = raw.get(field_name)
        if isinstance(value, str) and value:
            entry[field_name] = value[:MAX_STRUCTURED_TEXT_CHARS]
    return {name: entry[name] for name in STRUCTURED_ENTRY_FIELDS if name in entry}


def _structured_state(raw_state: Any) -> Dict[str, Dict[str, Any]]:
    """Keep only structured entries from a raw signal-id mapping."""
    if not isinstance(raw_state, dict):
        return {}
    state: Dict[str, Dict[str, Any]] = {}
    for signal_id, raw_entry in raw_state.items():
        if not isinstance(signal_id, str) or not signal_id:
            continue
        entry = _structured_entry(raw_entry)
        if entry is not None:
            state[signal_id] = entry
    return state


def _default_cache_path() -> Path:
    return settings.data_dir / CACHE_DIR_NAME / SIGNAL_STATE_FILENAME


class FileSignalStateStore:
    """Signal state in a local JSON file (the default backend)."""

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> Dict[str, Dict[str, Any]]:
        if not self.cache_path.exists():
            return {}
        try:
            with open(self.cache_path, "r", encoding=TEXT_ENCODING) as f:
                data = json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load signal cache at {self.cache_path}: {e}")
            return {}
        return _structured_state(data)

    def save(self, state: Dict[str, Dict[str, Any]]) -> None:
        with open(self.cache_path, "w", encoding=TEXT_ENCODING) as f:
            # Compact separators: this is machine state, not a document.
            json.dump(state, f, separators=(",", ":"), sort_keys=True)


class SheetsSignalStateStore:
    """Signal state in a machine-owned Google Sheets worksheet.

    The whole state is read in one request and rewritten in one batch
    update per live run (plus clearing any stale tail rows), which at
    the bounded entry cap is negligible against Sheets quotas. Loading
    never creates or modifies the worksheet, so dry-runs can read state
    without writing anything. A read failure raises
    SignalStateLoadError so the caller disables persistence for that
    run instead of overwriting stored state with an empty one.
    """

    def __init__(
        self,
        sheets_client: Any,
        worksheet_name: str,
        seed_cache_path: Optional[Path] = None,
    ):
        self.sheets_client = sheets_client
        self.worksheet_name = worksheet_name
        self.seed_cache_path = seed_cache_path
        self._existing_data_row_count = 0

    def _seed_state(self) -> Dict[str, Dict[str, Any]]:
        """One-time migration seed from a previous file-backend cache.

        Used only when the worksheet has no data rows yet, so switching
        SIGNAL_CACHE_BACKEND from file to sheets keeps momentum history
        if the old cache file is present for the first live run.
        """
        if self.seed_cache_path is None or not self.seed_cache_path.exists():
            return {}
        seed_state = FileSignalStateStore(self.seed_cache_path).load()
        if seed_state:
            logger.info(
                f"Seeding signal state for worksheet '{self.worksheet_name}' "
                f"from {len(seed_state)} file-cache entries (one-time migration)."
            )
        return seed_state

    def load(self) -> Dict[str, Dict[str, Any]]:
        try:
            worksheet = self.sheets_client.open_worksheet_if_exists(
                self.worksheet_name
            )
        except Exception as e:
            raise SignalStateLoadError(
                f"Could not open signal-state worksheet "
                f"'{self.worksheet_name}': {e}"
            ) from e
        if worksheet is None:
            self._existing_data_row_count = 0
            return self._seed_state()

        try:
            values = worksheet.get_all_values()
        except Exception as e:
            raise SignalStateLoadError(
                f"Could not read signal-state worksheet "
                f"'{self.worksheet_name}': {e}"
            ) from e

        rows = [list(row) for row in values]
        while rows and not any(str(cell).strip() for cell in rows[-1]):
            rows.pop()
        if not rows:
            self._existing_data_row_count = 0
            return self._seed_state()

        column_count = len(SIGNAL_STATE_COLUMNS)
        header = [str(cell).strip() for cell in rows[0][:column_count]]
        header_has_extra_data = any(
            str(cell).strip() for cell in rows[0][column_count:]
        )
        if header != list(SIGNAL_STATE_COLUMNS) or header_has_extra_data:
            raise SignalStateLoadError(
                f"Worksheet '{self.worksheet_name}' does not have the "
                f"expected signal-state header {list(SIGNAL_STATE_COLUMNS)}; "
                "refusing to read or overwrite it."
            )

        data_rows = rows[SIGNAL_STATE_HEADER_ROW_COUNT:]
        self._existing_data_row_count = len(data_rows)
        if not data_rows:
            return self._seed_state()

        state: Dict[str, Dict[str, Any]] = {}
        for row in data_rows:
            if not any(str(cell).strip() for cell in row):
                continue
            if any(str(cell).strip() for cell in row[column_count:]):
                raise SignalStateLoadError(
                    f"Worksheet '{self.worksheet_name}' has data beyond "
                    f"column {SIGNAL_STATE_LAST_COLUMN_LETTER}; refusing "
                    "to read or overwrite it."
                )
            padded_row = (row + [""] * column_count)[:column_count]
            signal_id = str(padded_row[0]).strip()
            if not signal_id or signal_id in state:
                continue
            raw_entry = dict(
                zip(STRUCTURED_ENTRY_FIELDS, padded_row[1:column_count])
            )
            entry = _structured_entry(raw_entry)
            if entry is not None:
                state[signal_id] = entry
        logger.info(
            f"Loaded {len(state)} signal-state entries from worksheet "
            f"'{self.worksheet_name}'."
        )
        return state

    def save(self, state: Dict[str, Dict[str, Any]]) -> None:
        rows: List[List[Any]] = [list(SIGNAL_STATE_COLUMNS)]
        for signal_id in sorted(state):
            entry = state[signal_id]
            rows.append(
                [signal_id]
                + [entry.get(field_name, "") for field_name in STRUCTURED_ENTRY_FIELDS]
            )
        needed_row_count = len(rows)
        needed_column_count = len(SIGNAL_STATE_COLUMNS)

        worksheet, _created = self.sheets_client.get_or_create_worksheet(
            self.worksheet_name,
            rows=needed_row_count,
            cols=needed_column_count,
        )
        if (
            worksheet.row_count < needed_row_count
            or worksheet.col_count < needed_column_count
        ):
            worksheet.resize(
                rows=max(worksheet.row_count, needed_row_count),
                cols=max(worksheet.col_count, needed_column_count),
            )

        # raw=True: values are machine state, never formulas or
        # locale-parsed dates/numbers.
        worksheet.update(
            values=rows,
            range_name=(
                f"{SIGNAL_STATE_FIRST_COLUMN_LETTER}1:"
                f"{SIGNAL_STATE_LAST_COLUMN_LETTER}{needed_row_count}"
            ),
            raw=True,
        )

        previous_last_row = (
            SIGNAL_STATE_HEADER_ROW_COUNT + self._existing_data_row_count
        )
        if previous_last_row > needed_row_count:
            worksheet.batch_clear(
                [
                    f"{SIGNAL_STATE_FIRST_COLUMN_LETTER}{needed_row_count + 1}:"
                    f"{SIGNAL_STATE_LAST_COLUMN_LETTER}{previous_last_row}"
                ]
            )
        self._existing_data_row_count = len(state)
        self._ensure_warning_protection(worksheet)
        logger.info(
            f"Saved {len(state)} signal-state entries to worksheet "
            f"'{self.worksheet_name}'."
        )

    def _ensure_warning_protection(self, worksheet: Any) -> None:
        """Best-effort warning-only protection over the state columns.

        Warning-only never blocks the service account's own writes; it
        warns a human who tries to edit the machine-owned tab manually.
        Failure here must not fail the run or duplicate protections.
        """
        spreadsheet = getattr(self.sheets_client, "spreadsheet", None)
        if spreadsheet is None:
            return
        try:
            metadata = spreadsheet.fetch_sheet_metadata(
                {"fields": SIGNAL_STATE_METADATA_FIELDS}
            )
        except Exception as e:
            logger.warning(
                f"Could not check signal-state protection on "
                f"'{self.worksheet_name}': {e}"
            )
            return

        column_count = len(SIGNAL_STATE_COLUMNS)
        for sheet_meta in metadata.get("sheets", []):
            if sheet_meta.get("properties", {}).get("sheetId") != worksheet.id:
                continue
            for protected_range in sheet_meta.get("protectedRanges", []):
                protected = protected_range.get("range", {})
                if (
                    protected_range.get("warningOnly")
                    and protected.get("startColumnIndex", 0) <= 0
                    and protected.get("endColumnIndex", 0) >= column_count
                ):
                    return
            break
        else:
            return

        try:
            spreadsheet.batch_update(
                {
                    "requests": [
                        {
                            "addProtectedRange": {
                                "protectedRange": {
                                    "range": {
                                        "sheetId": worksheet.id,
                                        "startColumnIndex": 0,
                                        "endColumnIndex": column_count,
                                    },
                                    "description": (
                                        SIGNAL_STATE_PROTECTION_DESCRIPTION
                                    ),
                                    "warningOnly": True,
                                }
                            }
                        }
                    ]
                }
            )
            logger.info(
                f"Added warning-only protection to signal-state "
                f"worksheet '{self.worksheet_name}'."
            )
        except Exception as e:
            logger.warning(
                f"Could not protect signal-state worksheet "
                f"'{self.worksheet_name}': {e}"
            )


class SignalStateCache:
    """
    Structured, bounded signal-state cache.

    Deduplicates signals within a run and tracks `first_seen`,
    `last_seen`, `seen_count`, and momentum across runs. Only the
    structured fields in STRUCTURED_ENTRY_FIELDS are stored — no raw
    signal content — entries not seen within the retention window are
    pruned, and a hard entry cap bounds the state size.

    Storage is pluggable: the default file backend keeps state in
    `data/cache/signal_state.json` (gitignored; in production this
    state lives only in the owner's sheet/local files, never in the public
    repository), while the sheets backend keeps it in a machine-owned
    worksheet of the configured Google Sheet. See
    build_signal_state_cache().
    """

    def __init__(
        self,
        cache_path: Optional[Path] = None,
        retention_days: Optional[int] = None,
        max_entries: Optional[int] = None,
        store: Optional[Any] = None,
    ):
        self.cache_path = cache_path or _default_cache_path()
        self.retention_days = (
            settings.signal_cache_retention_days
            if retention_days is None
            else retention_days
        )
        self.max_entries = (
            settings.signal_cache_max_entries
            if max_entries is None
            else max_entries
        )
        self.store = store or FileSignalStateStore(self.cache_path)
        self.persistence_enabled = True
        try:
            self.state: Dict[str, Dict[str, Any]] = self.store.load()
        except SignalStateLoadError as e:
            # Never overwrite stored state we could not read: run with
            # empty momentum for this run and skip saving entirely.
            logger.error(
                f"{e} Continuing with empty signal state and "
                "persistence disabled for this run."
            )
            self.state = {}
            self.persistence_enabled = False

    def _prune(self, today: date) -> None:
        """Drop stale entries, then enforce the hard entry cap."""
        if self.retention_days > 0:
            cutoff = today - timedelta(days=self.retention_days)
            self.state = {
                signal_id: entry
                for signal_id, entry in self.state.items()
                if (_parse_seen_date(entry.get("last_seen")) or cutoff) >= cutoff
            }
        if self.max_entries > 0 and len(self.state) > self.max_entries:
            newest_first = sorted(
                self.state.items(),
                key=lambda item: item[1].get("last_seen", ""),
                reverse=True,
            )
            self.state = dict(newest_first[: self.max_entries])

    def save(self) -> None:
        self._prune(datetime.now(timezone.utc).date())
        if not self.persistence_enabled:
            logger.warning(
                "Skipping signal-state save: stored state could not be "
                "read at load time."
            )
            return
        try:
            self.store.save(self.state)
        except Exception as e:
            logger.warning(f"Failed to save signal state: {e}")

    def update_and_deduplicate(
        self, signals: List[RawSignal], persist: bool = True
    ) -> List[RawSignal]:
        today = datetime.now(timezone.utc).date()
        today_iso = today.strftime(ISO_DATE_FORMAT)
        seen_in_run = set()
        deduped: List[RawSignal] = []

        for sig in signals:
            if sig.id in seen_in_run:
                continue
            seen_in_run.add(sig.id)

            entry = self.state.get(sig.id)
            if entry is None:
                entry = {
                    "first_seen": today_iso,
                    "last_seen": today_iso,
                    "seen_count": 1,
                    "track": sig.track[:MAX_STRUCTURED_TEXT_CHARS],
                    "source": sig.source[:MAX_STRUCTURED_TEXT_CHARS],
                }
                momentum = MOMENTUM_NEW
            else:
                entry["last_seen"] = today_iso
                entry["seen_count"] = int(entry.get("seen_count", 0)) + 1
                momentum = (
                    MOMENTUM_RISING
                    if entry["seen_count"] >= RISING_MOMENTUM_MIN_SEEN_COUNT
                    else MOMENTUM_NEW
                )

            self.state[sig.id] = entry

            sig.engagement_velocity["first_seen"] = entry["first_seen"]
            sig.engagement_velocity["last_seen"] = entry["last_seen"]
            sig.engagement_velocity["seen_count"] = entry["seen_count"]
            sig.engagement_velocity["momentum"] = momentum
            deduped.append(sig)

        if persist:
            self.save()

        return deduped


def build_signal_state_cache(
    sheets_client: Optional[Any] = None,
    cache_path: Optional[Path] = None,
) -> SignalStateCache:
    """Build the cache for the configured SIGNAL_CACHE_BACKEND.

    ``file`` (default) keeps state in the local gitignored cache file,
    which suits local runs and forks. ``sheets`` keeps it in the
    machine-owned signal-state worksheet of the configured Google
    Sheet, which suits a scheduled local run: no local file
    has to persist between runs. Explicit misconfiguration fails fast
    instead of silently falling back to disposable state.
    """
    backend = (settings.signal_cache_backend or "").strip().lower()
    if backend == SIGNAL_CACHE_BACKEND_FILE:
        return SignalStateCache(cache_path=cache_path)
    if backend != SIGNAL_CACHE_BACKEND_SHEETS:
        raise ValueError(
            f"Unsupported SIGNAL_CACHE_BACKEND={backend!r}; expected "
            f"{SIGNAL_CACHE_BACKEND_FILE!r} or "
            f"{SIGNAL_CACHE_BACKEND_SHEETS!r}."
        )
    if sheets_client is None:
        raise ValueError(
            "SIGNAL_CACHE_BACKEND=sheets requires GOOGLE_SHEET_ID and "
            "Google service-account credentials "
            "(GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_FILE)."
        )
    worksheet_name = settings.google_sheet_signal_state_worksheet
    opportunity_worksheet_names = {
        settings.google_sheet_worksheet,
        settings.google_sheet_facebook_worksheet,
        settings.google_sheet_tech_worksheet,
    }
    # Worksheet titles are unique case-insensitively in Google Sheets.
    if worksheet_name.strip().lower() in {
        name.strip().lower() for name in opportunity_worksheet_names
    }:
        raise ValueError(
            "GOOGLE_SHEET_SIGNAL_STATE_WORKSHEET must differ from the "
            "opportunity worksheets "
            f"({sorted(opportunity_worksheet_names)}); signal state "
            "needs its own machine-owned tab."
        )
    seed_cache_path = cache_path or _default_cache_path()
    store = SheetsSignalStateStore(
        sheets_client=sheets_client,
        worksheet_name=worksheet_name,
        seed_cache_path=seed_cache_path,
    )
    return SignalStateCache(cache_path=seed_cache_path, store=store)
