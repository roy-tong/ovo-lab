"""Unit tests for ovo_acceptance.risk_policy (OVO-03)."""
from __future__ import annotations

import unittest

from ovo_acceptance import risk_policy as rp
from ovo_acceptance import verdicts


class RiskPolicyTest(unittest.TestCase):
    def test_four_tiers_and_policy_fields(self):
        self.assertEqual(("low", "standard", "elevated", "high"), rp.RISK_TIERS)
        required_keys = {
            "tier",
            "auto_deliver",
            "require_topic_confirmation",
            "require_evidence_gate",
            "require_human_approval",
            "require_signed_authorization",
            "require_independent_verification",
            "require_external_receipt",
            "block_on_warnings",
            "allow_editable_delivery",
            "audit_log_always",
        }
        for tier in rp.RISK_TIERS:
            policy = rp.policy_for(tier)
            self.assertEqual(required_keys, set(policy.keys()))
            self.assertTrue(policy["audit_log_always"])

        self.assertTrue(rp.policy_for("low")["auto_deliver"])
        self.assertFalse(rp.policy_for("standard")["auto_deliver"])
        self.assertTrue(rp.policy_for("elevated")["require_signed_authorization"])
        self.assertTrue(rp.policy_for("elevated")["require_external_receipt"])
        self.assertTrue(rp.policy_for("high")["require_independent_verification"])
        self.assertTrue(rp.policy_for("high")["block_on_warnings"])
        self.assertFalse(rp.policy_for("high")["allow_editable_delivery"])

    def test_policy_for_rejects_unknown_tier(self):
        with self.assertRaises(ValueError):
            rp.policy_for("critical")

    def test_classify_risk_deterministic_and_monotonic(self):
        self.assertEqual("low", rp.classify_risk("private_polish"))
        self.assertEqual("low", rp.classify_risk("internal_deck"))
        self.assertEqual("low", rp.classify_risk("material_organize"))

        self.assertEqual("standard", rp.classify_risk("industry_analysis"))
        self.assertEqual("standard", rp.classify_risk("public_article"))
        self.assertEqual("standard", rp.classify_risk("product_spec"))

        self.assertEqual("elevated", rp.classify_risk("external_marketing"))
        self.assertEqual("elevated", rp.classify_risk("account_ops"))
        self.assertEqual("elevated", rp.classify_risk("product_investment"))

        self.assertEqual("high", rp.classify_risk("payment"))
        self.assertEqual("high", rp.classify_risk("procurement_dispute"))
        self.assertEqual("high", rp.classify_risk("irreversible_action"))

        # Unknown defaults safely to standard
        self.assertEqual("standard", rp.classify_risk("unknown_future_kind"))

        # Escalation flags monotonically raise risk tier
        self.assertEqual("standard", rp.classify_risk("private_polish", public_facing=True))
        self.assertEqual("elevated", rp.classify_risk("private_polish", external_write=True))
        self.assertEqual("high", rp.classify_risk("private_polish", financial=True))
        self.assertEqual("high", rp.classify_risk("industry_analysis", irreversible=True))
        # Flags never lower an already high tier
        self.assertEqual("high", rp.classify_risk("payment", external_write=False, financial=False))

    def test_low_tier_separates_logging_warnings_and_blocking(self):
        checks = [
            {"id": "tone", "verdict": "PASS", "detail": "clean"},
            {"id": "citation", "verdict": "PASS_WITH_GAP", "detail": "1 missing link"},
            {"id": "optional_probe", "verdict": "UNCHECKED", "detail": "skipped"},
        ]
        res = rp.evaluate_risk_gate("low", checks)
        self.assertEqual("ovo.risk-policy/1", res["schema"])
        self.assertIn(res["verdict"], verdicts.CANONICAL)
        self.assertEqual("PASS_WITH_GAP", res["verdict"])
        self.assertTrue(res["allowed"])
        self.assertTrue(res["can_auto_deliver"])
        # All 3 checks + 5 gate evaluations logged unconditionally
        self.assertEqual(8, len(res["logging_items"]))
        self.assertEqual(2, len(res["display_warnings"]))
        self.assertEqual([], res["blocking_reasons"])

    def test_standard_tier_gates_confirmation_and_evidence(self):
        checks = [{"id": "evidence", "verdict": "PASS"}]
        blocked = rp.evaluate_risk_gate("standard", checks, has_confirmation=False)
        self.assertFalse(blocked["allowed"])
        self.assertEqual("BLOCKED", blocked["verdict"])
        self.assertTrue(
            any(r["code"] == "missing_topic_confirmation" for r in blocked["blocking_reasons"])
        )

        # With confirmation and only warnings -> allowed with PASS_WITH_GAP
        warn_checks = [{"id": "style", "verdict": "PASS_WITH_GAP", "detail": "minor gap"}]
        ok = rp.evaluate_risk_gate("standard", warn_checks, has_confirmation=True)
        self.assertTrue(ok["allowed"])
        self.assertFalse(ok["can_auto_deliver"])
        self.assertEqual("PASS_WITH_GAP", ok["verdict"])
        self.assertEqual(1, len(ok["display_warnings"]))
        self.assertEqual([], ok["blocking_reasons"])

        # Unchecked evidence blocks standard tier and maps to UNPROVEN
        unchecked = rp.evaluate_risk_gate(
            "standard",
            [{"id": "evidence", "verdict": "UNCHECKED"}],
            has_confirmation=True,
        )
        self.assertFalse(unchecked["allowed"])
        self.assertEqual("UNPROVEN", unchecked["verdict"])
        self.assertEqual("UNCHECKED", unchecked["check_verdict"])

    def test_elevated_and_high_tier_enforcement(self):
        checks = [{"id": "policy", "verdict": "PASS"}]
        elevated_missing = rp.evaluate_risk_gate(
            "elevated",
            checks,
            has_confirmation=True,
            has_signed_authorization=False,
            has_external_receipt=False,
        )
        self.assertFalse(elevated_missing["allowed"])
        self.assertEqual("BLOCKED", elevated_missing["verdict"])
        codes = {r["code"] for r in elevated_missing["blocking_reasons"]}
        self.assertIn("missing_signed_authorization", codes)
        self.assertIn("missing_external_receipt", codes)

        elevated_ok = rp.evaluate_risk_gate(
            "elevated",
            checks,
            has_confirmation=True,
            has_signed_authorization=True,
            has_external_receipt=True,
        )
        self.assertTrue(elevated_ok["allowed"])
        self.assertEqual("PASS", elevated_ok["verdict"])

        # High tier requires independent verification AND blocks on warnings
        high_warn = rp.evaluate_risk_gate(
            "high",
            [{"id": "audit", "verdict": "PASS_WITH_GAP", "detail": "minor variance"}],
            has_confirmation=True,
            has_signed_authorization=True,
            has_independent_review=True,
            has_external_receipt=True,
        )
        self.assertFalse(high_warn["allowed"])
        self.assertEqual("BLOCKED", high_warn["verdict"])
        self.assertTrue(
            any(r["code"] == "warning_blocked_by_policy" for r in high_warn["blocking_reasons"])
        )

        # Expired check yields EXPIRED verdict
        high_expired = rp.evaluate_risk_gate(
            "high",
            [{"id": "auth_proof", "verdict": "EXPIRED", "detail": "token expired"}],
            has_confirmation=True,
            has_signed_authorization=True,
            has_independent_review=True,
            has_external_receipt=True,
        )
        self.assertFalse(high_expired["allowed"])
        self.assertEqual("EXPIRED", high_expired["verdict"])

    def test_risk_tier_downgrade_is_prohibited_and_escalation_allowed(self):
        # Escalating low -> elevated is allowed
        self.assertEqual("elevated", rp.enforce_min_tier("elevated", "low"))
        self.assertEqual("high", rp.classify_risk("private_polish", requested_tier="high"))

        # Downgrading elevated/high -> low/standard MUST raise ValueError
        with self.assertRaises(ValueError):
            rp.enforce_min_tier("low", "elevated")
        with self.assertRaises(ValueError):
            rp.classify_risk("external_publish", external_write=True, requested_tier="low")
        with self.assertRaises(ValueError):
            rp.classify_risk("payment", financial=True, requested_tier="standard")

    def test_signed_authorization_never_substitutes_review_or_external_receipt(self):
        checks = [{"id": "policy", "verdict": "PASS"}]
        # Elevated external_publish with signed auth only -> blocked on missing external_receipt
        blocked = rp.evaluate_risk_gate(
            "elevated",
            checks,
            has_confirmation=True,
            has_signed_authorization=True,
            has_independent_review=False,
            has_external_receipt=False,
            delivery_mode="external_publish",
        )
        self.assertFalse(blocked["allowed"])
        codes = {r["code"] for r in blocked["blocking_reasons"]}
        self.assertIn("missing_external_receipt", codes)
        self.assertTrue(blocked["evidence_separation"]["signed_authorization"])
        self.assertFalse(blocked["evidence_separation"]["external_receipt"])

        # Draft delivery mode does not require external_receipt, while still requiring signed_auth
        draft_ok = rp.evaluate_risk_gate(
            "elevated",
            checks,
            has_confirmation=True,
            has_signed_authorization=True,
            has_independent_review=False,
            has_external_receipt=False,
            delivery_mode="draft",
        )
        self.assertTrue(draft_ok["allowed"])
        self.assertEqual("draft", draft_ok["delivery_mode"])
        self.assertFalse(draft_ok["evidence_separation"]["external_receipt"])

        # High risk still requires independent_review even in draft mode
        high_no_review = rp.evaluate_risk_gate(
            "high",
            checks,
            has_confirmation=True,
            has_signed_authorization=True,
            has_independent_review=False,
            has_external_receipt=False,
            delivery_mode="draft",
        )
        self.assertFalse(high_no_review["allowed"])
        self.assertIn(
            "missing_independent_verification",
            {r["code"] for r in high_no_review["blocking_reasons"]},
        )


if __name__ == "__main__":
    unittest.main()
