"""Live Google Sheets adapter used only when deployment credentials exist.

This client owns worksheet creation, schema checks, and row appends.  It is
kept separate from the mock logger so dry-runs can produce useful previews
without making external writes.
"""

import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import gspread
from google.oauth2.service_account import Credentials
from src.sheets.base import (
    BaseSheetsLogger,
    SHEET_COLUMNS,
    DEFAULT_TRACK_WORKSHEETS,
    resolve_worksheet_for_track,
    logger,
)
from src.models import Opportunity
from config.constants import DEFAULT_GOOGLE_SHEET_WORKSHEET
from config.settings import settings

NEW_WORKSHEET_ROW_COUNT = 1000
NEW_WORKSHEET_COLUMN_COUNT = 15
HEADER_ROW_NUMBER = 1
TITLE_COLUMN_NUMBER = 2
VALUE_INPUT_OPTION = "USER_ENTERED"
SHEET_METADATA_FIELDS = (
    "sheets(properties(sheetId,title),tables(tableId,name,range))"
)
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]


class GoogleSheetsClient(BaseSheetsLogger):
    def __init__(
        self,
        sheet_id: str,
        worksheet_name: str = DEFAULT_GOOGLE_SHEET_WORKSHEET,
        service_account_file: Optional[str] = None,
        service_account_json: Optional[str] = None,
        track_worksheets: Optional[Dict[str, str]] = None,
    ):
        self.sheet_id = sheet_id
        self.worksheet_name = worksheet_name
        self.service_account_file = service_account_file
        self.service_account_json = service_account_json
        self.track_worksheets = track_worksheets or dict(DEFAULT_TRACK_WORKSHEETS)
        self.client: Optional[gspread.Client] = None
        self.spreadsheet: Optional[gspread.Spreadsheet] = None
        self._worksheets: Dict[str, gspread.Worksheet] = {}

    def connect(self):
        """Authenticates with Google Cloud and opens the target spreadsheet."""
        credentials = None

        # 1. Try JSON string from environment variable (ideal for GitHub Actions secret)
        if self.service_account_json:
            try:
                info = json.loads(self.service_account_json)
                credentials = Credentials.from_service_account_info(info, scopes=SCOPES)
                logger.info("Authenticated using GOOGLE_SERVICE_ACCOUNT_JSON environment string.")
            except Exception as e:
                logger.error(f"Failed to parse GOOGLE_SERVICE_ACCOUNT_JSON: {e}")

        # 2. Try file path
        if not credentials and self.service_account_file:
            key_path = Path(self.service_account_file)
            if not key_path.is_absolute():
                key_path = settings.base_dir / key_path

            if key_path.exists():
                try:
                    credentials = Credentials.from_service_account_file(str(key_path), scopes=SCOPES)
                    logger.info(f"Authenticated using service account key file: {key_path}")
                except Exception as e:
                    logger.error(f"Failed to load service account file {key_path}: {e}")
            else:
                logger.warning(f"Service account file not found at {key_path}")

        if not credentials:
            raise FileNotFoundError(
                "No valid Google Service Account credentials found. "
                "Provide GOOGLE_SERVICE_ACCOUNT_JSON or place service account credentials at credentials.json."
            )

        self.client = gspread.authorize(credentials)
        self.spreadsheet = self.client.open_by_key(self.sheet_id)
        self._worksheets.clear()

    def open_worksheet_if_exists(
        self, title: str
    ) -> Optional[gspread.Worksheet]:
        """Opens the named worksheet without creating or modifying it.

        Returns None when the worksheet does not exist yet, so read-only
        callers (such as a dry-run loading signal state) never write.
        """
        if not self.spreadsheet:
            self.connect()

        if title in self._worksheets:
            return self._worksheets[title]

        try:
            ws = self.spreadsheet.worksheet(title)
        except gspread.exceptions.WorksheetNotFound:
            return None

        self._worksheets[title] = ws
        return ws

    def get_or_create_worksheet(
        self,
        title: str,
        rows: int = NEW_WORKSHEET_ROW_COUNT,
        cols: int = NEW_WORKSHEET_COLUMN_COUNT,
    ) -> Tuple[gspread.Worksheet, bool]:
        """Opens the named worksheet, creating it if needed.

        Returns the worksheet and whether it was just created. Unlike
        _get_worksheet this does not impose the opportunity header row,
        so machine-owned tabs with their own layout can use it.
        """
        existing = self.open_worksheet_if_exists(title)
        if existing is not None:
            return existing, False

        logger.info(f"Worksheet '{title}' not found. Creating it...")
        ws = self.spreadsheet.add_worksheet(title=title, rows=rows, cols=cols)
        self._worksheets[title] = ws
        return ws, True

    def _get_worksheet(self, title: str) -> gspread.Worksheet:
        """Opens or creates the named worksheet and ensures its 11-column header row."""
        if title in self._worksheets:
            return self._worksheets[title]
        ws, _created = self.get_or_create_worksheet(title)
        self._ensure_headers(ws)
        return ws

    def _ensure_headers(self, worksheet: gspread.Worksheet):
        """Checks row 1 for required columns. If empty, populates the 11-column header row."""
        existing_values = worksheet.row_values(HEADER_ROW_NUMBER)
        if not existing_values:
            logger.info(
                f"Initializing worksheet '{worksheet.title}' header row with {len(SHEET_COLUMNS)} target columns..."
            )
            worksheet.append_row(SHEET_COLUMNS, value_input_option=VALUE_INPUT_OPTION)
        else:
            logger.info(
                f"Existing headers detected in '{worksheet.title}': {len(existing_values)} columns."
            )

    def _expand_table_if_present(self, worksheet: gspread.Worksheet, new_end_row: int):
        """Expands an existing Google Sheets Table on `worksheet` so appended rows stay formatted in the table."""
        if not self.spreadsheet or new_end_row <= HEADER_ROW_NUMBER:
            return
        try:
            metadata = self.spreadsheet.fetch_sheet_metadata(
                {"fields": SHEET_METADATA_FIELDS}
            )
            for sheet_meta in metadata.get("sheets", []):
                if sheet_meta.get("properties", {}).get("sheetId") != worksheet.id:
                    continue
                for table in sheet_meta.get("tables", []):
                    tbl_range = table.get("range", {})
                    if new_end_row > tbl_range.get("endRowIndex", 0):
                        updated_range = dict(tbl_range)
                        updated_range["sheetId"] = worksheet.id
                        updated_range["endRowIndex"] = new_end_row
                        self.spreadsheet.batch_update({
                            "requests": [{
                                "updateTable": {
                                    "table": {
                                        "tableId": table["tableId"],
                                        "range": updated_range,
                                    },
                                    "fields": "range",
                                }
                            }]
                        })
                        logger.info(
                            f"Expanded table '{table.get('name')}' on '{worksheet.title}' to row {new_end_row}."
                        )
        except Exception as e:
            logger.warning(f"Could not auto-expand table on '{worksheet.title}': {e}")

    def append_opportunities(self, opportunities: List[Opportunity]) -> int:
        if not opportunities:
            return 0

        if not self.spreadsheet:
            self.connect()

        grouped: Dict[str, List[Opportunity]] = defaultdict(list)
        for opp in opportunities:
            tab_name = resolve_worksheet_for_track(
                opp.track,
                track_worksheets=self.track_worksheets,
                fallback=self.worksheet_name,
            )
            grouped[tab_name].append(opp)

        total_appended = 0
        for tab_name, track_opps in grouped.items():
            ws = self._get_worksheet(tab_name)

            # Column B = Opportunity / Trend Title (11-column schema without Track)
            existing_records = ws.col_values(TITLE_COLUMN_NUMBER)
            existing_titles = set(t.strip().lower() for t in existing_records if t)

            rows_to_append = []
            for opp in track_opps:
                if opp.title.strip().lower() in existing_titles:
                    logger.info(
                        f"Skipping duplicate title already in '{tab_name}': '{opp.title}'"
                    )
                    continue
                rows_to_append.append(opp.to_sheet_row())
                existing_titles.add(opp.title.strip().lower())

            if not rows_to_append:
                logger.info(f"No new unique opportunities to append to '{tab_name}'.")
                continue

            logger.info(
                f"Appending {len(rows_to_append)} rows to Google Sheet -> '{tab_name}'..."
            )
            ws.append_rows(rows_to_append, value_input_option=VALUE_INPUT_OPTION)
            new_end_row = len(existing_records) + len(rows_to_append)
            self._expand_table_if_present(ws, new_end_row)
            total_appended += len(rows_to_append)

        if total_appended:
            logger.info(f"Successfully appended {total_appended} total rows to Google Sheet.")
        return total_appended
