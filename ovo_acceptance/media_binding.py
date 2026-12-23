"""Cross-product media asset & content binding contract (``ovo.media-binding/1``).

Tracks the explicit provenance link between rendered/captured media assets
(e.g., Vidovo Takes, still frames, comparison renders) and downstream content
targets (Folovo slides, claims, interactive widgets), with streaming real-file
SHA-256 verification and selective change-impact analysis.

Pure Python standard library only (Python 3.9+ compatible).
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple, Union

from . import verdicts

SCHEMA = "ovo.media-binding/1"
_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_VALID_TARGET_KINDS = ("slide", "claim", "widget", "shot")
_CHUNK_BYTES = 65536


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_sha256(value: Any) -> bool:
    return isinstance(value, str) and bool(_SHA256_RE.match(value))


def compute_file_sha256(path: Union[str, Path]) -> Tuple[str, int]:
    """Compute canonical ``sha256:<64 hex>`` digest and byte size by reading file bytes."""
    file_path = Path(path).expanduser()
    if not file_path.is_file():
        raise FileNotFoundError("media file does not exist: %s" % file_path)
    hasher = hashlib.sha256()
    size = 0
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK_BYTES)
            if not chunk:
                break
            hasher.update(chunk)
            size += len(chunk)
    return "sha256:" + hasher.hexdigest(), size


def resolve_media_path(
    ref: str,
    base_dir: Optional[Union[str, Path]] = None,
    *,
    allow_outside_root: bool = False,
) -> Path:
    """Resolve a local media path against an optional base directory.

    When ``base_dir`` is provided and ``allow_outside_root`` is False (default),
    absolute paths, ``..`` traversal, and symlink escapes outside ``base_dir``
    raise ``ValueError``.
    """
    raw = str(ref or "").strip()
    candidate = Path(raw).expanduser()
    if base_dir is not None:
        root = Path(base_dir).expanduser().resolve()
        if not allow_outside_root and candidate.is_absolute():
            raise ValueError("absolute media path rejected under sandbox root: %s" % raw)
        joined = candidate if candidate.is_absolute() else (root / candidate)
        resolved = joined.resolve()
        if not allow_outside_root:
            try:
                resolved.relative_to(root)
            except ValueError:
                raise ValueError("media path escapes base_dir (traversal or symlink): %s" % raw)
        return resolved
    return candidate.resolve() if candidate.exists() else candidate


def verify_media_files(
    items: Sequence[Mapping[str, Any]],
    *,
    base_dir: Optional[Union[str, Path]] = None,
    allow_outside_root: bool = False,
    max_file_bytes: Optional[int] = None,
) -> Dict[str, Any]:
    """Verify declared SHA-256 digests against actual local file bytes on disk."""
    results: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    verified_count = 0
    seen_refs: Set[str] = set()

    for idx, raw in enumerate(items, start=1):
        if not isinstance(raw, Mapping):
            errors.append({"code": "INVALID_ASSET_ENTRY", "index": idx, "detail": "asset entry must be a mapping"})
            continue
        ref = str(raw.get("path") or raw.get("ref") or raw.get("src") or "").strip()
        declared = str(raw.get("sha256") or "").strip()
        asset_id = str(raw.get("asset_id") or ref or ("asset-%02d" % idx))
        if not ref:
            errors.append({"code": "MISSING_ASSET_REF", "index": idx, "asset_id": asset_id, "detail": "asset missing path/ref"})
            results.append({"asset_id": asset_id, "ref": ref, "status": "MISSING_REF", "verified": False})
            continue
        if ref in seen_refs:
            errors.append({"code": "DUPLICATE_ASSET_REF", "index": idx, "asset_id": asset_id, "ref": ref, "detail": "duplicate media ref: %s" % ref})
            results.append({"asset_id": asset_id, "ref": ref, "status": "DUPLICATE_REF", "verified": False})
            continue
        seen_refs.add(ref)
        if not is_sha256(declared):
            errors.append({
                "code": "INVALID_ASSET_SHA256",
                "index": idx,
                "asset_id": asset_id,
                "ref": ref,
                "detail": "declared sha256 is not canonical sha256:<64 hex>",
            })
            results.append({"asset_id": asset_id, "ref": ref, "status": "INVALID_SHA256", "verified": False})
            continue
        try:
            resolved = resolve_media_path(ref, base_dir=base_dir, allow_outside_root=allow_outside_root)
        except ValueError as exc:
            errors.append({
                "code": "PATH_OUTSIDE_ROOT",
                "index": idx,
                "asset_id": asset_id,
                "ref": ref,
                "detail": str(exc),
            })
            results.append({
                "asset_id": asset_id,
                "ref": ref,
                "declared_sha256": declared,
                "actual_sha256": None,
                "size_bytes": None,
                "status": "PATH_OUTSIDE_ROOT",
                "verified": False,
            })
            continue
        if not resolved.is_file():
            errors.append({
                "code": "MISSING_ASSET_FILE",
                "index": idx,
                "asset_id": asset_id,
                "ref": ref,
                "resolved_path": str(resolved),
                "detail": "local media file not found: %s" % resolved,
            })
            results.append({
                "asset_id": asset_id,
                "ref": ref,
                "resolved_path": str(resolved),
                "declared_sha256": declared,
                "actual_sha256": None,
                "size_bytes": None,
                "status": "MISSING_FILE",
                "verified": False,
            })
            continue
        actual, size_bytes = compute_file_sha256(resolved)
        if max_file_bytes is not None and size_bytes > int(max_file_bytes):
            errors.append({
                "code": "ASSET_SIZE_EXCEEDED",
                "index": idx,
                "asset_id": asset_id,
                "ref": ref,
                "size_bytes": size_bytes,
                "max_file_bytes": int(max_file_bytes),
                "detail": "file %s (%d bytes) exceeds max_file_bytes (%d)" % (ref, size_bytes, int(max_file_bytes)),
            })
            results.append({
                "asset_id": asset_id,
                "ref": ref,
                "resolved_path": str(resolved),
                "declared_sha256": declared,
                "actual_sha256": actual,
                "size_bytes": size_bytes,
                "status": "SIZE_EXCEEDED",
                "verified": False,
            })
            continue
        if actual != declared:
            errors.append({
                "code": "ASSET_HASH_MISMATCH",
                "index": idx,
                "asset_id": asset_id,
                "ref": ref,
                "resolved_path": str(resolved),
                "expected_sha256": declared,
                "actual_sha256": actual,
                "detail": "SHA-256 mismatch for %s (declared %s != actual %s)" % (ref, declared[:19], actual[:19]),
            })
            results.append({
                "asset_id": asset_id,
                "ref": ref,
                "resolved_path": str(resolved),
                "declared_sha256": declared,
                "actual_sha256": actual,
                "size_bytes": size_bytes,
                "status": "HASH_MISMATCH",
                "verified": False,
            })
            continue
        verified_count += 1
        results.append({
            "asset_id": asset_id,
            "ref": ref,
            "resolved_path": str(resolved),
            "declared_sha256": declared,
            "actual_sha256": actual,
            "size_bytes": size_bytes,
            "status": "VERIFIED",
            "verified": True,
        })

    unchecked = 1 if not items else 0
    raw_verdict = verdicts.aggregate(errors=len(errors), unchecked=unchecked)
    return {
        "ok": len(errors) == 0 and unchecked == 0,
        "verdict": verdicts.to_canonical(raw_verdict),
        "raw_verdict": raw_verdict,
        "total": len(items),
        "verified_count": verified_count,
        "results": results,
        "errors": errors,
    }


def build_media_binding(
    *,
    binding_id: str,
    project_id: str,
    assets: Sequence[Mapping[str, Any]],
    bindings: Sequence[Mapping[str, Any]],
    storyboard_handoff_id: str = "",
    source_product: str = "vidovo",
    target_product: str = "folovo",
    boundary: str = "Media binding tracks provenance and digest integrity; editorial acceptance remains separate.",
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Construct a canonical ``ovo.media-binding/1`` manifest."""
    if not str(binding_id or "").strip():
        raise ValueError("binding_id is required")
    if not str(project_id or "").strip():
        raise ValueError("project_id is required")
    norm_assets: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    for idx, raw in enumerate(assets or (), start=1):
        if not isinstance(raw, Mapping):
            raise ValueError("asset %d must be a mapping" % idx)
        ref = str(raw.get("path") or raw.get("ref") or raw.get("src") or "").strip()
        aid = str(raw.get("asset_id") or ("asset-%02d" % idx)).strip()
        digest = str(raw.get("sha256") or "").strip()
        if not ref:
            raise ValueError("asset %s requires path or ref" % aid)
        if not is_sha256(digest):
            raise ValueError("asset %s requires canonical sha256:<64 hex>" % aid)
        if aid in seen_ids:
            raise ValueError("duplicate asset_id: %s" % aid)
        seen_ids.add(aid)
        entry: Dict[str, Any] = {
            "asset_id": aid,
            "ref": ref,
            "kind": str(raw.get("kind") or "media").strip().lower(),
            "sha256": digest,
        }
        for opt in ("shot_id", "take_id", "revision", "mime", "size_bytes", "verified"):
            if raw.get(opt) is not None and raw.get(opt) != "":
                entry[opt] = raw[opt]
        norm_assets.append(entry)

    norm_bindings: List[Dict[str, Any]] = []
    for idx, raw in enumerate(bindings or (), start=1):
        if not isinstance(raw, Mapping):
            raise ValueError("binding %d must be a mapping" % idx)
        aid = str(raw.get("asset_id") or "").strip()
        target_kind = str(raw.get("target_kind") or "slide").strip().lower()
        target_id = str(raw.get("target_id") or "").strip()
        if not aid or not target_id:
            raise ValueError("binding %d requires asset_id and target_id" % idx)
        if target_kind not in _VALID_TARGET_KINDS:
            raise ValueError("binding %d target_kind must be one of %s" % (idx, ", ".join(_VALID_TARGET_KINDS)))
        entry = {
            "asset_id": aid,
            "target_kind": target_kind,
            "target_id": target_id,
        }
        if raw.get("shot_id"):
            entry["shot_id"] = str(raw["shot_id"]).strip()
        if raw.get("role"):
            entry["role"] = str(raw["role"]).strip()
        claim_ids = [str(c).strip() for c in (raw.get("claim_ids") or []) if str(c or "").strip()]
        if claim_ids:
            entry["claim_ids"] = claim_ids
        ev_refs = [str(e).strip() for e in (raw.get("evidence_refs") or []) if str(e or "").strip()]
        if ev_refs:
            entry["evidence_refs"] = ev_refs
        norm_bindings.append(entry)

    return {
        "schema": SCHEMA,
        "binding_id": str(binding_id).strip(),
        "project_id": str(project_id).strip(),
        "storyboard_handoff_id": str(storyboard_handoff_id or "").strip(),
        "source_product": str(source_product or "vidovo").strip(),
        "target_product": str(target_product or "folovo").strip(),
        "created_at": str(now or _now_iso()),
        "assets": norm_assets,
        "bindings": norm_bindings,
        "boundary": str(boundary).strip(),
    }


