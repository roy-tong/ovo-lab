from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from ovo_acceptance import model
from ovo_eval import policies, registry

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"


class BenchmarkRegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = registry.validate_all(BENCH)
        cls.catalog = registry.load_catalog(BENCH)

    def test_the_committed_assets_validate(self):
        self.assertTrue(self.result["ok"], self.result["errors"])

    def test_counts_cover_five_products(self):
        self.assertGreaterEqual(len(self.catalog["capabilities"]), 40)
        self.assertGreaterEqual(len(self.catalog["scenarios"]), 57)
        self.assertGreaterEqual(len(self.catalog["suites"]), 5)
        for product in ("askovo", "growovo", "verovo", "folovo"):
            self.assertEqual(10, sum(
                1 for row in self.catalog["capabilities"].values()
                if row["product"] == product))
        self.assertGreaterEqual(sum(
            1 for row in self.catalog["capabilities"].values()
            if row["product"] == "vidovo"), 1)
        self.assertGreaterEqual(len(registry.list_cases(BENCH)), 4)

    def test_suite_planned_counts_match_built_cases(self):
        doc = registry.load(BENCH / "registry" / "suites.json")
        self.assertEqual([], registry.validate_suite_catalog(doc))
        doc["suites"][2]["planned_case_count"] = 1
        codes = [item["code"] for item in registry.validate_suite_catalog(doc)]
        self.assertIn("PLANNED_COUNT_MISMATCH", codes)

    def test_catalog_dates_cannot_drift_behind_the_version(self):
        doc = registry.load(BENCH / "registry" / "scenarios.json")
        doc["updated_at"] = "2026-11-01"
        codes = [item["code"] for item in registry.validate_scenario_catalog(doc)]
        self.assertIn("UPDATED_BEFORE_VERSION", codes)
        doc["updated_at"] = "not-a-date"
        codes = [item["code"] for item in registry.validate_scenario_catalog(doc)]
        self.assertIn("UPDATED_AT", codes)

    def test_legacy_scenario_ids_are_preserved(self):
        ids = set(self.catalog["scenarios"])
        for scenario_id in ("A-S01", "A-S15", "G-S01", "G-S16",
                            "V-S01", "V-S16", "F-S01", "F-S10",
                            "LAB-S01", "LAB-S08"):
            self.assertIn(scenario_id, ids)

    def test_each_flagship_contract_is_valid(self):
        for path in registry.iter_scenario_contracts(BENCH):
            doc = registry.load(path)
            self.assertEqual([], model.validate_document(doc), path)
            self.assertEqual("C3", doc["evaluation"]["target_maturity"])

    def test_rubric_weights_sum_to_one_hundred(self):
        for product in ("askovo", "growovo", "verovo", "folovo", "vidovo"):
            doc = registry.load(BENCH / "rubrics" / ("%s.json" % product))
            self.assertEqual([], registry.validate_rubric(doc))
            self.assertEqual(100, sum(row["weight"] for row in doc["dimensions"]))

    def test_case_rejects_hidden_input_overlap(self):
        case_dir = BENCH / "cases" / "A-S01-CASE-001"
        doc = registry.load(case_dir / "case.json")
        doc["inputs"] = doc["inputs"] + [doc["hidden_refs"][0]]
        errors = registry.validate_case(case_dir, doc)
        self.assertIn("HIDDEN_OVERLAP", [item["code"] for item in errors])

    def test_suite_status_is_explicit(self):
        suites = self.catalog["suites"]
        self.assertEqual("ready", suites["flagship"]["status"])
        self.assertGreaterEqual(len(suites["flagship"]["case_ids"]), 4)
        for name in ("regression", "capability", "generalization", "real-world"):
            self.assertIn(suites[name]["status"], ("ready", "partial", "planned"))
            if suites[name]["status"] == "planned":
                self.assertEqual([], suites[name]["case_ids"])

    def test_coverage_names_gaps_without_inventing_results(self):
        result = registry.coverage(BENCH)
        self.assertGreaterEqual(result["totals"]["cases"], 4)
        self.assertGreaterEqual(result["totals"]["scenario_contracts"], 4)
        self.assertIn("scenarios_without_case", result["missing"])
        self.assertEqual(["resovo"], result["missing"]["products_without_flagship_case"])


class PrivateRootTest(unittest.TestCase):
    def test_private_root_is_validated_separately(self):
        with tempfile.TemporaryDirectory() as directory:
            private = Path(directory) / "private"
            shutil.copytree(BENCH / "cases" / "A-S01-CASE-001",
                            private / "cases" / "A-S01-CASE-901")
            shutil.copytree(BENCH / "rubrics", private / "rubrics")
            case_path = private / "cases" / "A-S01-CASE-901" / "case.json"
            doc = json.loads(case_path.read_text())
            doc["case_id"] = "A-S01-CASE-901"
            doc["visibility"] = "private"
            case_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
            result = registry.validate_all(BENCH, private)
            self.assertTrue(result["ok"], result["errors"])
            self.assertEqual(1, result["counts"]["private_cases"])


class PolicyTest(unittest.TestCase):
    def test_policies_validate(self):
        result = policies.validate_all()
        self.assertTrue(result["ok"], result["errors"])

    def test_release_gate_needs_a_rule(self):
        doc = registry.load(ROOT / "eval_policies" / "release-gates.json")
        doc["gates"][0]["rule"] = ""
        self.assertIn("RULE",
                      [item["code"] for item in policies.validate_release_gates(doc)])


if __name__ == "__main__":
    unittest.main()
