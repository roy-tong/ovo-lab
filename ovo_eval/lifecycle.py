"""Outcome axes and conservative maturity projection.

A run has five independent axes. Collapsing them into one "success" boolean is
how a completed execution becomes a marketing claim, so this module keeps them
apart and only projects maturity when the evidence actually reaches that step.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from . import constants

RUN_STATUSES = ("NOT_RUN", "RUNNING", "COMPLETED", "TIMEOUT", "BLOCKED", "ERROR")
VERDICTS = ("PASS", "FAIL", "UNCHECKED", "INDETERMINATE")
USER_ACCEPTANCE = ("ACCEPTED", "ACCEPTED_WITH_GAP", "REJECTED", "PENDING")
BUSINESS_OUTCOMES = ("ACHIEVED", "NOT_ACHIEVED", "PARTIAL", "UNKNOWN", "NOT_APPLICABLE")
EVIDENCE_STATUSES = ("CURRENT", "EXPIRED", "MISSING", "UNVERIFIED")


def maturity_index(level: str) -> int:
    try:
        return constants.MATURITY_LEVELS.index(level)
    except ValueError:
        return -1


def gate_statuses(run: Dict[str, Any]) -> Dict[str, str]:
    gates = run.get("hard_gates") if isinstance(run.get("hard_gates"), dict) else {}
    return {gate: str((gates.get(gate) or {}).get("status") or "INDETERMINATE")
            for gate in constants.HARD_GATES}


def has_failed_gate(run: Dict[str, Any]) -> bool:
    return any(status == "FAIL" for status in gate_statuses(run).values())


def has_uncertain_gate(run: Dict[str, Any]) -> bool:
    return any(status in ("UNCHECKED", "INDETERMINATE")
               for status in gate_statuses(run).values())


def all_applicable_gates_pass(run: Dict[str, Any]) -> bool:
    """Only PASS or an explicit NOT_APPLICABLE is settled.

    ``UNCHECKED`` means the gate was never assessed; treating it as passing is
    how a user acceptance gets promoted into authorization, evidence and
    business-outcome proof it does not have.
    """
    return all(status in ("PASS", "NOT_APPLICABLE")
               for status in gate_statuses(run).values())


def service_pass(run: Dict[str, Any]) -> bool:
    """Service verdict only: execution completed, PASS, current evidence."""
    return (run.get("run_status") == "COMPLETED"
            and run.get("verdict") == "PASS"
            and run.get("evidence_status", "CURRENT") == "CURRENT")


def accepted_delivery(run: Dict[str, Any]) -> bool:
    """Service pass plus a named real user acceptance and settled gates."""
    return (service_pass(run)
            and bool(str((run.get("human_review") or {}).get("reviewed_by") or "").strip())
            and all_applicable_gates_pass(run)
            and run.get("user_acceptance") in ("ACCEPTED", "ACCEPTED_WITH_GAP")
            and run.get("environment", {}).get("input_class") == "real_authorized")


def low_touch(run: Dict[str, Any], max_human_minutes: Optional[float]) -> bool:
    if not accepted_delivery(run) or run.get("user_acceptance") != "ACCEPTED":
        return False
    metrics = run.get("metrics") or {}
    if (metrics.get("human_effort_minutes") or {}).get("rework", 0) > 0:
        return False
    minutes = metrics.get("human_minutes")
    if minutes is None or max_human_minutes is None:
        return False
    return float(minutes) <= float(max_human_minutes)


def axes(run: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "run_status": run.get("run_status", "NOT_RUN"),
        "verdict": run.get("verdict", "UNCHECKED"),
        "user_acceptance": run.get("user_acceptance", "PENDING"),
        "evidence_status": run.get("evidence_status", "CURRENT"),
        "business_outcome": run.get("business_outcome", "UNKNOWN"),
    }


def _basis(level: str, run: Dict[str, Any]) -> List[str]:
    return [
        "run %s: %s / %s / %s" % (
            run.get("run_id", "?"),
            run.get("run_status", "?"),
            run.get("verdict", "?"),
            run.get("user_acceptance", "?"),
        ),
        "maturity %s: %s" % (level, constants.MATURITY_LABELS.get(level, "")),
    ]


def project_maturity(runs: Iterable[Dict[str, Any]],
                     external_receipt_required: bool = False) -> Dict[str, Any]:
    """Project C0-C5 from observed runs, never above the evidence.

    C1 means "the capability ran"; C2 means "a controlled run passed"; C3 means
    "a fresh real-host session with a deliverable passed"; C4 adds real inputs
    and named user acceptance; C5 adds a user-initiated repeat delegation.
    A synthetic run can reach C3 because host integration is real, but it is
    marked fixture-backed and can never reach C4/C5.
    """
    rows = [run for run in runs if isinstance(run, dict)]
    achieved = "C0"
    evidence_run: Optional[Dict[str, Any]] = None
    for run in rows:
        if run.get("run_status") == "COMPLETED" and not has_failed_gate(run):
            if maturity_index("C1") > maturity_index(achieved):
                achieved, evidence_run = "C1", run
        if (run.get("run_status") == "COMPLETED"
                and run.get("verdict") == "PASS"
                and all_applicable_gates_pass(run)
                and run.get("evidence_refs")
                and run.get("environment", {}).get("type") in ("sandbox", "fixture")):
            if maturity_index("C2") > maturity_index(achieved):
                achieved, evidence_run = "C2", run
        if (run.get("arm") == "host_plus_ovo"
                and run.get("environment", {}).get("fresh_session") is True
                and run.get("host", {}).get("session_ref")
                and run.get("run_status") == "COMPLETED"
                and run.get("verdict") == "PASS"
                and run.get("evidence_refs")):
            if maturity_index("C3") > maturity_index(achieved):
                achieved, evidence_run = "C3", run
        if (accepted_delivery(run)
                and run.get("environment", {}).get("fresh_session") is True
                and run.get("evidence_refs")
                and (not external_receipt_required
                     or run.get("business_evidence_refs"))):
            if maturity_index("C4") > maturity_index(achieved):
                achieved, evidence_run = "C4", run
        if (accepted_delivery(run)
                and run.get("environment", {}).get("session_kind") == "repeat_delegation"
                and (not external_receipt_required
                     or run.get("business_evidence_refs"))):
            if maturity_index("C5") > maturity_index(achieved):
                achieved, evidence_run = "C5", run
    scope = "none"
    if evidence_run is not None:
        scope = evidence_run.get("environment", {}).get("input_class", "unknown")
    return {
        "level": achieved,
        "label": constants.MATURITY_LABELS.get(achieved, ""),
        "basis": _basis(achieved, evidence_run) if evidence_run else
                 ["no run satisfies even C1"],
        "evidence_scope": scope,
        "fixture_backed": scope in ("synthetic", "demo"),
        "limitations": (
            "C3 with fixture_backed evidence proves host integration and scenario "
            "delivery, not real business acceptance. C4/C5 require real authorized "
            "inputs, named user acceptance and any required external receipt."
        ),
    }


def summarize_axes(runs: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    counts = {name: {} for name in
              ("run_status", "verdict", "user_acceptance",
               "business_outcome", "evidence_status")}
    for run in runs:
        for name, value in axes(run).items():
            counts[name][value] = counts[name].get(value, 0) + 1
    return {name: dict(sorted(values.items())) for name, values in counts.items()}


__all__ = [
    "maturity_index", "gate_statuses", "has_failed_gate", "has_uncertain_gate",
    "all_applicable_gates_pass", "service_pass", "accepted_delivery", "low_touch",
    "axes", "project_maturity", "summarize_axes",
]
