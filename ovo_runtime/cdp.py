"""Shared RFC6455 loopback Chrome DevTools Protocol (CDP) transport.

Consolidates the loopback-only WebSocket client, page attachment helpers and
``BrowserSession`` transport adapter previously duplicated between Askovo
(``sure_engine``) and Growovo (``core/domains/channels/cdp_identity.py``).

Boundaries:
- Loopback hosts only (``127.0.0.1``, ``localhost``, ``::1``).
- Redirects disabled on CDP HTTP discovery endpoints (``/json/new``, ``/json/list``).
- Bounded handshake and message frame sizes.
- Torn-stream fail-closed behavior: once a CDP call times out, further calls on
  the same client raise ``CDPTransportError`` until a fresh page is opened.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

CDP_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MAX_CDP_HANDSHAKE_BYTES = 64 * 1024
MAX_CDP_MESSAGE_BYTES = 16 * 1024 * 1024
CDP_CALL_TIMEOUT_SECONDS = 30.0

#: Four-tier CDP capability classification:
#: - ``safe_read``: bounded DOM/page/screenshot reads allowed under read_only.
#: - ``environment_control``: local browser environment changes (focus/visibility
#:   emulation) that alter what the page perceives without touching external
#:   state. Not a passive read: the session must opt in, the call is audited
#:   separately and the session restores the previous state when it closes.
#: - ``sensitive_read``: cookies, storage, raw network/resource bodies — always forbidden.
#: - ``mutation``: interactive or state-changing calls requiring write_authorized + grant.
ENVIRONMENT_CONTROL_CDP_METHODS = frozenset({
    "Emulation.setFocusEmulationEnabled",
})
_READ_ONLY_CDP_METHODS = frozenset({
    "Page.enable",
    "Page.captureScreenshot",
    "Runtime.enable",
    "DOM.getDocument",
    "DOM.querySelector",
    "DOM.querySelectorAll",
    "DOM.getOuterHTML",
    "DOM.getAttributes",
})
CDP_SAFE_READ_METHODS = _READ_ONLY_CDP_METHODS

#: Cookie/storage, sensitive network/resource body reads and arbitrary script
#: methods are never exposed through the shared CDP call surface, even under
#: write_authorized sessions with wildcard CDP grants.
_FORBIDDEN_CDP_METHODS = frozenset({
    "Network.getCookies",
    "Network.getAllCookies",
    "Network.setCookie",
    "Network.setCookies",
    "Network.getResponseBody",
    "Network.getResponseBodyForInterception",
    "Network.getRequestPostData",
    "Page.getResourceContent",
    "Storage.getCookies",
    "Storage.setCookies",
    "Runtime.evaluate",
    "Runtime.callFunctionOn",
    "Page.addScriptToEvaluateOnNewDocument",
})

_FORBIDDEN_CDP_PREFIXES = (
    "Storage.",
    "DOMStorage.",
    "IndexedDB.",
    "CacheStorage.",
    "Network.getCookies",
    "Network.setCookie",
)


def is_forbidden_cdp_call(method: str) -> bool:
    """Return True for cookie, storage, sensitive-read and script-injection CDP methods."""
    name = str(method or "")
    if name in _FORBIDDEN_CDP_METHODS:
        return True
    return name.startswith(_FORBIDDEN_CDP_PREFIXES)


def classify_cdp_method(method: str, params: Optional[Dict[str, Any]] = None) -> str:
    """Classify a raw CDP call as ``safe_read``, ``environment_control``, ``sensitive_read``, or ``mutation``."""
    if is_forbidden_cdp_call(method):
        return "sensitive_read"
    if is_environment_control_cdp_call(method, params):
        return "environment_control"
    if is_read_only_cdp_call(method, params):
        return "safe_read"
    return "mutation"


class CDPTimeout(TimeoutError):
    """A CDP call exceeded its budget; the websocket stream is now torn."""

    def __init__(self, method: str, timeout_seconds: float) -> None:
        self.method = method
        self.timeout_seconds = float(timeout_seconds)
        super().__init__(
            f"CDP {method} timed out after {self.timeout_seconds:.0f}s; "
            "the stream is torn — stop touching the platform and reconnect with a fresh page"
        )


class CDPTransportError(RuntimeError):
    """The CDP connection is unusable (torn by an earlier timeout or closed)."""


def is_environment_control_cdp_call(method: str, params: Optional[Dict[str, Any]] = None) -> bool:
    """Return True for CDP calls that only change the local browser environment.

    These calls change what the page perceives (for example focus/visibility
    emulation so a background tab keeps rendering) but never read cookies or
    storage, run scripts, navigate, or mutate external site state. They are
    gated separately from passive reads because the page may behave
    differently while the emulation is active.
    """
    return str(method or "") in ENVIRONMENT_CONTROL_CDP_METHODS


def is_read_only_cdp_call(method: str, params: Optional[Dict[str, Any]] = None) -> bool:
    """Return True if a raw CDP method + params is a passive read under read_only scope."""
    if method in _READ_ONLY_CDP_METHODS:
        return True
    if method == "Input.dispatchMouseEvent":
        return str((params or {}).get("type") or "") == "mouseWheel"
    return False


def validate_cdp_base(cdp_base: str, *, allow_localhost: bool = True) -> Tuple[str, int]:
    """Validate that a CDP HTTP endpoint is a plain loopback ``http://`` URL."""
    parsed = urllib.parse.urlparse(str(cdp_base or ""))
    allowed = CDP_LOOPBACK_HOSTS if allow_localhost else frozenset({"127.0.0.1", "::1"})
    if (
        parsed.scheme != "http"
        or parsed.hostname not in allowed
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("CDP endpoint must be a plain http:// loopback URL")
    return parsed.hostname or "127.0.0.1", parsed.port or 80


def validate_cdp_ws_url(url: str, expected_port: Optional[int] = None,
                        *, allow_localhost: bool = True) -> None:
    """Validate that a CDP WebSocket URL is a loopback ``ws://`` URL."""
    parsed = urllib.parse.urlparse(str(url or ""))
    allowed = CDP_LOOPBACK_HOSTS if allow_localhost else frozenset({"127.0.0.1", "::1"})
    if (
        parsed.scheme != "ws"
        or parsed.hostname not in allowed
        or parsed.username
        or parsed.password
    ):
        raise ValueError("CDP websocket must be a ws:// loopback URL")
    if expected_port is not None and (parsed.port or 80) != expected_port:
        raise ValueError("CDP websocket must stay on the approved loopback port")


class LoopbackWebSocket:
    """Minimal RFC6455 loopback client for Chrome DevTools Protocol (``ws://`` only)."""

    def __init__(self, url: str, timeout: float = CDP_CALL_TIMEOUT_SECONDS,
                 *, allow_localhost: bool = True) -> None:
        validate_cdp_ws_url(url, allow_localhost=allow_localhost)
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        host_header = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(request.encode())
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("CDP websocket handshake closed")
            response += chunk
            if len(response) > MAX_CDP_HANDSHAKE_BYTES:
                raise ConnectionError("CDP websocket handshake is too large")
        header_block, remainder = response.split(b"\r\n\r\n", 1)
        self._buf = bytearray(remainder)
        lines = header_block.decode("iso-8859-1").split("\r\n")
        if " 101 " not in lines[0]:
            raise ConnectionError(f"CDP websocket handshake failed: {lines[0]}")
        headers: Dict[str, str] = {}
        for line in lines[1:]:
            name, separator, value = line.partition(":")
            if separator:
                headers[name.strip().lower()] = value.strip()
        expected = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        ).decode()
        if headers.get("sec-websocket-accept") != expected:
            raise ConnectionError("CDP websocket handshake has an invalid accept signature")

    def _read_exact(self, size: int) -> bytes:
        while len(self._buf) < size:
            chunk = self.sock.recv(max(4096, size - len(self._buf)))
            if not chunk:
                raise ConnectionError("CDP websocket closed")
            self._buf.extend(chunk)
        data = bytes(self._buf[:size])
        del self._buf[:size]
        return data

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        header = bytearray([0x80 | opcode])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", length)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", length)
        mask = os.urandom(4)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self.sock.sendall(bytes(header) + mask + masked)

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def recv_text(self) -> str:
        if not hasattr(self, "_buf"):
            self._buf = bytearray()
        buffer = bytearray()
        while True:
            first, second = self._read_exact(2)
            fin = bool(first & 0x80)
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            if length > MAX_CDP_MESSAGE_BYTES or len(buffer) + length > MAX_CDP_MESSAGE_BYTES:
                raise ConnectionError("CDP websocket message is too large")
            mask = self._read_exact(4) if masked else b""
            payload = self._read_exact(length) if length else b""
            if masked:
                payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
            if opcode == 0x8:
                raise ConnectionError("CDP websocket closed by peer")
            if opcode == 0x9:
                self._send_frame(0xA, payload)
                continue
            if opcode in (0x1, 0x2):
                buffer = bytearray(payload)
            elif opcode == 0x0:
                buffer.extend(payload)
            else:
                continue
            if fin:
                return bytes(buffer).decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self._send_frame(0x8, b"")
        except OSError:
            pass
        finally:
            try:
                self.sock.close()
            except OSError:
                pass


