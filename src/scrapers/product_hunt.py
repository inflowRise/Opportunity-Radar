"""Collect new product-launch signals from Product Hunt's public feed."""

import hashlib
import xml.etree.ElementTree as ET
import requests
from http import HTTPStatus
from typing import List
from config.constants import BROWSER_USER_AGENT, TRACK_LABEL_AI_TECH
from src.scrapers.base import BaseScraper, logger
from src.models import RawSignal


class ProductHuntScraper(BaseScraper):
    """
    Scrapes Product Hunt trending product launches via public Atom/RSS feed.
    Zero-cost, zero API key required.
    """
    FEED_URL = "https://www.producthunt.com/feed"
    HOME_URL = "https://www.producthunt.com"
    ATOM_NAMESPACE = "{http://www.w3.org/2005/Atom}"
    DEFAULT_LIMIT = 12
    REQUEST_TIMEOUT_SECONDS = 10
    MAX_DESCRIPTION_CHARS = 800
    # Stable across runs/processes (unlike hash(), which is randomized
    # per process and would fill the signal cache with one-off IDs).
    SIGNAL_ID_HASH_CHARS = 12
    SIGNAL_ID_PREFIX = "ph_"
    FALLBACK_DESCRIPTION = "Product Hunt new product release."
    SOURCE_FEED = "Product Hunt Feed"
    SOURCE_RSS = "Product Hunt RSS"
    DEFAULT_HEADERS = {"User-Agent": BROWSER_USER_AGENT}

    def __init__(self, limit: int = DEFAULT_LIMIT, track: str = TRACK_LABEL_AI_TECH):
        super().__init__(name="ProductHunt", track=track)
        self.limit = limit

    @classmethod
    def signal_id(cls, title: str, link: str) -> str:
        """Deterministic ID from the launch identity, not feed position."""
        identity = f"{title.strip().lower()}|{link.strip().lower()}"
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        return f"{cls.SIGNAL_ID_PREFIX}{digest[: cls.SIGNAL_ID_HASH_CHARS]}"

    def fetch_signals(self) -> List[RawSignal]:
        signals: List[RawSignal] = []

        try:
            resp = requests.get(self.FEED_URL, headers=self.DEFAULT_HEADERS, timeout=self.REQUEST_TIMEOUT_SECONDS)
            if resp.status_code != HTTPStatus.OK:
                logger.warning(f"Product Hunt feed returned HTTP {resp.status_code}")
                return []

            root = ET.fromstring(resp.content)
            atom_ns = self.ATOM_NAMESPACE

            # Check Atom format (<entry>)
            entries = root.findall(f"{atom_ns}entry")
            if entries:
                for entry in entries[:self.limit]:
                    title_elem = entry.find(f"{atom_ns}title")
                    title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""

                    link_elem = entry.find(f"{atom_ns}link")
                    link = link_elem.attrib.get("href", "") if link_elem is not None else ""

                    content_elem = entry.find(f"{atom_ns}content") or entry.find(f"{atom_ns}summary")
                    desc = content_elem.text.strip() if content_elem is not None and content_elem.text else ""

                    clean_desc = desc[: self.MAX_DESCRIPTION_CHARS] if desc else self.FALLBACK_DESCRIPTION

                    signals.append(
                        RawSignal(
                            id=self.signal_id(title, link),
                            title=f"PH Launch: {title}",
                            body=clean_desc,
                            source=self.SOURCE_FEED,
                            url=link or self.HOME_URL,
                            track=self.track,
                            metadata={"feed_title": title}
                        )
                    )
                return signals

            # Check RSS 2.0 format (<item>)
            channel = root.find("channel")
            items = channel.findall("item") if channel is not None else root.findall(".//item")
            for item in items[:self.limit]:
                title_elem = item.find("title")
                link_elem = item.find("link")
                desc_elem = item.find("description")

                title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""
                link = link_elem.text.strip() if link_elem is not None and link_elem.text else ""
                desc = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else ""

                signals.append(
                    RawSignal(
                        id=self.signal_id(title, link),
                        title=f"PH Launch: {title}",
                        body=desc[: self.MAX_DESCRIPTION_CHARS],
                        source=self.SOURCE_RSS,
                        url=link,
                        track=self.track,
                        metadata={"feed_title": title}
                    )
                )

        except Exception as e:
            logger.warning(f"Failed to fetch or parse Product Hunt feed: {e}")

        return signals
