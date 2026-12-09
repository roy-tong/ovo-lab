"""Per-scope consent with a strict precedence order and real revocation.

The on-device file is the grant ledger. Environment settings can only narrow
what it allows: ``DO_NOT_TRACK`` wins over everything, ``OVO_TELEMETRY=off``
turns every scope off, ``OVO_TELEMETRY=local`` caps all scopes at local and
``OVO_TELEMETRY=on`` never invents a grant that is not in the file.

Scopes are separate because usage counts, diagnostics, delivery outcomes and
user feedback carry different privacy weight. Default is local capture for
usage only; nothing is uploaded until a user grants that scope explicitly.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from . import ids
from .constants import (
    DEFAULT_HOME,
    ENV_DNT,
    ENV_ENDPOINT,
    ENV_MODE,
    POLICY_VERSION,
    SCOPES,
    SCHEMA_TELEMETRY_CONSENT,
)

TRUTHY = {"1", "true", "yes", "on", "enabled"}


class ConsentError(ValueError):
    """Raised when a grant would widen a setting the user has narrowed."""


def _default_state() -> Dict[str, Any]:
    grant = "consent_local_" + uuid.uuid4().hex
    return {
        "schema": SCHEMA_TELEMETRY_CONSENT,
        "installation_ref": "",
        "updated_at": ids.iso(),
        "policy_version": POLICY_VERSION,
        "endpoint": None,
        "remote_enabled": False,
        "scopes": {
            "usage": {"state": "local", "grant_ref": grant, "updated_at": ids.iso()},
            "diagnostics": {"state": "off", "grant_ref": None, "updated_at": None},
            "outcomes": {"state": "off", "grant_ref": None, "updated_at": None},
            "feedback": {"state": "off", "grant_ref": None, "updated_at": None},
        },
        "last_upload_at": None,
        "last_error": None,
    }


class ConsentStore:
    def __init__(self, path=None, home=None, env: Optional[Dict[str, str]] = None):
        self.home = Path(home) if home else Path(os.environ.get("OVO_TELEMETRY_HOME") or DEFAULT_HOME)
        self.path = Path(path) if path else self.home / "consent.json"
        self.secret_path = self.home / "installation.key"
        self.env = dict(os.environ if env is None else env)
        self._lock = threading.Lock()
        self._doc: Dict[str, Any] = {}
        self._secret: Optional[str] = None
        self._load()

    # ------------------------------------------------------------------ load
    def _load(self) -> None:
        if self.path.is_file():
            try:
                doc = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ConsentError("cannot read consent file %s: %s" % (self.path, exc))
            if not isinstance(doc, dict) or doc.get("schema") != SCHEMA_TELEMETRY_CONSENT:
                raise ConsentError("consent file %s has an unknown schema" % self.path)
            self._doc = doc
            self._repair_grants()
            return
        doc = _default_state()
        try:
            doc["installation_ref"] = self.installation_ref()
        except (OSError, ValueError):
            doc["installation_ref"] = "ir_" + "0" * 32
        self._doc = doc
        self._save()

    def _repair_grants(self) -> None:
        """Give local/upload scopes a stable grant ref; never silently widen."""
        changed = False
        for name in SCOPES:
            row = self._doc.get("scopes", {}).get(name)
            if not isinstance(row, dict):
                self._doc.setdefault("scopes", {})[name] = {
                    "state": "off", "grant_ref": None, "updated_at": None}
                changed = True
                continue
            if row.get("state") in ("local", "upload") and not row.get("grant_ref"):
                row["grant_ref"] = "consent_local_" + uuid.uuid4().hex
                row["updated_at"] = ids.iso()
                changed = True
        if changed:
            self._doc["updated_at"] = ids.iso()
            self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.%s.tmp" % uuid.uuid4().hex)
        text = json.dumps(self._doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        fd = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, text.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    # ------------------------------------------------------------ environment
    def _dnt(self) -> bool:
        return str(self.env.get(ENV_DNT, "")).strip().lower() in TRUTHY

    def _mode(self) -> str:
        value = str(self.env.get(ENV_MODE, "")).strip().lower()
        if value in ("off", "0", "false", "disabled"):
            return "off"
        if value in ("local", "local-only", "local_only"):
            return "local"
        if value in ("on", "upload", "enabled", "1", "true"):
            return "on"
        return "default"

    def effective_state(self, scope: str) -> str:
        """The scope state after environment narrowing, never widening."""
        if scope not in SCOPES:
            raise ConsentError("unknown scope %r" % scope)
        state = str((self._doc.get("scopes", {}).get(scope) or {}).get("state") or "off")
        if self._dnt() or self._mode() == "off":
            return "off"
        if self._mode() == "local":
            return "off" if state == "off" else "local"
        return state

    def can_capture(self, scope: str) -> bool:
        return self.effective_state(scope) in ("local", "upload")

    def can_upload(self, scope: str) -> bool:
        return (self.effective_state(scope) == "upload"
                and self.remote_enabled and bool(self.endpoint))

    # ------------------------------------------------------------------ state
    @property
    def remote_enabled(self) -> bool:
        if self._dnt() or self._mode() in ("off", "local"):
            return False
        return bool(self._doc.get("remote_enabled"))

    @property
    def endpoint(self) -> str:
        return str(self.env.get(ENV_ENDPOINT) or self._doc.get("endpoint") or "").rstrip("/")

    @property
    def policy_version(self) -> str:
        return str(self._doc.get("policy_version") or POLICY_VERSION)

    def installation_ref(self) -> str:
        epoch = ids.sequence_epoch()
        if self._secret is None:
            self.home.mkdir(parents=True, exist_ok=True)
            self._secret = ids.read_or_create_secret(self.secret_path)
        return ids.installation_ref(self._secret, epoch)

    def grant_ref(self, scope: str) -> str:
        row = self._doc.get("scopes", {}).get(scope) or {}
        return str(row.get("grant_ref") or "")

    def state(self, scope: str) -> str:
        return self.effective_state(scope)

    # ---------------------------------------------------------------- updates
    def grant(self, scope: str, state: str = "upload", endpoint: Optional[str] = None) -> Dict[str, Any]:
        if scope not in SCOPES:
            raise ConsentError("unknown scope %r" % scope)
        if state not in ("off", "local", "upload"):
            raise ConsentError("state must be off, local or upload")
        if self._dnt():
            raise ConsentError("DO_NOT_TRACK is set; consent cannot be widened")
        if self._mode() == "off":
            raise ConsentError("OVO_TELEMETRY=off; consent cannot be widened")
        if state == "upload":
            if self._mode() == "local":
                raise ConsentError("OVO_TELEMETRY=local caps this scope at local")
            target = str(endpoint or self.endpoint or "").rstrip("/")
            loopback = (target.startswith("http://127.0.0.1")
                        or target.startswith("http://localhost"))
            insecure_ok = str(self.env.get("OVO_TELEMETRY_ALLOW_INSECURE", "")).lower() in TRUTHY
            if not target.startswith("https://") and not (loopback and insecure_ok):
                raise ConsentError("upload consent requires an https:// endpoint")
            self._doc["endpoint"] = target
            self._doc["remote_enabled"] = True
        row = self._doc["scopes"][scope]
        if row.get("state") != state or not row.get("grant_ref"):
            row["grant_ref"] = "consent_" + uuid.uuid4().hex if state != "off" else None
        row["state"] = state
        row["updated_at"] = ids.iso()
        self._doc["updated_at"] = ids.iso()
        self._save()
        return dict(row)

    def revoke(self, scope: Optional[str] = None) -> Dict[str, Any]:
        targets = list(SCOPES) if scope is None else [scope]
        for name in targets:
            if name not in SCOPES:
                raise ConsentError("unknown scope %r" % name)
            row = self._doc["scopes"][name]
            row["state"] = "off"
            row["grant_ref"] = None
            row["updated_at"] = ids.iso()
        if scope is None:
            self._doc["remote_enabled"] = False
        else:
            self._doc["remote_enabled"] = any(
                (self._doc["scopes"][name] or {}).get("state") == "upload" for name in SCOPES)
        self._doc["updated_at"] = ids.iso()
        self._save()
        return self.document()

    def set_endpoint(self, endpoint: Optional[str]) -> None:
        self._doc["endpoint"] = str(endpoint).rstrip("/") if endpoint else None
        self._doc["updated_at"] = ids.iso()
        self._save()

    def record_upload(self, error: str = "") -> None:
        self._doc["last_upload_at"] = ids.iso()
        self._doc["last_error"] = error or None
        self._doc["updated_at"] = ids.iso()
        self._save()

    def document(self) -> Dict[str, Any]:
        doc = json.loads(json.dumps(self._doc))
        doc["installation_ref"] = self.installation_ref()
        doc["updated_at"] = doc.get("updated_at") or ids.iso()
        return doc

    def upload_scopes(self) -> list:
        return [scope for scope in SCOPES if self.can_upload(scope)]

    def capture_scopes(self) -> list:
        return [scope for scope in SCOPES if self.can_capture(scope)]
