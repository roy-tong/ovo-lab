"""Unified browser & WebBridge session runtime with enforced capability scopes.

Three explicit runtime layers:
- **Transport** (``ovo_runtime.transport``, ``ovo_runtime.cdp``): wire framing,
  read-only retry, no-auto-retry writes with ``operation_id`` and
  ``IndeterminateWriteError``.
- **Execution Control** (``ovo_runtime.authorization``, ``ovo_runtime.lease``,
  ``ovo_runtime.audit``): signed/bounded ``AuthorizationGrant``, dynamic
  ``RevocationRegistry``, cross-process ``SiteLease``, session ``AuditLedger``
  linked to product operation ledgers and family traces.
- **Capability Runtime** (this module, ``BrowserSession``): enforced scope
  matrix (``read_only`` / ``download_only`` / ``write_authorized``), structured
  DOM ``query()``, allowlisted read scripts, botwall hard-stop.

Boundaries:
- Never bypasses a CAPTCHA, botwall, or interactive login challenge.
- Never stores or injects user credentials; sessions remain user-operated.
- Never lets callers obtain privileges by declaring ``mutating=False``.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterable, Optional, Sequence, Tuple

from .audit import AUDIT_ENTRY_SCHEMA, AuditLedger, _now_iso, site_key
from .authorization import (
    AuthorizationGrant,
    GrantError,
    ReadScriptCatalog,
    RevocationRegistry,
    script_sha256,
)
from .lease import SiteLease, SiteLeaseError
from .transport import (
    BrowserRuntimeError,
    ChallengeDetectedError,
    DOWNLOAD_ACTIONS,
    IDEMPOTENT_ACTIONS,
    IndeterminateWriteError,
    LaneBusyError,
    PlaywrightPageTransport,
    ScopeViolationError,
    WebBridgeTransport,
    post_json_command,
)

SCOPE_READ_ONLY = "read_only"
SCOPE_DOWNLOAD_ONLY = "download_only"
SCOPE_WRITE_AUTHORIZED = "write_authorized"
VALID_SCOPES = (SCOPE_READ_ONLY, SCOPE_DOWNLOAD_ONLY, SCOPE_WRITE_AUTHORIZED)

SCOPE_ACTIONS: Dict[str, frozenset] = {
    SCOPE_READ_ONLY: frozenset({
        "tabs", "navigate", "wait_for", "scroll", "read", "screenshot",
        "evaluate", "query", "cdp_call",
    }),
    SCOPE_DOWNLOAD_ONLY: frozenset({
        "tabs", "navigate", "wait_for", "read", "download", "screenshot",
        "evaluate", "query", "cdp_call",
    }),
    SCOPE_WRITE_AUTHORIZED: frozenset({
        "tabs", "navigate", "wait_for", "scroll", "read", "download", "screenshot",
        "fill", "click", "keys", "submit", "evaluate", "query", "cdp_call",
    }),
}

BOTWALL_TEXTS: Sequence[str] = (
    "checking your browser",
    "unusual traffic",
    "verify you are human",
    "are you a robot",
    "cloudflare",
    "attention required",
    "captcha",
    "请完成安全验证",
    "访问行为异常",
    "安全验证",
    "人机验证",
)


def detect_botwall(text: str, *, extra_patterns: Iterable[str] = ()) -> Optional[str]:
    """Return the matched botwall/challenge marker if present, else None."""
    lowered = str(text or "").lower()
    if not lowered:
        return None
    for marker in (*BOTWALL_TEXTS, *extra_patterns):
        token = str(marker).lower()
        if token and token in lowered:
            return str(marker)
    return None


class SiteLaneLock:
    """In-process site mutex; prefer :class:`ovo_runtime.lease.SiteLease` for jobs."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._active: Dict[str, str] = {}

    @contextmanager
    def acquire(self, site: str, owner: str = "session"):
        key = site_key(site)
        with self._guard:
            if key in self._active:
                raise LaneBusyError(f"site lane already locked: {key} (by {self._active[key]})")
            self._active[key] = owner
        try:
            yield key
        finally:
            with self._guard:
                self._active.pop(key, None)


