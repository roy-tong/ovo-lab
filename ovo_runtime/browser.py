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
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence
from urllib.parse import urlparse

from .authorization import (
    AuthorizationGrant,
    GrantError,
    ReadScriptCatalog,
    script_sha256,
)
from .lease import SiteLease, SiteLeaseError

AUDIT_ENTRY_SCHEMA = "ovo.browser-audit-entry/1"

SCOPE_READ_ONLY = "read_only"
SCOPE_DOWNLOAD_ONLY = "download_only"
SCOPE_WRITE_AUTHORIZED = "write_authorized"
VALID_SCOPES = (SCOPE_READ_ONLY, SCOPE_DOWNLOAD_ONLY, SCOPE_WRITE_AUTHORIZED)

SCOPE_ACTIONS: Dict[str, frozenset] = {
    SCOPE_READ_ONLY: frozenset({
        "tabs", "navigate", "wait_for", "scroll", "read", "screenshot",
        "evaluate", "query", "cdp_call",
    }),
    SCOPE_DOWNLOAD_ONLY: frozenset({
        "tabs", "navigate", "wait_for", "read", "download", "screenshot",
        "evaluate", "query", "cdp_call",
    }),
    SCOPE_WRITE_AUTHORIZED: frozenset({
        "tabs", "navigate", "wait_for", "scroll", "read", "download", "screenshot",
        "fill", "click", "keys", "submit", "evaluate", "query", "cdp_call",
    }),
}

#: Only these actions may be retried on transport failure. A write cannot be
#: re-sent merely because the response was lost.
IDEMPOTENT_ACTIONS = frozenset({
    "tabs", "list_tabs", "navigate", "wait_for", "read", "screenshot",
    "scroll", "query", "evaluate_read",
})
DOWNLOAD_ACTIONS = frozenset({"download"})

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


