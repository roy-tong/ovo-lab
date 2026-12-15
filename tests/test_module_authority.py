"""Architecture governance guard for FIX-10 (module authority & anti-duplication)."""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).resolve()
AUTHORITY_FILE = ROOT / "contracts" / "module-authority.json"

REQUIRED_NEW_MODULES = {
    "ovo-lab/ovo_acceptance/task_interface.py",
    "ovo-lab/ovo_acceptance/risk_policy.py",
    "ovo-lab/ovo_acceptance/managed_host.py",
    "ovo-lab/ovo_acceptance/handoff_pipeline.py",
    "ovo-lab/ovo_eval/benchmark_25.py",
    "ovo-lab/ovo_acceptance/business_view.py",
    "Verovo/代码仓库/healthcheck/verovo_healthcheck/family_economics.py",
    "Growovo/代码仓库/Growovo/core/domains/growth/relationship_memory.py",
    "Askovo/askovo/market/continuous_intel.py",
    "Folovo/folovo/risk_delivery.py",
}


class ModuleAuthorityGovernanceTest(unittest.TestCase):
    def test_authority_registry_covers_all_10_module_pairs(self):
        self.assertTrue(AUTHORITY_FILE.is_file(), f"missing {AUTHORITY_FILE}")
        doc = json.loads(AUTHORITY_FILE.read_text(encoding="utf-8"))
        self.assertEqual("ovo-module-authority-v1", doc.get("format"))

        principles = doc.get("principles") or {}
        for key in (
            "single_source_of_truth",
            "single_execution_path",
            "single_acceptance_semantics",
            "multiple_entry_points",
        ):
            self.assertTrue(str(principles.get(key) or "").strip(), f"missing principle {key}")

        pairs = doc.get("module_pairs") or []
        self.assertEqual(10, len(pairs))
        seen_ids = set()
        seen_modules = set()
        for row in pairs:
            aid = str(row.get("id") or "")
            self.assertTrue(aid.startswith("AUTH-"), row)
            self.assertNotIn(aid, seen_ids)
            seen_ids.add(aid)

            mod = str(row.get("new_module") or "")
            seen_modules.add(mod)
            for req in (
                "existing_capability",
                "single_source_of_truth",
                "single_execution_path",
                "single_acceptance_semantics",
                "legacy_compatibility",
            ):
                self.assertTrue(str(row.get(req) or "").strip(), f"{aid} missing {req}")

            # Verify ovo-lab files always exist; verify sibling files when siblings are present
            if mod.startswith("ovo-lab/"):
                rel = mod[len("ovo-lab/"):]
                self.assertTrue((ROOT / rel).is_file(), f"missing ovo-lab module {rel}")
            else:
                candidate = FAMILY / mod
                if (FAMILY / mod.split("/")[0]).is_dir():
                    self.assertTrue(candidate.is_file(), f"missing sibling module {candidate}")

        self.assertEqual(REQUIRED_NEW_MODULES, seen_modules)


if __name__ == "__main__":
    unittest.main()
