from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from ovo_eval import graders
from ovo_eval.numeric_oracles import compute_numeric_anchors, missing_formula_contracts

ROOT = Path(__file__).resolve().parents[1]
REFS = (
    "V-S01-CASE-101", "V-S02-CASE-101", "V-S04-CASE-101", "V-S05-CASE-102", "V-S06-CASE-101",
    "V-S07-CASE-001", "V-S08-CASE-101", "V-S09-CASE-101", "V-S11-CASE-101", "V-S13-CASE-101",
    "V-S14-CASE-101",
)


class NumericOracleTest(unittest.TestCase):
    def test_independent_input_solution_passes_numeric_checks_and_prompt_declares_formulas(self):
        for ref in REFS:
            case_dir = ROOT / "benchmarks" / "cases" / ref
            prompt = (case_dir / "user_prompt.md").read_text(encoding="utf-8")
            self.assertEqual([], missing_formula_contracts(case_dir, prompt), ref)
            anchors = compute_numeric_anchors(case_dir)
            checks = json.loads((case_dir / "graders/deterministic.json").read_text())["checks"]
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                shutil.copytree(case_dir / "selftest/valid/deliverables", ws / "deliverables")
                shutil.copytree(case_dir / "inputs", ws / "inputs")
                audit_path = ws / "deliverables/audit.json"
                doc = json.loads(audit_path.read_text())
                for pointer, value in anchors.items():
                    doc[pointer.lstrip("/")] = int(value) if pointer == "/accepted_tasks" or pointer == "/retry_count" else value
                audit_path.write_text(json.dumps(doc), encoding="utf-8")
                for ch in checks:
                    if ch["type"] == "json_number_close":
                        self.assertEqual("PASS", graders.run_check(ch, ws)["status"], (ref, ch["check_id"]))


if __name__ == "__main__":
    unittest.main()
