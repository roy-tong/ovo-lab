"""Canonical 6-verb task interface across the five OVO products (OVO-01).

Maps the six task-level verbs (``delegate``, ``status``, ``advance``,
``review``, ``adjust``, ``stop``) onto each product's existing CLI and MCP
entrypoints without replacing any product's internal state machine.

Pure Python standard library only.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

from . import verdicts

SCHEMA = "ovo.task-interface/1"

CANONICAL_VERBS: Tuple[str, ...] = (
    "delegate",
    "status",
    "advance",
    "review",
    "adjust",
    "stop",
)

PRODUCTS: Tuple[str, ...] = (
    "askovo",
    "growovo",
    "verovo",
    "folovo",
    "vidovo",
    "resovo",
)

_VERB_REQUIREMENTS: Dict[str, Dict[str, Any]] = {
    "delegate": {
        "required_fields": ("goal",),
        "mutates_state": True,
        "summary": "Create and delegate one bounded business task.",
    },
    "status": {
        "required_fields": ("task_id",),
        "mutates_state": False,
        "summary": "Read current business progress, blockers and next step.",
    },
    "advance": {
        "required_fields": ("task_id",),
        "mutates_state": True,
        "summary": "Run or resume the next bounded execution step.",
    },
    "review": {
        "required_fields": ("task_id",),
        "mutates_state": True,
        "summary": "Inspect outputs and record human review or acceptance.",
    },
    "adjust": {
        "required_fields": ("task_id",),
        "mutates_state": True,
        "summary": "Update task constraints, preferences or operating scope.",
    },
    "stop": {
        "required_fields": ("task_id",),
        "mutates_state": True,
        "summary": "Pause or cancel the task safely without hidden side effects.",
    },
}

PRODUCT_TASK_BINDINGS: Dict[str, Dict[str, Dict[str, Any]]] = {
    "askovo": {
        "delegate": {
            "cli": "askovo do",
            "mcp": "askovo_do",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "idle->running",
            "requires_authorization": False,
            "description": "Start a product-decision research task with Askovo.",
        },
        "status": {
            "cli": "askovo decide status",
            "mcp": "askovo_decide_status",
            "action": None,
            "extra_arguments": {},
            "mutates_state": False,
            "state_transition": "read_only",
            "requires_authorization": False,
            "description": "Inspect Askovo study progress, evidence and open gates.",
        },
        "advance": {
            "cli": "askovo deliver",
            "mcp": "askovo_deliver",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "running->delivered",
            "requires_authorization": False,
            "description": "Advance study synthesis and compile the Decision Brief.",
        },
        "review": {
            "cli": "askovo audit",
            "mcp": "askovo_audit",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "delivered->reviewed",
            "requires_authorization": False,
            "description": "Audit evidence coverage and record semantic review.",
        },
        "adjust": {
            "cli": "askovo research watch create",
            "mcp": "askovo_research_watch",
            "action": "create",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->adjusted",
            "requires_authorization": False,
            "description": "Create or adjust persistent Askovo decision-review watch scope.",
        },
        "stop": {
            "cli": "askovo research watch pause",
            "mcp": "askovo_research_watch",
            "action": "pause",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->paused",
            "requires_authorization": False,
            "description": "Pause an active Askovo research watch so no further ticks run.",
        },
    },
    "growovo": {
        "delegate": {
            "cli": "mkt growth delegate",
            "mcp": "mkt_growth",
            "action": "delegate",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "idle->active",
            "requires_authorization": True,
            "description": "Delegate an authorized growth goal to Growovo.",
        },
        "status": {
            "cli": "mkt growth business",
            "mcp": "mkt_growth",
            "action": "business",
            "extra_arguments": {},
            "mutates_state": False,
            "state_transition": "read_only",
            "requires_authorization": False,
            "description": "Read Growovo business progress, receipts and reply queue.",
        },
        "advance": {
            "cli": "mkt growth advance",
            "mcp": "mkt_growth",
            "action": "advance",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->in_progress",
            "requires_authorization": True,
            "description": "Advance approved growth batch steps within quota.",
        },
        "review": {
            "cli": "mkt growth next",
            "mcp": "mkt_growth",
            "action": "next",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "in_progress->reviewed",
            "requires_authorization": False,
            "description": "Review pending drafts, replies and approval gates.",
        },
        "adjust": {
            "cli": "mkt growth strategy-adjust",
            "mcp": "mkt_growth",
            "action": "strategy-adjust",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->adjusted",
            "requires_authorization": False,
            "description": "Adjust campaign pacing, targeting or channel strategy.",
        },
        "stop": {
            "cli": "mkt growth transition --status cancelled",
            "mcp": "mkt_growth",
            "action": "transition",
            "extra_arguments": {"status": "cancelled"},
            "mutates_state": True,
            "state_transition": "active->cancelled",
            "requires_authorization": True,
            "description": "Transition an active growth action/task to cancelled/stopped state.",
        },
    },
    "verovo": {
        "delegate": {
            "cli": "verovo optimize-loop create",
            "mcp": "verovo_economics_ops",
            "action": "optimization_loop_create",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "idle->active",
            "requires_authorization": False,
            "description": "Open a billing-period optimization and verification loop.",
        },
        "status": {
            "cli": "verovo optimize-loop status",
            "mcp": "verovo_economics_ops",
            "action": "optimization_loop_status",
            "extra_arguments": {},
            "mutates_state": False,
            "state_transition": "read_only",
            "requires_authorization": False,
            "description": "Inspect period verification loop progress and evidence coverage.",
        },
        "advance": {
            "cli": "verovo recount",
            "mcp": "verovo_recount",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->recounted",
            "requires_authorization": False,
            "description": "Run reconciliation and recount on imported usage exports.",
        },
        "review": {
            "cli": "verovo review",
            "mcp": "verovo_review",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "recounted->reviewed",
            "requires_authorization": False,
            "description": "Review spend findings, signoff criteria and disputes.",
        },
        "adjust": {
            "cli": "verovo optimize",
            "mcp": "verovo_optimize",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->adjusted",
            "requires_authorization": False,
            "description": "Adjust buyer criteria, period mappings or spend actions.",
        },
        "stop": {
            "cli": "verovo optimize-loop pause",
            "mcp": "verovo_economics_ops",
            "action": "optimization_loop_pause",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->paused",
            "requires_authorization": False,
            "description": "Pause an open Verovo optimization/verification loop safely.",
        },
    },
    "folovo": {
        "delegate": {
            "cli": "folovo start",
            "mcp": "folovo_start",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "idle->drafting",
            "requires_authorization": False,
            "description": "Start a content production task from a brief or topic.",
        },
        "status": {
            "cli": "folovo status",
            "mcp": "folovo_status",
            "action": None,
            "extra_arguments": {},
            "mutates_state": False,
            "state_transition": "read_only",
            "requires_authorization": False,
            "description": "Check drafting stage, evidence coverage and review state.",
        },
        "advance": {
            "cli": "folovo next",
            "mcp": "folovo_next",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "drafting->ready",
            "requires_authorization": False,
            "description": "Advance to the next editorial or export step.",
        },
        "review": {
            "cli": "folovo review",
            "mcp": "folovo_review",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "ready->reviewed",
            "requires_authorization": False,
            "description": "Run content review and record human draft approval.",
        },
        "adjust": {
            "cli": "folovo apply",
            "mcp": "folovo_apply",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "drafting->adjusted",
            "requires_authorization": False,
            "description": "Apply editorial revisions, voice tweaks or platform packs.",
        },
        "stop": {
            "cli": "folovo watch pause",
            "mcp": "folovo_project",
            "action": "watch",
            "extra_arguments": {"watch_action": "pause"},
            "mutates_state": True,
            "state_transition": "active->paused",
            "requires_authorization": False,
            "description": "Pause an active Folovo project watch loop safely.",
        },
    },
    "vidovo": {
        "delegate": {
            "cli": "vidovo edit",
            "mcp": "submit_edit_job",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "idle->queued",
            "requires_authorization": False,
            "description": "Submit a 360/planar spatial video editing job to Vidovo.",
        },
        "status": {
            "cli": "vidovo job",
            "mcp": "get_job",
            "action": None,
            "extra_arguments": {},
            "mutates_state": False,
            "state_transition": "read_only",
            "requires_authorization": False,
            "description": "Inspect edit job state, render progress and artifacts.",
        },
        "advance": {
            "cli": "vidovo recover",
            "mcp": "recover_job",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "paused->running",
            "requires_authorization": False,
            "description": "Recover or advance a paused spatial editing job.",
        },
        "review": {
            "cli": "vidovo review-output",
            "mcp": "review_job_output",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "rendered->reviewed",
            "requires_authorization": False,
            "description": "Review candidate shots, renders and editorial acceptance.",
        },
        "adjust": {
            "cli": "vidovo preferences set",
            "mcp": "set_task_preferences",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->adjusted",
            "requires_authorization": False,
            "description": "Update framing, camera trajectory or output preferences.",
        },
        "stop": {
            "cli": "vidovo cancel",
            "mcp": "cancel_job",
            "action": None,
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "running->cancelled",
            "requires_authorization": False,
            "description": "Cancel a queued or running Vidovo editing job.",
        },
    },
    "resovo": {
        "delegate": {
            "cli": "resovo episode start",
            "mcp": "resovo_episode",
            "action": "start",
            "extra_arguments": {"intent": "advance"},
            "mutates_state": True,
            "state_transition": "idle->active",
            "requires_authorization": False,
            "description": "Open a bounded Research Episode (goal, intent, success conditions, budget) for the task.",
        },
        "status": {
            "cli": "resovo status",
            "mcp": "resovo_status",
            "action": None,
            "extra_arguments": {},
            "mutates_state": False,
            "state_transition": "read_only",
            "requires_authorization": False,
            "description": "Read research state, open issues, episode usage and gate readiness.",
        },
        "advance": {
            "cli": "resovo episode action",
            "mcp": "resovo_episode",
            "action": "action",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->advanced",
            "requires_authorization": False,
            "description": "Take the next episode-bounded action (search, experiment, receipt) within its budget.",
        },
        "review": {
            "cli": "resovo gate",
            "mcp": "resovo_gate",
            "action": None,
            "extra_arguments": {"scope": "review_ready"},
            "mutates_state": True,
            "state_transition": "advanced->reviewed",
            "requires_authorization": False,
            "description": "Evaluate the graded release gate; a gate pass is research integrity, not peer review.",
        },
        "adjust": {
            "cli": "resovo record constitution",
            "mcp": "resovo_record",
            "action": "constitution",
            "extra_arguments": {},
            "mutates_state": True,
            "state_transition": "active->adjusted",
            "requires_authorization": True,
            "description": "Update the research constitution (objectives, venue, rationale) that bounds the work.",
        },
        "stop": {
            "cli": "resovo episode finish",
            "mcp": "resovo_episode",
            "action": "finish",
            "extra_arguments": {"status": "PAUSED"},
            "mutates_state": True,
            "state_transition": "active->paused",
            "requires_authorization": False,
            "description": "Pause or close the Research Episode so no further actions are admitted.",
        },
    },
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _normalize_product(product: str) -> str:
    key = str(product or "").strip().lower()
    if key not in PRODUCT_TASK_BINDINGS:
        raise ValueError(
            "unknown product: %r (expected one of %s)"
            % (product, ", ".join(PRODUCTS))
        )
    return key


def _normalize_verb(verb: str) -> str:
    key = str(verb or "").strip().lower()
    if key not in CANONICAL_VERBS:
        raise ValueError(
            "unknown task verb: %r (expected one of %s)"
            % (verb, ", ".join(CANONICAL_VERBS))
        )
    return key


def resolve_verb(product: str, verb: str) -> Dict[str, Any]:
    """Resolve one canonical verb onto a product's CLI and MCP binding."""
    prod = _normalize_product(product)
    v = _normalize_verb(verb)
    binding = dict(PRODUCT_TASK_BINDINGS[prod][v])
    spec = _VERB_REQUIREMENTS[v]
    binding["product"] = prod
    binding["verb"] = v
    binding["required_fields"] = list(spec["required_fields"])
    return binding


