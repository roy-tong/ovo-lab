from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"


class FamilySchemaAdmissionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((CONTRACTS / "family-schemas.json").read_text(encoding="utf-8"))
        cls.schemas = cls.doc["schemas"]

    def test_counts_match_the_entries(self):
        actual = {}
        for entry in self.schemas.values():
            actual[entry["status"]] = actual.get(entry["status"], 0) + 1
        actual["total"] = sum(actual.values())
        self.assertEqual(actual, self.doc["counts"])

    def test_schema_entries_have_a_matching_contract_file(self):
        for uri, entry in self.schemas.items():
            if entry["status"] != "schema":
                continue
            path = CONTRACTS / entry["contract"]
            with self.subTest(uri=uri):
                self.assertTrue(path.is_file(), path)
                document = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(uri, document.get("$id"))

    def test_module_entries_point_at_an_existing_module(self):
        for uri, entry in self.schemas.items():
            if entry["status"] != "module":
                continue
            with self.subTest(uri=uri):
                self.assertTrue((ROOT / entry["module"]).is_file(), entry["module"])

    def test_product_local_entries_never_use_the_family_prefix(self):
        squatted = sorted(uri for uri, entry in self.schemas.items()
                          if entry["status"] == "product-local" and uri.startswith("ovo."))
        self.assertEqual([], squatted)

    def test_every_family_schema_declares_a_real_owner(self):
        owners = set(self.doc["roots"])
        for uri, entry in self.schemas.items():
            with self.subTest(uri=uri):
                self.assertIn(entry["owner"], owners)


if __name__ == "__main__":
    unittest.main()
