"""Family-level task ledger: task identity, runs, events, checkpoints, gates.

This is a reference store, not a product runtime. It records the facts a family
reviewer needs to answer four questions without replacing any product's state
machine:

* what was delegated, by whom, with which authorization;
* how many runs were attempted and what happened to each one;
* where an interrupted run can resume, and what it already produced;
* who accepted the delivery, and whether it was settled.

The product remains canonical. ``product_state_ref`` points at the product's own
state; this ledger only projects it into the family vocabulary. ``delivered``
is not business success: acceptance and settlement are separate append-only
facts.

Storage is deliberately small and dependency-free: one JSON state file per
task, one JSONL event ledger per task, and an idempotency index. Event rows form
a SHA-256 hash chain so a later edit is detectable. A process-wide file lock
keeps read-modify-write sequences from interleaving.

Python 3.9+ standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:  # POSIX; the fallback keeps the module importable elsewhere.
    import fcntl
except ImportError:  # pragma: no cover - only on non-POSIX platforms
    fcntl = None  # type: ignore

from . import model

TASK_STATE_SCHEMA = "ovo.task-state/1"
TASK_EVENT_SCHEMA = "ovo.task-event/1"
GENESIS_HASH = "sha256:" + ("0" * 64)
DEFAULT_HOME = Path(os.environ.get("OVO_TASK_LEDGER_HOME", "~/.ovo/task-ledger")).expanduser()

LIFECYCLE = (
    "created", "awaiting_authorization", "ready", "running",
    "needs_input", "needs_review", "paused", "partial",
    "delivered", "failed", "cancelled",
)
RUN_STATUSES = ("running", "waiting_human", "succeeded", "failed", "cancelled", "interrupted")
TERMINAL_RUN_STATUSES = ("succeeded", "failed", "cancelled")
ACCEPTANCE_STATUSES = ("pending", "accepted", "accepted_with_gap", "rejected")
SETTLEMENT_STATUSES = ("pending", "settled", "void")
NEXT_ACTORS = ("product", "host", "user", "reviewer", "payer", "none")
BLOCKED_CODES = (
    "", "INPUT_REQUIRED", "AUTH_REQUIRED", "REVIEW_REQUIRED", "UNSUPPORTED_SCOPE",
    "POLICY_DENIED", "RATE_LIMITED", "STALE_SOURCE",
    "INDETERMINATE_EXTERNAL_ACTION", "ARTIFACT_PARTIAL", "INTERNAL_ERROR",
)

ALLOWED_TRANSITIONS = {
    "created": {"awaiting_authorization", "ready", "running", "cancelled", "failed"},
    "awaiting_authorization": {"ready", "cancelled", "failed"},
    "ready": {"running", "cancelled", "failed"},
    "running": {"needs_input", "needs_review", "paused", "partial",
                "delivered", "failed", "cancelled"},
    "needs_input": {"running", "cancelled", "failed"},
    "needs_review": {"running", "delivered", "failed", "cancelled"},
    "paused": {"running", "cancelled", "failed"},
    "partial": {"running", "delivered", "failed", "cancelled"},
    "delivered": {"running"},  # rework after a rejected acceptance
    "failed": {"ready", "running", "cancelled"},
    "cancelled": set(),
}

_EVENT_TYPES = {
    "task.created", "task.transitioned", "task.retried", "task.cancelled",
    "task.note", "run.started", "run.finished", "run.resumed",
    "checkpoint.recorded", "artifact.recorded", "human.requested",
    "human.resolved", "acceptance.recorded", "settlement.recorded",
}

_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,80}$")
_DATETIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?$")


class TaskLedgerError(ValueError):
    """Base error for an unreadable or inconsistent ledger operation."""


class TaskNotFound(TaskLedgerError):
    """The task or run is not present in this ledger."""


class TaskConflict(TaskLedgerError):
    """The same identity already exists with different content."""


class TaskTransitionError(TaskLedgerError):
    """The requested lifecycle transition is not legal from the current state."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _safe_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return "task_" + uuid.uuid4().hex[:16]
    cleaned = re.sub(r"[^A-Za-z0-9._:-]", "-", text)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    if not cleaned or not cleaned[0].isalnum():
        cleaned = "task-" + cleaned
    if not _SAFE_ID.match(cleaned):
        cleaned = cleaned[:80]
    if not _SAFE_ID.match(cleaned):
        cleaned = "task_" + uuid.uuid4().hex[:16]
    return cleaned


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise TaskNotFound(str(path)) from exc
    except ValueError as exc:
        raise TaskLedgerError("%s is not valid JSON: %s" % (path, exc)) from exc
    if not isinstance(payload, dict):
        raise TaskLedgerError("%s must contain one JSON object" % path)
    return payload


def _event_hash(event: Dict[str, Any]) -> str:
    body = {key: value for key, value in event.items() if key != "hash"}
    return _digest(body)


