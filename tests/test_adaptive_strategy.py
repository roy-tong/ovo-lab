import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ovo_acceptance import adaptive_strategy as engine


class AdaptiveStrategyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "strategy.sqlite3"
        self.clock = datetime(2026, 12, 6, 3, tzinfo=timezone.utc)
        self.facts = {"measured": None}
        self.cards = {k: {"eligible": True} for k in ["interview", "measure"]}
        self.window = {"start": self.clock.isoformat(), "end": (self.clock + timedelta(hours=2)).isoformat()}

    def decide(self, settings=None):
        return engine.decide(self.db, "example", lambda: (self.facts, self.cards), settings, now=self.clock)

    def proposal(self, req):
        def phase(key, when):
            return dict(scope="pilot", choices=[key], start_when=when, rationale="learn", observe="first receipt", stop_if="closed")
        return dict(producer_id="reviewer", basis=req["basis"], reason="observe first", alternative="wait",
                    revisit_when="new material", decision="plan",
                    phases=[phase("interview", "now"), phase("measure", "after independent observation")])

    def test_durable_windows_conflicts_insertions_and_attribution(self):
        settings = dict(window=self.window, conflicts=[["interview", "measure"]], slots={
            "measure": dict(self.window, start=(self.clock+timedelta(hours=1)).isoformat())})
        request = self.decide(settings)["request"]
        p = self.proposal(request)
        p["phases"][0]["choices"].append("measure")
        with self.assertRaises(ValueError):
            self.decide(dict(settings, proposal=p))
        p["phases"][0]["choices"].pop()
        saved = self.decide(dict(settings, proposal=p))["plan"]
        self.assertEqual(saved, self.decide(dict(settings, proposal=p))["plan"])
        self.assertEqual({"chosen_now": 0, "proposed_later": 1}, self.decide()["request"]["usage"]["measure"])
        self.clock += timedelta(hours=1)
        self.assertEqual("awaiting_host", self.decide()["status"])
        self.facts["measured"] = 0
        self.cards["new"] = {"eligible": True}
        opts = dict(observations=dict(for_decision=saved["decision_id"], measured=0))
        req = self.decide(opts)["request"]
        self.assertIn("new", req["catalog"])
        p.update(basis=req["basis"], decision="wait", phases=[], wake_at=(self.clock+timedelta(minutes=5)).isoformat())
        self.assertEqual("wait", self.decide(dict(opts, proposal=p))["status"])
        self.clock += timedelta(minutes=5)
        self.assertEqual("awaiting_host", self.decide()["status"])
        self.clock += timedelta(hours=1)
        self.assertFalse(any(c["available"] for c in self.decide()["request"]["catalog"].values()))

    def test_different_concurrent_choices_cannot_replace_the_same_revision(self):
        request = self.decide()["request"]
        first = self.proposal(request)
        second = dict(first, decision="stop", phases=[])
        def submit(p):
            try:
                return self.decide({"proposal": p})["status"]
            except ValueError:
                return "stale"
        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(1, list(workers.map(submit, (first, second))).count("stale"))
        self.assertEqual(1, self.decide()["request"]["revision"])

    def test_standalone_product_copies_match_the_shared_source(self):
        import importlib.util
        family = Path(__file__).resolve().parents[2]
        for idx, package in enumerate(("Askovo/skills/askovo/scripts", "Folovo/folovo", "Verovo/代码仓库/healthcheck/verovo_healthcheck")):
            product = family / package
            target = product / "adaptive_strategy.py"
            if target.is_file():
                spec = importlib.util.spec_from_file_location(f"_test_adaptive_proxy_{idx}", str(target))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                self.assertIs(mod.fingerprint, engine.fingerprint)
                self.assertIs(mod.decide, engine.decide)
                self.assertIs(mod.window_state, engine.window_state)
