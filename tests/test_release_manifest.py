"""The release manifest is a checked projection, not a second hand-edited list."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()
sys.path.insert(0, str(ROOT / "scripts"))

import release_manifest  # noqa: E402


class ReleaseManifestTest(unittest.TestCase):
    def setUp(self):
        if not (FAMILY / "website" / "versions.json").is_file():
            self.skipTest("family workspace is not available")
        self.document = release_manifest.build_manifest()

    def test_all_seven_products_are_present(self):
        self.assertEqual({"askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo"},
                         set(self.document["products"]))

    def test_channels_match_the_published_intent(self):
        products = self.document["products"]
        self.assertEqual("stable", products["askovo"]["release_channel"])
        self.assertEqual("stable", products["growovo"]["release_channel"])
        self.assertEqual("stable", products["verovo"]["release_channel"])
        self.assertEqual("preview", products["folovo"]["release_channel"])
        self.assertEqual("preview", products["vidovo"]["release_channel"])
        self.assertEqual("preview", products["resovo"]["release_channel"])
        self.assertEqual("preview", products["adovo"]["release_channel"])

    def test_resovo_release_evidence_points_at_github_not_pypi(self):
        evidence = self.document["products"]["resovo"]["release_evidence"]
        self.assertTrue(evidence)
        for row in evidence:
            self.assertEqual("github_release", row["kind"])
            self.assertIn("github.com/roy-tong/Resovo/releases/tag/v", row["url"])
            self.assertFalse(row["verified"])

    def test_adovo_release_evidence_and_task_mcp_profile(self):
        row = self.document["products"]["adovo"]
        expected_ver = (FAMILY / "Adovo" / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(expected_ver, row["version"])
        self.assertEqual("task", row["mcp_default_profile"])
        self.assertEqual(10, row["mcp_tool_count"])
        self.assertEqual(12, row["mcp_full_tool_count"])
        for evidence in row["release_evidence"]:
            self.assertEqual("github_release", evidence["kind"])
            self.assertIn(f"github.com/roy-tong/Adovo/releases/tag/v{expected_ver}", evidence["url"])
            self.assertFalse(evidence["verified"])

    def test_shared_runtime_floor_is_the_current_api_release(self):
        for name, product in self.document["products"].items():
            floor = tuple(int(part) for part in product["runtime_min_version"].split("."))
            # `normalize_task_status_and_evidence` and
            # `delegated_state_for_task_status` first appear in ovo-lab 1.1.1.
            self.assertGreaterEqual(floor, (1, 1, 1), name)

    def test_mcp_surfaces_stay_within_the_ratchet(self):
        budgets = {"askovo": 46, "growovo": 51, "verovo": 9, "folovo": 12, "vidovo": 43,
                   "resovo": 15, "adovo": 12}
        for name, budget in budgets.items():
            self.assertLessEqual(self.document["products"][name]["mcp_tool_count"],
                                 budget, name)

    def test_shared_runtime_is_projected_to_versions_readme_and_compat_matrix(self):
        shared_ver = self.document["shared_runtime"]["source_version"]
        versions_doc = json.loads((FAMILY / "website" / "versions.json").read_text(encoding="utf-8"))
        self.assertEqual(shared_ver, (versions_doc.get("shared_runtime") or {}).get("stable"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("<!--OVO:ovo-lab-version-->%s<!--/OVO:ovo-lab-version-->" % shared_ver, readme)
        self.assertIn("| `ovo-lab` | `%s` |" % shared_ver, readme)
        for page in ("index.html", "en.html"):
            html_text = (FAMILY / "website" / "ovo-lab" / page).read_text(encoding="utf-8")
            self.assertIn("<!--OVO:COMPAT-MATRIX-->", html_text)
            self.assertIn("<code>ovo-lab</code></td><td><code>%s</code>" % shared_ver, html_text)

    def test_release_evidence_is_not_claimed_as_verified(self):
        for name, product in self.document["products"].items():
            for evidence in product["release_evidence"]:
                self.assertFalse(evidence["verified"], name)
            self.assertFalse(product["supported_hosts"]["verified"], name)

    def _skip_source_projection_on_released_row(self):
        if os.environ.get("OVO_FAMILY_MATRIX") == "released":
            self.skipTest(
                "release-manifest.json projects main sources (checked on main row and eval assets); "
                "released row verifies tag sources against versions.json in "
                "test_released_channel_versions_match_sources"
            )

    def test_released_channel_versions_match_sources(self):
        if os.environ.get("OVO_FAMILY_MATRIX") != "released":
            self.skipTest("released-row channel version check")
        versions_doc = json.loads((FAMILY / "website" / "versions.json").read_text(encoding="utf-8"))
        channels = versions_doc.get("products") or {}
        for name, product in self.document["products"].items():
            channel_row = channels.get(name) or {}
            declared = channel_row.get("stable") or channel_row.get("preview")
            self.assertTrue(declared, name)
            self.assertEqual(declared, product["version"], name)

    def test_checked_in_manifest_is_current(self):
        self._skip_source_projection_on_released_row()
        path = FAMILY / "website" / "release-manifest.json"
        if not path.is_file():
            self.skipTest("release-manifest.json has not been generated")
        current = path.read_text(encoding="utf-8")
        expected = json.dumps(self.document, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        self.assertEqual(expected, current,
                         "run python3 scripts/release_manifest.py after version changes")

    def test_cli_check_mode_passes(self):
        self._skip_source_projection_on_released_row()
        done = subprocess.run([sys.executable, "scripts/release_manifest.py", "--check"],
                              cwd=ROOT, text=True, capture_output=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_cli_check_all_mode_passes(self):
        self._skip_source_projection_on_released_row()
        done = subprocess.run([sys.executable, "scripts/release_manifest.py", "--check-all"],
                              cwd=ROOT, text=True, capture_output=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
