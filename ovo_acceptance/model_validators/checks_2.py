from __future__ import annotations
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from ovo_acceptance.task_state import TASK_STATE_SCHEMA, validate_task_state

def validate_eval_dataset(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'eval_dataset')
    if doc.get('schema') != EVAL_DATASET_SCHEMA:
        return errors
    if not _parse_instant(str(doc.get('collected_at') or '')):
        errors.append(_error('COLLECTED_AT_INVALID', 'collected_at', 'must be an ISO timestamp'))
    if doc.get('sha256') and (not HASH_RE.match(str(doc['sha256']))):
        errors.append(_error('HASH_FORMAT', 'sha256', 'must be sha256:<64 lowercase hex>'))
    count = doc.get('record_count')
    if isinstance(count, int) and (not isinstance(count, bool)) and (count >= 0):
        for field in ('by_platform', 'by_split', 'by_topic'):
            counts = doc.get(field)
            if isinstance(counts, dict) and counts:
                total = sum((value for value in counts.values() if isinstance(value, int) and (not isinstance(value, bool))))
                if total != count:
                    errors.append(_error('DATASET_COUNT_MISMATCH', field, 'the counts must sum to record_count'))
    return errors

def validate_capability_usage_v2(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    """One v2 telemetry event: closed fields, ordered clocks, declared consent."""
    errors = _schema_errors(doc, 'capability_usage_v2')
    if doc.get('schema') != CAPABILITY_USAGE_V2_SCHEMA:
        return errors
    occurred = _parse_instant(doc.get('occurred_at', ''))
    observed = _parse_instant(doc.get('observed_at', ''))
    if occurred and observed and (observed < occurred):
        errors.append(_error('TIME_ORDER', 'observed_at', 'observed_at is earlier than occurred_at'))
    event_type = str(doc.get('event_type') or '')
    scope = str((doc.get('consent') or {}).get('scope') or '')
    expected = 'outcomes' if event_type.startswith('delivery.') else 'usage'
    if scope and scope != expected:
        errors.append(_error('CONSENT_SCOPE', 'consent.scope', '%s needs scope %s, not %s' % (event_type, expected, scope)))
    for key in ('trace_id', 'span_id', 'parent_span_id'):
        value = (doc.get('identity') or {}).get(key)
        if key == 'parent_span_id' and value in (None, ''):
            continue
        if isinstance(value, str) and value and (not re.fullmatch('[0-9a-f]+', value)):
            errors.append(_error('TRACE_ID', 'identity.' + key, 'must be lowercase hexadecimal'))
    return errors

def validate_telemetry_batch(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    """A batch may not widen consent or mix products."""
    errors = _schema_errors(doc, 'telemetry_batch')
    if doc.get('schema') != TELEMETRY_BATCH_SCHEMA:
        return errors
    consent = doc.get('consent') or {}
    scopes = set(consent.get('scopes') or [])
    grant = str(consent.get('grant_ref') or '')
    product = str(doc.get('product') or '')
    for (index, event) in enumerate(doc.get('events') or []):
        prefix = 'events[%d]' % index
        if not isinstance(event, dict):
            errors.append(_error('TYPE', prefix, 'event must be an object'))
            continue
        errors.extend(_prefixed(validate_capability_usage_v2(event), prefix))
        if (event.get('product') or {}).get('name') not in (None, product):
            errors.append(_error('PRODUCT_MISMATCH', prefix + '.product.name', 'event product differs from the batch product'))
        event_consent = event.get('consent') or {}
        if event_consent.get('grant_ref') not in (None, grant):
            errors.append(_error('CONSENT_GRANT_MISMATCH', prefix + '.consent.grant_ref', 'event grant differs from the batch grant'))
        if event_consent.get('scope') not in (None, '') and event_consent['scope'] not in scopes:
            errors.append(_error('CONSENT_SCOPE_MISSING', prefix + '.consent.scope', 'batch consent does not include %r' % event_consent['scope']))
    return errors

def validate_telemetry_consent(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    """Remote upload needs an HTTPS endpoint and at least one upload scope."""
    errors = _schema_errors(doc, 'telemetry_consent')
    if doc.get('schema') != TELEMETRY_CONSENT_SCHEMA:
        return errors
    scopes = doc.get('scopes') or {}
    upload = sorted((name for (name, row) in scopes.items() if isinstance(row, dict) and row.get('state') == 'upload'))
    endpoint = doc.get('endpoint')
    if doc.get('remote_enabled') is True:
        loopback = isinstance(endpoint, str) and (endpoint.startswith('http://127.0.0.1') or endpoint.startswith('http://localhost'))
        if not (isinstance(endpoint, str) and endpoint.startswith('https://')) and (not loopback):
            errors.append(_error('ENDPOINT', 'endpoint', 'remote upload needs an https:// endpoint'))
        if not upload:
            errors.append(_error('REMOTE_WITHOUT_SCOPE', 'scopes', 'remote upload is enabled without an upload scope'))
    elif upload:
        errors.append(_error('UPLOAD_WITHOUT_REMOTE', 'scopes', 'upload scopes exist while remote_enabled is false'))
    for (name, row) in scopes.items():
        if not isinstance(row, dict):
            continue
        if row.get('state') == 'upload' and (not row.get('grant_ref')):
            errors.append(_error('GRANT_MISSING', 'scopes.%s.grant_ref' % name, 'upload scope needs a grant_ref'))
    return errors

def validate_feedback_event(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    """Feedback keeps its confirmation level and the only allowed free text."""
    errors = _schema_errors(doc, 'feedback_event')
    if doc.get('schema') != FEEDBACK_EVENT_SCHEMA:
        return errors
    comment = doc.get('comment')
    if isinstance(comment, str):
        if len(comment) > 4000:
            errors.append(_error('COMMENT_LENGTH', 'comment', 'comment must stay under 4000 characters'))
        if any((ord(char) < 32 and char not in '\n\t' for char in comment)):
            errors.append(_error('COMMENT_CONTROL_CHARS', 'comment', 'comment contains control characters'))
    if doc.get('confirmation') == 'user_confirmed' and (doc.get('consent') or {}).get('scope') != 'feedback':
        errors.append(_error('CONSENT_SCOPE', 'consent.scope', 'user feedback needs the feedback scope'))
    return errors

def validate_diagnostic_bundle(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    """A diagnostic bundle declares exclusions and never carries raw content."""
    errors = _schema_errors(doc, 'diagnostic_bundle')
    if doc.get('schema') != DIAGNOSTIC_BUNDLE_SCHEMA:
        return errors
    checks = doc.get('checks') or []
    if isinstance(checks, list) and (not checks):
        errors.append(_error('CHECKS', 'checks', 'a bundle needs at least one check'))
    return errors

def validate_partner_consent(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors = _schema_errors(doc, 'partner_consent')
    if doc.get('schema') != PARTNER_CONSENT_SCHEMA:
        return errors
    if 'feedback' in (doc.get('scopes') or []):
        errors.append(_error('FEEDBACK_NOT_ENROLLED', 'scopes', 'feedback requires a separate per-event grant'))
    return errors

def validate_document(doc: Dict[str, Any], kind: str='') -> List[Dict[str, str]]:
    resolved = kind or detect_kind(doc)
    if not resolved:
        return [_error('UNKNOWN_SCHEMA', 'schema', 'missing or unknown schema (expected one of %s)' % ', '.join(sorted(KIND_BY_SCHEMA)))]
    if resolved not in VALIDATORS:
        return [_error('UNKNOWN_KIND', 'kind', 'unknown kind %r (use %s)' % (resolved, ', '.join(sorted(VALIDATORS))))]
    return VALIDATORS[resolved](doc)

def validate_bundle(bundle: Dict[str, Any]) -> Dict[str, Any]:
    errors: List[Dict[str, str]] = []
    if bundle.get("schema") != BUNDLE_SCHEMA:
        errors.append(_error("UNKNOWN_SCHEMA", "schema",
                             "expected %s" % BUNDLE_SCHEMA))
    sections = {
        "task": bundle.get("task_contract"),
        "trace": bundle.get("execution_trace"),
        "evidence": bundle.get("evidence_ledger"),
    }
    for kind, doc in sections.items():
        if not isinstance(doc, dict):
            errors.append(_error("MISSING_SECTION", kind,
                                 "bundle section %r is missing" % kind))
        else:
            errors.extend(validate_document(doc, kind))
    acceptances = bundle.get("acceptances")
    escalations = bundle.get("escalations")
    if not isinstance(acceptances, list):
        errors.append(_error("MISSING_SECTION", "acceptances",
                             "bundle section 'acceptances' must be a list"))
        acceptances = []
    if not isinstance(escalations, list):
        escalations = []
    for index, doc in enumerate(acceptances):
        if not isinstance(doc, dict):
            errors.append(_error("TYPE", "acceptances[%d]" % index,
                                 "must be an object"))
            continue
        errors.extend(validate_document(doc, "acceptance"))
    for index, doc in enumerate(escalations):
        if not isinstance(doc, dict):
            errors.append(_error("TYPE", "escalations[%d]" % index,
                                 "must be an object"))
            continue
        errors.extend(validate_document(doc, "escalation"))

    contract = sections["task"] if isinstance(sections["task"], dict) else {}
    trace = sections["trace"] if isinstance(sections["trace"], dict) else {}
    ledger = sections["evidence"] if isinstance(sections["evidence"], dict) else {}
    contract_id = str(contract.get("contract_id") or "")
    trace_id = str(trace.get("trace_id") or "")

    if trace and contract and trace.get("contract_id") != contract_id:
        errors.append(_error("CONTRACT_MISMATCH", "execution_trace.contract_id",
                             "trace belongs to %r, not %r"
                             % (trace.get("contract_id"), contract_id)))
    if ledger and contract and ledger.get("contract_id") != contract_id:
        errors.append(_error("CONTRACT_MISMATCH", "evidence_ledger.contract_id",
                             "ledger belongs to %r, not %r"
                             % (ledger.get("contract_id"), contract_id)))

    deliverable_ids = [str(item.get("id") or "") for item in
                       (contract.get("deliverables") or [])
                       if isinstance(item, dict)]
    criteria_by_deliverable = {
        str(item.get("id") or ""): [str(value) for value in
                                    (item.get("acceptance_criteria") or [])]
        for item in (contract.get("deliverables") or [])
        if isinstance(item, dict)
    }
    evidence_ids = {str(item.get("evidence_id") or "") for item in
                    (ledger.get("entries") or []) if isinstance(item, dict)}

    _check_unique([str(item.get("acceptance_id") or "") for item in acceptances
                   if isinstance(item, dict)], "acceptances.acceptance_id", errors)
    _check_unique([str(item.get("escalation_id") or "") for item in escalations
                   if isinstance(item, dict)], "escalations.escalation_id", errors)

    by_deliverable: Dict[str, List[Dict[str, Any]]] = {key: [] for key in deliverable_ids}
    for record in acceptances:
        if not isinstance(record, dict):
            continue
        acceptance_id = str(record.get("acceptance_id") or "")
        deliverable_id = str(record.get("deliverable_id") or "")
        if record.get("contract_id") != contract_id:
            errors.append(_error("CONTRACT_MISMATCH",
                                 "acceptance[%s].contract_id" % acceptance_id,
                                 "record belongs to %r, not %r"
                                 % (record.get("contract_id"), contract_id)))
        if record.get("trace_id") != trace_id:
            errors.append(_error("TRACE_MISMATCH",
                                 "acceptance[%s].trace_id" % acceptance_id,
                                 "record cites trace %r, bundle has %r"
                                 % (record.get("trace_id"), trace_id)))
        if deliverable_id not in criteria_by_deliverable:
            errors.append(_error("UNKNOWN_DELIVERABLE",
                                 "acceptance[%s].deliverable_id" % acceptance_id,
                                 "%r is not in the task contract" % deliverable_id))
            continue
        if record.get("criterion") not in criteria_by_deliverable[deliverable_id]:
            errors.append(_error(
                "CRITERION_MISMATCH",
                "acceptance[%s].criterion" % acceptance_id,
                "criterion must quote one of the contract criteria for %r"
                % deliverable_id))
        for ref in record.get("evidence_refs") or []:
            if str(ref) not in evidence_ids:
                errors.append(_error("UNKNOWN_EVIDENCE",
                                     "acceptance[%s].evidence_refs" % acceptance_id,
                                     "evidence %r is not in the ledger" % ref))
        by_deliverable.setdefault(deliverable_id, []).append(record)

    for escalation in escalations:
        if not isinstance(escalation, dict):
            continue
        escalation_id = str(escalation.get("escalation_id") or "")
        if escalation.get("contract_id") != contract_id:
            errors.append(_error("CONTRACT_MISMATCH",
                                 "escalation[%s].contract_id" % escalation_id,
                                 "escalation belongs to %r, not %r"
                                 % (escalation.get("contract_id"), contract_id)))
        target = str(escalation.get("deliverable_id") or "")
        if target and target not in criteria_by_deliverable:
            errors.append(_error("UNKNOWN_DELIVERABLE",
                                 "escalation[%s].deliverable_id" % escalation_id,
                                 "%r is not in the task contract" % target))

    deliverable_results = []
    statuses = []
    for deliverable_id in deliverable_ids:
        records = by_deliverable.get(deliverable_id, [])
        if not records:
            errors.append(_error("NO_ACCEPTANCE", "deliverables.%s" % deliverable_id,
                                 "deliverable has no acceptance record"))
            status = "BLOCKED"
        else:
            status = _deliverable_status(records, escalations, contract_id,
                                         errors, deliverable_id)
        statuses.append(status)
        deliverable_results.append({
            "deliverable_id": deliverable_id,
            "status": status,
            "records": len(records),
            "verdicts": sorted({str(item.get("verdict") or "") for item in records}),
        })

    overall = _worst(statuses) if statuses else "BLOCKED"
    reported_verdict = {
        "FAILED": "FAIL",
        "BLOCKED": "BLOCKED",
        "ACCEPTED_WITH_GAP": "PASS_WITH_GAP",
        "ACCEPTED": "PASS",
    }[overall]
    # Validation errors always win: never report PASS / PASS_WITH_GAP when refs,
    # schema or integrity checks failed. INVALID is kept for structure state only.
    if errors and reported_verdict in ("PASS", "PASS_WITH_GAP"):
        verdict = "FAIL"
    else:
        verdict = reported_verdict
    return {
        "schema": BUNDLE_SCHEMA,
        "contract_id": contract_id,
        "verdict": verdict,
        "reported_verdict": reported_verdict,
        "structural_status": "INVALID" if errors else "VALID",
        "deliverables": deliverable_results,
        "errors": errors,
        "ok": not errors and verdict in ("PASS", "PASS_WITH_GAP"),
    }

