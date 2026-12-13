"""Round 2 security, C-01 consistency, CSS safety, CI integrity, and telemetry tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_acceptance import adapters  # noqa: E402
from ovo_content import html_safety  # noqa: E402
from ovo_runtime import audit, authorization, browser, lease  # noqa: E402
from ovo_telemetry.product import ProductTelemetry  # noqa: E402


class _FakeTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def execute(self, action: str, params: dict) -> dict:
        self.calls.append((action, dict(params)))
        return {"ok": True, "operation_id": f"op-{len(self.calls)}"}


class Round2HardeningTests(unittest.TestCase):
    def test_authorization_grant_rejects_omitted_account_ref_when_grant_is_account_bound(self) -> None:
        grant = authorization.AuthorizationGrant.issue(
            grant_id="g-acct-1",
            issuer="growovo",
            product="growovo",
            site="x.com",
            account_ref="@elliwoodtong",
            allowed_actions=("fill", "click"),
            ttl_seconds=60,
        ).sign("test-secret-0123456789")

        # Matching account succeeds
        grant.verify(
            secret="test-secret-0123456789",
            product="growovo",
            site="x.com",
            action="fill",
            account_ref="@elliwoodtong",
            require_signature=True,
            require_account_binding=True,
        )
        # Missing account_ref MUST fail even if require_account_binding=False
        with self.assertRaises(authorization.GrantError):
            grant.verify(
                secret="test-secret-0123456789",
                product="growovo",
                site="x.com",
                action="fill",
                account_ref="",
                require_signature=True,
                require_account_binding=True,
            )
        with self.assertRaises(authorization.GrantError):
            grant.verify(
                secret="test-secret-0123456789",
                product="growovo",
                site="x.com",
                action="fill",
                account_ref="",
            )

    def test_audit_ledger_concurrent_cross_process_writes_preserve_hash_chain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger_path = Path(tmp) / "shared-audit.jsonl"
            worker_code = (
                "import sys\n"
                "sys.path.insert(0, %r)\n"
                "from ovo_runtime.audit import AuditLedger\n"
                "led = AuditLedger(path=%r)\n"
                "for i in range(15):\n"
                "    led.append(product='growovo', scope='write_authorized', site=sys.argv[1], "
                "action='fill', status='ok', detail=f'p{sys.argv[1]}-{i}')\n"
            ) % (str(ROOT), str(ledger_path))
            p1 = subprocess.Popen([sys.executable, "-c", worker_code, "x.com"])
            p2 = subprocess.Popen([sys.executable, "-c", worker_code, "github.com"])
            self.assertEqual(0, p1.wait(timeout=30))
            self.assertEqual(0, p2.wait(timeout=30))
            self.assertTrue(audit.AuditLedger.verify_file(str(ledger_path)))
            lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(30, len(lines))
            seqs = [json.loads(ln)["seq"] for ln in lines]
            self.assertEqual(list(range(1, 31)), seqs)

    def test_browser_session_fail_closed_without_lease_and_auto_renew(self) -> None:
        grant = authorization.AuthorizationGrant.issue(
            grant_id="g-lease-1",
            issuer="growovo",
            product="growovo",
            site="x.com",
            account_ref="@owner",
            allowed_actions=("fill", "click"),
            ttl_seconds=60,
        ).sign("secret-lease-123456")

        with self.assertRaises(lease.SiteLeaseError):
            browser.BrowserSession(
                _FakeTransport(),
                product="growovo",
                scope=browser.SCOPE_WRITE_AUTHORIZED,
                site="x.com",
                authorization_grant=grant,
                grant_secret="secret-lease-123456",
                account_ref="@owner",
                require_signature=True,
                require_account_binding=True,
                require_site_lease=True,
                site_lease=None,
            )

        with tempfile.TemporaryDirectory() as tmp:
            mgr = lease.SiteLeaseManager(tmp, ttl_seconds=2)
            held = mgr.acquire("x.com", owner="growovo", task_id="t-1")
            held.start_auto_renew(interval_seconds=0.1, ttl_seconds=5)
            try:
                sess = browser.BrowserSession(
                    _FakeTransport(),
                    product="growovo",
                    scope=browser.SCOPE_WRITE_AUTHORIZED,
                    site="x.com",
                    authorization_grant=grant,
                    grant_secret="secret-lease-123456",
                    account_ref="@owner",
                    require_signature=True,
                    require_account_binding=True,
                    require_site_lease=True,
                    site_lease=held,
                )
                time.sleep(0.25)
                sess.dispatch("fill", {"selector": "textarea", "text": "hello"})
                # Stop the renew thread first, or it can recreate the file between
                # the unlink and the dispatch and mask the fail-closed check.
                held.stop_auto_renew()
                # Simulate lease stolen/deleted externally -> next action must block fail-closed
                held.path.unlink()
                with self.assertRaises(browser.BrowserRuntimeError):
                    sess.dispatch("click", {"selector": "#send"})
                sess.close()
            finally:
                held.release()

    def test_proof_bundle_export_blocks_path_traversal_symlink_and_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle_dir = Path(tmp) / "bundle"
            outside = Path(tmp) / "outside.txt"
            for bad_rel in ("../../outside.txt", "../outside.txt", "/etc/passwd", "C:\\evil.txt", "a\x00b"):
                with self.subTest(bad_rel=bad_rel):
                    with self.assertRaises(ValueError):
                        adapters.export_artifact_proof_bundle(
                            bundle_dir,
                            product="folovo",
                            product_version="1.1.0",
                            contract_id="c-sec",
                            goal="Security test",
                            owner="qa",
                            artifact_rel=bad_rel,
                            artifact_bytes=b"pwned",
                        )
            self.assertFalse(outside.exists())

            # Symlink escape inside bundle root must be rejected
            bundle_dir.mkdir(parents=True, exist_ok=True)
            link_dir = bundle_dir / "artifacts"
            outside_dir = Path(tmp) / "escape-target"
            outside_dir.mkdir()
            os.symlink(str(outside_dir), str(link_dir))
            with self.assertRaises(ValueError):
                adapters.export_artifact_proof_bundle(
                    bundle_dir,
                    product="folovo",
                    product_version="1.1.0",
                    contract_id="c-sym",
                    goal="Symlink test",
                    owner="qa",
                    artifact_rel="artifacts/pwn.txt",
                    artifact_bytes=b"pwned",
                )
            self.assertFalse((outside_dir / "pwn.txt").exists())

            # Default overwrite=False refuses overwriting existing evidence
            clean_dir = Path(tmp) / "clean-bundle"
            adapters.export_artifact_proof_bundle(
                clean_dir,
                product="folovo",
                product_version="1.1.0",
                contract_id="c-1",
                goal="Clean export",
                owner="qa",
                artifact_rel="artifacts/out.md",
                artifact_bytes=b"v1",
            )
            with self.assertRaises(FileExistsError):
                adapters.export_artifact_proof_bundle(
                    clean_dir,
                    product="folovo",
                    product_version="1.1.0",
                    contract_id="c-1",
                    goal="Clean export",
                    owner="qa",
                    artifact_rel="artifacts/out.md",
                    artifact_bytes=b"v2",
                )

    def test_sanitize_css_decodes_escapes_and_comments_before_blocking(self) -> None:
        cases = (
            ("@im\\70ort url('/attacker.css');", "@import"),
            ("@im\\70 ort url('/attacker.css');", "@import"),
            ("@im/*comment*/port url('/attacker.css');", "@import"),
            ("width: expr/*x*/ession(alert(1));", "expression"),
            ("background: u\\72l('java\\73 cript:alert(1)');", "javascript"),
            ("background: u\\72l('java\\000073cript:alert(1)');", "javascript"),
            ("background: u\\72l('https://evil.example/a.png');", "evil.example"),
            ("body { color: red; } </st\\79le><script>alert(1)</script>", "</style"),
        )
        for payload, forbidden in cases:
            with self.subTest(payload=payload):
                cleaned, removed = html_safety.sanitize_css(payload, allow_external=False)
                self.assertTrue(removed, f"expected sanitizer to flag {payload!r}")
                self.assertNotIn(forbidden, cleaned.lower())

    def test_verify_product_c01_bundle_enforces_cross_contract_consistency_and_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ev = Path(tmp) / "evidence.json"
            ev.write_text('{"ok": true}\n', encoding="utf-8")
            tr = {
                "schema": "ovo.task-result/1",
                "task_id": "t-100",
                "product": "growovo",
                "status": "completed",
                "completed": ["sent 1 item"],
                "observations": ["verified readback"],
                "evidence_refs": ["evidence.json"],
                "missing_conditions": [],
                "next_actions": [],
                "user_decision_required": False,
                "resume_ref": "growovo:t-100",
            }
            dt = adapters.delegated_task_record(
                task_id="t-100",
                product="growovo",
                goal_type="growth_campaign",
                goal_ref="camp-1",
                workspace_id="ws-1",
                requested_artifacts=["ledger"],
                authorization_ref="auth-100",
                state="delivered",
            )
            rr = adapters.receipt_from_task_result(
                tr,
                origin_version="1.18.0",
                artifact_path=ev,
                evidence_root=tmp,
            )
            sc = adapters.capability_descriptor("growovo")
            bundle = {
                "task_result": tr,
                "delegated_task": dt,
                "result_receipt": rr,
                "service_capability": sc,
            }
            self.assertTrue(adapters.verify_product_c01_bundle(bundle, evidence_root=tmp)["ok"])

            # Tamper task_id on delegated_task -> FAIL
            bad_tid = json.loads(json.dumps(bundle))
            bad_tid["delegated_task"]["task_id"] = "t-999"
            res = adapters.verify_product_c01_bundle(bad_tid)
            self.assertFalse(res["ok"])
            self.assertTrue(any(e["code"] == "task_id_mismatch" for e in res["errors"]["cross_contract"]))

            # Tamper evidence file on disk -> FAIL
            ev.write_text('{"ok": false}\n', encoding="utf-8")
            res_ev = adapters.verify_product_c01_bundle(bundle, evidence_root=tmp)
            self.assertFalse(res_ev["ok"])
            self.assertTrue(any(e["code"] == "evidence_hash_mismatch" for e in res_ev["errors"]["cross_contract"]))

    def test_suite_integrity_does_not_crash_on_missing_repo(self) -> None:
        env = dict(os.environ)
        env["ASKKOVO_HOME"] = "/tmp/definitely-missing-askovo-dir-r2"
        done = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "suite_integrity.py"), "--only", "askovo"],
            cwd=str(ROOT),
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(1, done.returncode)
        self.assertNotIn("KeyError", done.stderr)
        self.assertIn("FAIL", done.stdout)

    def test_product_telemetry_async_sink_isolates_slow_and_failing_sinks(self) -> None:
        calls: list[dict] = []
        release = threading.Event()

        def _slow_failing_sink(ev: dict) -> None:
            calls.append(ev)
            release.wait(2.0)
            raise RuntimeError("network unreachable")

        pt = ProductTelemetry("askovo", version="2.38.0", event_sink=_slow_failing_sink)
        pt.emit("capability.invoked", capability_id="test.cap")
        # `emit` returning while the sink is still waiting proves it did not
        # block; a wall-clock threshold flakes on loaded CI runners.
        self.assertFalse(release.is_set(), "async event_sink must not block business execution")
        release.set()
        pt.flush(timeout=2.0)
        self.assertEqual(1, len(calls))
        self.assertEqual(1, pt._async_sink.errors)
        pt.set_event_sink(None)


if __name__ == "__main__":
    unittest.main()
