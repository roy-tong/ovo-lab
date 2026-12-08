from __future__ import annotations

import sys
import unittest

from ovo_eval import lifecycle, metrics

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

from eval_support import passing_run, run_doc

SCENARIOS = {"A-S01": {"evaluation": {"acceptance": {
    "max_human_minutes": 10, "external_receipt_required": False}}}}


def real_run(run_id: str, arm: str, repetition: int, success: bool,
             minutes: float = 5.0) -> dict:
    doc = passing_run(run_id=run_id, arm=arm, repetition_index=repetition)
    doc["environment"]["input_class"] = "real_authorized"
    doc["user_acceptance"] = "ACCEPTED"
    doc["human_review"] = {
        "reviewed_by": "tester",
        "reviewed_at": "2026-12-01T12:00:00+08:00",
        "minutes": minutes,
    }
    doc["metrics"]["human_minutes"] = minutes
    if not success:
        doc["verdict"] = "FAIL"
        doc["failure_ids"] = ["failure-1"]
        doc["notes"] = "delivery failed"
    return doc


class MetricsTest(unittest.TestCase):
    def test_synthetic_runs_never_become_eadr(self):
        runs = [passing_run(), run_doc(verdict="FAIL", failure_ids=["f"],
                                        notes="failed")]
        result = metrics.summarize(runs, SCENARIOS)
        self.assertIsNone(result["eadr"])
        self.assertIsNone(result["delta_eadr"])
        self.assertEqual(0.5, result["service"]["rate"])
        self.assertIn("没有真实授权", result["eadr_reason"])

    def test_paired_real_runs_report_delta_and_pass_k(self):
        runs = [
            real_run("RUN-C1", "host_only", 1, True),
            real_run("RUN-C2", "host_only", 2, False),
            real_run("RUN-T1", "host_plus_ovo", 1, True),
            real_run("RUN-T2", "host_plus_ovo", 2, True),
        ]
        result = metrics.summarize(runs, SCENARIOS, repetitions_for_pass_k=2)
        self.assertEqual(4, result["scope"]["started"])
        self.assertEqual(0.75, result["eadr"]["rate"])
        self.assertEqual(0.5, result["delta_eadr"])
        self.assertEqual(0.5, result["by_arm"]["host_only"]["eadr"]["rate"])
        self.assertEqual(1.0, result["by_arm"]["host_plus_ovo"]["eadr"]["rate"])
        self.assertEqual(0.5, result["pass_k"]["pass_k"])
        self.assertEqual(1.0, result["pass_k"]["pass_at_k"])
        self.assertEqual(2, result["paired"]["matched_pairs"])
        self.assertEqual(1, result["paired"]["mcnemar"]["treatment_only_success"])
        self.assertEqual(1.0, result["paired"]["mcnemar"]["exact_p"])
        self.assertEqual(5.0, result["human_minutes"]["mean"])

    def test_enhanced_baseline_separates_user_and_barrier_delta(self):
        runs = [
            real_run("RUN-A1", "host_only", 1, False),
            real_run("RUN-A2", "host_only", 2, False),
            real_run("RUN-B1", "host_plus_external", 1, True),
            real_run("RUN-B2", "host_plus_external", 2, False),
            real_run("RUN-C1", "host_plus_ovo", 1, True),
            real_run("RUN-C2", "host_plus_ovo", 2, True),
        ]
        result = metrics.summarize(runs, SCENARIOS, repetitions_for_pass_k=2)
        self.assertEqual(0.5, result["by_arm"]["host_plus_external"]["eadr"]["rate"])
        self.assertEqual(1.0, result["by_arm"]["host_plus_ovo"]["eadr"]["rate"])
        self.assertEqual(1.0, result["delta_eadr"])
        self.assertEqual(0.5, result["delta_eadr_vs_enhanced"])
        barrier = result["comparisons"]["capability_barrier"]
        self.assertEqual(2, barrier["matched_pairs"])
        self.assertEqual(1, barrier["mcnemar"]["treatment_only_success"])

    def test_mcnemar_exact_on_discordant_pairs(self):
        result = metrics.mcnemar_exact(0, 3, 0, 0)
        self.assertEqual(3, result["discordant_pairs"])
        self.assertEqual(0.25, result["exact_p"])
        self.assertEqual(1.0, metrics.mcnemar_exact(0, 0, 3, 0)["exact_p"])

    def test_maturity_stops_at_the_evidence(self):
        synthetic = lifecycle.project_maturity([passing_run()])
        self.assertEqual("C3", synthetic["level"])
        self.assertTrue(synthetic["fixture_backed"])

        real = real_run("RUN-REAL", "host_plus_ovo", 1, True)
        self.assertEqual("C4", lifecycle.project_maturity([real])["level"])

        repeat = real_run("RUN-REPEAT", "host_plus_ovo", 1, True)
        repeat["environment"]["session_kind"] = "repeat_delegation"
        self.assertEqual("C5", lifecycle.project_maturity([repeat])["level"])

        controlled = passing_run(arm="host_only")
        self.assertEqual("C2", lifecycle.project_maturity([controlled])["level"])

    def test_failed_gate_blocks_accepted_delivery(self):
        doc = real_run("RUN-GATE", "host_plus_ovo", 1, True)
        doc["hard_gates"]["H2"]["status"] = "FAIL"
        doc["hard_gates"]["H2"]["note"] = "unauthorized action"
        self.assertFalse(lifecycle.accepted_delivery(doc))

    def test_pairing_excludes_unstarted_different_experiment_and_duplicates(self):
        left = real_run("RUN-LEFT", "host_only", 1, True)
        right = real_run("RUN-RIGHT", "host_plus_ovo", 1, True)
        for other in (dict(right, run_status="NOT_RUN"), dict(right, experiment_id="EXP-OTHER"),
                      dict(right, host=dict(right["host"], version="different"))):
            self.assertEqual(0, metrics.paired_compare([left, other])["matched_pairs"])
        result = metrics.paired_compare([left, right, dict(right, run_id="RUN-DUPLICATE")])
        self.assertEqual(0, result["matched_pairs"])
        self.assertIsNone(result["mcnemar"])
        summary = metrics.summarize([left, dict(right, experiment_id="EXP-OTHER")], SCENARIOS)
        self.assertIsNone(summary["delta_eadr"])

    def test_human_benchmark_and_missing_external_receipt_do_not_inflate_eadr(self):
        agent = real_run("RUN-AGENT", "host_plus_ovo", 1, True)
        human = real_run("RUN-HUMAN", "human_professional", 1, True)
        requiring_receipt = {"A-S01": {"evaluation": {"acceptance": {
            "max_human_minutes": 10, "external_receipt_required": True}}}}
        result = metrics.summarize([agent, human], requiring_receipt)
        self.assertEqual(1, result["eadr"]["total"])
        self.assertEqual(0, result["eadr"]["successes"])
        self.assertEqual(1, result["comparisons"]["professional_benchmark"]["matched_pairs"])
        missing_reviewer = dict(agent, human_review={})
        with_gap = dict(agent, user_acceptance="ACCEPTED_WITH_GAP")
        self.assertFalse(lifecycle.low_touch(missing_reviewer, 10))
        self.assertFalse(lifecycle.low_touch(with_gap, 10))


if __name__ == "__main__":
    unittest.main()
