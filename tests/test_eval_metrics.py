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

    def test_cost_is_never_summed_across_currencies(self):
        usd = real_run("RUN-USD", "host_plus_ovo", 1, True)
        usd["metrics"].update(total_cost=1.5, cost_currency="USD")
        eur = real_run("RUN-EUR", "host_plus_ovo", 2, True)
        eur["metrics"].update(total_cost=1.2, cost_currency="EUR")
        result = metrics.summarize([usd, eur], SCENARIOS)
        self.assertFalse(result["cost"]["complete"])
        self.assertIsNone(result["cost"]["total"])
        self.assertIsNone(result["cost"]["per_accepted_delivery"])
        self.assertEqual(["EUR", "USD"], result["cost"]["currencies"])
        self.assertEqual(1.5, result["cost"]["by_currency"]["USD"]["total"])
        self.assertEqual(1.2, result["cost"]["by_currency"]["EUR"]["total"])
        self.assertIn("跨币种不求和", result["cost"]["reason"])

    def test_single_currency_cost_keeps_unit_cost_only_when_complete(self):
        run = real_run("RUN-USD", "host_plus_ovo", 1, True)
        run["metrics"].update(total_cost=2.0, cost_currency="USD")
        result = metrics.summarize([run], SCENARIOS)
        self.assertTrue(result["cost"]["complete"])
        self.assertEqual(2.0, result["cost"]["total"])
        self.assertIsNone(result["cost"]["per_accepted_delivery"])
        self.assertEqual(2.0, result["economics"]["by_arm"]["host_plus_ovo"]
                         ["cost"]["per_accepted_delivery"])
        missing_currency = real_run("RUN-NO-CUR", "host_plus_ovo", 2, True)
        missing_currency["metrics"]["total_cost"] = 1.0
        incomplete = metrics.summarize([run, missing_currency], SCENARIOS)
        self.assertFalse(incomplete["cost"]["complete"])
        self.assertIsNone(incomplete["cost"]["total"])
        self.assertEqual(1, incomplete["cost"]["unpriced"])
        self.assertEqual(1, incomplete["cost"]["by_currency"]["UNSPECIFIED"]["unpriced"])
        self.assertEqual(0, incomplete["cost"]["by_currency"]["UNSPECIFIED"]["measured"])

    def test_paired_cost_differences_are_bucketed_by_currency(self):
        left_usd = real_run("RUN-USD-C", "host_only", 1, True)
        right_usd = real_run("RUN-USD-T", "host_plus_ovo", 1, True)
        left_usd["metrics"].update(total_cost=10, cost_currency="USD")
        right_usd["metrics"].update(total_cost=8, cost_currency="USD")
        left_eur = real_run("RUN-EUR-C", "host_only", 2, True)
        right_eur = real_run("RUN-EUR-T", "host_plus_ovo", 2, True)
        left_eur["metrics"].update(total_cost=20, cost_currency="EUR")
        right_eur["metrics"].update(total_cost=15, cost_currency="EUR")
        result = metrics.paired_compare([left_usd, right_usd, left_eur, right_eur])
        self.assertEqual(2, result["matched_pairs"])
        self.assertNotIn("total_cost", result["numeric_differences"])
        self.assertEqual(-2.0, result["total_cost_by_currency"]["USD"]["mean"])
        self.assertEqual(-5.0, result["total_cost_by_currency"]["EUR"]["mean"])

    def test_unit_economics_use_the_same_arm_and_real_input_scope(self):
        synthetic = passing_run(run_id="RUN-SYN", arm="host_only")
        synthetic["metrics"].update(total_cost=10, cost_currency="USD")
        real = real_run("RUN-REAL", "host_plus_ovo", 1, True)
        real["metrics"].update(total_cost=30, cost_currency="USD")
        result = metrics.summarize([synthetic, real], SCENARIOS)
        self.assertEqual(40.0, result["cost"]["total"])
        self.assertIsNone(result["cost"]["per_accepted_delivery"])
        self.assertIsNone(result["human_minutes"]["per_accepted_delivery"])
        arm = result["economics"]["by_arm"]["host_plus_ovo"]
        self.assertEqual(1, arm["accepted_deliveries"])
        self.assertEqual(30.0, arm["cost"]["per_accepted_delivery"])
        self.assertEqual(5.0, arm["human_minutes"]["per_accepted_delivery"])
        self.assertEqual(1, result["economics"]["experiment"]["accepted_deliveries"])
        self.assertIsNone(result["economics"]["experiment"]["cost"]["per_accepted_delivery"])

    def test_pass_k_keeps_experiments_versions_and_configs_separate(self):
        left = real_run("RUN-A", "host_plus_ovo", 1, True)
        other_experiment = real_run("RUN-B", "host_plus_ovo", 2, True)
        other_experiment["experiment_id"] = "EXP-OTHER"
        other_config = real_run("RUN-C", "host_plus_ovo", 2, True)
        other_config["config_sha256"] = "sha256:different"
        result = metrics.pass_k([left, other_experiment, other_config], 2)
        self.assertEqual(0, result["eligible_groups"])
        self.assertIsNone(result["pass_k"])
        self.assertEqual(3, result["incomplete_groups"])

    def test_pass_k_rejects_duplicate_or_missing_repetitions(self):
        first = real_run("RUN-1", "host_plus_ovo", 1, True)
        duplicate = real_run("RUN-2", "host_plus_ovo", 1, True)
        second = real_run("RUN-3", "host_plus_ovo", 2, True)
        result = metrics.pass_k([first, duplicate, second], 2)
        self.assertEqual(0, result["eligible_groups"])
        self.assertEqual(1, result["duplicate_repetition_groups"])
        self.assertIsNone(result["pass_k"])
        missing_index = real_run("RUN-0", "host_plus_ovo", 0, True)
        zero = metrics.pass_k([missing_index], 1)
        self.assertEqual(0, zero["eligible_groups"])
        self.assertEqual(1, zero["incomplete_groups"])

    def test_human_effort_reports_four_phases_and_missing_records(self):
        run = real_run("RUN-EFFORT", "host_plus_ovo", 1, True, minutes=10.0)
        run["metrics"]["human_effort_minutes"] = {
            "supervision": 2, "confirmation": 3, "rework": 0, "acceptance": 5}
        result = metrics.summarize([run], SCENARIOS)
        self.assertTrue(result["human_effort"]["complete"])
        self.assertEqual(10.0, result["human_effort"]["total"])
        self.assertEqual(0.0, result["human_effort"]["rework_minutes"])
        self.assertEqual(2.0, result["human_effort"]["by_phase"]["supervision"])
        missing = real_run("RUN-NO-EFFORT", "host_plus_ovo", 2, True)
        incomplete = metrics.summarize([run, missing], SCENARIOS)
        self.assertFalse(incomplete["human_effort"]["complete"])
        self.assertIsNone(incomplete["human_effort"]["total"])
        self.assertEqual(1, incomplete["human_effort"]["missing"])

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
