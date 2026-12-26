"""Strict Schema URI audit for deliverable JSON files."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


def load_registered_schemas(ovo_lab_root: Path) -> Dict[str, Any]:
    doc = json.loads((Path(ovo_lab_root) / "contracts" / "family-schemas.json").read_text(encoding="utf-8"))
    return doc.get("schemas") or {}


def audit_deliverable_schemas(workspace: Path, ovo_lab_root: Path) -> Dict[str, Any]:
    workspace = Path(workspace)
    schemas = load_registered_schemas(ovo_lab_root)
    root = workspace / "deliverables"
    unregistered: List[Dict[str, str]] = []
    invalid_json: List[Dict[str, str]] = []
    checked = 0
    for path in sorted(root.rglob("*.json")) if root.is_dir() else []:
        checked += 1
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            invalid_json.append({"path": str(path.relative_to(workspace)), "error": str(exc)[:200]})
            continue
        if isinstance(doc, dict) and "schema" in doc:
            value = doc["schema"]
            if not isinstance(value, str) or value not in schemas:
                unregistered.append({"path": str(path.relative_to(workspace)), "schema": str(value)})
    return {
        "checked": checked,
        "unregistered": unregistered,
        "invalid_json": invalid_json,
        "ok": not unregistered and not invalid_json,
    }
