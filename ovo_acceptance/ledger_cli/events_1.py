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

def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)

def _digest(value: Any) -> str:
    return 'sha256:' + hashlib.sha256(_canonical(value).encode('utf-8')).hexdigest()

def _event_hash(event: Dict[str, Any]) -> str:
    body = {key: value for (key, value) in event.items() if key != 'hash'}
    return _digest(body)

def _cmd_events(args: argparse.Namespace) -> int:
    events = _ledger(args).events(args.task_id)
    lines = ['%3d  %-22s %-10s %s' % (event['seq'], event['type'], event['actor'], event['event_id']) for event in events]
    return _emit(args, {'task_id': args.task_id, 'events': events}, lines or ['no events'])

def _cmd_verify(args: argparse.Namespace) -> int:
    body = _ledger(args).verify(args.task_id)
    if getattr(args, 'json', False):
        print(json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print('OK: %s (%d events)' % (args.task_id, body['events']) if body['ok'] else 'FAIL: %s' % '; '.join(body['errors']))
    return 0 if body['ok'] else 1
