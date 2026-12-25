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

def _ledger(args: argparse.Namespace) -> TaskLedger:
    return TaskLedger(args.root if getattr(args, 'root', '') else None)

def _emit(args: argparse.Namespace, body: Dict[str, Any], lines: Iterable[str]=()) -> int:
    if getattr(args, 'json', False):
        print(json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        for line in lines:
            print(line)
    return 0

def _state_lines(state: Dict[str, Any]) -> List[str]:
    return ['task %s' % state['task_id'], '  product: %s' % state['product'], '  status: %s' % state['status'], '  goal: %s' % state['goal'], '  next: %s -> %s' % (state['next_actor'], state['next_required_action']), '  runs: %d, checkpoints: %d, artifacts: %d' % (len(state.get('runs') or []), len(state.get('checkpoints') or []), len(state.get('artifact_refs') or []))]

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='ovo-lab task', description='家族任务账本：task / run / event / checkpoint / 人工介入 / 验收')
    parser.add_argument('--root', default='', help='账本目录（默认 ~/.ovo/task-ledger）')
    sub = parser.add_subparsers(dest='command', required=True)
    create = sub.add_parser('create', help='从 task-contract 或 delegated-task 创建/复用任务')
    create.add_argument('--contract', required=True, help='合同 JSON 文件')
    create.add_argument('--workspace', default='')
    create.add_argument('--idempotency-key', default='')
    create.add_argument('--actor', default='system')
    create.add_argument('--initial-status', default='', choices=[''] + list(LIFECYCLE))
    create.add_argument('--json', action='store_true')
    create.set_defaults(func=_cmd_create)
    status = sub.add_parser('status', help='读取任务状态')
    status.add_argument('task_id')
    status.add_argument('--json', action='store_true')
    status.set_defaults(func=_cmd_status)
    listing = sub.add_parser('list', help='列出任务')
    listing.add_argument('--product', default='')
    listing.add_argument('--status', default='', choices=[''] + list(LIFECYCLE))
    listing.add_argument('--json', action='store_true')
    listing.set_defaults(func=_cmd_list)
    transition = sub.add_parser('transition', help='执行一次合法状态转移')
    transition.add_argument('task_id')
    transition.add_argument('to_status', choices=list(LIFECYCLE))
    transition.add_argument('--actor', required=True)
    transition.add_argument('--reason', default='')
    transition.add_argument('--blocked-reason-code', default='', choices=list(BLOCKED_CODES))
    transition.add_argument('--json', action='store_true')
    transition.set_defaults(func=_cmd_transition)
    run_start = sub.add_parser('run-start', help='开始一次 run')
    run_start.add_argument('task_id')
    run_start.add_argument('--idempotency-key', default='')
    run_start.add_argument('--external-effect', action='store_true')
    run_start.add_argument('--resume-of', default='')
    run_start.add_argument('--actor', default='product')
    run_start.add_argument('--json', action='store_true')
    run_start.set_defaults(func=_cmd_run_start)
    run_finish = sub.add_parser('run-finish', help='结束一次 run')
    run_finish.add_argument('run_id')
    run_finish.add_argument('status', choices=['succeeded', 'failed', 'cancelled', 'interrupted'])
    run_finish.add_argument('--error', default='')
    run_finish.add_argument('--actor', default='product')
    run_finish.add_argument('--json', action='store_true')
    run_finish.set_defaults(func=_cmd_run_finish)
    checkpoint = sub.add_parser('checkpoint', help='记录一个断点')
    checkpoint.add_argument('run_id')
    checkpoint.add_argument('--step', required=True)
    checkpoint.add_argument('--data', default='', help='JSON 对象字符串')
    checkpoint.add_argument('--state-file', default='', help='从 JSON 文件读取断点数据')
    checkpoint.add_argument('--state-ref', default='')
    checkpoint.add_argument('--actor', default='product')
    checkpoint.add_argument('--json', action='store_true')
    checkpoint.set_defaults(func=_cmd_checkpoint)
    resume = sub.add_parser('resume', help='从最后一个断点恢复 run')
    resume.add_argument('run_id')
    resume.add_argument('--actor', default='product')
    resume.add_argument('--json', action='store_true')
    resume.set_defaults(func=_cmd_resume)
    retry = sub.add_parser('retry', help='为 failed/partial 任务创建新 run')
    retry.add_argument('task_id')
    retry.add_argument('--idempotency-key', default='')
    retry.add_argument('--actor', default='host')
    retry.add_argument('--json', action='store_true')
    retry.set_defaults(func=_cmd_retry)
    cancel = sub.add_parser('cancel', help='取消任务')
    cancel.add_argument('task_id')
    cancel.add_argument('--actor', required=True)
    cancel.add_argument('--reason', default='')
    cancel.add_argument('--json', action='store_true')
    cancel.set_defaults(func=_cmd_cancel)
    human = sub.add_parser('request-human', help='请求人工输入或审查')
    human.add_argument('task_id')
    human.add_argument('--kind', required=True, choices=['input', 'review'])
    human.add_argument('--reason', required=True)
    human.add_argument('--action', default='')
    human.add_argument('--blocked-reason-code', default='', choices=list(BLOCKED_CODES))
    human.add_argument('--actor', default='product')
    human.add_argument('--json', action='store_true')
    human.set_defaults(func=_cmd_request_human)
    resolve = sub.add_parser('resolve-human', help='解决人工输入或审查')
    resolve.add_argument('task_id')
    resolve.add_argument('--decision', required=True, choices=['continue', 'cancel', 'rework'])
    resolve.add_argument('--note', default='')
    resolve.add_argument('--actor', required=True)
    resolve.add_argument('--json', action='store_true')
    resolve.set_defaults(func=_cmd_resolve_human)
    accept = sub.add_parser('accept', help='记录交付验收')
    accept.add_argument('task_id')
    accept.add_argument('--decision', required=True, choices=list(ACCEPTANCE_STATUSES))
    accept.add_argument('--by', default='')
    accept.add_argument('--notes', default='')
    accept.add_argument('--json', action='store_true')
    accept.set_defaults(func=_cmd_accept)
    settle = sub.add_parser('settle', help='记录结算')
    settle.add_argument('task_id')
    settle.add_argument('--amount', required=True, type=float)
    settle.add_argument('--currency', required=True)
    settle.add_argument('--reference', default='')
    settle.add_argument('--actor', default='payer')
    settle.add_argument('--json', action='store_true')
    settle.set_defaults(func=_cmd_settle)
    result = sub.add_parser('result', help='投影为 ovo.task-result/1')
    result.add_argument('task_id')
    result.add_argument('--json', action='store_true')
    result.set_defaults(func=_cmd_result)
    events = sub.add_parser('events', help='读取任务事件账本')
    events.add_argument('task_id')
    events.add_argument('--json', action='store_true')
    events.set_defaults(func=_cmd_events)
    verify = sub.add_parser('verify', help='校验事件哈希链与状态一致性')
    verify.add_argument('task_id')
    verify.add_argument('--json', action='store_true')
    verify.set_defaults(func=_cmd_verify)
    return parser

