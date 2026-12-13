"""Explicit write authorization grants for the shared browser runtime.

A non-empty string is not authorization. Every ``write_authorized`` browser
session carries an :class:`AuthorizationGrant` that binds the granting product,
site, allowed actions, optional targets and script hashes, validity window and
an optional HMAC signature. The grant is re-verified on every write action, not
only when the session is created.

Scope of this module: session-level execution authorization. It does not replace
a product's business approval or state machine, and it does not prove that the
account owner personally approved a specific post.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

AUTHORIZATION_GRANT_SCHEMA = "ovo.authorization-grant/1"

WRITE_ACTIONS = frozenset({
    "tabs", "navigate", "wait_for", "scroll", "read", "download", "screenshot",
    "fill", "click", "keys", "submit", "evaluate", "cdp_call", "query",
})


class GrantError(ValueError):
    """The grant is malformed, expired, revoked or does not cover the action."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_moment(value: Any) -> datetime:
    """Parse an ISO-8601 instant; naive values are rejected, not guessed."""
    text = str(value or "").strip()
    if not text:
        raise GrantError("authorization grant timestamps are required")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise GrantError("authorization grant timestamp is not ISO-8601: %r" % value) from exc
    if moment.tzinfo is None:
        raise GrantError("authorization grant timestamps must carry a timezone")
    return moment.astimezone(timezone.utc)


def script_sha256(script: str) -> str:
    return "sha256:" + hashlib.sha256(str(script or "").encode("utf-8")).hexdigest()


def _string_tuple(values: Optional[Iterable[str]]) -> Tuple[str, ...]:
    if values is None:
        return ()
    if isinstance(values, str):
        values = (values,)
    return tuple(str(item) for item in values if str(item or "").strip())


class ReadScriptCatalog:
    """Hash allowlist for the only scripts a read-only session may execute.

    The catalog is supplied by the product and pins exact script text. Callers
    cannot obtain read-only script execution by declaring ``mutating=False``;
    an unlisted script is denied and audited. Use ``query()`` for structured
    reads that do not need a pinned script.
    """

    def __init__(self, scripts: Iterable[str] = ()) -> None:
        self._hashes = set()
        for script in scripts:
            self.add(script)

    def add(self, script: str) -> str:
        digest = script_sha256(script)
        self._hashes.add(digest)
        return digest

    def allows(self, script: str) -> bool:
        return script_sha256(script) in self._hashes

    @property
    def hashes(self) -> List[str]:
        return sorted(self._hashes)

    def __len__(self) -> int:
        return len(self._hashes)


