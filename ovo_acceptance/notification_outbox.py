"""Persistent notification outbox with receipt-bound delivery.

One state machine for every product: an event is recorded once by ``event_id``,
stays pending until an injected sender returns a non-empty receipt, and a failed
or empty delivery writes a delivery row but keeps the event pending. Storage is
injected, so Growovo's ledger lock and Askovo's study transaction share the same
dedupe and delivery rules.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Callable, ContextManager, Dict, Iterable, List, Optional


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def event_id_for(change: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(
        change, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def event_row(change: Dict[str, Any], *, event_id: str = "", now: str = "") -> Dict[str, Any]:
    """Validate and normalize one event row. Missing id/status is a hard error."""
    change = dict(change)
    if not change.get("id") or not change.get("status"):
        raise ValueError("notification event requires id and status")
    event_id = event_id or str(change.get("event_id") or "") or event_id_for(change)
    return dict(change, kind="event", event_id=event_id,
                recorded_at=now or _now())


def pending_events(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = [row for row in rows if isinstance(row, dict)]
    delivered = {
        str(row.get("event_id") or "") for row in rows
        if row.get("kind") == "delivery" and row.get("status") == "delivered"
    }
    return [row for row in rows
            if row.get("kind") == "event" and row.get("event_id") not in delivered]


def delivery_row(event: Dict[str, Any], *, receipt: Any = None, error: str = "",
                 now: str = "") -> Dict[str, Any]:
    row = {"kind": "delivery", "event_id": event["event_id"], "at": now or _now()}
    if error:
        row.update(status="failed", error=error[:240])
    else:
        row.update(status="delivered", receipt=str(receipt or ""))
    return row


class JsonlOutbox:
    """File-backed outbox. ``read`` returns rows, ``append`` writes one line."""

    def __init__(self, read: Callable[[], List[Dict[str, Any]]],
                 append: Callable[[str], None],
                 lock: Callable[[], ContextManager[Any]]) -> None:
        self._read = read
        self._append = append
        self._lock = lock

    def _rows(self) -> List[Dict[str, Any]]:
        return list(self._read() or [])

    def record(self, change: Dict[str, Any]) -> Dict[str, Any]:
        change = dict(change)
        event_id = str(change.get("event_id") or "") or event_id_for(change)
        with self._lock():
            if any(row.get("event_id") == event_id and row.get("kind") == "event"
                   for row in self._rows()):
                return {"created": False, "event_id": event_id}
            row = event_row(change, event_id=event_id)
            self._append(json.dumps(row, ensure_ascii=False) + "\n")
        return {"created": True, "event_id": event_id}

    def pending(self) -> List[Dict[str, Any]]:
        return pending_events(self._rows())

    def deliver_pending(self, sender: Callable[[Dict[str, Any]], Any]) -> Dict[str, Any]:
        delivered = 0
        failed = 0
        with self._lock():
            for event in self.pending():
                try:
                    receipt = sender(dict(event))
                    if not str(receipt or "").strip():
                        raise ValueError("delivery receipt is required")
                except Exception as exc:  # noqa: BLE001 - delivery failure stays pending
                    row = delivery_row(
                        event, error="%s: %s" % (type(exc).__name__, str(exc)[:200]))
                    failed += 1
                else:
                    row = delivery_row(event, receipt=receipt)
                    delivered += 1
                self._append(json.dumps(row, ensure_ascii=False) + "\n")
        return {"delivered": delivered, "failed": failed,
                "pending": len(self.pending()), "delivery_adapter": "injected"}


def outbox_from_path(path, *, lock_factory, read, append) -> JsonlOutbox:
    """Build a file-backed outbox whose lock and IO come from the product."""
    return JsonlOutbox(read, append, lambda: lock_factory(path))
