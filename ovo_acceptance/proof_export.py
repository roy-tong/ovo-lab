"""Shared proof-bundle packer primitives.

The family proof contract itself is ``ovo_acceptance/proof.py``; this module
holds the small, product-neutral pieces every product exporter needs: canonical
hashing, safe ids, status aggregation, JSON writing and the shared validator
bridge. Product exporters keep their own evidence semantics and call these.
"""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

PROOF_SCHEMA = "ovo.proof/1"
CHECKS_SCHEMA = "ovo.proof-checks/1"
REPLAY_SCHEMA = "ovo.replay-manifest/1"

#: Shared validation only checks structure and projection consistency.
SHARED_VALIDATOR_BOUNDARY = "共享验证器只校验结构与投影一致，不验收业务结果"

#: Family five-state vocabulary; ``BLOCKED`` is not a member.
PROOF_STATUSES = frozenset({"PASS", "FAIL", "UNCHECKED", "INDETERMINATE", "EXPIRED"})


class ProofExportError(ValueError):
    pass


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical_bytes(value: Dict[str, Any]) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def hash_bytes(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def hash_value(value: Dict[str, Any]) -> str:
    return hash_bytes(canonical_bytes(value))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def safe_id(value: str) -> str:
    return "".join(char if char.isalnum() or char in "-_" else "-"
                   for char in value).strip("-") or "run"


def status_from_checks(checks: List[Dict[str, Any]]) -> str:
    """Worst check wins: FAIL > INDETERMINATE > UNCHECKED > EXPIRED > PASS."""
    statuses = {item["status"] for item in checks}
    outside = statuses - PROOF_STATUSES
    if outside:
        raise ProofExportError(
            "INPUT_REQUIRED: check status outside the family vocabulary: %s"
            % ", ".join(sorted(outside)))
    for status in ("FAIL", "INDETERMINATE", "UNCHECKED", "EXPIRED"):
        if status in statuses:
            return status
    return "PASS"


def shared_validator():
    """Find ``ovo_acceptance.model``; absence must not fail an export."""
    try:
        from ovo_acceptance import model as shared_model  # type: ignore
        return shared_model
    except ImportError:
        pass
    roots = []
    env = os.environ.get("OVO_LAB_HOME") or os.environ.get("OVO_ACCEPTANCE_HOME")
    if env:
        roots.append(Path(env).expanduser())
    for parent in Path(__file__).resolve().parents:
        for name in ("ovo-lab", "ovo-acceptance"):
            candidate = parent / name
            if (candidate / "ovo_acceptance" / "model.py").is_file():
                roots.append(candidate)
    for root in roots:
        text = str(root)
        added = text not in sys.path
        if added:
            sys.path.insert(0, text)
        try:
            from ovo_acceptance import model as shared_model  # type: ignore
            return shared_model
        except ImportError:
            if added and text in sys.path:
                sys.path.remove(text)
    return None


def shared_validation(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Run the shared validator; an unavailable module stays explicitly unknown."""
    shared_model = shared_validator()
    if shared_model is None:
        return {"checked": False,
                "reason": "ovo_acceptance not importable; bundle 未经过共享验证器",
                "boundary": SHARED_VALIDATOR_BOUNDARY}
    try:
        result = shared_model.validate_bundle(bundle)
    except Exception as exc:  # noqa: BLE001 - validator errors must not fail export
        return {"checked": False, "reason": "shared validator failed: %s" % exc,
                "boundary": SHARED_VALIDATOR_BOUNDARY}
    body = {"checked": True, "ok": bool(result.get("ok")),
            "verdict": result.get("verdict"),
            "contract_id": result.get("contract_id"),
            "errors": len(result.get("errors") or []),
            "validator": "ovo_acceptance.model.validate_bundle",
            "boundary": SHARED_VALIDATOR_BOUNDARY}
    try:
        from ovo_acceptance import runtime_manifest  # type: ignore
        body["module"] = runtime_manifest.module_record(shared_model, distribution="ovo-lab")
    except (ImportError, OSError, TypeError, ValueError):
        pass
    return body


def version_of(distribution: str) -> str:
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return "dev"
