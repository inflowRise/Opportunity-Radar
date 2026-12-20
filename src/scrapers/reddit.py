import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from http import HTTPStatus
from typing import Any, Dict, List, Optional

import requests

from config.constants import BROWSER_USER_AGENT, SOURCE_ROLE_PAIN_DISCOVERY, TRACK_LABEL_FACEBOOK_ADS
from src.models import RawSignal
from src.scrapers.base import BaseScraper, logger


DEFAULT_INTENT_TAG = "community_discussion"
BUYER_PAIN_KEYWORDS = {
    "buyer_intent": ["recommend", "looking for", "best ", "worth it", "buy", "alternative", "switch from", "roas", "cpa", "scaling"],
    "pain_point": ["struggling", "problem", "issue", "broken", "hate", "annoying", "expensive", "burned", "fatigue", "ban", "rejected"],
    "ad_creative": ["hook", "ugc", "creative", "video ad", "ctr", "cpm", "winner", "winning product", "lander"],
}


def _extract_intent_tags(text: str) -> List[str]:
    lowered = text.lower()
    return [
        tag for tag, keywords in BUYER_PAIN_KEYWORDS.items()
        if any(keyword in lowered for keyword in keywords)
    ] or [DEFAULT_INTENT_TAG]


class _FeedTextParser(HTMLParser):
    """Extract readable text from Reddit's HTML-encoded Atom content."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _feed_text(content: str) -> str:
    parser = _FeedTextParser()
    parser.feed(content)
    parser.close()
    return " ".join(" ".join(parser.parts).split())


class RedditScraper(BaseScraper):
    """Read public Atom feeds first, with public JSON as a fallback. No OAuth."""

    PUBLIC_HOT_RSS_URL_TEMPLATE = "https://www.reddit.com/r/{subreddit}/hot/.rss?limit={limit}"
    PUBLIC_HOT_JSON_URL_TEMPLATE = "https://www.reddit.com/r/{subreddit}/hot.json?limit={limit}"
    PERMALINK_URL_TEMPLATE = "https://www.reddit.com{permalink}"
    ATOM_NAMESPACE = "http://www.w3.org/2005/Atom"
    POST_ID_PATTERN = re.compile(r"(?:^t3_|/comments/)([a-zA-Z0-9]+)")
    DEFAULT_LIMIT_PER_SUBREDDIT = 8
    REQUEST_TIMEOUT_SECONDS = 8
    MIN_REQUEST_INTERVAL_SECONDS = 2
    MAX_BODY_CHARS = 1200
    COMMENT_ENGAGEMENT_WEIGHT = 2
    DEFAULT_HEADERS = {"User-Agent": BROWSER_USER_AGENT}

    def __init__(
        self,
        subreddits: List[str],
        track: str = TRACK_LABEL_FACEBOOK_ADS,
        limit_per_sub: int = DEFAULT_LIMIT_PER_SUBREDDIT,
    ):
        super().__init__(name=f"Reddit-{','.join(subreddits)}", track=track)
        self.subreddits = subreddits
        self.limit = limit_per_sub
        self._last_request_at: Optional[float] = None

    def _request(self, url: str) -> requests.Response:
        if self._last_request_at is not None:
            elapsed = time.monotonic() - self._last_request_at
            delay = self.MIN_REQUEST_INTERVAL_SECONDS - elapsed
            if delay > 0:
                time.sleep(delay)
        self._last_request_at = time.monotonic()
        return requests.get(url, headers=self.DEFAULT_HEADERS, timeout=self.REQUEST_TIMEOUT_SECONDS)

    def _signal(
        self,
        sub: str,
        post_id: str,
        title: str,
        body: str,
        url: str,
        feed: str,
        metrics: Optional[Dict[str, Any]] = None,
        published_at: Optional[str] = None,
    ) -> Optional[RawSignal]:
        if not post_id or not title or not url:
            return None
        body = body[:self.MAX_BODY_CHARS]
        engagement = dict(metrics or {})
        if "score" in engagement and "num_comments" in engagement:
            engagement["engagement_score"] = (
                engagement["score"] + engagement["num_comments"] * self.COMMENT_ENGAGEMENT_WEIGHT
            )
        signal = RawSignal(
            id=f"reddit_{sub}_{post_id}",
            title=title,
            body=body,
            source=f"r/{sub}",
            url=url,
            track=self.track,
            source_role=SOURCE_ROLE_PAIN_DISCOVERY,
            intent_tags=_extract_intent_tags(f"{title} {body}"),
            engagement_velocity=engagement,
            metadata={"subreddit": sub, "feed": feed, **(metrics or {})},
        )
        if published_at:
            signal.published_at = published_at
        return signal

    def _parse_rss(self, sub: str, content: bytes) -> List[RawSignal]:
        root = ET.fromstring(content)
        ns = {"atom": self.ATOM_NAMESPACE}
        if root.tag != f"{{{self.ATOM_NAMESPACE}}}feed":
            raise ValueError("Expected an Atom feed")
        signals: List[RawSignal] = []
        for entry in root.findall("atom:entry", ns)[:self.limit]:
            title = entry.findtext("atom:title", default="", namespaces=ns).strip()
            raw_id = entry.findtext("atom:id", default="", namespaces=ns).strip()
            links = entry.findall("atom:link", ns)
            url = next(
                (link.get("href", "") for link in links if link.get("rel", "alternate") == "alternate"),
                "",
            )
            match = self.POST_ID_PATTERN.search(raw_id) or self.POST_ID_PATTERN.search(url)
            if not match:
                continue
            content_text = entry.findtext("atom:content", default="", namespaces=ns)
            published = entry.findtext("atom:published", default="", namespaces=ns).strip()
            signal = self._signal(
                sub, match.group(1), title, _feed_text(content_text), url, "rss",
                published_at=published or None,
            )
            if signal:
                signals.append(signal)
        return signals

    def _parse_json(self, sub: str, payload: dict) -> List[RawSignal]:
        signals: List[RawSignal] = []
        children = payload.get("data", {}).get("children", [])
        for item in children[:self.limit]:
            post = item.get("data", {})
            if post.get("stickied"):
                continue
            permalink = post.get("permalink") or ""
            url = self.PERMALINK_URL_TEMPLATE.format(permalink=permalink) if permalink.startswith("/") else ""
            metrics = {
                key: post[key] for key in ("score", "num_comments", "upvote_ratio")
                if isinstance(post.get(key), (int, float)) and not isinstance(post[key], bool)
            }
            created = post.get("created_utc")
            published = None
            if isinstance(created, (int, float)):
                try:
                    published = datetime.fromtimestamp(created, timezone.utc).isoformat()
                except (ValueError, OverflowError, OSError):
                    pass
            signal = self._signal(
                sub, post.get("id") or "", (post.get("title") or "").strip(),
                (post.get("selftext") or "").strip(), url, "json", metrics, published,
            )
            if signal:
                signals.append(signal)
        return signals

    def fetch_signals(self) -> List[RawSignal]:
        signals: List[RawSignal] = []
        for sub in self.subreddits:
            for feed, template in (
                ("rss", self.PUBLIC_HOT_RSS_URL_TEMPLATE),
                ("json", self.PUBLIC_HOT_JSON_URL_TEMPLATE),
            ):
                url = template.format(subreddit=sub, limit=self.limit)
                logger.info("Reddit r/%s trying public %s feed", sub, feed)
                try:
                    response = self._request(url)
                    if response.status_code != HTTPStatus.OK:
                        logger.warning("Reddit r/%s %s returned HTTP %s", sub, feed, response.status_code)
                        if response.status_code == HTTPStatus.TOO_MANY_REQUESTS and response.headers.get("Retry-After"):
                            logger.warning("Reddit requested a retry delay; stopping collection for this run")
                            return signals
                        continue
                    parsed = (
                        self._parse_rss(sub, response.content) if feed == "rss"
                        else self._parse_json(sub, response.json())
                    )
                    if parsed:
                        logger.info("Reddit r/%s %s returned %s signals", sub, feed, len(parsed))
                        signals.extend(parsed)
                        break
                    logger.info("Reddit r/%s %s returned no usable signals", sub, feed)
                except (requests.RequestException, ValueError, ET.ParseError, TypeError, AttributeError) as exc:
                    logger.warning("Reddit r/%s %s failed: %s", sub, feed, exc)
        return signals
