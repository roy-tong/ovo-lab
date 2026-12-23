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
    status="SUPPORTED", scope="coding agents", conditions=["tool timeout > 30s"],
    limitations=["Observed in one codebase; do not generalize to all agents."],
).to_dict())
store.put_primitive("claim", Claim(
    id="C-PROPOSED", project_id="p", claim_type="hypothesis",
    statement="Retries correlate with cost overruns.", status="PROPOSED",
).to_dict())
ev = store.put_primitive("evidence", Evidence(
    id="E-1", project_id="p", evidence_class="primary_empirical", summary="one controlled run",
    verification_method="exit_code", verification_status="PASS",
    limitations=["Single run."],
).to_dict())
store.put_primitive("link", Link(id="LNK-1", project_id="p", source_id="C-SUPPORTED",
                                 target_id="E-1", relation="supported_by").to_dict())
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
