"""Unified browser & WebBridge session runtime with enforced capability scopes.

Consolidates the common transport, challenge hard-stop, per-site lane locking
and hash-chained audit logging previously duplicated across Askovo
(``cdp_runtime.py``), Growovo (``wb.py`` / ``cdp.py``) and Verovo
(``buyer_ledger/browser.py``).

Boundaries:
- Never bypasses a CAPTCHA, botwall, or interactive login challenge.
- Never stores or injects user credentials; sessions remain user-operated.
- Capability scopes physically separate read-only research (Askovo),
  receipt download (Verovo) and authorized writes (Growovo).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence
from urllib.parse import urlparse

AUDIT_ENTRY_SCHEMA = "ovo.browser-audit-entry/1"

SCOPE_READ_ONLY = "read_only"
SCOPE_DOWNLOAD_ONLY = "download_only"
SCOPE_WRITE_AUTHORIZED = "write_authorized"
VALID_SCOPES = (SCOPE_READ_ONLY, SCOPE_DOWNLOAD_ONLY, SCOPE_WRITE_AUTHORIZED)

SCOPE_ACTIONS: Dict[str, frozenset] = {
    SCOPE_READ_ONLY: frozenset({
        "tabs", "navigate", "wait_for", "scroll", "read", "screenshot",
        "evaluate", "cdp_call",
    }),
    SCOPE_DOWNLOAD_ONLY: frozenset({
        "tabs", "navigate", "wait_for", "read", "download", "screenshot",
        "evaluate", "cdp_call",
    }),
    SCOPE_WRITE_AUTHORIZED: frozenset({
        "tabs", "navigate", "wait_for", "scroll", "read", "download", "screenshot",
        "fill", "click", "keys", "submit", "evaluate", "cdp_call",
    }),
}

BOTWALL_TEXTS: Sequence[str] = (
    "checking your browser",
    "unusual traffic",
    "verify you are human",
    "are you a robot",
    "cloudflare",
    "attention required",
    "captcha",
    "请完成安全验证",
    "访问行为异常",
    "安全验证",
    "人机验证",
)


class BrowserRuntimeError(RuntimeError):
    """Base error for shared browser transport failures."""


class ScopeViolationError(BrowserRuntimeError):
    """Raised when a caller attempts an action outside its granted scope."""


class ChallengeDetectedError(BrowserRuntimeError):
    """Raised on CAPTCHA / botwall / interstitial challenges. Never bypassed."""


class LaneBusyError(BrowserRuntimeError):
    """Raised when two lanes attempt concurrent access to the same site."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def detect_botwall(text: str, *, extra_patterns: Iterable[str] = ()) -> Optional[str]:
    """Return the matched botwall/challenge marker if present, else None."""
    lowered = str(text or "").lower()
    if not lowered:
        return None
    for marker in (*BOTWALL_TEXTS, *extra_patterns):
        token = str(marker).lower()
        if token and token in lowered:
            return str(marker)
    return None


def site_key(url_or_site: str) -> str:
    parsed = urlparse(str(url_or_site or ""))
    host = (parsed.hostname or str(url_or_site or "")).strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host or "unknown"