def _cmd_create(args: argparse.Namespace) -> int:
    state = _ledger(args).create_task(args.contract, workspace_id=args.workspace, idempotency_key=args.idempotency_key, actor=args.actor, initial_status=args.initial_status)
    return _emit(args, state, _state_lines(state))

def _cmd_status(args: argparse.Namespace) -> int:
    state = _ledger(args).get_task(args.task_id)
    return _emit(args, state, _state_lines(state))

def _cmd_list(args: argparse.Namespace) -> int:
    rows = _ledger(args).list_tasks(product=args.product, status=args.status)
    lines = ['%s  %-10s %-14s %s' % (row['task_id'], row['product'], row['status'], row['goal']) for row in rows] or ['no tasks']
    return _emit(args, {'tasks': rows}, lines)

def _cmd_transition(args: argparse.Namespace) -> int:
    state = _ledger(args).transition(args.task_id, args.to_status, actor=args.actor, reason=args.reason, blocked_reason_code=args.blocked_reason_code)
    return _emit(args, state, _state_lines(state))

def _cmd_run_start(args: argparse.Namespace) -> int:
    run = _ledger(args).start_run(args.task_id, idempotency_key=args.idempotency_key, external_effect=args.external_effect, resume_of=args.resume_of, actor=args.actor)
    return _emit(args, run, ['run %s attempt %d (%s)' % (run['run_id'], run['attempt'], run['status'])])

