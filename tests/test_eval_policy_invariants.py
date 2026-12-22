"""Regression invariants for ovo_eval adapter & policy validators."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ovo_eval import adapters, policies


class EvalPolicyInvariantsTest(unittest.TestCase):
    def test_validate_adapters_invalid_producer_and_arm_commands_return_errors_without_nameerror(self):
        bad_doc = {
            "schema": adapters.SCHEMA,
            "adapters": {
                "codex": {
                    "producer_ref": "   ",
                    "command": ["codex"],
                    "arm_commands": {"invalid_arm": ["codex"]},
                }
            },
        }
        errs = adapters.validate_adapters(bad_doc)
        codes = {e["code"] for e in errs}
        self.assertIn("PRODUCER", codes)
        self.assertIn("ARM_COMMAND", codes)

    def test_policies_validate_all_respects_custom_root_for_host_adapters(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pol_dir = root / "eval_policies"
            pol_dir.mkdir(parents=True)
            # Write an intentionally broken host-adapters.json in the custom root
            (pol_dir / "host-adapters.json").write_text(
                json.dumps({"schema": "wrong.schema/1", "adapters": {}}),
                encoding="utf-8",
            )
            res = policies.validate_all(root=root)
            self.assertFalse(res["ok"])
            self.assertTrue(
                any("host-adapters.json" in e["path"] for e in res["errors"]),
                f"validate_all(root=...) ignored custom root host-adapters.json: {res}",
            )


if __name__ == "__main__":
    unittest.main()
