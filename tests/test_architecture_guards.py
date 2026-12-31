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
import subprocess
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
    "resovo": [FAMILY / "Resovo" / "resovo"],
    "adovo": [FAMILY / "Adovo" / "adovo"],
    "ovo-lab": [ROOT / "ovo_acceptance", ROOT / "ovo_content", ROOT / "ovo_eval", ROOT / "ovo_telemetry", ROOT / "ovo_runtime", ROOT / "scripts"],
}

PRIVATE_PATH_ALLOWLIST = {
    # One-off data migration: this literal is the old prefix being replaced.
    "ovo-lab/scripts/repair_eval_data.py",
}

FORBIDDEN_PERSONAL_MARKERS = (
    "/Users/roytong",
    "/Users/tongxiarui",
    "05-工具中心",
    "03-个人与求职",
    "03-个人思考",
    "AI 工作台",
)

PRODUCT_IMPORT_ROOTS = {
    "askovo": {"askovo"},
    "growovo": {"growovo"},
    "verovo": {"verovo", "buyer_ledger", "verovo_healthcheck"},
    "folovo": {"folovo"},
    "vidovo": {"vidovo", "uep", "agent360"},
    "resovo": {"resovo"},
    "adovo": {"adovo"},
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
    'Askovo/skills/askovo/scripts/web_surface.py': 1343,
    'Askovo/skills/askovo/scripts/write_integrity.py': 879,
    'Folovo/folovo/cli.py': 1392,
    'Folovo/folovo/delivery.py': 1301,
    'Folovo/folovo/generate.py': 882,
    'Folovo/folovo/slide_plan.py': 986,
    'Folovo/folovo/sources.py': 824,
    # R2 dialog routing landed in 559a0a4; split the engine before the next feature.
    'Growovo/代码仓库/Growovo/core/bridge/x_engine.py': 1222,
    # Write-grant task/plan binding landed in this release; split before the next change.
    'Growovo/代码仓库/Growovo/core/bridge/wb.py': 896,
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
    'Growovo/代码仓库/Growovo/core/domains/growth/outcome_layers.py': 1496,
    'Growovo/代码仓库/Growovo/core/domains/infra/experience.py': 877,
    'Growovo/代码仓库/Growovo/core/domains/interfaces/agent_bridge.py': 1095,
    'Growovo/代码仓库/Growovo/core/domains/misc/reply_case.py': 1316,
    'Growovo/代码仓库/Growovo/core/domains/misc/signal_envelope.py': 1035,
    'Growovo/代码仓库/Growovo/core/domains/scheduler/cycle_scheduler.py': 902,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/allocation_policy.py': 815,
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/bill_candidate.py': 1739,
    # Legacy-upgrade doctor landed; split the CLI before the next command.
    'Verovo/代码仓库/buyer-ledger/buyer_ledger/cli.py': 1739,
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
    # Pre-existing in Vidovo v1.14.0 release; keep as shrink-only ratchets.
    'Vidovo/360-agent/src/agent360/cli.py': 884,
    'Vidovo/360-agent/src/agent360/edit_pipeline.py': 1001,
    'Vidovo/360-agent/src/agent360/highlight/spatial_v2.py': 930,
    'Vidovo/uep/src/uep/projection.py': 1310,
    # Interchange adapter landed above the new-file limit; keep it as a shrink-only ratchet.
    'Vidovo/uep/src/uep/interchange/adapters/otio_bridge.py': 900,
    'Vidovo/uep/src/uep/interchange/adapters/premiere.py': 908,
    'ovo-lab/ovo_acceptance/casebook.py': 1096,
    'ovo-lab/ovo_acceptance/model.py': 1518,
    'ovo-lab/ovo_acceptance/task_ledger.py': 1403,
    'ovo-lab/ovo_content/deck.py': 1256,
    'ovo-lab/ovo_eval/blind_review.py': 1015,
    'ovo-lab/ovo_eval/cli.py': 869,
    'ovo-lab/ovo_eval/registry.py': 842,
    # Released telemetry modules already exceeded the limit on the remote branch.
    # Background auto-flush worker landed; extract the transport loop next.
    'ovo-lab/ovo_telemetry/client.py': 934,
    'ovo-lab/ovo_telemetry/gateway.py': 993,
    'ovo-lab/scripts/build_eval_benchmarks.py': 1224,
    'ovo-lab/scripts/build_eval_dataset.py': 2802,
    'ovo-lab/scripts/build_history_cases.py': 912,
    'ovo-lab/scripts/build_real_requests.py': 821,
    # Owner-workflow authorization and evidence verification landed together; extract next.
    'ovo-lab/ovo_eval/owner_workflow.py': 953,
}
#: Growovo ``core/`` is still one flat directory; the ratchet only prevents growth.
GROWOVO_CORE_ROOT_BASELINE = 4


