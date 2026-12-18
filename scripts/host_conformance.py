#!/usr/bin/env python3
"""Host conformance suite: separate local discovery from real host execution.

The suite covers ten dimensions per product: discovery, installation,
invocation, context, authorization, execution, recovery, delivery, telemetry
and upgrade. Local CLI/Skill/MCP discovery can be probed here; the other
dimensions need a named host session with a run record (`scripts/host_acceptance.py`
writes one). They stay ``UNCHECKED`` until such a record exists — a startable
MCP server is not host conformance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()

DIMENSIONS = (
    "discovery", "installation", "invocation", "context", "authorization",
    "execution", "recovery", "delivery", "telemetry", "upgrade",
)

MCP_COMMANDS = {
    "askovo": ["askovo-mcp"],
    "growovo": ["growovo-mcp"],
    "verovo": ["verovo-mcp"],
    "folovo": ["folovo-mcp"],
    "vidovo": ["vidovo", "mcp"],
    "resovo": ["resovo-mcp"],
}

#: Source-tree fallbacks used when the console scripts are not installed.
#: They are local discovery evidence, not a real host session.
SOURCE_MCP = {
    "askovo": {
        "cwd": FAMILY / "Askovo", "argv": ["skills/askovo/scripts/askovo_mcp.py"],
        "env": {},
    },
    "growovo": {
        "cwd": FAMILY / "Growovo/代码仓库/Growovo", "argv": ["mcp_server.py"],
        "env": {},
    },
    "verovo": {
        "cwd": FAMILY / "Verovo/代码仓库",
        "argv": ["-m", "verovo_healthcheck.mcp_server"],
        "env": {"PYTHONPATH": str(FAMILY / "Verovo/代码仓库/healthcheck")},
    },
    "folovo": {
        "cwd": FAMILY / "Folovo", "argv": ["-m", "folovo.mcp"], "env": {},
    },
    "vidovo": {
        "cwd": FAMILY / "Vidovo/360-agent",
        "argv": ["-m", "agent360.mcp_server"],
        "env": {"PYTHONPATH": str(FAMILY / "Vidovo/360-agent/src")},
        "python": FAMILY / "Vidovo/.venv/bin/python",
    },
    "resovo": {
        "cwd": FAMILY / "Resovo", "argv": ["-m", "resovo.mcp"], "env": {},
    },
}


def _tool_roots() -> Dict[str, Path]:
    return {
        "askovo": FAMILY / "Askovo",
        "growovo": FAMILY / "Growovo/代码仓库/Growovo",
        "verovo": FAMILY / "Verovo/代码仓库",
        "folovo": FAMILY / "Folovo",
        "vidovo": FAMILY / "Vidovo",
        "resovo": FAMILY / "Resovo",
    }


def _mcp_exchange(command: List[str], *, cwd: Path, env: Dict[str, str],
                  timeout: float = 30.0) -> Dict[str, Any]:
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "ovo-host-conformance", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
            "name": "__ovo_nonexistent_conformance_probe__", "arguments": {}}},
    ]
    request = "\n".join(json.dumps(item) for item in requests) + "\n"
    merged = dict(os.environ)
    merged.update(env)
    try:
        done = subprocess.run(command, input=request, text=True, cwd=str(cwd),
                              capture_output=True, timeout=timeout, env=merged)
    except subprocess.TimeoutExpired:
        return {"status": "FAIL", "reason": "tools/list timed out"}
    if done.returncode != 0:
        return {"status": "FAIL", "reason": (done.stderr or done.stdout)[-600:]}
    tools_found = None
    unknown_rejected = False
    for line in (done.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict) and payload.get("id") == 2:
            tools = (payload.get("result") or {}).get("tools")
            if isinstance(tools, list):
                tools_found = tools
        elif isinstance(payload, dict) and payload.get("id") == 3:
            err = payload.get("error") or {}
            res = payload.get("result") or {}
            if err.get("code") in (-32601, -32602) or res.get("isError") is True:
                unknown_rejected = True
    if tools_found is not None:
        return {
            "status": "PASS",
            "tool_count": len(tools_found),
            "unknown_tool_rejected": unknown_rejected,
            "boundary": "tools/list + unknown-tool rejection proves protocol wiring only",
        }
    return {"status": "FAIL", "reason": "no tools/list response"}


def _probe_mcp(argv: List[str], *, product: str = "", timeout: float = 30.0) -> Dict[str, Any]:
    if not argv:
        return {"status": "UNCHECKED", "reason": "no MCP command is declared for %s" % (product or "this product")}
    executable = shutil.which(argv[0])
    if executable:
        return _mcp_exchange([executable, *argv[1:]], cwd=Path.cwd(), env={},
                             timeout=timeout)
    source = SOURCE_MCP.get(product or "")
    if source is None:
        return {"status": "UNCHECKED", "reason": "%s is not installed" % argv[0]}
    python = Path(str(source.get("python") or ""))
    if not python.is_file():
        python = Path(sys.executable)
    command = [str(python), *source["argv"]]
    return _mcp_exchange(command, cwd=source["cwd"], env=source["env"], timeout=timeout)


def _probe_skill(root: Path, manifest: Dict[str, Any]) -> Dict[str, Any]:
    relative = str((manifest.get("skill") or {}).get("path") or "")
    if not relative:
        return {"status": "UNCHECKED", "reason": "skill path is not declared"}
    path = Path(relative)
    if not path.is_absolute():
        path = FAMILY / path
    if not path.is_file():
        return {"status": "FAIL", "reason": "skill file is missing: %s" % path}
    raw = path.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    expected_sha = str((manifest.get("skill") or {}).get("sha256") or "")
    if expected_sha and expected_sha != "missing" and actual_sha != expected_sha:
        return {"status": "FAIL", "reason": "skill sha256 mismatch with release manifest",
                "expected": expected_sha, "actual": actual_sha}
    text = raw.decode("utf-8", errors="replace")
    fm = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    has_name = bool(fm and re.search(r"(?m)^name\s*:\s*\S+", fm.group(1)))
    has_desc = bool(fm and re.search(r"(?m)^description\s*:\s*\S+", fm.group(1)))
    if not (has_name and has_desc):
        return {"status": "FAIL", "reason": "skill frontmatter requires name and description"}
    return {"status": "PASS", "path": relative, "sha256": actual_sha,
            "frontmatter_valid": True}


SOURCE_CLI = {
    "askovo": {"cwd": FAMILY / "Askovo",
               "argv": ["skills/askovo/scripts/askovo.py", "--version"], "env": {}},
    "growovo": {"cwd": FAMILY / "Growovo/代码仓库/Growovo",
                "argv": ["mkt.py", "--help"], "env": {}},
    "verovo": {"cwd": FAMILY / "Verovo/代码仓库",
               "argv": ["-m", "verovo_healthcheck.cli", "--version"],
               "env": {"PYTHONPATH": str(FAMILY / "Verovo/代码仓库/healthcheck")}},
    "folovo": {"cwd": FAMILY / "Folovo", "argv": ["-m", "folovo.cli", "--version"],
               "env": {}},
    "vidovo": {"cwd": FAMILY / "Vidovo/360-agent",
               "argv": ["-m", "agent360.cli", "--help"],
               "env": {"PYTHONPATH": str(FAMILY / "Vidovo/360-agent/src")},
               "python": FAMILY / "Vidovo/.venv/bin/python"},
}


def _probe_cli(manifest: Dict[str, Any], product: str = "") -> Dict[str, Any]:
    command = str(manifest.get("cli_entrypoint") or "")
    found = shutil.which(command) if command else None
    if found:
        return {"status": "PASS", "path": command,
                "boundary": "executable discovery only; the task flow is not exercised"}
    source = SOURCE_CLI.get(product)
    if source is None:
        return {"status": "UNCHECKED", "reason": "%s is not installed" % command}
    python = Path(str(source.get("python") or ""))
    if not python.is_file():
        python = Path(sys.executable)
    command_line = [str(python), *source["argv"]]
    merged = dict(os.environ)
    merged.update(source["env"])
    try:
        done = subprocess.run(command_line, cwd=str(source["cwd"]), env=merged,
                              text=True, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        return {"status": "FAIL", "reason": "CLI probe timed out"}
    if done.returncode != 0:
        return {"status": "FAIL", "reason": (done.stderr or done.stdout)[-600:]}
    return {"status": "PASS", "path": "source:%s" % source["argv"][0],
            "boundary": "source CLI starts; the task flow is not exercised"}


def build_report(manifest: Dict[str, Any], *, roots: Dict[str, Path] | None = None,
                 mcp_probe: Callable[[List[str]], Dict[str, Any]] = _probe_mcp,
                 cli_probe: Callable[[Dict[str, Any], str], Dict[str, Any]] = _probe_cli,
                 skill_probe: Callable[[Path, Dict[str, Any]], Dict[str, Any]] = _probe_skill,
                 evidence: Dict[str, Any] | None = None,
                 ) -> Dict[str, Any]:
    roots = roots or _tool_roots()
    ev_products = (evidence or {}).get("products") if isinstance(evidence, dict) else None
    ev_host = (evidence or {}).get("host") if isinstance(evidence, dict) else None
    products = {}
    for name, config in (manifest.get("products") or {}).items():
        root = roots.get(name, FAMILY)
        discovery = {
            "cli": cli_probe(config, name),
            "skill": skill_probe(root, config),
            "mcp": mcp_probe(MCP_COMMANDS.get(name, []), product=name),
        }
        dimensions = {dimension: {"status": "UNCHECKED",
                                  "reason": "requires a named real host session"}
                      for dimension in DIMENSIONS}
        if isinstance(ev_products, dict) and isinstance(ev_products.get(name), dict):
            ev_prod = ev_products[name]
            ev_version = str(ev_prod.get("version") or "")
            expected_version = str(config.get("version") or "")
            version_stale = bool(ev_version and expected_version and ev_version != expected_version)
            ev_dims = (ev_prod.get("dimensions") or {})
            for dimension in DIMENSIONS:
                if dimension == "discovery":
                    continue
                row = ev_dims.get(dimension)
                if isinstance(row, dict) and row.get("status") in ("PASS", "PASS_WITH_GAP", "FAIL", "UNCHECKED"):
                    entry = dict(row)
                    if version_stale and entry.get("status") in ("PASS", "PASS_WITH_GAP"):
                        entry["status"] = "UNCHECKED"
                        entry["stale_evidence"] = True
                        entry["reason"] = (
                            f"evidence recorded for version {ev_version}, current manifest is {expected_version}"
                        )
                    dimensions[dimension] = entry
        dimensions["discovery"] = {
            "status": "PASS" if all(row.get("status") == "PASS"
                                    for row in discovery.values()) else "INCOMPLETE",
            "detail": discovery,
            "boundary": "CLI/Skill/MCP discovery is not delegation or acceptance",
        }
        products[name] = {
            "release_channel": config.get("release_channel"),
            "version": config.get("version"),
            "dimensions": dimensions,
        }
    statuses = [row["dimensions"][dimension]["status"]
                for row in products.values() for dimension in DIMENSIONS
                if dimension != "discovery"]
    if any(status == "FAIL" for status in statuses):
        real_host_status = "FAIL"
    elif all(status == "PASS" for status in statuses):
        real_host_status = "PASS"
    elif any(status == "PASS_WITH_GAP" for status in statuses):
        real_host_status = "PASS_WITH_GAP"
    else:
        real_host_status = "UNCHECKED"
    return {
        "schema_version": "1",
        "generated_from": "website/release-manifest.json",
        "host_evidence": {
            "run_id": (evidence or {}).get("run_id", ""),
            "host": ev_host or {},
        } if evidence else None,
        "products": products,
        "summary": {
            "products": len(products),
            "local_discovery_complete": all(
                row["dimensions"]["discovery"]["status"] == "PASS"
                for row in products.values()),
            "real_host_conformance": real_host_status,
        },
        "boundary": (
            "本地只能验证发现层。安装、调用、上下文、授权、执行、恢复、交付、"
            "遥测与升级必须有具名宿主运行记录；未运行时保持 UNCHECKED，不能把"
            "「MCP 能启动」写成宿主兼容。"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default=str(FAMILY / "website" / "release-manifest.json"))
    parser.add_argument("--evidence", default="",
                        help="Optional real host conformance evidence JSON file")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    evidence = (json.loads(Path(args.evidence).expanduser().read_text(encoding="utf-8"))
                if args.evidence else None)
    report = build_report(manifest, evidence=evidence)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).expanduser().write_text(text, encoding="utf-8")
    if args.json:
        print(text)
    else:
        print("host conformance: local discovery=%s, real host=%s"
              % ("PASS" if report["summary"]["local_discovery_complete"] else "INCOMPLETE",
                 report["summary"]["real_host_conformance"]))
        for name, row in report["products"].items():
            print("- %-8s %s" % (name, row["dimensions"]["discovery"]["status"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
