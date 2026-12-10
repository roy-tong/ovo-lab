"""SQLite WAL local state: per-product outbox, sequences, drops and consent.

One database per installation, but every row is partitioned by product and
data scope. A batch can only contain one product, sequences are per product and
scope, and a revocation transaction updates consent and deletes that scope's
pending events under one ``BEGIN IMMEDIATE`` boundary.

The database is the authority for consent state. ``consent.json`` is only a
human-readable mirror, not an atomicity boundary.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import random
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .constants import QUEUE_MAX_BYTES, QUEUE_MAX_BYTES_PER_PRODUCT, RETENTION_DAYS

KINDS = ("usage", "feedback", "diagnostic")
MAX_ATTEMPTS = 8


class OutboxError(RuntimeError):
    pass


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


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
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _migrate(self) -> None:
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='events'").fetchone()
            if existing:
                columns = {row["name"] for row in connection.execute("PRAGMA table_info(events)")}
                if "product" not in columns:
                    self._migrate_v1(connection)
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS events (
                    product TEXT NOT NULL,
                    product_version TEXT NOT NULL,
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
                    consent_revision INTEGER NOT NULL DEFAULT 0,
                    drop_watermark INTEGER NOT NULL DEFAULT 0,
                    drop_report_id TEXT,
                    PRIMARY KEY (product, kind, event_id)
                );
                CREATE INDEX IF NOT EXISTS events_pending
                    ON events(product, kind, state, scope, priority DESC, created_at ASC);
                CREATE TABLE IF NOT EXISTS dead_events (
                    product TEXT NOT NULL,
                    product_version TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    error_code TEXT NOT NULL,
                    attempts INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    moved_at REAL NOT NULL,
                    PRIMARY KEY (product, kind, event_id)
                );
                CREATE TABLE IF NOT EXISTS sequences (
                    product TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    epoch TEXT NOT NULL,
                    sequence INTEGER NOT NULL DEFAULT 0,
                    dropped_total INTEGER NOT NULL DEFAULT 0,
                    dropped_reported INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (product, scope)
                );
                CREATE TABLE IF NOT EXISTS consent (
                    scope TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    grant_ref TEXT,
                    updated_at TEXT,
                    policy_version TEXT NOT NULL,
                    endpoint TEXT,
                    remote_enabled INTEGER NOT NULL DEFAULT 0,
                    revision INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS seen_sequences (
                    source_instance_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    PRIMARY KEY (source_instance_id, sequence)
                );
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(events)")}
            if "drop_watermark" not in columns:
                connection.execute("ALTER TABLE events ADD COLUMN drop_watermark INTEGER NOT NULL DEFAULT 0")
            if "drop_report_id" not in columns:
                connection.execute("ALTER TABLE events ADD COLUMN drop_report_id TEXT")
            defaults = {"source_secret": secrets.token_hex(32), "schema": "2"}
            for key, value in defaults.items():
                connection.execute("INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)",
                                   (key, value))

    def _migrate_v1(self, connection: sqlite3.Connection) -> None:
        connection.execute("ALTER TABLE events RENAME TO events_v1")
        connection.execute("""
            CREATE TABLE events (
                product TEXT NOT NULL,
                product_version TEXT NOT NULL,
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
                consent_revision INTEGER NOT NULL DEFAULT 0,
                drop_watermark INTEGER NOT NULL DEFAULT 0,
                drop_report_id TEXT,
                PRIMARY KEY (product, kind, event_id)
            )
        """)
        for row in connection.execute("SELECT * FROM events_v1").fetchall():
            try:
                payload = json.loads(row["payload"])
            except ValueError:
                payload = {}
            product = str((payload.get("product") or {}).get("name") or "unknown")
            version = str((payload.get("product") or {}).get("version") or "0.0.0")
            connection.execute(
                "INSERT OR IGNORE INTO events(product, product_version, kind, event_id,"
                " scope, priority, occurred_at, bytes, payload, state, attempts,"
                " next_attempt_at, created_at, acked_at, last_error, consent_revision,"
                " drop_watermark, drop_report_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL)",
                (product, version, row["kind"], row["event_id"], row["scope"],
                 row["priority"], row["occurred_at"], row["bytes"], row["payload"],
                 row["state"], row["attempts"], row["next_attempt_at"],
                 row["created_at"], row["acked_at"], row["last_error"], 0))
        connection.execute("DROP TABLE events_v1")

    def get_meta(self, key: str, default: str = "") -> str:
        return self._meta_get(key, default)

    def set_meta(self, key: str, value: str) -> None:
        self._meta_set(key, value)

    def _meta_get(self, key: str, default: str = "") -> str:
        with self._connect() as connection:
            row = connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def _meta_set(self, key: str, value: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def _source_secret(self) -> str:
        return self._meta_get("source_secret")

    def source_instance_id(self, product: str, scope: str, epoch: str) -> str:
        secret = bytes.fromhex(self._source_secret())
        digest = hmac.new(secret, ("%s|%s|%s" % (product, scope, epoch)).encode(),
                          hashlib.sha256).hexdigest()
        return "si_" + digest[:32]

    # -------------------------------------------------------------- consent
    def get_consent(self, scope: str) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM consent WHERE scope=?", (scope,)).fetchone()
        return dict(row) if row else None

    def all_consent(self) -> Dict[str, Dict[str, Any]]:
        with self._connect() as connection:
            return {row["scope"]: dict(row) for row in connection.execute("SELECT * FROM consent")}

    def consent_revision(self, scope: str) -> int:
        row = self.get_consent(scope)
        return int(row["revision"]) if row else 0

    def set_consent(self, scope: str, *, state: str, grant_ref: Optional[str],
                    policy_version: str, endpoint: Optional[str],
                    remote_enabled: bool): 
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._lock:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO consent(scope, state, grant_ref, updated_at, policy_version,"
                    " endpoint, remote_enabled, revision) VALUES (?, ?, ?, ?, ?, ?, ?, 1)"
                    " ON CONFLICT(scope) DO UPDATE SET state=excluded.state,"
                    " grant_ref=excluded.grant_ref, updated_at=excluded.updated_at,"
                    " policy_version=excluded.policy_version, endpoint=excluded.endpoint,"
                    " remote_enabled=excluded.remote_enabled, revision=revision+1",
                    (scope, state, grant_ref, now, policy_version, endpoint,
                     1 if remote_enabled else 0))
        return self.get_consent(scope) or {}

    def revoke_consent(self, scope: Optional[str] = None) -> Dict[str, Any]:
        """Atomically set scope(s) off and delete their pending events."""
        scopes = [scope] if scope else ["usage", "diagnostics", "outcomes", "feedback"]
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                deleted = 0
                for name in scopes:
                    deleted += connection.execute(
                        "DELETE FROM events WHERE scope=? AND state='pending'", (name,)).rowcount
                    connection.execute("DELETE FROM dead_events WHERE scope=?", (name,))
                    connection.execute(
                        "INSERT INTO consent(scope, state, grant_ref, updated_at, policy_version,"
                        " endpoint, remote_enabled, revision) VALUES (?, 'off', NULL, ?, '1',"
                        " NULL, 0, 1) ON CONFLICT(scope) DO UPDATE SET state='off',"
                        " grant_ref=NULL, updated_at=excluded.updated_at, revision=revision+1",
                        (name, now))
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()
        return {"scopes": scopes, "pending_deleted": deleted}

    def set_paused(self, scope: str, reason: str) -> None:
        with self._connect() as connection:
            connection.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                               ("pause:" + scope, reason))

    def clear_paused(self, scope: str) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM meta WHERE key=?", ("pause:" + scope,))

    def paused(self, scope: str) -> str:
        return self._meta_get("pause:" + scope, "")

    # -------------------------------------------------------------- sequences
    def next_collection(self, product: str, scope: str) -> Dict[str, Any]:
        """One transaction for per-product/scope sequence and drop delta."""
        from .ids import sequence_epoch
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                epoch = sequence_epoch()
                row = connection.execute(
                    "SELECT * FROM sequences WHERE product=? AND scope=?",
                    (product, scope)).fetchone()
                if row is None or row["epoch"] != epoch:
                    sequence = 1
                    dropped_total = int(row["dropped_total"]) if row else 0
                    dropped_reported = int(row["dropped_reported"]) if row else 0
                    connection.execute(
                        "INSERT INTO sequences(product, scope, epoch, sequence,"
                        " dropped_total, dropped_reported) VALUES (?, ?, ?, 1, ?, ?)"
                        " ON CONFLICT(product, scope) DO UPDATE SET epoch=excluded.epoch,"
                        " sequence=1, dropped_total=excluded.dropped_total,"
                        " dropped_reported=excluded.dropped_reported",
                        (product, scope, epoch, dropped_total, dropped_reported))
                else:
                    sequence = int(row["sequence"]) + 1
                    dropped_total = int(row["dropped_total"])
                    dropped_reported = int(row["dropped_reported"])
                    connection.execute(
                        "UPDATE sequences SET sequence=? WHERE product=? AND scope=?",
                        (sequence, product, scope))
                connection.commit()
                return {
                    "source_instance_id": self.source_instance_id(product, scope, epoch),
                    "source_sequence": sequence,
                    "sequence_epoch": epoch,
                    "dropped_since_last_report": max(0, dropped_total - dropped_reported),
                    "drop_watermark": dropped_total,
                    "drop_report_id": "dr_" + hashlib.sha256(
                        ("%s|%s|%s|%s" % (product, scope, epoch, dropped_total)).encode()
                    ).hexdigest()[:24],
                }
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def mark_reported(self, product: str, scope: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE sequences SET dropped_reported=dropped_total"
                " WHERE product=? AND scope=?", (product, scope))

    # -------------------------------------------------------------- enqueue
    def enqueue_event(self, payload: Dict[str, Any], *, product: str,
                      product_version: str, kind: str, scope: str,
                      priority: int) -> Dict[str, Any]:
        """Allocate sequence and insert under one consent-checked transaction."""
        from .ids import sequence_epoch
        now = time.time()
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                consent = connection.execute(
                    "SELECT * FROM consent WHERE scope=?", (scope,)).fetchone()
                event_consent = payload.get("consent") or {}
                if consent is None or consent["state"] == "off":
                    connection.rollback()
                    return {"accepted": False, "status": "consent_off"}
                if event_consent.get("grant_ref") != consent["grant_ref"]:
                    connection.rollback()
                    return {"accepted": False, "status": "consent_changed"}
                epoch = sequence_epoch()
                row = connection.execute(
                    "SELECT * FROM sequences WHERE product=? AND scope=?",
                    (product, scope)).fetchone()
                if row is None or row["epoch"] != epoch:
                    sequence = 1
                    dropped_total = int(row["dropped_total"]) if row else 0
                    dropped_reported = int(row["dropped_reported"]) if row else 0
                    connection.execute(
                        "INSERT INTO sequences(product, scope, epoch, sequence,"
                        " dropped_total, dropped_reported) VALUES (?, ?, ?, 1, ?, ?)"
                        " ON CONFLICT(product, scope) DO UPDATE SET epoch=excluded.epoch,"
                        " sequence=1, dropped_total=excluded.dropped_total,"
                        " dropped_reported=excluded.dropped_reported",
                        (product, scope, epoch, dropped_total, dropped_reported))
                else:
                    sequence = int(row["sequence"]) + 1
                    dropped_total = int(row["dropped_total"])
                    dropped_reported = int(row["dropped_reported"])
                    connection.execute(
                        "UPDATE sequences SET sequence=? WHERE product=? AND scope=?",
                        (sequence, product, scope))
                report_id = "dr_" + hashlib.sha256(
                    ("%s|%s|%s|%s" % (product, scope, epoch, dropped_total)).encode()
                ).hexdigest()[:24]
                collection = payload.setdefault("collection", {})
                collection.update({
                    "source_instance_id": self.source_instance_id(product, scope, epoch),
                    "source_sequence": sequence,
                    "sequence_epoch": epoch,
                    "dropped_since_last_report": max(0, dropped_total - dropped_reported),
                    "drop_watermark": dropped_total,
                    "drop_report_id": report_id,
                })
                text = _json(payload)
                size = len(text.encode("utf-8"))
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO events"
                    "(product, product_version, kind, event_id, scope, priority,"
                    " occurred_at, bytes, payload, state, attempts, next_attempt_at,"
                    " created_at, consent_revision, drop_watermark, drop_report_id)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, 0, ?, ?, ?, ?)",
                    (product, product_version, kind, payload["event_id"], scope,
                     int(priority), str(payload.get("occurred_at") or ""), size, text,
                     now, int(consent["revision"]), dropped_total, report_id))
                if cursor.rowcount == 0:
                    connection.rollback()
                    return {"accepted": False, "status": "duplicate"}
                evicted = self._enforce_cap(connection, product)
                still_there = connection.execute(
                    "SELECT 1 FROM events WHERE product=? AND kind=? AND event_id=?",
                    (product, kind, payload["event_id"])).fetchone()
                connection.commit()
                if still_there is None:
                    return {"accepted": False, "status": "dropped_by_capacity",
                            "evicted": evicted}
                return {"accepted": True, "status": "enqueued", "bytes": size,
                        "evicted": evicted, "collection": collection}
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def enqueue(self, *, product: str, product_version: str, kind: str,
                event_id: str, scope: str, priority: int, occurred_at: str,
                payload: Dict[str, Any], consent_revision: int = 0) -> Dict[str, Any]:
        if kind not in KINDS:
            return {"accepted": False, "status": "unknown_kind"}
        text = _json(payload)
        size = len(text.encode("utf-8"))
        if size > 64 * 1024:
            return {"accepted": False, "status": "event_too_large"}
        now = time.time()
        with self._lock:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                consent = connection.execute(
                    "SELECT * FROM consent WHERE scope=?", (scope,)).fetchone()
                if consent is None or consent["state"] == "off":
                    connection.rollback()
                    return {"accepted": False, "status": "consent_off"}
                if consent_revision and int(consent["revision"]) != int(consent_revision):
                    connection.rollback()
                    return {"accepted": False, "status": "consent_changed"}
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO events"
                    "(product, product_version, kind, event_id, scope, priority,"
                    " occurred_at, bytes, payload, state, attempts, next_attempt_at,"
                    " created_at, consent_revision)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', 0, 0, ?, ?)",
                    (product, product_version, kind, event_id, scope, int(priority),
                     occurred_at, size, text, now, int(consent_revision)))
                if cursor.rowcount == 0:
                    existing = connection.execute(
                        "SELECT payload FROM events WHERE product=? AND kind=? AND event_id=?",
                        (product, kind, event_id)).fetchone()
                    same = existing is not None and existing["payload"] == text
                    connection.rollback()
                    return {"accepted": False, "status": "duplicate",
                            "conflict": not same}
                evicted = self._enforce_cap(connection, product)
                still_there = connection.execute(
                    "SELECT 1 FROM events WHERE product=? AND kind=? AND event_id=?",
                    (product, kind, event_id)).fetchone()
                connection.commit()
                if still_there is None:
                    return {"accepted": False, "status": "dropped_by_capacity",
                            "evicted": evicted}
                return {"accepted": True, "status": "enqueued", "bytes": size,
                        "evicted": evicted}
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def _enforce_cap(self, connection: sqlite3.Connection, product: str) -> int:
        def total(where: str, args: tuple) -> int:
            row = connection.execute(
                "SELECT COALESCE(SUM(bytes),0) AS n FROM events WHERE state='pending' "
                + where, args).fetchone()
            return int(row["n"] or 0)

        evicted = 0
        for limit, where, args in (
                (QUEUE_MAX_BYTES_PER_PRODUCT, "AND product=?", (product,)),
                (QUEUE_MAX_BYTES, "", ())):
            current = total(where, args)
            if current <= limit:
                continue
            candidates = connection.execute(
                "SELECT product, kind, event_id, scope, bytes FROM events"
                " WHERE state='pending' " + where +
                " ORDER BY priority ASC, created_at ASC", args).fetchall()
            for item in candidates:
                if current <= limit:
                    break
                connection.execute(
                    "DELETE FROM events WHERE product=? AND kind=? AND event_id=?",
                    (item["product"], item["kind"], item["event_id"]))
                from .ids import sequence_epoch
                connection.execute(
                    "INSERT INTO sequences(product, scope, epoch, sequence,"
                    " dropped_total, dropped_reported) VALUES (?, ?, ?, 0, 1, 0)"
                    " ON CONFLICT(product, scope) DO UPDATE SET"
                    " dropped_total=dropped_total+1",
                    (item["product"], item["scope"], sequence_epoch()))
                current -= int(item["bytes"])
                evicted += 1
        return evicted

    # -------------------------------------------------------------- read/write
    def pending(self, *, product: str, kind: str, scope: str,
                limit: int = 50, max_bytes: int = 64 * 1024,
                now: Optional[float] = None) -> List[Dict[str, Any]]:
        now = time.time() if now is None else now
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM events WHERE product=? AND kind=? AND scope=?"
                " AND state='pending' AND next_attempt_at<=?"
                " ORDER BY priority DESC, created_at ASC LIMIT ?",
                (product, kind, scope, now, int(limit))).fetchall()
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

    def mark_acked(self, product: str, kind: str, event_ids: Iterable[str]) -> int:
        values = [str(value) for value in event_ids]
        if not values:
            return 0
        marks = ",".join("?" for _ in values)
        now = time.time()
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT scope, COALESCE(drop_watermark,0) AS watermark FROM events"
                " WHERE product=? AND kind=? AND event_id IN (%s)" % marks,
                [product, kind] + values).fetchall()
            cursor = connection.execute(
                "UPDATE events SET state='acked', acked_at=?"
                " WHERE product=? AND kind=? AND event_id IN (%s)" % marks,
                [now, product, kind] + values)
            for row in rows:
                connection.execute(
                    "UPDATE sequences SET dropped_reported=MAX(dropped_reported, ?)"
                    " WHERE product=? AND scope=?",
                    (int(row["watermark"]), product, row["scope"]))
            return cursor.rowcount

    def release(self, product: str, kind: str, event_ids: Iterable[str],
                error: str = "") -> int:
        values = [str(value) for value in event_ids]
        if not values:
            return 0
        now = time.time()
        released = 0
        with self._lock:
            with self._connect() as connection:
                for event_id in values:
                    row = connection.execute(
                        "SELECT attempts FROM events WHERE product=? AND kind=? AND event_id=?",
                        (product, kind, event_id)).fetchone()
                    if row is None:
                        continue
                    attempts = int(row["attempts"]) + 1
                    if attempts >= MAX_ATTEMPTS:
                        self._move_to_dead(connection, product, kind, event_id,
                                           "MAX_ATTEMPTS", attempts)
                        released += 1
                        continue
                    backoff = min(300.0, float(2 ** min(attempts, 8)))
                    delay = backoff + random.uniform(0, max(0.1, backoff * 0.25))
                    connection.execute(
                        "UPDATE events SET attempts=?, next_attempt_at=?, last_error=?"
                        " WHERE product=? AND kind=? AND event_id=?",
                        (attempts, now + delay, str(error)[:200], product, kind, event_id))
                    released += 1
        return released

    def _move_to_dead(self, connection: sqlite3.Connection, product: str, kind: str,
                      event_id: str, error_code: str, attempts: int) -> None:
        row = connection.execute(
            "SELECT * FROM events WHERE product=? AND kind=? AND event_id=?",
            (product, kind, event_id)).fetchone()
        if row is None:
            return
        connection.execute(
            "INSERT OR REPLACE INTO dead_events(product, product_version, kind, event_id,"
            " scope, payload, error_code, attempts, created_at, moved_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (row["product"], row["product_version"], row["kind"], row["event_id"],
             row["scope"], row["payload"], error_code, attempts, row["created_at"], time.time()))
        from .ids import sequence_epoch
        connection.execute(
            "INSERT INTO sequences(product, scope, epoch, sequence, dropped_total,"
            " dropped_reported) VALUES (?, ?, ?, 0, 1, 0)"
            " ON CONFLICT(product, scope) DO UPDATE SET dropped_total=dropped_total+1",
            (product, row["scope"], sequence_epoch()))
        connection.execute("DELETE FROM events WHERE product=? AND kind=? AND event_id=?",
                           (product, kind, event_id))

    def move_to_dead(self, product: str, kind: str, event_ids: Iterable[str],
                     error_code: str) -> int:
        count = 0
        with self._connect() as connection:
            for event_id in [str(value) for value in event_ids]:
                row = connection.execute(
                    "SELECT attempts FROM events WHERE product=? AND kind=? AND event_id=?",
                    (product, kind, event_id)).fetchone()
                self._move_to_dead(connection, product, kind, event_id, error_code,
                                   int(row["attempts"]) + 1 if row else 0)
                count += 1
        return count

    def delete_ids(self, product: str, kind: str, event_ids: Iterable[str]) -> int:
        values = [str(value) for value in event_ids]
        if not values:
            return 0
        marks = ",".join("?" for _ in values)
        with self._connect() as connection:
            return connection.execute(
                "DELETE FROM events WHERE product=? AND kind=? AND event_id IN (%s)" % marks,
                [product, kind] + values).rowcount

    def purge(self, *, product: Optional[str] = None, scope: Optional[str] = None,
              include_acked: bool = True, everything: bool = False,
              include_dead: bool = False) -> int:
        clauses, values = [], []
        if everything:
            pass
        else:
            if product:
                clauses.append("product=?")
                values.append(product)
            if scope:
                clauses.append("scope=?")
                values.append(scope)
            if not include_acked:
                clauses.append("state='pending'")
        query = "DELETE FROM events"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        with self._connect() as connection:
            count = connection.execute(query, values).rowcount
            if everything or include_dead:
                dead_query = "DELETE FROM dead_events"
                dead_values = []
                if not everything and product:
                    dead_query += " WHERE product=?"
                    dead_values.append(product)
                count += connection.execute(dead_query, dead_values).rowcount
            return count

    def retention_sweep(self, *, ack_days: int = RETENTION_DAYS,
                        pending_days: int = RETENTION_DAYS,
                        dlq_days: int = 90) -> Dict[str, int]:
        ack_cutoff = time.time() - ack_days * 86400
        pending_cutoff = time.time() - pending_days * 86400
        expired = 0
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT product, kind, event_id, scope, attempts FROM events"
                " WHERE state='pending' AND created_at<?", (pending_cutoff,)).fetchall()
            for row in rows:
                self._move_to_dead(connection, row["product"], row["kind"],
                                   row["event_id"], "EXPIRED_PENDING",
                                   int(row["attempts"]))
                from .ids import sequence_epoch
                connection.execute(
                    "INSERT INTO sequences(product, scope, epoch, sequence, dropped_total,"
                    " dropped_reported) VALUES (?, ?, ?, 0, 1, 0)"
                    " ON CONFLICT(product, scope) DO UPDATE SET dropped_total=dropped_total+1",
                    (row["product"], row["scope"], sequence_epoch()))
                expired += 1
            acked = connection.execute(
                "DELETE FROM events WHERE state='acked' AND acked_at<?",
                (ack_cutoff,)).rowcount
            dead = connection.execute(
                "DELETE FROM dead_events WHERE moved_at<?",
                (time.time() - dlq_days * 86400,)).rowcount
        return {"acked_deleted": acked, "pending_expired": expired, "dead_deleted": dead}

    def inspect(self, *, product: Optional[str] = None, limit: int = 100,
                include_acked: bool = False, include_dead: bool = False) -> List[Dict[str, Any]]:
        query = "SELECT * FROM events WHERE 1=1"
        values: List[Any] = []
        if product:
            query += " AND product=?"
            values.append(product)
        if not include_acked:
            query += " AND state='pending'"
        query += " ORDER BY created_at DESC LIMIT ?"
        values.append(int(limit))
        with self._connect() as connection:
            rows = connection.execute(query, values).fetchall()
            output = []
            for row in rows:
                item = dict(row)
                try:
                    item["payload"] = json.loads(item["payload"])
                except ValueError:
                    item["payload"] = None
                item.pop("bytes", None)
                output.append(item)
            if include_dead:
                dead_query = "SELECT * FROM dead_events"
                dead_values: List[Any] = []
                if product:
                    dead_query += " WHERE product=?"
                    dead_values.append(product)
                dead_query += " ORDER BY moved_at DESC LIMIT ?"
                dead_values.append(int(limit))
                for row in connection.execute(dead_query, dead_values):
                    item = dict(row)
                    item["payload"] = json.loads(item["payload"])
                    item["state"] = "dead"
                    item.pop("bytes", None)
                    output.append(item)
        return output

    def stats(self, *, product: Optional[str] = None) -> Dict[str, Any]:
        where = " WHERE product=?" if product else ""
        args = (product,) if product else ()
        with self._connect() as connection:
            pending = connection.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(bytes),0) AS b FROM events"
                " WHERE state='pending'" + (" AND product=?" if product else ""), args).fetchone()
            acked = connection.execute(
                "SELECT COUNT(*) AS n FROM events WHERE state='acked'"
                + (" AND product=?" if product else ""), args).fetchone()
            dead = connection.execute(
                "SELECT COUNT(*) AS n FROM dead_events" + where, args).fetchone()
            by_kind = {row["kind"]: row["n"] for row in connection.execute(
                "SELECT kind, COUNT(*) AS n FROM events WHERE state='pending'"
                + (" AND product=?" if product else "") + " GROUP BY kind", args)}
            sequence = connection.execute(
                "SELECT COALESCE(MAX(sequence),0) AS n FROM sequences"
                + (" WHERE product=?" if product else ""), args).fetchone()
            dropped = connection.execute(
                "SELECT COALESCE(SUM(dropped_total),0) AS n FROM sequences"
                + (" WHERE product=?" if product else ""), args).fetchone()
        return {
            "schema": "ovo.telemetry-outbox-stats/1",
            "product": product or "all",
            "pending_events": int(pending["n"] or 0),
            "pending_bytes": int(pending["b"] or 0),
            "acked_events": int(acked["n"] or 0),
            "dead_events": int(dead["n"] or 0),
            "pending_by_kind": by_kind,
            "sequence": int(sequence["n"] or 0),
            "dropped_total": int(dropped["n"] or 0),
            "privacy_rejections": int(self._meta_get("privacy_rejections", "0") or 0),
            "queue_max_bytes": QUEUE_MAX_BYTES,
            "queue_max_bytes_per_product": QUEUE_MAX_BYTES_PER_PRODUCT,
            "retention_days": RETENTION_DAYS,
        }

    def record_privacy_rejection(self, count: int = 1) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO meta(key, value) VALUES ('privacy_rejections', ?)"
                " ON CONFLICT(key) DO UPDATE SET value=CAST(CAST(value AS INTEGER)+? AS TEXT)",
                (str(int(count)), int(count)))

    def sequence_epoch(self) -> str:
        from .ids import sequence_epoch
        return sequence_epoch()

    def close(self) -> None:
        return None
