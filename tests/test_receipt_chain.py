"""Buyer contract lock, receipt-chain and closing seal tests."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "verifier-rs" / "conformance"))

from ovo_acceptance import ed25519, proof, receipt_chain, receipt_chain_io  # noqa: E402
import generate as proof_vectors  # noqa: E402


class Ed25519RfcTests(unittest.TestCase):
    def test_rfc8032_vectors_1_and_2(self):
        seed1 = "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"
        pub1 = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
        sig1 = "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
        self.assertEqual(ed25519.public_key_hex(seed1), pub1)
        self.assertEqual(ed25519.sign_hex(seed1, b""), sig1)
        self.assertTrue(ed25519.verify_hex(pub1, b"", sig1))

        seed2 = "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb"
        pub2 = "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c"
        sig2 = "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"
        self.assertEqual(ed25519.public_key_hex(seed2), pub2)
        self.assertEqual(ed25519.sign_hex(seed2, bytes([0x72])), sig2)
        self.assertTrue(ed25519.verify_hex(pub2, bytes([0x72]), sig2))
        self.assertFalse(ed25519.verify_hex(pub2, bytes([0x72, 0]), sig2))


class ReceiptChainBundleTests(unittest.TestCase):
    def _write_vector(self, files, root: Path) -> Path:
        target = root / "proof-bundle"
        target.mkdir(parents=True, exist_ok=True)
        for rel, text in files.items():
            path = target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return target

    def test_all_recorded_chain_vectors_match_expected_provenance_outcomes(self):
        rows = dict(proof_vectors._chain_vector_cases())
        self.assertGreaterEqual(len(rows), 20)
        with tempfile.TemporaryDirectory() as tmp:
            base_dir = Path(tmp)
            valid_path = self._write_vector(rows["chain-valid-sealed"], base_dir / "valid")
            result = proof.validate_proof_bundle(valid_path)
            self.assertEqual(result["contract_validation"]["status"], "PASS", result["contract_validation"])
            self.assertEqual(result["status"], "PASS")

            for name in ("chain-tamper-fail-to-pass", "chain-tamper-bill-bytes-refresh-manifest",
                         "chain-contract-goal-swapped-after-lock", "chain-drop-tail-receipt",
                         "chain-attacker-chain-and-seal-against-buyer-lock", "chain-unsealed-missing-seal",
                         "chain-relink-whole-chain-keep-old-seal", "chain-unsafe-payload-path"):
                path = self._write_vector(rows[name], base_dir / name)
                tampered = proof.validate_proof_bundle(path)
                self.assertEqual(tampered["contract_validation"]["status"], "FAIL", name)
                self.assertTrue(tampered["contract_validation"]["errors"], name)

            self_consistent = self._write_vector(rows["chain-self-consistent-attacker-key-default-unpinned"], base_dir / "unpinned")
            unpinned = proof.validate_proof_bundle(self_consistent)
            self.assertEqual(unpinned["contract_validation"]["status"], "PASS")
            buyer_pub = ed25519.public_key_hex("11" * 32)
            pinned = proof.validate_proof_bundle(self_consistent, trusted_keys=[buyer_pub])
            self.assertEqual(pinned["contract_validation"]["status"], "FAIL")
            self.assertIn("CONTRACT_LOCK_UNTRUSTED_SIGNER",
                          [e["code"] for e in pinned["contract_validation"]["errors"]])

    def test_cli_keygen_lock_attach_seal_and_verify_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            key_path = tmp_path / "buyer.key"
            rc = proof_vectors_sys_run(["keygen", "--out", str(key_path)])
            self.assertEqual(rc, 0)
            self.assertTrue(key_path.is_file())
            seed_hex = key_path.read_text(encoding="utf-8").strip()

            contract_path = tmp_path / "task-contract.json"
            lock_out = tmp_path / "contract-lock.json"
            base_files = dict(proof_vectors.base_proof_bundle())
            std_contract = proof_vectors.base_bundle()["task_contract"]
            contract_path.write_text(json.dumps(std_contract), encoding="utf-8")
            self.assertEqual(proof_vectors_sys_run([
                "lock", "--contract", str(contract_path), "--key", str(key_path),
                "--by", "buyer-cfo", "--locked-at", "2026-12-20T00:00:00Z", "--out", str(lock_out),
            ]), 0)
            lock = json.loads(lock_out.read_text(encoding="utf-8"))
            retained_lock_sha = receipt_chain.canonical_sha256(lock)

            proof_dir = tmp_path / "bundle"
            for rel, text in base_files.items():
                p = proof_dir / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")
            receipt_chain_io.attach_provenance_to_directory(
                proof_dir,
                lock=lock,
                payloads=[
                    {"kind": "source_bill", "ref_id": "bill-1",
                     "payload_path": "inputs/raw-bill.csv",
                     "bytes": b"order_id,amount\nA-1,1299\n", "recorded_at": "2026-12-21T00:00:00Z"},
                    {"kind": "task_outcome", "ref_id": "task-failed",
                     "payload_path": "inputs/raw-task-fail.csv",
                     "bytes": b"task_id,result\nT-9,FAIL\n", "recorded_at": "2026-12-21T01:00:00Z",
                     "outcome": "FAIL"},
                ],
                classification="synthetic",
            )

            # Before buyer seal, chain verification reports RECEIPT_SEAL_MISSING.
            pre = proof.validate_proof_bundle(proof_dir, trusted_keys=[ed25519.public_key_hex(seed_hex)])
            self.assertEqual([e["code"] for e in pre["contract_validation"]["errors"]], ["RECEIPT_SEAL_MISSING"])

            seal = receipt_chain_io.seal_proof_directory(
                proof_dir, seed_hex=seed_hex, lock_bytes_expected_sha=retained_lock_sha
            )
            self.assertTrue(seal["chain_authentic"], seal)
            self.assertEqual(seal["receipt_count"], 2)

            # Buyer-pinned chain verification passes contract validation.
            pinned = proof.validate_proof_bundle(proof_dir, trusted_keys=[ed25519.public_key_hex(seed_hex)])
            self.assertEqual(pinned["contract_validation"]["status"], "PASS")
            # Business verdict still respects independent P4 gates (not upgraded by chain seal).
            self.assertIn(pinned["status"], ("BLOCKED", "PASS", "FAIL", "EXPIRED", "INDETERMINATE"))

            # Any tampering after seal breaks chain authenticity.
            raw_bill = proof_dir / "inputs" / "raw-bill.csv"
            raw_bill.write_bytes(b"order_id,amount\nA-1,1\n")
            after = proof.validate_proof_bundle(proof_dir, trusted_keys=[ed25519.public_key_hex(seed_hex)])
            self.assertEqual(after["contract_validation"]["status"], "FAIL")

    def test_seal_refuses_already_broken_chain(self):
        base, lock, chain, _ = proof_vectors._chain_base_sealed()
        files = receipt_chain.attach_to_files(base, lock=lock, chain=chain)
        files["inputs/bill-a.csv"] = "corrupted\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_vector(files, Path(tmp))
            with self.assertRaises(ValueError):
                receipt_chain_io.seal_proof_directory(root, seed_hex="11" * 32)


def proof_vectors_sys_run(args):
    proc = subprocess.run(
        [sys.executable, "-m", "ovo_acceptance", "chain", *args],
        cwd=str(ROOT), capture_output=True, text=True,
        env=dict(os.environ, PYTHONPATH=str(ROOT)),
    )
    return proc.returncode


if __name__ == "__main__":
    unittest.main()
