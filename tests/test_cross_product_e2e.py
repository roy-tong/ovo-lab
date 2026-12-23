"""Cross-product end-to-end integration tests for OVO-01..OVO-07 and product P0s.

Exercises real sibling modules strictly through JSON-schema handoffs (zero
cross-product imports inside product code):
  1. Askovo -> Folovo -> Growovo -> Askovo feedback loop
  2. Folovo <-> Vidovo storyboard handoff and Director V2 planning
  3. All 6 OVO products -> Verovo unified task economics aggregation
  4. Core-25 benchmark 4-arm comparison contract
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or (ROOT if (ROOT / "Askovo").is_dir() else ROOT.parent)).resolve()

SIBLING_PATHS = (
    FAMILY / "Askovo",
    FAMILY / "Growovo" / "代码仓库" / "Growovo",
    FAMILY / "Verovo" / "代码仓库" / "healthcheck",
    FAMILY / "Folovo",
    FAMILY / "Resovo",
    FAMILY / "Vidovo" / "360-agent" / "src",
    FAMILY / "Vidovo" / "uep" / "src",
)

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_acceptance import (  # noqa: E402
    business_view,
    execution_usage,
    handoff_pipeline,
    risk_policy,
    task_interface,
)
from ovo_eval import benchmark_25  # noqa: E402


def _siblings_available() -> bool:
    return all(p.is_dir() for p in SIBLING_PATHS)


class CrossProductE2ETest(unittest.TestCase):
    def setUp(self):
        if not _siblings_available():
            if os.environ.get("OVO_REQUIRE_CROSS_PRODUCT") == "1":
                self.fail("required six-product checkout is missing under %s" % FAMILY)
            self.skipTest("standalone ovo-lab checkout without all 6 sibling products")
        for path in SIBLING_PATHS:
            text = str(path)
            if text not in sys.path:
                sys.path.insert(0, text)

    def test_chain1_askovo_to_folovo_to_growovo_to_askovo(self):
        from askovo.analysis import execution_metrics as a_exec
        from askovo.market import continuous_intel as a_intel
        from core.domains.growth import relationship_memory as g_mem
        from core.domains.growth import service_scenarios as g_scen
        from folovo import risk_delivery as f_risk

        sample_study = FAMILY / "Askovo" / "examples" / "sample-study"
        exec_report = a_exec.evaluate_study_execution(sample_study)
        self.assertEqual("askovo.execution-verification/1", exec_report["schema"])
        self.assertIn(exec_report["verdict"], ("PASS", "PASS_WITH_GAP"))

        reasoning_path = sample_study / "04-findings" / "product-reasoning.json"
        reasoning = json.loads(reasoning_path.read_text(encoding="utf-8"))

        # Step 1: Askovo -> Folovo handoff
        h1 = handoff_pipeline.askovo_to_folovo(reasoning)
        self.assertEqual("ovo.handoff-receipt/1", h1["schema"])
        self.assertEqual("PASS", h1["verdict"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Step 2: Folovo low-risk direct delivery (zero blocking confirmation)
            draft_text = (
                "# Research Summary\n\n"
                "Key finding backed by study evidence: focus on fast first-success workflows.\n"
            )
            delivery = f_risk.direct_deliver(
                draft_text,
                task_kind="internal_ppt",
                output_dir=tmp_path / "folovo-out",
                title="Research Summary",
            )
            self.assertEqual("folovo.risk-delivery/1", delivery["schema"])
            self.assertFalse(delivery["blocked"])
            self.assertEqual("low", delivery["risk_tier"])

            # Step 3: Folovo -> Growovo content artifact handoff
            content_sha = "sha256:" + hashlib.sha256(draft_text.encode("utf-8")).hexdigest()
            content_artifact = {
                "schema": "ovo.content-artifact/1",
                "artifact_id": "ART-E2E-01",
                "status": "draft_ready",
                "title": "Research Summary",
                "content": draft_text,
                "content_sha256": content_sha,
                "platform": "github",
                "approval": {
                    "actor": "founder",
                    "approved_at": "2026-12-15T03:00:00Z",
                    "content_sha256": content_sha,
                },
                "provenance": {
                    "source_task_id": h1["handoff_id"],
                    "source_digest": h1["packet_sha256"],
                    "platform_pack_digest": "sha256:" + hashlib.sha256(b"github-pack-v1").hexdigest(),
                    "content_sha256": content_sha,
                },
            }
            h2 = handoff_pipeline.folovo_to_growovo(content_artifact, parent_receipt=h1)
            self.assertIn(h2["verdict"], ("PASS", "PASS_WITH_GAP"))

            # Step 4: Growovo relationship memory + Developer Growth scenario evaluation
            store = g_mem.RelationshipMemoryStore(tmp_path / "growovo-data")
            store.record_interaction(
                "github:oss-dev-1",
                platform="github",
                direction="inbound",
                summary="Tried the quickstart, but setup broke on older Python.",
                sentiment="negative",
                feedback_tags=["objection", "bug", "pain"],
            )
            tasks = store.next_operational_tasks()
            self.assertGreaterEqual(len(tasks), 1)

            scenario_eval = g_scen.evaluate_outcomes(
                "developer_growth",
                {"first_success": 4, "real_adoption": 2, "repeat_usage": 2, "star_fork_pr": 5},
            )
            self.assertEqual("growovo.service-scenario-evaluation/1", scenario_eval["schema"])
            self.assertIn(scenario_eval["verdict"], ("PASS", "PASS_WITH_GAP"))

            # Step 5: Growovo -> Askovo feedback loop + continuous intel trigger
            feedback = store.export_askovo_feedback()
            self.assertEqual("growovo.askovo-feedback/1", feedback["schema"])
            h3 = handoff_pipeline.growovo_to_askovo(feedback, parent_receipt=h2)
            self.assertEqual("PASS", h3["verdict"])

            intel_study = tmp_path / "intel-study"
            (intel_study / "04-findings").mkdir(parents=True, exist_ok=True)
            (intel_study / "04-findings" / "product-reasoning.json").write_text(
                json.dumps(reasoning), encoding="utf-8"
            )
            a_intel.init_intel_tracker(
                intel_study,
                "developer-quickstart",
                competitors=["alt-tool"],
                pricing_signals=["free-tier"],
                demand_signals=["python-compat"],
            )
            snap = a_intel.ingest_snapshot(
                intel_study,
                {
                    "competitor_moves": [{"name": "alt-tool", "change": "major_launch"}],
                    "pricing_changes": [{"name": "alt-tool", "direction": "price_cut", "delta": "-30%"}],
                    "demand_shifts": [
                        {
                            "signal": "python-compat",
                            "stance": "contradicts",
                            "detail": "Users report onboarding friction on older Python",
                        }
                    ],
                },
            )
            self.assertEqual("askovo.product-intel-snapshot/1", snap["schema"])
            status = a_intel.intel_status(intel_study)
            self.assertTrue(status["needs_re_review"])

            chain_check = handoff_pipeline.verify_chain([h1, h2, h3])
            self.assertIn(chain_check["verdict"], ("PASS", "PASS_WITH_GAP"))

    def test_chain2_folovo_to_vidovo_storyboard_and_back(self):
        from agent360 import storyboard as v_story
        from folovo import approval as f_approval
        from folovo import contracts as f_contracts

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            secret_file = tmp_path / "approval-secret"
            secret_bytes = b"e2e-test-storyboard-secret-32-bytes-minimum-key!"
            secret_file.write_bytes(secret_bytes)
            prev_secret = os.environ.get("FOLOVO_APPROVAL_SECRET")
            os.environ["FOLOVO_APPROVAL_SECRET"] = str(secret_file)
            try:
                draft_text = "Shot 1: open with 360 camera tracking. Shot 2: show CapCut export."
                content_sha = "sha256:" + hashlib.sha256(draft_text.encode("utf-8")).hexdigest()
                review_doc = {
                    "id": "REV-E2E",
                    "verdict": "PASS",
                    "content_sha256": content_sha,
                }
                token = f_approval.issue_confirmation(
                    "PROJ-E2E",
                    "D-E2E",
                    review_doc,
                    "founder",
                )
                out_path = tmp_path / "storyboard-handoff.json"
                source_media = tmp_path / "synthetic-source.mp4"
                source_media.write_bytes(b"synthetic-storyboard-media")
                handoff = f_contracts.export_storyboard_handoff(
                    project_id="PROJ-E2E",
                    draft_id="D-E2E",
                    draft_text=draft_text,
                    title="Vidovo 15s Product Demo",
                    shots=[
                        {
                            "shot_id": "S1",
                            "duration_s": 5.0,
                            "camera_intent": "orbit",
                            "description": "Track the moving subject smoothly.",
                            "media": [{"path": str(source_media), "source_range_ns": [0, 5_000_000_000], "asset_id": "synthetic-source"}],
                            "sources": ["https://example.org/demo-s1"],
                        },
                        {
                            "shot_id": "S2",
                            "duration_s": 6.0,
                            "camera_intent": "push_in",
                            "description": "Export editable CapCut timeline.",
                            "media": [{"path": str(source_media), "source_range_ns": [5_000_000_000, 6_000_000_000], "asset_id": "synthetic-source"}],
                            "sources": ["https://example.org/demo-s2"],
                        },
                    ],
                    confirmation_token=token,
                    review=review_doc,
                    actor="founder",
                    review_id="REV-E2E",
                    out_path=out_path,
                )
            finally:
                if prev_secret is None:
                    os.environ.pop("FOLOVO_APPROVAL_SECRET", None)
                else:
                    os.environ["FOLOVO_APPROVAL_SECRET"] = prev_secret

            h_fv = handoff_pipeline.folovo_to_vidovo(handoff)
            self.assertEqual("PASS", h_fv["verdict"])

            loaded_sb = v_story.load_storyboard(out_path, secret_path=secret_file)
            shots_out = v_story.shot_payloads(loaded_sb)
            self.assertEqual(2, len(shots_out))
            try:
                import pydantic  # noqa: F401
                has_pydantic = True
            except ImportError:
                has_pydantic = False
            if has_pydantic:
                plan_result = v_story.plan_from_storyboard(out_path, secret_path=secret_file)
                self.assertEqual(2, len(plan_result["shot_payloads"]))
                self.assertIsNotNone(plan_result["director_plan"])

            clip_sha = "sha256:" + hashlib.sha256(b"demo-1080p-bytes").hexdigest()
            h_vf = handoff_pipeline.vidovo_to_folovo(
                {
                    "job_id": "VID-E2E-01",
                    "storyboard_handoff_id": handoff["handoff_id"],
                    "deliverables": [
                        {"path": "artifacts/demo-1080p.mp4", "kind": "video", "sha256": clip_sha}
                    ],
                    "host_verified": True,
                },
                parent_receipt=h_fv,
            )
            self.assertEqual("PASS", h_vf["verdict"])
            chain = handoff_pipeline.verify_chain([h_fv, h_vf])
            self.assertEqual("PASS", chain["verdict"])

    def test_chain3_all_six_products_to_verovo_family_economics_and_core30(self):
        from verovo_healthcheck import family_economics as ver_fe

        records = []
        for idx, product in enumerate(("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo"), start=1):
            usage_rec = {
                "schema": "ovo.execution-usage/1",
                "usage_id": f"USG-{product.upper()}-{idx}",
                "product": product,
                "task_id": f"TASK-{product.upper()}-{idx}",
                "run_id": f"RUN-{idx}",
                "step_id": "step-1",
                "occurred_at": "2026-12-15T03:00:00Z",
                "provider": {"provider_ref": "codex:gpt-5", "provider_version": "1.0", "capability_id": f"{product}.core"},
                "resources": {
                    "wall_seconds": 30.0 * idx,
                    "tokens_in": 10000 * idx,
                    "tokens_out": 1500 * idx,
                },
                "attempts": {
                    "count": 2 if product == "growovo" else 1,
                    "retries": 1 if product == "growovo" else 0,
                    "failures": 1 if product == "growovo" else 0,
                },
                "outcome": {"status": "succeeded", "acceptance_state": "accepted"},
                "cost_refs": [],
                "evidence_refs": [],
                "financialized": False,
            }
            self.assertEqual([], execution_usage.validate_execution_usage(usage_rec))
            records.append(usage_rec)
            records.append(
                {
                    "schema": "ovo.task-result/1",
                    "task_id": f"TASK-{product.upper()}-{idx}",
                    "product": product,
                    "status": "completed",
                    "completed": True,
                    "observations": [f"{product} completed bounded task"],
                    "evidence_refs": [f"ev://{product}/{idx}"],
                    "missing_conditions": [],
                    "next_actions": [],
                    "user_decision_required": False,
                    "human_effort_minutes": {
                        "supervision": 1.0,
                        "confirmation": 1.0,
                        "rework": 0.0,
                        "acceptance": 2.0,
                    },
                }
            )

        report = ver_fe.analyze_family_economics(records)
        self.assertEqual("verovo.family-task-economics/1", report["schema"])
        self.assertFalse(report["grain_discipline"]["telemetry_financialized"])
        self.assertTrue(report["grain_discipline"]["verified_invoices_separate"])
        self.assertFalse(report["grain_discipline"]["buyer_acceptance_verified"])
        for product in ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo"):
            self.assertIn(product, report["products"])
            self.assertGreaterEqual(report["products"][product]["total_tasks"], 1)

        # Verify task interface manifest + business view + risk policy + Core-25 benchmark
        manifest = task_interface.build_interface_manifest()
        self.assertEqual(6, len(manifest["products"]))  # Resovo joined the six-verb interface (CORE-173)
        bv = business_view.project_business_view(records[1], product="askovo", risk_tier="standard")
        self.assertEqual("ovo.business-view/1", bv["schema"])
        self.assertNotIn("evidence_refs", bv)
        gate = risk_policy.evaluate_risk_gate("low", [{"id": "c1", "verdict": "PASS"}])
        self.assertEqual([], gate["blocking_reasons"])

        core25 = benchmark_25.validate_core25()
        self.assertEqual("PASS", core25["verdict"])
        self.assertEqual(30, core25["counts"]["total"])  # Core-30: six products x five


if __name__ == "__main__":
    unittest.main()
