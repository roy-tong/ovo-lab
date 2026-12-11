"""Unit tests for unified browser runtime scope isolation, botwall hard-stop and audit chain."""
from __future__ import annotations

import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_runtime import browser  # noqa: E402


class FakeTransport:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = list(responses or [])

    def execute(self, action, params):
        self.calls.append((action, params))
        if self.responses:
            return self.responses.pop(0)
        return {"ok": True, "text": "clean content"}


class BrowserRuntimeTest(unittest.TestCase):
    def test_read_only_scope_forbids_writes_and_downloads(self):
        transport = FakeTransport()
        session = browser.BrowserSession(
            transport, product="askovo", scope=browser.SCOPE_READ_ONLY, site="https://reddit.com/r/test"
        )
        session.navigate("https://reddit.com/r/test")
        session.read(max_chars=500)
        with self.assertRaises(browser.ScopeViolationError):
            session.fill("textarea", "hello")
        with self.assertRaises(browser.ScopeViolationError):
            session.click("button")
        with self.assertRaises(browser.ScopeViolationError):
            session.download("https://reddit.com/file.pdf", "/tmp/x.pdf")
        self.assertEqual(2, len(transport.calls))
        self.assertTrue(session.audit.verify())
        self.assertEqual("denied", session.audit.entries[-1]["status"])

    def test_download_only_scope_allows_download_but_forbids_fill(self):
        transport = FakeTransport()
        session = browser.BrowserSession(
            transport, product="verovo", scope=browser.SCOPE_DOWNLOAD_ONLY, site="billing.openai.com"
        )
        session.download("https://billing.openai.com/invoice.pdf", "/tmp/inv.pdf")
        with self.assertRaises(browser.ScopeViolationError):
            session.fill("#email", "user@example.com")
        self.assertTrue(session.audit.verify())

    def test_write_authorized_requires_token_and_allows_writes(self):
        transport = FakeTransport()
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                transport, product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED, site="x.com"
            )
        session = browser.BrowserSession(
            transport, product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
            site="x.com", authorization_token="approved-window-001",
        )
        session.fill('[data-testid="tweetTextarea_0"]', "Update")
        session.click('[data-testid="tweetButton"]')
        self.assertEqual(2, len(transport.calls))
        self.assertTrue(session.audit.verify())

    def test_botwall_challenge_hard_stops_and_records_audit(self):
        transport = FakeTransport([{"ok": True, "text": "Please verify you are human to continue"}])
        session = browser.BrowserSession(
            transport, product="askovo", scope=browser.SCOPE_READ_ONLY, site="example.com"
        )
        with self.assertRaises(browser.ChallengeDetectedError):
            session.read()
        self.assertEqual("blocked_challenge", session.audit.entries[-1]["status"])
        self.assertTrue(session.audit.verify())

    def test_site_lane_lock_refuses_concurrent_same_site(self):
        lock = browser.SiteLaneLock()
        with lock.acquire("https://www.x.com/home", owner="growovo"):
            with self.assertRaises(browser.LaneBusyError):
                with lock.acquire("https://x.com/explore", owner="askovo"):
                    pass

    def test_audit_ledger_detects_tampering(self):
        ledger = browser.AuditLedger()
        ledger.append(product="askovo", scope="read_only", site="hn.algolia.com", action="read", status="ok")
        ledger.append(product="askovo", scope="read_only", site="hn.algolia.com", action="read", status="ok")
        self.assertTrue(ledger.verify())
        ledger._entries[0]["status"] = "tampered"
        self.assertFalse(ledger.verify())

    def test_webbridge_transport_serializes_command(self):
        seen = {}

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def opener(req, timeout=30):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return FakeResp(b'{"ok": true, "tabs": [1, 2]}')

        wb = browser.WebBridgeTransport("http://127.0.0.1:10086/command", session="ovo-test", opener=opener)
        res = wb.execute("tabs", {})
        self.assertEqual([1, 2], res["tabs"])
        self.assertEqual("ovo-test", seen["body"]["session"])
        self.assertEqual("tabs", seen["body"]["command"])

    def test_webbridge_action_wire_format_and_session_navigate_timeout(self):
        seen = {}

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def opener(req, timeout=30):
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return FakeResp(b'{"ok": true, "text": "clean"}')

        wb = browser.WebBridgeTransport(
            "http://127.0.0.1:10086/command", session="growovo", wire_format="action", opener=opener
        )
        session = browser.BrowserSession(
            wb, product="growovo", scope=browser.SCOPE_READ_ONLY, site="x.com"
        )
        session.navigate("https://x.com/home", timeout_ms=15000)
        self.assertEqual("navigate", seen["body"]["action"])
        self.assertEqual(15000, seen["body"]["args"]["timeout_ms"])
        self.assertEqual("growovo", seen["body"]["session"])
        with self.assertRaises(browser.ScopeViolationError):
            session.keys("Enter")
        with self.assertRaises(browser.ScopeViolationError):
            session.submit("button")

    def test_post_json_command_uses_growovo_payload_and_does_not_retry_4xx(self):
        import urllib.error

        seen = {}
        calls = {"count": 0}

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def opener(req, timeout=30):
            calls["count"] += 1
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return FakeResp(b'{"ok": true, "data": {"tabs": [1]}}')

        result = browser.post_json_command(
            "http://127.0.0.1:10086/command", "growovo", "list_tabs",
            {"tabId": 1}, opener=opener)
        self.assertEqual([1], result["data"]["tabs"])
        self.assertEqual({"action": "list_tabs", "args": {"tabId": 1}, "session": "growovo"},
                         seen["body"])
        self.assertEqual(1, calls["count"])

        def bad_opener(req, timeout=30):
            calls["count"] += 1
            raise urllib.error.HTTPError(
                req.full_url, 400, "bad", None,
                io.BytesIO(b'{"ok": false, "error": {"code": "bad_request"}}'))

        result = browser.post_json_command(
            "http://127.0.0.1:10086/command", "growovo", "list_tabs", {},
            retries=3, opener=bad_opener)
        self.assertEqual("bad_request", result["error"]["code"])
        self.assertEqual(2, calls["count"])


