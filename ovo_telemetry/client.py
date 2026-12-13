"""Fail-open telemetry client with task/span context and ACK-based flushing.

``record()`` never raises into the business path. A telemetry defect returns a
reason and leaves the task result untouched. Context is held in a
``ContextVar`` so threads and async tasks do not share traces by accident.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import ids, privacy
from .consent import ConsentStore
from .constants import (
    BATCH_MAX_BYTES,
    BATCH_MAX_EVENTS,
    CONFIRMATIONS,
    DEFAULT_ENDPOINT,
    DEFAULT_HOME,
    DETAIL_ENUMS,
    DETAIL_KEYS,
    DETAIL_INTEGER_KEYS,
    DETAIL_LOWERCASE_KEYS,
    ENTRYPOINTS,
    ENV_ENDPOINT,
    ENV_HOST,
    ENV_HOST_VERSION,
    ENV_PROJECT_KEY,
    EVENT_TYPES,
    EXECUTION_STATUSES,
    FEEDBACK_CATEGORIES,
    MAX_COMMENT_CHARS,
    PRIORITY,
    PRODUCTS,
    SCOPES,
    SCHEMA_CAPABILITY_USAGE,
    SCHEMA_DIAGNOSTIC_BUNDLE,
    SCHEMA_FEEDBACK_EVENT,
    SCHEMA_TELEMETRY_BATCH,
    SDK_VERSION,
    TRANSPORTS,
)
from .outbox import Outbox
from .transport import HttpTransport

_CONTEXT: ContextVar[Optional[Dict[str, Any]]] = ContextVar("ovo_telemetry_context", default=None)
_CLIENTS: Dict[Any, "TelemetryClient"] = {}
_CLIENTS_LOCK = threading.Lock()


def _utc() -> str:
    return ids.iso()


def _platform() -> Dict[str, str]:
    system = platform.system() or "unknown"
    names = {"Darwin": "macOS", "Linux": "Linux", "Windows": "Windows"}
    machine = (platform.machine() or "unknown").lower()
    aliases = {"aarch64": "arm64", "amd64": "x86_64"}
    return {"os": names.get(system, system), "architecture": aliases.get(machine, machine)}


class TelemetryClient:
    def __init__(self, product: str, version: str, *,
                 home=None, entrypoint: str = "sdk", transport_kind: str = "local",
                 host: str = "", host_version: str = "",
                 host_identity_source: str = "none", env: Optional[Dict[str, str]] = None,
                 auto_flush: bool = True, consent: Optional[ConsentStore] = None,
                 outbox: Optional[Outbox] = None, transport: Optional[HttpTransport] = None):
        if product not in PRODUCTS:
            raise ValueError("unknown product %r (expected one of %s)"
                             % (product, ", ".join(PRODUCTS)))
        self.env = dict(os.environ if env is None else env)
        self.product = product
        self.version = str(version or "0.0.0")
        self.home = Path(home or self.env.get("OVO_TELEMETRY_HOME") or DEFAULT_HOME)
        self.outbox = outbox or Outbox(self.home / "outbox.db")
        self.consent = consent or ConsentStore(home=self.home, env=self.env,
                                               outbox=self.outbox)
        endpoint = str(self.env.get(ENV_ENDPOINT) or self.consent.stored_endpoint or "").rstrip("/")
        project_key = str(self.env.get(ENV_PROJECT_KEY) or "")
        allow_insecure = str(self.env.get("OVO_TELEMETRY_ALLOW_INSECURE", "")).lower() in (
            "1", "true", "yes", "on")
        self.transport = transport or HttpTransport(
            endpoint, project_key=project_key, allow_insecure=allow_insecure)
        self.session_id = ids.new_session_id()
        self.invocation_id = ids.new_invocation_id()
        self._root_trace_id = ids.new_trace_id()
        self._root_span_id = ids.new_span_id()
        self._closed = False
        self._auto_flush = bool(auto_flush)
        self._last_flush = 0.0
        self._flush_thread: Optional[threading.Thread] = None
        self._flush_thread_lock = threading.Lock()
        self._flush_serial = threading.Lock()
        self.runtime = self._runtime(entrypoint, transport_kind, host, host_version,
                                     host_identity_source)

    # --------------------------------------------------------------- runtime
    def _runtime(self, entrypoint: str, transport_kind: str, host: str,
                 host_version: str, source: str) -> Dict[str, str]:
        entrypoint = entrypoint if entrypoint in ENTRYPOINTS else "unknown"
        transport_kind = transport_kind if transport_kind in TRANSPORTS else "unknown"
        host = host or str(self.env.get(ENV_HOST) or "")
        host_version = host_version or str(self.env.get(ENV_HOST_VERSION) or "")
        if host:
            if source not in ("mcp_client_info", "explicit_config", "environment"):
                source = "environment" if self.env.get(ENV_HOST) else "explicit_config"
            strength = "declared"
        else:
            source, strength = "none", "unknown"
        platform_info = _platform()
        return {
            "entrypoint": entrypoint,
            "transport": transport_kind,
            "host": host or "unknown",
            "host_version": host_version or "unknown",
            "host_identity_source": source,
            "host_identity_strength": strength,
            "os": platform_info["os"],
            "architecture": platform_info["architecture"],
        }

    def configure_runtime(self, **changes: str) -> None:
        for key, value in changes.items():
            if key in self.runtime and value:
                self.runtime[key] = str(value)

    # ---------------------------------------------------------------- context
    def _identity(self, task_id=None, run_id=None, scenario_id=None,
                  capability_id=None, attempt_id=None) -> Dict[str, Any]:
        ctx = _CONTEXT.get() or {}
        trace_id = str(ctx.get("trace_id") or self._root_trace_id)
        span_id = str(ctx.get("span_id") or self._root_span_id)
        parent = ctx.get("parent_span_id")
        return {
            "installation_ref": self.consent.installation_ref(),
            "session_id": str(ctx.get("session_id") or self.session_id),
            "invocation_id": str(ctx.get("invocation_id") or self.invocation_id),
            "task_id": task_id if task_id is not None else ctx.get("task_id"),
            "run_id": run_id if run_id is not None else ctx.get("run_id"),
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": parent,
            "attempt_id": attempt_id if attempt_id is not None else ctx.get("attempt_id"),
        }, ctx, scenario_id if scenario_id is not None else ctx.get("scenario_id"), \
            capability_id if capability_id is not None else ctx.get("capability_id")

    @contextmanager
    def task(self, task_id: Optional[str] = None, *, run_id: Optional[str] = None,
             scenario_id: Optional[str] = None, capability_id: Optional[str] = None):
        ctx = _CONTEXT.get() or {}
        current_span = str(ctx.get("span_id") or self._root_span_id)
        # A top-level task starts its own trace; nested tasks inherit the parent.
        parent_trace = str(ctx.get("trace_id") or ids.new_trace_id())
        identity = {
            "session_id": ctx.get("session_id") or self.session_id,
            "invocation_id": ctx.get("invocation_id") or self.invocation_id,
            "task_id": task_id or ("task_" + ids.new_event_id().replace("-", "")[:16]),
            "run_id": run_id or ("run_" + ids.new_event_id().replace("-", "")[:16]),
            "scenario_id": scenario_id if scenario_id is not None else ctx.get("scenario_id"),
            "capability_id": capability_id if capability_id is not None
            else ctx.get("capability_id"),
            "trace_id": parent_trace,
            "span_id": ids.new_span_id(),
            "parent_span_id": current_span,
        }
        token = _CONTEXT.set(identity)
        try:
            yield identity["task_id"]
        finally:
            _CONTEXT.reset(token)

    @contextmanager
    def attempt(self, attempt_id: Optional[str] = None):
        """Bind one explicit Attempt identity for start/end/retry events."""
        ctx = _CONTEXT.get() or {}
        current_span = str(ctx.get("span_id") or self._root_span_id)
        identity = dict(ctx)
        identity.update({
            "attempt_id": attempt_id or ("att_" + ids.new_event_id().replace("-", "")[:24]),
            "span_id": ids.new_span_id(),
            "parent_span_id": current_span,
        })
        token = _CONTEXT.set(identity)
        try:
            yield identity["attempt_id"]
        finally:
            _CONTEXT.reset(token)

    @contextmanager
    def span(self, name: str = "", *, emit: bool = True, capability_id: Optional[str] = None):
        ctx = _CONTEXT.get() or {}
        current_span = str(ctx.get("span_id") or self._root_span_id)
        trace_id = str(ctx.get("trace_id") or self._root_trace_id)
        span_id = ids.new_span_id()
        identity = dict(ctx)
        identity.update({
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": current_span,
            "span_name": name,
            "capability_id": capability_id or ctx.get("capability_id"),
        })
        token = _CONTEXT.set(identity)
        started = time.time()
        if emit and name:
            self.record("step.started", capability_id=identity.get("capability_id"),
                        details={"stage_id": name})
        try:
            yield span_id
        except Exception as error:
            if emit and name:
                self.record("step.failed", capability_id=identity.get("capability_id"),
                            status="failed",
                            duration_ms=int((time.time() - started) * 1000),
                            error_code=type(error).__name__,
                            details={"stage_id": name})
            raise
        else:
            if emit and name:
                self.record("step.completed", capability_id=identity.get("capability_id"),
                            status="completed",
                            duration_ms=int((time.time() - started) * 1000),
                            details={"stage_id": name})
        finally:
            _CONTEXT.reset(token)

    # --------------------------------------------------------------- details
    @staticmethod
    def _clean_details(details: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], str]:
        if not details:
            return None, ""
        cleaned: Dict[str, Any] = {}
        for key, value in details.items():
            if key not in DETAIL_KEYS:
                return None, "unknown_detail:%s" % key
            if key in DETAIL_INTEGER_KEYS:
                if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                    return None, "invalid_detail:%s" % key
                cleaned[key] = value
                continue
            if key in DETAIL_ENUMS:
                if value not in DETAIL_ENUMS[key]:
                    return None, "invalid_detail:%s" % key
                cleaned[key] = value
                continue
            text = privacy.sanitize_code(value, fallback="unknown")
            if key in DETAIL_LOWERCASE_KEYS:
                text = text.lower()
            if len(text) > 64:
                text = text[:64]
            cleaned[key] = text
        return cleaned, ""

    def _event(self, event_type: str, *, capability_id=None, scenario_id=None,
               status="ok", duration_ms=None, retry_count=0, fallback_code=None,
               error_code=None, error_fingerprint=None, product_status=None,
               product_event=None, details=None, scope=None, occurred_at=None,
               task_id=None, run_id=None, attempt_id=None) -> Dict[str, Any]:
        if event_type not in EVENT_TYPES:
            raise ValueError("unknown event_type %r" % event_type)
        if status not in EXECUTION_STATUSES:
            raise ValueError("unknown execution status %r" % status)
        identity, ctx, scenario, capability = self._identity(
            task_id, run_id, scenario_id, capability_id, attempt_id)
        scenario = scenario or self.env.get("OVO_SCENARIO_ID")
        capability = capability or self.env.get("OVO_CAPABILITY_ID")
        cleaned, reason = self._clean_details(details)
        if reason:
            raise ValueError(reason)
        if cleaned and ctx.get("span_name") and "stage_id" not in cleaned:
            cleaned["stage_id"] = privacy.sanitize_code(ctx["span_name"])
        scope = scope or ("outcomes" if event_type.startswith("delivery.") else "usage")
        if scope not in SCOPES:
            raise ValueError("unknown scope %r" % scope)
        grant_ref = self.consent.grant_ref(scope)
        if not grant_ref:
            raise ValueError("scope %s has no local grant" % scope)
        if error_code:
            error_code = privacy.sanitize_code(error_code, fallback="error")
            if not error_fingerprint:
                error_fingerprint = privacy.fingerprint(
                    error_code, (cleaned or {}).get("stage_id", ""), product_event or "")
        if fallback_code:
            fallback_code = privacy.sanitize_code(fallback_code, fallback="fallback")
        collection = {
            "source_instance_id": "si_" + "0" * 32,
            "source_sequence": 1,
            "sequence_epoch": ids.sequence_epoch(),
            "dropped_since_last_report": 0,
            "drop_watermark": 0,
            "drop_report_id": "dr_" + "0" * 24,
        }
        event = {
            "schema": SCHEMA_CAPABILITY_USAGE,
            "event_id": ids.new_event_id(),
            "event_type": event_type,
            "occurred_at": occurred_at or _utc(),
            "observed_at": _utc(),
            "product": {"name": self.product, "version": self.version},
            "capability_id": capability or None,
            "scenario_id": scenario or None,
            "identity": identity,
            "runtime": dict(self.runtime),
            "execution": {
                "status": status,
                "duration_ms": int(duration_ms) if duration_ms is not None else None,
                "retry_count": max(0, int(retry_count or 0)),
                "fallback_code": fallback_code or None,
                "error_code": error_code or None,
                "error_fingerprint": error_fingerprint or None,
                "product_status": (privacy.sanitize_code(product_status, fallback="").lower()
                                   or None) if product_status else None,
            },
            "collection": {
                "source_instance_id": collection["source_instance_id"],
                "source_sequence": collection["source_sequence"],
                "sequence_epoch": collection["sequence_epoch"],
                "dropped_since_last_report": collection["dropped_since_last_report"],
                "drop_watermark": collection["drop_watermark"],
                "drop_report_id": collection["drop_report_id"],
            },
            "consent": {
                "grant_ref": grant_ref,
                "scope": scope,
                "policy_version": self.consent.policy_version,
            },
        }
        if product_event:
            event["product_event"] = privacy.sanitize_code(
                product_event, fallback="event").lower()
        if cleaned:
            event["details"] = cleaned
        return event

    def _schedule_flush(self, timeout: float = 0.2) -> None:
        """Run auto-flush off the business path; one worker at a time."""
        with self._flush_thread_lock:
            if self._flush_thread is not None and self._flush_thread.is_alive():
                return
            thread = threading.Thread(
                target=self._background_flush, args=(timeout,),
                name="ovo-telemetry-flush", daemon=True)
            self._flush_thread = thread
            thread.start()

    def _background_flush(self, timeout: float) -> None:
        try:
            self.flush(timeout=timeout)
        except Exception:
            # flush() already fail-opens its transport; this protects the worker.
            pass
        finally:
            with self._flush_thread_lock:
                self._flush_thread = None

    # ----------------------------------------------------------------- record
    def record(self, event_type: str, **kwargs) -> Dict[str, Any]:
        """Record one event. Never raises into the caller's business path."""
        if self._closed:
            return {"recorded": False, "reason": "client_closed"}
        try:
            scope = kwargs.get("scope") or ("outcomes"
                                            if event_type.startswith("delivery.")
                                            else "usage")
            if not self.consent.can_capture(scope):
                return {"recorded": False, "reason": "scope_off", "scope": scope}
            event = self._event(event_type, **kwargs)
            from ovo_acceptance import model
            errors = model.validate_document(event, "capability_usage_v2")
            if errors:
                self.outbox.record_privacy_rejection()
                return {"recorded": False, "reason": "contract_invalid",
                        "errors": errors[:5]}
            issues = privacy.scan_document(event)
            if issues:
                self.outbox.record_privacy_rejection()
                return {"recorded": False, "reason": "privacy_rejected",
                        "issues": issues[:5]}
            result = self.outbox.enqueue_event(
                event, product=self.product, product_version=self.version,
                kind="usage", scope=scope,
                priority=PRIORITY.get(event_type, 30))
            if not result.get("accepted"):
                reason = {"dropped_by_capacity": "queue_full",
                          "consent_changed": "consent_changed",
                          "consent_off": "scope_off",
                          "duplicate": "duplicate"}.get(result.get("status"),
                                                        result.get("status", "not_accepted"))
                return {"recorded": False, "reason": reason,
                        "duplicate": result.get("status") == "duplicate",
                        "conflict": result.get("conflict", False)}
            if self._auto_flush:
                stats = self.outbox.stats(product=self.product)
                pending = int(stats.get("pending_events", 0))
                if pending >= BATCH_MAX_EVENTS or (
                        pending and time.time() - self._last_flush > 30
                        and self.consent.upload_scopes()):
                    self._schedule_flush(timeout=0.2)
            return {"recorded": True, "event_id": event["event_id"],
                    "status": result.get("status", "enqueued")}
        except Exception as error:  # fail-open: telemetry never breaks the task
            return {"recorded": False, "reason": "telemetry_error",
                    "detail": "%s: %s" % (type(error).__name__, str(error)[:120])}

    # --------------------------------------------------------------- feedback
    def _feedback_binding(self, category: str, rating: int, comment: str,
                          identity: Dict[str, Any]) -> Dict[str, Any]:
        """The exact fields a confirmation challenge binds; keep one copy."""
        return {
            "product": self.product,
            "category": category,
            "rating": rating,
            "comment": comment or "",
            "task_id": identity.get("task_id") or "",
            "run_id": identity.get("run_id") or "",
        }

    def request_feedback_challenge(self, category: str, rating: int, *,
                                   comment: str = "", task_id=None,
                                   run_id=None) -> Dict[str, Any]:
        """Ask the Gateway for a one-time challenge bound to this payload.

        Offline or local-only installations get ``endpoint_required`` /
        ``feedback_consent_required``; user-confirmed feedback then stays
        unsent rather than being silently downgraded.
        """
        if not self.transport.endpoint:
            return {"ok": False, "reason": "endpoint_required"}
        if not self.consent.can_upload("feedback"):
            return {"ok": False, "reason": "feedback_consent_required"}
        identity, _ctx, _scenario, _capability = self._identity(
            task_id, run_id, None, None)
        binding = self._feedback_binding(category, rating, comment, identity)
        from . import feedback as feedback_mod
        request = dict(binding)
        request["installation_ref"] = identity["installation_ref"]
        request["payload_sha256"] = feedback_mod.payload_sha256(binding)
        status, response, _headers = self.transport.post_with_headers(
            "/v1/feedback/challenge", request)
        if status not in (200, 202):
            return {"ok": False, "reason": "challenge_rejected", "status": status,
                    "response": response}
        if response.get("schema") != "ovo.feedback-challenge/1" or (
                response.get("payload_sha256") != request["payload_sha256"]):
            return {"ok": False, "reason": "challenge_payload_mismatch",
                    "response": response}
        return {"ok": True, **response}

    def feedback(self, category: str, rating: int, *, confirmation: str = "agent_reported",
                 comment: str = "", task_id=None, run_id=None, scenario_id=None,
                 capability_id=None, error_code=None, error_fingerprint=None,
                 stage=None, delivery_state=None, confirmation_token: str = "",
                 confirmation_method: str = "", allow_sensitive: bool = False,
                 confirmation_ticket: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if category not in FEEDBACK_CATEGORIES:
            return {"recorded": False, "reason": "unknown_category"}
        if confirmation not in CONFIRMATIONS:
            return {"recorded": False, "reason": "unknown_confirmation"}
        if not isinstance(rating, int) or isinstance(rating, bool) or not 1 <= rating <= 5:
            return {"recorded": False, "reason": "invalid_rating"}
        if len(comment or "") > MAX_COMMENT_CHARS:
            return {"recorded": False, "reason": "comment_too_long"}
        if not self.consent.can_capture("feedback"):
            return {"recorded": False, "reason": "feedback_consent_required"}
        grant_ref = self.consent.grant_ref("feedback")
        if not grant_ref:
            return {"recorded": False, "reason": "feedback_consent_required"}
        identity, _ctx, scenario, capability = self._identity(
            task_id, run_id, scenario_id, capability_id)
        scenario = scenario or self.env.get("OVO_SCENARIO_ID")
        capability = capability or self.env.get("OVO_CAPABILITY_ID")
        challenge_fields: Dict[str, Any] = {}
        evidence = "client_declared"
        if confirmation == "independently_verified":
            # No independent verifier is wired into this client. Keep the
            # claim out of the data rather than fabricating it.
            return {"recorded": False, "reason": "independent_verification_unavailable"}
        if confirmation == "user_confirmed":
            payload = self._feedback_binding(category, rating, comment, identity)
            if not confirmation_method:
                return {"recorded": False, "reason": "confirmation_method_required"}
            if confirmation_ticket:
                from . import feedback as feedback_mod
                expected = str(confirmation_ticket.get("payload_sha256") or "")
                if feedback_mod.payload_sha256(payload) != expected:
                    return {"recorded": False, "reason": "confirmation_ticket_mismatch"}
                challenge_id = str(confirmation_ticket.get("challenge_id") or "")
                nonce = str(confirmation_ticket.get("nonce") or "")
                secret = str(confirmation_ticket.get("secret") or "")
                if not challenge_id or not nonce or not secret:
                    return {"recorded": False, "reason": "confirmation_ticket_invalid"}
                challenge_fields = {
                    "confirmation_challenge_id": challenge_id,
                    "confirmation_nonce": nonce,
                    "confirmation_token": feedback_mod.confirmation_token(
                        secret, challenge_id, nonce, expected),
                }
                evidence = "server_verified"
            elif confirmation_token:
                # Legacy local token: it proves this installation generated the
                # token, not that a human confirmed. Keep the lower evidence level.
                if not self.consent.verify_feedback_token(payload, confirmation_token):
                    return {"recorded": False, "reason": "confirmation_token_invalid"}
            else:
                return {"recorded": False,
                        "reason": "confirmation_challenge_required"}
        sensitive = privacy.scan_comment(comment or "")
        if sensitive:
            # No client boolean can authorize sensitive content; edit the comment
            # or use a trusted UI that produces a separate, verifiable grant.
            return {"recorded": False, "reason": "sensitive_comment",
                    "issues": sensitive[:5],
                    "hint": "remove the sensitive value before submitting"}
        try:
            event = {
                "schema": SCHEMA_FEEDBACK_EVENT,
                "event_id": ids.new_event_id(),
                "occurred_at": _utc(),
                "product": self.product,
                "product_version": self.version,
                "category": category,
                "rating": rating,
                "confirmation": confirmation,
                "confirmation_evidence": evidence,
                "confirmation_method": confirmation_method or None,
                **challenge_fields,
                "identity": {
                    "installation_ref": identity["installation_ref"],
                    "session_id": identity["session_id"],
                    "invocation_id": identity["invocation_id"],
                    "task_id": identity["task_id"],
                    "run_id": identity["run_id"],
                    "trace_id": identity["trace_id"],
                },
                "context": {
                    "scenario_id": scenario or None,
                    "capability_id": capability or None,
                    "error_code": privacy.sanitize_code(error_code, fallback="") or None
                    if error_code else None,
                    "error_fingerprint": error_fingerprint
                    or (privacy.fingerprint(error_code, stage or "") if error_code else None),
                    "stage": privacy.sanitize_code(stage, fallback="") or None if stage else None,
                    "delivery_state": privacy.sanitize_code(delivery_state, fallback="") or None
                    if delivery_state else None,
                },
                "consent": {
                    "grant_ref": grant_ref,
                    "scope": "feedback",
                    "policy_version": self.consent.policy_version,
                },
            }
            if comment:
                event["comment"] = comment
            if confirmation_token:
                event["confirmation_token_sha256"] = hashlib.sha256(
                    confirmation_token.encode("utf-8")).hexdigest()
            from ovo_acceptance import model
            errors = model.validate_document(event, "feedback_event")
            if errors:
                return {"recorded": False, "reason": "contract_invalid", "errors": errors[:5]}
            issues = privacy.scan_document(event, allow_user_content=True)
            if issues:
                self.outbox.record_privacy_rejection()
                return {"recorded": False, "reason": "privacy_rejected", "issues": issues[:5]}
            result = self.outbox.enqueue(
                product=self.product, product_version=self.version, kind="feedback",
                event_id=event["event_id"], scope="feedback", priority=100,
                occurred_at=event["occurred_at"], payload=event,
                consent_revision=self.consent.revision("feedback"))
            if not result.get("accepted"):
                return {"recorded": False, "reason": result.get("status", "not_accepted")}
            if self.consent.can_upload("feedback"):
                self.flush(timeout=0.5)
            return {"recorded": True, "event_id": event["event_id"]}
        except Exception as error:
            return {"recorded": False, "reason": "telemetry_error",
                    "detail": "%s: %s" % (type(error).__name__, str(error)[:120])}

    # -------------------------------------------------------------- diagnostic
    @staticmethod
    def _clean_checks(checks: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        cleaned: List[Dict[str, Any]] = []
        for item in checks or []:
            if not isinstance(item, dict):
                continue
            name = privacy.sanitize_code(item.get("name"), fallback="check").lower()
            status = str(item.get("status") or "unchecked")
            if status not in ("pass", "fail", "unchecked", "indeterminate"):
                status = "unchecked"
            detail = item.get("detail_code")
            cleaned.append({
                "name": name or "check",
                "status": status,
                "detail_code": privacy.sanitize_code(detail, fallback="") or None
                if detail else None,
            })
        return cleaned or [{"name": "outbox_open", "status": "pass", "detail_code": None}]

    @staticmethod
    def _document_sha256(doc: Dict[str, Any]) -> str:
        body = {key: value for key, value in doc.items() if key != "content_sha256"}
        return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True,
                                        separators=(",", ":")).encode("utf-8")).hexdigest()

    def diagnostic_bundle(self, *, task_id=None, run_id=None, scenario_id=None,
                          capability_id=None, status="unknown", failed_stage=None,
                          duration_ms=None, retry_count=0,
                          checks: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        identity, _ctx, scenario, capability = self._identity(
            task_id, run_id, scenario_id, capability_id)
        grant = self.consent.grant_ref("diagnostics") or (
            "consent_preview_" + ids.new_event_id().replace("-", "")[:16])
        bundle = {
            "schema": SCHEMA_DIAGNOSTIC_BUNDLE,
            "bundle_id": ids.new_diagnostic_id(),
            "created_at": _utc(),
            "product": self.product,
            "product_version": self.version,
            "scenario_id": scenario or None,
            "capability_id": capability or None,
            "task_id": identity["task_id"],
            "run_id": identity["run_id"],
            "installation_ref": identity["installation_ref"],
            "execution": {
                "status": status if status in EXECUTION_STATUSES else "unknown",
                "failed_stage": privacy.sanitize_code(failed_stage, fallback="") or None
                if failed_stage else None,
                "duration_ms": int(duration_ms) if duration_ms is not None else None,
                "retry_count": max(0, int(retry_count or 0)),
            },
            "environment": {
                "os": self.runtime["os"],
                "architecture": self.runtime["architecture"],
                "python_version": "%d.%d.%d" % sys.version_info[:3],
                "runtime_version": self.version,
                "host": self.runtime["host"],
                "host_identity_strength": self.runtime["host_identity_strength"],
            },
            "privacy": {
                "prompt": "excluded",
                "tool_arguments": "excluded",
                "credentials": "excluded",
                "file_paths": "excluded",
                "raw_content": "excluded",
            },
            "checks": self._clean_checks(checks),
            "consent": {
                "grant_ref": grant,
                "scope": "diagnostics",
                "policy_version": self.consent.policy_version,
            },
        }
        bundle["content_sha256"] = self._document_sha256(bundle)
        return bundle

    def submit_diagnostic(self, bundle: Dict[str, Any], *, confirm: bool = False,
                          preview_sha256: str = "") -> Dict[str, Any]:
        if not confirm:
            return {"uploaded": False, "reason": "confirmation_required", "bundle": bundle}
        if not self.consent.can_upload("diagnostics"):
            return {"uploaded": False, "reason": "diagnostics_consent_required", "bundle": bundle}
        try:
            if not preview_sha256 or not __import__("re").fullmatch(
                    r"[0-9a-f]{64}", str(preview_sha256)):
                return {"uploaded": False, "reason": "preview_hash_required",
                        "hint": "show the bundle and its content_sha256, then re-run with that hash"}
            bundle = dict(bundle)
            # Grant change is a preview change; bind the final consent before hashing.
            bundle["consent"] = {
                "grant_ref": self.consent.grant_ref("diagnostics"),
                "scope": "diagnostics",
                "policy_version": self.consent.policy_version,
            }
            actual = self._document_sha256(bundle)
            if bundle.get("content_sha256") and bundle["content_sha256"] != actual:
                return {"uploaded": False, "reason": "bundle_modified",
                        "expected": bundle["content_sha256"], "actual": actual}
            if preview_sha256 != actual:
                return {"uploaded": False, "reason": "preview_hash_mismatch",
                        "expected": preview_sha256, "actual": actual}
            issues = privacy.scan_document(bundle)
            if issues:
                self.outbox.record_privacy_rejection()
                return {"uploaded": False, "reason": "privacy_rejected",
                        "issues": issues[:5]}
            bundle["content_sha256"] = actual
            from ovo_acceptance import model
            errors = model.validate_document(bundle, "diagnostic_bundle")
            if errors:
                return {"uploaded": False, "reason": "contract_invalid", "errors": errors[:5]}
            result = self.outbox.enqueue(
                product=self.product, product_version=self.version, kind="diagnostic",
                event_id=bundle["bundle_id"], scope="diagnostics", priority=100,
                occurred_at=bundle["created_at"], payload=bundle,
                consent_revision=self.consent.revision("diagnostics"))
            if not result.get("accepted"):
                return {"uploaded": False, "reason": result.get("status", "not_accepted")}
            result = self.flush(timeout=0.5)
            result["content_sha256"] = actual
            return result
        except Exception as error:
            return {"uploaded": False, "reason": "telemetry_error",
                    "detail": "%s: %s" % (type(error).__name__, str(error)[:120])}

    # ------------------------------------------------------------------ flush
    def _batch(self, scope: str, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        events = [row["payload"] for row in rows]
        return {
            "schema": SCHEMA_TELEMETRY_BATCH,
            "batch_id": ids.new_batch_id(),
            "product": self.product,
            "product_version": self.version,
            "source_instance_id": (rows[0]["payload"].get("collection", {}).get(
                "source_instance_id") if rows else self.outbox.source_instance_id(
                    self.product, scope, self.outbox.sequence_epoch())),
            "sequence_epoch": (rows[0]["payload"].get("collection", {}).get(
                "sequence_epoch") if rows else self.outbox.sequence_epoch()),
            "consent": {
                "grant_ref": self.consent.grant_ref(scope),
                "scopes": [scope],
                "policy_version": self.consent.policy_version,
            },
            "events": events,
            "sent_at": _utc(),
            "client": {"sdk_version": SDK_VERSION,
                       "python": "%d.%d.%d" % sys.version_info[:3]},
        }

    def _upload_rows(self, kind: str, scope: str, rows: List[Dict[str, Any]],
                     timeout: float) -> Dict[str, Any]:
        from ovo_acceptance import model
        ids_to_ack: List[str] = []
        ids_to_dead: List[str] = []
        errors: List[Dict[str, Any]] = []
        paused = False
        if kind == "usage":
            batch = self._batch(scope, rows)
            errors_found = model.validate_document(batch, "telemetry_batch")
            if errors_found:
                self.outbox.move_to_dead(self.product, kind,
                                         [row["event_id"] for row in rows],
                                         "BATCH_INVALID")
                self.outbox.record_privacy_rejection(len(rows))
                return {"acked": 0, "dead": len(rows), "errors": errors_found[:3]}
            status, body, headers = self.transport.post_with_headers(
                "/v1/telemetry/batches", batch)
            if status in (200, 202):
                accepted = [str(value) for value in body.get("accepted") or []]
                duplicates = [str(value) for value in body.get("duplicates") or []]
                rejected = body.get("rejected") or []
                if not accepted and not duplicates and not rejected:
                    self.outbox.release(self.product, kind,
                                        [row["event_id"] for row in rows], "ack_missing")
                    return {"acked": 0, "dead": 0, "errors": [{"code": "ACK_MISSING"}]}
                ids_to_ack = accepted + duplicates
                for item in rejected:
                    if isinstance(item, dict) and item.get("event_id"):
                        ids_to_dead.append(str(item["event_id"]))
                        errors.append({"code": str(item.get("code") or "REJECTED")})
                remaining = {row["event_id"] for row in rows} - set(ids_to_ack) - set(ids_to_dead)
                if remaining:
                    self.outbox.release(self.product, kind, sorted(remaining), "not_in_ack")
            elif status in (401, 403):
                self.consent.pause_upload(scope, "HTTP_%s" % status)
                self.outbox.release(self.product, kind,
                                    [row["event_id"] for row in rows], "AUTH_%s" % status)
                paused = True
            elif status in (404, 422):
                self.outbox.move_to_dead(self.product, kind,
                                         [row["event_id"] for row in rows],
                                         "HTTP_%s" % status)
                ids_to_dead = [row["event_id"] for row in rows]
                errors.append({"code": "HTTP_%s" % status})
            else:
                self.outbox.release(self.product, kind,
                                    [row["event_id"] for row in rows],
                                    str(body.get("error") or status))
                errors.append({"code": "HTTP_%s" % status})
        else:
            path = "/v1/feedback" if kind == "feedback" else "/v1/diagnostics"
            for row in rows:
                status, body, _headers = self.transport.post_with_headers(
                    path, row["payload"])
                duplicates = body.get("duplicates") or body.get("duplicate") or []
                if status in (200, 202) and (body.get("accepted") or duplicates
                                             or body.get("status") in ("accepted", "duplicate")):
                    ids_to_ack.append(row["event_id"])
                elif status in (401, 403):
                    self.consent.pause_upload(scope, "HTTP_%s" % status)
                    self.outbox.release(self.product, kind, [row["event_id"]],
                                        "AUTH_%s" % status)
                    paused = True
                elif status in (404, 422):
                    self.outbox.move_to_dead(self.product, kind, [row["event_id"]],
                                             "HTTP_%s" % status)
                    ids_to_dead.append(row["event_id"])
                    errors.append({"code": "HTTP_%s" % status})
                elif status in (200, 202):
                    self.outbox.release(self.product, kind, [row["event_id"]], "ack_missing")
                    errors.append({"code": "ACK_MISSING"})
                else:
                    self.outbox.release(self.product, kind, [row["event_id"]],
                                        str(body.get("error") or status))
                    errors.append({"code": "HTTP_%s" % status})
        if ids_to_ack:
            self.outbox.mark_acked(self.product, kind, ids_to_ack)
        return {"acked": len(ids_to_ack), "dead": len(ids_to_dead),
                "paused": paused, "errors": errors}

    def flush(self, timeout: Optional[float] = None) -> Dict[str, Any]:
        with self._flush_serial:
            return self._flush_locked(timeout)

    def _flush_locked(self, timeout: Optional[float] = None) -> Dict[str, Any]:
        if self._closed:
            return {"uploaded": 0, "reason": "client_closed"}
        if not self.consent.remote_enabled or not getattr(self.transport, "endpoint", ""):
            return {"uploaded": 0, "reason": "remote_disabled"}
        old_timeout = getattr(self.transport, "timeout", None)
        if timeout is not None and old_timeout is not None:
            try:
                self.transport.timeout = min(float(old_timeout), max(0.05, float(timeout)))
            except (TypeError, ValueError):
                pass
        uploaded = acked = dead = 0
        errors: List[Dict[str, Any]] = []
        try:
            for kind, scope in (("usage", "usage"), ("usage", "outcomes"),
                                ("feedback", "feedback"), ("diagnostic", "diagnostics")):
                if not self.consent.can_upload(scope):
                    continue
                rows = self.outbox.pending(product=self.product, kind=kind,
                                           scope=scope, limit=BATCH_MAX_EVENTS,
                                           max_bytes=BATCH_MAX_BYTES)
                if not rows:
                    continue
                revision = self.consent.revision(scope)
                stale = [row for row in rows
                         if int(row.get("consent_revision") or 0) not in (0, revision)]
                current = [row for row in rows if row not in stale]
                if stale:
                    self.outbox.delete_ids(self.product, kind,
                                           [row["event_id"] for row in stale])
                if not current:
                    continue
                result = self._upload_rows(kind, scope, current, timeout or 1.0)
                acked += int(result.get("acked", 0))
                dead += int(result.get("dead", 0))
                errors.extend(result.get("errors", []))
                if result.get("acked"):
                    uploaded += 1
                if result.get("paused"):
                    errors.append({"code": "UPLOAD_PAUSED", "scope": scope})
            self.consent.record_upload("; ".join(item.get("code", "") for item in errors[:3]))
        finally:
            if timeout is not None and old_timeout is not None:
                try:
                    self.transport.timeout = old_timeout
                except (TypeError, ValueError):
                    pass
            self._last_flush = time.time()
        return {"uploaded": uploaded, "acked": acked, "dead": dead,
                "errors": errors[:5], "reason": "" if acked else "nothing_acked"}

    # ------------------------------------------------------------------ state
    def status(self) -> Dict[str, Any]:
        stats = self.outbox.stats(product=self.product)
        return {
            "schema": "ovo.telemetry-status/1",
            "product": self.product,
            "product_version": self.version,
            "sdk_version": SDK_VERSION,
            "installation_ref": self.consent.installation_ref(),
            "consent": self.consent.document(),
            "outbox": stats,
            "upload_scopes": self.consent.upload_scopes(),
            "capture_scopes": self.consent.capture_scopes(),
            "endpoint": getattr(self.transport, "endpoint", ""),
            "remote_enabled": self.consent.remote_enabled,
            "boundary": "本地记录不是业务结果；只有服务器 ACK 才清空队列，未回传不等于已送达。",
        }

    def inspect(self, limit: int = 100, include_acked: bool = False,
                include_dead: bool = False) -> List[Dict[str, Any]]:
        return self.outbox.inspect(product=self.product, limit=limit,
                                   include_acked=include_acked,
                                   include_dead=include_dead)

    def purge(self) -> int:
        return self.outbox.purge(product=self.product, everything=True,
                                 include_dead=True)

    def shutdown(self, flush_timeout: Optional[float] = 0.5) -> Dict[str, Any]:
        if self._closed:
            return {"uploaded": 0, "reason": "client_closed"}
        result: Dict[str, Any] = {"uploaded": 0, "reason": "remote_disabled"}
        try:
            thread = self._flush_thread
            if thread is not None and thread.is_alive():
                thread.join(timeout=flush_timeout or 1.0)
            days = self.consent.retention_days
            self.outbox.retention_sweep(ack_days=days, pending_days=days)
            if flush_timeout is not None:
                result = self.flush(timeout=flush_timeout)
        finally:
            self._closed = True
        return result


def get_client(product: str, version: str, **kwargs) -> TelemetryClient:
    home = str(kwargs.get("home") or os.environ.get("OVO_TELEMETRY_HOME") or DEFAULT_HOME)
    key = (product, home, kwargs.get("entrypoint", "sdk"))
    with _CLIENTS_LOCK:
        client = _CLIENTS.get(key)
        if client is None or client._closed:
            client = TelemetryClient(product, version, **kwargs)
            _CLIENTS[key] = client
        return client


def reset_client() -> None:
    with _CLIENTS_LOCK:
        _CLIENTS.clear()
