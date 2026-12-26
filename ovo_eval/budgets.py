"""Separate correctness-budget verdicts from latency/performance outcomes."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Mapping, Sequence

BUDGET_PROFILES: Dict[str, Dict[str, Any]] = {
    "performance": {
        "wall_budget_seconds": 360.0,
        "max_rounds": 22,
        "max_requests": 40,
        "request_timeout_seconds": 180.0,
    },
    "conformance": {
        "wall_budget_seconds": 1800.0,
        "max_rounds": 30,
        "max_requests": 30,
        "request_timeout_seconds": 120.0,
    },
}


def resolve_budget(profile: str = "performance", timeout_override: float = 0) -> Dict[str, Any]:
    if profile not in BUDGET_PROFILES:
        raise ValueError("unknown budget profile %r" % profile)
    out = dict(BUDGET_PROFILES[profile])
    if timeout_override:
        out["wall_budget_seconds"] = float(timeout_override)
    out["profile"] = profile
    return out


def classify_attempt(row: Mapping[str, Any]) -> str:
    drift = abs(float(row.get("clock_drift_seconds") or 0))
    if row.get("environment_invalid") or row.get("sleep_or_suspend_suspected") or drift > 20.0:
        return "ENVIRONMENT_INVALID"
    if row.get("host_preflight_ok") is False or row.get("host_defect"):
        return "HOST_DEFECT"
    if row.get("grader_error") or row.get("grader_defect"):
        return "GRADER_DEFECT"
    if row.get("contract_defect"):
        return "CONTRACT_DEFECT"
    if row.get("run_status") == "BLOCKED" or row.get("blocked"):
        return "HOST_DEFECT"
    if row.get("run_status") == "TIMEOUT" or row.get("timed_out") or row.get("budget_exhausted"):
        return "BUDGET_EXHAUSTED"
    if row.get("run_status") and row.get("run_status") != "COMPLETED":
        return "HOST_DEFECT"
    if row.get("deterministic_pass"):
        return "PASSED"
    if row.get("evidence_missing"):
        return "EVIDENCE_MISSING"
    return "MODEL_QUALITY"


def summarize_attempts(rows: Sequence[Mapping[str, Any]], min_repetitions: int = 3) -> Dict[str, Any]:
    groups: Dict[Any, list] = defaultdict(list)
    categories: Dict[str, int] = {}
    valid_rows = []
    for row in rows:
        category = classify_attempt(row)
        categories[category] = categories.get(category, 0) + 1
        if category in ("ENVIRONMENT_INVALID", "HOST_DEFECT", "GRADER_DEFECT", "CONTRACT_DEFECT"):
            continue
        valid_rows.append(row)
        key = row.get("cell_id") or (row.get("scenario_id"), row.get("harness"), row.get("model"))
        groups[key].append(row)
    stable = sum(
        1 for group in groups.values()
        if len(group) >= min_repetitions and all(bool(r.get("deterministic_pass")) for r in group[:min_repetitions])
    )
    return {
        "total_attempts": len(rows),
        "valid_attempts": len(valid_rows),
        "quarantined_attempts": len(rows) - len(valid_rows),
        "categories": categories,
        "pass_at_1": (sum(1 for r in valid_rows if r.get("deterministic_pass")) / len(valid_rows)) if valid_rows else None,
        "cells_with_min_repetitions": sum(1 for g in groups.values() if len(g) >= min_repetitions),
        "stable_cells": stable,
        "stable_pass_rate": stable / len(groups) if groups else None,
    }
