from __future__ import annotations

from unittest import TestCase

from ovo_acceptance import mcp_contract


class FamilyMcpErrorContractTest(TestCase):
    def test_empty_object_allowed_when_no_required_fields(self) -> None:
        self.assertIsNone(mcp_contract.validate_tool_args("status", {}))
        self.assertIsNone(mcp_contract.validate_tool_args("status", None))

    def test_missing_or_unknown_args_return_minus_32602_with_example(self) -> None:
        err = mcp_contract.validate_tool_args(
            "deliver_study",
            {},
            required=("study_id",),
            minimal_example={"study_id": "study-001"},
        )
        self.assertIsNotNone(err)
        self.assertEqual(err["code"], -32602)
        self.assertEqual(err["data"]["minimal_example"], {"study_id": "study-001"})
        self.assertEqual(err["data"]["missing"], ["study_id"])

        unk = mcp_contract.validate_tool_args("status", {"bogus": 1}, allowed=("verbose",))
        self.assertIsNotNone(unk)
        self.assertEqual(unk["code"], -32602)
        self.assertEqual(unk["data"]["unknown_parameters"], ["bogus"])

    def test_domain_error_uses_is_error_true(self) -> None:
        res = mcp_contract.make_domain_error_result(
            code="SAFETY_BLOCKED",
            message="channel paused by operator",
            missing=["recovery_ack"],
        )
        self.assertTrue(res["isError"])
        self.assertEqual(res["structuredContent"]["reason_code"], "SAFETY_BLOCKED")
        self.assertNotIn("code", res)
