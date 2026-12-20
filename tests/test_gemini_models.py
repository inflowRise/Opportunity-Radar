import os
import unittest
from unittest.mock import patch

from config.constants import DEFAULT_GEMINI_MODEL
from config.settings import Settings
from src.scoring.gemini import GeminiScorer


class GeminiModelTests(unittest.TestCase):
    def test_default_model_is_current_free_tier_replacement(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = Settings()

        self.assertEqual(DEFAULT_GEMINI_MODEL, "gemini-3.5-flash-lite")
        self.assertEqual(settings.gemini_model, DEFAULT_GEMINI_MODEL)

    def test_fallback_models_are_current_free_tier_models(self):
        self.assertEqual(
            GeminiScorer.FALLBACK_MODELS,
            [
                "gemini-3.8-flash",
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
                "gemini-3-flash-preview",
            ],
        )


if __name__ == "__main__":
    unittest.main()
