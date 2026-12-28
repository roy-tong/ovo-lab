"""CORE-174 / CORE-175: Resovo hands work to Folovo and Verovo through family contracts only.

Resovo runs in its own process and writes two artifacts: a
``resovo.scientific-fact-pack/1`` and ``ovo.execution-usage/1`` records. Folovo
and Verovo then consume them in their own processes. No product imports
another; the assertions cover the business boundary (scope, conditions,
limitations survive; quantities never become money or buyer verification).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or (ROOT if (ROOT / "Askovo").is_dir() else ROOT.parent)).resolve()


def _run(cwd: Path, code: str, *, env: dict, args: list) -> subprocess.CompletedProcess:
    merged = dict(os.environ)
    merged.update(env)
    return subprocess.run([sys.executable, "-c", code, *map(str, args)],
                          cwd=str(cwd), env=merged, text=True,
                          capture_output=True, timeout=240)


class ResovoProducerConsumerTest(unittest.TestCase):
    def setUp(self):
        if not (FAMILY / "Resovo" / "resovo").is_dir() or not (FAMILY / "Folovo" / "folovo").is_dir():
            if os.environ.get("OVO_REQUIRE_CROSS_PRODUCT") == "1":
                self.fail("required Resovo/Folovo cross-product checkout is missing: %s" % FAMILY)
            self.skipTest("family checkout not present")
        self.tmp = tempfile.TemporaryDirectory(prefix="cross-resovo-")
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _produce(self) -> dict:
        home = self.root / "resovo-home"
        fact_pack = self.root / "fact-pack.json"
        usage = self.root / "usage.json"
        code = r'''
import json, sys
from pathlib import Path
from resovo.store import ResearchStore
from resovo.schemas import Claim, Evidence, Link
from resovo.exporter import export_scientific_fact_pack
from resovo.receipt import run_receipt
from resovo.capability_log import log_cost_event
from resovo.economics import export_execution_usage_records

home, fact_pack, usage = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
store = ResearchStore(home)
store.create_project("p", "Cross-product study")
store.put_primitive("claim", Claim(
    id="C-SUPPORTED", project_id="p", claim_type="observation",
    statement="Agents retry external tools before reporting failure.",
    status="PROPOSED", scope="coding agents", conditions=["tool timeout > 30s"],
    limitations=["Observed in one codebase; do not generalize to all agents."],
).to_dict())
store.put_primitive("claim", Claim(
    id="C-PROPOSED", project_id="p", claim_type="hypothesis",
    statement="Retries correlate with cost overruns.", status="PROPOSED",
).to_dict())
ev = store.put_primitive("evidence", Evidence(
    id="E-1", project_id="p", evidence_class="primary_empirical", summary="one controlled run",
    verification_method="exit_code", verification_status="PASS",
    verification_authority="MACHINE_CHECKED",
    limitations=["Single run."],
).to_dict())
store.put_primitive("link", Link(id="LNK-1", project_id="p", source_id="C-SUPPORTED",
                                 target_id="E-1", relation="supported_by").to_dict())
store.transition_claim_status("p", "C-SUPPORTED", "SUPPORTED")
pack = export_scientific_fact_pack(store, "p", fact_pack)
run_receipt(store, "p", [sys.executable, "-c", "print('ok')"])
log_cost_event(store.home, "p", "model", activity="draft", model="m-1", tokens_in=300, tokens_out=80)
records = export_execution_usage_records(store, "p")
usage.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"facts": len(pack["pack"]["facts"]), "excluded": pack["pack"]["excluded_unverified_claim_ids"],
                  "usage_records": len(records)}))
'''
        done = _run(FAMILY / "Resovo", code, env={"PYTHONPATH": str(FAMILY / "Resovo")},
                    args=[home, fact_pack, usage])
        self.assertEqual(0, done.returncode, done.stderr)
        return dict(json.loads(done.stdout.strip().splitlines()[-1]), fact_pack=fact_pack, usage=usage)

    def test_fact_pack_reaches_folovo_with_its_boundaries(self):
        produced = self._produce()
        self.assertEqual(1, produced["facts"])
        self.assertEqual(["C-PROPOSED"], produced["excluded"])
        folovo_home = self.root / "folovo-home"
        code = r'''
import json, sys
from pathlib import Path
from folovo import projects, intake, research
home, pack = Path(sys.argv[1]), Path(sys.argv[2])
project = projects.create_project("Write about agent tool retries", title="Retries",
                                  project_id="cross-fact-pack", intent="write an article")
for qid in ("q_seed_type", "q_platform", "q_audience", "q_angle"):
    intake.record_answer("cross-fact-pack", qid, "default", source="default")
intake.confirm_task("cross-fact-pack")
result = research.add_fact_pack("cross-fact-pack", str(pack))
items = projects.read_jsonl("cross-fact-pack", "items.jsonl")
fact = next(i for i in items if i["source"].get("kind") == "scientific_fact")
print(json.dumps({"added": result["added"], "refused": result["refused"],
                  "scope": fact["source"]["scope"], "conditions": fact["source"]["conditions"],
                  "limitations": fact["source"]["limitations"], "text": fact["content_excerpt"]}, ensure_ascii=False))
'''
        done = _run(FAMILY / "Folovo", code,
                    env={"PYTHONPATH": str(FAMILY / "Folovo"), "FOLOVO_HOME": str(folovo_home)},
                    args=[folovo_home, produced["fact_pack"]])
        self.assertEqual(0, done.returncode, done.stderr)
        got = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(1, got["added"])
        self.assertEqual([], got["refused"])
        self.assertEqual("coding agents", got["scope"])
        self.assertEqual(["tool timeout > 30s"], got["conditions"])
        self.assertIn("Observed in one codebase; do not generalize to all agents.", got["limitations"])
        self.assertIn("证据边界", got["text"])

    def test_folovo_rejects_a_fact_pack_without_boundaries(self):
        broken = self.root / "broken-pack.json"
        broken.write_text(json.dumps({"schema": "resovo.scientific-fact-pack/1", "generated_at": "2026-12-17T00:00:00+00:00",
                                      "facts": [{"claim_id": "C-1", "claim": "x", "status": "supported"}]}), encoding="utf-8")
        code = r'''
import json, sys
from pathlib import Path
from folovo import projects, intake, research
home, pack = Path(sys.argv[1]), Path(sys.argv[2])
projects.create_project("Broken pack", project_id="cross-broken", intent="write")
for qid in ("q_seed_type", "q_platform", "q_audience", "q_angle"):
    intake.record_answer("cross-broken", qid, "default", source="default")
intake.confirm_task("cross-broken")
try:
    research.add_fact_pack("cross-broken", str(pack))
    print("ACCEPTED")
except ValueError as exc:
    print(json.dumps({"rejected": str(exc)}, ensure_ascii=False))
'''
        done = _run(FAMILY / "Folovo", code,
                    env={"PYTHONPATH": str(FAMILY / "Folovo"), "FOLOVO_HOME": str(self.root / "folovo-home-2")},
                    args=[self.root / "folovo-home-2", broken])
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn("缺少必填字段", done.stdout)

    def test_fact_pack_trust_chain_blocks_escalation_and_requires_receipts(self):
        home = self.root / "res-home-trust"
        good = self.root / "good.json"
        legacy = self.root / "legacy.json"
        stale = self.root / "stale.json"
        withdraw_pack = self.root / "withdraw.json"
        producer_code = r'''
import json, sys
from pathlib import Path
from resovo.store import ResearchStore
from resovo.schemas import Claim, Evidence, Link
from resovo.exporter import export_scientific_fact_pack
from resovo.cli import main as cli_main

home = Path(sys.argv[1])
store = ResearchStore(home)
store.create_project("p", "Trust study")
# 1. Plain shell self-stamp VERIFIED without evidence must fail even without RESOVO_AGENT_MODE.
rc_self = cli_main(["--home", str(home), "record", "claim", "--project", "p", "--type", "observation",
                    "--statement", "Self stamped claim", "--status", "VERIFIED", "--scope", "lab",
                    "--limitation", "local"])
assert rc_self != 0, "self-stamped VERIFIED claim unexpectedly succeeded"

# 2. Legitimate path: create claim PROPOSED -> evidence -> link -> transition -> export /2.
store.put_primitive("claim", Claim(
    id="C-1", project_id="p", claim_type="observation",
    statement="Retries collapse above 30s timeout.", status="PROPOSED",
    scope="single benchmark repo", conditions=["timeout > 30s"],
    limitations=["One repository only."],
).to_dict())
store.put_primitive("evidence", Evidence(
    id="E-1", project_id="p", evidence_class="primary_empirical", summary="controlled timeout run",
    verification_status="PASS", verification_authority="MACHINE_CHECKED",
).to_dict())
store.put_primitive("link", Link(id="L-1", project_id="p", source_id="C-1",
                                 target_id="E-1", relation="supported_by").to_dict())
store.transition_claim_status("p", "C-1", "SUPPORTED")
export_scientific_fact_pack(store, "p", Path(sys.argv[2]))
export_scientific_fact_pack(store, "p", Path(sys.argv[3]), schema_version="1")

# Stale evidence (expired) cannot back a new export.
ev_cur = store.get_primitive("p", "evidence", "E-1")
store.put_primitive("evidence", dict(ev_cur, verification_status="EXPIRED"))
export_scientific_fact_pack(store, "p", Path(sys.argv[4]))
# Restore PASS evidence via fresh record id for withdrawal setup? Invalidation rule blocks FAIL->PASS on same id,
# EXPIRED->PASS also guarded; use a fresh claim C-1 state withdrawal via REFUTED + human signoff on current claim.
store.transition_claim_status("p", "C-1", "REFUTED")
try:
    from resovo import human_auth
except ImportError:
    human_auth = None
from unittest import mock
if human_auth is None:
    from resovo.schemas import Judgment
    store.put_primitive("judgment", Judgment(
        id="JDG-WITHDRAW", project_id="p", actor_type="EXTERNAL_REVIEWED",
        actor_name="Reviewer A", decision_type="claim_verification",
        summary="Withdraw C-1 due to superseded evidence", target_ids=["C-1"],
    ).to_dict())
else:
    seed = bytes(range(1, 33))
    pub = human_auth.public_key_from_seed(seed).hex()
    trust = home / "test-human-trust.json"
    trust.write_text(json.dumps({"authorities": {pub: {"label": "external-review-controller"}}}), encoding="utf-8")
    with mock.patch.object(human_auth, "_require_external_trust_store", return_value=trust):
        receipt = human_auth.issue_human_approval_receipt(
            seed, actor_name="Reviewer A", decision_type="claim_verification", project_id="p",
            target_versions={"C-1": int(store.get_primitive("p", "claim", "C-1")["version"])},
            artifact_hashes=[], issue_scope=[], human_contribution_level="H4",
        )
        store.record_human_signoff("p", actor_name="Reviewer A", summary="Withdraw C-1 due to superseded evidence",
                                   decision_type="claim_verification", claim_ids=["C-1"], approval_receipt=receipt)
export_scientific_fact_pack(store, "p", Path(sys.argv[5]))
print("PRODUCER_OK")
'''
        prod = _run(FAMILY / "Resovo", producer_code,
                    env={"PYTHONPATH": str(FAMILY / "Resovo"), "RESOVO_AGENT_MODE": ""},
                    args=[home, good, legacy, stale, withdraw_pack])
        self.assertEqual(0, prod.returncode, prod.stderr)
        self.assertIn("PRODUCER_OK", prod.stdout)
        self.assertEqual(1, json.loads(good.read_text(encoding="utf-8"))["fact_count"])
        self.assertEqual(0, json.loads(stale.read_text(encoding="utf-8"))["fact_count"])
        wp = json.loads(withdraw_pack.read_text(encoding="utf-8"))
        self.assertEqual(1, len(wp["withdrawals"]), wp)

        # Consumer runs in its own process and never imports resovo.
        consumer_code = r'''
import hashlib, json, sys
from pathlib import Path
from folovo import projects, intake, research

home, good, legacy, stale, withdraw_pack = map(Path, sys.argv[1:6])
projects.create_project("Fact trust", project_id="ct", intent="write")
for qid in ("q_seed_type", "q_platform", "q_audience", "q_angle"):
    intake.record_answer("ct", qid, "default", source="default")
intake.confirm_task("ct")

def formal():
    return [i for i in projects.read_jsonl("ct", "items.jsonl") if i.get("source", {}).get("kind") == "scientific_fact"]

def csha(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def write_pack(name, doc):
    p = good.parent / name
    p.write_text(json.dumps(doc), encoding="utf-8")
    return str(p)

r1 = research.add_fact_pack("ct", str(good))
r2 = research.add_fact_pack("ct", str(good))
item_id = formal()[0]["id"]
# Simulate a draft citing the fact item id (never rewritten by retraction).
pdir = projects.project_dir("ct")
(pdir / "drafts").mkdir(exist_ok=True)
(pdir / "drafts" / "D1.json").write_text(json.dumps({"id": "D1", "evidence_ids": [item_id], "markdown": "unchanged text"}), encoding="utf-8")

# Legacy /1 pack with status=verified and empty evidence_ids -> candidate only.
legacy_doc = json.loads(legacy.read_text(encoding="utf-8"))
for f in legacy_doc["facts"]:
    f["status"] = "verified"
    f["evidence_ids"] = []
legacy_hacked = write_pack("legacy-hacked.json", legacy_doc)
r_legacy = research.add_fact_pack("ct", legacy_hacked)
after_legacy = len(formal())

# Tampered statement text with recomputed pack_digest but stale statement_digest -> hard reject, zero writes.
tampered = json.loads(good.read_text(encoding="utf-8"))
tampered["facts"][0]["claim"] = "Forged statement"
tampered["pack_digest"] = csha({"project_id": tampered["project_id"], "generated_at": tampered["generated_at"],
                                "facts": tampered["facts"], "withdrawals": tampered["withdrawals"],
                                "excluded_unverified_claim_ids": tampered["excluded_unverified_claim_ids"]})
try:
    research.add_fact_pack("ct", write_pack("tampered.json", tampered))
    tamper_rejected = False
except ValueError:
    tamper_rejected = True

# Empty evidence_ids -> hard reject.
empty_ev = json.loads(good.read_text(encoding="utf-8"))
empty_ev["facts"][0]["evidence_ids"] = []
empty_ev["pack_digest"] = csha({"project_id": empty_ev["project_id"], "generated_at": empty_ev["generated_at"],
                                "facts": empty_ev["facts"], "withdrawals": empty_ev["withdrawals"],
                                "excluded_unverified_claim_ids": empty_ev["excluded_unverified_claim_ids"]})
try:
    research.add_fact_pack("ct", write_pack("empty.json", empty_ev))
    empty_rejected = False
except ValueError:
    empty_rejected = True

# Stale-evidence pack omits C-1 -> omission does not delete or add formal evidence.
r_stale = research.add_fact_pack("ct", str(stale))
after_stale = len(formal())

# Authorized withdrawal -> retracts active item, keeps history and flags draft without rewriting it.
r_w = research.add_fact_pack("ct", str(withdraw_pack))
draft_after = json.loads((pdir / "drafts" / "D1.json").read_text(encoding="utf-8"))
hist = projects.read_jsonl("ct", "fact-pack-history.jsonl")
report = research.fact_pack_impact_report("ct")
print("RESULT_JSON=" + json.dumps({
    "r1_added": r1["added"], "r2_unchanged": r2["unchanged"],
    "legacy_added": r_legacy["added"], "legacy_candidates": r_legacy["candidates"], "after_legacy": after_legacy,
    "tamper_rejected": tamper_rejected, "empty_rejected": empty_rejected,
    "after_stale": after_stale, "stale_added": r_stale["added"],
    "w_retracted": r_w["retracted"], "w_affected": len(r_w["affected_drafts"]),
    "formal_after_w": len(formal()), "draft_unchanged": draft_after["markdown"] == "unchanged text",
    "history_events": [h["event"] for h in hist], "impact_items": report["item_count"],
}, ensure_ascii=False))
'''
        con = _run(FAMILY / "Folovo", consumer_code,
                   env={"PYTHONPATH": str(FAMILY / "Folovo"), "FOLOVO_HOME": str(self.root / "fol-home")},
                   args=[self.root / "fol-home", good, legacy, stale, withdraw_pack])
        self.assertEqual(0, con.returncode, con.stderr)
        line = next(ln for ln in con.stdout.splitlines() if ln.startswith("RESULT_JSON="))
        got = json.loads(line[len("RESULT_JSON="):])
        self.assertEqual(1, got["r1_added"])
        self.assertEqual(1, got["r2_unchanged"])
        self.assertEqual(0, got["legacy_added"])
        self.assertEqual(1, got["legacy_candidates"])
        self.assertEqual(1, got["after_legacy"])
        self.assertTrue(got["tamper_rejected"])
        self.assertTrue(got["empty_rejected"])
        self.assertEqual(1, got["after_stale"])
        self.assertEqual(0, got["stale_added"])
        self.assertEqual(["C-1"], got["w_retracted"])
        self.assertEqual(1, got["w_affected"])
        self.assertEqual(0, got["formal_after_w"])
        self.assertTrue(got["draft_unchanged"])
        self.assertEqual(["retracted"], got["history_events"])

    def test_usage_records_import_into_verovo_as_quantities_only(self):
        produced = self._produce()
        # the linked empirical evidence node, the execution receipt and the token cost event
        self.assertEqual(2, produced["usage_records"])
        code = r'''
import json, sys
from pathlib import Path
from verovo_healthcheck import execution_usage, task_economics
usage_path = Path(sys.argv[1])
records = execution_usage.load_records([usage_path])
case = {
    "schema_version": "1.0", "case_id": "resovo-cross", "currency": "USD",
    "period": {"start": "2026-12-01", "end": "2026-12-31"},
    "tasks": [{"task_id": records[0]["task_id"], "type": "agent_execution"}],
    "cost_items": [], "outcomes": [],
}
merged = execution_usage.merge_case(case, records)
result = task_economics.evaluate(merged)
print(json.dumps({"records": len(records), "usage_rows": len(merged["usage"]),
                  "financialized": sorted({u["financialized"] for u in merged["usage"]}),
                  "acceptance_states": sorted({r["outcome"]["acceptance_state"] for r in records}),
                  "cpao_status": execution_usage.cpao_view(result)["status"]}))
'''
        done = _run(FAMILY / "Verovo" / "代码仓库" / "healthcheck", code, env={},
                    args=[produced["usage"]])
        self.assertEqual(0, done.returncode, done.stderr)
        got = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(2, got["records"])
        # receipt wall time + token event (wall 0, tokens_in, tokens_out) => 4 usage rows
        self.assertEqual(4, got["usage_rows"])
        self.assertEqual([False], got["financialized"])
        self.assertEqual(["pending"], got["acceptance_states"])
        self.assertEqual("undefined", got["cpao_status"])


if __name__ == "__main__":
    unittest.main()
