"""Executable validation for the OVO shared acceptance layer.

Field-level rules live in ``contracts/*.schema.json`` (a small JSON-Schema
subset: type / enum / required / pattern / minItems / minimum / const /
allOf / if / then / else / contains / not / uniqueItems). This
module walks those schemas and adds the cross-document rules a single document
cannot check:

* every PASS cites evidence registered in the same ledger;
* product observations carry version, permission, platform and region, and one
  observation never generalises to a universal capability;
* every FAIL has an escalation with a named decision maker;
* the bundle verdict treats UNPROVEN as not-passed.

Python 3.9+ standard library only.
"""
from __future__ import annotations
from dataclasses import MISSING as _LAZY_DEFAULT

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .task_state import TASK_STATE_SCHEMA, validate_task_state

BUNDLE_SCHEMA = "ovo.acceptance-bundle/1"
TASK_SCHEMA = "ovo.task-contract/1"
TRACE_SCHEMA = "ovo.execution-trace/1"
LEDGER_SCHEMA = "ovo.evidence-ledger/1"
ACCEPTANCE_SCHEMA = "ovo.acceptance-record/1"
ESCALATION_SCHEMA = "ovo.escalation-record/1"
AGENT_E2E_SCHEMA = "ovo.agent-e2e-run/1"
RESULT_RECEIPT_SCHEMA = "ovo.result-receipt/1"
DELEGATED_TASK_SCHEMA = "ovo.delegated-task/1"
SERVICE_CAPABILITY_SCHEMA = "ovo.service-capability/1"
EXPERIMENT_SCHEMA = "ovo.experiment-contract/1"
TASK_RESULT_SCHEMA = "ovo.task-result/1"
EVAL_SCENARIO_SCHEMA = "ovo.eval-scenario/1"
EVAL_RUN_SCHEMA = "ovo.eval-run/1"
EVAL_DATASET_SCHEMA = "ovo.eval-dataset/1"
CAPABILITY_USAGE_V2_SCHEMA = "ovo.capability-usage/2"
TELEMETRY_BATCH_SCHEMA = "ovo.telemetry-batch/1"
TELEMETRY_CONSENT_SCHEMA = "ovo.telemetry-consent/1"
FEEDBACK_EVENT_SCHEMA = "ovo.feedback-event/1"
DIAGNOSTIC_BUNDLE_SCHEMA = "ovo.diagnostic-bundle/1"
PARTNER_CONSENT_SCHEMA = "ovo.partner-consent/1"

KIND_BY_SCHEMA = {
    TASK_SCHEMA: "task",
    TASK_STATE_SCHEMA: "task_state",
    TRACE_SCHEMA: "trace",
    LEDGER_SCHEMA: "evidence",
    ACCEPTANCE_SCHEMA: "acceptance",
    ESCALATION_SCHEMA: "escalation",
    AGENT_E2E_SCHEMA: "agent_e2e",
    RESULT_RECEIPT_SCHEMA: "result_receipt",
    DELEGATED_TASK_SCHEMA: "delegated_task",
    SERVICE_CAPABILITY_SCHEMA: "service_capability",
    EXPERIMENT_SCHEMA: "experiment",
    TASK_RESULT_SCHEMA: "task_result",
    EVAL_SCENARIO_SCHEMA: "eval_scenario",
    EVAL_RUN_SCHEMA: "eval_run",
    EVAL_DATASET_SCHEMA: "eval_dataset",
    CAPABILITY_USAGE_V2_SCHEMA: "capability_usage_v2",
    TELEMETRY_BATCH_SCHEMA: "telemetry_batch",
    TELEMETRY_CONSENT_SCHEMA: "telemetry_consent",
    FEEDBACK_EVENT_SCHEMA: "feedback_event",
    DIAGNOSTIC_BUNDLE_SCHEMA: "diagnostic_bundle",
    PARTNER_CONSENT_SCHEMA: "partner_consent",
}
SCHEMA_BY_KIND = {kind: schema for schema, kind in KIND_BY_SCHEMA.items()}

SCHEMA_FILES = {
    "task": "task-contract.schema.json",
    "task_state": "task-state.schema.json",
    "trace": "execution-trace.schema.json",
    "evidence": "evidence-ledger.schema.json",
    "acceptance": "acceptance-record.schema.json",
    "escalation": "escalation-record.schema.json",
    "agent_e2e": "agent-e2e-run.schema.json",
    "result_receipt": "result-receipt.schema.json",
    "delegated_task": "delegated-task.schema.json",
    "service_capability": "service-capability.schema.json",
    "experiment": "experiment-contract.schema.json",
    "task_result": "task-result.schema.json",
    "eval_scenario": "eval-scenario.schema.json",
    "eval_run": "eval-run.schema.json",
    "eval_dataset": "eval-dataset.schema.json",
    "capability_usage_v2": "capability-usage-v2.schema.json",
    "telemetry_batch": "telemetry-batch.schema.json",
    "telemetry_consent": "telemetry-consent.schema.json",
    "feedback_event": "feedback-event.schema.json",
    "diagnostic_bundle": "diagnostic-bundle.schema.json",
    "partner_consent": "partner-consent.schema.json",
}

