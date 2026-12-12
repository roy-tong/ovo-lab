#!/usr/bin/env python3
"""家族级守卫：测试必须真的被收集、真的只跑一遍。

2026-12-05 在 Growovo 发现两类静默缺陷，绿色跑完全看不见：

1. `tests/test_discord_engine.py` 与 `tests/test_x_single_route.py` 里同名类
   被定义了两次，后一份覆盖前一份，前一份里独有的用例从此不再执行；
2. `tests/test_content_trust_fixtures.py` 继承了带 `test_*` 的基类，
   同一批基类用例被跑了两遍。

Askovo 自己的 `tests/test_suite_integrity.py` 只守 Askovo；其余四个仓库
没有任何等价检查，所以这两处能一直绿着。这里把守卫提到家族层，五个仓库
一起对账：**每个模块定义的 `def test_` 必须等于 unittest 实际收集到的用例数**，
并且同一模块内不允许重名类/函数。

边界：只证明「定义的用例被收集且只收集一次」，不证明这些用例断言有效。
"""
from __future__ import annotations

import argparse
import ast
import importlib
import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent

def _first_dir(*candidates: str | Path | None) -> Path:
    for item in candidates:
        if item and Path(item).expanduser().is_dir():
            return Path(item).expanduser()
    for item in candidates:
        if item:
            return Path(item).expanduser()
    return FAMILY


#: 与 `scripts/family_ci.py` 用同一套环境变量覆盖，保证两边看的是同一批目录。
TEST_ROOTS = [
    ("ovo-lab", ROOT),
    ("askovo", Path(os.environ.get("ASKKOVO_HOME") or (FAMILY / "Askovo"))),
    ("growovo", Path(os.environ.get("GROWOVO_HOME") or (FAMILY / "Growovo/代码仓库/Growovo"))),
    ("verovo", Path(os.environ.get("VEROVO_HOME") or (FAMILY / "Verovo/代码仓库/healthcheck"))),
    ("verovo-buyer-ledger",
     Path(os.environ.get("VEROVO_HOME") or (FAMILY / "Verovo/代码仓库/healthcheck")).parent
     / "buyer-ledger"),
    ("verovo-lab",
     Path(os.environ.get("VEROVO_HOME") or (FAMILY / "Verovo/代码仓库/healthcheck")).parent / "lab"),
    ("folovo", Path(os.environ.get("FOLOVO_HOME") or (FAMILY / "Folovo"))),
    ("my-voice", _first_dir(os.environ.get("MYVOICE_HOME"),
                            FAMILY / "agent-tool-center/skills/my-voice",
                            Path.home() / ".agents/skills/my-voice")),
    ("my-taste", _first_dir(os.environ.get("MYTASTE_HOME"),
                            FAMILY / "agent-tool-center/skills/my-taste",
                            Path.home() / ".agents/skills/my-taste") / "registry"),
]

HIDING_HOOKS = ("load_tests", "setUpModule", "tearDownModule")


