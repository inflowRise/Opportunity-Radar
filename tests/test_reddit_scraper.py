import unittest
from unittest.mock import Mock, patch

from config.constants import SOURCE_ROLE_PAIN_DISCOVERY
from src.scrapers.reddit import RedditScraper


RSS_FEED = b"""<feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>t3_abc123</id><title>Best creative testing structure</title>
<link rel="self" href="https://www.reddit.com/feed"/>
<link rel="alternate" href="https://www.reddit.com/r/FacebookAds/comments/abc123/testing/"/>
<published>2026-01-01T10:00:00+00:00</published>
<content type="html">&lt;p&gt;Looking for &amp;amp; advice on CPM.&lt;/p&gt;</content>
</entry></feed>"""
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

    @patch("src.scrapers.reddit.requests.get")
    def test_retry_after_stops_collection(self, get):
        get.return_value = response(status=429, headers={"Retry-After": "60"})
        self.assertEqual(self.scraper.fetch_signals(), [])
        get.assert_called_once()


if __name__ == "__main__":
    unittest.main()
