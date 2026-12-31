from __future__ import annotations
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from ovo_acceptance.task_state import TASK_STATE_SCHEMA, validate_task_state

def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {'code': code, 'path': path, 'message': message}

def load_json(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError as exc:
        raise AcceptanceError('file not found: %s' % path) from exc
    except json.JSONDecodeError as exc:
        raise AcceptanceError('%s is not valid JSON: %s' % (path, exc)) from exc
    if not isinstance(payload, dict):
        raise AcceptanceError('%s must contain one JSON object' % path)
    return payload

def detect_kind(doc: Dict[str, Any]) -> Optional[str]:
    return KIND_BY_SCHEMA.get(str(doc.get('schema') or ''))

def _join(path: str, key: str) -> str:
    return '%s.%s' % (path, key) if path else key

def _type_ok(value: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any((_type_ok(value, item) for item in expected))
    if expected == 'object':
        return isinstance(value, dict)
    if expected == 'array':
        return isinstance(value, list)
    if expected == 'string':
        return isinstance(value, str)
    if expected == 'integer':
        return isinstance(value, int) and (not isinstance(value, bool))
    if expected == 'number':
        return isinstance(value, (int, float)) and (not isinstance(value, bool))
    if expected == 'boolean':
        return isinstance(value, bool)
    if expected == 'null':
        return value is None
    return True

def _parse_instant(text: str) -> Optional[datetime]:
    if not isinstance(text, str) or not DATETIME_RE.match(text):
        return None
    if '.' in text:
        leading_digits = re.match(r'\d*', text.split('.', 1)[1]).group(0)
        if len(leading_digits) not in (3, 6):
            return None
    try:
        value = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

def _require_text(doc: Dict[str, Any], key: str, path: str, errors: List[Dict[str, str]]) -> None:
    value = doc.get(key)
    if not isinstance(value, str) or not value.strip():
        errors.append(_error('REQUIRED', _join(path, key), 'must be a non-empty string'))

def _eval_prefix_errors(doc: Dict[str, Any], errors: List[Dict[str, str]]) -> None:
    product = str(doc.get('product') or '')
    scenario_id = str(doc.get('scenario_id') or '')
    prefix = EVAL_PRODUCT_PREFIX.get(product)
    if prefix and scenario_id and (not scenario_id.startswith(prefix + '-S')):
        errors.append(_error('SCENARIO_PRODUCT_MISMATCH', 'scenario_id', '%s scenarios must start with %s-S' % (product, prefix)))

def review_effort_matches(effort: Any, minutes: Any) -> bool:
    phases = {'supervision', 'confirmation', 'rework', 'acceptance'}
    return isinstance(effort, dict) and set(effort) == phases and (type(minutes) in (int, float)) and math.isfinite(minutes) and all((type(value) in (int, float) and math.isfinite(value) and (value >= 0) for value in effort.values())) and math.isclose(sum(effort.values()), minutes, rel_tol=0, abs_tol=1e-08)

def _prefixed(errors: List[Dict[str, str]], prefix: str) -> List[Dict[str, str]]:
    return [dict(item, path=prefix + ('.' + item['path'] if item.get('path') else '')) for item in errors]

def _context_key(entry: Dict[str, Any]) -> Tuple[str, ...]:
    context = entry.get('context') or {}
    return tuple((str(context.get(field) or '').strip() for field in CONTEXT_FIELDS))

def _deliverable_status(records: List[Dict[str, Any]], escalations: List[Dict[str, Any]], contract_id: str, errors: List[Dict[str, str]], deliverable_id: str) -> str:
    verdicts = {str(record.get('verdict') or '') for record in records}
    status = 'ACCEPTED'
    has_gap = False
    blocked = False
    failed = False
    for record in records:
        verdict = str(record.get('verdict') or '')
        criterion = str(record.get('criterion') or '')
        if verdict == 'NOT_APPLICABLE':
            continue
        if verdict == 'PASS':
            continue
        escalation = _pick_escalation(escalations, record, contract_id)
        if verdict == 'FAIL':
            if escalation is None:
                errors.append(_error('FAIL_WITHOUT_ESCALATION', 'acceptance[%s]' % record.get('acceptance_id'), 'FAIL on %r has no escalation record' % criterion))
                failed = True
                continue
            expected = 'failed_criterion'
            if escalation.get('trigger') != expected:
                errors.append(_error('ESCALATION_TRIGGER', 'escalation[%s].trigger' % escalation.get('escalation_id'), 'a failed criterion needs trigger %r, got %r' % (expected, escalation.get('trigger'))))
        elif verdict == 'UNPROVEN':
            if escalation is None:
                blocked = True
                continue
            if escalation.get('trigger') not in ('unproven_evidence', 'conflicting_evidence'):
                errors.append(_error('ESCALATION_TRIGGER', 'escalation[%s].trigger' % escalation.get('escalation_id'), 'unproven evidence needs trigger unproven_evidence or conflicting_evidence, got %r' % escalation.get('trigger')))
        decision = escalation.get('decision') if escalation is not None else None
        if decision == 'accept_with_gap':
            has_gap = True
        elif decision == 'stop':
            failed = True
        else:
            blocked = True
    if failed:
        status = 'FAILED'
    elif blocked:
        status = 'BLOCKED'
    elif has_gap:
        status = 'ACCEPTED_WITH_GAP'
    elif verdicts and verdicts <= {'NOT_APPLICABLE'}:
        status = 'ACCEPTED'
    return status

def _worst(statuses: List[str]) -> str:
    order = ['FAILED', 'BLOCKED', 'ACCEPTED_WITH_GAP', 'ACCEPTED']
    for status in order:
        if status in statuses:
            return status
    return 'ACCEPTED'

def time_semantics(document: Dict[str, Any]) -> Dict[str, Any]:
    uncertain = set()

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for (key, item) in value.items():
                child = _join(path, key)
                if key.endswith('_at') and isinstance(item, str) and DATETIME_RE.match(item):
                    try:
                        parsed = datetime.fromisoformat(item.replace('Z', '+00:00'))
                    except ValueError:
                        parsed = None
                    if parsed is not None and parsed.tzinfo is None:
                        uncertain.add(child)
                walk(item, child)
        elif isinstance(value, list):
            for (index, item) in enumerate(value):
                walk(item, '%s[%d]' % (path, index) if path else '[%d]' % index)
    walk(document, '')
    return {'status': 'UNCERTAIN' if uncertain else 'EXPLICIT', 'timezone_assumed': 'UTC' if uncertain else None, 'paths': sorted(uncertain)}

def observation_scope_note(entry: Dict[str, Any]) -> str:
    """Human-readable scope line for an observation entry (used by exporters)."""
    context = entry.get('context') or {}
    return '%s / %s / %s / %s · %s x%d' % (context.get('product_version') or '?', context.get('platform') or '?', context.get('region') or '?', context.get('account_permission') or '?', entry.get('generalization') or '?', int(entry.get('repeat_count') or 0))