def load_module(path: Path):
    for name in (path.stem, f"tests.{path.stem}"):
        try:
            return importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name not in (path.stem, "tests", f"tests.{path.stem}"):
                raise
    spec = importlib.util.spec_from_file_location(f"_suite_integrity_{path.stem}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(f"_suite_integrity_{path.stem}", module)
    spec.loader.exec_module(module)
    return module


def count_cases(suite) -> int:
    total = 0
    for item in suite:
        total += count_cases(item) if isinstance(item, unittest.TestSuite) else 1
    return total


def defined_tests(tree: ast.AST) -> int:
    return len([node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name.startswith("test_")])


def duplicate_names(tree: ast.AST) -> list[str]:
    """同一作用域内重名的类/函数：后者覆盖前者，前者里的用例静默消失。"""
    problems: list[str] = []
    for scope in ast.walk(tree):
        body = getattr(scope, "body", None)
        if not isinstance(body, list):
            continue
        seen: dict[str, int] = {}
        for node in body:
            if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not (isinstance(node, ast.ClassDef) or node.name.startswith("test_")):
                continue
            if node.name in seen:
                problems.append(f"{node.name} 在第 {seen[node.name]} 行已定义，第 {node.lineno} 行再次定义")
            else:
                seen[node.name] = node.lineno
    return problems


def scan_repo(label: str, repo: Path, *, allow_missing: bool = False) -> dict:
    tests_dir = repo / "tests"
    if not tests_dir.is_dir():
        return {
            "repo": label,
            "status": "SKIPPED" if allow_missing else "FAIL",
            "defined": 0,
            "collected": 0,
            "problems": [] if allow_missing else ["tests/ 不存在"],
            "detail": "tests/ 不存在",
        }
    sys.path.insert(0, str(tests_dir))
    sys.path.insert(0, str(repo))
    problems: list[str] = []
    defined = collected = 0
    for path in sorted(tests_dir.glob("test_*.py")):
        rel = path.relative_to(repo)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        want = defined_tests(tree)
        defined += want
        for hit in duplicate_names(tree):
            problems.append(f"{rel}: 重名定义 — {hit}")
        names = {node.name for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for hook in HIDING_HOOKS:
            if hook in names:
                problems.append(f"{rel}: 模块级 {hook}() 可以跳过或隐藏用例，请移进 TestCase")
        try:
            module = load_module(path)
        except Exception as exc:  # noqa: BLE001 - 导入失败必须显式报出
            problems.append(f"{rel}: 导入失败 {type(exc).__name__}: {exc}")
            continue
        got = count_cases(unittest.TestLoader().loadTestsFromModule(module))
        collected += got
        if want != got:
            problems.append(
                f"{rel}: 定义 {want} 条，实际收集 {got} 条（差 {want - got}）"
                " — 通常是有类没继承 TestCase，或同名类被覆盖")
    return {
        "repo": label,
        "status": "PASS" if not problems else "FAIL",
        "defined": defined,
        "collected": collected,
        "problems": problems,
    }


def scan_one(label: str, repo: Path) -> dict:
    """单个仓库必须在**独立进程**里扫描：五个仓库的测试模块同名同包名，
    共用一个进程时 `sys.modules` 会互相顶替，对账结果不可信。"""
    import subprocess

    done = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--repo", f"{label}={repo}", "--json"],
        text=True, capture_output=True, timeout=1800, cwd=str(repo))
    if done.returncode not in (0, 1) or not done.stdout.strip():
        return {
            "repo": label,
            "status": "FAIL",
            "defined": 0,
            "collected": 0,
            "problems": [
                f"扫描进程异常退出 {done.returncode}: {(done.stderr or done.stdout).strip()[-600:]}"
            ],
        }
    payload = json.loads(done.stdout)
    return payload["repos"][0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--allow-missing", action="store_true",
                        help="仓库不在时算 SKIPPED 而不是 FAIL")
    parser.add_argument("--repo", default="",
                        help="内部模式：只扫描一个仓库，格式 <label>=<path>")
    parser.add_argument("--only", default="",
                        help="只扫描指定仓库，逗号分隔（如 ovo-lab,growovo）")
    args = parser.parse_args()
    if args.repo:
        label, _, raw = args.repo.partition("=")
        payload = {"repos": [scan_repo(label, Path(raw).resolve())]}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["repos"][0]["status"] == "PASS" else 1
    rows = []
    wanted = {name.strip() for name in args.only.split(",") if name.strip()}
    for label, repo in TEST_ROOTS:
        if wanted and label not in wanted:
            continue
        if not repo.is_dir():
            rows.append({
                "repo": label,
                "status": "SKIPPED" if args.allow_missing else "FAIL",
                "defined": 0,
                "collected": 0,
                "problems": [] if args.allow_missing else [f"仓库不在: {repo}"],
                "detail": "仓库不在",
            })
            continue
        rows.append(scan_one(label, repo))
    status = "PASS" if all(row["status"] in ("PASS", "SKIPPED") for row in rows) else "FAIL"
    payload = {
        "schema": "ovo.suite-integrity/1",
        "status": status,
        "repos": rows,
        "boundary": "只证明定义的用例被收集且只收集一次；不证明这些用例的断言有效。",
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"用例收集完整性：{status}")
        for row in rows:
            if row["status"] == "SKIPPED":
                print(f"- {row['repo']:<22} SKIPPED  {row.get('detail', '')}")
                continue
            defined_val = row.get("defined")
            collected_val = row.get("collected")
            if defined_val is None or collected_val is None:
                print(f"- {row['repo']:<22} {row['status']:<8} {row.get('detail', '')}")
            else:
                print(f"- {row['repo']:<22} {row['status']:<8} "
                      f"定义 {defined_val} / 收集 {collected_val}")
            for problem in row.get("problems") or ():
                print(f"    ! {problem}")
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
