"""Deterministic, offline scorer for tests, dry-runs, and keyless copies.

This is deliberately predictable rather than statistically intelligent: its
purpose is to validate pipeline wiring and output schema without API calls.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Tuple

from config.constants import (
    ALERT_SENT_NO,
    ISO_DATE_FORMAT,
    OPPORTUNITY_STATUS_NEW,
    TRACK_LABEL_FACEBOOK_ADS,
)
from src.models import Opportunity, RawSignal
from src.scoring.base import BaseScorer, logger

MOCK_SCORER_NAME = "Deterministic-Mock-Scorer"
TITLE_PREFIXES_TO_REMOVE = (
    "Trending Search: ",
    "Meta Ad Library Niche Check: ",
)
TITLE_STRIP_CHARACTERS = "'\""

FALLBACK_FACEBOOK_VERTICAL = "E-commerce & Direct Response"
FALLBACK_TECH_VERTICAL = "AI & Software Tools"
FALLBACK_DEMAND_SCORE = 7
FALLBACK_SATURATION_SCORE = 4
FALLBACK_WHY_UNSATURATED = (
    "Underserved micro-demographic with low creative differentiation "
    "among existing sellers."
)
FALLBACK_ACTIONABLE_ANGLE = (
    "High-converting UGC video hook highlighting immediate "
    "before/after transformation."
)


@dataclass(frozen=True)
class MockScoringRule:
    """One deterministic fallback heuristic.

    A rule matches when any title, body, or source keyword is present.
    Keeping the scores and copy in this named table makes the policy easy
    to review without scattering literals through control flow.
    """

    title_keywords: Tuple[str, ...]
    body_keywords: Tuple[str, ...]
    source_keywords: Tuple[str, ...]
    vertical: str
    demand_score: int
    saturation_score: int
    why_unsaturated: str
    actionable_angle: str

    def matches(self, title_lower: str, body_lower: str, source_lower: str) -> bool:
        return (
            any(keyword in title_lower for keyword in self.title_keywords)
            or any(keyword in body_lower for keyword in self.body_keywords)
            or any(keyword in source_lower for keyword in self.source_keywords)
        )


MOCK_SCORING_RULES = (
    MockScoringRule(
        title_keywords=("mushroom", "focus"),
        body_keywords=("supplement",),
        source_keywords=(),
        vertical="Health & Wellness / Functional Supplements",
        demand_score=9,
        saturation_score=4,
        why_unsaturated=(
            "Incumbents rely on generic gym branding; massive vacuum for "
            "remote desk worker 'afternoon brain fog' angles."
        ),
        actionable_angle=(
            "3-second pattern interrupt UGC: Split screen showing 3PM "
            "coffee crash vs. 3PM clean focus."
        ),
    ),
    MockScoringRule(
        title_keywords=("mouth tape",),
        body_keywords=("sleep", "oura"),
        source_keywords=(),
        vertical="Sleep Optimization / Biohacking DTC",
        demand_score=8,
        saturation_score=3,
        why_unsaturated=(
            "Surging Oura/Whoop sleep tracker awareness without premium "
            "DTC mouth-tape brands owning Facebook feed."
        ),
        actionable_angle=(
            "Educational 'Why mouth breathing ruins deep sleep' carousel "
            "+ 30-day money-back bundle offer."
        ),
    ),
    MockScoringRule(
        title_keywords=("red light", "hair"),
        body_keywords=("scalp",),
        source_keywords=(),
        vertical="Beauty & Hair Care / Tech Hardware",
        demand_score=8,
        saturation_score=3,
        why_unsaturated=(
            "Market split between $400 clinical helmets and $15 broken "
            "pens. Mid-tier $79 scalp wand is wide open."
        ),
        actionable_angle=(
            "Trichologist microscope before/after hook demonstrating red "
            "light cellular scalp stimulation."
        ),
    ),
    MockScoringRule(
        title_keywords=("comfyui", "video ad"),
        body_keywords=("ugc",),
        source_keywords=(),
        vertical="AI Creative Tech / Marketing Automation",
        demand_score=9,
        saturation_score=2,
        why_unsaturated=(
            "Most media buyers are non-technical and struggle with "
            "Python/ComfyUI workflows. Packaged turnkey wrappers win."
        ),
        actionable_angle=(
            "Self-serve web UI that turns Shopify product links into 5 "
            "automated 9:16 vertical TikTok/Reels UGC ads."
        ),
    ),
    MockScoringRule(
        title_keywords=("adcreative",),
        body_keywords=(),
        source_keywords=("hacker news",),
        vertical="SaaS / B2B Marketing Tech",
        demand_score=7,
        saturation_score=4,
        why_unsaturated=(
            "Agencies are hemorrhaging margin on manual creative "
            "production; high willingness to pay for predictive hook scoring."
        ),
        actionable_angle=(
            "Free audit tool that scans brand's live Meta Ad Library and "
            "ranks creative retention decay."
        ),
    ),
)


class MockScorer(BaseScorer):
    """
    Deterministic offline rule-based scoring engine.
    Used for safe dry runs, mock pipeline verification, and emergency fallback.
    """

    def __init__(self):
        super().__init__(name=MOCK_SCORER_NAME)

    def evaluate(self, signals: List[RawSignal]) -> List[Opportunity]:
        logger.info(f"Using MockScorer to evaluate {len(signals)} signals...")
        today_str = datetime.utcnow().strftime(ISO_DATE_FORMAT)
        opportunities: List[Opportunity] = []

        for sig in signals:
            title_lower = sig.title.lower()
            body_lower = sig.body.lower()
            source_lower = sig.source.lower()
            rule = next(
                (
                    candidate
                    for candidate in MOCK_SCORING_RULES
                    if candidate.matches(title_lower, body_lower, source_lower)
                ),
                None,
            )

            if rule is None:
                vertical = (
                    FALLBACK_FACEBOOK_VERTICAL
                    if sig.track == TRACK_LABEL_FACEBOOK_ADS
                    else FALLBACK_TECH_VERTICAL
                )
                demand_score = FALLBACK_DEMAND_SCORE
                saturation_score = FALLBACK_SATURATION_SCORE
                why_unsaturated = FALLBACK_WHY_UNSATURATED
                actionable_angle = FALLBACK_ACTIONABLE_ANGLE
            else:
                vertical = rule.vertical
                demand_score = rule.demand_score
                saturation_score = rule.saturation_score
                why_unsaturated = rule.why_unsaturated
                actionable_angle = rule.actionable_angle

            net_score = Opportunity.calculate_net_score(
                demand_score, saturation_score
            )
            clean_title = sig.title
            for prefix in TITLE_PREFIXES_TO_REMOVE:
                clean_title = clean_title.replace(prefix, "")
            clean_title = clean_title.strip(TITLE_STRIP_CHARACTERS)

            opportunities.append(
                Opportunity(
                    date_found=today_str,
                    track=sig.track,
                    title=clean_title,
                    target_vertical=vertical,
                    demand_score=demand_score,
                    saturation_score=saturation_score,
                    net_opportunity_score=net_score,
                    why_unsaturated=why_unsaturated,
                    actionable_angle=actionable_angle,
                    source_url=sig.url,
                    alert_sent=ALERT_SENT_NO,
                    status=OPPORTUNITY_STATUS_NEW,
                )
            )

        return opportunities
