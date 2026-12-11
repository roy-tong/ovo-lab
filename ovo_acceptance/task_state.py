"""Validate the shared task-ledger state and its internal references."""
from __future__ import annotations

from typing import Any, Dict, List

TASK_STATE_SCHEMA = "ovo.task-state/1"


def validate_task_state(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    from .model import _error, _schema_errors

    errors = _schema_errors(doc, "task_state")
    if doc.get("schema") != TASK_STATE_SCHEMA:
        return errors
    run_rows = doc.get("runs")
    runs = [run for run in run_rows if isinstance(run, dict)] if isinstance(run_rows, list) else []
    run_ids = [str(run.get("run_id") or "") for run in runs]
    if len(run_ids) != len(set(run_ids)):
        errors.append(_error("DUPLICATE_RUN", "runs.run_id",
                             "run_id values must be unique within a task"))
    attempts = [run["attempt"] for run in runs if type(run.get("attempt")) is int]
    if len(attempts) != len(set(attempts)):
        errors.append(_error("DUPLICATE_ATTEMPT", "runs.attempt",
                             "attempt numbers must be unique within a task"))
    checkpoints = doc.get("checkpoints")
    for index, checkpoint in enumerate(checkpoints if isinstance(checkpoints, list) else []):
        if not isinstance(checkpoint, dict):
            continue
        if str(checkpoint.get("run_id") or "") not in run_ids:
            errors.append(_error("UNKNOWN_RUN", "checkpoints[%d].run_id" % index,
                                 "checkpoint must point to a run in this task"))
    acceptance = doc.get("acceptance")
    acceptance_status = acceptance.get("status") if isinstance(acceptance, dict) else None
    if isinstance(acceptance, dict):
        status = str(acceptance.get("status") or "")
        if status in ("accepted", "accepted_with_gap") and not str(
                acceptance.get("decided_by") or "").strip():
            errors.append(_error("ACCEPTANCE_WITHOUT_REVIEWER", "acceptance.decided_by",
                                 "an accepted delivery needs a named reviewer"))
        if doc.get("status") == "delivered" and status == "rejected":
            errors.append(_error("REJECTED_BUT_DELIVERED", "status",
                                 "a rejected acceptance cannot leave the task delivered"))
    settlement = doc.get("settlement") or {}
    if isinstance(settlement, dict) and settlement.get("status") == "settled":
        if acceptance_status not in ("accepted", "accepted_with_gap"):
            errors.append(_error("SETTLEMENT_WITHOUT_ACCEPTANCE", "settlement.status",
                                 "a settled task needs an accepted delivery"))
        if "amount" not in settlement or "currency" not in settlement:
            errors.append(_error("SETTLEMENT_INCOMPLETE", "settlement",
                                 "a settled task needs amount and currency"))
    if doc.get("status") in ("needs_input", "needs_review") \
            and not str(doc.get("blocked_reason_code") or "").strip():
        errors.append(_error("GATE_WITHOUT_REASON", "blocked_reason_code",
                             "a human gate needs a blocked reason code"))
    return errors
