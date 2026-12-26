"""Shared NIST SP 800-63B intent-binding & human-presence verification helpers.

Complements product-level Ed25519 receipt signing (e.g. ``Resovo/resovo/human_auth.py``
and ``Adovo/adovo/pace/approval_authority.py``) with three common guards:
1. Canonical ``intent_digest`` binding action, target, amount, currency, expiry, payload.
2. Rejection of ``synthetic_test`` watermarks on live/production write paths.
3. Interactive ``/dev/tty`` presence check (never spoofed by env vars or pipes).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

SYNTHETIC_WATERMARK = "synthetic_test"


def canonical_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compute_intent_digest(
    *,
    action: str,
    target: str,
    amount: Any = 0,
    currency: str = "",
    expires_at: str = "",
    payload: Optional[Mapping[str, Any]] = None,
) -> str:
    body = {
        "action": str(action or "").strip(),
        "target": str(target or "").strip(),
        "amount": amount,
        "currency": str(currency or "").strip().upper(),
        "expires_at": str(expires_at or "").strip(),
        "payload": dict(payload or {}),
    }
    digest = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def is_interactive_tty() -> bool:
    """Return True only when a real controlling terminal is attached."""
    try:
        if sys.stdin is not None and sys.stdin.isatty():
            return True
    except Exception:
        pass
    if os.name != "nt":
        try:
            with open("/dev/tty", "r", encoding="utf-8") as handle:
                return handle.isatty()
        except OSError:
            return False
    return False


def _parse_iso(value: str) -> Optional[datetime]:
    raw = str(value or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def verify_approval_for_write(
    approval: Mapping[str, Any],
    *,
    expected_action: str,
    expected_target: str,
    expected_amount: Any = 0,
    expected_currency: str = "",
    expected_expires_at: Optional[str] = None,
    expected_payload: Optional[Mapping[str, Any]] = None,
    live_mode: bool = True,
    require_tty: bool = False,
    require_verified_issuer: bool = True,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Verify an approval record before a live or privileged write.

    This helper NEVER grants write permission on its own: when
    ``require_verified_issuer=True`` (default), the caller must supply a
    cryptographically verified issuer attestation from the product verifier
    (e.g. Ed25519 receipt verification in Resovo/Adovo).
    """
    reasons: List[str] = []
    if not isinstance(approval, Mapping):
        return {"ok": False, "reasons": ["approval_not_object"], "expected_digest": ""}

    if live_mode and (
        approval.get("synthetic_test") is True
        or approval.get("watermark") == SYNTHETIC_WATERMARK
        or approval.get("trust_domain") == SYNTHETIC_WATERMARK
    ):
        reasons.append("synthetic_test_watermark_rejected_in_live_mode")

    if approval.get("self_signed") is True or approval.get("issuer_role") == "agent":
        reasons.append("agent_self_sign_not_allowed")

    if live_mode and require_verified_issuer and approval.get("issuer_verified") is not True:
        reasons.append("issuer_not_cryptographically_verified")

    expires_raw = str(expected_expires_at if expected_expires_at is not None else approval.get("expires_at") or "")
    exp_dt = _parse_iso(expires_raw)
    current = now or datetime.now(timezone.utc)
    if exp_dt is None:
        reasons.append("missing_or_invalid_expires_at")
    elif exp_dt <= current:
        reasons.append("approval_expired")

    expected_digest = compute_intent_digest(
        action=expected_action,
        target=expected_target,
        amount=expected_amount,
        currency=expected_currency,
        expires_at=expires_raw,
        payload=expected_payload,
    )
    actual_digest = str(approval.get("intent_digest") or "").strip()
    if not actual_digest:
        reasons.append("missing_intent_digest")
    elif actual_digest != expected_digest:
        reasons.append("intent_digest_mismatch")

    if require_tty and not is_interactive_tty():
        reasons.append("interactive_tty_required")

    return {
        "ok": not reasons,
        "reasons": reasons,
        "expected_digest": expected_digest,
    }