class LoopbackCDPClient:
    """JSON-RPC client over ``LoopbackWebSocket`` with torn-stream fail-closed guard."""

    def __init__(self, ws: Any, *, timeout: float = CDP_CALL_TIMEOUT_SECONDS) -> None:
        self.ws = ws
        self.timeout = float(timeout)
        self.next_id = 0
        self._broken = ""

    @property
    def broken(self) -> str:
        """Why this client can no longer be used (empty means healthy)."""
        return self._broken

    def _arm_timeout(self, seconds: float) -> None:
        sock = getattr(self.ws, "sock", None)
        if sock is not None:
            try:
                sock.settimeout(seconds)
            except OSError:  # pragma: no cover - socket already closed
                pass

    def call(self, method: str, params: Optional[Dict[str, Any]] = None,
             *, timeout: Optional[float] = None) -> Dict[str, Any]:
        if self._broken:
            raise CDPTransportError(
                f"CDP connection is unusable ({self._broken}); open a fresh page "
                "instead of retrying on a torn stream"
            )
        budget = self.timeout if timeout is None else float(timeout)
        deadline = time.monotonic() + max(0.0, budget)
        self.next_id += 1
        message_id = self.next_id
        try:
            self._arm_timeout(budget)
            self.ws.send_text(json.dumps({"id": message_id, "method": method, "params": params or {}}))
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"{method} exceeded its {budget:g}s wall-clock budget")
                self._arm_timeout(max(0.05, remaining))
                raw = self.ws.recv_text()
                if '"id"' not in raw:
                    continue
                message = json.loads(raw)
                if message.get("id") != message_id:
                    continue
                if "error" in message:
                    raise RuntimeError(f"CDP {method} failed: {message['error']}")
                return message.get("result") or {}
        except (socket.timeout, TimeoutError) as exc:
            self._broken = f"{method} timed out after {budget:.0f}s"
            raise CDPTimeout(method, budget) from exc
        except ConnectionError:
            self._broken = "connection closed"
            raise

    def evaluate(self, expression: str, *, timeout: Optional[float] = None) -> Any:
        result = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            timeout=timeout,
        )
        return (result.get("result") or {}).get("value")

    def close(self) -> None:
        self.ws.close()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


