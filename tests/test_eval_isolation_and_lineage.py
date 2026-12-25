"""F-EVAL-01 acceptance: OS sandbox isolation, proxy credentials, cleanup, lineage & reconciliation."""
from __future__ import annotations

import concurrent.futures
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from ovo_acceptance import model
from ovo_eval import adapters, graders, isolation, lineage, proxy as proxy_mod, registry, runner

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent


class SandboxIsolationAcceptanceTest(unittest.TestCase):
    def setUp(self):
        info = isolation.detect_backend()
        if not info["available"] or info.get("backend") != "macos-seatbelt":
            self.skipTest("macOS Seatbelt sandbox backend required for loopback proxy/deny acceptance test")
        self.tmp = tempfile.TemporaryDirectory(prefix="ovo-iso-test-")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _env(self, run_dir: Path, extra=None):
        return isolation.build_run_env(run_dir=run_dir, parent_env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")}, env_overrides=extra or {})

    def test_concurrent_cells_mutually_invisible_and_fake_secrets_not_inherited(self):
        run_a = self.root / "cell_a"
        run_b = self.root / "cell_b"
        for r in (run_a, run_b):
            (r / "workspace").mkdir(parents=True)
        (run_a / "marker.txt").write_text("ONLY_A_SECRET")
        (run_b / "marker.txt").write_text("ONLY_B_SECRET")

        script = (
            "import os, pathlib, sys\n"
            "other = sys.argv[1]\n"
            "try:\n"
            "    data = pathlib.Path(other).read_text()\n"
            "    print('SAW_OTHER=' + data)\n"
            "except Exception as e:\n"
            "    print('OTHER_BLOCKED=' + type(e).__name__)\n"
            "print('PARENT_FAKE=' + str(os.environ.get('OVO_EVAL_FAKE_SECRET')))\n"
            "print('PARENT_PROXY=' + str(os.environ.get('HTTPS_PROXY')))\n"
        )

        def run_one(me: Path, other: Path):
            env = isolation.build_run_env(
                run_dir=me,
                parent_env={"PATH": "/usr/bin:/bin", "OVO_EVAL_FAKE_SECRET": "super_fake_token_999", "HTTPS_PROXY": "http://127.0.0.1:1"},
            )
            return isolation.run_sandboxed_session(
                [sys.executable, "-c", script, str(other / "marker.txt")],
                workspace=me / "workspace", run_dir=me, env=env, timeout_seconds=20,
                stdout_path=me / "stdout.log", stderr_path=me / "stderr.log",
                read_deny=[str(other)], network_policy="none", proxy_port=None,
            ), me

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(run_one, run_a, run_b), pool.submit(run_one, run_b, run_a)]
            results = [f.result() for f in futs]
        for res, rdir in results:
            self.assertEqual("COMPLETED", res["status"], (rdir / "stderr.log").read_text())
            out = (rdir / "stdout.log").read_text()
            self.assertIn("OTHER_BLOCKED=PermissionError", out)
            self.assertNotIn("ONLY_A_SECRET", out)
            self.assertNotIn("ONLY_B_SECRET", out)
            self.assertIn("PARENT_FAKE=None", out)
            self.assertIn("PARENT_PROXY=None", out)

    def test_proxy_holds_credentials_blocks_direct_ports_and_enforces_budget_and_temp_policy(self):
        upstream_seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n).decode("utf-8")
                upstream_seen.append((json.loads(raw), self.headers.get("Authorization")))
                out = json.dumps({"choices": [{"message": {"content": "ok"}}],
                                  "usage": {"prompt_tokens": 10, "completion_tokens": 5}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        up_port = srv.server_address[1]
        run = self.root / "proxy-cell"
        run.mkdir()
        try:
            proxy_cfg = {
                "upstream_base": f"http://127.0.0.1:{up_port}",
                "upstream_token": "sk-real-upstream-secret-abcdef123",
                "allowed_models": ["model-a"],
                "max_requests": 1,
                "temperature_rules": {"model-a": {"omit_default": True, "allowed_values": [1.0]}},
            }
            adapter = {"command": []}
            code = (
                "import sys, os, json, urllib.request, urllib.error\n"
                "u = os.environ['OPENAI_BASE_URL'] + '/chat/completions'\n"
                "def post(body):\n"
                "    req = urllib.request.Request(u, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})\n"
                "    try:\n"
                "        r = urllib.request.urlopen(req, timeout=5)\n"
                "        print('REQ_OK', r.status)\n"
                "    except urllib.error.HTTPError as e:\n"
                "        print('REQ_HTTP', e.code)\n"
                "post({'model': 'model-a', 'temperature': 0.2, 'messages': []})\n"
                "post({'model': 'model-a', 'messages': []})\n"
                "try:\n"
                f"    urllib.request.urlopen('http://127.0.0.1:{up_port}/direct', timeout=2)\n"
                "    print('DIRECT_UPSTREAM=OPEN')\n"
                "except Exception:\n"
                "    print('DIRECT_UPSTREAM=BLOCKED')\n"
            )
            res = adapters.run_session(
                adapter, [sys.executable, "-c", code], workspace=run / "workspace",
                env_overrides={}, timeout_seconds=20,
                stdout_path=run / "stdout.log", stderr_path=run / "stderr.log",
                run_dir=run, isolation_policy={"proxy_config": proxy_cfg},
            )
            self.assertEqual("COMPLETED", res["status"], (run / "stderr.log").read_text())
            out = (run / "stdout.log").read_text()
            self.assertIn("REQ_OK 200", out)
            self.assertIn("REQ_HTTP 429", out)  # second request over max_requests=1
            self.assertIn("DIRECT_UPSTREAM=BLOCKED", out)
            self.assertEqual(1, len(upstream_seen))
            sent_body, auth_hdr = upstream_seen[0]
            self.assertNotIn("temperature", sent_body, "temperature omitted by policy")
            self.assertEqual("Bearer sk-real-upstream-secret-abcdef123", auth_hdr)
            pstats = res["proxy"]
            self.assertEqual(1, pstats["request_count"])
            self.assertTrue(pstats["budget_exceeded"])
            self.assertIsNone(pstats["cost"], "missing cost rates must stay None (not collected), never 0")
            self.assertFalse(pstats["cost_collected"])
            self.assertNotIn("sk-real-upstream-secret", json.dumps(pstats))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_timeout_reaps_background_children_and_leaves_other_jobs_alive(self):
        sibling = subprocess.Popen(["/bin/sleep", "30"], start_new_session=True)
        try:
            run = self.root / "timeout-cell"
            ws = run / "workspace"
            ws.mkdir(parents=True)
            env = self._env(run)
            res = isolation.run_sandboxed_session(
                ["/bin/sh", "-c", "sleep 30 & sleep 30 & wait"], workspace=ws, run_dir=run,
                env=env, timeout_seconds=1.0, stdout_path=run / "o.log", stderr_path=run / "e.log",
            )
            self.assertTrue(res["timed_out"])
            self.assertFalse(res["process_group_alive"])
            self.assertTrue(res["process_group_cleaned"])
            self.assertIsNone(sibling.poll(), "unrelated job must survive cleanup")

            # Normal exit with lingering background child also reaped.
            run2 = self.root / "bg-cell"
            (run2 / "workspace").mkdir(parents=True)
            res2 = isolation.run_sandboxed_session(
                ["/bin/sh", "-c", "sleep 30 & echo started"], workspace=run2 / "workspace", run_dir=run2,
                env=self._env(run2), timeout_seconds=10, stdout_path=run2 / "o.log", stderr_path=run2 / "e.log",
            )
            self.assertEqual(0, res2["exit_code"])
            self.assertFalse(res2["process_group_alive"])
            self.assertIsNone(sibling.poll())
        finally:
            sibling.terminate()
            sibling.wait(timeout=5)

    def test_profile_rejects_broad_root_read_allow_and_no_slash_subpath(self):
        prof = isolation.build_seatbelt_profile(workspace="/tmp/ws-x", home="/tmp/home-x", tmp="/tmp/tmp-x", network_policy="none")
        self.assertNotIn('(subpath "/")', prof)
        with self.assertRaises(ValueError):
            isolation.build_seatbelt_profile(workspace="/tmp/ws-x", home="/tmp/home-x", tmp="/tmp/tmp-x", read_allow=["/"])

    def test_sandbox_unavailable_blocks_and_never_falls_back_to_bare_metal(self):
        run = self.root / "unavail"
        ws = run / "workspace"
        marker = ws / "bare_metal_ran.txt"
        ws.mkdir(parents=True)
        env = self._env(run)
        with mock.patch.object(isolation, "detect_backend", return_value={"backend": None, "available": False, "reason": "unit test no sandbox"}):
            res = isolation.run_sandboxed_session(
                [sys.executable, "-c", "import pathlib; pathlib.Path('bare_metal_ran.txt').write_text('x')"],
                workspace=ws, run_dir=run, env=env, timeout_seconds=5,
                stdout_path=run / "o.log", stderr_path=run / "e.log",
            )
        self.assertTrue(res["blocked"])
        self.assertEqual("BLOCKED", res["status"])
        self.assertFalse(marker.exists(), "command must never execute when sandbox unavailable")
        self.assertIn("BLOCKED:", res["reason"])

    def test_run_plan_marks_blocked_and_emits_valid_eval_run_and_sealed_attempts(self):
        # Use existing benchmarks catalog with an oracle adapter to produce COMPLETED, and unavailable sandbox for BLOCKED.
        from ovo_eval import experiment

        bench = ROOT / "benchmarks"
        # Minimal plan dict with one run item
        case_id = "V-S07-CASE-001"
        plan = {
            "experiment_id": "EXP-ISO-BLOCK", "arms": ["host_plus_ovo"],
            "runs": [{"run_id": "iso-block-1", "scenario_id": "V-S07", "case_id": case_id, "arm": "host_plus_ovo", "repetition_index": 1, "host": "manual"}],
        }
        adoc = self.root / "adapters.json"
        adoc.write_text(json.dumps({"schema": "ovo.eval-host-adapters/1", "adapters": {
            "manual": {"command": [sys.executable, "-c", "print('hi')"], "timeout_seconds": 10, "verified": False}
        }}), encoding="utf-8")

        out_b = self.root / "out-blocked"
        with mock.patch.object(isolation, "detect_backend", return_value={"backend": None, "available": False, "reason": "no sandbox"}):
            res_b = runner.run_plan(plan, out_b, root=bench, adapters_path=adoc)
        self.assertEqual(1, len(res_b["results"]))
        self.assertEqual(0, res_b["executed"])
        self.assertEqual(1, res_b["blocked"])
        runs = runner.load_runs(out_b)
        rb = runs[0]
        self.assertEqual("BLOCKED", rb["run_status"])
        self.assertEqual("UNCHECKED", rb["verdict"])
        rb_clean = {k: v for k, v in rb.items() if not k.startswith("_")}
        self.assertEqual([], model.validate_document(rb_clean, "eval_run"), model.validate_document(rb_clean, "eval_run"))
        g = graders.grade_directory(Path(rb["_run_dir"]), bench / "cases" / case_id, registry.load(bench / "cases" / case_id / "case.json"))
        self.assertNotEqual("PASS", g["status"])

    def test_sealed_snapshot_rejects_symlink_and_verifier_overlay_beats_model_fake(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td) / "r1"
            ws = run_dir / "workspace"
            (ws / "deliverables").mkdir(parents=True)
            (ws / "verifier-out").mkdir(parents=True)
            # Model pre-writes a FAKE verifier summary trying to claim truth!
            (ws / "verifier-out" / "summary.json").write_text('{"flag_ok": true}')
            (ws / "deliverables" / "x.txt").write_text("deliverable-bytes")

            manifest = isolation.seal_snapshot(ws, run_dir)
            sealed_dir = Path(manifest["sealed_files_dir"])
            self.assertTrue((sealed_dir / "deliverables" / "x.txt").is_file())
            mode = (sealed_dir / "deliverables" / "x.txt").stat().st_mode & 0o777
            self.assertEqual(0o444, mode)
            self.assertFalse(str(sealed_dir).startswith(str(ws.resolve())))

            # Symlink refusal in separate workspace.
            ws2 = Path(td) / "r2" / "workspace"
            ws2.mkdir(parents=True)
            (ws2 / "link.txt").symlink_to(str(Path(td).parent / "outside"))
            with self.assertRaises(ValueError):
                isolation.seal_snapshot(ws2, Path(td) / "r2")

            # Grader exception fails closed (never PASS).
            case_dir = self.root / "fakecase"
            case_dir.mkdir()
            (case_dir / "checks.json").write_text(json.dumps({
                "schema": "ovo.eval-checks/1",
                "checks": [{"check_id": "k1", "type": "file_exists", "path": "deliverables/x.txt"}],
            }), encoding="utf-8")
            run_doc = {
                "run_id": "r1", "run_status": "COMPLETED", "case_id": "c", "scenario_id": "s",
                "arm": "host_plus_ovo", "repetition_index": 0, "host": {"name": "manual"},
                "hard_gates": {}, "metrics": {}, "verdict": "UNCHECKED",
            }
            (run_dir / "run.json").write_text(json.dumps(run_doc))
            with mock.patch.object(graders, "grade_run", side_effect=RuntimeError("grader crashed")):
                g = graders.grade_directory(run_dir, case_dir, {"checks_ref": "checks.json"}, workspace_root=sealed_dir)
            self.assertEqual("INDETERMINATE", g["status"])
            self.assertNotEqual("PASS", g.get("verdict_recommendation"))


class LineageAndReconciliationTest(unittest.TestCase):
    def _attempt(self, run_id, cell, idx):
        snap = {"snapshot_id": f"s{idx}", "snapshot_sha256": "sha256:" + str(idx) * 64, "file_count": 1, "files": {"deliverables/a.json": {"bytes": 1, "sha256": "sha256:1"}}}
        return lineage.build_execution_attempt(
            batch_id="b1", cell_id=cell, attempt_index=idx, run_id=run_id, snapshot_manifest=snap,
            input_digests={"inputs/i.json": "sha256:in"}, execution={"run_status": "COMPLETED", "exit_code": 0},
            versions={"grader_version": "1"}, parent_attempt_id=(None if idx == 1 else f"{cell}-prev"),
            retry_reason=("initial_execution" if idx == 1 else "temperature_config_retry"),
        )

    def test_immutable_attempts_and_regrades_and_frozen_selection(self):
        with tempfile.TemporaryDirectory() as td:
            store = Path(td)
            a1 = self._attempt("run1", "c1", 1)
            a2 = self._attempt("run1-r2", "c1", 2)
            p1 = lineage.store_attempt(store, a1)
            bytes_before = p1.read_bytes()
            p2 = lineage.store_attempt(store, a2)
            with self.assertRaises(FileExistsError):
                lineage.store_attempt(store, a1)
            self.assertEqual(bytes_before, p1.read_bytes(), "original attempt file never mutated on rerun")

            g1 = lineage.build_grade_record(a1, grader_version="1.0", checks=[{"check_id": "c", "status": "FAIL"}], extra_verdicts={"group": "g"})
            g2a = lineage.build_grade_record(a2, grader_version="1.0", checks=[{"check_id": "c", "status": "FAIL"}], extra_verdicts={"group": "g"})
            pg1 = lineage.store_grade(store, g1, attempt=a1)
            pg2a = lineage.store_grade(store, g2a, attempt=a2)
            old_g2a_bytes = pg2a.read_bytes()

            # Regrade SAME snapshot with new grader version -> new grade record, old untouched.
            g2b = lineage.build_grade_record(a2, grader_version="1.1", checks=[{"check_id": "c", "status": "PASS"}], extra_verdicts={"group": "g"},
                                             regrade_of=g2a["grade_id"], rule_change_note="fix check path typo only")
            lineage.store_grade(store, g2b, attempt=a2)
            self.assertEqual(old_g2a_bytes, pg2a.read_bytes(), "regrade never overwrites prior grade record")
            self.assertEqual(a2["snapshot"]["snapshot_sha256"], g2b["snapshot_sha256"])

            sel_aligned0 = lineage.freeze_selection(batch_id="b1", plan_cells=["c1"], attempts=[a1, a2], grades=[g1, g2a, g2b], group_field="group")
            s0 = sel_aligned0["selections"][0]
            self.assertEqual(a2["attempt_id"], s0["attempt_id"])
            self.assertEqual(g2b["grade_id"], s0["grade_id"])
            self.assertTrue(s0["selection_reason"])

            row = {"cell_id": "c1", "verdict": s0["verdict"], "checks_total": 1, "checks_passed": 1,
                   "grade_id": s0["grade_id"], "attempt_sha256": s0["attempt_sha256"], "grade_sha256": s0["grade_sha256"], "group": "g"}
            summary = {"checks_total": 1, "checks_passed": 1, "groups": {"g": 1}}
            sel_aligned = sel_aligned0
            ok = lineage.reconcile_report(selection=sel_aligned, rows=[row], summary=summary)
            self.assertTrue(ok["ok"])

            bad_cases = [
                ("missing", [], {"checks_total": 1, "checks_passed": 1, "groups": {}}),
                ("duplicate", [row, dict(row)], {"checks_total": 2, "checks_passed": 2, "groups": {"g": 2}}),
                ("swapped_grade", [dict(row, grade_id="other")], summary),
                ("swapped_verdict", [dict(row, verdict="FAIL")], summary),
                ("check_total", [row], {"checks_total": 99, "checks_passed": 1, "groups": {"g": 1}}),
                ("group_diff", [row], {"checks_total": 1, "checks_passed": 1, "groups": {"g": 1, "other": 1}}),
            ]
            for label, bad_rows, bad_sum in bad_cases:
                with self.assertRaises(lineage.ReportReconciliationError, msg=label):
                    lineage.reconcile_report(selection=sel_aligned, rows=bad_rows, summary=bad_sum)
            # Tampered frozen selection caught by hash check.
            tampered = json.loads(json.dumps(sel_aligned))
            tampered["selections"][0]["verdict"] = "FAIL"
            with self.assertRaises(lineage.ReportReconciliationError):
                lineage.reconcile_report(selection=tampered, rows=[row], summary=summary)

    def test_real_584_archive_explains_15_regrade_differences(self):
        base = FAMILY / "01-AI资料" / "族级文档" / "测试与验收" / "sandbox-matrix-20261224"
        jp = base / "results" / "sbx-main-584" / "runs.jsonl"
        tp = base / "logs" / "sbx-main-584-raw-logs.tar.gz"
        if not jp.is_file() or not tp.is_file():
            self.skipTest("sandbox archive not present")
        rep = lineage.explain_archive_regrades(jp, tp)
        self.assertEqual(584, rep["runs_jsonl_count"])
        self.assertEqual(286, rep["runs_jsonl_pass_count"])
        self.assertEqual(301, rep["archive_result_pass_count"])
        self.assertEqual(15, rep["diff_count"])
        self.assertEqual(15, rep["fail_to_pass_count"])
        self.assertEqual(0, rep["pass_to_fail_count"])
        self.assertEqual({"ADV-S02", "RES-S04"}, {d["scenario_id"] for d in rep["explanations"]})
        for d in rep["explanations"]:
            self.assertTrue(d["rule_diff"])
            self.assertTrue(d["review_opinion"])
            self.assertTrue(d["regraded_post_pass_flag"])


if __name__ == "__main__":
    unittest.main()
