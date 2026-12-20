import unittest

from src.evidence import annotate_signals
from src.models import RawSignal


class EvidenceAnnotationTests(unittest.TestCase):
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
