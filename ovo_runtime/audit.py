"""Session-level browser audit ledger and cross-layer trace correlation.

Clearly separates three distinct audit responsibilities:
- **Session Audit** (this module): one browser session's append-only SHA-256
  hash-chained action log, optionally persisted line-by-line with ``fsync`` to
  JSONL. Records successes, denials, timeouts, indeterminate writes, lane
  conflicts and challenge hard-stops.
- **Operation Ledger** (product-owned): durable business-operation ledger owned
  by each product (e.g. Growovo's Action Ledger, Verovo's Buyer Ledger).
- **Family Trace** (``ovo_acceptance``): cross-product task correlation records.

All three link through stable correlation IDs (``session_id``, ``task_id``,
``operation_id``, ``lease_id``, ``family_trace_id``, ``grant_id``) and optional
``event_sink`` callbacks so one in-memory object never carries every duty.
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import urlparse

from .lease import _exclusive
from .transport import BrowserRuntimeError

AUDIT_ENTRY_SCHEMA = "ovo.browser-audit-entry/1"


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def site_key(url_or_site: str) -> str:
    parsed = urlparse(str(url_or_site or ""))
    host = (parsed.hostname or str(url_or_site or "")).strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host or "unknown"


class AuditLedger:
    """Append-only SHA-256 hash chain for browser session actions.

    Pass ``path`` to persist every entry to a JSONL file (``fsync`` per entry).
    Pass ``event_sink`` to forward immutable copies to a product Operation
    Ledger or Family Trace bridge without coupling transport to business state.
    """

    def __init__(
        self,
        path: Optional[str] = None,
        *,
        family_trace_id: str = "",
        event_sink: Optional[Callable[[Dict[str, Any]], None]] = None,
        async_sink: bool = False,
    ) -> None:
        self._entries: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self.path = str(path) if path else ""
        self.session_id = uuid.uuid4().hex
        self.family_trace_id = str(family_trace_id or "")
        self.event_sink = event_sink
        self.async_sink = bool(async_sink)
        self.sink_errors: int = 0
        self._sink_queue: Optional[queue.Queue] = None
        if self.event_sink is not None and self.async_sink:
            self._start_async_sink()
        if self.path:
            resolved = os.path.abspath(os.path.expanduser(self.path))
            if os.path.isfile(resolved):
                try:
                    with open(resolved, "r", encoding="utf-8") as stream:
                        for line in stream:
                            if line.strip():
                                self._entries.append(json.loads(line))
                except (OSError, json.JSONDecodeError) as exc:
                    raise BrowserRuntimeError(
                        "persisted audit ledger is unreadable: %s" % exc) from exc

    def _start_async_sink(self) -> None:
        q: queue.Queue = queue.Queue(maxsize=1024)
        self._sink_queue = q

        def _worker() -> None:
            while True:
                item = q.get()
                if item is None:
                    q.task_done()
                    break
                try:
                    if self.event_sink is not None:
                        self.event_sink(item)
                except Exception:  # noqa: BLE001 - sink failure must never break execution
                    self.sink_errors += 1
                finally:
                    q.task_done()

        thread = threading.Thread(
            target=_worker,
            name="ovo-audit-sink",
            daemon=True,
        )
        thread.start()

    def _dispatch_sink(self, payload: Dict[str, Any]) -> None:
        if self.event_sink is None:
            return
        copy = dict(payload)
        if self.async_sink:
            if self._sink_queue is None:
                self._start_async_sink()
            try:
                assert self._sink_queue is not None
                self._sink_queue.put_nowait(copy)
            except queue.Full:
                self.sink_errors += 1
            return
        try:
            self.event_sink(copy)
        except Exception:  # noqa: BLE001 - sink failure must never break execution
            self.sink_errors += 1

    @staticmethod
    def _read_disk_tail(resolved: str) -> tuple[int, str]:
        """Read the latest (seq, entry_hash) from a persisted JSONL audit file."""
        if not os.path.isfile(resolved):
            return 0, "genesis"
        last_line = ""
        count = 0
        with open(resolved, "r", encoding="utf-8") as stream:
            for line in stream:
                stripped = line.strip()
                if stripped:
                    last_line = stripped
                    count += 1
        if not last_line:
            return 0, "genesis"
        try:
            last_entry = json.loads(last_line)
        except json.JSONDecodeError as exc:
            raise BrowserRuntimeError(
                "persisted audit ledger tail is unreadable: %s" % exc) from exc
        seq = int(last_entry.get("seq") or count)
        prev_hash = str(last_entry.get("entry_hash") or "genesis")
        return seq, prev_hash

    @property
    def entries(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._entries)

    @property
    def is_persistent(self) -> bool:
        return bool(self.path)

    def _build_entry(
        self,
        *,
        seq: int,
        prev_hash: str,
        product: str,
        scope: str,
        site: str,
        action: str,
        status: str,
        target: str = "",
        detail: str = "",
        grant_id: str = "",
        task_id: str = "",
        operation_id: str = "",
        lease_id: str = "",
        family_trace_id: str = "",
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "schema": AUDIT_ENTRY_SCHEMA,
            "seq": seq,
            "at": _now_iso(),
            "session_id": self.session_id,
            "task_id": str(task_id),
            "product": str(product),
            "scope": str(scope),
            "grant_id": str(grant_id),
            "site": site_key(site),
            "action": str(action),
            "status": str(status),
            "target": str(target),
            "detail": str(detail),
            "prev_hash": prev_hash,
        }
        trace = str(family_trace_id or self.family_trace_id or "")
        if trace:
            payload["family_trace_id"] = trace
        if operation_id:
            payload["operation_id"] = str(operation_id)
        if lease_id:
            payload["lease_id"] = str(lease_id)
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        payload["entry_hash"] = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return payload

    def append(
        self,
        *,
        product: str,
        scope: str,
        site: str,
        action: str,
        status: str,
        target: str = "",
        detail: str = "",
        grant_id: str = "",
        task_id: str = "",
        operation_id: str = "",
        lease_id: str = "",
        family_trace_id: str = "",
    ) -> Dict[str, Any]:
        with self._lock:
            if self.path:
                resolved = os.path.abspath(os.path.expanduser(self.path))
                directory = os.path.dirname(resolved)
                if directory:
                    os.makedirs(directory, exist_ok=True)
                lock_path = Path(resolved + ".lock")
                with _exclusive(lock_path):
                    last_seq, prev_hash = self._read_disk_tail(resolved)
                    payload = self._build_entry(
                        seq=last_seq + 1,
                        prev_hash=prev_hash,
                        product=product,
                        scope=scope,
                        site=site,
                        action=action,
                        status=status,
                        target=target,
                        detail=detail,
                        grant_id=grant_id,
                        task_id=task_id,
                        operation_id=operation_id,
                        lease_id=lease_id,
                        family_trace_id=family_trace_id,
                    )
                    self._persist_unlocked(resolved, payload)
                self._entries.append(payload)
            else:
                prev_hash = self._entries[-1]["entry_hash"] if self._entries else "genesis"
                payload = self._build_entry(
                    seq=len(self._entries) + 1,
                    prev_hash=prev_hash,
                    product=product,
                    scope=scope,
                    site=site,
                    action=action,
                    status=status,
                    target=target,
                    detail=detail,
                    grant_id=grant_id,
                    task_id=task_id,
                    operation_id=operation_id,
                    lease_id=lease_id,
                    family_trace_id=family_trace_id,
                )
                self._entries.append(payload)
        self._dispatch_sink(payload)
        return dict(payload)

    @staticmethod
    def _persist_unlocked(resolved: str, entry: Dict[str, Any]) -> None:
        with open(resolved, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def _persist(self, entry: Dict[str, Any]) -> None:
        resolved = os.path.abspath(os.path.expanduser(self.path))
        directory = os.path.dirname(resolved)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with _exclusive(Path(resolved + ".lock")):
            self._persist_unlocked(resolved, entry)

    def verify(self) -> bool:
        if self.path and os.path.isfile(os.path.abspath(os.path.expanduser(self.path))):
            return self.verify_file(self.path)
        with self._lock:
            return self._verify_entries(self._entries)

    def correlation_summary(self) -> Dict[str, Any]:
        """Return stable IDs linking this session audit to operation/family layers."""
        return {
            "audit_layer": "session_audit",
            "persistent": self.is_persistent,
            "path": self.path,
            "session_id": self.session_id,
            "family_trace_id": self.family_trace_id,
            "entry_count": len(self._entries),
            "last_hash": self._entries[-1]["entry_hash"] if self._entries else "genesis",
        }

    @staticmethod
    def _verify_entries(entries: Sequence[Dict[str, Any]]) -> bool:
        expected_prev = "genesis"
        for index, entry in enumerate(entries, 1):
            if entry.get("seq") != index or entry.get("prev_hash") != expected_prev:
                return False
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            expected_hash = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if entry.get("entry_hash") != expected_hash:
                return False
            expected_prev = expected_hash
        return True

    @classmethod
    def verify_file(cls, path: str) -> bool:
        entries = []
        try:
            with open(os.path.expanduser(path), "r", encoding="utf-8") as stream:
                for line in stream:
                    if line.strip():
                        entries.append(json.loads(line))
        except (OSError, json.JSONDecodeError):
            return False
        return bool(entries) and cls._verify_entries(entries)


__all__ = ["AUDIT_ENTRY_SCHEMA", "AuditLedger", "site_key"]
