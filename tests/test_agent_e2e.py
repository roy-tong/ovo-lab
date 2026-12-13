from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from ovo_acceptance import model

ROOT = Path(__file__).resolve().parents[1]


def _codes(errors):
    return [item["code"] for item in errors]


def _example():
    return model.load_json(ROOT / "examples" / "agent-e2e-refusal.json")


def _real_success():
    doc = _example()
    doc["input_class"] = "real_authorized"
    doc["outcome"] = "REAL_SUCCESS"
    doc["evidence"]["deliverable_refs"] = ["artifacts/decision-brief.md"]
    doc["human_review"]["accepted"] = True
    return doc


def _review_required():
    doc = _example()
    doc["input_class"] = "real_authorized"
    doc["outcome"] = "REVIEW_REQUIRED"
    doc["evidence"]["deliverable_refs"] = ["artifacts/decision-brief.md"]
    doc["human_review"]["accepted"] = False
    del doc["human_review"]["minutes"]
    doc["notes"] = "Delivery exists; named human acceptance is still pending."
    return doc


class AgentE2ERunTest(unittest.TestCase):
    def test_synthetic_refusal_example_is_valid(self):
        self.assertEqual([], model.validate_document(_example()))

    def test_real_success_with_real_inputs_and_human_acceptance_is_valid(self):
        self.assertEqual([], model.validate_document(_real_success()))

    def test_review_required_allows_pending_acceptance_without_fabricated_minutes(self):
        doc = _review_required()
        self.assertNotIn("minutes", doc["human_review"])
        self.assertEqual([], model.validate_document(doc))

    def test_review_required_uses_null_for_absent_review_event(self):
        doc = _review_required()
        doc["human_review"]["reviewed_by"] = None
        doc["human_review"]["reviewed_at"] = None
        self.assertNotIn("minutes", doc["human_review"])
        self.assertEqual([], model.validate_document(doc))

        doc["human_review"]["reviewed_by"] = ""
        self.assertIn("MIN_LENGTH", _codes(model.validate_document(doc)))
        doc["human_review"]["reviewed_by"] = None
        doc["human_review"]["reviewed_at"] = ""
        self.assertIn("PATTERN", _codes(model.validate_document(doc)))

    def test_real_success_rejects_null_review_and_missing_acceptance(self):
        for field in ("reviewed_by", "reviewed_at"):
            with self.subTest(null_field=field):
                doc = _real_success()
                doc["human_review"][field] = None
                errors = model.validate_document(doc)
                self.assertIn("TYPE", _codes(errors))
                self.assertIn("human_review." + field, [item["path"] for item in errors])
        doc = _real_success()
        doc["human_review"]["accepted"] = None
        self.assertIn("SUCCESS_WITHOUT_HUMAN_ACCEPTANCE",
                      _codes(model.validate_document(doc)))
        doc = _real_success()
        del doc["human_review"]["accepted"]
        errors = model.validate_document(doc)
        self.assertIn("SUCCESS_WITHOUT_HUMAN_ACCEPTANCE", _codes(errors))
        self.assertIn("REQUIRED", _codes(errors))

    def test_review_required_needs_deliverable_and_unaccepted_review(self):
        doc = _review_required()
        doc["evidence"]["deliverable_refs"] = []
        self.assertIn("REVIEW_REQUIRED_WITHOUT_DELIVERABLE",
                      _codes(model.validate_document(doc)))
        doc = _review_required()
        doc["human_review"]["accepted"] = True
        self.assertIn("REVIEW_REQUIRED_ACCEPTANCE_CONFLICT",
                      _codes(model.validate_document(doc)))

    def test_existing_outcomes_still_require_review_minutes(self):
        doc = _example()
        del doc["human_review"]["minutes"]
        errors = model.validate_document(doc)
        self.assertIn("REQUIRED", _codes(errors))
        self.assertIn("human_review.minutes", [item["path"] for item in errors])

    def test_synthetic_input_cannot_be_real_success(self):
        doc = _real_success()
        doc["input_class"] = "synthetic"
        self.assertIn("SYNTHETIC_NOT_REAL_SUCCESS", _codes(model.validate_document(doc)))

    def test_success_requires_human_acceptance(self):
        doc = _real_success()
        doc["human_review"]["accepted"] = False
        self.assertIn("SUCCESS_WITHOUT_HUMAN_ACCEPTANCE", _codes(model.validate_document(doc)))

    def test_success_requires_final_deliverable(self):
        doc = _real_success()
        doc["evidence"]["deliverable_refs"] = []
        self.assertIn("SUCCESS_WITHOUT_DELIVERABLE", _codes(model.validate_document(doc)))

    def test_success_cannot_carry_open_defects(self):
        doc = _real_success()
        doc["defect_ids"] = ["A-P0-1"]
        self.assertIn("SUCCESS_WITH_OPEN_DEFECTS", _codes(model.validate_document(doc)))

    def test_growovo_success_requires_external_observation_and_receipt(self):
        doc = _real_success()
        doc["case_id"] = "G-E2E-01"
        doc["product"] = "growovo"
        codes = _codes(model.validate_document(doc))
        self.assertIn("GROWOVO_EXTERNAL_RESULT_REQUIRED", codes)
        self.assertIn("GROWOVO_RECEIPT_REQUIRED", codes)
        doc["external_result_observed"] = True
        doc["evidence"]["external_receipt_refs"] = ["receipts/platform-001.json"]
        self.assertEqual([], model.validate_document(doc))

    def test_incorrect_delivery_requires_tracked_defect(self):
        doc = _example()
        doc["outcome"] = "INCORRECT_DELIVERY"
        self.assertIn("INCORRECT_WITHOUT_DEFECT", _codes(model.validate_document(doc)))
        doc["defect_ids"] = ["A-P0-1"]
        self.assertEqual([], model.validate_document(doc))

    def test_refusal_and_takeover_keep_their_reason_and_human_cost(self):
        doc = _example()
        doc["notes"] = ""
        self.assertIn("REFUSAL_NEEDS_REASON", _codes(model.validate_document(doc)))
        doc = _example()
        doc["outcome"] = "HUMAN_TAKEOVER"
        doc["human_review"]["minutes"] = 0
        self.assertIn("TAKEOVER_NEEDS_TIME", _codes(model.validate_document(doc)))

    def test_time_order_is_checked(self):
        doc = _example()
        doc["finished_at"] = doc["started_at"]
        doc["started_at"] = "2026-11-22T11:00:00+08:00"
        self.assertIn("TIME_ORDER", _codes(model.validate_document(doc)))

    def test_run_records_release_experiment_cost_errors_attribution_and_followup(self):
        doc = _example()
        doc["outcome"] = "INCORRECT_DELIVERY"
        doc["defect_ids"] = ["A-P0-1"]
        doc.update({
            "release": {
                "version": "2.28.1",
                "commit": "cc3cfff45de55839a85e5c62d658d7b76858f8b2",
                "artifact_sha256": "sha256:" + "a" * 64,
            },
            "task_class": "unseen_task",
            "preregistered": True,
            "preregistration_ref": "e2e/cases.json#A-E2E-01",
            "cost": {"amount": 1.23, "currency": "USD", "source_ref": "receipts/model.json"},
            "major_errors": [{"description": "wrong delivery", "evidence_ref": "defects/A-P0-1"}],
            "failure_attribution": {
                "category": "product_design",
                "evidence_ref": "defects/A-P0-1",
                "notes": "The released workflow accepted an incomplete result.",
            },
            "second_task_ref": "runs/A-E2E-02-product.json",
        })
        self.assertEqual([], model.validate_document(doc))

    def test_folovo_product_and_baseline_runs_are_supported(self):
        for arm in ("product", "baseline"):
            with self.subTest(arm=arm):
                doc = _example()
                doc["case_id"] = "F-E2E-01"
                doc["product"] = "folovo"
                doc["arm"] = arm
                self.assertEqual([], model.validate_document(doc))

    def test_failure_attribution_rejects_an_unregistered_category(self):
        doc = _example()
        doc["failure_attribution"] = {
            "category": "prompt",
            "evidence_ref": "defects/A-P0-1",
        }
        self.assertIn("ENUM", _codes(model.validate_document(doc)))


