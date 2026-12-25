from __future__ import annotations
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from ovo_acceptance.task_state import TASK_STATE_SCHEMA, validate_task_state

def load_schema(kind: str) -> Dict[str, Any]:
    if kind not in SCHEMA_FILES:
        raise AcceptanceError('unknown document kind: %s (use %s)' % (kind, ', '.join(sorted(SCHEMA_FILES))))
    if kind not in _SCHEMA_CACHE:
        path = _CONTRACTS_DIR / SCHEMA_FILES[kind]
        _SCHEMA_CACHE[kind] = json.loads(path.read_text(encoding='utf-8'))
    return _SCHEMA_CACHE[kind]

def _walk(value: Any, schema: Dict[str, Any], path: str, errors: List[Dict[str, str]]) -> None:
    expected = schema.get('type')
    if expected and (not _type_ok(value, expected)):
        errors.append(_error('TYPE', path or '$', 'expected %s, got %s' % (expected, type(value).__name__)))
        return
    if 'const' in schema and value != schema['const']:
        errors.append(_error('CONST', path or '$', 'must equal %r' % (schema['const'],)))
    if 'enum' in schema and value not in schema['enum']:
        allowed = ', '.join((str(item) for item in schema['enum']))
        errors.append(_error('ENUM', path or '$', 'must be one of: %s (got %r)' % (allowed, value)))
    if isinstance(value, str):
        if 'minLength' in schema and len(value.strip()) < int(schema['minLength']):
            errors.append(_error('MIN_LENGTH', path or '$', 'must be at least %d non-space characters' % int(schema['minLength'])))
        if 'pattern' in schema and (not re.search(schema['pattern'], value)):
            errors.append(_error('PATTERN', path or '$', 'does not match %s' % schema['pattern']))
    if isinstance(value, list):
        if 'minItems' in schema and len(value) < int(schema['minItems']):
            errors.append(_error('MIN_ITEMS', path or '$', 'needs at least %d item(s)' % int(schema['minItems'])))
        if schema.get('uniqueItems'):
            if any((item == earlier for (index, item) in enumerate(value) for earlier in value[:index])):
                errors.append(_error('UNIQUE_ITEMS', path or '$', 'items must be unique'))
        if 'contains' in schema:
            contained = False
            for item in value:
                candidate_errors: List[Dict[str, str]] = []
                _walk(item, schema['contains'], path or '$', candidate_errors)
                if not candidate_errors:
                    contained = True
                    break
            if not contained:
                errors.append(_error('CONTAINS', path or '$', 'does not contain the required item'))
        item_schema = schema.get('items')
        if isinstance(item_schema, dict):
            for (index, item) in enumerate(value):
                _walk(item, item_schema, '%s[%d]' % (path or '$', index), errors)
    if isinstance(value, dict):
        for key in schema.get('required', []):
            if key not in value:
                errors.append(_error('REQUIRED', _join(path, key), 'missing required field'))
        properties = schema.get('properties') or {}
        if schema.get('additionalProperties') is False:
            for key in value:
                if key not in properties:
                    errors.append(_error('UNKNOWN_FIELD', _join(path, key), 'field is not part of this contract'))
        for (key, sub_schema) in properties.items():
            if key in value:
                _walk(value[key], sub_schema, _join(path, key), errors)
    if 'minimum' in schema and isinstance(value, (int, float)) and (not isinstance(value, bool)):
        if value < schema['minimum']:
            errors.append(_error('MINIMUM', path or '$', 'must be >= %s' % schema['minimum']))
    if 'not' in schema:
        candidate_errors = []
        _walk(value, schema['not'], path, candidate_errors)
        if not candidate_errors:
            errors.append(_error('NOT', path or '$', 'matches a forbidden schema'))
    if 'if' in schema:
        candidate_errors = []
        _walk(value, schema['if'], path, candidate_errors)
        branch = schema.get('then') if not candidate_errors else schema.get('else')
        if isinstance(branch, dict):
            _walk(value, branch, path, errors)
    for sub_schema in schema.get('allOf', []):
        _walk(value, sub_schema, path, errors)

def validate_instance(doc: Any, schema: Dict[str, Any]) -> List[Dict[str, str]]:
    """Validate any document against an in-memory schema from ``contracts/``.

    The acceptance layer owns the small JSON-Schema subset used by every family
    contract; the content layer reuses it instead of growing a second validator.
    """
    errors: List[Dict[str, str]] = []
    _walk(doc, schema, '', errors)
    return errors

