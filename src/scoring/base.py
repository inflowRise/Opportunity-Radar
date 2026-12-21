"""Common scorer interface used by live providers and the offline scorer."""

from abc import ABC, abstractmethod
from typing import List
import logging
from src.models import RawSignal, Opportunity

logger = logging.getLogger("OpportunityRadar.Scoring")


class BaseScorer(ABC):
    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def evaluate(self, signals: List[RawSignal]) -> List[Opportunity]:
        """Evaluates raw signals and returns scored Opportunities."""
        pass
