"""Collect fast-moving open-source project signals from GitHub.

The public trending page is the primary source; repository search provides a
fallback when the page is unavailable so the AI/Tech track remains useful.
"""

import requests
from http import HTTPStatus
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from typing import List
from config.constants import BROWSER_USER_AGENT, ISO_DATE_FORMAT, TRACK_LABEL_AI_TECH
from src.scrapers.base import BaseScraper, logger
from src.models import RawSignal


class GitHubTrendingScraper(BaseScraper):
    TRENDING_URL = "https://github.com/trending?since=daily"
    SEARCH_API_URL = "https://api.github.com/search/repositories"
    REPOSITORY_URL_TEMPLATE = "https://github.com/{repo_path}"
    DEFAULT_LIMIT = 10
    REQUEST_TIMEOUT_SECONDS = 8
    SEARCH_LOOKBACK_DAYS = 7
    SEARCH_MIN_STARS = 50
    HTML_PARSER = "html.parser"
    TRENDING_ROW_TAG = "article"
    TRENDING_ROW_CLASS = "Box-row"
    STARS_TODAY_CLASS = "d-inline-block float-sm-right"
    SOURCE_TRENDING = "GitHub Trending"
    SOURCE_API_SEARCH = "GitHub API Search"
    DEFAULT_HEADERS = {"User-Agent": BROWSER_USER_AGENT}

    def __init__(self, limit: int = DEFAULT_LIMIT, track: str = TRACK_LABEL_AI_TECH):
        super().__init__(name="GitHubTrending", track=track)
        self.limit = limit

    def fetch_signals(self) -> List[RawSignal]:
        signals = self._scrape_trending_page()
        if not signals:
            signals = self._fetch_from_search_api()
        return signals[:self.limit]

    def _scrape_trending_page(self) -> List[RawSignal]:
        signals: List[RawSignal] = []
        try:
            resp = requests.get(self.TRENDING_URL, headers=self.DEFAULT_HEADERS, timeout=self.REQUEST_TIMEOUT_SECONDS)
            if resp.status_code != HTTPStatus.OK:
                logger.warning(f"GitHub Trending returned HTTP {resp.status_code}")
                return []

            soup = BeautifulSoup(resp.text, self.HTML_PARSER)
            rows = soup.find_all(self.TRENDING_ROW_TAG, class_=self.TRENDING_ROW_CLASS)

            for row in rows:
                h2 = row.find("h2")
                if not h2:
                    continue
                a = h2.find("a")
                if not a:
                    continue
                repo_path = a.get("href", "").strip().strip("/")
                repo_url = self.REPOSITORY_URL_TEMPLATE.format(repo_path=repo_path)
                repo_name = repo_path.split("/")[-1] if "/" in repo_path else repo_path

                p = row.find("p")
                desc = p.text.strip() if p else "No description provided."

                # Stars today
                stars_today = ""
                span_stars = row.find("span", class_=self.STARS_TODAY_CLASS)
                if span_stars:
                    stars_today = span_stars.text.strip()

                body = f"GitHub Trending Repo: {repo_path}. {desc} ({stars_today})".strip()
                signals.append(
                    RawSignal(
                        id=f"gh_{repo_path.replace('/', '_')}",
                        title=f"Trending GitHub: {repo_name}",
                        body=body,
                        source=self.SOURCE_TRENDING,
                        url=repo_url,
                        track=self.track,
                        metadata={
                            "repo_path": repo_path,
                            "stars_today": stars_today
                        }
                    )
                )
        except Exception as e:
            logger.warning(f"GitHub Trending scraping failed: {e}")

        return signals

    def _fetch_from_search_api(self) -> List[RawSignal]:
        signals: List[RawSignal] = []
        try:
            # Query repos created in last 7 days sorted by stars
            date_since = (datetime.utcnow() - timedelta(days=self.SEARCH_LOOKBACK_DAYS)).strftime(ISO_DATE_FORMAT)
            url = f"{self.SEARCH_API_URL}?q=created:>{date_since}+stars:>{self.SEARCH_MIN_STARS}&sort=stars&order=desc&per_page={self.limit}"
            resp = requests.get(url, headers=self.DEFAULT_HEADERS, timeout=self.REQUEST_TIMEOUT_SECONDS)
            if resp.status_code != HTTPStatus.OK:
                return []
            items = resp.json().get("items", [])
            for item in items:
                name = item.get("name", "")
                full_name = item.get("full_name", "")
                html_url = item.get("html_url", "")
                desc = item.get("description") or "No description"
                stars = item.get("stargazers_count", 0)

                signals.append(
                    RawSignal(
                        id=f"gh_api_{name}",
                        title=f"Trending GitHub: {name}",
                        body=f"{desc} (Stars: {stars})",
                        source=self.SOURCE_API_SEARCH,
                        url=html_url,
                        track=self.track,
                        metadata={"stars": stars, "full_name": full_name}
                    )
                )
        except Exception as e:
            logger.warning(f"GitHub API fallback failed: {e}")
        return signals
