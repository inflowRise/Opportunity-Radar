"""Select the safest available scorer for a batch of collected signals.

The order is intentional: use the preferred Gemini scorer, fall back to
OpenRouter when it is configured, and always retain a deterministic offline
path so a missing key or transient provider failure does not stop a run.
"""

from typing import List, Optional
from src.scoring.base import BaseScorer, logger
from src.scoring.gemini import GeminiScorer
from src.scoring.openrouter import OpenRouterScorer
from src.scoring.mock_scorer import MockScorer
from src.models import RawSignal, Opportunity
from config.settings import settings


class OpportunityScoringEngine:
    """
    Orchestrates the resilient scoring pipeline:
    1. Gemini AI (Primary)
    2. OpenRouter free model (Fallback)
    3. MockScorer (Safe offline fallback / dry-run)
    """
    def __init__(self, force_mock: bool = False):
        self.force_mock = force_mock
        self.mock_scorer = MockScorer()

    def score_signals(self, signals: List[RawSignal]) -> List[Opportunity]:
        if not signals:
            return []

        if self.force_mock or settings.mock_mode:
            logger.info("Scoring mode: FORCED MOCK / OFFLINE.")
            return self.mock_scorer.evaluate(signals)

        # Gemini is preferred for normal runs; provider failures are isolated
        # so the less expensive fallback paths can still produce a report.
        if settings.gemini_api_key:
            try:
                gemini = GeminiScorer(api_key=settings.gemini_api_key, model=settings.gemini_model)
                logger.info("Attempting primary evaluation with Google Gemini...")
                results = gemini.evaluate(signals)
                if results:
                    logger.info(f"Gemini successfully scored {len(results)} opportunities.")
                    return results
            except Exception as e:
                logger.warning(f"Primary Gemini scoring failed: {e}. Falling back to OpenRouter...")
        else:
            logger.info("No GEMINI_API_KEY detected. Checking OpenRouter fallback...")

        # OpenRouter is a provider fallback, not a second result set: return
        # as soon as one scorer produces a usable batch.
        if settings.openrouter_api_key:
            try:
                openrouter = OpenRouterScorer(api_key=settings.openrouter_api_key, model=settings.openrouter_model)
                logger.info("Attempting fallback evaluation with OpenRouter...")
                results = openrouter.evaluate(signals)
                if results:
                    logger.info(f"OpenRouter successfully scored {len(results)} opportunities.")
                    return results
            except Exception as e:
                logger.warning(f"OpenRouter fallback scoring failed: {e}. Falling back to Mock Scorer...")
        else:
            logger.info("No OPENROUTER_API_KEY detected.")

        # The deterministic scorer keeps dry runs and keyless copies useful,
        # and avoids turning optional external services into hard dependencies.
        logger.warning("Falling back to Deterministic Mock Scorer (zero cost / offline mode).")
        return self.mock_scorer.evaluate(signals)
