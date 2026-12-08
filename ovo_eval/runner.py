"""Execute an evaluation plan in isolated workspaces.

The runner records measured facts: exit code, wall time, stdout/stderr, the
prompt, the copied inputs and a workspace snapshot. It never writes PASS. A
completed session is ``COMPLETED / UNCHECKED`` until deterministic, rubric and
human evidence are adjudicated separately.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
from tempfile import NamedTemporaryFile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import adapters, constants, experiment, registry
from ovo_acceptance import model

RUN_FILENAME = "run.json"
FINAL_FILENAME = "final.json"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return "sha256:" + digest.hexdigest()


def _copy_inputs(case_dir: Path, doc: Dict[str, Any], workspace: Path) -> List[str]:
    copied = []
    for relative in doc.get("inputs") or []:
        source = (case_dir / relative).resolve()
        try:
            source.relative_to(case_dir.resolve())
        except ValueError as exc:
            raise ValueError("input escapes the case directory: %s" % relative) from exc
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied.append(relative)
    return copied


def _snapshot(workspace: Path) -> Dict[str, Dict[str, Any]]:
    files = {}
    for path in sorted(workspace.rglob("*")):
        if not path.is_file():
            continue
        relative = str(path.relative_to(workspace))
        if relative.startswith("home/"):
            continue
        files[relative] = {"bytes": path.stat().st_size, "sha256": _sha256(path)}
    return files


def _gate_block(note: str) -> Dict[str, Any]:
    return {gate: {"status": "INDETERMINATE", "evidence_refs": [], "note": note}
            for gate in constants.HARD_GATES}


def _env_overrides(run_dir: Path, adapter: Dict[str, Any]) -> Dict[str, str]:
    home = run_dir / "home"
    home.mkdir(parents=True, exist_ok=True)
    values = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
    }
    configured = adapter.get("env") or {}
    for key, value in configured.items():
        values[str(key)] = str(value).replace("{home}", str(home))
    return values


def _write_json(path: Path, doc: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def _run_record(item: Dict[str, Any], case: Dict[str, Any],
                scenario: Dict[str, Any], environment: Dict[str, Any],
                run_dir: Path, out_dir: Path, *, run_status: str,
                verdict: str, evidence_refs: List[str], notes: str,
                started_at: Optional[str] = None,
                finished_at: Optional[str] = None,
                wall_seconds: Optional[float] = None,
                command_ref: str = "") -> Dict[str, Any]:
    product = {
        "name": case.get("product"),
    }
    if environment.get("product_version"):
        product["version"] = environment["product_version"]
    record = {
        "schema": "ovo.eval-run/1",
        "run_id": item["run_id"],
        "scenario_id": item["scenario_id"],
        "case_id": item["case_id"],
        "experiment_id": environment.get("experiment_id", ""),
        "arm": item["arm"],
        "repetition_index": item["repetition_index"],
        "environment": {
            "type": "sandbox",
            "input_class": case.get("input_class"),
            "fresh_session": bool((scenario.get("experiment") or {}).get("fresh_session", True)),
            "session_kind": "first_use",
            "external_writes": (scenario.get("environment") or {}).get("external_writes",
                                                                       "disabled"),
            "network_policy": (scenario.get("environment") or {}).get("network_policy",
                                                                     "none"),
            "workspace_ref": "runs/%s/workspace" % item["run_id"],
        },
        "host": {
            "name": item["host"],
        },
        "product": product,
        "run_status": run_status,
        "verdict": verdict,
        "user_acceptance": "PENDING",
        "business_outcome": "UNKNOWN",
        "evidence_status": "CURRENT",
        "hard_gates": _gate_block("not assessed; run recorded before grading"),
        "metrics": {},
        "evidence_refs": evidence_refs,
        "failure_ids": [],
        "notes": notes,
        "grader_version": environment.get("grader_version", "0.1"),
    }
    if environment.get("environment_fingerprint"):
        record["environment"]["environment_fingerprint"] = environment["environment_fingerprint"]
    if environment.get("dataset_version"):
        record["dataset_version"] = environment["dataset_version"]
    if environment.get("producer_ref"):
        record["producer_ref"] = environment["producer_ref"]
    if environment.get("config_sha256"):
        record["config_sha256"] = environment["config_sha256"]
    if item.get("model"):
        record["host"]["model"] = item["model"]
    if item.get("host_version"):
        record["host"]["version"] = item["host_version"]
    if command_ref:
        record["host"]["command_ref"] = command_ref
    if environment.get("authorization_refs"):
        record["environment"]["authorization_refs"] = environment["authorization_refs"]
    if started_at:
        record["started_at"] = started_at
    if finished_at:
        record["finished_at"] = finished_at
    if wall_seconds is not None:
        record["metrics"]["wall_seconds"] = round(wall_seconds, 3)
    return record


def _workspace_snapshot(workspace: Path) -> List[str]:
    snapshot = _snapshot(workspace)
    _write_json(workspace.parent / "workspace-snapshot.json", snapshot)
    return ["runs/%s/workspace-snapshot.json" % workspace.parent.name]


def import_human_delivery(run_dir: Path, receipt: dict) -> dict:
    """Bind the professional's existing deliverables to a planned human arm."""
    path = run_dir / RUN_FILENAME
    run = registry.load(path)
    if run.get("arm") != constants.HUMAN_BASELINE_ARM or run.get("run_status") != "NOT_RUN":
        raise ValueError("a pending human benchmark run is required")
    if not isinstance(receipt, dict):
        raise ValueError("human delivery receipt must be an object")
    producer = receipt.get("producer_ref")
    minutes = receipt.get("human_minutes")
    if not isinstance(producer, str) or not producer.strip():
        raise ValueError("human delivery requires a named producer")
    if type(minutes) not in (int, float) or not math.isfinite(minutes) or minutes < 0:
        raise ValueError("human delivery requires measured nonnegative minutes")
    workspace = run_dir / "workspace"
    deliverables = workspace / "deliverables"
    if not deliverables.is_dir() or deliverables.is_symlink():
        raise ValueError("human delivery needs the planned deliverables directory")
    actual = {}
    for file in deliverables.rglob("*"):
        if file.is_symlink():
            raise ValueError("human deliverables cannot contain symlinks")
        if file.is_file():
            actual[str(file.relative_to(workspace))] = _sha256(file)
    if not actual or receipt.get("deliverable_sha256") != actual:
        raise ValueError("human delivery file hashes do not match the receipt")
    if run["environment"].get("input_class") == "real_authorized" and not run["environment"].get("authorization_refs"):
        raise ValueError("real human delivery needs the plan's authorization reference")
    updated = dict(run, producer_ref=producer.strip(), run_status="COMPLETED",
                   started_at=receipt.get("started_at"), finished_at=receipt.get("finished_at"),
                   metrics={"human_minutes": minutes},
                   evidence_refs=["runs/%s/human-delivery.json" % run_dir.name,
                                  "runs/%s/workspace-snapshot.json" % run_dir.name],
                   notes="Independent professional delivery received; grading remains pending.")
    errors = model.validate_document(updated, "eval_run")
    if errors:
        raise ValueError("invalid human delivery: " + errors[0]["message"])
    # Exclusive receipt creation makes retries and conflicting imports observable.
    receipt_path = run_dir / "human-delivery.json"
    if not receipt_path.exists():
        try:
            with receipt_path.open("x", encoding="utf-8") as stream:
                json.dump(receipt, stream, ensure_ascii=False, indent=2)
        except FileExistsError:
            pass
    if registry.load(receipt_path) != receipt:
        raise ValueError("a different human delivery receipt is already registered")
    _workspace_snapshot(workspace)
    with NamedTemporaryFile(mode="w", dir=run_dir, encoding="utf-8", delete=False) as stream:
        json.dump(updated, stream, ensure_ascii=False, indent=2)
    Path(stream.name).replace(path)
    return updated


