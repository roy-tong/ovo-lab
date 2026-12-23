"""Cross-product workflows: real product code, real family contracts.

Each test runs the *producing* and *consuming* product in its own process with
its own working directory. The products still never import each other; the
family contract is the only channel. Assertions cover the business fields, not
just JSON transport: seven-node reasoning, approved content, signed storyboard
approval and the Verovo outcome observation.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or (ROOT if (ROOT / "Askovo").is_dir() else ROOT.parent)).resolve()
SEVEN_NODES = ("scene", "user", "pain", "need", "feature", "product", "business")
APPROVAL_SECRET = "cross-product-test-secret-0123456789"


def _run(cwd: Path, code: str, *, env: dict, args: list) -> subprocess.CompletedProcess:
    merged = dict(os.environ)
    merged.update(env)
    return subprocess.run([sys.executable, "-c", code, *map(str, args)],
                          cwd=str(cwd), env=merged, text=True,
                          capture_output=True, timeout=240)


def _reasoning_document() -> dict:
    return {
        "study_id": "STUDY-CROSS-001",
        "decision_question": "跨产品交接是否保留了七节点判断",
        "nodes": {node: {"summary": "%s node" % node} for node in SEVEN_NODES},
        "evidence_refs": ["https://example.com/a", "https://example.com/b"],
        "boundary": "synthetic cross-product fixture",
    }


def _content_artifact() -> dict:
    content = "# 已批准稿件\n\n跨产品交接保留批准人与内容哈希。"
    digest = "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()
    return {
        "schema": "ovo.content-artifact/1",
        "artifact_id": "CROSS-ART-001",
        "artifact_type": "long_article",
        "platform": "wechat",
        "language": "zh",
        "content": content,
        "provenance": {
            "content_engine_version": "folovo-1.1.0",
            "platform_pack_digest": "sha256:" + "a" * 64,
            "prompt_recipe_version": "1.0",
            "source_digest": "sha256:" + "b" * 64,
        },
        "checks": [{"id": "language", "verdict": "PASS", "evidence_ref": "review.json"}],
        "status": "draft_ready",
        "delivery_state": "not_submitted",
        "approval": {
            "actor": "roy",
            "approved_at": "2026-12-13T00:00:00Z",
            "review_verdict": "PASS",
            "content_sha256": digest,
            "review_id": "review-cross-1",
            "channel": "cli",
        },
    }


class CrossProductWorkflowTest(unittest.TestCase):
    def setUp(self):
        for relative in ("Folovo", "Growovo/代码仓库/Growovo",
                         "Vidovo/360-agent", "Verovo/代码仓库/healthcheck"):
            if not (FAMILY / relative).is_dir():
                if os.environ.get("OVO_REQUIRE_CROSS_PRODUCT") == "1":
                    self.fail("required cross-product checkout is not available: %s" % (FAMILY / relative))
                self.skipTest("product checkout is not available: %s" % relative)

    def test_askovo_reasoning_reaches_a_folovo_brief(self):
        with tempfile.TemporaryDirectory(prefix="cross-askovo-") as tmp:
            path = Path(tmp) / "product-reasoning.json"
            path.write_text(json.dumps(_reasoning_document(), ensure_ascii=False),
                            encoding="utf-8")
            code = (
                "import json, sys\n"
                "from folovo.contracts import import_askovo_reasoning\n"
                "print(json.dumps(import_askovo_reasoning(sys.argv[1]), ensure_ascii=False))\n"
            )
            done = _run(FAMILY / "Folovo", code,
                        env={"PYTHONPATH": str(ROOT)}, args=[path])
            self.assertEqual(0, done.returncode, done.stderr)
            brief = json.loads(done.stdout)
            self.assertEqual("askovo", brief["origin_product"])
            self.assertEqual(set(SEVEN_NODES), set(brief["seven_nodes"]))
            self.assertTrue(brief["source_hash"].startswith("sha256:"))
            self.assertEqual(2, len(brief["evidence_refs"]))

            broken = _reasoning_document()
            del broken["nodes"]["business"]
            path.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
            rejected = _run(FAMILY / "Folovo", code,
                            env={"PYTHONPATH": str(ROOT)}, args=[path])
            self.assertNotEqual(0, rejected.returncode)
            self.assertIn("business", rejected.stderr)

    def test_folovo_approved_artifact_reaches_a_growovo_campaign(self):
        with tempfile.TemporaryDirectory(prefix="cross-folovo-") as tmp:
            path = Path(tmp) / "content-artifact.json"
            path.write_text(json.dumps(_content_artifact(), ensure_ascii=False),
                            encoding="utf-8")
            code = (
                "import json, sys\n"
                "from core.domains.campaigns.content_artifact import accept_folovo_artifact\n"
                "artifact = json.load(open(sys.argv[1], encoding='utf-8'))\n"
                "print(json.dumps(accept_folovo_artifact(artifact), ensure_ascii=False))\n"
            )
            done = _run(FAMILY / "Growovo/代码仓库/Growovo", code,
                        env={"PYTHONPATH": "."}, args=[path])
            self.assertEqual(0, done.returncode, done.stderr)
            accepted = json.loads(done.stdout)
            self.assertEqual("wechat", accepted["platform"])
            self.assertEqual("CROSS-ART-001", accepted["artifact_id"])
            self.assertEqual("roy", accepted["approval"]["actor"])
            self.assertTrue(accepted["content"].startswith("# 已批准稿件"))

            artifact = _content_artifact()
            artifact["approval"] = {}
            path.write_text(json.dumps(artifact, ensure_ascii=False), encoding="utf-8")
            rejected = _run(FAMILY / "Growovo/代码仓库/Growovo", code,
                            env={"PYTHONPATH": "."}, args=[path])
            self.assertNotEqual(0, rejected.returncode)
            self.assertIn("approval", rejected.stderr)

    def test_folovo_signed_storyboard_reaches_vidovo(self):
        with tempfile.TemporaryDirectory(prefix="cross-storyboard-") as tmp:
            storyboard = Path(tmp) / "storyboard.json"
            secret = Path(tmp) / "approval-secret"
            secret.write_bytes(APPROVAL_SECRET.encode("utf-8") + b"\n")
            producer = (
                "import json, sys\n"
                "from folovo import approval\n"
                "from folovo.contracts import export_storyboard_handoff\n"
                "text = '# 已批准稿件'\n"
                "review = {'id': 'review-cross-1', 'verdict': 'PASS',\n"
                "          'content_sha256': 'sha256:' + __import__('hashlib').sha256(text.encode()).hexdigest()}\n"
                "token = approval.issue_confirmation('project-cross', 'draft-cross', review, 'roy')\n"
                "doc = export_storyboard_handoff(\n"
                "    project_id='project-cross', draft_id='draft-cross', draft_text=text,\n"
                "    title='跨产品分镜', shots=[{'description': '开场', 'sources': ['https://example.com/a']}],\n"
                "    confirmation_token=token, review=review, actor='roy', out_path=sys.argv[1])\n"
                "print(json.dumps(doc, ensure_ascii=False))\n"
            )
            done = _run(FAMILY / "Folovo", producer,
                        env={"PYTHONPATH": str(ROOT),
                             "FOLOVO_APPROVAL_SECRET": str(secret)},
                        args=[storyboard])
            self.assertEqual(0, done.returncode, done.stderr)

            consumer = (
                "import json, os, sys\n"
                "from agent360.storyboard import load_storyboard, shot_payloads\n"
                "document = load_storyboard(sys.argv[1])\n"
                "print(json.dumps({'shots': shot_payloads(document),"
                " 'actor': document['approval']['actor'],"
                " 'review_id': document['approval']['review_id']}, ensure_ascii=False))\n"
            )
            vidovo = _run(FAMILY / "Vidovo/360-agent", consumer,
                          env={"PYTHONPATH": "src:../uep/src",
                               "FOLOVO_APPROVAL_SECRET": str(secret)},
                          args=[storyboard])
            self.assertEqual(0, vidovo.returncode, vidovo.stderr)
            payload = json.loads(vidovo.stdout)
            self.assertEqual(1, len(payload["shots"]))
            self.assertEqual("roy", payload["actor"])
            self.assertEqual("review-cross-1", payload["review_id"])

            document = json.loads(storyboard.read_text(encoding="utf-8"))
            document["approval"]["content_sha256"] = "sha256:" + "0" * 64
            storyboard.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
            tampered = _run(FAMILY / "Vidovo/360-agent", consumer,
                            env={"PYTHONPATH": "src:../uep/src",
                                 "FOLOVO_APPROVAL_SECRET": str(secret)},
                            args=[storyboard])
            self.assertNotEqual(0, tampered.returncode)

    def test_folovo_result_receipt_reaches_a_verovo_observation(self):
        with tempfile.TemporaryDirectory(prefix="cross-receipt-") as tmp:
            receipt_path = Path(tmp) / "receipt.json"
            producer = (
                "import json, sys\n"
                "from folovo.contracts import export_c01_bundle\n"
                "bundle = export_c01_bundle(task_id='cross-1', project_id='p1',\n"
                "                           status='partial', evidence_refs=[],\n"
                "                           authorization_ref='auth-cross')\n"
                "json.dump(bundle['result_receipt'], open(sys.argv[1], 'w', encoding='utf-8'),"
                " ensure_ascii=False)\n"
            )
            done = _run(FAMILY / "Folovo", producer,
                        env={"PYTHONPATH": str(ROOT)}, args=[receipt_path])
            self.assertEqual(0, done.returncode, done.stderr)

            consumer = (
                "import json, sys\n"
                "from verovo_healthcheck.ovo_telemetry_adapter import from_result_receipt\n"
                "row = json.load(open(sys.argv[1], encoding='utf-8'))\n"
                "print(json.dumps(from_result_receipt(row), ensure_ascii=False))\n"
            )
            verovo = _run(FAMILY / "Verovo/代码仓库/healthcheck", consumer,
                          env={"PYTHONPATH": "."}, args=[receipt_path])
            self.assertEqual(0, verovo.returncode, verovo.stderr)
            observed = json.loads(verovo.stdout)
            self.assertEqual("outcome_candidate", observed["candidate_kind"])
            self.assertEqual("folovo", observed["external_ids"]["origin_product"])
            self.assertEqual("cross-1", observed["task_id"])
            self.assertTrue(observed["source_record_id"].startswith("rr-folovo-"))

            sys.path.insert(0, str(ROOT))
            from ovo_acceptance import model

            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            self.assertEqual([], model.validate_document(receipt))


if __name__ == "__main__":
    unittest.main()
