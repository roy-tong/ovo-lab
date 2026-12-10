"""Cross-repository architecture guards (Wave 5 · T5-1).

Prevents regressions across the OVO family:
1. No hardcoded personal workstation paths in production Python source.
2. No exact byte-for-byte copy-pasted production modules (>50 lines) across repos.
3. No direct cross-product imports (products communicate via contracts / ovo-lab).
"""
from __future__ import annotations

import ast
import hashlib
import os
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()

PRODUCT_SOURCE_DIRS = {
    "askovo": [FAMILY / "Askovo" / "askovo", FAMILY / "Askovo" / "skills" / "askovo" / "scripts"],
    "growovo": [FAMILY / "Growovo" / "代码仓库" / "Growovo" / "core", FAMILY / "Growovo" / "代码仓库" / "Growovo" / "channels"],
    "verovo": [FAMILY / "Verovo" / "代码仓库" / "buyer-ledger", FAMILY / "Verovo" / "代码仓库" / "healthcheck"],
    "folovo": [FAMILY / "Folovo" / "folovo"],
    "vidovo": [FAMILY / "Vidovo" / "uep" / "src", FAMILY / "Vidovo" / "360-agent" / "src"],
    "ovo-lab": [ROOT / "ovo_acceptance", ROOT / "ovo_content", ROOT / "ovo_eval", ROOT / "ovo_telemetry", ROOT / "ovo_runtime"],
}

FORBIDDEN_PERSONAL_MARKERS = (
    "/Users/roytong",
    "/Users/tongxiarui",
    "05-工具中心",
    "03-个人与求职",
    "AI 工作台",
)

PRODUCT_IMPORT_ROOTS = {
    "askovo": {"askovo"},
    "growovo": {"growovo"},
    "verovo": {"verovo", "buyer_ledger", "verovo_healthcheck"},
    "folovo": {"folovo"},
    "vidovo": {"vidovo", "uep", "agent360"},
}


def _iter_prod_files():
    for repo, dirs in PRODUCT_SOURCE_DIRS.items():
        for base in dirs:
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*.py")):
                parts = set(path.parts)
                if parts & {"__pycache__", ".venv", "venv", "tests", "build", "dist", "node_modules"}:
                    continue
                if path.name.startswith("test_"):
                    continue
                yield repo, path


class ArchitectureGuardsTest(unittest.TestCase):
    def setUp(self):
        present = [repo for repo, dirs in PRODUCT_SOURCE_DIRS.items()
                   if repo != "ovo-lab" and any(d.is_dir() for d in dirs)]
        if not present:
            self.skipTest("standalone ovo-lab checkout without sibling products")

    def test_no_hardcoded_personal_paths_in_production_code(self):
        violations = []
        for repo, path in _iter_prod_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            for marker in FORBIDDEN_PERSONAL_MARKERS:
                if marker in text:
                    violations.append(f"{repo}:{path.relative_to(FAMILY)} contains {marker!r}")
        self.assertEqual([], violations, "个人本机路径泄漏进源码：\n" + "\n".join(violations))

    def test_no_exact_copy_pasted_large_modules_across_repos(self):
        by_hash = defaultdict(list)
        for repo, path in _iter_prod_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            if len(text.splitlines()) <= 50:
                continue
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
            by_hash[digest].append((repo, str(path.relative_to(FAMILY))))
        duplicates = []
        for digest, rows in by_hash.items():
            repos = {repo for repo, _ in rows}
            if len(repos) >= 2:
                duplicates.append(f"{digest}: {rows}")
        self.assertEqual([], duplicates, "发现跨仓整文件复制粘贴（请下沉到 ovo-lab）：\n" + "\n".join(duplicates))

    def test_no_direct_cross_product_imports(self):
        violations = []
        for repo, path in _iter_prod_files():
            if repo not in PRODUCT_IMPORT_ROOTS:
                continue
            forbidden = set().union(*(mods for other, mods in PRODUCT_IMPORT_ROOTS.items() if other != repo))
            try:
                tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                top = None
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top in forbidden:
                            violations.append(f"{repo}:{path.relative_to(FAMILY)} imports {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top in forbidden:
                        violations.append(f"{repo}:{path.relative_to(FAMILY)} imports from {node.module}")
        self.assertEqual([], violations, "禁止产品之间直接 import：\n" + "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
