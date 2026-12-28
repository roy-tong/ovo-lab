"""Cross-language 3+1 CLI grammar & dialect parity guard (`ovo.family-cli-grammar/1`).

Ensures the machine-readable CLI grammar contract (`contracts/family-cli-grammar.json`)
stays strictly synchronized across:
1. All 4 Python product CLI routers (`adovo`, `resovo`, `verovo`, `vidovo`);
2. The pure-Rust single-binary launcher (`verifier-rs/crates/ovo-launcher/src/grammar.rs`);
3. Architectural invariants: <= 800 lines per router module, zero cross-product direct
   imports, zero private workstation paths, and 100% backward-compatible argv rewriting.
"""
from __future__ import annotations

import ast
import importlib.util
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()
GRAMMAR_JSON = ROOT / "contracts" / "family-cli-grammar.json"
RUST_GRAMMAR_RS = ROOT / "verifier-rs" / "crates" / "ovo-launcher" / "src" / "grammar.rs"

ROUTER_PATHS = {
    "adovo": (FAMILY / "Adovo", FAMILY / "Adovo" / "adovo" / "cli_grammar.py", "adovo.cli_grammar"),
    "resovo": (FAMILY / "Resovo", FAMILY / "Resovo" / "resovo" / "cli_grammar.py", "resovo.cli_grammar"),
    "verovo": (
        FAMILY / "Verovo" / "代码仓库" / "healthcheck",
        FAMILY / "Verovo" / "代码仓库" / "healthcheck" / "verovo_healthcheck" / "cli_grammar.py",
        "verovo_healthcheck.cli_grammar",
    ),
    "vidovo": (
        FAMILY / "Vidovo" / "360-agent" / "src",
        FAMILY / "Vidovo" / "360-agent" / "src" / "agent360" / "cli_grammar.py",
        "agent360.cli_grammar",
    ),
}

PRODUCT_MODULES = {
    "adovo": {"adovo"},
    "resovo": {"resovo"},
    "verovo": {"verovo_healthcheck", "buyer_ledger"},
    "vidovo": {"agent360", "uep"},
}
ALL_PRODUCT_ROOT_PKGS = {
    "adovo",
    "resovo",
    "verovo_healthcheck",
    "buyer_ledger",
    "agent360",
    "uep",
    "askovo",
    "growovo",
    "folovo",
}


def _import_router(product: str):
    sys_root, file_path, mod_name = ROUTER_PATHS[product]
    if not file_path.is_file():
        return None
    added = False
    if str(sys_root) not in sys.path:
        sys.path.insert(0, str(sys_root))
        added = True
    try:
        return __import__(mod_name, fromlist=["render_top_help", "preprocess_cli_argv"])
    finally:
        if added and str(sys_root) in sys.path:
            sys.path.remove(str(sys_root))


class CliGrammarParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = json.loads(GRAMMAR_JSON.read_text(encoding="utf-8"))

    def test_contract_covers_exact_three_plus_one_products(self) -> None:
        self.assertEqual("ovo.family-cli-grammar/1", self.contract["schema"])
        self.assertEqual(
            {"adovo", "resovo", "verovo", "vidovo"},
            set(self.contract["products"].keys()),
        )
        for product, spec in self.contract["products"].items():
            groups = spec["top_level_groups"]
            self.assertGreaterEqual(len(groups), 7, product)
            self.assertLessEqual(len(groups), 11, product)

    def test_router_files_respect_line_cap_and_zero_cross_product_imports(self) -> None:
        present = 0
        for product, (_, file_path, _) in ROUTER_PATHS.items():
            if not file_path.is_file():
                continue
            present += 1
            text = file_path.read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertLessEqual(len(lines), 800, f"{product} cli_grammar.py exceeds 800 lines")
            self.assertNotIn("/" + "Users/", text, f"{product} cli_grammar.py leaks workstation path")

            tree = ast.parse(text, filename=str(file_path))
            allowed_own = PRODUCT_MODULES[product]
            forbidden = ALL_PRODUCT_ROOT_PKGS - allowed_own
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden, f"{product} directly imports {top}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden, f"{product} directly imports from {top}")
        if present == 0:
            self.skipTest("product repositories not checked out alongside ovo-lab")

    def test_python_and_rust_top_help_expose_all_declared_domain_groups(self) -> None:
        self.assertTrue(RUST_GRAMMAR_RS.is_file(), "missing Rust ovo-launcher grammar.rs")
        rust_src = RUST_GRAMMAR_RS.read_text(encoding="utf-8")
        self.assertNotIn("/" + "Users/", rust_src)

        for product, spec in self.contract["products"].items():
            mod = _import_router(product)
            for group in spec["top_level_groups"]:
                self.assertIn(
                    group,
                    rust_src,
                    f"Rust grammar.rs missing top-level group {group!r} for {product}",
                )
                if mod is not None:
                    top_help = mod.render_top_help()
                    self.assertIn(
                        group,
                        top_help,
                        f"Python {product} render_top_help() missing top-level group {group!r}",
                    )

    def test_grouped_subcommands_and_dialect_aliases_rewrite_cleanly(self) -> None:
        adovo_mod = _import_router("adovo")
        if adovo_mod is not None:
            rc, argv = adovo_mod.preprocess_cli_argv(["paid", "sandbox", "--budget-minor", "100000"])
            self.assertIsNone(rc)
            self.assertEqual(["pacing", "--budget-minor", "100000"], argv)

            rc, argv = adovo_mod.preprocess_cli_argv(["pdp-gate", "--plan-id", "p1"])
            self.assertIsNone(rc)
            self.assertEqual(["check-match", "--plan-id", "p1"], argv)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc, _ = adovo_mod.preprocess_cli_argv(["organic", "--help"])
            self.assertEqual(0, rc)
            self.assertIn("outreach", buf.getvalue())

        resovo_mod = _import_router("resovo")
        if resovo_mod is not None:
            # Bare `resovo audit` must fall through cleanly without IndexError
            rc, argv = resovo_mod.preprocess_cli_argv(["audit"])
            self.assertIsNone(rc)
            self.assertEqual(["audit"], argv)

            rc, argv = resovo_mod.preprocess_cli_argv(["gate", "check", "--project", "p1"])
            self.assertIsNone(rc)
            self.assertEqual(["gate", "--project", "p1"], argv)

            rc, argv = resovo_mod.preprocess_cli_argv(["release-gate", "--project", "p1"])
            self.assertIsNone(rc)
            self.assertEqual(["gate", "--project", "p1"], argv)

            rc, argv = resovo_mod.preprocess_cli_argv(["plan", "--total-quota", "60"])
            self.assertIsNone(rc)
            self.assertEqual(["study-plan", "--total-quota", "60"], argv)

        verovo_mod = _import_router("verovo")
        if verovo_mod is not None:
            # Preserve Verovo zero-arg default (`verovo` -> `check`)
            rc, argv = verovo_mod.preprocess_cli_argv([])
            self.assertIsNone(rc)
            self.assertEqual([], argv)

            rc, argv = verovo_mod.preprocess_cli_argv(["bench", "route", "--case", "c.json"])
            self.assertIsNone(rc)
            self.assertEqual(["route-bench", "--case", "c.json"], argv)

            # Preserve native `verovo proof export` / `verovo proof replay`
            rc, argv = verovo_mod.preprocess_cli_argv(["proof", "export", "--out", "d"])
            self.assertIsNone(rc)
            self.assertEqual(["proof", "export", "--out", "d"], argv)

            rc, argv = verovo_mod.preprocess_cli_argv(["verify-proof", "bundle_dir"])
            self.assertIsNone(rc)
            self.assertEqual(["verify", "bundle_dir"], argv)

        vidovo_mod = _import_router("vidovo")
        if vidovo_mod is not None:
            rc, argv = vidovo_mod.preprocess_cli_argv(["inspect", "probe", "clip.mp4"])
            self.assertIsNone(rc)
            self.assertEqual(["probe", "clip.mp4"], argv)

            rc, argv = vidovo_mod.preprocess_cli_argv(["bench", "dirty", "--out", "b"])
            self.assertIsNone(rc)
            self.assertEqual(["dirty-bench", "--out", "b"], argv)

            rc, argv = vidovo_mod.preprocess_cli_argv(["export-nle", "proj", "--target", "capcut"])
            self.assertIsNone(rc)
            self.assertEqual(["project", "convert", "proj", "--target", "capcut"], argv)


if __name__ == "__main__":
    unittest.main()
