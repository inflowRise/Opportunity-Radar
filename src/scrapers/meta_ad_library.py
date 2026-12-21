"""Use Meta's Ad Library as supporting saturation evidence.

The API is not treated as a demand or profitability source.  Missing,
failed, or geographically incomplete API measurements remain available as
manual-research links but are marked so the scoring pipeline can exclude
them from measured opportunity scoring.
"""

import urllib.parse
from dataclasses import dataclass
from enum import Enum
from http import HTTPStatus
from typing import Any, Dict, List, Optional, Tuple

import requests

from config.constants import (
    DEFAULT_COUNTRY_CODE,
    DEFAULT_META_AD_LIBRARY_SEED_KEYWORDS,
    META_API_MEASURED_METADATA_KEY,
    SOURCE_ROLE_SATURATION_CHECK,
    TRACK_LABEL_FACEBOOK_ADS,
)
from config.settings import settings
from src.models import RawSignal
from src.scrapers.base import BaseScraper, logger


class MetaApiStatus(str, Enum):
    MISSING_CREDENTIALS = "missing_credentials"
    SUCCESS_RESULTS = "success_results"
    SUCCESS_ZERO = "success_zero"
    AUTHENTICATION_ERROR = "authentication_error"
    PERMISSION_ERROR = "permission_error"
    GEOGRAPHIC_COVERAGE_ERROR = "geographic_coverage_error"
    RATE_LIMITED = "rate_limited"
    NETWORK_TIMEOUT = "network_timeout"
    NETWORK_ERROR = "network_error"
    MALFORMED_RESPONSE = "malformed_response"
    API_ERROR = "api_error"


@dataclass
class MetaApiResult:
    status: MetaApiStatus
    data: Optional[Dict[str, Any]] = None
    error_code: Optional[int] = None

    @property
    def api_measured(self) -> bool:
        return self.status in (
            MetaApiStatus.SUCCESS_RESULTS,
            MetaApiStatus.SUCCESS_ZERO,
        )