def build_interface_manifest(product: Optional[str] = None) -> Dict[str, Any]:
    """Build an ``ovo.task-interface/1`` manifest for one or all products."""
    if product is not None:
        selected = (_normalize_product(product),)
    else:
        selected = PRODUCTS
    bindings: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for prod in selected:
        bindings[prod] = {
            verb: resolve_verb(prod, verb) for verb in CANONICAL_VERBS
        }
    return {
        "schema": SCHEMA,
        "canonical_verbs": list(CANONICAL_VERBS),
        "verb_specs": {
            verb: {
                "required_fields": list(spec["required_fields"]),
                "mutates_state": bool(spec["mutates_state"]),
                "summary": spec["summary"],
            }
            for verb, spec in _VERB_REQUIREMENTS.items()
        },
        "products": bindings,
    }


def validate_task_call(
    product: str,
    verb: str,
    payload: Any,
) -> Dict[str, Any]:
    """Validate a canonical task call and return a verdict via ``verdicts.aggregate``."""
    errors: List[Dict[str, str]] = []
    warnings: List[Dict[str, str]] = []

    prod = str(product or "").strip().lower()
    v = str(verb or "").strip().lower()
    if prod not in PRODUCT_TASK_BINDINGS:
        errors.append({
            "code": "UNKNOWN_PRODUCT",
            "path": "product",
            "message": "product must be one of: %s" % ", ".join(PRODUCTS),
        })
    if v not in CANONICAL_VERBS:
        errors.append({
            "code": "UNKNOWN_VERB",
            "path": "verb",
            "message": "verb must be one of: %s" % ", ".join(CANONICAL_VERBS),
        })
    if not isinstance(payload, Mapping):
        errors.append({
            "code": "INVALID_PAYLOAD",
            "path": "payload",
            "message": "payload must be a JSON object/mapping",
        })
        verdict = verdicts.to_canonical(verdicts.aggregate(errors=len(errors)))
        return {
            "ok": False,
            "verdict": verdict,
            "errors": errors,
            "warnings": warnings,
        }

    if v in _VERB_REQUIREMENTS:
        for field in _VERB_REQUIREMENTS[v]["required_fields"]:
            val = payload.get(field)
            if not isinstance(val, str) or not val.strip():
                errors.append({
                    "code": "MISSING_FIELD",
                    "path": "payload.%s" % field,
                    "message": "%s requires non-empty %s" % (v, field),
                })

    if v == "adjust":
        changes = payload.get("changes")
        prefs = payload.get("preferences")
        has_changes = isinstance(changes, Mapping) and bool(changes)
        has_prefs = isinstance(prefs, Mapping) and bool(prefs)
        if not (has_changes or has_prefs):
            errors.append({
                "code": "EMPTY_ADJUSTMENT",
                "path": "payload.changes",
                "message": "adjust requires a non-empty 'changes' or 'preferences' mapping",
            })

    if v == "review":
        decision = payload.get("decision")
        if decision is not None and str(decision).strip().lower() not in (
            "approve", "reject", "rework", "accept", "accept_with_gap", "defer",
        ):
            errors.append({
                "code": "INVALID_REVIEW_DECISION",
                "path": "payload.decision",
                "message": "review decision must be approve, reject, rework, accept, accept_with_gap or defer",
            })
        elif decision is None:
            warnings.append({
                "code": "REVIEW_READ_ONLY",
                "path": "payload.decision",
                "message": "no decision supplied; review call will inspect only",
            })

    if v == "stop" and not str(payload.get("reason") or "").strip():
        warnings.append({
            "code": "STOP_WITHOUT_REASON",
            "path": "payload.reason",
            "message": "recording a stop reason improves auditability",
        })

    raw = verdicts.aggregate(errors=len(errors), warnings=len(warnings))
    return {
        "ok": len(errors) == 0,
        "verdict": verdicts.to_canonical(raw),
        "errors": errors,
        "warnings": warnings,
    }


