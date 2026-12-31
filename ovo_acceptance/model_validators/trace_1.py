from __future__ import annotations
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from ovo_acceptance.task_state import TASK_STATE_SCHEMA, validate_task_state

def validate_execution_trace(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'trace')
    if doc.get('schema') != TRACE_SCHEMA:
        return errors
    started = _parse_instant(doc.get('started_at', ''))
    finished = _parse_instant(doc.get('finished_at', ''))
    if started and finished and (finished < started):
        errors.append(_error('TIME_ORDER', 'finished_at', 'finished_at is earlier than started_at'))
    steps = doc.get('steps') or []
    index_by_id: Dict[str, int] = {}
    for (position, step) in enumerate(steps):
        if not isinstance(step, dict):
            continue
        step_id = str(step.get('step_id') or '')
        if step_id in index_by_id:
            errors.append(_error('DUPLICATE_ID', 'steps[%d].step_id' % position, 'duplicate step_id %r' % step_id))
        index_by_id.setdefault(step_id, position)
    for (position, step) in enumerate(steps):
        if not isinstance(step, dict):
            continue
        path = 'steps[%d]' % position
        step_started = _parse_instant(step.get('started_at', ''))
        step_ended = _parse_instant(step.get('ended_at', ''))
        if step_started and step_ended and (step_ended < step_started):
            errors.append(_error('TIME_ORDER', path + '.ended_at', 'ended_at is earlier than started_at'))
        for link in ('retry_of', 'cache_hit_of'):
            target = str(step.get(link) or '')
            if not target:
                continue
            if target not in index_by_id:
                errors.append(_error('DANGLING_LINK', path + '.' + link, 'step %r does not exist' % target))
                continue
            target_position = index_by_id[target]
            if target_position >= position:
                errors.append(_error('LINK_ORDER', path + '.' + link, 'must point to an earlier step'))
            original = steps[target_position]
            if isinstance(original, dict) and original.get('action') and (original.get('action') != step.get('action')):
                errors.append(_error('ACTION_MISMATCH', path + '.' + link, '%s must repeat the same action (%r), not %r' % (link, original.get('action'), step.get('action'))))
        if str(step.get('vendor') or '') and (not str(step.get('external_id') or '')):
            errors.append(_error('VENDOR_ID_MISSING', path + '.external_id', 'a vendor record must keep the vendor-side id for reconciliation'))
    return errors

def validate_evidence_ledger(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'evidence')
    if doc.get('schema') != LEDGER_SCHEMA:
        return errors
    entries = doc.get('entries') or []
    _check_unique([str(item.get('evidence_id') or '') for item in entries if isinstance(item, dict)], 'entries.evidence_id', errors)
    for (index, entry) in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        path = 'entries[%d]' % index
        source_hash = entry.get('source_hash')
        if isinstance(source_hash, str) and source_hash and (not HASH_RE.match(source_hash)):
            errors.append(_error('HASH_FORMAT', path + '.source_hash', 'must be sha256:<64 lowercase hex>'))
        if entry.get('kind') == 'observation':
            _validate_observation_entry(entry, path, errors)
        elif entry.get('generalization') is not None:
            _validate_observation_entry(entry, path, errors)
    return errors

def validate_acceptance_record(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'acceptance')
    if doc.get('schema') != ACCEPTANCE_SCHEMA:
        return errors
    verdict = doc.get('verdict')
    refs = doc.get('evidence_refs') or []
    if verdict == 'PASS' and (not refs):
        errors.append(_error('PASS_WITHOUT_EVIDENCE', 'evidence_refs', 'PASS must cite at least one evidence id'))
    if verdict == 'FAIL' and (not str(doc.get('notes') or '').strip()):
        errors.append(_error('FAIL_NEEDS_NOTE', 'notes', 'FAIL must say what failed'))
    if verdict == 'NOT_APPLICABLE' and (not str(doc.get('notes') or '').strip()):
        errors.append(_error('NA_NEEDS_REASON', 'notes', 'NOT_APPLICABLE must say why the criterion does not apply'))
    seen_refs: List[Any] = []
    has_duplicate = False
    if isinstance(refs, list):
        for ref in refs:
            if any(ref == prior for prior in seen_refs):
                has_duplicate = True
                break
            seen_refs.append(ref)
    if has_duplicate:
        errors.append(_error('DUPLICATE_REF', 'evidence_refs', 'evidence_refs contains duplicates'))
    return errors

def validate_escalation_record(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'escalation')
    if doc.get('schema') != ESCALATION_SCHEMA:
        return errors
    if doc.get('decision') not in DECISIONS:
        errors.append(_error('ENUM', 'decision', 'must be one of: %s' % ', '.join(DECISIONS)))
    if doc.get('decision') == 'accept_with_gap' and (not str(doc.get('next_action') or '').strip()):
        errors.append(_error('GAP_NEEDS_ACTION', 'next_action', 'accept_with_gap still needs a tracked next action'))
    return errors

def experiment_design_hash(doc: Dict[str, Any]) -> str:
    projection = {key: doc.get(key) for key in ('hypothesis', 'design', 'window', 'stop_conditions')}
    canonical = json.dumps(projection, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return 'sha256:' + hashlib.sha256(canonical.encode('utf-8')).hexdigest()

def _matches_escalation(escalation: Dict[str, Any], record: Dict[str, Any], contract_id: str) -> bool:
    if escalation.get('contract_id') != contract_id:
        return False
    target = str(escalation.get('deliverable_id') or '')
    if target and target != record.get('deliverable_id'):
        return False
    criterion = str(escalation.get('criterion') or '')
    if criterion and criterion != record.get('criterion'):
        return False
    return True

def _pick_escalation(escalations: List[Dict[str, Any]], record: Dict[str, Any], contract_id: str) -> Optional[Dict[str, Any]]:
    matches = [item for item in escalations if _matches_escalation(item, record, contract_id)]
    if not matches:
        return None
    return max(matches, key=lambda item: str(item.get('decided_at') or ''))
