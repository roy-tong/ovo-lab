#!/usr/bin/env python3
"""Zero-environment smoke runner for the OVO Lab product family.

Runs product CLI probes and offline demos inside a fresh temporary HOME with a
minimal PATH (/usr/bin:/bin plus optional --bin-dir) and reports cold/warm
timings, installed versions, and MCP stdio tools/list handshakes.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_CLI_PROBES = (
    ("askovo", ["askovo", "--version"]),
    ("growovo", ["mkt", "--version"]),
    ("verovo", ["verovo", "--version"]),
    ("verovo-ledger", ["verovo-ledger", "--help"]),
    ("folovo", ["folovo", "--version"]),
    ("vidovo", ["vidovo", "--version"]),
    ("resovo", ["resovo", "--version"]),
    ("adovo", ["adovo", "--version"]),
)

DEFAULT_DEMO_PROBES = (
    ("askovo-demo", ["askovo", "demo"]),
    ("growovo-demo", ["mkt", "demo"]),
    ("verovo-demo", ["verovo", "review", "--sample"]),
    ("adovo-demo", ["adovo", "demo"]),
)

DEFAULT_MCP_PROBES = (
    ("askovo-mcp", ["askovo-mcp"]),
    ("growovo-mcp", ["growovo-mcp"]),
    ("verovo-mcp", ["verovo-mcp"]),
    ("folovo-mcp", ["folovo-mcp"]),
    ("vidovo-mcp", ["vidovo", "mcp"]),
    ("resovo-mcp", ["resovo-mcp"]),
    ("adovo-mcp", ["adovo-mcp"]),
)


def clean_env(home: Path, bin_dir: str = "") -> Dict[str, str]:
    path_parts = []
    if bin_dir:
        path_parts.append(str(Path(bin_dir).expanduser().resolve()))
    path_parts.extend(["/usr/bin", "/bin"])
    return {
        "HOME": str(home),
        "PATH": os.pathsep.join(path_parts),
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "TERM": "dumb",
        "OVO_HOME": str(home / ".ovo"),
        "ADOVO_HOME": str(home / ".ovo" / "workspaces" / "adovo"),
        "GROWOVO_WORKSPACE": str(home / ".ovo" / "workspaces" / "growovo"),
        "FOLOVO_HOME": str(home / ".ovo" / "workspaces" / "folovo"),
        "RESOVO_HOME": str(home / ".ovo" / "workspaces" / "resovo"),
    }


def _run_probe(name: str, argv: List[str], env: Dict[str, str], cwd: Path, timeout: int = 30) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(argv, env=env, cwd=str(cwd), text=True, capture_output=True, timeout=timeout)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "name": name,
            "argv": argv,
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "duration_ms": elapsed_ms,
            "stdout_head": (proc.stdout or "").strip().splitlines()[:2],
            "stderr_head": (proc.stderr or "").strip().splitlines()[:2],
        }
    except (OSError, subprocess.SubprocessError) as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "name": name,
            "argv": argv,
            "ok": False,
            "returncode": -1,
            "duration_ms": elapsed_ms,
            "error": str(exc),
        }


def _mcp_handshake(name: str, argv: List[str], env: Dict[str, str], cwd: Path, timeout: int = 15) -> Dict[str, Any]:
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "ovo-smoke", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    payload = "".join(json.dumps(r) + "\n" for r in requests)
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(argv, input=payload, env=env, cwd=str(cwd), text=True, capture_output=True, timeout=timeout)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        tools_count = 0
        init_ok = False
        for line in (proc.stdout or "").splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("id") == 1 and "result" in msg:
                init_ok = True
            if msg.get("id") == 2 and "result" in msg:
                tools = (msg["result"] or {}).get("tools") or []
                tools_count = len(tools)
        ok = init_ok and tools_count > 0
        return {
            "name": name,
            "ok": ok,
            "init_ok": init_ok,
            "tool_count": tools_count,
            "duration_ms": elapsed_ms,
            "returncode": proc.returncode,
            "stderr_head": (proc.stderr or "").strip().splitlines()[:2] if not ok else [],
        }
    except (OSError, subprocess.SubprocessError) as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {"name": name, "ok": False, "init_ok": False, "tool_count": 0, "duration_ms": elapsed_ms, "error": str(exc)}


def run_smoke(bin_dir: str = "", include_demos: bool = False, include_mcp: bool = False) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="ovo-zero-env-") as tmp:
        home = Path(tmp)
        env = clean_env(home, bin_dir=bin_dir)
        for sub in ("adovo", "growovo", "folovo", "resovo"):
            (home / ".ovo" / "workspaces" / sub).mkdir(parents=True, exist_ok=True)
        cli_results = [_run_probe(n, cmd, env, home) for n, cmd in DEFAULT_CLI_PROBES]
        demo_results = [_run_probe(n, cmd, env, home, timeout=60) for n, cmd in DEFAULT_DEMO_PROBES] if include_demos else []
        mcp_results = [_mcp_handshake(n, cmd, env, home) for n, cmd in DEFAULT_MCP_PROBES] if include_mcp else []
        all_rows = cli_results + demo_results + mcp_results
        passed = sum(1 for r in all_rows if r["ok"])
        return {
            "path": env["PATH"],
            "cli": cli_results,
            "demos": demo_results,
            "mcp": mcp_results,
            "summary": {"passed": passed, "total": len(all_rows), "all_ok": passed == len(all_rows)},
            "boundary": "Checks bare-PATH CLI startup, offline demos, and MCP stdio handshakes in a temporary HOME; does not verify live external APIs or platform accounts.",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Zero-environment smoke check for OVO Lab")
    parser.add_argument("--bin-dir", default="", help="Directory containing shims (e.g. ~/.ovo/bin)")
    parser.add_argument("--demos", action="store_true", help="Run offline demos")
    parser.add_argument("--mcp", action="store_true", help="Run MCP stdio handshakes")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = run_smoke(bin_dir=args.bin_dir, include_demos=args.demos, include_mcp=args.mcp)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        s = result["summary"]
        print(f"zero-env-smoke: {s['passed']}/{s['total']} passed (PATH={result['path']})")
        for section in ("cli", "demos", "mcp"):
            for row in result[section]:
                mark = "OK" if row["ok"] else "FAIL"
                extra = f" tools={row['tool_count']}" if "tool_count" in row else ""
                print(f"  [{mark}] {row['name']}{extra} ({row['duration_ms']} ms)")
    return 0 if result["summary"]["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
