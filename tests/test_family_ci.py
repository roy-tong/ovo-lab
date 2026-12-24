"""Unit tests for scripts/family_ci.py (R06/R07 fail-closed behavior)."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "family_ci.py"


def _load_family_ci():
    spec = importlib.util.spec_from_file_location("_family_ci_mod", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FamilyCiTest(unittest.TestCase):
    def test_first_existing_does_not_crash_when_env_is_none_and_all_missing(self):
        mod = _load_family_ci()
        fallback = Path("/tmp/nonexistent-ovo-fallback-skill")
        got = mod._first_existing([None, "", Path("/tmp/does-not-exist-ovo-xyz")], fallback=fallback)
        self.assertIsInstance(got, Path)
        self.assertEqual(Path("/tmp/does-not-exist-ovo-xyz"), got)

        got2 = mod._first_existing([None, ""], fallback=fallback)
        self.assertEqual(fallback, got2)

    def test_product_steps_include_all_seven_products_uep_and_split_voice_taste(self):
        mod = _load_family_ci()
        step_names = {row[0] for row in mod.product_steps(quick=False)}
        for expected in (
            "askovo-tests", "growovo-tests", "verovo-tests", "verovo-buyer-ledger",
            "folovo-tests", "vidovo-uep-tests", "vidovo-runtime-tests", "resovo-tests",
            "adovo-tests", "myvoice-tests", "mytaste-tests",
        ):
            self.assertIn(expected, step_names)
            self.assertIn(expected, mod.REQUIRED_STEPS)


if __name__ == "__main__":
    unittest.main()
