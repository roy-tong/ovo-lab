"""Unit tests for ``ovo_eval.controlled_experiments`` and ``ovo-eval growth-exp`` CLI."""
from __future__ import annotations

import ast
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ovo_eval import cli, controlled_experiments as ce

MODULE_PATH = Path(__file__).resolve().parents[1] / "ovo_eval" / "controlled_experiments.py"


def _design_kwargs(**override):
    base = {
        "exp_id": "exp-mix-01",
        "hypothesis": "同意+补充式回复带来更高实质回应",
        "segment": "开发者 KOC 帖子",
        "mechanism": "content.mix_weights",
        "control_or_baseline": "当前配比",
        "primary_metric": "meaningful_replies",
        "guardrail": "不提高上限",
        "window": {"start": "2026-11-01", "end": "2026-11-14"},
        "min_sample_declared": 3,
        "analysis_limitations": "公开指标是相关不是因果",
        "stop_conditions": ["连续 3 天零互动"],
        "owner": "roy",
    }
    base.update(override)
    return base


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


class ExperimentLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_design_approve_start_observe_analyze_and_stop(self):
        preview = ce.design_experiment(self.dir, dry_run=True, **_design_kwargs())
        self.assertTrue(preview["dry_run"])
        self.assertFalse((self.dir / "experiments" / "exp-mix-01.json").exists())

        exp = ce.design_experiment(self.dir, **_design_kwargs())
        self.assertEqual("planned", exp["status"])
        self.assertTrue(exp["plan_sha256"].startswith("sha256:"))
        with self.assertRaises(ce.ControlledExperimentError):
            ce.start_experiment(self.dir, "exp-mix-01")

        ce.approve_experiment(self.dir, "exp-mix-01", by="roy", note="ok")
        started = ce.start_experiment(self.dir, "exp-mix-01")
        self.assertEqual("running", started["status"])
        self.assertTrue(started["prereg_sha256"])

        first = ce.record_observation(
            self.dir, "exp-mix-01", note="day 1", value=2, evidence_ref="ref-1"
        )
        self.assertTrue(first["recorded"])
        dup = ce.record_observation(
            self.dir, "exp-mix-01", note="day 1 dup", value=2, evidence_ref="ref-1"
        )
        self.assertFalse(dup["recorded"])
        self.assertEqual("duplicate_evidence", dup["reason"])

        analysis = ce.analyze_experiment(self.dir, "exp-mix-01")
        self.assertEqual("exploration", analysis["analysis_mode"])
        self.assertEqual(1, analysis["sample"])
        self.assertFalse(analysis["can_claim_causality"])

        stopped = ce.stop_experiment(self.dir, "exp-mix-01", reason="手动停止", by="roy")
        self.assertEqual("stopped", stopped["status"])
        self.assertEqual("roy", stopped["stopped"]["by"])

    def test_tampering_after_start_is_rejected(self):
        ce.design_experiment(self.dir, **_design_kwargs())
        ce.approve_experiment(self.dir, "exp-mix-01", by="roy")
        ce.start_experiment(self.dir, "exp-mix-01")
        path = self.dir / "experiments" / "exp-mix-01.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["segment"] = "tampered"
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(ce.ControlledExperimentError):
            ce.analyze_experiment(self.dir, "exp-mix-01")

    def test_freeze_comparison_and_idempotency(self):
        ce.design_experiment(self.dir, **_design_kwargs())
        comp = ce.freeze_comparison(
            self.dir,
            "exp-mix-01",
            product="Verovo",
            channels=["x"],
            quota={"actions_per_week": 7},
            window={"start": "2026-11-01", "end": "2026-11-28"},
            cost_basis="人工+工具",
        )
        again = ce.freeze_comparison(
            self.dir,
            "exp-mix-01",
            product="Verovo",
            channels=["x"],
            quota={"actions_per_week": 7},
            window={"start": "2026-11-01", "end": "2026-11-28"},
            cost_basis="人工+工具",
        )
        self.assertEqual(comp["comparison_hash"], again["comparison_hash"])
        with self.assertRaises(ce.ControlledExperimentError):
            ce.freeze_comparison(
                self.dir,
                "exp-mix-01",
                product="Other",
                channels=["x"],
                quota={"actions_per_week": 7},
                window={"start": "2026-11-01", "end": "2026-11-28"},
                cost_basis="人工+工具",
            )


class FalsificationAndCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_falsification_with_custom_outcome_reader_and_standalone_ledger(self):
        (self.dir / "ledger.jsonl").write_text(
            json.dumps({"result": "committed", "campaign": "g1", "ts": "2026-11-03T10:00:00"}) + "\n",
            encoding="utf-8",
        )
        standalone = ce.falsification_metrics(
            self.dir, run_id="g1", window={"start": "2026-11-01", "end": "2026-11-07"}
        )
        self.assertEqual(1, standalone["approved_actions"])
        self.assertIsNone(standalone["meaningful_responses"])
        self.assertIn("total_execution_cost", standalone["unknowns"])

        with_reader = ce.falsification_metrics(
            self.dir,
            run_id="g1",
            window={"start": "2026-11-01", "end": "2026-11-07"},
            outcome_reader=lambda root, **kw: {
                "approved_actions": 4,
                "meaningful_responses": 2,
                "unique_qualified_prospects": 2,
                "independently_observed_activations": 1,
            },
        )
        self.assertEqual(4, with_reader["approved_actions"])
        self.assertEqual(2, with_reader["meaningful_responses"])
        self.assertEqual(1, with_reader["independently_observed_activations"])
        text = ce.render_falsification(with_reader)
        self.assertIn("取不到（unknown）", text)

    def test_ovo_eval_growth_exp_cli_subcommands(self):
        ce.design_experiment(self.dir, **_design_kwargs())
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["growth-exp", "list", "--data-dir", str(self.dir), "--json"])
        self.assertEqual(0, rc)
        listed = json.loads(buf.getvalue())
        self.assertEqual(["exp-mix-01"], [e["exp_id"] for e in listed])

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(
                ["growth-exp", "analyze", "--data-dir", str(self.dir), "--id", "exp-mix-01", "--json"]
            )
        self.assertEqual(0, rc)
        self.assertEqual("no_data", json.loads(buf.getvalue())["analysis_mode"])

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(
                ["growth-exp", "falsification", "--data-dir", str(self.dir), "--run", "g1", "--json"]
            )
        self.assertEqual(0, rc)
        self.assertIn("total_execution_cost", json.loads(buf.getvalue())["unknowns"])


if __name__ == "__main__":
    unittest.main()
