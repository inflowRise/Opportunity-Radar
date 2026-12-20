import unittest
from unittest.mock import Mock, patch

import requests

from config.constants import SOURCE_ROLE_PAIN_DISCOVERY
from src.scrapers.reddit import RedditScraper


RSS_FEED = b"""<feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>t3_abc123</id><title>Best creative testing structure</title>
<link rel="self" href="https://www.reddit.com/feed"/>
<link rel="alternate" href="https://www.reddit.com/r/FacebookAds/comments/abc123/testing/"/>
<published>2026-01-01T10:00:00+00:00</published>
<content type="html">&lt;p&gt;Looking for &amp;amp; advice on CPM.&lt;/p&gt;</content>
</entry></feed>"""
JSON_FEED = {
    "data": {"children": [
        {"data": {
            "id": "abc123", "title": "Best creative testing structure",
            "selftext": "Looking for advice on CPM.",
            "permalink": "/r/FacebookAds/comments/abc123/testing/",
            "score": 15, "num_comments": 4, "upvote_ratio": 0.92,
            "created_utc": 1767261600,
        }},
    ]}
}


def response(status=200, content=b"", payload=None, headers=None):
    result = Mock(status_code=status, content=content, headers=headers or {})
    result.json.return_value = payload
    return result


class TestRedditScraperPriority(unittest.TestCase):
    def setUp(self):
        self.scraper = RedditScraper(subreddits=["FacebookAds"], limit_per_sub=2)

    @patch("src.scrapers.reddit.requests.post")
    @patch("src.scrapers.reddit.requests.get")
    def test_rss_primary_without_auth_or_invented_metrics(self, get, post):
        get.return_value = response(content=RSS_FEED)
        signals = self.scraper.fetch_signals()

        post.assert_not_called()
        get.assert_called_once()
        self.assertIn("hot/.rss", get.call_args.args[0])
        self.assertNotIn("auth", get.call_args.kwargs)
        signal, = signals
        self.assertEqual(signal.id, "reddit_FacebookAds_abc123")
        self.assertEqual(signal.source, "r/FacebookAds")
        self.assertEqual(signal.source_role, SOURCE_ROLE_PAIN_DISCOVERY)
        self.assertEqual(signal.body, "Looking for & advice on CPM.")
        self.assertEqual(signal.published_at, "2026-01-01T10:00:00+00:00")
        self.assertIn("buyer_intent", signal.intent_tags)
        self.assertEqual(signal.engagement_velocity, {})
        self.assertEqual(signal.metadata, {"subreddit": "FacebookAds", "feed": "rss"})

    @patch("src.scrapers.reddit.time.sleep")
    @patch("src.scrapers.reddit.requests.get")
    def test_json_fallback_preserves_identity_and_observed_metrics(self, get, sleep):
        get.side_effect = [response(status=403), response(payload=JSON_FEED)]
        signal, = self.scraper.fetch_signals()
        self.assertIn("hot/.rss", get.call_args_list[0].args[0])
        self.assertIn("hot.json", get.call_args_list[1].args[0])
        sleep.assert_called_once()
        self.assertEqual(signal.id, "reddit_FacebookAds_abc123")
        self.assertEqual(signal.url, "https://www.reddit.com/r/FacebookAds/comments/abc123/testing/")
        self.assertEqual(signal.engagement_velocity, {
            "score": 15, "num_comments": 4, "upvote_ratio": 0.92,
            "engagement_score": 23,
        })
        self.assertEqual(signal.metadata["feed"], "json")

    @patch("src.scrapers.reddit.time.sleep")
    @patch("src.scrapers.reddit.requests.get")
    def test_invalid_feed_and_partial_metrics(self, get, sleep):
        payload = {"data": {"children": [
            {"data": {"id": "abc123", "title": "Question", "score": 0,
                      "permalink": "/r/FacebookAds/comments/abc123/"}},
            {"data": {"id": "sticky", "title": "Pinned", "stickied": True}},
        ]}}
        get.side_effect = [response(content=b"invalid XML"), response(payload=payload)]
        signal, = self.scraper.fetch_signals()
        self.assertEqual(signal.engagement_velocity, {"score": 0})
        self.assertNotIn("num_comments", signal.metadata)

    @patch("src.scrapers.reddit.time.sleep")
    @patch("src.scrapers.reddit.requests.get")
    def test_network_failure_and_empty_feed_fall_back(self, get, sleep):
        for first in (requests.ConnectionError("offline"),
                      response(content=b'<feed xmlns="http://www.w3.org/2005/Atom"/>')):
            with self.subTest(first=first):
                get.side_effect = [first, response(payload=JSON_FEED)]
                self.assertEqual(len(self.scraper.fetch_signals()), 1)

    @patch("src.scrapers.reddit.requests.get")
    def test_retry_after_stops_collection(self, get):
        get.return_value = response(status=429, headers={"Retry-After": "60"})
        self.assertEqual(self.scraper.fetch_signals(), [])
        get.assert_called_once()

    @patch("src.scrapers.reddit.time.sleep")
    @patch("src.scrapers.reddit.requests.get")
    def test_both_sources_fail_without_aborting_other_subreddits(self, get, sleep):
        self.scraper.subreddits.append("PPC")
        get.side_effect = [
            response(status=500), response(status=403), response(content=RSS_FEED),
        ]
        signal, = self.scraper.fetch_signals()
        self.assertEqual(signal.source, "r/PPC")
        self.assertEqual(get.call_count, 3)


if __name__ == "__main__":
    unittest.main()
