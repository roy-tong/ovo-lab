from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from ovo_acceptance import model
from ovo_acceptance.file_locks import LOCK_TIMEOUT_SECONDS, LockTimeout, atomic_write, file_lock
import types as _types

class _TaskLedgerPart1:
    """A local, append-only family task ledger."""

    def __init__(self, root: Optional[Any]=None):
        self.root = Path(root).expanduser().resolve() if root else DEFAULT_HOME
        self.tasks_dir = self.root / 'tasks'
        self.index_dir = self.root / 'index'
        self.tasks_dir.mkdir(parents=True, exist_ok=True)
        self.index_dir.mkdir(parents=True, exist_ok=True)

    def _task_dir(self, task_id: str) -> Path:
        safe = _safe_id(task_id)
        if safe != task_id:
            raise TaskNotFound('invalid task id: %s' % task_id)
        return self.tasks_dir / safe

    def _state_path(self, task_id: str) -> Path:
        return self._task_dir(task_id) / 'state.json'

    def _events_path(self, task_id: str) -> Path:
        return self._task_dir(task_id) / 'events.jsonl'

    def _index_path(self) -> Path:
        return self.index_dir / 'idempotency.json'

    def _load_index(self) -> Dict[str, Any]:
        path = self._index_path()
        if not path.is_file():
            return {'tasks': {}, 'runs': {}}
        data = _read_json(path)
        data.setdefault('tasks', {})
        data.setdefault('runs', {})
        return data

    def _save_index(self, data: Dict[str, Any]) -> None:
        _atomic_write(self._index_path(), json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + '\n')

    def _read_state(self, task_id: str) -> Dict[str, Any]:
        state = _read_json(self._state_path(task_id))
        errors = model.validate_document(state, 'task_state')
        if errors:
            detail = '; '.join(('%s: %s' % (item['path'], item['message']) for item in errors[:5]))
            raise TaskLedgerError('invalid task state %s: %s' % (task_id, detail))
        return state

    def _write_state(self, state: Dict[str, Any]) -> None:
        errors = model.validate_document(state, 'task_state')
        if errors:
            detail = '; '.join(('%s: %s' % (item['path'], item['message']) for item in errors[:5]))
            raise TaskLedgerError('refusing to write invalid task state: %s' % detail)
        _atomic_write(self._state_path(state['task_id']), json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2) + '\n')

    def _read_events(self, task_id: str) -> List[Dict[str, Any]]:
        path = self._events_path(task_id)
        if not path.is_file():
            return []
        events = []
        for (number, line) in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError as exc:
                raise TaskLedgerError('%s line %d is not JSON: %s' % (path, number, exc)) from exc
            if not isinstance(event, dict):
                raise TaskLedgerError('%s line %d is not an event object' % (path, number))
            errors = self._validate_event(event)
            if errors:
                raise TaskLedgerError('%s line %d: %s' % (path, number, '; '.join(errors)))
            events.append(event)
        return events

    def _append_event(self, state: Dict[str, Any], event_type: str, *, actor: str='system', run_id: str='', step_id: str='', data: Optional[Dict[str, Any]]=None) -> Dict[str, Any]:
        if event_type not in _EVENT_TYPES:
            raise TaskLedgerError('unknown event type: %s' % event_type)
        events = self._read_events(state['task_id'])
        previous = events[-1]['hash'] if events else GENESIS_HASH
        if state.get('last_event_hash') != previous:
            raise TaskLedgerError('event chain out of sync for %s: state says %s, ledger ends at %s' % (state['task_id'], state.get('last_event_hash'), previous))
        event = {'schema': TASK_EVENT_SCHEMA, 'event_id': 'evt_' + uuid.uuid4().hex[:20], 'seq': len(events) + 1, 'task_id': state['task_id'], 'run_id': run_id, 'step_id': step_id, 'type': event_type, 'at': _now(), 'actor': str(actor or 'system'), 'data': data or {}, 'prev_hash': previous}
        event['hash'] = _event_hash(event)
        errors = self._validate_event(event)
        if errors:
            raise TaskLedgerError('invalid event: %s' % '; '.join(errors))
        path = self._events_path(state['task_id'])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        state['last_event_hash'] = event['hash']
        return event

    def _validate_event(self, event: Dict[str, Any]) -> List[str]:
        problems = []
        if event.get('schema') != TASK_EVENT_SCHEMA:
            problems.append('schema must be %s' % TASK_EVENT_SCHEMA)
        for field in ('event_id', 'task_id', 'type', 'at', 'actor'):
            if not isinstance(event.get(field), str) or not event[field].strip():
                problems.append('%s is required' % field)
        if not isinstance(event.get('seq'), int) or isinstance(event.get('seq'), bool) or event.get('seq', 0) < 1:
            problems.append('seq must be a positive integer')
        if event.get('type') not in _EVENT_TYPES:
            problems.append('type is not registered')
        if not isinstance(event.get('data'), dict):
            problems.append('data must be an object')
        if not isinstance(event.get('prev_hash'), str) or not re.match('^sha256:[0-9a-f]{64}$', event['prev_hash']):
            problems.append('prev_hash must be sha256:<64 hex>')
        if event.get('hash') != _event_hash(event):
            problems.append('hash does not match the event body')
        return problems

    def _find_task_for_run(self, run_id: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        for path in sorted(self.tasks_dir.glob('*/state.json')):
            state = _read_json(path)
            for run in state.get('runs') or []:
                if run.get('run_id') == run_id:
                    return (state, run)
        raise TaskNotFound('unknown run: %s' % run_id)

    def _refresh_views(self, state: Dict[str, Any]) -> None:
        status = state['status']
        acceptance = state.get('acceptance') or {}
        settlement = state.get('settlement') or {}
        actor = 'none'
        action = '无待办'
        code = ''
        if status == 'created':
            (actor, action) = ('host', '确认范围后把任务置为 ready，或登记授权')
        elif status == 'awaiting_authorization':
            (actor, action, code) = ('user', '补齐授权后把任务置为 ready', 'AUTH_REQUIRED')
        elif status == 'ready':
            (actor, action) = ('product', '开始一次 run')
        elif status == 'running':
            (actor, action) = ('product', '执行任务，必要时记录 checkpoint 或请求人工介入')
        elif status == 'needs_input':
            (actor, action) = ('user', '补齐所需输入后继续执行')
            code = state.get('blocked_reason_code') or 'INPUT_REQUIRED'
        elif status == 'needs_review':
            (actor, action) = ('reviewer', '完成人工审查后继续执行')
            code = state.get('blocked_reason_code') or 'REVIEW_REQUIRED'
        elif status == 'paused':
            (actor, action) = ('product', '检查断点并 resume，或取消任务')
        elif status == 'partial':
            (actor, action) = ('product', '补齐剩余输出，或交付当前结果')
        elif status == 'delivered':
            if acceptance.get('status') in ('accepted', 'accepted_with_gap'):
                if settlement.get('status') == 'settled':
                    (actor, action) = ('none', '任务已验收并结算')
                else:
                    (actor, action) = ('payer', '记录结算')
            else:
                (actor, action, code) = ('reviewer', '验收交付物', 'REVIEW_REQUIRED')
        elif status == 'failed':
            (actor, action) = ('host', '检查失败原因后 retry，或创建新任务')
            code = state.get('blocked_reason_code') or 'INTERNAL_ERROR'
        elif status == 'cancelled':
            (actor, action) = ('none', '任务已取消')
        state['next_actor'] = actor if actor in NEXT_ACTORS else 'none'
        state['next_required_action'] = action
        state['blocked_reason_code'] = code if code in BLOCKED_CODES else ''
        state['has_pending_external_effect'] = any((run.get('status') in ('running', 'waiting_human') and run.get('external_effect') for run in state.get('runs') or []))
        state['updated_at'] = _now()

    def _set_status(self, state: Dict[str, Any], to_status: str, *, actor: str, reason: str='', blocked_reason_code: str='') -> None:
        current = state['status']
        if to_status not in LIFECYCLE:
            raise TaskTransitionError('unknown task status: %s' % to_status)
        if to_status not in ALLOWED_TRANSITIONS.get(current, set()):
            raise TaskTransitionError('cannot move task %s from %s to %s' % (state['task_id'], current, to_status))
        if to_status == 'delivered' and any((run.get('status') in ('running', 'waiting_human') for run in state.get('runs') or [])):
            raise TaskTransitionError('cannot deliver %s while a run is still active' % state['task_id'])
        state['status'] = to_status
        if blocked_reason_code:
            state['blocked_reason_code'] = blocked_reason_code
        self._refresh_views(state)
        self._append_event(state, 'task.transitioned', actor=actor, data={'from': current, 'to': to_status, 'reason': reason})

    def _close_active_runs(self, state: Dict[str, Any], target: str, *, actor: str, reason: str='') -> None:
        for run in state.get('runs') or []:
            if run.get('status') not in ('running', 'waiting_human'):
                continue
            run['status'] = target
            run['finished_at'] = _now()
            if reason:
                run['error'] = reason
            self._append_event(state, 'run.finished', actor=actor, run_id=run['run_id'], data={'status': target, 'reason': reason})

    def create_task(self, contract: Any, *, contract_ref: str='', workspace_id: str='', idempotency_key: str='', actor: str='system', initial_status: str='') -> Dict[str, Any]:
        """Create or return one task from a task-contract or delegated-task."""
        if isinstance(contract, (str, Path)):
            path = Path(contract)
            contract_ref = contract_ref or str(path)
            document = _read_json(path)
        elif isinstance(contract, dict):
            document = contract
            contract_ref = contract_ref or 'inline:' + _digest(contract)[7:23]
        else:
            raise TaskLedgerError('contract must be a path or a JSON object')
        errors = model.validate_document(document)
        if errors:
            detail = '; '.join(('%s: %s' % (item['path'], item['message']) for item in errors[:5]))
            raise TaskLedgerError('invalid task contract: %s' % detail)
        kind = model.detect_kind(document)
        if kind not in ('task', 'delegated_task'):
            raise TaskLedgerError('contract must be ovo.task-contract/1 or ovo.delegated-task/1')
        contract_hash = _digest(document)
        if kind == 'delegated_task':
            source_id = str(document['task_id'])
            product = str(document['product'])
            owner = str(document['business_owner']['id'])
            goal = str(document['goal']['definition_ref'])
            workspace = workspace_id or str(document['scope']['workspace_id'])
            key = idempotency_key or str(document['idempotency_key'])
            authorization = str(document.get('authorization_ref') or '')
            default_status = 'awaiting_authorization' if not authorization.strip() else 'created'
        else:
            source_id = str(document['contract_id'])
            product = str(document['product'])
            owner = str(document['owner'])
            goal = str(document['goal'])
            workspace = workspace_id or 'default'
            key = idempotency_key or 'auto-' + uuid.uuid4().hex[:16]
            authorization = ''
            default_status = 'created'
        if initial_status and initial_status not in LIFECYCLE:
            raise TaskLedgerError('unknown initial status: %s' % initial_status)
        initial_status = initial_status or default_status
        with _file_lock(self.root):
            index = self._load_index()
            task_key = _digest({'workspace': workspace, 'goal': goal, 'key': key})
            existing = (index.get('tasks') or {}).get(task_key)
            if existing:
                existing_id = existing.get('task_id') if isinstance(existing, dict) else existing
                state = self._read_state(existing_id)
                if state.get('contract_sha256') != contract_hash:
                    raise TaskConflict('idempotency key %r already points to a different contract' % key)
                return state
            task_id = _safe_id(source_id)
            state_path = self._state_path(task_id)
            if state_path.is_file():
                state = self._read_state(task_id)
                if state.get('contract_sha256') != contract_hash:
                    raise TaskConflict('task id %r already exists with a different contract' % task_id)
                index.setdefault('tasks', {})[task_key] = {'task_id': task_id, 'created_at': _now()}
                self._save_index(index)
                return state
            state = {'schema': TASK_STATE_SCHEMA, 'task_id': task_id, 'source_task_id': source_id, 'product': product, 'contract_ref': contract_ref, 'contract_sha256': contract_hash, 'idempotency_key': key, 'workspace_id': workspace, 'status': initial_status, 'created_at': _now(), 'updated_at': _now(), 'owner': owner, 'goal': goal, 'authorization_ref': authorization, 'product_state_ref': '', 'runs': [], 'checkpoints': [], 'events_ref': 'tasks/%s/events.jsonl' % task_id, 'last_event_hash': GENESIS_HASH, 'next_actor': 'product', 'next_required_action': '开始一次 run', 'blocked_reason_code': '', 'has_pending_external_effect': False, 'artifact_refs': [], 'acceptance': None, 'settlement': None, 'notes': []}
            self._refresh_views(state)
            self._write_state(state)
            self._append_event(state, 'task.created', actor=actor, data={'contract_ref': contract_ref, 'contract_sha256': contract_hash, 'product': product, 'status': initial_status, 'workspace_id': workspace})
            self._write_state(state)
            index.setdefault('tasks', {})[task_key] = {'task_id': task_id, 'created_at': state['created_at']}
            self._save_index(index)
            return state

    def get_task(self, task_id: str) -> Dict[str, Any]:
        return self._read_state(task_id)

    def list_tasks(self, *, product: str='', status: str='') -> List[Dict[str, Any]]:
        rows = []
        for path in sorted(self.tasks_dir.glob('*/state.json')):
            state = _read_json(path)
            if product and state.get('product') != product:
                continue
            if status and state.get('status') != status:
                continue
            rows.append({'task_id': state.get('task_id'), 'product': state.get('product'), 'status': state.get('status'), 'goal': state.get('goal'), 'owner': state.get('owner'), 'next_actor': state.get('next_actor'), 'next_required_action': state.get('next_required_action'), 'updated_at': state.get('updated_at')})
        return rows

    def transition(self, task_id: str, to_status: str, *, actor: str, reason: str='', blocked_reason_code: str='') -> Dict[str, Any]:
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if to_status == 'cancelled':
                self._close_active_runs(state, 'cancelled', actor=actor, reason=reason)
            elif to_status in ('needs_input', 'needs_review'):
                for run in state.get('runs') or []:
                    if run.get('status') == 'running':
                        run['status'] = 'waiting_human'
            elif to_status == 'paused':
                for run in state.get('runs') or []:
                    if run.get('status') == 'running':
                        run['status'] = 'interrupted'
            self._set_status(state, to_status, actor=actor, reason=reason, blocked_reason_code=blocked_reason_code)
            self._write_state(state)
            return state

    def start_run(self, task_id: str, *, idempotency_key: str='', actor: str='product', external_effect: bool=False, resume_of: str='') -> Dict[str, Any]:
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state['status'] == 'awaiting_authorization':
                raise TaskTransitionError('task %s needs authorization before a run' % task_id)
            if state['status'] in ('delivered', 'cancelled'):
                raise TaskTransitionError('task %s is %s; start a new task instead' % (task_id, state['status']))
            if state['status'] in ('needs_input', 'needs_review'):
                raise TaskTransitionError('task %s is waiting for a human; resolve it first' % task_id)
            index = self._load_index()
            run_key = ''
            if idempotency_key:
                run_key = _digest({'task': task_id, 'key': idempotency_key})
                existing = (index.get('runs') or {}).get(run_key)
                if existing:
                    if existing.get('task_id') != task_id:
                        raise TaskConflict('run idempotency key already belongs to another task')
                    for run in state.get('runs') or []:
                        if run.get('run_id') == existing.get('run_id'):
                            return run
                    raise TaskLedgerError('run index points to a missing run')
            if state['status'] != 'running':
                self._set_status(state, 'running', actor=actor, reason='run started')
            attempt = max([int(run.get('attempt') or 0) for run in state.get('runs') or []] or [0]) + 1
            run = {'run_id': 'run_' + uuid.uuid4().hex[:16], 'attempt': attempt, 'status': 'running', 'started_at': _now(), 'external_effect': bool(external_effect)}
            if resume_of:
                run['resume_of'] = resume_of
            state['runs'].append(run)
            self._append_event(state, 'run.started', actor=actor, run_id=run['run_id'], data={'attempt': attempt, 'external_effect': bool(external_effect), 'resume_of': resume_of})
            self._refresh_views(state)
            self._write_state(state)
            if run_key:
                index.setdefault('runs', {})[run_key] = {'task_id': task_id, 'run_id': run['run_id'], 'created_at': _now()}
                self._save_index(index)
            return run
