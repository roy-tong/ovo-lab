"""Host-agnostic continuous task scheduler & lifecycle bridge (OVO-06 / FIX-05).

Reuses the calling host's scheduler (no custom daemon or background threads):

* ``PersistentHostStore`` (in ``_host_store``) provides SQLite-backed atomic
  lease claiming with monotonic fencing tokens, crash-safe
  ``external_dispatched`` -> ``write_outcome_unknown`` detection, and external
  readback reconciliation (modeled after Growovo's Action Gateway).
* ``create_schedule`` builds an ``ovo.managed-schedule/1`` state record.
* ``evaluate_due`` runs fail-closed authorization checks and evaluates interval
  due windows while preserving original business idempotency keys across
  tick-window resumes.
* ``dispatch_tick`` enforces atomic execution claiming, blocks elevated/high
  or external-side-effect tasks without a persistent store, handles crashes and
  ``write_outcome_unknown`` fail-closed (or via ``reconcile_fn``), optionally
  mirrors runs/checkpoints in a ``TaskLedger``, and emits ``ovo.host-dispatch/1``.

Pure Python standard library only.
"""
from __future__ import annotations

import hashlib
import threading
import uuid
from datetime import timedelta
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from . import verdicts
from ._host_store import (
    LeaseLostError,
    PersistentHostStore,
    _idempotency_key,
    _iso,
    _parse_dt,
    _resolve_store,
    _tick_window,
)

SCHEDULE_SCHEMA = "ovo.managed-schedule/1"
DISPATCH_SCHEMA = "ovo.host-dispatch/1"
VALID_PRODUCTS: Tuple[str, ...] = ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo", "family")
VALID_RISK_TIERS: Tuple[str, ...] = ("low", "standard", "elevated", "high")

_MEM_LOCK = threading.Lock()
_MEM_IN_FLIGHT: set = set()


def create_schedule(
    task_id: str,
    product: str,
    interval_seconds: int,
    *,
    authorization_id: Optional[str] = None,
    authorization_expires_at: Optional[Any] = None,
    max_retries: int = 3,
    risk_tier: str = "standard",
    external_side_effect: bool = False,
    now: Optional[Any] = None,
) -> Dict[str, Any]:
    """Create an ``ovo.managed-schedule/1`` schedule record."""
    tid = str(task_id or "").strip()
    if not tid:
        raise ValueError("task_id must be a non-empty string")
    prod = str(product or "").strip().lower()
    if prod not in VALID_PRODUCTS:
        raise ValueError("unknown product: %r (expected one of %s)" % (product, ", ".join(VALID_PRODUCTS)))
    tier = str(risk_tier or "standard").strip().lower()
    if tier not in VALID_RISK_TIERS:
        raise ValueError("unknown risk_tier: %r (expected one of %s)" % (risk_tier, ", ".join(VALID_RISK_TIERS)))
    if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, (int, float)) or interval_seconds <= 0:
        raise ValueError("interval_seconds must be a positive number")
    if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
        raise ValueError("max_retries must be a non-negative integer")

    now_str = _iso(_parse_dt(now))
    expires_str = _iso(_parse_dt(authorization_expires_at)) if authorization_expires_at is not None else None
    sched_hash = hashlib.sha256(("%s:%s" % (prod, tid)).encode("utf-8")).hexdigest()[:12]
    return {
        "schema": SCHEDULE_SCHEMA, "schedule_id": "sched-%s" % sched_hash,
        "task_id": tid, "product": prod, "risk_tier": tier,
        "external_side_effect": bool(external_side_effect or tier in ("elevated", "high")),
        "interval_seconds": interval_seconds,
        "authorization_id": str(authorization_id).strip() if authorization_id else None,
        "authorization_expires_at": expires_str,
        "max_retries": max_retries, "retry_count": 0, "status": "active", "paused": False,
        "blocked_reason_code": "", "escalation_required": False,
        "created_at": now_str, "last_tick_at": None, "next_due_at": now_str,
        "last_tick_window": None, "resume_checkpoint": None, "completed_windows": [],
    }


