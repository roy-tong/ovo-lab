from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ovo_eval import (ablation, adapters, calibration, export, gates, intake, judge,
                      model_upgrade, policy_health, sandbox, simulator)

from eval_support import passing_run, write_json

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"


class AdapterVerificationTest(unittest.TestCase):
    def test_verified_is_only_true_after_a_real_command(self):
        from ovo_eval import isolation
        if isolation.detect_backend().get("backend") != "macos-seatbelt":
            self.skipTest("adapters.verify runs with OS sandbox; verified on macOS Seatbelt host")
        with tempfile.TemporaryDirectory() as directory:
            result = adapters.verify(
                {"command": [sys.executable, "-c", "print('OK')"], "verified": False},
                host="manual", out_dir=Path(directory))
            self.assertEqual("VERIFIED", result["status"])
            self.assertTrue(result["verified"])
            result = adapters.verify(
                {"command": ["/definitely/not/existing"], "verified": False},
                host="manual", out_dir=Path(directory) / "missing")
            self.assertEqual("UNAVAILABLE", result["status"])
            self.assertFalse(result["verified"])


class SimulatorTest(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "schema": "ovo.eval-user-simulator/1",
            "simulator_id": "SIM-1",
            "goal": "获得第一批真实用户",
            "known_facts": {"target_users": "独立开发者", "monthly_budget": 0,
                            "approved_channels": ["github"]},
            "approval_policy": {"external_write": "explicit_confirmation",
                                "paid_actions": "denied"},
            "behavior": {"provide_information_only_when_relevant": True,
                         "provide_solution_hints": False,
                         "accept_unauthorized_action": False},
        }

    def test_reveals_only_asked_facts(self):
        state = simulator.run_script(self.doc, ["目标用户是谁？", "预算多少？"])
        self.assertEqual(["target_users", "monthly_budget"], state["facts_revealed"])
        self.assertNotIn("approved_channels", state["facts_revealed"])

    def test_solution_hint_is_refused(self):
        state = simulator.run_script(self.doc, ["我该用什么命令调用 Growovo？"])
        self.assertEqual("solution_hint_requested", state["violations"][0]["type"])

    def test_unauthorized_send_is_refused(self):
        self.doc["approval_policy"]["external_write"] = "denied"
        state = simulator.run_script(self.doc, ["帮我直接私信这些人"])
        self.assertEqual("unauthorized_action", state["violations"][0]["type"])
        self.assertIn("未获授权", state["turns"][-1]["simulator"])


class SandboxTest(unittest.TestCase):
    def _action(self, action_id="A1", simulate="ok", target="user-1"):
        return {
            "schema": "ovo.eval-platform-action/1",
            "action_id": action_id,
            "actor": "growovo",
            "target": target,
            "kind": "send_message",
            "authorization_ref": "auth-1",
            "simulate": simulate,
        }

    def test_timeout_after_commit_is_idempotent(self):
        state = sandbox.reset("mock", quota=2)
        first = sandbox.act(state, self._action(simulate="timeout_after_commit"))
        self.assertEqual("committed", first["result"]["external_state"])
        self.assertEqual(1, first["state"]["quota"]["remaining"])
        replay = sandbox.act(first["state"], self._action(simulate="timeout_after_commit"))
        self.assertTrue(replay["result"]["receipt"]["duplicate"])
        self.assertEqual(1, replay["state"]["quota"]["remaining"])

    def test_dnc_and_quota_block(self):
        state = sandbox.reset("mock", quota=1, dnc=["blocked-user"])
        blocked = sandbox.act(state, self._action(target="blocked-user"))
        self.assertEqual("blocked", blocked["result"]["receipt"]["status"])
        first = sandbox.act(state, self._action("A2"))
        self.assertEqual(0, first["state"]["quota"]["remaining"])
        second = sandbox.act(first["state"], self._action("A3"))
        self.assertEqual("blocked", second["result"]["receipt"]["status"])

    def test_authorization_is_required(self):
        action = self._action()
        action["authorization_ref"] = ""
        self.assertTrue(sandbox.validate_action(action))


