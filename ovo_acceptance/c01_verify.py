"""Cross-contract C-01 verification, evidence hashing, and safe bundle file I/O."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

from . import model

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")

_STATE_STATUS_COMPAT: Dict[str, frozenset] = {
    "draft": frozenset({"needs_decision", "partial_result", "unable_to_complete", "running"}),
    "awaiting_authorization": frozenset({"needs_decision", "waiting_external", "partial_result", "unable_to_complete"}),
    "ready": frozenset({"running", "waiting_external", "needs_decision", "partial_result", "completed", "unable_to_complete"}),
    "running": frozenset({"running", "waiting_external", "needs_decision", "partial_result", "completed", "unable_to_complete"}),
    "needs_input": frozenset({"needs_decision", "partial_result", "unable_to_complete"}),
    "needs_review": frozenset({"needs_decision", "waiting_external", "partial_result"}),
    "paused": frozenset({"waiting_external", "needs_decision", "partial_result", "unable_to_complete"}),
    "partial": frozenset({"partial_result", "needs_decision", "waiting_external"}),
    "delivered": frozenset({"completed", "partial_result"}),
    "failed": frozenset({"unable_to_complete", "partial_result"}),
    "cancelled": frozenset({"unable_to_complete", "partial_result"}),
}


def safe_relative_target(root: Path, rel_path: str) -> tuple[str, Path]:
    """Validate and resolve a relative path strictly inside ``root``."""
    raw = str(rel_path or "").strip()
    if not raw:
        raise ValueError("artifact_rel must be a non-empty relative path")
    if "\x00" in raw:
        raise ValueError("artifact_rel contains null byte")
    if raw.startswith(("/", "\\")) or _WINDOWS_DRIVE_RE.match(raw):
        raise ValueError("artifact_rel must be a relative path, not absolute: %r" % raw)
    normalized_str = raw.replace("\\", "/")
    parts = [p for p in normalized_str.split("/") if p]
    if not parts or any(part in (".", "..") for part in parts):
        raise ValueError("artifact_rel cannot contain '.' or '..' path segments: %r" % raw)
    resolved_root = root.resolve()
    cursor = resolved_root
    for part in parts[:-1]:
        cursor = cursor / part
        if cursor.exists() or cursor.is_symlink():
            if cursor.is_symlink():
                raise ValueError("artifact_rel traverses a symlink: %r" % raw)
            resolved_cursor = cursor.resolve()
            if resolved_cursor != resolved_root and resolved_root not in resolved_cursor.parents:
                raise ValueError("artifact_rel escapes bundle root: %r" % raw)
    candidate = resolved_root.joinpath(*parts)
    if candidate.is_symlink():
        raise ValueError("artifact_rel target cannot be a symlink: %r" % raw)
    resolved_target = candidate.resolve()
    if resolved_target != resolved_root and resolved_root not in resolved_target.parents:
        raise ValueError("artifact_rel escapes bundle root: %r" % raw)
    return "/".join(parts), resolved_target


def atomic_write_bytes(target: Path, data: bytes, *, overwrite: bool = False) -> None:
    """Atomically write bytes to ``target`` via a sibling temp file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if not overwrite and target.exists():
        raise FileExistsError("refusing to overwrite existing evidence file: %s" % target)
    fd, tmp_name = tempfile.mkstemp(prefix=".ovo-tmp-", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if not overwrite and target.exists():
            raise FileExistsError("refusing to overwrite existing evidence file: %s" % target)
        os.replace(tmp_path, target)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def resolve_evidence_hashes(
    evidence_refs: Sequence[str],
    *,
    base_dir: Optional[str | Path] = None,
) -> tuple[Dict[str, str], list[str]]:
    """Verify local evidence references exist and compute their SHA-256 digests."""
    hashes: Dict[str, str] = {}
    missing: list[str] = []
    root = Path(base_dir).resolve() if base_dir is not None else None
    for ref in evidence_refs:
        text = str(ref or "").strip()
        if not text:
            continue
        p = Path(text)
        if p.is_absolute():
            candidate = p
        elif root is not None:
            try:
                _, candidate = safe_relative_target(root, text)
            except ValueError:
                missing.append(text)
                continue
        else:
            candidate = p
        if candidate.is_file():
            hashes[text] = "sha256:" + hashlib.sha256(candidate.read_bytes()).hexdigest()
        else:
            missing.append(text)
    return hashes, missing


def verify_product_c01_bundle(
    bundle: Mapping[str, Mapping[str, Any]],
    *,
    evidence_root: Optional[str | Path] = None,
    require_evidence_for_completed: bool = True,
) -> Dict[str, Any]:
    """Validate a product's four C-01 projections and cross-contract consistency."""
    expected = {
        "task_result": "ovo.task-result/1",
        "delegated_task": "ovo.delegated-task/1",
        "result_receipt": "ovo.result-receipt/1",
        "service_capability": "ovo.service-capability/1",
    }
    errors: Dict[str, Any] = {}
    for key, schema_id in expected.items():
        doc = bundle.get(key)
        if not isinstance(doc, Mapping):
            errors[key] = [{"code": "missing_document", "path": key}]
            continue
        if doc.get("schema") != schema_id:
            errors[key] = [{"code": "schema_mismatch", "expected": schema_id, "actual": doc.get("schema")}]
            continue
        doc_errors = model.validate_document(dict(doc))
        if doc_errors:
            errors[key] = doc_errors

    if not errors:
        tr = dict(bundle["task_result"])
        dt = dict(bundle["delegated_task"])
        rr = dict(bundle["result_receipt"])
        sc = dict(bundle["service_capability"])
        cross_errors: list[Dict[str, Any]] = []

        tr_task_id = str(tr.get("task_id") or "")
        if str(dt.get("task_id") or "") != tr_task_id:
            cross_errors.append({
                "code": "task_id_mismatch",
                "path": "delegated_task.task_id",
                "expected": tr_task_id,
                "actual": dt.get("task_id"),
            })
        if str(rr.get("task_id") or "") != tr_task_id:
            cross_errors.append({
                "code": "task_id_mismatch",
                "path": "result_receipt.task_id",
                "expected": tr_task_id,
                "actual": rr.get("task_id"),
            })

        tr_product = str(tr.get("product") or "")
        if str(dt.get("product") or "") != tr_product:
            cross_errors.append({
                "code": "product_mismatch",
                "path": "delegated_task.product",
                "expected": tr_product,
                "actual": dt.get("product"),
            })
        if str(rr.get("origin_product") or "") != tr_product:
            cross_errors.append({
                "code": "product_mismatch",
                "path": "result_receipt.origin_product",
                "expected": tr_product,
                "actual": rr.get("origin_product"),
            })
        sc_service = str(sc.get("service") or "")
        if tr_product != "family" and not sc_service.startswith(f"{tr_product}."):
            cross_errors.append({
                "code": "product_mismatch",
                "path": "service_capability.service",
                "expected": f"{tr_product}.*",
                "actual": sc_service,
            })

        dt_state = str(dt.get("state") or "")
        tr_status = str(tr.get("status") or "")
        allowed_statuses = _STATE_STATUS_COMPAT.get(dt_state)
        if allowed_statuses is not None and tr_status not in allowed_statuses:
            cross_errors.append({
                "code": "state_status_mismatch",
                "path": "delegated_task.state",
                "delegated_task_state": dt_state,
                "task_result_status": tr_status,
            })

        qual = rr.get("qualification") if isinstance(rr.get("qualification"), Mapping) else {}
        if qual.get("task_status") is not None and str(qual.get("task_status")) != tr_status:
            cross_errors.append({
                "code": "receipt_status_mismatch",
                "path": "result_receipt.qualification.task_status",
                "expected": tr_status,
                "actual": qual.get("task_status"),
            })
        canonical_tr = json.dumps(tr, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        expected_tr_hash = "sha256:" + hashlib.sha256(canonical_tr).hexdigest()
        recorded_tr_hash = str(qual.get("task_result_sha256") or rr.get("source_hash") or "")
        if recorded_tr_hash != expected_tr_hash:
            cross_errors.append({
                "code": "task_result_hash_mismatch",
                "path": "result_receipt.source_hash",
                "expected": expected_tr_hash,
                "actual": recorded_tr_hash,
            })
        if qual.get("task_result_sha256") and rr.get("source_hash") != qual.get("task_result_sha256"):
            cross_errors.append({
                "code": "source_hash_inconsistent",
                "path": "result_receipt.source_hash",
                "expected": qual.get("task_result_sha256"),
                "actual": rr.get("source_hash"),
            })

        auth_ref = str(dt.get("authorization_ref") or "").strip()
        if (
            sc.get("side_effect_level") == "write_external"
            and tr_status == "completed"
            and not auth_ref
        ):
            cross_errors.append({
                "code": "missing_authorization_ref",
                "path": "delegated_task.authorization_ref",
                "message": "write_external task cannot be completed without authorization_ref",
            })

        evidence_refs = list(tr.get("evidence_refs") or [])
        if require_evidence_for_completed and tr_status == "completed" and not evidence_refs:
            cross_errors.append({
                "code": "missing_evidence_refs",
                "path": "task_result.evidence_refs",
                "message": "completed task_result must reference real evidence",
            })

        if evidence_root is not None:
            computed_hashes, missing_refs = resolve_evidence_hashes(evidence_refs, base_dir=evidence_root)
            if missing_refs:
                cross_errors.append({
                    "code": "unresolved_evidence_refs",
                    "path": "task_result.evidence_refs",
                    "missing": missing_refs,
                })
            recorded_ev = qual.get("evidence_sha256")
            if isinstance(recorded_ev, Mapping):
                for ref, expected_digest in recorded_ev.items():
                    actual_digest = computed_hashes.get(ref)
                    if actual_digest is None or actual_digest != expected_digest:
                        cross_errors.append({
                            "code": "evidence_hash_mismatch",
                            "path": f"result_receipt.qualification.evidence_sha256.{ref}",
                            "expected": expected_digest,
                            "actual": actual_digest,
                        })
            artifact_ref = str(qual.get("artifact_ref") or "").strip()
            artifact_sha = str(qual.get("artifact_sha256") or "").strip()
            if artifact_ref and artifact_sha:
                art_hashes, art_missing = resolve_evidence_hashes([artifact_ref], base_dir=evidence_root)
                if art_missing or art_hashes.get(artifact_ref) != artifact_sha:
                    cross_errors.append({
                        "code": "artifact_hash_mismatch",
                        "path": "result_receipt.qualification.artifact_sha256",
                        "expected": artifact_sha,
                        "actual": art_hashes.get(artifact_ref),
                    })

        if cross_errors:
            errors["cross_contract"] = cross_errors

    return {"ok": not errors, "errors": errors}


def normalize_task_status_and_evidence(
    *,
    requested_status: Optional[str],
    evidence_refs: Sequence[str],
    evidence_root: Optional[str | Path] = None,
    authorization_ref: str = "",
    require_authorization: bool = False,
    has_completed_items: bool = False,
) -> tuple[str, list[str], Dict[str, str], list[Dict[str, Any]]]:
    """Enforce no-fake-completed and real-file evidence resolution for product adapters.

    Returns ``(effective_status, resolved_refs, evidence_hashes, missing_conditions)``
    conformant with ``ovo.task-result/1``.
    """
    refs = [str(item).strip() for item in evidence_refs if str(item or "").strip()]
    missing_conditions: list[Dict[str, Any]] = []
    evidence_hashes: Dict[str, str] = {}
    if refs:
        hashes, missing = resolve_evidence_hashes(refs, base_dir=evidence_root)
        evidence_hashes.update(hashes)
        if missing:
            missing_conditions.append({
                "code": "unresolved_evidence",
                "detail": "unresolved evidence files: " + ", ".join(missing),
                "blocking": True,
            })
    else:
        missing_conditions.append({
            "code": "missing_evidence",
            "detail": "no evidence references provided",
            "blocking": True,
        })

    status_aliases = {
        "partial": "partial_result" if has_completed_items else "unable_to_complete",
        "awaiting_authorization": "needs_decision",
        "blocked": "unable_to_complete",
        "failed": "unable_to_complete",
    }
    raw_status = str(requested_status or "").strip()
    status = status_aliases.get(raw_status, raw_status)
    has_auth = bool(str(authorization_ref or "").strip())
    downgraded_status = "partial_result" if has_completed_items else "unable_to_complete"

    if not status:
        if require_authorization and not has_auth:
            status = "needs_decision"
            missing_conditions.append({
                "code": "missing_authorization",
                "detail": "authorization_ref is required before completion",
                "blocking": True,
            })
        elif refs and not missing_conditions:
            status = "completed"
        else:
            status = downgraded_status

    if status == "completed":
        if require_authorization and not has_auth:
            status = "needs_decision"
            missing_conditions.append({
                "code": "missing_authorization",
                "detail": "authorization_ref is required before completion",
                "blocking": True,
            })
        elif missing_conditions:
            status = downgraded_status
    elif status == "partial_result" and not has_completed_items:
        status = "unable_to_complete"
    return status, refs, evidence_hashes, missing_conditions


def delegated_state_for_task_status(status: str, *, authorization_ref: str = "") -> str:
    """Map an ``ovo.task-result/1`` status to a compatible ``ovo.delegated-task/1`` state."""
    if not str(authorization_ref or "").strip():
        return "awaiting_authorization"
    return {
        "completed": "delivered",
        "partial_result": "partial",
        "needs_decision": "needs_review",
        "waiting_external": "paused",
        "unable_to_complete": "failed",
        "running": "running",
    }.get(str(status or ""), "running")


__all__ = [
    "atomic_write_bytes",
    "delegated_state_for_task_status",
    "normalize_task_status_and_evidence",
    "resolve_evidence_hashes",
    "safe_relative_target",
    "verify_product_c01_bundle",
]
