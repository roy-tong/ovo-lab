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


#: T4-2 / T4-3 ratchet. These files predate the split and may only shrink.
#: A new file above ``NEW_FILE_LIMIT`` fails; an existing file above its
#: baseline fails. When a file is split, lower or remove its entry here.
NEW_FILE_LIMIT = 800
OVERSIZED_BASELINE = {
    'Askovo/skills/askovo/scripts/askovo_mcp.py': 1982,
    'Askovo/skills/askovo/scripts/askovo_parts/part_000.py': 1024,
    'Askovo/skills/askovo/scripts/askovo_parts/part_001.py': 1105,
    'Askovo/skills/askovo/scripts/askovo_parts/part_002.py': 1141,
    'Askovo/skills/askovo/scripts/askovo_parts/part_003.py': 1169,
    'Askovo/skills/askovo/scripts/askovo_parts/part_004.py': 1000,
    'Askovo/skills/askovo/scripts/askovo_parts/part_006.py': 1439,
    'Askovo/skills/askovo/scripts/capture_plan.py': 1131,
    'Askovo/skills/askovo/scripts/capture_review.py': 805,
    'Askovo/skills/askovo/scripts/connectors/cdp_strategy.py': 819,
    'Askovo/skills/askovo/scripts/decide.py': 1489,
    'Askovo/skills/askovo/scripts/decision_brief.py': 1173,
    'Askovo/skills/askovo/scripts/decision_followup.py': 1333,
    'Askovo/skills/askovo/scripts/decision_review.py': 1413,
    'Askovo/skills/askovo/scripts/evidence_page.py': 1108,
    'Askovo/skills/askovo/scripts/issue_structuring.py': 1739,
    'Askovo/skills/askovo/scripts/method_acceptance.py': 1052,
    'Askovo/skills/askovo/scripts/research_delta.py': 967,
    'Askovo/skills/askovo/scripts/research_loop.py': 2413,
    'Askovo/skills/askovo/scripts/role_catalog.py': 1984,
    'Askovo/skills/askovo/scripts/semantic_candidates.py': 2374,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_000.py': 1021,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_001.py': 1153,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_002.py': 992,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_003.py': 1142,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_004.py': 1083,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_005.py': 1123,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_006.py': 1056,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_007.py': 1161,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_008.py': 1129,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_009.py': 1151,
    'Askovo/skills/askovo/scripts/sure_engine_parts/part_010.py': 1168,
    'Askovo/skills/askovo/scripts/web_surface.py': 1343,
    'Askovo/skills/askovo/scripts/write_integrity.py': 879,
    'Folovo/folovo/cli.py': 1392,
    'Folovo/folovo/delivery.py': 1301,
    'Folovo/folovo/generate.py': 882,
    'Folovo/folovo/slide_plan.py': 1014,
    'Folovo/folovo/sources.py': 824,
    'Growovo/代码仓库/Growovo/core/bridge/x_engine.py': 963,
    'Growovo/代码仓库/Growovo/core/domains/business/gtm_design.py': 1241,
    'Growovo/代码仓库/Growovo/core/domains/business/gui_server.py': 1799,
    'Growovo/代码仓库/Growovo/core/domains/campaigns/content_ops.py': 1099,
    'Growovo/代码仓库/Growovo/core/domains/campaigns/engagement_cycle.py': 2283,
    'Growovo/代码仓库/Growovo/core/domains/campaigns/run_detail.py': 2273,
    'Growovo/代码仓库/Growovo/core/domains/campaigns/tactics.py': 2253,
    'Growovo/代码仓库/Growovo/core/domains/channels/platform_strategy.py': 966,
    'Growovo/代码仓库/Growovo/core/domains/channels/platforms.py': 1494,
    'Growovo/代码仓库/Growovo/core/domains/execution/goal_exit.py': 1125,
    'Growovo/代码仓库/Growovo/core/domains/execution/goals.py': 1228,
    'Growovo/代码仓库/Growovo/core/domains/growth/controlled_learning.py': 1432,
    'Growovo/代码仓库/Growovo/core/domains/growth/grow_runbook.py': 1971,
    'Growovo/代码仓库/Growovo/core/domains/growth/grow_v2.py': 2699,
    'Growovo/代码仓库/Growovo/core/domains/growth/outcome_layers.py': 1496,
    'Growovo/代码仓库/Growovo/core/domains/infra/experience.py': 877,
    'Growovo/代码仓库/Growovo/core/domains/interfaces/agent_bridge.py': 1095,
    'Growovo/代码仓库/Growovo/core/domains/misc/reply_case.py': 1316,
    'Growovo/代码仓库/Growovo/core/domains/misc/signal_envelope.py': 1035,
    'Growovo/代码仓库/Growovo/core/domains/scheduler/cycle_scheduler.py': 902,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/allocation_policy.py': 815,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/bill_candidate.py': 1739,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/cli.py': 1709,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/close.py': 1354,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/close_bundle.py': 1724,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/close_report.py': 2205,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/close_revision.py': 1966,
    'Verovo/代码仓库/healthcheck/verovo_healthcheck/checks.py': 961,
    'Verovo/代码仓库/healthcheck/verovo_healthcheck/cli.py': 3221,
    'Verovo/代码仓库/healthcheck/verovo_healthcheck/console.py': 1084,
    'Verovo/代码仓库/healthcheck/verovo_healthcheck/settle.py': 857,
    'Verovo/代码仓库/healthcheck/verovo_healthcheck/task_economics.py': 1072,
    'Vidovo/360-agent/src/agent360/web_app.py': 1058,
    'ovo-lab/ovo_acceptance/casebook.py': 1096,
    'ovo-lab/ovo_acceptance/model.py': 1518,
    'ovo-lab/ovo_acceptance/task_ledger.py': 1403,
    'ovo-lab/ovo_content/deck.py': 1256,
    'ovo-lab/ovo_eval/blind_review.py': 1015,
    'ovo-lab/ovo_eval/cli.py': 869,
    'ovo-lab/ovo_eval/registry.py': 842,
}
#: Growovo ``core/`` is still one flat directory; the ratchet only prevents growth.
GROWOVO_CORE_ROOT_BASELINE = 4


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

    def test_file_size_ratchet_never_grows(self):
        """T4-2/T4-3: existing oversized files only shrink; new files stay under 800 lines."""
        rows = {}
        for _repo, path in _iter_prod_files():
            rel = str(path.relative_to(FAMILY))
            rows[rel] = len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
        grown = []
        new_oversized = []
        for rel, lines in rows.items():
            if rel in OVERSIZED_BASELINE:
                if lines > OVERSIZED_BASELINE[rel]:
                    grown.append(f"{rel}: {lines} > {OVERSIZED_BASELINE[rel]}")
            elif lines > NEW_FILE_LIMIT:
                new_oversized.append(f"{rel}: {lines}")
        self.assertEqual([], grown, "既有巨石文件变大了（只许减不许增）：\n" + "\n".join(grown))
        self.assertEqual([], new_oversized,
                         "新增文件超过 %d 行，请拆分或登记理由：\n%s"
                         % (NEW_FILE_LIMIT, "\n".join(new_oversized)))
        core = FAMILY / "Growovo" / "代码仓库" / "Growovo" / "core"
        if core.is_dir():
            self.assertLessEqual(len(list(core.glob("*.py"))), GROWOVO_CORE_ROOT_BASELINE,
                                 "Growovo core/ 根目录文件数只能下降")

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