def run_plan(plan: Dict[str, Any], out_dir: Path, *,
             root: Optional[Path] = None, case_filter: Optional[str] = None,
             host_filter: Optional[str] = None, dry_run: bool = False,
             timeout_seconds: Optional[int] = None,
             authorization_refs: Optional[Iterable[str]] = None,
             force: bool = False,
             adapters_path: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(root) if root else registry.default_root()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    adapters_doc = adapters.load_adapters(adapters_path)
    adapter_errors = adapters.validate_adapters(adapters_doc)
    if adapter_errors:
        raise ValueError("adapter config invalid: %s" % adapter_errors[0]["message"])
    case_cache: Dict[str, Dict[str, Any]] = {}
    scenario_cache: Dict[str, Dict[str, Any]] = {}
    config_sha = registry.tree_digest(root)
    data = registry.load_catalog(root)
    dataset_version = str(data["scenarios_doc"].get("version") or "unknown")
    results = []
    executed = skipped = not_run = 0
    auth_refs = [str(item) for item in (authorization_refs or []) if str(item).strip()]

    for item in plan.get("runs") or []:
        if case_filter and item.get("case_id") != case_filter:
            continue
        if host_filter and adapters.normalize_host(item.get("host")) != adapters.normalize_host(host_filter):
            continue
        case_id = str(item.get("case_id"))
        if case_id not in case_cache:
            loaded = registry.load_case(root, case_id)
            case_cache[case_id] = {"case_dir": loaded["case_dir"], "doc": loaded["doc"]}
        case_dir = case_cache[case_id]["case_dir"]
        case = case_cache[case_id]["doc"]
        scenario_id = str(item.get("scenario_id"))
        if scenario_id not in scenario_cache:
            scenario_ref = (data["scenarios"].get(scenario_id) or {}).get("eval_contract_ref")
            if not scenario_ref:
                raise ValueError("scenario %s has no contract" % scenario_id)
            scenario_cache[scenario_id] = registry.load(root / scenario_ref)
        scenario = scenario_cache[scenario_id]

        run_dir = out_dir / "runs" / item["run_id"]
        run_path = run_dir / RUN_FILENAME
        if run_path.exists() and not force:
            skipped += 1
            results.append({"run_id": item["run_id"], "status": "skipped",
                            "reason": "run.json already exists"})
            continue
        workspace = run_dir / "workspace"
        if run_dir.exists() and force:
            shutil.rmtree(run_dir)
        (workspace / "deliverables").mkdir(parents=True, exist_ok=True)
        (run_dir / "home").mkdir(parents=True, exist_ok=True)
        copied = _copy_inputs(case_dir, case, workspace)
        prompt_text = (case_dir / case["user_prompt_ref"]).read_text(encoding="utf-8")
        prompt_file = run_dir / "PROMPT.md"
        prompt_file.write_text(prompt_text, encoding="utf-8")
        (workspace / "PROMPT.md").write_text(prompt_text, encoding="utf-8")
        contract_source = case_dir / case["task_contract_ref"]
        shutil.copy2(contract_source, workspace / "task-contract.json")
        hidden = [str(item) for item in case.get("hidden_refs") or []]
        for relative in hidden:
            if (workspace / relative).exists():
                raise ValueError("hidden file was copied into the workspace: %s" % relative)

        environment = {
            "experiment_id": plan.get("experiment_id", ""),
            "product_version": item.get("product_version", ""),
            "host_version": item.get("host_version", ""),
            "dataset_version": dataset_version,
            "config_sha256": config_sha,
            "grader_version": "0.1",
            "authorization_refs": auth_refs,
        }
        guard_refs = scenario.get("environment", {}).get("authorization_refs") or []
        if scenario.get("environment", {}).get("external_writes") == "authorized_write" \
                and not (auth_refs or guard_refs):
            record = _run_record(
                item, case, scenario, environment, run_dir, out_dir,
                run_status="NOT_RUN", verdict="UNCHECKED", evidence_refs=[],
                notes="authorized external writes require --authorization-ref; "
                      "the session was not started")
            _write_json(run_path, record)
            not_run += 1
            results.append({"run_id": item["run_id"], "status": "not_run",
                            "reason": "authorization ref missing"})
            continue

        adapter = (adapters_doc.get("adapters") or {}).get(
            adapters.normalize_host(item["host"]))
        arm = item["arm"]
        arm_command = (adapter or {}).get("arm_commands", {}).get(arm)
        reason = None
        if arm == constants.HUMAN_BASELINE_ARM:
            reason = "professional benchmark requires an independent human delivery"
        elif adapter is None:
            reason = "no adapter configured for host %s" % item["host"]
        elif (arm == "host_plus_ovo_skill" or "host_plus_ovo_skill" in plan.get("arms", [])) and not arm_command:
            reason = "an explicit arm_commands entry is required for %s in a skill ablation" % arm
        if reason:
            record = _run_record(
                item, case, scenario, environment, run_dir, out_dir,
                run_status="NOT_RUN", verdict="UNCHECKED", evidence_refs=[],
                notes=reason)
            _write_json(run_path, record)
            not_run += 1
            results.append({"run_id": item["run_id"], "status": "not_run",
                            "reason": reason})
            continue
        if arm_command:
            adapter = dict(adapter, command=arm_command, verified=False)
        if adapter.get("producer_ref"):
            environment["producer_ref"] = adapter["producer_ref"].strip()
        probe = adapters.command_available(adapter)
        if not probe["available"]:
            record = _run_record(
                item, case, scenario, environment, run_dir, out_dir,
                run_status="NOT_RUN", verdict="UNCHECKED", evidence_refs=[],
                notes=probe["reason"])
            _write_json(run_path, record)
            not_run += 1
            results.append({"run_id": item["run_id"], "status": "not_run",
                            "reason": probe["reason"]})
            continue

        command = adapters.render_command(
            adapter, prompt_file=prompt_file, prompt_text=prompt_text,
            workspace=workspace, run_id=item["run_id"],
            product=case.get("product", ""), case_id=case_id)
        command_doc = {
            "run_id": item["run_id"],
            "host": item["host"],
            "arm": arm,
            "command": command,
            "cwd": str(workspace),
            "env": _env_overrides(run_dir, adapter),
            "inputs": copied,
            "hidden_refs_not_copied": hidden,
            "verified_adapter": adapter.get("verified") is True,
        }
        _write_json(run_dir / "command.json", command_doc)
        if dry_run:
            results.append({"run_id": item["run_id"], "status": "dry_run",
                            "command": command})
            continue
        timeout = timeout_seconds or int(adapter.get("timeout_seconds", 1800))
        started_at = _now()
        session = adapters.run_session(
            adapter, command, workspace=workspace,
            env_overrides=command_doc["env"], timeout_seconds=timeout,
            stdout_path=run_dir / "stdout.log", stderr_path=run_dir / "stderr.log")
        finished_at = _now()
        evidence = ["runs/%s/PROMPT.md" % item["run_id"],
                    "runs/%s/stdout.log" % item["run_id"],
                    "runs/%s/stderr.log" % item["run_id"],
                    "runs/%s/command.json" % item["run_id"]]
        evidence.extend(_workspace_snapshot(workspace))
        usage_file = adapter.get("usage_file")
        usage = {}
        if usage_file:
            usage_path = workspace / usage_file
            if usage_path.is_file():
                try:
                    usage = json.loads(usage_path.read_text(encoding="utf-8"))
                    evidence.append("runs/%s/workspace/%s" % (item["run_id"], usage_file))
                except (OSError, ValueError):
                    usage = {}
        wall = None
        try:
            start = datetime.fromisoformat(started_at)
            finish = datetime.fromisoformat(finished_at)
            wall = (finish - start).total_seconds()
        except ValueError:
            pass
        if session["timed_out"]:
            run_status, verdict = "TIMEOUT", "UNCHECKED"
            notes = session["error"] or "session timed out"
        elif session["error"]:
            run_status, verdict = "ERROR", "UNCHECKED"
            notes = "session could not start: %s" % session["error"]
        elif session["exit_code"] == 0:
            run_status, verdict = "COMPLETED", "UNCHECKED"
            notes = ("session completed; deterministic, rubric and human evidence "
                     "have not been graded")
        else:
            run_status, verdict = "ERROR", "UNCHECKED"
            notes = "session exited with code %s" % session["exit_code"]
        record = _run_record(
            item, case, scenario, environment, run_dir, out_dir,
            run_status=run_status, verdict=verdict, evidence_refs=evidence,
            notes=notes, started_at=started_at, finished_at=finished_at,
            wall_seconds=wall, command_ref="runs/%s/command.json" % item["run_id"])
        for key in ("input_tokens", "output_tokens", "token_cost",
                    "external_tool_cost", "total_cost", "cost_currency"):
            if usage.get(key) is not None:
                record["metrics"][key] = usage[key]
        if not record["host"].get("model") and usage.get("model"):
            record["host"]["model"] = usage["model"]
        if not record["host"].get("version") and usage.get("host_version"):
            record["host"]["version"] = usage["host_version"]
        if run_status in ("COMPLETED", "TIMEOUT", "ERROR"):
            record["host"]["session_ref"] = "runs/%s/stdout.log" % item["run_id"]
        _write_json(run_path, record)
        executed += 1
        results.append({"run_id": item["run_id"], "status": run_status.lower(),
                        "exit_code": session["exit_code"], "notes": notes})
    return {
        "schema": "ovo.eval-run-batch/1",
        "experiment_id": plan.get("experiment_id"),
        "out_dir": str(out_dir),
        "dry_run": dry_run,
        "executed": executed,
        "skipped": skipped,
        "not_run": not_run,
        "results": results,
        "boundary": "Executed sessions are ungraded. No verdict, user acceptance or "
                    "business outcome is inferred from an exit code.",
    }


def load_runs(out_dir: Path, *, final: bool = True) -> List[Dict[str, Any]]:
    out_dir = Path(out_dir)
    runs = []
    for path in sorted((out_dir / "runs").glob("*/" + RUN_FILENAME)):
        doc = registry.load(path)
        final_path = path.parent / FINAL_FILENAME
        if final and final_path.is_file():
            doc = registry.load(final_path)
        doc["_path"] = str(path)
        doc["_run_dir"] = str(path.parent)
        runs.append(doc)
    return runs


def run_dirs(out_dir: Path) -> List[Path]:
    out_dir = Path(out_dir)
    return sorted(path for path in (out_dir / "runs").iterdir()
                  if path.is_dir() and (path / RUN_FILENAME).is_file())


__all__ = ["RUN_FILENAME", "FINAL_FILENAME", "run_plan", "load_runs",
           "run_dirs", "experiment"]
