"""Browser transport layer (WebBridge HTTP and Playwright page adapters).

Transport layer responsibilities:
- Wire serialization and bounded HTTP/Playwright calls.
- Read-only retries; **never** auto-retrying writes on transport failure.
- Generating and propagating ``operation_id`` on every write call so timeouts
  return ``IndeterminateWriteError`` with a reconcilable identity.

Transport does NOT decide authorization, scope policy, or business approval.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable, Dict, Optional

#: Only these actions may be retried on transport failure. A write cannot be
#: re-sent merely because the response was lost.
IDEMPOTENT_ACTIONS = frozenset({
    "tabs", "list_tabs", "navigate", "wait_for", "read", "read_page",
    "screenshot", "scroll", "query", "evaluate_read",
})
DOWNLOAD_ACTIONS = frozenset({"download"})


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


def post_json_command(
    daemon_url: str,
    session: str,
    action: str,
    params: Dict[str, Any],
    *,
    timeout: float = 180.0,
    retries: int = 3,
    idempotent: Optional[bool] = None,
    operation_id: str = "",
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> Dict[str, Any]:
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
    body_document: Dict[str, Any] = {"action": action, "args": params, "session": session}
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
        message = (
            "write transport failed after the request may have been delivered; "
            "read the external state before retrying: %s" % last
        )
    return {
        "ok": False,
        "operation_id": operation_id,
        "error": {
            "code": error_code,
            "message": message,
            "action": action,
            "retryable": bool(idempotent),
        },
    }


class WebBridgeTransport:
    """HTTP client for a local WebBridge daemon (e.g. ``127.0.0.1:10086/command``).

    Supports both ``wire_format="command"`` (``{"session","command","params"}``)
    and ``wire_format="action"`` (``{"action","args","session"}``, matching
    Growovo's WebBridge daemon).
    """

    def __init__(
        self,
        daemon_url: Optional[str] = None,
        session: str = "ovo",
        *,
        timeout: float = 30.0,
        retries: int = 2,
        wire_format: str = "command",
        opener: Callable[..., Any] = urllib.request.urlopen,
    ) -> None:
        self.daemon_url = (
            daemon_url
            or os.environ.get("OVO_BRIDGE_DAEMON")
            or "http://127.0.0.1:10086/command"
        )
        self.session = session
        self.timeout = float(timeout)
        self.retries = max(0, int(retries))
        if wire_format not in ("command", "action"):
            raise ValueError(f"invalid WebBridge wire_format: {wire_format}")
        self.wire_format = wire_format
        self._opener = opener

    def execute(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        wire_params = dict(params or {})
        wire_action_override = str(wire_params.pop("_wire_action", "") or "")
        timeout_override = wire_params.pop("_timeout", None)
        effective_timeout = self.timeout if timeout_override is None else float(timeout_override)
        read_only = action in IDEMPOTENT_ACTIONS
        operation_id = str(wire_params.get("operation_id") or "")
        if not operation_id and not read_only:
            operation_id = uuid.uuid4().hex
        if self.wire_format == "action":
            wire_action = wire_action_override or ("cdp" if action == "cdp_call" else action)
            data = post_json_command(
                self.daemon_url,
                self.session,
                wire_action,
                wire_params,
                timeout=effective_timeout,
                retries=max(1, self.retries + 1),
                idempotent=read_only,
                operation_id=operation_id,
                opener=self._opener,
            )
            if isinstance(data, dict) and data.get("ok") is False:
                error = data.get("error") or data
                code = str((error or {}).get("code") or "") if isinstance(error, dict) else ""
                if code == "indeterminate":
                    raise IndeterminateWriteError(
                        str(error),
                        operation_id=str(data.get("operation_id") or operation_id),
                        action=action,
                    )
                raise BrowserRuntimeError(str(error))
            return data if isinstance(data, dict) else {"result": data}
        body_doc: Dict[str, Any] = {
            "session": self.session,
            "command": action,
            "params": params,
        }
        if operation_id:
            body_doc["operation_id"] = operation_id
        payload = json.dumps(body_doc).encode("utf-8")
        request = urllib.request.Request(
            self.daemon_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        attempts = self.retries + 1 if read_only else 1
        last_error: Optional[Exception] = None
        for attempt in range(attempts):
            try:
                with self._opener(request, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw) if raw.strip() else {}
                if isinstance(data, dict):
                    if operation_id:
                        data.setdefault("operation_id", operation_id)
                    if data.get("ok") is False:
                        raise BrowserRuntimeError(str(data.get("error") or data))
                    return data
                return {"result": data}
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    time.sleep(0.1 * (attempt + 1))
        if not read_only:
            raise IndeterminateWriteError(
                "write transport failed after the request may have been delivered: %s"
                % last_error,
                operation_id=operation_id,
                action=action,
            )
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


__all__ = [
    "BrowserRuntimeError",
    "ChallengeDetectedError",
    "DOWNLOAD_ACTIONS",
    "IDEMPOTENT_ACTIONS",
    "IndeterminateWriteError",
    "LaneBusyError",
    "PlaywrightPageTransport",
    "ScopeViolationError",
    "WebBridgeTransport",
    "post_json_command",
]