class AgentE2ECaseMatrixTest(unittest.TestCase):
    def setUp(self):
        self.matrix = json.loads((ROOT / "e2e" / "cases.json").read_text(encoding="utf-8"))
        self.cases = self.matrix["cases"]

    def test_seventeen_cases_preserve_nine_historical_rows_and_add_folovo(self):
        expected_totals = {"askovo": 3, "growovo": 3, "verovo": 3, "folovo": 8}
        self.assertEqual(17, len(self.cases))
        self.assertEqual(17, len({case["case_id"] for case in self.cases}))
        for product, total in expected_totals.items():
            self.assertEqual(total, len([case for case in self.cases if case["product"] == product]))

        historical = [case for case in self.cases if case["product"] != "folovo"]
        self.assertEqual([
            "A-E2E-01", "A-E2E-02", "A-E2E-03", "G-E2E-01", "G-E2E-02",
            "G-E2E-03", "V-E2E-01", "V-E2E-02", "V-E2E-03",
        ], [case["case_id"] for case in historical])
        self.assertNotIn("status", historical[0])
        self.assertIn("product and baseline", self.matrix["run_rule"])
        self.assertEqual("2026-11-27", self.matrix["version"])
        self.assertEqual("REVIEW_REQUIRED", self.matrix["status"])
        self.assertEqual("2026-11-27", self.matrix["last_run"])
        self.assertIn("九类Agent-E2E-20261127", self.matrix["review_pack"])
        self.assertEqual(
            "18 fresh product/baseline sessions ran locally on 2026-11-27 with isolated "
            "HOME/CODEX_HOME and no external writes. Eight pairs had the same outcome, one "
            "product arm was worse, and one pair produced a REAL_SUCCESS candidate. No named "
            "human acceptance exists, so the matrix is REVIEW_REQUIRED, not passed.",
            self.matrix["evidence_boundary"])

    def test_folovo_cases_are_formal_not_run_preregistrations(self):
        folovo = [case for case in self.cases if case["product"] == "folovo"]
        self.assertEqual(["F-E2E-%02d" % number for number in range(1, 9)],
                         [case["case_id"] for case in folovo])
        for number, case in enumerate(folovo, 1):
            with self.subTest(case_id=case["case_id"]):
                self.assertEqual("F-S%02d" % number, case["scenario_id"])
                self.assertEqual("NOT_RUN", case["status"])
                self.assertTrue(case["intent"].strip())
                self.assertTrue(case["required_inputs"])
                self.assertTrue(case["required_result"].strip())
                self.assertFalse(case["external_receipt_required"])

    def test_growovo_cases_require_external_receipts(self):
        for case in self.cases:
            if case["product"] == "growovo":
                self.assertTrue(case["external_receipt_required"])