def _resolve_business_identity(
    schedule: Mapping[str, Any],
    tick_window: int,
    *,
    checkpoint: Optional[Mapping[str, Any]] = None,
    pending_record: Optional[Mapping[str, Any]] = None,
) -> Tuple[str, int]:
    """Preserve original business idempotency key across tick-window resumes."""
    task_id = str(schedule["task_id"])
    cp = checkpoint if isinstance(checkpoint, Mapping) else (
        schedule.get("resume_checkpoint") if isinstance(schedule.get("resume_checkpoint"), Mapping) else None
    )
    if isinstance(pending_record, Mapping) and str(pending_record.get("business_idem_key") or "").strip():
        return str(pending_record["business_idem_key"]).strip(), int(pending_record.get("origin_tick_window", tick_window))
    if isinstance(cp, Mapping):
        orig_key = str(cp.get("business_idempotency_key") or cp.get("idempotency_key") or "").strip()
        if orig_key:
            return orig_key, int(cp.get("origin_tick_window", cp.get("tick_window", tick_window)))
    return _idempotency_key(task_id, tick_window), tick_window


def _eval_result(due: bool, verdict: str, reason: str, now_str: str, window: int,
                 origin_window: int, idem_key: str, next_due: Any, *,
                 escalate: bool = False, blocked_code: str = "") -> Dict[str, Any]:
    return {
        "due": due, "verdict": verdict, "reason": reason,
        "escalation_required": escalate, "blocked_reason_code": blocked_code,
        "evaluated_at": now_str, "tick_window": window, "origin_tick_window": origin_window,
        "idempotency_key": idem_key, "business_idempotency_key": idem_key, "next_due_at": next_due,
    }


def _pause_schedule(schedule: Dict[str, Any], reason_code: str) -> None:
    schedule["paused"] = True
    schedule["status"] = "paused"
    schedule["escalation_required"] = True
    schedule["blocked_reason_code"] = reason_code


def evaluate_due(
    schedule: Dict[str, Any],
    *,
    now: Optional[Any] = None,
    authorization_revoked: bool = False,
    store: Any = None,
) -> Dict[str, Any]:
    """Evaluate authorization, pause state and due window (fail-closed)."""
    if not isinstance(schedule, dict) or schedule.get("schema") != SCHEDULE_SCHEMA:
        raise ValueError("schedule must be an %s dict" % SCHEDULE_SCHEMA)

    host_store = _resolve_store(store)
    now_dt = _parse_dt(now)
    now_str = _iso(now_dt)
    task_id = str(schedule["task_id"])
    window = _tick_window(now_dt, float(schedule["interval_seconds"]))
    pending = host_store.find_pending_operation(task_id) if host_store is not None else None
    idem_key, orig_win = _resolve_business_identity(schedule, window, pending_record=pending)
    next_due = schedule.get("next_due_at")

    if authorization_revoked:
        _pause_schedule(schedule, "authorization_revoked")
        return _eval_result(False, "BLOCKED", "authorization_revoked", now_str, window, orig_win,
                            idem_key, next_due, escalate=True, blocked_code="authorization_revoked")

    expires_raw = schedule.get("authorization_expires_at")
    if expires_raw is not None and now_dt >= _parse_dt(expires_raw):
        _pause_schedule(schedule, "authorization_expired")
        return _eval_result(False, "EXPIRED", "authorization_expired", now_str, window, orig_win,
                            idem_key, next_due, escalate=True, blocked_code="authorization_expired")

    if schedule.get("paused") or schedule.get("status") in ("paused", "cancelled", "completed"):
        status = str(schedule.get("status") or "paused")
        reason = str(schedule.get("blocked_reason_code") or "schedule_%s" % status)
        verdict = "NOT_APPLICABLE" if status in ("cancelled", "completed") else "BLOCKED"
        return _eval_result(False, verdict, reason, now_str, window, orig_win, idem_key, next_due,
                            escalate=bool(schedule.get("escalation_required", False)),
                            blocked_code=str(schedule.get("blocked_reason_code") or reason))

    max_retries, retry_count = int(schedule.get("max_retries") or 0), int(schedule.get("retry_count") or 0)
    if max_retries > 0 and retry_count >= max_retries:
        _pause_schedule(schedule, "max_retries_exceeded")
        return _eval_result(False, "BLOCKED", "max_retries_exceeded", now_str, window, orig_win,
                            idem_key, next_due, escalate=True, blocked_code="max_retries_exceeded")

    completed = schedule.get("completed_windows") or []
    existing = host_store.get_record(task_id, idem_key) if host_store is not None else None
    if idem_key in completed or (existing and existing.get("state") == "succeeded"):
        return _eval_result(False, "NOT_APPLICABLE", "already_executed", now_str, window, orig_win, idem_key, next_due)

    has_pending_resume = schedule.get("resume_checkpoint") is not None or pending is not None
    if next_due is not None and not has_pending_resume:
        next_due_dt = _parse_dt(next_due)
        if now_dt < next_due_dt:
            return _eval_result(False, "NOT_APPLICABLE", "not_due", now_str, window, orig_win, idem_key, _iso(next_due_dt))

    return _eval_result(True, verdicts.aggregate(), "resume_pending" if has_pending_resume else "due",
                        now_str, window, orig_win, idem_key, next_due or now_str)


