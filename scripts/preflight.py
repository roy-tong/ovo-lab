#!/usr/bin/env python3
"""Read-only preflight for a host about to run an OVO task.

Checks the runtime pieces that most often turn a working development tree into
a failed external run: Python version, product repos, optional document
parsers, a browser, the My Taste renderer and free disk. Optional gaps are
warnings; a missing product repo or unsupported Python is a failure.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
REPOS = {
    "askovo": FAMILY / "Askovo",
    "growovo": FAMILY / "Growovo/代码仓库/Growovo",
    "verovo": FAMILY / "Verovo/代码仓库/healthcheck",
    "folovo": FAMILY / "Folovo",
    "vidovo": FAMILY / "Vidovo",
    "resovo": FAMILY / "Resovo",
    "adovo": FAMILY / "Adovo",
    "ovo-lab": ROOT,
}
OPTIONAL_MODULES = ("pypdf", "docx", "markitdown", "docling", "fitz",
                    "trafilatura", "playwright", "jieba")


def _tool_version(binary: str, args: tuple[str, ...] = ("--version",)) -> str:
    candidates = [shutil.which(binary)]
    cargo_bin = Path.home() / ".cargo" / "bin" / binary
    if not candidates[0] and cargo_bin.is_file():
        candidates.append(str(cargo_bin))
    path = next((c for c in candidates if c), "")
    if not path:
        return ""
    try:
        done = subprocess.run([path, *args], text=True, capture_output=True, timeout=10)
        return (done.stdout or done.stderr).strip().splitlines()[0] if done.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError, IndexError):
        return ""


def rust_toolchain_checks() -> list[dict]:
    rows = []
    rustc_ver = _tool_version("rustc")
    cargo_ver = _tool_version("cargo")
    wasm_ver = _tool_version("wasm-bindgen")
    rows.append({
        "check": "rust:rustc",
        "level": "ok" if rustc_ver else "warning",
        "value": rustc_ver or "optional_missing",
        "detail": "" if rustc_ver else "可选；Phase 2 Rust 验证/试点前运行 rustup 安装 stable + wasm32-unknown-unknown",
    })
    rows.append({
        "check": "rust:cargo",
        "level": "ok" if cargo_ver else "warning",
        "value": cargo_ver or "optional_missing",
        "detail": "" if cargo_ver else "可选；与 rustc 一同通过 rustup 安装",
    })
    rows.append({
        "check": "rust:wasm-bindgen",
        "level": "ok" if wasm_ver else "warning",
        "value": wasm_ver or "optional_missing",
        "detail": "" if wasm_ver else "可选；仅构建浏览器 WASM 打包产物时需要",
    })
    return rows


def module_status(name: str) -> dict:
    found = importlib.util.find_spec(name) is not None
    return {"name": name, "found": found,
            "level": "ok" if found else "warning"}


def chrome_status() -> dict:
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return {"path": candidate, "level": "ok"}
    return {"path": "", "level": "warning",
            "detail": "没有 Chrome/Chromium；视觉测量会保持 UNCHECKED"}


def mytaste_status() -> dict:
    home = Path(os.environ.get("FOLOVO_MYTASTE_HOME")
                or os.environ.get("OVO_MYTASTE_HOME")
                or os.environ.get("MYTASTE_HOME")
                or os.environ.get("FOLOVO_MYVOICE_HOME")
                or os.environ.get("OVO_MYVOICE_HOME")
                or os.environ.get("MYVOICE_HOME")
                or (Path.home() / ".agents/skills/my-taste"))
    manifest = home / "manifest.json"
    tokens = home / "design" / "tokens.json"
    if not manifest.is_file() or not tokens.is_file():
        return {"home": str(home), "level": "warning",
                "detail": "My Taste 声明式资产不在预期路径；Folovo 使用内置 ovo_content 主题"}
    try:
        version = json.loads(manifest.read_text(encoding="utf-8")).get("version", "")
    except (OSError, ValueError):
        version = ""
    return {"home": str(home), "version": version, "level": "ok",
            "detail": "声明式口吻/设计令牌；HTML 渲染由 ovo_content.slide_renderer 提供"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    checks = []
    py_ok = sys.version_info >= (3, 9)
    checks.append({"check": "python", "level": "ok" if py_ok else "error",
                   "value": sys.version.split()[0],
                   "detail": "" if py_ok else "需要 Python >= 3.9"})
    for name, path in REPOS.items():
        exists = path.is_dir()
        checks.append({"check": "repo:" + name, "level": "ok" if exists else "error",
                       "value": str(path), "detail": "" if exists else "仓库目录不存在"})
    for name in OPTIONAL_MODULES:
        checks.append(dict(check="module:" + name, **module_status(name)))
    checks.append(dict(check="browser", **chrome_status()))
    checks.append(dict(check="mytaste", **mytaste_status()))
    checks.extend(rust_toolchain_checks())
    try:
        usage = shutil.disk_usage(str(FAMILY))
        free_gb = round(usage.free / (1024 ** 3), 2)
        checks.append({"check": "disk_free_gb", "level": "ok" if free_gb >= 2 else "warning",
                       "value": free_gb,
                       "detail": "" if free_gb >= 2 else "低于 2GB；渲染与采集可能失败"})
    except OSError as exc:
        checks.append({"check": "disk_free_gb", "level": "warning",
                       "value": None, "detail": str(exc)})
    checks.append({"check": "network", "level": "not_checked", "value": None,
                   "detail": "preflight 不主动联网；真实采集与发送需单独授权"})
    failures = [row for row in checks if row["level"] == "error"]
    warnings = [row for row in checks if row["level"] == "warning"]
    payload = {
        "schema": "ovo.preflight/1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "FAIL" if failures else ("PASS_WITH_GAP" if warnings else "PASS"),
        "checks": checks,
        "boundary": "只检查本机依赖与路径；不证明账号授权、平台许可、外部服务或真实任务可用。",
    }
    if args.out:
        path = Path(args.out).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("preflight：%s" % payload["status"])
        for row in checks:
            print("- %-24s %-14s %s" % (row["check"], row["level"],
                                        row.get("detail") or row.get("value")))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
