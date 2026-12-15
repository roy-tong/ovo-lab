"""SQLite-backed atomic lease & idempotency store for managed_host (FIX-05)."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Union


class LeaseLostError(RuntimeError):
    """Raised when a worker no longer owns the active lease or fence token."""


def _parse_dt(value: Any) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _tick_window(now_dt: datetime, interval_seconds: float) -> int:
    return int(now_dt.timestamp() // interval_seconds)


def _idempotency_key(task_id: str, tick_window: int) -> str:
    return "%s:%d" % (task_id, tick_window)


class PersistentHostStore:
    """SQLite-backed atomic lease & idempotency store for managed ticks.

    Uses ``BEGIN IMMEDIATE`` transactions so concurrent workers across threads
    or processes cannot both acquire the same ``(task_id, business_idem_key)``.
    Tracks ``external_dispatched`` prior to irreversible external actions so a
    crashed worker transitions to ``write_outcome_unknown`` instead of blindly
    re-executing the side effect.
    """

    def __init__(self, db_path: Union[str, Path]) -> None:
        self.db_path = Path(db_path).expanduser().resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=10.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS host_executions (
                    task_id TEXT NOT NULL,
                    business_idem_key TEXT NOT NULL,
                    origin_tick_window INTEGER NOT NULL,
                    last_tick_window INTEGER NOT NULL,
                    worker_id TEXT NOT NULL,
                    fence_token INTEGER NOT NULL DEFAULT 1,
                    state TEXT NOT NULL,
                    lease_expires_at TEXT,
                    external_dispatched_at TEXT,
                    external_ref TEXT NOT NULL DEFAULT '',
                    checkpoint_json TEXT,
                    result_json TEXT,
                    error TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (task_id, business_idem_key)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_host_exec_task_state "
                "ON host_executions(task_id, state, updated_at)"
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def get_record(self, task_id: str, business_idem_key: str) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM host_executions WHERE task_id = ? AND business_idem_key = ?",
                (task_id, business_idem_key),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            conn.close()

    def find_pending_operation(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Find the latest unfinished operation for ``task_id`` across windows."""
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT * FROM host_executions
                WHERE task_id = ?
                  AND state IN ('write_outcome_unknown', 'external_dispatched', 'interrupted', 'in_flight')
                ORDER BY updated_at DESC, origin_tick_window DESC
                LIMIT 1
                """,
                (task_id,),
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        data = dict(row)
        cp_raw = data.pop("checkpoint_json", None)
        res_raw = data.pop("result_json", None)
        data["checkpoint"] = json.loads(cp_raw) if cp_raw else None
        data["result"] = json.loads(res_raw) if res_raw else None
        return data

    def claim_execution(
        self,
        task_id: str,
        business_idem_key: str,
        tick_window: int,
        worker_id: str,
        *,
        now_dt: datetime,
        lease_seconds: float = 300.0,
        origin_tick_window: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Atomically claim execution lease for ``(task_id, business_idem_key)``."""
        now_str = _iso(now_dt)
        expires_str = _iso(now_dt + timedelta(seconds=float(lease_seconds)))
        origin_win = int(origin_tick_window if origin_tick_window is not None else tick_window)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM host_executions WHERE task_id = ? AND business_idem_key = ?",
                (task_id, business_idem_key),
            ).fetchone()

            if row is None:
                conn.execute(
                    """
                    INSERT INTO host_executions (
                        task_id, business_idem_key, origin_tick_window, last_tick_window,
                        worker_id, fence_token, state, lease_expires_at,
                        external_dispatched_at, external_ref, checkpoint_json, result_json,
                        error, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 1, 'in_flight', ?, NULL, '', NULL, NULL, '', ?)
                    """,
                    (task_id, business_idem_key, origin_win, tick_window, worker_id, expires_str, now_str),
                )
                conn.execute("COMMIT")
                return {
                    "acquired": True,
                    "outcome": "claimed",
                    "fence_token": 1,
                    "origin_tick_window": origin_win,
                    "checkpoint": None,
                    "external_ref": "",
                }

            rec = self._row_to_dict(row)
            state = rec["state"]
            lease_exp = _parse_dt(rec["lease_expires_at"]) if rec.get("lease_expires_at") else None
            lease_active = lease_exp is not None and now_dt < lease_exp

            if state == "succeeded":
                conn.execute("COMMIT")
                return {
                    "acquired": False,
                    "outcome": "already_executed",
                    "fence_token": rec["fence_token"],
                    "origin_tick_window": rec["origin_tick_window"],
                    "checkpoint": None,
                    "external_ref": rec.get("external_ref") or "",
                    "result": rec.get("result"),
                }

            if state == "write_outcome_unknown":
                conn.execute("COMMIT")
                return {
                    "acquired": False,
                    "outcome": "write_outcome_unknown",
                    "fence_token": rec["fence_token"],
                    "origin_tick_window": rec["origin_tick_window"],
                    "checkpoint": rec.get("checkpoint"),
                    "external_ref": rec.get("external_ref") or "",
                }

            if state == "external_dispatched":
                if lease_active:
                    conn.execute("COMMIT")
                    return {
                        "acquired": False,
                        "outcome": "in_flight",
                        "fence_token": rec["fence_token"],
                        "origin_tick_window": rec["origin_tick_window"],
                        "checkpoint": rec.get("checkpoint"),
                        "external_ref": rec.get("external_ref") or "",
                    }
                # Worker crashed after marking external write dispatched before saving receipt!
                # Fail closed into write_outcome_unknown so we NEVER blindly re-execute.
                conn.execute(
                    """
                    UPDATE host_executions
                    SET state = 'write_outcome_unknown',
                        error = 'worker_lease_expired_after_external_dispatch',
                        updated_at = ?
                    WHERE task_id = ? AND business_idem_key = ?
                    """,
                    (now_str, task_id, business_idem_key),
                )
                conn.execute("COMMIT")
                return {
                    "acquired": False,
                    "outcome": "write_outcome_unknown",
                    "fence_token": rec["fence_token"],
                    "origin_tick_window": rec["origin_tick_window"],
                    "checkpoint": rec.get("checkpoint"),
                    "external_ref": rec.get("external_ref") or "",
                }

            if state == "in_flight" and lease_active:
                conn.execute("COMMIT")
                return {
                    "acquired": False,
                    "outcome": "in_flight",
                    "fence_token": rec["fence_token"],
                    "origin_tick_window": rec["origin_tick_window"],
                    "checkpoint": rec.get("checkpoint"),
                    "external_ref": rec.get("external_ref") or "",
                }

            # Reclaimable: interrupted, failed, or expired in_flight (before any external dispatch)
            new_fence = int(rec["fence_token"]) + 1
            conn.execute(
                """
                UPDATE host_executions
                SET worker_id = ?, fence_token = ?, state = 'in_flight',
                    last_tick_window = ?, lease_expires_at = ?, updated_at = ?
                WHERE task_id = ? AND business_idem_key = ?
                """,
                (worker_id, new_fence, tick_window, expires_str, now_str, task_id, business_idem_key),
            )
            conn.execute("COMMIT")
            return {
                "acquired": True,
                "outcome": "reclaimed",
                "fence_token": new_fence,
                "origin_tick_window": rec["origin_tick_window"],
                "checkpoint": rec.get("checkpoint"),
                "external_ref": rec.get("external_ref") or "",
            }
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def verify_lease(
        self,
        task_id: str,
        business_idem_key: str,
        worker_id: str,
        fence_token: int,
        *,
        now_dt: Optional[datetime] = None,
    ) -> bool:
        now_val = now_dt or datetime.now(timezone.utc)
        rec = self.get_record(task_id, business_idem_key)
        if not rec or rec["worker_id"] != worker_id or int(rec["fence_token"]) != int(fence_token):
            raise LeaseLostError("lease ownership or fence token changed for %s" % business_idem_key)
        if rec["state"] not in ("in_flight", "external_dispatched"):
            raise LeaseLostError("lease is no longer active (state=%s)" % rec["state"])
        if rec.get("lease_expires_at") and now_val >= _parse_dt(rec["lease_expires_at"]):
            raise LeaseLostError("lease expired for %s" % business_idem_key)
        return True

    def mark_external_dispatched(
        self,
        task_id: str,
        business_idem_key: str,
        worker_id: str,
        fence_token: int,
        *,
        now_dt: datetime,
        external_ref: str = "",
    ) -> Dict[str, Any]:
        """Persist intent right before an external side effect so crash -> write_outcome_unknown."""
        now_str = _iso(now_dt)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT worker_id, fence_token, state, lease_expires_at FROM host_executions "
                "WHERE task_id = ? AND business_idem_key = ?",
                (task_id, business_idem_key),
            ).fetchone()
            if (
                row is None
                or row["worker_id"] != worker_id
                or int(row["fence_token"]) != int(fence_token)
                or row["state"] not in ("in_flight", "external_dispatched")
            ):
                conn.execute("ROLLBACK")
                raise LeaseLostError("cannot mark external_dispatched: lease lost for %s" % business_idem_key)
            conn.execute(
                """
                UPDATE host_executions
                SET state = 'external_dispatched',
                    external_dispatched_at = ?,
                    external_ref = CASE WHEN ? != '' THEN ? ELSE external_ref END,
                    updated_at = ?
                WHERE task_id = ? AND business_idem_key = ?
                """,
                (now_str, external_ref, external_ref, now_str, task_id, business_idem_key),
            )
            conn.execute("COMMIT")
            return {
                "task_id": task_id,
                "business_idem_key": business_idem_key,
                "state": "external_dispatched",
                "external_dispatched_at": now_str,
                "external_ref": external_ref,
                "fence_token": fence_token,
            }
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def save_checkpoint(
        self,
        task_id: str,
        business_idem_key: str,
        worker_id: str,
        fence_token: int,
        checkpoint: Mapping[str, Any],
        *,
        now_dt: datetime,
    ) -> None:
        now_str = _iso(now_dt)
        cp_json = json.dumps(dict(checkpoint), ensure_ascii=False, sort_keys=True, default=str)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """
                UPDATE host_executions
                SET checkpoint_json = ?, updated_at = ?
                WHERE task_id = ? AND business_idem_key = ?
                  AND worker_id = ? AND fence_token = ?
                """,
                (cp_json, now_str, task_id, business_idem_key, worker_id, int(fence_token)),
            )
            if cur.rowcount == 0:
                conn.execute("ROLLBACK")
                raise LeaseLostError("cannot save checkpoint: lease lost for %s" % business_idem_key)
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def finish_execution(
        self,
        task_id: str,
        business_idem_key: str,
        worker_id: str,
        fence_token: int,
        state: str,
        *,
        now_dt: datetime,
        checkpoint: Optional[Mapping[str, Any]] = None,
        result: Any = None,
        error: str = "",
    ) -> None:
        now_str = _iso(now_dt)
        cp_json = (
            json.dumps(dict(checkpoint), ensure_ascii=False, sort_keys=True, default=str)
            if checkpoint is not None
            else None
        )
        res_json = (
            json.dumps(result, ensure_ascii=False, sort_keys=True, default=str)
            if result is not None
            else None
        )
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                """
                UPDATE host_executions
                SET state = ?,
                    lease_expires_at = NULL,
                    checkpoint_json = CASE WHEN ? IS NOT NULL THEN ? ELSE checkpoint_json END,
                    result_json = CASE WHEN ? IS NOT NULL THEN ? ELSE result_json END,
                    error = ?,
                    updated_at = ?
                WHERE task_id = ? AND business_idem_key = ?
                  AND worker_id = ? AND fence_token = ?
                """,
                (
                    state, cp_json, cp_json, res_json, res_json, str(error or ""), now_str,
                    task_id, business_idem_key, worker_id, int(fence_token),
                ),
            )
            if cur.rowcount == 0:
                conn.execute("ROLLBACK")
                raise LeaseLostError("cannot finish execution: lease lost for %s" % business_idem_key)
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def reconcile_unknown(
        self,
        task_id: str,
        business_idem_key: str,
        *,
        outcome: str,
        now_dt: datetime,
        result: Any = None,
        external_ref: str = "",
    ) -> str:
        """Apply an external readback verdict to a ``write_outcome_unknown`` row."""
        now_str = _iso(now_dt)
        normalized = str(outcome or "unknown").strip().lower()
        if normalized == "confirmed_succeeded":
            new_state = "succeeded"
        elif normalized == "confirmed_not_executed":
            new_state = "interrupted"
        else:
            new_state = "write_outcome_unknown"
        res_json = (
            json.dumps(result, ensure_ascii=False, sort_keys=True, default=str)
            if result is not None
            else None
        )
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                UPDATE host_executions
                SET state = ?,
                    lease_expires_at = NULL,
                    external_ref = CASE WHEN ? != '' THEN ? ELSE external_ref END,
                    result_json = CASE WHEN ? IS NOT NULL THEN ? ELSE result_json END,
                    error = CASE WHEN ? = 'succeeded' THEN '' ELSE error END,
                    updated_at = ?
                WHERE task_id = ? AND business_idem_key = ?
                """,
                (
                    new_state, external_ref, external_ref, res_json, res_json,
                    new_state, now_str, task_id, business_idem_key,
                ),
            )
            conn.execute("COMMIT")
            return new_state
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def _resolve_store(store: Any) -> Optional[PersistentHostStore]:
    if store is None:
        return None
    if isinstance(store, PersistentHostStore):
        return store
    if isinstance(store, (str, Path)):
        return PersistentHostStore(store)
    raise TypeError("store must be PersistentHostStore, str, Path, or None")


