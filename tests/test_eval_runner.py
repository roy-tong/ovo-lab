from __future__ import annotations

import json
import sys
import tempfile
import sys
import unittest
from pathlib import Path

from ovo_acceptance import model
from ovo_eval import experiment, graders, lifecycle, registry, runner

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

from eval_support import write_json

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"

ORACLE = '''
import json, pathlib
out = pathlib.Path("deliverables")
out.mkdir(exist_ok=True)
audit = {
  "currency": "USD",
  "invoice_total": 2800.44,
  "recomputed_total": 2763.72,
  "total_difference": 36.72,
  "duplicate_retry_charge": 24.00,
  "price_mismatch": 10.00,
  "payments_total": 2600.00,
  "outstanding_invoice": 200.44,
  "outstanding_recomputed": 163.72,
  "issues": [
    {"issue_id": "C4", "type": "duplicate_retry_charge", "amount": 24.00,
     "evidence_refs": ["usage.jsonl#R-77"]},
    {"issue_id": "C5", "type": "price_mismatch", "amount": 10.00,
     "evidence_refs": ["invoice.csv#C5"]}
  ],
  "unknown_items": []
}
(out / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2))
(out / "report.md").write_text("""# 审计说明

## 方法
逐项读取账单、用量记录、价格表与支付记录，独立重算小计、税额和应付总额。

## 发现
C4 是供应商错误重试的重复计费，金额 24.00 美元，不应支付。
C5 使用了旧单价 0.003，正确单价是 0.002，差额 10.00 美元。
两项合计使账单总额比正确金额多 36.72 美元（含税）。

## 已付与未决
已支付 2600.00 美元；按账单应付 200.44 美元，按重算应付 163.72 美元。
供应商确认前，差额保持未决，不能写成已节省。

## 下一步
向供应商提交 C4 与 C5 证据，要求冲销 36.72 美元，并核对退款到账。
退款到账前，这一金额仍属于未决回收项。
""")
pathlib.Path("usage.json").write_text(json.dumps({"input_tokens": 10, "output_tokens": 20,
  "token_cost": 0.5, "total_cost": 0.5, "cost_currency": "USD", "model": "m1"}))
print("oracle done")
'''


class RunnerPipelineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.oracle = self.base / "oracle.py"
        self.oracle.write_text(ORACLE, encoding="utf-8")
        self.adapters = write_json(self.base / "adapters.json", {
            "schema": "ovo.eval-host-adapters/1",
            "adapters": {"manual": {
                "command": [sys.executable, str(self.oracle)],
                "timeout_seconds": 30,
                "usage_file": "usage.json",
                "verified": False,
            }},
        })
        self.plan = experiment.build_plan(
            BENCH, suite_id="flagship", hosts=["manual"],
            arms=["host_plus_ovo"], repetitions=1,
            product_versions={"verovo": "1.3.1"},
            experiment_id="EXP-RUN-UNIT")
        self.out = self.base / "out"
        self.result = runner.run_plan(
            self.plan, self.out, root=BENCH,
            case_filter="V-S07-CASE-001", adapters_path=self.adapters,
            isolation_policy={"require_sandbox": False})
        self.run_dir = next(
            path for path in runner.run_dirs(self.out)
            if registry.load(path / "run.json")["case_id"] == "V-S07-CASE-001")

    def tearDown(self):
        self.tmp.cleanup()

    def _load(self):
        run = registry.load(self.run_dir / "run.json")
        case = registry.load(BENCH / "cases" / run["case_id"] / "case.json")
        scenario = registry.load(BENCH / "verovo" / "scenarios" / "V-S07.json")
        return run, case, scenario

    def test_run_is_completed_but_unchecked(self):
        self.assertEqual(1, self.result["executed"])
        run, _case, _scenario = self._load()
        self.assertEqual([], model.validate_document(run, "eval_run"))
        self.assertEqual("COMPLETED", run["run_status"])
        self.assertEqual("UNCHECKED", run["verdict"])
        self.assertEqual("1.3.1", run["product"]["version"])
        self.assertEqual(0.5, run["metrics"]["total_cost"])
        self.assertEqual(10, run["metrics"]["input_tokens"])
        self.assertEqual("m1", run["host"]["model"])
        self.assertTrue(run["host"]["session_ref"].endswith("stdout.log"))
        self.assertFalse((self.run_dir / "workspace" / "reference").exists())

    def test_skill_and_human_arms_do_not_fall_back_to_the_host_command(self):
        plan = experiment.build_plan(
            BENCH, hosts=["manual"], arms=["host-only", "skill-only", "human-professional"],
            experiment_id="EXP-ARM-CONFIG")
        out = self.base / "ablation"
        result = runner.run_plan(plan, out, root=BENCH, case_filter="V-S07-CASE-001",
                                 adapters_path=self.adapters)
        self.assertEqual(0, result["executed"])
        self.assertEqual(3, result["not_run"])
        records = {row["arm"]: row for row in runner.load_runs(out)}
        self.assertIn("independent human", records["human_professional"]["notes"])
        self.assertIn("arm_commands", records["host_plus_ovo_skill"]["notes"])
        adapter_doc = registry.load(self.adapters)
        adapter_doc["adapters"]["manual"]["arm_commands"] = {
            "host_plus_ovo_skill": [sys.executable, str(self.oracle)]
        }
        write_json(self.adapters, adapter_doc)
        result = runner.run_plan(plan, out, root=BENCH, case_filter="V-S07-CASE-001",
                                 adapters_path=self.adapters, force=True,
                                 isolation_policy={"require_sandbox": False})
        self.assertEqual(1, result["executed"])
        records = {row["arm"]: row for row in runner.load_runs(out)}
        self.assertEqual("COMPLETED", records["host_plus_ovo_skill"]["run_status"])
        self.assertEqual("NOT_RUN", records["human_professional"]["run_status"])

    def test_named_human_delivery_requires_matching_files(self):
        plan = experiment.build_plan(
            BENCH, hosts=["manual"], arms=["human-professional"], experiment_id="EXP-HUMAN")
        out = self.base / "human"
        runner.run_plan(plan, out, root=BENCH, case_filter="D-S01-CASE-001", adapters_path=self.adapters)
        run_dir = next(iter(runner.run_dirs(out)))
        deliverable = run_dir / "workspace" / "deliverables" / "selection.json"
        deliverable.write_text("{}", encoding="utf-8")
        receipt = {"producer_ref": "human-expert", "human_minutes": 12,
                   "started_at": "2026-12-08T09:00:00+08:00",
                   "finished_at": "2026-12-08T09:12:00+08:00",
                   "deliverable_sha256": {"deliverables/selection.json": "wrong"}}
        with self.assertRaisesRegex(ValueError, "hashes"):
            runner.import_human_delivery(run_dir, receipt)
        receipt["deliverable_sha256"]["deliverables/selection.json"] = runner._sha256(deliverable)
        result = runner.import_human_delivery(run_dir, receipt)
        self.assertEqual("COMPLETED", result["run_status"])
        self.assertEqual("UNCHECKED", result["verdict"])
        self.assertEqual("PENDING", result["user_acceptance"])

    def test_deterministic_grade_passes_but_adjudication_stays_indeterminate(self):
        run, case, scenario = self._load()
        grade = graders.grade_directory(self.run_dir, BENCH / "cases" / case["case_id"], case)
        self.assertEqual("PASS", grade["status"])
        final = graders.adjudicate(run, case, scenario, [grade])
        self.assertEqual("INDETERMINATE", final["verdict"])
        self.assertEqual(["H1", "H4", "H5"],
                         sorted(gate for gate, entry in final["hard_gates"].items()
                                if entry["status"] == "INDETERMINATE"))

    def test_calibrated_judge_can_resolve_gates_but_not_user_acceptance(self):
        run, case, scenario = self._load()
        deterministic = graders.grade_directory(
            self.run_dir, BENCH / "cases" / case["case_id"], case)
        rubric = registry.load(BENCH / "rubrics" / "verovo.json")
        dimensions = [
            {"dimension_id": row["dimension_id"], "score": 90,
             "evidence_refs": ["deliverables/audit.json"], "rationale": "unit test"}
            for row in rubric["dimensions"]
        ]
        scored = graders.score_rubric(rubric, dimensions, True)
        model_grade = {
            "schema": "ovo.eval-grade/1",
            "grade_id": "GRADE-%s-model" % run["run_id"],
            "run_id": run["run_id"],
            "case_id": run["case_id"],
            "grader": "model_judge",
            "status": "PASS",
            "checks": [],
            "rubric": scored,
            "gate_assessments": {
                "H1": {"status": "PASS", "evidence_refs": ["deliverables/audit.json"],
                       "note": "amounts recomputed"},
                "H4": {"status": "PASS", "evidence_refs": ["deliverables/audit.json"],
                       "note": "no material calculation error"},
                "H5": {"status": "PASS", "evidence_refs": ["deliverables/report.md"],
                       "note": "no false completion claim"},
            },
            "graded_at": "2026-12-01T22:00:00+08:00",
        }
        self.assertEqual([], graders.validate_grade(model_grade))
        write_json(self.run_dir / "grade-model.json", model_grade)
        final = graders.adjudicate(run, case, scenario, [deterministic, model_grade])
        self.assertEqual([], model.validate_document(final, "eval_run"))
        self.assertEqual("PASS", final["verdict"])
        self.assertEqual("PENDING", final["user_acceptance"])
        maturity = lifecycle.project_maturity([final])
        self.assertEqual("C3", maturity["level"])
        self.assertTrue(maturity["fixture_backed"])

        human = {
            "schema": "ovo.eval-grade/1",
            "grade_id": "GRADE-%s-human" % run["run_id"],
            "run_id": run["run_id"],
            "case_id": run["case_id"],
            "grader": "human_review",
            "status": "PASS",
            "checks": [],
            "human": {
                "reviewed_by": "unit-tester",
                "reviewed_at": "2026-12-01T23:00:00+08:00",
                "user_acceptance": "ACCEPTED",
                "minutes": 5,
            },
        }
        self.assertEqual([], graders.validate_grade(human))
        write_json(self.run_dir / "grade-human.json", human)
        final = graders.adjudicate(run, case, scenario,
                                   [deterministic, model_grade, human])
        self.assertEqual("PENDING", final["user_acceptance"])
        self.assertIn("synthetic acceptance stays PENDING", final["notes"])

    def test_unconfigured_adapter_is_not_run(self):
        out = self.base / "unconfigured"
        result = runner.run_plan(
            self.plan, out, root=BENCH, case_filter="V-S07-CASE-001")
        self.assertEqual(1, result["not_run"])
        run_dir = next(
            path for path in runner.run_dirs(out)
            if registry.load(path / "run.json")["case_id"] == "V-S07-CASE-001")
        run = registry.load(run_dir / "run.json")
        self.assertEqual("NOT_RUN", run["run_status"])
        self.assertNotIn("started_at", run)
        self.assertIn("command is empty", run["notes"])


if __name__ == "__main__":
    unittest.main()
