"""Unit tests for ``ovo_eval.learning_analysis`` (pure stdlib, zero product imports)."""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from ovo_eval import learning_analysis as la

MODULE_PATH = Path(__file__).resolve().parents[1] / "ovo_eval" / "learning_analysis.py"


class ZeroProductImportTests(unittest.TestCase):
    def test_no_growovo_imports(self):
        tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
        forbidden = {"core", "growovo"}
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in forbidden:
                        found.append(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                if node.module.split(".")[0] in forbidden:
                    found.append(node.module)
        self.assertEqual([], found)


class ReviewTriggerAndAssessTests(unittest.TestCase):
    @staticmethod
    def _rows(views, replies):
        return [
            {"target": f"t{i}", "views": v, "replies": r}
            for i, (v, r) in enumerate(zip(views, replies))
        ]

    def test_viral_spike_triggers_review(self):
        reasons = la.review_triggers(self._rows([100, 100, 500], [2, 2, 10]))
        self.assertEqual(1, len(reasons))
        self.assertIn("爆量", reasons[0])

    def test_zero_interaction_triggers_review(self):
        reasons = la.review_triggers(self._rows([100, 120, 90], [0, 0, 0]))
        self.assertEqual(1, len(reasons))
        self.assertIn("零互动", reasons[0])

    def test_assess_modes_and_strong_negative(self):
        self.assertEqual("no_data", la.assess(sample=0)["analysis_mode"])
        self.assertFalse(la.assess(sample=2)["can_optimize"])
        exp = la.assess(sample=3, rows=self._rows([100, 110, 90], [2, 1, 3]))
        self.assertEqual("exploration", exp["analysis_mode"])
        self.assertTrue(exp["can_optimize"])
        self.assertFalse(exp["can_claim_winner"])
        causal = la.assess(sample=10, declared_min=10, randomized=True)
        self.assertEqual("causal_allowed", causal["analysis_mode"])
        self.assertTrue(causal["can_claim_causality"])
        neg = la.assess(
            sample=6,
            feedback=[{"sentiment": "negative", "strength": "strong"}],
        )
        self.assertTrue(neg["suggest_stop"])
        self.assertFalse(neg["can_optimize"])
        self.assertTrue(neg["must_not"])


class AnalyzeBucketsTests(unittest.TestCase):
    def test_empty_rows_returns_no_changes(self):
        result = la.analyze_buckets([], {}, run_id="g1")
        self.assertEqual(0, result["sample"])
        self.assertEqual([], result["changes"])
        self.assertEqual("g1", result["run_id"])
        self.assertEqual("unavailable", result["business"]["source"])

    def test_formula_and_koc_proposals_and_render(self):
        rows = []
        index = {}
        for i in range(3):
            rows.append({"url": f"https://x.com/k/status/{i}", "views": 100, "likes": 8, "replies": 10})
            index[f"https://x.com/k/status/{i}"] = {
                "formula": "reply.a",
                "window": "evening",
                "author_tier": "koc",
            }
        for i in range(3):
            rows.append({"url": f"https://x.com/m/status/{i}", "views": 100, "likes": 1, "replies": 1})
            index[f"https://x.com/m/status/{i}"] = {
                "formula": "reply.b",
                "window": "morning",
                "author_tier": "macro",
            }
        payload = la.analyze_buckets(
            rows,
            index,
            business={"source": "outcome_layers(L3, qualified)", "paid": 2},
        )
        self.assertEqual(6, payload["sample"])
        self.assertFalse(payload["review_required"])
        params = {c["param"] for c in payload["changes"]}
        self.assertEqual({"content.mix_weights", "target.koc_share"}, params)
        self.assertEqual(2, payload["business"]["paid"])
        rendered = la.render_learning(payload)
        self.assertIn("内容学习", rendered)
        self.assertIn("reply.a", rendered)
        self.assertIn("不宣称策略胜出", rendered)

    def test_duplicate_targets_deduplicated_and_spike_blocks_changes(self):
        rows = [
            {"target": "tweet:u1", "views": 100, "replies": 2, "observed_on": "2026-11-01"},
            {"target": "tweet:u1", "views": 100, "replies": 3, "observed_on": "2026-11-02"},
            {"target": "tweet:u2", "views": 100, "replies": 3, "observed_on": "2026-11-02"},
            {"target": "tweet:u3", "views": 1200, "replies": 30, "observed_on": "2026-11-02"},
        ]
        index = {f"u{i}": {"formula": "reply.a"} for i in (1, 2, 3)}
        payload = la.analyze_buckets(rows, index)
        self.assertEqual(3, payload["sample"])
        self.assertTrue(payload["review_required"])
        self.assertEqual([], payload["changes"])


if __name__ == "__main__":
    unittest.main()
