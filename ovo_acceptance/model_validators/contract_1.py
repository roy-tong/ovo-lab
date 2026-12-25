from __future__ import annotations
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from ovo_acceptance.task_state import TASK_STATE_SCHEMA, validate_task_state

def validate_task_contract(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'task')
    if doc.get('schema') != TASK_SCHEMA:
        return errors
    deliverables = doc.get('deliverables') or []
    _check_unique([str(item.get('id') or '') for item in deliverables if isinstance(item, dict)], 'deliverables.id', errors)
    for (index, item) in enumerate(deliverables):
        if not isinstance(item, dict):
            continue
        criteria = item.get('acceptance_criteria') or []
        _check_unique([str(value) for value in criteria], 'deliverables[%d].acceptance_criteria' % index, errors)
    return errors

def validate_result_receipt(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'result_receipt')
    if doc.get('schema') != RESULT_RECEIPT_SCHEMA:
        return errors
    occurred = _parse_instant(doc.get('occurred_at', ''))
    observed = _parse_instant(doc.get('observed_at', ''))
    if occurred and observed and (observed < occurred):
        errors.append(_error('TIME_ORDER', 'observed_at', 'observed_at is earlier than occurred_at'))
    if doc.get('verification_state') == 'verified_business_outcome':
        review = doc.get('human_review') or {}
        if not isinstance(review, dict) or review.get('accepted') is not True:
            errors.append(_error('BUSINESS_OUTCOME_WITHOUT_REVIEW', 'human_review.accepted', 'verified_business_outcome needs a named human acceptance; an observed receipt is not a business outcome'))
    return errors

def validate_delegated_task(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'delegated_task')
    if doc.get('schema') != DELEGATED_TASK_SCHEMA:
        return errors
    authorization = str(doc.get('authorization_ref') or '').strip()
    state = doc.get('state')
    if not authorization and state not in (None, 'draft', 'awaiting_authorization'):
        errors.append(_error('AUTH_STATE_CONFLICT', 'state', 'an empty authorization_ref keeps the task in draft or awaiting_authorization, not %r' % state))
    return errors

