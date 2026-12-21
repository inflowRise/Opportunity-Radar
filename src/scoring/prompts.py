"""Prompt construction and output limits for external AI scoring providers.

Keeping prompt policy here makes Gemini and OpenRouter use the same scoring
criteria and JSON contract instead of drifting into provider-specific logic.
"""

import json
from typing import List
from config.constants import (
    JSON_INDENT_SPACES,
    TRACK_LABEL_AI_TECH,
    TRACK_LABEL_FACEBOOK_ADS,
)
from src.models import RawSignal

MAX_SIGNAL_BODY_CHARS = 600

SYSTEM_PROMPT = f"""You are an elite Facebook Ads Media Buyer and Venture Scout specializing in identifying unsaturated niche e-commerce product opportunities and high-leverage AI/Tech advancements.

Your mission: Evaluate raw market signals (Reddit discussions, Google Trends spikes, Meta Ad Library niche queries, Hacker News, Product Hunt) and synthesize them into high-conviction, actionable opportunities.

SCORING CRITERIA:
1. Demand Score (1 to 10):
   - 10 = Massive search volume, acute burning pain point, desperate buyer intent, or viral consumer interest.
   - 1 = Zero interest, vague hobbyist musing.

2. Saturation Score (1 to 10):
   - 10 = Hyper-commoditized, dominated by 50+ big brands spending millions on Meta Ads with identical UGC hooks.
   - 1 = Blue ocean, virtually zero direct competitors running sophisticated Meta Ads.

3. Why It's Unsaturated (Market Gap):
   - Be specific: Explain why incumbent brands are missing it (e.g., outdated boomer marketing, wrong avatar, poor video hooks, terrible offer structure, low trust, or overpriced legacy solutions).

4. Actionable Angle / Execution:
   - Provide an immediate, concrete angle: A specific 3-second visual hook, ad script angle, UGC framework, pricing/bundle offer, or technical MVP.

OUTPUT FORMAT:
Return ONLY a valid JSON array of objects. Do not wrap in markdown quotes if possible, or use standard ```json. Each object must have:
[
  {{
    "signal_id": "the original signal id",
    "track": "{TRACK_LABEL_FACEBOOK_ADS}" or "{TRACK_LABEL_AI_TECH}",
    "opportunity_title": "Concise high-impact title",
    "target_vertical": "e.g. Sleep & Wellness / DTC",
    "demand_score": 8,
    "saturation_score": 3,
    "why_unsaturated": "Precise market gap explanation",
    "actionable_angle": "Concrete ad hook / offer / execution"
  }}
]
"""

def build_evaluation_prompt(signals: List[RawSignal]) -> str:
    signals_data = []
    for s in signals:
        signals_data.append({
            "id": s.id,
            "track": s.track,
            "source": s.source,
            "source_role": s.source_role,
            "intent_tags": s.intent_tags,
            "engagement_velocity": s.engagement_velocity,
            "title": s.title,
            "body": s.body[:MAX_SIGNAL_BODY_CHARS],
            "url": s.url
        })

    return f"Evaluate the following {len(signals_data)} market signals and extract the best actionable opportunities:\n\n{json.dumps(signals_data, indent=JSON_INDENT_SPACES)}"
