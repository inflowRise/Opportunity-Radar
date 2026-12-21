"""Small, deterministic evidence annotations for collected signals.

This module deliberately enriches signals without changing collection or
scoring.  Later clustering and validation stages can consume the same fields.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, Iterable, List, Set
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from src.models import RawSignal

EVIDENCE_TYPE_METADATA_KEY = "evidence_type"
SOURCE_NAME_METADATA_KEY = "source_name"
NORMALIZED_TOPIC_METADATA_KEY = "normalized_topic"
EVIDENCE_TYPE_PAIN = "pain"
EVIDENCE_TYPE_DEMAND = "demand"
EVIDENCE_TYPE_SATURATION = "saturation"
EVIDENCE_TYPE_DISCOVERY = "discovery"
EVIDENCE_TYPE_NEGATIVE = "negative"
VALIDATION_EVIDENCE_TYPES = frozenset({EVIDENCE_TYPE_DEMAND, EVIDENCE_TYPE_SATURATION})
VALIDATION_STATUS_DISCOVERY_ONLY = "discovery_only"
VALIDATION_STATUS_PARTIAL = "partial"
VALIDATION_STATUS_COMPLETE = "complete"
GATE_DISCOVERY = "discovery"
GATE_NEEDS_VALIDATION = "needs_validation"
GATE_VALIDATION_CANDIDATE = "validation_candidate"

_EVIDENCE_TYPE_BY_ROLE = {
    "pain_discovery": EVIDENCE_TYPE_PAIN,
    "demand_signal": EVIDENCE_TYPE_DEMAND,
    "saturation_check": EVIDENCE_TYPE_SATURATION,
}

_TOPIC_STOP_WORDS = frozenset({
    "a", "an", "and", "for", "from", "how", "in", "of", "on", "the",
    "to", "with",
})
TOPIC_TOKEN_LIMIT = 8
_TRACKING_QUERY_PREFIX = "utm_"
_TRACKING_QUERY_KEYS = frozenset({"fbclid", "gclid"})


def normalize_signal_url(value: str) -> str:
    """Normalize common tracking noise for read-only duplicate diagnostics."""
    if not value:
        return ""
    parts = urlsplit(value)
    query = [
        (key, item)
        for key, item in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith(_TRACKING_QUERY_PREFIX)
        and key.lower() not in _TRACKING_QUERY_KEYS
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


@dataclass
class EvidenceCluster:
    """Signals sharing a normalized topic, with corroboration summaries."""

    topic: str
    signals: List[RawSignal] = field(default_factory=list)
    source_names: Set[str] = field(default_factory=set)
    evidence_types: Set[str] = field(default_factory=set)

    @property
    def independent_source_count(self) -> int:
        return len(self.source_names)

    @property
    def corroborated(self) -> bool:
        return self.independent_source_count >= 2

    @property
    def independently_corroborated(self) -> bool:
        """Whether distinct sources also provide distinct normalized URLs."""
        return self.corroborated and self.normalized_unique_url_count >= 2

    @property
    def unique_url_count(self) -> int:
        """Return the number of distinct non-empty signal URLs."""
        return len({signal.url for signal in self.signals if signal.url})

    @property
    def duplicate_url_count(self) -> int:
        """Return repeated non-empty URLs, a diagnostic for copied evidence."""
        url_count = sum(1 for signal in self.signals if signal.url)
        return max(0, url_count - self.unique_url_count)

    @property
    def normalized_unique_url_count(self) -> int:
        """Return distinct URLs after removing common tracking noise."""
        return len({
            normalize_signal_url(signal.url)
            for signal in self.signals
            if signal.url
        })

    @property
    def normalized_duplicate_url_count(self) -> int:
        """Return duplicates revealed by normalized URL comparison."""
        url_count = sum(1 for signal in self.signals if signal.url)
        return max(0, url_count - self.normalized_unique_url_count)

    @property
    def maximum_seen_count(self) -> int:
        """Return the strongest historical signal count in this cluster."""
        return max(
            (int(signal.engagement_velocity.get("seen_count", 0))
             for signal in self.signals),
            default=0,
        )

    @property
    def observation_count(self) -> int:
        """Return the strongest cache observation count in this cluster."""
        return max(
            (int(signal.engagement_velocity.get("seen_count", 0))
             for signal in self.signals),
            default=0,
        )

    @property
    def first_seen(self) -> str:
        """Return the earliest valid cached observation date, if available."""
        dates = [
            _parse_observation_date(signal.engagement_velocity.get("first_seen"))
            for signal in self.signals
        ]
        valid_dates = [observed for observed in dates if observed is not None]
        return min(valid_dates).isoformat() if valid_dates else ""

    @property
    def last_seen(self) -> str:
        """Return the latest valid cached observation date, if available."""
        dates = [
            _parse_observation_date(signal.engagement_velocity.get("last_seen"))
            for signal in self.signals
        ]
        valid_dates = [observed for observed in dates if observed is not None]
        return max(valid_dates).isoformat() if valid_dates else ""

    @property
    def observation_span_days(self) -> int:
        """Return days between first and last cached observations."""
        if not self.first_seen or not self.last_seen:
            return 0
        return (
            _parse_observation_date(self.last_seen)
            - _parse_observation_date(self.first_seen)
        ).days

    @property
    def persistent(self) -> bool:
        """Whether this cluster was observed across more than one calendar day."""
        return self.observation_span_days > 0

    @property
    def momentum_labels(self) -> Set[str]:
        """Return observed cache momentum labels without inferring new ones."""
        return {
            signal.engagement_velocity["momentum"]
            for signal in self.signals
            if signal.engagement_velocity.get("momentum")
        }

    @property
    def validation_evidence_types(self) -> Set[str]:
        """Return validation evidence types present in this cluster."""
        return self.evidence_types.intersection(VALIDATION_EVIDENCE_TYPES)

    @property
    def has_validation_evidence(self) -> bool:
        return bool(self.validation_evidence_types)

    @property
    def has_complete_validation_evidence(self) -> bool:
        """Whether both demand and saturation evidence are represented."""
        return self.validation_evidence_types == VALIDATION_EVIDENCE_TYPES

    @property
    def validation_status(self) -> str:
        """Classify validation coverage without applying a gate."""
        if self.has_complete_validation_evidence:
            return VALIDATION_STATUS_COMPLETE
        if self.has_validation_evidence:
            return VALIDATION_STATUS_PARTIAL
        return VALIDATION_STATUS_DISCOVERY_ONLY

    @property
    def has_negative_evidence(self) -> bool:
        """Whether a future collector marked this cluster with negative evidence."""
        return EVIDENCE_TYPE_NEGATIVE in self.evidence_types

    @property
    def discovery_only(self) -> bool:
        """Whether this cluster lacks demand or saturation validation evidence."""
        return not self.has_validation_evidence


def _parse_observation_date(value: object) -> date | None:
    """Parse cache dates without allowing malformed state to break diagnostics."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def classify_validation_gate(cluster: EvidenceCluster) -> str:
    """Classify a cluster for read-only discovery/validation diagnostics.

    This is intentionally not a scoring or filtering rule.  A complete
    demand-plus-saturation cluster is merely a validation candidate; callers
    still decide how, or whether, to use that information.
    """
    if cluster.validation_status == VALIDATION_STATUS_COMPLETE:
        return GATE_VALIDATION_CANDIDATE
    if cluster.validation_status == VALIDATION_STATUS_PARTIAL:
        return GATE_NEEDS_VALIDATION
    return GATE_DISCOVERY


