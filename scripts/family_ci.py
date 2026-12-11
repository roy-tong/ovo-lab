#!/usr/bin/env python3
"""Run the family-level regression across repositories.

The per-product suites catch local regressions. This script catches the
cross-repository failures: shared contract drift, a missing install entry,
history-regression breakage, or one product moving ahead of the others.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
ASKKOVO = Path(os.environ.get("ASKKOVO_HOME") or (FAMILY / "Askovo"))
GROWOVO = Path(os.environ.get("GROWOVO_HOME") or (FAMILY / "Growovo/代码仓库/Growovo"))
VEROVO = Path(os.environ.get("VEROVO_HOME") or (FAMILY / "Verovo/代码仓库/healthcheck"))
FOLOVO = Path(os.environ.get("FOLOVO_HOME") or (FAMILY / "Folovo"))
MYTASTE = Path(os.environ.get("MYTASTE_HOME") or os.environ.get("MYVOICE_HOME")
               or (Path.home() / ".agents/skills/my-taste"))


def run_step(name, argv, cwd, timeout=900, env=None):
    merged = dict(os.environ)
    merged.update(env or {})
    started = time.perf_counter()
    done = subprocess.run(argv, cwd=str(cwd), text=True, capture_output=True,
                          timeout=timeout, env=merged)
    return {
        "step": name,
        "status": "PASS" if done.returncode == 0 else "FAIL",
        "returncode": done.returncode,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "tail": ((done.stdout or "") + (done.stderr or "")).strip()[-1200:],
    }


def product_steps(quick=False):
    steps = [
        ("askovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], ASKKOVO, None),
        ("growovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], GROWOVO, None),
        ("growovo-policy-lint", [sys.executable, "mkt.py", "cycle", "policy", "--lint", "--json"],
         GROWOVO, None),
        ("verovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], VEROVO, None),
        ("verovo-buyer-ledger", [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
         VEROVO.parent / "buyer-ledger", {"PYTHONPATH": "."}),
        ("folovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], FOLOVO, None),
        ("mytaste-tests", [sys.executable, "-m", "unittest", "discover", "-s", "registry/tests"],
         MYTASTE, None),
    ]
    if quick:
        return steps[:1]
    return steps


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true",
                        help="only ovo-lab assets and history regression")
    parser.add_argument("--public", action="store_true",
                        help="skip private history cases and missing local products")
    parser.add_argument("--install", action="store_true", help="run the clean-install check")
    parser.add_argument("--out", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    steps = []
    steps.append(run_step("ovo-lab-tests",
                          [sys.executable, "-m", "unittest", "discover", "-s", "tests"], ROOT))
    steps.append(run_step("suite-integrity",
                          [sys.executable, "scripts/suite_integrity.py", "--only",
                           "ovo-lab" if args.quick else ""], ROOT))
    steps.append(run_step("eval-validate", [sys.executable, "-m", "ovo_eval", "validate"], ROOT))
    steps.append(run_step("eval-audit", [sys.executable, "-m", "ovo_eval", "audit"], ROOT))
    steps.append(run_step("eval-selftest", [sys.executable, "-m", "ovo_eval", "selftest"], ROOT))
    if not args.quick:
        for name, argv, cwd, env in product_steps():
            if args.public and not cwd.is_dir():
                steps.append({"step": name, "status": "SKIPPED", "detail": "repository not present"})
                continue
            steps.append(run_step(name, argv, cwd, env=env))
    if not args.public and (ROOT / "benchmarks-private/cases").is_dir():
        with tempfile.TemporaryDirectory(prefix="family-ci-history-") as tmp:
            steps.append(run_step("history-regression",
                                  [sys.executable, "scripts/run_history_regression.py",
                                   "--out", tmp], ROOT, timeout=1200))
    if args.install:
        steps.append(run_step("install-check",
                              [sys.executable, "scripts/install_check.py", "--json"], ROOT,
                              timeout=1200))
    payload = {
        "schema": "ovo.family-ci/1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": {"quick": args.quick, "public": args.public, "install": args.install},
        "status": "PASS" if all(row["status"] in ("PASS", "SKIPPED") for row in steps) else "FAIL",
        "steps": steps,
        "boundary": "家族 CI 只证明这些本地/公开检查通过；不替代真实任务、外部回执或人工验收。",
    }
    if args.out:
        path = Path(args.out).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("家族 CI：%s" % payload["status"])
        for row in steps:
            print("- %-24s %-8s %8.1f ms" % (row["step"], row["status"],
                                             row.get("duration_ms", 0)))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
