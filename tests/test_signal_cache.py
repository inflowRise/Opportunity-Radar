import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from config.constants import ISO_DATE_FORMAT
from config.settings import settings
from src.cache import (
    SIGNAL_STATE_COLUMNS,
    STRUCTURED_ENTRY_FIELDS,
    SheetsSignalStateStore,
    SignalStateCache,
    build_signal_state_cache,
)
from src.models import RawSignal
from src.scrapers.product_hunt import ProductHuntScraper


def utc_today():
    # The cache stamps entries with the UTC date (src/cache.py), so
    # tests anchor "today" in UTC too. Local date.today() runs a day
    # ahead between midnight and 06:00 in UTC+6, which made the
    # prune/cap test fail in that window.
    return datetime.now(timezone.utc).date()


def make_signal(signal_id="hn_1", title="A title that must not be cached"):
    return RawSignal(
        id=signal_id,
        title=title,
        body="Noisy scraped body text that must not be cached.",
        source="Hacker News",
        url="https://example.com/noisy-url",
        track="AI/Tech",
    )


class SignalCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache_path = Path(self.tmp.name) / "signal_state.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_stores_structured_metadata_only(self):
        cache = SignalStateCache(cache_path=self.cache_path)
        cache.update_and_deduplicate([make_signal()])

        stored = json.loads(self.cache_path.read_text(encoding="utf-8"))
        self.assertEqual(list(stored), ["hn_1"])
        entry = stored["hn_1"]
        self.assertLessEqual(set(entry), set(STRUCTURED_ENTRY_FIELDS))
        self.assertNotIn("title", entry)
        self.assertNotIn("body", entry)
        self.assertNotIn("url", entry)

    def test_drops_noisy_and_malformed_entries_on_load(self):
        today = utc_today().strftime(ISO_DATE_FORMAT)
        self.cache_path.write_text(
            json.dumps(
                {
                    "good": {
                        "first_seen": today,
                        "last_seen": today,
                        "seen_count": 3,
                        "track": "AI/Tech",
                        "source": "Hacker News",
                        "body": "noisy",
                        "metadata": {"raw": "scrape"},
                    },
                    "bad_dates": {"first_seen": "not-a-date", "last_seen": today},
                    "not_a_dict": "noise",
                }
            ),
            encoding="utf-8",
        )

        cache = SignalStateCache(cache_path=self.cache_path)

        self.assertEqual(list(cache.state), ["good"])
        self.assertLessEqual(
            set(cache.state["good"]), set(STRUCTURED_ENTRY_FIELDS)
        )

    def test_prunes_stale_entries_and_enforces_cap(self):
        today = utc_today()
        stale = (today - timedelta(days=120)).strftime(ISO_DATE_FORMAT)
        recent = (today - timedelta(days=1)).strftime(ISO_DATE_FORMAT)
        self.cache_path.write_text(
            json.dumps(
                {
                    "stale": {
                        "first_seen": stale,
                        "last_seen": stale,
                        "seen_count": 1,
                    },
                    "recent_a": {
                        "first_seen": recent,
                        "last_seen": recent,
                        "seen_count": 1,
                    },
                    "recent_b": {
                        "first_seen": recent,
                        "last_seen": recent,
                        "seen_count": 1,
                    },
                }
            ),
            encoding="utf-8",
        )

        cache = SignalStateCache(
            cache_path=self.cache_path, retention_days=90, max_entries=2
        )
        cache.update_and_deduplicate([make_signal("hn_new")])

        self.assertNotIn("stale", cache.state)
        self.assertLessEqual(len(cache.state), 2)
        self.assertIn("hn_new", cache.state)

    def test_seen_count_and_momentum_survive_reload(self):
        SignalStateCache(cache_path=self.cache_path).update_and_deduplicate(
            [make_signal()]
        )
        signal = make_signal()
        SignalStateCache(cache_path=self.cache_path).update_and_deduplicate(
            [signal]
        )

        self.assertEqual(signal.engagement_velocity["seen_count"], 2)
        self.assertEqual(signal.engagement_velocity["momentum"], "rising")

    def test_product_hunt_id_is_stable(self):
        first = ProductHuntScraper.signal_id("Some Launch", "https://example.com")
        second = ProductHuntScraper.signal_id("Some Launch", "https://example.com")
        other = ProductHuntScraper.signal_id("Other Launch", "https://example.com")

        self.assertEqual(first, second)
        self.assertNotEqual(first, other)