def classify_validation_gates(
    clusters: Iterable[EvidenceCluster],
) -> Dict[str, str]:
    """Return deterministic topic-to-gate diagnostics without mutating clusters."""
    return {
        cluster.topic: classify_validation_gate(cluster)
        for cluster in sorted(clusters, key=lambda item: item.topic)
    }


def normalize_topic(value: str) -> str:
    """Return a stable, conservative key for grouping similar signal titles."""
    words = re.findall(r"[a-z0-9]+", value.lower())
    meaningful_words = [word for word in words if word not in _TOPIC_STOP_WORDS]
    return " ".join(meaningful_words[:TOPIC_TOKEN_LIMIT])


def build_evidence_clusters(signals: Iterable[RawSignal]) -> Dict[str, EvidenceCluster]:
    """Group annotated signals by normalized topic without changing them."""
    clusters: Dict[str, EvidenceCluster] = {}
    for signal in signals:
        topic = signal.metadata.get(NORMALIZED_TOPIC_METADATA_KEY)
        if not topic:
            topic = normalize_topic(signal.title)
        if not topic:
            continue
        cluster = clusters.setdefault(topic, EvidenceCluster(topic=topic))
        cluster.signals.append(signal)
        cluster.source_names.add(signal.metadata.get(SOURCE_NAME_METADATA_KEY, signal.source))
        cluster.evidence_types.add(
            signal.metadata.get(EVIDENCE_TYPE_METADATA_KEY, EVIDENCE_TYPE_DISCOVERY)
        )
    return clusters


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
        signal.metadata.setdefault(
            NORMALIZED_TOPIC_METADATA_KEY,
            normalize_topic(signal.title),
        )
        annotated.append(signal)
    return annotated
