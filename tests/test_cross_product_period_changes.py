"""Adovo -> Verovo -> Resovo -> Adovo period correction through JSON-only handoffs."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).resolve()
ADOVO = Path(os.environ.get("OVO_ADOVO_ROOT") or FAMILY / "Adovo")
RESOVO = Path(os.environ.get("OVO_RESOVO_ROOT") or FAMILY / "Resovo")
VEROVO = Path(os.environ.get("OVO_VEROVO_ROOT") or FAMILY / "Verovo/代码仓库")


def _run(cwd: Path, args: list, env: dict) -> subprocess.CompletedProcess:
    merged = dict(os.environ)
    merged.update(env)
    return subprocess.run([sys.executable, *map(str, args)], cwd=str(cwd), env=merged, text=True, capture_output=True, timeout=240)


class PeriodChangeWorkflowTest(unittest.TestCase):
    def setUp(self):
        for path in (ADOVO / "adovo", RESOVO / "resovo", VEROVO / "buyer-ledger/buyer_ledger"):
            if not path.is_dir():
                if os.environ.get("OVO_REQUIRE_CROSS_PRODUCT") == "1":
                    self.fail("required period workflow checkout is missing: %s" % path)
                self.skipTest("period workflow checkout is missing: %s" % path)
        self.tmp = tempfile.TemporaryDirectory(prefix="cross-period-")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_late_refund_recalculates_invalidates_and_withdraws(self):
        bundle1 = self.root / "bundle-1.json"
        bundle2 = self.root / "bundle-2.json"
        feedback_path = self.root / "feedback.json"
        producer = r'''
import json, sys
from pathlib import Path
from unittest.mock import patch
from adovo.store import PaceStore
from adovo.adapters.live_connectors import normalize_stripe_settlements
from adovo.adapters.storefront_reconcile import normalize_storefront_orders
from adovo.pace import attribution_ledger as al, family_bridge as fb

root = Path(sys.argv[1])
store = PaceStore(root / "adovo-home")
store.save_artifact("plans", "demo", {"channel": "meta", "arms": [{"arm_id": "arm", "pain_node_id": "pain"}]})
mandate = {"mandate_id": "synthetic", "currency": "USD", "storefront": {"default_cogs_bps": 4000, "default_shipping_minor": 500, "payment_fee_bps": 300}, "targets": {"maturation_window_days": 7, "target_nc_cac_minor": 3500, "min_poas_x100": 150}}
base = {"order_id": "O1", "utm_source": "meta", "utm_content": "adovo__c__pain__arm", "currency": "USD", "gross_paid_minor": 10000, "cogs_minor": 4000, "shipping_cost_minor": 500, "gateway_fee_minor": 300, "is_first_order": True, "financial_status": "paid", "ordered_at": "2026-12-01T00:00:00Z"}
other = dict(base, order_id="O2")
refund = {"id": "re_1", "status": "succeeded", "metadata": {"order_id": "O1"}, "amount": 2000, "currency": "usd", "charge": "ch_1"}

def produce(raw, payload, supersedes=None):
    orders = normalize_storefront_orders(raw, gateway_settlements=normalize_stripe_settlements(payload))
    ledger = al.reconcile_three_tier_ledger(store, plan_id="demo", platform_rows=[{"arm_id": "arm", "spend_minor": 3000, "impressions": 1000, "clicks": 20}], observed_sessions=[], storefront_orders=orders, as_of_date="2026-12-28T00:00:00Z", supersedes_ledger_id=supersedes)
    feedback = fb.export_diagnostic_feedback(store, ledger_id=ledger["ledger_id"])
    bundle = fb.export_verovo_economics_bundle(store, ledger_id=ledger["ledger_id"], task_id="task-period", run_id="run-" + ledger["ledger_id"])
    return ledger, feedback, bundle

with patch.object(al, "load_mandate_for_planning", return_value=mandate), patch.object(fb, "load_mandate_for_planning", return_value=mandate):
    ledger1, feedback1, first = produce([base, other], {})
    ledger2, feedback2, second = produce([base, other], {"refunds": [refund]}, ledger1["ledger_id"])
Path(sys.argv[2]).write_text(json.dumps(first), encoding="utf-8")
Path(sys.argv[3]).write_text(json.dumps(second), encoding="utf-8")
Path(sys.argv[4]).write_text(json.dumps({"feedback_id": feedback1["feedback_id"], "classification": feedback1["signals"][0]["classification"]}), encoding="utf-8")
'''
        made = _run(ADOVO, ["-c", producer, self.root, bundle1, bundle2, feedback_path], {"PYTHONPATH": str(ADOVO)})
        self.assertEqual(0, made.returncode, made.stderr)
        feedback = json.loads(feedback_path.read_text(encoding="utf-8"))
        self.assertEqual("SCALE_WINNER", feedback["classification"])
        acceptance = self.root / "acceptance.json"
        acceptance.write_text(json.dumps({"O1": "ACCEPTED", "O2": "ACCEPTED"}), encoding="utf-8")
        buyer = VEROVO / "buyer-ledger"

        def recalculate(current, previous, target):
            args = ["-m", "buyer_ledger", "recalculate-period", "--current", current, "--buyer-acceptance", acceptance]
            if previous:
                args.extend(["--previous", previous])
            done = _run(buyer, args, {"PYTHONPATH": str(buyer)})
            self.assertEqual(0, done.returncode, done.stderr)
            target.write_text(done.stdout, encoding="utf-8")
            return json.loads(done.stdout)

        recalc1_path = self.root / "recalculation-1.json"
        recalc2_path = self.root / "recalculation-2.json"
        first = recalculate(bundle1, None, recalc1_path)
        self.assertEqual("PASS", first["verdict"])
        second = recalculate(bundle2, bundle1, recalc2_path)
        self.assertEqual("PASS", second["financial_recalculation"]["verdict"])
        self.assertEqual(-2000, second["profit_delta_minor"])
        self.assertTrue(second["recommendation_withdrawal_required"])

        home = self.root / "resovo-home"
        impact1_path = self.root / "impact-1.json"
        initial = _run(RESOVO, ["-m", "resovo.cli", "--home", home, "init", "--project", "p1", "--title", "Period study", "--workspace", self.root], {"PYTHONPATH": str(RESOVO)})
        self.assertEqual(0, initial.returncode, initial.stderr)
        first_impact = _run(RESOVO, ["-m", "resovo.cli", "--home", home, "impact", "--project", "p1", "--input", recalc1_path, "--output", impact1_path], {"PYTHONPATH": str(RESOVO)})
        self.assertEqual(0, first_impact.returncode, first_impact.stderr)
        evidence_id = json.loads(impact1_path.read_text(encoding="utf-8"))["evidence_id"]
        report = self.root / "report.md"
        report.write_text("Two new customers", encoding="utf-8")
        seed = r'''
import json, sys
from pathlib import Path
from resovo.store import ResearchStore
from resovo.schemas import Claim, Link
from resovo.sync import register_artifact
store = ResearchStore(Path(sys.argv[1]))
eid = sys.argv[2]
for cid in ("CLM-A", "CLM-B", "CLM-C"):
    store.put_primitive("claim", Claim(id=cid, project_id="p1", claim_type="observation", statement=cid).to_dict())
store.put_primitive("link", Link(id="L-A", project_id="p1", source_id="CLM-A", target_id=eid, relation="depends_on").to_dict())
store.put_primitive("link", Link(id="L-B", project_id="p1", source_id="CLM-B", target_id="CLM-A", relation="computed_from").to_dict())
store.put_primitive("link", Link(id="L-C", project_id="p1", source_id="CLM-C", target_id="CLM-A", relation="related_to").to_dict())
art = register_artifact(store, "p1", Path(sys.argv[3]), role="deck")
store.put_primitive("link", Link(id="L-R", project_id="p1", source_id=art["id"], target_id=eid, relation="depends_on").to_dict())
print(art["id"])
'''
        seeded = _run(RESOVO, ["-c", seed, home, evidence_id, report], {"PYTHONPATH": str(RESOVO)})
        self.assertEqual(0, seeded.returncode, seeded.stderr)
        artifact_id = seeded.stdout.strip()
        impact2_path = self.root / "impact-2.json"
        changed = _run(RESOVO, ["-m", "resovo.cli", "--home", home, "impact", "--project", "p1", "--input", recalc2_path, "--output", impact2_path], {"PYTHONPATH": str(RESOVO)})
        self.assertEqual(0, changed.returncode, changed.stderr)
        impact = json.loads(impact2_path.read_text(encoding="utf-8"))
        self.assertEqual({"CLM-A", "CLM-B"}, set(impact["expired_claims"]))
        self.assertIn("CLM-C", impact["unchanged_claims"])
        self.assertEqual([artifact_id], impact["stale_artifacts"])

        applied = _run(ADOVO, ["-m", "adovo.cli", "--workspace", self.root / "adovo-home", "apply-impact", "--input", impact2_path], {"PYTHONPATH": str(ADOVO)})
        self.assertEqual(0, applied.returncode, applied.stderr)
        receipt = json.loads(applied.stdout)
        self.assertEqual(1, receipt["withdrawn_feedback"])
        self.assertFalse(receipt["external_action_executed"])
        old_feedback = json.loads((self.root / "adovo-home" / "exports" / (feedback["feedback_id"] + ".json")).read_text(encoding="utf-8"))
        self.assertEqual("SCALE_WITHDRAWN", old_feedback["signals"][0]["classification"])
        self.assertFalse(old_feedback["signals"][0]["scale_eligible"])


if __name__ == "__main__":
    unittest.main()
