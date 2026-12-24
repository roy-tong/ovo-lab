"""Unit tests for scripts/install_check.py (R08 three-stage install & ownership checks)."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install_check.py"


def _load_install_check():
    spec = importlib.util.spec_from_file_location("_install_check_mod", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class InstallCheckTest(unittest.TestCase):
    def test_products_cover_all_products_plus_uep_and_verovo_compat(self):
        mod = _load_install_check()
        names = {row[0] for row in mod.PRODUCTS}
        self.assertEqual(
            {"askovo", "folovo", "verovo", "verovo-buyer-ledger", "growovo", "uep", "vidovo", "adovo"},
            names,
        )
        self.assertEqual({"adovo"}, mod.OWNERSHIP["adovo"])
        self.assertEqual({"verovo"}, mod.OWNERSHIP["buyer_ledger"])
        self.assertEqual({"vidovo"}, mod.OWNERSHIP["agent360"])
        self.assertEqual({"uep"}, mod.OWNERSHIP["uep"])

    def test_runtime_integration_stage_is_distinct_callable(self):
        mod = _load_install_check()
        self.assertTrue(callable(mod._runtime_integration))
        self.assertTrue(callable(mod._standalone))
        self.assertTrue(callable(mod._family))

    def test_compat_version_matches_unified_release(self):
        mod = _load_install_check()
        results = []
        mod._compat_version_check(
            {"verovo": Path("verovo-1.12.0-py3-none-any.whl"),
             "verovo-buyer-ledger": Path("verovo_buyer_ledger-1.12.0-py3-none-any.whl")},
            results,
        )
        self.assertEqual("ok", results[-1]["status"])
        self.assertEqual("1.12.0", results[-1]["verovo"])
        self.assertEqual("1.12.0", results[-1]["verovo_buyer_ledger"])

        results = []
        mod._compat_version_check(
            {"verovo": Path("verovo-1.12.0-py3-none-any.whl"),
             "verovo-buyer-ledger": Path("verovo_buyer_ledger-0.1.0-py3-none-any.whl")},
            results,
        )
        self.assertEqual("version_mismatch", results[-1]["status"])

    def test_compat_version_skips_when_a_wheel_is_missing(self):
        mod = _load_install_check()
        results = []
        mod._compat_version_check({"verovo": Path("verovo-1.12.0-py3-none-any.whl")}, results)
        self.assertEqual("skipped", results[-1]["status"])


if __name__ == "__main__":
    unittest.main()