class BrowserSession:
    """Scoped, audited browser session shared across OVO products.

    ``write_authorized`` requires an explicit :class:`AuthorizationGrant`, not
    a bare token. Read-only sessions may execute only scripts pinned in a
    ``ReadScriptCatalog``; arbitrary page scripts are refused. A ``SiteLease``
    keeps one job's claim on a site across processes.
    """

    def __init__(
        self,
        transport: Any,
        *,
        product: str,
        scope: str,
        site: str,
        authorization_token: str = "",
        authorization_grant: Optional[AuthorizationGrant] = None,
        grant_secret: str = "",
        account_ref: str = "",
        trusted_issuers: Sequence[str] = (),
        require_signature: bool = False,
        require_account_binding: bool = False,
        revocation_checker: Optional[Callable[[str], bool]] = None,
        read_script_catalog: Optional[ReadScriptCatalog] = None,
        audit: Optional[AuditLedger] = None,
        lane_lock: Optional[SiteLaneLock] = None,
        site_lease: Optional[SiteLease] = None,
        require_site_lease: bool = False,
        auto_renew_lease: bool = False,
        task_id: str = "",
        plan_sha256: str = "",
        family_trace_id: str = "",
        allow_environment_control: bool = False,
    ) -> None:
        if scope not in VALID_SCOPES:
            raise ValueError(f"invalid browser scope: {scope}")
        self.audit = audit if audit is not None else AuditLedger(family_trace_id=family_trace_id)
        self.product = product
        self.scope = scope
        self.site = site_key(site)
        self.account_ref = str(account_ref or "").strip()
        self.trusted_issuers = tuple(trusted_issuers or ())
        self.require_signature = bool(require_signature)
        self.require_account_binding = bool(require_account_binding)
        self.revocation_checker = revocation_checker
        self.require_site_lease = bool(require_site_lease)
        self.task_id = str(task_id or "")
        self.plan_sha256 = str(plan_sha256 or "")
        self.family_trace_id = str(family_trace_id or self.audit.family_trace_id or "")
        self.site_lease = site_lease
        self.authorization_grant: Optional[AuthorizationGrant] = None
        self.grant: Optional[AuthorizationGrant] = None
        if scope == SCOPE_WRITE_AUTHORIZED and self.require_site_lease:
            if self.site_lease is None:
                msg = "write_authorized session requires an active SiteLease (fail-closed)"
                self._record_audit("session_init", "blocked", detail=msg)
                raise SiteLeaseError(msg)
            try:
                self.site_lease.verify()
            except SiteLeaseError as exc:
                self._record_audit("session_init", "blocked", detail=str(exc))
                raise
        self._auto_renew_lease = bool(auto_renew_lease)
        if authorization_grant is None and str(authorization_token or "").strip():
            token = str(authorization_token).strip()
            if token.startswith("{"):
                try:
                    authorization_grant = AuthorizationGrant.from_json(token)
                except GrantError as exc:
                    self._record_audit("session_init", "denied", detail=str(exc))
                    raise ScopeViolationError(str(exc)) from exc
            else:
                msg = (
                    "write authorization requires an AuthorizationGrant object or JSON grant; "
                    "bare tokens are not authorization"
                )
                self._record_audit("session_init", "denied", detail=msg)
                raise ScopeViolationError(msg)
        if scope == SCOPE_WRITE_AUTHORIZED:
            if authorization_grant is None:
                msg = "write_authorized scope requires an explicit AuthorizationGrant"
                self._record_audit("session_init", "denied", detail=msg)
                raise ScopeViolationError(msg)
            try:
                authorization_grant.verify(
                    product=product,
                    site=site,
                    secret=grant_secret,
                    account_ref=self.account_ref,
                    task_id=self.task_id,
                    plan_sha256=self.plan_sha256,
                    trusted_issuers=self.trusted_issuers,
                    require_signature=self.require_signature,
                    require_account_binding=self.require_account_binding,
                    revocation_checker=self.revocation_checker,
                )
            except GrantError as exc:
                self._record_audit(
                    "session_init",
                    "denied",
                    detail=str(exc),
                    grant_id=authorization_grant.grant_id,
                )
                raise ScopeViolationError(str(exc)) from exc
        elif authorization_grant is not None:
            raise ValueError("authorization grants apply only to write_authorized sessions")
        self.transport = transport
        self.authorization_token = authorization_token
        self.authorization_grant = authorization_grant
        self.grant = authorization_grant
        self.grant_secret = grant_secret
        self.read_script_catalog = read_script_catalog
        self.lane_lock = lane_lock
        self._closed = False
        # Local environment control (focus/visibility emulation) is neither a
        # passive read nor an external mutation. It needs its own opt-in, is
        # audited as ``environment_control`` and is restored on close.
        self.allow_environment_control = bool(allow_environment_control)
        self._environment_changes: Dict[Tuple[str, str], bool] = {}
        if self.site_lease is not None and self._auto_renew_lease:
            self.site_lease.start_auto_renew()

    def _grant_id(self) -> str:
        return self.authorization_grant.grant_id if self.authorization_grant else ""

    def _lease_id(self) -> str:
        if self.site_lease is None:
            return ""
        return str(getattr(self.site_lease, "lease_id", "") or getattr(self.site_lease, "token", "") or "")

    def _record_audit(
        self,
        action: str,
        status: str,
        *,
        target: str = "",
        detail: str = "",
        operation_id: str = "",
        grant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return self.audit.append(
            product=self.product,
            scope=self.scope,
            site=self.site,
            action=action,
            status=status,
            target=target,
            detail=detail,
            grant_id=self._grant_id() if grant_id is None else grant_id,
            task_id=self.task_id,
            operation_id=operation_id,
            lease_id=self._lease_id(),
            family_trace_id=self.family_trace_id,
        )

    def _check_scope(self, action: str) -> None:
        if action not in SCOPE_ACTIONS[self.scope]:
            self._record_audit(action, "denied", detail=f"forbidden in {self.scope}")
            raise ScopeViolationError(f"action '{action}' is forbidden under scope '{self.scope}'")

    def _check_grant(self, action: str, params: Dict[str, Any], target: str) -> None:
        if self.scope != SCOPE_WRITE_AUTHORIZED or self.authorization_grant is None:
            return
        script = ""
        cdp_method = ""
        if action == "evaluate":
            script = str(params.get("script") or "")
        elif action == "cdp_call":
            cdp_method = str(params.get("method") or "")
            if cdp_method == "Runtime.evaluate":
                script = str((params.get("params") or {}).get("expression") or "")
        try:
            self.authorization_grant.verify(
                secret=self.grant_secret,
                product=self.product,
                site=self.site,
                action=action,
                target=target,
                script=script,
                cdp_method=cdp_method,
                account_ref=self.account_ref,
                task_id=self.task_id,
                plan_sha256=self.plan_sha256,
                trusted_issuers=self.trusted_issuers,
                require_signature=self.require_signature,
                require_account_binding=self.require_account_binding,
                revocation_checker=self.revocation_checker,
            )
        except GrantError as exc:
            self._record_audit(action, "denied", target=target, detail=str(exc))
            raise ScopeViolationError(str(exc)) from exc

    def _run(self, action: str, params: Dict[str, Any], *, target: str = "") -> Dict[str, Any]:
        if self._closed:
            self._record_audit(action, "denied", target=target, detail="browser session is closed")
            raise BrowserRuntimeError("browser session is closed")
        self._check_scope(action)
        self._check_grant(action, params, target)
        if self.site_lease is not None:
            try:
                self.site_lease.verify()
            except SiteLeaseError as exc:
                self._record_audit(action, "blocked", target=target, detail=str(exc))
                raise BrowserRuntimeError(f"blocked: {exc}") from exc
        elif self.scope == SCOPE_WRITE_AUTHORIZED and self.require_site_lease:
            msg = "site lease lost or missing for write_authorized session"
            self._record_audit(action, "blocked", target=target, detail=msg)
            raise BrowserRuntimeError(f"blocked: {msg}")
        ctx = self.lane_lock.acquire(self.site, owner=self.product) if self.lane_lock else _noop_ctx()
        try:
            with ctx:
                result = self.transport.execute(action, params)
        except (GrantError, ScopeViolationError):
            raise
        except IndeterminateWriteError as exc:
            self._record_audit(
                action,
                "indeterminate",
                target=target,
                detail=str(exc)[:500],
                operation_id=exc.operation_id,
            )
            raise
        except LaneBusyError as exc:
            self._record_audit(action, "lane_busy", target=target, detail=str(exc)[:500])
            raise
        except TimeoutError as exc:
            self._record_audit(action, "timeout", target=target, detail=str(exc)[:500])
            raise
        except Exception as exc:
            self._record_audit(action, "error", target=target, detail=str(exc)[:500])
            raise
        operation_id = str(result.get("operation_id") or params.get("operation_id") or "") if isinstance(result, dict) else ""
        text_probe = str(result.get("text") or result.get("title") or "") if isinstance(result, dict) else ""
        marker = detect_botwall(text_probe)
        if marker is not None:
            self._record_audit(
                action,
                "blocked_challenge",
                target=target,
                detail=marker,
                operation_id=operation_id,
            )
            raise ChallengeDetectedError(f"botwall/challenge detected ({marker}); human intervention required")
        self._record_audit(action, "ok", target=target, operation_id=operation_id)
        return result

    def close(self) -> None:
        """Restore emulated browser state, release a held site lease and refuse later actions."""
        self._restore_environment()
        self._closed = True
        if self.site_lease is not None:
            self.site_lease.release()
            self.site_lease = None

    def _restore_environment(self) -> None:
        """Undo environment control applied through this session (best effort, audited)."""
        pending, self._environment_changes = self._environment_changes, {}
        for (tab, method) in pending:
            params: Dict[str, Any] = {"method": method, "params": {"enabled": False}}
            if tab:
                params["tab"] = int(tab) if tab.isdigit() else tab
            try:
                self._run("cdp_call", params, target=method)
            except Exception as exc:  # noqa: BLE001 - a failed restore must not block close
                self._record_audit(
                    "environment_control", "error", target=method,
                    detail="restore on close failed: %s" % str(exc)[:300],
                )
            else:
                self._record_audit(
                    "environment_control", "restored", target=method,
                    detail="emulation switched off again on session close",
                )

    def __enter__(self) -> "BrowserSession":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def navigate(self, url: str, *, tab: Optional[int] = None,
                 timeout_ms: Optional[int] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"url": url}
        if tab is not None:
            params["tab"] = tab
        if timeout_ms is not None:
            params["timeout_ms"] = int(timeout_ms)
        return self._run("navigate", params, target=url)

    def tabs(self) -> Dict[str, Any]:
        return self._run("tabs", {})

    def wait_for(self, selector: str, *, timeout_ms: int = 20000,
                 tab: Optional[int] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"selector": selector, "timeout_ms": int(timeout_ms)}
        if tab is not None:
            params["tab"] = tab
        return self._run("wait_for", params, target=selector)

    def scroll(self, delta_y: int = 0, *, x: int = 0, y: int = 0,
               tab: Optional[int] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"delta_y": int(delta_y)}
        if x or y:
            params["x"] = int(x)
            params["y"] = int(y)
        if tab is not None:
            params["tab"] = tab
        return self._run("scroll", params)

    def read(self, *, tab: Optional[int] = None, max_chars: int = 8000) -> Dict[str, Any]:
        return self._run("read", {"max": int(max_chars), **({"tab": tab} if tab is not None else {})})

    def screenshot(self, path: str, *, tab: Optional[int] = None) -> Dict[str, Any]:
        return self._run("screenshot", {"path": path, **({"tab": tab} if tab is not None else {})}, target=path)

    def download(self, url: str, dest: str, *, selector: str = "",
                 timeout_ms: int = 30000) -> Dict[str, Any]:
        params: Dict[str, Any] = {"url": url, "dest": dest, "timeout_ms": int(timeout_ms)}
        if selector:
            params["selector"] = selector
        return self._run("download", params, target=url)

    def fill(self, selector: str, text: str, *, tab: Optional[int] = None,
             operation_id: str = "") -> Dict[str, Any]:
        params: Dict[str, Any] = {"selector": selector, "text": text}
        if tab is not None:
            params["tab"] = tab
        if operation_id:
            params["operation_id"] = operation_id
        return self._run("fill", params, target=selector)

    def click(self, selector: str, *, tab: Optional[int] = None,
              first: bool = False, operation_id: str = "") -> Dict[str, Any]:
        params: Dict[str, Any] = {"selector": selector}
        if tab is not None:
            params["tab"] = tab
        if first:
            params["first"] = True
        if operation_id:
            params["operation_id"] = operation_id
        return self._run("click", params, target=selector)

    def keys(self, keys: str, *, tab: Optional[int] = None,
             operation_id: str = "") -> Dict[str, Any]:
        params: Dict[str, Any] = {"keys": keys}
        if tab is not None:
            params["tab"] = tab
        if operation_id:
            params["operation_id"] = operation_id
        return self._run("keys", params, target=keys)

    def submit(self, selector: str = "", *, tab: Optional[int] = None,
               operation_id: str = "") -> Dict[str, Any]:
        params: Dict[str, Any] = {"selector": selector}
        if tab is not None:
            params["tab"] = tab
        if operation_id:
            params["operation_id"] = operation_id
        return self._run("submit", params, target=selector)

    def query(self, kind: str, *, selector: str = "body", attribute: str = "",
              limit: int = 200, tab: Optional[int] = None) -> Dict[str, Any]:
        """Run a structured DOM read without accepting caller JavaScript."""
        params: Dict[str, Any] = {
            "kind": str(kind),
            "selector": str(selector or "body"),
            "attribute": str(attribute or ""),
            "limit": int(limit),
        }
        if tab is not None:
            params["tab"] = tab
        return self._run("query", params, target=selector)

    def evaluate(self, script: str, *, mutating: bool = False,
                 tab: Optional[int] = None, timeout: Optional[float] = None,
                 operation_id: str = "") -> Dict[str, Any]:
        """Execute a pinned script.

        ``mutating=False`` never grants read-only arbitrary JavaScript: under
        ``read_only`` / ``download_only`` only scripts whose exact SHA-256 hash
        is registered in ``read_script_catalog`` may run; under
        ``write_authorized`` the script hash must be covered by the
        ``AuthorizationGrant``.
        """
        if self.scope != SCOPE_WRITE_AUTHORIZED:
            if mutating:
                self._record_audit(
                    "evaluate", "denied",
                    detail=f"mutating evaluate forbidden in {self.scope}",
                )
                raise ScopeViolationError(
                    f"mutating evaluate is forbidden under scope '{self.scope}'"
                )
            catalog = self.read_script_catalog
            if catalog is None or not catalog.allows(script):
                self._record_audit(
                    "evaluate", "denied",
                    detail="script is not pinned in the read-only script catalog",
                )
                raise ScopeViolationError(
                    "read-only evaluate accepts only scripts pinned in a ReadScriptCatalog; "
                    "use query() for structured reads"
                )
        params: Dict[str, Any] = {"script": script}
        if tab is not None:
            params["tab"] = tab
        if timeout is not None:
            params["timeout"] = float(timeout)
        if operation_id:
            params["operation_id"] = operation_id
        return self._run("evaluate", params)

    def _authorize_cdp_call(self, method: str, params: Dict[str, Any], *,
                            mutating: bool, tab: str = "") -> bool:
        """Apply the four CDP tiers; return whether the call counts as mutating.

        ``sensitive_read`` is never exposed. ``environment_control`` needs the
        session-level opt-in (or an explicit grant entry under write_authorized)
        and is recorded so ``close()`` can restore the page's previous state.
        Everything that is neither a passive read nor environment control is a
        mutation and needs write_authorized plus an explicit CDP allowlist.
        """
        from . import cdp as _cdp

        if _cdp.is_forbidden_cdp_call(method):
            self._record_audit(
                "cdp_call", "denied", target=method,
                detail="cookie, storage, sensitive-read and arbitrary script CDP methods are never exposed",
            )
            raise ScopeViolationError(
                f"CDP method '{method}' is never exposed by the shared runtime"
            )
        if _cdp.is_environment_control_cdp_call(method, params):
            listed_in_grant = (
                self.scope == SCOPE_WRITE_AUTHORIZED
                and self.authorization_grant is not None
                and method in self.authorization_grant.allowed_cdp_methods
            )
            if not (self.allow_environment_control or listed_in_grant):
                self._record_audit(
                    "cdp_call", "denied", target=method,
                    detail="environment control CDP requires allow_environment_control on the "
                           "session or an explicit allowed_cdp_methods entry in the grant",
                )
                raise ScopeViolationError(
                    f"CDP method '{method}' changes the local browser environment; construct the "
                    "session with allow_environment_control=True or list the method in the grant"
                )
            enabled = (params or {}).get("enabled", True)
            key = (str(tab), method)
            if enabled:
                self._environment_changes[key] = True
            else:
                self._environment_changes.pop(key, None)
            self._record_audit(
                "environment_control", "ok" if enabled else "restored", target=method,
                detail="local browser environment change; no external site state is mutated",
            )
            return False
        is_mutating = mutating or not _cdp.is_read_only_cdp_call(method, params)
        if is_mutating and self.scope != SCOPE_WRITE_AUTHORIZED:
            self._record_audit(
                "cdp_call", "denied", target=method,
                detail=f"mutating CDP {method} forbidden in {self.scope}",
            )
            raise ScopeViolationError(
                f"CDP method '{method}' is forbidden under scope '{self.scope}'"
            )
        if is_mutating and self.authorization_grant is not None:
            if not self.authorization_grant.allowed_cdp_methods:
                self._record_audit(
                    "cdp_call", "denied", target=method,
                    detail="mutating CDP requires explicit allowed_cdp_methods in the grant",
                )
                raise ScopeViolationError(
                    "mutating CDP requires explicit allowed_cdp_methods in the authorization grant"
                )
        return is_mutating

    def cdp_call(self, method: str, params: Optional[Dict[str, Any]] = None, *,
                 mutating: bool = False, tab: Optional[int] = None,
                 timeout: Optional[float] = None, operation_id: str = "") -> Dict[str, Any]:
        is_mutating = self._authorize_cdp_call(
            method, params or {}, mutating=mutating, tab="" if tab is None else str(tab))
        wire_params: Dict[str, Any] = {"method": method, "params": params or {}}
        if tab is not None:
            wire_params["tab"] = tab
        if timeout is not None:
            wire_params["timeout"] = float(timeout)
        if operation_id:
            wire_params["operation_id"] = operation_id
        return self._run("cdp_call", wire_params, target=method)

    def dispatch(
        self,
        action: str,
        params: Optional[Dict[str, Any]] = None,
        *,
        target: str = "",
        wire_action: str = "",
        timeout: Optional[float] = None,
        mutating: bool = False,
    ) -> Dict[str, Any]:
        """Execute a canonical action through all BrowserSession security gates.

        All callers (including product WebBridge adapters) must pass through
        this method or the typed wrappers above so scope, AuthorizationGrant,
        ReadScriptCatalog, CDP allowlists, SiteLease, botwall detection and
        AuditLedger remain the single enforcement boundary.
        """
        canonical = str(action or "").strip()
        payload = dict(params or {})
        if wire_action:
            payload["_wire_action"] = str(wire_action)
        if timeout is not None:
            payload["_timeout"] = float(timeout)
        if canonical == "cdp_call":
            method = str(payload.get("method") or "")
            cdp_params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
            self._authorize_cdp_call(
                method, cdp_params, mutating=mutating, tab=str(payload.get("tabId") or ""))
            return self._run("cdp_call", payload, target=target or method)
        if canonical == "evaluate":
            script = str(payload.get("script") or payload.get("code") or "")
            if self.scope != SCOPE_WRITE_AUTHORIZED:
                if mutating:
                    self._record_audit(
                        "evaluate", "denied",
                        detail=f"mutating evaluate forbidden in {self.scope}",
                    )
                    raise ScopeViolationError(
                        f"mutating evaluate is forbidden under scope '{self.scope}'"
                    )
                catalog = self.read_script_catalog
                if catalog is None or not catalog.allows(script):
                    self._record_audit(
                        "evaluate", "denied",
                        detail="script is not pinned in the read-only script catalog",
                    )
                    raise ScopeViolationError(
                        "read-only evaluate accepts only scripts pinned in a ReadScriptCatalog; "
                        "use query() for structured reads"
                    )
            payload.setdefault("script", script)
            return self._run("evaluate", payload, target=target)
        return self._run(canonical, payload, target=target)


@contextmanager
def _noop_ctx():
    yield None
