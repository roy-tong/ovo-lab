"""Business-level acceptance metrics for runtime, evidence and revision comparisons."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Sequence


def _ratio(numerator: int, denominator: int) -> Any:
    return round(numerator / float(denominator), 6) if denominator else None


def business_acceptance_metrics(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    incorrect = 0
    insufficient = 0
    correct_rejections = 0
    rejection_comparable = 0
    runtime_comparable = 0
    runtime_agreements = 0
    revision_cases = 0
    correct_revision_actions = 0
    business_comparable = 0
    business_missing = 0
    revision_missing = 0
    for record in records:
        expected = str(record.get("expected_verdict") or "")
        actual = str(record.get("actual_verdict") or "")
        if expected and actual:
            business_comparable += 1
            if expected != actual:
                incorrect += 1
        else:
            business_missing += 1
        evidence_complete = record.get("evidence_complete") is True
        if not evidence_complete:
            insufficient += 1
            if actual:
                rejection_comparable += 1
                if actual in ("FAIL", "BLOCKED", "UNPROVEN", "UNPROVABLE"):
                    correct_rejections += 1
        verdicts = record.get("runtime_verdicts") or {}
        observed = [str(value) for value in verdicts.values() if value is not None and str(value).strip()] if isinstance(verdicts, Mapping) else []
        if len(observed) >= 2:
            runtime_comparable += 1
            if len(set(observed)) == 1:
                runtime_agreements += 1
        expected_revision = str(record.get("expected_revision_action") or "")
        actual_revision = str(record.get("actual_revision_action") or "")
        if expected_revision and actual_revision:
            revision_cases += 1
            if actual_revision == expected_revision:
                correct_revision_actions += 1
        elif expected_revision or actual_revision:
            revision_missing += 1
    return {
        "cases": len(records),
        "incorrect_business_judgment_rate": _ratio(incorrect, business_comparable),
        "correct_rejection_rate": _ratio(correct_rejections, rejection_comparable),
        "runtime_verdict_agreement_rate": _ratio(runtime_agreements, runtime_comparable),
        "correct_revision_action_rate": _ratio(correct_revision_actions, revision_cases),
        "uncounted": {
            "evidence_insufficient": insufficient,
            "rejection_comparable": rejection_comparable,
            "business_missing_labels": business_missing,
            "business_comparable": business_comparable,
            "runtime_comparable": runtime_comparable,
            "revision_cases": revision_cases,
            "revision_missing_labels": revision_missing,
        },
    }


def audit_frozen_delivery(records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    required = ("binary_sha256", "input_sha256", "database_sha256", "deliverable_sha256", "grade_sha256")
    issues: List[Dict[str, str]] = []
    if not records:
        issues.append({"case_id": "", "code": "no_cases"})
    for index, record in enumerate(records):
        case_id = str(record.get("case_id") or index)
        for field in required:
            if not str(record.get(field) or "").strip():
                issues.append({"case_id": case_id, "code": "missing_" + field})
        if record.get("deliverable_sha256") != record.get("grade_deliverable_sha256"):
            issues.append({"case_id": case_id, "code": "grade_deliverable_mismatch"})
        if record.get("database_committed") is not True:
            issues.append({"case_id": case_id, "code": "database_not_committed"})
    return {
        "complete": not issues,
        "case_count": len(records),
        "database_record_count": sum(1 for record in records if record.get("database_committed") is True),
        "graded_record_count": len(records),
        "issues": issues,
    }
