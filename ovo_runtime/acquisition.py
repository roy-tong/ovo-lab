"""Unified bounded read-only acquisition runtime emitting ``ovo.acquisition-record/1``.

Consolidates generic webpage extraction, RSS/Atom parsing, Hacker News Algolia
queries and public Reddit JSON reads so Askovo, Folovo and Growovo do not each
maintain duplicate HTTP/scraping code for the same public platforms.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional

from ovo_content import acquisition as _contract

USER_AGENT = "OVO-Lab-Runtime-Acquisition/1"
_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.I | re.S)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


class HostRateLimiter:
    """Simple per-host minimum spacing guard for polite public acquisition."""

    def __init__(self, min_interval_seconds: float = 0.0) -> None:
        self.min_interval = max(0.0, float(min_interval_seconds))
        self._guard = threading.Lock()
        self._last: Dict[str, float] = {}

    def wait(self, url: str) -> None:
        if self.min_interval <= 0:
            return
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        with self._guard:
            now = time.monotonic()
            prev = self._last.get(host, 0.0)
            delay = self.min_interval - (now - prev)
            if delay > 0:
                time.sleep(delay)
            self._last[host] = time.monotonic()


def extract_html_text(raw_html: str) -> Dict[str, str]:
    title_match = _TITLE_RE.search(raw_html or "")
    title = _WS_RE.sub(" ", html_lib.unescape(title_match.group(1))).strip() if title_match else ""
    cleaned = _SCRIPT_STYLE_RE.sub(" ", raw_html or "")
    text = _WS_RE.sub(" ", html_lib.unescape(_TAG_RE.sub(" ", cleaned))).strip()
    return {"title": title, "text": text}


def _http_get(url: str, *, opener: Callable[..., Any] = urllib.request.urlopen,
              timeout: int = 20, max_bytes: int = 5 * 1024 * 1024,
              limiter: Optional[HostRateLimiter] = None) -> Dict[str, Any]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("only absolute HTTP(S) URLs are allowed")
    if limiter is not None:
        limiter.wait(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener(request, timeout=timeout) as response:
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise ValueError("acquisition response exceeds max_bytes")
        headers = getattr(response, "headers", {}) or {}
        content_type = str(headers.get("Content-Type") or "text/plain")
        final_url = str(response.geturl() if hasattr(response, "geturl") else url)
    return {
        "url": final_url,
        "content_type": content_type,
        "text": body.decode("utf-8", errors="replace"),
    }


def fetch_webpage(url: str, *, access_basis: str, source: str = "web",
                  opener: Callable[..., Any] = urllib.request.urlopen,
                  limiter: Optional[HostRateLimiter] = None,
                  timeout: int = 20) -> Dict[str, Any]:
    """Fetch a public webpage and return an ``ovo.acquisition-record/1``."""
    fetched = _http_get(url, opener=opener, timeout=timeout, limiter=limiter)
    parsed = extract_html_text(fetched["text"])
    return _contract.record(
        adapter="ovo_runtime.acquisition.webpage",
        source=source,
        url=fetched["url"],
        fetched_at=_contract._fetched_at(),
        content=parsed["text"],
        access_basis=access_basis,
        content_type=fetched["content_type"],
        metadata={"title": parsed["title"]},
    )


def fetch_hn_search(query: str, *, access_basis: str = "hn_algolia_public_api",
                    limit: int = 20, sort_by_date: bool = False,
                    opener: Callable[..., Any] = urllib.request.urlopen,
                    limiter: Optional[HostRateLimiter] = None) -> List[Dict[str, Any]]:
    """Query Hacker News Algolia public API and emit normalized acquisition records."""
    encoded = urllib.parse.urlencode({"query": query, "tags": "story", "hitsPerPage": max(1, min(int(limit), 100))})
    route = "search_by_date" if sort_by_date else "search"
    endpoint = f"https://hn.algolia.com/api/v1/{route}?{encoded}"
    fetched = _http_get(endpoint, opener=opener, limiter=limiter)
    data = json.loads(fetched["text"])
    records: List[Dict[str, Any]] = []
    for hit in data.get("hits") or []:
        oid = str(hit.get("objectID") or "")
        url = str(hit.get("url") or f"https://news.ycombinator.com/item?id={oid}")
        title = str(hit.get("title") or "")
        story_text = str(hit.get("story_text") or "")
        content = f"{title}\n{story_text}".strip()
        records.append(_contract.record(
            adapter="ovo_runtime.acquisition.hn",
            source="hacker_news",
            url=url,
            fetched_at=_contract._fetched_at(),
            content=content,
            access_basis=access_basis,
            content_type="application/json",
            metadata={
                "object_id": oid,
                "title": title,
                "author": str(hit.get("author") or ""),
                "points": int(hit.get("points") or 0),
                "num_comments": int(hit.get("num_comments") or 0),
                "created_at": str(hit.get("created_at") or ""),
            },
        ))
    return records


def fetch_rss_feed(url: str, *, access_basis: str = "public_rss_feed",
                   source: str = "rss", limit: int = 20,
                   opener: Callable[..., Any] = urllib.request.urlopen,
                   limiter: Optional[HostRateLimiter] = None) -> List[Dict[str, Any]]:
    """Parse an RSS 2.0 or Atom feed into ``ovo.acquisition-record/1`` items."""
    fetched = _http_get(url, opener=opener, limiter=limiter)
    root = ET.fromstring(fetched["text"])
    records: List[Dict[str, Any]] = []
    items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    for elem in items[:max(1, int(limit))]:
        title = (elem.findtext("title") or elem.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
        link = (elem.findtext("link") or "").strip()
        if not link:
            atom_link = elem.find("{http://www.w3.org/2005/Atom}link")
            if atom_link is not None:
                link = str(atom_link.attrib.get("href") or "").strip()
        summary = (
            elem.findtext("description")
            or elem.findtext("{http://www.w3.org/2005/Atom}summary")
            or elem.findtext("{http://www.w3.org/2005/Atom}content")
            or ""
        )
        clean_summary = extract_html_text(summary)["text"]
        records.append(_contract.record(
            adapter="ovo_runtime.acquisition.rss",
            source=source,
            url=link or url,
            fetched_at=_contract._fetched_at(),
            content=f"{title}\n{clean_summary}".strip(),
            access_basis=access_basis,
            content_type="application/xml",
            metadata={"title": title, "feed_url": url},
        ))
    return records
