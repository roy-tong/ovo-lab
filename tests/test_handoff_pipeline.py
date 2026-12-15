"""Unit tests for ovo_acceptance.handoff_pipeline (OVO-05)."""
from __future__ import annotations

import copy
import hashlib
import unittest

from ovo_acceptance import handoff_pipeline as hp
from ovo_acceptance import verdicts


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _askovo_reasoning() -> dict:
    return {
        "schema": "askovo.research-context/1",
        "study_id": "STUDY-HO-001",
        "decision_question": "开源开发者最关注哪一项成本核验能力",
        "nodes": {node: {"summary": "%s summary" % node} for node in hp.SEVEN_NODES},
        "evidence_refs": ["https://example.org/interview-1", "https://example.org/issue-42"],
        "boundary": "Observed interviews only.",
    }


def _folovo_artifact(body: str = "# 实测报告\n\n开源账单核验减少了 40% 人工对账。", *, platform: str = "x", with_approval: bool = True) -> dict:
    doc = {
        "schema": "ovo.content-artifact/1",
        "artifact_id": "ART-HO-001",
        "artifact_type": "social_post",
        "platform": platform,
        "language": "zh",
        "content": body,
        "provenance": {
            "content_engine_version": "folovo-1.1.1",
            "platform_pack_digest": "sha256:" + "a" * 64,
            "prompt_recipe_version": "1.0",
            "source_digest": "sha256:" + "b" * 64,
        },
        "checks": [{"id": "language", "verdict": "PASS", "evidence_ref": "review.json"}],
        "status": "draft_ready",
        "delivery_state": "not_submitted",
    }
    if with_approval:
        doc["approval"] = {
            "actor": "roy",
            "approved_at": "2026-12-15T01:00:00Z",
            "review_verdict": "PASS",
            "content_sha256": _sha256_text(body),
            "review_id": "rev-001",
            "channel": "cli",
            "hmac_verified": True,
        }
    return doc


def _growovo_feedback() -> dict:
    return {
        "campaign_id": "CAMP-HO-001",
        "channel": "x",
        "signals": [
            {
                "signal_id": "sig-1",
                "summary": "两位读者反馈缺少 Anthropic 账单导出模板",
                "sentiment": "objection",
                "source_ref": "https://x.com/example/status/1",
            },
            {
                "signal_id": "sig-2",
                "summary": "一条评论询问是否支持本地 CSV 离线校验",
                "sentiment": "positive",
                "source_ref": "https://x.com/example/status/2",
            },
        ],
    }


def _storyboard_handoff() -> dict:
    digest = "sha256:" + "c" * 64
    return {
        "schema": "ovo.storyboard-handoff/1",
        "handoff_id": "sb-ho-001",
        "source": {
            "product": "folovo",
            "project_id": "proj-1",
            "draft_id": "d-1",
            "content_sha256": digest,
        },
        "storyboard": {"title": "空间剪辑演示分镜", "format": "16:9"},
        "shots": [
            {
                "shot_id": "S01",
                "index": 1,
                "description": "开场全景推镜",
                "sources": [{"ref": "E01", "url": "https://example.org/clip"}],
            }
        ],
        "approval": {
            "actor": "roy",
            "approved_at": "2026-12-15T01:10:00Z",
            "content_sha256": digest,
        },
        "boundary": "分镜仅传递已审核事实，不代表剪辑验收。",
    }


def _vidovo_media_result() -> dict:
    return {
        "job_id": "vid-job-001",
        "storyboard_handoff_id": "sb-ho-001",
        "host_verified": True,
        "deliverables": [
            {"path": "renders/demo-16x9.mp4", "kind": "mp4", "sha256": "sha256:" + "d" * 64},
            {"path": "project/demo.uep.json", "kind": "uep", "sha256": "sha256:" + "e" * 64},
        ],
    }