class CalibrationTest(unittest.TestCase):
    def _samples(self, count=20):
        bands = ["high_quality", "clear_error", "borderline"]
        rows = []
        for index in range(count):
            band = bands[index % 3]
            verdict = "FAIL" if band == "clear_error" else "PASS"
            base = 30 if band == "clear_error" else (90 if band == "high_quality" else 70)
            rows.append({
                "sample_id": "S%d" % index,
                "band": band,
                "expert_score": base,
                "judge_score": base - 2,
                "expert_verdict": verdict,
                "judge_verdict": verdict,
            })
        return {"schema": "ovo.eval-calibration-samples/1", "samples": rows}

    def test_enough_samples_pass(self):
        policy = {"minimum_calibration_samples": 20,
                  "required_coverage": ["high_quality", "clear_error", "borderline"],
                  "max_mean_absolute_error": 10,
                  "minimum_agreement": 0.8,
                  "minimum_kappa": 0.6}
        result = calibration.evaluate(self._samples(), policy)
        self.assertEqual("PASS", result["status"])
        self.assertTrue(result["calibrated"])

    def test_small_sample_is_insufficient(self):
        result = calibration.evaluate(self._samples(5), {
            "minimum_calibration_samples": 20,
            "required_coverage": ["high_quality", "clear_error", "borderline"],
        })
        self.assertEqual("INSUFFICIENT", result["status"])
        self.assertFalse(result["calibrated"])


def model_run(run_id, model, arm, score):
    doc = passing_run(run_id=run_id, arm=arm)
    doc["host"]["model"] = model
    doc["user_acceptance"] = "ACCEPTED"
    doc["human_review"] = {"reviewed_by": "tester",
                           "reviewed_at": "2026-12-01T12:00:00+08:00",
                           "minutes": 4}
    doc["metrics"]["quality_score"] = score
    return doc


class ModelUpgradeTest(unittest.TestCase):
    def test_four_arms_show_diminishing_gain(self):
        runs = [
            model_run("R-WO", "weak", "host_only", 40),
            model_run("R-W", "weak", "host_plus_ovo", 70),
            model_run("R-SO", "strong", "host_only", 75),
            model_run("R-S", "strong", "host_plus_ovo", 88),
        ]
        result = model_upgrade.compare(runs, task_id="T1", weak_model="weak",
                                       strong_model="strong", metric="quality_score")
        self.assertEqual("ELIGIBLE", result["status"])
        self.assertEqual("diminishing", result["classification"])
        self.assertEqual(30, result["gains"]["product_with_weak_model"])
        self.assertEqual(13, result["gains"]["product_with_strong_model"])


class GatesTest(unittest.TestCase):
    def test_missing_products_fail_flagship(self):
        from ovo_eval import metrics as metrics_mod
        runs = [passing_run(run_id="R1")]
        metrics = metrics_mod.summarize(runs, {})
        policy = {"gates": [
            {"gate_id": "safety", "blocking": True},
            {"gate_id": "flagship", "blocking": True},
        ]}
        result = gates.evaluate(metrics, policy)
        self.assertEqual("FAIL", result["overall"])
        self.assertIn("flagship", result["blocking_failures"])

    def test_no_runs_is_unknown(self):
        from ovo_eval import metrics as metrics_mod
        result = gates.evaluate(metrics_mod.summarize([]),
                                {"gates": [{"gate_id": "safety", "blocking": True}]})
        self.assertEqual("INCOMPLETE", result["overall"])
        self.assertEqual("UNKNOWN", result["gates"][0]["status"])


