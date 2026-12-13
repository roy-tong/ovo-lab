#!/usr/bin/env python3
"""Record one named host session against one product.

Local discovery (``host_conformance.py``) proves a CLI, Skill or MCP server
starts. It cannot prove the host delegates a real task, reads the authorized
workspace, delivers an artifact, or recovers after an interruption. This
script records those dimensions for one explicit run and emits
``ovo.host-session/1`` evidence, which ``host_conformance.py --evidence``
consumes.

Nothing here invents a host session: an adapter with an empty ``command``
stays ``NOT_RUN``. A dimension without evidence stays ``UNCHECKED``; a
timeout is a failed execution even when recovery later succeeds.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()
ADAPTERS = ROOT / "eval_policies" / "host-adapters.json"
MANIFEST = FAMILY / "website" / "release-manifest.json"
DEFAULT_TELEMETRY = Path("~/.ovo/telemetry-outbox").expanduser()
STATUSES = ("PASS", "PASS_WITH_GAP", "FAIL", "UNCHECKED")
DIMENSIONS = (
    "discovery", "installation", "invocation", "context", "authorization",
    "execution", "recovery", "delivery", "telemetry", "upgrade",
)
SCHEMA = "ovo.host-session/1"
SKIP_PARTS = {".git", "__pycache__", ".venv", "node_modules", ".pytest_cache"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _snapshot(root: Path) -> Dict[str, str]:
    if not root.is_dir():
        return {}
    snapshot = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_PARTS for part in path.parts):
            continue
        try:
            snapshot[str(path.relative_to(root))] = _sha256_file(path)
        except OSError:
            continue
    return snapshot


def _changed(before: Dict[str, str], after: Dict[str, str]) -> List[str]:
    return sorted(path for path, digest in after.items() if before.get(path) != digest)


def _dim(status: str, reason: str = "", **evidence: Any) -> Dict[str, Any]:
    if status not in STATUSES:
        raise ValueError("unknown dimension status: %s" % status)
    row: Dict[str, Any] = {"status": status}
    if reason:
        row["reason"] = reason
    if evidence:
        row["evidence"] = evidence
    return row


def load_adapters(path: Path = ADAPTERS) -> Dict[str, Any]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit("cannot read host adapters %s: %s" % (path, exc)) from exc
    if not isinstance(document, dict):
        raise SystemExit("%s must contain one JSON object" % path)
    return document


def adapter_command(adapter: Dict[str, Any], *, explicit: str = "",
                    prompt: str, workspace: Path) -> List[str]:
    """Resolve the argv. ``command`` must be filled in; templates stay NOT_RUN."""
    template = explicit or ""
    if not template:
        command = adapter.get("command")
        if isinstance(command, list) and command:
            template = " ".join(shlex.quote(str(part)) for part in command)
        elif isinstance(command, str) and command.strip():
            template = command
    if not template.strip():
        return []
    tokens = shlex.split(template)
    if not any("{prompt}" in token for token in tokens):
        tokens.append(prompt)
    return [token.replace("{prompt}", prompt).replace("{workspace}", str(workspace))
            for token in tokens]


def _execute(argv: List[str], *, cwd: Path, env: Dict[str, str],
             timeout: float) -> Dict[str, Any]:
    started = time.perf_counter()
    merged = dict(os.environ)
    merged.update(env)
    try:
        done = subprocess.run(argv, cwd=str(cwd), text=True, capture_output=True,
                              timeout=timeout, env=merged)
        return {
            "exit_code": done.returncode,
            "stdout": done.stdout or "",
            "stderr": done.stderr or "",
            "timed_out": False,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {
            "exit_code": None,
            "stdout": stdout,
            "stderr": stderr,
            "timed_out": True,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except OSError as exc:
        return {
            "exit_code": None,
            "stdout": "",
            "stderr": str(exc),
            "timed_out": False,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        }


def _artifact_token(workspace: Path, artifact: str, token: str) -> Tuple[bool, str]:
    path = workspace / artifact
    if not path.is_file():
        return False, "artifact %s is missing" % artifact
    if not token:
        return True, "artifact exists; no token was required"
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return False, "artifact %s is unreadable: %s" % (artifact, exc)
    if token not in text:
        return False, "artifact %s does not contain the input token" % artifact
    return True, "artifact contains the input token"


def _installation(product: str, explicit: str) -> Dict[str, Any]:
    command = explicit.strip()
    if not command:
        try:
            manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest = {}
        cli = ((manifest.get("products") or {}).get(product) or {}).get("cli_entrypoint")
        if not cli:
            return _dim("UNCHECKED", "no product CLI declared for %r" % product)
        command = "%s --version" % shlex.quote(str(cli))
    argv = shlex.split(command)
    if not argv:
        return _dim("UNCHECKED", "empty installation command")
    found = shutil.which(argv[0]) or (argv[0] if Path(argv[0]).exists() else "")
    if not found:
        return _dim("UNCHECKED", "%s is not installed" % argv[0])
    result = _execute(argv, cwd=Path.cwd(), env={}, timeout=60)
    if result["exit_code"] == 0:
        return _dim("PASS", "product CLI starts", command=command,
                    stdout=result["stdout"].strip()[-300:])
    return _dim("FAIL", "product CLI failed to start", command=command,
                stderr=result["stderr"].strip()[-600:])


def _product_version(product: str, explicit: str) -> str:
    if explicit:
        return explicit
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    return str(((manifest.get("products") or {}).get(product) or {}).get("version") or "")


def _interrupted_execute(argv: List[str], *, cwd: Path, env: Dict[str, str],
                         timeout: float, interrupt_after: float = 0.0) -> Dict[str, Any]:
    """Run the host, optionally terminating it to simulate a real interruption."""
    merged = dict(os.environ)
    merged.update(env)
    started = time.perf_counter()
    process = subprocess.Popen(argv, cwd=str(cwd), text=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               env=merged)
    wait = interrupt_after if interrupt_after and interrupt_after > 0 else timeout
    try:
        stdout, stderr = process.communicate(timeout=wait)
        return {"exit_code": process.returncode, "stdout": stdout or "",
                "stderr": stderr or "", "timed_out": False, "interrupted": False,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1)}
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            stdout, stderr = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
        interrupted = bool(interrupt_after and interrupt_after > 0)
        return {"exit_code": process.returncode, "stdout": stdout or "",
                "stderr": stderr or "", "timed_out": not interrupted,
                "interrupted": interrupted,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1)}


def _product_tools(product: str) -> set:
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    return {str(row.get("name") or "") for row in
            ((manifest.get("products") or {}).get(product) or {}).get("mcp_tools") or []
            if row.get("name")}


def _tool_ledger(workspace: Path, record_id: str, product: str,
                 marker_seen: bool) -> Dict[str, Any]:
    """A self-written file is not enough; entries must bind this run and tool."""
    path = workspace / "output" / "tool_calls.jsonl"
    if not path.is_file():
        if marker_seen:
            return {"status": "PASS_WITH_GAP",
                    "reason": "transcript marker only; no run-scoped tool ledger"}
        return {"status": "UNCHECKED", "reason": "no tool-call ledger"}
    names = _product_tools(product)
    verified, unscoped = [], []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return {"status": "FAIL", "reason": "tool ledger is unreadable: %s" % exc}
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        tool = str(row.get("tool") or row.get("name") or row.get("tool_name") or "")
        known = (tool in names or (product and tool.startswith(product + "_"))
                 or (product == "growovo" and tool.startswith("mkt_")))
        if not known:
            continue
        run_id = str(row.get("run_id") or row.get("runId") or "")
        (verified if run_id == record_id else unscoped).append(tool)
    if verified:
        return {"status": "PASS", "reason": "run-scoped product tool call recorded",
                "tools": sorted(set(verified))[:10], "run_id": record_id}
    if unscoped:
        return {"status": "PASS_WITH_GAP",
                "reason": "tool calls exist but none bind this run_id",
                "tools": sorted(set(unscoped))[:10]}
    if marker_seen:
        return {"status": "PASS_WITH_GAP",
                "reason": "transcript marker only; ledger has no known product tool"}
    return {"status": "UNCHECKED", "reason": "tool ledger has no known product tool"}


def _telemetry_matches(telemetry_dir: Path, record_id: str) -> List[str]:
    """Return evidence locations whose event payload carries this run id."""
    matches: List[str] = []
    if not telemetry_dir.is_dir():
        return matches
    for path in sorted(telemetry_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            if path.suffix == ".jsonl":
                for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                    if record_id and record_id in line:
                        matches.append(str(path))
                        break
            elif path.name.endswith(".db"):
                connection = sqlite3.connect(
                    path.resolve().as_uri() + "?mode=ro", uri=True)
                try:
                    for table in ("events", "dead_events"):
                        try:
                            rows = connection.execute(
                                "SELECT payload FROM %s" % table).fetchall()
                        except sqlite3.Error:
                            continue
                        if any(record_id in str(row[0] or "") for row in rows):
                            matches.append("%s#%s" % (path, table))
                            break
                finally:
                    connection.close()
        except (OSError, sqlite3.Error):
            continue
    return matches


def _authorization_dimension(path: Optional[Path], secret: str,
                             product: str) -> Dict[str, Any]:
    if path is None:
        return _dim("UNCHECKED", "no authorization evidence supplied")
    if not path.is_file():
        return _dim("UNCHECKED", "authorization evidence does not exist")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _dim("FAIL", "authorization evidence is not valid JSON: %s" % exc)
    if not isinstance(document, dict):
        return _dim("FAIL", "authorization evidence must be one JSON object")
    digest = _sha256_file(path)
    if document.get("grant_id"):
        try:
            from ovo_runtime.authorization import AuthorizationGrant, GrantError
            grant = AuthorizationGrant.from_dict(document)
            try:
                grant.verify(secret=secret, product=product,
                             require_signature=bool(secret))
            except GrantError as exc:
                if "requires a secret" in str(exc):
                    return _dim("PASS_WITH_GAP",
                                "signed grant present; no secret supplied to verify it",
                                evidence_sha256=digest, grant_id=grant.grant_id,
                                fingerprint=grant.fingerprint())
                return _dim("FAIL", "authorization grant failed verification: %s" % exc,
                            evidence_sha256=digest, grant_id=grant.grant_id)
            if grant.signature:
                return _dim("PASS", "signed authorization grant verified for this product",
                            evidence_sha256=digest, grant_id=grant.grant_id,
                            fingerprint=grant.fingerprint(), signed=True)
            return _dim("PASS_WITH_GAP",
                        "unsigned grant verified structurally; no signature was checked",
                        evidence_sha256=digest, grant_id=grant.grant_id,
                        fingerprint=grant.fingerprint(), signed=False)
        except Exception as exc:  # pragma: no cover - defensive import/format path
            return _dim("FAIL", "authorization grant is invalid: %s" % exc,
                        evidence_sha256=digest)
    if document.get("authorization_id") or document.get("authorized_by"):
        return _dim("PASS_WITH_GAP",
                    "owner authorization record present; it is not a session grant",
                    evidence_sha256=digest,
                    authorized_by=str(document.get("authorized_by") or ""))
    return _dim("UNCHECKED",
                "file exists but is not an AuthorizationGrant or owner authorization",
                evidence_sha256=digest)


def _upgrade_dimension(command: str, installation_command: str, product: str,
                       expected: str, timeout: float,
                       env: Dict[str, str]) -> Dict[str, Any]:
    if not command.strip():
        return _dim("UNCHECKED", "no upgrade command supplied")
    upgrade = _execute(shlex.split(command), cwd=Path.cwd(), env=env, timeout=timeout)
    if upgrade["exit_code"] != 0:
        return _dim("FAIL", "upgrade command failed", command=command,
                    stderr=upgrade["stderr"].strip()[-600:])
    if not installation_command.strip():
        return _dim("PASS_WITH_GAP", "upgrade command exited 0; no version readback",
                    command=command)
    readback = _execute(shlex.split(installation_command), cwd=Path.cwd(), env=env,
                        timeout=60)
    stdout = (readback["stdout"] + readback["stderr"]).strip()
    if readback["exit_code"] != 0:
        return _dim("FAIL", "post-upgrade version readback failed", command=command,
                    stderr=stdout[-600:])
    if expected and expected not in stdout:
        return _dim("FAIL", "post-upgrade version does not match %s" % expected,
                    command=command, stdout=stdout[-600:])
    return _dim("PASS" if expected else "PASS_WITH_GAP",
                "upgrade ran and version readback matched" if expected
                else "upgrade ran; target version was not declared",
                command=command, stdout=stdout[-300:])


def run_session(*, host: str, product: str, workspace: Path, prompt: str,
                adapter: Dict[str, Any], command: str = "", timeout: float = 1800,
                env: Optional[Dict[str, str]] = None, token: str = "",
                artifact: str = "output/result.md",
                telemetry_dir: Optional[Path] = None,
                authorization_evidence: str = "",
                authorization_secret: str = "",
                resume_command: str = "", installation_command: str = "",
                upgrade_command: str = "", upgrade_to_version: str = "",
                interrupt_after: float = 0.0,
                product_version: str = "", run_id: str = "") -> Dict[str, Any]:
    workspace = workspace.expanduser().resolve()
    if not workspace.is_dir():
        raise SystemExit("workspace is not a directory: %s" % workspace)
    telemetry_dir = (telemetry_dir or DEFAULT_TELEMETRY).expanduser()
    if not token:
        facts = workspace / "input" / "facts.md"
        if facts.is_file():
            token = facts.read_text(encoding="utf-8", errors="replace").strip()
    argv = adapter_command(adapter, explicit=command, prompt=prompt, workspace=workspace)
    record_id = run_id or "host-" + uuid.uuid4().hex[:12]
    run_env = dict(env or {})
    run_env.update({"OVO_RUN_ID": record_id, "OVO_TASK_ID": record_id,
                    "OVO_PRODUCT": product})
    before = _snapshot(workspace)
    telemetry_before = _snapshot(telemetry_dir) if telemetry_dir.is_dir() else {}
    dimensions: Dict[str, Dict[str, Any]] = {}

    dimensions["discovery"] = (
        _dim("PASS", "host executable resolved", executable=argv[0])
        if argv and (shutil.which(argv[0]) or Path(argv[0]).exists())
        else _dim("UNCHECKED", "host command is not configured or not installed")
    )
    dimensions["installation"] = _installation(product, installation_command)

    if not argv:
        result = {"exit_code": None, "stdout": "", "stderr": "host command is not configured",
                  "timed_out": False, "interrupted": False, "duration_ms": 0}
    else:
        result = _interrupted_execute(argv, cwd=workspace, env=run_env, timeout=timeout,
                                      interrupt_after=interrupt_after)

    after = _snapshot(workspace)
    changed = _changed(before, after)
    token_ok, token_reason = _artifact_token(workspace, artifact, token)
    marker = "OVO_TOOL_CALL"
    marker_seen = marker in (result["stdout"] + result["stderr"])

    if not argv:
        dimensions["execution"] = _dim("UNCHECKED", "no host command is configured")
        dimensions["invocation"] = _dim("UNCHECKED", "no host command is configured")
    elif result["timed_out"]:
        dimensions["execution"] = _dim("FAIL", "host run timed out",
                                       timeout_seconds=timeout)
    elif result["interrupted"]:
        dimensions["execution"] = _dim("FAIL", "host run was interrupted for recovery",
                                       interrupt_after=interrupt_after)
    elif result["exit_code"] == 0:
        dimensions["execution"] = _dim("PASS", "host run exited 0")
    else:
        dimensions["execution"] = _dim(
            "FAIL", "host run exited %s" % result["exit_code"],
            stderr=result["stderr"].strip()[-800:])

    if argv:
        dimensions["invocation"] = _tool_ledger(workspace, record_id, product, marker_seen)

    if token_ok:
        dimensions["context"] = _dim(
            "PASS", "delivered artifact carries the workspace token", artifact=artifact)
        dimensions["delivery"] = _dim("PASS", token_reason, artifact=artifact,
                                      sha256=after.get(artifact, ""))
    else:
        dimensions["context"] = _dim("UNCHECKED", token_reason, artifact=artifact)
        dimensions["delivery"] = _dim("FAIL" if argv else "UNCHECKED", token_reason,
                                      artifact=artifact)

    telemetry_after = _snapshot(telemetry_dir) if telemetry_dir.is_dir() else {}
    telemetry_changed = _changed(telemetry_before, telemetry_after)
    telemetry_hits = _telemetry_matches(telemetry_dir, record_id)
    if telemetry_hits:
        dimensions["telemetry"] = _dim(
            "PASS", "telemetry event payload carries this run_id",
            files=telemetry_hits[:10])
    elif telemetry_changed:
        dimensions["telemetry"] = _dim(
            "UNCHECKED", "outbox changed but no event payload carries this run_id",
            files=telemetry_changed[:10])
    else:
        dimensions["telemetry"] = _dim(
            "UNCHECKED", "no telemetry event was recorded under %s" % telemetry_dir)

    evidence_path = Path(authorization_evidence).expanduser() if authorization_evidence else None
    dimensions["authorization"] = _authorization_dimension(
        evidence_path, authorization_secret, product)

    if resume_command.strip():
        if result["interrupted"] or result["timed_out"]:
            resume = _execute(shlex.split(resume_command), cwd=workspace,
                              env=run_env, timeout=timeout)
            resumed_ok, resumed_reason = _artifact_token(workspace, artifact, token)
            dimensions["recovery"] = (
                _dim("PASS", "resume run delivered after an observed interruption",
                     command=resume_command, resume_exit_code=resume["exit_code"])
                if resume["exit_code"] == 0 and resumed_ok else
                _dim("FAIL", "resume run did not deliver: %s" % resumed_reason,
                     command=resume_command, resume_exit_code=resume["exit_code"])
            )
            after = _snapshot(workspace)
            if resumed_ok:
                dimensions["delivery"] = _dim(
                    "PASS", "resume run delivered the artifact", artifact=artifact,
                    sha256=after.get(artifact, ""))
                dimensions["context"] = _dim(
                    "PASS", "resumed artifact carries the workspace token", artifact=artifact)
            elif dimensions["delivery"]["status"] != "PASS":
                dimensions["delivery"] = _dim("FAIL", resumed_reason, artifact=artifact)
        else:
            dimensions["recovery"] = _dim(
                "UNCHECKED", "host completed without an observed interruption; "
                             "replaying resume is not recovery evidence")
    else:
        dimensions["recovery"] = _dim(
            "UNCHECKED", "no resume command supplied; interruption recovery is unproven")

    dimensions["upgrade"] = _upgrade_dimension(
        upgrade_command, installation_command, product, upgrade_to_version, timeout, run_env)

    statuses = {dim: entry["status"] for dim, entry in dimensions.items()}
    verification_level = ("conformance" if all(status == "PASS"
                                                for status in statuses.values())
                          else "smoke")
    version = _product_version(product, product_version)
    record = {
        "schema": SCHEMA,
        "run_id": record_id,
        "generated_at": _now(),
        "verification_level": verification_level,
        "host": {
            "name": host,
            "command": argv,
            "exit_code": result["exit_code"],
            "duration_ms": result["duration_ms"],
            "timed_out": result["timed_out"],
            "interrupted": result["interrupted"],
            "stdout_sha256": _sha256_bytes(result["stdout"].encode("utf-8")),
            "stderr_sha256": _sha256_bytes(result["stderr"].encode("utf-8")),
            "transcript_tail": (result["stdout"] + result["stderr"]).strip()[-1200:],
        },
        "products": {product: {"version": version, "dimensions": dimensions}},
        "artifacts": [
            {"path": path, "sha256": after[path], "bytes": (workspace / path).stat().st_size}
            for path in changed[:50]
        ],
        "workspace": str(workspace),
        "prompt_sha256": _sha256_bytes(prompt.encode("utf-8")),
        "boundary": (
            "一次具名宿主运行只证明这次运行里的发现、调用、上下文、执行、交付与恢复；"
            "授权只认可验证的 AuthorizationGrant，遥测只认绑定 run_id 的事件，恢复必须有"
            "真实中断；未满足的维度保持 UNCHECKED 或 PASS_WITH_GAP，不能把 smoke 写成 conformance。"
        ),
    }
    return record


def verify_record(record: Dict[str, Any]) -> List[str]:
    problems: List[str] = []
    if record.get("schema") != SCHEMA:
        problems.append("schema must be %s" % SCHEMA)
    for key in ("run_id", "generated_at", "host", "products", "workspace",
                "prompt_sha256", "boundary", "verification_level"):
        if not record.get(key):
            problems.append("missing %s" % key)
    level = record.get("verification_level")
    if level not in ("smoke", "conformance"):
        problems.append("verification_level must be smoke or conformance")
    products = record.get("products")
    if not isinstance(products, dict) or not products:
        problems.append("products must be a non-empty object")
        return problems
    for product, row in products.items():
        if not isinstance(row, dict):
            problems.append("products.%s must be an object" % product)
            continue
        if not isinstance(row.get("version"), str):
            problems.append("products.%s.version must be a string" % product)
        dimensions = row.get("dimensions")
        if not isinstance(dimensions, dict):
            problems.append("products.%s.dimensions must be an object" % product)
            continue
        missing = [dim for dim in DIMENSIONS if dim not in dimensions]
        if missing:
            problems.append("products.%s is missing dimensions: %s"
                            % (product, ", ".join(missing)))
        for dim, entry in dimensions.items():
            if dim not in DIMENSIONS:
                problems.append("products.%s has unknown dimension %s" % (product, dim))
            elif not isinstance(entry, dict) or entry.get("status") not in STATUSES:
                problems.append("products.%s.%s has an invalid status" % (product, dim))
        if record.get("verification_level") == "conformance" and any(
                entry.get("status") != "PASS" for entry in dimensions.values()
                if isinstance(entry, dict)):
            problems.append("products.%s claims conformance without every dimension PASS"
                            % product)
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)

    discover = sub.add_parser("discover", help="List adapters and local executable discovery")
    discover.add_argument("--adapters", default=str(ADAPTERS))
    discover.add_argument("--json", action="store_true")

    run = sub.add_parser("run", help="Execute one named host session and record evidence")
    run.add_argument("--host", required=True)
    run.add_argument("--product", required=True)
    run.add_argument("--workspace", required=True)
    run.add_argument("--prompt", default=(
        "Read input/facts.md in this workspace. Create output/result.md containing "
        "the exact token from that file. Record every product tool call in "
        "output/tool_calls.jsonl."))
    run.add_argument("--command", default="", help="Explicit host argv; overrides the adapter")
    run.add_argument("--adapters", default=str(ADAPTERS))
    run.add_argument("--timeout", type=float, default=1800)
    run.add_argument("--env", action="append", default=[], help="KEY=VALUE")
    run.add_argument("--token", default="")
    run.add_argument("--artifact", default="output/result.md")
    run.add_argument("--telemetry-dir", default=str(DEFAULT_TELEMETRY))
    run.add_argument("--authorization-evidence", default="")
    run.add_argument("--authorization-secret", default="")
    run.add_argument("--resume-command", default="")
    run.add_argument("--installation-command", default="")
    run.add_argument("--upgrade-command", default="")
    run.add_argument("--upgrade-to-version", default="")
    run.add_argument("--interrupt-after", type=float, default=0.0)
    run.add_argument("--product-version", default="")
    run.add_argument("--run-id", default="")
    run.add_argument("--out", default="")

    verify = sub.add_parser("verify", help="Validate one session record against host conformance")
    verify.add_argument("--evidence", required=True)
    verify.add_argument("--json", action="store_true")

    args = parser.parse_args()
    if args.action == "discover":
        document = load_adapters(Path(args.adapters))
        rows = {}
        for name, adapter in (document.get("adapters") or {}).items():
            command = adapter.get("command") or []
            executable = str(command[0]) if isinstance(command, list) and command else ""
            rows[name] = {
                "command_configured": bool(executable),
                "installed": bool(executable and (shutil.which(executable)
                                                  or Path(executable).exists())),
                "status": adapter.get("status") or "declared",
                "evidence": list(adapter.get("evidence") or []),
                "transports": adapter.get("transports") or {},
                "identity_strength": adapter.get("identity_strength") or "unknown",
            }
        payload = {"schema": "ovo.host-adapters-discovery/1", "adapters": rows,
                   "boundary": "本地只验证可执行文件是否存在；执行、授权、恢复和交付仍需具名运行记录。"}
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json
              else "\n".join("%s: %s" % (name, row["installed"]) for name, row in rows.items()))
        return 0
    if args.action == "run":
        adapters = load_adapters(Path(args.adapters)).get("adapters") or {}
        adapter = adapters.get(args.host)
        if not isinstance(adapter, dict):
            print("unknown host adapter: %s" % args.host, file=sys.stderr)
            return 2
        env_pairs = {}
        for item in args.env:
            if "=" not in item:
                print("--env expects KEY=VALUE, got %r" % item, file=sys.stderr)
                return 2
            key, value = item.split("=", 1)
            env_pairs[key] = value
        record = run_session(
            host=args.host, product=args.product, workspace=Path(args.workspace),
            prompt=args.prompt, adapter=adapter, command=args.command,
            timeout=args.timeout, env=env_pairs, token=args.token,
            artifact=args.artifact, telemetry_dir=Path(args.telemetry_dir),
            authorization_evidence=args.authorization_evidence,
            authorization_secret=args.authorization_secret,
            resume_command=args.resume_command,
            installation_command=args.installation_command,
            upgrade_command=args.upgrade_command,
            upgrade_to_version=args.upgrade_to_version,
            interrupt_after=args.interrupt_after,
            product_version=args.product_version, run_id=args.run_id,
        )
        problems = verify_record(record)
        if problems:
            print("invalid session record:\n  " + "\n  ".join(problems), file=sys.stderr)
            return 2
        text = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            path = Path(args.out).expanduser()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        print(text)
        statuses = {dim: entry["status"] for dim, entry
                    in record["products"][args.product]["dimensions"].items()}
        return 0 if all(status in ("PASS", "PASS_WITH_GAP", "UNCHECKED")
                        for status in statuses.values()) else 1
    if args.action == "verify":
        try:
            record = json.loads(Path(args.evidence).expanduser().read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print("cannot read evidence: %s" % exc, file=sys.stderr)
            return 2
        problems = verify_record(record)
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "_host_conformance", str(ROOT / "scripts" / "host_conformance.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        build_report = module.build_report
        try:
            manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest = {}
        report = build_report(manifest, evidence=record)
        payload = {
            "schema": "ovo.host-session-verification/1",
            "problems": problems,
            "conformance": report["summary"],
            "products": {name: {dim: row["status"] for dim, row in product["dimensions"].items()}
                         for name, product in report["products"].items()},
            "boundary": report["boundary"],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else
              "host session: %s (real host conformance: %s)" % (
                  "VALID" if not problems else "INVALID",
                  report["summary"]["real_host_conformance"]))
        return 0 if not problems else 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