class IndeterminateWriteError(BrowserRuntimeError):
    """A write may or may not have reached the platform; read back before retrying."""

    def __init__(self, message: str, *, operation_id: str = "", action: str = "") -> None:
        self.operation_id = operation_id
        self.action = action
        self.code = "indeterminate"
        super().__init__(message)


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
    """Append-only SHA-256 hash chain for browser actions.

    This is a *session* audit: one process, one chain. It is not the product's
    durable operation ledger and not the family trace. Pass ``path`` to append
    every entry to a JSONL file (fsync per entry); the in-memory chain stays the
    fast verification surface, and ``verify_file`` checks a persisted chain.
    """

    def __init__(self, path: Optional[str] = None) -> None:
        self._entries: List[Dict[str, Any]] = []
        self.path = str(path) if path else ""
        self.session_id = uuid.uuid4().hex
        if self.path:
            resolved = os.path.abspath(os.path.expanduser(self.path))
            if os.path.isfile(resolved):
                try:
                    with open(resolved, "r", encoding="utf-8") as stream:
                        for line in stream:
                            if line.strip():
                                self._entries.append(json.loads(line))
                except (OSError, json.JSONDecodeError) as exc:
                    raise BrowserRuntimeError(
                        "persisted audit ledger is unreadable: %s" % exc) from exc

    @property
    def entries(self) -> List[Dict[str, Any]]:
        return list(self._entries)

    def append(self, *, product: str, scope: str, site: str, action: str,
               status: str, target: str = "", detail: str = "",
               grant_id: str = "", task_id: str = "") -> Dict[str, Any]:
        prev_hash = self._entries[-1]["entry_hash"] if self._entries else "genesis"
        payload = {
            "schema": AUDIT_ENTRY_SCHEMA,
            "seq": len(self._entries) + 1,
            "at": _now_iso(),
            "session_id": self.session_id,
            "task_id": str(task_id),
            "product": str(product),
            "scope": str(scope),
            "grant_id": str(grant_id),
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
        if self.path:
            self._persist(payload)
        return dict(payload)

    def _persist(self, entry: Dict[str, Any]) -> None:
        path = os.path.abspath(os.path.expanduser(self.path))
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def verify(self) -> bool:
        return self._verify_entries(self._entries)

    @staticmethod
    def _verify_entries(entries: Sequence[Dict[str, Any]]) -> bool:
        expected_prev = "genesis"
        for index, entry in enumerate(entries, 1):
            if entry.get("seq") != index or entry.get("prev_hash") != expected_prev:
                return False
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            expected_hash = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if entry.get("entry_hash") != expected_hash:
                return False
            expected_prev = expected_hash
        return True

    @classmethod
    def verify_file(cls, path: str) -> bool:
        entries = []
        try:
            with open(os.path.expanduser(path), "r", encoding="utf-8") as stream:
                for line in stream:
                    if line.strip():
                        entries.append(json.loads(line))
        except (OSError, json.JSONDecodeError):
            return False
        return bool(entries) and cls._verify_entries(entries)



def post_json_command(daemon_url: str, session: str, action: str, params: Dict[str, Any],
                      *, timeout: float = 180.0, retries: int = 3,
                      idempotent: Optional[bool] = None,
                      operation_id: str = "",
                      opener: Callable[..., Any] = urllib.request.urlopen) -> Dict[str, Any]:
    """POST the ``{"action","args","session"}`` payload used by Growovo's WebBridge.

    Only idempotent actions are retried. A write whose response was lost is
    returned as ``{"ok": False, "error": {"code": "indeterminate"}, ...}`` and
    must be read back before any retry; transport success is not business
    success. HTTP 4xx responses are returned as-is, not retried.
    """
    if idempotent is None:
        idempotent = action in IDEMPOTENT_ACTIONS
    attempts = max(1, int(retries)) if idempotent else 1
    if not operation_id and not idempotent:
        operation_id = uuid.uuid4().hex
    body_document = {"action": action, "args": params, "session": session}
    if operation_id:
        body_document["operation_id"] = operation_id
    body = json.dumps(body_document).encode("utf-8")
    last: Any = None
    for attempt in range(attempts):
        request = urllib.request.Request(
            daemon_url, data=body, headers={"Content-Type": "application/json"})
        try:
            with opener(request, timeout=float(timeout)) as response:
                raw = response.read().decode("utf-8")
            data = json.loads(raw) if raw.strip() else {}
            if operation_id and isinstance(data, dict):
                data.setdefault("operation_id", operation_id)
            return data
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "ignore")
            try:
                data = json.loads(raw)
                if operation_id and isinstance(data, dict):
                    data.setdefault("operation_id", operation_id)
                return data
            except ValueError:
                last = "HTTP %s: %s" % (exc.code, raw[:200])
                if exc.code < 500:
                    break
        except Exception as exc:  # noqa: BLE001 - transport failures are reported as JSON
            last = exc
        if attempt + 1 < attempts:
            time.sleep(1.5 * (attempt + 1))
    error_code = "transport" if idempotent else "indeterminate"
    message = str(last)
    if not idempotent:
        message = ("write transport failed after the request may have been delivered; "
                   "read the external state before retrying: %s" % last)
    return {"ok": False, "operation_id": operation_id,
            "error": {"code": error_code, "message": message,
                      "action": action, "retryable": bool(idempotent)}}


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
            read_only = action in IDEMPOTENT_ACTIONS
            data = post_json_command(
                self.daemon_url, self.session, wire_action, params,
                timeout=self.timeout, retries=max(1, self.retries + 1),
                idempotent=read_only, opener=self._opener,
            )
            if isinstance(data, dict) and data.get("ok") is False:
                error = data.get("error") or data
                code = str((error or {}).get("code") or "")
                if code == "indeterminate":
                    raise IndeterminateWriteError(
                        str(error), operation_id=str(data.get("operation_id") or ""),
                        action=action)
                raise BrowserRuntimeError(str(error))
            return data if isinstance(data, dict) else {"result": data}
        payload = json.dumps({"session": self.session, "command": action, "params": params}).encode("utf-8")
        request = urllib.request.Request(
            self.daemon_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        attempts = self.retries + 1 if action in IDEMPOTENT_ACTIONS else 1
        last_error: Optional[Exception] = None
        for attempt in range(attempts):
            try:
                with self._opener(request, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw.strip() else {}
                if isinstance(data, dict) and data.get("ok") is False:
                    raise BrowserRuntimeError(str(data.get("error") or data))
                return data if isinstance(data, dict) else {"result": data}
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    time.sleep(0.1 * (attempt + 1))
        if action not in IDEMPOTENT_ACTIONS:
            raise IndeterminateWriteError(
                "write transport failed after the request may have been delivered: %s"
                % last_error, operation_id=uuid.uuid4().hex, action=action)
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
        if action == "query":
            kind = str(params.get("kind") or "text")
            selector = str(params.get("selector") or "body")
            if kind == "title":
                return {"value": str(page.title())}
            if kind == "text":
                return {"value": str(page.inner_text(selector))}
            if kind == "attr":
                return {"value": page.get_attribute(selector, str(params.get("attribute") or ""))}
            if kind == "links":
                limit = int(params.get("limit", 200))
                values = page.eval_on_selector_all(
                    selector, "(els) => els.map((el) => el.href || el.getAttribute('href') || '')")
                return {"value": list(values)[:limit]}
            if kind == "count":
                return {"value": int(page.locator(selector).count())}
            if kind == "html":
                return {"value": str(page.inner_html(selector))}
            raise BrowserRuntimeError(f"unsupported query kind: {kind}")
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
    """Scoped, audited browser session shared across OVO products.

    ``write_authorized`` requires an explicit :class:`AuthorizationGrant`, not
    a bare token. Read-only sessions may execute only scripts pinned in a
    ``ReadScriptCatalog``; arbitrary page scripts are refused. An optional
    ``SiteLease`` keeps one job's claim on a site across processes.
    """

    def __init__(self, transport: Any, *, product: str, scope: str, site: str,
                 authorization_token: str = "",
                 authorization_grant: Optional[AuthorizationGrant] = None,
                 grant_secret: str = "",
                 read_script_catalog: Optional[ReadScriptCatalog] = None,
                 audit: Optional[AuditLedger] = None,
                 lane_lock: Optional[SiteLaneLock] = None,
                 site_lease: Optional[SiteLease] = None,
                 task_id: str = "") -> None:
        if scope not in VALID_SCOPES:
            raise ValueError(f"invalid browser scope: {scope}")
        self.grant: Optional[AuthorizationGrant] = None
        if authorization_grant is None and str(authorization_token or "").strip():
            token = str(authorization_token).strip()
            if token.startswith("{"):
                authorization_grant = AuthorizationGrant.from_json(token)
            else:
                raise ScopeViolationError(
                    "write authorization requires an AuthorizationGrant object or JSON grant; "
                    "bare tokens are not authorization")
        if scope == SCOPE_WRITE_AUTHORIZED:
            if authorization_grant is None:
                raise ScopeViolationError(
                    "write_authorized scope requires an explicit AuthorizationGrant")
            try:
                authorization_grant.verify(product=product, site=site, secret=grant_secret)
            except GrantError as exc:
                raise ScopeViolationError(str(exc)) from exc
        elif authorization_grant is not None:
            raise ValueError("authorization grants apply only to write_authorized sessions")
        self.transport = transport
        self.product = product
        self.scope = scope
        self.site = site_key(site)
        self.authorization_token = authorization_token
        self.authorization_grant = authorization_grant
        self.grant = authorization_grant
        self.grant_secret = grant_secret
        self.read_script_catalog = read_script_catalog
        self.audit = audit if audit is not None else AuditLedger()
        self.lane_lock = lane_lock
        self.site_lease = site_lease
        self.task_id = str(task_id or "")
        self._closed = False

    def _grant_id(self) -> str:
        return self.authorization_grant.grant_id if self.authorization_grant else ""

    def _check_scope(self, action: str) -> None:
        if action not in SCOPE_ACTIONS[self.scope]:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action=action, status="denied", detail=f"forbidden in {self.scope}",
                grant_id=self._grant_id(), task_id=self.task_id,
            )
            raise ScopeViolationError(f"action '{action}' is forbidden under scope '{self.scope}'")

    def _check_grant(self, action: str, params: Dict[str, Any], target: str) -> None:
        if self.scope != SCOPE_WRITE_AUTHORIZED or self.authorization_grant is None:
            return
        script = ""
        cdp_method = ""
        if action == "evaluate":
            script = str(params.get("script") or "")
        elif action == "cdp_call":
            cdp_method = str(params.get("method") or "")
            if cdp_method == "Runtime.evaluate":
                script = str((params.get("params") or {}).get("expression") or "")
        try:
            self.authorization_grant.verify(
                secret=self.grant_secret, product=self.product, site=self.site,
                action=action, target=target, script=script, cdp_method=cdp_method)
        except GrantError as exc:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action=action, status="denied", target=target, detail=str(exc),
                grant_id=self._grant_id(), task_id=self.task_id,
            )
            raise ScopeViolationError(str(exc)) from exc

    def _run(self, action: str, params: Dict[str, Any], *, target: str = "") -> Dict[str, Any]:
        if self._closed:
            raise BrowserRuntimeError("browser session is closed")
        self._check_scope(action)
        self._check_grant(action, params, target)
        if self.site_lease is not None:
            try:
                self.site_lease.verify()
            except SiteLeaseError as exc:
                self.audit.append(
                    product=self.product, scope=self.scope, site=self.site,
                    action=action, status="denied", target=target, detail=str(exc),
                    grant_id=self._grant_id(), task_id=self.task_id,
                )
                raise BrowserRuntimeError(str(exc)) from exc
        ctx = self.lane_lock.acquire(self.site, owner=self.product) if self.lane_lock else _noop_ctx()
        try:
            with ctx:
                result = self.transport.execute(action, params)
        except (GrantError, ScopeViolationError):
            raise
        except Exception as exc:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action=action, status="error", target=target, detail=str(exc)[:500],
                grant_id=self._grant_id(), task_id=self.task_id,
            )
            raise
        text_probe = str(result.get("text") or result.get("title") or "")
        marker = detect_botwall(text_probe)
        if marker is not None:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action=action, status="blocked_challenge", target=target, detail=marker,
                grant_id=self._grant_id(), task_id=self.task_id,
            )
            raise ChallengeDetectedError(f"botwall/challenge detected ({marker}); human intervention required")
        self.audit.append(
            product=self.product, scope=self.scope, site=self.site,
            action=action, status="ok", target=target,
            grant_id=self._grant_id(), task_id=self.task_id,
        )
        return result

    def close(self) -> None:
        """Release a held site lease and refuse later actions."""
        self._closed = True
        if self.site_lease is not None:
            self.site_lease.release()
            self.site_lease = None

    def __enter__(self) -> "BrowserSession":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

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

    def query(self, kind: str, *, selector: str = "body", attribute: str = "",
              limit: int = 200, tab: Optional[int] = None) -> Dict[str, Any]:
        """Run a structured DOM read without accepting caller JavaScript."""
        params: Dict[str, Any] = {
            "kind": str(kind), "selector": str(selector or "body"),
            "attribute": str(attribute or ""), "limit": int(limit),
        }
        if tab is not None:
            params["tab"] = tab
        return self._run("query", params, target=selector)

    def evaluate(self, script: str, *, mutating: bool = False,
                 tab: Optional[int] = None, timeout: Optional[float] = None) -> Dict[str, Any]:
        if self.scope != SCOPE_WRITE_AUTHORIZED:
            if mutating:
                self.audit.append(
                    product=self.product, scope=self.scope, site=self.site,
                    action="evaluate", status="denied",
                    detail=f"mutating evaluate forbidden in {self.scope}",
                    grant_id=self._grant_id(), task_id=self.task_id,
                )
                raise ScopeViolationError(
                    f"mutating evaluate is forbidden under scope '{self.scope}'")
            catalog = self.read_script_catalog
            if catalog is None or not catalog.allows(script):
                self.audit.append(
                    product=self.product, scope=self.scope, site=self.site,
                    action="evaluate", status="denied",
                    detail="script is not pinned in the read-only script catalog",
                    grant_id=self._grant_id(), task_id=self.task_id,
                )
                raise ScopeViolationError(
                    "read-only evaluate accepts only scripts pinned in a ReadScriptCatalog; "
                    "use query() for structured reads")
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

        if _cdp.is_forbidden_cdp_call(method):
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action="cdp_call", status="denied", target=method,
                detail="cookie, storage and arbitrary script CDP methods are never exposed",
                grant_id=self._grant_id(), task_id=self.task_id,
            )
            raise ScopeViolationError(
                f"CDP method '{method}' is never exposed by the shared runtime")
        is_mutating = mutating or not _cdp.is_read_only_cdp_call(method, params)
        if is_mutating and self.scope != SCOPE_WRITE_AUTHORIZED:
            self.audit.append(
                product=self.product, scope=self.scope, site=self.site,
                action="cdp_call", status="denied", target=method,
                detail=f"mutating CDP {method} forbidden in {self.scope}",
                grant_id=self._grant_id(), task_id=self.task_id,
            )
            raise ScopeViolationError(f"CDP method '{method}' is forbidden under scope '{self.scope}'")
        wire_params: Dict[str, Any] = {"method": method, "params": params or {}}
        if tab is not None:
            wire_params["tab"] = tab
        if timeout is not None:
            wire_params["timeout"] = float(timeout)
        if is_mutating and self.authorization_grant is not None:
            allowed_methods = self.authorization_grant.allowed_cdp_methods
            if not allowed_methods:
                self.audit.append(
                    product=self.product, scope=self.scope, site=self.site,
                    action="cdp_call", status="denied", target=method,
                    detail="mutating CDP requires explicit allowed_cdp_methods in the grant",
                    grant_id=self._grant_id(), task_id=self.task_id,
                )
                raise ScopeViolationError(
                    "mutating CDP requires explicit allowed_cdp_methods in the authorization grant")
        return self._run("cdp_call", wire_params, target=method)


@contextmanager
def _noop_ctx():
    yield None
