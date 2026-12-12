from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from ovo_acceptance import adapters, model, proof  # noqa: E402
from test_acceptance import CONTRACT_ID, T, _valid_bundle  # noqa: E402


def build_proof_bundle(root: Path) -> Path:
    bundle = _valid_bundle()
    (root / "bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    (root / "contract.json").write_text(
        json.dumps(bundle["task_contract"]), encoding="utf-8")
    (root / "trace.jsonl").write_text(
        "".join(json.dumps(step) + "\n"
                for step in bundle["execution_trace"]["steps"]),
        encoding="utf-8")
    artifact = root / "artifacts" / "brief.md"
    artifact.parent.mkdir()
    artifact.write_text("decision brief\n", encoding="utf-8")
    artifact_hash = "sha256:" + hashlib.sha256(artifact.read_bytes()).hexdigest()
    (root / "proof.json").write_text(json.dumps({
        "schema": proof.PROOF_SCHEMA,
        "proof_id": "proof-adapter-001",
        "contract_id": CONTRACT_ID,
        "product": "askovo",
        "generated_at": T,
        "environment": {"product_version": "2.22.1", "runtime": "Python 3.9"},
        "artifacts": [{
            "artifact_id": "brief",
            "path": "artifacts/brief.md",
            "sha256": artifact_hash,
            "classification": "synthetic",
        }],
        "replay": {
            "manifest": "replay/manifest.json",
            "status": "AVAILABLE",
            "missing": [],
        },
        "limitations": ["synthetic example"],
    }), encoding="utf-8")
    replay = root / "replay" / "manifest.json"
    replay.parent.mkdir()
    replay.write_text(json.dumps({
        "schema": proof.REPLAY_SCHEMA,
        "contract_id": CONTRACT_ID,
        "status": "AVAILABLE",
        "commands": [{"name": "validate", "argv": ["python3", "-m",
                                                   "ovo_acceptance", "bundle",
                                                   "bundle.json"]}],
        "inputs": [{"ref": "bundle.json", "sha256": "sha256:" + "b" * 64}],
        "missing": [],
    }), encoding="utf-8")
    (root / "checks.json").write_text(json.dumps({
        "schema": proof.CHECKS_SCHEMA,
        "contract_id": CONTRACT_ID,
        "checks": [{
            "check_id": "c1",
            "level": "P1",
            "status": "PASS",
            "claim": "the brief exists and is readable",
            "checker": {
                "name": "test",
                "version": "1",
                "independence": proof.EXECUTOR_OBSERVED,
            },
            "evidence_refs": ["e1"],
            "scope": "artifact",
            "reason": "",
        }],
    }), encoding="utf-8")
    return root