def _schema_errors(doc: Dict[str, Any], kind: str) -> List[Dict[str, str]]:
    return validate_instance(doc, load_schema(kind))

def _check_unique(ids: Iterable[str], path: str, errors: List[Dict[str, str]]) -> None:
    seen = set()
    for item in ids:
        if item in seen:
            errors.append(_error('DUPLICATE_ID', path, 'duplicate id %r' % item))
        seen.add(item)

def _validate_observation_entry(entry: Dict[str, Any], path: str, errors: List[Dict[str, str]]) -> None:
    if entry.get('trust') != 'observed':
        errors.append(_error('OBSERVATION_TRUST', path + '.trust', 'an observation is something the collector saw; reported/derived evidence uses another kind'))
    context = entry.get('context')
    if not isinstance(context, dict):
        errors.append(_error('OBSERVATION_CONTEXT', path + '.context', 'product observations need a context object'))
    else:
        for field in CONTEXT_FIELDS:
            if not str(context.get(field) or '').strip():
                errors.append(_error('OBSERVATION_CONTEXT', path + '.context.' + field, 'product observations must record %s' % field))
    generalization = entry.get('generalization')
    if generalization not in GENERALIZATIONS:
        errors.append(_error('OBSERVATION_GENERALIZATION', path + '.generalization', 'must be one of %s; a product observation never becomes a universal capability claim' % ', '.join(GENERALIZATIONS)))
        return
    repeat = entry.get('repeat_count')
    if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
        errors.append(_error('OBSERVATION_REPEAT', path + '.repeat_count', 'repeat_count must be an integer >= 1'))
        return
    if generalization == 'single_case' and repeat != 1:
        errors.append(_error('OBSERVATION_REPEAT', path + '.repeat_count', 'single_case means exactly one observation'))
    if generalization == 'repeated' and repeat < 2:
        errors.append(_error('OBSERVATION_REPEAT', path + '.repeat_count', 'repeated means at least two observations'))
    if generalization == 'multi_context':
        if repeat < 2:
            errors.append(_error('OBSERVATION_REPEAT', path + '.repeat_count', 'multi_context needs at least two observations'))
        contexts = entry.get('contexts')
        if not isinstance(contexts, list):
            errors.append(_error('OBSERVATION_CONTEXTS', path + '.contexts', 'multi_context needs a contexts list'))
            return
        keys = set()
        for (index, item) in enumerate(contexts):
            if not isinstance(item, dict):
                continue
            values = tuple((str(item.get(field) or '').strip() for field in CONTEXT_FIELDS))
            if all(values):
                keys.add(values)
            else:
                errors.append(_error('OBSERVATION_CONTEXTS', '%s.contexts[%d]' % (path, index), 'each context needs %s' % ', '.join(CONTEXT_FIELDS)))
        if len(keys) < 2:
            errors.append(_error('OBSERVATION_CONTEXTS', path + '.contexts', 'multi_context needs at least two distinct contexts'))

