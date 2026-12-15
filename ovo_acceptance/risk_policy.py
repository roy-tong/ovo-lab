"""Four-tier risk-adaptive delivery policy (OVO-03).

Separates three distinct concerns that should never be conflated:

1. **Evidence generation** (``logging_items``): every check and gate runs and is
   logged unconditionally (``audit_log_always=True``).
2. **Evidence display** (``display_warnings``): non-blocking remarks and soft
   gaps surfaced to the human reader.
3. **Execution blocking** (``blocking_reasons``): hard gates that stop automatic
   delivery or external side effects.

Pure Python standard library only.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from . import verdicts

SCHEMA = "ovo.risk-policy/1"

RISK_TIERS: Tuple[str, ...] = ("low", "standard", "elevated", "high")

_TIER_ORDER: Dict[str, int] = {tier: idx for idx, tier in enumerate(RISK_TIERS)}

TIER_POLICIES: Dict[str, Dict[str, Any]] = {
    "low": {
        "tier": "low",
        "auto_deliver": True,
        "require_topic_confirmation": False,
        "require_evidence_gate": False,
        "require_human_approval": False,
        "require_signed_authorization": False,
        "require_independent_verification": False,
        "require_external_receipt": False,
        "block_on_warnings": False,
        "allow_editable_delivery": True,
        "audit_log_always": True,
    },
    "standard": {
        "tier": "standard",
        "auto_deliver": False,
        "require_topic_confirmation": True,
        "require_evidence_gate": True,
        "require_human_approval": False,
        "require_signed_authorization": False,
        "require_independent_verification": False,
        "require_external_receipt": False,
        "block_on_warnings": False,
        "allow_editable_delivery": True,
        "audit_log_always": True,
    },
    "elevated": {
        "tier": "elevated",
        "auto_deliver": False,
        "require_topic_confirmation": True,
        "require_evidence_gate": True,
        "require_human_approval": True,
        "require_signed_authorization": True,
        "require_independent_verification": False,
        "require_external_receipt": True,
        "block_on_warnings": False,
        "allow_editable_delivery": True,
        "audit_log_always": True,
    },
    "high": {
        "tier": "high",
        "auto_deliver": False,
        "require_topic_confirmation": True,
        "require_evidence_gate": True,
        "require_human_approval": True,
        "require_signed_authorization": True,
        "require_independent_verification": True,
        "require_external_receipt": True,
        "block_on_warnings": True,
        "allow_editable_delivery": False,
        "audit_log_always": True,
    },
}

TASK_KIND_TIERS: Dict[str, str] = {
    # low
    "private_polish": "low",
    "internal_deck": "low",
    "material_organize": "low",
    "personal_note": "low",
    "draft_outline": "low",
    "local_format": "low",
    # standard
    "industry_analysis": "standard",
    "public_article": "standard",
    "product_spec": "standard",
    "research_brief": "standard",
    "content_draft": "standard",
    "video_edit": "standard",
    # elevated
    "external_marketing": "elevated",
    "account_ops": "elevated",
    "product_investment": "elevated",
    "campaign_dispatch": "elevated",
    "outreach": "elevated",
    "external_publish": "elevated",
    # high
    "payment": "high",
    "procurement_dispute": "high",
    "irreversible_action": "high",
    "contract_signoff": "high",
    "billing_settlement": "high",
    "account_deletion": "high",
}


def _max_tier(a: str, b: str) -> str:
    return a if _TIER_ORDER[a] >= _TIER_ORDER[b] else b


def enforce_min_tier(
    requested_tier: Optional[str],
    baseline_tier: str,
    *,
    allow_downgrade: bool = False,
) -> str:
    """Enforce a minimum risk tier; callers may escalate but cannot downgrade."""
    base = str(baseline_tier or "").strip().lower()
    if base not in TIER_POLICIES:
        raise ValueError(
            "unknown baseline risk tier: %r (expected one of %s)"
            % (baseline_tier, ", ".join(RISK_TIERS))
        )
    if requested_tier is None or not str(requested_tier).strip():
        return base
    req = str(requested_tier).strip().lower()
    if req not in TIER_POLICIES:
        raise ValueError(
            "unknown requested risk tier: %r (expected one of %s)"
            % (requested_tier, ", ".join(RISK_TIERS))
        )
    if _TIER_ORDER[req] < _TIER_ORDER[base] and not allow_downgrade:
        raise ValueError(
            "risk tier downgrade prohibited: baseline=%r cannot be lowered to requested=%r"
            % (base, req)
        )
    return _max_tier(base, req)


def classify_risk(
    task_kind: str,
    external_write: bool = False,
    irreversible: bool = False,
    financial: bool = False,
    public_facing: bool = False,
    *,
    requested_tier: Optional[str] = None,
) -> str:
    """Deterministically classify a task into one of ``RISK_TIERS``.

    If ``requested_tier`` is provided, it may only raise the classified tier;
    attempting to downgrade below the baseline tier raises ``ValueError``.
    """
    kind = str(task_kind or "").strip().lower().replace("-", "_").replace(" ", "_")
    tier = TASK_KIND_TIERS.get(kind, "standard")
    if public_facing:
        tier = _max_tier(tier, "standard")
    if external_write:
        tier = _max_tier(tier, "elevated")
    if financial or irreversible:
        tier = _max_tier(tier, "high")
    if requested_tier is not None and str(requested_tier).strip():
        tier = enforce_min_tier(requested_tier, tier, allow_downgrade=False)
    return tier


def policy_for(tier: str) -> Dict[str, Any]:
    """Return a copy of the explicit policy configuration for ``tier``."""
    key = str(tier or "").strip().lower()
    if key not in TIER_POLICIES:
        raise ValueError(
            "unknown risk tier: %r (expected one of %s)"
            % (tier, ", ".join(RISK_TIERS))
        )
    return dict(TIER_POLICIES[key])


def _normalize_check(raw: Any, index: int) -> Dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {
            "check_id": "check-%d" % index,
            "verdict": "INDETERMINATE",
            "severity": "warning",
            "detail": "malformed check entry",
            "blocking": False,
        }
    check_id = str(
        raw.get("check_id") or raw.get("id") or raw.get("name") or ("check-%d" % index)
    ).strip()
    raw_verdict = str(raw.get("verdict") or raw.get("status") or "UNCHECKED").strip().upper()
    if raw_verdict not in verdicts.CHECK_LEVEL and raw_verdict not in verdicts.CANONICAL:
        raw_verdict = "INDETERMINATE"
    severity = str(raw.get("severity") or "").strip().lower()
    if not severity:
        if raw_verdict in ("FAIL", "EXPIRED", "BLOCKED"):
            severity = "error"
        elif raw_verdict in ("PASS_WITH_GAP", "UNCHECKED", "INDETERMINATE", "UNPROVEN"):
            severity = "warning"
        else:
            severity = "info"
    detail = str(raw.get("detail") or raw.get("message") or raw.get("reason") or "").strip()
    return {
        "check_id": check_id,
        "verdict": raw_verdict,
        "severity": severity,
        "detail": detail,
        "blocking": bool(raw.get("blocking", False)),
    }


DELIVERY_MODES: Tuple[str, ...] = ("draft", "external_action", "external_publish")


def evaluate_risk_gate(
    tier: str,
    checks: Iterable[Mapping[str, Any]],
    *,
    has_confirmation: bool = False,
    has_signed_authorization: bool = False,
    has_independent_review: bool = False,
    has_external_receipt: bool = False,
    delivery_mode: str = "external_action",
) -> Dict[str, Any]:
    """Evaluate checks and governance prerequisites against a risk tier policy.

    Always separates ``logging_items`` (evidence generation), ``display_warnings``
    (evidence display), and ``blocking_reasons`` (execution blocking).
    Signed authorization, independent review, and external receipt are strictly
    independent proofs and are never substituted for one another.
    """
    mode = str(delivery_mode or "external_action").strip().lower()
    if mode not in DELIVERY_MODES:
        raise ValueError(
            "unknown delivery_mode: %r (expected one of %s)"
            % (delivery_mode, ", ".join(DELIVERY_MODES))
        )
    policy = policy_for(tier)
    logging_items: List[Dict[str, Any]] = []
    display_warnings: List[Dict[str, Any]] = []
    blocking_reasons: List[Dict[str, Any]] = []

    error_count = 0
    expired_count = 0
    unchecked_count = 0
    warning_count = 0

    for idx, raw_check in enumerate(checks or ()):
        item = _normalize_check(raw_check, idx)
        logging_items.append(dict(item))
        v = item["verdict"]

        if v in ("FAIL", "EXPIRED", "BLOCKED"):
            if policy["require_evidence_gate"] or item["blocking"]:
                if v == "EXPIRED":
                    expired_count += 1
                error_count += 1
                blocking_reasons.append({
                    "code": "check_failed" if v != "EXPIRED" else "check_expired",
                    "source": item["check_id"],
                    "detail": item["detail"] or ("check %s returned %s" % (item["check_id"], v)),
                })
            else:
                warning_count += 1
                display_warnings.append({
                    "code": "soft_check_notice",
                    "source": item["check_id"],
                    "detail": item["detail"] or ("check %s returned %s (non-blocking at %s tier)"
                                                 % (item["check_id"], v, policy["tier"])),
                })
        elif v in ("UNCHECKED", "INDETERMINATE", "UNPROVEN"):
            if policy["require_evidence_gate"] or item["blocking"]:
                unchecked_count += 1
                display_warnings.append({
                    "code": "check_unchecked",
                    "source": item["check_id"],
                    "detail": item["detail"] or ("check %s is %s" % (item["check_id"], v)),
                })
                blocking_reasons.append({
                    "code": "evidence_unproven",
                    "source": item["check_id"],
                    "detail": item["detail"] or ("evidence gate requires %s to be checked" % item["check_id"]),
                })
            else:
                warning_count += 1
                display_warnings.append({
                    "code": "check_unchecked",
                    "source": item["check_id"],
                    "detail": item["detail"] or ("check %s not measured (non-blocking at %s tier)"
                                                 % (item["check_id"], policy["tier"])),
                })
        elif v == "PASS_WITH_GAP" or item["severity"] == "warning":
            warning_count += 1
            display_warnings.append({
                "code": "check_warning",
                "source": item["check_id"],
                "detail": item["detail"] or ("check %s reported a warning" % item["check_id"]),
            })
            if policy["block_on_warnings"] or item["blocking"]:
                blocking_reasons.append({
                    "code": "warning_blocked_by_policy",
                    "source": item["check_id"],
                    "detail": item["detail"] or ("policy tier %s blocks on warnings (%s)"
                                                 % (policy["tier"], item["check_id"])),
                })

    gate_checks = [
        (
            "topic_confirmation",
            policy["require_topic_confirmation"],
            bool(has_confirmation),
            "missing_topic_confirmation",
            "Topic or scope confirmation is required before delivery.",
        ),
        (
            "human_approval",
            policy["require_human_approval"],
            bool(has_confirmation or has_signed_authorization),
            "missing_human_approval",
            "Named human approval is required at this risk tier.",
        ),
        (
            "signed_authorization",
            policy["require_signed_authorization"],
            bool(has_signed_authorization),
            "missing_signed_authorization",
            "Signed authorization is required before external action.",
        ),
        (
            "independent_verification",
            policy["require_independent_verification"],
            bool(has_independent_review),
            "missing_independent_verification",
            "Independent verification is required for high-risk tasks.",
        ),
        (
            "external_receipt",
            bool(policy["require_external_receipt"] and mode != "draft"),
            bool(has_external_receipt),
            "missing_external_receipt",
            "Independent external receipt is required to confirm external delivery.",
        ),
    ]

    gate_blocked = False
    for gate_name, required, satisfied, code, message in gate_checks:
        logging_items.append({
            "check_id": "gate:%s" % gate_name,
            "verdict": "PASS" if (not required or satisfied) else "FAIL",
            "severity": "info" if (not required or satisfied) else "error",
            "detail": message if (required and not satisfied) else "satisfied or not required",
            "blocking": bool(required and not satisfied),
        })
        if required and not satisfied:
            gate_blocked = True
            blocking_reasons.append({
                "code": code,
                "source": "gate:%s" % gate_name,
                "detail": message,
            })

    raw_check_verdict = verdicts.aggregate(
        errors=error_count,
        unchecked=unchecked_count,
        warnings=warning_count,
    )
    canonical_check_verdict = verdicts.to_canonical(raw_check_verdict)

    if error_count > 0:
        verdict = "EXPIRED" if expired_count == error_count else "FAIL"
    elif gate_blocked or (blocking_reasons and unchecked_count == 0):
        verdict = "BLOCKED"
    else:
        verdict = canonical_check_verdict

    allowed = len(blocking_reasons) == 0
    return {
        "schema": SCHEMA,
        "tier": policy["tier"],
        "delivery_mode": mode,
        "policy": policy,
        "verdict": verdict,
        "check_verdict": raw_check_verdict,
        "allowed": allowed,
        "can_auto_deliver": bool(allowed and policy["auto_deliver"]),
        "evidence_separation": {
            "topic_confirmation": bool(has_confirmation),
            "signed_authorization": bool(has_signed_authorization),
            "independent_review": bool(has_independent_review),
            "external_receipt": bool(has_external_receipt),
        },
        "logging_items": logging_items,
        "display_warnings": display_warnings,
        "blocking_reasons": blocking_reasons,
        "counts": {
            "logged": len(logging_items),
            "display_warnings": len(display_warnings),
            "blocking_reasons": len(blocking_reasons),
        },
    }


__all__ = [
    "SCHEMA",
    "RISK_TIERS",
    "DELIVERY_MODES",
    "TIER_POLICIES",
    "TASK_KIND_TIERS",
    "enforce_min_tier",
    "classify_risk",
    "policy_for",
    "evaluate_risk_gate",
]
