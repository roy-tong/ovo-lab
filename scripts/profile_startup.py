#!/usr/bin/env python3
"""Profile cold-start wall time and top cumulative imports for OVO Lab CLIs.

Uses ``python3 -X importtime`` to separate interpreter startup, Python imports
and CLI dispatch overhead across all 7 products and ``ovo-lab``.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent

DEFAULT_TARGETS: List[Tuple[str, List[str], Path, Dict[str, str]]] = [
    ("ovo-lab", [sys.executable, "-m", "ovo_acceptance", "--help"], ROOT, {}),
    ("askovo", [sys.executable, "skills/askovo/scripts/askovo.py", "--help"], FAMILY / "Askovo", {}),
    ("growovo", [sys.executable, "mkt_launcher.py", "--help"], FAMILY / "Growovo/代码仓库/Growovo", {}),
    ("verovo", [sys.executable, "-m", "verovo_healthcheck.cli", "--help"], FAMILY / "Verovo/代码仓库/healthcheck", {"PYTHONPATH": "."}),
    ("verovo-ledger", [sys.executable, "-m", "buyer_ledger.cli", "--help"], FAMILY / "Verovo/代码仓库/buyer-ledger", {"PYTHONPATH": "."}),
    ("folovo", [sys.executable, "-m", "folovo.fast_cli", "--help"], FAMILY / "Folovo", {"PYTHONPATH": "."}),
    ("vidovo", [sys.executable, "-m", "agent360.fast_cli", "--help"], FAMILY / "Vidovo", {"PYTHONPATH": "360-agent/src:uep/src"}),
    ("resovo", [sys.executable, "-m", "resovo.fast_cli", "--help"], FAMILY / "Resovo", {"PYTHONPATH": "."}),
    ("adovo", [sys.executable, "-m", "adovo.fast_cli", "--help"], FAMILY / "Adovo", {"PYTHONPATH": "."}),
]


def _pick_python(name: str) -> str:
    if name == "vidovo":
        vpy = FAMILY / "Vidovo/.venv/bin/python"
        if vpy.is_file():
            return str(vpy)
    return sys.executable


def _parse_importtime(stderr: str, top_n: int = 10) -> List[Dict[str, Any]]:
    rows: List[Tuple[float, float, str]] = []
    for line in stderr.splitlines():
        if not line.startswith("import time:"):
            continue
        payload = line[len("import time:"):].strip()
        parts = [p.strip() for p in payload.split("|")]
        if len(parts) != 3:
            continue
        try:
            self_us = int(parts[0])
            cum_us = int(parts[1])
        except ValueError:
            continue
        mod = parts[2].strip()
        rows.append((round(cum_us / 1000.0, 2), round(self_us / 1000.0, 2), mod))
    # Sort by cumulative descending, keep unique module names with largest cumulative time.
    rows.sort(key=lambda r: r[0], reverse=True)
    seen = set()
    out: List[Dict[str, Any]] = []
    for cum_ms, self_ms, mod in rows:
        if mod in seen:
            continue
        seen.add(mod)
        out.append({"module": mod, "cumulative_ms": cum_ms, "self_ms": self_ms})
        if len(out) >= top_n:
            break
    return out


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 1)


def profile_bare_python(runs: int) -> float:
    samples = []
    for _ in range(runs):
        t0 = time.perf_counter()
        subprocess.run([sys.executable, "-c", "pass"], capture_output=True, text=True, timeout=30)
        samples.append((time.perf_counter() - t0) * 1000.0)
    return round(statistics.median(samples), 1)


def profile_target(name: str, argv: List[str], cwd: Path, extra_env: Dict[str, str], runs: int, top_n: int) -> Dict[str, Any]:
    if not cwd.is_dir():
        return {"name": name, "status": "missing_repo", "cwd": str(cwd)}
    py = _pick_python(name)
    cmd = [py] + argv[1:]
    env = dict(os.environ)
    env.update(extra_env)
    samples: List[float] = []
    last_rc = 0
    last_err = ""
    for _ in range(runs):
        t0 = time.perf_counter()
        done = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=60)
        samples.append((time.perf_counter() - t0) * 1000.0)
        last_rc = done.returncode
        last_err = done.stderr or ""
    imp_cmd = [py, "-X", "importtime"] + argv[1:]
    imp_done = subprocess.run(imp_cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=60)
    top_imports = _parse_importtime(imp_done.stderr or "", top_n=top_n)
    return {
        "name": name,
        "status": "ok" if last_rc == 0 else "error",
        "returncode": last_rc,
        "python": py,
        "runs": runs,
        "median_ms": round(statistics.median(samples), 1),
        "p95_ms": _percentile(samples, 95),
        "min_ms": round(min(samples), 1),
        "max_ms": round(max(samples), 1),
        "top_imports": top_imports,
        "stderr_tail": "" if last_rc == 0 else last_err[-300:],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--out", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    bare_ms = profile_bare_python(max(3, args.runs))
    results = [
        profile_target(name, argv, cwd, env, max(1, args.runs), args.top)
        for name, argv, cwd, env in DEFAULT_TARGETS
    ]
    payload = {
        "report_type": "startup-profile/1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "bare_python_median_ms": bare_ms,
        "runs_per_target": args.runs,
        "targets": results,
    }
    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"启动剖析 (bare python3 median={bare_ms} ms, runs={args.runs})")
        for row in results:
            if row["status"] != "ok":
                print(f"- {row['name']:15s} {row['status']} (rc={row.get('returncode')})")
                continue
            slowest = row["top_imports"][0] if row["top_imports"] else {}
            slow_str = f"{slowest.get('module', '-')} ({slowest.get('cumulative_ms', 0)} ms)" if slowest else "-"
            print(f"- {row['name']:15s} median={row['median_ms']:6.1f} ms  p95={row['p95_ms']:6.1f} ms  top1={slow_str}")
    return 0 if all(row["status"] == "ok" for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
