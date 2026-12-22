"""Unified bounded read-only acquisition runtime emitting ``ovo.acquisition-record/1``.

Consolidates generic webpage extraction, JSON GET/POST fetches, RSS/Atom parsing
and Hacker News Algolia queries so Askovo, Folovo and Growovo do not each
maintain duplicate HTTP/scraping code for the same public platforms.
"""
from __future__ import annotations

import html as html_lib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Sequence

from ovo_content import acquisition as _contract

USER_AGENT = "OVO-Lab-Runtime-Acquisition/1"
_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.I | re.S)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_DEFAULT_RETRY_STATUSES = (429, 500, 502, 503, 504)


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


def _decode_body(body: bytes, content_type: str) -> str:
    charset = "utf-8"
    for part in str(content_type or "").split(";")[1:]:
        key, _, value = part.strip().partition("=")
        if key.lower() == "charset" and value:
            charset = value.strip(" \"'")
            break
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _http_request(url: str, *, method: str = "GET", body: Optional[bytes] = None,
                  headers: Optional[Dict[str, str]] = None,
                  user_agent: str = USER_AGENT,
                  opener: Callable[..., Any] = urllib.request.urlopen,
                  timeout: int = 20, max_bytes: int = 5 * 1024 * 1024,
                  retries: int = 0, backoff_seconds: float = 1.0,
                  retry_statuses: Sequence[int] = _DEFAULT_RETRY_STATUSES,
                  limiter: Optional[HostRateLimiter] = None) -> Dict[str, Any]:
    parsed = urllib.parse.urlparse(str(url or ""))
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("only absolute HTTP(S) URLs are allowed")
    req_headers: Dict[str, str] = {"User-Agent": str(user_agent or USER_AGENT)}
    for key, val in (headers or {}).items():
        req_headers[str(key)] = str(val)
    attempts = max(1, int(retries) + 1)
    for attempt in range(attempts):
        if limiter is not None:
            limiter.wait(url)
        request = urllib.request.Request(
            str(url), data=body, headers=req_headers, method=str(method or "GET").upper(),
        )
        try:
            with opener(request, timeout=timeout) as response:
                raw = response.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise ValueError("acquisition response exceeds max_bytes")
                resp_headers = getattr(response, "headers", {}) or {}
                content_type = str(resp_headers.get("Content-Type") or "text/plain")
                final_url = str(response.geturl() if hasattr(response, "geturl") else url)
                status = int(getattr(response, "status", 200) or 200)
            return {
                "url": final_url,
                "status": status,
                "content_type": content_type,
                "text": _decode_body(raw, content_type),
                "bytes": raw,
            }
        except urllib.error.HTTPError as exc:
            if attempt + 1 < attempts and exc.code in retry_statuses:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    delay = float(retry_after) if retry_after else float(backoff_seconds) * (2 ** attempt)
                except ValueError:
                    delay = float(backoff_seconds) * (2 ** attempt)
                time.sleep(max(0.0, delay))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt + 1 < attempts:
                time.sleep(max(0.0, float(backoff_seconds) * (2 ** attempt)))
                continue
            raise
    raise RuntimeError("unreachable")


def _http_get(url: str, *, opener: Callable[..., Any] = urllib.request.urlopen,
              timeout: int = 20, max_bytes: int = 5 * 1024 * 1024,
              limiter: Optional[HostRateLimiter] = None,
              headers: Optional[Dict[str, str]] = None,
              user_agent: str = USER_AGENT,
              retries: int = 0, backoff_seconds: float = 1.0) -> Dict[str, Any]:
    return _http_request(
        url, method="GET", headers=headers, user_agent=user_agent,
        opener=opener, timeout=timeout, max_bytes=max_bytes,
        retries=retries, backoff_seconds=backoff_seconds, limiter=limiter,
    )


def fetch_webpage(url: str, *, access_basis: str, source: str = "web",
                  opener: Callable[..., Any] = urllib.request.urlopen,
                  limiter: Optional[HostRateLimiter] = None,
                  headers: Optional[Dict[str, str]] = None,
                  user_agent: str = USER_AGENT,
                  timeout: int = 20, max_bytes: int = 5 * 1024 * 1024,
                  retries: int = 0, backoff_seconds: float = 1.0) -> Dict[str, Any]:
    """Fetch a public webpage and return an ``ovo.acquisition-record/1``."""
    fetched = _http_get(
        url, opener=opener, timeout=timeout, max_bytes=max_bytes,
        limiter=limiter, headers=headers, user_agent=user_agent,
        retries=retries, backoff_seconds=backoff_seconds,
    )
    parsed = extract_html_text(fetched["text"])
    return _contract.record(
        adapter="ovo_runtime.acquisition.webpage",
        source=source,
        url=fetched["url"],
        fetched_at=_contract._fetched_at(),
        content=parsed["text"],
        access_basis=access_basis,
        content_type=fetched["content_type"],
        metadata={"title": parsed["title"], "raw_html": fetched["text"], "status": fetched["status"]},
    )