def _ledger_start_or_resume(
    ledger: Any, task_id: str, idempotency_key: str, effective_checkpoint: Optional[Mapping[str, Any]],
) -> Optional[str]:
    if ledger is None:
        return None
    try:
        ledger.get_task(task_id)
    except Exception:
        return None
    prev_run_id = str(effective_checkpoint.get("ledger_run_id") or "") if isinstance(effective_checkpoint, Mapping) else ""
    if prev_run_id:
        try:
            resumed = ledger.resume_run(prev_run_id, actor="host")
            return str((resumed.get("run") or {}).get("run_id") or prev_run_id)
        except Exception:
            pass
    try:
        run = ledger.start_run(task_id, idempotency_key=idempotency_key, actor="host")
        return str(run.get("run_id") or "")
    except Exception:
        return None


def _dispatch_receipt(
    schedule: Mapping[str, Any], *, tick_window: int, origin_tick_window: int, idem_key: str,
    now_str: str, status: str, reason: str, verdict: str, duplicate_prevented: bool = False,
    escalation_required: bool = False, blocked_reason_code: str = "", resumed: bool = False,
    resume_checkpoint: Optional[Dict[str, Any]] = None, ledger_run_id: Optional[str] = None,
    worker_id: str = "", fence_token: Optional[int] = None, result: Any = None,
) -> Dict[str, Any]:
    return {
        "schema": DISPATCH_SCHEMA, "schedule_id": schedule["schedule_id"],
        "task_id": str(schedule["task_id"]), "product": str(schedule["product"]),
        "tick_window": tick_window, "origin_tick_window": origin_tick_window,
        "idempotency_key": idem_key, "business_idempotency_key": idem_key,
        "dispatched_at": now_str, "status": status, "reason": reason, "verdict": verdict,
        "duplicate_prevented": duplicate_prevented, "escalation_required": escalation_required,
        "blocked_reason_code": blocked_reason_code, "resumed_from_checkpoint": resumed,
        "resume_checkpoint": resume_checkpoint, "ledger_run_id": ledger_run_id,
        "worker_id": worker_id, "fence_token": fence_token, "result": result,
    }


def _mark_schedule_succeeded(schedule: Dict[str, Any], now_dt: Any, now_str: str,
                             tick_window: int, idem_key: str) -> None:
    schedule["resume_checkpoint"] = None
    schedule["retry_count"] = 0
    schedule["last_tick_at"] = now_str
    schedule["last_tick_window"] = tick_window
    schedule["next_due_at"] = _iso(now_dt + timedelta(seconds=float(schedule["interval_seconds"])))
    completed = schedule.setdefault("completed_windows", [])
    if idem_key not in completed:
        completed.append(idem_key)


