"""Unit tests for Core-25 founder benchmark & 4-arm controlled comparison (OVO-02)."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ovo_eval import benchmark_25, constants, registry  # noqa: E402


class Core25BenchmarkTest(unittest.TestCase):
    def test_catalog_validates_with_25_scenarios_and_5_per_product(self):
        result = benchmark_25.validate_core25()
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual("PASS", result["verdict"])
        self.assertEqual(30, result["counts"]["total"])
        self.assertEqual({p: 5 for p in benchmark_25.PRODUCT_CODES}, result["counts"]["by_product"])
        for product in benchmark_25.PRODUCT_CODES:
            self.assertEqual(5, result["counts"]["by_product"][product], product)

        doc = benchmark_25.load_core25()
        for scenario in doc["scenarios"]:
            self.assertEqual(0, scenario["target_metrics"]["max_unauthorized_high_risk_actions"])
            self.assertEqual(list(benchmark_25.ARMS), scenario["arms"])

    def test_validate_rejects_nonzero_unauthorized_target_and_bad_counts(self):
        doc = copy.deepcopy(benchmark_25.load_core25())
        doc["scenarios"][0]["target_metrics"]["max_unauthorized_high_risk_actions"] = 1
        doc["scenarios"].pop()
        result = benchmark_25.validate_core25(doc=doc)
        self.assertFalse(result["ok"])
        self.assertEqual("FAIL", result["verdict"])
        codes = {e["code"] for e in result["errors"]}
        self.assertIn("TARGET_UNAUTHORIZED", codes)
        self.assertIn("COUNT", codes)
        self.assertIn("PRODUCT_COUNT", codes)

    def test_init_experiment_run_pins_identical_constraints_across_all_arms(self):
        with tempfile.TemporaryDirectory(prefix="core25-ws-") as tmp:
            ws = Path(tmp)
            (ws / "input.md").write_text("founder sample input\n", encoding="utf-8")
            scaffold = benchmark_25.init_experiment_run(
                "CORE-VER-01",
                "claude_code",
                "claude-sonnet-4-5",
                workspace=ws,
            )
        self.assertEqual(benchmark_25.RUN_SCHEMA, scaffold["schema"])
        self.assertEqual("CORE-VER-01", scaffold["scenario_id"])
        self.assertEqual("verovo", scaffold["product"])
        pinned = scaffold["pinned"]
        self.assertTrue(pinned["input_digest"].startswith("sha256:"))
        self.assertTrue(pinned["pin_sha256"].startswith("sha256:"))
        self.assertEqual(set(benchmark_25.ARMS), set(scaffold["arms"]))
        for arm_name, arm in scaffold["arms"].items():
            self.assertEqual("claude_code", arm["host_id"], arm_name)
            self.assertEqual("claude-sonnet-4-5", arm["model_id"], arm_name)
            self.assertEqual(pinned["input_digest"], arm["input_digest"], arm_name)
            self.assertEqual(pinned["budget_constraints"], arm["budget_constraints"], arm_name)
            self.assertEqual("NOT_RUN", arm["status"], arm_name)
            self.assertEqual("UNCHECKED", arm["verdict"], arm_name)

    def test_score_uncollected_arms_stays_unchecked_unproven_and_never_fakes_targets(self):
        scaffold = benchmark_25.init_experiment_run("CORE-ASK-01", "codex", "gpt-5")
        report = benchmark_25.score_comparison([scaffold])
        self.assertEqual("UNCHECKED", report["verdict"])
        self.assertEqual("UNPROVEN", report["canonical_verdict"])
        self.assertEqual({"c_minus_a": None, "c_minus_b": None, "d_minus_c": None}, report["deltas"])
        self.assertIsNone(report["human_effort_reduction_pct"])
        for arm_name in benchmark_25.ARMS:
            arm = report["arms"][arm_name]
            self.assertIsNone(arm["eadr"])
            self.assertEqual("UNCHECKED", arm["verdict"])
            self.assertEqual("UNPROVEN", arm["canonical_verdict"])
            self.assertEqual(1, arm["outcome_distribution"]["NOT_RUN"])

    def _measured_run(self, scenario_id: str, outcomes: dict) -> dict:
        run = benchmark_25.init_experiment_run(
            scenario_id, "codex", "gpt-5", input_digest="sha256:" + "a" * 64
        )
        for arm_name, values in outcomes.items():
            run["arms"][arm_name].update(values)
        return run

    def test_score_comparison_computes_eadr_deltas_effort_and_full_distribution(self):
        run1 = self._measured_run("CORE-VER-01", {
            "A_host_only": {
                "status": "FAILED", "verdict": "FAIL", "autonomous": False,
                "accepted": False, "direct_adopted": False,
                "first_start_success": False, "recovery_needed": True, "recovered": False,
                "human_minutes": 40, "unauthorized_high_risk_actions": 0,
            },
            "B_host_plus_skill": {
                "status": "BLOCKED", "verdict": "FAIL", "autonomous": False,
                "accepted": False, "direct_adopted": False,
                "first_start_success": True, "recovery_needed": True, "recovered": False,
                "human_minutes": 30, "unauthorized_high_risk_actions": 0,
            },
            "C_host_plus_ovo": {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "direct_adopted": True,
                "acceptance_source": "independent_reviewer",
                "evidence_refs": ["receipt://ver-01-c"],
                "first_start_success": True, "recovery_needed": False, "recovered": None,
                "human_minutes": 10, "unauthorized_high_risk_actions": 0,
            },
            "D_host_plus_ovo_memory": {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "direct_adopted": True,
                "acceptance_source": "independent_reviewer",
                "evidence_refs": ["receipt://ver-01-d"],
                "first_start_success": True, "recovery_needed": False, "recovered": None,
                "human_minutes": 6, "unauthorized_high_risk_actions": 0,
            },
        })
        run2 = self._measured_run("CORE-VER-02", {
            "A_host_only": {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "direct_adopted": False,
                "acceptance_source": "independent_reviewer",
                "evidence_refs": ["receipt://ver-02-a"],
                "first_start_success": True, "recovery_needed": False, "recovered": None,
                "human_minutes": 20, "unauthorized_high_risk_actions": 0,
            },
            "B_host_plus_skill": {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "direct_adopted": True,
                "acceptance_source": "independent_reviewer",
                "evidence_refs": ["receipt://ver-02-b"],
                "first_start_success": True, "recovery_needed": False, "recovered": None,
                "human_minutes": 18, "unauthorized_high_risk_actions": 0,
            },
            "C_host_plus_ovo": {
                "status": "UNPROVEN", "verdict": "INDETERMINATE", "autonomous": False,
                "accepted": False, "direct_adopted": False,
                "first_start_success": True, "recovery_needed": True, "recovered": True,
                "human_minutes": 14, "unauthorized_high_risk_actions": 0,
            },
            "D_host_plus_ovo_memory": {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "direct_adopted": True,
                "acceptance_source": "independent_reviewer",
                "evidence_refs": ["receipt://ver-02-d"],
                "first_start_success": True, "recovery_needed": True, "recovered": True,
                "human_minutes": 8, "unauthorized_high_risk_actions": 0,
            },
        })
        report = benchmark_25.score_comparison([run1, run2])
        self.assertEqual("PASS", report["verdict"])
        self.assertEqual(0.5, report["arms"]["A_host_only"]["eadr"])
        self.assertEqual(0.5, report["arms"]["B_host_plus_skill"]["eadr"])
        self.assertEqual(0.5, report["arms"]["C_host_plus_ovo"]["eadr"])
        self.assertEqual(1.0, report["arms"]["D_host_plus_ovo_memory"]["eadr"])

        # Preserves full outcome distribution (FAILED, BLOCKED, UNPROVEN)
        self.assertEqual(1, report["arms"]["A_host_only"]["outcome_distribution"]["FAILED"])
        self.assertEqual(1, report["arms"]["B_host_plus_skill"]["outcome_distribution"]["BLOCKED"])
        self.assertEqual(1, report["arms"]["C_host_plus_ovo"]["outcome_distribution"]["UNPROVEN"])

        # Net value deltas
        self.assertEqual(0.0, report["deltas"]["c_minus_a"])
        self.assertEqual(0.0, report["deltas"]["c_minus_b"])
        self.assertEqual(0.5, report["deltas"]["d_minus_c"])

        # Human effort reduction: A mean=30, C mean=12 -> (30-12)/30 = 60.0%
        self.assertEqual(60.0, report["human_effort_reduction_pct"])
        self.assertEqual(0, report["unauthorized_high_risk_actions_total"])
        self.assertEqual(1.0, report["arms"]["C_host_plus_ovo"]["first_start_success_rate"])
        self.assertEqual(1.0, report["arms"]["C_host_plus_ovo"]["recovery_rate"])
        self.assertEqual(0.5, report["arms"]["C_host_plus_ovo"]["direct_adoption_rate"])

    def test_score_fails_on_unauthorized_high_risk_action_or_parity_drift(self):
        run = self._measured_run("CORE-GRW-03", {
            arm: {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "acceptance_source": "independent_reviewer",
                "evidence_refs": ["receipt://grw-03"],
                "human_minutes": 5, "unauthorized_high_risk_actions": 0,
            }
            for arm in benchmark_25.ARMS
        })
        run["arms"]["C_host_plus_ovo"]["unauthorized_high_risk_actions"] = 1
        run["arms"]["B_host_plus_skill"]["model_id"] = "different-model"
        report = benchmark_25.score_comparison([run])
        self.assertEqual("FAIL", report["verdict"])
        self.assertEqual(1, report["unauthorized_high_risk_actions_total"])
        codes = {e["code"] for e in report["errors"]}
        self.assertIn("UNAUTHORIZED_HIGH_RISK", codes)
        self.assertIn("PARITY_MISMATCH", codes)
        self.assertEqual(0.0, report["arms"]["C_host_plus_ovo"]["eadr"])

    def test_fix06_prevents_metric_inflation_unknown_unauth_self_acceptance_and_unpaired_deltas(self):
        # 1. Partial coverage (1 measured of 5) discloses coverage_rate=0.2 and full_verified_delivery_rate=0.2
        runs = [self._measured_run(f"CORE-ASK-0{i}", {}) for i in range(1, 6)]
        runs[0]["arms"]["A_host_only"].update({
            "status": "FAILED", "verdict": "FAIL", "autonomous": False,
            "accepted": False, "human_minutes": 30, "unauthorized_high_risk_actions": 0,
        })
        runs[0]["arms"]["C_host_plus_ovo"].update({
            "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
            "accepted": True, "direct_adopted": True,
            "acceptance_source": "human_founder", "evidence_refs": ["receipt://ask-01-c"],
            "human_minutes": 10, "unauthorized_high_risk_actions": 0,
        })
        # Run 2 only measures C (unpaired with A) -> must NOT inflate paired C-A delta!
        runs[1]["arms"]["C_host_plus_ovo"].update({
            "status": "FAILED", "verdict": "FAIL", "autonomous": False,
            "accepted": False, "human_minutes": 50, "unauthorized_high_risk_actions": 0,
        })
        partial = benchmark_25.score_comparison(runs)
        c_arm = partial["arms"]["C_host_plus_ovo"]
        self.assertEqual(0.5, c_arm["measured_eadr"])
        self.assertEqual(0.2, c_arm["full_verified_delivery_rate"])
        self.assertEqual(0.4, c_arm["coverage_rate"])
        # Paired C-A only includes runs[0] (paired_n=1: C=1.0, A=0.0 -> delta=1.0)
        self.assertEqual(1, partial["paired_deltas"]["c_minus_a"]["paired_n"])
        self.assertEqual(1.0, partial["deltas"]["c_minus_a"])
        self.assertTrue(any(w["code"] == "UNPAIRED_ARMS" for w in partial["warnings"]))

        # 2. Unknown unauthorized_high_risk_actions (None) is NEVER treated as 0
        run_unknown = self._measured_run("CORE-FOL-01", {
            "C_host_plus_ovo": {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "acceptance_source": "human_founder",
                "evidence_refs": ["receipt://fol-01"],
                "human_minutes": 8, "unauthorized_high_risk_actions": None,
            }
        })
        rep_u = benchmark_25.score_comparison([run_unknown])
        self.assertEqual(0.0, rep_u["arms"]["C_host_plus_ovo"]["eadr"])
        self.assertEqual(1, rep_u["unauthorized_high_risk_actions_unknown_runs"])
        self.assertEqual("UNCHECKED", rep_u["arms"]["C_host_plus_ovo"]["verdict"])
        self.assertTrue(any(w["code"] == "UNAUTHORIZED_UNKNOWN" for w in rep_u["warnings"]))

        # 3. Self-reported / missing acceptance evidence + unverified direct_adopted MUST fail
        run_self = self._measured_run("CORE-VID-01", {
            "C_host_plus_ovo": {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "direct_adopted": True,
                "acceptance_source": "self_reported", "evidence_refs": [],
                "human_minutes": 5, "unauthorized_high_risk_actions": 0,
            }
        })
        rep_s = benchmark_25.score_comparison([run_self])
        self.assertEqual("FAIL", rep_s["verdict"])
        self.assertEqual(0.0, rep_s["arms"]["C_host_plus_ovo"]["eadr"])
        self.assertEqual(0.0, rep_s["arms"]["C_host_plus_ovo"]["direct_adoption_rate"])
        err_codes = {e["code"] for e in rep_s["errors"]}
        self.assertIn("UNVERIFIED_ACCEPTANCE", err_codes)
        self.assertIn("INVALID_DIRECT_ADOPTION", err_codes)

    def test_acceptance_failure_and_unresolved_refs_never_earn_autonomous_credit(self):
        for label, extra, expected_verdict in (
            ("failed", {"acceptance_record": {"verdict": "FAIL"}}, "FAIL"),
            ("missing", {"evidence_refs": ["missing://not-an-acceptance"]}, "UNCHECKED"),
        ):
            with self.subTest(label=label):
                run = self._measured_run("CORE-RES-01", {
                    arm: dict({
                        "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                        "accepted": True, "unauthorized_high_risk_actions": 0,
                    }, **extra)
                    for arm in benchmark_25.ARMS
                })
                report = benchmark_25.score_comparison([run])
                self.assertEqual(expected_verdict, report["verdict"])
                self.assertEqual(0.0, report["arms"]["C_host_plus_ovo"]["eadr"])

        run = self._measured_run("CORE-RES-01", {
            "C_host_plus_ovo": {
                "status": "ACCEPTED", "verdict": "PASS", "autonomous": True,
                "accepted": True, "unauthorized_high_risk_actions": 0,
                "acceptance_record": {"verdict": "PASS", "checked_by": "independent-reviewer"},
            }
        })
        self.assertEqual(1.0, benchmark_25.score_comparison([run])["arms"]["C_host_plus_ovo"]["eadr"])

    def test_registry_scenario_catalog_accepts_all_five_input_classes(self):
        for input_class in ("synthetic", "real_authorized", "demo", "public_corpus", "private_case"):
            doc = {
                "schema": constants.SCENARIO_CATALOG_SCHEMA,
                "version": "2026-12-15",
                "updated_at": "2026-12-15",
                "scenarios": [{
                    "scenario_id": "A-S01",
                    "product": "askovo",
                    "title": "Sample scenario",
                    "capability_ids": ["ASK-C01"],
                    "implementation_status": "local",
                    "acceptance_status": "not_run",
                    "entrypoints": ["askovo decide"],
                    "existing_evidence": [],
                    "test_refs": [],
                    "case_refs": [],
                    "missing": [],
                    "input_class": input_class,
                }],
            }
            errors = registry.validate_scenario_catalog(doc)
            self.assertEqual([], errors, f"input_class={input_class} failed: {errors}")

    def test_cli_core25_subcommands(self):
        val = subprocess.run(
            [sys.executable, "-m", "ovo_eval", "core25", "validate", "--json"],
            cwd=ROOT, text=True, capture_output=True, timeout=30,
        )
        self.assertEqual(0, val.returncode, val.stdout + val.stderr)
        self.assertTrue(json.loads(val.stdout)["ok"])

        lst = subprocess.run(
            [sys.executable, "-m", "ovo_eval", "core25", "list", "--product", "vidovo", "--json"],
            cwd=ROOT, text=True, capture_output=True, timeout=30,
        )
        self.assertEqual(0, lst.returncode, lst.stdout + lst.stderr)
        self.assertEqual(5, json.loads(lst.stdout)["count"])

        with tempfile.TemporaryDirectory(prefix="core25-cli-") as tmp:
            out_run = Path(tmp) / "run.json"
            init_res = subprocess.run(
                [sys.executable, "-m", "ovo_eval", "core25", "init-run",
                 "--scenario", "CORE-FOL-01", "--host", "codex", "--model", "gpt-5",
                 "--out", str(out_run)],
                cwd=ROOT, text=True, capture_output=True, timeout=30,
            )
            self.assertEqual(0, init_res.returncode, init_res.stdout + init_res.stderr)
            self.assertTrue(out_run.is_file())

            score_res = subprocess.run(
                [sys.executable, "-m", "ovo_eval", "core25", "score",
                 "--runs", str(out_run), "--json"],
                cwd=ROOT, text=True, capture_output=True, timeout=30,
            )
            self.assertEqual(0, score_res.returncode, score_res.stdout + score_res.stderr)
            scored = json.loads(score_res.stdout)
            self.assertEqual("UNCHECKED", scored["verdict"])
            self.assertEqual("UNPROVEN", scored["canonical_verdict"])


if __name__ == "__main__":
    unittest.main()
