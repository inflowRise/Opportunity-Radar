"""Collect AI and technology signals from Hacker News story feeds.

The collector combines general top stories with Show HN launches because the
two lists represent different discovery paths: broad attention and newly
released products.
"""

import requests
from http import HTTPStatus
from typing import List
from config.constants import TRACK_LABEL_AI_TECH
from src.scrapers.base import BaseScraper, logger
from src.models import RawSignal


class HackerNewsScraper(BaseScraper):
    TOP_STORIES_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
    SHOW_STORIES_URL = "https://hacker-news.firebaseio.com/v0/showstories.json"
    ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{item_id}.json"
    DISCUSSION_URL_TEMPLATE = "https://news.ycombinator.com/item?id={item_id}"
    DEFAULT_LIMIT = 15
    LIST_REQUEST_TIMEOUT_SECONDS = 8
    ITEM_REQUEST_TIMEOUT_SECONDS = 5
    STORY_SOURCE_COUNT = 2
    STORY_TYPE = "story"
    SOURCE_NAME = "Hacker News"

    def __init__(self, limit: int = DEFAULT_LIMIT, track: str = TRACK_LABEL_AI_TECH):
        super().__init__(name="HackerNews", track=track)
        self.limit = limit

    def fetch_signals(self) -> List[RawSignal]:
        signals: List[RawSignal] = []

        try:
            # We mix top stories and Show HN (new launches)
            top_ids = []
            try:
                r1 = requests.get(self.TOP_STORIES_URL, timeout=self.LIST_REQUEST_TIMEOUT_SECONDS)
                if r1.status_code == HTTPStatus.OK:
                    top_ids.extend(r1.json()[: self.limit // self.STORY_SOURCE_COUNT])
            except Exception as e:
                logger.warning(f"Failed to fetch HN top stories: {e}")

            try:
                r2 = requests.get(self.SHOW_STORIES_URL, timeout=self.LIST_REQUEST_TIMEOUT_SECONDS)
                if r2.status_code == HTTPStatus.OK:
                    top_ids.extend(r2.json()[: self.limit // self.STORY_SOURCE_COUNT])
            except Exception as e:
                logger.warning(f"Failed to fetch HN show stories: {e}")

            for item_id in top_ids[:self.limit]:
                try:
                    resp = requests.get(self.ITEM_URL.format(item_id=item_id), timeout=self.ITEM_REQUEST_TIMEOUT_SECONDS)
                    if resp.status_code != HTTPStatus.OK:
                        continue
                    data = resp.json()
                    if not data or data.get("type") != self.STORY_TYPE:
                        continue

                    title = data.get("title", "").strip()
                    discussion_url = self.DISCUSSION_URL_TEMPLATE.format(item_id=item_id)
                    url = data.get("url") or discussion_url
                    score = data.get("score", 0)
                    descendants = data.get("descendants", 0)

                    body = f"Hacker News story with {score} points and {descendants} comments. Discussion: {discussion_url}"

                    signals.append(
                        RawSignal(
                            id=f"hn_{item_id}",
                            title=title,
                            body=body,
                            source=self.SOURCE_NAME,
                            url=url,
                            track=self.track,
                            metadata={
                                "hn_score": score,
                                "comments": descendants,
                                "hn_discussion_url": discussion_url
                            }
                        )
                    )
                except Exception as e:
                    logger.debug(f"Error fetching HN item {item_id}: {e}")

        except Exception as e:
            logger.error(f"Error fetching Hacker News signals: {e}", exc_info=True)

        return signals