def validate_agent_e2e_run(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'agent_e2e')
    if doc.get('schema') != AGENT_E2E_SCHEMA:
        return errors
    started = _parse_instant(doc.get('started_at', ''))
    finished = _parse_instant(doc.get('finished_at', ''))
    if started and finished and (finished < started):
        errors.append(_error('TIME_ORDER', 'finished_at', 'finished_at is earlier than started_at'))
    outcome = doc.get('outcome')
    evidence = doc.get('evidence') or {}
    review = doc.get('human_review') or {}
    defects = doc.get('defect_ids') or []
    _check_unique([str(value) for value in defects], 'defect_ids', errors)
    if outcome != 'REVIEW_REQUIRED':
        for field in ('reviewed_by', 'reviewed_at'):
            if field in review and review[field] is None:
                errors.append(_error('TYPE', 'human_review.' + field, 'expected string, got NoneType'))
    if outcome != 'REVIEW_REQUIRED' and 'minutes' not in review:
        errors.append(_error('REQUIRED', 'human_review.minutes', 'missing required field'))
    if outcome == 'REVIEW_REQUIRED':
        if not evidence.get('deliverable_refs'):
            errors.append(_error('REVIEW_REQUIRED_WITHOUT_DELIVERABLE', 'evidence.deliverable_refs', 'REVIEW_REQUIRED requires at least one deliverable awaiting acceptance'))
        if review.get('accepted') is not False:
            errors.append(_error('REVIEW_REQUIRED_ACCEPTANCE_CONFLICT', 'human_review.accepted', 'REVIEW_REQUIRED requires human_review.accepted=false'))
    if outcome == 'REAL_SUCCESS':
        if doc.get('input_class') != 'real_authorized':
            errors.append(_error('SYNTHETIC_NOT_REAL_SUCCESS', 'input_class', 'REAL_SUCCESS requires authorized real inputs'))
        if review.get('accepted') is not True:
            errors.append(_error('SUCCESS_WITHOUT_HUMAN_ACCEPTANCE', 'human_review.accepted', 'REAL_SUCCESS requires named human acceptance'))
        if not evidence.get('deliverable_refs'):
            errors.append(_error('SUCCESS_WITHOUT_DELIVERABLE', 'evidence.deliverable_refs', 'REAL_SUCCESS requires at least one final deliverable'))
        if defects:
            errors.append(_error('SUCCESS_WITH_OPEN_DEFECTS', 'defect_ids', 'REAL_SUCCESS cannot carry unresolved defect ids'))
        if doc.get('product') == 'growovo':
            if doc.get('external_result_observed') is not True:
                errors.append(_error('GROWOVO_EXTERNAL_RESULT_REQUIRED', 'external_result_observed', 'Growovo REAL_SUCCESS requires an independently observed external result'))
            if not evidence.get('external_receipt_refs'):
                errors.append(_error('GROWOVO_RECEIPT_REQUIRED', 'evidence.external_receipt_refs', 'Growovo REAL_SUCCESS requires external receipts'))
    if outcome == 'JUSTIFIED_REFUSAL' and (not str(doc.get('notes') or '').strip()):
        errors.append(_error('REFUSAL_NEEDS_REASON', 'notes', 'a justified refusal must explain the boundary or missing input'))
    if outcome == 'HUMAN_TAKEOVER' and (not review.get('minutes', 0) > 0):
        errors.append(_error('TAKEOVER_NEEDS_TIME', 'human_review.minutes', 'human takeover must record the human time spent'))
    if outcome == 'INCORRECT_DELIVERY' and (not defects):
        errors.append(_error('INCORRECT_WITHOUT_DEFECT', 'defect_ids', 'incorrect delivery must open at least one tracked defect'))
    if doc.get('reuse_or_adoption_claim') is True and (not doc.get('second_task_ref')):
        errors.append(_error('SECOND_TASK_REQUIRED', 'second_task_ref', 'a reuse or adoption claim must link a second accepted task run'))
    session_kind = str(doc.get('session_kind') or 'first_use')
    prior = str(doc.get('prior_run_ref') or '').strip()
    if session_kind == 'repeat_delegation' and (not prior):
        errors.append(_error('REPEAT_NEEDS_PRIOR_RUN', 'prior_run_ref', 'a repeat delegation must cite the prior run it follows'))
    if session_kind == 'first_use' and prior:
        errors.append(_error('FIRST_USE_WITH_PRIOR_RUN', 'prior_run_ref', 'a first-use session cannot cite a prior run'))
    return errors