class FakeWorksheet:
    """In-memory stand-in for a gspread worksheet."""

    def __init__(self, title, rows=1000, cols=15, values=None):
        self.title = title
        self.id = 4242
        self.row_count = rows
        self.col_count = cols
        self.values = [list(row) for row in (values or [])]
        self.update_calls = []
        self.batch_clear_calls = []
        self.resize_calls = []

    def get_all_values(self):
        return [list(row) for row in self.values]

    def update(self, values, range_name, raw):
        self.update_calls.append((values, range_name, raw))
        self.values = [list(row) for row in values]

    def batch_clear(self, ranges):
        self.batch_clear_calls.append(list(ranges))

    def resize(self, rows, cols):
        self.resize_calls.append((rows, cols))
        self.row_count = rows
        self.col_count = cols


class FakeSpreadsheet:
    def __init__(self, worksheet):
        self.worksheet = worksheet
        self.batch_update_calls = []
        self.protected_ranges = []

    def fetch_sheet_metadata(self, params):
        return {
            "sheets": [
                {
                    "properties": {
                        "sheetId": self.worksheet.id,
                        "title": self.worksheet.title,
                    },
                    "protectedRanges": list(self.protected_ranges),
                }
            ]
        }

    def batch_update(self, body):
        self.batch_update_calls.append(body)
        for request in body.get("requests", []):
            protected = request.get("addProtectedRange", {}).get(
                "protectedRange"
            )
            if protected:
                self.protected_ranges.append(protected)


class FakeSheetsClient:
    """In-memory stand-in for GoogleSheetsClient worksheet access."""

    def __init__(self, worksheet=None):
        self.worksheet = worksheet
        self.spreadsheet = (
            FakeSpreadsheet(worksheet) if worksheet is not None else None
        )
        self.created_titles = []

    def open_worksheet_if_exists(self, title):
        if self.worksheet is not None and self.worksheet.title == title:
            return self.worksheet
        return None

    def get_or_create_worksheet(self, title, rows, cols):
        existing = self.open_worksheet_if_exists(title)
        if existing is not None:
            return existing, False
        self.worksheet = FakeWorksheet(title, rows=rows, cols=cols)
        self.spreadsheet = FakeSpreadsheet(self.worksheet)
        self.created_titles.append(title)
        return self.worksheet, True


def make_sheets_cache(client, seed_cache_path=None, **kwargs):
    store = SheetsSignalStateStore(
        sheets_client=client,
        worksheet_name="SignalState",
        seed_cache_path=seed_cache_path,
    )
    return SignalStateCache(store=store, **kwargs)


class SheetsSignalCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache_path = Path(self.tmp.name) / "signal_state.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip_creates_tab_and_reloads_momentum(self):
        client = FakeSheetsClient()
        make_sheets_cache(client).update_and_deduplicate(
            [make_signal("hn_2"), make_signal("hn_1")]
        )

        self.assertEqual(client.created_titles, ["SignalState"])
        worksheet = client.worksheet
        self.assertEqual(worksheet.values[0], list(SIGNAL_STATE_COLUMNS))
        # Rows are sorted by signal_id for a stable sheet layout.
        self.assertEqual(
            [row[0] for row in worksheet.values[1:]], ["hn_1", "hn_2"]
        )
        values, range_name, raw = worksheet.update_calls[0]
        self.assertEqual(range_name, "A1:F3")
        self.assertTrue(raw)

        signal = make_signal("hn_1")
        make_sheets_cache(client).update_and_deduplicate([signal])
        self.assertEqual(signal.engagement_velocity["seen_count"], 2)
        self.assertEqual(signal.engagement_velocity["momentum"], "rising")

    def test_load_never_creates_tab_and_dry_run_never_writes(self):
        client = FakeSheetsClient()
        cache = make_sheets_cache(client)
        cache.update_and_deduplicate([make_signal()], persist=False)

        self.assertEqual(client.created_titles, [])
        self.assertIsNone(client.worksheet)

    def test_unexpected_header_disables_persistence(self):
        worksheet = FakeWorksheet(
            "SignalState",
            values=[["Some", "Manual", "Data"], ["keep", "me", "safe"]],
        )
        client = FakeSheetsClient(worksheet)
        cache = make_sheets_cache(client)
        cache.update_and_deduplicate([make_signal()])

        self.assertFalse(cache.persistence_enabled)
        self.assertEqual(worksheet.update_calls, [])
        self.assertEqual(worksheet.values[1], ["keep", "me", "safe"])

    def test_shrinking_state_clears_stale_tail_rows(self):
        today = utc_today().strftime(ISO_DATE_FORMAT)
        header = list(SIGNAL_STATE_COLUMNS)
        worksheet = FakeWorksheet(
            "SignalState",
            values=[
                header,
                ["a", today, today, "1", "AI/Tech", "Hacker News"],
                ["b", today, today, "1", "AI/Tech", "Hacker News"],
                ["c", today, today, "1", "AI/Tech", "Hacker News"],
            ],
        )
        client = FakeSheetsClient(worksheet)
        cache = make_sheets_cache(client, max_entries=1)
        cache.update_and_deduplicate([make_signal("hn_new")])

        self.assertEqual(len(cache.state), 1)
        self.assertEqual(worksheet.batch_clear_calls, [["A3:F4"]])

    def test_save_resizes_grid_when_state_outgrows_it(self):
        worksheet = FakeWorksheet("SignalState", rows=2, cols=6)
        client = FakeSheetsClient(worksheet)
        cache = make_sheets_cache(client)
        cache.update_and_deduplicate(
            [make_signal("hn_1"), make_signal("hn_2")]
        )

        self.assertEqual(worksheet.resize_calls, [(3, 6)])
        self.assertEqual(worksheet.row_count, 3)

    def test_seeds_from_file_cache_when_tab_has_no_data(self):
        today = utc_today().strftime(ISO_DATE_FORMAT)
        self.cache_path.write_text(
            json.dumps(
                {
                    "hn_1": {
                        "first_seen": today,
                        "last_seen": today,
                        "seen_count": 4,
                        "track": "AI/Tech",
                        "source": "Hacker News",
                    }
                }
            ),
            encoding="utf-8",
        )
        client = FakeSheetsClient()
        signal = make_signal("hn_1")
        make_sheets_cache(
            client, seed_cache_path=self.cache_path
        ).update_and_deduplicate([signal])

        self.assertEqual(signal.engagement_velocity["seen_count"], 5)
        self.assertEqual(client.worksheet.values[1][0], "hn_1")

    def test_warning_protection_added_once(self):
        client = FakeSheetsClient()
        make_sheets_cache(client).update_and_deduplicate([make_signal()])
        make_sheets_cache(client).update_and_deduplicate([make_signal()])

        self.assertEqual(len(client.spreadsheet.batch_update_calls), 1)
        request = client.spreadsheet.batch_update_calls[0]["requests"][0]
        protected = request["addProtectedRange"]["protectedRange"]
        self.assertTrue(protected["warningOnly"])
        self.assertEqual(protected["range"]["endColumnIndex"], 6)

    def test_factory_rejects_unknown_backend(self):
        with patch.object(settings, "signal_cache_backend", "redis"):
            with self.assertRaises(ValueError):
                build_signal_state_cache()

    def test_factory_sheets_backend_requires_client(self):
        with patch.object(settings, "signal_cache_backend", "sheets"):
            with self.assertRaises(ValueError):
                build_signal_state_cache(sheets_client=None)

    def test_factory_rejects_state_tab_colliding_with_opportunity_tab(self):
        with patch.object(settings, "signal_cache_backend", "sheets"), patch.object(
            settings,
            "google_sheet_signal_state_worksheet",
            settings.google_sheet_tech_worksheet.lower(),
        ):
            with self.assertRaises(ValueError):
                build_signal_state_cache(sheets_client=FakeSheetsClient())


if __name__ == "__main__":
    unittest.main()
