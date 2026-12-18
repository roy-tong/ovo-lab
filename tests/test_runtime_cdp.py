"""Unit tests for shared loopback CDP transport (ovo_runtime.cdp)."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_runtime import browser, cdp  # noqa: E402


def _ws_server_send(conn: socket.socket, text: str) -> None:
    payload = text.encode("utf-8")
    header = bytearray([0x81])
    if len(payload) < 126:
        header.append(len(payload))
    elif len(payload) < 65536:
        header.append(126)
        header += struct.pack("!H", len(payload))
    else:
        header.append(127)
        header += struct.pack("!Q", len(payload))
    conn.sendall(bytes(header) + payload)


def _ws_server_recv(conn: socket.socket) -> str:
    def read_exact(n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("eof")
            buf += chunk
        return buf

    first, second = read_exact(2)
    masked = bool(second & 0x80)
    length = second & 0x7F
    if length == 126:
        length = struct.unpack("!H", read_exact(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", read_exact(8))[0]
    mask = read_exact(4) if masked else b""
    payload = read_exact(length)
    if masked:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return payload.decode("utf-8")


class LoopbackCDPTest(unittest.TestCase):
    def test_rejects_non_loopback_endpoints(self):
        with self.assertRaises(ValueError):
            cdp.validate_cdp_base("http://example.com:9222")
        with self.assertRaises(ValueError):
            cdp.validate_cdp_ws_url("ws://10.0.0.1:9222/devtools/page/1")
        self.assertEqual(("127.0.0.1", 9222), cdp.validate_cdp_base("http://127.0.0.1:9222"))

    def test_read_only_cdp_method_classification(self):
        self.assertFalse(cdp.is_read_only_cdp_call("Runtime.evaluate", {}))
        self.assertFalse(cdp.is_read_only_cdp_call("Network.getCookies", {}))
        self.assertFalse(cdp.is_read_only_cdp_call("Page.navigate", {"url": "https://x.com"}))
        self.assertTrue(cdp.is_read_only_cdp_call("DOM.getDocument", {}))
        self.assertTrue(cdp.is_read_only_cdp_call("Page.captureScreenshot", {}))
        # Focus emulation changes what the page perceives: it is environment
        # control, not a passive read, and not a forbidden sensitive read.
        self.assertFalse(cdp.is_read_only_cdp_call("Emulation.setFocusEmulationEnabled", {"enabled": True}))
        self.assertTrue(cdp.is_environment_control_cdp_call("Emulation.setFocusEmulationEnabled", {"enabled": True}))
        self.assertEqual("environment_control", cdp.classify_cdp_method("Emulation.setFocusEmulationEnabled", {"enabled": True}))
        self.assertFalse(cdp.is_forbidden_cdp_call("Emulation.setFocusEmulationEnabled"))
        self.assertTrue(cdp.is_read_only_cdp_call("Input.dispatchMouseEvent", {"type": "mouseWheel"}))
        self.assertFalse(cdp.is_read_only_cdp_call("Input.dispatchMouseEvent", {"type": "mousePressed"}))
        self.assertFalse(cdp.is_read_only_cdp_call("Input.insertText", {"text": "hi"}))
        self.assertTrue(cdp.is_forbidden_cdp_call("Network.getCookies"))
        self.assertTrue(cdp.is_forbidden_cdp_call("Storage.getCookies"))
        self.assertTrue(cdp.is_forbidden_cdp_call("Runtime.evaluate"))

    def test_real_loopback_ws_handshake_and_session_scope(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        port = server.getsockname()[1]
        server.listen(1)

        def serve():
            conn, _ = server.accept()
            try:
                req = b""
                while b"\r\n\r\n" not in req:
                    req += conn.recv(4096)
                key = ""
                for line in req.decode("iso-8859-1").split("\r\n"):
                    if line.lower().startswith("sec-websocket-key:"):
                        key = line.split(":", 1)[1].strip()
                accept = base64.b64encode(
                    hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
                ).decode()
                conn.sendall(
                    (
                        "HTTP/1.1 101 Switching Protocols\r\n"
                        "Upgrade: websocket\r\n"
                        "Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                    ).encode("ascii")
                )
                for _ in range(3):
                    msg = json.loads(_ws_server_recv(conn))
                    method = msg["method"]
                    if method == "Runtime.evaluate":
                        res = {"result": {"value": {"title": "OK Page", "text": "hello cdp"}}}
                    elif method == "Page.captureScreenshot":
                        res = {"data": base64.b64encode(b"fake-png").decode("ascii")}
                    else:
                        res = {"ok": True}
                    _ws_server_send(conn, json.dumps({"id": msg["id"], "result": res}))
            finally:
                conn.close()
                server.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()

        ws = cdp.LoopbackWebSocket(f"ws://127.0.0.1:{port}/devtools/page/1", timeout=5)
        client = cdp.LoopbackCDPClient(ws, timeout=5)
        try:
            session = browser.BrowserSession(
                cdp.CDPClientTransport(client),
                product="askovo",
                scope=browser.SCOPE_READ_ONLY,
                site="https://example.com",
            )
            snap = session.read()
            self.assertEqual("OK Page", snap["title"])
            self.assertEqual("hello cdp", snap["text"])
            with tempfile.TemporaryDirectory() as tmp:
                shot_path = Path(tmp) / "shot.png"
                session.screenshot(str(shot_path))
                self.assertEqual(b"fake-png", shot_path.read_bytes())
            session.cdp_call("Input.dispatchMouseEvent", {"type": "mouseWheel", "deltaY": 300})
            with self.assertRaises(browser.ScopeViolationError):
                session.cdp_call("Input.insertText", {"text": "forbidden"})
            with self.assertRaises(browser.ScopeViolationError):
                session.evaluate("document.querySelector('button').click()", mutating=True)
            self.assertTrue(session.audit.verify())
        finally:
            client.close()
            thread.join(timeout=3)

    def test_cdp_new_and_existing_page_with_injected_opener(self):
        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class FakeOpener:
            def open(self, req_or_url, timeout=15):
                url = req_or_url.full_url if hasattr(req_or_url, "full_url") else str(req_or_url)
                if "/json/new" in url:
                    return FakeResp(json.dumps({
                        "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/NEW"
                    }).encode("utf-8"))
                return FakeResp(json.dumps([
                    {"type": "page", "url": "https://example.com/a",
                     "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/EXIST"}
                ]).encode("utf-8"))

        opener = FakeOpener()
        self.assertTrue(cdp.cdp_new_page("http://127.0.0.1:9222", "https://example.com/a", opener=opener).endswith("/NEW"))
        self.assertTrue(cdp.cdp_existing_page("http://127.0.0.1:9222", "https://example.com/a", opener=opener).endswith("/EXIST"))

    def test_focus_emulation_needs_session_opt_in_and_is_restored_on_close(self):
        calls = []

        class FakeTransport:
            def execute(self, action, params):
                calls.append((action, params))
                return {"ok": True}

        def dispatch(session):
            return session.dispatch(
                "cdp_call",
                {"tabId": 11, "method": "Emulation.setFocusEmulationEnabled", "params": {"enabled": True}},
                target="Emulation.setFocusEmulationEnabled",
                wire_action="cdp",
            )

        # Default: focus emulation is environment control, not a passive read.
        plain = browser.BrowserSession(FakeTransport(), product="growovo",
                                       scope=browser.SCOPE_READ_ONLY, site="x.com")
        with self.assertRaises(browser.ScopeViolationError):
            dispatch(plain)
        self.assertEqual([], calls)
        self.assertTrue(plain.audit.verify())
        plain.close()

        # Opt-in session: allowed, audited as environment_control, and the
        # emulation is switched off again when the session closes.
        opted_in = browser.BrowserSession(
            FakeTransport(), product="growovo", scope=browser.SCOPE_READ_ONLY,
            site="x.com", allow_environment_control=True,
        )
        self.assertTrue(dispatch(opted_in)["ok"])
        self.assertEqual("cdp_call", calls[-1][0])
        self.assertEqual("Emulation.setFocusEmulationEnabled", calls[-1][1]["method"])
        self.assertTrue(calls[-1][1]["params"]["enabled"])
        opted_in.close()
        self.assertEqual("cdp_call", calls[-1][0])
        self.assertEqual({"enabled": False}, calls[-1][1]["params"])
        self.assertEqual(11, calls[-1][1]["tab"])
        statuses = [(row.get("action"), row.get("status")) for row in opted_in.audit.entries]
        self.assertIn(("environment_control", "ok"), statuses)
        self.assertIn(("environment_control", "restored"), statuses)
        self.assertTrue(opted_in.audit.verify())
        # Closing twice must not re-send the restore.
        before = len(calls)
        opted_in.close()
        self.assertEqual(before, len(calls))


if __name__ == "__main__":
    unittest.main()
