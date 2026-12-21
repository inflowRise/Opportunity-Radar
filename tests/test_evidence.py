import unittest

from src.evidence import (
    GATE_DISCOVERY,
    GATE_NEEDS_VALIDATION,
    GATE_VALIDATION_CANDIDATE,
    annotate_signals,
    build_evidence_clusters,
    classify_validation_gates,
    normalize_signal_url,
    normalize_topic,
)
from src.models import RawSignal
from src.radar import OpportunityRadar


class EvidenceAnnotationTests(unittest.TestCase):
    def test_clusters_summarize_independent_sources(self):
        signals = [
            RawSignal("1", "Portable air purifier", "", "Reddit", "u/1", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Google Trends", "u/2", "Facebook Ads"),
        ]

        annotate_signals(signals)
        cluster = build_evidence_clusters(signals)["portable air purifier"]

        self.assertEqual(len(cluster.signals), 2)
        self.assertEqual(cluster.independent_source_count, 2)
        self.assertTrue(cluster.corroborated)

    def test_repeated_signals_from_one_source_are_not_corroborated(self):
        signals = [
            RawSignal("1", "Portable air purifier", "", "Reddit", "u/1", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Reddit", "u/2", "Facebook Ads"),
        ]

        cluster = build_evidence_clusters(annotate_signals(signals))[
            "portable air purifier"
        ]

        self.assertEqual(cluster.independent_source_count, 1)
        self.assertFalse(cluster.corroborated)

    def test_source_name_metadata_controls_source_independence(self):
        signals = [
            RawSignal(
                "1", "Portable air purifier", "", "Reddit mirror", "u/1", "Facebook Ads",
                metadata={"source_name": "Reddit"},
            ),
            RawSignal(
                "2", "Portable air purifier", "", "Reddit API", "u/2", "Facebook Ads",
                metadata={"source_name": "Reddit"},
            ),
        ]

        cluster = build_evidence_clusters(signals)["portable air purifier"]

        self.assertEqual(cluster.independent_source_count, 1)
        self.assertFalse(cluster.corroborated)

    def test_normalize_topic_removes_punctuation_and_stop_words(self):
        self.assertEqual(
            normalize_topic("How to Find Better Sleep-Tracking Tools!"),
            "find better sleep tracking tools",
        )

    def test_normalize_topic_enforces_token_limit(self):
        title = "One two three four five six seven eight nine ten"

        self.assertEqual(
            normalize_topic(title),
            "one two three four five six seven eight",
        )

    def test_role_is_mapped_to_evidence_type(self):
        signal = RawSignal(
            id="1",
            title="Repeated complaint",
            body="Details",
            source="r/example",
            url="https://example.com/1",
            track="Facebook Ads",
            source_role="pain_discovery",
        )

        result = annotate_signals([signal])[0]

        self.assertEqual(result.metadata["evidence_type"], "pain")
        self.assertEqual(result.metadata["source_name"], "r/example")
        self.assertEqual(result.metadata["normalized_topic"], "repeated complaint")

    def test_existing_annotations_are_preserved(self):
        signal = RawSignal(
            id="2",
            title="Measured demand",
            body="Details",
            source="Google Trends API",
            url="https://example.com/2",
            track="Facebook Ads",
            metadata={"evidence_type": "custom"},
        )

        result = annotate_signals([signal])[0]

        self.assertEqual(result.metadata["evidence_type"], "custom")

    def test_existing_topic_annotation_is_preserved(self):
        signal = RawSignal(
            id="3",
            title="Original title",
            body="Details",
            source="Example",
            url="https://example.com/3",
            track="AI/Tech",
            metadata={"normalized_topic": "curated topic"},
        )

        result = annotate_signals([signal])[0]

        self.assertEqual(result.metadata["normalized_topic"], "curated topic")

    def test_single_source_cluster_is_not_corroborated(self):
        signal = RawSignal("1", "Portable air purifier", "", "Reddit", "u/1", "Facebook Ads")

        annotate_signals([signal])
        cluster = build_evidence_clusters([signal])["portable air purifier"]

        self.assertEqual(cluster.independent_source_count, 1)
        self.assertFalse(cluster.corroborated)

    def test_cluster_exposes_read_only_momentum_summary(self):
        signals = [
            RawSignal(
                "1", "Portable air purifier", "", "Reddit", "u/1", "Facebook Ads",
                engagement_velocity={"seen_count": 2, "momentum": "rising"},
            ),
            RawSignal(
                "2", "Portable air purifier", "", "Google Trends", "u/2", "Facebook Ads",
                engagement_velocity={"seen_count": 1, "momentum": "new"},
            ),
        ]

        cluster = build_evidence_clusters(signals)["portable air purifier"]

        self.assertEqual(cluster.maximum_seen_count, 2)
        self.assertEqual(cluster.momentum_labels, {"new", "rising"})

    def test_cluster_exposes_exact_duplicate_url_diagnostics(self):
        signals = [
            RawSignal("1", "Portable air purifier", "", "Reddit", "https://example.test/item", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Mirror", "https://example.test/item", "Facebook Ads"),
            RawSignal("3", "Portable air purifier", "", "Trends", "https://example.test/trend", "Facebook Ads"),
            RawSignal("4", "Portable air purifier", "", "Missing URL", "", "Facebook Ads"),
        ]

        cluster = build_evidence_clusters(signals)["portable air purifier"]

        self.assertEqual(cluster.unique_url_count, 2)
        self.assertEqual(cluster.duplicate_url_count, 1)

    def test_independent_corroboration_requires_distinct_normalized_urls(self):
        signals = [
            RawSignal("1", "Portable air purifier", "", "Reddit", "https://example.test/item?utm_source=feed", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Mirror", "https://example.test/item?utm_campaign=spring", "Facebook Ads"),
        ]

        cluster = build_evidence_clusters(annotate_signals(signals))["portable air purifier"]

        self.assertTrue(cluster.corroborated)
        self.assertFalse(cluster.independently_corroborated)

    def test_normalize_signal_url_removes_tracking_noise(self):
        self.assertEqual(
            normalize_signal_url(
                "https://example.test/item?utm_source=feed&id=7&fbclid=abc#comments"
            ),
            "https://example.test/item?id=7",
        )

    def test_cluster_exposes_normalized_duplicate_url_diagnostics(self):
        signals = [
            RawSignal("1", "Portable air purifier", "", "Reddit", "https://example.test/item?utm_source=feed", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Mirror", "https://example.test/item?utm_campaign=spring", "Facebook Ads"),
        ]

        cluster = build_evidence_clusters(signals)["portable air purifier"]

        self.assertEqual(cluster.duplicate_url_count, 0)
        self.assertEqual(cluster.normalized_duplicate_url_count, 1)

    def test_cluster_exposes_read_only_freshness_diagnostics(self):
        signals = [
            RawSignal(
                "1", "Portable air purifier", "", "Reddit", "u/1", "Facebook Ads",
                engagement_velocity={
                    "first_seen": "2026-01-03",
                    "last_seen": "2026-01-10",
                    "seen_count": 2,
                },
            ),
            RawSignal(
                "2", "Portable air purifier", "", "Trends", "u/2", "Facebook Ads",
                engagement_velocity={
                    "first_seen": "2026-01-05",
                    "last_seen": "2026-01-12",
                    "seen_count": 4,
                },
            ),
        ]

        cluster = build_evidence_clusters(signals)["portable air purifier"]

        self.assertEqual(cluster.observation_count, 4)
        self.assertEqual(cluster.first_seen, "2026-01-03")
        self.assertEqual(cluster.last_seen, "2026-01-12")
        self.assertEqual(cluster.observation_span_days, 9)
        self.assertTrue(cluster.persistent)

    def test_cluster_ignores_malformed_freshness_dates(self):
        signal = RawSignal(
            "1", "Portable air purifier", "", "Reddit", "u/1", "Facebook Ads",
            engagement_velocity={"first_seen": "not-a-date", "last_seen": None},
        )

        cluster = build_evidence_clusters([signal])["portable air purifier"]

        self.assertEqual(cluster.first_seen, "")
        self.assertEqual(cluster.last_seen, "")
        self.assertEqual(cluster.observation_span_days, 0)
        self.assertFalse(cluster.persistent)

    def test_cluster_identifies_validation_evidence_without_gating(self):
        signal = RawSignal(
            "1", "Portable air purifier", "", "Google Trends", "u/1", "Facebook Ads",
            source_role="demand_signal",
        )

        cluster = build_evidence_clusters(annotate_signals([signal]))[
            "portable air purifier"
        ]

        self.assertTrue(cluster.has_validation_evidence)
        self.assertEqual(cluster.validation_evidence_types, {"demand"})
        self.assertFalse(cluster.discovery_only)
        self.assertFalse(cluster.has_complete_validation_evidence)
        self.assertEqual(cluster.validation_status, "partial")

    def test_cluster_with_demand_and_saturation_is_fully_validated(self):
        signals = [
            RawSignal("1", "Portable air purifier", "", "Google Trends", "u/1", "Facebook Ads", source_role="demand_signal"),
            RawSignal("2", "Portable air purifier", "", "Meta", "u/2", "Facebook Ads", source_role="saturation_check"),
        ]

        cluster = build_evidence_clusters(annotate_signals(signals))[
            "portable air purifier"
        ]

        self.assertTrue(cluster.has_complete_validation_evidence)
        self.assertEqual(cluster.validation_status, "complete")

    def test_radar_reports_fully_validated_topic(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)
        signals = annotate_signals([
            RawSignal("1", "Portable air purifier", "", "Google Trends", "u/1", "Facebook Ads", source_role="demand_signal"),
            RawSignal("2", "Portable air purifier", "", "Meta", "u/2", "Facebook Ads", source_role="saturation_check"),
        ])

        summary, _, complete_topics, source_counts = radar.log_evidence_summary(signals)

        self.assertEqual(summary["complete_validation_cluster_count"], 1)
        self.assertEqual(complete_topics, ["portable air purifier"])
        self.assertEqual(source_counts, {"portable air purifier": 2})

    def test_radar_orders_multiple_corroborated_topics_deterministically(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)
        signals = annotate_signals([
            RawSignal("1", "Zebra filter", "", "Reddit", "u/1", "Facebook Ads"),
            RawSignal("2", "Zebra filter", "", "Trends", "u/2", "Facebook Ads"),
            RawSignal("3", "Apple filter", "", "Reddit", "u/3", "Facebook Ads"),
            RawSignal("4", "Apple filter", "", "Trends", "u/4", "Facebook Ads"),
        ])

        _, topics, _, source_counts = radar.log_evidence_summary(signals)

        self.assertEqual(topics, ["apple filter", "zebra filter"])
        self.assertEqual(source_counts, {"apple filter": 2, "zebra filter": 2})

    def test_cluster_without_validation_evidence_is_discovery_only(self):
        signal = RawSignal("1", "Portable air purifier", "", "Reddit", "u/1", "Facebook Ads")

        cluster = build_evidence_clusters(annotate_signals([signal]))[
            "portable air purifier"
        ]

        self.assertTrue(cluster.discovery_only)
        self.assertEqual(cluster.validation_status, "discovery_only")

    def test_cluster_can_report_explicit_negative_evidence(self):
        signal = RawSignal(
            "1", "Portable air purifier", "", "Review", "u/1", "Facebook Ads",
            metadata={"evidence_type": "negative"},
        )

        cluster = build_evidence_clusters([signal])["portable air purifier"]

        self.assertTrue(cluster.has_negative_evidence)

    def test_radar_report_includes_read_only_evidence_summary(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)

        report = radar.run()

        self.assertEqual(report.evidence_summary["cluster_count"], 5)
        self.assertEqual(report.evidence_summary["validated_signal_count"], 0)
        self.assertEqual(
            report.to_dict()["evidence_summary"], report.evidence_summary
        )
        self.assertEqual(report.corroborated_topics, [])
        self.assertEqual(report.complete_validation_topics, [])
        self.assertEqual(
            report.to_dict()["complete_validation_topics"],
            report.complete_validation_topics,
        )

    def test_radar_evidence_summary_names_corroborated_topics(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)
        signals = annotate_signals([
            RawSignal("1", "Portable air purifier", "", "Reddit", "u/1", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Google Trends", "u/2", "Facebook Ads"),
        ])

        summary, topics, complete_topics, source_counts = radar.log_evidence_summary(signals)

        self.assertEqual(summary["corroborated_cluster_count"], 1)
        self.assertEqual(topics, ["portable air purifier"])
        self.assertEqual(complete_topics, [])
        self.assertEqual(source_counts, {"portable air purifier": 2})

    def test_radar_evidence_summary_counts_duplicate_urls(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)
        signals = [
            RawSignal("1", "Portable air purifier", "", "Reddit", "https://example.test/item", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Mirror", "https://example.test/item", "Facebook Ads"),
        ]

        summary, _, _, _ = radar.log_evidence_summary(signals)

        self.assertEqual(summary["duplicate_url_count"], 1)

    def test_radar_evidence_summary_counts_normalized_duplicate_urls(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)
        signals = [
            RawSignal("1", "Portable air purifier", "", "Reddit", "https://example.test/item?utm_source=feed", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Mirror", "https://example.test/item?utm_campaign=spring", "Facebook Ads"),
        ]

        summary, _, _, _ = radar.log_evidence_summary(signals)

        self.assertEqual(summary["normalized_duplicate_url_count"], 1)

    def test_radar_summary_separates_source_and_url_corroboration(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)
        signals = [
            RawSignal("1", "Portable air purifier", "", "Reddit", "https://example.test/item", "Facebook Ads"),
            RawSignal("2", "Portable air purifier", "", "Mirror", "https://example.test/item", "Facebook Ads"),
        ]

        summary, _, _, _ = radar.log_evidence_summary(signals)

        self.assertEqual(summary["corroborated_cluster_count"], 1)
        self.assertEqual(summary["independently_corroborated_cluster_count"], 0)

    def test_radar_summary_counts_clusters_seen_across_days(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)
        signals = [
            RawSignal(
                "1", "Persistent topic", "", "Reddit", "https://example.test/1", "Facebook Ads",
                engagement_velocity={"first_seen": "2026-01-01", "last_seen": "2026-01-03"},
            ),
            RawSignal(
                "2", "One day topic", "", "Trends", "https://example.test/2", "Facebook Ads",
                engagement_velocity={"first_seen": "2026-01-03", "last_seen": "2026-01-03"},
            ),
        ]

        summary, _, _, _ = radar.log_evidence_summary(signals)

        self.assertEqual(summary["persistent_cluster_count"], 1)

    def test_empty_evidence_summary_is_stable(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)

        summary, topics, complete_topics, source_counts = radar.log_evidence_summary([])

        self.assertEqual(summary["cluster_count"], 0)
        self.assertEqual(summary["validated_signal_count"], 0)
        self.assertEqual(summary["complete_validation_cluster_count"], 0)
        self.assertEqual(summary["discovery_only_status_count"], 0)
        self.assertEqual(topics, [])
        self.assertEqual(complete_topics, [])
        self.assertEqual(source_counts, {})

    def test_report_counts_validation_statuses(self):
        radar = OpportunityRadar(dry_run=True, mock_mode=True)
        signals = annotate_signals([
            RawSignal("1", "Demand only", "", "Trends", "u/1", "Facebook Ads", source_role="demand_signal"),
            RawSignal("2", "Saturation only", "", "Meta", "u/2", "Facebook Ads", source_role="saturation_check"),
            RawSignal("3", "Discovery only", "", "Reddit", "u/3", "Facebook Ads"),
        ])

        summary, _, _, _ = radar.log_evidence_summary(signals)

        self.assertEqual(summary["partial_validation_status_count"], 2)
        self.assertEqual(summary["discovery_only_status_count"], 1)

    def test_validation_gate_classifies_discovery_partial_and_complete(self):
        signals = annotate_signals([
            RawSignal("1", "Discovery topic", "", "Reddit", "u/1", "Facebook Ads"),
            RawSignal("2", "Demand topic", "", "Trends", "u/2", "Facebook Ads", source_role="demand_signal"),
            RawSignal("3", "Complete topic", "", "Trends", "u/3", "Facebook Ads", source_role="demand_signal"),
            RawSignal("4", "Complete topic", "", "Meta", "u/4", "Facebook Ads", source_role="saturation_check"),
        ])

        gates = classify_validation_gates(build_evidence_clusters(signals).values())

        self.assertEqual(gates, {
            "complete topic": GATE_VALIDATION_CANDIDATE,
            "demand topic": GATE_NEEDS_VALIDATION,
            "discovery topic": GATE_DISCOVERY,
        })

    def test_validation_gate_does_not_require_corroboration(self):
        signal = RawSignal(
            "1", "Complete topic", "", "One source", "u/1", "Facebook Ads",
            metadata={"source_name": "shared source"},
            source_role="demand_signal",
        )
        signal_two = RawSignal(
            "2", "Complete topic", "", "Same source", "u/2", "Facebook Ads",
            metadata={"source_name": "shared source"},
            source_role="saturation_check",
        )

        cluster = build_evidence_clusters(annotate_signals([signal, signal_two]))[
            "complete topic"
        ]

        self.assertFalse(cluster.corroborated)
        self.assertEqual(classify_validation_gates([cluster])["complete topic"], GATE_VALIDATION_CANDIDATE)
