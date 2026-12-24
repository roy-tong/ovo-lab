"""Host conformance separates local discovery from a real host session."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import host_conformance  # noqa: E402


def _manifest():
    return {"products": {
        "askovo": {"release_channel": "stable", "version": "1.0.0",
                   "cli_entrypoint": "askovo", "skill": {"path": "/tmp/x", "sha256": "s"}},
    }}


class HostConformanceTest(unittest.TestCase):
    def test_discovery_does_not_upgrade_to_host_conformance(self):
        report = host_conformance.build_report(
            _manifest(), roots={"askovo": ROOT},
            mcp_probe=lambda argv, product='': {"status": "PASS", "tool_count": 2},
            cli_probe=lambda config, name: {"status": "PASS"},
            skill_probe=lambda root, config: {"status": "PASS"})
        row = report["products"]["askovo"]["dimensions"]
        self.assertEqual("PASS", row["discovery"]["status"])
        self.assertEqual("UNCHECKED", row["invocation"]["status"])
        self.assertEqual("UNCHECKED", report["summary"]["real_host_conformance"])

    def test_missing_mcp_is_incomplete_not_pass(self):
        report = host_conformance.build_report(
            _manifest(), roots={"askovo": ROOT},
            mcp_probe=lambda argv, product='': {"status": "UNCHECKED", "reason": "not installed"},
            cli_probe=lambda config, name: {"status": "PASS"},
            skill_probe=lambda root, config: {"status": "PASS"})
        self.assertEqual("INCOMPLETE",
                         report["products"]["askovo"]["dimensions"]["discovery"]["status"])
        self.assertFalse(report["summary"]["local_discovery_complete"])

    def test_real_release_manifest_never_claims_host_pass(self):
        path = ROOT.parent / "website" / "release-manifest.json"
        if not path.is_file():
            self.skipTest("release manifest is not available")
        report = host_conformance.build_report(
            json.loads(path.read_text(encoding="utf-8")),
            mcp_probe=lambda argv, product='': {"status": "UNCHECKED", "reason": "not installed"},
            cli_probe=lambda config, name: {"status": "UNCHECKED", "reason": "not installed"},
            skill_probe=lambda root, config: {"status": "PASS"})
        self.assertEqual("UNCHECKED", report["summary"]["real_host_conformance"])
        self.assertEqual(7, len(report["products"]))
        self.assertIn("resovo", report["products"])
        self.assertIn("adovo", report["products"])

    def test_explicit_real_host_evidence_updates_non_discovery_dimensions(self):
        evidence = {
            "run_id": "run-1",
            "host": {"name": "api_llm_host", "model": "deepseek-v4.1-flash", "verified": True},
            "products": {
                "askovo": {
                    "dimensions": {
                        dim: {"status": "PASS"} for dim in host_conformance.DIMENSIONS if dim != "discovery"
                    }
                }
            },
        }
        report = host_conformance.build_report(
            _manifest(), roots={"askovo": ROOT},
            mcp_probe=lambda argv, product='': {"status": "PASS", "tool_count": 10},
            cli_probe=lambda config, name: {"status": "PASS"},
            skill_probe=lambda root, config: {"status": "PASS"},
            evidence=evidence)
        self.assertEqual("PASS", report["summary"]["real_host_conformance"])
        self.assertEqual("PASS", report["products"]["askovo"]["dimensions"]["invocation"]["status"])


if __name__ == "__main__":
    unittest.main()
