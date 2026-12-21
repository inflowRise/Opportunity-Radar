"""Local Sheets substitute for dry-runs and offline integration tests.

The mock logger mirrors the live row schema and writes inspectable previews,
which makes pipeline verification possible without credentials or mutation
of a real spreadsheet.
"""

import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List
from src.sheets.base import (
    BaseSheetsLogger,
    SHEET_COLUMNS,
    resolve_worksheet_for_track,
    logger,
)
from src.models import Opportunity
from config.constants import (
    FILE_TIMESTAMP_FORMAT,
    JSON_INDENT_SPACES,
    MOCK_SHEET_ROWS_FILENAME_TEMPLATE,
    SHEET_PREVIEW_FILENAME,
    SHEET_PREVIEW_FILENAME_TEMPLATE,
    TEXT_ENCODING,
)
from config.settings import settings


PREVIEW_SEPARATOR_WIDTH = 90
EXPECTED_TRACK_SHEET_COUNT = 2


class MockSheetsLogger(BaseSheetsLogger):
    """
    Simulates Google Sheets row appending for dry-runs and tests.
    Validates the 11 target columns per track sheet (FacebookAd / Tech),
    outputs a readable console table, and logs artifacts to output/.
    """
    def __init__(self, output_dir: Path = None):
        self.output_dir = output_dir or settings.output_dir

    def append_opportunities(self, opportunities: List[Opportunity]) -> int:
        if not opportunities:
            logger.info("[MockSheets] No opportunities to log.")
            return 0

        self.output_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.utcnow().strftime(FILE_TIMESTAMP_FORMAT)

        # 1. Validate Columns & Rows and group by target sheet
        rows = [opp.to_sheet_row() for opp in opportunities]
        grouped_rows: Dict[str, List[List]] = defaultdict(list)
        for idx, (opp, row) in enumerate(zip(opportunities, rows)):
            assert len(row) == len(SHEET_COLUMNS), (
                f"Row {idx} has {len(row)} elements, expected {len(SHEET_COLUMNS)} columns!"
            )
            tab_name = resolve_worksheet_for_track(opp.track)
            grouped_rows[tab_name].append(row)

        # 2. Print readable summary
        print("\n" + "=" * PREVIEW_SEPARATOR_WIDTH)
        print(f" [DRY-RUN / MOCK MODE] TARGET GOOGLE SHEET ROW PREVIEW ({len(SHEET_COLUMNS)} COLUMNS / {EXPECTED_TRACK_SHEET_COUNT} SHEETS)")
        print("=" * PREVIEW_SEPARATOR_WIDTH)
        for i, opp in enumerate(opportunities, start=1):
            tab_name = resolve_worksheet_for_track(opp.track)
            print(f"Row {i} -> Sheet [{tab_name}]:")
            print(f"  • Date Found:             {opp.date_found}")
            print(f"  • Opportunity Title:      {opp.title}")
            print(f"  • Target Vertical:        {opp.target_vertical}")
            print(f"  • Demand Score (1-10):    {opp.demand_score}")
            print(f"  • Saturation Score (1-10):{opp.saturation_score}")
            print(f"  • Net Opportunity Score:  {opp.net_opportunity_score}")
            print(f"  • Why It's Unsaturated:   {opp.why_unsaturated}")
            print(f"  • Actionable Angle:       {opp.actionable_angle}")
            print(f"  • Source & Signal Link:   {opp.source_url}")
            print(f"  • Alert Sent:             {opp.alert_sent}")
            print(f"  • Status:                 {opp.status}")
            print("-" * PREVIEW_SEPARATOR_WIDTH)

        # 3. Save CSV backups (combined + per-track sheet)
        csv_file = self.output_dir / MOCK_SHEET_ROWS_FILENAME_TEMPLATE.format(
            timestamp=timestamp, extension="csv"
        )
        with open(csv_file, "w", newline="", encoding=TEXT_ENCODING) as f:
            writer = csv.writer(f)
            writer.writerow(SHEET_COLUMNS)
            writer.writerows(rows)

        for tab_name, tab_rows in grouped_rows.items():
            tab_csv = self.output_dir / SHEET_PREVIEW_FILENAME_TEMPLATE.format(
                worksheet=tab_name
            )
            with open(tab_csv, "w", newline="", encoding=TEXT_ENCODING) as f:
                writer = csv.writer(f)
                writer.writerow(SHEET_COLUMNS)
                writer.writerows(tab_rows)

        # 4. Save JSON backup
        json_file = self.output_dir / MOCK_SHEET_ROWS_FILENAME_TEMPLATE.format(
            timestamp=timestamp, extension="json"
        )
        with open(json_file, "w", encoding=TEXT_ENCODING) as f:
            json.dump(
                [opp.to_dict() for opp in opportunities],
                f,
                indent=JSON_INDENT_SPACES,
            )

        # Also save latest pointer
        latest_csv = self.output_dir / SHEET_PREVIEW_FILENAME
        with open(latest_csv, "w", newline="", encoding=TEXT_ENCODING) as f:
            writer = csv.writer(f)
            writer.writerow(SHEET_COLUMNS)
            writer.writerows(rows)

        logger.info(f"[MockSheets] Simulated {len(rows)} rows written. Saved locally to: {latest_csv}")
        return len(rows)
