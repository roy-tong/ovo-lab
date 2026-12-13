"""Dataset references and counts stay one projection, not hand-maintained copies."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_dataset_consistency  # noqa: E402


class DatasetConsistencyTest(unittest.TestCase):
    def test_checked_in_dataset_has_no_drift(self):
        payload = check_dataset_consistency.check(ROOT)
        self.assertEqual([], payload["problems"], json.dumps(
            payload, ensure_ascii=False, indent=2))

    def test_builder_preserves_curated_capability_cases(self):
        suites = json.loads((ROOT / "benchmarks" / "registry" / "suites.json")
                            .read_text(encoding="utf-8"))
        capability = next(row for row in suites["suites"]
                          if row["suite_id"] == "capability")
        self.assertIn("D-S02-CASE-001", capability["case_ids"])
        self.assertEqual(capability["planned_case_count"],
                         len(capability["case_ids"]))

    def test_cli_exits_zero(self):
        done = subprocess.run(
            [sys.executable, "scripts/check_dataset_consistency.py", "--json"],
            cwd=ROOT, text=True, capture_output=True, timeout=120,
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
