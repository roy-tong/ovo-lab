#!/usr/bin/env python3
"""Read-only preflight for a host about to run an OVO task.

Checks the runtime pieces that most often turn a working development tree into
a failed external run: Python version, product repos, optional document
parsers, a browser, the My Voice renderer and free disk. Optional gaps are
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
    "ovo-lab": ROOT,
}
OPTIONAL_MODULES = ("pypdf", "docx", "markitdown", "docling", "fitz",
                    "trafilatura", "playwright", "jieba")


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


def myvoice_status() -> dict:
    home = Path(os.environ.get("FOLOVO_MYVOICE_HOME")
                or os.environ.get("OVO_MYVOICE_HOME")
                or os.environ.get("MYVOICE_HOME")
                or (Path.home() / ".agents/skills/my-voice"))
    manifest = home / "manifest.json"
    renderer = home / "registry" / "render_deck.py"
    if not manifest.is_file() or not renderer.is_file():
        return {"home": str(home), "level": "warning",
                "detail": "My Voice manifest/renderer 不在预期路径；创意稿会走 host fallback"}
    try:
        version = json.loads(manifest.read_text(encoding="utf-8")).get("version", "")
    except (OSError, ValueError):
        version = ""
    done = subprocess.run([sys.executable, str(renderer), "--probe"],
                          capture_output=True, text=True, timeout=30)
    probe = {}
    if done.returncode == 0:
        try:
            probe = json.loads(done.stdout)
        except ValueError:
            probe = {}
    return {"home": str(home), "version": version, "level": "ok" if probe else "warning",
            "probe": probe, "detail": "" if probe else (done.stderr or "probe failed")[-300:]}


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
    checks.append(dict(check="myvoice", **myvoice_status()))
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
