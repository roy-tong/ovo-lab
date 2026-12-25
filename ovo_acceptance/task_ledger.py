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
from dataclasses import MISSING as _LAZY_DEFAULT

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

from . import model
from .file_locks import LOCK_TIMEOUT_SECONDS, LockTimeout, atomic_write, file_lock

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




# -- CLI ---------------------------------------------------------------


__all__ = [
    "TASK_STATE_SCHEMA", "TASK_EVENT_SCHEMA", "LIFECYCLE", "RUN_STATUSES",
    "ACCEPTANCE_STATUSES", "SETTLEMENT_STATUSES", "ALLOWED_TRANSITIONS",
    "TaskLedger", "TaskLedgerError", "TaskNotFound", "TaskConflict",
    "TaskTransitionError", "main",
]

import types as _types
import importlib as _importlib
_part_0 = _importlib.import_module('ovo_acceptance.ledger_cli.cli_1')
_part_1 = _importlib.import_module('ovo_acceptance.ledger_cli.core_1')
_part_2 = _importlib.import_module('ovo_acceptance.ledger_cli.events_1')
def _rebind_facade_function(value, g):
    if not isinstance(value, _types.FunctionType):
        return value
    bound = _types.FunctionType(value.__code__, g, value.__name__, value.__defaults__, value.__closure__)
    bound.__kwdefaults__ = value.__kwdefaults__
    bound.__annotations__ = dict(getattr(value, '__annotations__', {}))
    bound.__dict__.update(getattr(value, '__dict__', {}))
    return bound
_g = globals()
for _name in ['_ledger', '_emit', '_state_lines', 'build_parser', '_cmd_create', '_cmd_status', '_cmd_list', '_cmd_transition', '_cmd_run_start', '_cmd_run_finish', '_cmd_checkpoint', '_cmd_resume', '_cmd_retry', '_cmd_cancel', '_cmd_request_human', '_cmd_resolve_human', '_cmd_accept', '_cmd_settle', '_cmd_result', 'main']:
    _value = getattr(_part_0, _name, None)
    if _value is not None:
        _value = _rebind_facade_function(_value, _g)
        setattr(_part_0, _name, _value)
        _g[_name] = _value
for _name in ['_now', '_safe_id', '_atomic_write', '_read_json', '_file_lock']:
    _value = getattr(_part_1, _name, None)
    if _value is not None:
        _value = _rebind_facade_function(_value, _g)
        setattr(_part_1, _name, _value)
        _g[_name] = _value
for _name in ['_canonical', '_digest', '_event_hash', '_cmd_events', '_cmd_verify']:
    _value = getattr(_part_2, _name, None)
    if _value is not None:
        _value = _rebind_facade_function(_value, _g)
        setattr(_part_2, _name, _value)
        _g[_name] = _value
del _name, _value

import types as _types
_part_1 = _importlib.import_module('ovo_acceptance.ledger_store.part_1')
_part_2 = _importlib.import_module('ovo_acceptance.ledger_store.part_2')
_part_3 = _importlib.import_module('ovo_acceptance.ledger_store.part_3')
def _rebind_method(value, g):
    if isinstance(value, (staticmethod, classmethod)):
        inner = _rebind_method(value.__func__, g)
        return staticmethod(inner) if isinstance(value, staticmethod) else classmethod(inner)
    if isinstance(value, property):
        return property(_rebind_method(value.fget, g), _rebind_method(value.fset, g) if value.fset else None, _rebind_method(value.fdel, g) if value.fdel else None, value.__doc__)
    if not isinstance(value, _types.FunctionType):
        return value
    fn = _types.FunctionType(value.__code__, g, value.__name__, value.__defaults__, value.__closure__)
    fn.__kwdefaults__ = value.__kwdefaults__
    fn.__annotations__ = dict(getattr(value, '__annotations__', {}))
    fn.__dict__.update(getattr(value, '__dict__', {}))
    return fn
_g = globals()
for _mod, _cls in ((_part_1, _part_1._TaskLedgerPart1), (_part_2, _part_2._TaskLedgerPart2), (_part_3, _part_3._TaskLedgerPart3)):
    for _attr in list(vars(_cls)):
        if not _attr.startswith("__"):
            setattr(_cls, _attr, _rebind_method(getattr(_cls, _attr), _g))
class TaskLedger(
    _part_1._TaskLedgerPart1,
    _part_2._TaskLedgerPart2,
    _part_3._TaskLedgerPart3,
):
    pass

# Re-apply decorator-built functions in facade namespace.
exec('@contextmanager\ndef _file_lock(root: Path, timeout: float = LOCK_TIMEOUT_SECONDS):\n    """Cross-process exclusive lock; see :mod:`ovo_acceptance.file_locks`."""\n    try:\n        with file_lock(root, timeout=timeout):\n            yield\n    except LockTimeout as exc:\n        raise TaskLedgerError(str(exc)) from exc\n\n', globals())
