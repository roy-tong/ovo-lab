"""Unit tests for scripts/install_check.py (R08 three-stage install & ownership checks)."""
from __future__ import annotations

import importlib.util
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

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
            {"askovo", "folovo", "verovo", "verovo-buyer-ledger", "growovo", "uep", "vidovo", "resovo", "adovo"},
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

    def test_install_args_extra_find_links_and_no_deps_flag(self):
        mod = _load_install_check()
        args = mod._install_args(True, Path("/wh"), allow_missing=False, extra_find_links=["/ext1", "/ext2"])
        self.assertIn("--no-index", args)
        self.assertNotIn("--no-deps", args)
        self.assertIn("/ext1", args)
        self.assertIn("/ext2", args)
        fb = mod._install_args(True, Path("/wh"), allow_missing=True, extra_find_links=["/ext1"])
        self.assertIn("--no-deps", fb)

    def test_standalone_offline_fallback_keeps_local_shared_wheel(self):
        mod = _load_install_check()
        built = {"uep": Path("uep-1.25.2-py3-none-any.whl")}
        shared = Path("ovo_lab-1.9.2-py3-none-any.whl")
        calls = []

        def fake_run(argv, cwd=None, timeout=300, env=None):
            args = [str(a) for a in argv]
            calls.append(args)
            if "-m" in args and "venv" in args:
                venv_bin = Path(args[args.index("venv") + 1]) / "bin"
                venv_bin.mkdir(parents=True, exist_ok=True)
                for exe in ("uep", "pip", "python"):
                    (venv_bin / exe).write_text("#!/bin/sh\n", encoding="utf-8")
                    (venv_bin / exe).chmod(0o755)
                return types.SimpleNamespace(returncode=0, stdout="", stderr="")
            if "install" in args and "pip" in Path(args[0]).name:
                return types.SimpleNamespace(returncode=0 if "--no-deps" in args else 1, stdout="install", stderr="missing wheel")
            if "check" in args:
                return types.SimpleNamespace(returncode=1, stdout="uep requires x", stderr="")
            if "-c" in args:
                code = next((args[i + 1] for i, a in enumerate(args[:-1]) if a == "-c"), "")
                if "import json" in code and "distributions" in code:
                    return types.SimpleNamespace(returncode=0, stdout='{"uep": {"ok": true}}', stderr="")
                return types.SimpleNamespace(returncode=0, stdout='{"ok": true}', stderr="")
            return types.SimpleNamespace(returncode=0, stdout="uep help ok", stderr="")

        args = types.SimpleNamespace(offline=True, allow_missing_deps=True, extra_find_links=["/extra-thirdparty"])
        with tempfile.TemporaryDirectory() as td, mock.patch.object(mod, "run", side_effect=fake_run):
            results = []
            mod._standalone(Path(td), Path(td) / "wh", shared, built, args, results)
        self.assertEqual(1, len(results))
        row = results[0]
        self.assertEqual("ok", row["status"])
        self.assertTrue(row["offline_no_deps_fallback"])
        installs = [c for c in calls if "install" in c]
        self.assertEqual(2, len(installs))
        self.assertNotIn("--no-deps", installs[0])
        self.assertIn("--no-deps", installs[1])
        self.assertTrue(any(str(a).endswith("ovo_lab-1.9.2-py3-none-any.whl") for a in installs[1]))
        self.assertIn("/extra-thirdparty", installs[0])


if __name__ == "__main__":
    unittest.main()