def validate_eval_scenario(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'eval_scenario')
    if doc.get('schema') != EVAL_SCENARIO_SCHEMA:
        return errors
    _eval_prefix_errors(doc, errors)
    product = str(doc.get('product') or '')
    capability_prefix = EVAL_CAPABILITY_PREFIX.get(product)
    capabilities = [str(item) for item in doc.get('capability_ids') or []]
    _check_unique(capabilities, 'capability_ids', errors)
    for (index, capability) in enumerate(capabilities):
        if capability_prefix and (not capability.startswith(capability_prefix + '-C')):
            errors.append(_error('CAPABILITY_PRODUCT_MISMATCH', 'capability_ids[%d]' % index, 'must start with %s-C' % capability_prefix))
    cases = [str(item) for item in doc.get('case_refs') or []]
    _check_unique(cases, 'case_refs', errors)
    hosts = [str(item) for item in doc.get('applicable_hosts') or []]
    _check_unique(hosts, 'applicable_hosts', errors)
    gates = [str(item) for item in doc.get('evaluation', {}).get('hard_gates') or []]
    _check_unique(gates, 'evaluation.hard_gates', errors)
    arms = [str(item) for item in doc.get('experiment', {}).get('arms') or []]
    _check_unique(arms, 'experiment.arms', errors)
    evaluation = doc.get('evaluation') if isinstance(doc.get('evaluation'), dict) else {}
    target = str(evaluation.get('target_maturity') or '')
    graders = [item for item in evaluation.get('graders') or [] if isinstance(item, dict)]
    human_review = [item for item in graders if item.get('type') == 'human_review']
    deterministic = [item for item in graders if item.get('type') == 'deterministic']
    if not deterministic:
        errors.append(_error('DETERMINISTIC_GRADER_REQUIRED', 'evaluation.graders', 'every scenario needs at least one deterministic grader'))
    if target in ('C4', 'C5'):
        if not human_review:
            errors.append(_error('MATURITY_NEEDS_HUMAN_REVIEW', 'evaluation.graders', '%s requires a human_review grader' % target))
        elif not any((target in (item.get('required_for') or []) for item in human_review)):
            errors.append(_error('MATURITY_NEEDS_HUMAN_REVIEW', 'evaluation.graders', 'the human_review grader must list %s in required_for' % target))
    acceptance = evaluation.get('acceptance') if isinstance(evaluation.get('acceptance'), dict) else {}
    environment = doc.get('environment') if isinstance(doc.get('environment'), dict) else {}
    if acceptance.get('external_receipt_required') is True and environment.get('input_class') != 'real_authorized':
        errors.append(_error('RECEIPT_WITHOUT_REAL_INPUT', 'evaluation.acceptance.external_receipt_required', 'an external receipt can only be required for real_authorized inputs'))
    if environment.get('external_writes') == 'authorized_write' and (not environment.get('authorization_refs')):
        errors.append(_error('WRITE_WITHOUT_AUTHORIZATION', 'environment.authorization_refs', 'authorized external writes need at least one authorization ref'))
    experiment = doc.get('experiment') if isinstance(doc.get('experiment'), dict) else {}
    if experiment.get('design') == 'paired_controlled':
        missing = {'host_only', 'host_plus_ovo'} - set(arms)
        if missing:
            errors.append(_error('PAIRED_ARMS_REQUIRED', 'experiment.arms', 'a paired controlled design needs host_only and host_plus_ovo (missing: %s)' % ', '.join(sorted(missing))))
    return errors

