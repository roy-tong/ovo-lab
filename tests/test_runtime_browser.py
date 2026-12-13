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


def write_grant(product="growovo", site="x.com", actions=("fill", "click", "navigate", "read"),
                targets=("x.com",), ttl_seconds=600):
    return browser.AuthorizationGrant.issue(
        grant_id="grant-%s" % product, issuer="test-owner", product=product, site=site,
        allowed_actions=actions, allowed_targets=targets, ttl_seconds=ttl_seconds)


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

    def test_write_authorized_requires_grant_and_allows_writes(self):
        transport = FakeTransport()
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                transport, product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED, site="x.com"
            )
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                transport, product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com", authorization_token="approved-window-001")
        session = browser.BrowserSession(
            transport, product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
            site="x.com", authorization_grant=write_grant(),
        )
        session.fill('[data-testid="tweetTextarea_0"]', "Update")
        session.click('[data-testid="tweetButton"]')
        self.assertEqual(2, len(transport.calls))
        self.assertTrue(session.audit.verify())
        self.assertEqual("grant-growovo", session.audit.entries[-1]["grant_id"])

    def test_grant_is_rechecked_on_every_write(self):
        transport = FakeTransport()
        grant = write_grant(actions=("fill",))
        session = browser.BrowserSession(
            transport, product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
            site="x.com", authorization_grant=grant)
        session.fill("textarea", "hello")
        with self.assertRaises(browser.ScopeViolationError):
            session.click("button")
        self.assertEqual("denied", session.audit.entries[-1]["status"])

    def test_grant_site_and_product_mismatch_are_refused(self):
        transport = FakeTransport()
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                transport, product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="linkedin.com", authorization_grant=write_grant(site="x.com"))
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                transport, product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com", authorization_grant=write_grant(product="verovo", site="x.com"))

    def test_read_only_evaluate_requires_pinned_script(self):
        transport = FakeTransport()
        session = browser.BrowserSession(
            transport, product="askovo", scope=browser.SCOPE_READ_ONLY, site="example.com")
        with self.assertRaises(browser.ScopeViolationError):
            session.evaluate("document.body.innerText")
        catalog = browser.ReadScriptCatalog(["document.title"])
        session = browser.BrowserSession(
            transport, product="askovo", scope=browser.SCOPE_READ_ONLY, site="example.com",
            read_script_catalog=catalog)
        session.evaluate("document.title")
        with self.assertRaises(browser.ScopeViolationError):
            session.evaluate("document.body.innerText")

    def test_read_only_cdp_cookies_and_scripts_are_refused(self):
        transport = FakeTransport()
        session = browser.BrowserSession(
            transport, product="askovo", scope=browser.SCOPE_READ_ONLY, site="example.com")
        with self.assertRaises(browser.ScopeViolationError):
            session.cdp_call("Network.getCookies")
        with self.assertRaises(browser.ScopeViolationError):
            session.cdp_call("Runtime.evaluate", {"expression": "document.cookie"})
        session.cdp_call("DOM.getDocument")
        self.assertEqual("denied", session.audit.entries[-2]["status"])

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


    def test_write_transport_failure_is_not_retried(self):
        import urllib.error

        seen = {"count": 0}

        def timeout_opener(req, timeout=30):
            seen["count"] += 1
            raise urllib.error.URLError("timed out")

        result = browser.post_json_command(
            "http://127.0.0.1:10086/command", "growovo", "publish", {"text": "hello"},
            retries=3, opener=timeout_opener)
        self.assertFalse(result["ok"])
        self.assertEqual("indeterminate", result["error"]["code"])
        self.assertFalse(result["error"]["retryable"])
        self.assertEqual(1, seen["count"])
        self.assertTrue(result["operation_id"])

    def test_read_transport_failure_retries(self):
        import urllib.error

        seen = {"count": 0}

        def timeout_opener(req, timeout=30):
            seen["count"] += 1
            raise urllib.error.URLError("timed out")

        result = browser.post_json_command(
            "http://127.0.0.1:10086/command", "growovo", "list_tabs", {},
            retries=3, opener=timeout_opener)
        self.assertFalse(result["ok"])
        self.assertEqual("transport", result["error"]["code"])
        self.assertEqual(3, seen["count"])

    def test_audit_ledger_persists_a_verifiable_chain(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            ledger = browser.AuditLedger(str(path))
            ledger.append(product="askovo", scope="read_only", site="example.com",
                          action="read", status="ok", task_id="t1")
            ledger.append(product="askovo", scope="read_only", site="example.com",
                          action="read", status="ok", task_id="t1")
            self.assertTrue(ledger.verify())
            self.assertTrue(browser.AuditLedger.verify_file(str(path)))
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(2, len(lines))

    def test_site_lease_is_exclusive_across_managers(self):
        import tempfile

        from ovo_runtime import lease

        with tempfile.TemporaryDirectory() as tmp:
            first = lease.SiteLeaseManager(tmp)
            second = lease.SiteLeaseManager(tmp)
            held = first.acquire("https://x.com/home", owner="growovo", task_id="job-1")
            with self.assertRaises(lease.SiteLeaseError):
                second.acquire("https://www.x.com/explore", owner="askovo", task_id="job-2")
            held.verify()
            held.release()
            taken = second.acquire("https://x.com/home", owner="askovo", task_id="job-2")
            taken.release()

    def test_session_lease_blocks_other_processes_until_close(self):
        import tempfile

        from ovo_runtime import lease

        with tempfile.TemporaryDirectory() as tmp:
            manager = lease.SiteLeaseManager(tmp)
            held = manager.acquire("x.com", owner="growovo", task_id="job-1")
            session = browser.BrowserSession(
                FakeTransport(), product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com", authorization_grant=write_grant(), site_lease=held,
                task_id="job-1")
            session.fill("textarea", "hello")
            other = lease.SiteLeaseManager(tmp)
            with self.assertRaises(lease.SiteLeaseError):
                other.acquire("x.com", owner="verovo", task_id="job-2")
            session.close()
            other.acquire("x.com", owner="verovo", task_id="job-2").release()

    def test_grant_task_and_plan_binding_are_rechecked(self):
        plan = "sha256:" + "a" * 64
        grant = browser.AuthorizationGrant.issue(
            grant_id="grant-task-1", issuer="test", product="growovo",
            site="x.com", account_ref="@owner", task_id="TASK-1",
            plan_sha256=plan, allowed_actions=("fill",), ttl_seconds=600,
        ).sign("secret")
        grant.verify(secret="secret", account_ref="@owner", task_id="TASK-1", plan_sha256=plan)
        with self.assertRaises(browser.GrantError):
            grant.verify(secret="secret", account_ref="@owner", task_id="TASK-2", plan_sha256=plan)
        with self.assertRaises(browser.GrantError):
            grant.verify(secret="secret", account_ref="@owner", task_id="TASK-1", plan_sha256="")
        with self.assertRaises(browser.GrantError):
            grant.verify(secret="secret", account_ref="@owner", task_id="TASK-1",
                         plan_sha256="sha256:" + "b" * 64)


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

    def test_write_authorized_requires_grant_and_allows_writes(self):
        page = FakePage()
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                browser.PlaywrightPageTransport(page), product="growovo",
                scope=browser.SCOPE_WRITE_AUTHORIZED, site="x.com")
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                browser.PlaywrightPageTransport(page), product="growovo",
                scope=browser.SCOPE_WRITE_AUTHORIZED, site="x.com",
                authorization_token="owner-approved")
        session = browser.BrowserSession(
            browser.PlaywrightPageTransport(page), product="growovo",
            scope=browser.SCOPE_WRITE_AUTHORIZED, site="x.com",
            authorization_grant=write_grant())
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

    def test_site_lease_wait_seconds_polls_until_released(self):
        import tempfile
        import threading
        import time
        from ovo_runtime.lease import SiteLeaseManager

        with tempfile.TemporaryDirectory() as tmp:
            holder = SiteLeaseManager(tmp, ttl_seconds=30, wait_seconds=0.0)
            waiter = SiteLeaseManager(tmp, ttl_seconds=30, wait_seconds=1.5, poll_seconds=0.05)
            lease1 = holder.acquire("x.com", owner="askovo", task_id="t1")

            def _release_soon():
                time.sleep(0.15)
                lease1.release()

            t = threading.Thread(target=_release_soon, daemon=True)
            t.start()
            lease2 = waiter.acquire("x.com", owner="growovo", task_id="t2")
            t.join(timeout=2)
            self.assertEqual("growovo", lease2.owner)
            lease2.release()

    def test_persisted_audit_ledger_continues_hash_chain_across_sessions(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "audit.jsonl")
            ledger1 = browser.AuditLedger(path=path)
            ledger1.append(product="askovo", scope="read_only", site="example.com",
                           action="navigate", status="ok")
            ledger2 = browser.AuditLedger(path=path)
            entry2 = ledger2.append(product="askovo", scope="read_only", site="example.com",
                                    action="read", status="ok")
            self.assertEqual(2, entry2["seq"])
            self.assertEqual(ledger1.entries[0]["entry_hash"], entry2["prev_hash"])
            self.assertTrue(browser.AuditLedger.verify_file(path))

    def test_grant_signature_account_issuer_targets_and_dynamic_revocation(self):
        import tempfile
        from datetime import datetime, timezone
        from ovo_runtime.authorization import AuthorizationGrant, RevocationRegistry, script_sha256

        secret = "top-secret-key"
        script = "return 1;"
        grant = AuthorizationGrant.issue(
            grant_id="g-sig-1",
            issuer="growovo-control",
            product="growovo",
            site="x.com",
            account_ref="@elliwoodtong",
            allowed_actions=("navigate", "click", "evaluate", "cdp_call"),
            allowed_targets=("x.com",),
            allowed_script_hashes=(script_sha256(script),),
            allowed_cdp_methods=("Input.insertText",),
            ttl_seconds=600,
        ).sign(secret)
        # Wrong signature secret fails
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                FakeTransport(), product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com", authorization_grant=grant, grant_secret="wrong",
                account_ref="@elliwoodtong", trusted_issuers=("growovo-control",),
                require_signature=True,
            )
        # Untrusted issuer fails
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                FakeTransport(), product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com", authorization_grant=grant, grant_secret=secret,
                account_ref="@elliwoodtong", trusted_issuers=("other-issuer",),
                require_signature=True,
            )
        # Account mismatch fails
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                FakeTransport(), product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com", authorization_grant=grant, grant_secret=secret,
                account_ref="@other-account", trusted_issuers=("growovo-control",),
                require_signature=True,
            )
        # Valid signed session with dynamic revocation registry
        with tempfile.TemporaryDirectory() as tmp:
            registry = RevocationRegistry(str(Path(tmp) / "revoked.jsonl"))
            audit = browser.AuditLedger(family_trace_id="trace-r01")
            session = browser.BrowserSession(
                FakeTransport(), product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com", authorization_grant=grant, grant_secret=secret,
                account_ref="@elliwoodtong", trusted_issuers=("growovo-control",),
                require_signature=True, revocation_checker=registry.is_revoked,
                audit=audit, task_id="task-r01",
            )
            session.navigate("https://x.com/home")
            # Target outside allowed_targets fails
            with self.assertRaises(browser.ScopeViolationError):
                session.navigate("https://evil.example/phish")
            # Unpinned script fails even under write_authorized
            with self.assertRaises(browser.ScopeViolationError):
                session.evaluate("alert(1)")
            # Forbidden sensitive CDP fails even if grant exists
            with self.assertRaises(browser.ScopeViolationError):
                session.cdp_call("DOMStorage.getDOMStorageItems")
            with self.assertRaises(browser.ScopeViolationError):
                session.cdp_call("Network.getResponseBody")
            # Dynamic revocation stops subsequent actions immediately
            registry.revoke("g-sig-1", reason="user cancelled")
            with self.assertRaises(browser.ScopeViolationError):
                session.click("#post")
            self.assertEqual("trace-r01", audit.entries[-1]["family_trace_id"])
            self.assertTrue(audit.verify())
        # Expired grant fails
        past = datetime(2020, 1, 1, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
        expired = AuthorizationGrant.issue(
            grant_id="g-exp", issuer="growovo", product="growovo", site="x.com",
            ttl_seconds=1, issued_at=past,
        )
        with self.assertRaises(browser.ScopeViolationError):
            browser.BrowserSession(
                FakeTransport(), product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com", authorization_grant=expired,
            )

    def test_audit_distinguishes_timeout_indeterminate_lane_busy_and_closed(self):
        from ovo_runtime.authorization import AuthorizationGrant

        class FlakyTransport:
            def __init__(self, exc):
                self.exc = exc

            def execute(self, action, params):
                raise self.exc

        grant = AuthorizationGrant.issue(
            grant_id="g-audit", issuer="growovo", product="growovo", site="x.com",
            allowed_actions=("click", "read"),
        )
        s_ind = browser.BrowserSession(
            FlakyTransport(browser.IndeterminateWriteError("lost", operation_id="op-99", action="click")),
            product="growovo", scope=browser.SCOPE_WRITE_AUTHORIZED, site="x.com",
            authorization_grant=grant,
        )
        with self.assertRaises(browser.IndeterminateWriteError):
            s_ind.click("#send")
        self.assertEqual("indeterminate", s_ind.audit.entries[-1]["status"])
        self.assertEqual("op-99", s_ind.audit.entries[-1]["operation_id"])

        s_to = browser.BrowserSession(
            FlakyTransport(TimeoutError("slow")),
            product="askovo", scope=browser.SCOPE_READ_ONLY, site="x.com",
        )
        with self.assertRaises(TimeoutError):
            s_to.read()
        self.assertEqual("timeout", s_to.audit.entries[-1]["status"])
        s_to.close()
        with self.assertRaises(browser.BrowserRuntimeError):
            s_to.read()
        self.assertEqual("denied", s_to.audit.entries[-1]["status"])
        self.assertTrue(s_to.audit.verify())

    def test_webbridge_command_wire_sends_operation_id_on_writes(self):
        sent = []

        def failing_opener(req, timeout=0):
            sent.append(json.loads(req.data.decode("utf-8")))
            raise TimeoutError("lost ack")

        transport = browser.WebBridgeTransport(
            "http://127.0.0.1:10086/command", wire_format="command",
            retries=3, opener=failing_opener,
        )
        with self.assertRaises(browser.IndeterminateWriteError) as ctx:
            transport.execute("click", {"selector": "#post"})
        self.assertEqual(1, len(sent))
        self.assertTrue(sent[0].get("operation_id"))
        self.assertEqual(sent[0]["operation_id"], ctx.exception.operation_id)


if __name__ == "__main__":
    unittest.main()
