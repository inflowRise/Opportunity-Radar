"""Shared sheet schema and track-to-worksheet routing rules.

Keeping the 11-column schema and routing in one module prevents live Sheets
writes, dry-run previews, and tests from silently drifting apart.
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Optional
import logging
from config.constants import (
    DEFAULT_GOOGLE_SHEET_FACEBOOK_WORKSHEET,
    DEFAULT_GOOGLE_SHEET_TECH_WORKSHEET,
    DEFAULT_GOOGLE_SHEET_WORKSHEET,
    TRACK_AI_TECH,
    TRACK_FACEBOOK_ADS,
    TRACK_LABEL_AI_TECH,
    TRACK_LABEL_FACEBOOK_ADS,
)
from src.models import Opportunity

SHEETS_LOGGER_NAME = "OpportunityRadar.Sheets"
FACEBOOK_TRACK_KEYWORDS = ("facebook", "fb")
TECH_TRACK_KEYWORDS = ("tech", "ai")
logger = logging.getLogger(SHEETS_LOGGER_NAME)

SHEET_COLUMNS = [
    "Date Found",
    "Opportunity / Trend Title",
    "Target Vertical",
    "Demand Score (1-10)",
    "Saturation Score (1-10)",
    "Net Opportunity Score",
    "Why It's Unsaturated (Market Gap)",
    "Actionable Angle / Execution",
    "Source & Signal Link",
    "Alert Sent",
    "Status"
]

DEFAULT_TRACK_WORKSHEETS: Dict[str, str] = {
    TRACK_LABEL_FACEBOOK_ADS: DEFAULT_GOOGLE_SHEET_FACEBOOK_WORKSHEET,
    TRACK_FACEBOOK_ADS: DEFAULT_GOOGLE_SHEET_FACEBOOK_WORKSHEET,
    TRACK_LABEL_AI_TECH: DEFAULT_GOOGLE_SHEET_TECH_WORKSHEET,
    TRACK_AI_TECH: DEFAULT_GOOGLE_SHEET_TECH_WORKSHEET,
}


def resolve_worksheet_for_track(
    track: str,
    track_worksheets: Optional[Dict[str, str]] = None,
    fallback: str = DEFAULT_GOOGLE_SHEET_WORKSHEET
) -> str:
    """Maps an Opportunity track string to its target Google Sheet tab name."""
    mapping = {**DEFAULT_TRACK_WORKSHEETS, **(track_worksheets or {})}
    if track in mapping:
        return mapping[track]

    normalized = (track or "").strip().lower()
    for key, sheet_name in mapping.items():
        if key.strip().lower() == normalized:
            return sheet_name

    if any(keyword in normalized for keyword in FACEBOOK_TRACK_KEYWORDS):
        return mapping.get(
            TRACK_LABEL_FACEBOOK_ADS,
            DEFAULT_GOOGLE_SHEET_FACEBOOK_WORKSHEET,
        )
    if any(keyword in normalized for keyword in TECH_TRACK_KEYWORDS):
        return mapping.get(
            TRACK_LABEL_AI_TECH,
            DEFAULT_GOOGLE_SHEET_TECH_WORKSHEET,
        )

    return fallback


class BaseSheetsLogger(ABC):
    @abstractmethod
    def append_opportunities(self, opportunities: List[Opportunity]) -> int:
        """Appends opportunities to the destination and returns number of rows written."""
        pass
