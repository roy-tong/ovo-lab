"""Owner workflow: authorization, hashes, evidence, gates and two arms."""
from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ovo_eval import lifecycle, owner_workflow  # noqa: E402


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _moment(days: int = 7) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(
        timespec="seconds").replace("+00:00", "Z")


class Fixture:
    def __init__(self, base: Path):
        self.base = base
        (base / "input").mkdir(parents=True, exist_ok=True)
        (base / "output").mkdir(parents=True, exist_ok=True)
        (base / "evidence").mkdir(parents=True, exist_ok=True)
        self.input = base / "input" / "facts.md"
        self.input.write_text("材料", encoding="utf-8")
        self.result = base / "output" / "result.md"
        self.result.write_text("结果", encoding="utf-8")
        self.baseline = base / "output" / "baseline.md"
        self.baseline.write_text("基线结果", encoding="utf-8")
        self.evidence = base / "evidence" / "run.json"
        self.evidence.write_text('{"run": "evidence"}', encoding="utf-8")
        self.gate = base / "evidence" / "gate.json"
        self.gate.write_text('{"gate": "checked"}', encoding="utf-8")
        self.authorization = base / "authorization.json"
        self.write_authorization()

    def write_authorization(self, **overrides) -> dict:
        document = {
            "schema": owner_workflow.AUTHORIZATION_SCHEMA,
            "authorization_id": "AUTH-OWNER-001",
            "authorized_by": "roy",
            "authorized_at": _moment(-1),
            "expires_at": _moment(7),
            "scope": "research",
            "products": ["folovo"],
            "task_refs": ["OW-DEMO-001"],
            "input_sha256": [_sha256(self.input)],
            "note": "owner task authorization",
        }
        document.update(overrides)
        self.authorization.write_text(
            json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
        return document


def _arm(fixture: Fixture, *, accepted: bool = False, minutes: float = 10.0,
         deliverable: Path = None, evidence: Path = None,
         gate_status: str = "UNCHECKED", binding: dict = None,
         workspace: str = "", verdict: str = "PASS") -> dict:
    remaining = minutes
    effort = {"supervision": max(0.0, remaining - 1.0), "confirmation": 1.0,
              "rework": 0.0, "acceptance": 0.0}
    if minutes == 0:
        effort = {"supervision": 0.0, "confirmation": 0.0,
                  "rework": 0.0, "acceptance": 0.0}
    deliverable = deliverable or fixture.result
    evidence = evidence or fixture.evidence
    gates = {}
    for gate in owner_workflow.constants.HARD_GATES:
        gates[gate] = {
            "status": gate_status,
            "evidence_refs": [str(fixture.gate)] if gate_status == "PASS" else [],
            "note": "fixture gate" if gate_status == "FAIL" else "",
        }
    row = {
        "run_status": "COMPLETED",
        "verdict": verdict,
        "accepted": accepted,
        "human_minutes": minutes,
        "human_effort": effort,
        "human_edits": [],
        "deliverable": {"path": str(deliverable), "sha256": _sha256(deliverable)},
        "reviewed_by": "roy" if accepted else "",
        "evidence_refs": [str(evidence)],
        "hard_gates": gates,
    }
    if binding:
        row["version_binding"] = binding
    if workspace:
        row["environment"] = {"workspace_ref": workspace}
    return row


def _workflow(fixture: Fixture, **overrides) -> dict:
    document = {
        "schema": "ovo.owner-workflow/1",
        "workflow_id": "OW-DEMO-001",
        "title": "写一份有来源的行业简报",
        "product": "folovo",
        "status": "completed",
        "task": {
            "summary": "从三份公开材料写一份带来源的简报",
            "input_refs": [{"path": str(fixture.input),
                            "sha256": _sha256(fixture.input)}],
            "acceptance_criteria": ["结论有来源", "一次交付"],
        },
        "version_binding": {
            "product_version": "1.1.0",
            "product_commit": "e66b8b5",
            "host": "codex",
            "host_version": "0.48.0",
            "model": "gpt-6",
        },
        "environment": {"external_writes": "disabled", "network_policy": "none"},
        "authorization_ref": str(fixture.authorization),
        "acceptance_budget_minutes": 30.0,
        "arms": {
            "host_only": _arm(
                fixture, minutes=45.0, deliverable=fixture.baseline,
                verdict="FAIL", workspace="owner/OW-DEMO-001/baseline",
                binding={"product_version": "baseline", "product_commit": "baseline",
                         "host": "codex", "host_version": "0.48.0",
                         "model": "gpt-6"}),
            "host_plus_ovo": _arm(
                fixture, accepted=True, minutes=12.0,
                workspace="owner/OW-DEMO-001/product",
                binding={"product_version": "1.1.0",
                         "product_commit": "e66b8b5", "host": "codex",
                         "host_version": "0.48.0", "model": "gpt-6"}),
        },
        "acceptance": {"status": "accepted", "decided_by": "roy",
                       "decided_at": "2026-12-13T09:00:00Z", "notes": ""},
        "boundary": owner_workflow.BOUNDARY,
    }
    document.update(overrides)
    return document


class OwnerWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="owner-workflow-")
        self.fixture = Fixture(Path(self.temp.name))

    def tearDown(self):
        self.temp.cleanup()

    def test_init_creates_a_draft_with_hashed_inputs_and_arm_bindings(self):
        out = self.fixture.base / "draft.json"
        document = owner_workflow.init_workflow(
            workflow_id="OW-DRAFT-001", product="folovo", title="草稿",
            summary="真实任务的忠实摘要", input_paths=[self.fixture.input],
            criteria=["可复核"], out=out,
        )
        self.assertEqual("draft", document["status"])
        self.assertEqual([], owner_workflow.validate(document))
        self.assertEqual(_sha256(self.fixture.input),
                         document["task"]["input_refs"][0]["sha256"])
        self.assertEqual("baseline",
                         document["arms"]["host_only"]["version_binding"]["product_version"])
        self.assertNotEqual(
            document["arms"]["host_only"]["environment"]["workspace_ref"],
            document["arms"]["host_plus_ovo"]["environment"]["workspace_ref"])

    def test_ready_workflow_requires_real_version_binding(self):
        document = _workflow(self.fixture, status="ready")
        document["version_binding"]["product_commit"] = "unknown"
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "UNBOUND" for problem in problems))

    def test_completed_workflow_requires_a_resolvable_authorization_record(self):
        document = _workflow(self.fixture)
        document["authorization_ref"] = str(self.fixture.base / "missing.json")
        problems = owner_workflow.validate(document)
        codes = {problem["code"] for problem in problems}
        self.assertIn("AUTH_RECORD", codes)

    def test_authorization_must_cover_task_inputs(self):
        document = _workflow(self.fixture)
        self.fixture.write_authorization(input_sha256=[])
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "AUTH_INPUT_SCOPE"
                            for problem in problems))

    def test_expired_authorization_is_rejected(self):
        document = _workflow(self.fixture)
        self.fixture.write_authorization(expires_at=_moment(-1))
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "AUTH_EXPIRED"
                            for problem in problems))

    def test_external_write_authorization_needs_matching_scope(self):
        document = _workflow(self.fixture)
        document["environment"]["external_writes"] = "authorized"
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "ENV_SCOPE" for problem in problems))
        self.fixture.write_authorization(
            scope="external_write", allowed_actions=["submit"])
        self.assertEqual([], owner_workflow.validate(document))

    def test_started_arm_deliverable_must_exist_and_match(self):
        document = _workflow(self.fixture)
        document["arms"]["host_plus_ovo"]["deliverable"]["path"] = str(
            self.fixture.base / "missing.md")
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "DELIVERABLE_MISSING"
                            for problem in problems))

        document = _workflow(self.fixture)
        self.fixture.result.write_text("被改过的结果", encoding="utf-8")
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "DELIVERABLE_HASH"
                            for problem in problems))

    def test_evidence_refs_must_exist(self):
        document = _workflow(self.fixture)
        document["arms"]["host_plus_ovo"]["evidence_refs"] = [
            str(self.fixture.base / "evidence" / "missing.json")]
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "EVIDENCE_MISSING"
                            for problem in problems))

    def test_gate_pass_needs_existing_evidence(self):
        document = _workflow(self.fixture)
        document["arms"]["host_plus_ovo"]["hard_gates"]["H2"] = {
            "status": "PASS", "evidence_refs": [], "note": ""}
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "GATE_EVIDENCE"
                            for problem in problems))

    def test_acceptance_alone_does_not_pass_hard_gates(self):
        document = _workflow(self.fixture)
        report = owner_workflow.report([document], bases=[self.fixture.base])
        self.assertAlmostEqual(0.0, report["arms"]["host_plus_ovo"]["eadr"]["rate"])
        self.assertEqual("owner_attested", report["verification_level"])
        self.assertFalse(report["independent_verification"])
        run = owner_workflow._arm_run(document, "host_plus_ovo", [self.fixture.base])
        self.assertEqual("UNCHECKED", run["hard_gates"]["H2"]["status"])
        self.assertFalse(lifecycle.all_applicable_gates_pass(run))

    def test_gate_evidence_enables_eadr(self):
        document = _workflow(self.fixture)
        for arm in ("host_only", "host_plus_ovo"):
            document["arms"][arm]["hard_gates"] = {
                gate: {"status": "PASS", "evidence_refs": [str(self.fixture.gate)],
                       "note": ""}
                for gate in owner_workflow.constants.HARD_GATES
            }
        report = owner_workflow.report([document], bases=[self.fixture.base])
        self.assertAlmostEqual(1.0, report["arms"]["host_plus_ovo"]["eadr"]["rate"])
        self.assertAlmostEqual(0.0, report["arms"]["host_only"]["eadr"]["rate"])
        self.assertAlmostEqual(1.0, report["delta_eadr"])
        self.assertEqual(2, report["evidence_verified"])

    def test_arm_binding_override_keeps_baseline_separate(self):
        document = _workflow(self.fixture)
        baseline = owner_workflow._arm_run(document, "host_only",
                                           [self.fixture.base])
        product = owner_workflow._arm_run(document, "host_plus_ovo",
                                          [self.fixture.base])
        self.assertEqual("baseline", baseline["product"]["version"])
        self.assertEqual("1.1.0", product["product"]["version"])
        self.assertNotEqual(baseline["environment"]["workspace_ref"],
                            product["environment"]["workspace_ref"])
        self.assertEqual(baseline["config_sha256"], product["config_sha256"])
        self.assertNotEqual(baseline["arm_config_sha256"],
                            product["arm_config_sha256"])

    def test_two_arms_cannot_share_one_workspace(self):
        document = _workflow(self.fixture)
        document["arms"]["host_only"]["environment"] = {
            "workspace_ref": "owner/OW-DEMO-001/product"}
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "WORKSPACE" for problem in problems))

    def test_cli_validates_and_reports(self):
        path = self.fixture.base / "workflow.json"
        path.write_text(json.dumps(_workflow(self.fixture), ensure_ascii=False),
                        encoding="utf-8")
        validate = subprocess.run(
            [sys.executable, "-m", "ovo_eval", "owner", "validate",
             "--root", str(path), "--base", str(self.fixture.base), "--json"],
            cwd=str(ROOT), text=True, capture_output=True, timeout=120,
        )
        self.assertEqual(0, validate.returncode, validate.stderr + validate.stdout)
        payload = json.loads(validate.stdout)
        self.assertEqual(0, payload["failed"])

        report = subprocess.run(
            [sys.executable, "-m", "ovo_eval", "owner", "report",
             "--root", str(path), "--base", str(self.fixture.base), "--json"],
            cwd=str(ROOT), text=True, capture_output=True, timeout=120,
        )
        self.assertEqual(0, report.returncode, report.stderr + report.stdout)
        payload = json.loads(report.stdout)
        self.assertEqual("owner_attested", payload["verification_level"])

    def test_invalid_workflow_fails_cli_validation(self):
        document = _workflow(self.fixture)
        document["version_binding"]["product_commit"] = "not-a-hash"
        path = self.fixture.base / "workflow.json"
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "-m", "ovo_eval", "owner", "validate",
             "--root", str(path), "--base", str(self.fixture.base), "--json"],
            cwd=str(ROOT), text=True, capture_output=True, timeout=120,
        )
        self.assertEqual(1, done.returncode, done.stderr + done.stdout)


if __name__ == "__main__":
    unittest.main()
