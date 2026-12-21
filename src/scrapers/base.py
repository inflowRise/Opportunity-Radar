"""Shared contract and failure boundary for all signal collectors.

Individual scrapers only need to implement ``fetch_signals``.  The common
``run`` wrapper keeps one unavailable or malformed public source from
terminating the entire multi-source radar run.
"""

from abc import ABC, abstractmethod
from typing import List
import logging
from src.models import RawSignal

logger = logging.getLogger("OpportunityRadar.Scrapers")


class BaseScraper(ABC):
    def __init__(self, name: str, track: str):
        self.name = name
        self.track = track

    @abstractmethod
    def fetch_signals(self) -> List[RawSignal]:
        """Fetch raw signals from the source. Must return a list of RawSignal objects."""
        pass

    def run(self) -> List[RawSignal]:
        """Safe execution wrapper with exception logging."""
        try:
            logger.info(f"Running scraper [{self.name}] for track [{self.track}]...")
            signals = self.fetch_signals()
            logger.info(f"Scraper [{self.name}] retrieved {len(signals)} signals.")
            return signals
        except Exception as e:
            logger.error(f"Error in scraper [{self.name}]: {e}", exc_info=True)
            return []
