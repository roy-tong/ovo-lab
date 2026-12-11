"""Unit tests for unified bounded acquisition runtime."""
from __future__ import annotations

import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_runtime import acquisition  # noqa: E402


class FakeResponse(io.BytesIO):
    def __init__(self, payload: bytes, url: str, content_type: str = "text/html"):
        super().__init__(payload)
        self._url = url
        self.headers = {"Content-Type": content_type}

    def geturl(self) -> str:
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class AcquisitionRuntimeTest(unittest.TestCase):
    def test_fetch_webpage_strips_scripts_and_emits_record(self):
        html = b"<html><head><title>Demo Page</title><style>body{}</style></head><body><script>bad()</script><p>Hello <b>OVO</b></p></body></html>"
        opener = lambda req, timeout=20: FakeResponse(html, req.full_url, "text/html; charset=utf-8")
        rec = acquisition.fetch_webpage("https://example.org/post", access_basis="public_web", opener=opener)
        self.assertEqual("ovo.acquisition-record/1", rec["schema"])
        self.assertEqual("Demo Page", rec["metadata"]["title"])
        self.assertIn("Hello OVO", rec["content"])
        self.assertNotIn("bad()", rec["content"])

    def test_fetch_hn_search_normalizes_hits(self):
        payload = json.dumps({
            "hits": [{"objectID": "42", "title": "Show HN: OVO", "url": "https://ovo.example", "author": "alice", "points": 99}]
        }).encode("utf-8")
        opener = lambda req, timeout=20: FakeResponse(payload, req.full_url, "application/json")
        rows = acquisition.fetch_hn_search("ovo", opener=opener)
        self.assertEqual(1, len(rows))
        self.assertEqual("hacker_news", rows[0]["source"])
        self.assertEqual("https://ovo.example", rows[0]["url"])
        self.assertEqual(99, rows[0]["metadata"]["points"])

    def test_fetch_rss_feed_parses_items(self):
        xml = b"<rss><channel><item><title>Note 1</title><link>https://example.org/1</link><description>&lt;p&gt;Body&lt;/p&gt;</description></item></channel></rss>"
        opener = lambda req, timeout=20: FakeResponse(xml, req.full_url, "application/xml")
        rows = acquisition.fetch_rss_feed("https://example.org/rss.xml", opener=opener)
        self.assertEqual(1, len(rows))
        self.assertEqual("Note 1", rows[0]["metadata"]["title"])
        self.assertIn("Body", rows[0]["content"])

    def test_fetch_json_post_json_and_hn_comment_pagination(self):
        seen = []

        def opener(req, timeout=20):
            seen.append((req.get_method(), req.full_url, req.headers.get("User-agent"), req.data))
            if "hn.algolia.com" in req.full_url:
                body = json.dumps({
                    "nbPages": 3,
                    "hits": [{
                        "objectID": "99",
                        "story_title": "Parent Story",
                        "story_id": 12,
                        "parent_id": 12,
                        "author": "bob",
                        "comment_text": "<p>Real pain point</p>",
                        "created_at": "2026-12-10T00:00:00Z",
                    }],
                }).encode("utf-8")
            else:
                body = json.dumps({"ok": True, "items": [1, 2]}).encode("utf-8")
            return FakeResponse(body, req.full_url, "application/json")

        rec_get = acquisition.fetch_json(
            "https://api.example.org/data", access_basis="public_api",
            user_agent="CustomAgent/1", opener=opener,
        )
        self.assertEqual([1, 2], rec_get["metadata"]["value"]["items"])
        rec_post = acquisition.post_json(
            "https://api.example.org/query", {"q": "test"},
            access_basis="public_api", opener=opener,
        )
        self.assertTrue(rec_post["metadata"]["value"]["ok"])
        self.assertEqual("POST", seen[1][0])
        hn_rows = acquisition.fetch_hn_search(
            "pain", tags="comment", page=2, numeric_filters="created_at_i>100", opener=opener,
        )
        self.assertEqual(1, len(hn_rows))
        self.assertIn("tags=comment", seen[2][1])
        self.assertIn("page=2", seen[2][1])
        self.assertIn("Real pain point", hn_rows[0]["content"])
        self.assertEqual(3, hn_rows[0]["metadata"]["nb_pages"])


if __name__ == "__main__":
    unittest.main()
