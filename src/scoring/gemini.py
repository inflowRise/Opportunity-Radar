"""Gemini-backed opportunity synthesis with model and response fallbacks.

The scorer batches signals, asks for structured JSON, and converts provider
or parsing failures into safe fallback opportunities so one bad response does
not discard the entire radar run.
"""

import json
import re
import requests
from http import HTTPStatus
from datetime import datetime
from typing import List, Dict
from config.constants import (
    ALERT_SENT_NO,
    DEFAULT_GEMINI_MODEL,
    ISO_DATE_FORMAT,
    OPPORTUNITY_STATUS_NEW,
    TRACK_LABEL_FACEBOOK_ADS,
)
from src.scoring.base import BaseScorer, logger
from src.scoring.prompts import SYSTEM_PROMPT, build_evaluation_prompt
from src.models import RawSignal, Opportunity


class GeminiScorer(BaseScorer):
    API_URL_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    FALLBACK_MODELS = [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
    ]
    BATCH_SIZE = 15
    REQUEST_TIMEOUT_SECONDS = 60
    GENERATION_TEMPERATURE = 0.2
    ERROR_RESPONSE_PREVIEW_CHARS = 250
    FALLBACK_DEMAND_SCORE = 5
    FALLBACK_SATURATION_SCORE = 5
    FALLBACK_VERTICAL = "General DTC / Tech"
    FALLBACK_TITLE = "Untitled Opportunity"
    FALLBACK_WHY_UNSATURATED = "Low competition with modern ad creative."
    FALLBACK_ACTIONABLE_ANGLE = "Direct response video ad with pain-point hook."
    FALLBACK_SOURCE_URL = "https://google.com"
    MARKDOWN_JSON_FENCE = "```json"
    MARKDOWN_FENCE = "```"
    RETRYABLE_HTTP_STATUSES = (
        HTTPStatus.NOT_FOUND,
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.INTERNAL_SERVER_ERROR,
        HTTPStatus.SERVICE_UNAVAILABLE,
    )

    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_MODEL):
        super().__init__(name="Google-Gemini")
        self.api_key = api_key
        self.model = model

    def evaluate(self, signals: List[RawSignal]) -> List[Opportunity]:
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is not set.")

        if not signals:
            return []

        all_opportunities: List[Opportunity] = []
        for start in range(0, len(signals), self.BATCH_SIZE):
            batch = signals[start : start + self.BATCH_SIZE]
            batch_opps = self._evaluate_batch(batch)
            all_opportunities.extend(batch_opps)

        return all_opportunities

    def _evaluate_batch(self, signals: List[RawSignal]) -> List[Opportunity]:
        signal_map: Dict[str, RawSignal] = {s.id: s for s in signals}
        user_prompt = build_evaluation_prompt(signals)

        payload = {
            "system_instruction": {
                "parts": [{"text": SYSTEM_PROMPT}]
            },
            "contents": [
                {
                    "parts": [{"text": user_prompt}]
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": self.GENERATION_TEMPERATURE
            }
        }

        candidate_models = [self.model] + [m for m in self.FALLBACK_MODELS if m != self.model]
        last_error: Exception | None = None

        for model_name in candidate_models:
            endpoint = self.API_URL_TEMPLATE.format(model=model_name, key=self.api_key)
            logger.info(f"Sending {len(signals)} signals to Gemini model [{model_name}]...")
            try:
                resp = requests.post(
                    endpoint,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=self.REQUEST_TIMEOUT_SECONDS,
                )
            except requests.RequestException as e:
                logger.warning(f"Gemini model [{model_name}] request error: {e}")
                last_error = e
                continue

            if resp.status_code != HTTPStatus.OK:
                err_msg = f"Gemini API ({model_name}) returned HTTP {resp.status_code}: {resp.text[: self.ERROR_RESPONSE_PREVIEW_CHARS]}"
                logger.warning(err_msg)
                last_error = RuntimeError(err_msg)
                if resp.status_code in self.RETRYABLE_HTTP_STATUSES:
                    continue
                raise last_error

            res_json = resp.json()
            candidates = res_json.get("candidates", [])
            if not candidates:
                last_error = RuntimeError(f"Gemini ({model_name}) returned empty candidates.")
                continue

            parts = candidates[0].get("content", {}).get("parts", [])
            text_parts = [p.get("text", "") for p in parts if p.get("text") and not p.get("thought")]
            text_content = "\n".join(text_parts) if text_parts else ""
            return self._parse_json_response(text_content, signal_map)

        raise last_error or RuntimeError("All Gemini models failed.")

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
        except Exception as e:
            match = re.search(r'\[\s*\{.*\}\s*\]', cleaned, re.DOTALL)
            if match:
                items = json.loads(match.group(0))
            else:
                raise ValueError(f"Could not parse Gemini JSON response: {e}")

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
