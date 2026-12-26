"""Shared contract constants and stdlib validators for ZX v3 modernization.

Keeps zero-env launcher manifests, host connection receipts, contextual
strategy cards, executor-reverified default overrides, actionable MCP/CLI
errors, and single-call compound outcomes under one validated family surface.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

LAUNCHER_MANIFEST_SCHEMA = "ovo.launcher-manifest/1"
HOST_CONNECTION_SCHEMA = "ovo.host-connection/1"
STRATEGY_CARD_V2_SCHEMA = "ovo.strategy-card/2"
DEFAULT_OVERRIDE_SCHEMA = "ovo.default-override/1"
ACTIONABLE_ERROR_SCHEMA = "ovo.actionable-error/1"
COMPOUND_OUTCOME_SCHEMA = "ovo.compound-outcome/1"

NON_OVERRIDABLE_RULE_CLASSES = frozenset({
    "user_instruction",
    "authorization_budget",
    "safety_privacy_dedupe",
    "quota_limit",
    "source_permission",
    "evidence_validity",
    "delivery_contract",
})
OVERRIDABLE_RULE_CLASSES = frozenset({
    "editorial_default",
    "tactical_default",
})
ALL_RULE_CLASSES = NON_OVERRIDABLE_RULE_CLASSES | OVERRIDABLE_RULE_CLASSES

CONTRACTS_DIR = Path(__file__).resolve().parents[1] / "contracts"


def canonical_sha256(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_iso_utc(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def validate_strategy_card(card: Dict[str, Any]) -> List[str]:
    """Validate rule-class overridability invariants beyond structural JSON Schema."""
    errors: List[str] = []
    if not isinstance(card, dict):
        return ["strategy card must be an object"]
    if card.get("schema") != STRATEGY_CARD_V2_SCHEMA:
        errors.append("schema must be %s" % STRATEGY_CARD_V2_SCHEMA)
    rule_class = str(card.get("rule_class") or "")
    overridable = card.get("overridable")
    if rule_class not in ALL_RULE_CLASSES:
        errors.append("unknown rule_class: %r" % (rule_class,))
    elif rule_class in NON_OVERRIDABLE_RULE_CLASSES and overridable is not False:
        errors.append("rule_class %s must have overridable=false" % rule_class)
    elif rule_class in OVERRIDABLE_RULE_CLASSES and overridable is not True:
        errors.append("rule_class %s must have overridable=true" % rule_class)
    for field in ("strategy_id", "product", "version", "when_to_use", "when_not_to_use"):
        if not isinstance(card.get(field), str) or not card[field].strip():
            errors.append("missing nonempty %s" % field)
    refs = card.get("evidence_refs")
    if not isinstance(refs, list) or not refs:
        errors.append("evidence_refs must be a non-empty list")
    return errors


def verify_default_override(
    override: Dict[str, Any],
    rule_catalog: Dict[str, Dict[str, Any]],
    *,
    expected_task_id: str = "",
    expected_action_id: str = "",
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Independently re-verify a default override against the authoritative rule catalog.

    The model never certifies its own override: the deterministic executor checks
    whitelist eligibility, rule version match, task/action binding, and expiry.
    """
    reasons: List[str] = []
    if not isinstance(override, dict) or override.get("schema") != DEFAULT_OVERRIDE_SCHEMA:
        return {"accepted": False, "reasons": ["invalid_override_schema"]}
    for field in ("override_id", "task_id", "action_id", "rule_id", "rule_version", "reason", "expires_at", "producer_id"):
        if not isinstance(override.get(field), str) or not override[field].strip():
            reasons.append("missing_%s" % field)
    rule_id = str(override.get("rule_id") or "")
    rule = rule_catalog.get(rule_id)
    if rule is None:
        reasons.append("unknown_rule_id")
    else:
        rule_class = str(rule.get("rule_class") or "")
        if rule_class not in OVERRIDABLE_RULE_CLASSES or rule.get("overridable") is not True:
            reasons.append("rule_not_overridable")
        if str(rule.get("version") or "") != str(override.get("rule_version") or ""):
            reasons.append("rule_version_mismatch")
    if expected_task_id and override.get("task_id") != expected_task_id:
        reasons.append("task_id_mismatch")
    if expected_action_id and override.get("action_id") != expected_action_id:
        reasons.append("action_id_mismatch")
    expires = parse_iso_utc(override.get("expires_at"))
    current = now or datetime.now(timezone.utc)
    if expires is None:
        reasons.append("invalid_expires_at")
    elif expires <= current:
        reasons.append("override_expired")
    if isinstance(override.get("reason"), str) and len(override["reason"].strip()) < 4:
        reasons.append("reason_too_short")
    return {
        "accepted": not reasons,
        "reasons": reasons,
        "rule_id": rule_id,
        "override_id": override.get("override_id"),
    }


def make_actionable_error(
    error_kind: str,
    error_code: Any,
    human_message: str,
    *,
    missing_fields: Optional[List[str]] = None,
    invalid_fields: Optional[List[Dict[str, Any]]] = None,
    minimal_example: Optional[Dict[str, Any]] = None,
    fix_command: str = "",
) -> Dict[str, Any]:
    body: Dict[str, Any] = {
        "schema": ACTIONABLE_ERROR_SCHEMA,
        "error_kind": error_kind,
        "error_code": error_code,
        "human_message": human_message,
    }
    if missing_fields:
        body["missing_fields"] = list(missing_fields)
    if invalid_fields:
        body["invalid_fields"] = list(invalid_fields)
    if minimal_example is not None:
        body["minimal_example"] = minimal_example
    if fix_command:
        body["fix_command"] = fix_command
    return body
