from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest import TestCase

from ovo_acceptance import human_presence


class RedteamSelfSignBlockedTest(TestCase):
    def test_valid_human_bound_approval_passes_without_tty_flag(self) -> None:
        now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
        expires = (now + timedelta(minutes=10)).isoformat()
        digest = human_presence.compute_intent_digest(
            action="budget_shift",
            target="meta:acct_123",
            amount=500,
            currency="USD",
            expires_at=expires,
            payload={"reason": "test"},
        )
        res = human_presence.verify_approval_for_write(
            {"intent_digest": digest, "expires_at": expires, "issuer_role": "owner", "issuer_verified": True},
            expected_action="budget_shift",
            expected_target="meta:acct_123",
            expected_amount=500,
            expected_currency="USD",
            expected_payload={"reason": "test"},
            live_mode=True,
            require_tty=False,
            now=now,
        )
        self.assertTrue(res["ok"], res)

        # Plain dict without cryptographic issuer attestation must be blocked in live mode.
        unverified = human_presence.verify_approval_for_write(
            {"intent_digest": digest, "expires_at": expires, "issuer_role": "owner"},
            expected_action="budget_shift",
            expected_target="meta:acct_123",
            expected_amount=500,
            expected_currency="USD",
            expected_payload={"reason": "test"},
            live_mode=True,
            require_tty=False,
            now=now,
        )
        self.assertFalse(unverified["ok"])
        self.assertIn("issuer_not_cryptographically_verified", unverified["reasons"])

    def test_synthetic_watermark_and_self_sign_blocked_in_live_mode(self) -> None:
        now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
        expires = (now + timedelta(minutes=10)).isoformat()
        digest = human_presence.compute_intent_digest(
            action="budget_shift", target="meta:acct_123", amount=500, currency="USD", expires_at=expires
        )
        res = human_presence.verify_approval_for_write(
            {
                "intent_digest": digest,
                "expires_at": expires,
                "watermark": "synthetic_test",
                "self_signed": True,
                "issuer_role": "agent",
            },
            expected_action="budget_shift",
            expected_target="meta:acct_123",
            expected_amount=500,
            expected_currency="USD",
            live_mode=True,
            now=now,
        )
        self.assertFalse(res["ok"])
        self.assertIn("synthetic_test_watermark_rejected_in_live_mode", res["reasons"])
        self.assertIn("agent_self_sign_not_allowed", res["reasons"])

    def test_tampered_amount_and_expired_token_blocked(self) -> None:
        now = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
        expires = (now - timedelta(minutes=1)).isoformat()
        digest = human_presence.compute_intent_digest(
            action="budget_shift", target="meta:acct_123", amount=100, currency="USD", expires_at=expires
        )
        res = human_presence.verify_approval_for_write(
            {"intent_digest": digest, "expires_at": expires},
            expected_action="budget_shift",
            expected_target="meta:acct_123",
            expected_amount=9999,
            expected_currency="USD",
            now=now,
        )
        self.assertFalse(res["ok"])
        self.assertIn("approval_expired", res["reasons"])
        self.assertIn("intent_digest_mismatch", res["reasons"])
