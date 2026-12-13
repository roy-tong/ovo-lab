"""Capability registry: generated table, cross-checked against every surface."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
sys.path.insert(0, str(ROOT))

from ovo_acceptance import capability_registry  # noqa: E402


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class CapabilityRegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (FAMILY / "website" / "release-manifest.json").is_file():
            raise unittest.SkipTest("family release manifest is not available")
        cls.document = _load(ROOT / "contracts" / "capability-registry.json")
        cls.schemas = _load(ROOT / "contracts" / "family-schemas.json")
        cls.scenarios_doc = _load(ROOT / "benchmarks" / "registry" / "scenarios.json")
        cls.capabilities_doc = _load(ROOT / "benchmarks" / "registry" / "capabilities.json")
        cls.family_caps_doc = _load(ROOT / "benchmarks" / "registry" / "family-capabilities.json")
        cls.suites_doc = _load(ROOT / "benchmarks" / "registry" / "suites.json")
        cls.manifest = _load(FAMILY / "website" / "release-manifest.json")
        cls.adapters = _load(ROOT / "eval_policies" / "host-adapters.json")
        cls.scenarios = {row["scenario_id"]: row for row in cls.scenarios_doc["scenarios"]}
        cls.capabilities = {
            row["capability_id"]: row
            for row in list(cls.capabilities_doc["capabilities"])
            + list(cls.family_caps_doc["capabilities"])
        }
        cls.suites = {row["suite_id"]: row for row in cls.suites_doc["suites"]}
        cls.case_ids = {path.name for path in (ROOT / "benchmarks" / "cases").iterdir()
                        if path.is_dir()}

    def _validate(self, document: dict):
        return capability_registry.validate(
            document, schemas=self.schemas, scenarios=self.scenarios,
            capabilities=self.capabilities, suites=self.suites,
            manifest=self.manifest, adapters=self.adapters, case_ids=self.case_ids,
        )

    def test_checked_in_registry_is_current(self):
        done = subprocess.run(
            [sys.executable, "scripts/build_capability_registry.py", "--check"],
            cwd=ROOT, text=True, capture_output=True, timeout=300,
        )
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_registry_validates_against_every_surface(self):
        self.assertEqual([], self._validate(self.document))

    def test_every_catalog_capability_is_registered_once(self):
        registered = [row["capability_id"] for row in self.document["capabilities"]]
        self.assertEqual(len(registered), len(set(registered)))
        self.assertEqual(set(self.capabilities), set(registered))

    def test_releases_match_the_release_manifest(self):
        for product, row in self.document["releases"].items():
            manifest_row = self.manifest["products"][product]
            self.assertEqual(manifest_row["version"], row["version"], product)
            self.assertEqual(manifest_row["release_channel"], row["channel"], product)

    def test_unknown_contract_is_reported(self):
        document = copy.deepcopy(self.document)
        document["capabilities"][0]["output_contracts"] = ["ovo.not-registered/1"]
        self.assertTrue(any(problem["code"] == "UNKNOWN_CONTRACT"
                            for problem in self._validate(document)))

    def test_unknown_case_is_reported(self):
        document = copy.deepcopy(self.document)
        document["capabilities"][0]["acceptance"]["case_ids"] = ["X-S99-CASE-999"]
        self.assertTrue(any(problem["code"] == "UNKNOWN_CASE"
                            for problem in self._validate(document)))

    def test_scenario_links_must_be_bidirectional(self):
        document = copy.deepcopy(self.document)
        document["capabilities"][0]["scenario_ids"] = ["A-S14"]
        self.assertTrue(any(problem["code"] == "SCENARIO_LINK"
                            for problem in self._validate(document)))

    def test_agent_tools_installation_tracks_the_shared_version(self):
        shared = _load(FAMILY / "website" / "release-manifest.json")["shared_runtime"]["source_version"]
        document = _load(ROOT / "agent-tools.json")
        installation = document["products"]["ovo-lab"]["installation"]
        self.assertEqual("pip install ovo-lab==%s" % shared, installation["stable"])
        self.assertEqual("pip install ovo-lab==%s" % shared, installation["preview"])


if __name__ == "__main__":
    unittest.main()
