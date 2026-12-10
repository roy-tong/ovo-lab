"""Partner consent file: a written agreement turned into a deployment config.

The file is not a consent bypass. It only applies on a fresh device where the
user has not made a local decision, and environment opt-outs still win.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional

from . import ids
from .constants import SCHEMA_PARTNER_CONSENT

DEFAULT_PATH = Path.home() / ".ovo" / "telemetry" / "partner.json"


def validate(doc: Any) -> Dict[str, Any]:
    from ovo_acceptance import model
    if not isinstance(doc, dict):
        raise ValueError("partner config must be an object")
    errors = model.validate_document(doc, "partner_consent")
    if errors:
        raise ValueError("partner config is invalid: %s"
                         % ", ".join("%s@%s" % (e["code"], e["path"]) for e in errors[:5]))
    return doc


def load(path=None, env: Optional[Dict[str, str]] = None) -> Optional[Dict[str, Any]]:
    env = env or {}
    target = Path(path or env.get("OVO_PARTNER_CONFIG") or DEFAULT_PATH).expanduser()
    if not target.is_file():
        return None
    doc = validate(json.loads(target.read_text(encoding="utf-8")))
    doc["config_sha256"] = hashlib.sha256(
        json.dumps(doc, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8")).hexdigest()
    doc["config_path"] = str(target)
    return doc


def build(organization: str, grant_ref: str, endpoint: str,
          scopes, retention_days: int = 30,
          terms_version: str = "partner-v1",
          signed_at: Optional[str] = None) -> Dict[str, Any]:
    doc = {
        "schema": SCHEMA_PARTNER_CONSENT,
        "organization": str(organization).strip(),
        "grant_ref": str(grant_ref).strip(),
        "endpoint": str(endpoint).rstrip("/"),
        "scopes": list(dict.fromkeys(scopes or ["usage", "outcomes", "diagnostics"])),
        "retention_days": int(retention_days),
        "terms_version": str(terms_version).strip(),
        "signed_at": signed_at or ids.iso(),
    }
    return validate(doc)


def write(path, doc: Dict[str, Any]) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                      encoding="utf-8")
    return target