def normalize_task_envelope(
    product: str,
    verb: str,
    payload: Mapping[str, Any],
    *,
    actor: str = "host",
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate and wrap one task invocation into an ``ovo.task-interface/1`` envelope."""
    check = validate_task_call(product, verb, payload)
    if not check["ok"]:
        detail = "; ".join(
            "%s(%s): %s" % (err["code"], err["path"], err["message"])
            for err in check["errors"]
        )
        raise ValueError("invalid task call: %s" % detail)

    binding = resolve_verb(product, verb)
    clean_payload = dict(payload)
    payload_sha256 = _canonical_sha256(clean_payload)

    task_id = str(clean_payload.get("task_id") or "").strip()
    if not task_id:
        task_id = "task-%s-%s" % (binding["product"], payload_sha256[7:19])

    mcp_arguments = dict(clean_payload)
    if binding.get("action") is not None:
        mcp_arguments.setdefault("action", binding["action"])
    for k, v in (binding.get("extra_arguments") or {}).items():
        mcp_arguments.setdefault(k, v)
    if binding["product"] == "resovo" and binding["mcp"] == "resovo_episode":
        mcp_arguments["op"] = binding["action"]
        if binding["verb"] == "stop":
            mcp_arguments["stop_reason"] = str(
                clean_payload.get("stop_reason") or clean_payload.get("reason") or "host_requested_pause"
            )

    return {
        "schema": SCHEMA,
        "product": binding["product"],
        "verb": binding["verb"],
        "task_id": task_id,
        "actor": str(actor or "host"),
        "normalized_at": str(now or _now_iso()),
        "binding": {
            "cli": binding["cli"],
            "mcp": binding["mcp"],
            "action": binding["action"],
            "extra_arguments": dict(binding.get("extra_arguments") or {}),
            "mutates_state": binding["mutates_state"],
            "state_transition": binding.get("state_transition") or "",
            "requires_authorization": bool(binding.get("requires_authorization", False)),
        },
        "mcp_arguments": mcp_arguments,
        "payload": clean_payload,
        "payload_sha256": payload_sha256,
        "verdict": check["verdict"],
        "warnings": list(check["warnings"]),
    }


__all__ = [
    "SCHEMA",
    "CANONICAL_VERBS",
    "PRODUCTS",
    "PRODUCT_TASK_BINDINGS",
    "resolve_verb",
    "build_interface_manifest",
    "validate_task_call",
    "normalize_task_envelope",
]