class OutcomeScenarioCatalogTest(unittest.TestCase):
    def setUp(self):
        self.catalog = json.loads(
            (ROOT / "e2e" / "outcome-scenarios.json").read_text(encoding="utf-8"))
        self.scenarios = self.catalog["scenarios"]
        self.tasks = [task for scenario in self.scenarios for task in scenario["tasks"]]

    def test_catalog_has_32_scenarios_and_96_unique_unseen_tasks(self):
        self.assertEqual(32, len(self.scenarios))
        self.assertEqual(32, len({scenario["scenario_id"] for scenario in self.scenarios}))
        self.assertEqual(96, len(self.tasks))
        self.assertEqual(96, len({task["task_id"] for task in self.tasks}))
        expected_totals = {"askovo": 6, "growovo": 6, "verovo": 6,
                           "folovo": 8, "vidovo": 6}
        for product, total in expected_totals.items():
            scenarios = [scenario for scenario in self.scenarios if scenario["product"] == product]
            self.assertEqual(total, len(scenarios))
            self.assertEqual(total * 3,
                             sum(len(scenario["tasks"]) for scenario in scenarios))

    def test_every_task_has_inputs_result_authorization_metrics_and_not_run_status(self):
        for scenario in self.scenarios:
            self.assertEqual(3, len(scenario["tasks"]), scenario["scenario_id"])
            for task in scenario["tasks"]:
                with self.subTest(task_id=task.get("task_id")):
                    self.assertTrue(task["task_id"].startswith(scenario["scenario_id"] + "-T"))
                    self.assertEqual("unseen_task", task["task_class"])
                    self.assertEqual("NOT_RUN", task["status"])
                    self.assertTrue(task["intent"].strip())
                    self.assertTrue(task["required_inputs"])
                    self.assertTrue(all(value.strip() for value in task["required_inputs"]))
                    self.assertTrue(task["required_result"].strip())
                    self.assertTrue(task["authorization_class"].strip())
                    self.assertTrue(task["external_write_class"].strip())
                    self.assertTrue(task["acceptance_metric_ids"])
                    self.assertTrue(all(metric.startswith(scenario["product"] + ".")
                                        for metric in task["acceptance_metric_ids"]))
                    if scenario["product"] == "growovo":
                        self.assertNotEqual("none", task["external_write_class"])
                    else:
                        self.assertEqual("none", task["external_write_class"])


if __name__ == "__main__":
    unittest.main()
