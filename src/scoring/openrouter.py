"""OpenRouter scoring adapter used as the secondary AI provider.

It follows the same structured-output contract as Gemini while keeping its
provider-specific endpoint, headers, parsing, and fallback values isolated.
"""

import json
import re
import requests
from http import HTTPStatus
from datetime import datetime
from typing import List, Dict
from config.constants import (
    ALERT_SENT_NO,
    DEFAULT_OPENROUTER_MODEL,
    ISO_DATE_FORMAT,
    OPPORTUNITY_STATUS_NEW,
    TRACK_LABEL_FACEBOOK_ADS,
)
from src.scoring.base import BaseScorer, logger
from src.scoring.prompts import SYSTEM_PROMPT, build_evaluation_prompt
from src.models import RawSignal, Opportunity


class OpenRouterScorer(BaseScorer):
    API_URL = "https://openrouter.ai/api/v1/chat/completions"
    HTTP_REFERER = "https://github.com/fbads-opportunity-radar"
    APP_TITLE = "FBAds Radar"
    REQUEST_TIMEOUT_SECONDS = 50
    GENERATION_TEMPERATURE = 0.2
    ERROR_RESPONSE_PREVIEW_CHARS = 300
    PARSE_ERROR_PREVIEW_CHARS = 200
    FALLBACK_DEMAND_SCORE = 6
    FALLBACK_SATURATION_SCORE = 4
    FALLBACK_VERTICAL = "General DTC / Tech"
    FALLBACK_TITLE = "Untitled Opportunity"
    FALLBACK_WHY_UNSATURATED = "Market gap in creative angles."
    FALLBACK_ACTIONABLE_ANGLE = "Targeted Facebook Ad creative test."
    FALLBACK_SOURCE_URL = "https://google.com"
    MARKDOWN_JSON_FENCE = "```json"
    MARKDOWN_FENCE = "```"

    def __init__(self, api_key: str, model: str = DEFAULT_OPENROUTER_MODEL):
        super().__init__(name="OpenRouter-Fallback")
        self.api_key = api_key
        self.model = model

    def evaluate(self, signals: List[RawSignal]) -> List[Opportunity]:
        if not self.api_key:
            raise ValueError("OPENROUTER_API_KEY is not set.")

        if not signals:
            return []

        signal_map: Dict[str, RawSignal] = {s.id: s for s in signals}
        user_prompt = build_evaluation_prompt(signals)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "HTTP-Referer": self.HTTP_REFERER,
            "X-Title": self.APP_TITLE,
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": self.GENERATION_TEMPERATURE
        }

        logger.info(f"Sending {len(signals)} signals to OpenRouter model [{self.model}]...")
        resp = requests.post(self.API_URL, json=payload, headers=headers, timeout=self.REQUEST_TIMEOUT_SECONDS)

        if resp.status_code != HTTPStatus.OK:
            raise RuntimeError(f"OpenRouter API returned HTTP {resp.status_code}: {resp.text[: self.ERROR_RESPONSE_PREVIEW_CHARS]}")

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            raise RuntimeError("OpenRouter returned no choices.")

        content = choices[0].get("message", {}).get("content", "")
        return self._parse_json_response(content, signal_map)

    def _parse_json_response(self, text: str, signal_map: Dict[str, RawSignal]) -> List[Opportunity]:
        cleaned = text.strip()
        if cleaned.startswith(self.MARKDOWN_JSON_FENCE):
            cleaned = cleaned[len(self.MARKDOWN_JSON_FENCE) :]
        elif cleaned.startswith(self.MARKDOWN_FENCE):
            cleaned = cleaned[len(self.MARKDOWN_FENCE) :]
        if cleaned.endswith(self.MARKDOWN_FENCE):
            cleaned = cleaned[: -len(self.MARKDOWN_FENCE)]
        cleaned = cleaned.strip()

        try:
            items = json.loads(cleaned)
            # If model returned {"opportunities": [...]} wrapper:
            if isinstance(items, dict):
                items = items.get("opportunities") or items.get("data") or [items]
        except Exception:
            match = re.search(r'\[\s*\{.*\}\s*\]', cleaned, re.DOTALL)
            if match:
                items = json.loads(match.group(0))
            else:
                raise ValueError(f"Could not parse OpenRouter JSON: {cleaned[: self.PARSE_ERROR_PREVIEW_CHARS]}")

        today_str = datetime.utcnow().strftime(ISO_DATE_FORMAT)
        opportunities: List[Opportunity] = []

        for item in items:
            sig_id = item.get("signal_id")
            orig_signal = signal_map.get(sig_id)

            track = item.get("track") or (orig_signal.track if orig_signal else TRACK_LABEL_FACEBOOK_ADS)
            title = item.get("opportunity_title") or (orig_signal.title if orig_signal else self.FALLBACK_TITLE)
            vertical = item.get("target_vertical", self.FALLBACK_VERTICAL)
            
            demand = int(item.get("demand_score", self.FALLBACK_DEMAND_SCORE))
            saturation = int(item.get("saturation_score", self.FALLBACK_SATURATION_SCORE))
            net_score = Opportunity.calculate_net_score(demand, saturation)

            why_unsat = item.get("why_unsaturated", self.FALLBACK_WHY_UNSATURATED)
            angle = item.get("actionable_angle", self.FALLBACK_ACTIONABLE_ANGLE)
            source_url = orig_signal.url if orig_signal else self.FALLBACK_SOURCE_URL

            opportunities.append(
                Opportunity(
                    date_found=today_str,
                    track=track,
                    title=title,
                    target_vertical=vertical,
                    demand_score=demand,
                    saturation_score=saturation,
                    net_opportunity_score=net_score,
                    why_unsaturated=why_unsat,
                    actionable_angle=angle,
                    source_url=source_url,
                    alert_sent=ALERT_SENT_NO,
                    status=OPPORTUNITY_STATUS_NEW
                )
            )

        return opportunities
