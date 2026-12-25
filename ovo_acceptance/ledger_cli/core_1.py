from __future__ import annotations
from dataclasses import MISSING as _LAZY_DEFAULT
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

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _safe_id(value: Any) -> str:
    text = str(value or '').strip()
    if not text:
        return 'task_' + uuid.uuid4().hex[:16]
    cleaned = re.sub('[^A-Za-z0-9._:-]', '-', text)
    cleaned = re.sub('-{2,}', '-', cleaned).strip('-')
    if not cleaned or not cleaned[0].isalnum():
        cleaned = 'task-' + cleaned
    if not _SAFE_ID.match(cleaned):
        cleaned = cleaned[:80]
    if not _SAFE_ID.match(cleaned):
        cleaned = 'task_' + uuid.uuid4().hex[:16]
    return cleaned

def _atomic_write(path: Path, text: str) -> None:
    atomic_write(path, text)

def _read_json(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError as exc:
        raise TaskNotFound(str(path)) from exc
    except ValueError as exc:
        raise TaskLedgerError('%s is not valid JSON: %s' % (path, exc)) from exc
    if not isinstance(payload, dict):
        raise TaskLedgerError('%s must contain one JSON object' % path)
    return payload

def _file_lock(root: Path, timeout: float=_LAZY_DEFAULT):
    """Cross-process exclusive lock; see :mod:`ovo_acceptance.file_locks`."""
    if timeout is _LAZY_DEFAULT:
        timeout = LOCK_TIMEOUT_SECONDS
    try:
        with file_lock(root, timeout=timeout):
            yield
    except LockTimeout as exc:
        raise TaskLedgerError(str(exc)) from exc
