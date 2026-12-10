"""OVO Telemetry Gateway: ingestion, idempotency, consent checks and retention.

This is the OVO-owned boundary, deliberately independent from every product's
business service. It validates the same family contracts the client used,
deduplicates by ``event_id``, detects sequence gaps per source instance, and
keeps feedback and diagnostics in separate tables with separate retention.

The HTTP surface is standard-library only so the gateway runs anywhere the
products run. A FastAPI/Postgres deployment can replace the transport later
without changing the contracts or the client protocol.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import ids, privacy
from .constants import (
    GATEWAY_FEEDBACK_RETENTION_DAYS,
    GATEWAY_MAX_BODY_BYTES,
    GATEWAY_RAW_RETENTION_DAYS,
)

ACK_SCHEMA = "ovo.telemetry-ack/1"
ERROR_SCHEMA = "ovo.telemetry-error/1"

FEEDBACK_CHALLENGE_TTL_SECONDS = 300
FEEDBACK_CHALLENGE_LIMIT = 8


def _now() -> str:
    return ids.iso()


class GatewayStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def _migrate(self) -> None:
        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    product TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    installation_ref TEXT NOT NULL,
                    source_instance_id TEXT NOT NULL,
                    source_sequence INTEGER NOT NULL,
                    sequence_epoch TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    batch_id TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_installation
                    ON events(installation_ref, received_at);
                CREATE TABLE IF NOT EXISTS batches (
                    batch_id TEXT PRIMARY KEY,
                    product TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    event_count INTEGER NOT NULL,
                    accepted INTEGER NOT NULL,
                    duplicates INTEGER NOT NULL,
                    rejected INTEGER NOT NULL,
                    sequence_gap INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    event_id TEXT PRIMARY KEY,
                    product TEXT NOT NULL,
                    installation_ref TEXT NOT NULL,
                    category TEXT NOT NULL,
                    confirmation TEXT NOT NULL,
                    rating INTEGER NOT NULL,
                    received_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS diagnostics (
                    bundle_id TEXT PRIMARY KEY,
                    product TEXT NOT NULL,
                    installation_ref TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS installations (
                    installation_ref TEXT PRIMARY KEY,
                    product TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    last_epoch TEXT NOT NULL,
                    last_sequence INTEGER NOT NULL,
                    gap_events INTEGER NOT NULL DEFAULT 0,
                    out_of_order INTEGER NOT NULL DEFAULT 0,
                    deleted INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS feedback_challenges (
                    challenge_id TEXT PRIMARY KEY,
                    installation_ref TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    nonce TEXT NOT NULL,
                    secret TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS rate_limits (
                    tenant TEXT NOT NULL,
                    window_start INTEGER NOT NULL,
                    count INTEGER NOT NULL,
                    PRIMARY KEY (tenant, window_start)
                );
                CREATE TABLE IF NOT EXISTS source_cursors (
                    source_instance_id TEXT PRIMARY KEY,
                    installation_ref TEXT NOT NULL,
                    product TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    epoch TEXT NOT NULL,
                    last_sequence INTEGER NOT NULL DEFAULT 0,
                    gap_events INTEGER NOT NULL DEFAULT 0,
                    out_of_order INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS source_cursors_installation
                    ON source_cursors(installation_ref);
                CREATE TABLE IF NOT EXISTS seen_sequences (
                    source_instance_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    PRIMARY KEY (source_instance_id, sequence)
                );
                CREATE TABLE IF NOT EXISTS deletions (
                    installation_ref TEXT PRIMARY KEY,
                    requested_at TEXT NOT NULL,
                    events_deleted INTEGER NOT NULL,
                    feedback_deleted INTEGER NOT NULL,
                    diagnostics_deleted INTEGER NOT NULL
                );
            """)

    # ---------------------------------------------------------------- ingest
    def ingest_batch(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        from ovo_acceptance import model
        errors = model.validate_document(payload, "telemetry_batch")
        if errors:
            return 422, {"schema": ERROR_SCHEMA, "error": "INVALID_BATCH",
                         "details": errors[:10]}
        product = str(payload.get("product") or "")
        batch_id = str(payload.get("batch_id") or "")
        received = _now()
        accepted: List[str] = []
        duplicates: List[str] = []
        rejected: List[Dict[str, str]] = []
        gap = 0
        with self._lock:
            with self._connect() as connection:
                for event in sorted(
                        payload.get("events") or [],
                        key=lambda item: (str((item.get("identity") or {}).get(
                            "installation_ref") or ""),
                            str((item.get("collection") or {}).get(
                                "sequence_epoch") or ""),
                            int((item.get("collection") or {}).get(
                                "source_sequence") or 0))):
                    event_id = str(event.get("event_id") or "")
                    event_errors = model.validate_document(event, "capability_usage_v2")
                    if event_errors:
                        rejected.append({"event_id": event_id, "code": "INVALID_EVENT"})
                        continue
                    if privacy.scan_upload_payload(event):
                        rejected.append({"event_id": event_id, "code": "PRIVACY_REJECTED"})
                        continue
                    if (event.get("product") or {}).get("name") != product:
                        rejected.append({"event_id": event_id, "code": "PRODUCT_MISMATCH"})
                        continue
                    if str((event.get("collection") or {}).get("source_instance_id") or "") != str(
                            payload.get("source_instance_id") or ""):
                        rejected.append({"event_id": event_id, "code": "SOURCE_MISMATCH"})
                        continue
                    grant = str((event.get("consent") or {}).get("grant_ref") or "")
                    batch_grant = str((payload.get("consent") or {}).get("grant_ref") or "")
                    if grant != batch_grant:
                        rejected.append({"event_id": event_id,
                                         "code": "CONSENT_GRANT_MISMATCH"})
                        continue
                    installation = str((event.get("identity") or {}).get(
                        "installation_ref") or "")
                    deleted = connection.execute(
                        "SELECT deleted FROM installations WHERE installation_ref=?",
                        (installation,)).fetchone()
                    if deleted is not None and deleted["deleted"]:
                        rejected.append({"event_id": event_id,
                                         "code": "INSTALLATION_DELETED"})
                        continue
                    text = json.dumps(event, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":"))
                    existing = connection.execute(
                        "SELECT payload FROM events WHERE event_id=?", (event_id,)).fetchone()
                    if existing is not None:
                        if existing["payload"] == text:
                            duplicates.append(event_id)
                        else:
                            rejected.append({"event_id": event_id,
                                             "code": "IDENTITY_CONFLICT"})
                        continue
                    identity = event.get("identity") or {}
                    collection = event.get("collection") or {}
                    sequence = int(collection.get("source_sequence") or 0)
                    epoch = str(collection.get("sequence_epoch") or "")
                    gap += self._track_sequence(
                        connection, installation, product,
                        str((event.get("consent") or {}).get("scope") or "usage"),
                        str(collection.get("source_instance_id") or ""),
                        epoch, sequence, received)
                    connection.execute(
                        "INSERT INTO events(event_id, product, event_type, occurred_at,"
                        " received_at, installation_ref, source_instance_id, source_sequence,"
                        " sequence_epoch, scope, batch_id, payload)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (event_id, product, str(event.get("event_type") or ""),
                         str(event.get("occurred_at") or ""), received, installation,
                         str(collection.get("source_instance_id") or ""), sequence,
                         epoch, str((event.get("consent") or {}).get("scope") or ""),
                         batch_id, text))
                    accepted.append(event_id)
                connection.execute(
                    "INSERT INTO batches(batch_id, product, received_at, event_count,"
                    " accepted, duplicates, rejected, sequence_gap)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(batch_id) DO UPDATE SET"
                    " accepted=excluded.accepted, duplicates=excluded.duplicates,"
                    " rejected=excluded.rejected, sequence_gap=excluded.sequence_gap,"
                    " event_count=excluded.event_count",
                    (batch_id, product, received, len(payload.get("events") or []),
                     len(accepted), len(duplicates), len(rejected), gap))
        return 200, {"schema": ACK_SCHEMA, "batch_id": batch_id, "accepted": accepted,
                     "duplicates": duplicates, "rejected": rejected,
                     "sequence_gap": gap, "received_at": received}

    def _track_sequence(self, connection: sqlite3.Connection, installation: str,
                        product: str, scope: str, source_instance_id: str, epoch: str,
                        sequence: int, now: str) -> int:
        """Cursor is per source instance; installations stay device-level metadata."""
        cursor = connection.execute(
            "SELECT * FROM source_cursors WHERE source_instance_id=?",
            (source_instance_id,)).fetchone()
        previous_gap = int(cursor["gap_events"]) if cursor else 0
        connection.execute(
            "INSERT OR IGNORE INTO seen_sequences(source_instance_id, sequence) VALUES (?, ?)",
            (source_instance_id, sequence))
        seen = connection.execute(
            "SELECT COUNT(*) AS n, COALESCE(MAX(sequence),0) AS m FROM seen_sequences"
            " WHERE source_instance_id=?", (source_instance_id,)).fetchone()
        count, maximum = int(seen["n"]), int(seen["m"])
        gap = max(0, maximum - count)
        out_of_order = 1 if cursor is not None and sequence < int(cursor["last_sequence"] or 0) else 0
        if cursor is None:
            connection.execute(
                "INSERT INTO source_cursors(source_instance_id, installation_ref, product,"
                " scope, epoch, last_sequence, gap_events, out_of_order, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (source_instance_id, installation, product, scope, epoch,
                 maximum, gap, out_of_order, now))
        else:
            connection.execute(
                "UPDATE source_cursors SET installation_ref=?, product=?, scope=?, epoch=?,"
                " last_sequence=?, gap_events=?, out_of_order=out_of_order+?, updated_at=?"
                " WHERE source_instance_id=?",
                (installation, product, scope, epoch, maximum, gap, out_of_order,
                 now, source_instance_id))
        connection.execute(
            "UPDATE installations SET last_seen=?, deleted=deleted WHERE installation_ref=?",
            (now, installation))
        return max(0, gap - previous_gap)

    def create_feedback_challenge(self, installation_ref: str,
                                  payload_hash: str) -> Tuple[int, Dict[str, Any]]:
        """Issue a one-time challenge bound to one feedback payload.

        This is a liveness/replay control, not a human-verification credential:
        the caller must still complete the round-trip inside the TTL.
        """
        if not re.fullmatch(r"ir_[0-9a-f]{16,64}", str(installation_ref or "")):
            return 400, {"schema": ERROR_SCHEMA, "error": "INVALID_INSTALLATION"}
        if not re.fullmatch(r"[0-9a-f]{64}", str(payload_hash or "")):
            return 400, {"schema": ERROR_SCHEMA, "error": "INVALID_PAYLOAD_HASH"}
        now = datetime.now(timezone.utc)
        now_text = now.isoformat().replace("+00:00", "Z")
        expires_at = (now + timedelta(seconds=FEEDBACK_CHALLENGE_TTL_SECONDS)).isoformat().replace(
            "+00:00", "Z")
        with self._lock:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT deleted FROM installations WHERE installation_ref=?",
                    (installation_ref,)).fetchone()
                if row is not None and row["deleted"]:
                    return 403, {"schema": ERROR_SCHEMA, "error": "INSTALLATION_DELETED"}
                pending = connection.execute(
                    "SELECT COUNT(*) AS n FROM feedback_challenges"
                    " WHERE installation_ref=? AND used=0 AND expires_at>?",
                    (installation_ref, now_text)).fetchone()["n"]
                if int(pending or 0) >= FEEDBACK_CHALLENGE_LIMIT:
                    return 429, {"schema": ERROR_SCHEMA, "error": "TOO_MANY_CHALLENGES"}
                connection.execute(
                    "DELETE FROM feedback_challenges WHERE expires_at<=?", (now_text,))
                challenge_id = "ch_" + uuid.uuid4().hex
                nonce = uuid.uuid4().hex
                secret = uuid.uuid4().hex + uuid.uuid4().hex
                connection.execute(
                    "INSERT INTO feedback_challenges(challenge_id, installation_ref,"
                    " payload_sha256, nonce, secret, expires_at, used)"
                    " VALUES (?, ?, ?, ?, ?, ?, 0)",
                    (challenge_id, installation_ref, payload_hash, nonce, secret,
                     expires_at))
        return 200, {"schema": "ovo.feedback-challenge/1", "challenge_id": challenge_id,
                     "nonce": nonce, "secret": secret, "expires_at": expires_at,
                     "payload_sha256": payload_hash}

    def verify_feedback_challenge(self, challenge_id: str, payload_hash: str,
                                  nonce: str, token: str) -> bool:
        from . import feedback as feedback_mod
        if not re.fullmatch(r"ch_[0-9a-f]{16,64}", str(challenge_id or "")):
            return False
        now = datetime.now(timezone.utc)
        with self._lock:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT * FROM feedback_challenges WHERE challenge_id=?",
                    (challenge_id,)).fetchone()
                if row is None or int(row["used"] or 0):
                    return False
                try:
                    expires = datetime.fromisoformat(
                        str(row["expires_at"]).replace("Z", "+00:00"))
                except ValueError:
                    return False
                if expires < now:
                    return False
                if str(row["payload_sha256"]) != str(payload_hash or ""):
                    return False
                if str(row["nonce"]) != str(nonce or ""):
                    return False
                if not feedback_mod.verify(str(row["secret"]), challenge_id,
                                           str(nonce or ""), str(payload_hash or ""),
                                           str(token or "")):
                    return False
                updated = connection.execute(
                    "UPDATE feedback_challenges SET used=1"
                    " WHERE challenge_id=? AND used=0", (challenge_id,)).rowcount
        return updated == 1

    @staticmethod
    def _feedback_binding(payload: Dict[str, Any]) -> Dict[str, Any]:
        identity = payload.get("identity") or {}
        return {
            "product": payload.get("product"),
            "category": payload.get("category"),
            "rating": payload.get("rating"),
            "comment": payload.get("comment") or "",
            "task_id": identity.get("task_id"),
            "run_id": identity.get("run_id"),
        }

    def ingest_feedback(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        from ovo_acceptance import model
        from . import feedback as feedback_mod
        errors = model.validate_document(payload, "feedback_event")
        if errors:
            return 422, {"schema": ERROR_SCHEMA, "error": "INVALID_FEEDBACK",
                         "details": errors[:10]}
        issues = privacy.scan_upload_payload(payload)
        if issues:
            # A client-declared acknowledgement is not a trusted authorization.
            return 422, {"schema": ERROR_SCHEMA, "error": "SENSITIVE_CONTENT",
                         "details": issues[:5]}
        # Independent verification is a separate trust path that this Gateway
        # does not run. A client that claims it is downgraded, never trusted.
        if payload.get("confirmation") == "independently_verified":
            payload["confirmation"] = "user_confirmed"
        server_verified = (
            payload.get("confirmation_evidence") == "server_verified"
            and payload.get("confirmation") == "user_confirmed")
        if not server_verified:
            payload["confirmation_evidence"] = "client_declared"
        event_id = str(payload.get("event_id") or "")
        installation = str((payload.get("identity") or {}).get("installation_ref") or "")
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

        def existing_row():
            with self._connect() as connection:
                return connection.execute(
                    "SELECT payload FROM feedback WHERE event_id=?", (event_id,)).fetchone()

        # Duplicate ACK must win over challenge verification: a retried request
        # carries a ticket whose challenge was already consumed by the first
        # successful insert.
        existing = existing_row()
        if existing is not None:
            if existing["payload"] == text:
                return 200, {"schema": ACK_SCHEMA, "accepted": [],
                             "duplicates": [event_id], "received_at": _now()}
            return 409, {"schema": ERROR_SCHEMA, "error": "IDENTITY_CONFLICT"}

        if server_verified:
            binding_hash = feedback_mod.payload_sha256(self._feedback_binding(payload))
            if not self.verify_feedback_challenge(
                    str(payload.get("confirmation_challenge_id") or ""),
                    binding_hash,
                    str(payload.get("confirmation_nonce") or ""),
                    str(payload.get("confirmation_token") or "")):
                # A concurrent insert may have won between the two checks.
                existing = existing_row()
                if existing is not None and existing["payload"] == text:
                    return 200, {"schema": ACK_SCHEMA, "accepted": [],
                                 "duplicates": [event_id], "received_at": _now()}
                return 422, {"schema": ERROR_SCHEMA, "error": "CONFIRMATION_INVALID"}

        with self._lock:
            with self._connect() as connection:
                deleted = connection.execute(
                    "SELECT deleted FROM installations WHERE installation_ref=?",
                    (installation,)).fetchone()
                if deleted is not None and deleted["deleted"]:
                    return 403, {"schema": ERROR_SCHEMA, "error": "INSTALLATION_DELETED"}
                inserted = connection.execute(
                    "INSERT OR IGNORE INTO feedback(event_id, product, installation_ref,"
                    " category, confirmation, rating, received_at, payload)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (event_id, str(payload.get("product") or ""), installation,
                     str(payload.get("category") or ""),
                     str(payload.get("confirmation") or ""),
                     int(payload.get("rating") or 0), _now(), text)).rowcount
                if inserted == 0:
                    existing = connection.execute(
                        "SELECT payload FROM feedback WHERE event_id=?",
                        (event_id,)).fetchone()
                    if existing is not None and existing["payload"] == text:
                        return 200, {"schema": ACK_SCHEMA, "accepted": [],
                                     "duplicates": [event_id], "received_at": _now()}
                    return 409, {"schema": ERROR_SCHEMA, "error": "IDENTITY_CONFLICT"}
        return 200, {"schema": ACK_SCHEMA, "accepted": [event_id],
                     "duplicates": [], "received_at": _now()}

    def ingest_diagnostic(self, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        from ovo_acceptance import model
        errors = model.validate_document(payload, "diagnostic_bundle")
        if errors:
            return 422, {"schema": ERROR_SCHEMA, "error": "INVALID_DIAGNOSTIC",
                         "details": errors[:10]}
        issues = privacy.scan_upload_payload(payload)
        if issues:
            return 422, {"schema": ERROR_SCHEMA, "error": "PRIVACY_REJECTED",
                         "details": issues[:5]}
        body = {key: value for key, value in payload.items() if key != "content_sha256"}
        actual = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True,
                                           separators=(",", ":")).encode("utf-8")).hexdigest()
        if payload.get("content_sha256") != actual:
            return 422, {"schema": ERROR_SCHEMA, "error": "CONTENT_HASH_MISMATCH"}
        bundle_id = str(payload.get("bundle_id") or "")
        installation = str(payload.get("installation_ref") or "")
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))
        with self._lock:
            with self._connect() as connection:
                deleted = connection.execute(
                    "SELECT deleted FROM installations WHERE installation_ref=?",
                    (installation,)).fetchone()
                if deleted is not None and deleted["deleted"]:
                    return 403, {"schema": ERROR_SCHEMA, "error": "INSTALLATION_DELETED"}
                existing = connection.execute(
                    "SELECT payload FROM diagnostics WHERE bundle_id=?", (bundle_id,)).fetchone()
                if existing is not None:
                    if existing["payload"] == text:
                        return 200, {"schema": ACK_SCHEMA, "accepted": [],
                                     "duplicates": [bundle_id], "received_at": _now()}
                    return 409, {"schema": ERROR_SCHEMA, "error": "IDENTITY_CONFLICT"}
                connection.execute(
                    "INSERT INTO diagnostics(bundle_id, product, installation_ref,"
                    " received_at, payload) VALUES (?, ?, ?, ?, ?)",
                    (bundle_id, str(payload.get("product") or ""), installation,
                     _now(), text))
        return 200, {"schema": ACK_SCHEMA, "accepted": [bundle_id],
                     "duplicates": [], "received_at": _now()}

    # ------------------------------------------------------------- retention
    def delete_installation(self, installation_ref: str) -> Dict[str, Any]:
        with self._lock:
            with self._connect() as connection:
                events = connection.execute(
                    "DELETE FROM events WHERE installation_ref=?",
                    (installation_ref,)).rowcount
                feedback = connection.execute(
                    "DELETE FROM feedback WHERE installation_ref=?",
                    (installation_ref,)).rowcount
                diagnostics = connection.execute(
                    "DELETE FROM diagnostics WHERE installation_ref=?",
                    (installation_ref,)).rowcount
                connection.execute(
                    "DELETE FROM seen_sequences WHERE source_instance_id IN"
                    " (SELECT source_instance_id FROM source_cursors WHERE installation_ref=?)",
                    (installation_ref,))
                connection.execute(
                    "DELETE FROM source_cursors WHERE installation_ref=?",
                    (installation_ref,))
                connection.execute(
                    "DELETE FROM feedback_challenges WHERE installation_ref=?",
                    (installation_ref,))
                connection.execute(
                    "INSERT INTO installations(installation_ref, product, first_seen,"
                    " last_seen, last_epoch, last_sequence, gap_events, out_of_order, deleted)"
                    " VALUES (?, '', ?, ?, '', 0, 0, 0, 1)"
                    " ON CONFLICT(installation_ref) DO UPDATE SET deleted=1",
                    (installation_ref, _now(), _now()))
                connection.execute(
                    "INSERT INTO deletions(installation_ref, requested_at, events_deleted,"
                    " feedback_deleted, diagnostics_deleted) VALUES (?, ?, ?, ?, ?)"
                    " ON CONFLICT(installation_ref) DO UPDATE SET requested_at=excluded.requested_at,"
                    " events_deleted=excluded.events_deleted,"
                    " feedback_deleted=excluded.feedback_deleted,"
                    " diagnostics_deleted=excluded.diagnostics_deleted",
                    (installation_ref, _now(), events, feedback, diagnostics))
        return {"schema": "ovo.telemetry-deletion/1", "installation_ref": installation_ref,
                "events_deleted": events, "feedback_deleted": feedback,
                "diagnostics_deleted": diagnostics, "requested_at": _now()}

    def purge_retention(self, *, raw_days: int = GATEWAY_RAW_RETENTION_DAYS,
                        feedback_days: int = GATEWAY_FEEDBACK_RETENTION_DAYS) -> Dict[str, int]:
        now = datetime.now(timezone.utc)
        now_text = now.isoformat().replace("+00:00", "Z")
        raw_cutoff = (now - timedelta(days=raw_days)).isoformat().replace("+00:00", "Z")
        feedback_cutoff = (now - timedelta(days=feedback_days)).isoformat().replace("+00:00", "Z")
        with self._lock:
            with self._connect() as connection:
                events = connection.execute(
                    "DELETE FROM events WHERE received_at<?", (raw_cutoff,)).rowcount
                diagnostics = connection.execute(
                    "DELETE FROM diagnostics WHERE received_at<?", (raw_cutoff,)).rowcount
                feedback = connection.execute(
                    "DELETE FROM feedback WHERE received_at<?", (feedback_cutoff,)).rowcount
                batches = connection.execute(
                    "DELETE FROM batches WHERE received_at<?", (raw_cutoff,)).rowcount
                challenges = connection.execute(
                    "DELETE FROM feedback_challenges WHERE expires_at<=?",
                    (now_text,)).rowcount
                old_sources = connection.execute(
                    "SELECT source_instance_id FROM source_cursors WHERE updated_at<?",
                    (raw_cutoff,)).fetchall()
                for row in old_sources:
                    connection.execute(
                        "DELETE FROM seen_sequences WHERE source_instance_id=?",
                        (row["source_instance_id"],))
                cursors = connection.execute(
                    "DELETE FROM source_cursors WHERE updated_at<?", (raw_cutoff,)).rowcount
                # Keep deletion tombstones; drop stale device metadata that no
                # longer carries replay protection. Legacy per-product sequence
                # columns are cleared so they cannot resurface as shared state.
                installations = connection.execute(
                    "DELETE FROM installations WHERE deleted=0 AND last_seen<?",
                    (raw_cutoff,)).rowcount
                connection.execute(
                    "UPDATE installations SET last_epoch='', last_sequence=0,"
                    " gap_events=0, out_of_order=0 WHERE deleted=1")
        return {"events_deleted": events, "diagnostics_deleted": diagnostics,
                "feedback_deleted": feedback,
                "batches_deleted": batches, "cursors_deleted": cursors,
                "challenges_deleted": challenges,
                "installations_deleted": installations,
                "raw_cutoff": raw_cutoff, "feedback_cutoff": feedback_cutoff}

    # ----------------------------------------------------------------- state
    def rate_hit(self, tenant: str, limit: int, *, window_seconds: int = 60) -> bool:
        """Durable per-tenant fixed-window limiter; the key is hashed before storage."""
        import time
        tenant = hashlib.sha256(str(tenant).encode("utf-8")).hexdigest()[:32]
        window = int(time.time() // window_seconds)
        with self._lock:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO rate_limits(tenant, window_start, count) VALUES (?, ?, 1)"
                    " ON CONFLICT(tenant, window_start) DO UPDATE SET count=count+1",
                    (tenant, window))
                row = connection.execute(
                    "SELECT count FROM rate_limits WHERE tenant=? AND window_start=?",
                    (tenant, window)).fetchone()
                if connection.execute(
                        "SELECT COUNT(*) AS n FROM rate_limits").fetchone()["n"] > 10000:
                    connection.execute("DELETE FROM rate_limits WHERE window_start<?",
                                       (window - 10,))
                return int(row["count"] or 0) <= limit

    def stats(self) -> Dict[str, Any]:
        with self._connect() as connection:
            events = connection.execute("SELECT COUNT(*) AS n FROM events").fetchone()["n"]
            batches = connection.execute("SELECT COUNT(*) AS n FROM batches").fetchone()["n"]
            feedback = connection.execute("SELECT COUNT(*) AS n FROM feedback").fetchone()["n"]
            diagnostics = connection.execute("SELECT COUNT(*) AS n FROM diagnostics").fetchone()["n"]
            installations = connection.execute(
                "SELECT COUNT(*) AS n FROM installations WHERE deleted=0").fetchone()["n"]
            gaps = connection.execute(
                "SELECT COALESCE(SUM(gap_events),0) AS n FROM source_cursors").fetchone()["n"]
            by_product = {row["product"]: row["n"] for row in connection.execute(
                "SELECT product, COUNT(*) AS n FROM events GROUP BY product")}
        return {
            "schema": "ovo.telemetry-gateway-stats/1",
            "events": events, "batches": batches, "feedback": feedback,
            "diagnostics": diagnostics, "participating_installations": installations,
            "sequence_gap_events": gaps, "events_by_product": by_product,
        }

    def dashboard_snapshot(self, *, days: int = 30, limit: int = 10000) -> Dict[str, Any]:
        """Aggregate what the Gateway already has; never joins an Operation."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(days))).isoformat().replace(
            "+00:00", "Z")
        with self._connect() as connection:
            event_rows = connection.execute(
                "SELECT product, event_type, payload FROM events"
                " WHERE received_at>=? ORDER BY received_at DESC LIMIT ?",
                (cutoff, int(limit))).fetchall()
            feedback_rows = connection.execute(
                "SELECT product, category, confirmation, payload FROM feedback"
                " WHERE received_at>=?", (cutoff,)).fetchall()
            diagnostic_rows = connection.execute(
                "SELECT product, payload FROM diagnostics WHERE received_at>=?",
                (cutoff,)).fetchall()
            cursors = connection.execute(
                "SELECT product, scope, gap_events, out_of_order FROM source_cursors").fetchall()
            installations = connection.execute(
                "SELECT COUNT(*) AS n FROM installations WHERE deleted=0").fetchone()["n"]
            batches = connection.execute(
                "SELECT COUNT(*) AS n FROM batches WHERE received_at>=?",
                (cutoff,)).fetchone()["n"]

        by_product: Dict[str, Dict[str, Any]] = {}
        event_types: Counter = Counter()
        failures: List[Dict[str, Any]] = []
        drops = 0
        for row in event_rows:
            product = str(row["product"] or "unknown")
            bucket = by_product.setdefault(product, {
                "events": 0, "feedback": 0, "diagnostics": 0,
                "gap_events": 0, "out_of_order": 0})
            bucket["events"] += 1
            event_types[str(row["event_type"] or "unknown")] += 1
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                continue
            collection = payload.get("collection") or {}
            drops += int(collection.get("dropped_since_last_report") or 0)
            execution = payload.get("execution") or {}
            status = str(execution.get("status") or "")
            if status in ("failed", "blocked") and len(failures) < 20:
                failures.append({
                    "occurred_at": str(payload.get("occurred_at") or ""),
                    "product": product,
                    "event_type": str(payload.get("event_type") or ""),
                    "capability_id": str(payload.get("capability_id") or ""),
                    "error_code": str(execution.get("error_code") or ""),
                    "status": status,
                })

        feedback_categories: Counter = Counter()
        feedback_evidence: Counter = Counter()
        for row in feedback_rows:
            product = str(row["product"] or "unknown")
            bucket = by_product.setdefault(product, {
                "events": 0, "feedback": 0, "diagnostics": 0,
                "gap_events": 0, "out_of_order": 0})
            bucket["feedback"] += 1
            feedback_categories[str(row["category"] or "unknown")] += 1
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                payload = {}
            feedback_evidence[str(payload.get("confirmation_evidence") or "client_declared")] += 1

        diagnostic_status: Counter = Counter()
        for row in diagnostic_rows:
            product = str(row["product"] or "unknown")
            bucket = by_product.setdefault(product, {
                "events": 0, "feedback": 0, "diagnostics": 0,
                "gap_events": 0, "out_of_order": 0})
            bucket["diagnostics"] += 1
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                payload = {}
            diagnostic_status[str(payload.get("status") or "unknown")] += 1

        for row in cursors:
            product = str(row["product"] or "unknown")
            bucket = by_product.setdefault(product, {
                "events": 0, "feedback": 0, "diagnostics": 0,
                "gap_events": 0, "out_of_order": 0})
            bucket["gap_events"] += int(row["gap_events"] or 0)
            bucket["out_of_order"] += int(row["out_of_order"] or 0)

        return {
            "generated_at": _now(),
            "window_days": int(days),
            "truncated": len(event_rows) >= int(limit),
            "totals": {
                "events": len(event_rows),
                "batches": int(batches or 0),
                "feedback": len(feedback_rows),
                "diagnostics": len(diagnostic_rows),
                "participating_installations": int(installations or 0),
                "sequence_gap_events": sum(int(row["gap_events"] or 0) for row in cursors),
                "dropped_since_last_report": drops,
            },
            "by_product": by_product,
            "event_types": event_types.most_common(20),
            "feedback": {
                "by_category": dict(feedback_categories),
                "by_evidence": dict(feedback_evidence),
            },
            "diagnostics": {"by_status": dict(diagnostic_status)},
            "recent_failures": failures,
        }

    def eval_candidates(self, *, limit: int = 50) -> List[Dict[str, Any]]:
        """Extract review candidates; never promote them to benchmark cases."""
        candidates: List[Dict[str, Any]] = []
        with self._connect() as connection:
            feedback_rows = connection.execute(
                "SELECT event_id, product, category, rating, confirmation, received_at,"
                " payload FROM feedback ORDER BY received_at DESC LIMIT ?",
                (int(limit),)).fetchall()
            event_rows = connection.execute(
                "SELECT event_id, product, event_type, occurred_at, payload FROM events"
                " WHERE event_type IN ('capability.failed','capability.blocked')"
                " ORDER BY received_at DESC LIMIT ?", (int(limit),)).fetchall()
            diagnostic_rows = connection.execute(
                "SELECT bundle_id, product, received_at, payload FROM diagnostics"
                " ORDER BY received_at DESC LIMIT ?", (int(limit),)).fetchall()

        for row in feedback_rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                payload = {}
            identity = payload.get("identity") or {}
            context = payload.get("context") or {}
            consent = payload.get("consent") or {}
            evidence = str(payload.get("confirmation_evidence") or "client_declared")
            candidates.append({
                "kind": "feedback",
                "source_ref": "telemetry:feedback:%s" % row["event_id"],
                "product": str(row["product"] or "unknown"),
                "summary": "%s feedback: %s rating=%s evidence=%s error=%s" % (
                    row["product"], row["category"], row["rating"], evidence,
                    context.get("error_code") or "none"),
                "consent_ref": str(consent.get("grant_ref") or "telemetry_consent_unknown"),
                "task_id": identity.get("task_id"),
                "run_id": identity.get("run_id"),
                "observed_at": str(payload.get("occurred_at") or row["received_at"]),
            })
        for row in event_rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                payload = {}
            identity = payload.get("identity") or {}
            execution = payload.get("execution") or {}
            consent = payload.get("consent") or {}
            candidates.append({
                "kind": "event",
                "source_ref": "telemetry:event:%s" % row["event_id"],
                "product": str(row["product"] or "unknown"),
                "summary": "%s %s capability=%s error=%s" % (
                    row["product"], row["event_type"],
                    payload.get("capability_id") or "unknown",
                    execution.get("error_code") or "none"),
                "consent_ref": str(consent.get("grant_ref") or "telemetry_consent_unknown"),
                "task_id": identity.get("task_id"),
                "run_id": identity.get("run_id"),
                "observed_at": str(payload.get("occurred_at") or row["occurred_at"]),
            })
        for row in diagnostic_rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                payload = {}
            execution = payload.get("execution") or {}
            candidates.append({
                "kind": "diagnostic",
                "source_ref": "telemetry:diagnostic:%s" % row["bundle_id"],
                "product": str(row["product"] or "unknown"),
                "summary": "%s diagnostic: status=%s failed_stage=%s" % (
                    row["product"], payload.get("status") or "unknown",
                    execution.get("failed_stage") or "unknown"),
                "consent_ref": str((payload.get("consent") or {}).get(
                    "grant_ref") or "telemetry_consent_unknown"),
                "task_id": (payload.get("identity") or {}).get("task_id"),
                "run_id": (payload.get("identity") or {}).get("run_id"),
                "observed_at": str(payload.get("created_at") or row["received_at"]),
            })
        candidates.sort(key=lambda item: item["observed_at"], reverse=True)
        return candidates[:int(limit)]

    def get_event(self, event_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            row = connection.execute("SELECT payload FROM events WHERE event_id=?",
                                     (event_id,)).fetchone()
        return json.loads(row["payload"]) if row else None

    def list_events(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload FROM events ORDER BY received_at DESC LIMIT ?",
                (int(limit),)).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def installation_state(self, installation_ref: str) -> Optional[Dict[str, Any]]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM installations WHERE installation_ref=?",
                (installation_ref,)).fetchone()
        return dict(row) if row else None


class TelemetryGateway:
    def __init__(self, store: GatewayStore, *, project_keys: Iterable[str] = (),
                 admin_token: str = "", allow_anonymous: bool = False,
                 rate_limit_per_minute: int = 240):
        self.store = store
        self.project_keys = {str(value) for value in project_keys if value}
        self.admin_token = admin_token or ""
        self.allow_anonymous = bool(allow_anonymous)
        self.rate_limit = int(rate_limit_per_minute)
        self._rate: Dict[str, list] = {}

    def _token(self, headers: Dict[str, str]) -> str:
        header = headers.get("authorization") or headers.get("Authorization") or ""
        return header[7:].strip() if header.lower().startswith("bearer ") else ""

    def _authorized(self, headers: Dict[str, str]) -> bool:
        if not self.project_keys:
            return self.allow_anonymous
        return self._token(headers) in self.project_keys

    def _admin(self, headers: Dict[str, str]) -> bool:
        if not self.admin_token:
            return False
        return self._token(headers) == self.admin_token

    def _rate_ok(self, key: str) -> bool:
        if self.rate_limit <= 0:
            return True
        return self.store.rate_hit(key, self.rate_limit)

    def dispatch(self, method: str, path: str, headers: Dict[str, str],
                 body: bytes) -> Tuple[int, Dict[str, Any]]:
        try:
            if method == "GET" and path == "/healthz":
                return 200, {"schema": "ovo.telemetry-health/1", "status": "ok"}
            if method == "GET" and path == "/v1/stats":
                if not self.admin_token:
                    return 503, {"schema": ERROR_SCHEMA, "error": "ADMIN_DISABLED"}
                if not self._admin(headers):
                    return 401, {"schema": ERROR_SCHEMA, "error": "ADMIN_REQUIRED"}
                return 200, self.store.stats()
            if method == "DELETE" and path.startswith("/v1/installations/"):
                if not self.admin_token:
                    return 503, {"schema": ERROR_SCHEMA, "error": "ADMIN_DISABLED"}
                if not self._admin(headers):
                    return 401, {"schema": ERROR_SCHEMA, "error": "ADMIN_REQUIRED"}
                ref = path.rsplit("/", 1)[-1].strip()
                if not re.fullmatch(r"ir_[0-9a-f]{16,64}", ref):
                    return 400, {"schema": ERROR_SCHEMA, "error": "INVALID_INSTALLATION"}
                return 200, self.store.delete_installation(ref)
            if method != "POST":
                return 405, {"schema": ERROR_SCHEMA, "error": "METHOD_NOT_ALLOWED"}
            if len(body) > GATEWAY_MAX_BODY_BYTES:
                return 413, {"schema": ERROR_SCHEMA, "error": "BODY_TOO_LARGE"}
            if not self.project_keys and not self.allow_anonymous:
                return 503, {"schema": ERROR_SCHEMA, "error": "INGESTION_DISABLED"}
            if not self._authorized(headers):
                return 401, {"schema": ERROR_SCHEMA, "error": "PROJECT_KEY_REQUIRED"}
            if not self._rate_ok(self._token(headers) or "anonymous"):
                return 429, {"schema": ERROR_SCHEMA, "error": "RATE_LIMITED"}
            try:
                payload = json.loads(body.decode("utf-8")) if body else {}
            except (ValueError, UnicodeDecodeError):
                return 400, {"schema": ERROR_SCHEMA, "error": "INVALID_JSON"}
            if not isinstance(payload, dict):
                return 400, {"schema": ERROR_SCHEMA, "error": "INVALID_BODY"}
            if path == "/v1/feedback/challenge":
                from . import feedback as feedback_mod
                try:
                    expected = feedback_mod.payload_sha256(payload)
                except (TypeError, ValueError):
                    return 422, {"schema": ERROR_SCHEMA,
                                 "error": "INVALID_FEEDBACK_BINDING"}
                if payload.get("payload_sha256") != expected:
                    return 422, {"schema": ERROR_SCHEMA,
                                 "error": "PAYLOAD_HASH_MISMATCH"}
                return self.store.create_feedback_challenge(
                    str(payload.get("installation_ref") or ""), expected)
            if path == "/v1/telemetry/batches":
                return self.store.ingest_batch(payload)
            if path == "/v1/feedback":
                return self.store.ingest_feedback(payload)
            if path == "/v1/diagnostics":
                return self.store.ingest_diagnostic(payload)
            return 404, {"schema": ERROR_SCHEMA, "error": "NOT_FOUND"}
        except Exception as error:  # the gateway must not leak internals
            return 500, {"schema": ERROR_SCHEMA, "error": "INTERNAL",
                         "detail": type(error).__name__}


def make_handler(gateway: TelemetryGateway):
    class Handler(BaseHTTPRequestHandler):
        server_version = "OVOTelemetry/1.0"
        sys_version = ""

        def log_message(self, fmt, *args):  # keep stdout clean in tests/tools
            return

        def _respond(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > GATEWAY_MAX_BODY_BYTES:
                self.send_response(413)
                self.send_header("Content-Type", "application/json")
                body = json.dumps({"schema": ERROR_SCHEMA, "error": "BODY_TOO_LARGE"}).encode()
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = self.rfile.read(length) if length else b""
            headers = {key: value for key, value in self.headers.items()}
            status, payload = gateway.dispatch(self.command, self.path.split("?")[0],
                                               headers, body)
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        do_GET = _respond
        do_POST = _respond
        do_DELETE = _respond

    return Handler


def build_server(gateway: TelemetryGateway, *, host: str = "127.0.0.1",
                 port: int = 0) -> ThreadingHTTPServer:
    loopback = host in ("127.0.0.1", "localhost", "::1")
    if not loopback:
        if not gateway.project_keys:
            raise ValueError("non-loopback gateway requires at least one project key")
        if not gateway.admin_token:
            raise ValueError("non-loopback gateway requires an admin token")
        if gateway.allow_anonymous:
            raise ValueError("anonymous ingestion is loopback-only")
    return ThreadingHTTPServer((host, port), make_handler(gateway))


def run_gateway(db_path, *, host: str = "127.0.0.1", port: int = 8787,
                project_keys: Iterable[str] = (), admin_token: str = "",
                allow_anonymous: bool = False) -> None:
    loopback = host in ("127.0.0.1", "localhost", "::1")
    if not loopback and (not project_keys or not admin_token):
        raise ValueError("non-loopback gateway requires project keys and an admin token")
    server = build_server(TelemetryGateway(GatewayStore(db_path),
                                           project_keys=project_keys,
                                           admin_token=admin_token,
                                           allow_anonymous=allow_anonymous),
                          host=host, port=port)
    try:
        server.serve_forever()
    finally:
        server.server_close()