def _handle_unknown_claim(
    host_store: PersistentHostStore, schedule: Dict[str, Any], claim: Dict[str, Any],
    *, task_id: str, product: str, tick_window: int, origin_window: int, idem_key: str,
    now_dt: Any, now_str: str, wid: str, lease_seconds: float,
    reconcile_fn: Optional[Callable[[Dict[str, Any]], Mapping[str, Any]]],
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Handle ``write_outcome_unknown`` via optional external readback or fail closed."""
    if reconcile_fn is not None:
        rec_out = reconcile_fn({
            "task_id": task_id, "product": product, "schedule_id": schedule["schedule_id"],
            "tick_window": tick_window, "origin_tick_window": origin_window,
            "idempotency_key": idem_key, "business_idempotency_key": idem_key,
            "external_ref": claim.get("external_ref") or "", "checkpoint": claim.get("checkpoint"),
            "now": now_str,
        }) or {}
        outcome = str(rec_out.get("outcome") or "unknown").strip().lower()
        payload = rec_out.get("result")
        ext_ref = str(rec_out.get("external_ref") or claim.get("external_ref") or "")
        new_state = host_store.reconcile_unknown(
            task_id, idem_key, outcome=outcome, now_dt=now_dt, result=payload, external_ref=ext_ref
        )
        if new_state == "succeeded":
            _mark_schedule_succeeded(schedule, now_dt, now_str, tick_window, idem_key)
            return None, _dispatch_receipt(
                schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                now_str=now_str, status="succeeded", reason="reconciled_external_succeeded",
                verdict=verdicts.aggregate(), duplicate_prevented=True, resumed=True,
                worker_id=wid, fence_token=claim.get("fence_token"), result=payload,
            )
        if new_state == "interrupted":
            reclaimed = host_store.claim_execution(
                task_id, idem_key, tick_window, wid,
                now_dt=now_dt, lease_seconds=lease_seconds, origin_tick_window=origin_window,
            )
            if reclaimed["acquired"]:
                return reclaimed, None
            return None, _dispatch_receipt(
                schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                now_str=now_str, status="skipped_in_flight", reason=reclaimed["outcome"],
                verdict="NOT_APPLICABLE", duplicate_prevented=True, worker_id=wid,
                fence_token=reclaimed.get("fence_token"),
            )

    _pause_schedule(schedule, "write_outcome_unknown")
    return None, _dispatch_receipt(
        schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
        now_str=now_str, status="write_outcome_unknown", reason="write_outcome_unknown",
        verdict="BLOCKED", duplicate_prevented=True, escalation_required=True,
        blocked_reason_code="write_outcome_unknown",
        resume_checkpoint=claim.get("checkpoint") or schedule.get("resume_checkpoint"),
        worker_id=wid, fence_token=claim.get("fence_token"),
    )


def dispatch_tick(
    schedule: Dict[str, Any],
    runner_fn: Callable[[Dict[str, Any]], Any],
    *,
    checkpoint: Optional[Dict[str, Any]] = None,
    now: Optional[Any] = None,
    authorization_revoked: bool = False,
    ledger: Any = None,
    store: Any = None,
    worker_id: Optional[str] = None,
    lease_seconds: float = 300.0,
    reconcile_fn: Optional[Callable[[Dict[str, Any]], Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Execute one bounded scheduler tick with atomic claiming and crash-safe resume."""
    host_store = _resolve_store(store)
    wid = str(worker_id or ("worker-%s" % uuid.uuid4().hex[:12]))
    now_dt = _parse_dt(now)
    now_str = _iso(now_dt)

    needs_store = bool(
        schedule.get("external_side_effect")
        or str(schedule.get("risk_tier") or "standard").lower() in ("elevated", "high")
    )
    if needs_store and host_store is None:
        window = _tick_window(now_dt, float(schedule["interval_seconds"]))
        idem_key, orig_win = _resolve_business_identity(schedule, window, checkpoint=checkpoint)
        _pause_schedule(schedule, "persistent_store_required")
        return _dispatch_receipt(
            schedule, tick_window=window, origin_tick_window=orig_win, idem_key=idem_key,
            now_str=now_str, status="blocked", reason="persistent_store_required", verdict="BLOCKED",
            escalation_required=True, blocked_reason_code="persistent_store_required",
            resume_checkpoint=schedule.get("resume_checkpoint"), worker_id=wid,
        )

    evaluation = evaluate_due(schedule, now=now_dt, authorization_revoked=authorization_revoked, store=host_store)
    task_id, product, tick_window = str(schedule["task_id"]), str(schedule["product"]), evaluation["tick_window"]
    pending = host_store.find_pending_operation(task_id) if host_store is not None else None
    idem_key, origin_window = _resolve_business_identity(
        schedule, tick_window, checkpoint=checkpoint, pending_record=pending
    )

    if not evaluation["due"]:
        is_dup = evaluation["reason"] == "already_executed"
        return _dispatch_receipt(
            schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
            now_str=now_str, status="skipped_duplicate" if is_dup else "skipped",
            reason=evaluation["reason"], verdict="PASS" if is_dup else evaluation["verdict"],
            duplicate_prevented=is_dup, escalation_required=evaluation["escalation_required"],
            blocked_reason_code=evaluation["blocked_reason_code"],
            resume_checkpoint=schedule.get("resume_checkpoint"), worker_id=wid,
        )

    fence_token: Optional[int] = None
    store_checkpoint: Optional[Dict[str, Any]] = None
    mem_claim_key: Optional[Tuple[str, str]] = None

    if host_store is not None:
        claim = host_store.claim_execution(
            task_id, idem_key, tick_window, wid,
            now_dt=now_dt, lease_seconds=lease_seconds, origin_tick_window=origin_window,
        )
        origin_window = int(claim.get("origin_tick_window", origin_window))
        if not claim["acquired"]:
            outcome = claim["outcome"]
            if outcome == "already_executed":
                completed = schedule.setdefault("completed_windows", [])
                if idem_key not in completed:
                    completed.append(idem_key)
                return _dispatch_receipt(
                    schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                    now_str=now_str, status="skipped_duplicate", reason="already_executed", verdict="PASS",
                    duplicate_prevented=True, worker_id=wid, fence_token=claim.get("fence_token"),
                    result=claim.get("result"),
                )
            if outcome == "in_flight":
                return _dispatch_receipt(
                    schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                    now_str=now_str, status="skipped_in_flight", reason="already_in_flight",
                    verdict="NOT_APPLICABLE", duplicate_prevented=True,
                    resume_checkpoint=schedule.get("resume_checkpoint"), worker_id=wid,
                    fence_token=claim.get("fence_token"),
                )
            reclaimed, early_receipt = _handle_unknown_claim(
                host_store, schedule, claim, task_id=task_id, product=product,
                tick_window=tick_window, origin_window=origin_window, idem_key=idem_key,
                now_dt=now_dt, now_str=now_str, wid=wid, lease_seconds=lease_seconds,
                reconcile_fn=reconcile_fn,
            )
            if early_receipt is not None:
                return early_receipt
            claim = reclaimed  # type: ignore[assignment]
        fence_token = int(claim["fence_token"])
        store_checkpoint = claim.get("checkpoint")
    else:
        mem_claim_key = (str(schedule["schedule_id"]), idem_key)
        with _MEM_LOCK:
            if mem_claim_key in _MEM_IN_FLIGHT:
                return _dispatch_receipt(
                    schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                    now_str=now_str, status="skipped_in_flight", reason="already_in_flight",
                    verdict="NOT_APPLICABLE", duplicate_prevented=True,
                    resume_checkpoint=schedule.get("resume_checkpoint"), worker_id=wid,
                )
            _MEM_IN_FLIGHT.add(mem_claim_key)

    try:
        effective_cp = (
            dict(checkpoint) if checkpoint is not None else (
                dict(schedule["resume_checkpoint"]) if isinstance(schedule.get("resume_checkpoint"), Mapping)
                else (dict(store_checkpoint) if isinstance(store_checkpoint, Mapping) else None)
            )
        )
        resumed = effective_cp is not None
        ledger_run_id = _ledger_start_or_resume(ledger, task_id, idem_key, effective_cp)
        latest_saved: Dict[str, Optional[Dict[str, Any]]] = {"value": None}
        ext_dispatched = {"value": False}

        def save_checkpoint(step_id: str, state: Mapping[str, Any]) -> Dict[str, Any]:
            cp = {
                "step_id": str(step_id), "state": dict(state), "saved_at": now_str,
                "tick_window": tick_window, "origin_tick_window": origin_window,
                "idempotency_key": idem_key, "business_idempotency_key": idem_key,
            }
            if ledger_run_id:
                cp["ledger_run_id"] = ledger_run_id
                try:
                    ledger.checkpoint(ledger_run_id, str(step_id), data=dict(state), actor="host")
                except Exception:
                    pass
            if host_store is not None and fence_token is not None:
                host_store.save_checkpoint(task_id, idem_key, wid, fence_token, cp, now_dt=now_dt)
            latest_saved["value"] = cp
            return cp

        def mark_external_dispatched(external_ref: str = "") -> Dict[str, Any]:
            ext_dispatched["value"] = True
            if host_store is not None and fence_token is not None:
                return host_store.mark_external_dispatched(
                    task_id, idem_key, wid, fence_token, now_dt=now_dt, external_ref=external_ref
                )
            return {"task_id": task_id, "business_idem_key": idem_key, "state": "external_dispatched", "external_ref": external_ref}

        def ensure_lease() -> bool:
            if host_store is not None and fence_token is not None:
                return host_store.verify_lease(task_id, idem_key, wid, fence_token, now_dt=now_dt)
            return True

        context: Dict[str, Any] = {
            "task_id": task_id, "product": product, "schedule_id": schedule["schedule_id"],
            "tick_window": tick_window, "origin_tick_window": origin_window,
            "idempotency_key": idem_key, "business_idempotency_key": idem_key,
            "worker_id": wid, "fence_token": fence_token, "checkpoint": effective_cp, "now": now_str,
            "save_checkpoint": save_checkpoint, "mark_external_dispatched": mark_external_dispatched,
            "ensure_lease": ensure_lease,
        }

        try:
            output = runner_fn(context)
        except InterruptedError as exc:
            if ext_dispatched["value"]:
                if host_store is not None and fence_token is not None:
                    try:
                        host_store.finish_execution(task_id, idem_key, wid, fence_token, "write_outcome_unknown",
                                                    now_dt=now_dt, checkpoint=latest_saved["value"], error=str(exc) or "interrupted_after_external_dispatch")
                    except LeaseLostError:
                        pass
                _pause_schedule(schedule, "write_outcome_unknown")
                return _dispatch_receipt(
                    schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                    now_str=now_str, status="write_outcome_unknown", reason=str(exc) or "interrupted_after_external_dispatch",
                    verdict="BLOCKED", escalation_required=True, blocked_reason_code="write_outcome_unknown",
                    resumed=resumed, resume_checkpoint=latest_saved["value"], ledger_run_id=ledger_run_id,
                    worker_id=wid, fence_token=fence_token,
                )
            attached = getattr(exc, "checkpoint", None)
            if isinstance(attached, Mapping):
                resume_cp = dict(attached)
                resume_cp.setdefault("step_id", "interrupted")
            elif latest_saved["value"] is not None:
                resume_cp = dict(latest_saved["value"])
            else:
                resume_cp = {"step_id": "interrupted",
                             "state": dict(effective_cp.get("state", {})) if isinstance(effective_cp, Mapping) else {},
                             "reason": str(exc) or "interrupted"}
            resume_cp.setdefault("tick_window", tick_window)
            resume_cp.setdefault("origin_tick_window", origin_window)
            resume_cp.setdefault("idempotency_key", idem_key)
            resume_cp.setdefault("business_idempotency_key", idem_key)
            if ledger_run_id:
                resume_cp["ledger_run_id"] = ledger_run_id
                try:
                    if latest_saved["value"] is None:
                        ledger.checkpoint(ledger_run_id, str(resume_cp.get("step_id") or "interrupted"),
                                          data=dict(resume_cp.get("state") or {}), actor="host")
                    ledger.finish_run(ledger_run_id, "interrupted", error=str(exc) or "interrupted", actor="host")
                except Exception:
                    pass
            if host_store is not None and fence_token is not None:
                try:
                    host_store.finish_execution(task_id, idem_key, wid, fence_token, "interrupted",
                                                now_dt=now_dt, checkpoint=resume_cp, error=str(exc) or "interrupted")
                except LeaseLostError:
                    pass
            schedule["resume_checkpoint"] = resume_cp
            return _dispatch_receipt(
                schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                now_str=now_str, status="interrupted", reason=str(exc) or "interrupted",
                verdict=verdicts.to_canonical(verdicts.aggregate(unchecked=1)),
                resumed=resumed, resume_checkpoint=resume_cp, ledger_run_id=ledger_run_id,
                worker_id=wid, fence_token=fence_token,
            )
        except Exception as exc:
            if ext_dispatched["value"]:
                if host_store is not None and fence_token is not None:
                    try:
                        host_store.finish_execution(task_id, idem_key, wid, fence_token, "write_outcome_unknown",
                                                    now_dt=now_dt, checkpoint=latest_saved["value"], error=str(exc))
                    except LeaseLostError:
                        pass
                _pause_schedule(schedule, "write_outcome_unknown")
                if ledger_run_id:
                    try:
                        ledger.finish_run(ledger_run_id, "failed", error="write_outcome_unknown: %s" % exc, actor="host")
                    except Exception:
                        pass
                return _dispatch_receipt(
                    schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                    now_str=now_str, status="write_outcome_unknown", reason=str(exc), verdict="BLOCKED",
                    escalation_required=True, blocked_reason_code="write_outcome_unknown", resumed=resumed,
                    resume_checkpoint=latest_saved["value"] or schedule.get("resume_checkpoint"),
                    ledger_run_id=ledger_run_id, worker_id=wid, fence_token=fence_token,
                )
            schedule["retry_count"] = int(schedule.get("retry_count") or 0) + 1
            max_retries = int(schedule.get("max_retries") or 0)
            escalate = max_retries > 0 and schedule["retry_count"] >= max_retries
            if escalate:
                _pause_schedule(schedule, "max_retries_exceeded")
            if host_store is not None and fence_token is not None:
                try:
                    host_store.finish_execution(task_id, idem_key, wid, fence_token, "failed", now_dt=now_dt, error=str(exc))
                except LeaseLostError:
                    pass
            if ledger_run_id:
                try:
                    ledger.finish_run(ledger_run_id, "failed", error=str(exc), actor="host")
                except Exception:
                    pass
            return _dispatch_receipt(
                schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                now_str=now_str, status="failed", reason=str(exc), verdict=verdicts.aggregate(errors=1),
                escalation_required=escalate, blocked_reason_code="max_retries_exceeded" if escalate else "",
                resumed=resumed, resume_checkpoint=schedule.get("resume_checkpoint"),
                ledger_run_id=ledger_run_id, worker_id=wid, fence_token=fence_token,
            )

        if isinstance(output, Mapping) and output.get("status") == "interrupted":
            partial_cp = dict(output.get("checkpoint") or latest_saved["value"] or {"step_id": "partial"})
            partial_cp.setdefault("step_id", "partial")
            partial_cp.setdefault("tick_window", tick_window)
            partial_cp.setdefault("origin_tick_window", origin_window)
            partial_cp.setdefault("idempotency_key", idem_key)
            partial_cp.setdefault("business_idempotency_key", idem_key)
            if ledger_run_id:
                partial_cp["ledger_run_id"] = ledger_run_id
                try:
                    ledger.checkpoint(ledger_run_id, str(partial_cp["step_id"]),
                                      data=dict(partial_cp.get("state") or partial_cp), actor="host")
                    ledger.finish_run(ledger_run_id, "interrupted", error="partial checkpoint", actor="host")
                except Exception:
                    pass
            if host_store is not None and fence_token is not None:
                host_store.finish_execution(task_id, idem_key, wid, fence_token, "interrupted",
                                            now_dt=now_dt, checkpoint=partial_cp, error="partial checkpoint")
            schedule["resume_checkpoint"] = partial_cp
            return _dispatch_receipt(
                schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
                now_str=now_str, status="interrupted", reason=str(output.get("reason") or "partial_checkpoint"),
                verdict=verdicts.to_canonical(verdicts.aggregate(unchecked=1)), resumed=resumed,
                resume_checkpoint=partial_cp, ledger_run_id=ledger_run_id, worker_id=wid,
                fence_token=fence_token, result=dict(output),
            )

        if host_store is not None and fence_token is not None:
            host_store.finish_execution(task_id, idem_key, wid, fence_token, "succeeded", now_dt=now_dt, result=output)
        _mark_schedule_succeeded(schedule, now_dt, now_str, tick_window, idem_key)
        if ledger_run_id:
            try:
                ledger.finish_run(ledger_run_id, "succeeded", actor="host")
            except Exception:
                pass
        return _dispatch_receipt(
            schedule, tick_window=tick_window, origin_tick_window=origin_window, idem_key=idem_key,
            now_str=now_str, status="succeeded", reason="completed", verdict=verdicts.aggregate(),
            resumed=resumed, resume_checkpoint=None, ledger_run_id=ledger_run_id,
            worker_id=wid, fence_token=fence_token, result=output,
        )
    finally:
        if mem_claim_key is not None:
            with _MEM_LOCK:
                _MEM_IN_FLIGHT.discard(mem_claim_key)


__all__ = [
    "SCHEDULE_SCHEMA", "DISPATCH_SCHEMA", "VALID_PRODUCTS", "VALID_RISK_TIERS",
    "LeaseLostError", "PersistentHostStore", "create_schedule", "evaluate_due", "dispatch_tick",
]
