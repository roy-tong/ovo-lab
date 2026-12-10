"""SQLite WAL outbox: the reliability boundary for short-lived processes.

A CLI can exit 50 ms after the user's task, often offline. An in-memory queue
would lose that event, so every accepted event is committed to SQLite before
the call returns. Only a server acknowledgement removes an event from the
pending set; a successful HTTP status is not enough.

Queue pressure is explicit: terminal and delivery events have the highest
priority, step diagnostics go first, every forced drop increments a counter that
the next batch reports, and the client never silently loses data.
"""
from __future__ import annotations

import json
import random
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .constants import QUEUE_MAX_BYTES, RETENTION_DAYS

KINDS = ("usage", "feedback", "diagnostic")


class OutboxError(RuntimeError):
    pass


class Outbox:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._migrate()

    # ------------------------------------------------------------- plumbing
    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def _migrate(self) -> None:
        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    kind TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    occurred_at TEXT NOT NULL,
                    bytes INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_attempt_at REAL NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    acked_at REAL,
                    last_error TEXT,
                    PRIMARY KEY (kind, event_id)
                );
                CREATE INDEX IF NOT EXISTS events_pending
                    ON events(kind, state, priority DESC, created_at ASC);
                CREATE INDEX IF NOT EXISTS events_scope
                    ON events(scope, state);
            """)
            defaults = {
                "source_instance_id": "",
                "sequence_epoch": "",
                "sequence": "0",
                "dropped_total": "0",
                "privacy_rejections": "0",
                "upload_failures": "0",
                "acked_total": "0",
            }
            for key, value in defaults.items():
                connection.execute("INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)",
                                   (key, value))
            row = connection.execute(
                "SELECT value FROM meta WHERE key='source_instance_id'").fetchone()
            if not row or not row["value"]:
                from .ids import new_source_instance_id, sequence_epoch
                connection.execute("UPDATE meta SET value=? WHERE key='source_instance_id'",
                                   (new_source_instance_id(),))
                connection.execute("UPDATE meta SET value=? WHERE key='sequence_epoch'",
                                   (sequence_epoch(),))

    def _meta_get(self, key: str, default: str = "") -> str:
        with self._connect() as connection:
            row = connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def _meta_set(self, key: str, value: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)))

    def _bump(self, key: str, amount: int = 1) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE meta SET value = CAST(CAST(value AS INTEGER) + ? AS TEXT) WHERE key=?",
                (amount, key))

    @property
    def source_instance_id(self) -> str:
        return self._meta_get("source_instance_id")

    def sequence_epoch(self) -> str:
        return self._meta_get("sequence_epoch")

    def next_collection(self) -> Dict[str, Any]:
        """One transaction for sequence, epoch, source id and dropped count."""
        from .ids import sequence_epoch
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                rows = {row["key"]: row["value"] for row in connection.execute(
                    "SELECT key, value FROM meta WHERE key IN"
                    " ('source_instance_id','sequence_epoch','sequence','dropped_total')")}
                current = sequence_epoch()
                epoch = rows.get("sequence_epoch", "")
                if epoch != current:
                    sequence = 1
                    epoch = current
                else:
                    sequence = int(rows.get("sequence", "0") or 0) + 1
                connection.execute("UPDATE meta SET value=? WHERE key='sequence_epoch'",
                                   (epoch,))
                connection.execute("UPDATE meta SET value=? WHERE key='sequence'",
                                   (str(sequence),))
                connection.commit()
                return {
                    "source_instance_id": rows.get("source_instance_id", ""),
                    "source_sequence": sequence,
                    "sequence_epoch": epoch,
                    "dropped_since_last_report": int(rows.get("dropped_total", "0") or 0),
                }
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def next_sequence(self) -> int:
        """Monotonic per source instance; a new month starts a new epoch at 1."""
        from .ids import sequence_epoch
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    "SELECT value FROM meta WHERE key='sequence_epoch'").fetchone()
                epoch = row["value"] if row else ""
                current = sequence_epoch()
                if epoch != current:
                    sequence = 1
                    connection.execute("UPDATE meta SET value=? WHERE key='sequence_epoch'",
                                       (current,))
                else:
                    row = connection.execute(
                        "SELECT value FROM meta WHERE key='sequence'").fetchone()
                    sequence = int(row["value"] if row else 0) + 1
                connection.execute("UPDATE meta SET value=? WHERE key='sequence'",
                                   (str(sequence),))
                connection.commit()
                return sequence
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    # -------------------------------------------------------------- enqueue
    def enqueue(self, *, kind: str, event_id: str, scope: str, priority: int,
                occurred_at: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if kind not in KINDS:
            return {"accepted": False, "reason": "unknown_kind"}
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        size = len(text.encode("utf-8"))
        if size > 64 * 1024:
            return {"accepted": False, "reason": "event_too_large"}
        now = time.time()
        with self._lock:
            with self._connect() as connection:
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO events"
                    "(kind, event_id, scope, priority, occurred_at, bytes, payload,"
                    " state, attempts, next_attempt_at, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', 0, 0, ?)",
                    (kind, event_id, scope, int(priority), occurred_at, size, text, now))
                inserted = cursor.rowcount > 0
                if not inserted:
                    existing = connection.execute(
                        "SELECT payload FROM events WHERE kind=? AND event_id=?",
                        (kind, event_id)).fetchone()
                    same = existing is not None and existing["payload"] == text
                    return {"accepted": False, "duplicate": True,
                            "conflict": not same, "reason": "duplicate"}
                dropped = self._enforce_cap(connection)
        return {"accepted": True, "bytes": size, "evicted": dropped}

    def _enforce_cap(self, connection: sqlite3.Connection) -> int:
        row = connection.execute(
            "SELECT COALESCE(SUM(bytes), 0) AS total FROM events WHERE state='pending'"
        ).fetchone()
        total = int(row["total"] if row else 0)
        if total <= QUEUE_MAX_BYTES:
            return 0
        evicted = 0
        candidates = connection.execute(
            "SELECT kind, event_id, bytes FROM events WHERE state='pending'"
            " ORDER BY priority ASC, created_at ASC").fetchall()
        for item in candidates:
            if total <= QUEUE_MAX_BYTES:
                break
            connection.execute("DELETE FROM events WHERE kind=? AND event_id=?",
                               (item["kind"], item["event_id"]))
            total -= int(item["bytes"])
            evicted += 1
        if evicted:
            connection.execute(
                "UPDATE meta SET value = CAST(CAST(value AS INTEGER) + ? AS TEXT)"
                " WHERE key='dropped_total'", (evicted,))
        return evicted

    # -------------------------------------------------------------- read/write
    def pending(self, kind: str, *, limit: int = 50, max_bytes: int = 64 * 1024,
                now: Optional[float] = None,
                scope: Optional[str] = None) -> List[Dict[str, Any]]:
        now = time.time() if now is None else now
        query = ("SELECT * FROM events WHERE kind=? AND state='pending'"
                 " AND next_attempt_at<=?")
        values: List[Any] = [kind, now]
        if scope:
            query += " AND scope=?"
            values.append(scope)
        query += " ORDER BY priority DESC, created_at ASC LIMIT ?"
        values.append(int(limit))
        with self._connect() as connection:
            rows = connection.execute(query, values).fetchall()
        selected: List[Dict[str, Any]] = []
        total = 0
        for row in rows:
            if selected and total + int(row["bytes"]) > max_bytes:
                break
            item = dict(row)
            try:
                item["payload"] = json.loads(item["payload"])
            except ValueError:
                continue
            selected.append(item)
            total += int(row["bytes"])
        return selected

    def due_kinds(self, now: Optional[float] = None) -> List[str]:
        now = time.time() if now is None else now
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT DISTINCT kind FROM events WHERE state='pending' AND next_attempt_at<=?",
                (now,)).fetchall()
        return [row["kind"] for row in rows]

    def delete_ids(self, kind: str, event_ids: Iterable[str]) -> int:
        values = [str(value) for value in event_ids]
        if not values:
            return 0
        marks = ",".join("?" for _ in values)
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM events WHERE kind=? AND event_id IN (%s)" % marks,
                [kind] + values)
            return cursor.rowcount

    def mark_acked(self, kind: str, event_ids: Iterable[str]) -> int:
        values = [str(value) for value in event_ids]
        if not values:
            return 0
        marks = ",".join("?" for _ in values)
        now = time.time()
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE events SET state='acked', acked_at=? WHERE kind=? AND event_id IN (%s)"
                % marks, [now, kind] + values)
            updated = cursor.rowcount
        if updated:
            self._bump("acked_total", updated)
        return updated

    def release(self, kind: str, event_ids: Iterable[str], error: str = "") -> int:
        values = [str(value) for value in event_ids]
        if not values:
            return 0
        now = time.time()
        released = 0
        with self._lock:
            with self._connect() as connection:
                for event_id in values:
                    row = connection.execute(
                        "SELECT attempts FROM events WHERE kind=? AND event_id=?",
                        (kind, event_id)).fetchone()
                    if row is None:
                        continue
                    attempts = int(row["attempts"]) + 1
                    backoff = min(300.0, float(2 ** min(attempts, 8)))
                    delay = backoff + random.uniform(0, max(0.1, backoff * 0.25))
                    connection.execute(
                        "UPDATE events SET attempts=?, next_attempt_at=?, last_error=?"
                        " WHERE kind=? AND event_id=?",
                        (attempts, now + delay, str(error)[:200], kind, event_id))
                    released += 1
        if released:
            self._bump("upload_failures", released)
        return released

    def purge(self, *, scope: Optional[str] = None, include_acked: bool = True,
              everything: bool = False) -> int:
        clauses = []
        values: List[Any] = []
        if everything:
            pass
        elif scope:
            clauses.append("scope=?")
            values.append(scope)
        if not everything and not include_acked:
            clauses.append("state='pending'")
        query = "DELETE FROM events"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        with self._connect() as connection:
            cursor = connection.execute(query, values)
            return cursor.rowcount

    def purge_acked_older_than(self, days: int = RETENTION_DAYS) -> int:
        cutoff = time.time() - days * 86400
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM events WHERE state='acked' AND acked_at IS NOT NULL AND acked_at<?",
                (cutoff,))
            return cursor.rowcount

    def inspect(self, *, limit: int = 100, include_acked: bool = False) -> List[Dict[str, Any]]:
        query = "SELECT * FROM events"
        if not include_acked:
            query += " WHERE state='pending'"
        query += " ORDER BY created_at DESC LIMIT ?"
        with self._connect() as connection:
            rows = connection.execute(query, (int(limit),)).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item["payload"])
            except ValueError:
                item["payload"] = None
            item.pop("bytes", None)
            output.append(item)
        return output

    def record_privacy_rejection(self, count: int = 1) -> None:
        self._bump("privacy_rejections", count)

    def stats(self) -> Dict[str, Any]:
        with self._connect() as connection:
            pending = connection.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(bytes),0) AS b FROM events"
                " WHERE state='pending'").fetchone()
            acked = connection.execute(
                "SELECT COUNT(*) AS n FROM events WHERE state='acked'").fetchone()
            by_kind = {row["kind"]: row["n"] for row in connection.execute(
                "SELECT kind, COUNT(*) AS n FROM events WHERE state='pending' GROUP BY kind")}
            oldest = connection.execute(
                "SELECT MIN(created_at) AS t FROM events WHERE state='pending'").fetchone()
        return {
            "schema": "ovo.telemetry-outbox-stats/1",
            "source_instance_id": self.source_instance_id,
            "sequence_epoch": self.sequence_epoch(),
            "sequence": int(self._meta_get("sequence", "0")),
            "pending_events": int(pending["n"] or 0),
            "pending_bytes": int(pending["b"] or 0),
            "acked_events": int(acked["n"] or 0),
            "pending_by_kind": by_kind,
            "dropped_total": int(self._meta_get("dropped_total", "0")),
            "privacy_rejections": int(self._meta_get("privacy_rejections", "0")),
            "upload_failures": int(self._meta_get("upload_failures", "0")),
            "acked_total": int(self._meta_get("acked_total", "0")),
            "oldest_pending_at": oldest["t"] if oldest and oldest["t"] else None,
            "queue_max_bytes": QUEUE_MAX_BYTES,
            "retention_days": RETENTION_DAYS,
        }
