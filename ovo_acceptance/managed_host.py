"""Host-agnostic continuous task scheduler & lifecycle bridge (OVO-06).

Reuses the calling host's scheduler (no custom daemon or background threads):

* ``create_schedule`` builds an ``ovo.managed-schedule/1`` state record.
* ``evaluate_due`` runs fail-closed authorization checks (``EXPIRED`` /
  ``REVOKED`` pause the schedule and emit ``escalation_required=True``) and
  evaluates interval due windows.
* ``dispatch_tick`` executes one bounded tick with an idempotency key derived
  from ``task_id + tick_window``, captures mid-run interruptions into
  ``resume_checkpoint``, resumes cleanly on the next tick without duplicate
  side effects, optionally records runs/checkpoints in a ``TaskLedger``, and
  emits an ``ovo.host-dispatch/1`` receipt.

Pure Python standard library only.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from . import verdicts

SCHEDULE_SCHEMA = "ovo.managed-schedule/1"
DISPATCH_SCHEMA = "ovo.host-dispatch/1"

VALID_PRODUCTS: Tuple[str, ...] = (
    "askovo",
    "growovo",
    "verovo",
    "folovo",
    "vidovo",
    "family",
)


def _parse_dt(value: Any) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _tick_window(now_dt: datetime, interval_seconds: float) -> int:
    return int(now_dt.timestamp() // interval_seconds)


def _idempotency_key(task_id: str, tick_window: int) -> str:
    return "%s:%d" % (task_id, tick_window)


def create_schedule(
    task_id: str,
    product: str,
    interval_seconds: int,
    *,
    authorization_id: Optional[str] = None,
    authorization_expires_at: Optional[Any] = None,
    max_retries: int = 3,
    now: Optional[Any] = None,
) -> Dict[str, Any]:
    """Create an ``ovo.managed-schedule/1`` schedule record."""
    tid = str(task_id or "").strip()
    if not tid:
        raise ValueError("task_id must be a non-empty string")
    prod = str(product or "").strip().lower()
    if prod not in VALID_PRODUCTS:
        raise ValueError(
            "unknown product: %r (expected one of %s)"
            % (product, ", ".join(VALID_PRODUCTS))
        )
    if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, (int, float)) or interval_seconds <= 0:
        raise ValueError("interval_seconds must be a positive number")
    if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
        raise ValueError("max_retries must be a non-negative integer")

    now_dt = _parse_dt(now)
    now_str = _iso(now_dt)
    expires_str = _iso(_parse_dt(authorization_expires_at)) if authorization_expires_at is not None else None
    sched_hash = hashlib.sha256(("%s:%s" % (prod, tid)).encode("utf-8")).hexdigest()[:12]

    return {
        "schema": SCHEDULE_SCHEMA,
        "schedule_id": "sched-%s" % sched_hash,
        "task_id": tid,
        "product": prod,
        "interval_seconds": interval_seconds,
        "authorization_id": str(authorization_id).strip() if authorization_id else None,
        "authorization_expires_at": expires_str,
        "max_retries": max_retries,
        "retry_count": 0,
        "status": "active",
        "paused": False,
        "blocked_reason_code": "",
        "escalation_required": False,
        "created_at": now_str,
        "last_tick_at": None,
        "next_due_at": now_str,
        "last_tick_window": None,
        "resume_checkpoint": None,
        "completed_windows": [],
    }


def evaluate_due(
    schedule: Dict[str, Any],
    *,
    now: Optional[Any] = None,
    authorization_revoked: bool = False,
) -> Dict[str, Any]:
    """Evaluate authorization, pause state and due window (fail-closed)."""
    if not isinstance(schedule, dict) or schedule.get("schema") != SCHEDULE_SCHEMA:
        raise ValueError("schedule must be an %s dict" % SCHEDULE_SCHEMA)

    now_dt = _parse_dt(now)
    now_str = _iso(now_dt)
    interval = float(schedule["interval_seconds"])
    task_id = str(schedule["task_id"])
    window = _tick_window(now_dt, interval)
    idem_key = _idempotency_key(task_id, window)

    # 1. Fail-closed authorization revocation check
    if authorization_revoked:
        schedule["paused"] = True
        schedule["status"] = "paused"
        schedule["escalation_required"] = True
        schedule["blocked_reason_code"] = "authorization_revoked"
        return {
            "due": False,
            "verdict": "BLOCKED",
            "reason": "authorization_revoked",
            "escalation_required": True,
            "blocked_reason_code": "authorization_revoked",
            "evaluated_at": now_str,
            "tick_window": window,
            "idempotency_key": idem_key,
            "next_due_at": schedule.get("next_due_at"),
        }

    # 2. Fail-closed authorization expiry check
    expires_raw = schedule.get("authorization_expires_at")
    if expires_raw is not None:
        expires_dt = _parse_dt(expires_raw)
        if now_dt >= expires_dt:
            schedule["paused"] = True
            schedule["status"] = "paused"
            schedule["escalation_required"] = True
            schedule["blocked_reason_code"] = "authorization_expired"
            return {
                "due": False,
                "verdict": "EXPIRED",
                "reason": "authorization_expired",
                "escalation_required": True,
                "blocked_reason_code": "authorization_expired",
                "evaluated_at": now_str,
                "tick_window": window,
                "idempotency_key": idem_key,
                "next_due_at": schedule.get("next_due_at"),
            }

    # 3. Paused / terminal schedule check
    if schedule.get("paused") or schedule.get("status") in ("paused", "cancelled", "completed"):
        status = str(schedule.get("status") or "paused")
        reason = str(schedule.get("blocked_reason_code") or "schedule_%s" % status)
        return {
            "due": False,
            "verdict": "NOT_APPLICABLE" if status in ("cancelled", "completed") else "BLOCKED",
            "reason": reason,
            "escalation_required": bool(schedule.get("escalation_required", False)),
            "blocked_reason_code": str(schedule.get("blocked_reason_code") or reason),
            "evaluated_at": now_str,
            "tick_window": window,
            "idempotency_key": idem_key,
            "next_due_at": schedule.get("next_due_at"),
        }

    # 4. Retry budget check
    max_retries = int(schedule.get("max_retries") or 0)
    retry_count = int(schedule.get("retry_count") or 0)
    if max_retries > 0 and retry_count >= max_retries:
        schedule["paused"] = True
        schedule["status"] = "paused"
        schedule["escalation_required"] = True
        schedule["blocked_reason_code"] = "max_retries_exceeded"
        return {
            "due": False,
            "verdict": "BLOCKED",
            "reason": "max_retries_exceeded",
            "escalation_required": True,
            "blocked_reason_code": "max_retries_exceeded",
            "evaluated_at": now_str,
            "tick_window": window,
            "idempotency_key": idem_key,
            "next_due_at": schedule.get("next_due_at"),
        }

    # 5. Idempotency check (already completed in this tick window)
    completed = schedule.get("completed_windows") or []
    if idem_key in completed:
        return {
            "due": False,
            "verdict": "NOT_APPLICABLE",
            "reason": "already_executed",
            "escalation_required": False,
            "blocked_reason_code": "",
            "evaluated_at": now_str,
            "tick_window": window,
            "idempotency_key": idem_key,
            "next_due_at": schedule.get("next_due_at"),
        }

    # 6. Interval due window check (allow immediate resume if checkpoint pending)
    has_pending_resume = schedule.get("resume_checkpoint") is not None
    next_due_raw = schedule.get("next_due_at")
    if next_due_raw is not None and not has_pending_resume:
        next_due_dt = _parse_dt(next_due_raw)
        if now_dt < next_due_dt:
            return {
                "due": False,
                "verdict": "NOT_APPLICABLE",
                "reason": "not_due",
                "escalation_required": False,
                "blocked_reason_code": "",
                "evaluated_at": now_str,
                "tick_window": window,
                "idempotency_key": idem_key,
                "next_due_at": _iso(next_due_dt),
            }

    return {
        "due": True,
        "verdict": verdicts.aggregate(),
        "reason": "resume_pending" if has_pending_resume else "due",
        "escalation_required": False,
        "blocked_reason_code": "",
        "evaluated_at": now_str,
        "tick_window": window,
        "idempotency_key": idem_key,
        "next_due_at": schedule.get("next_due_at") or now_str,
    }


def _ledger_start_or_resume(
    ledger: Any,
    task_id: str,
    idempotency_key: str,
    effective_checkpoint: Optional[Mapping[str, Any]],
) -> Optional[str]:
    if ledger is None:
        return None
    try:
        ledger.get_task(task_id)
    except Exception:
        return None
    prev_run_id = (
        str(effective_checkpoint.get("ledger_run_id") or "")
        if isinstance(effective_checkpoint, Mapping)
        else ""
    )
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


def dispatch_tick(
    schedule: Dict[str, Any],
    runner_fn: Callable[[Dict[str, Any]], Any],
    *,
    checkpoint: Optional[Dict[str, Any]] = None,
    now: Optional[Any] = None,
    authorization_revoked: bool = False,
    ledger: Any = None,
) -> Dict[str, Any]:
    """Execute one bounded scheduler tick with idempotency and resume support."""
    evaluation = evaluate_due(
        schedule,
        now=now,
        authorization_revoked=authorization_revoked,
    )
    now_dt = _parse_dt(now)
    now_str = _iso(now_dt)
    task_id = str(schedule["task_id"])
    product = str(schedule["product"])
    tick_window = evaluation["tick_window"]
    idem_key = evaluation["idempotency_key"]

    if not evaluation["due"]:
        is_dup = evaluation["reason"] == "already_executed"
        return {
            "schema": DISPATCH_SCHEMA,
            "schedule_id": schedule["schedule_id"],
            "task_id": task_id,
            "product": product,
            "tick_window": tick_window,
            "idempotency_key": idem_key,
            "dispatched_at": now_str,
            "status": "skipped_duplicate" if is_dup else "skipped",
            "reason": evaluation["reason"],
            "verdict": "PASS" if is_dup else evaluation["verdict"],
            "duplicate_prevented": is_dup,
            "escalation_required": evaluation["escalation_required"],
            "blocked_reason_code": evaluation["blocked_reason_code"],
            "resumed_from_checkpoint": False,
            "resume_checkpoint": schedule.get("resume_checkpoint"),
            "ledger_run_id": None,
            "result": None,
        }

    effective_cp = (
        dict(checkpoint)
        if checkpoint is not None
        else (
            dict(schedule["resume_checkpoint"])
            if isinstance(schedule.get("resume_checkpoint"), Mapping)
            else None
        )
    )
    resumed = effective_cp is not None
    ledger_run_id = _ledger_start_or_resume(ledger, task_id, idem_key, effective_cp)

    latest_saved: Dict[str, Optional[Dict[str, Any]]] = {"value": None}

    def save_checkpoint(step_id: str, state: Mapping[str, Any]) -> Dict[str, Any]:
        cp = {
            "step_id": str(step_id),
            "state": dict(state),
            "saved_at": now_str,
            "tick_window": tick_window,
            "idempotency_key": idem_key,
        }
        if ledger_run_id:
            cp["ledger_run_id"] = ledger_run_id
            try:
                ledger.checkpoint(ledger_run_id, str(step_id), data=dict(state), actor="host")
            except Exception:
                pass
        latest_saved["value"] = cp
        return cp

    context: Dict[str, Any] = {
        "task_id": task_id,
        "product": product,
        "schedule_id": schedule["schedule_id"],
        "tick_window": tick_window,
        "idempotency_key": idem_key,
        "checkpoint": effective_cp,
        "now": now_str,
        "save_checkpoint": save_checkpoint,
    }

    try:
        output = runner_fn(context)
    except InterruptedError as exc:
        attached = getattr(exc, "checkpoint", None)
        if isinstance(attached, Mapping):
            resume_cp = dict(attached)
            resume_cp.setdefault("step_id", "interrupted")
            resume_cp.setdefault("tick_window", tick_window)
            resume_cp.setdefault("idempotency_key", idem_key)
        elif latest_saved["value"] is not None:
            resume_cp = dict(latest_saved["value"])
        else:
            resume_cp = {
                "step_id": "interrupted",
                "state": dict(effective_cp.get("state", {})) if isinstance(effective_cp, Mapping) else {},
                "reason": str(exc) or "interrupted",
                "tick_window": tick_window,
                "idempotency_key": idem_key,
            }
        if ledger_run_id:
            resume_cp["ledger_run_id"] = ledger_run_id
            try:
                if latest_saved["value"] is None:
                    ledger.checkpoint(
                        ledger_run_id,
                        str(resume_cp.get("step_id") or "interrupted"),
                        data=dict(resume_cp.get("state") or {}),
                        actor="host",
                    )
                ledger.finish_run(ledger_run_id, "interrupted", error=str(exc) or "interrupted", actor="host")
            except Exception:
                pass
        schedule["resume_checkpoint"] = resume_cp
        raw_v = verdicts.aggregate(unchecked=1)
        return {
            "schema": DISPATCH_SCHEMA,
            "schedule_id": schedule["schedule_id"],
            "task_id": task_id,
            "product": product,
            "tick_window": tick_window,
            "idempotency_key": idem_key,
            "dispatched_at": now_str,
            "status": "interrupted",
            "reason": str(exc) or "interrupted",
            "verdict": verdicts.to_canonical(raw_v),
            "duplicate_prevented": False,
            "escalation_required": False,
            "blocked_reason_code": "",
            "resumed_from_checkpoint": resumed,
            "resume_checkpoint": resume_cp,
            "ledger_run_id": ledger_run_id,
            "result": None,
        }
    except Exception as exc:
        schedule["retry_count"] = int(schedule.get("retry_count") or 0) + 1
        max_retries = int(schedule.get("max_retries") or 0)
        escalate = max_retries > 0 and schedule["retry_count"] >= max_retries
        if escalate:
            schedule["paused"] = True
            schedule["status"] = "paused"
            schedule["escalation_required"] = True
            schedule["blocked_reason_code"] = "max_retries_exceeded"
        if ledger_run_id:
            try:
                ledger.finish_run(ledger_run_id, "failed", error=str(exc), actor="host")
            except Exception:
                pass
        return {
            "schema": DISPATCH_SCHEMA,
            "schedule_id": schedule["schedule_id"],
            "task_id": task_id,
            "product": product,
            "tick_window": tick_window,
            "idempotency_key": idem_key,
            "dispatched_at": now_str,
            "status": "failed",
            "reason": str(exc),
            "verdict": verdicts.aggregate(errors=1),
            "duplicate_prevented": False,
            "escalation_required": escalate,
            "blocked_reason_code": "max_retries_exceeded" if escalate else "",
            "resumed_from_checkpoint": resumed,
            "resume_checkpoint": schedule.get("resume_checkpoint"),
            "ledger_run_id": ledger_run_id,
            "result": None,
        }

    # Support explicit partial/interrupted return payload from runner_fn
    if isinstance(output, Mapping) and output.get("status") == "interrupted":
        partial_cp = dict(output.get("checkpoint") or latest_saved["value"] or {"step_id": "partial"})
        partial_cp.setdefault("step_id", "partial")
        partial_cp.setdefault("tick_window", tick_window)
        partial_cp.setdefault("idempotency_key", idem_key)
        if ledger_run_id:
            partial_cp["ledger_run_id"] = ledger_run_id
            try:
                ledger.checkpoint(
                    ledger_run_id,
                    str(partial_cp["step_id"]),
                    data=dict(partial_cp.get("state") or partial_cp),
                    actor="host",
                )
                ledger.finish_run(ledger_run_id, "interrupted", error="partial checkpoint", actor="host")
            except Exception:
                pass
        schedule["resume_checkpoint"] = partial_cp
        raw_v = verdicts.aggregate(unchecked=1)
        return {
            "schema": DISPATCH_SCHEMA,
            "schedule_id": schedule["schedule_id"],
            "task_id": task_id,
            "product": product,
            "tick_window": tick_window,
            "idempotency_key": idem_key,
            "dispatched_at": now_str,
            "status": "interrupted",
            "reason": str(output.get("reason") or "partial_checkpoint"),
            "verdict": verdicts.to_canonical(raw_v),
            "duplicate_prevented": False,
            "escalation_required": False,
            "blocked_reason_code": "",
            "resumed_from_checkpoint": resumed,
            "resume_checkpoint": partial_cp,
            "ledger_run_id": ledger_run_id,
            "result": dict(output),
        }

    # Succeeded
    schedule["resume_checkpoint"] = None
    schedule["retry_count"] = 0
    schedule["last_tick_at"] = now_str
    schedule["last_tick_window"] = tick_window
    schedule["next_due_at"] = _iso(now_dt + timedelta(seconds=float(schedule["interval_seconds"])))
    completed_windows = schedule.setdefault("completed_windows", [])
    if idem_key not in completed_windows:
        completed_windows.append(idem_key)

    if ledger_run_id:
        try:
            ledger.finish_run(ledger_run_id, "succeeded", actor="host")
        except Exception:
            pass

    return {
        "schema": DISPATCH_SCHEMA,
        "schedule_id": schedule["schedule_id"],
        "task_id": task_id,
        "product": product,
        "tick_window": tick_window,
        "idempotency_key": idem_key,
        "dispatched_at": now_str,
        "status": "succeeded",
        "reason": "completed",
        "verdict": verdicts.aggregate(),
        "duplicate_prevented": False,
        "escalation_required": False,
        "blocked_reason_code": "",
        "resumed_from_checkpoint": resumed,
        "resume_checkpoint": None,
        "ledger_run_id": ledger_run_id,
        "result": output,
    }


__all__ = [
    "SCHEDULE_SCHEMA",
    "DISPATCH_SCHEMA",
    "VALID_PRODUCTS",
    "create_schedule",
    "evaluate_due",
    "dispatch_tick",
]
