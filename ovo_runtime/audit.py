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
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import urlparse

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
    ) -> None:
        self._entries: List[Dict[str, Any]] = []
        self.path = str(path) if path else ""
        self.session_id = uuid.uuid4().hex
        self.family_trace_id = str(family_trace_id or "")
        self.event_sink = event_sink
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

    @property
    def entries(self) -> List[Dict[str, Any]]:
        return list(self._entries)

    @property
    def is_persistent(self) -> bool:
        return bool(self.path)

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
        prev_hash = self._entries[-1]["entry_hash"] if self._entries else "genesis"
        payload: Dict[str, Any] = {
            "schema": AUDIT_ENTRY_SCHEMA,
            "seq": len(self._entries) + 1,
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
        self._entries.append(payload)
        if self.path:
            self._persist(payload)
        if self.event_sink is not None:
            self.event_sink(dict(payload))
        return dict(payload)

    def _persist(self, entry: Dict[str, Any]) -> None:
        path = os.path.abspath(os.path.expanduser(self.path))
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    def verify(self) -> bool:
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