class SiteLaneLock:
    """Enforces at most one active automation lane per site in-process."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._active: Dict[str, str] = {}

    @contextmanager
    def acquire(self, site: str, owner: str = "session"):
        key = site_key(site)
        with self._guard:
            if key in self._active:
                raise LaneBusyError(f"site lane already locked: {key} (by {self._active[key]})")
            self._active[key] = owner
        try:
            yield key
        finally:
            with self._guard:
                self._active.pop(key, None)


class AuditLedger:
    """Append-only SHA-256 hash chain for browser actions."""

    def __init__(self) -> None:
        self._entries: List[Dict[str, Any]] = []

    @property
    def entries(self) -> List[Dict[str, Any]]:
        return list(self._entries)

    def append(self, *, product: str, scope: str, site: str, action: str,
               status: str, target: str = "", detail: str = "") -> Dict[str, Any]:
        prev_hash = self._entries[-1]["entry_hash"] if self._entries else "genesis"
        payload = {
            "schema": AUDIT_ENTRY_SCHEMA,
            "seq": len(self._entries) + 1,
            "at": _now_iso(),
            "product": str(product),
            "scope": str(scope),
            "site": site_key(site),
            "action": str(action),
            "status": str(status),
            "target": str(target),
            "detail": str(detail),
            "prev_hash": prev_hash,
        }
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        payload["entry_hash"] = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        self._entries.append(payload)
        return dict(payload)

    def verify(self) -> bool:
        expected_prev = "genesis"
        for index, entry in enumerate(self._entries, 1):
            if entry.get("seq") != index or entry.get("prev_hash") != expected_prev:
                return False
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            expected_hash = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if entry.get("entry_hash") != expected_hash:
                return False
            expected_prev = expected_hash
        return True



def post_json_command(daemon_url: str, session: str, action: str, params: Dict[str, Any],
                      *, timeout: float = 180.0, retries: int = 3,
                      opener: Callable[..., Any] = urllib.request.urlopen) -> Dict[str, Any]:
    """POST the ``{"action","args","session"}`` payload used by Growovo's WebBridge.

    Returns the daemon's raw JSON object. Transport failures after retries come
    back as ``{"ok": False, "error": {...}}`` so callers keep their existing
    error contract; HTTP 4xx responses are returned as-is, not retried.
    """
    body = json.dumps({"action": action, "args": params, "session": session}).encode("utf-8")
    last: Any = None
    for attempt in range(max(1, int(retries))):
        request = urllib.request.Request(
            daemon_url, data=body, headers={"Content-Type": "application/json"})
        try:
            with opener(request, timeout=float(timeout)) as response:
                raw = response.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "ignore")
            try:
                return json.loads(raw)
            except ValueError:
                last = "HTTP %s: %s" % (exc.code, raw[:200])
                if exc.code < 500:
                    break
        except Exception as exc:  # noqa: BLE001 - transport failures are reported as JSON
            last = exc
        time.sleep(1.5 * (attempt + 1))
    return {"ok": False, "error": {"code": "transport", "message": str(last)}}


class WebBridgeTransport:
    """HTTP client for a local WebBridge daemon (e.g. ``127.0.0.1:10086/command``).

    Supports both ``wire_format="command"`` (``{"session","command","params"}``)
    and ``wire_format="action"`` (``{"action","args","session"}``, matching
    Growovo's WebBridge daemon).
    """

    def __init__(self, daemon_url: Optional[str] = None, session: str = "ovo",
                 *, timeout: float = 30.0, retries: int = 2,
                 wire_format: str = "command",
                 opener: Callable[..., Any] = urllib.request.urlopen) -> None:
        self.daemon_url = daemon_url or os.environ.get("OVO_BRIDGE_DAEMON") or "http://127.0.0.1:10086/command"
        self.session = session
        self.timeout = float(timeout)
        self.retries = max(0, int(retries))
        if wire_format not in ("command", "action"):
            raise ValueError(f"invalid WebBridge wire_format: {wire_format}")
        self.wire_format = wire_format
        self._opener = opener

    def execute(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if self.wire_format == "action":
            wire_action = "cdp" if action == "cdp_call" else action
            data = post_json_command(
                self.daemon_url, self.session, wire_action, params,
                timeout=self.timeout, retries=max(1, self.retries + 1),
                opener=self._opener,
            )
            if isinstance(data, dict) and data.get("ok") is False:
                raise BrowserRuntimeError(str(data.get("error") or data))
            return data if isinstance(data, dict) else {"result": data}
        payload = json.dumps({"session": self.session, "command": action, "params": params}).encode("utf-8")
        request = urllib.request.Request(
            self.daemon_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        last_error: Optional[Exception] = None
        for attempt in range(self.retries + 1):
            try:
                with self._opener(request, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw.strip() else {}
                if isinstance(data, dict) and data.get("ok") is False:
                    raise BrowserRuntimeError(str(data.get("error") or data))
                return data if isinstance(data, dict) else {"result": data}
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt < self.retries:
                    time.sleep(0.1 * (attempt + 1))
        raise BrowserRuntimeError(f"WebBridge transport failed after retries: {last_error}")



class PlaywrightPageTransport:
    """Map ``BrowserSession`` actions to one synchronous Playwright page.

    The page is injected, so this module keeps zero hard dependency on
    Playwright. Scope, botwall and audit enforcement stay in ``BrowserSession``.
    """

    def __init__(self, page: Any, *, before_save: Optional[Callable[[str], None]] = None) -> None:
        self.page = page
        self.before_save = before_save

    def execute(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        page = self.page
        if action == "navigate":
            page.goto(params["url"], wait_until="domcontentloaded",
                      timeout=int(params.get("timeout_ms", 20000)))
            return {"url": str(getattr(page, "url", "") or ""),
                    "title": str(page.title())}
        if action == "read":
            text = page.inner_text("body")
            return {"text": str(text)[:int(params.get("max", 8000))],
                    "title": str(page.title())}
        if action == "screenshot":
            page.screenshot(path=str(params["path"]))
            return {"path": str(params["path"])}
        if action == "fill":
            page.fill(str(params["selector"]), str(params["text"]))
            return {"selector": str(params["selector"])}
        if action == "click":
            selector = str(params["selector"])
            if params.get("first") and hasattr(page, "locator"):
                page.locator(selector).first.click()
            else:
                page.click(selector)
            return {"selector": selector}
        if action == "keys":
            page.keyboard.press(str(params["keys"]))
            return {"keys": str(params["keys"])}
        if action == "wait_for":
            page.wait_for_selector(str(params["selector"]),
                                   timeout=int(params.get("timeout_ms", 20000)))
            return {"selector": str(params["selector"])}
        if action == "scroll":
            page.mouse.wheel(0, int(params.get("delta_y", 0)))
            return {"delta_y": params.get("delta_y", 0)}
        if action == "tabs":
            return {"tabs": [{"id": 0, "url": str(getattr(page, "url", "") or ""),
                              "title": str(page.title())}]}
        if action == "evaluate":
            value = page.evaluate(str(params["script"]))
            out: Dict[str, Any] = {"value": value}
            if isinstance(value, dict):
                if "title" in value:
                    out["title"] = str(value.get("title") or "")
                if "text" in value:
                    out["text"] = str(value.get("text") or "")
            return out
        if action == "submit":
            selector = str(params.get("selector") or "")
            if selector:
                page.click(selector)
            else:
                page.keyboard.press("Enter")
            return {"selector": selector}
        if action == "download":
            selector = str(params.get("selector") or "")
            dest = str(params.get("dest") or "")
            if not selector or not dest:
                raise BrowserRuntimeError("download requires selector and dest")
            with page.expect_download(timeout=int(params.get("timeout_ms", 30000))) as pending:
                page.click(selector)
            download = pending.value
            if self.before_save is not None:
                self.before_save(str(getattr(download, "url", "") or ""))
            download.save_as(dest)
            return {"path": dest, "url": str(getattr(download, "url", "") or ""),
                    "suggested": str(getattr(download, "suggested_filename", "") or "")}
        raise BrowserRuntimeError(f"unsupported Playwright action: {action}")


class BrowserSession:
    """Scoped, audited browser session shared across OVO products."""

    def __init__(self, transport: Any, *, product: str, scope: str, site: str,
                 authorization_token: str = "",
                 audit: Optional[AuditLedger] = None,
                 lane_lock: Optional[SiteLaneLock] = None) -> None:
        if scope not in VALID_SCOPES:
            raise ValueError(f"invalid browser scope: {scope}")
        if scope == SCOPE_WRITE_AUTHORIZED and not str(authorization_token or "").strip():
            raise ScopeViolationError("write_authorized scope requires a non-empty authorization_token")
        self.transport = transport
        self.product = product
        self.scope = scope
        self.site = site_key(site)
        self.authorization_token = authorization_token
        self.audit = audit if audit is not None else AuditLedger()
        self.lane_lock = lane_lock

    def _check_scope(self, action: str) -> None:
        if action not in SCOPE_ACTIONS[self.scope]:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action=action, status="denied", detail=f"forbidden in {self.scope}",
            )
            raise ScopeViolationError(f"action '{action}' is forbidden under scope '{self.scope}'")

    def _run(self, action: str, params: Dict[str, Any], *, target: str = "") -> Dict[str, Any]:
        self._check_scope(action)
        ctx = self.lane_lock.acquire(self.site, owner=self.product) if self.lane_lock else _noop_ctx()
        with ctx:
            result = self.transport.execute(action, params)
        text_probe = str(result.get("text") or result.get("title") or "")
        marker = detect_botwall(text_probe)
        if marker is not None:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action=action, status="blocked_challenge", target=target, detail=marker,
            )
            raise ChallengeDetectedError(f"botwall/challenge detected ({marker}); human intervention required")
        self.audit.append(
            product=self.product, scope=self.scope, site=self.site,
            action=action, status="ok", target=target,
        )
        return result

    def navigate(self, url: str, *, tab: Optional[int] = None,
                 timeout_ms: Optional[int] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"url": url}
        if tab is not None:
            params["tab"] = tab
        if timeout_ms is not None:
            params["timeout_ms"] = int(timeout_ms)
        return self._run("navigate", params, target=url)

    def tabs(self) -> Dict[str, Any]:
        return self._run("tabs", {})

    def wait_for(self, selector: str, *, timeout_ms: int = 20000,
                 tab: Optional[int] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"selector": selector, "timeout_ms": int(timeout_ms)}
        if tab is not None:
            params["tab"] = tab
        return self._run("wait_for", params, target=selector)

    def scroll(self, delta_y: int = 0, *, x: int = 0, y: int = 0,
               tab: Optional[int] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"delta_y": int(delta_y)}
        if x or y:
            params["x"] = int(x)
            params["y"] = int(y)
        if tab is not None:
            params["tab"] = tab
        return self._run("scroll", params)

    def read(self, *, tab: Optional[int] = None, max_chars: int = 8000) -> Dict[str, Any]:
        return self._run("read", {"max": int(max_chars), **({"tab": tab} if tab is not None else {})})

    def screenshot(self, path: str, *, tab: Optional[int] = None) -> Dict[str, Any]:
        return self._run("screenshot", {"path": path, **({"tab": tab} if tab is not None else {})}, target=path)

    def download(self, url: str, dest: str, *, selector: str = "",
                 timeout_ms: int = 30000) -> Dict[str, Any]:
        params: Dict[str, Any] = {"url": url, "dest": dest, "timeout_ms": int(timeout_ms)}
        if selector:
            params["selector"] = selector
        return self._run("download", params, target=url)

    def fill(self, selector: str, text: str, *, tab: Optional[int] = None) -> Dict[str, Any]:
        return self._run("fill", {"selector": selector, "text": text, **({"tab": tab} if tab is not None else {})}, target=selector)

    def click(self, selector: str, *, tab: Optional[int] = None,
              first: bool = False) -> Dict[str, Any]:
        params: Dict[str, Any] = {"selector": selector}
        if tab is not None:
            params["tab"] = tab
        if first:
            params["first"] = True
        return self._run("click", params, target=selector)

    def keys(self, keys: str, *, tab: Optional[int] = None) -> Dict[str, Any]:
        return self._run("keys", {"keys": keys, **({"tab": tab} if tab is not None else {})}, target=keys)

    def submit(self, selector: str = "", *, tab: Optional[int] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"selector": selector}
        if tab is not None:
            params["tab"] = tab
        return self._run("submit", params, target=selector)

    def evaluate(self, script: str, *, mutating: bool = False,
                 tab: Optional[int] = None, timeout: Optional[float] = None) -> Dict[str, Any]:
        if mutating and self.scope != SCOPE_WRITE_AUTHORIZED:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action="evaluate", status="denied", detail=f"mutating evaluate forbidden in {self.scope}",
            )
            raise ScopeViolationError(f"mutating evaluate is forbidden under scope '{self.scope}'")
        params: Dict[str, Any] = {"script": script}
        if tab is not None:
            params["tab"] = tab
        if timeout is not None:
            params["timeout"] = float(timeout)
        return self._run("evaluate", params)

    def cdp_call(self, method: str, params: Optional[Dict[str, Any]] = None, *,
                 mutating: bool = False, tab: Optional[int] = None,
                 timeout: Optional[float] = None) -> Dict[str, Any]:
        from . import cdp as _cdp

        is_mutating = mutating or not _cdp.is_read_only_cdp_call(method, params)
        if is_mutating and self.scope != SCOPE_WRITE_AUTHORIZED:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action="cdp_call", status="denied", target=method,
                detail=f"mutating CDP {method} forbidden in {self.scope}",
            )
            raise ScopeViolationError(f"CDP method '{method}' is forbidden under scope '{self.scope}'")
        wire_params: Dict[str, Any] = {"method": method, "params": params or {}}
        if tab is not None:
            wire_params["tab"] = tab
        if timeout is not None:
            wire_params["timeout"] = float(timeout)
        return self._run("cdp_call", wire_params, target=method)


@contextmanager
def _noop_ctx():
    yield None
