from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
DATASETS = BENCH / "datasets"
CASES = BENCH / "cases"


def _jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


class CorpusDatasetTest(unittest.TestCase):
    def test_manifests_match_corpus_hashes(self):
        for product in ("askovo", "growovo", "folovo"):
            manifest_path = DATASETS / product / "manifest.json"
            corpus_path = DATASETS / product / "corpus.jsonl"
            self.assertTrue(manifest_path.is_file(), product)
            self.assertTrue(corpus_path.is_file(), product)
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual("ovo.eval-dataset/1", manifest["schema"])
            self.assertEqual(product, manifest["product"])
            self.assertEqual(len(_jsonl(corpus_path)), manifest["record_count"])
            self.assertEqual(_sha256(corpus_path), manifest["sha256"])

    def test_corpus_rows_have_provenance(self):
        for product in ("askovo", "growovo", "folovo"):
            for row in _jsonl(DATASETS / product / "corpus.jsonl"):
                for key in ("record_id", "source_platform", "source_url",
                            "topic_id", "split", "text", "collected_at"):
                    self.assertTrue(str(row.get(key) or "").strip(),
                                    "%s missing %s" % (row.get("record_id"), key))
                self.assertIn(row["split"], ("capability", "generalization"))

    def test_case_corpus_is_a_subset_of_the_dataset(self):
        domain_ids = {row["record_id"] for row in
                      _jsonl(DATASETS / "domains" / "corpus.jsonl")}
        cjk_ids = {row["record_id"] for row in
                   _jsonl(DATASETS / "cjk" / "corpus.jsonl")}
        for product in ("askovo", "growovo", "folovo"):
            corpus = {row["record_id"] for row in
                      _jsonl(DATASETS / product / "corpus.jsonl")}
            for case in CASES.glob("%s-S*/case.json" % (
                    "A" if product == "askovo" else "G" if product == "growovo" else "F")):
                doc = json.loads(case.read_text(encoding="utf-8"))
                if doc["product"] != product:
                    continue
                input_path = case.parent / "inputs" / "corpus.jsonl"
                if not input_path.is_file():
                    continue
                allowed = corpus
                if case.parent.name.startswith("F-S01-CASE-50"):
                    allowed = corpus | domain_ids | cjk_ids
                for row in _jsonl(input_path):
                    self.assertIn(row["record_id"], allowed,
                                  "%s cites unknown record" % case.parent.name)

    def test_hidden_refs_do_not_overlap_inputs(self):
        for case in CASES.glob("*/case.json"):
            doc = json.loads(case.read_text(encoding="utf-8"))
            inputs = set(doc.get("inputs") or [])
            hidden = set(doc.get("hidden_refs") or [])
            self.assertFalse(inputs & hidden, case.parent.name)

    def test_scenario_coverage_is_declared(self):
        # Private cases moved out of the public tree; a public scenario may have
        # no case if the gap is explicitly declared, but it must not claim a
        # contract or acceptance without one.
        scenarios = json.loads((BENCH / "registry" / "scenarios.json").read_text(
            encoding="utf-8"))["scenarios"]
        for row in scenarios:
            if row.get("case_refs"):
                self.assertTrue(row.get("eval_contract_ref"),
                                "%s has cases but no contract" % row["scenario_id"])
            else:
                self.assertTrue(row.get("missing"),
                                "%s has no case and no declared gap" % row["scenario_id"])
                self.assertIsNone(row.get("eval_contract_ref"),
                                  "%s has a contract but no public case"
                                  % row["scenario_id"])

    def test_capabilities_in_the_four_product_corpus_have_at_least_two_requests(self):
        requests = _jsonl(DATASETS / "real-requests" / "requests.jsonl")
        grouped = {}
        for row in requests:
            grouped.setdefault(row["capability"], []).append(row)
        capabilities = [row["capability_id"] for row in json.loads(
            (BENCH / "registry" / "capabilities.json").read_text(
                encoding="utf-8"))["capabilities"] if row["product"] in {"askovo", "growovo", "verovo", "folovo"}]
        for capability_id in capabilities:
            self.assertGreaterEqual(len(grouped.get(capability_id, [])), 2,
                                    capability_id)

    def test_coverage_suites(self):
        suites = json.loads((BENCH / "registry" / "suites.json").read_text(
            encoding="utf-8"))
        by_id = {row["suite_id"]: row for row in suites["suites"]}
        self.assertGreaterEqual(len(by_id["scenario_coverage"]["case_ids"]), 28)
        self.assertEqual("ready", by_id["scenario_coverage"]["status"])
        self.assertEqual("ready", by_id["cross_product"]["status"])
        self.assertGreaterEqual(len(by_id["cross_product"]["case_ids"]), 8)

    def test_suite_counts(self):
        suites = json.loads((BENCH / "registry" / "suites.json").read_text(encoding="utf-8"))
        by_id = {row["suite_id"]: row for row in suites["suites"]}
        self.assertGreaterEqual(len(by_id["flagship"]["case_ids"]), 4)
        self.assertGreaterEqual(len(by_id["capability"]["case_ids"]), 40)
        self.assertGreaterEqual(len(by_id["regression"]["case_ids"]), 12)
        self.assertGreaterEqual(len(by_id["generalization"]["case_ids"]), 12)
        self.assertEqual("planned", by_id["real-world"]["status"])


if __name__ == "__main__":
    unittest.main()
