"""Directory-level provenance builders, buyer sealing and `chain` CLI."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import ed25519
from .receipt_chain import (
    CHAIN_REL,
    LOCK_REL,
    append_receipt,
    canonical_sha256,
    check_bundle_directory,
    new_receipt_chain,
    seal_chain,
    sha256_digest,
)


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def _safe_target(root: Path, rel: str) -> Path:
    if not isinstance(rel, str) or not rel.strip():
        raise ValueError("path must be a non-empty relative string")
    candidate = Path(rel)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError("path must stay inside the proof bundle")
    root_resolved = root.resolve()
    target = (root / rel).resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise ValueError("path must stay inside the proof bundle")
    return target


def _load_json_object(path: Path, label: str) -> Dict[str, Any]:
    if not path.is_file():
        raise ValueError("missing %s: %s" % (label, path.name))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("%s is not valid JSON: %s" % (label, path.name)) from exc
    if not isinstance(data, dict):
        raise ValueError("%s must be a JSON object" % label)
    return data


def _refresh_proof_artifact_entries(
    proof_path: Path,
    *,
    chain: Dict[str, Any],
    lock: Dict[str, Any],
    classification: str,
) -> None:
    proof_doc = _load_json_object(proof_path, "proof.json")
    artifacts = proof_doc.get("artifacts")
    if not isinstance(artifacts, list):
        raise ValueError("proof.artifacts must be a list")
    proof_dir = proof_path.parent
    managed = {LOCK_REL, CHAIN_REL}
    for item in artifacts:
        if isinstance(item, dict) and item.get("path") in managed:
            item["sha256"] = sha256_digest(_safe_target(proof_dir, str(item["path"])).read_bytes())

    listed = {item.get("path") for item in artifacts if isinstance(item, dict)}
    listed_ids = {item.get("artifact_id") for item in artifacts if isinstance(item, dict)}
    for rel in sorted(managed):
        if rel not in listed:
            entry_id = "buyer-contract-lock" if rel == LOCK_REL else "receipt-chain"
            while entry_id in listed_ids:
                entry_id += "-x"
            listed_ids.add(entry_id)
            artifacts.append({
                "artifact_id": entry_id,
                "path": rel,
                "sha256": sha256_digest(_safe_target(proof_dir, rel).read_bytes()),
                "classification": classification,
            })
    for row in chain.get("receipts") or []:
        rel = row.get("payload_path") if isinstance(row, dict) else None
        if isinstance(rel, str) and rel not in listed:
            target = _safe_target(proof_dir, rel)
            if target.is_file():
                listed.add(rel)
                entry_id = "chain-payload-" + hashlib_sha256_hex(rel)[:16]
                while entry_id in listed_ids:
                    entry_id += "x"
                listed_ids.add(entry_id)
                artifacts.append({
                    "artifact_id": entry_id,
                    "path": rel,
                    "sha256": sha256_digest(target.read_bytes()),
                    "classification": classification,
                })
    proof_path.write_text(_json_text(proof_doc), encoding="utf-8")


def hashlib_sha256_hex(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def attach_provenance_to_directory(
    bundle_dir: str | Path,
    *,
    lock: Dict[str, Any],
    payloads: List[Dict[str, Any]],
    classification: str = "private",
) -> Dict[str, Any]:
    """Attach buyer lock and an unsealed hash chain to a bundle directory on disk.

    Each payload spec needs ``kind``, ``ref_id``, ``payload_path`` and either
    ``bytes`` (written into the bundle) or an existing bundled file at
    ``payload_path``; optional ``recorded_at`` and ``outcome``. Raw source files
    are embedded so offline and browser WASM verification can hash the exact
    supplier bill bytes without external period paths.
    """
    root = Path(bundle_dir)
    if classification not in ("synthetic", "public-redacted", "private"):
        raise ValueError("classification must be synthetic, public-redacted or private")
    lock_target = _safe_target(root, LOCK_REL)
    chain_target = _safe_target(root, CHAIN_REL)
    lock_target.parent.mkdir(parents=True, exist_ok=True)
    lock_target.write_text(_json_text(lock), encoding="utf-8")

    chain = new_receipt_chain(lock)
    for spec in payloads:
        rel = str(spec["payload_path"])
        target = _safe_target(root, rel)
        raw = spec.get("bytes")
        if raw is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bytes(raw))
        raw_bytes = target.read_bytes()
        chain = append_receipt(
            chain,
            kind=str(spec.get("kind") or "source_bill"),
            ref_id=str(spec.get("ref_id") or rel),
            payload_path=rel,
            payload_sha256=sha256_digest(raw_bytes),
            recorded_at=str(spec.get("recorded_at") or ""),
            outcome=str(spec.get("outcome") or ""),
        )
    chain_target.write_text(_json_text(chain), encoding="utf-8")
    _refresh_proof_artifact_entries(
        root / "proof.json", chain=chain, lock=lock, classification=classification
    )
    return chain


def verify_proof_directory(
    proof_dir: str | Path, trusted_keys: Optional[List[str]] = None
) -> Dict[str, Any]:
    from .proof import validate_proof_bundle

    return validate_proof_bundle(Path(proof_dir), trusted_keys=trusted_keys)


def seal_proof_directory(
    proof_dir: str | Path,
    *,
    seed_hex: str,
    lock_bytes_expected_sha: Optional[str] = None,
) -> Dict[str, Any]:
    """Buyer-local closing seal: verify chain integrity, then sign with buyer key.

    Refuses to sign unless the only remaining finding before sealing is
    ``RECEIPT_SEAL_MISSING`` (or the chain is already validly sealed by the same
    buyer key) and ``contract_validation`` errors are empty once sealed.
    """
    from .receipt_chain import evaluate_chain_provenance

    root = Path(proof_dir).resolve()
    buyer_pub = ed25519.public_key_hex(seed_hex)
    contract = _load_json_object(_safe_target(root, "contract.json"), "contract.json")
    bundle_doc = _load_json_object(_safe_target(root, "bundle.json"), "bundle.json")
    lock_path = _safe_target(root, LOCK_REL)
    chain_path = _safe_target(root, CHAIN_REL)
    lock = _load_json_object(lock_path, "contract-lock.json")
    chain = _load_json_object(chain_path, "receipt-chain.json")
    if lock_bytes_expected_sha is not None and canonical_sha256(lock) != lock_bytes_expected_sha:
        raise ValueError("contract-lock.json does not match buyer-retained lock digest")

    def exists_rel(rel: str) -> bool:
        try:
            return _safe_target(root, rel).is_file()
        except ValueError:
            return False

    def read_rel(rel: str) -> Optional[bytes]:
        try:
            target = _safe_target(root, rel)
            return target.read_bytes() if target.is_file() else None
        except (ValueError, OSError):
            return None

    def resolve_rel(value: Any):
        try:
            _safe_target(root, str(value) if value is not None else "")
        except ValueError as exc:
            return None, str(exc)
        return str(value), None

    pre_errors = evaluate_chain_provenance(
        exists_fn=exists_rel,
        read_fn=read_rel,
        resolve_fn=resolve_rel,
        contract_doc=contract,
        bundle_doc=bundle_doc,
        proof_doc=_load_json_object(_safe_target(root, "proof.json"), "proof.json"),
        trusted_keys=[buyer_pub],
    )
    unexpected = [row for row in pre_errors if row["code"] != "RECEIPT_SEAL_MISSING"]
    if unexpected:
        codes = sorted({row["code"] for row in unexpected})
        raise ValueError("refusing to seal broken chain (%s)" % ", ".join(codes))

    sealed = seal_chain(chain, seed_hex=seed_hex)
    chain_path.write_text(_json_text(sealed), encoding="utf-8")
    _refresh_proof_artifact_entries(
        root / "proof.json", chain=sealed, lock=lock, classification="private"
    )
    result = verify_proof_directory(root, trusted_keys=[buyer_pub])
    return {
        "status": "sealed" if result["contract_validation"]["status"] == "PASS" else "sealed_with_errors",
        "contract_validation": result["contract_validation"]["status"],
        "chain_authentic": result["contract_validation"]["status"] == "PASS",
        "business_verdict": result.get("business_verdict"),
        "proof_status": result.get("status"),
        "lock_sha256": canonical_sha256(lock),
        "receipt_count": len(sealed["receipts"]),
        "signer_public_key": buyer_pub,
        "errors": result["contract_validation"]["errors"],
    }


def _read_seed_file(path: str) -> str:
    text = Path(path).read_text(encoding="utf-8").strip()
    if len(text) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in text):
        raise ValueError("key file must contain 64 hex characters of an Ed25519 seed")
    return text.lower()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="ovo-lab chain", description="Buyer contract lock and receipt-chain tools")
    sub = parser.add_subparsers(dest="action", required=True)

    p_key = sub.add_parser("keygen", help="generate an Ed25519 buyer key file (mode 0600)")
    p_key.add_argument("--out", required=True)
    p_key.add_argument("--force", action="store_true")

    p_lock = sub.add_parser("lock", help="buyer signs task-contract.json into contract-lock.json")
    p_lock.add_argument("--contract", required=True)
    p_lock.add_argument("--key", required=True)
    p_lock.add_argument("--by", required=True)
    p_lock.add_argument("--locked-at", default="")
    p_lock.add_argument("--valid-until", default="")
    p_lock.add_argument("--terms", default=None, help="optional JSON object of locked commercial terms")
    p_lock.add_argument("--out", required=True)

    p_seal = sub.add_parser("seal", help="buyer verifies and seals a proof directory chain locally")
    p_seal.add_argument("proof_dir")
    p_seal.add_argument("--key", required=True)
    p_seal.add_argument("--expect-lock-sha256", default=None, help="canonical lock digest retained by buyer")

    p_stamp = sub.add_parser("stamp", help="request RFC 3161 timestamp over buyer-sealed chain seal (network)")
    p_stamp.add_argument("proof_dir")
    p_stamp.add_argument("--tsa-url", required=True, help="RFC 3161 TSA endpoint URL (http/https)")
    p_stamp.add_argument("--timeout", type=float, default=30.0)
    p_stamp.add_argument("--force", action="store_true", help="replace an already-valid TSA token")

    p_verify = sub.add_parser("verify", help="verify proof bundle with optional trusted buyer public keys")
    p_verify.add_argument("proof_dir")
    p_verify.add_argument("--trusted-key", action="append", default=None)
    p_verify.add_argument("--business", action="store_true", help="also require overall proof status PASS for exit 0")
    p_verify.add_argument("--require-tsa", action="store_true", help="fail unless receipt-chain.tsr exists and verifies")
    p_verify.add_argument("--tsa-cert-sha256", action="append", default=None,
                          help="buyer-pinned TSA signing certificate SHA-256 hex (repeatable)")

    args = parser.parse_args(list(argv) if argv is not None else sys.argv[1:])
    from .proof import validate_proof_bundle

    try:
        if args.action == "keygen":
            out = Path(args.out).expanduser()
            if out.exists() and not args.force:
                print("error: key file exists; pass --force to replace", file=sys.stderr)
                return 2
            out.parent.mkdir(parents=True, exist_ok=True)
            seed_hex = ed25519.generate_seed_hex()
            out.write_text(seed_hex + "\n", encoding="utf-8")
            try:
                os.chmod(str(out), 0o600)
            except OSError:
                pass
            print(json.dumps({
                "schema_status": "ok",
                "private_key_file": str(out),
                "signer_public_key": ed25519.public_key_hex(seed_hex),
            }, ensure_ascii=False, indent=2))
            return 0

        if args.action == "lock":
            seed_hex = _read_seed_file(args.key)
            contract = _load_json_object(Path(args.contract), "contract")
            terms = json.loads(args.terms) if args.terms else None
            if terms is not None and not isinstance(terms, dict):
                raise ValueError("--terms must be a JSON object")
            locked_at = args.locked_at or datetime.now(timezone.utc).isoformat()
            from .receipt_chain import create_contract_lock
            lock = create_contract_lock(
                contract, seed_hex=seed_hex, locked_by=args.by, locked_at=locked_at,
                valid_until=args.valid_until, terms=terms,
            )
            out = Path(args.out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(_json_text(lock), encoding="utf-8")
            print(json.dumps({
                "status": "locked",
                "out": str(out),
                "contract_sha256": lock["contract_sha256"],
                "lock_sha256": canonical_sha256(lock),
                "signer_public_key": lock["signer_public_key"],
            }, ensure_ascii=False, indent=2))
            return 0

        if args.action == "seal":
            result = seal_proof_directory(
                args.proof_dir, seed_hex=_read_seed_file(args.key),
                lock_bytes_expected_sha=args.expect_lock_sha256 or None,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["chain_authentic"] else 1

        if args.action == "stamp":
            from .rfc3161 import stamp_sealed_chain_dir
            stamped = stamp_sealed_chain_dir(
                args.proof_dir, tsa_url=args.tsa_url, timeout=args.timeout, force=args.force,
            )
            print(json.dumps(stamped, ensure_ascii=False, indent=2))
            return 0

        from .rfc3161 import verify_sealed_chain_tsa
        result = validate_proof_bundle(Path(args.proof_dir), trusted_keys=args.trusted_key)
        tsa_report = verify_sealed_chain_tsa(
            args.proof_dir,
            required=bool(args.require_tsa or args.tsa_cert_sha256),
            cert_sha256_pins=args.tsa_cert_sha256 or None,
        )
        result["tsa"] = tsa_report
        print(json.dumps(result, ensure_ascii=False, indent=2))
        contract_ok = result["contract_validation"]["status"] == "PASS" and tsa_report["ok"]
        if args.business:
            return 0 if contract_ok and result.get("status") == "PASS" else 1
        return 0 if contract_ok else 1
    except (ValueError, OSError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