class AdapterTests(unittest.TestCase):
    def test_receipt_from_proof_bundle_is_observed_not_business(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "bundle"
            root.mkdir()
            build_proof_bundle(root)
            for name in ("bundle.json", "contract.json", "trace.jsonl",
                         "proof.json", "checks.json"):
                self.assertTrue((root / name).is_file(), name)
            receipt = adapters.receipt_from_proof_bundle(root, reviewed_by="demo")
        self.assertEqual([], model.validate_document(receipt))
        self.assertEqual("askovo", receipt["origin_product"])
        self.assertEqual(CONTRACT_ID, receipt["task_id"])
        self.assertEqual("observed", receipt["verification_state"])
        self.assertEqual("not_claimed", receipt["causality"])
        self.assertTrue(receipt["source_hash"].startswith("sha256:"))
        self.assertEqual("demo", receipt["human_review"]["reviewed_by"])

    def test_every_product_has_a_valid_capability(self) -> None:
        for product, side_effect in (("askovo", "read_external"),
                                     ("growovo", "write_external"),
                                     ("verovo", "none"),
                                     ("folovo", "none"),
                                     ("vidovo", "none")):
            descriptor = adapters.capability_descriptor(product)
            self.assertEqual([], model.validate_document(descriptor))
            self.assertEqual(side_effect, descriptor["side_effect_level"])

    def test_five_product_proof_receipt_and_task_result_conformance(self) -> None:
        for product in ("askovo", "growovo", "verovo", "folovo", "vidovo"):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "bundle"
                root.mkdir()
                build_proof_bundle(root)
                proof_path = root / "proof.json"
                doc = json.loads(proof_path.read_text(encoding="utf-8"))
                doc["product"] = product
                proof_path.write_text(json.dumps(doc), encoding="utf-8")
                receipt = adapters.receipt_from_proof_bundle(root, reviewed_by="conformance")
                self.assertEqual([], model.validate_document(receipt), product)
                self.assertEqual(product, receipt["origin_product"])
                self.assertEqual("observed", receipt["verification_state"])
                task_result = {
                    "schema": "ovo.task-result/1",
                    "product": product,
                    "task_id": "%s-conformance-001" % product,
                    "status": "completed",
                    "completed": ["%s conformance projection" % product],
                    "observations": ["proof bundle validated"],
                    "evidence_refs": ["artifacts/brief.md"],
                    "missing_conditions": [],
                    "next_actions": [],
                    "user_decision_required": False,
                    "resume_ref": "%s:task:%s-conformance-001" % (product, product),
                }
                self.assertEqual([], model.validate_document(task_result, "task_result"), product)

    def test_cli_writes_receipt_and_capability(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "bundle"
            root.mkdir()
            build_proof_bundle(root)
            receipt_out = Path(directory) / "receipt.json"
            capability_out = Path(directory) / "capability.json"
            receipt = subprocess.run(
                [sys.executable, "-m", "ovo_acceptance", "adapter",
                 "--proof", str(root), "--out", str(receipt_out), "--by", "demo"],
                cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(0, receipt.returncode, receipt.stderr + receipt.stdout)
            capability = subprocess.run(
                [sys.executable, "-m", "ovo_acceptance", "adapter",
                 "--product", "growovo", "--out", str(capability_out)],
                cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(0, capability.returncode,
                             capability.stderr + capability.stdout)
            self.assertEqual([], model.validate_document(json.loads(
                receipt_out.read_text(encoding="utf-8"))))
            self.assertEqual([], model.validate_document(json.loads(
                capability_out.read_text(encoding="utf-8"))))

    def test_real_cross_product_c01_adapters_and_handoff_chains(self) -> None:
        """Invoke actual product contract adapters across the family (not synthetic dicts)."""
        import importlib.util

        family = ROOT.parent

        def _load_mod(mod_name: str, file_path: Path, extra_paths: list[Path]):
            added = []
            for p in extra_paths:
                s = str(p)
                if s not in sys.path:
                    sys.path.insert(0, s)
                    added.append(s)
            try:
                spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
            finally:
                for s in added:
                    if s in sys.path:
                        sys.path.remove(s)

        # 1) Askovo real C-01 bundle
        askovo_path = family / "Askovo/skills/askovo/scripts/contracts.py"
        if askovo_path.is_file():
            ask_mod = _load_mod("_conformance_askovo_contracts", askovo_path, [])
            res = adapters.verify_product_c01_bundle(
                ask_mod.export_c01_bundle(task_id="ask-c01", study_id="s-01")
            )
            self.assertTrue(res["ok"], res["errors"])

        # 2) Growovo real C-01 bundle
        grow_path = family / "Growovo/代码仓库/Growovo/core/domains/business/contracts.py"
        if grow_path.is_file():
            grow_mod = _load_mod("_conformance_growovo_contracts", grow_path, [])
            res = adapters.verify_product_c01_bundle(
                grow_mod.export_c01_bundle(task_id="grow-c01", campaign="camp-01", authorization_ref="auth-1")
            )
            self.assertTrue(res["ok"], res["errors"])

        # 3) Verovo real C-01 bundle
        verovo_root = family / "Verovo/代码仓库/healthcheck"
        if (verovo_root / "verovo_healthcheck/contracts.py").is_file():
            sys.path.insert(0, str(verovo_root))
            try:
                from verovo_healthcheck import contracts as verovo_contracts
                res = adapters.verify_product_c01_bundle(
                    verovo_contracts.export_c01_bundle(task_id="ver-c01", period="2026-12")
                )
                self.assertTrue(res["ok"], res["errors"])
            finally:
                if str(verovo_root) in sys.path:
                    sys.path.remove(str(verovo_root))

        # 4) Folovo real C-01 bundle + Proof Bundle + Askovo->Folovo + Folovo->Vidovo handoff
        folovo_root = family / "Folovo"
        if (folovo_root / "folovo/contracts.py").is_file():
            sys.path.insert(0, str(folovo_root))
            try:
                from folovo import approval as folovo_approval
                from folovo import contracts as folovo_contracts

                with tempfile.TemporaryDirectory() as tmp:
                    ev = Path(tmp) / "draft.md"
                    ev.write_text("# Claim\n\nEvidence.\n", encoding="utf-8")
                    res = adapters.verify_product_c01_bundle(
                        folovo_contracts.export_c01_bundle(
                            task_id="fol-c01",
                            project_id="p-01",
                            status="completed",
                            evidence_refs=[str(ev)],
                            artifact_path=ev,
                            authorization_ref="auth-folovo-1",
                        ),
                        evidence_root=tmp,
                    )
                    self.assertTrue(res["ok"], res["errors"])

                    pdir = folovo_contracts.export_proof_bundle(
                        Path(tmp) / "folovo-proof", project_id="p-01", draft_text="# Claim\n\nEvidence.\n"
                    )
                    pv = proof.validate_proof_bundle(pdir)
                    self.assertEqual([], pv["errors"], pv)
                    rr = adapters.receipt_from_proof_bundle(pdir, reviewed_by="conformance")
                    self.assertEqual("folovo", rr["origin_product"])

                # Askovo -> Folovo reasoning import
                seed = folovo_contracts.import_askovo_reasoning({
                    "study_id": "st-1",
                    "nodes": {n: f"val-{n}" for n in folovo_contracts.SEVEN_NODES},
                    "evidence_refs": ["E01"],
                })
                self.assertEqual("askovo", seed["origin_product"])

                # Folovo -> Vidovo storyboard handoff MUST reject bare actor/review_id
                shots = [{
                    "description": "Opening shot",
                    "sources": [{"ref": "E01", "url": "https://example.org", "title": "Source"}],
                }]
                with self.assertRaises(ValueError):
                    folovo_contracts.export_storyboard_handoff(
                        project_id="p-01", draft_id="D1", draft_text="approved draft",
                        title="Handoff", shots=shots, actor="roy", review_id="R-1",
                    )

                # Signed confirmation token -> Folovo export -> Vidovo real HMAC validation
                review = {
                    "id": "R-1",
                    "content_sha256": folovo_contracts._sha256_text("approved draft"),
                    "verdict": "PASS",
                }
                token = folovo_approval.issue_confirmation("p-01", "D1", review, "roy")
                handoff = folovo_contracts.export_storyboard_handoff(
                    project_id="p-01", draft_id="D1", draft_text="approved draft",
                    title="Handoff", shots=shots, confirmation_token=token, review=review,
                )
                self.assertEqual("ovo.storyboard-handoff/1", handoff["schema"])
                sb_schema = json.loads((ROOT / "contracts" / "storyboard-handoff.schema.json").read_text(encoding="utf-8"))
                self.assertEqual([], model.validate_instance(handoff, sb_schema))
                vidovo_sb = family / "Vidovo/360-agent/src/agent360/storyboard.py"
                if vidovo_sb.is_file():
                    sb_mod = _load_mod("_conformance_vidovo_storyboard", vidovo_sb, [])
                    sb_mod.validate_storyboard(handoff)
                    forged = json.loads(json.dumps(handoff))
                    forged["approval"].pop("confirmation_token", None)
                    with self.assertRaises(ValueError):
                        sb_mod.validate_storyboard(forged)
            finally:
                if str(folovo_root) in sys.path:
                    sys.path.remove(str(folovo_root))


if __name__ == "__main__":
    unittest.main()
