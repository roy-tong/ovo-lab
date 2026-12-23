"""Unit tests for ovo_acceptance.handoff_pipeline (OVO-05)."""
from __future__ import annotations

import copy
import hashlib
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from ovo_acceptance import handoff_pipeline as hp
from ovo_acceptance import media_binding as mb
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

    def test_vidovo_to_folovo_real_file_sha256_and_mismatch_isolation(self):
        r1 = hp.folovo_to_vidovo(_storyboard_handoff())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clip = root / "renders" / "shot01.mp4"
            clip.parent.mkdir(parents=True, exist_ok=True)
            clip.write_bytes(b"real rendered bytes for shot S01")
            real_sha, real_size = mb.compute_file_sha256(clip)

            # 1) Valid local file + matching storyboard_handoff_id + bindings -> PASS
            ok_res = hp.vidovo_to_folovo(
                {
                    "job_id": "vid-real-01",
                    "storyboard_handoff_id": "sb-ho-001",
                    "host_verified": True,
                    "deliverables": [
                        {
                            "asset_id": "A01",
                            "path": "renders/shot01.mp4",
                            "kind": "mp4",
                            "shot_id": "S01",
                            "take_id": "T02",
                            "sha256": real_sha,
                        }
                    ],
                    "bindings": [
                        {
                            "asset_id": "A01",
                            "target_kind": "slide",
                            "target_id": "03",
                            "shot_id": "S01",
                            "claim_ids": ["C01"],
                        }
                    ],
                },
                parent_receipt=r1,
                base_dir=root,
                verify_files=True,
            )
            self.assertEqual("PASS", ok_res["verdict"])
            self.assertEqual("file_verified", ok_res["packet"]["digest_verification_mode"])
            self.assertTrue(ok_res["packet"]["files_verified"])
            self.assertEqual(real_size, ok_res["packet"]["assets"][0]["size_bytes"])
            self.assertEqual("VERIFIED", ok_res["packet"]["assets"][0]["digest_status"])
            self.assertEqual("ovo.media-binding/1", ok_res["packet"]["media_binding"]["schema"])

            # 2) Tampered file bytes -> FAIL closed
            clip.write_bytes(b"corrupted bytes after export")
            tampered_res = hp.vidovo_to_folovo(
                {
                    "job_id": "vid-real-02",
                    "storyboard_handoff_id": "sb-ho-001",
                    "host_verified": True,
                    "deliverables": [
                        {"asset_id": "A01", "path": "renders/shot01.mp4", "kind": "mp4", "shot_id": "S01", "sha256": real_sha}
                    ],
                },
                parent_receipt=r1,
                base_dir=root,
                verify_files=True,
            )
            self.assertEqual("FAIL", tampered_res["verdict"])
            self.assertFalse(tampered_res["packet"]["files_verified"])
            self.assertEqual("HASH_MISMATCH", tampered_res["packet"]["assets"][0]["digest_status"])
            self.assertEqual("FAIL", hp.verify_chain([r1, tampered_res])["verdict"])

            # 3) Missing file -> FAIL closed
            missing_res = hp.vidovo_to_folovo(
                {
                    "job_id": "vid-real-03",
                    "storyboard_handoff_id": "sb-ho-001",
                    "host_verified": True,
                    "deliverables": [
                        {"asset_id": "A02", "path": "renders/missing.mp4", "kind": "mp4", "shot_id": "S01", "sha256": real_sha}
                    ],
                },
                parent_receipt=r1,
                base_dir=root,
                verify_files=True,
            )
            self.assertEqual("FAIL", missing_res["verdict"])
            self.assertEqual("MISSING_FILE", missing_res["packet"]["assets"][0]["digest_status"])

            # 4) Storyboard ID mismatch + unknown shot_id -> FAIL closed
            mismatch_res = hp.vidovo_to_folovo(
                {
                    "job_id": "vid-real-04",
                    "storyboard_handoff_id": "sb-WRONG",
                    "host_verified": True,
                    "deliverables": [
                        {"asset_id": "A03", "path": "renders/shot01.mp4", "kind": "mp4", "shot_id": "S99", "sha256": real_sha}
                    ],
                },
                parent_receipt=r1,
            )
            self.assertEqual("FAIL", mismatch_res["verdict"])
            failed_ids = {c["id"] for c in mismatch_res["checks"] if c["verdict"] == "FAIL"}
            self.assertIn("storyboard_handoff_id_match", failed_ids)
            self.assertIn("media_shot_alignment", failed_ids)

    def test_media_handoff_rejects_semantic_mismatches_and_reuses_file_verification(self):
        storyboard = _storyboard_handoff()
        storyboard["shots"].append(dict(storyboard["shots"][0], shot_id="S02", index=2))
        parent = hp.folovo_to_vidovo(storyboard)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "shot.png").write_bytes(b"shot-bytes")
            digest = "sha256:" + hashlib.sha256(b"shot-bytes").hexdigest()
            media = {
                "job_id": "job", "storyboard_handoff_id": storyboard["handoff_id"],
                "host_verified": True,
                "deliverables": [{"asset_id": "A1", "path": "shot.png", "shot_id": "S01", "sha256": digest}],
                "bindings": [{"asset_id": "A1", "target_kind": "slide", "target_id": "02", "shot_id": "S01"}],
            }
            for label, mutate in (
                ("other_known", lambda row: row["bindings"][0].update(shot_id="S02")),
                ("string_false", lambda row: row.update(host_verified="false")),
                ("partial", lambda row: row.update(status="PARTIAL")),
                ("missing_parent", lambda row: row.pop("storyboard_handoff_id")),
            ):
                with self.subTest(label=label):
                    row = copy.deepcopy(media)
                    mutate(row)
                    result = hp.vidovo_to_folovo(row, parent_receipt=parent, base_dir=root)
                    self.assertEqual("FAIL", result["verdict"])

            with mock.patch.object(mb, "compute_file_sha256", wraps=mb.compute_file_sha256) as observed:
                verified = hp.vidovo_to_folovo(media, parent_receipt=parent, base_dir=root)
                self.assertEqual("PASS", verified["verdict"])
                self.assertEqual(1, observed.call_count)
            with mock.patch.object(mb, "compute_file_sha256", wraps=mb.compute_file_sha256) as observed:
                declared = hp.vidovo_to_folovo(media, parent_receipt=parent, base_dir=root, verify_files=False)
                self.assertEqual("declared_only", declared["packet"]["digest_verification_mode"])
                self.assertEqual(0, observed.call_count)

    def test_media_binding_selective_impact_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f1 = root / "s1.png"
            f2 = root / "s2.png"
            f1.write_bytes(b"frame-1")
            f2.write_bytes(b"frame-2")
            sha1, _ = mb.compute_file_sha256(f1)
            sha2, _ = mb.compute_file_sha256(f2)

            doc = mb.build_media_binding(
                binding_id="mb-demo",
                project_id="proj-demo",
                storyboard_handoff_id="sb-ho-001",
                assets=[
                    {"asset_id": "A1", "ref": "s1.png", "kind": "image", "shot_id": "S01", "sha256": sha1},
                    {"asset_id": "A2", "ref": "s2.png", "kind": "image", "shot_id": "S02", "sha256": sha2},
                ],
                bindings=[
                    {"asset_id": "A1", "target_kind": "slide", "target_id": "02", "claim_ids": ["C1"]},
                    {"asset_id": "A2", "target_kind": "slide", "target_id": "04", "claim_ids": ["C2"]},
                ],
            )
            report = mb.verify_media_bindings(
                doc,
                base_dir=root,
                verify_files=True,
                known_shots=["S01", "S02"],
                known_slides=["01", "02", "03", "04"],
            )
            self.assertTrue(report["ok"], report["errors"])
            self.assertEqual("PASS", report["verdict"])

            impact = mb.affected_targets(doc, ["A1"], all_slide_ids=["01", "02", "03", "04"])
            self.assertEqual(["02"], impact["affected_slides"])
            self.assertEqual(["01", "03", "04"], impact["unaffected_slides"])
            self.assertEqual(["C1"], impact["affected_claims"])
            self.assertEqual(["S01"], impact["affected_shots"])

            # Bad slide target fails closed
            bad_report = mb.verify_media_bindings(doc, known_slides=["01", "02"])
            self.assertFalse(bad_report["ok"])
            self.assertTrue(any(e["code"] == "SLIDE_MISMATCH" for e in bad_report["errors"]))

            # Security negative tests (O3-03): traversal, absolute path, symlink escape, duplicate ref
            outside = root.parent / ("outside-%s.png" % root.name)
            outside.write_bytes(b"secret-outside")
            try:
                out_sha, _ = mb.compute_file_sha256(outside)
                link = root / "escape.png"
                link.symlink_to(outside)
                sec_report = mb.verify_media_files(
                    [
                        {"asset_id": "T1", "ref": "../" + outside.name, "sha256": out_sha},
                        {"asset_id": "T2", "ref": str(outside), "sha256": out_sha},
                        {"asset_id": "T3", "ref": "escape.png", "sha256": out_sha},
                        {"asset_id": "T4", "ref": "s1.png", "sha256": sha1},
                        {"asset_id": "T5", "ref": "s1.png", "sha256": sha1},
                    ],
                    base_dir=root,
                )
                self.assertFalse(sec_report["ok"])
                codes = [e["code"] for e in sec_report["errors"]]
                self.assertEqual(3, codes.count("PATH_OUTSIDE_ROOT"))
                self.assertIn("DUPLICATE_ASSET_REF", codes)
            finally:
                if outside.exists():
                    outside.unlink()


if __name__ == "__main__":
    unittest.main()