CDP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def read_limited_json(response: Any) -> Any:
    payload = response.read(MAX_CDP_MESSAGE_BYTES + 1)
    if len(payload) > MAX_CDP_MESSAGE_BYTES:
        raise RuntimeError("CDP response is too large")
    return json.loads(payload.decode("utf-8"))


def cdp_new_page(cdp_base: str, url: str, *, opener: Any = None, timeout: float = 15.0) -> str:
    """Open a new loopback CDP page tab and return its validated ``ws://`` URL."""
    _, expected_port = validate_cdp_base(cdp_base)
    http = opener if opener is not None else CDP_OPENER
    base = cdp_base.rstrip("/")
    target = f"{base}/json/new?{urllib.parse.quote(url, safe='')}"
    request = urllib.request.Request(target, method="PUT")
    try:
        with http.open(request, timeout=timeout) as response:
            payload = read_limited_json(response)
    except urllib.error.HTTPError as exc:
        if exc.code not in (404, 405):
            exc.close()
            raise
        exc.close()
        with http.open(target, timeout=timeout) as response:
            payload = read_limited_json(response)
    ws_url = payload.get("webSocketDebuggerUrl") if isinstance(payload, dict) else None
    if not ws_url:
        raise RuntimeError("CDP did not return a page websocket URL")
    validate_cdp_ws_url(str(ws_url), expected_port)
    return str(ws_url)


