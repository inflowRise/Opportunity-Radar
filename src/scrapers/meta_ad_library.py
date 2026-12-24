"""Use Meta's public Ad Library links as supporting saturation research."""

import urllib.parse
from typing import List, Optional

from config.constants import (
    DEFAULT_COUNTRY_CODE,
    DEFAULT_META_AD_LIBRARY_SEED_KEYWORDS,
    SOURCE_ROLE_SATURATION_CHECK,
    TRACK_LABEL_FACEBOOK_ADS,
)
from src.models import RawSignal
from src.scrapers.base import BaseScraper, logger


class MetaAdLibraryChecker(BaseScraper):
    """Generates public Meta Ad Library search links for manual research."""

    DEFAULT_NICHES = list(DEFAULT_META_AD_LIBRARY_SEED_KEYWORDS)
    AD_LIBRARY_URL_TEMPLATE = (
        "https://www.facebook.com/ads/library/?"
        "active_status=active&ad_type=all&country={country}"
        "&q={encoded_query}&search_type=keyword_unordered"
    )
    SOURCE_PUBLIC = "Meta Ad Library Public"
    INTENT_TAGS = [SOURCE_ROLE_SATURATION_CHECK, "competitor_ads", "ad_library"]
    SIGNAL_ROLE = "supporting_saturation_competitor_research"
    DATA_QUALITY_PUBLIC_ONLY = "public_link_only"

    def __init__(
        self,
        seed_keywords: Optional[List[str]] = None,
        track: str = TRACK_LABEL_FACEBOOK_ADS,
        country: str = DEFAULT_COUNTRY_CODE,
    ):
        super().__init__(name="MetaAdLibrary", track=track)
        self.keywords = seed_keywords or self.DEFAULT_NICHES
        self.country = country

    @staticmethod
    def build_ad_library_url(
        keyword: str, country: str = DEFAULT_COUNTRY_CODE
    ) -> str:
        encoded_query = urllib.parse.quote_plus(keyword)
        return MetaAdLibraryChecker.AD_LIBRARY_URL_TEMPLATE.format(
            country=country,
            encoded_query=encoded_query,
        )

    def fetch_signals(self) -> List[RawSignal]:
        signals: List[RawSignal] = []
        logger.info(
            "MetaAdLibrary: generating public Ad Library links for %d keywords.",
            len(self.keywords),
        )

        for keyword in self.keywords:
            ad_url = self.build_ad_library_url(keyword, country=self.country)
            signal_id = f"meta_adlib_{keyword.replace(' ', '_').lower()}"
            signals.append(
                RawSignal(
                    id=signal_id,
                    title=f"Meta Ad Library Niche Check: '{keyword}'",
                    body=(
                        f"Public Meta Ad Library link for '{keyword}' "
                        f"({self.country}) for manual competitor and "
                        "saturation research."
                    ),
                    source=self.SOURCE_PUBLIC,
                    url=ad_url,
                    track=self.track,
                    source_role=SOURCE_ROLE_SATURATION_CHECK,
                    intent_tags=list(self.INTENT_TAGS),
                    engagement_velocity={},
                    metadata={
                        "keyword": keyword,
                        "ad_library_url": ad_url,
                        "country": self.country,
                        "data_quality": self.DATA_QUALITY_PUBLIC_ONLY,
                        "signal_role": self.SIGNAL_ROLE,
                    },
                )
            )

        return signals