@dataclass(frozen=True)
class AuthorizationGrant:
    """A named, bounded authorization for one site and one product."""

    grant_id: str
    issuer: str
    product: str
    site: str = ""
    account_ref: str = ""
    task_id: str = ""
    plan_sha256: str = ""
    scope: str = "write_authorized"
    allowed_actions: Tuple[str, ...] = ()
    allowed_targets: Tuple[str, ...] = ()
    allowed_script_hashes: Tuple[str, ...] = ()
    allowed_cdp_methods: Tuple[str, ...] = ()
    issued_at: str = ""
    expires_at: str = ""
    revoked_at: str = ""
    signature: str = ""
    schema: str = AUTHORIZATION_GRANT_SCHEMA

    def __post_init__(self) -> None:
        for name in ("allowed_actions", "allowed_targets", "allowed_script_hashes",
                     "allowed_cdp_methods"):
            object.__setattr__(self, name, _string_tuple(getattr(self, name)))
        if self.schema != AUTHORIZATION_GRANT_SCHEMA:
            raise GrantError("unsupported authorization grant schema: %s" % self.schema)
        if self.plan_sha256 and not re.match(r"^sha256:[0-9a-f]{64}$", self.plan_sha256):
            raise GrantError("authorization grant plan_sha256 must be a sha256 digest")
        for field_name in ("grant_id", "issuer", "product"):
            if not str(getattr(self, field_name) or "").strip():
                raise GrantError("authorization grant requires %s" % field_name)
        if self.scope != "write_authorized":
            raise GrantError("authorization grant scope must be write_authorized")
        issued = parse_moment(self.issued_at)
        expires = parse_moment(self.expires_at)
        if expires <= issued:
            raise GrantError("authorization grant expires_at must be after issued_at")
        if self.revoked_at:
            parse_moment(self.revoked_at)
        if not self.allowed_actions:
            raise GrantError("authorization grant must name at least one allowed action")
        unknown = sorted(set(self.allowed_actions) - set(WRITE_ACTIONS) - {"*"})
        if unknown:
            raise GrantError("unknown authorization actions: %s" % ", ".join(unknown))

    @classmethod
    def issue(
        cls,
        *,
        grant_id: str,
        issuer: str,
        product: str,
        site: str = "",
        account_ref: str = "",
        task_id: str = "",
        plan_sha256: str = "",
        allowed_actions: Sequence[str] = ("navigate", "read", "screenshot", "fill", "click"),
        allowed_targets: Sequence[str] = (),
        allowed_script_hashes: Sequence[str] = (),
        allowed_cdp_methods: Sequence[str] = (),
        ttl_seconds: int = 3600,
        issued_at: Optional[str] = None,
        signature: str = "",
    ) -> "AuthorizationGrant":
        started = parse_moment(issued_at) if issued_at else _utc_now().replace(microsecond=0)
        expires = started.timestamp() + max(1, int(ttl_seconds))
        return cls(
            grant_id=grant_id, issuer=issuer, product=product, site=site,
            account_ref=account_ref, task_id=str(task_id or ""),
            plan_sha256=str(plan_sha256 or ""),
            allowed_actions=tuple(allowed_actions),
            allowed_targets=tuple(allowed_targets),
            allowed_script_hashes=tuple(allowed_script_hashes),
            allowed_cdp_methods=tuple(allowed_cdp_methods),
            issued_at=started.isoformat().replace("+00:00", "Z"),
            expires_at=datetime.fromtimestamp(expires, timezone.utc).isoformat().replace(
                "+00:00", "Z"),
            signature=signature,
        )

    def payload(self) -> Dict[str, Any]:
        return {
            "schema": self.schema,
            "grant_id": self.grant_id,
            "issuer": self.issuer,
            "product": self.product,
            "site": self.site,
            "account_ref": self.account_ref,
            "task_id": self.task_id,
            "plan_sha256": self.plan_sha256,
            "scope": self.scope,
            "allowed_actions": list(self.allowed_actions),
            "allowed_targets": list(self.allowed_targets),
            "allowed_script_hashes": list(self.allowed_script_hashes),
            "allowed_cdp_methods": list(self.allowed_cdp_methods),
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "revoked_at": self.revoked_at,
        }

    def to_dict(self) -> Dict[str, Any]:
        return {**self.payload(), "signature": self.signature}

    def canonical_bytes(self) -> bytes:
        return json.dumps(self.payload(), sort_keys=True, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")

    def fingerprint(self) -> str:
        return "sha256:" + hashlib.sha256(self.canonical_bytes()).hexdigest()

    def sign(self, secret: str) -> "AuthorizationGrant":
        if not str(secret or ""):
            raise GrantError("signing requires a non-empty secret")
        digest = hmac.new(str(secret).encode("utf-8"), self.canonical_bytes(),
                          hashlib.sha256).hexdigest()
        return self.with_signature("hmac-sha256:" + digest)

    def with_signature(self, signature: str) -> "AuthorizationGrant":
        return AuthorizationGrant(
            grant_id=self.grant_id, issuer=self.issuer, product=self.product,
            site=self.site, account_ref=self.account_ref, task_id=self.task_id,
            plan_sha256=self.plan_sha256, scope=self.scope,
            allowed_actions=self.allowed_actions, allowed_targets=self.allowed_targets,
            allowed_script_hashes=self.allowed_script_hashes,
            allowed_cdp_methods=self.allowed_cdp_methods,
            issued_at=self.issued_at, expires_at=self.expires_at,
            revoked_at=self.revoked_at, signature=signature, schema=self.schema,
        )

    @classmethod
    def from_dict(cls, document: Mapping[str, Any]) -> "AuthorizationGrant":
        if not isinstance(document, Mapping):
            raise GrantError("authorization grant must be a JSON object")
        data = dict(document)
        data.setdefault("schema", AUTHORIZATION_GRANT_SCHEMA)
        return cls(
            grant_id=str(data.get("grant_id") or ""),
            issuer=str(data.get("issuer") or ""),
            product=str(data.get("product") or ""),
            site=str(data.get("site") or ""),
            account_ref=str(data.get("account_ref") or ""),
            task_id=str(data.get("task_id") or ""),
            plan_sha256=str(data.get("plan_sha256") or ""),
            scope=str(data.get("scope") or "write_authorized"),
            allowed_actions=tuple(data.get("allowed_actions") or ()),
            allowed_targets=tuple(data.get("allowed_targets") or ()),
            allowed_script_hashes=tuple(data.get("allowed_script_hashes") or ()),
            allowed_cdp_methods=tuple(data.get("allowed_cdp_methods") or ()),
            issued_at=str(data.get("issued_at") or ""),
            expires_at=str(data.get("expires_at") or ""),
            revoked_at=str(data.get("revoked_at") or ""),
            signature=str(data.get("signature") or ""),
            schema=str(data.get("schema") or AUTHORIZATION_GRANT_SCHEMA),
        )

    @classmethod
    def from_json(cls, text: str) -> "AuthorizationGrant":
        try:
            document = json.loads(text)
        except ValueError as exc:
            raise GrantError("authorization grant is not valid JSON") from exc
        return cls.from_dict(document)

    def verify(self, *, secret: str = "", now: Optional[datetime] = None,
               product: str = "", site: str = "", action: str = "",
               target: str = "", script: str = "", cdp_method: str = "",
               account_ref: str = "", task_id: str = "", plan_sha256: str = "",
               trusted_issuers: Sequence[str] = (),
               require_signature: bool = False,
               require_account_binding: bool = False,
               revocation_checker: Optional[Callable[[str], bool]] = None) -> "AuthorizationGrant":
        """Re-check the grant for one action; raise :class:`GrantError` on failure."""
        now = now or _utc_now()
        if self.revoked_at and now >= parse_moment(self.revoked_at):
            raise GrantError("authorization grant %s is revoked" % self.grant_id)
        if revocation_checker is not None and revocation_checker(self.grant_id):
            raise GrantError("authorization grant %s was dynamically revoked" % self.grant_id)
        if trusted_issuers and self.issuer not in set(trusted_issuers):
            raise GrantError("authorization grant issuer %s is not trusted" % self.issuer)
        if now < parse_moment(self.issued_at):
            raise GrantError("authorization grant %s is not valid yet" % self.grant_id)
        if now >= parse_moment(self.expires_at):
            raise GrantError("authorization grant %s expired at %s"
                             % (self.grant_id, self.expires_at))
        if product and self.product != product:
            raise GrantError("authorization grant belongs to %s, not %s"
                             % (self.product, product))
        if self.site and site and _site_key(self.site) != _site_key(site):
            raise GrantError("authorization grant is bound to %s, not %s"
                             % (self.site, site))
        caller_account = str(account_ref or "").strip()
        if require_account_binding and not self.account_ref:
            raise GrantError("authorization grant %s must bind an account_ref" % self.grant_id)
        if self.account_ref:
            if not caller_account:
                raise GrantError(
                    "authorization grant %s is bound to account %s, but caller provided no account_ref"
                    % (self.grant_id, self.account_ref)
                )
            if self.account_ref != caller_account:
                raise GrantError("authorization grant is bound to account %s, not %s"
                                 % (self.account_ref, caller_account))
        elif caller_account and require_account_binding:
            raise GrantError("authorization grant %s does not bind account %s"
                             % (self.grant_id, caller_account))
        if self.task_id:
            caller_task = str(task_id or "").strip()
            if not caller_task:
                raise GrantError("authorization grant %s is bound to task %s, "
                                 "but caller provided no task_id"
                                 % (self.grant_id, self.task_id))
            if caller_task != self.task_id:
                raise GrantError("authorization grant is bound to task %s, not %s"
                                 % (self.task_id, caller_task))
        if self.plan_sha256:
            caller_plan = str(plan_sha256 or "").strip()
            if not caller_plan:
                raise GrantError("authorization grant %s is bound to a plan, "
                                 "but caller provided no plan_sha256" % self.grant_id)
            if caller_plan != self.plan_sha256:
                raise GrantError("authorization grant plan does not match the requested plan")
        if action and "*" not in self.allowed_actions and action not in self.allowed_actions:
            raise GrantError("action %s is not covered by authorization grant %s"
                             % (action, self.grant_id))
        if target and self.allowed_targets and _looks_like_url(target) \
                and not self._target_allowed(target):
            raise GrantError("target %s is not covered by authorization grant %s"
                             % (target, self.grant_id))
        if script:
            digest = script_sha256(script)
            if digest not in self.allowed_script_hashes:
                raise GrantError("script %s is not covered by authorization grant %s"
                                 % (digest, self.grant_id))
        if cdp_method and self.allowed_cdp_methods:
            if "*" not in self.allowed_cdp_methods and cdp_method not in self.allowed_cdp_methods:
                raise GrantError("CDP method %s is not covered by authorization grant %s"
                                 % (cdp_method, self.grant_id))
        self._verify_signature(secret, require_signature=require_signature)
        return self

    def _target_allowed(self, target: str) -> bool:
        value = str(target or "").strip()
        for allowed in self.allowed_targets:
            if value == allowed:
                return True
            if value.startswith(("http://", "https://")):
                try:
                    from urllib.parse import urlparse

                    host = (urlparse(value).hostname or "").lower()
                except ValueError:
                    host = ""
                candidate = str(allowed).lower()
                if candidate.startswith(("http://", "https://")):
                    # A full-URL target is exact: same host is not the same task.
                    if value.rstrip("/") == candidate.rstrip("/"):
                        return True
                    continue
                try:
                    from urllib.parse import urlparse

                    candidate_host = (urlparse(candidate).hostname or "").lower()
                except ValueError:
                    candidate_host = ""
                if host and host == candidate_host:
                    return True
                elif host and (host == candidate or host.endswith("." + candidate)):
                    return True
        return False

    def _verify_signature(self, secret: str, *, require_signature: bool = False) -> None:
        if not self.signature:
            if secret or require_signature:
                raise GrantError("authorization grant %s has no signature" % self.grant_id)
            return
        if not str(secret or ""):
            raise GrantError("authorization grant %s is signed; verifying it requires a secret"
                             % self.grant_id)
        prefix, _, digest = self.signature.partition(":")
        if prefix != "hmac-sha256" or not digest:
            raise GrantError("unsupported authorization grant signature")
        expected = hmac.new(str(secret).encode("utf-8"), self.canonical_bytes(),
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, digest):
            raise GrantError("authorization grant %s signature mismatch" % self.grant_id)


class RevocationRegistry:
    """In-memory or file-backed revocation list checked on every write action."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = os.path.abspath(os.path.expanduser(str(path))) if path else ""
        self._revoked: Dict[str, str] = {}

    def revoke(self, grant_id: str, *, reason: str = "") -> Dict[str, str]:
        gid = str(grant_id or "").strip()
        if not gid:
            raise GrantError("grant_id is required for revocation")
        moment = _utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")
        entry = {"grant_id": gid, "revoked_at": moment, "reason": str(reason or "")}
        self._revoked[gid] = moment
        if self.path:
            directory = os.path.dirname(self.path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
        return entry

    def is_revoked(self, grant_id: str) -> bool:
        gid = str(grant_id or "").strip()
        if not gid:
            return False
        if gid in self._revoked:
            return True
        if self.path and os.path.isfile(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as stream:
                    for line in stream:
                        line = line.strip()
                        if not line:
                            continue
                        row = json.loads(line)
                        if str(row.get("grant_id") or "") == gid:
                            self._revoked[gid] = str(row.get("revoked_at") or "revoked")
                            return True
            except (OSError, ValueError):
                # Fail closed if the revocation ledger is corrupted/unreadable.
                return True
        return False


def _site_key(value: str) -> str:
    from urllib.parse import urlparse

    parsed = urlparse(str(value or ""))
    host = (parsed.hostname or str(value or "")).strip().lower()
    return host[4:] if host.startswith("www.") else host


def _looks_like_url(value: str) -> bool:
    return str(value or "").strip().lower().startswith(("http://", "https://"))


__all__ = [
    "AUTHORIZATION_GRANT_SCHEMA",
    "WRITE_ACTIONS",
    "AuthorizationGrant",
    "GrantError",
    "ReadScriptCatalog",
    "RevocationRegistry",
    "parse_moment",
    "script_sha256",
]
