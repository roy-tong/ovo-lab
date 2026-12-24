"""The family checkout matrix is generated, not hand-maintained."""
from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("_family_matrix_mod",
                                                  str(ROOT / "scripts" / "family_matrix.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FamilyMatrixTest(unittest.TestCase):
    def setUp(self):
        self.mod = _load()
        self.config = json.loads((ROOT / "contracts" / "family-checkout.json")
                                 .read_text(encoding="utf-8"))
        self.channels = {
            "products": {
                "askovo": {"stable": "9.9.9"},
                "growovo": {"stable": "8.8.8"},
                "verovo": {"stable": "7.7.7"},
                "folovo": {"preview": "6.6.6"},
                "vidovo": {"preview": "5.5.5"},
                "resovo": {"preview": "4.4.4"},
                "adovo": {"preview": "3.3.3"},
            }
        }

    def test_released_row_uses_channel_versions_and_main_row_uses_main(self):
        matrix = self.mod.build_matrix(self.config, self.channels)
        released, main = matrix["include"]
        self.assertEqual("released", released["family"])
        self.assertEqual("main", main["family"])
        self.assertEqual("v9.9.9", released["askovo"])
        self.assertEqual("v6.6.6", released["folovo"])
        self.assertEqual("v3.3.3", released["adovo"])
        for product in self.config["products"]:
            self.assertEqual("main", main[product])

    def test_pinned_repositories_are_carried_in_both_rows(self):
        matrix = self.mod.build_matrix(self.config, self.channels)
        for row in matrix["include"]:
            self.assertEqual(self.config["repositories"]["website"]["ref"], row["website"])
            self.assertEqual(self.config["repositories"]["tool_center"]["ref"], row["tool_center"])

    def test_every_product_declares_repository_path_and_prefix(self):
        for product, info in self.config["products"].items():
            self.assertTrue(info.get("repository", "").startswith("roy-tong/"), product)
            self.assertTrue(info.get("path"), product)
            self.assertTrue(info.get("tag_prefix"), product)

    def test_missing_release_channel_fails_closed(self):
        channels = {"products": {"askovo": {"stable": "1.0.0"}}}
        with self.assertRaises(self.mod.MatrixError):
            self.mod.build_matrix(self.config, channels)

    def test_workflow_consumes_the_generated_matrix(self):
        text = (ROOT / ".github" / "workflows" / "family-ci.yml").read_text(encoding="utf-8")
        self.assertIn("family_matrix.py --github-output", text)
        self.assertIn("fromJSON(needs.matrix.outputs.matrix)", text)
        self.assertIn("ref: ${{ matrix.folovo }}", text)
        self.assertIn("ref: ${{ matrix.verovo }}", text)
        self.assertIn("ref: ${{ matrix.resovo }}", text)
        self.assertIn("ref: ${{ matrix.adovo }}", text)
        # The matrix job needs versions.json before the product jobs run.
        self.assertIn("path: website", text)
        self.assertIn("OVO_FAMILY_ROOT: ${{ github.workspace }}", text)


if __name__ == "__main__":
    unittest.main()
