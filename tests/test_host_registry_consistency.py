"""One host-status vocabulary across adapters, release manifest and capabilities."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
STATUSES = ("not_supported", "declared", "smoke_tested", "workflow_verified",
            "release_verified", "blocked")
EVIDENCE_STATUSES = ("smoke_tested", "workflow_verified", "release_verified")


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class HostRegistryConsistencyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifest_path = FAMILY / "website" / "release-manifest.json"
        if not manifest_path.is_file():
            raise unittest.SkipTest("family release manifest is not available")
        cls.adapters = _load(ROOT / "eval_policies" / "host-adapters.json")["adapters"]
        cls.manifest = _load(manifest_path)["products"]
        cls.registry = _load(ROOT / "contracts" / "capability-registry.json")
        cls.scenarios = {row["scenario_id"]: row for row in _load(
            ROOT / "benchmarks" / "registry" / "scenarios.json")["scenarios"]}

    def test_adapter_states_use_the_canonical_vocabulary(self):
        for name, adapter in self.adapters.items():
            self.assertIn(adapter.get("status"), STATUSES, name)
            self.assertIsInstance(adapter.get("evidence"), list, name)

    def test_release_manifest_projects_the_adapter_status(self):
        for product, row in self.manifest.items():
            for name, adapter in self.adapters.items():
                projected = row["supported_hosts"]["adapters"][name]
                self.assertEqual(adapter["status"], projected["status"],
                                 "%s/%s" % (product, name))
                self.assertEqual(adapter.get("evidence") or [],
                                 projected.get("evidence") or [],
                                 "%s/%s evidence" % (product, name))

    def test_capability_state_never_exceeds_its_scenario_scope(self):
        for capability in self.registry["capabilities"]:
            scope = {host for scenario_id in capability["scenario_ids"]
                     for host in (self.scenarios.get(scenario_id) or {})
                     .get("applicable_hosts") or []}
            for name, state in capability["host_compatibility"].items():
                self.assertIn(state, STATUSES, name)
                adapter = self.adapters[name]
                if name in scope:
                    self.assertEqual(adapter["status"], state,
                                     "%s/%s" % (capability["capability_id"], name))
                else:
                    self.assertEqual("not_supported", state,
                                     "%s/%s" % (capability["capability_id"], name))
                if state in EVIDENCE_STATUSES:
                    self.assertTrue(adapter.get("evidence"),
                                    "%s/%s claims %s without evidence"
                                    % (capability["capability_id"], name, state))

    def test_legacy_not_applicable_is_gone_from_status_fields(self):
        for adapter in self.adapters.values():
            self.assertNotEqual("not_applicable", adapter.get("status"))
        for capability in self.registry["capabilities"]:
            self.assertNotIn("not_applicable",
                             set(capability["host_compatibility"].values()))


if __name__ == "__main__":
    unittest.main()
