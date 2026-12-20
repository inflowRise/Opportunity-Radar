"""Small, deterministic evidence annotations for collected signals.

This module deliberately enriches signals without changing collection or
scoring.  Later clustering and validation stages can consume the same fields.
"""

from typing import Iterable, List

from src.models import RawSignal

EVIDENCE_TYPE_METADATA_KEY = "evidence_type"
SOURCE_NAME_METADATA_KEY = "source_name"
EVIDENCE_TYPE_PAIN = "pain"
EVIDENCE_TYPE_DEMAND = "demand"
EVIDENCE_TYPE_SATURATION = "saturation"
EVIDENCE_TYPE_DISCOVERY = "discovery"

_EVIDENCE_TYPE_BY_ROLE = {
    "pain_discovery": EVIDENCE_TYPE_PAIN,
    "demand_signal": EVIDENCE_TYPE_DEMAND,
    "saturation_check": EVIDENCE_TYPE_SATURATION,
}


def annotate_signals(signals: Iterable[RawSignal]) -> List[RawSignal]:
    """Add stable evidence metadata while preserving the signal payload.

    Existing metadata wins, so source-specific annotations remain authoritative.
    The function mutates the existing signal objects and returns them for easy
    insertion into the collection pipeline.
    """
    annotated: List[RawSignal] = []
    for signal in signals:
        signal.metadata.setdefault(
            EVIDENCE_TYPE_METADATA_KEY,
            _EVIDENCE_TYPE_BY_ROLE.get(signal.source_role, EVIDENCE_TYPE_DISCOVERY),
        )
        signal.metadata.setdefault(SOURCE_NAME_METADATA_KEY, signal.source)
        annotated.append(signal)
    return annotated
