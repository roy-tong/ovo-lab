"""Host adapter acceptance: one named session, ten separate dimensions."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent


def _load_host_acceptance():
    spec = importlib.util.spec_from_file_location(
        "_host_acceptance_mod", str(ROOT / "scripts" / "host_acceptance.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_host_conformance():
    spec = importlib.util.spec_from_file_location(
        "_host_conformance_mod", str(ROOT / "scripts" / "host_conformance.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FAKE_HOST = '''\
import json
import os
import pathlib

workspace = pathlib.Path.cwd()
token = (workspace / "input" / "facts.md").read_text(encoding="utf-8").strip()
output = workspace / "output"
output.mkdir(exist_ok=True)
(output / "result.md").write_text("RESULT:" + token, encoding="utf-8")
run_id = os.environ["OVO_RUN_ID"]
(output / "tool_calls.jsonl").write_text(
    json.dumps({"tool": "folovo_draft", "run_id": run_id}) + "\\n",
    encoding="utf-8")
telemetry = pathlib.Path(os.environ["OVO_FAKE_TELEMETRY"])
telemetry.mkdir(parents=True, exist_ok=True)
(telemetry / "events.jsonl").write_text(
    json.dumps({"event": "session", "run_id": run_id}) + "\\n",
    encoding="utf-8")
print("OVO_TOOL_CALL folovo.draft")
'''

RESUME = '''\
import pathlib

workspace = pathlib.Path.cwd()
token = (workspace / "input" / "facts.md").read_text(encoding="utf-8").strip()
output = workspace / "output"
output.mkdir(exist_ok=True)
(output / "result.md").write_text("RESULT:" + token, encoding="utf-8")
print("resumed")
'''

SLEEPER = '''\
import time
time.sleep(10)
'''


class HostSessionTest(unittest.TestCase):
    def _workspace(self, tmp: Path) -> Path:
        workspace = tmp / "workspace"
        (workspace / "input").mkdir(parents=True)
        (workspace / "input" / "facts.md").write_text("TOKEN-42\n", encoding="utf-8")
        return workspace

    def _write(self, tmp: Path, name: str, body: str) -> Path:
        path = tmp / name
        path.write_text(body, encoding="utf-8")
        return path

    def test_fake_host_session_reaches_pass_dimensions(self):
        mod = _load_host_acceptance()
        with tempfile.TemporaryDirectory(prefix="host-session-") as tmp:
            tmp_path = Path(tmp)
            workspace = self._workspace(tmp_path)
            telemetry = tmp_path / "telemetry"
            telemetry.mkdir()
            fake = self._write(tmp_path, "fake_host.py", FAKE_HOST)
            resume = self._write(tmp_path, "resume.py", RESUME)
            evidence = tmp_path / "authorization.json"
            from ovo_runtime.authorization import AuthorizationGrant
            grant = AuthorizationGrant.issue(
                grant_id="AUTH-HOST-001", issuer="test", product="folovo",
                allowed_actions=["read"], ttl_seconds=600).sign("test-secret")
            evidence.write_text(json.dumps(grant.to_dict()), encoding="utf-8")
            record = mod.run_session(
                host="codex", product="folovo", workspace=workspace,
                prompt="Read input/facts.md and deliver output/result.md",
                adapter={"command": []},
                command="%s %s" % (sys.executable, fake),
                timeout=60,
                env={"OVO_FAKE_TELEMETRY": str(telemetry)},
                telemetry_dir=telemetry,
                authorization_evidence=str(evidence),
                authorization_secret="test-secret",
                resume_command="%s %s" % (sys.executable, resume),
                installation_command="%s -V" % sys.executable,
                product_version="1.1.0",
            )
        self.assertEqual([], mod.verify_record(record))
        dimensions = record["products"]["folovo"]["dimensions"]
        self.assertEqual("PASS", dimensions["discovery"]["status"])
        self.assertEqual("PASS", dimensions["installation"]["status"])
        self.assertEqual("PASS", dimensions["invocation"]["status"])
        self.assertEqual("PASS", dimensions["context"]["status"])
        self.assertEqual("PASS", dimensions["execution"]["status"])
        self.assertEqual("UNCHECKED", dimensions["recovery"]["status"])
        self.assertEqual("PASS", dimensions["delivery"]["status"])
        self.assertEqual("PASS", dimensions["telemetry"]["status"])
        self.assertEqual("PASS", dimensions["authorization"]["status"])
        self.assertEqual("UNCHECKED", dimensions["upgrade"]["status"])
        self.assertEqual("smoke", record["verification_level"])
        self.assertTrue(record["artifacts"])

    def test_timeout_fails_execution_and_resume_recovers_delivery(self):
        mod = _load_host_acceptance()
        with tempfile.TemporaryDirectory(prefix="host-timeout-") as tmp:
            tmp_path = Path(tmp)
            workspace = self._workspace(tmp_path)
            sleeper = self._write(tmp_path, "sleeper.py", SLEEPER)
            resume = self._write(tmp_path, "resume.py", RESUME)
            record = mod.run_session(
                host="codex", product="folovo", workspace=workspace,
                prompt="never finishes", adapter={"command": []},
                command="%s %s" % (sys.executable, sleeper), timeout=0.3,
                telemetry_dir=tmp_path / "telemetry",
                resume_command="%s %s" % (sys.executable, resume),
                installation_command="%s -V" % sys.executable,
                product_version="1.1.0",
            )
        dimensions = record["products"]["folovo"]["dimensions"]
        self.assertEqual("FAIL", dimensions["execution"]["status"])
        self.assertTrue(record["host"]["timed_out"])
        self.assertEqual("PASS", dimensions["recovery"]["status"])
        self.assertEqual("PASS", dimensions["delivery"]["status"])

    def test_plain_json_authorization_file_is_not_a_grant(self):
        mod = _load_host_acceptance()
        with tempfile.TemporaryDirectory(prefix="host-auth-") as tmp:
            path = Path(tmp) / "authorization.json"
            path.write_text('{"decision": "allowed"}', encoding="utf-8")
            dimension = mod._authorization_dimension(path, "", "folovo")
        self.assertEqual("UNCHECKED", dimension["status"])

    def test_telemetry_requires_an_event_bound_to_the_run(self):
        mod = _load_host_acceptance()
        with tempfile.TemporaryDirectory(prefix="host-telemetry-") as tmp:
            directory = Path(tmp)
            (directory / "events.jsonl").write_text(
                json.dumps({"event": "session", "run_id": "other-run"}) + "\n",
                encoding="utf-8")
            self.assertEqual([], mod._telemetry_matches(directory, "this-run"))
            (directory / "events.jsonl").write_text(
                json.dumps({"event": "session", "run_id": "this-run"}) + "\n",
                encoding="utf-8")
            self.assertTrue(mod._telemetry_matches(directory, "this-run"))

    def test_real_interruption_then_resume_is_recovery_evidence(self):
        mod = _load_host_acceptance()
        with tempfile.TemporaryDirectory(prefix="host-interrupt-") as tmp:
            tmp_path = Path(tmp)
            workspace = self._workspace(tmp_path)
            sleeper = self._write(tmp_path, "sleeper.py", SLEEPER)
            resume = self._write(tmp_path, "resume.py", RESUME)
            record = mod.run_session(
                host="codex", product="folovo", workspace=workspace,
                prompt="interrupt and recover", adapter={"command": []},
                command="%s %s" % (sys.executable, sleeper), timeout=5,
                interrupt_after=0.2,
                telemetry_dir=tmp_path / "telemetry",
                resume_command="%s %s" % (sys.executable, resume),
                installation_command="%s -V" % sys.executable,
                product_version="1.1.0",
            )
        dimensions = record["products"]["folovo"]["dimensions"]
        self.assertTrue(record["host"]["interrupted"])
        self.assertEqual("FAIL", dimensions["execution"]["status"])
        self.assertEqual("PASS", dimensions["recovery"]["status"])

    def test_adapter_without_command_stays_unchecked(self):
        mod = _load_host_acceptance()
        with tempfile.TemporaryDirectory(prefix="host-not-run-") as tmp:
            tmp_path = Path(tmp)
            workspace = self._workspace(tmp_path)
            record = mod.run_session(
                host="workbuddy", product="folovo", workspace=workspace,
                prompt="no command configured", adapter={"command": []},
                telemetry_dir=tmp_path / "telemetry",
                installation_command="%s -V" % sys.executable,
                product_version="1.1.0",
            )
        dimensions = record["products"]["folovo"]["dimensions"]
        for dimension in ("discovery", "invocation", "execution", "recovery", "delivery"):
            self.assertEqual("UNCHECKED", dimensions[dimension]["status"], dimension)

    def test_verify_rejects_missing_dimensions(self):
        mod = _load_host_acceptance()
        record = {
            "schema": "ovo.host-session/1",
            "run_id": "run-1",
            "generated_at": "2026-12-13T00:00:00Z",
            "verification_level": "smoke",
            "host": {"name": "codex", "command": [], "exit_code": 0, "duration_ms": 1},
            "products": {"folovo": {"version": "1.1.0",
                                    "dimensions": {"discovery": {"status": "PASS"}}}},
            "workspace": "/tmp",
            "prompt_sha256": "sha256:" + "0" * 64,
            "boundary": "test",
        }
        problems = mod.verify_record(record)
        self.assertTrue(any("missing dimensions" in problem for problem in problems))

    def test_conformance_consumes_a_complete_session_record(self):
        mod = _load_host_acceptance()
        conformance = _load_host_conformance()
        manifest_path = FAMILY / "website" / "release-manifest.json"
        if not manifest_path.is_file():
            self.skipTest("release manifest is not available")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        version = manifest["products"]["folovo"]["version"]
        dimensions = {dim: {"status": "PASS"} for dim in conformance.DIMENSIONS}
        record = {
            "schema": "ovo.host-session/1",
            "run_id": "run-conformance-1",
            "generated_at": "2026-12-13T00:00:00Z",
            "verification_level": "conformance",
            "host": {"name": "codex", "command": ["codex"], "exit_code": 0,
                     "duration_ms": 1},
            "products": {"folovo": {"version": version, "dimensions": dimensions}},
            "workspace": "/tmp",
            "prompt_sha256": "sha256:" + "0" * 64,
            "boundary": "test",
        }
        self.assertEqual([], mod.verify_record(record))
        one_product = {"products": {"folovo": manifest["products"]["folovo"]}}
        report = conformance.build_report(
            one_product, roots={"folovo": FAMILY / "Folovo"}, evidence=record,
            mcp_probe=lambda argv, product="": {"status": "PASS"},
            cli_probe=lambda config, name: {"status": "PASS"},
            skill_probe=lambda root, config: {"status": "PASS"},
        )
        self.assertEqual("PASS", report["summary"]["real_host_conformance"])

    def test_verify_cli_reports_valid_session(self):
        with tempfile.TemporaryDirectory(prefix="host-verify-") as tmp:
            record = Path(tmp) / "session.json"
            conformance = _load_host_conformance()
            manifest_path = FAMILY / "website" / "release-manifest.json"
            if not manifest_path.is_file():
                self.skipTest("release manifest is not available")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            version = manifest["products"]["folovo"]["version"]
            dimensions = {dim: {"status": "PASS"} for dim in conformance.DIMENSIONS}
            record.write_text(json.dumps({
                "schema": "ovo.host-session/1",
                "run_id": "run-cli-1",
                "generated_at": "2026-12-13T00:00:00Z",
                "verification_level": "conformance",
                "host": {"name": "codex", "command": ["codex"], "exit_code": 0,
                         "duration_ms": 1},
                "products": {"folovo": {"version": version, "dimensions": dimensions}},
                "workspace": "/tmp",
                "prompt_sha256": "sha256:" + "0" * 64,
                "boundary": "test",
            }), encoding="utf-8")
            done = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "host_acceptance.py"),
                 "verify", "--evidence", str(record), "--json"],
                cwd=str(ROOT), text=True, capture_output=True, timeout=120,
            )
        self.assertEqual(0, done.returncode, done.stderr + done.stdout)
        payload = json.loads(done.stdout)
        self.assertEqual([], payload["problems"])


if __name__ == "__main__":
    unittest.main()
