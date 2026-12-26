"""Compile the rules that actually apply to one content request.

This is deliberately a pure function: no model calls, no filesystem writes and
no product state. It follows the same shape as Growovo's effective policy:
ordered decisions, an explainable record and a SHA-256 over the inputs.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import platforms, voice
from .contracts import EFFECTIVE_CONTENT_POLICY_SCHEMA

HARD_KINDS = ("hard",)
CONSTRAINT_KINDS = ("hard", "official")


class PolicyError(ValueError):
    pass


def _canonical(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(payload: Any) -> str:
    return "sha256:" + hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def _source(rule: Dict[str, Any]) -> str:
    refs = rule.get("source_refs") or []
    return refs[0] if refs else "pack:%s" % rule["rule_id"]


def _applied(rule: Dict[str, Any]) -> Dict[str, Any]:
    return {"rule_id": rule["rule_id"], "kind": rule["kind"],
            "source": _source(rule), "value": rule.get("value") or {}}


def _topic(rule_id: str) -> str:
    parts = rule_id.split(".")
    return ".".join(parts[2:]) if len(parts) > 2 else rule_id


def _override_entry(rule: Dict[str, Any], override: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """把用户覆盖后的新值写回生效规则，而不是只留下一条 overridden 记录。"""
    value = override.get("value")
    if value is None:
        return None
    payload = value if isinstance(value, dict) else {"value": value}
    return {"rule_id": rule["rule_id"], "kind": "override",
            "source": "user_request", "value": payload}


def _business_entries(business: Dict[str, Any]) -> List[Dict[str, Any]]:
    entries = []
    for key in ("cta_required", "product_mention", "disclosure_required"):
        if key in business:
            entries.append({"rule_id": "business.%s" % key, "kind": "business_task",
                            "source": "business", "value": {"value": business[key]}})
    return entries


def _voice_entries(profile: Optional[Dict[str, Any]], register_name: str) -> List[Dict[str, Any]]:
    if not profile:
        return []
    merged: Dict[str, Any] = {}
    merged.update(voice.preferences(profile))
    merged.update(voice.register(profile, register_name))
    return [{"rule_id": "voice.%s" % key, "kind": "voice", "source": "voice_profile",
             "value": {"value": value}} for key, value in sorted(merged.items())]


def _request_overrides(request: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    raw = request.get("overrides") or {}
    out: Dict[str, Dict[str, Any]] = {}
    if not isinstance(raw, dict):
        return out
    for key, value in raw.items():
        if isinstance(value, dict):
            out[str(key)] = {"reason": str(value.get("reason") or "user_request"),
                             "value": value.get("value")}
        else:
            out[str(key)] = {"reason": "user_request", "value": value}
    return out


def _hard_conflicts(rules: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for rule in rules:
        if rule["kind"] in CONSTRAINT_KINDS:
            groups.setdefault((rule["platform"], _topic(rule["rule_id"])), []).append(rule)
    conflicts = []
    for (platform, topic), group in sorted(groups.items()):
        values = {_canonical(rule["value"]) for rule in group}
        if len(values) <= 1:
            continue
        if all(rule.get("official_limit") for rule in group):
            conflicts.append({"rule_id": group[0]["rule_id"],
                              "conflict": "%s/%s has %d incompatible official values"
                                          % (platform, topic, len(values)),
                              "needs": "owner_decision"})
            continue
        # 同一层（同为 hard 或同为 official）出现不同值也是冲突；跨层
        # 由优先级裁决，不在这里报成冲突。
        kinds = {rule["kind"] for rule in group}
        if len(kinds) == 1:
            kind = next(iter(kinds))
            conflicts.append({"rule_id": group[0]["rule_id"],
                              "conflict": "%s/%s has %d incompatible %s values"
                                          % (platform, topic, len(values), kind),
                              "needs": "owner_decision"})
    return conflicts


def compile_policy(request: Dict[str, Any], pack: Dict[str, Any], *,
                   profile: Optional[Dict[str, Any]] = None,
                   business: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if not isinstance(request, dict):
        raise PolicyError("request must be an object")
    platform = str(request.get("platform") or "")
    artifact_type = str(request.get("artifact_type") or "any")
    intent = str(request.get("intent") or "")
    if not platform:
        raise PolicyError("request.platform is required")

    selected = platforms.select(pack, platform=platform, artifact_type=artifact_type,
                                intent=intent or None, scope="content")
    overrides = _request_overrides(request)
    applied: List[Dict[str, Any]] = []
    overridden: List[Dict[str, Any]] = []
    dropped: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []
    if not intent:
        # 缺意图时被排除的意图规则要显式记账，不能静默少一批规则。
        for rule in platforms.iter_rules(pack):
            if rule["platform"] != platform or rule["scope"] != "content":
                continue
            if artifact_type and rule["artifact_type"] not in ("any", artifact_type):
                continue
            if rule.get("intent"):
                dropped.append({"rule_id": rule["rule_id"], "reason": "intent_required"})

    # When multiple editorial_default rules share (platform, topic), keep the more
    # intent-specific rule so e.g. RedNote editorial_insight (900) cleanly overrides
    # a generic default (700) without leaving competing entries in applied.
    best_default_by_topic: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for rule in selected:
        if rule["kind"] == "editorial_default":
            key = (rule["platform"], _topic(rule["rule_id"]))
            prev = best_default_by_topic.get(key)
            specificity = 1 if rule.get("intent") else 0
            prev_spec = (1 if prev.get("intent") else 0) if prev is not None else -1
            if prev is None or specificity > prev_spec:
                best_default_by_topic[key] = rule

    for rule in selected:
        rule_id = rule["rule_id"]
        override = overrides.get(rule_id) or overrides.get(_topic(rule_id))
        kind = rule["kind"]
        if kind == "editorial_default" and best_default_by_topic.get((rule["platform"], _topic(rule_id))) is not rule:
            dropped.append({"rule_id": rule_id, "reason": "superseded_by_specific_intent_default"})
            continue
        if kind == "hard":
            # 硬规则永远保留在生效集合里；用户尝试覆盖只记未决，不把
            # 安全约束从 effective policy 中删掉。
            applied.append(_applied(rule))
            if override is not None:
                unresolved.append({"rule_id": rule_id,
                                   "conflict": "user request cannot override a hard rule",
                                   "needs": "owner_decision"})
        elif kind == "official":
            if override is not None:
                if rule["overridable"]:
                    overridden.append({"rule_id": rule_id, "by": "user_request",
                                       "reason": override["reason"]})
                    entry = _override_entry(rule, override)
                    if entry is not None:
                        applied.append(entry)
                else:
                    applied.append(_applied(rule))
                    unresolved.append({"rule_id": rule_id,
                                       "conflict": "official rule is not overridable",
                                       "needs": "owner_decision"})
            else:
                applied.append(_applied(rule))
        elif kind == "editorial_default":
            if override is not None:
                overridden.append({"rule_id": rule_id, "by": "user_request",
                                   "reason": override["reason"]})
                entry = _override_entry(rule, override)
                if entry is not None:
                    applied.append(entry)
            else:
                applied.append(_applied(rule))
        elif kind == "growth_heuristic":
            if request.get("allow_growth_heuristics") is True:
                applied.append(_applied(rule))
            else:
                dropped.append({"rule_id": rule_id, "reason": "growth_heuristics_not_requested"})
        elif kind == "experimental":
            if request.get("allow_experimental") is True:
                applied.append(_applied(rule))
            else:
                dropped.append({"rule_id": rule_id, "reason": "experimental_not_requested"})
        else:
            if request.get("include_historical") is True:
                applied.append(_applied(rule))
            else:
                dropped.append({"rule_id": rule_id, "reason": "historical_not_requested"})

    business = business or {}
    business_entries = _business_entries(business)
    requirements = request.get("requirements") or {}
    marketing = requirements.get("marketing")
    cta = requirements.get("cta")
    # CTA 三态：明确要求 / 明确禁止 / 没有表达。只有明确禁止（cta=none 或
    # 明确非营销）才覆盖业务侧的 CTA 要求；没表达时保留业务要求。
    explicit_no_cta = marketing is False or cta == "none"
    for entry in business_entries:
        if entry["rule_id"] == "business.cta_required" and explicit_no_cta:
            if marketing is False and isinstance(cta, str) and cta.strip() and cta != "none":
                unresolved.append({"rule_id": entry["rule_id"],
                                   "conflict": "non-marketing request carries a CTA string",
                                   "needs": "user_decision"})
            overridden.append({
                "rule_id": entry["rule_id"], "by": "user_request",
                "reason": ("request says this is not a marketing piece"
                           if marketing is False else "user explicitly set cta to none")})
            applied.append({"rule_id": entry["rule_id"], "kind": "override",
                            "source": "user_request", "value": {"value": False}})
            continue
        applied.append(entry)

    applied.extend(_voice_entries(profile, str(request.get("register") or request.get("intent") or "default")))
    unresolved.extend(_hard_conflicts(selected))

    applied = sorted(applied, key=lambda item: item["rule_id"])
    overridden = sorted(overridden, key=lambda item: item["rule_id"])
    dropped = sorted(dropped, key=lambda item: item["rule_id"])
    unresolved = sorted(unresolved, key=lambda item: item["rule_id"])

    request_digest = _digest(request)
    body = {"request_digest": request_digest, "applied": applied,
            "overridden": overridden, "dropped": dropped, "unresolved": unresolved}
    record = {"schema": EFFECTIVE_CONTENT_POLICY_SCHEMA, **body, "digest": _digest(body)}
    errors = []
    from . import schema as schema_mod
    errors = schema_mod.validate(record, EFFECTIVE_CONTENT_POLICY_SCHEMA)
    if errors:
        raise PolicyError("compiled policy is invalid: %s" % errors)
    return record