@contextmanager
def _file_lock(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    lock_path = root / ".lock"
    with lock_path.open("a+", encoding="utf-8") as handle:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class TaskLedger:
    """A local, append-only family task ledger."""

    def __init__(self, root: Optional[Any] = None):
        self.root = Path(root).expanduser().resolve() if root else DEFAULT_HOME
        self.tasks_dir = self.root / "tasks"
        self.index_dir = self.root / "index"
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        self.index_dir.mkdir(parents=True, exist_ok=True)

    # -- storage ---------------------------------------------------------

    def _task_dir(self, task_id: str) -> Path:
        safe = _safe_id(task_id)
        if safe != task_id:
            raise TaskNotFound("invalid task id: %s" % task_id)
        return self.tasks_dir / safe

    def _state_path(self, task_id: str) -> Path:
        return self._task_dir(task_id) / "state.json"

    def _events_path(self, task_id: str) -> Path:
        return self._task_dir(task_id) / "events.jsonl"

    def _index_path(self) -> Path:
        return self.index_dir / "idempotency.json"

    def _load_index(self) -> Dict[str, Any]:
        path = self._index_path()
        if not path.is_file():
            return {"tasks": {}, "runs": {}}
        data = _read_json(path)
        data.setdefault("tasks", {})
        data.setdefault("runs", {})
        return data

    def _save_index(self, data: Dict[str, Any]) -> None:
        _atomic_write(self._index_path(), json.dumps(data, ensure_ascii=False,
                                                     sort_keys=True, indent=2) + "\n")

    def _read_state(self, task_id: str) -> Dict[str, Any]:
        state = _read_json(self._state_path(task_id))
        errors = model.validate_document(state, "task_state")
        if errors:
            detail = "; ".join("%s: %s" % (item["path"], item["message"]) for item in errors[:5])
            raise TaskLedgerError("invalid task state %s: %s" % (task_id, detail))
        return state

    def _write_state(self, state: Dict[str, Any]) -> None:
        errors = model.validate_document(state, "task_state")
        if errors:
            detail = "; ".join("%s: %s" % (item["path"], item["message"]) for item in errors[:5])
            raise TaskLedgerError("refusing to write invalid task state: %s" % detail)
        _atomic_write(self._state_path(state["task_id"]),
                      json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2) + "\n")

    def _read_events(self, task_id: str) -> List[Dict[str, Any]]:
        path = self._events_path(task_id)
        if not path.is_file():
            return []
        events = []
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError as exc:
                raise TaskLedgerError("%s line %d is not JSON: %s" % (path, number, exc)) from exc
            if not isinstance(event, dict):
                raise TaskLedgerError("%s line %d is not an event object" % (path, number))
            errors = self._validate_event(event)
            if errors:
                raise TaskLedgerError("%s line %d: %s" % (path, number, "; ".join(errors)))
            events.append(event)
        return events

    def _append_event(self, state: Dict[str, Any], event_type: str, *,
                      actor: str = "system", run_id: str = "", step_id: str = "",
                      data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if event_type not in _EVENT_TYPES:
            raise TaskLedgerError("unknown event type: %s" % event_type)
        events = self._read_events(state["task_id"])
        previous = events[-1]["hash"] if events else GENESIS_HASH
        if state.get("last_event_hash") != previous:
            raise TaskLedgerError(
                "event chain out of sync for %s: state says %s, ledger ends at %s"
                % (state["task_id"], state.get("last_event_hash"), previous))
        event = {
            "schema": TASK_EVENT_SCHEMA,
            "event_id": "evt_" + uuid.uuid4().hex[:20],
            "seq": len(events) + 1,
            "task_id": state["task_id"],
            "run_id": run_id,
            "step_id": step_id,
            "type": event_type,
            "at": _now(),
            "actor": str(actor or "system"),
            "data": data or {},
            "prev_hash": previous,
        }
        event["hash"] = _event_hash(event)
        errors = self._validate_event(event)
        if errors:
            raise TaskLedgerError("invalid event: %s" % "; ".join(errors))
        path = self._events_path(state["task_id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        state["last_event_hash"] = event["hash"]
        return event

    def _validate_event(self, event: Dict[str, Any]) -> List[str]:
        problems = []
        if event.get("schema") != TASK_EVENT_SCHEMA:
            problems.append("schema must be %s" % TASK_EVENT_SCHEMA)
        for field in ("event_id", "task_id", "type", "at", "actor"):
            if not isinstance(event.get(field), str) or not event[field].strip():
                problems.append("%s is required" % field)
        if not isinstance(event.get("seq"), int) or isinstance(event.get("seq"), bool) \
                or event.get("seq", 0) < 1:
            problems.append("seq must be a positive integer")
        if event.get("type") not in _EVENT_TYPES:
            problems.append("type is not registered")
        if not isinstance(event.get("data"), dict):
            problems.append("data must be an object")
        if not isinstance(event.get("prev_hash"), str) or not re.match(
                r"^sha256:[0-9a-f]{64}$", event["prev_hash"]):
            problems.append("prev_hash must be sha256:<64 hex>")
        if event.get("hash") != _event_hash(event):
            problems.append("hash does not match the event body")
        return problems

    def _find_task_for_run(self, run_id: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        for path in sorted(self.tasks_dir.glob("*/state.json")):
            state = _read_json(path)
            for run in state.get("runs") or []:
                if run.get("run_id") == run_id:
                    return state, run
        raise TaskNotFound("unknown run: %s" % run_id)

    # -- views -----------------------------------------------------------

    def _refresh_views(self, state: Dict[str, Any]) -> None:
        status = state["status"]
        acceptance = state.get("acceptance") or {}
        settlement = state.get("settlement") or {}
        actor = "none"
        action = "无待办"
        code = ""
        if status == "created":
            actor, action = "host", "确认范围后把任务置为 ready，或登记授权"
        elif status == "awaiting_authorization":
            actor, action, code = "user", "补齐授权后把任务置为 ready", "AUTH_REQUIRED"
        elif status == "ready":
            actor, action = "product", "开始一次 run"
        elif status == "running":
            actor, action = "product", "执行任务，必要时记录 checkpoint 或请求人工介入"
        elif status == "needs_input":
            actor, action = "user", "补齐所需输入后继续执行"
            code = state.get("blocked_reason_code") or "INPUT_REQUIRED"
        elif status == "needs_review":
            actor, action = "reviewer", "完成人工审查后继续执行"
            code = state.get("blocked_reason_code") or "REVIEW_REQUIRED"
        elif status == "paused":
            actor, action = "product", "检查断点并 resume，或取消任务"
        elif status == "partial":
            actor, action = "product", "补齐剩余输出，或交付当前结果"
        elif status == "delivered":
            if acceptance.get("status") in ("accepted", "accepted_with_gap"):
                if settlement.get("status") == "settled":
                    actor, action = "none", "任务已验收并结算"
                else:
                    actor, action = "payer", "记录结算"
            else:
                actor, action, code = "reviewer", "验收交付物", "REVIEW_REQUIRED"
        elif status == "failed":
            actor, action = "host", "检查失败原因后 retry，或创建新任务"
            code = state.get("blocked_reason_code") or "INTERNAL_ERROR"
        elif status == "cancelled":
            actor, action = "none", "任务已取消"
        state["next_actor"] = actor if actor in NEXT_ACTORS else "none"
        state["next_required_action"] = action
        state["blocked_reason_code"] = code if code in BLOCKED_CODES else ""
        state["has_pending_external_effect"] = any(
            run.get("status") in ("running", "waiting_human") and run.get("external_effect")
            for run in state.get("runs") or []
        )
        state["updated_at"] = _now()

    def _set_status(self, state: Dict[str, Any], to_status: str, *,
                    actor: str, reason: str = "",
                    blocked_reason_code: str = "") -> None:
        current = state["status"]
        if to_status not in LIFECYCLE:
            raise TaskTransitionError("unknown task status: %s" % to_status)
        if to_status not in ALLOWED_TRANSITIONS.get(current, set()):
            raise TaskTransitionError("cannot move task %s from %s to %s"
                                      % (state["task_id"], current, to_status))
        if to_status == "delivered" and any(
                run.get("status") in ("running", "waiting_human")
                for run in state.get("runs") or []):
            raise TaskTransitionError("cannot deliver %s while a run is still active"
                                      % state["task_id"])
        state["status"] = to_status
        if blocked_reason_code:
            state["blocked_reason_code"] = blocked_reason_code
        self._refresh_views(state)
        self._append_event(state, "task.transitioned", actor=actor,
                           data={"from": current, "to": to_status, "reason": reason})

    def _close_active_runs(self, state: Dict[str, Any], target: str, *,
                           actor: str, reason: str = "") -> None:
        for run in state.get("runs") or []:
            if run.get("status") not in ("running", "waiting_human"):
                continue
            run["status"] = target
            run["finished_at"] = _now()
            if reason:
                run["error"] = reason
            self._append_event(state, "run.finished", actor=actor, run_id=run["run_id"],
                               data={"status": target, "reason": reason})

    # -- public API ------------------------------------------------------

    def create_task(self, contract: Any, *, contract_ref: str = "",
                    workspace_id: str = "", idempotency_key: str = "",
                    actor: str = "system",
                    initial_status: str = "") -> Dict[str, Any]:
        """Create or return one task from a task-contract or delegated-task."""
        if isinstance(contract, (str, Path)):
            path = Path(contract)
            contract_ref = contract_ref or str(path)
            document = _read_json(path)
        elif isinstance(contract, dict):
            document = contract
            contract_ref = contract_ref or ("inline:" + _digest(contract)[7:23])
        else:
            raise TaskLedgerError("contract must be a path or a JSON object")

        errors = model.validate_document(document)
        if errors:
            detail = "; ".join("%s: %s" % (item["path"], item["message"]) for item in errors[:5])
            raise TaskLedgerError("invalid task contract: %s" % detail)
        kind = model.detect_kind(document)
        if kind not in ("task", "delegated_task"):
            raise TaskLedgerError("contract must be ovo.task-contract/1 or ovo.delegated-task/1")

        contract_hash = _digest(document)
        if kind == "delegated_task":
            source_id = str(document["task_id"])
            product = str(document["product"])
            owner = str(document["business_owner"]["id"])
            goal = str(document["goal"]["definition_ref"])
            workspace = workspace_id or str(document["scope"]["workspace_id"])
            key = idempotency_key or str(document["idempotency_key"])
            authorization = str(document.get("authorization_ref") or "")
            default_status = "awaiting_authorization" if not authorization.strip() else "created"
        else:
            source_id = str(document["contract_id"])
            product = str(document["product"])
            owner = str(document["owner"])
            goal = str(document["goal"])
            workspace = workspace_id or "default"
            key = idempotency_key or ("auto-" + uuid.uuid4().hex[:16])
            authorization = ""
            default_status = "created"

        if initial_status and initial_status not in LIFECYCLE:
            raise TaskLedgerError("unknown initial status: %s" % initial_status)
        initial_status = initial_status or default_status

        with _file_lock(self.root):
            index = self._load_index()
            task_key = _digest({"workspace": workspace, "goal": goal, "key": key})
            existing = (index.get("tasks") or {}).get(task_key)
            if existing:
                existing_id = existing.get("task_id") if isinstance(existing, dict) else existing
                state = self._read_state(existing_id)
                if state.get("contract_sha256") != contract_hash:
                    raise TaskConflict(
                        "idempotency key %r already points to a different contract" % key)
                return state

            task_id = _safe_id(source_id)
            state_path = self._state_path(task_id)
            if state_path.is_file():
                state = self._read_state(task_id)
                if state.get("contract_sha256") != contract_hash:
                    raise TaskConflict(
                        "task id %r already exists with a different contract" % task_id)
                index.setdefault("tasks", {})[task_key] = {
                    "task_id": task_id, "created_at": _now(),
                }
                self._save_index(index)
                return state

            state = {
                "schema": TASK_STATE_SCHEMA,
                "task_id": task_id,
                "source_task_id": source_id,
                "product": product,
                "contract_ref": contract_ref,
                "contract_sha256": contract_hash,
                "idempotency_key": key,
                "workspace_id": workspace,
                "status": initial_status,
                "created_at": _now(),
                "updated_at": _now(),
                "owner": owner,
                "goal": goal,
                "authorization_ref": authorization,
                "product_state_ref": "",
                "runs": [],
                "checkpoints": [],
                "events_ref": "tasks/%s/events.jsonl" % task_id,
                "last_event_hash": GENESIS_HASH,
                "next_actor": "product",
                "next_required_action": "开始一次 run",
                "blocked_reason_code": "",
                "has_pending_external_effect": False,
                "artifact_refs": [],
                "acceptance": None,
                "settlement": None,
                "notes": [],
            }
            self._refresh_views(state)
            self._write_state(state)
            self._append_event(state, "task.created", actor=actor, data={
                "contract_ref": contract_ref,
                "contract_sha256": contract_hash,
                "product": product,
                "status": initial_status,
                "workspace_id": workspace,
            })
            self._write_state(state)
            index.setdefault("tasks", {})[task_key] = {
                "task_id": task_id, "created_at": state["created_at"],
            }
            self._save_index(index)
            return state

    def get_task(self, task_id: str) -> Dict[str, Any]:
        return self._read_state(task_id)

    def list_tasks(self, *, product: str = "", status: str = "") -> List[Dict[str, Any]]:
        rows = []
        for path in sorted(self.tasks_dir.glob("*/state.json")):
            state = _read_json(path)
            if product and state.get("product") != product:
                continue
            if status and state.get("status") != status:
                continue
            rows.append({
                "task_id": state.get("task_id"),
                "product": state.get("product"),
                "status": state.get("status"),
                "goal": state.get("goal"),
                "owner": state.get("owner"),
                "next_actor": state.get("next_actor"),
                "next_required_action": state.get("next_required_action"),
                "updated_at": state.get("updated_at"),
            })
        return rows

    def transition(self, task_id: str, to_status: str, *, actor: str,
                   reason: str = "", blocked_reason_code: str = "") -> Dict[str, Any]:
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if to_status == "cancelled":
                self._close_active_runs(state, "cancelled", actor=actor, reason=reason)
            elif to_status in ("needs_input", "needs_review"):
                for run in state.get("runs") or []:
                    if run.get("status") == "running":
                        run["status"] = "waiting_human"
            elif to_status == "paused":
                for run in state.get("runs") or []:
                    if run.get("status") == "running":
                        run["status"] = "interrupted"
            self._set_status(state, to_status, actor=actor, reason=reason,
                             blocked_reason_code=blocked_reason_code)
            self._write_state(state)
            return state

    def start_run(self, task_id: str, *, idempotency_key: str = "",
                  actor: str = "product", external_effect: bool = False,
                  resume_of: str = "") -> Dict[str, Any]:
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state["status"] == "awaiting_authorization":
                raise TaskTransitionError("task %s needs authorization before a run" % task_id)
            if state["status"] in ("delivered", "cancelled"):
                raise TaskTransitionError("task %s is %s; start a new task instead"
                                          % (task_id, state["status"]))
            if state["status"] in ("needs_input", "needs_review"):
                raise TaskTransitionError("task %s is waiting for a human; resolve it first"
                                          % task_id)
            index = self._load_index()
            run_key = ""
            if idempotency_key:
                run_key = _digest({"task": task_id, "key": idempotency_key})
                existing = (index.get("runs") or {}).get(run_key)
                if existing:
                    if existing.get("task_id") != task_id:
                        raise TaskConflict("run idempotency key already belongs to another task")
                    for run in state.get("runs") or []:
                        if run.get("run_id") == existing.get("run_id"):
                            return run
                    raise TaskLedgerError("run index points to a missing run")
            if state["status"] != "running":
                self._set_status(state, "running", actor=actor, reason="run started")
            attempt = max([int(run.get("attempt") or 0)
                           for run in state.get("runs") or []] or [0]) + 1
            run = {
                "run_id": "run_" + uuid.uuid4().hex[:16],
                "attempt": attempt,
                "status": "running",
                "started_at": _now(),
                "external_effect": bool(external_effect),
            }
            if resume_of:
                run["resume_of"] = resume_of
            state["runs"].append(run)
            self._append_event(state, "run.started", actor=actor, run_id=run["run_id"],
                               data={"attempt": attempt, "external_effect": bool(external_effect),
                                     "resume_of": resume_of})
            self._refresh_views(state)
            self._write_state(state)
            if run_key:
                index.setdefault("runs", {})[run_key] = {
                    "task_id": task_id, "run_id": run["run_id"], "created_at": _now(),
                }
                self._save_index(index)
            return run

    def finish_run(self, run_id: str, status: str, *, error: str = "",
                   metrics: Optional[Dict[str, Any]] = None,
                   actor: str = "product") -> Dict[str, Any]:
        if status not in TERMINAL_RUN_STATUSES + ("interrupted",):
            raise TaskLedgerError("run status must be succeeded, failed, cancelled or interrupted")
        with _file_lock(self.root):
            state, run = self._find_task_for_run(run_id)
            if run.get("status") not in ("running", "waiting_human"):
                raise TaskTransitionError("run %s is already %s" % (run_id, run.get("status")))
            run["status"] = status
            run["finished_at"] = _now()
            if error:
                run["error"] = error
            if metrics:
                run["metrics"] = metrics
            self._append_event(state, "run.finished", actor=actor, run_id=run_id,
                               data={"status": status, "error": error})
            active = [item for item in state.get("runs") or []
                      if item.get("status") in ("running", "waiting_human")]
            if not active and state["status"] == "running":
                if status == "failed":
                    self._set_status(state, "failed", actor=actor, reason=error or "run failed")
                elif status == "cancelled":
                    self._set_status(state, "cancelled", actor=actor, reason=error or "run cancelled")
                elif status == "interrupted":
                    self._set_status(state, "paused", actor=actor, reason=error or "run interrupted")
            self._refresh_views(state)
            self._write_state(state)
            return run

    def checkpoint(self, run_id: str, step_id: str, *, data: Optional[Dict[str, Any]] = None,
                   state_ref: str = "", actor: str = "product") -> Dict[str, Any]:
        if not str(step_id or "").strip():
            raise TaskLedgerError("step_id is required")
        with _file_lock(self.root):
            state, run = self._find_task_for_run(run_id)
            if run.get("status") not in ("running", "waiting_human", "interrupted"):
                raise TaskTransitionError("run %s is %s; cannot checkpoint"
                                          % (run_id, run.get("status")))
            checkpoint = {
                "checkpoint_id": "cp_" + uuid.uuid4().hex[:16],
                "run_id": run_id,
                "step_id": str(step_id),
                "created_at": _now(),
            }
            if data is not None:
                if not isinstance(data, dict):
                    raise TaskLedgerError("checkpoint data must be an object")
                checkpoint["data"] = data
                checkpoint["state_sha256"] = _digest(data)
            if state_ref:
                checkpoint["state_ref"] = str(state_ref)
            state["checkpoints"].append(checkpoint)
            run["last_checkpoint_id"] = checkpoint["checkpoint_id"]
            self._append_event(state, "checkpoint.recorded", actor=actor, run_id=run_id,
                               step_id=str(step_id), data={
                                   "checkpoint_id": checkpoint["checkpoint_id"],
                                   "state_sha256": checkpoint.get("state_sha256", ""),
                                   "state_ref": state_ref,
                               })
            self._refresh_views(state)
            self._write_state(state)
            return checkpoint

    def resume_run(self, run_id: str, *, actor: str = "product") -> Dict[str, Any]:
        with _file_lock(self.root):
            state, run = self._find_task_for_run(run_id)
            if run.get("status") == "running":
                checkpoint = self._last_checkpoint(state, run_id)
                if checkpoint is None:
                    raise TaskLedgerError("run %s is running but has no checkpoint" % run_id)
                return {"run": run, "checkpoint": checkpoint}
            if run.get("status") not in ("interrupted", "paused", "waiting_human"):
                raise TaskTransitionError("run %s is %s; use retry for a failed run"
                                          % (run_id, run.get("status")))
            checkpoint = self._last_checkpoint(state, run_id)
            if checkpoint is None:
                raise TaskLedgerError("run %s has no checkpoint to resume from" % run_id)
            run["status"] = "running"
            run.pop("finished_at", None)
            if state["status"] != "running":
                self._set_status(state, "running", actor=actor, reason="run resumed")
            self._append_event(state, "run.resumed", actor=actor, run_id=run_id,
                               step_id=checkpoint["step_id"], data={
                                   "checkpoint_id": checkpoint["checkpoint_id"],
                               })
            self._refresh_views(state)
            self._write_state(state)
            return {"run": run, "checkpoint": checkpoint}

    def _last_checkpoint(self, state: Dict[str, Any], run_id: str) -> Optional[Dict[str, Any]]:
        rows = [item for item in state.get("checkpoints") or []
                if item.get("run_id") == run_id]
        return rows[-1] if rows else None

    def retry_task(self, task_id: str, *, idempotency_key: str = "",
                   actor: str = "host") -> Dict[str, Any]:
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state["status"] not in ("failed", "partial"):
                raise TaskTransitionError("retry is for failed or partial tasks, not %s"
                                          % state["status"])
            previous = (state.get("runs") or [])[-1].get("run_id") if state.get("runs") else ""
            index = self._load_index()
            run_key = ""
            if idempotency_key:
                run_key = _digest({"task": task_id, "key": idempotency_key})
                existing = (index.get("runs") or {}).get(run_key)
                if existing:
                    for run in state.get("runs") or []:
                        if run.get("run_id") == existing.get("run_id"):
                            return run
                    raise TaskLedgerError("run index points to a missing run")
            self._set_status(state, "running", actor=actor, reason="retry requested")
            attempt = max([int(run.get("attempt") or 0)
                           for run in state.get("runs") or []] or [0]) + 1
            run = {
                "run_id": "run_" + uuid.uuid4().hex[:16],
                "attempt": attempt,
                "status": "running",
                "started_at": _now(),
                "resume_of": previous,
                "external_effect": False,
            }
            state["runs"].append(run)
            self._append_event(state, "task.retried", actor=actor, run_id=run["run_id"],
                               data={"previous_run_id": previous, "attempt": attempt})
            self._append_event(state, "run.started", actor=actor, run_id=run["run_id"],
                               data={"attempt": attempt, "retry": True})
            self._refresh_views(state)
            self._write_state(state)
            if run_key:
                index.setdefault("runs", {})[run_key] = {
                    "task_id": task_id, "run_id": run["run_id"], "created_at": _now(),
                }
                self._save_index(index)
            return run

    def cancel_task(self, task_id: str, *, actor: str, reason: str = "") -> Dict[str, Any]:
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state["status"] == "cancelled":
                return state
            if state["status"] == "delivered":
                raise TaskTransitionError("delivered task %s cannot be cancelled" % task_id)
            self._close_active_runs(state, "cancelled", actor=actor, reason=reason)
            self._set_status(state, "cancelled", actor=actor, reason=reason)
            self._append_event(state, "task.cancelled", actor=actor,
                               data={"reason": reason})
            self._write_state(state)
            return state

    def request_human(self, task_id: str, kind: str, *, reason: str,
                      required_action: str = "", blocked_reason_code: str = "",
                      actor: str = "product") -> Dict[str, Any]:
        if kind not in ("input", "review"):
            raise TaskLedgerError("kind must be input or review")
        target = "needs_input" if kind == "input" else "needs_review"
        code = blocked_reason_code or ("INPUT_REQUIRED" if kind == "input" else "REVIEW_REQUIRED")
        if code not in BLOCKED_CODES:
            raise TaskLedgerError("unknown blocked reason code: %s" % code)
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state["status"] not in ("running", "paused"):
                raise TaskTransitionError("cannot request %s from %s"
                                          % (kind, state["status"]))
            for run in state.get("runs") or []:
                if run.get("status") == "running":
                    run["status"] = "waiting_human"
            self._append_event(state, "human.requested", actor=actor, data={
                "kind": kind, "reason": reason, "required_action": required_action,
                "blocked_reason_code": code,
            })
            self._set_status(state, target, actor=actor, reason=reason,
                             blocked_reason_code=code)
            state["next_required_action"] = required_action or state["next_required_action"]
            self._write_state(state)
            return state

    def resolve_human(self, task_id: str, *, decision: str, actor: str,
                      note: str = "") -> Dict[str, Any]:
        if decision not in ("continue", "cancel", "rework"):
            raise TaskLedgerError("decision must be continue, cancel or rework")
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state["status"] not in ("needs_input", "needs_review"):
                raise TaskTransitionError("task %s is not waiting for a human" % task_id)
            if decision == "cancel":
                self._close_active_runs(state, "cancelled", actor=actor, reason=note)
                self._set_status(state, "cancelled", actor=actor, reason=note or "human cancelled")
                self._append_event(state, "human.resolved", actor=actor,
                                   data={"decision": decision, "note": note})
                self._write_state(state)
                return state
            self._append_event(state, "human.resolved", actor=actor,
                               data={"decision": decision, "note": note})
            for run in state.get("runs") or []:
                if run.get("status") == "waiting_human":
                    run["status"] = "running"
            self._set_status(state, "running", actor=actor,
                             reason=note or "human resolved: %s" % decision)
            self._write_state(state)
            return state

    def record_acceptance(self, task_id: str, status: str, *, decided_by: str = "",
                          notes: str = "") -> Dict[str, Any]:
        if status not in ACCEPTANCE_STATUSES:
            raise TaskLedgerError("acceptance status must be one of %s"
                                  % ", ".join(ACCEPTANCE_STATUSES))
        if status != "pending" and not str(decided_by or "").strip():
            raise TaskLedgerError("a non-pending acceptance needs decided_by")
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state["status"] != "delivered":
                raise TaskTransitionError("acceptance is recorded on a delivered task, not %s"
                                          % state["status"])
            state["acceptance"] = {
                "status": status,
                "decided_by": str(decided_by or ""),
                "decided_at": _now(),
                "notes": str(notes or ""),
            }
            self._append_event(state, "acceptance.recorded", actor=decided_by or "system",
                               data={"status": status, "notes": notes})
            if status == "rejected":
                self._set_status(state, "running", actor=decided_by or "system",
                                 reason="delivery rejected")
            self._refresh_views(state)
            self._write_state(state)
            return state

    def record_settlement(self, task_id: str, *, amount: float, currency: str,
                          reference: str = "", actor: str = "payer") -> Dict[str, Any]:
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount < 0:
            raise TaskLedgerError("amount must be a non-negative number")
        if not re.match(r"^[A-Z]{3}$", str(currency or "")):
            raise TaskLedgerError("currency must be a three-letter uppercase code")
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state["status"] != "delivered":
                raise TaskTransitionError("settlement is recorded on a delivered task")
            acceptance = (state.get("acceptance") or {}).get("status")
            if acceptance not in ("accepted", "accepted_with_gap"):
                raise TaskTransitionError("settlement needs an accepted delivery")
            state["settlement"] = {
                "status": "settled",
                "amount": float(amount),
                "currency": str(currency),
                "settled_at": _now(),
                "reference": str(reference or ""),
            }
            self._append_event(state, "settlement.recorded", actor=actor, data={
                "amount": float(amount), "currency": str(currency),
                "reference": str(reference or ""),
            })
            self._refresh_views(state)
            self._write_state(state)
            return state

    def add_artifact(self, task_id: str, ref: str, *, actor: str = "product") -> Dict[str, Any]:
        if not str(ref or "").strip():
            raise TaskLedgerError("artifact ref is required")
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if ref not in state.setdefault("artifact_refs", []):
                state["artifact_refs"].append(str(ref))
                self._append_event(state, "artifact.recorded", actor=actor,
                                   data={"ref": str(ref)})
                self._refresh_views(state)
                self._write_state(state)
            return state

    def add_note(self, task_id: str, text: str, *, actor: str = "system") -> Dict[str, Any]:
        if not str(text or "").strip():
            raise TaskLedgerError("note text is required")
        with _file_lock(self.root):
            state = self._read_state(task_id)
            state.setdefault("notes", []).append(str(text))
            self._append_event(state, "task.note", actor=actor, data={"text": str(text)})
            self._refresh_views(state)
            self._write_state(state)
            return state

    # -- projections and verification -----------------------------------

    def task_result(self, task_id: str) -> Dict[str, Any]:
        state = self._read_state(task_id)
        status = state["status"]
        acceptance = state.get("acceptance") or {}
        settlement = state.get("settlement") or {}
        completed = ["run:" + item["run_id"] for item in state.get("runs") or []
                     if item.get("status") == "succeeded"]
        completed.extend(state.get("artifact_refs") or [])
        evidence = list(dict.fromkeys(
            list(state.get("artifact_refs") or [])
            + [item.get("state_ref") for item in state.get("checkpoints") or []
               if item.get("state_ref")]
        ))
        observations: List[str] = []
        missing: List[Dict[str, Any]] = []
        actions: List[Dict[str, Any]] = []
        decision = False
        resume = "ovo-lab task status %s" % task_id

        if status == "created":
            result_status = "running"
            observations.append("任务已登记，尚未开始执行。")
            actions.append({"kind": "instruction", "requires_user": False,
                            "description": "确认范围后，把任务置为 ready。"})
        elif status == "awaiting_authorization":
            result_status = "waiting_external"
            observations.append("任务已登记，等待授权。")
            missing.append({"code": "AUTH_REQUIRED", "detail": "缺少可核实的授权引用。",
                            "scope": "task", "blocking": True})
            actions.append({"kind": "instruction", "requires_user": True,
                            "description": "补齐授权后，把任务置为 ready。"})
        elif status == "ready":
            result_status = "running"
            observations.append("任务已就绪，等待产品开始执行。")
            actions.append({"kind": "command", "requires_user": False,
                            "command": "ovo-lab task run-start %s" % task_id,
                            "description": "开始一次执行尝试。"})
        elif status == "running":
            result_status = "running"
            observations.append("任务正在执行。")
            actions.append({"kind": "command", "requires_user": False,
                            "command": "ovo-lab task status %s" % task_id,
                            "description": "重新读取任务状态。"})
        elif status == "needs_input":
            result_status = "needs_decision"
            decision = True
            observations.append("任务需要用户补充输入。")
            missing.append({"code": state.get("blocked_reason_code") or "INPUT_REQUIRED",
                            "detail": state.get("next_required_action") or "需要补充输入。",
                            "scope": "task", "blocking": True})
            actions.append({"kind": "instruction", "requires_user": True,
                            "description": state.get("next_required_action") or "补充输入。"})
        elif status == "needs_review":
            result_status = "needs_decision"
            decision = True
            observations.append("任务需要人工审查。")
            missing.append({"code": state.get("blocked_reason_code") or "REVIEW_REQUIRED",
                            "detail": state.get("next_required_action") or "需要人工审查。",
                            "scope": "task", "blocking": True})
            actions.append({"kind": "instruction", "requires_user": True,
                            "description": state.get("next_required_action") or "完成审查。"})
        elif status == "paused":
            result_status = "waiting_external"
            interrupted = next((run for run in reversed(state.get("runs") or [])
                                if run.get("status") == "interrupted"
                                and run.get("last_checkpoint_id")), None)
            observations.append("任务已暂停，可从最后一个检查点恢复。")
            missing.append({"code": "paused", "detail": "任务暂停。",
                            "scope": "task", "blocking": False})
            if interrupted:
                actions.append({"kind": "command", "requires_user": False,
                                "command": "ovo-lab task resume %s" % interrupted["run_id"],
                                "description": "从最后一个检查点恢复。"})
            else:
                actions.append({"kind": "instruction", "requires_user": True,
                                "description": "当前没有可恢复的检查点；请检查后重建任务。"})
        elif status == "partial":
            result_status = "partial_result"
            observations.append("任务有部分结果，仍有未完成项。")
            actions.append({"kind": "command", "requires_user": False,
                            "command": "ovo-lab task retry %s" % task_id,
                            "description": "重试未完成的部分。"})
        elif status == "delivered":
            if acceptance.get("status") in ("accepted", "accepted_with_gap"):
                result_status = "completed"
                observations.append("交付物已被具名用户验收。")
                if acceptance.get("status") == "accepted_with_gap":
                    missing.append({"code": "accepted_with_gap",
                                    "detail": "验收时接受了已知缺口。",
                                    "scope": "acceptance", "blocking": False})
                if settlement.get("status") == "settled":
                    observations.append("已记录结算：%s %s。" % (
                        settlement.get("amount"), settlement.get("currency")))
                else:
                    actions.append({"kind": "instruction", "requires_user": True,
                                    "description": "验收已通过，等待结算。"})
            else:
                result_status = "needs_decision"
                decision = True
                observations.append("交付物已生成，等待具名用户验收。")
                missing.append({"code": "acceptance_pending",
                                "detail": "交付物尚未验收；交付不等于业务成功。",
                                "scope": "acceptance", "blocking": True})
                actions.append({"kind": "instruction", "requires_user": True,
                                "description": "验收交付物，并记录接受、接受有缺口或拒绝。"})
        elif status == "failed":
            result_status = "unable_to_complete"
            observations.append("任务执行失败。")
            missing.append({"code": state.get("blocked_reason_code") or "INTERNAL_ERROR",
                            "detail": state.get("next_required_action") or "执行失败。",
                            "scope": "task", "blocking": True})
            actions.append({"kind": "command", "requires_user": False,
                            "command": "ovo-lab task retry %s" % task_id,
                            "description": "创建一次新的执行尝试。"})
        elif status == "cancelled":
            result_status = "unable_to_complete"
            observations.append("任务已取消。")
            missing.append({"code": "cancelled", "detail": "任务已取消。",
                            "scope": "task", "blocking": True})
            actions.append({"kind": "instruction", "requires_user": True,
                            "description": "如需继续，请创建新任务。"})
        else:  # pragma: no cover - LIFECYCLE is exhaustive
            raise TaskLedgerError("unknown task status: %s" % status)

        if not evidence:
            evidence = [state["events_ref"]]
        result = {
            "schema": "ovo.task-result/1",
            "task_id": task_id,
            "product": state["product"],
            "status": result_status,
            "completed": completed,
            "observations": observations,
            "evidence_refs": evidence,
            "missing_conditions": missing,
            "next_actions": actions,
            "user_decision_required": decision and result_status == "needs_decision",
            "resume_ref": resume,
        }
        errors = model.validate_document(result, "task_result")
        if errors:
            detail = "; ".join("%s: %s" % (item["path"], item["message"]) for item in errors[:5])
            raise TaskLedgerError("task-result projection is invalid: %s" % detail)
        return result

    def events(self, task_id: str) -> List[Dict[str, Any]]:
        self._read_state(task_id)
        return self._read_events(task_id)

    def verify(self, task_id: str) -> Dict[str, Any]:
        problems: List[str] = []
        try:
            state = self._read_state(task_id)
        except TaskLedgerError as exc:
            return {"ok": False, "task_id": task_id, "errors": [str(exc)], "events": 0}
        try:
            events = self._read_events(task_id)
        except TaskLedgerError as exc:
            return {"ok": False, "task_id": task_id, "errors": [str(exc)], "events": 0}
        previous = GENESIS_HASH
        for expected, event in enumerate(events, 1):
            if event.get("seq") != expected:
                problems.append("event %d has seq %s" % (expected, event.get("seq")))
            if event.get("prev_hash") != previous:
                problems.append("event %d prev_hash does not match the previous event" % expected)
            if event.get("hash") != _event_hash(event):
                problems.append("event %d hash does not match its body" % expected)
            if event.get("task_id") != task_id:
                problems.append("event %d belongs to %s" % (expected, event.get("task_id")))
            previous = event.get("hash")
        if not events:
            problems.append("task has no events")
        elif state.get("last_event_hash") != events[-1].get("hash"):
            problems.append("state last_event_hash does not match the ledger tail")
        run_ids = [run.get("run_id") for run in state.get("runs") or []]
        if len(run_ids) != len(set(run_ids)):
            problems.append("run ids are not unique")
        attempts = [run.get("attempt") for run in state.get("runs") or []]
        if len(attempts) != len(set(attempts)):
            problems.append("run attempts are not unique")
        for checkpoint in state.get("checkpoints") or []:
            if checkpoint.get("run_id") not in run_ids:
                problems.append("checkpoint %s points to a missing run"
                                % checkpoint.get("checkpoint_id"))
        acceptance = (state.get("acceptance") or {}).get("status")
        if state.get("status") == "delivered" and acceptance == "rejected":
            problems.append("a rejected acceptance cannot leave the task delivered")
        settlement = (state.get("settlement") or {}).get("status")
        if settlement == "settled" and acceptance not in ("accepted", "accepted_with_gap"):
            problems.append("a settled task needs an accepted delivery")
        expected_pending = any(
            run.get("status") in ("running", "waiting_human") and run.get("external_effect")
            for run in state.get("runs") or [])
        if bool(state.get("has_pending_external_effect")) != expected_pending:
            problems.append("has_pending_external_effect does not match the runs")
        return {"ok": not problems, "task_id": task_id, "errors": problems,
                "events": len(events)}


# -- CLI ---------------------------------------------------------------


def _ledger(args: argparse.Namespace) -> TaskLedger:
    return TaskLedger(args.root if getattr(args, "root", "") else None)


def _emit(args: argparse.Namespace, body: Dict[str, Any], lines: Iterable[str] = ()) -> int:
    if getattr(args, "json", False):
        print(json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        for line in lines:
            print(line)
    return 0


def _state_lines(state: Dict[str, Any]) -> List[str]:
    return [
        "task %s" % state["task_id"],
        "  product: %s" % state["product"],
        "  status: %s" % state["status"],
        "  goal: %s" % state["goal"],
        "  next: %s -> %s" % (state["next_actor"], state["next_required_action"]),
        "  runs: %d, checkpoints: %d, artifacts: %d" % (
            len(state.get("runs") or []), len(state.get("checkpoints") or []),
            len(state.get("artifact_refs") or [])),
    ]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ovo-lab task",
        description="家族任务账本：task / run / event / checkpoint / 人工介入 / 验收")
    parser.add_argument("--root", default="", help="账本目录（默认 ~/.ovo/task-ledger）")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="从 task-contract 或 delegated-task 创建/复用任务")
    create.add_argument("--contract", required=True, help="合同 JSON 文件")
    create.add_argument("--workspace", default="")
    create.add_argument("--idempotency-key", default="")
    create.add_argument("--actor", default="system")
    create.add_argument("--initial-status", default="", choices=[""] + list(LIFECYCLE))
    create.add_argument("--json", action="store_true")
    create.set_defaults(func=_cmd_create)

    status = sub.add_parser("status", help="读取任务状态")
    status.add_argument("task_id")
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=_cmd_status)

    listing = sub.add_parser("list", help="列出任务")
    listing.add_argument("--product", default="")
    listing.add_argument("--status", default="", choices=[""] + list(LIFECYCLE))
    listing.add_argument("--json", action="store_true")
    listing.set_defaults(func=_cmd_list)

    transition = sub.add_parser("transition", help="执行一次合法状态转移")
    transition.add_argument("task_id")
    transition.add_argument("to_status", choices=list(LIFECYCLE))
    transition.add_argument("--actor", required=True)
    transition.add_argument("--reason", default="")
    transition.add_argument("--blocked-reason-code", default="", choices=list(BLOCKED_CODES))
    transition.add_argument("--json", action="store_true")
    transition.set_defaults(func=_cmd_transition)

    run_start = sub.add_parser("run-start", help="开始一次 run")
    run_start.add_argument("task_id")
    run_start.add_argument("--idempotency-key", default="")
    run_start.add_argument("--external-effect", action="store_true")
    run_start.add_argument("--resume-of", default="")
    run_start.add_argument("--actor", default="product")
    run_start.add_argument("--json", action="store_true")
    run_start.set_defaults(func=_cmd_run_start)

    run_finish = sub.add_parser("run-finish", help="结束一次 run")
    run_finish.add_argument("run_id")
    run_finish.add_argument("status", choices=["succeeded", "failed", "cancelled", "interrupted"])
    run_finish.add_argument("--error", default="")
    run_finish.add_argument("--actor", default="product")
    run_finish.add_argument("--json", action="store_true")
    run_finish.set_defaults(func=_cmd_run_finish)

    checkpoint = sub.add_parser("checkpoint", help="记录一个断点")
    checkpoint.add_argument("run_id")
    checkpoint.add_argument("--step", required=True)
    checkpoint.add_argument("--data", default="", help="JSON 对象字符串")
    checkpoint.add_argument("--state-file", default="", help="从 JSON 文件读取断点数据")
    checkpoint.add_argument("--state-ref", default="")
    checkpoint.add_argument("--actor", default="product")
    checkpoint.add_argument("--json", action="store_true")
    checkpoint.set_defaults(func=_cmd_checkpoint)

    resume = sub.add_parser("resume", help="从最后一个断点恢复 run")
    resume.add_argument("run_id")
    resume.add_argument("--actor", default="product")
    resume.add_argument("--json", action="store_true")
    resume.set_defaults(func=_cmd_resume)

    retry = sub.add_parser("retry", help="为 failed/partial 任务创建新 run")
    retry.add_argument("task_id")
    retry.add_argument("--idempotency-key", default="")
    retry.add_argument("--actor", default="host")
    retry.add_argument("--json", action="store_true")
    retry.set_defaults(func=_cmd_retry)

    cancel = sub.add_parser("cancel", help="取消任务")
    cancel.add_argument("task_id")
    cancel.add_argument("--actor", required=True)
    cancel.add_argument("--reason", default="")
    cancel.add_argument("--json", action="store_true")
    cancel.set_defaults(func=_cmd_cancel)

    human = sub.add_parser("request-human", help="请求人工输入或审查")
    human.add_argument("task_id")
    human.add_argument("--kind", required=True, choices=["input", "review"])
    human.add_argument("--reason", required=True)
    human.add_argument("--action", default="")
    human.add_argument("--blocked-reason-code", default="", choices=list(BLOCKED_CODES))
    human.add_argument("--actor", default="product")
    human.add_argument("--json", action="store_true")
    human.set_defaults(func=_cmd_request_human)

    resolve = sub.add_parser("resolve-human", help="解决人工输入或审查")
    resolve.add_argument("task_id")
    resolve.add_argument("--decision", required=True, choices=["continue", "cancel", "rework"])
    resolve.add_argument("--note", default="")
    resolve.add_argument("--actor", required=True)
    resolve.add_argument("--json", action="store_true")
    resolve.set_defaults(func=_cmd_resolve_human)

    accept = sub.add_parser("accept", help="记录交付验收")
    accept.add_argument("task_id")
    accept.add_argument("--decision", required=True, choices=list(ACCEPTANCE_STATUSES))
    accept.add_argument("--by", default="")
    accept.add_argument("--notes", default="")
    accept.add_argument("--json", action="store_true")
    accept.set_defaults(func=_cmd_accept)

    settle = sub.add_parser("settle", help="记录结算")
    settle.add_argument("task_id")
    settle.add_argument("--amount", required=True, type=float)
    settle.add_argument("--currency", required=True)
    settle.add_argument("--reference", default="")
    settle.add_argument("--actor", default="payer")
    settle.add_argument("--json", action="store_true")
    settle.set_defaults(func=_cmd_settle)

    result = sub.add_parser("result", help="投影为 ovo.task-result/1")
    result.add_argument("task_id")
    result.add_argument("--json", action="store_true")
    result.set_defaults(func=_cmd_result)

    events = sub.add_parser("events", help="读取任务事件账本")
    events.add_argument("task_id")
    events.add_argument("--json", action="store_true")
    events.set_defaults(func=_cmd_events)

    verify = sub.add_parser("verify", help="校验事件哈希链与状态一致性")
    verify.add_argument("task_id")
    verify.add_argument("--json", action="store_true")
    verify.set_defaults(func=_cmd_verify)
    return parser


def _cmd_create(args: argparse.Namespace) -> int:
    state = _ledger(args).create_task(
        args.contract, workspace_id=args.workspace,
        idempotency_key=args.idempotency_key, actor=args.actor,
        initial_status=args.initial_status)
    return _emit(args, state, _state_lines(state))


def _cmd_status(args: argparse.Namespace) -> int:
    state = _ledger(args).get_task(args.task_id)
    return _emit(args, state, _state_lines(state))


def _cmd_list(args: argparse.Namespace) -> int:
    rows = _ledger(args).list_tasks(product=args.product, status=args.status)
    lines = ["%s  %-10s %-14s %s" % (row["task_id"], row["product"], row["status"], row["goal"])
             for row in rows] or ["no tasks"]
    return _emit(args, {"tasks": rows}, lines)


def _cmd_transition(args: argparse.Namespace) -> int:
    state = _ledger(args).transition(
        args.task_id, args.to_status, actor=args.actor, reason=args.reason,
        blocked_reason_code=args.blocked_reason_code)
    return _emit(args, state, _state_lines(state))


def _cmd_run_start(args: argparse.Namespace) -> int:
    run = _ledger(args).start_run(
        args.task_id, idempotency_key=args.idempotency_key,
        external_effect=args.external_effect, resume_of=args.resume_of, actor=args.actor)
    return _emit(args, run, ["run %s attempt %d (%s)" % (
        run["run_id"], run["attempt"], run["status"])])


def _cmd_run_finish(args: argparse.Namespace) -> int:
    run = _ledger(args).finish_run(
        args.run_id, args.status, error=args.error, actor=args.actor)
    return _emit(args, run, ["run %s -> %s" % (run["run_id"], run["status"])])


def _cmd_checkpoint(args: argparse.Namespace) -> int:
    data = None
    if args.state_file:
        data = _read_json(Path(args.state_file))
    if args.data:
        try:
            data = json.loads(args.data)
        except ValueError as exc:
            raise TaskLedgerError("--data must be a JSON object: %s" % exc) from exc
        if not isinstance(data, dict):
            raise TaskLedgerError("--data must be a JSON object")
    checkpoint = _ledger(args).checkpoint(
        args.run_id, args.step, data=data, state_ref=args.state_ref, actor=args.actor)
    return _emit(args, checkpoint, ["checkpoint %s at step %s" % (
        checkpoint["checkpoint_id"], checkpoint["step_id"])])


def _cmd_resume(args: argparse.Namespace) -> int:
    body = _ledger(args).resume_run(args.run_id, actor=args.actor)
    return _emit(args, body, ["run %s resumed from %s" % (
        body["run"]["run_id"], body["checkpoint"]["checkpoint_id"])])


def _cmd_retry(args: argparse.Namespace) -> int:
    run = _ledger(args).retry_task(
        args.task_id, idempotency_key=args.idempotency_key, actor=args.actor)
    return _emit(args, run, ["retry run %s attempt %d" % (run["run_id"], run["attempt"])])


def _cmd_cancel(args: argparse.Namespace) -> int:
    state = _ledger(args).cancel_task(args.task_id, actor=args.actor, reason=args.reason)
    return _emit(args, state, _state_lines(state))


def _cmd_request_human(args: argparse.Namespace) -> int:
    state = _ledger(args).request_human(
        args.task_id, args.kind, reason=args.reason, required_action=args.action,
        blocked_reason_code=args.blocked_reason_code, actor=args.actor)
    return _emit(args, state, _state_lines(state))


def _cmd_resolve_human(args: argparse.Namespace) -> int:
    state = _ledger(args).resolve_human(
        args.task_id, decision=args.decision, actor=args.actor, note=args.note)
    return _emit(args, state, _state_lines(state))


def _cmd_accept(args: argparse.Namespace) -> int:
    state = _ledger(args).record_acceptance(
        args.task_id, args.decision, decided_by=args.by, notes=args.notes)
    return _emit(args, state, _state_lines(state))


def _cmd_settle(args: argparse.Namespace) -> int:
    state = _ledger(args).record_settlement(
        args.task_id, amount=args.amount, currency=args.currency,
        reference=args.reference, actor=args.actor)
    return _emit(args, state, _state_lines(state))


def _cmd_result(args: argparse.Namespace) -> int:
    body = _ledger(args).task_result(args.task_id)
    lines = ["task %s -> %s" % (body["task_id"], body["status"]),
             "user_decision_required: %s" % body["user_decision_required"],
             "missing: %s" % (", ".join(item["code"] for item in body["missing_conditions"]) or "-")]
    return _emit(args, body, lines)


def _cmd_events(args: argparse.Namespace) -> int:
    events = _ledger(args).events(args.task_id)
    lines = ["%3d  %-22s %-10s %s" % (
        event["seq"], event["type"], event["actor"], event["event_id"]) for event in events]
    return _emit(args, {"task_id": args.task_id, "events": events}, lines or ["no events"])


def _cmd_verify(args: argparse.Namespace) -> int:
    body = _ledger(args).verify(args.task_id)
    if getattr(args, "json", False):
        print(json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("OK: %s (%d events)" % (args.task_id, body["events"]) if body["ok"]
              else "FAIL: %s" % "; ".join(body["errors"]))
    return 0 if body["ok"] else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (TaskLedgerError, TaskNotFound, TaskConflict, TaskTransitionError) as exc:
        print("task ledger: %s" % exc, file=sys.stderr)
        return 1


__all__ = [
    "TASK_STATE_SCHEMA", "TASK_EVENT_SCHEMA", "LIFECYCLE", "RUN_STATUSES",
    "ACCEPTANCE_STATUSES", "SETTLEMENT_STATUSES", "ALLOWED_TRANSITIONS",
    "TaskLedger", "TaskLedgerError", "TaskNotFound", "TaskConflict",
    "TaskTransitionError", "main",
]