class FakePage:
    def __init__(self, text="body text"):
        self.url = "https://example.com/home"
        self._text = text
        self.filled = []
        self.clicked = []
        self.keys = []
        self.scrolled = []

    def title(self):
        return "Fake"

    def inner_text(self, selector):
        return self._text

    def goto(self, url, **kwargs):
        self.url = url

    def screenshot(self, path):
        Path(path).write_bytes(b"png")

    def fill(self, selector, text):
        self.filled.append((selector, text))

    def click(self, selector):
        self.clicked.append(selector)

    class Keyboard:
        def __init__(self, page):
            self.page = page

        def press(self, keys):
            self.page.keys.append(keys)

    @property
    def keyboard(self):
        return self.Keyboard(self)

    def wait_for_selector(self, selector, timeout=20000):
        return None

    class Mouse:
        def __init__(self, page):
            self.page = page

        def wheel(self, x, y):
            self.page.scrolled.append((x, y))

    @property
    def mouse(self):
        return self.Mouse(self)

    def expect_download(self, timeout=30000):
        page = self

        class Download:
            url = "https://example.com/receipt.csv"
            suggested_filename = "receipt.csv"

            def save_as(self, path):
                Path(path).write_bytes(b"csv")

        class Pending:
            def __init__(self):
                self.value = Download()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return Pending()


class PlaywrightTransportTest(unittest.TestCase):
    def test_read_only_cannot_fill_or_click(self):
        page = FakePage()
        session = browser.BrowserSession(
            browser.PlaywrightPageTransport(page), product="askovo",
            scope=browser.SCOPE_READ_ONLY, site="example.com")
        session.navigate("https://example.com/a")
        self.assertIn("body text", session.read()["text"])
        with self.assertRaises(browser.ScopeViolationError):
            session.fill("textarea", "x")
        with self.assertRaises(browser.ScopeViolationError):
            session.click("button")
        self.assertTrue(session.audit.verify())

    def test_write_authorized_requires_token_and_allows_writes(self):
        page = FakePage()
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                browser.PlaywrightPageTransport(page), product="growovo",
                scope=browser.SCOPE_WRITE_AUTHORIZED, site="x.com")
        session = browser.BrowserSession(
            browser.PlaywrightPageTransport(page), product="growovo",
            scope=browser.SCOPE_WRITE_AUTHORIZED, site="x.com",
            authorization_token="owner-approved")
        session.fill("textarea", "hello")
        session.click("button")
        self.assertEqual([("textarea", "hello")], page.filled)
        self.assertEqual(["button"], page.clicked)

    def test_download_only_saves_the_file_and_cannot_write(self):
        import tempfile

        page = FakePage()
        session = browser.BrowserSession(
            browser.PlaywrightPageTransport(page), product="verovo",
            scope=browser.SCOPE_DOWNLOAD_ONLY, site="example.com")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "receipt.csv"
            result = session.download("#receipt", str(target), selector="#receipt")
            self.assertEqual(b"csv", target.read_bytes())
            self.assertEqual("receipt.csv", result["suggested"])
        with self.assertRaises(browser.ScopeViolationError):
            session.fill("textarea", "x")
        self.assertTrue(session.audit.verify())

    def test_botwall_is_a_hard_stop_with_audit(self):
        page = FakePage("checking your browser before continuing")
        session = browser.BrowserSession(
            browser.PlaywrightPageTransport(page), product="askovo",
            scope=browser.SCOPE_READ_ONLY, site="example.com")
        with self.assertRaises(browser.ChallengeDetectedError):
            session.read()
        entry = session.audit.entries[-1]
        self.assertEqual("blocked_challenge", entry["status"])
        self.assertTrue(session.audit.verify())


if __name__ == "__main__":
    unittest.main()
