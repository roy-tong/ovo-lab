"""Identifier rules: different scopes get different identifiers.

``event_id`` is a UUIDv4; W3C trace and span ids are lowercase hex; the install
reference is a rotating HMAC of a device-local secret, so a permanent cross-
product user id never leaves the machine.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Optional

_HEX = re.compile(r"^[0-9a-f]+$")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: Optional[datetime] = None) -> str:
    return (value or utc_now()).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def sequence_epoch(value: Optional[datetime] = None) -> str:
    return (value or utc_now()).astimezone(timezone.utc).strftime("%Y-%m")


def new_event_id() -> str:
    return str(uuid.uuid4())


def new_batch_id() -> str:
    return "bat_" + str(uuid.uuid4())


def new_diagnostic_id() -> str:
    return "diag_" + str(uuid.uuid4())


def new_session_id() -> str:
    return "ses_" + uuid.uuid4().hex


def new_invocation_id() -> str:
    return "inv_" + uuid.uuid4().hex


def new_source_instance_id() -> str:
    return "si_" + uuid.uuid4().hex


def new_attempt_id() -> str:
    return "att_" + uuid.uuid4().hex[:24]


def new_trace_id() -> str:
    # W3C forbids an all-zero trace id.
    while True:
        value = secrets.token_hex(16)
        if value != "0" * 32:
            return value


def new_span_id() -> str:
    while True:
        value = secrets.token_hex(8)
        if value != "0" * 16:
            return value


def new_installation_secret() -> str:
    return secrets.token_hex(32)


def installation_ref(secret: str, epoch: Optional[str] = None) -> str:
    """A monthly pseudonym: stable within a month, unlinkable across months."""
    key = bytes.fromhex(secret) if re.fullmatch(r"[0-9a-f]{64}", secret or "") else (secret or "").encode("utf-8")
    label = ("ovo-install:" + (epoch or sequence_epoch())).encode("utf-8")
    return "ir_" + hmac.new(key, label, hashlib.sha256).hexdigest()[:32]


def validate_trace_id(value: str) -> bool:
    return isinstance(value, str) and bool(_HEX.fullmatch(value)) and 16 <= len(value) <= 32


def validate_span_id(value: str) -> bool:
    return isinstance(value, str) and bool(_HEX.fullmatch(value)) and 8 <= len(value) <= 16


def traceparent(trace_id: str, span_id: str, sampled: bool = True) -> str:
    if not validate_trace_id(trace_id) or not validate_span_id(span_id):
        raise ValueError("invalid trace or span id")
    return "00-%s-%s-%s" % (trace_id, span_id, "01" if sampled else "00")


def parse_traceparent(value: str) -> Optional[dict]:
    parts = str(value or "").strip().split("-")
    if len(parts) != 4 or parts[0] not in ("00", "01"):
        return None
    trace_id, span_id, flags = parts[1], parts[2], parts[3]
    if not validate_trace_id(trace_id) or not validate_span_id(span_id):
        return None
    if trace_id == "0" * 32 or span_id == "0" * 16:
        return None
    if not re.fullmatch(r"[0-9a-f]{2}", flags):
        return None
    return {"trace_id": trace_id, "span_id": span_id,
            "sampled": bool(int(flags, 16) & 1)}


def new_secret_file(path) -> str:
    """Write a device-local secret with owner-only permissions."""
    from pathlib import Path
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    value = new_installation_secret()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(str(target), flags, 0o600)
    try:
        os.write(fd, value.encode("utf-8"))
    finally:
        os.close(fd)
    return value


def read_or_create_secret(path) -> str:
    from pathlib import Path
    target = Path(path)
    if target.is_file():
        value = target.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"[0-9a-f]{64}", value):
            return value
        raise ValueError("installation key is corrupt: %s" % target)
    return new_secret_file(target)