#: T5-1 MCP surface budget. Folovo is the hard cap (12 high-level tools);
#: the other products keep their current count as a ratchet and may only shrink.
MCP_FILES = {
    "askovo": "Askovo/skills/askovo/scripts/askovo_mcp.py",
    "growovo": "Growovo/代码仓库/Growovo/mcp_server.py",
    "verovo": "Verovo/代码仓库/healthcheck/verovo_healthcheck/mcp_server.py",
    "folovo": "Folovo/folovo/mcp.py",
    "resovo": "Resovo/resovo/mcp.py",
    "adovo": "Adovo/adovo/mcp.py",
}
MCP_BUDGETS = {"askovo": 46, "growovo": 51, "verovo": 9, "folovo": 12, "resovo": 12, "adovo": 12}
RUST_FILE_BASELINES = {
    "strategy.rs": 3319,
    "native.rs": 2700,
    "executor.rs": 2594,
    "mcp.rs": 1991,
    "model.rs": 1678,
}
RUST_NEW_FILE_LIMIT = 800


def _normalized_source(path: Path) -> str:
    lines = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        lines.append(stripped)
    return "\n".join(lines)


def _repo_relative(repo: str, path: Path) -> str:
    if repo == "ovo-lab":
        return "ovo-lab/" + str(path.absolute().relative_to(ROOT.absolute()))
    return str(path.absolute().relative_to(FAMILY.absolute()))