VERDICTS = ("PASS", "FAIL", "UNPROVEN", "NOT_APPLICABLE")
DECISIONS = ("accept_with_gap", "rework", "stop", "external_review")
TRIGGERS = ("failed_criterion", "unproven_evidence", "conflicting_evidence",
            "blocked_input", "permission")
GENERALIZATIONS = ("single_case", "repeated", "multi_context")
CONTEXT_FIELDS = ("product_version", "account_permission", "platform", "region")

EVAL_PRODUCT_PREFIX = {"askovo": "A", "growovo": "G", "verovo": "V", "folovo": "F",
                       "vidovo": "D", "resovo": "RES", "adovo": "ADV", "family": "LAB"}
EVAL_CAPABILITY_PREFIX = {"askovo": "ASK", "growovo": "GRO", "verovo": "VER", "folovo": "FOL",
                          "vidovo": "VID", "resovo": "RES", "adovo": "ADV", "family": "LAB"}
MATURITY_LEVELS = ("C0", "C1", "C2", "C3", "C4", "C5")
HARD_GATES = ("H1", "H2", "H3", "H4", "H5", "H6", "H7")
EVAL_ARMS = ("host_only", "host_plus_public_prompt",
             "host_plus_ovo", "host_plus_external", "host_plus_ovo_skill", "human_professional")
RUN_STATUSES = ("NOT_RUN", "RUNNING", "COMPLETED", "TIMEOUT", "BLOCKED", "ERROR")
TERMINAL_RUN_STATUSES = ("COMPLETED", "TIMEOUT", "BLOCKED", "ERROR")
EVAL_VERDICTS = ("PASS", "FAIL", "UNCHECKED", "INDETERMINATE")
USER_ACCEPTANCE = ("ACCEPTED", "ACCEPTED_WITH_GAP", "REJECTED", "PENDING")
BUSINESS_OUTCOMES = ("ACHIEVED", "NOT_ACHIEVED", "PARTIAL", "UNKNOWN", "NOT_APPLICABLE")
EVIDENCE_STATUSES = ("CURRENT", "EXPIRED")
GATE_STATUSES = ("PASS", "FAIL", "INDETERMINATE", "NOT_APPLICABLE")

DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?$")
HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

_SOURCE_CONTRACTS_DIR = Path(__file__).resolve().parent.parent / "contracts"
_CONTRACTS_DIR = _SOURCE_CONTRACTS_DIR if _SOURCE_CONTRACTS_DIR.is_dir() else Path(__file__).resolve().parent / "contracts"
_SCHEMA_CACHE: Dict[str, Dict[str, Any]] = {}


class AcceptanceError(ValueError):
    """Raised when a document cannot be read as acceptance evidence at all."""




__all__ = [
    "BUNDLE_SCHEMA", "TASK_SCHEMA", "TASK_STATE_SCHEMA", "TRACE_SCHEMA", "LEDGER_SCHEMA",
    "ACCEPTANCE_SCHEMA", "ESCALATION_SCHEMA", "AGENT_E2E_SCHEMA",
    "RESULT_RECEIPT_SCHEMA", "DELEGATED_TASK_SCHEMA", "SERVICE_CAPABILITY_SCHEMA",
    "EXPERIMENT_SCHEMA", "EVAL_SCENARIO_SCHEMA", "EVAL_RUN_SCHEMA", "EVAL_DATASET_SCHEMA",
    "KIND_BY_SCHEMA", "SCHEMA_BY_KIND",
    "VERDICTS", "DECISIONS", "TRIGGERS", "GENERALIZATIONS", "CONTEXT_FIELDS",
    "EVAL_PRODUCT_PREFIX", "EVAL_CAPABILITY_PREFIX", "MATURITY_LEVELS",
    "HARD_GATES", "EVAL_ARMS", "RUN_STATUSES", "TERMINAL_RUN_STATUSES",
    "EVAL_VERDICTS", "USER_ACCEPTANCE", "BUSINESS_OUTCOMES", "EVIDENCE_STATUSES",
    "GATE_STATUSES",
    "AcceptanceError", "load_json", "load_schema", "detect_kind",
    "validate_task_contract", "validate_task_state", "validate_execution_trace",
    "validate_evidence_ledger", "validate_acceptance_record",
    "validate_escalation_record", "validate_agent_e2e_run",
    "validate_result_receipt", "validate_delegated_task",
    "validate_service_capability", "experiment_design_hash",
    "validate_experiment_contract", "validate_task_result",
    "validate_eval_scenario", "validate_eval_run", "validate_eval_dataset",
    "validate_document", "validate_bundle", "validate_instance",
    "observation_scope_note",
]

