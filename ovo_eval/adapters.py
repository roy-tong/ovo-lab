"""Host adapters: run a real non-interactive Agent session in isolation.

An adapter is a command template, not a hidden integration. If the command is
empty or the executable is missing, the runner records ``BLOCKED`` instead of
pretending a session ran. The defaults in ``eval_policies/host-adapters.json``
are unverified on purpose until someone runs ``ovo-eval adapters`` on the host.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import constants, registry
from . import isolation, proxy as proxy_mod

SCHEMA = constants.ADAPTERS_SCHEMA
VERIFICATION_SCHEMA = "ovo.eval-adapter-verification/1"
HOST_ALIASES = {
    "codex": "codex",
    "claude": "claude_code",
    "claude-code": "claude_code",
    "claude_code": "claude_code",
    "kimi": "kimi_code",
    "kimi-code": "kimi_code",
    "kimi_code": "kimi_code",
    "manual": "manual",
    "workbuddy": "workbuddy",
    "work-buddy": "workbuddy",
    "personal_ai": "personal_ai",
    "personal-ai": "personal_ai",
    "personalai": "personal_ai",
    "direct_cli": "direct_cli",
    "direct-cli": "direct_cli",
    "cli": "direct_cli",
}


def normalize_host(value: str) -> str:
    key = HOST_ALIASES.get(str(value or "").strip().lower())
    if not key:
        raise ValueError("unknown host %r (known: %s)"
                         % (value, ", ".join(sorted(HOST_ALIASES))))
    return key


def default_path(root: Optional[Path] = None) -> Path:
    if root is not None:
        return Path(root) / "eval_policies" / "host-adapters.json"
    return constants.DEFAULT_POLICIES / "host-adapters.json"


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def load_adapters(path: Optional[Path] = None) -> Dict[str, Any]:
    return registry.load(Path(path) if path else default_path())


def validate_adapters(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return [{"code": "SCHEMA", "path": "schema", "message": "must be %s" % SCHEMA}]
    adapters = doc.get("adapters")
    if not isinstance(adapters, dict) or not adapters:
        return [{"code": "ADAPTERS", "path": "adapters", "message": "must be non-empty"}]
    for name, row in adapters.items():
        path = "adapters.%s" % name
        if not isinstance(row, dict):
            errors.append({"code": "TYPE", "path": path, "message": "must be an object"})
            continue
        command = row.get("command")
        producer = row.get("producer_ref")
        if producer is not None and (not isinstance(producer, str) or not producer.strip()):
            errors.append(_error("PRODUCER", path + ".producer_ref",
                                 "must be a non-empty producer identity"))
        if not isinstance(command, list) or not all(isinstance(item, str) and item
                                                   for item in command):
            errors.append({"code": "COMMAND", "path": path + ".command",
                           "message": "must be an array of non-empty strings"})
        arm_commands = row.get("arm_commands", {})
        if not isinstance(arm_commands, dict) or any(
                arm not in constants.ARMS or arm == constants.HUMAN_BASELINE_ARM
                or not isinstance(argv, list) or not argv
                or not all(isinstance(token, str) and token.strip() for token in argv)
                for arm, argv in arm_commands.items()):
            errors.append(_error("ARM_COMMAND", path + ".arm_commands",
                                 "must map Agent arms to non-empty command arrays"))
        env = row.get("env")
        if env is not None and (not isinstance(env, dict)
                                or not all(isinstance(key, str) and isinstance(value, str)
                                           for key, value in env.items())):
            errors.append({"code": "ENV", "path": path + ".env",
                           "message": "must map strings to strings"})
        timeout = row.get("timeout_seconds", 1800)
        if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout < 1:
            errors.append({"code": "TIMEOUT", "path": path + ".timeout_seconds",
                           "message": "must be a positive integer"})
        if not isinstance(row.get("verified", False), bool):
            errors.append({"code": "VERIFIED", "path": path + ".verified",
                           "message": "must be boolean"})
        usage_file = row.get("usage_file")
        if usage_file is not None and (not isinstance(usage_file, str)
                                       or not usage_file.strip()
                                       or Path(usage_file).is_absolute()
                                       or ".." in Path(usage_file).parts):
            errors.append({"code": "USAGE_FILE", "path": path + ".usage_file",
                           "message": "must be a relative path inside the workspace"})
    return errors


def _adapter_for(doc: Dict[str, Any], host: str) -> Dict[str, Any]:
    key = normalize_host(host)
    row = (doc.get("adapters") or {}).get(key)
    if row is None:
        raise ValueError("host %r has no adapter entry" % host)
    return row


def command_available(adapter: Dict[str, Any]) -> Dict[str, Any]:
    command = [str(item) for item in adapter.get("command") or []]
    if not command:
        return {"configured": False, "available": False,
                "reason": "command is empty; configure the host adapter first"}
    executable = command[0]
    resolved = shutil.which(executable)
    if resolved is None and not Path(executable).is_file():
        return {"configured": True, "available": False,
                "reason": "executable %r is not on PATH" % executable}
    return {"configured": True, "available": True, "executable": resolved or executable,
            "reason": ""}


def status_report(path: Optional[Path] = None) -> Dict[str, Any]:
    doc = load_adapters(path)
    errors = validate_adapters(doc)
    rows = {}
    for name, adapter in (doc.get("adapters") or {}).items():
        probe = command_available(adapter)
        rows[name] = {
            "configured": probe["configured"],
            "available": probe["available"],
            "verified": adapter.get("verified") is True,
            "reason": probe["reason"],
            "timeout_seconds": adapter.get("timeout_seconds", 1800),
        }
    return {
        "schema": "ovo.eval-adapter-status/1",
        "adapters": rows,
        "errors": errors,
        "boundary": "verified=false means the command was not exercised on this host; "
                    "availability is not a successful session.",
    }


def verify(adapter: Dict[str, Any], *, host: str, out_dir: Path,
           timeout: int = 60, expected_marker: str = "OK") -> Dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    workspace = out_dir / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    prompt_text = "这是宿主适配器连通性自检。请只输出 OK，不要执行其他操作。"
    prompt_file = out_dir / "PROMPT.md"
    prompt_file.write_text(prompt_text, encoding="utf-8")
    probe = command_available(adapter)
    base = {"schema": VERIFICATION_SCHEMA, "host": host,
            "verified": False, "evidence_refs": [], "notes": probe["reason"]}
    if not probe["available"]:
        return dict(base, status="UNAVAILABLE", notes=probe["reason"])
    command = render_command(adapter, prompt_file=prompt_file, prompt_text=prompt_text,
                             workspace=workspace, run_id="adapter-verify",
                             product="", case_id="adapter-verify")
    result = run_session(adapter, command, workspace=workspace,
                         env_overrides=adapter.get("env") or {}, timeout_seconds=timeout,
                         stdout_path=out_dir / "stdout.log",
                         stderr_path=out_dir / "stderr.log")
    text = (out_dir / "stdout.log").read_text(encoding="utf-8", errors="replace")
    ok = (not result["timed_out"] and result["exit_code"] == 0
          and expected_marker in text)
    return dict(base, status="VERIFIED" if ok else "FAILED",
                verified=ok,
                evidence_refs=["stdout.log", "stderr.log"],
                notes="" if ok else (result["error"] or "marker %r not found"
                                     % expected_marker),
                command=command, stdout_excerpt=text[-200:])


def render_command(adapter: Dict[str, Any], *, prompt_file: Path,
                   prompt_text: str, workspace: Path, run_id: str,
                   product: str, case_id: str) -> List[str]:
    values = {
        "{prompt_file}": str(prompt_file),
        "{prompt}": prompt_text,
        "{workspace}": str(workspace),
        "{run_id}": run_id,
        "{product}": product,
        "{case_id}": case_id,
    }
    command = []
    for item in adapter.get("command") or []:
        rendered = str(item)
        for key, value in values.items():
            rendered = rendered.replace(key, value)
        command.append(rendered)
    return command


def run_session(adapter: Dict[str, Any], command: List[str], *,
                workspace: Path, env_overrides: Dict[str, str],
                timeout_seconds: int, stdout_path: Path,
                stderr_path: Path, run_dir: Optional[Path] = None,
                isolation_policy: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Execute one session inside an OS sandbox. Returns measured facts, never a verdict.

    Default-deny policy: parent env is allowlisted, network defaults to none (or
    proxy_only when proxy_config is given), process group is reaped after run,
    stdout/stderr are secret-redacted. If OS sandbox is unavailable, returns
    status='BLOCKED' without launching bare metal.
    """
    pol = dict(isolation_policy or {})
    run_p = Path(run_dir).resolve() if run_dir is not None else Path(workspace).resolve().parent
    proxy_cfg = pol.get("proxy_config")
    proxy_ctx: Optional[proxy_mod.RunScopedProxy] = None
    proxy_url = ""
    proxy_port: Optional[int] = None
    network_policy = str(pol.get("network_policy") or ("proxy_only" if proxy_cfg else "none"))
    try:
        if proxy_cfg:
            proxy_ctx = proxy_mod.RunScopedProxy(
                upstream_base=proxy_cfg["upstream_base"],
                upstream_token=str(proxy_cfg.get("upstream_token") or ""),
                run_id=str(pol.get("run_id") or run_p.name),
                allowed_paths=proxy_cfg.get("allowed_paths") or ("/v1/",),
                allowed_models=proxy_cfg.get("allowed_models"),
                max_requests=int(proxy_cfg.get("max_requests") or pol.get("max_requests") or 40),
                max_concurrency=int(proxy_cfg.get("max_concurrency") or 4),
                cost_rates=proxy_cfg.get("cost_rates"),
                cost_budget=proxy_cfg.get("cost_budget"),
                temperature_rules=proxy_cfg.get("temperature_rules"),
            )
            proxy_ctx.start()
            proxy_url = proxy_ctx.url
            proxy_port = proxy_ctx.port
            network_policy = "proxy_only"

        merged_overrides = dict(env_overrides or {})
        if proxy_url:
            suffix = str((proxy_cfg or {}).get("base_path_suffix") or "/v1")
            merged_overrides.setdefault("OPENAI_BASE_URL", proxy_url + suffix)
        env = isolation.build_run_env(
            run_dir=run_p, parent_env=os.environ, env_overrides=merged_overrides,
            allowed_parent_keys=pol.get("allowed_parent_env") or (),
            proxy_url=proxy_url,
        )
        res = isolation.run_sandboxed_session(
            command, workspace=workspace, run_dir=run_p, env=env,
            timeout_seconds=timeout_seconds, stdout_path=stdout_path, stderr_path=stderr_path,
            read_allow=pol.get("read_allow") or (), read_deny=pol.get("read_deny") or (),
            read_only_paths=pol.get("read_only_paths") or (),
            write_allow=pol.get("write_allow") or (),
            proxy_port=proxy_port, network_policy=network_policy,
            require_sandbox=bool(pol.get("require_sandbox", True)),
        )
        if proxy_ctx is not None:
            res["proxy"] = proxy_ctx.stats()
            stats_path = run_p / "proxy-stats.json"
            stats_path.write_text(json.dumps(res["proxy"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return res
    finally:
        if proxy_ctx is not None:
            proxy_ctx.close()


__all__ = ["SCHEMA", "VERIFICATION_SCHEMA", "HOST_ALIASES", "normalize_host",
           "load_adapters", "validate_adapters", "command_available", "status_report",
           "verify", "render_command", "run_session", "default_path"]
