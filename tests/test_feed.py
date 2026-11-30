from __future__ import annotations

import json
from io import BytesIO
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils.safestring import SafeString

from blueskyfeed.feed import (
    BlueskyFeedResult,
    display_handle,
    fetch_author_feed,
    get_author_feed,
    render_richtext,
)

SAMPLE_AUTHOR = {
    "handle": "peterkmurphy.bsky.social",
    "displayName": "Peter Murphy",
    "avatar": "https://cdn.bsky.app/img/avatar/plain/did/example/avatar@jpeg",
}


def sample_feed_payload(**overrides):
    item = {
        "post": {
            "uri": "at://did:plc:abc/app.bsky.feed.post/3jztest",
            "author": SAMPLE_AUTHOR,
            "record": {
                "text": "Hello from Bluesky",
                "createdAt": "2024-06-15T12:00:00.000Z",
            },
        },
        **overrides,
    }
    return {"feed": [item]}


class BlueskyFeedTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @override_settings(
        BLUESKYFEED_HANDLE="",
        BLUESKYFEED_FEED_LIMIT=5,
        BLUESKYFEED_TIMEOUT=5,
        BLUESKYFEED_CACHE_SECONDS=300,
    )
    def test_empty_handle_returns_no_feed(self):
        result = get_author_feed()
        self.assertEqual(result.posts, [])
        self.assertEqual(result.profile_url, "")

    def test_display_handle_shortens_bsky_social(self):
        self.assertEqual(display_handle("peterkmurphy.bsky.social"), "@peterkmurphy")

    def test_render_richtext_linkifies_facets(self):
        text = "Visit example.com"
        facets = [
            {
                "index": {"byteStart": 6, "byteEnd": 17},
                "features": [
                    {
                        "$type": "app.bsky.richtext.facet#link",
                        "uri": "https://example.com",
                    }
                ],
            }
        ]
        html = render_richtext(text, facets)
        self.assertIsInstance(html, SafeString)
        self.assertIn('href="https://example.com"', html)

    def test_render_richtext_allows_https_case_insensitive(self):
        text = "Visit EXAMPLE.COM"
        facets = [
            {
                "index": {"byteStart": 6, "byteEnd": 17},
                "features": [
                    {
                        "$type": "app.bsky.richtext.facet#link",
                        "uri": "HTTPS://EXAMPLE.COM",
                    }
                ],
            }
        ]
        html = render_richtext(text, facets)
        self.assertIn('href="HTTPS://EXAMPLE.COM"', html)

    def test_render_richtext_rejects_javascript_uri(self):
        text = "Click here now"
        facets = [
            {
                "index": {"byteStart": 6, "byteEnd": 10},
                "features": [
                    {
                        "$type": "app.bsky.richtext.facet#link",
                        "uri": "javascript:alert(1)",
                    }
                ],
            }
        ]
        with self.assertLogs("blueskyfeed.feed", level="WARNING"):
            html = render_richtext(text, facets)
        self.assertNotIn("<a ", html)
        self.assertNotIn("javascript:", html)
        self.assertIn("here", html)

    def test_render_richtext_rejects_data_uri(self):
        text = "Click here now"
        facets = [
            {
                "index": {"byteStart": 6, "byteEnd": 10},
                "features": [
                    {
                        "$type": "app.bsky.richtext.facet#link",
                        "uri": "data:text/html,<script>alert(1)</script>",
                    }
                ],
            }
        ]
        with self.assertLogs("blueskyfeed.feed", level="WARNING"):
            html = render_richtext(text, facets)
        self.assertNotIn("<a ", html)
        self.assertNotIn("data:", html)

    @patch("blueskyfeed.feed.urlopen")
    def test_successful_feed_parses_posts(self, mock_urlopen):
        mock_urlopen.return_value.__enter__.return_value = BytesIO(
            json.dumps(sample_feed_payload()).encode()
        )

        result = fetch_author_feed("peterkmurphy.bsky.social", 5, 5)
        self.assertIsNone(result.error)
        self.assertEqual(len(result.posts), 1)
        self.assertIn("Hello from Bluesky", result.posts[0].text_html)
        self.assertEqual(result.posts[0].author_full_name, "Peter Murphy")

    @patch("blueskyfeed.feed.urlopen")
    def test_repost_metadata_is_parsed(self, mock_urlopen):
        payload = sample_feed_payload(
            reason={
                "$type": "app.bsky.feed.defs#reasonRepost",
                "by": SAMPLE_AUTHOR,
            }
        )
        mock_urlopen.return_value.__enter__.return_value = BytesIO(
            json.dumps(payload).encode()
        )

        result = fetch_author_feed("peterkmurphy.bsky.social", 5, 5)
        self.assertTrue(result.posts[0].is_repost)

    @patch("blueskyfeed.feed.fetch_author_feed")
    @override_settings(
        BLUESKYFEED_HANDLE="peterkmurphy.bsky.social",
        BLUESKYFEED_FEED_LIMIT=5,
        BLUESKYFEED_TIMEOUT=5,
        BLUESKYFEED_CACHE_SECONDS=300,
    )
    def test_feed_is_cached(self, mock_fetch):
        expected = BlueskyFeedResult([], "https://bsky.app/profile/example", "example")
        mock_fetch.return_value = expected

        first = get_author_feed()
        second = get_author_feed()

        self.assertEqual(first, second)
        mock_fetch.assert_called_once()


class BlueskyFeedTemplateTagTests(TestCase):
    def setUp(self):
        cache.clear()

    @override_settings(
        BLUESKYFEED_HANDLE="peterkmurphy.bsky.social",
        BLUESKYFEED_SIDEBAR_TITLE="Recent Skeets",
        BLUESKYFEED_FEED_LIMIT=5,
        BLUESKYFEED_TIMEOUT=5,
        BLUESKYFEED_CACHE_SECONDS=300,
    )
    @patch("blueskyfeed.feed.urlopen")
    def test_template_tag_renders_on_site(self, mock_urlopen):
        mock_urlopen.return_value.__enter__.return_value = BytesIO(
            json.dumps(sample_feed_payload()).encode()
        )

        response = self.client.get("/")
        self.assertContains(response, "Recent Skeets")
        self.assertContains(response, "Hello from Bluesky")
        self.assertContains(response, "blueskyfeed-post")
