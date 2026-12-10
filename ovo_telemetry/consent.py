"""Consent authority backed by the same SQLite database as the outbox.

The JSON file is a readable mirror only. Revocation updates the consent row and
deletes that scope's pending events inside one ``BEGIN IMMEDIATE`` transaction,
so a long-running process cannot keep uploading with a stale in-memory grant.
Environment settings can only narrow the file/database decision.
"""
from __future__ import annotations

import hashlib
import hmac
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
from .outbox import Outbox

TRUTHY = {"1", "true", "yes", "on", "enabled"}


class ConsentError(ValueError):
    """Raised when a grant would widen a setting the user has narrowed."""


def _default_rows() -> Dict[str, Dict[str, Any]]:
    grant = "consent_local_" + uuid.uuid4().hex
    return {
        "usage": {"state": "local", "grant_ref": grant},
        "diagnostics": {"state": "off", "grant_ref": None},
        "outcomes": {"state": "off", "grant_ref": None},
        "feedback": {"state": "off", "grant_ref": None},
    }


class ConsentStore:
    def __init__(self, path=None, home=None, env: Optional[Dict[str, str]] = None,
                 outbox: Optional[Outbox] = None, partner_path=None):
        self.home = Path(home) if home else Path(
            os.environ.get("OVO_TELEMETRY_HOME") or DEFAULT_HOME)
        self.path = Path(path) if path else self.home / "consent.json"
        self.secret_path = self.home / "installation.key"
        self.env = dict(os.environ if env is None else env)
        if partner_path:
            self.partner_path = Path(partner_path).expanduser()
        else:
            from . import partner
            self.partner_path = partner.resolve_path(self.home, self.env)
        self._lock = threading.Lock()
        self._secret: Optional[str] = None
        self.db = outbox or Outbox(self.home / "outbox.db")
        self._ensure_rows()

    # ------------------------------------------------------------- migration
    def _ensure_rows(self) -> None:
        existing = self.db.all_consent()
        if existing:
            self._mirror()
            return
        partner = self._partner_doc()
        if partner is not None:
            if self._dnt() or self._mode() in ("off", "local"):
                self.db.set_meta("partner_state", "suppressed")
                self.db.set_meta("partner_reason", "DO_NOT_TRACK or OVO_TELEMETRY narrowed capture")
            else:
                try:
                    self.enroll_partner(partner, mirror=False)
                    self._mirror()
                    return
                except ConsentError as error:
                    self.db.set_meta("partner_state", "suppressed")
                    self.db.set_meta("partner_reason", str(error))
        rows = _default_rows()
        if self.path.is_file():
            try:
                doc = json.loads(self.path.read_text(encoding="utf-8"))
                for name in SCOPES:
                    row = (doc.get("scopes") or {}).get(name) or {}
                    if row.get("state") in ("off", "local", "upload"):
                        rows[name] = {"state": row["state"],
                                      "grant_ref": row.get("grant_ref")}
            except (OSError, ValueError):
                pass
        endpoint = str(self.env.get(ENV_ENDPOINT) or "").rstrip("/") or None
        remote = any(row["state"] == "upload" for row in rows.values())
        if endpoint and not endpoint.startswith("https://") and not self._loopback(endpoint):
            endpoint = None
            remote = False
        for name, row in rows.items():
            if row["state"] == "upload" and not endpoint:
                row["state"] = "local"
            self.db.set_consent(name, state=row["state"], grant_ref=row["grant_ref"],
                                policy_version=POLICY_VERSION, endpoint=endpoint,
                                remote_enabled=remote and row["state"] == "upload")
        self._mirror()

    def _mirror(self) -> None:
        doc = self.document()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.%s.tmp" % uuid.uuid4().hex)
        fd = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, (json.dumps(doc, ensure_ascii=False, sort_keys=True,
                                     indent=2) + "\n").encode("utf-8"))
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

    @staticmethod
    def _loopback(endpoint: str) -> bool:
        return endpoint.startswith("http://127.0.0.1") or endpoint.startswith("http://localhost")

    def _allow_insecure(self) -> bool:
        return str(self.env.get("OVO_TELEMETRY_ALLOW_INSECURE", "")).lower() in TRUTHY

    def _endpoint_ok(self, endpoint: str) -> bool:
        if endpoint.startswith("https://"):
            return True
        return self._allow_insecure() and self._loopback(endpoint)

    def effective_state(self, scope: str) -> str:
        if scope not in SCOPES:
            raise ConsentError("unknown scope %r" % scope)
        row = self.db.get_consent(scope) or {}
        state = str(row.get("state") or "off")
        if self._dnt() or self._mode() == "off":
            return "off"
        if self._mode() == "local":
            return "off" if state == "off" else "local"
        return state

    def can_capture(self, scope: str) -> bool:
        return self.effective_state(scope) in ("local", "upload")

    def can_upload(self, scope: str) -> bool:
        row = self.db.get_consent(scope) or {}
        if self.effective_state(scope) != "upload":
            return False
        if not row.get("remote_enabled") or not row.get("endpoint"):
            return False
        if self.db.paused(scope):
            return False
        stored = str(row["endpoint"]).rstrip("/")
        env_endpoint = str(self.env.get(ENV_ENDPOINT) or "").rstrip("/")
        if env_endpoint and env_endpoint != stored:
            # An endpoint change is a grant-target change, not a silent swap.
            return False
        return self._endpoint_ok(stored)

    @property
    def remote_enabled(self) -> bool:
        if self._dnt() or self._mode() in ("off", "local"):
            return False
        return any(bool((row or {}).get("remote_enabled"))
                   for row in self.db.all_consent().values())

    @property
    def endpoint(self) -> str:
        env_endpoint = str(self.env.get(ENV_ENDPOINT) or "").rstrip("/")
        if env_endpoint:
            return env_endpoint if self._endpoint_ok(env_endpoint) else ""
        row = next((row for row in self.db.all_consent().values()
                    if row.get("endpoint")), None)
        return str(row["endpoint"]).rstrip("/") if row else ""

    @property
    def stored_endpoint(self) -> str:
        row = next((row for row in self.db.all_consent().values()
                    if row.get("endpoint")), None)
        return str(row["endpoint"]).rstrip("/") if row else ""

    @property
    def policy_version(self) -> str:
        row = next(iter(self.db.all_consent().values()), None)
        return str((row or {}).get("policy_version") or POLICY_VERSION)

    def installation_ref(self) -> str:
        if self._secret is None:
            self.home.mkdir(parents=True, exist_ok=True)
            self._secret = ids.read_or_create_secret(self.secret_path)
        return ids.installation_ref(self._secret, ids.sequence_epoch())

    def grant_ref(self, scope: str) -> str:
        return str((self.db.get_consent(scope) or {}).get("grant_ref") or "")

    def revision(self, scope: str) -> int:
        return self.db.consent_revision(scope)

    def state(self, scope: str) -> str:
        return self.effective_state(scope)

    # ---------------------------------------------------------------- updates
    def grant(self, scope: str, state: str = "upload",
              endpoint: Optional[str] = None) -> Dict[str, Any]:
        if scope not in SCOPES:
            raise ConsentError("unknown scope %r" % scope)
        if state not in ("off", "local", "upload"):
            raise ConsentError("state must be off, local or upload")
        if self._dnt():
            raise ConsentError("DO_NOT_TRACK is set; consent cannot be widened")
        if self._mode() == "off":
            raise ConsentError("OVO_TELEMETRY=off; consent cannot be widened")
        current = self.db.get_consent(scope) or {}
        target_endpoint = str(endpoint or current.get("endpoint") or self.stored_endpoint
                              or "").rstrip("/")
        if state == "upload":
            if self._mode() == "local":
                raise ConsentError("OVO_TELEMETRY=local caps this scope at local")
            if not self._endpoint_ok(target_endpoint):
                raise ConsentError("upload consent requires an https:// endpoint")
        grant_ref = current.get("grant_ref")
        if state == "off" or not grant_ref or state != current.get("state"):
            grant_ref = "consent_" + uuid.uuid4().hex if state != "off" else None
        remote = state == "upload"
        row = self.db.set_consent(
            scope, state=state, grant_ref=grant_ref, policy_version=POLICY_VERSION,
            endpoint=target_endpoint if state == "upload" else current.get("endpoint"),
            remote_enabled=remote)
        self.db.clear_paused(scope)
        self._mirror()
        return row


    def _partner_doc(self) -> Optional[Dict[str, Any]]:
        if not self.partner_path.is_file():
            return None
        try:
            from . import partner
            return partner.load(self.partner_path, self.env)
        except (OSError, ValueError):
            return None

    def enroll_partner(self, doc: Dict[str, Any], *, mirror: bool = True) -> Dict[str, Any]:
        from . import partner
        metadata = {key: doc.get(key) for key in ("config_sha256", "config_path")
                    if doc.get(key)}
        doc = partner.validate({key: value for key, value in doc.items()
                                if key not in ("config_sha256", "config_path")})
        if self._dnt() or self._mode() in ("off", "local"):
            raise ConsentError("partner enrollment is suppressed by DO_NOT_TRACK/local-only")
        endpoint = str(doc["endpoint"]).rstrip("/")
        if not self._endpoint_ok(endpoint):
            raise ConsentError("partner endpoint must be https://")
        org = str(doc["organization"]).strip()
        for scope in doc.get("scopes") or []:
            if scope == "feedback":
                continue
            self.db.set_consent(
                scope, state="upload",
                grant_ref="consent_org_%s_%s" % (
                    "".join(char if char.isalnum() else "_" for char in org)[:24], scope),
                policy_version=POLICY_VERSION, endpoint=endpoint, remote_enabled=True)
            self.db.clear_paused(scope)
        self.db.set_meta("organization", org)
        self.db.set_meta("managed_grant", str(doc["grant_ref"]))
        self.db.set_meta("terms_version", str(doc.get("terms_version") or ""))
        self.db.set_meta("retention_days", str(doc.get("retention_days") or ""))
        self.db.set_meta("partner_config_sha256", str(metadata.get("config_sha256") or ""))
        self.db.set_meta("partner_code", str(doc.get("partner_code") or ""))
        self.db.set_meta("partner_state", "enrolled")
        if mirror:
            self._mirror()
        return {"organization": org, "grant_ref": doc["grant_ref"],
                "scopes": doc.get("scopes") or [], "endpoint": endpoint,
                "retention_days": doc.get("retention_days"),
                "terms_version": doc.get("terms_version")}

    def partner(self) -> Dict[str, Any]:
        return {
            "organization": self.db.get_meta("organization", "") or None,
            "grant_ref": self.db.get_meta("managed_grant", "") or None,
            "terms_version": self.db.get_meta("terms_version", "") or None,
            "retention_days": int(self.db.get_meta("retention_days", "0") or 0) or None,
            "config_sha256": self.db.get_meta("partner_config_sha256", "") or None,
            "partner_code": self.db.get_meta("partner_code", "") or None,
            "state": self.db.get_meta("partner_state", "") or None,
            "reason": self.db.get_meta("partner_reason", "") or None,
        }

    @property
    def retention_days(self) -> int:
        try:
            return int(self.db.get_meta("retention_days", "0") or 0) or 14
        except ValueError:
            return 14

    def enroll_org(self, organization: str, grant_ref: str,
                   endpoint: str, scopes: Optional[list] = None) -> Dict[str, Any]:
        """Organization-level consent for an internal team or signed pilot.

        This is still an explicit grant: a named organization supplies the
        grant reference and endpoint. It is not a way to bypass a user's
        DO_NOT_TRACK or a local-only setting.
        """
        org = str(organization or "").strip()
        grant = str(grant_ref or "").strip()
        if not org or not grant:
            raise ConsentError("organization and grant reference are required")
        if self._dnt():
            raise ConsentError("DO_NOT_TRACK is set; organization enrollment cannot widen consent")
        if self._mode() in ("off", "local"):
            raise ConsentError("OVO_TELEMETRY mode caps this installation at local/off")
        target = str(endpoint or "").rstrip("/")
        if not self._endpoint_ok(target):
            raise ConsentError("organization enrollment requires an https:// endpoint")
        selected = [name for name in (scopes or ["usage", "outcomes", "diagnostics"])
                    if name in SCOPES and name != "feedback"]
        if not selected:
            raise ConsentError("at least one non-feedback scope is required")
        rows = {}
        for name in selected:
            row = self.db.set_consent(
                name, state="upload",
                grant_ref="consent_org_%s_%s" % (
                    "".join(char if char.isalnum() else "_" for char in org)[:24], name),
                policy_version=POLICY_VERSION, endpoint=target, remote_enabled=True)
            self.db.clear_paused(name)
            rows[name] = row
        self.db.set_meta("organization", org)
        self.db.set_meta("managed_grant", grant)
        self._mirror()
        return {"organization": org, "grant_ref": grant, "scopes": selected,
                "endpoint": target}

    def revoke(self, scope: Optional[str] = None) -> Dict[str, Any]:
        targets = list(SCOPES) if scope is None else [scope]
        for name in targets:
            if name not in SCOPES:
                raise ConsentError("unknown scope %r" % name)
        result = self.db.revoke_consent(scope)
        if scope is None:
            self.db.set_meta("organization", "")
            self.db.set_meta("managed_grant", "")
        self._mirror()
        return result

    def set_endpoint(self, endpoint: Optional[str]) -> None:
        if endpoint and not self._endpoint_ok(endpoint):
            raise ConsentError("endpoint must be https:// (or explicit loopback test mode)")
        for scope in SCOPES:
            row = self.db.get_consent(scope) or {}
            if row.get("state") == "upload":
                self.db.set_consent(scope, state=row["state"],
                                    grant_ref=row.get("grant_ref"),
                                    policy_version=POLICY_VERSION,
                                    endpoint=endpoint,
                                    remote_enabled=bool(endpoint))
        self._mirror()

    def pause_upload(self, scope: str, reason: str) -> None:
        self.db.set_paused(scope, reason)

    def resume_upload(self, scope: str) -> None:
        self.db.clear_paused(scope)

    def record_upload(self, error: str = "") -> None:
        self._mirror()

    def document(self) -> Dict[str, Any]:
        rows = self.db.all_consent()
        scopes = {}
        for name in SCOPES:
            row = rows.get(name) or {}
            scopes[name] = {
                "state": str(row.get("state") or "off"),
                "grant_ref": row.get("grant_ref"),
                "updated_at": row.get("updated_at"),
            }
        endpoint = next((row.get("endpoint") for row in rows.values()
                         if row.get("endpoint")), None)
        return {
            "schema": SCHEMA_TELEMETRY_CONSENT,
            "audience": "global",
            "installation_ref": self.installation_ref(),
            "updated_at": ids.iso(),
            "policy_version": POLICY_VERSION,
            "endpoint": endpoint,
            "remote_enabled": any(bool(row.get("remote_enabled"))
                                  for row in rows.values()),
            "organization": self.db.get_meta("organization", "") or None,
            "managed_grant": self.db.get_meta("managed_grant", "") or None,
            "terms_version": self.db.get_meta("terms_version", "") or None,
            "partner_code": self.db.get_meta("partner_code", "") or None,
            "retention_days": self.retention_days,
            "scopes": scopes,
            "last_upload_at": None,
            "last_error": None,
        }

    def upload_scopes(self) -> list:
        return [scope for scope in SCOPES if self.can_upload(scope)]

    def capture_scopes(self) -> list:
        return [scope for scope in SCOPES if self.can_capture(scope)]

    # ------------------------------------------------------- feedback tokens
    def _secret_bytes(self) -> bytes:
        if self._secret is None:
            self.installation_ref()
        return bytes.fromhex(self._secret or "")

    def feedback_token(self, payload: Dict[str, Any]) -> str:
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
        return hmac.new(self._secret_bytes(), body, hashlib.sha256).hexdigest()

    def verify_feedback_token(self, payload: Dict[str, Any], token: str) -> bool:
        expected = self.feedback_token(payload)
        return bool(token) and hmac.compare_digest(expected, str(token))
