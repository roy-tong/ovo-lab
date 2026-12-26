"""Independent delivery gate checker (`check-delivery <dir>`).

Validates a deliverable directory against:
1. Non-empty delivery directory & non-empty required artifacts
2. Authoritative family schema registry (wheel-safe resolution, fail-closed if missing)
3. JSON Schema `required` / `const` / `type` checks for registered contract schemas
4. No ``synthetic_test`` watermarks claimed as live production proof
5. Task/action/version/expiry-bound verification for any ``ovo.default-override/1`` record
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import schema_registry, verdicts, zx_contracts


def _resolve_contracts_dir(ovo_lab_root: Optional[Path] = None) -> Optional[Path]:
    candidates: List[Path] = []
    if ovo_lab_root is not None:
        root = Path(ovo_lab_root)
        candidates.extend([root / "contracts", root / "ovo_acceptance" / "contracts"])
    here = Path(__file__).resolve().parent
    candidates.extend([
        here / "contracts",          # installed wheel layout (setup.py copies here)
        here.parent / "contracts",   # source checkout layout
    ])
    for cand in candidates:
        if (cand / "family-schemas.json").is_file():
            return cand
    return None


def _load_registry(contracts_dir: Optional[Path]) -> Tuple[Dict[str, Any], Optional[str]]:
    if contracts_dir is None:
        return {}, "family-schemas.json not found in package or checkout"
    path = contracts_dir / "family-schemas.json"
    if not path.is_file():
        return {}, f"missing registry: {path}"
    try:
        doc = schema_registry.load_registry(path)
    except Exception as exc:
        return {}, f"failed to read registry: {exc}"
    schemas = doc.get("schemas")
    if not isinstance(schemas, dict) or not schemas:
        return {}, "registry contains 0 schemas"
    return schemas, None


def _matches_type(val: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(_matches_type(val, t) for t in expected)
    if expected == "object":
        return isinstance(val, dict)
    if expected == "array":
        return isinstance(val, list)
    if expected == "string":
        return isinstance(val, str)
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "null":
        return val is None
    return True


def _validate_contract_schema(
    doc: Dict[str, Any],
    entry: Dict[str, Any],
    contracts_dir: Path,
) -> List[str]:
    if entry.get("status") != "schema":
        return []
    contract_rel = str(entry.get("contract") or "").strip()
    if not contract_rel:
        return []
    contract_path = contracts_dir / Path(contract_rel).name
    if not contract_path.is_file():
        alt = contracts_dir.parent / contract_rel
        contract_path = alt if alt.is_file() else contract_path
    if not contract_path.is_file():
        return [f"missing_contract_file:{contract_rel}"]
    try:
        schema = json.loads(contract_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [f"invalid_contract_json:{exc}"]
    errs: List[str] = []
    for req in schema.get("required") or ():
        if req not in doc or doc[req] is None or (isinstance(doc[req], str) and not doc[req].strip()):
            errs.append(f"missing_required:{req}")
    props = schema.get("properties") or {}
    for key, spec in props.items():
        if key not in doc or not isinstance(spec, dict):
            continue
        val = doc[key]
        if "const" in spec and val != spec["const"]:
            errs.append(f"const_mismatch:{key}")
        if "enum" in spec and val not in spec["enum"]:
            errs.append(f"enum_mismatch:{key}")
        if "type" in spec and not _matches_type(val, spec["type"]):
            errs.append(f"type_mismatch:{key}")
        if isinstance(val, str) and "minLength" in spec and len(val) < int(spec["minLength"]):
            errs.append(f"min_length:{key}")
    return errs


def check_delivery(
    delivery_dir: Path,
    *,
    ovo_lab_root: Optional[Path] = None,
    required_files: Iterable[str] = (),
    rule_catalog: Optional[Dict[str, Dict[str, Any]]] = None,
    expected_task_id: str = "",
    expected_action_id: str = "",
    live_mode: bool = True,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    root = Path(delivery_dir)
    findings: List[Dict[str, str]] = []
    if not root.is_dir():
        findings.append({"level": "error", "code": "MISSING_DIR", "path": str(root), "message": "delivery directory does not exist"})
        return {
            "verdict": verdicts.aggregate(findings),
            "checked_files": 0,
            "registry_count": 0,
            "findings": findings,
        }

    contracts_dir = _resolve_contracts_dir(ovo_lab_root)
    schemas, reg_err = _load_registry(contracts_dir)
    if reg_err:
        findings.append({"level": "error", "code": "MISSING_REGISTRY", "path": "family-schemas.json", "message": reg_err})
        return {
            "verdict": verdicts.aggregate(findings),
            "checked_files": 0,
            "registry_count": 0,
            "findings": findings,
        }

    for rel in required_files:
        p = root / rel
        if not p.is_file() or p.stat().st_size == 0:
            findings.append({"level": "error", "code": "MISSING_REQUIRED_FILE", "path": str(rel), "message": "required deliverable missing or empty"})

    all_files = [p for p in sorted(root.rglob("*")) if p.is_file()]
    if not all_files:
        findings.append({"level": "error", "code": "EMPTY_DELIVERY_DIR", "path": str(root), "message": "delivery directory contains no files"})

    current = now or datetime.now(timezone.utc)
    checked = 0
    for path in sorted(root.rglob("*.json")):
        checked += 1
        rel = str(path.relative_to(root))
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            findings.append({"level": "error", "code": "INVALID_JSON", "path": rel, "message": str(exc)[:180]})
            continue
        if not isinstance(doc, dict):
            continue
        schema_uri = doc.get("schema")
        if schema_uri is not None:
            if not isinstance(schema_uri, str) or schema_uri not in schemas:
                findings.append({"level": "error", "code": "UNREGISTERED_SCHEMA", "path": rel, "message": f"unregistered schema: {schema_uri}"})
            elif contracts_dir is not None:
                for serr in _validate_contract_schema(doc, schemas[schema_uri], contracts_dir):
                    findings.append({"level": "error", "code": "SCHEMA_VIOLATION", "path": rel, "message": serr})
        if live_mode and (doc.get("synthetic_test") is True or doc.get("watermark") == "synthetic_test"):
            findings.append({"level": "error", "code": "SYNTHETIC_WATERMARK", "path": rel, "message": "synthetic_test artifact cannot pass live delivery gate"})
        if schema_uri == zx_contracts.DEFAULT_OVERRIDE_SCHEMA:
            res = zx_contracts.verify_default_override(
                doc,
                rule_catalog or {},
                expected_task_id=expected_task_id,
                expected_action_id=expected_action_id,
                now=current,
            )
            if not res.get("accepted"):
                findings.append({
                    "level": "error",
                    "code": "INVALID_OVERRIDE",
                    "path": rel,
                    "message": ",".join(res.get("reasons") or ["override_rejected"]),
                })
        if doc.get("placeholder") is True:
            findings.append({"level": "warning", "code": "PLACEHOLDER_FLAG", "path": rel, "message": "artifact marked as placeholder"})

    return {
        "verdict": verdicts.aggregate(findings),
        "checked_files": checked,
        "registry_count": len(schemas),
        "findings": findings,
        "boundary": "Checks non-empty deliverables, registry membership, schema required/const/type rules, override bindings and watermarks; does not verify external business receipts.",
    }