class HandoffPipelineTest(unittest.TestCase):
    def test_strategic_chain_one_askovo_folovo_growovo_askovo(self):
        r1 = hp.askovo_to_folovo(_askovo_reasoning())
        self.assertEqual("ovo.handoff-receipt/1", r1["schema"])
        self.assertEqual("askovo", r1["source_product"])
        self.assertEqual("folovo", r1["target_product"])
        self.assertEqual("PASS", r1["verdict"])
        self.assertEqual(set(hp.SEVEN_NODES), set(r1["packet"]["seven_nodes"].keys()))

        r2 = hp.folovo_to_growovo(_folovo_artifact(), parent_receipt=r1)
        self.assertEqual("folovo", r2["source_product"])
        self.assertEqual("growovo", r2["target_product"])
        self.assertEqual(r1["handoff_id"], r2["parent_handoff_id"])
        self.assertEqual("PASS", r2["verdict"])

        r3 = hp.growovo_to_askovo(_growovo_feedback(), parent_receipt=r2)
        self.assertEqual("growovo", r3["source_product"])
        self.assertEqual("askovo", r3["target_product"])
        self.assertEqual(1, r3["packet"]["counter_evidence_count"])
        self.assertEqual(2, r3["packet"]["signal_count"])

        report = hp.verify_chain([r1, r2, r3])
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual("PASS", report["verdict"])
        self.assertIn(report["verdict"], verdicts.CANONICAL)
        self.assertEqual(["askovo", "folovo", "growovo", "askovo"], report["products_traversed"])

    def test_strategic_chain_two_folovo_vidovo_roundtrip(self):
        r1 = hp.folovo_to_vidovo(_storyboard_handoff())
        self.assertEqual("PASS", r1["verdict"])
        self.assertEqual("vidovo", r1["target_product"])

        r2 = hp.vidovo_to_folovo(_vidovo_media_result(), parent_receipt=r1)
        self.assertEqual("PASS", r2["verdict"])
        self.assertEqual("folovo", r2["target_product"])
        self.assertEqual(2, len(r2["packet"]["assets"]))

        report = hp.verify_chain([r1, r2])
        self.assertTrue(report["ok"])
        self.assertEqual("PASS", report["verdict"])
        self.assertEqual(["folovo", "vidovo", "folovo"], report["products_traversed"])

    def test_validation_rejects_broken_inputs(self):
        # Missing node in Askovo reasoning
        bad_reasoning = _askovo_reasoning()
        del bad_reasoning["nodes"]["business"]
        with self.assertRaises(ValueError):
            hp.askovo_to_folovo(bad_reasoning)

        # Public Folovo artifact missing approval actor
        with self.assertRaises(ValueError):
            hp.folovo_to_growovo(_folovo_artifact(platform="x", with_approval=False))

        # Private/low-risk artifact allowed without approval (PASS_WITH_GAP)
        private_r = hp.folovo_to_growovo(
            _folovo_artifact(platform="internal", with_approval=False),
            risk_tier="low",
        )
        self.assertEqual("PASS_WITH_GAP", private_r["verdict"])

        # Tampered content digest vs approval
        tampered = _folovo_artifact()
        tampered["content"] = "# 被篡改的正文"
        with self.assertRaises(ValueError):
            hp.folovo_to_growovo(tampered)

        # Storyboard missing shot citation
        bad_sb = _storyboard_handoff()
        bad_sb["shots"][0]["sources"] = []
        with self.assertRaises(ValueError):
            hp.folovo_to_vidovo(bad_sb)

        # Vidovo deliverable missing sha256
        bad_vid = _vidovo_media_result()
        bad_vid["deliverables"][0]["sha256"] = "not-a-hash"
        with self.assertRaises(ValueError):
            hp.vidovo_to_folovo(bad_vid)

    def test_verify_chain_detects_tampering_discontinuity_and_empty(self):
        empty = hp.verify_chain([])
        self.assertFalse(empty["ok"])
        self.assertEqual("UNPROVEN", empty["verdict"])
        self.assertEqual("UNCHECKED", empty["raw_verdict"])

        r1 = hp.askovo_to_folovo(_askovo_reasoning())
        r2 = hp.folovo_to_growovo(_folovo_artifact(), parent_receipt=r1)

        # Tamper packet payload after receipt creation
        tampered_r2 = copy.deepcopy(r2)
        tampered_r2["packet"]["content"] = "tampered content"
        bad_hash = hp.verify_chain([r1, tampered_r2])
        self.assertFalse(bad_hash["ok"])
        self.assertEqual("FAIL", bad_hash["verdict"])
        self.assertTrue(any(e["code"] == "PACKET_TAMPERED" for e in bad_hash["errors"]))

        # Discontinuous product chain (askovo->folovo followed by growovo->askovo)
        r3 = hp.growovo_to_askovo(_growovo_feedback())
        broken = hp.verify_chain([r1, r3])
        self.assertFalse(broken["ok"])
        self.assertEqual("FAIL", broken["verdict"])
        self.assertTrue(any(e["code"] == "CHAIN_DISCONTINUITY" for e in broken["errors"]))

    def test_folovo_to_growovo_blocks_approval_bypass_and_separates_hash_from_signature(self):
        # Public platform CANNOT bypass approval via require_approval=False
        with self.assertRaises(ValueError):
            hp.folovo_to_growovo(
                _folovo_artifact(platform="x", with_approval=False),
                require_approval=False,
            )

        # Elevated risk on private platform also CANNOT bypass approval
        with self.assertRaises(ValueError):
            hp.folovo_to_growovo(
                _folovo_artifact(platform="internal", with_approval=False),
                require_approval=False,
                risk_tier="elevated",
            )

        # Hash-only approval without cryptographic signature verification MUST NOT claim signature verified
        unsigned = _folovo_artifact(platform="x", with_approval=True)
        unsigned["approval"].pop("hmac_verified", None)
        rec = hp.folovo_to_growovo(unsigned, risk_tier="elevated")
        self.assertEqual("PASS_WITH_GAP", rec["verdict"])
        self.assertTrue(rec["packet"]["approval_hash_verified"])
        self.assertFalse(rec["packet"]["approval_signature_verified"])
        self.assertTrue(rec["packet"]["execution_policy"]["must_execute_via_gateway"])
        self.assertFalse(rec["packet"]["execution_policy"]["can_bypass_gateway"])
        self.assertEqual("growovo.action_gateway", rec["packet"]["execution_policy"]["gateway"])

        # High-risk handoff without cryptographic signature is rejected outright
        with self.assertRaises(ValueError):
            hp.folovo_to_growovo(unsigned, risk_tier="high")


if __name__ == "__main__":
    unittest.main()
