"""Collect demand signals from Google Trends with a paid-to-free fallback.

SerpAPI is used when configured for richer data, while public RSS keeps the
source available at zero cost.  Rate limits and provider failures are handled
by falling back rather than making Google Trends a hard dependency.
"""

import json
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import List, Optional
import requests
from http import HTTPStatus

from config.constants import (
    CACHE_DIR_NAME,
    DEFAULT_COUNTRY_CODE,
    GOOGLE_TRENDS_USER_AGENT,
    ISO_DATE_FORMAT,
    JSON_INDENT_SPACES,
    SERPAPI_USAGE_FILENAME,
    SOURCE_ROLE_DEMAND_SIGNAL,
    TEXT_ENCODING,
    TRACK_LABEL_FACEBOOK_ADS,
)
from config.settings import settings
from src.scrapers.base import BaseScraper, logger
from src.models import RawSignal


class GoogleTrendsScraper(BaseScraper):
    """
    API-first Google Trends scraper:
    1. Uses SerpAPI Google Trends Trending Now API when SERPAPI_API_KEY is configured.
    2. Falls back cleanly to zero-cost Google Trends RSS feeds when unconfigured or rate-limited.
    """
    RSS_URLS = [
        "https://trends.google.com/trending/rss?geo={geo}",
        "https://trends.google.com/trends/trendingsearches/daily/rss?geo={geo}",
    ]
    SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"
    SERPAPI_ENGINE = "google_trends_trending_now"
    EXPLORE_URL_TEMPLATE = "https://trends.google.com/trends/explore?q={query}"
    TRENDS_RSS_NAMESPACE = "https://trends.google.com/trending/rss"
    DEFAULT_LIMIT = 15
    REQUEST_TIMEOUT_SECONDS = 10
    SOURCE_API = "Google Trends API"
    SOURCE_RSS = "Google Trends RSS"
    INTENT_TAGS = ["trending_demand", "search_spike"]
    TRAFFIC_FALLBACK = "N/A"
    DEFAULT_HEADERS = {"User-Agent": GOOGLE_TRENDS_USER_AGENT}

    def __init__(
        self,
        geo: str = DEFAULT_COUNTRY_CODE,
        track: str = TRACK_LABEL_FACEBOOK_ADS,
        limit: int = DEFAULT_LIMIT,
    ):
        super().__init__(name=f"GoogleTrends-{geo}", track=track)
        self.geo = geo
        self.limit = limit

    def _can_use_serpapi(self) -> bool:
        """Enforce daily SerpAPI search limit (default 5/day) using data/cache/serpapi_usage.json."""
        limit = settings.serpapi_daily_limit
        if limit <= 0:
            return False
        usage_file = settings.data_dir / CACHE_DIR_NAME / SERPAPI_USAGE_FILENAME
        today = datetime.utcnow().strftime(ISO_DATE_FORMAT)
        try:
            if usage_file.exists():
                data = json.loads(usage_file.read_text(encoding=TEXT_ENCODING))
                if data.get("date") == today and int(data.get("count", 0)) >= limit:
                    logger.warning(f"SerpAPI daily limit ({limit}/day) reached. Falling back to Google Trends RSS.")
                    return False
        except Exception:
            pass
        return True

    def _record_serpapi_usage(self) -> None:
        usage_file = settings.data_dir / CACHE_DIR_NAME / SERPAPI_USAGE_FILENAME
        usage_file.parent.mkdir(parents=True, exist_ok=True)
        today = datetime.utcnow().strftime(ISO_DATE_FORMAT)
        count = 1
        try:
            if usage_file.exists():
                data = json.loads(usage_file.read_text(encoding=TEXT_ENCODING))
                if data.get("date") == today:
                    count = int(data.get("count", 0)) + 1
            usage_file.write_text(json.dumps({"date": today, "count": count}, indent=JSON_INDENT_SPACES), encoding=TEXT_ENCODING)
        except Exception as e:
            logger.warning(f"Failed to record SerpAPI usage: {e}")

    def _fetch_serpapi_trends(self) -> Optional[List[RawSignal]]:
        if not settings.serpapi_api_key:
            return None
        if not self._can_use_serpapi():
            return None

        try:
            self._record_serpapi_usage()
            resp = requests.get(
                self.SERPAPI_SEARCH_URL,
                params={
                    "engine": self.SERPAPI_ENGINE,
                    "geo": self.geo,
                    "api_key": settings.serpapi_api_key,
                },
                timeout=self.REQUEST_TIMEOUT_SECONDS,
            )
            if resp.status_code != HTTPStatus.OK:
                logger.warning(f"SerpAPI Google Trends returned HTTP {resp.status_code}. Falling back to RSS.")
                return None

            data = resp.json()
            searches = data.get("trending_searches", [])[: self.limit]
            signals: List[RawSignal] = []
            for item in searches:
                query = (item.get("query") or "").strip()
                if not query:
                    continue
                traffic = item.get("search_volume") or self.TRAFFIC_FALLBACK
                increase_pct = item.get("increase_percentage")
                link = item.get("serpapi_google_trends_link") or self.EXPLORE_URL_TEMPLATE.format(query=query)
                body = f"Google Trends API (Geo: {self.geo}) - Search Volume: {traffic}."
                if increase_pct is not None:
                    body += f" Growth: +{increase_pct}%."

                signals.append(
                    RawSignal(
                        id=f"gtrends_{self.geo}_{query.replace(' ', '_').lower()}",
                        title=f"Trending Search: {query}",
                        body=body,
                        source=self.SOURCE_API,
                        url=link,
                        track=self.track,
                        source_role=SOURCE_ROLE_DEMAND_SIGNAL,
                        intent_tags=list(self.INTENT_TAGS),
                        engagement_velocity={
                            "approx_traffic": traffic,
                            "increase_percentage": increase_pct,
                            "geo": self.geo,
                            "api_backed": True,
                        },
                        metadata={
                            "approx_traffic": traffic,
                            "geo": self.geo,
                            "query": query,
                        },
                    )
                )
            return signals
        except Exception as e:
            logger.warning(f"SerpAPI Google Trends error: {e}. Falling back to RSS.")
            return None

    def fetch_signals(self) -> List[RawSignal]:
        # 1. API-first if SERPAPI_API_KEY is configured
        api_signals = self._fetch_serpapi_trends()
        if api_signals is not None:
            return api_signals

        # 2. Zero-cost RSS fallback
        signals: List[RawSignal] = []
        xml_content = None

        for url_tpl in self.RSS_URLS:
            url = url_tpl.format(geo=self.geo)
            try:
                resp = requests.get(url, headers=self.DEFAULT_HEADERS, timeout=self.REQUEST_TIMEOUT_SECONDS)
                if resp.status_code == HTTPStatus.OK and "<rss" in resp.text:
                    xml_content = resp.content
                    break
            except Exception as e:
                logger.warning(f"Failed to fetch Google Trends from {url}: {e}")

        if not xml_content:
            logger.warning("Could not fetch Google Trends RSS from any endpoint.")
            return []

        try:
            root = ET.fromstring(xml_content)
            channel = root.find("channel")
            if channel is None:
                return []

            ns = {"ht": self.TRENDS_RSS_NAMESPACE}

            count = 0
            for item in channel.findall("item"):
                if count >= self.limit:
                    break

                title_elem = item.find("title")
                title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""

                link_elem = item.find("link")
                link = (
                    link_elem.text.strip()
                    if link_elem is not None and link_elem.text
                    else self.EXPLORE_URL_TEMPLATE.format(query=title)
                )

                traffic_elem = item.find("ht:approx_traffic", ns)
                if traffic_elem is None:
                    traffic_elem = item.find(f"{{{self.TRENDS_RSS_NAMESPACE}}}approx_traffic")
                traffic = (
                    traffic_elem.text.strip()
                    if traffic_elem is not None and traffic_elem.text
                    else self.TRAFFIC_FALLBACK
                )

                desc_elem = item.find("description")
                desc = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else ""

                news_snippet = ""
                news_items = item.findall("ht:news_item", ns) or item.findall(f"{{{self.TRENDS_RSS_NAMESPACE}}}news_item")
                for news in news_items:
                    snippet_elem = news.find("ht:news_item_snippet", ns) or news.find(f"{{{self.TRENDS_RSS_NAMESPACE}}}news_item_snippet")
                    if snippet_elem is not None and snippet_elem.text:
                        news_snippet += f"News: {snippet_elem.text.strip()} "

                body = f"Google Trends (Geo: {self.geo}) - Search Volume: {traffic}. {desc} {news_snippet}".strip()

                signal_id = f"gtrends_{self.geo}_{title.replace(' ', '_').lower()}"
                signals.append(
                    RawSignal(
                        id=signal_id,
                        title=f"Trending Search: {title}",
                        body=body,
                        source=self.SOURCE_RSS,
                        url=link,
                        track=self.track,
                        source_role=SOURCE_ROLE_DEMAND_SIGNAL,
                        intent_tags=list(self.INTENT_TAGS),
                        engagement_velocity={
                            "approx_traffic": traffic,
                            "geo": self.geo,
                            "api_backed": False,
                        },
                        metadata={
                            "approx_traffic": traffic,
                            "geo": self.geo,
                            "query": title,
                        },
                    )
                )
                count += 1

        except Exception as e:
            logger.error(f"Failed to parse Google Trends XML: {e}", exc_info=True)

        return signals