def verify_media_bindings(
    document: Mapping[str, Any],
    *,
    base_dir: Optional[Union[str, Path]] = None,
    verify_files: bool = False,
    known_shots: Optional[Iterable[str]] = None,
    known_slides: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Audit ``ovo.media-binding/1`` integrity, referential consistency, and optional file hashes."""
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    unchecked = 0

    if not isinstance(document, Mapping):
        raw = verdicts.aggregate(errors=1)
        return {
            "schema": SCHEMA,
            "ok": False,
            "verdict": verdicts.to_canonical(raw),
            "raw_verdict": raw,
            "errors": [{"code": "INVALID_DOCUMENT", "detail": "media binding document must be a mapping"}],
            "warnings": [],
            "file_verification": "not_run",
        }

    if document.get("schema") != SCHEMA:
        errors.append({"code": "INVALID_SCHEMA", "detail": "expected schema %s" % SCHEMA})

    raw_assets = document.get("assets")
    raw_bindings = document.get("bindings")
    if not isinstance(raw_assets, list) or not raw_assets:
        errors.append({"code": "NO_ASSETS", "detail": "media binding requires at least one asset"})
        raw_assets = []
    if not isinstance(raw_bindings, list):
        errors.append({"code": "INVALID_BINDINGS", "detail": "bindings must be a list"})
        raw_bindings = []

    asset_map: Dict[str, Mapping[str, Any]] = {}
    for idx, asset in enumerate(raw_assets, start=1):
        if not isinstance(asset, Mapping):
            errors.append({"code": "INVALID_ASSET", "index": idx, "detail": "asset must be a mapping"})
            continue
        aid = str(asset.get("asset_id") or "").strip()
        ref = str(asset.get("ref") or asset.get("path") or "").strip()
        digest = asset.get("sha256")
        if not aid or not ref:
            errors.append({"code": "ASSET_MISSING_FIELDS", "index": idx, "detail": "asset requires asset_id and ref"})
            continue
        if aid in asset_map:
            errors.append({"code": "DUPLICATE_ASSET_ID", "asset_id": aid, "detail": "duplicate asset_id %s" % aid})
        if not is_sha256(digest):
            errors.append({"code": "INVALID_ASSET_SHA256", "asset_id": aid, "detail": "invalid sha256 for %s" % aid})
        asset_map[aid] = asset

    shot_set = {str(s).strip() for s in known_shots} if known_shots is not None else None
    slide_set = {str(s).strip() for s in known_slides} if known_slides is not None else None

    referenced_assets: Set[str] = set()
    for idx, binding in enumerate(raw_bindings, start=1):
        if not isinstance(binding, Mapping):
            errors.append({"code": "INVALID_BINDING", "index": idx, "detail": "binding must be a mapping"})
            continue
        aid = str(binding.get("asset_id") or "").strip()
        tkind = str(binding.get("target_kind") or "").strip().lower()
        tid = str(binding.get("target_id") or "").strip()
        if aid not in asset_map:
            errors.append({"code": "UNKNOWN_ASSET_REF", "index": idx, "asset_id": aid, "detail": "binding references unknown asset %r" % aid})
        else:
            referenced_assets.add(aid)
        if tkind not in _VALID_TARGET_KINDS:
            errors.append({"code": "INVALID_TARGET_KIND", "index": idx, "detail": "unsupported target_kind %r" % tkind})
        if not tid:
            errors.append({"code": "MISSING_TARGET_ID", "index": idx, "detail": "binding missing target_id"})
        asset_shot = str((asset_map.get(aid) or {}).get("shot_id") or "").strip()
        binding_shot = str(binding.get("shot_id") or "").strip()
        if asset_shot and binding_shot and asset_shot != binding_shot:
            errors.append({
                "code": "SHOT_BINDING_MISMATCH", "index": idx, "asset_id": aid,
                "shot_id": binding_shot, "asset_shot_id": asset_shot,
                "detail": "binding shot %r differs from asset shot %r" % (binding_shot, asset_shot),
            })
        b_shot = binding_shot or asset_shot
        if shot_set is not None and b_shot and b_shot not in shot_set:
            errors.append({"code": "SHOT_MISMATCH", "index": idx, "shot_id": b_shot, "detail": "shot %r not in known storyboard shots" % b_shot})
        if slide_set is not None and tkind == "slide" and tid and tid not in slide_set:
            errors.append({"code": "SLIDE_MISMATCH", "index": idx, "target_id": tid, "detail": "slide %r not in deck slides" % tid})

    unreferenced = sorted(aid for aid in asset_map if aid not in referenced_assets)
    if unreferenced and raw_bindings:
        warnings.append({"code": "UNBOUND_ASSETS", "asset_ids": unreferenced, "detail": "assets not bound to any slide/claim: %s" % ", ".join(unreferenced)})

    file_report: Optional[Dict[str, Any]] = None
    file_mode = "declared_only"
    if verify_files:
        file_mode = "file_verified"
        file_report = verify_media_files(raw_assets, base_dir=base_dir)
        for err in file_report["errors"]:
            errors.append(err)

    raw_verdict = verdicts.aggregate(errors=len(errors), unchecked=unchecked, warnings=len(warnings))
    return {
        "schema": SCHEMA,
        "ok": len(errors) == 0 and unchecked == 0,
        "verdict": verdicts.to_canonical(raw_verdict),
        "raw_verdict": raw_verdict,
        "asset_count": len(asset_map),
        "binding_count": len(raw_bindings),
        "file_verification": file_mode,
        "file_report": file_report,
        "errors": errors,
        "warnings": warnings,
    }


def affected_targets(
    document: Mapping[str, Any],
    changed_asset_ids: Iterable[str],
    *,
    all_slide_ids: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Compute minimal downstream blast radius when a subset of media assets changes."""
    changed = {str(a).strip() for a in changed_asset_ids if str(a or "").strip()}
    asset_map = {
        str(a.get("asset_id") or "").strip(): a
        for a in (document.get("assets") or [])
        if isinstance(a, Mapping)
    }
    affected_slides: Set[str] = set()
    affected_widgets: Set[str] = set()
    affected_claims: Set[str] = set()
    affected_shots: Set[str] = set()
    known_slides: Set[str] = {str(s).strip() for s in (all_slide_ids or ()) if str(s or "").strip()}

    for binding in (document.get("bindings") or []):
        if not isinstance(binding, Mapping):
            continue
        aid = str(binding.get("asset_id") or "").strip()
        tkind = str(binding.get("target_kind") or "").strip().lower()
        tid = str(binding.get("target_id") or "").strip()
        if tkind == "slide" and tid:
            known_slides.add(tid)
        if aid not in changed:
            continue
        if tkind == "slide" and tid:
            affected_slides.add(tid)
        elif tkind == "widget" and tid:
            affected_widgets.add(tid)
        elif tkind == "claim" and tid:
            affected_claims.add(tid)
        for cid in (binding.get("claim_ids") or []):
            if str(cid or "").strip():
                affected_claims.add(str(cid).strip())
        shot_id = str(binding.get("shot_id") or (asset_map.get(aid) or {}).get("shot_id") or "").strip()
        if shot_id:
            affected_shots.add(shot_id)

    for aid in changed:
        shot_id = str((asset_map.get(aid) or {}).get("shot_id") or "").strip()
        if shot_id:
            affected_shots.add(shot_id)

    unaffected_slides = sorted(known_slides - affected_slides)
    return {
        "changed_assets": sorted(changed),
        "affected_slides": sorted(affected_slides),
        "unaffected_slides": unaffected_slides,
        "affected_widgets": sorted(affected_widgets),
        "affected_claims": sorted(affected_claims),
        "affected_shots": sorted(affected_shots),
    }


__all__ = [
    "SCHEMA",
    "affected_targets",
    "build_media_binding",
    "compute_file_sha256",
    "is_sha256",
    "resolve_media_path",
    "verify_media_bindings",
    "verify_media_files",
]
