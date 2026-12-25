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

class _TaskLedgerPart2:

    def finish_run(self, run_id: str, status: str, *, error: str='', metrics: Optional[Dict[str, Any]]=None, actor: str='product') -> Dict[str, Any]:
        if status not in TERMINAL_RUN_STATUSES + ('interrupted',):
            raise TaskLedgerError('run status must be succeeded, failed, cancelled or interrupted')
        with _file_lock(self.root):
            (state, run) = self._find_task_for_run(run_id)
            if run.get('status') not in ('running', 'waiting_human'):
                raise TaskTransitionError('run %s is already %s' % (run_id, run.get('status')))
            run['status'] = status
            run['finished_at'] = _now()
            if error:
                run['error'] = error
            if metrics:
                run['metrics'] = metrics
            self._append_event(state, 'run.finished', actor=actor, run_id=run_id, data={'status': status, 'error': error})
            active = [item for item in state.get('runs') or [] if item.get('status') in ('running', 'waiting_human')]
            if not active and state['status'] == 'running':
                if status == 'failed':
                    self._set_status(state, 'failed', actor=actor, reason=error or 'run failed')
                elif status == 'cancelled':
                    self._set_status(state, 'cancelled', actor=actor, reason=error or 'run cancelled')
                elif status == 'interrupted':
                    self._set_status(state, 'paused', actor=actor, reason=error or 'run interrupted')
            self._refresh_views(state)
            self._write_state(state)
            return run

    def checkpoint(self, run_id: str, step_id: str, *, data: Optional[Dict[str, Any]]=None, state_ref: str='', actor: str='product') -> Dict[str, Any]:
        if not str(step_id or '').strip():
            raise TaskLedgerError('step_id is required')
        with _file_lock(self.root):
            (state, run) = self._find_task_for_run(run_id)
            if run.get('status') not in ('running', 'waiting_human', 'interrupted'):
                raise TaskTransitionError('run %s is %s; cannot checkpoint' % (run_id, run.get('status')))
            checkpoint = {'checkpoint_id': 'cp_' + uuid.uuid4().hex[:16], 'run_id': run_id, 'step_id': str(step_id), 'created_at': _now()}
            if data is not None:
                if not isinstance(data, dict):
                    raise TaskLedgerError('checkpoint data must be an object')
                checkpoint['data'] = data
                checkpoint['state_sha256'] = _digest(data)
            if state_ref:
                checkpoint['state_ref'] = str(state_ref)
            state['checkpoints'].append(checkpoint)
            run['last_checkpoint_id'] = checkpoint['checkpoint_id']
            self._append_event(state, 'checkpoint.recorded', actor=actor, run_id=run_id, step_id=str(step_id), data={'checkpoint_id': checkpoint['checkpoint_id'], 'state_sha256': checkpoint.get('state_sha256', ''), 'state_ref': state_ref})
            self._refresh_views(state)
            self._write_state(state)
            return checkpoint

    def resume_run(self, run_id: str, *, actor: str='product') -> Dict[str, Any]:
        with _file_lock(self.root):
            (state, run) = self._find_task_for_run(run_id)
            if run.get('status') == 'running':
                checkpoint = self._last_checkpoint(state, run_id)
                if checkpoint is None:
                    raise TaskLedgerError('run %s is running but has no checkpoint' % run_id)
                return {'run': run, 'checkpoint': checkpoint}
            if run.get('status') not in ('interrupted', 'paused', 'waiting_human'):
                raise TaskTransitionError('run %s is %s; use retry for a failed run' % (run_id, run.get('status')))
            checkpoint = self._last_checkpoint(state, run_id)
            if checkpoint is None:
                raise TaskLedgerError('run %s has no checkpoint to resume from' % run_id)
            run['status'] = 'running'
            run.pop('finished_at', None)
            if state['status'] != 'running':
                self._set_status(state, 'running', actor=actor, reason='run resumed')
            self._append_event(state, 'run.resumed', actor=actor, run_id=run_id, step_id=checkpoint['step_id'], data={'checkpoint_id': checkpoint['checkpoint_id']})
            self._refresh_views(state)
            self._write_state(state)
            return {'run': run, 'checkpoint': checkpoint}

    def _last_checkpoint(self, state: Dict[str, Any], run_id: str) -> Optional[Dict[str, Any]]:
        rows = [item for item in state.get('checkpoints') or [] if item.get('run_id') == run_id]
        return rows[-1] if rows else None

    def retry_task(self, task_id: str, *, idempotency_key: str='', actor: str='host') -> Dict[str, Any]:
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state['status'] not in ('failed', 'partial'):
                raise TaskTransitionError('retry is for failed or partial tasks, not %s' % state['status'])
            previous = (state.get('runs') or [])[-1].get('run_id') if state.get('runs') else ''
            index = self._load_index()
            run_key = ''
            if idempotency_key:
                run_key = _digest({'task': task_id, 'key': idempotency_key})
                existing = (index.get('runs') or {}).get(run_key)
                if existing:
                    for run in state.get('runs') or []:
                        if run.get('run_id') == existing.get('run_id'):
                            return run
                    raise TaskLedgerError('run index points to a missing run')
            self._set_status(state, 'running', actor=actor, reason='retry requested')
            attempt = max([int(run.get('attempt') or 0) for run in state.get('runs') or []] or [0]) + 1
            run = {'run_id': 'run_' + uuid.uuid4().hex[:16], 'attempt': attempt, 'status': 'running', 'started_at': _now(), 'resume_of': previous, 'external_effect': False}
            state['runs'].append(run)
            self._append_event(state, 'task.retried', actor=actor, run_id=run['run_id'], data={'previous_run_id': previous, 'attempt': attempt})
            self._append_event(state, 'run.started', actor=actor, run_id=run['run_id'], data={'attempt': attempt, 'retry': True})
            self._refresh_views(state)
            self._write_state(state)
            if run_key:
                index.setdefault('runs', {})[run_key] = {'task_id': task_id, 'run_id': run['run_id'], 'created_at': _now()}
                self._save_index(index)
            return run

    def cancel_task(self, task_id: str, *, actor: str, reason: str='') -> Dict[str, Any]:
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state['status'] == 'cancelled':
                return state
            if state['status'] == 'delivered':
                raise TaskTransitionError('delivered task %s cannot be cancelled' % task_id)
            self._close_active_runs(state, 'cancelled', actor=actor, reason=reason)
            self._set_status(state, 'cancelled', actor=actor, reason=reason)
            self._append_event(state, 'task.cancelled', actor=actor, data={'reason': reason})
            self._write_state(state)
            return state

    def request_human(self, task_id: str, kind: str, *, reason: str, required_action: str='', blocked_reason_code: str='', actor: str='product') -> Dict[str, Any]:
        if kind not in ('input', 'review'):
            raise TaskLedgerError('kind must be input or review')
        target = 'needs_input' if kind == 'input' else 'needs_review'
        code = blocked_reason_code or ('INPUT_REQUIRED' if kind == 'input' else 'REVIEW_REQUIRED')
        if code not in BLOCKED_CODES:
            raise TaskLedgerError('unknown blocked reason code: %s' % code)
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state['status'] not in ('running', 'paused'):
                raise TaskTransitionError('cannot request %s from %s' % (kind, state['status']))
            for run in state.get('runs') or []:
                if run.get('status') == 'running':
                    run['status'] = 'waiting_human'
            self._append_event(state, 'human.requested', actor=actor, data={'kind': kind, 'reason': reason, 'required_action': required_action, 'blocked_reason_code': code})
            self._set_status(state, target, actor=actor, reason=reason, blocked_reason_code=code)
            state['next_required_action'] = required_action or state['next_required_action']
            self._write_state(state)
            return state

    def resolve_human(self, task_id: str, *, decision: str, actor: str, note: str='') -> Dict[str, Any]:
        if decision not in ('continue', 'cancel', 'rework'):
            raise TaskLedgerError('decision must be continue, cancel or rework')
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state['status'] not in ('needs_input', 'needs_review'):
                raise TaskTransitionError('task %s is not waiting for a human' % task_id)
            if decision == 'cancel':
                self._close_active_runs(state, 'cancelled', actor=actor, reason=note)
                self._set_status(state, 'cancelled', actor=actor, reason=note or 'human cancelled')
                self._append_event(state, 'human.resolved', actor=actor, data={'decision': decision, 'note': note})
                self._write_state(state)
                return state
            self._append_event(state, 'human.resolved', actor=actor, data={'decision': decision, 'note': note})
            for run in state.get('runs') or []:
                if run.get('status') == 'waiting_human':
                    run['status'] = 'running'
            self._set_status(state, 'running', actor=actor, reason=note or 'human resolved: %s' % decision)
            self._write_state(state)
            return state

    def record_acceptance(self, task_id: str, status: str, *, decided_by: str='', notes: str='') -> Dict[str, Any]:
        if status not in ACCEPTANCE_STATUSES:
            raise TaskLedgerError('acceptance status must be one of %s' % ', '.join(ACCEPTANCE_STATUSES))
        if status != 'pending' and (not str(decided_by or '').strip()):
            raise TaskLedgerError('a non-pending acceptance needs decided_by')
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state['status'] != 'delivered':
                raise TaskTransitionError('acceptance is recorded on a delivered task, not %s' % state['status'])
            state['acceptance'] = {'status': status, 'decided_by': str(decided_by or ''), 'decided_at': _now(), 'notes': str(notes or '')}
            self._append_event(state, 'acceptance.recorded', actor=decided_by or 'system', data={'status': status, 'notes': notes})
            if status == 'rejected':
                self._set_status(state, 'running', actor=decided_by or 'system', reason='delivery rejected')
            self._refresh_views(state)
            self._write_state(state)
            return state

    def record_settlement(self, task_id: str, *, amount: float, currency: str, reference: str='', actor: str='payer') -> Dict[str, Any]:
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount < 0:
            raise TaskLedgerError('amount must be a non-negative number')
        if not re.match('^[A-Z]{3}$', str(currency or '')):
            raise TaskLedgerError('currency must be a three-letter uppercase code')
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if state['status'] != 'delivered':
                raise TaskTransitionError('settlement is recorded on a delivered task')
            acceptance = (state.get('acceptance') or {}).get('status')
            if acceptance not in ('accepted', 'accepted_with_gap'):
                raise TaskTransitionError('settlement needs an accepted delivery')
            state['settlement'] = {'status': 'settled', 'amount': float(amount), 'currency': str(currency), 'settled_at': _now(), 'reference': str(reference or '')}
            self._append_event(state, 'settlement.recorded', actor=actor, data={'amount': float(amount), 'currency': str(currency), 'reference': str(reference or '')})
            self._refresh_views(state)
            self._write_state(state)
            return state

    def add_artifact(self, task_id: str, ref: str, *, actor: str='product') -> Dict[str, Any]:
        if not str(ref or '').strip():
            raise TaskLedgerError('artifact ref is required')
        with _file_lock(self.root):
            state = self._read_state(task_id)
            if ref not in state.setdefault('artifact_refs', []):
                state['artifact_refs'].append(str(ref))
                self._append_event(state, 'artifact.recorded', actor=actor, data={'ref': str(ref)})
                self._refresh_views(state)
                self._write_state(state)
            return state

    def add_note(self, task_id: str, text: str, *, actor: str='system') -> Dict[str, Any]:
        if not str(text or '').strip():
            raise TaskLedgerError('note text is required')
        with _file_lock(self.root):
            state = self._read_state(task_id)
            state.setdefault('notes', []).append(str(text))
            self._append_event(state, 'task.note', actor=actor, data={'text': str(text)})
            self._refresh_views(state)
            self._write_state(state)
            return state

    def task_result(self, task_id: str) -> Dict[str, Any]:
        state = self._read_state(task_id)
        status = state['status']
        acceptance = state.get('acceptance') or {}
        settlement = state.get('settlement') or {}
        completed = ['run:' + item['run_id'] for item in state.get('runs') or [] if item.get('status') == 'succeeded']
        completed.extend(state.get('artifact_refs') or [])
        evidence = list(dict.fromkeys(list(state.get('artifact_refs') or []) + [item.get('state_ref') for item in state.get('checkpoints') or [] if item.get('state_ref')]))
        observations: List[str] = []
        missing: List[Dict[str, Any]] = []
        actions: List[Dict[str, Any]] = []
        decision = False
        resume = 'ovo-lab task status %s' % task_id
        if status == 'created':
            result_status = 'running'
            observations.append('任务已登记，尚未开始执行。')
            actions.append({'kind': 'instruction', 'requires_user': False, 'description': '确认范围后，把任务置为 ready。'})
        elif status == 'awaiting_authorization':
            result_status = 'waiting_external'
            observations.append('任务已登记，等待授权。')
            missing.append({'code': 'AUTH_REQUIRED', 'detail': '缺少可核实的授权引用。', 'scope': 'task', 'blocking': True})
            actions.append({'kind': 'instruction', 'requires_user': True, 'description': '补齐授权后，把任务置为 ready。'})
        elif status == 'ready':
            result_status = 'running'
            observations.append('任务已就绪，等待产品开始执行。')
            actions.append({'kind': 'command', 'requires_user': False, 'command': 'ovo-lab task run-start %s' % task_id, 'description': '开始一次执行尝试。'})
        elif status == 'running':
            result_status = 'running'
            observations.append('任务正在执行。')
            actions.append({'kind': 'command', 'requires_user': False, 'command': 'ovo-lab task status %s' % task_id, 'description': '重新读取任务状态。'})
        elif status == 'needs_input':
            result_status = 'needs_decision'
            decision = True
            observations.append('任务需要用户补充输入。')
            missing.append({'code': state.get('blocked_reason_code') or 'INPUT_REQUIRED', 'detail': state.get('next_required_action') or '需要补充输入。', 'scope': 'task', 'blocking': True})
            actions.append({'kind': 'instruction', 'requires_user': True, 'description': state.get('next_required_action') or '补充输入。'})
        elif status == 'needs_review':
            result_status = 'needs_decision'
            decision = True
            observations.append('任务需要人工审查。')
            missing.append({'code': state.get('blocked_reason_code') or 'REVIEW_REQUIRED', 'detail': state.get('next_required_action') or '需要人工审查。', 'scope': 'task', 'blocking': True})
            actions.append({'kind': 'instruction', 'requires_user': True, 'description': state.get('next_required_action') or '完成审查。'})
        elif status == 'paused':
            result_status = 'waiting_external'
            interrupted = next((run for run in reversed(state.get('runs') or []) if run.get('status') == 'interrupted' and run.get('last_checkpoint_id')), None)
            observations.append('任务已暂停，可从最后一个检查点恢复。')
            missing.append({'code': 'paused', 'detail': '任务暂停。', 'scope': 'task', 'blocking': False})
            if interrupted:
                actions.append({'kind': 'command', 'requires_user': False, 'command': 'ovo-lab task resume %s' % interrupted['run_id'], 'description': '从最后一个检查点恢复。'})
            else:
                actions.append({'kind': 'instruction', 'requires_user': True, 'description': '当前没有可恢复的检查点；请检查后重建任务。'})
        elif status == 'partial':
            result_status = 'partial_result'
            observations.append('任务有部分结果，仍有未完成项。')
            actions.append({'kind': 'command', 'requires_user': False, 'command': 'ovo-lab task retry %s' % task_id, 'description': '重试未完成的部分。'})
        elif status == 'delivered':
            if acceptance.get('status') in ('accepted', 'accepted_with_gap'):
                result_status = 'completed'
                observations.append('交付物已被具名用户验收。')
                if acceptance.get('status') == 'accepted_with_gap':
                    missing.append({'code': 'accepted_with_gap', 'detail': '验收时接受了已知缺口。', 'scope': 'acceptance', 'blocking': False})
                if settlement.get('status') == 'settled':
                    observations.append('已记录结算：%s %s。' % (settlement.get('amount'), settlement.get('currency')))
                else:
                    actions.append({'kind': 'instruction', 'requires_user': True, 'description': '验收已通过，等待结算。'})
            else:
                result_status = 'needs_decision'
                decision = True
                observations.append('交付物已生成，等待具名用户验收。')
                missing.append({'code': 'acceptance_pending', 'detail': '交付物尚未验收；交付不等于业务成功。', 'scope': 'acceptance', 'blocking': True})
                actions.append({'kind': 'instruction', 'requires_user': True, 'description': '验收交付物，并记录接受、接受有缺口或拒绝。'})
        elif status == 'failed':
            result_status = 'unable_to_complete'
            observations.append('任务执行失败。')
            missing.append({'code': state.get('blocked_reason_code') or 'INTERNAL_ERROR', 'detail': state.get('next_required_action') or '执行失败。', 'scope': 'task', 'blocking': True})
            actions.append({'kind': 'command', 'requires_user': False, 'command': 'ovo-lab task retry %s' % task_id, 'description': '创建一次新的执行尝试。'})
        elif status == 'cancelled':
            result_status = 'unable_to_complete'
            observations.append('任务已取消。')
            missing.append({'code': 'cancelled', 'detail': '任务已取消。', 'scope': 'task', 'blocking': True})
            actions.append({'kind': 'instruction', 'requires_user': True, 'description': '如需继续，请创建新任务。'})
        else:
            raise TaskLedgerError('unknown task status: %s' % status)
        if not evidence:
            evidence = [state['events_ref']]
        result = {'schema': 'ovo.task-result/1', 'task_id': task_id, 'product': state['product'], 'status': result_status, 'completed': completed, 'observations': observations, 'evidence_refs': evidence, 'missing_conditions': missing, 'next_actions': actions, 'user_decision_required': decision and result_status == 'needs_decision', 'resume_ref': resume}
        errors = model.validate_document(result, 'task_result')
        if errors:
            detail = '; '.join(('%s: %s' % (item['path'], item['message']) for item in errors[:5]))
            raise TaskLedgerError('task-result projection is invalid: %s' % detail)
        return result

    def events(self, task_id: str) -> List[Dict[str, Any]]:
        self._read_state(task_id)
        return self._read_events(task_id)