def cdp_existing_page(cdp_base: str, url: str, *, opener: Any = None, timeout: float = 15.0) -> str:
    """Attach to an already-open loopback CDP page tab matching ``url``."""
    _, expected_port = validate_cdp_base(cdp_base)
    http = opener if opener is not None else CDP_OPENER
    target = cdp_base.rstrip("/") + "/json/list"
    with http.open(target, timeout=timeout) as response:
        payload = read_limited_json(response)
    if not isinstance(payload, list):
        raise RuntimeError("CDP /json/list did not return an array")
    wanted = url.rstrip("/")
    for item in payload:
        if not isinstance(item, dict) or item.get("type") != "page":
            continue
        if str(item.get("url") or "").rstrip("/") != wanted:
            continue
        ws_url = str(item.get("webSocketDebuggerUrl") or "")
        validate_cdp_ws_url(ws_url, expected_port)
        return ws_url
    raise RuntimeError(
        "no already-open visible page exactly matches the capture URL; "
        "open it in the user browser or omit --attach-existing"
    )


class CDPClientTransport:
    """Map ``BrowserSession`` actions onto a ``LoopbackCDPClient`` instance."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def execute(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if action == "navigate":
            result = self.client.call("Page.navigate", {"url": str(params["url"])})
            return {"url": str(params["url"]), "frameId": result.get("frameId", "")}
        if action == "read":
            max_chars = int(params.get("max", 8000))
            snapshot = self.client.evaluate(
                "({title: document.title || '', text: (document.body && document.body.innerText) || ''})"
            ) or {}
            title = str(snapshot.get("title") or "") if isinstance(snapshot, dict) else ""
            text = str(snapshot.get("text") or "") if isinstance(snapshot, dict) else str(snapshot)
            return {"title": title, "text": text[:max_chars]}
        if action == "query":
            kind = str(params.get("kind") or "text")
            selector = str(params.get("selector") or "body")
            limit = int(params.get("limit", 200))
            selector_json = json.dumps(selector)
            if kind == "title":
                value = self.client.evaluate("document.title || ''")
            elif kind == "text":
                value = self.client.evaluate(
                    "((s) => { const el = document.querySelector(s); "
                    "return el ? (el.innerText || el.textContent || '') : null; })(%s)"
                    % selector_json)
            elif kind == "attr":
                attribute = json.dumps(str(params.get("attribute") or ""))
                value = self.client.evaluate(
                    "((s, a) => { const el = document.querySelector(s); "
                    "return el ? el.getAttribute(a) : null; })(%s, %s)"
                    % (selector_json, attribute))
            elif kind == "links":
                value = self.client.evaluate(
                    "((s, n) => Array.from(document.querySelectorAll(s))"
                    ".slice(0, n).map((el) => el.href || el.getAttribute('href') || ''))"
                    "(%s, %d)" % (selector_json, limit))
            elif kind == "count":
                value = self.client.evaluate(
                    "((s) => document.querySelectorAll(s).length)(%s)" % selector_json)
            elif kind == "html":
                value = self.client.evaluate(
                    "((s) => { const el = document.querySelector(s); "
                    "return el ? el.innerHTML : null; })(%s)" % selector_json)
            else:
                raise RuntimeError(f"unsupported query kind: {kind}")
            return {"value": value}
        if action == "evaluate":
            value = self.client.evaluate(str(params["script"]), timeout=params.get("timeout"))
            out: Dict[str, Any] = {"value": value}
            if isinstance(value, dict):
                if "title" in value:
                    out["title"] = str(value.get("title") or "")
                if "text" in value:
                    out["text"] = str(value.get("text") or "")
            return out
        if action == "screenshot":
            raw = self.client.call("Page.captureScreenshot", {"format": "png"})
            encoded = str(raw.get("data") or "")
            path = str(params.get("path") or "")
            if path and encoded:
                Path(path).write_bytes(base64.b64decode(encoded))
            return {"path": path, "data": encoded}
        if action == "scroll":
            delta_y = int(params.get("delta_y", 0))
            x = int(params.get("x", 0))
            y = int(params.get("y", 0))
            if x or y:
                self.client.call("Input.dispatchMouseEvent", {
                    "type": "mouseWheel", "x": x, "y": y, "deltaX": 0, "deltaY": delta_y,
                })
            else:
                self.client.evaluate(f"window.scrollBy(0, {delta_y})")
            return {"delta_y": delta_y}
        if action == "cdp_call":
            result = self.client.call(
                str(params["method"]),
                params.get("params") or {},
                timeout=params.get("timeout"),
            )
            return {"result": result}
        raise RuntimeError(f"unsupported CDP transport action: {action}")
