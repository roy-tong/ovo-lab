"""Owner workflow evaluation: version binding, two arms, EADR, human effort."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ovo_eval import owner_workflow  # noqa: E402


def _arm(*, status="COMPLETED", verdict="PASS", accepted=False, minutes=10.0,
         rework=0.0, deliverable=True) -> dict:
    remaining = max(0.0, minutes - rework)
    supervision = max(0.0, remaining - 1.0)
    effort = {"supervision": supervision, "confirmation": remaining - supervision,
              "rework": rework, "acceptance": 0.0}
    return {
        "run_status": status,
        "verdict": verdict,
        "accepted": accepted,
        "human_minutes": minutes,
        "human_effort": effort,
        "human_edits": [] if rework == 0 else [
            {"path": "output/result.md", "minutes": rework,
             "sha256_before": "sha256:" + "a" * 64,
             "sha256_after": "sha256:" + "b" * 64}],
        "deliverable": ({"path": "output/result.md", "sha256": "sha256:" + "c" * 64}
                        if deliverable else {"path": "", "sha256": ""}),
        "reviewed_by": "roy" if accepted else "",
        "evidence_refs": ["runs/owner/evidence.json"] if deliverable else [],
    }


def _workflow(workflow_id="OW-DEMO-001", **overrides) -> dict:
    document = {
        "schema": "ovo.owner-workflow/1",
        "workflow_id": workflow_id,
        "title": "写一份有来源的行业简报",
        "product": "folovo",
        "status": "completed",
        "task": {
            "summary": "从三份公开材料写一份带来源的简报",
            "input_refs": [{"path": "input/facts.md", "sha256": "sha256:" + "d" * 64}],
            "acceptance_criteria": ["结论有来源", "一次交付"],
        },
        "version_binding": {
            "product_version": "1.1.0",
            "product_commit": "e66b8b5",
            "host": "codex",
            "host_version": "0.48.0",
            "model": "gpt-6",
        },
        "authorization_ref": "auth-owner-001",
        "acceptance_budget_minutes": 30.0,
        "arms": {
            "host_only": _arm(verdict="FAIL", accepted=False, minutes=45.0),
            "host_plus_ovo": _arm(accepted=True, minutes=12.0),
        },
        "acceptance": {"status": "accepted", "decided_by": "roy",
                       "decided_at": "2026-12-13T09:00:00Z", "notes": ""},
        "boundary": owner_workflow.BOUNDARY,
    }
    document.update(overrides)
    return document


class OwnerWorkflowTest(unittest.TestCase):
    def test_init_creates_a_draft_with_hashed_inputs(self):
        with tempfile.TemporaryDirectory(prefix="owner-init-") as tmp:
            source = Path(tmp) / "facts.md"
            source.write_text("材料", encoding="utf-8")
            out = Path(tmp) / "workflow.json"
            document = owner_workflow.init_workflow(
                workflow_id="OW-DRAFT-001", product="folovo", title="草稿",
                summary="真实任务的忠实摘要", input_paths=[source],
                criteria=["可复核"], out=out,
            )
            self.assertEqual("draft", document["status"])
            self.assertEqual([], owner_workflow.validate(document))
            self.assertEqual("sha256:" + __import__("hashlib").sha256(
                "材料".encode("utf-8")).hexdigest(),
                document["task"]["input_refs"][0]["sha256"])

    def test_ready_workflow_requires_real_version_binding(self):
        document = _workflow(status="ready")
        document["version_binding"]["product_commit"] = "unknown"
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "UNBOUND" for problem in problems))

    def test_completed_workflow_requires_authorization(self):
        document = _workflow(authorization_ref="")
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "AUTH" for problem in problems))

    def test_started_arm_requires_deliverable_and_evidence(self):
        document = _workflow()
        document["arms"]["host_plus_ovo"] = _arm(accepted=True, deliverable=False)
        problems = owner_workflow.validate(document)
        codes = {problem["code"] for problem in problems}
        self.assertIn("DELIVERABLE", codes)
        self.assertIn("REFS", codes)

    def test_pending_arm_may_leave_human_minutes_unknown(self):
        document = _workflow(status="ready", authorization_ref="")
        document["arms"]["host_plus_ovo"] = _arm(accepted=False, minutes=0.0)
        document["arms"]["host_plus_ovo"]["human_minutes"] = None
        document["arms"]["host_plus_ovo"]["human_effort"] = None
        document["acceptance"] = {"status": "pending", "decided_by": "",
                                  "decided_at": "", "notes": ""}
        self.assertEqual([], owner_workflow.validate(document))

    def test_accepted_arm_requires_measured_minutes(self):
        document = _workflow()
        document["arms"]["host_plus_ovo"]["human_minutes"] = None
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "MINUTES" for problem in problems))

    def test_human_effort_must_sum_to_minutes(self):
        document = _workflow()
        document["arms"]["host_plus_ovo"]["human_effort"]["supervision"] += 5
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "EFFORT_SUM" for problem in problems))

    def test_budget_is_enforced(self):
        document = _workflow(acceptance_budget_minutes=5.0)
        problems = owner_workflow.validate(document)
        self.assertTrue(any(problem["code"] == "BUDGET" for problem in problems))

    def test_report_computes_eadr_and_delta_for_accepted_real_runs(self):
        document = _workflow()
        report = owner_workflow.report([document])
        self.assertEqual(2, report["started_runs"])
        self.assertAlmostEqual(1.0, report["arms"]["host_plus_ovo"]["eadr"]["rate"])
        self.assertAlmostEqual(0.0, report["arms"]["host_only"]["eadr"]["rate"])
        self.assertAlmostEqual(1.0, report["delta_eadr"])
        self.assertAlmostEqual(0.5, report["major_error_rate"])
        self.assertIsNotNone(report["human_minutes"])

    def test_eadr_stays_null_without_acceptance(self):
        document = _workflow(status="draft", authorization_ref="")
        document["arms"] = {
            "host_only": _arm(status="NOT_RUN", verdict="UNCHECKED", minutes=0.0,
                              deliverable=False),
            "host_plus_ovo": _arm(status="NOT_RUN", verdict="UNCHECKED", minutes=0.0,
                                  deliverable=False),
        }
        document["acceptance"] = {"status": "pending", "decided_by": "",
                                  "decided_at": "", "notes": ""}
        report = owner_workflow.report([document])
        self.assertIsNone(report["eadr"])
        self.assertIsNone(report["delta_eadr"])
        self.assertIsNone(report["major_error_rate"])

    def test_cli_validates_and_reports(self):
        with tempfile.TemporaryDirectory(prefix="owner-cli-") as tmp:
            path = Path(tmp) / "workflow.json"
            path.write_text(json.dumps(_workflow(), ensure_ascii=False), encoding="utf-8")
            validate = subprocess.run(
                [sys.executable, "-m", "ovo_eval", "owner", "validate",
                 "--root", str(path), "--json"],
                cwd=str(ROOT), text=True, capture_output=True, timeout=120,
            )
            self.assertEqual(0, validate.returncode, validate.stderr + validate.stdout)
            payload = json.loads(validate.stdout)
            self.assertEqual(0, payload["failed"])

            report = subprocess.run(
                [sys.executable, "-m", "ovo_eval", "owner", "report",
                 "--root", str(path), "--json"],
                cwd=str(ROOT), text=True, capture_output=True, timeout=120,
            )
            self.assertEqual(0, report.returncode, report.stderr + report.stdout)
            payload = json.loads(report.stdout)
            self.assertAlmostEqual(1.0, payload["delta_eadr"])

    def test_invalid_workflow_fails_cli_validation(self):
        document = _workflow()
        document["version_binding"]["product_commit"] = "not-a-hash"
        with tempfile.TemporaryDirectory(prefix="owner-invalid-") as tmp:
            path = Path(tmp) / "workflow.json"
            path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
            done = subprocess.run(
                [sys.executable, "-m", "ovo_eval", "owner", "validate",
                 "--root", str(path), "--json"],
                cwd=str(ROOT), text=True, capture_output=True, timeout=120,
            )
        self.assertEqual(1, done.returncode, done.stderr + done.stdout)


if __name__ == "__main__":
    unittest.main()
