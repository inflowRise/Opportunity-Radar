from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import List, Dict, Any, Optional

from config.constants import (
    ALERT_SENT_NO,
    OPPORTUNITY_STATUS_NEW,
    SOURCE_ROLE_DISCOVERY,
)

DEMAND_SCORE_WEIGHT = 1.3
SATURATION_SCORE_WEIGHT = 0.7
MIN_NET_OPPORTUNITY_SCORE = 1.0
MAX_NET_OPPORTUNITY_SCORE = 10.0
NET_SCORE_DECIMAL_PLACES = 1


@dataclass
class RawSignal:
    id: str
    title: str
    body: str
    source: str
    url: str
    track: str  # A TRACK_LABEL_* value from config.constants
    published_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    metadata: Dict[str, Any] = field(default_factory=dict)
    intent_tags: List[str] = field(default_factory=list)
    engagement_velocity: Dict[str, Any] = field(default_factory=dict)
    source_role: str = SOURCE_ROLE_DISCOVERY

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Opportunity:
    """
    Directly maps to the 11 target Google Sheet columns (per track sheet):
    1. Date Found
    2. Opportunity / Trend Title
    3. Target Vertical
    4. Demand Score (1-10)
    5. Saturation Score (1-10)
    6. Net Opportunity Score
    7. Why It's Unsaturated (Market Gap)
    8. Actionable Angle / Execution
    9. Source & Signal Link
    10. Alert Sent
    11. Status
    (Note: `track` is used to route rows to the FacebookAd vs Tech sheet and for email alerts.)
    """
    date_found: str
    track: str
    title: str
    target_vertical: str
    demand_score: int
    saturation_score: int
    net_opportunity_score: float
    why_unsaturated: str
    actionable_angle: str
    source_url: str
    alert_sent: str = ALERT_SENT_NO
    status: str = OPPORTUNITY_STATUS_NEW

    @classmethod
    def calculate_net_score(cls, demand: int, saturation: int) -> float:
        """
        Net Opportunity Score Formula:
        High demand combined with low saturation yields a high opportunity score.
        The demand and saturation weights and score bounds are the
        named constants at the top of this module.
        """
        raw_score = (
            demand * DEMAND_SCORE_WEIGHT
            - saturation * SATURATION_SCORE_WEIGHT
        )
        clamped = max(
            MIN_NET_OPPORTUNITY_SCORE,
            min(MAX_NET_OPPORTUNITY_SCORE, raw_score),
        )
        return round(clamped, NET_SCORE_DECIMAL_PLACES)

    def to_sheet_row(self) -> List[Any]:
        """Returns row matching exactly the 11 columns in Google Sheet (Track is sheet-level)."""
        return [
            self.date_found,
            self.title,
            self.target_vertical,
            int(self.demand_score),
            int(self.saturation_score),
            float(self.net_opportunity_score),
            self.why_unsaturated,
            self.actionable_angle,
            self.source_url,
            self.alert_sent,
            self.status
        ]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RadarReport:
    run_date: str
    signals_scanned: int
    opportunities_found: int
    opportunities: List[Opportunity]
    alerts_dispatched: int = 0
    evidence_summary: Dict[str, int] = field(default_factory=dict)
    corroborated_topics: List[str] = field(default_factory=list)
    complete_validation_topics: List[str] = field(default_factory=list)
    corroborated_topic_source_counts: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_date": self.run_date,
            "signals_scanned": self.signals_scanned,
            "opportunities_found": self.opportunities_found,
            "alerts_dispatched": self.alerts_dispatched,
            "evidence_summary": self.evidence_summary,
            "corroborated_topics": self.corroborated_topics,
            "complete_validation_topics": self.complete_validation_topics,
            "corroborated_topic_source_counts": self.corroborated_topic_source_counts,
            "opportunities": [opp.to_dict() for opp in self.opportunities]
        }
