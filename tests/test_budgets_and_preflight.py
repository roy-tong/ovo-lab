from __future__ import annotations

import unittest

from ovo_eval.budgets import classify_attempt, resolve_budget, summarize_attempts
from ovo_eval.isolation import build_seatbelt_profile
from ovo_eval.preflight import check_ac_power, check_host_shell_write


class BudgetAndPreflightTest(unittest.TestCase):
    def test_budget_tracks_and_failure_categories(self):
        self.assertEqual(360.0, resolve_budget("performance")["wall_budget_seconds"])
        self.assertEqual(1800.0, resolve_budget("conformance")["wall_budget_seconds"])
        self.assertEqual("BUDGET_EXHAUSTED", classify_attempt({"run_status": "TIMEOUT", "timed_out": True}))
        self.assertEqual("ENVIRONMENT_INVALID", classify_attempt({"run_status": "TIMEOUT", "clock_drift_seconds": -500}))
        self.assertEqual("MODEL_QUALITY", classify_attempt({"run_status": "COMPLETED", "deterministic_pass": False}))
        summary = summarize_attempts([
            {"cell_id": "a", "deterministic_pass": True, "run_status": "COMPLETED"},
            {"cell_id": "a", "deterministic_pass": True, "run_status": "COMPLETED"},
            {"cell_id": "a", "deterministic_pass": True, "run_status": "COMPLETED"},
            {"cell_id": "b", "deterministic_pass": False, "run_status": "TIMEOUT", "environment_invalid": True},
        ])
        self.assertEqual(1, summary["stable_cells"])
        self.assertEqual(1, summary["quarantined_attempts"])

    def test_profile_supports_scoped_write_allow(self):
        text = build_seatbelt_profile(workspace="/tmp", home="/tmp", tmp="/tmp", write_allow=["/private/tmp/claude-501"])
        self.assertIn("/private/tmp/claude-501", text)

    def test_host_shell_canary_in_real_sandbox(self):
        canary = check_host_shell_write("claude_code")
        self.assertTrue(canary["ok"], canary)
        self.assertFalse(canary["eperm"])

    def test_power_check_shape(self):
        result = check_ac_power(required=False)
        self.assertIn("ok", result)


if __name__ == "__main__":
    unittest.main()