class ArchitectureGuardsTest(unittest.TestCase):
    def setUp(self):
        present = [repo for repo, dirs in PRODUCT_SOURCE_DIRS.items()
                   if repo != "ovo-lab" and any(d.is_dir() for d in dirs)]
        if not present:
            self.skipTest("standalone ovo-lab checkout without sibling products")

    def test_no_hardcoded_personal_paths_in_production_code(self):
        violations = []
        for repo, path in _iter_prod_files():
            if _repo_relative(repo, path) in PRIVATE_PATH_ALLOWLIST:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for marker in FORBIDDEN_PERSONAL_MARKERS:
                if marker in text:
                    violations.append(f"{repo}:{_repo_relative(repo, path)} contains {marker!r}")
        self.assertEqual([], violations, "个人本机路径泄漏进源码：\n" + "\n".join(violations))

    def test_no_exact_copy_pasted_large_modules_across_repos(self):
        by_hash = defaultdict(list)
        for repo, path in _iter_prod_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            if len(text.splitlines()) <= 50:
                continue
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
            by_hash[digest].append((repo, _repo_relative(repo, path)))
        duplicates = []
        for digest, rows in by_hash.items():
            repos = {repo for repo, _ in rows}
            if len(repos) >= 2:
                duplicates.append(f"{digest}: {rows}")
        self.assertEqual([], duplicates, "发现跨仓整文件复制粘贴（请下沉到 ovo-lab）：\n" + "\n".join(duplicates))

    def test_mcp_tool_budget_ratchet(self):
        for product, relative in MCP_FILES.items():
            path = FAMILY / relative
            if not path.is_file():
                continue
            count = path.read_text(encoding="utf-8", errors="ignore").count('"name": "')
            self.assertLessEqual(count, MCP_BUDGETS[product],
                                 "%s MCP tools grew to %d (budget %d)"
                                 % (product, count, MCP_BUDGETS[product]))
        self.assertEqual(12, MCP_BUDGETS["folovo"])

    def test_default_mcp_profile_exposes_at_most_12_tools(self):
        def _const_set_size(path: Path, var_name: str) -> int:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                val = None
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id == var_name:
                            val = node.value
                            break
                elif isinstance(node, ast.AnnAssign):
                    if isinstance(node.target, ast.Name) and node.target.id == var_name:
                        val = node.value
                if val is not None:
                    if isinstance(val, ast.Call) and val.args:
                        val = val.args[0]
                    if isinstance(val, (ast.Set, ast.Tuple, ast.List)):
                        return len(val.elts)
            return -1

        askovo_profile = FAMILY / "Askovo/skills/askovo/scripts/mcp_profile.py"
        if askovo_profile.is_file():
            text = askovo_profile.read_text(encoding="utf-8")
            self.assertIn('DEFAULT_PROFILE = "task"', text)
            askovo_count = _const_set_size(askovo_profile, "TASK_TOOL_NAMES")
            self.assertGreater(askovo_count, 0)
            self.assertLessEqual(askovo_count, 12, f"Askovo task profile grew to {askovo_count} tools")
        growovo_mcp = FAMILY / "Growovo/代码仓库/Growovo/mcp_server.py"
        if growovo_mcp.is_file():
            text = growovo_mcp.read_text(encoding="utf-8")
            self.assertIn('DEFAULT_MCP_PROFILE = "task"', text)
            growovo_count = _const_set_size(growovo_mcp, "TASK_TOOL_NAMES")
            self.assertGreater(growovo_count, 0)
            self.assertLessEqual(growovo_count, 12, f"Growovo task profile grew to {growovo_count} tools")
        vidovo_mcp = FAMILY / "Vidovo/360-agent/src/agent360/mcp_server.py"
        if vidovo_mcp.is_file():
            text = vidovo_mcp.read_text(encoding="utf-8")
            self.assertIn('DEFAULT_MCP_PROFILE = "task"', text)
            vidovo_count = _const_set_size(vidovo_mcp, "TASK_PROFILE_TOOLS")
            self.assertGreater(vidovo_count, 0)
            self.assertLessEqual(vidovo_count, 12, f"Vidovo task profile grew to {vidovo_count} tools")
        adovo_mcp = FAMILY / "Adovo/adovo/mcp.py"
        if adovo_mcp.is_file():
            text = adovo_mcp.read_text(encoding="utf-8")
            self.assertIn('DEFAULT_MCP_PROFILE = "task"', text)
            adovo_count = _const_set_size(adovo_mcp, "TASK_TOOL_NAMES")
            self.assertGreater(adovo_count, 0)
            self.assertLessEqual(adovo_count, 12, f"Adovo task profile grew to {adovo_count} tools")

    def test_no_normalized_copy_pasted_large_modules_across_repos(self):
        by_hash = defaultdict(list)
        for repo, path in _iter_prod_files():
            normalized = _normalized_source(path)
            if len(normalized.splitlines()) <= 100:
                continue
            digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
            by_hash[digest].append((repo, _repo_relative(repo, path)))
        duplicates = [rows for rows in by_hash.values()
                      if len({repo for repo, _ in rows}) >= 2]
        self.assertEqual([], duplicates,
                         "发现格式无关的近似复制（请下沉到 ovo-lab）：\n%s"
                         % "\n".join(str(rows) for rows in duplicates))

    def test_file_size_ratchet_never_grows(self):
        """T4-2/T4-3: existing oversized files only shrink; new files stay under 800 lines."""
        rows = {}
        for _repo, path in _iter_prod_files():
            rel = _repo_relative(_repo, path)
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

    def test_rust_file_size_ratchet_never_grows(self):
        source = ROOT / "verifier-rs" / "crates" / "ovo-launcher" / "src"
        if not source.is_dir():
            self.skipTest("Rust launcher source is unavailable")
        for path in sorted(source.glob("*.rs")):
            lines = len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
            if path.name in RUST_FILE_BASELINES:
                self.assertLessEqual(lines, RUST_FILE_BASELINES[path.name], "%s exceeds its Rust size baseline" % path.name)
            else:
                self.assertLessEqual(lines, RUST_NEW_FILE_LIMIT, "%s is a new oversized Rust module" % path.name)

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
                            violations.append(f"{repo}:{_repo_relative(repo, path)} imports {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top in forbidden:
                        violations.append(f"{repo}:{_repo_relative(repo, path)} imports from {node.module}")
        self.assertEqual([], violations, "禁止产品之间直接 import：\n" + "\n".join(violations))

    def test_grow_v2_has_no_eval_coupling(self):
        """T2-4: Growovo production grow_v2 must not import eval or learning shims."""
        path = FAMILY / "Growovo" / "代码仓库" / "Growovo" / "core" / "domains" / "growth" / "grow_v2.py"
        if not path.is_file():
            self.skipTest("grow_v2.py not present")
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        forbidden = {"ovo_eval", "grow_learning", "controlled_learning"}
        hits = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    parts = set(alias.name.split("."))
                    if parts & forbidden:
                        hits.append(f"line {node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod_parts = set((node.module or "").split("."))
                imported_names = {a.name for a in node.names}
                if (mod_parts & forbidden) or (imported_names & forbidden):
                    hits.append(f"line {node.lineno}: from {node.module} import {', '.join(sorted(imported_names))}")
        self.assertEqual([], hits, "grow_v2 禁止直接耦合评测/学习模块：\n" + "\n".join(hits))

    def test_askovo_has_no_line_sliced_part_fragments(self):
        """T4-3: Askovo must stay on semantic askovo/ modules, not sure_engine_parts/askovo_parts."""
        scripts = FAMILY / "Askovo" / "skills" / "askovo" / "scripts"
        if not scripts.is_dir():
            self.skipTest("Askovo scripts dir not present")
        self.assertFalse((scripts / "sure_engine_parts").exists(), "sure_engine_parts 不得回流")
        self.assertFalse((scripts / "askovo_parts").exists(), "askovo_parts 不得回流")
        self.assertTrue((FAMILY / "Askovo" / "askovo" / "chain" / "schema.py").is_file())
        self.assertTrue((FAMILY / "Askovo" / "askovo" / "chain" / "nodes.py").is_file())


# CTO review hardening (2026-12-31): dependency direction, root whitelists, money AST.
SHARED_LAYER_PRODUCT_FORBIDDEN = {
    "askovo", "growovo", "verovo", "buyer_ledger", "verovo_healthcheck",
    "folovo", "vidovo", "uep", "agent360", "resovo", "adovo",
}

REPO_ROOT_ALLOWLISTS = {
    "Verovo/代码仓库": (
        ['.github', 'archive', 'assets', 'benchmark', 'bundles', 'buyer-ledger', 'campaigns', 'conformance', 'design-rationale', 'docs', 'examples', 'experiments', 'extensions', 'fixtures', 'healthcheck', 'kernel-rs', 'lab', 'product', 'profiles', 'proposals', 'reference', 'registry', 'reports', 'schemas', 'scripts', 'sdk', 'skills', 'standard', 'tests', 'website', 'whitepaper'],
        ['.gitattributes', '.gitignore', 'AGENTS.md', 'CHANGELOG.md', 'CI-DISCIPLINE.md', 'CITATION.cff', 'CODE_OF_CONDUCT.md', 'CONTRIBUTING.md', 'GITHUB_LAUNCH.md', 'GOVERNANCE.md', 'LEGACY-MIGRATION.md', 'LICENSE', 'MANIFEST.in', 'README.md', 'README.zh-CN.md', 'RECONCILE.md', 'ROADMAP.md', 'SECURITY.md', 'action.yml', 'llms.txt', 'pyproject.toml', 'setup.py', 'verify_vectors.py', 'verovo-demo-report.html', 'verovo-report.html'],
    ),
    "Adovo": (
        ['scripts', '.github', 'adovo', 'docs', 'examples', 'kernel-rs', 'skills', 'tests'],
        ['MANIFEST.in', '.gitignore', 'AGENTS.md', 'LICENSE', 'README.md', 'README.zh-CN.md', 'VERSION', 'llms.txt', 'pyproject.toml', 'setup.py'],
    ),
}

REPO_ROOT_IGNORED_DIRS = {
    ".git", ".venv", "venv", "build", "dist", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".adovo", "临时工作区",
}


def _is_money_float_times_100(node: ast.AST) -> bool:
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult)):
        return False
    left_f = isinstance(node.left, ast.Call) and isinstance(node.left.func, ast.Name) and node.left.func.id == "float"
    right_f = isinstance(node.right, ast.Call) and isinstance(node.right.func, ast.Name) and node.right.func.id == "float"
    left_100 = isinstance(node.left, ast.Constant) and node.left.value in (100, 100.0)
    right_100 = isinstance(node.right, ast.Constant) and node.right.value in (100, 100.0)
    if not ((left_f and right_100) or (right_f and left_100)):
        return False
    text = ast.unparse(node).lower()
    return not any(tok in text for tok in ("ctr", "score", "pct", "rate", "ratio"))


