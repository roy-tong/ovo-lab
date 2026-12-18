"""Unit tests for ovo_acceptance.task_interface (OVO-01)."""
from __future__ import annotations

import unittest

from ovo_acceptance import task_interface as ti
from ovo_acceptance import verdicts


class TaskInterfaceTest(unittest.TestCase):
    def test_canonical_verbs_and_all_six_products_bound(self):
        self.assertEqual(
            ("delegate", "status", "advance", "review", "adjust", "stop"),
            ti.CANONICAL_VERBS,
        )
        self.assertEqual(
            ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo"),
            ti.PRODUCTS,
        )
        for product in ti.PRODUCTS:
            for verb in ti.CANONICAL_VERBS:
                binding = ti.resolve_verb(product, verb)
                self.assertEqual(product, binding["product"])
                self.assertEqual(verb, binding["verb"])
                self.assertTrue(binding["cli"])
                self.assertTrue(binding["mcp"])
                self.assertIsInstance(binding["mutates_state"], bool)
                self.assertEqual(verb != "status", binding["mutates_state"])

    def test_expected_product_mcp_mappings(self):
        self.assertEqual("askovo_do", ti.resolve_verb("askovo", "delegate")["mcp"])
        self.assertEqual("askovo_decide_status", ti.resolve_verb("askovo", "status")["mcp"])
        self.assertEqual("askovo_deliver", ti.resolve_verb("askovo", "advance")["mcp"])
        self.assertEqual("askovo_research_watch", ti.resolve_verb("askovo", "adjust")["mcp"])

        self.assertEqual("mkt_growth", ti.resolve_verb("growovo", "delegate")["mcp"])
        self.assertEqual("delegate", ti.resolve_verb("growovo", "delegate")["action"])
        self.assertEqual("business", ti.resolve_verb("growovo", "status")["action"])
        self.assertEqual("advance", ti.resolve_verb("growovo", "advance")["action"])
        self.assertEqual("next", ti.resolve_verb("growovo", "review")["action"])
        self.assertEqual("strategy-adjust", ti.resolve_verb("growovo", "adjust")["action"])
        self.assertEqual("transition", ti.resolve_verb("growovo", "stop")["action"])

        self.assertEqual("verovo_economics_ops", ti.resolve_verb("verovo", "delegate")["mcp"])
        self.assertEqual("optimization_loop_create", ti.resolve_verb("verovo", "delegate")["action"])
        self.assertEqual("verovo_recount", ti.resolve_verb("verovo", "advance")["mcp"])
        self.assertEqual("verovo_review", ti.resolve_verb("verovo", "review")["mcp"])
        self.assertEqual("verovo_optimize", ti.resolve_verb("verovo", "adjust")["mcp"])
        self.assertEqual("optimization_loop_pause", ti.resolve_verb("verovo", "stop")["action"])

        self.assertEqual("folovo_start", ti.resolve_verb("folovo", "delegate")["mcp"])
        self.assertEqual("folovo_status", ti.resolve_verb("folovo", "status")["mcp"])
        self.assertEqual("folovo_next", ti.resolve_verb("folovo", "advance")["mcp"])
        self.assertEqual("folovo_review", ti.resolve_verb("folovo", "review")["mcp"])

        self.assertEqual("submit_edit_job", ti.resolve_verb("vidovo", "delegate")["mcp"])
        self.assertEqual("get_job", ti.resolve_verb("vidovo", "status")["mcp"])
        self.assertEqual("review_job_output", ti.resolve_verb("vidovo", "review")["mcp"])
        self.assertEqual("set_task_preferences", ti.resolve_verb("vidovo", "adjust")["mcp"])
        self.assertEqual("cancel_job", ti.resolve_verb("vidovo", "stop")["mcp"])

    def test_resolve_verb_rejects_unknown_product_or_verb(self):
        with self.assertRaises(ValueError):
            ti.resolve_verb("unknown_prod", "status")
        with self.assertRaises(ValueError):
            ti.resolve_verb("askovo", "destroy")

    def test_build_interface_manifest_full_and_single_product(self):
        full = ti.build_interface_manifest()
        self.assertEqual("ovo.task-interface/1", full["schema"])
        self.assertEqual(list(ti.CANONICAL_VERBS), full["canonical_verbs"])
        self.assertEqual(set(ti.PRODUCTS), set(full["products"].keys()))

        single = ti.build_interface_manifest("vidovo")
        self.assertEqual(["vidovo"], list(single["products"].keys()))
        self.assertEqual(set(ti.CANONICAL_VERBS), set(single["products"]["vidovo"].keys()))

    def test_validate_task_call_pass_warn_and_fail(self):
        ok = ti.validate_task_call("askovo", "delegate", {"goal": "Validate pricing demand"})
        self.assertTrue(ok["ok"])
        self.assertEqual("PASS", ok["verdict"])
        self.assertIn(ok["verdict"], verdicts.CANONICAL)

        warn = ti.validate_task_call("folovo", "stop", {"task_id": "t-1"})
        self.assertTrue(warn["ok"])
        self.assertEqual("PASS_WITH_GAP", warn["verdict"])
        self.assertEqual(1, len(warn["warnings"]))

        missing_goal = ti.validate_task_call("askovo", "delegate", {})
        self.assertFalse(missing_goal["ok"])
        self.assertEqual("FAIL", missing_goal["verdict"])

        bad_adjust = ti.validate_task_call("vidovo", "adjust", {"task_id": "j-1"})
        self.assertFalse(bad_adjust["ok"])
        self.assertEqual("FAIL", bad_adjust["verdict"])

        bad_review = ti.validate_task_call(
            "verovo", "review", {"task_id": "v-1", "decision": "ship_it"}
        )
        self.assertFalse(bad_review["ok"])
        self.assertEqual("FAIL", bad_review["verdict"])

        bad_payload = ti.validate_task_call("growovo", "status", ["not-a-dict"])
        self.assertFalse(bad_payload["ok"])
        self.assertEqual("FAIL", bad_payload["verdict"])

    def test_normalize_task_envelope_generates_deterministic_envelope(self):
        env = ti.normalize_task_envelope(
            "growovo",
            "delegate",
            {"goal": "Grow Verovo GitHub stars", "channel": "x"},
            actor="founder",
            now="2026-12-15T00:00:00+00:00",
        )
        self.assertEqual("ovo.task-interface/1", env["schema"])
        self.assertEqual("growovo", env["product"])
        self.assertEqual("delegate", env["verb"])
        self.assertTrue(env["task_id"].startswith("task-growovo-"))
        self.assertTrue(env["payload_sha256"].startswith("sha256:"))
        self.assertEqual("mkt_growth", env["binding"]["mcp"])
        self.assertEqual("delegate", env["mcp_arguments"]["action"])
        self.assertEqual("PASS", env["verdict"])

        # Same payload yields identical digest and deterministic task_id
        env2 = ti.normalize_task_envelope(
            "growovo",
            "delegate",
            {"channel": "x", "goal": "Grow Verovo GitHub stars"},
            now="2026-12-15T00:00:00+00:00",
        )
        self.assertEqual(env["payload_sha256"], env2["payload_sha256"])
        self.assertEqual(env["task_id"], env2["task_id"])

        with self.assertRaises(ValueError):
            ti.normalize_task_envelope("askovo", "status", {})


if __name__ == "__main__":
    unittest.main()
