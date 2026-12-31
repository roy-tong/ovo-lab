"""Buyer-locked contract, hash-chained receipts and closing seal for Proof Bundles.

Optional extension recognised by Python ``ovo_acceptance.proof``, Rust
``ovo-verify-core`` and browser WASM. When either ``artifacts/contract-lock.json``
or ``artifacts/receipt-chain.json`` exists in the bundle, both must exist, be
listed in ``proof.json.artifacts``, carry a valid buyer Ed25519 contract-lock
signature binding ``contract.json``, and contain a buyer-sealed hash chain whose
receipts bind the exact bytes of bundled raw evidence files.

Verification is offline and deterministic: never reads the wall clock, emits no
absolute filesystem paths in its own findings, and uses fixed finding messages.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import ed25519

LOCK_KIND = "contract-lock-v1"
CHAIN_KIND = "receipt-chain-v1"
SEAL_KIND = "chain-seal-v1"
LOCK_REL = "artifacts/contract-lock.json"
CHAIN_REL = "artifacts/receipt-chain.json"

_HEX_DIGITS = frozenset("0123456789abcdef")


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_digest(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def canonical_sha256(value: Any) -> str:
    return sha256_digest(canonical_bytes(value))


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 71
        and value.startswith("sha256:")
        and all(ch in _HEX_DIGITS for ch in value[7:])
    )


def _is_hex(value: Any, length: int) -> bool:
    return isinstance(value, str) and len(value) == length and all(ch in _HEX_DIGITS for ch in value)


def _same(left: Any, right: Any) -> bool:
    return canonical_bytes(left) == canonical_bytes(right)


def _is_count(value: Any, expected: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value == expected and expected >= 0


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _reject_constant(value: str) -> Any:
    raise ValueError("non-finite JSON constant is not allowed: %s" % value)


def _has_surrogate(node: Any) -> bool:
    if isinstance(node, str):
        return any(0xD800 <= ord(ch) <= 0xDFFF for ch in node)
    if isinstance(node, list):
        return any(_has_surrogate(item) for item in node)
    if isinstance(node, dict):
        return any(_has_surrogate(k) or _has_surrogate(v) for k, v in node.items())
    return False


def _parse_json_object(raw: Optional[bytes]) -> Optional[Dict[str, Any]]:
    if raw is None:
        return None
    try:
        parsed = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(parsed, dict) or _has_surrogate(parsed):
        return None
    return parsed


def _lock_signature_body(lock: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in lock.items() if key != "signature"}


def _receipt_hash_body(receipt: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in receipt.items() if key != "receipt_hash"}


def _seal_signature_body(seal: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in seal.items() if key != "signature"}


def create_contract_lock(
    contract: Dict[str, Any],
    *,
    seed_hex: str,
    locked_by: str,
    locked_at: str,
    valid_until: str = "",
    terms: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not isinstance(contract, dict):
        raise ValueError("contract must be a JSON object")
    if not str(locked_by or "").strip():
        raise ValueError("locked_by buyer principal is required")
    body: Dict[str, Any] = {
        "kind": LOCK_KIND,
        "contract_sha256": canonical_sha256(contract),
        "contract": copy.deepcopy(contract),
        "locked_by": str(locked_by),
        "locked_at": str(locked_at or ""),
        "valid_until": str(valid_until or ""),
        "terms": copy.deepcopy(terms) if terms is not None else {},
        "signer_public_key": ed25519.public_key_hex(seed_hex),
    }
    body["signature"] = ed25519.sign_hex(seed_hex, canonical_bytes(body))
    return body


def new_receipt_chain(lock: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(lock, dict) or not _is_sha256(canonical_sha256(lock)):
        raise ValueError("lock must be a contract-lock JSON object")
    return {
        "kind": CHAIN_KIND,
        "lock_sha256": canonical_sha256(lock),
        "receipts": [],
        "seal": None,
    }


def append_receipt(
    chain: Dict[str, Any],
    *,
    kind: str,
    ref_id: str,
    payload_path: str,
    payload_sha256: Optional[str] = None,
    payload_bytes: Optional[bytes] = None,
    recorded_at: str,
    outcome: str = "",
) -> Dict[str, Any]:
    if not isinstance(chain, dict) or chain.get("kind") != CHAIN_KIND:
        raise ValueError("chain must be a receipt-chain-v1 object")
    receipts = list(chain.get("receipts") or [])
    if payload_bytes is not None:
        payload_digest = sha256_digest(payload_bytes)
    else:
        payload_digest = str(payload_sha256 or "")
    if not _is_sha256(payload_digest):
        raise ValueError("payload_sha256 must be sha256:<64 lowercase hex> or pass payload_bytes")
    prev_hash = (
        receipts[-1]["receipt_hash"]
        if receipts and isinstance(receipts[-1], dict) and isinstance(receipts[-1].get("receipt_hash"), str)
        else str(chain.get("lock_sha256") or "")
    )
    row: Dict[str, Any] = {
        "seq": len(receipts) + 1,
        "prev_hash": prev_hash,
        "kind": str(kind),
        "ref_id": str(ref_id),
        "payload_path": str(payload_path),
        "payload_sha256": payload_digest,
        "recorded_at": str(recorded_at or ""),
        "outcome": str(outcome or ""),
    }
    row["receipt_hash"] = canonical_sha256(_receipt_hash_body(row))
    out = copy.deepcopy(chain)
    out["receipts"] = receipts + [row]
    out["seal"] = None
    return out


def seal_chain(chain: Dict[str, Any], *, seed_hex: str) -> Dict[str, Any]:
    if not isinstance(chain, dict) or chain.get("kind") != CHAIN_KIND:
        raise ValueError("chain must be a receipt-chain-v1 object")
    receipts = chain.get("receipts")
    if not isinstance(receipts, list) or not receipts or not isinstance(receipts[-1], dict):
        raise ValueError("receipt chain must contain at least one well-formed receipt before sealing")
    head = receipts[-1].get("receipt_hash")
    if not _is_sha256(head):
        raise ValueError("tail receipt_hash must be sha256:<64 lowercase hex>")
    body: Dict[str, Any] = {
        "kind": SEAL_KIND,
        "lock_sha256": chain.get("lock_sha256"),
        "receipt_count": len(receipts),
        "head_hash": head,
        "signer_public_key": ed25519.public_key_hex(seed_hex),
    }
    body["signature"] = ed25519.sign_hex(seed_hex, canonical_bytes(body))
    out = copy.deepcopy(chain)
    out["seal"] = body
    return out


def evaluate_chain_provenance(
    *,
    exists_fn: Callable[[str], bool],
    read_fn: Callable[[str], Optional[bytes]],
    resolve_fn: Callable[[Any], Tuple[Optional[str], Optional[str]]],
    contract_doc: Any,
    bundle_doc: Any,
    proof_doc: Dict[str, Any],
    trusted_keys: Optional[List[str]] = None,
) -> List[Dict[str, str]]:
    findings: List[Dict[str, str]] = []
    lock_present = exists_fn(LOCK_REL)
    chain_present = exists_fn(CHAIN_REL)
    if not lock_present and not chain_present:
        return findings
    if not chain_present:
        findings.append(_error(
            "RECEIPT_CHAIN_FILE_MISSING", CHAIN_REL,
            "receipt chain file is required when buyer contract lock is present"))
        return findings
    if not lock_present:
        findings.append(_error(
            "CONTRACT_LOCK_FILE_MISSING", LOCK_REL,
            "buyer contract lock file is required when receipt chain is present"))
        return findings

    raw_artifacts = proof_doc.get("artifacts")
    artifact_list = raw_artifacts if isinstance(raw_artifacts, list) else []
    listed_paths = [
        item.get("path") for item in artifact_list
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    ]
    if LOCK_REL not in listed_paths:
        findings.append(_error(
            "CONTRACT_LOCK_NOT_LISTED", "proof.artifacts",
            "contract-lock.json must be listed in proof.artifacts"))
    if CHAIN_REL not in listed_paths:
        findings.append(_error(
            "RECEIPT_CHAIN_NOT_LISTED", "proof.artifacts",
            "receipt-chain.json must be listed in proof.artifacts"))

    lock_doc = _parse_json_object(read_fn(LOCK_REL))
    if lock_doc is None:
        findings.append(_error(
            "CONTRACT_LOCK_INVALID_JSON", LOCK_REL,
            "contract lock must be a UTF-8 JSON object"))

    chain_doc = _parse_json_object(read_fn(CHAIN_REL))
    if chain_doc is None:
        findings.append(_error(
            "RECEIPT_CHAIN_INVALID_JSON", CHAIN_REL,
            "receipt chain must be a UTF-8 JSON object"))

    if lock_doc is None or chain_doc is None:
        return findings

    lock_digest = canonical_sha256(lock_doc)
    expected_contract_sha = canonical_sha256(contract_doc if isinstance(contract_doc, dict) else {})

    if lock_doc.get("kind") != LOCK_KIND:
        findings.append(_error("CONTRACT_LOCK_KIND", "contract_lock.kind", "must be contract-lock-v1"))
    c_sha = lock_doc.get("contract_sha256")
    c_sha_valid = _is_sha256(c_sha)
    if not c_sha_valid:
        findings.append(_error(
            "CONTRACT_LOCK_HASH_FORMAT", "contract_lock.contract_sha256",
            "must be sha256:<64 lowercase hex>"))
    if c_sha_valid and not _same(c_sha, expected_contract_sha):
        findings.append(_error(
            "CONTRACT_LOCK_CONTRACT_MISMATCH", "contract_lock.contract_sha256",
            "locked contract_sha256 does not match contract.json"))
    l_key = lock_doc.get("signer_public_key")
    l_key_ok = _is_hex(l_key, 64)
    if not l_key_ok:
        findings.append(_error(
            "CONTRACT_LOCK_KEY_FORMAT", "contract_lock.signer_public_key",
            "must be 64 lowercase hex characters"))
    l_sig = lock_doc.get("signature")
    l_sig_ok = _is_hex(l_sig, 128)
    if not l_sig_ok:
        findings.append(_error(
            "CONTRACT_LOCK_SIGNATURE_FORMAT", "contract_lock.signature",
            "must be 128 lowercase hex characters"))
    if l_key_ok and l_sig_ok:
        if not ed25519.verify_hex(str(l_key), canonical_bytes(_lock_signature_body(lock_doc)), str(l_sig)):
            findings.append(_error(
                "CONTRACT_LOCK_SIGNATURE_INVALID", "contract_lock.signature",
                "buyer Ed25519 signature over contract lock is invalid"))

    if trusted_keys is not None:
        trusted_set = set(str(key) for key in trusted_keys)
        if not (isinstance(l_key, str) and l_key in trusted_set):
            findings.append(_error(
                "CONTRACT_LOCK_UNTRUSTED_SIGNER", "contract_lock.signer_public_key",
                "contract lock signer is not in the caller's trusted buyer keys"))

    if chain_doc.get("kind") != CHAIN_KIND:
        findings.append(_error("RECEIPT_CHAIN_KIND", "receipt_chain.kind", "must be receipt-chain-v1"))
    if not _same(chain_doc.get("lock_sha256"), lock_digest):
        findings.append(_error(
            "RECEIPT_CHAIN_LOCK_MISMATCH", "receipt_chain.lock_sha256",
            "receipt chain is not bound to the buyer contract lock"))

    raw_receipts = chain_doc.get("receipts")
    receipts_is_list = isinstance(raw_receipts, list)
    if not receipts_is_list:
        findings.append(_error("RECEIPT_CHAIN_TYPE", "receipt_chain.receipts", "must be an array"))
    receipts = raw_receipts if receipts_is_list else []
    if receipts_is_list and len(receipts) == 0:
        findings.append(_error(
            "RECEIPT_CHAIN_EMPTY", "receipt_chain.receipts",
            "receipt chain must contain at least one receipt"))

    bundle_map = bundle_doc if isinstance(bundle_doc, dict) else {}
    ledger_raw = bundle_map.get("evidence_ledger")
    ledger_map = ledger_raw if isinstance(ledger_raw, dict) else {}
    entries_raw = ledger_map.get("entries")
    entries_list = entries_raw if isinstance(entries_raw, list) else []
    evidence_hash_by_ref: Dict[str, Any] = {}
    for entry in entries_list:
        if isinstance(entry, dict):
            ref = entry.get("source_ref")
            if isinstance(ref, str) and ref not in evidence_hash_by_ref:
                evidence_hash_by_ref[ref] = entry.get("source_hash")

    expected_prev = lock_digest
    for index, item in enumerate(receipts):
        base_path = "receipt_chain.receipts[%d]" % index
        if not isinstance(item, dict):
            findings.append(_error("RECEIPT_TYPE", base_path, "must be an object"))
            continue
        if not _is_count(item.get("seq"), index + 1):
            findings.append(_error("RECEIPT_SEQ_MISMATCH", base_path + ".seq", "seq must be consecutive from 1"))
        if not _same(item.get("prev_hash"), expected_prev):
            findings.append(_error(
                "RECEIPT_PREV_HASH_MISMATCH", base_path + ".prev_hash",
                "prev_hash does not link to the previous receipt"))
        rh = item.get("receipt_hash")
        expected_rh = canonical_sha256(_receipt_hash_body(item))
        if not (isinstance(rh, str) and rh == expected_rh):
            findings.append(_error(
                "RECEIPT_HASH_MISMATCH", base_path + ".receipt_hash",
                "receipt_hash does not match canonical receipt body"))

        p_path = item.get("payload_path")
        resolved, resolve_err = resolve_fn(p_path)
        if resolve_err is not None:
            findings.append(_error("RECEIPT_PAYLOAD_UNSAFE", base_path + ".payload_path", resolve_err))
        elif resolved is not None:
            payload_bytes = read_fn(resolved)
            if payload_bytes is None:
                findings.append(_error(
                    "RECEIPT_PAYLOAD_MISSING", base_path + ".payload_path",
                    "receipt payload file is not present in the proof bundle"))
            else:
                actual_payload_sha = sha256_digest(payload_bytes)
                p_sha = item.get("payload_sha256")
                if not (isinstance(p_sha, str) and p_sha == actual_payload_sha):
                    findings.append(_error(
                        "RECEIPT_PAYLOAD_HASH_MISMATCH", base_path + ".payload_sha256",
                        "payload bytes do not match receipt payload_sha256"))

        if isinstance(p_path, str) and p_path in evidence_hash_by_ref:
            stored_ev = evidence_hash_by_ref[p_path]
            item_sha = item.get("payload_sha256")
            ev_match = (
                isinstance(item_sha, str) and isinstance(stored_ev, str)
                and item_sha == stored_ev
            )
            if not ev_match:
                findings.append(_error(
                    "RECEIPT_EVIDENCE_HASH_MISMATCH", base_path + ".payload_sha256",
                    "receipt payload_sha256 disagrees with evidence ledger source_hash"))

        if _is_sha256(rh):
            expected_prev = str(rh)

    seal = chain_doc.get("seal")
    if not isinstance(seal, dict):
        findings.append(_error(
            "RECEIPT_SEAL_MISSING", "receipt_chain.seal",
            "buyer closing seal is required; seal with buyer private key before verification"))
        return findings

    if seal.get("kind") != SEAL_KIND:
        findings.append(_error("RECEIPT_SEAL_KIND", "receipt_chain.seal.kind", "must be chain-seal-v1"))
    s_key = seal.get("signer_public_key")
    if not _same(s_key, l_key):
        findings.append(_error(
            "RECEIPT_SEAL_SIGNER_MISMATCH", "receipt_chain.seal.signer_public_key",
            "seal signer must equal the contract lock buyer key"))
    if not _is_count(seal.get("receipt_count"), len(receipts)):
        findings.append(_error(
            "RECEIPT_COUNT_MISMATCH", "receipt_chain.seal.receipt_count",
            "seal receipt_count does not match chain length"))
    last_item = receipts[-1] if receipts and isinstance(receipts[-1], dict) else None
    expected_head = ""
    if last_item is not None and isinstance(last_item.get("receipt_hash"), str):
        expected_head = str(last_item.get("receipt_hash"))
    if not _same(seal.get("head_hash"), expected_head):
        findings.append(_error(
            "RECEIPT_HEAD_HASH_MISMATCH", "receipt_chain.seal.head_hash",
            "seal head_hash does not match the tail receipt_hash"))
    if not _same(seal.get("lock_sha256"), lock_digest):
        findings.append(_error(
            "RECEIPT_SEAL_LOCK_MISMATCH", "receipt_chain.seal.lock_sha256",
            "seal lock_sha256 does not match the contract lock"))
    s_sig = seal.get("signature")
    s_key_ok = _is_hex(s_key, 64)
    s_sig_ok = _is_hex(s_sig, 128)
    if s_key_ok and s_sig_ok:
        if not ed25519.verify_hex(str(s_key), canonical_bytes(_seal_signature_body(seal)), str(s_sig)):
            findings.append(_error(
                "RECEIPT_SEAL_SIGNATURE_INVALID", "receipt_chain.seal.signature",
                "buyer Ed25519 signature over chain seal is invalid"))
    return findings


def check_bundle_directory(
    root: Path,
    contract_doc: Dict[str, Any],
    bundle_doc: Dict[str, Any],
    proof_doc: Dict[str, Any],
    safe_path: Callable[[Path, Any], Path],
    trusted_keys: Optional[List[str]] = None,
) -> List[Dict[str, str]]:
    def resolve_rel(value: Any) -> Tuple[Optional[str], Optional[str]]:
        try:
            safe_path(root, value)
        except ValueError as exc:
            return None, str(exc)
        return (value if isinstance(value, str) else str(value)), None

    def exists_rel(rel: str) -> bool:
        try:
            return safe_path(root, rel).is_file()
        except (ValueError, OSError):
            return False

    def read_rel(rel: str) -> Optional[bytes]:
        try:
            target = safe_path(root, rel)
            return target.read_bytes() if target.is_file() else None
        except (ValueError, OSError):
            return None

    return evaluate_chain_provenance(
        exists_fn=exists_rel,
        read_fn=read_rel,
        resolve_fn=resolve_rel,
        contract_doc=contract_doc,
        bundle_doc=bundle_doc,
        proof_doc=proof_doc,
        trusted_keys=trusted_keys,
    )


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def attach_to_files(
    files: Dict[str, str],
    *,
    lock: Dict[str, Any],
    chain: Dict[str, Any],
    extra_payload_paths: Optional[List[str]] = None,
) -> Dict[str, str]:
    """Embed contract-lock, chain, raw payload refs and digests into a file map."""
    out = dict(files)
    lock_text = _json_text(lock)
    chain_text = _json_text(chain)
    out[LOCK_REL] = lock_text
    out[CHAIN_REL] = chain_text

    proof_doc = json.loads(out["proof.json"])
    artifacts = proof_doc.get("artifacts")
    if not isinstance(artifacts, list):
        artifacts = []
        proof_doc["artifacts"] = artifacts
    classification = "private"
    for item in artifacts:
        if isinstance(item, dict) and item.get("classification") in ("synthetic", "public-redacted", "private"):
            classification = str(item["classification"])
            break

    managed_paths = {LOCK_REL, CHAIN_REL}
    proof_doc["artifacts"] = [
        item for item in artifacts
        if not (isinstance(item, dict) and item.get("path") in managed_paths)
    ]
    artifacts = proof_doc["artifacts"]
    existing_paths = {
        item.get("path") for item in artifacts if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    existing_ids = {
        item.get("artifact_id") for item in artifacts if isinstance(item, dict)
    }

    payload_paths: List[str] = []
    receipts = chain.get("receipts") if isinstance(chain, dict) else []
    if isinstance(receipts, list):
        for row in receipts:
            if isinstance(row, dict) and isinstance(row.get("payload_path"), str):
                payload_paths.append(str(row["payload_path"]))
    for extra in extra_payload_paths or []:
        payload_paths.append(str(extra))
    for path in payload_paths:
        if path in existing_paths or path not in out:
            continue
        artifact_id = "chain-payload-" + hashlib.sha256(path.encode("utf-8")).hexdigest()[:16]
        while artifact_id in existing_ids:
            artifact_id += "x"
        existing_ids.add(artifact_id)
        existing_paths.add(path)
        artifacts.append({
            "artifact_id": artifact_id,
            "path": path,
            "sha256": sha256_digest(out[path].encode("utf-8")),
            "classification": classification,
        })

    for artifact_id, rel, text in (
        ("buyer-contract-lock", LOCK_REL, lock_text),
        ("receipt-chain", CHAIN_REL, chain_text),
    ):
        entry_id = artifact_id
        while entry_id in existing_ids:
            entry_id += "-chain"
        existing_ids.add(entry_id)
        artifacts.append({
            "artifact_id": entry_id,
            "path": rel,
            "sha256": sha256_digest(text.encode("utf-8")),
            "classification": classification,
        })

    out["proof.json"] = _json_text(proof_doc)
    return out


def refresh_artifact_digests(files: Dict[str, str]) -> Dict[str, str]:
    """Recompute proof.json.artifacts digests from current file-map bytes."""
    out = dict(files)
    proof_doc = json.loads(out["proof.json"])
    for item in proof_doc.get("artifacts") or []:
        if not isinstance(item, dict):
            continue
        rel = item.get("path")
        if isinstance(rel, str) and rel in out:
            item["sha256"] = sha256_digest(out[rel].encode("utf-8"))
    out["proof.json"] = _json_text(proof_doc)
    return out