class ArchitectureFitnessFunctionsTest(unittest.TestCase):
    """Low-cost CI fitness functions replacing prose-only constraints."""

    def test_shared_layer_never_imports_products(self):
        """Dependency direction: products -> ovo-lab only, never ovo-lab -> product.

        Cross-product exchange stays on family JSON schemas; Verovo and Adovo
        never import each other (enforced by test_no_direct_cross_product_imports).
        """
        violations = []
        for pkg in ("ovo_acceptance", "ovo_content", "ovo_runtime", "ovo_telemetry"):
            base = ROOT / pkg
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*.py")):
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
                except SyntaxError:
                    continue
                for node in ast.walk(tree):
                    mods = []
                    if isinstance(node, ast.Import):
                        mods = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                        mods = [node.module]
                    for mod in mods:
                        if mod.split(".")[0] in SHARED_LAYER_PRODUCT_FORBIDDEN:
                            violations.append(f"{path.relative_to(ROOT)}:{node.lineno} imports {mod}")
        self.assertEqual([], violations, "共享层禁止反向依赖产品包:\n" + "\n".join(violations))

    def test_root_directory_whitelists_and_no_new_root_html_or_command(self):
        for rel, (allowed_dirs, allowed_files) in REPO_ROOT_ALLOWLISTS.items():
            repo = FAMILY / rel
            if not repo.is_dir():
                continue
            dirs = {p.name for p in repo.iterdir() if p.is_dir() and p.name not in REPO_ROOT_IGNORED_DIRS and not p.name.endswith(".egg-info")}
            files = {p.name for p in repo.iterdir() if p.is_file() and p.name != ".git"}
            self.assertEqual(set(), dirs - set(allowed_dirs), f"{rel}: unregistered root directories added")
            self.assertEqual(set(), files - set(allowed_files), f"{rel}: unregistered root files added")
            self.assertEqual([], [p.name for p in repo.glob("*.command")])

    def test_money_ast_guards_on_finance_modules(self):
        violations = []
        adovo_root = FAMILY / "Adovo"
        # Released line in Family CI checks out a tag on a detached HEAD; ratchet new code on main/PR lines.
        head_probe = subprocess.run(["git", "-C", str(adovo_root), "symbolic-ref", "-q", "HEAD"], capture_output=True) if (adovo_root / ".git").exists() else None
        on_branch_checkout = head_probe is not None and head_probe.returncode == 0
        adovo_dir = adovo_root / "adovo"
        if adovo_dir.is_dir() and on_branch_checkout:
            for path in sorted(adovo_dir.rglob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
                for node in ast.walk(tree):
                    if _is_money_float_times_100(node):
                        violations.append(f"Adovo/{path.relative_to(adovo_dir)}:{node.lineno} float*100")
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "quantize":
                        if len(node.args) < 2 and not any(kw.arg == "rounding" for kw in node.keywords):
                            violations.append(f"Adovo/{path.relative_to(adovo_dir)}:{node.lineno} bare quantize")
        self.assertEqual([], violations, "金额 float/舍入守卫失败:\n" + "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
