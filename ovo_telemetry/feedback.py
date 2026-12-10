"""One-time, server-witnessed confirmation challenges for feedback.

The challenge proves that the submitting process completed a live round-trip
with the Gateway for this exact payload, within a short TTL, and that the
payload was not replayed. It does **not** prove that a human typed the phrase:
an autonomous agent can complete the same round-trip. ``confirmation_evidence``
therefore stays at ``server_verified``; only a separate human-facing verifier
may ever produce ``independent``.
"""
from __future__ import annotations

import hashlib
import hmac
from typing import Any, Dict


def payload_sha256(payload: Dict[str, Any]) -> str:
    """Bind a confirmation to the fields a reviewer can actually see.

    Keep this function as the single field list used by the client, the CLI and
    the Gateway; any drift would make a valid ticket fail verification.
    """
    comment = str(payload.get("comment") or "")
    body = {
        "product": str(payload.get("product") or ""),
        "category": str(payload.get("category") or ""),
        "rating": int(payload.get("rating") or 0),
        "comment_sha256": hashlib.sha256(comment.encode("utf-8")).hexdigest(),
        "task_id": str(payload.get("task_id") or ""),
        "run_id": str(payload.get("run_id") or ""),
    }
    raw = "|".join("%s=%s" % (key, body[key]) for key in sorted(body))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def confirmation_token(secret: str, challenge_id: str, nonce: str,
                       payload_hash: str) -> str:
    message = "%s|%s|%s" % (challenge_id, nonce, payload_hash)
    return hmac.new(bytes.fromhex(secret), message.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def verify(secret: str, challenge_id: str, nonce: str,
           payload_hash: str, token: str) -> bool:
    try:
        expected = confirmation_token(secret, challenge_id, nonce, payload_hash)
    except ValueError:
        return False
    return bool(token) and hmac.compare_digest(expected, str(token))
