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

class _TaskLedgerPart3:

    def verify(self, task_id: str) -> Dict[str, Any]:
        problems: List[str] = []
        try:
            state = self._read_state(task_id)
        except TaskLedgerError as exc:
            return {'ok': False, 'task_id': task_id, 'errors': [str(exc)], 'events': 0}
        try:
            events = self._read_events(task_id)
        except TaskLedgerError as exc:
            return {'ok': False, 'task_id': task_id, 'errors': [str(exc)], 'events': 0}
        previous = GENESIS_HASH
        for (expected, event) in enumerate(events, 1):
            if event.get('seq') != expected:
                problems.append('event %d has seq %s' % (expected, event.get('seq')))
            if event.get('prev_hash') != previous:
                problems.append('event %d prev_hash does not match the previous event' % expected)
            if event.get('hash') != _event_hash(event):
                problems.append('event %d hash does not match its body' % expected)
            if event.get('task_id') != task_id:
                problems.append('event %d belongs to %s' % (expected, event.get('task_id')))
            previous = event.get('hash')
        if not events:
            problems.append('task has no events')
        elif state.get('last_event_hash') != events[-1].get('hash'):
            problems.append('state last_event_hash does not match the ledger tail')
        run_ids = [run.get('run_id') for run in state.get('runs') or []]
        if len(run_ids) != len(set(run_ids)):
            problems.append('run ids are not unique')
        attempts = [run.get('attempt') for run in state.get('runs') or []]
        if len(attempts) != len(set(attempts)):
            problems.append('run attempts are not unique')
        for checkpoint in state.get('checkpoints') or []:
            if checkpoint.get('run_id') not in run_ids:
                problems.append('checkpoint %s points to a missing run' % checkpoint.get('checkpoint_id'))
        acceptance = (state.get('acceptance') or {}).get('status')
        if state.get('status') == 'delivered' and acceptance == 'rejected':
            problems.append('a rejected acceptance cannot leave the task delivered')
        settlement = (state.get('settlement') or {}).get('status')
        if settlement == 'settled' and acceptance not in ('accepted', 'accepted_with_gap'):
            problems.append('a settled task needs an accepted delivery')
        expected_pending = any((run.get('status') in ('running', 'waiting_human') and run.get('external_effect') for run in state.get('runs') or []))
        if bool(state.get('has_pending_external_effect')) != expected_pending:
            problems.append('has_pending_external_effect does not match the runs')
        return {'ok': not problems, 'task_id': task_id, 'errors': problems, 'events': len(events)}