class MetaAdLibraryChecker(BaseScraper):
    """
    Official Meta Ads Library API integration with public-link fallback.

    Successful API responses are measured signals. Failed or missing-token
    requests produce public-link-only records that must not be scored as
    advertising measurements.
    """

    DEFAULT_NICHES = list(DEFAULT_META_AD_LIBRARY_SEED_KEYWORDS)
    AD_LIBRARY_URL_TEMPLATE = (
        "https://www.facebook.com/ads/library/?"
        "active_status=active&ad_type=all&country={country}"
        "&q={encoded_query}&search_type=keyword_unordered"
    )
    ADS_ARCHIVE_URL_TEMPLATE = (
        "https://graph.facebook.com/{api_version}/ads_archive"
    )
    ADS_ARCHIVE_FIELDS = (
        "id,page_id,page_name,ad_creative_bodies,"
        "ad_creative_link_titles,ad_delivery_start_time,"
        "ad_delivery_stop_time,publisher_platforms"
    )
    ACTIVE_AD_STATUS = "ACTIVE"
    ALL_AD_TYPES = "ALL"
    ADS_ARCHIVE_RESULT_LIMIT = 25
    MAX_API_PAGES = 4
    MAX_API_ADS = 100
    SAMPLE_HOOK_LIMIT = 3
    MAX_SAMPLE_HOOK_CHARS = 140
    REQUEST_TIMEOUT_SECONDS = 10
    SOURCE_API = "Meta Ad Library API"
    SOURCE_PUBLIC = "Meta Ad Library Public"
    INTENT_TAGS = [SOURCE_ROLE_SATURATION_CHECK, "competitor_ads", "ad_library"]
    SIGNAL_ROLE = "supporting_saturation_competitor_research"
    PUBLIC_LINK_ONLY_STATUS = "public_link_only"
    MEASURED_API_RESULTS_STATUS = "measured_api_results"
    MEASURED_API_ZERO_STATUS = "measured_api_zero_results"
    DATA_QUALITY_MEASURED = "measured_api"
    DATA_QUALITY_PUBLIC_ONLY = "public_link_only"
    INVALID_OAUTH_ERROR_CODE = 190
    RATE_LIMIT_ERROR_CODE = 613
    GEOGRAPHIC_COVERAGE_WARNING = (
        "Meta's Ads Archive API does not return commercial ads that did not "
        "reach any EU location; only social issues, elections and politics "
        "ads are returned in that situation. This is not complete commercial "
        "advertising coverage for any country."
    )
    GEOGRAPHIC_ERROR_KEYWORDS = (
        "country",
        "region",
        "location",
        "geographic",
        "coverage",
    )
    PUBLIC_FAILURE_REASONS = {
        MetaApiStatus.MISSING_CREDENTIALS: (
            "the Meta access token is not configured"
        ),
        MetaApiStatus.AUTHENTICATION_ERROR: (
            "the Meta access token is invalid or expired"
        ),
        MetaApiStatus.PERMISSION_ERROR: (
            "the Meta access token lacks the required permissions"
        ),
        MetaApiStatus.GEOGRAPHIC_COVERAGE_ERROR: (
            "the configured country is unsupported or restricted"
        ),
        MetaApiStatus.RATE_LIMITED: "the Meta API rate limit was reached",
        MetaApiStatus.NETWORK_TIMEOUT: "the Meta API request timed out",
        MetaApiStatus.NETWORK_ERROR: "the Meta API network request failed",
        MetaApiStatus.MALFORMED_RESPONSE: (
            "Meta returned a malformed API response"
        ),
        MetaApiStatus.API_ERROR: "Meta returned an unexpected API error",
    }

    def __init__(
        self,
        seed_keywords: Optional[List[str]] = None,
        track: str = TRACK_LABEL_FACEBOOK_ADS,
        country: str = DEFAULT_COUNTRY_CODE,
        access_token: Optional[str] = None,
        api_version: Optional[str] = None,
    ):
        super().__init__(name="MetaAdLibrary", track=track)
        self.keywords = seed_keywords or self.DEFAULT_NICHES
        self.country = country
        self.access_token = access_token or settings.meta_access_token
        self.api_version = api_version or settings.meta_api_version

    @staticmethod
    def build_ad_library_url(
        keyword: str, country: str = DEFAULT_COUNTRY_CODE
    ) -> str:
        encoded_query = urllib.parse.quote_plus(keyword)
        return MetaAdLibraryChecker.AD_LIBRARY_URL_TEMPLATE.format(
            country=country,
            encoded_query=encoded_query,
        )

    def _query_ads_archive_api(self, keyword: str) -> MetaApiResult:
        """Query the official Ads Archive API with bounded cursor pagination."""
        if not self.access_token:
            return MetaApiResult(status=MetaApiStatus.MISSING_CREDENTIALS)

        endpoint = self.ADS_ARCHIVE_URL_TEMPLATE.format(
            api_version=self.api_version
        )
        ads: List[Dict[str, Any]] = []
        pages_fetched = 0
        pagination_truncated = False
        after: Optional[str] = None

        while pages_fetched < self.MAX_API_PAGES:
            params = {
                "access_token": self.access_token,
                "search_terms": keyword,
                "ad_reached_countries": f"['{self.country}']",
                "ad_active_status": self.ACTIVE_AD_STATUS,
                "ad_type": self.ALL_AD_TYPES,
                "fields": self.ADS_ARCHIVE_FIELDS,
                "limit": self.ADS_ARCHIVE_RESULT_LIMIT,
            }
            if after:
                params["after"] = after

            try:
                resp = requests.get(
                    endpoint,
                    params=params,
                    timeout=self.REQUEST_TIMEOUT_SECONDS,
                )
            except requests.Timeout:
                return MetaApiResult(status=MetaApiStatus.NETWORK_TIMEOUT)
            except requests.RequestException:
                return MetaApiResult(status=MetaApiStatus.NETWORK_ERROR)
            except Exception:
                logger.warning(
                    "Meta ads_archive API request failed with an unexpected "
                    "exception type."
                )
                return MetaApiResult(status=MetaApiStatus.API_ERROR)

            page_result = self._parse_page_response(resp)
            if not page_result.api_measured:
                return page_result

            payload = page_result.data or {}
            page_ads = payload.get("data", [])
            ads.extend(page_ads)
            pages_fetched += 1

            if len(ads) >= self.MAX_API_ADS:
                ads = ads[: self.MAX_API_ADS]
                try:
                    pagination_truncated = bool(
                        self._extract_after_cursor(payload)
                    )
                except ValueError:
                    return MetaApiResult(
                        status=MetaApiStatus.MALFORMED_RESPONSE
                    )
                break

            try:
                after = self._extract_after_cursor(payload)
            except ValueError:
                return MetaApiResult(status=MetaApiStatus.MALFORMED_RESPONSE)

            if not after or not page_ads:
                break

        if pages_fetched == self.MAX_API_PAGES and after:
            pagination_truncated = True

        summary = self._summarize_ads(
            ads=ads,
            pages_fetched=pages_fetched,
            pagination_truncated=pagination_truncated,
        )
        status = (
            MetaApiStatus.SUCCESS_RESULTS
            if ads
            else MetaApiStatus.SUCCESS_ZERO
        )
        return MetaApiResult(status=status, data=summary)

    def _parse_page_response(self, resp: requests.Response) -> MetaApiResult:
        """Parse a page response and classify API failures."""
        status_code = resp.status_code
        if status_code == HTTPStatus.OK:
            payload = self._read_json(resp)
            if payload is None:
                return MetaApiResult(status=MetaApiStatus.MALFORMED_RESPONSE)
            if not isinstance(payload, dict):
                return MetaApiResult(status=MetaApiStatus.MALFORMED_RESPONSE)

            if "error" in payload:
                error_code, message = self._extract_error(payload)
                failure_status = self._classify_error(
                    status_code,
                    error_code=error_code,
                    message=message,
                )
                return MetaApiResult(
                    status=failure_status,
                    error_code=error_code,
                )

            data = payload.get("data")
            if not isinstance(data, list) or any(
                not isinstance(ad, dict) for ad in data
            ):
                return MetaApiResult(status=MetaApiStatus.MALFORMED_RESPONSE)
            return MetaApiResult(
                status=MetaApiStatus.SUCCESS_RESULTS,
                data=payload,
            )

        if status_code in (
            HTTPStatus.UNAUTHORIZED,
            HTTPStatus.FORBIDDEN,
            HTTPStatus.TOO_MANY_REQUESTS,
        ):
            payload = self._read_json(resp)
            error_code, message = self._extract_error(payload)
            failure_status = self._classify_error(
                status_code,
                error_code=error_code,
                message=message,
            )
            return MetaApiResult(
                status=failure_status,
                error_code=error_code,
            )

        if status_code == HTTPStatus.BAD_REQUEST:
            payload = self._read_json(resp)
            if payload is None:
                return MetaApiResult(status=MetaApiStatus.MALFORMED_RESPONSE)
            error_code, message = self._extract_error(payload)
            failure_status = self._classify_error(
                status_code,
                error_code=error_code,
                message=message,
            )
            return MetaApiResult(
                status=failure_status,
                error_code=error_code,
            )

        return MetaApiResult(status=MetaApiStatus.API_ERROR)

    @staticmethod
    def _read_json(resp: requests.Response) -> Optional[Dict[str, Any]]:
        try:
            payload = resp.json()
        except (TypeError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def _extract_error(
        payload: Optional[Dict[str, Any]],
    ) -> Tuple[Optional[int], str]:
        if not payload:
            return None, ""
        error = payload.get("error")
        if not isinstance(error, dict):
            return None, ""
        code = error.get("code")
        try:
            error_code = int(code) if code is not None else None
        except (TypeError, ValueError):
            error_code = None
        message = error.get("message")
        return error_code, message if isinstance(message, str) else ""

    def _classify_error(
        self,
        status_code: int,
        error_code: Optional[int],
        message: str,
    ) -> MetaApiStatus:
        if status_code == HTTPStatus.UNAUTHORIZED or (
            error_code == self.INVALID_OAUTH_ERROR_CODE
        ):
            return MetaApiStatus.AUTHENTICATION_ERROR
        if status_code == HTTPStatus.TOO_MANY_REQUESTS or (
            error_code == self.RATE_LIMIT_ERROR_CODE
        ):
            return MetaApiStatus.RATE_LIMITED
        if status_code in (
            HTTPStatus.BAD_REQUEST,
            HTTPStatus.FORBIDDEN,
        ) and any(
            keyword in message.lower()
            for keyword in self.GEOGRAPHIC_ERROR_KEYWORDS
        ):
            return MetaApiStatus.GEOGRAPHIC_COVERAGE_ERROR
        if status_code == HTTPStatus.FORBIDDEN:
            return MetaApiStatus.PERMISSION_ERROR
        return MetaApiStatus.API_ERROR

    @staticmethod
    def _extract_after_cursor(payload: Dict[str, Any]) -> Optional[str]:
        paging = payload.get("paging")
        if paging is None:
            return None
        if not isinstance(paging, dict):
            raise ValueError("paging must be an object")
        cursors = paging.get("cursors")
        if cursors is None:
            return None
        if not isinstance(cursors, dict):
            raise ValueError("paging.cursors must be an object")
        after = cursors.get("after")
        if after is None:
            return None
        if not isinstance(after, str) or not after:
            raise ValueError("paging.cursors.after must be a non-empty string")
        return after

    def _summarize_ads(
        self,
        ads: List[Dict[str, Any]],
        pages_fetched: int,
        pagination_truncated: bool,
    ) -> Dict[str, Any]:
        normalized_ads: List[Dict[str, Any]] = []
        advertiser_names = set()
        advertiser_ids = set()
        advertiser_keys = set()
        creative_variations = set()
        sample_hooks: List[str] = []
        ad_ids: List[str] = []
        delivery_dates: List[Dict[str, Optional[str]]] = []
        publisher_platforms = set()

        for ad in ads:
            page_id = self._as_optional_string(ad.get("page_id"))
            page_name = self._as_optional_string(ad.get("page_name"))
            ad_id = self._as_optional_string(ad.get("id"))
            creative_text = self._normalize_text_list(
                ad.get("ad_creative_bodies")
            )
            creative_titles = self._normalize_text_list(
                ad.get("ad_creative_link_titles")
            )
            platforms = self._normalize_text_list(
                ad.get("publisher_platforms")
            )
            delivery_start = self._as_optional_string(
                ad.get("ad_delivery_start_time")
            )
            delivery_stop = self._as_optional_string(
                ad.get("ad_delivery_stop_time")
            )

            if page_name:
                advertiser_names.add(page_name)
            if page_id:
                advertiser_ids.add(page_id)
            if page_id:
                advertiser_keys.add(("page_id", page_id))
            elif page_name:
                advertiser_keys.add(("page_name", page_name))
            if ad_id:
                ad_ids.append(ad_id)
            creative_variations.update(creative_text)
            creative_variations.update(creative_titles)
            publisher_platforms.update(platforms)

            if creative_text:
                sample_hooks.append(
                    creative_text[0][: self.MAX_SAMPLE_HOOK_CHARS].replace(
                        "\n", " "
                    )
                )

            delivery_dates.append(
                {
                    "ad_id": ad_id,
                    "start": delivery_start,
                    "stop": delivery_stop,
                }
            )
            normalized_ads.append(
                {
                    "ad_id": ad_id,
                    "page_id": page_id,
                    "page_name": page_name,
                    "creative_text": creative_text,
                    "creative_titles": creative_titles,
                    "delivery_start": delivery_start,
                    "delivery_stop": delivery_stop,
                    "publisher_platforms": platforms,
                }
            )

        return {
            "active_ads_sampled": len(ads),
            "unique_advertisers": len(advertiser_keys),
            "advertiser_names": sorted(advertiser_names),
            "advertiser_ids": sorted(advertiser_ids),
            "ad_ids": ad_ids,
            "sample_hooks": sample_hooks[: self.SAMPLE_HOOK_LIMIT],
            "creative_variation_count": len(creative_variations),
            "delivery_dates": delivery_dates,
            "publisher_platforms": sorted(publisher_platforms),
            "ads": normalized_ads,
            "api_pages_fetched": pages_fetched,
            "pagination_truncated": pagination_truncated,
            "api_result_limit": self.ADS_ARCHIVE_RESULT_LIMIT,
            "api_max_pages": self.MAX_API_PAGES,
            "api_max_ads": self.MAX_API_ADS,
        }

    @staticmethod
    def _normalize_text_list(value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, str)]

    @staticmethod
    def _as_optional_string(value: Any) -> Optional[str]:
        if value is None:
            return None
        return str(value)

    def fetch_signals(self) -> List[RawSignal]:
        signals: List[RawSignal] = []
        if not self.access_token:
            logger.warning(
                "MetaAdLibrary: META_ACCESS_TOKEN not configured; "
                "public Ad Library links will be manual-research only."
            )
        else:
            logger.info(
                "MetaAdLibrary: access token detected; using the official "
                "ads_archive API."
            )

        for keyword in self.keywords:
            ad_url = self.build_ad_library_url(keyword, country=self.country)
            signal_id = f"meta_adlib_{keyword.replace(' ', '_').lower()}"
            result = self._query_ads_archive_api(keyword)

            if result.api_measured:
                signal = self._build_api_signal(
                    keyword=keyword,
                    signal_id=signal_id,
                    ad_url=ad_url,
                    result=result,
                )
            else:
                logger.warning(
                    "MetaAdLibrary: API status %s for keyword '%s'; "
                    "returning a public-link-only record.",
                    result.status.value,
                    keyword,
                )
                signal = self._build_public_only_signal(
                    keyword=keyword,
                    signal_id=signal_id,
                    ad_url=ad_url,
                    result=result,
                )
            signals.append(signal)

        return signals

    def _build_api_signal(
        self,
        keyword: str,
        signal_id: str,
        ad_url: str,
        result: MetaApiResult,
    ) -> RawSignal:
        data = result.data or {}
        ads_count = data["active_ads_sampled"]
        advertisers = data["unique_advertisers"]
        hooks = data["sample_hooks"]
        if result.status == MetaApiStatus.SUCCESS_RESULTS:
            hooks_text = (
                " | ".join(hooks)
                if hooks
                else "No creative text returned."
            )
            body = (
                f"Meta Ad Library API ({self.country}): {ads_count} active "
                f"ads sampled across {advertisers} unique advertisers for "
                f"'{keyword}'. Sample hooks: {hooks_text}. "
                "This is a supporting saturation/competitor-research signal, "
                "not demand or profitability evidence."
            )
            measurement_status = self.MEASURED_API_RESULTS_STATUS
        else:
            body = (
                f"Meta Ad Library API ({self.country}) returned 0 active ads "
                f"for '{keyword}'. Zero results are not proof of low "
                "competition; this is a bounded API sample and geographic "
                "coverage limitations apply."
            )
            measurement_status = self.MEASURED_API_ZERO_STATUS

        body += f" Geographic limitation: {self.GEOGRAPHIC_COVERAGE_WARNING}"
        metadata = {
            "keyword": keyword,
            "ad_library_url": ad_url,
            "country": self.country,
            "api_status": result.status.value,
            "api_error_code": result.error_code,
            META_API_MEASURED_METADATA_KEY: True,
            "measurement_status": measurement_status,
            "data_quality": self.DATA_QUALITY_MEASURED,
            "signal_role": self.SIGNAL_ROLE,
            "geographic_coverage_warning": True,
            "coverage_limitations": [self.GEOGRAPHIC_COVERAGE_WARNING],
            **data,
        }
        return RawSignal(
            id=signal_id,
            title=f"Meta Ad Library Niche Check: '{keyword}'",
            body=body,
            source=self.SOURCE_API,
            url=ad_url,
            track=self.track,
            source_role=SOURCE_ROLE_SATURATION_CHECK,
            intent_tags=list(self.INTENT_TAGS),
            engagement_velocity={
                "active_ads_sampled": ads_count,
                "unique_advertisers": advertisers,
                "creative_variation_count": data[
                    "creative_variation_count"
                ],
                "publisher_platform_count": len(
                    data["publisher_platforms"]
                ),
                "api_backed": True,
                META_API_MEASURED_METADATA_KEY: True,
            },
            metadata=metadata,
        )

    def _build_public_only_signal(
        self,
        keyword: str,
        signal_id: str,
        ad_url: str,
        result: MetaApiResult,
    ) -> RawSignal:
        reason = self.PUBLIC_FAILURE_REASONS[result.status]
        body = (
            f"Meta Ad Library API is unavailable because {reason} for "
            f"'{keyword}'. Public Ad Library link is available for manual "
            "research only. This record is not measured API data and is "
            "excluded from niche scoring."
        )
        if result.status == MetaApiStatus.GEOGRAPHIC_COVERAGE_ERROR:
            body += f" Geographic limitation: {self.GEOGRAPHIC_COVERAGE_WARNING}"

        metadata = {
            "keyword": keyword,
            "ad_library_url": ad_url,
            "country": self.country,
            "api_status": result.status.value,
            "api_error_code": result.error_code,
            META_API_MEASURED_METADATA_KEY: False,
            "measurement_status": self.PUBLIC_LINK_ONLY_STATUS,
            "data_quality": self.DATA_QUALITY_PUBLIC_ONLY,
            "signal_role": self.SIGNAL_ROLE,
            "geographic_coverage_warning": True,
            "coverage_limitations": [self.GEOGRAPHIC_COVERAGE_WARNING],
        }
        return RawSignal(
            id=signal_id,
            title=f"Meta Ad Library Niche Check: '{keyword}'",
            body=body,
            source=self.SOURCE_PUBLIC,
            url=ad_url,
            track=self.track,
            source_role=SOURCE_ROLE_SATURATION_CHECK,
            intent_tags=list(self.INTENT_TAGS),
            engagement_velocity={
                "active_ads_sampled": None,
                "unique_advertisers": None,
                "api_backed": False,
                META_API_MEASURED_METADATA_KEY: False,
            },
            metadata=metadata,
        )
