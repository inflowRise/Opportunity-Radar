import unittest

from config.constants import SOURCE_ROLE_SATURATION_CHECK
from src.scrapers.meta_ad_library import MetaAdLibraryChecker


class MetaAdLibraryCheckerTests(unittest.TestCase):
    def test_generates_public_ad_library_links(self):
        checker = MetaAdLibraryChecker(
            seed_keywords=["posture corrector", "sleep mouth tape"],
            country="GB",
        )

        signals = checker.run()

        self.assertEqual(len(signals), 2)
        first = signals[0]
        self.assertEqual(first.source, MetaAdLibraryChecker.SOURCE_PUBLIC)
        self.assertEqual(first.source_role, SOURCE_ROLE_SATURATION_CHECK)
        self.assertEqual(
            first.url,
            "https://www.facebook.com/ads/library/?"
            "active_status=active&ad_type=all&country=GB"
            "&q=posture+corrector&search_type=keyword_unordered",
        )
        self.assertEqual(first.metadata["country"], "GB")
        self.assertEqual(
            first.metadata["data_quality"],
            MetaAdLibraryChecker.DATA_QUALITY_PUBLIC_ONLY,
        )
        self.assertEqual(first.engagement_velocity, {})


if __name__ == "__main__":
    unittest.main()
