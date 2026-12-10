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


if __name__ == "__main__":
    unittest.main()