def fetch_json(url: str, *, access_basis: str = "public_json_api", source: str = "",
               headers: Optional[Dict[str, str]] = None,
               user_agent: str = USER_AGENT,
               opener: Callable[..., Any] = urllib.request.urlopen,
               limiter: Optional[HostRateLimiter] = None,
               timeout: int = 20, max_bytes: int = 16 * 1024 * 1024,
               retries: int = 0, backoff_seconds: float = 1.0) -> Dict[str, Any]:
    """Fetch a bounded JSON endpoint and return an ``ovo.acquisition-record/1``."""
    req_headers = {"Accept": "application/json", **(headers or {})}
    fetched = _http_request(
        url, method="GET", headers=req_headers, user_agent=user_agent,
        opener=opener, timeout=timeout, max_bytes=max_bytes,
        retries=retries, backoff_seconds=backoff_seconds, limiter=limiter,
    )
    try:
        value = json.loads(fetched["text"])
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON acquisition response: {exc}") from exc
    host = urllib.parse.urlparse(fetched["url"]).netloc
    return _contract.record(
        adapter="ovo_runtime.acquisition.json",
        source=source or host,
        url=fetched["url"],
        fetched_at=_contract._fetched_at(),
        content=fetched["text"],
        access_basis=access_basis,
        content_type=fetched["content_type"],
        metadata={"value": value, "status": fetched["status"]},
    )


def collect_pages(
    build_url: Callable[[Any], str],
    parse_page: Callable[[Any], Dict[str, Any]],
    *,
    access_basis: str,
    source: str = "",
    initial_cursor: Any = None,
    item_key: Optional[Callable[[Any], str]] = None,
    max_requests: int = 100,
    max_records: int = 10000,
    max_total_bytes: int = 64 * 1024 * 1024,
    max_seconds: float = 3600.0,
    on_page: Optional[Callable[[List[Any], Dict[str, Any]], None]] = None,
    checkpoint: Optional[Callable[[Dict[str, Any]], None]] = None,
    resume_state: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    user_agent: str = USER_AGENT,
    opener: Callable[..., Any] = urllib.request.urlopen,
    limiter: Optional[HostRateLimiter] = None,
    timeout: int = 20,
    max_bytes: int = 16 * 1024 * 1024,
    retries: int = 0,
    backoff_seconds: float = 1.0,
) -> Dict[str, Any]:
    """Fetch bounded JSON pages with dedupe, checkpoints and explicit stop states."""
    if max_requests < 1 or max_records < 1 or max_total_bytes < 1 or max_seconds <= 0:
        raise ValueError("page budgets must be positive")
    state: Dict[str, Any] = {
        "cursor": initial_cursor,
        "requests": 0,
        "pages": 0,
        "records": 0,
        "duplicates": 0,
        "bytes": 0,
        "seen_keys": [],
        "stop_reason": "running",
    }
    if resume_state is not None:
        state.update({key: resume_state[key] for key in state if key in resume_state})
        state["stop_reason"] = "running"
    seen = {str(key) for key in state["seen_keys"]}
    seen_cursors = set()
    items: List[Any] = []
    started = time.monotonic()

    def save() -> None:
        state["seen_keys"] = sorted(seen)
        if checkpoint is not None:
            checkpoint(dict(state))

    while True:
        if state["requests"] >= int(max_requests):
            state["stop_reason"] = "requests_cap"
            break
        if state["records"] >= int(max_records):
            state["stop_reason"] = "records_cap"
            break
        if state["bytes"] >= int(max_total_bytes):
            state["stop_reason"] = "bytes_cap"
            break
        if time.monotonic() - started >= float(max_seconds):
            state["stop_reason"] = "time_cap"
            break
        cursor = state["cursor"]
        cursor_key = json.dumps(cursor, sort_keys=True, ensure_ascii=False)
        if cursor_key in seen_cursors:
            state["stop_reason"] = "cursor_stalled"
            break
        seen_cursors.add(cursor_key)
        try:
            acquired = fetch_json(
                build_url(cursor), access_basis=access_basis, source=source,
                headers=headers, user_agent=user_agent, opener=opener,
                limiter=limiter, timeout=timeout, max_bytes=max_bytes,
                retries=retries, backoff_seconds=backoff_seconds,
            )
        except Exception:
            state["stop_reason"] = "failed"
            save()
            raise
        state["requests"] += 1
        response_bytes = len(str(acquired.get("content") or "").encode("utf-8"))
        if state["bytes"] + response_bytes > int(max_total_bytes):
            state["stop_reason"] = "bytes_cap"
            save()
            break
        state["bytes"] += response_bytes
        parsed = parse_page(acquired["metadata"]["value"])
        page_items = list(parsed.get("items") or [])
        new_items: List[Any] = []
        truncated = False
        for item in page_items:
            if state["records"] >= int(max_records):
                truncated = True
                break
            if item_key is not None:
                key = str(item_key(item))
                if key in seen:
                    state["duplicates"] += 1
                    continue
                seen.add(key)
            new_items.append(item)
            state["records"] += 1
        items.extend(new_items)
        state["pages"] += 1
        state["cursor"] = cursor if truncated else parsed.get("next_cursor")
        if on_page is not None:
            on_page(new_items, dict(state))
        save()
        if truncated:
            state["stop_reason"] = "records_cap"
            break
        if not page_items:
            state["stop_reason"] = "exhausted"
            break
        if state["cursor"] is None:
            state["stop_reason"] = "exhausted"
            break
    if state["stop_reason"] == "running":
        state["stop_reason"] = "exhausted"
    save()
    return {
        "items": items,
        "new_records": len(items),
        "complete": state["stop_reason"] == "exhausted",
        "state": state,
        **{key: state[key] for key in ("requests", "pages", "records", "duplicates", "bytes", "stop_reason")},
    }