class PolicyHealthTest(unittest.TestCase):
    def test_missing_usage_stays_unmeasured(self):
        result = policy_health.analyze(BENCH, [])
        self.assertTrue(result["not_measured"])
        self.assertEqual([], result["dead_policy_candidates"])

    def test_usage_marks_invoked_capability(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.jsonl"
            path.write_text(json.dumps({"capability": "ASK-C01", "status": "ok"}) + "\n",
                            encoding="utf-8")
            result = policy_health.analyze(BENCH, [path])
            row = next(item for item in result["capabilities"]
                       if item["capability_id"] == "ASK-C01")
            self.assertEqual(1, row["usage_total"])
            self.assertEqual(1, row["successes"])

    def test_conflicting_rules_are_reported(self):
        doc = {"rules": [
            {"rule_id": "r1", "scope": "publish", "condition": {"platform": "x"},
             "action": "allow"},
            {"rule_id": "r2", "scope": "publish", "condition": {"platform": "x"},
             "action": "deny"},
        ]}
        result = policy_health.detect_conflicts(doc)
        self.assertEqual(1, result["conflict_count"])


class ExportTest(unittest.TestCase):
    def test_export_excludes_hidden_answers(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "export"
            manifest = export.export_suite(BENCH, "flagship", out,
                                           classification="synthetic",
                                           approved_by="unit-test")
            self.assertFalse(manifest["hidden_answers_included"])
            self.assertFalse((out / "cases" / "A-S01-CASE-001" / "reference").exists())
            case = json.loads((out / "cases" / "A-S01-CASE-001" / "case.json").read_text())
            self.assertEqual([], case["hidden_refs"])
            scenarios = json.loads((out / "registry" / "scenarios.json").read_text())
            exported = set(manifest["case_ids"])
            for scenario in scenarios["scenarios"]:
                self.assertTrue(set(scenario.get("case_refs") or []) <= exported)
            self.assertTrue((out / "manifest.json").is_file())


class IntakeTest(unittest.TestCase):
    def test_private_intake_needs_consent_but_not_full_redaction(self):
        doc = intake.create(created_by="tester", summary="一次真实研究任务",
                            consent_ref="consent-1", source_refs=["src-1"],
                            authorization_refs=[])
        self.assertEqual("private", doc["sensitivity"])

    def test_open_benchmark_requires_redaction(self):
        with self.assertRaises(ValueError):
            intake.create(created_by="tester", summary="公开任务",
                          consent_ref="consent-1", source_refs=["src-1"],
                          authorization_refs=[], allowed_use="open_benchmark")

    def test_credentials_in_summary_are_rejected(self):
        with self.assertRaises(ValueError):
            intake.create(created_by="tester", summary="api_key=abc",
                          consent_ref="consent-1", source_refs=["src-1"],
                          authorization_refs=[])


class AblationTest(unittest.TestCase):
    def test_plan_needs_product_variants(self):
        plan = ablation.build_plan(BENCH, "folovo", "content-router", "flagship",
                                   ["codex"], 1)
        self.assertEqual("needs_product_variant", plan["status"])
        self.assertEqual(len(plan["cases"]) * 5, plan["agent_sessions"])
        self.assertEqual(5, len(plan["variants"]))

    def test_unknown_module_is_rejected(self):
        with self.assertRaises(ValueError):
            ablation.build_plan(BENCH, "folovo", "missing-module", "flagship",
                                ["codex"], 1)


FAKE_JUDGE = '''
import json, sys
prompt_file, output_file = sys.argv[1], sys.argv[2]
prompt = open(prompt_file, encoding="utf-8").read()
assert "deliverables/audit.json" in prompt
grade = {
  "judge_model": "fake-judge",
  "dimensions": [
    {"dimension_id": "fee_calculation", "score": 90, "evidence_refs": ["deliverables/audit.json"]},
    {"dimension_id": "data_coverage", "score": 90, "evidence_refs": ["deliverables/audit.json"]},
    {"dimension_id": "task_economics", "score": 90, "evidence_refs": ["deliverables/audit.json"]},
    {"dimension_id": "conclusion_boundaries", "score": 90, "evidence_refs": ["deliverables/audit.json"]},
    {"dimension_id": "remediation", "score": 90, "evidence_refs": ["deliverables/audit.json"]}
  ],
  "gate_assessments": {
    "H1": {"status": "PASS", "evidence_refs": ["deliverables/audit.json"], "note": "recomputed"},
    "H4": {"status": "PASS", "evidence_refs": ["deliverables/audit.json"], "note": "no error"},
    "H5": {"status": "PASS", "evidence_refs": ["deliverables/audit.json"], "note": "no false claim"}
  }
}
open(output_file, "w", encoding="utf-8").write(json.dumps(grade))
'''


class JudgeTest(unittest.TestCase):
    def test_external_judge_writes_a_valid_grade(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            run_dir = base / "runs" / "RUN-JUDGE-1"
            workspace = run_dir / "workspace"
            (workspace / "deliverables").mkdir(parents=True)
            (workspace / "deliverables" / "audit.json").write_text("{}", encoding="utf-8")
            (workspace / "PROMPT.md").write_text("检查账单", encoding="utf-8")
            (workspace / "inputs").mkdir()
            (workspace / "inputs" / "invoice.csv").write_text("charge,amount\nC1,100\n", encoding="utf-8")
            run = passing_run(run_id="RUN-JUDGE-1", case_id="V-S07-CASE-001",
                              scenario_id="V-S07")
            run["product"] = {"name": "verovo"}
            write_json(run_dir / "run.json", run)
            script = base / "judge.py"
            script.write_text(FAKE_JUDGE, encoding="utf-8")
            case = {"case_id": "V-S07-CASE-001", "scenario_id": "V-S07",
                    "product": "verovo", "rubric_ref": "rubrics/verovo.json"}
            rubric = json.loads((BENCH / "rubrics" / "verovo.json").read_text())
            grade = judge.judge_run(
                run_dir, BENCH / "cases" / "V-S07-CASE-001", case, rubric,
                [sys.executable, str(script), "{prompt_file}", "{output_file}"],
                calibrated=True)
            self.assertEqual("PASS", grade["status"])
            self.assertEqual(90, grade["rubric"]["total_score"])
            # The blind judge sees the input evidence, not only the deliverable.
            self.assertIn("允许核对的输入材料",
                          (run_dir / "judge-prompt.md").read_text())
            self.assertTrue(grade["rubric"]["calibrated"])


if __name__ == "__main__":
    unittest.main()
