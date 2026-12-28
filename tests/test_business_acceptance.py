from __future__ import annotations

import unittest

from ovo_eval.business_acceptance import audit_frozen_delivery, business_acceptance_metrics


class BusinessAcceptanceTest(unittest.TestCase):
    def test_four_business_metrics_keep_uncounted_denominators_visible(self):
        records = [
            {"expected_verdict": "PASS", "actual_verdict": "PASS", "evidence_complete": True, "runtime_verdicts": {"python": "PASS", "rust": "PASS"}, "expected_revision_action": "keep", "actual_revision_action": "keep"},
            {"expected_verdict": "UNPROVEN", "actual_verdict": "PASS", "evidence_complete": False, "runtime_verdicts": {"python": "UNPROVEN", "rust": "PASS"}, "expected_revision_action": "withdraw", "actual_revision_action": "keep"},
            {"expected_verdict": "BLOCKED", "actual_verdict": "BLOCKED", "evidence_complete": False, "runtime_verdicts": {"python": "BLOCKED", "rust": "BLOCKED"}, "expected_revision_action": "withdraw", "actual_revision_action": "withdraw"},
        ]
        result = business_acceptance_metrics(records)
        self.assertEqual(0.333333, result["incorrect_business_judgment_rate"])
        self.assertEqual(0.5, result["correct_rejection_rate"])
        self.assertEqual(0.666667, result["runtime_verdict_agreement_rate"])
        self.assertEqual(0.666667, result["correct_revision_action_rate"])
        self.assertEqual(2, result["uncounted"]["evidence_insufficient"])

    def test_frozen_delivery_requires_current_digests(self):
        complete = {"case_id": "T1", "binary_sha256": "a", "input_sha256": "b", "database_sha256": "c", "deliverable_sha256": "d", "grade_deliverable_sha256": "d", "grade_sha256": "e", "database_committed": True}
        self.assertTrue(audit_frozen_delivery([complete])["complete"])
        missing = dict(complete, grade_deliverable_sha256="old")
        result = audit_frozen_delivery([missing])
        self.assertFalse(result["complete"])
        self.assertEqual("grade_deliverable_mismatch", result["issues"][0]["code"])

    def test_empty_uncommitted_and_missing_labels_never_report_success_rates(self):
        empty = audit_frozen_delivery([])
        self.assertFalse(empty["complete"])
        self.assertEqual("no_cases", empty["issues"][0]["code"])
        uncommitted = audit_frozen_delivery([{"binary_sha256": "a", "input_sha256": "b", "database_sha256": "c", "deliverable_sha256": "d", "grade_deliverable_sha256": "d", "grade_sha256": "e", "database_committed": False}])
        self.assertFalse(uncommitted["complete"])
        self.assertIn("database_not_committed", {item["code"] for item in uncommitted["issues"]})
        metrics = business_acceptance_metrics([{"runtime_verdicts": {"python": None, "rust": None}}])
        self.assertIsNone(metrics["incorrect_business_judgment_rate"])
        self.assertIsNone(metrics["correct_rejection_rate"])
        self.assertIsNone(metrics["runtime_verdict_agreement_rate"])
        self.assertEqual(0, metrics["uncounted"]["business_comparable"])
        self.assertEqual(0, metrics["uncounted"]["runtime_comparable"])


if __name__ == "__main__":
    unittest.main()