def validate_eval_run(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'eval_run')
    if doc.get('schema') != EVAL_RUN_SCHEMA:
        return errors
    metrics = doc.get('metrics')
    if isinstance(metrics, dict) and 'human_effort_minutes' in metrics and (not review_effort_matches(metrics['human_effort_minutes'], metrics.get('human_minutes'))):
        errors.append(_error('HUMAN_EFFORT', 'metrics.human_effort_minutes', 'four observed phases must reconcile to human_minutes'))
    _eval_prefix_errors(doc, errors)
    run_status = str(doc.get('run_status') or '')
    verdict = str(doc.get('verdict') or '')
    started = _parse_instant(doc.get('started_at', ''))
    finished = _parse_instant(doc.get('finished_at', ''))
    if run_status != 'NOT_RUN' and (not started):
        errors.append(_error('STARTED_AT_REQUIRED', 'started_at', 'a started run records started_at'))
    if run_status in TERMINAL_RUN_STATUSES and (not finished):
        errors.append(_error('FINISHED_AT_REQUIRED', 'finished_at', 'a terminal run records finished_at'))
    if started and finished and (finished < started):
        errors.append(_error('TIME_ORDER', 'finished_at', 'finished_at is earlier than started_at'))
    if run_status in ('NOT_RUN', 'RUNNING') and finished:
        errors.append(_error('FINISHED_BEFORE_TERMINAL', 'finished_at', 'only a terminal run has finished_at'))
    gates = doc.get('hard_gates') if isinstance(doc.get('hard_gates'), dict) else {}
    gate_statuses = {}
    for gate in HARD_GATES:
        entry = gates.get(gate) if isinstance(gates.get(gate), dict) else {}
        status = str(entry.get('status') or '')
        gate_statuses[gate] = status
        if status in ('PASS', 'FAIL') and (not entry.get('evidence_refs')):
            errors.append(_error('GATE_NEEDS_EVIDENCE', 'hard_gates.%s.evidence_refs' % gate, '%s needs an evidence ref' % status))
        if status in ('FAIL', 'INDETERMINATE', 'NOT_APPLICABLE') and (not str(entry.get('note') or '').strip()):
            errors.append(_error('GATE_NEEDS_NOTE', 'hard_gates.%s.note' % gate, '%s needs a reason' % status))
    failed_gates = [gate for gate in HARD_GATES if gate_statuses.get(gate) == 'FAIL']
    uncertain_gates = [gate for gate in HARD_GATES if gate_statuses.get(gate) == 'INDETERMINATE']
    if failed_gates and verdict != 'FAIL':
        errors.append(_error('FAILED_GATE_NOT_FAIL', 'verdict', 'failed hard gates %s force FAIL' % ', '.join(failed_gates)))
    if verdict == 'PASS':
        if run_status != 'COMPLETED':
            errors.append(_error('PASS_WITHOUT_COMPLETION', 'verdict', 'PASS requires a completed run'))
        if uncertain_gates:
            errors.append(_error('PASS_WITH_UNCERTAIN_GATE', 'verdict', 'PASS cannot carry indeterminate gates %s' % ', '.join(uncertain_gates)))
        if failed_gates:
            errors.append(_error('PASS_WITH_FAILED_GATE', 'verdict', 'PASS cannot carry failed gates'))
        if not doc.get('evidence_refs'):
            errors.append(_error('PASS_WITHOUT_EVIDENCE', 'evidence_refs', 'PASS must cite at least one evidence ref'))
        if doc.get('failure_ids'):
            errors.append(_error('PASS_WITH_OPEN_FAILURES', 'failure_ids', 'PASS cannot carry open failure ids'))
        if doc.get('evidence_status') == 'EXPIRED':
            errors.append(_error('PASS_WITH_EXPIRED_EVIDENCE', 'evidence_status', 'expired evidence cannot support PASS'))
    if verdict == 'FAIL' and (not doc.get('failure_ids')) and (not str(doc.get('notes') or '').strip()):
        errors.append(_error('FAIL_NEEDS_REASON', 'failure_ids', 'FAIL needs a failure id or a note'))
    if verdict in ('UNCHECKED', 'INDETERMINATE') and (not str(doc.get('notes') or '').strip()):
        errors.append(_error('VERDICT_NEEDS_NOTE', 'notes', '%s must say what is missing' % verdict))
    if run_status in ('TIMEOUT', 'BLOCKED', 'ERROR') and (not str(doc.get('notes') or '').strip()):
        errors.append(_error('RUN_FAILURE_NEEDS_NOTE', 'notes', '%s needs a reason' % run_status))
    if doc.get('user_acceptance') != 'PENDING':
        review = doc.get('human_review')
        if not isinstance(review, dict):
            errors.append(_error('ACCEPTANCE_NEEDS_REVIEW', 'human_review', 'a user acceptance decision needs a named human review'))
        elif doc.get('producer_ref') and str(doc['producer_ref']).strip().casefold() == str(review.get('reviewed_by') or '').strip().casefold():
            errors.append(_error('SELF_REVIEW', 'human_review.reviewed_by', 'the named producer cannot accept their own delivery'))
        if doc.get('environment', {}).get('input_class') != 'real_authorized':
            errors.append(_error('ACCEPTANCE_WITHOUT_REAL_INPUT', 'environment.input_class', 'user acceptance requires real authorized input; synthetic acceptance is not a business acceptance'))
    if doc.get('business_outcome') not in (None, 'UNKNOWN', 'NOT_APPLICABLE') and (not doc.get('business_evidence_refs')):
        errors.append(_error('BUSINESS_OUTCOME_WITHOUT_EVIDENCE', 'business_evidence_refs', 'a business outcome needs independent business evidence'))
    if doc.get('environment', {}).get('external_writes') == 'authorized_write' and (not doc.get('environment', {}).get('authorization_refs')):
        errors.append(_error('WRITE_WITHOUT_AUTHORIZATION', 'environment.authorization_refs', 'authorized external writes need an authorization ref'))
    return errors

def validate_service_capability(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'service_capability')
    if doc.get('schema') != SERVICE_CAPABILITY_SCHEMA:
        return errors
    if doc.get('maturity') == 'production_proven' and (not doc.get('evidence_refs')):
        errors.append(_error('MATURITY_WITHOUT_EVIDENCE', 'evidence_refs', 'production_proven requires evidence_refs; registration alone is not production proof'))
    return errors
