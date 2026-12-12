"""Product readiness never upgrades synthetic coverage to real-world evaluation."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import product_eval_readiness  # noqa: E402


class ProductEvalReadinessTest(unittest.TestCase):
    def test_five_products_and_no_fake_business_acceptance(self):
        report = product_eval_readiness.build_report()
        self.assertEqual({"askovo", "growovo", "verovo", "folovo", "vidovo"},
                         set(report["products"]))
        for name, row in report["products"].items():
            self.assertIn(row["real_world_suite"], ("UNCHECKED",))
            self.assertIn(row["blind_review"], ("UNCHECKED",))
            self.assertIn(row["business_acceptance"], ("UNCHECKED", "PARTIAL"), name)
        self.assertEqual("planned", report["suites"].get("real-world"))


if __name__ == "__main__":
    unittest.main()