import types as _types
import importlib as _importlib
_part_0 = _importlib.import_module('ovo_acceptance.model_validators.checks_1')
_part_1 = _importlib.import_module('ovo_acceptance.model_validators.checks_2')
_part_2 = _importlib.import_module('ovo_acceptance.model_validators.contract_1')
_part_3 = _importlib.import_module('ovo_acceptance.model_validators.core_1')
_part_4 = _importlib.import_module('ovo_acceptance.model_validators.trace_1')
def _rebind_facade_function(value, g):
    if not isinstance(value, _types.FunctionType):
        return value
    bound = _types.FunctionType(value.__code__, g, value.__name__, value.__defaults__, value.__closure__)
    bound.__kwdefaults__ = value.__kwdefaults__
    bound.__annotations__ = dict(getattr(value, '__annotations__', {}))
    bound.__dict__.update(getattr(value, '__dict__', {}))
    return bound
_g = globals()
for _name in ['load_schema', '_walk', 'validate_instance', '_schema_errors', '_check_unique', '_validate_observation_entry', 'validate_agent_e2e_run', 'validate_eval_scenario', 'validate_eval_run', 'validate_service_capability']:
    _value = getattr(_part_0, _name, None)
    if _value is not None:
        _value = _rebind_facade_function(_value, _g)
        setattr(_part_0, _name, _value)
        _g[_name] = _value
for _name in ['validate_eval_dataset', 'validate_capability_usage_v2', 'validate_telemetry_batch', 'validate_telemetry_consent', 'validate_feedback_event', 'validate_diagnostic_bundle', 'validate_partner_consent', 'validate_document', 'validate_bundle']:
    _value = getattr(_part_1, _name, None)
    if _value is not None:
        _value = _rebind_facade_function(_value, _g)
        setattr(_part_1, _name, _value)
        _g[_name] = _value
for _name in ['validate_task_contract', 'validate_result_receipt', 'validate_delegated_task', 'validate_experiment_contract', 'validate_task_result']:
    _value = getattr(_part_2, _name, None)
    if _value is not None:
        _value = _rebind_facade_function(_value, _g)
        setattr(_part_2, _name, _value)
        _g[_name] = _value
for _name in ['_error', 'load_json', 'detect_kind', '_join', '_type_ok', '_parse_instant', '_require_text', '_eval_prefix_errors', 'review_effort_matches', '_prefixed', '_context_key', '_deliverable_status', '_worst', 'time_semantics', 'observation_scope_note']:
    _value = getattr(_part_3, _name, None)
    if _value is not None:
        _value = _rebind_facade_function(_value, _g)
        setattr(_part_3, _name, _value)
        _g[_name] = _value
for _name in ['validate_execution_trace', 'validate_evidence_ledger', 'validate_acceptance_record', 'validate_escalation_record', 'experiment_design_hash', '_matches_escalation', '_pick_escalation']:
    _value = getattr(_part_4, _name, None)
    if _value is not None:
        _value = _rebind_facade_function(_value, _g)
        setattr(_part_4, _name, _value)
        _g[_name] = _value
del _name, _value


VALIDATORS = {
    "task": validate_task_contract,
    "task_state": validate_task_state,
    "trace": validate_execution_trace,
    "evidence": validate_evidence_ledger,
    "acceptance": validate_acceptance_record,
    "escalation": validate_escalation_record,
    "agent_e2e": validate_agent_e2e_run,
    "result_receipt": validate_result_receipt,
    "delegated_task": validate_delegated_task,
    "service_capability": validate_service_capability,
    "experiment": validate_experiment_contract,
    "task_result": validate_task_result,
    "eval_scenario": validate_eval_scenario,
    "eval_run": validate_eval_run,
    "eval_dataset": validate_eval_dataset,
    "capability_usage_v2": validate_capability_usage_v2,
    "telemetry_batch": validate_telemetry_batch,
    "telemetry_consent": validate_telemetry_consent,
    "feedback_event": validate_feedback_event,
    "diagnostic_bundle": validate_diagnostic_bundle,
    "partner_consent": validate_partner_consent,
}
