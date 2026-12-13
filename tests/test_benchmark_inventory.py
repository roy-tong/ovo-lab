"""Benchmark data governance: every case directory is registered exactly once.

The catalogue is the only machine-readable inventory. Documentation totals
drift, so this guard pins the *relationship* (directories == suite ids ==
scenario case refs) instead of a hand-written number, and checks the private
set with the same rule.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ovo_eval import registry  # noqa: E402

PUBLIC = ROOT / "benchmarks"
PRIVATE = ROOT / "benchmarks-private"


def _case_dirs(root: Path) -> set:
    return {path.name for path in (root / "cases").iterdir() if path.is_dir()}


def _suite_ids(path: Path) -> set:
    document = json.loads(path.read_text(encoding="utf-8"))
    ids = set()
    for row in document.get("suites") or []:
        ids.update(str(item) for item in row.get("case_ids") or [])
    return ids


class BenchmarkInventoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = registry.validate_all(PUBLIC, PRIVATE if PRIVATE.is_dir() else None)
        cls.counts = cls.report["counts"]

    def test_validation_is_green(self):
        self.assertTrue(self.report["ok"], self.report["errors"][:5])

    def test_public_case_directories_match_the_catalogue(self):
        directories = _case_dirs(PUBLIC)
        self.assertEqual(len(directories), self.counts["cases"])
        self.assertEqual([], self.report["orphan_cases"])

    def test_every_public_suite_declares_its_real_case_count(self):
        document = json.loads((PUBLIC / "registry" / "suites.json").read_text(encoding="utf-8"))
        for suite in document["suites"]:
            self.assertEqual(
                suite.get("planned_case_count"), len(suite.get("case_ids") or []),
                "suite %s planned_case_count is stale" % suite.get("suite_id"),
            )

    def test_public_suite_ids_equal_case_directories(self):
        self.assertEqual(_case_dirs(PUBLIC),
                         _suite_ids(PUBLIC / "registry" / "suites.json"))

    def test_public_scenario_refs_equal_case_directories(self):
        document = json.loads((PUBLIC / "registry" / "scenarios.json")
                              .read_text(encoding="utf-8"))
        refs = set()
        for row in document["scenarios"]:
            refs.update(str(item) for item in row.get("case_refs") or [])
        self.assertEqual(_case_dirs(PUBLIC), refs)

    def test_private_inventory_is_consistent_when_present(self):
        if not PRIVATE.is_dir():
            self.skipTest("private benchmark checkout is not available")
        self.assertEqual(len(_case_dirs(PRIVATE)), self.counts["private_cases"])
        self.assertEqual([], self.report["private_orphan_cases"])
        self.assertEqual(_case_dirs(PRIVATE),
                         _suite_ids(PRIVATE / "registry" / "private-suites.json"))
        requests = (PRIVATE / "datasets" / "real-requests" / "requests-private.jsonl")
        if requests.is_file():
            rows = sum(1 for line in requests.read_text(encoding="utf-8").splitlines()
                       if line.strip())
            self.assertEqual(rows, self.counts["private_requests"])
        document = json.loads((PRIVATE / "registry" / "scenarios-private.json")
                              .read_text(encoding="utf-8"))
        refs = set()
        for row in document["scenarios"]:
            refs.update(str(item) for item in row.get("case_refs") or [])
        # Historical regression cases (CASE-701) are registered through the
        # private suites, not the scenario catalog; both must be subsets.
        self.assertTrue(refs <= _case_dirs(PRIVATE))
        self.assertEqual(len(refs), self.counts["private_requests"])

    def test_private_suite_counts_are_not_stale(self):
        if not PRIVATE.is_dir():
            self.skipTest("private benchmark checkout is not available")
        document = json.loads((PRIVATE / "registry" / "private-suites.json")
                              .read_text(encoding="utf-8"))
        for suite in document["suites"]:
            self.assertEqual(suite.get("planned_case_count"),
                             len(suite.get("case_ids") or []),
                             "private suite %s is stale" % suite.get("suite_id"))

    def test_readme_has_no_hand_written_total(self):
        text = (PUBLIC / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("166 个用例", text)
        self.assertIn("ovo_eval validate", text)


if __name__ == "__main__":
    unittest.main()