def validate_experiment_contract(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'experiment')
    if doc.get('schema') != EXPERIMENT_SCHEMA:
        return errors
    if doc.get('design_sha256') != experiment_design_hash(doc):
        errors.append(_error('DESIGN_FINGERPRINT_MISMATCH', 'design_sha256', 'the fingerprint must cover hypothesis, design, window and stop_conditions'))
    window = doc.get('window') if isinstance(doc.get('window'), dict) else {}
    start = _parse_instant(str(window.get('start') or ''))
    end = _parse_instant(str(window.get('end') or ''))
    if start and end and (end <= start):
        errors.append(_error('TIME_ORDER', 'window.end', 'the experiment window must end after it starts'))
    registered_at = _parse_instant(str(doc.get('registered_at') or ''))
    design = doc.get('design') if isinstance(doc.get('design'), dict) else {}
    arms = [item for item in design.get('arms') or [] if isinstance(item, dict)]
    metrics = [item for item in design.get('primary_metrics') or [] if isinstance(item, dict)]
    arm_ids = [str(item.get('arm_id') or '') for item in arms]
    metric_ids = [str(item.get('metric_id') or '') for item in metrics]
    _check_unique(arm_ids, 'design.arms.arm_id', errors)
    _check_unique(metric_ids, 'design.primary_metrics.metric_id', errors)
    arm_id_set = set(arm_ids)
    metric_id_set = set(metric_ids)
    roles = {str(item.get('role') or '') for item in arms}
    experiment_type = str(design.get('experiment_type') or '')
    if experiment_type == 'controlled_trial' and (not {'control', 'treatment'} <= roles):
        errors.append(_error('CONTROL_REQUIRED', 'design.arms', 'a controlled trial needs at least one control and one treatment arm'))
    if experiment_type == 'single_arm' and (len(arms) != 1 or roles != {'treatment'}):
        errors.append(_error('SINGLE_ARM_CONFLICT', 'design.arms', 'a single-arm experiment needs exactly one treatment arm'))
    if doc.get('external_actions') is True and (not doc.get('authorization_refs')):
        errors.append(_error('EXTERNAL_ACTION_WITHOUT_AUTHORIZATION', 'authorization_refs', 'external recruitment, distribution, spend or channel actions need an authorization ref'))
    observations = [item for item in doc.get('observations') or [] if isinstance(item, dict)]
    observation_ids = [str(item.get('observation_id') or '') for item in observations]
    _check_unique(observation_ids, 'observations.observation_id', errors)
    observation_by_id = {str(item.get('observation_id') or ''): item for item in observations}
    eligible_primary = set()
    eligible_arms = set()
    for (index, observation) in enumerate(observations):
        path = 'observations[%d]' % index
        arm_id = str(observation.get('arm_id') or '')
        metric_id = str(observation.get('metric_id') or '')
        if arm_id not in arm_id_set:
            errors.append(_error('UNKNOWN_ARM', path + '.arm_id', 'observation references an unregistered arm'))
        if metric_id not in metric_id_set:
            errors.append(_error('UNKNOWN_METRIC', path + '.metric_id', 'observation references an unregistered primary metric'))
        if observation.get('value_number') is None and (not str(observation.get('value_text') or '').strip()):
            errors.append(_error('OBSERVATION_VALUE_REQUIRED', path, 'an observation needs value_number or value_text'))
        if observation.get('eligible') is False and (not str(observation.get('exclusion_reason') or '').strip()):
            errors.append(_error('EXCLUSION_REASON_REQUIRED', path + '.exclusion_reason', 'an excluded observation must explain why it is ineligible'))
        observed_at = _parse_instant(str(observation.get('observed_at') or ''))
        if registered_at and observed_at and (observed_at < registered_at):
            errors.append(_error('OBSERVATION_BEFORE_REGISTRATION', path + '.observed_at', 'a registered experiment cannot use observations from before registration'))
        if observed_at and (start and observed_at < start or (end and observed_at > end)):
            errors.append(_error('OBSERVATION_OUTSIDE_WINDOW', path + '.observed_at', 'observation time is outside the registered experiment window'))
        if observation.get('eligible') is True and metric_id in metric_id_set:
            eligible_primary.add(str(observation.get('observation_id') or ''))
            eligible_arms.add(arm_id)
    outcome = doc.get('outcome') if isinstance(doc.get('outcome'), dict) else {}
    outcome_status = str(outcome.get('status') or '')
    causality = str(outcome.get('causality') or '')
    evidence_refs = [str(value) for value in outcome.get('evidence_refs') or []]
    _check_unique(evidence_refs, 'outcome.evidence_refs', errors)
    for ref in evidence_refs:
        if ref not in observation_by_id:
            errors.append(_error('UNKNOWN_EVIDENCE', 'outcome.evidence_refs', 'outcome references unknown observation %r' % ref))
    if outcome_status in ('supports_hypothesis', 'refutes_hypothesis'):
        if not evidence_refs or not set(evidence_refs) & eligible_primary:
            errors.append(_error('OUTCOME_WITHOUT_EVIDENCE', 'outcome.evidence_refs', 'a decisive outcome needs an eligible primary-metric observation'))
        if not str(outcome.get('evaluated_by') or '').strip() or not _parse_instant(str(outcome.get('evaluated_at') or '')):
            errors.append(_error('OUTCOME_REVIEW_REQUIRED', 'outcome', 'a decisive outcome needs a named evaluator and evaluation timestamp'))
    if outcome_status == 'not_evaluated' and causality != 'not_claimed':
        errors.append(_error('OUTCOME_CAUSALITY_CONFLICT', 'outcome.causality', 'an unevaluated outcome cannot claim association or causality'))
    if causality in ('causal_supported', 'causal_refuted'):
        comparability = design.get('comparability') if isinstance(design.get('comparability'), dict) else {}
        comparable = all((comparability.get(field) is True for field in ('same_task_set', 'same_acceptance_rubric', 'same_budget')))
        design_allowed = experiment_type == 'controlled_trial' and design.get('assignment') == 'randomized' and ({'control', 'treatment'} <= roles) and comparable and (eligible_arms >= arm_id_set)
        if not design_allowed:
            errors.append(_error('CAUSAL_DESIGN_INSUFFICIENT', 'outcome.causality', 'causal claims need randomized comparable control/treatment arms and eligible observations in every arm'))
        expected_status = 'supports_hypothesis' if causality == 'causal_supported' else 'refutes_hypothesis'
        if outcome_status != expected_status:
            errors.append(_error('CAUSAL_RESULT_MISMATCH', 'outcome.status', '%s requires outcome status %s' % (causality, expected_status)))
    return errors

def validate_task_result(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'task_result')
    if doc.get('schema') != TASK_RESULT_SCHEMA:
        return errors
    status = doc.get('status')
    decision_required = doc.get('user_decision_required') is True
    if decision_required != (status == 'needs_decision'):
        errors.append(_error('DECISION_FLAG_CONFLICT', 'user_decision_required', 'user_decision_required must be true exactly for needs_decision'))
    missing = doc.get('missing_conditions') or []
    if status == 'completed' and any((isinstance(item, dict) and item.get('blocking') is True for item in missing)):
        errors.append(_error('COMPLETED_WITH_BLOCKER', 'missing_conditions', 'a completed task cannot retain a blocking missing condition'))
    if status == 'partial_result' and (not doc.get('completed')) and (not doc.get('evidence_refs')):
        errors.append(_error('PARTIAL_WITHOUT_RESULT', 'completed', 'a partial result needs completed work or evidence references'))
    if status == 'unable_to_complete' and (not doc.get('next_actions')):
        errors.append(_error('RECOVERY_REQUIRED', 'next_actions', 'an unable-to-complete task needs an actionable recovery path'))
    return errors