def _cmd_run_finish(args: argparse.Namespace) -> int:
    run = _ledger(args).finish_run(args.run_id, args.status, error=args.error, actor=args.actor)
    return _emit(args, run, ['run %s -> %s' % (run['run_id'], run['status'])])

def _cmd_checkpoint(args: argparse.Namespace) -> int:
    data = None
    if args.state_file:
        data = _read_json(Path(args.state_file))
    if args.data:
        try:
            data = json.loads(args.data)
        except ValueError as exc:
            raise TaskLedgerError('--data must be a JSON object: %s' % exc) from exc
        if not isinstance(data, dict):
            raise TaskLedgerError('--data must be a JSON object')
    checkpoint = _ledger(args).checkpoint(args.run_id, args.step, data=data, state_ref=args.state_ref, actor=args.actor)
    return _emit(args, checkpoint, ['checkpoint %s at step %s' % (checkpoint['checkpoint_id'], checkpoint['step_id'])])

def _cmd_resume(args: argparse.Namespace) -> int:
    body = _ledger(args).resume_run(args.run_id, actor=args.actor)
    return _emit(args, body, ['run %s resumed from %s' % (body['run']['run_id'], body['checkpoint']['checkpoint_id'])])

def _cmd_retry(args: argparse.Namespace) -> int:
    run = _ledger(args).retry_task(args.task_id, idempotency_key=args.idempotency_key, actor=args.actor)
    return _emit(args, run, ['retry run %s attempt %d' % (run['run_id'], run['attempt'])])

def _cmd_cancel(args: argparse.Namespace) -> int:
    state = _ledger(args).cancel_task(args.task_id, actor=args.actor, reason=args.reason)
    return _emit(args, state, _state_lines(state))

def _cmd_request_human(args: argparse.Namespace) -> int:
    state = _ledger(args).request_human(args.task_id, args.kind, reason=args.reason, required_action=args.action, blocked_reason_code=args.blocked_reason_code, actor=args.actor)
    return _emit(args, state, _state_lines(state))

def _cmd_resolve_human(args: argparse.Namespace) -> int:
    state = _ledger(args).resolve_human(args.task_id, decision=args.decision, actor=args.actor, note=args.note)
    return _emit(args, state, _state_lines(state))

def _cmd_accept(args: argparse.Namespace) -> int:
    state = _ledger(args).record_acceptance(args.task_id, args.decision, decided_by=args.by, notes=args.notes)
    return _emit(args, state, _state_lines(state))

def _cmd_settle(args: argparse.Namespace) -> int:
    state = _ledger(args).record_settlement(args.task_id, amount=args.amount, currency=args.currency, reference=args.reference, actor=args.actor)
    return _emit(args, state, _state_lines(state))

def _cmd_result(args: argparse.Namespace) -> int:
    body = _ledger(args).task_result(args.task_id)
    lines = ['task %s -> %s' % (body['task_id'], body['status']), 'user_decision_required: %s' % body['user_decision_required'], 'missing: %s' % (', '.join((item['code'] for item in body['missing_conditions'])) or '-')]
    return _emit(args, body, lines)

def main(argv: Optional[List[str]]=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (TaskLedgerError, TaskNotFound, TaskConflict, TaskTransitionError) as exc:
        print('task ledger: %s' % exc, file=sys.stderr)
        return 1