def post_json(url: str, payload: Any, *, access_basis: str = "public_json_api",
              source: str = "", headers: Optional[Dict[str, str]] = None,
              user_agent: str = USER_AGENT,
              opener: Callable[..., Any] = urllib.request.urlopen,
              limiter: Optional[HostRateLimiter] = None,
              timeout: int = 20, max_bytes: int = 16 * 1024 * 1024,
              retries: int = 0, backoff_seconds: float = 1.0) -> Dict[str, Any]:
    """POST JSON to an approved read-only query API and return ``ovo.acquisition-record/1``."""
    body = json.dumps(payload).encode("utf-8")
    req_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        **(headers or {}),
    }
    fetched = _http_request(
        url, method="POST", body=body, headers=req_headers, user_agent=user_agent,
        opener=opener, timeout=timeout, max_bytes=max_bytes,
        retries=retries, backoff_seconds=backoff_seconds, limiter=limiter,
    )
    try:
        value = json.loads(fetched["text"])
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON acquisition response: {exc}") from exc
    host = urllib.parse.urlparse(fetched["url"]).netloc
    return _contract.record(
        adapter="ovo_runtime.acquisition.json_post",
        source=source or host,
        url=fetched["url"],
        fetched_at=_contract._fetched_at(),
        content=fetched["text"],
        access_basis=access_basis,
        content_type=fetched["content_type"],
        metadata={"value": value, "status": fetched["status"]},
    )


def fetch_hn_search(query: str, *, access_basis: str = "hn_algolia_public_api",
                    limit: int = 20, sort_by_date: bool = False,
                    tags: str = "story", page: int = 0,
                    numeric_filters: str = "",
                    user_agent: str = USER_AGENT,
                    opener: Callable[..., Any] = urllib.request.urlopen,
                    limiter: Optional[HostRateLimiter] = None,
                    timeout: int = 20) -> List[Dict[str, Any]]:
    """Query Hacker News Algolia public API and emit normalized acquisition records."""
    params: Dict[str, Any] = {
        "query": query,
        "tags": str(tags or "story"),
        "hitsPerPage": max(1, min(int(limit), 100)),
    }
    if int(page) > 0:
        params["page"] = int(page)
    if str(numeric_filters or "").strip():
        params["numericFilters"] = str(numeric_filters).strip()
    encoded = urllib.parse.urlencode(params)
    route = "search_by_date" if sort_by_date else "search"
    endpoint = f"https://hn.algolia.com/api/v1/{route}?{encoded}"
    fetched = _http_get(
        endpoint, opener=opener, limiter=limiter, timeout=timeout, user_agent=user_agent,
    )
    data = json.loads(fetched["text"])
    records: List[Dict[str, Any]] = []
    for hit in data.get("hits") or []:
        oid = str(hit.get("objectID") or "")
        url = str(hit.get("url") or f"https://news.ycombinator.com/item?id={oid}")
        title = str(hit.get("title") or hit.get("story_title") or "")
        story_text = str(hit.get("story_text") or "")
        comment_text = str(hit.get("comment_text") or "")
        if comment_text:
            content = extract_html_text(comment_text)["text"]
        else:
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
                "story_title": str(hit.get("story_title") or ""),
                "story_id": hit.get("story_id"),
                "parent_id": hit.get("parent_id"),
                "author": str(hit.get("author") or ""),
                "points": int(hit.get("points") or 0),
                "num_comments": int(hit.get("num_comments") or 0),
                "created_at": str(hit.get("created_at") or ""),
                "created_at_i": hit.get("created_at_i"),
                "comment_text": comment_text,
                "story_text": story_text,
                "nb_pages": int(data.get("nbPages") or 0),
            },
        ))
    return records


def fetch_rss_feed(url: str, *, access_basis: str = "public_rss_feed",
                   source: str = "rss", limit: int = 20,
                   opener: Callable[..., Any] = urllib.request.urlopen,
                   limiter: Optional[HostRateLimiter] = None,
                   timeout: int = 20) -> List[Dict[str, Any]]:
    """Parse an RSS 2.0 or Atom feed into ``ovo.acquisition-record/1`` items."""
    fetched = _http_get(url, opener=opener, limiter=limiter, timeout=timeout)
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
