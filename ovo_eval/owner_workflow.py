"""Owner workflow evaluation: real owner tasks, product versus baseline.

The synthetic suite answers "can the capability run". This layer answers the
question a product owner actually asks: for a real task, did the product arm
deliver an accepted low-touch result, and did it beat the general-agent
baseline on matched runs?

One ``ovo.owner-workflow/1`` document carries one task, its version binding
(product version, commit, host, model), input hashes, both arm outcomes,
human edits and acceptance. The report projects those arms through
``ovo_eval.metrics`` so EADR stays ``null`` until a real authorized run has a
named user acceptance — a draft is not a 0% result.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import constants, metrics

SCHEMA = "ovo.owner-workflow/1"
REPORT_SCHEMA = "ovo.owner-workflow-report/1"
ARMS = ("host_only", "host_plus_ovo")
RUN_STATUSES = ("NOT_RUN", "COMPLETED", "TIMEOUT", "ERROR", "BLOCKED")
VERDICTS = ("PASS", "FAIL", "UNCHECKED", "INDETERMINATE", "EXPIRED")
WORKFLOW_STATUSES = ("draft", "ready", "completed")
ACCEPTANCE_STATUSES = ("pending", "accepted", "accepted_with_gap", "rejected")
WORKFLOW_RE = re.compile(r"^OW-[A-Za-z0-9._:-]{3,80}$")
SHA_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
BOUNDARY = (
    "Owner workflow 只比较同一任务、宿主、模型和版本绑定下的两臂；"
    "草稿与未验收运行不产生 EADR，人工分钟与错误率只描述已记录样本。"
)


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def load(path: Any) -> Dict[str, Any]:
    target = Path(path)
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError("workflow not found: %s" % target) from exc
    except json.JSONDecodeError as exc:
        raise ValueError("%s is not valid JSON: %s" % (target, exc)) from exc
    if not isinstance(document, dict):
        raise ValueError("%s must contain one JSON object" % target)
    return document


def _validate_arm(name: str, arm: Dict[str, Any], budget: float) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    path = "arms.%s" % name
    if not isinstance(arm, dict):
        return [_error("TYPE", path, "must be an object")]
    if arm.get("run_status") not in RUN_STATUSES:
        errors.append(_error("RUN_STATUS", path + ".run_status", "unknown run status"))
    if arm.get("verdict") not in VERDICTS:
        errors.append(_error("VERDICT", path + ".verdict", "unknown verdict"))
    if not isinstance(arm.get("accepted"), bool):
        errors.append(_error("ACCEPTED", path + ".accepted", "must be a boolean"))
    minutes = arm.get("human_minutes")
    if minutes is not None and (not isinstance(minutes, (int, float))
                                or isinstance(minutes, bool) or minutes < 0):
        errors.append(_error("MINUTES", path + ".human_minutes",
                             "must be null or a nonnegative number"))
    if not isinstance(arm.get("human_edits"), list):
        errors.append(_error("EDITS", path + ".human_edits", "must be an array"))
    deliverable = arm.get("deliverable")
    if not isinstance(deliverable, dict):
        errors.append(_error("DELIVERABLE", path + ".deliverable", "must be an object"))
    reviewed_by = arm.get("reviewed_by")
    if not isinstance(reviewed_by, str):
        errors.append(_error("REVIEWER", path + ".reviewed_by", "must be a string"))
    refs = arm.get("evidence_refs")
    if not isinstance(refs, list) or not all(isinstance(item, str) for item in refs):
        errors.append(_error("REFS", path + ".evidence_refs", "must be an array of strings"))

    if arm.get("accepted") and isinstance(minutes, (int, float)) \
            and not isinstance(minutes, bool) and isinstance(budget, (int, float)) \
            and minutes > budget:
        errors.append(_error("BUDGET", path + ".human_minutes",
                             "an accepted arm exceeds the acceptance budget"))
    effort = arm.get("human_effort")
    if effort is not None:
        if not isinstance(effort, dict):
            errors.append(_error("EFFORT", path + ".human_effort", "must be an object"))
        else:
            total = 0.0
            for phase in ("supervision", "confirmation", "rework", "acceptance"):
                value = effort.get(phase)
                if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
                    errors.append(_error("EFFORT", path + ".human_effort." + phase,
                                         "must be a nonnegative number"))
                    break
                total += float(value)
            else:
                if isinstance(minutes, (int, float)) and abs(total - float(minutes)) > 1e-6:
                    errors.append(_error("EFFORT_SUM", path + ".human_effort",
                                         "phases must sum to human_minutes"))

    if arm.get("run_status") != "NOT_RUN":
        if not isinstance(deliverable, dict) or not _nonempty(deliverable.get("path")) \
                or not SHA_RE.match(str(deliverable.get("sha256") or "")):
            errors.append(_error("DELIVERABLE", path + ".deliverable",
                                 "a started run needs path and sha256"))
        if not refs:
            errors.append(_error("REFS", path + ".evidence_refs",
                                 "a started run needs evidence"))
        if arm.get("accepted"):
            if not _nonempty(reviewed_by):
                errors.append(_error("REVIEWER", path + ".reviewed_by",
                                     "acceptance needs a named reviewer"))
            if arm.get("verdict") != "PASS":
                errors.append(_error("ACCEPTED_VERDICT", path + ".verdict",
                                     "accepted arms need PASS"))
            if effort is None:
                errors.append(_error("EFFORT", path + ".human_effort",
                                     "accepted arms record human effort phases"))
            if not isinstance(minutes, (int, float)) or isinstance(minutes, bool):
                errors.append(_error("MINUTES", path + ".human_minutes",
                                     "accepted arms need measured human minutes"))
    return errors


def validate(document: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if document.get("schema") != SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % SCHEMA)]
    workflow_id = document.get("workflow_id")
    if not isinstance(workflow_id, str) or not WORKFLOW_RE.match(workflow_id):
        errors.append(_error("WORKFLOW_ID", "workflow_id", "must match OW-..."))
    if not _nonempty(document.get("title")):
        errors.append(_error("TITLE", "title", "must be non-empty"))
    if document.get("product") not in constants.PRODUCTS:
        errors.append(_error("PRODUCT", "product", "unknown product"))
    status = document.get("status")
    if status not in WORKFLOW_STATUSES:
        errors.append(_error("STATUS", "status", "unknown workflow status"))

    task = document.get("task")
    if not isinstance(task, dict):
        errors.append(_error("TASK", "task", "must be an object"))
        task = {}
    if not _nonempty(task.get("summary")):
        errors.append(_error("SUMMARY", "task.summary", "must be non-empty"))
    inputs = task.get("input_refs")
    if not isinstance(inputs, list) or not inputs:
        errors.append(_error("INPUTS", "task.input_refs", "must be a non-empty array"))
        inputs = []
    for index, item in enumerate(inputs):
        path = "task.input_refs[%d]" % index
        if not isinstance(item, dict) or not _nonempty(item.get("path")) \
                or not SHA_RE.match(str(item.get("sha256") or "")):
            errors.append(_error("INPUT_REF", path, "needs path and sha256"))
    criteria = task.get("acceptance_criteria")
    if not isinstance(criteria, list) or not criteria \
            or not all(_nonempty(item) for item in criteria):
        errors.append(_error("CRITERIA", "task.acceptance_criteria",
                             "must list at least one criterion"))

    binding = document.get("version_binding")
    if not isinstance(binding, dict):
        errors.append(_error("BINDING", "version_binding", "must be an object"))
        binding = {}
    for key in ("product_version", "product_commit", "host", "host_version", "model"):
        if not _nonempty(binding.get(key)):
            errors.append(_error("BINDING", "version_binding." + key, "must be non-empty"))
    if status in ("ready", "completed"):
        for key in ("product_version", "product_commit", "host", "host_version", "model"):
            if str(binding.get(key) or "").strip().lower() == "unknown":
                errors.append(_error("UNBOUND", "version_binding." + key,
                                     "%s workflows need the real value" % status))
        commit = str(binding.get("product_commit") or "")
        if commit and not COMMIT_RE.match(commit):
            errors.append(_error("COMMIT", "version_binding.product_commit",
                                 "must be a 7-40 character lowercase commit hash"))

    authorization = document.get("authorization_ref")
    if not isinstance(authorization, str):
        errors.append(_error("AUTH", "authorization_ref", "must be a string"))
    elif status == "completed" and not authorization.strip():
        errors.append(_error("AUTH", "authorization_ref",
                             "completed evaluations need an authorization reference"))

    budget = document.get("acceptance_budget_minutes")
    if not isinstance(budget, (int, float)) or isinstance(budget, bool) or budget < 0:
        errors.append(_error("BUDGET", "acceptance_budget_minutes",
                             "must be a nonnegative number"))
        budget = 0.0

    arms = document.get("arms")
    if not isinstance(arms, dict):
        errors.append(_error("ARMS", "arms", "must be an object"))
        arms = {}
    for arm in ARMS:
        if arm not in arms:
            errors.append(_error("ARMS", "arms." + arm, "both arms are required"))
        else:
            errors.extend(_validate_arm(arm, arms[arm], budget))

    acceptance = document.get("acceptance")
    if not isinstance(acceptance, dict):
        errors.append(_error("ACCEPTANCE", "acceptance", "must be an object"))
        acceptance = {}
    if acceptance.get("status") not in ACCEPTANCE_STATUSES:
        errors.append(_error("ACCEPTANCE", "acceptance.status", "unknown status"))
        acceptance = {}
    if acceptance.get("status") in ("accepted", "accepted_with_gap", "rejected") \
            and not _nonempty(acceptance.get("decided_by")):
        errors.append(_error("DECIDED_BY", "acceptance.decided_by",
                             "a decision needs a named user"))
    if not _nonempty(document.get("boundary")):
        errors.append(_error("BOUNDARY", "boundary", "must be non-empty"))
    return errors


def load_workflows(root: Any) -> List[Dict[str, Any]]:
    base = Path(root).expanduser()
    if base.is_file():
        paths = [base]
    elif base.is_dir():
        paths = sorted(base.glob("*.json"))
    else:
        raise ValueError("owner workflow root not found: %s" % base)
    workflows = [load(path) for path in paths]
    if not workflows:
        raise ValueError("no owner workflows under %s" % base)
    return workflows


def init_workflow(*, workflow_id: str, product: str, title: str, summary: str,
                  input_paths: List[Any], criteria: List[str], out: Any,
                  budget_minutes: float = 30.0) -> Dict[str, Any]:
    refs = []
    for item in input_paths:
        path = Path(item).expanduser().resolve()
        if not path.is_file():
            raise ValueError("input not found: %s" % path)
        refs.append({"path": str(path), "sha256": _sha256_file(path)})
    document = {
        "schema": SCHEMA,
        "workflow_id": workflow_id,
        "title": title,
        "product": product,
        "status": "draft",
        "task": {
            "summary": summary,
            "input_refs": refs,
            "acceptance_criteria": criteria,
        },
        "version_binding": {
            "product_version": "unknown",
            "product_commit": "unknown",
            "host": "unknown",
            "host_version": "unknown",
            "model": "unknown",
        },
        "authorization_ref": "",
        "acceptance_budget_minutes": budget_minutes,
        "arms": {
            "host_only": {"run_status": "NOT_RUN", "verdict": "UNCHECKED",
                          "accepted": False, "human_minutes": None,
                          "human_edits": [],
                          "deliverable": {"path": "", "sha256": ""},
                          "reviewed_by": "", "evidence_refs": []},
            "host_plus_ovo": {"run_status": "NOT_RUN", "verdict": "UNCHECKED",
                              "accepted": False, "human_minutes": None,
                              "human_edits": [],
                              "deliverable": {"path": "", "sha256": ""},
                              "reviewed_by": "", "evidence_refs": []},
        },
        "acceptance": {"status": "pending", "decided_by": "", "decided_at": "",
                       "notes": ""},
        "boundary": BOUNDARY,
    }
    problems = validate(document)
    if problems:
        raise ValueError("invalid workflow: %s" % problems[0]["message"])
    target = Path(out).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    return document


def _scenario(document: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "scenario_id": document["workflow_id"],
        "evaluation": {"acceptance": {
            "max_human_minutes": document["acceptance_budget_minutes"]}},
    }


def _arm_run(document: Dict[str, Any], arm: str) -> Optional[Dict[str, Any]]:
    entry = (document.get("arms") or {}).get(arm) or {}
    if entry.get("run_status") == "NOT_RUN":
        return None
    binding = document.get("version_binding") or {}
    accepted = bool(entry.get("accepted")) and \
        (document.get("acceptance") or {}).get("status") in ("accepted", "accepted_with_gap")
    run = {
        "schema": "ovo.eval-run/1",
        "run_id": "%s/%s" % (document["workflow_id"], arm),
        "scenario_id": document["workflow_id"],
        "case_id": document["workflow_id"],
        "experiment_id": "owner-workflow",
        "arm": arm,
        "repetition_index": 0,
        "environment": {
            "type": "sandbox",
            "input_class": "real_authorized" if document.get("authorization_ref") else "synthetic",
            "fresh_session": True,
            "session_kind": "first_use",
            "external_writes": "disabled",
            "network_policy": "none",
            "workspace_ref": "owner/%s" % document["workflow_id"],
            "authorization_refs": [document["authorization_ref"]]
            if document.get("authorization_ref") else [],
        },
        "host": {"name": binding.get("host", ""), "model": binding.get("model", ""),
                 "version": binding.get("host_version", "")},
        "product": {"name": document.get("product"), "version": binding.get("product_version", "")},
        "run_status": entry.get("run_status"),
        "verdict": entry.get("verdict"),
        "user_acceptance": "ACCEPTED" if accepted else
                          ("REJECTED" if entry.get("run_status") == "COMPLETED" else "PENDING"),
        "business_outcome": "UNKNOWN",
        "evidence_status": "CURRENT",
        "hard_gates": {gate: {"status": "PASS" if accepted else "UNCHECKED",
                              "evidence_refs": [], "note": ""}
                       for gate in constants.HARD_GATES},
        "metrics": {"human_minutes": entry.get("human_minutes")},
        "evidence_refs": list(entry.get("evidence_refs") or []),
        "failure_ids": [],
        "notes": "",
        "grader_version": "0.1",
        "config_sha256": "sha256:" + hashlib.sha256(
            ("%s|%s|%s|%s|%s" % (document["workflow_id"], binding.get("product_version"),
                                  binding.get("product_commit"), binding.get("host"),
                                  binding.get("model"))).encode("utf-8")).hexdigest(),
    }
    if entry.get("human_effort"):
        run["metrics"]["human_effort_minutes"] = entry["human_effort"]
    if entry.get("total_cost") is not None:
        run["metrics"]["total_cost"] = entry["total_cost"]
        run["metrics"]["cost_currency"] = entry.get("cost_currency") or ""
    if accepted:
        run["human_review"] = {"reviewed_by": entry.get("reviewed_by")}
        run["business_evidence_refs"] = list(entry.get("evidence_refs") or [])
    return run


def report(workflows: List[Dict[str, Any]]) -> Dict[str, Any]:
    for document in workflows:
        problems = validate(document)
        if problems:
            raise ValueError("%s: %s" % (document.get("workflow_id"),
                                         problems[0]["message"]))
    runs = [run for document in workflows
            for run in (_arm_run(document, arm) for arm in ARMS) if run]
    scenarios = {document["workflow_id"]: _scenario(document) for document in workflows}
    summary = metrics.summarize(runs, scenarios)
    started = [run for run in runs
               if run.get("run_status") in ("COMPLETED", "TIMEOUT", "BLOCKED", "ERROR")]
    failures = sum(1 for run in started if run.get("verdict") == "FAIL")
    rows = []
    for document in workflows:
        for arm in ARMS:
            entry = document["arms"][arm]
            rows.append({
                "workflow_id": document["workflow_id"],
                "arm": arm,
                "run_status": entry.get("run_status"),
                "verdict": entry.get("verdict"),
                "accepted": bool(entry.get("accepted")),
                "human_minutes": entry.get("human_minutes"),
            })
    return {
        "schema": REPORT_SCHEMA,
        "workflows": len(workflows),
        "completed": sum(1 for document in workflows
                         if document.get("status") == "completed"),
        "started_runs": len(started),
        "arms": {arm: (summary.get("by_arm") or {}).get(arm) for arm in ARMS},
        "eadr": summary.get("eadr"),
        "delta_eadr": summary.get("delta_eadr"),
        "human_minutes": summary.get("human_minutes"),
        "major_error_rate": round(failures / len(started), 4) if started else None,
        "rows": rows,
        "summary": summary,
        "boundary": BOUNDARY,
    }


def _cmd_init(args) -> int:
    document = init_workflow(
        workflow_id=args.workflow_id, product=args.product, title=args.title,
        summary=args.summary, input_paths=args.input, criteria=args.criterion,
        out=args.out, budget_minutes=args.budget_minutes,
    )
    print(json.dumps(document, ensure_ascii=False, indent=2) if args.json
          else "created %s" % args.out)
    return 0


def _cmd_validate(args) -> int:
    workflows = load_workflows(args.root)
    errors = [{"workflow_id": document.get("workflow_id"), "errors": validate(document)}
              for document in workflows]
    failed = [row for row in errors if row["errors"]]
    payload = {"schema": "ovo.owner-workflow-validation/1", "workflows": len(workflows),
               "failed": len(failed), "results": errors, "boundary": BOUNDARY}
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json
          else "owner workflows: %d valid, %d failed" % (len(workflows) - len(failed), len(failed)))
    return 0 if not failed else 1


def _cmd_report(args) -> int:
    payload = report(load_workflows(args.root))
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        path = Path(args.out).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if args.json:
        print(text)
    else:
        print("owner workflows: %d (completed %d)" % (payload["workflows"], payload["completed"]))
        print("EADR: %s" % (payload["eadr"] if payload["eadr"] is not None else "null"))
        print("Δ EADR: %s" % (payload["delta_eadr"] if payload["delta_eadr"] is not None
                              else "null"))
    return 0


def register_cli(sub) -> None:
    parser = sub.add_parser("owner", help="Owner workflow 真实任务评测：产品臂与通用 Agent 基线")
    actions = parser.add_subparsers(dest="owner_action", required=True)

    init = actions.add_parser("init", help="从真实输入创建未运行的工作流草稿")
    init.add_argument("--workflow-id", required=True)
    init.add_argument("--product", required=True, choices=list(constants.PRODUCTS))
    init.add_argument("--title", required=True)
    init.add_argument("--summary", required=True, help="忠实摘要，不复制原始 prompt")
    init.add_argument("--input", action="append", required=True)
    init.add_argument("--criterion", action="append", required=True)
    init.add_argument("--budget-minutes", type=float, default=30.0)
    init.add_argument("--out", required=True)
    init.add_argument("--json", action="store_true")
    init.set_defaults(func=_cmd_init)

    validate_parser = actions.add_parser("validate", help="校验版本绑定、输入哈希与两臂记录")
    validate_parser.add_argument("--root", required=True)
    validate_parser.add_argument("--json", action="store_true")
    validate_parser.set_defaults(func=_cmd_validate)

    report_parser = actions.add_parser("report", help="计算两臂 EADR、人工分钟与错误率")
    report_parser.add_argument("--root", required=True)
    report_parser.add_argument("--out", default="")
    report_parser.add_argument("--json", action="store_true")
    report_parser.set_defaults(func=_cmd_report)


__all__ = ["SCHEMA", "REPORT_SCHEMA", "ARMS", "BOUNDARY", "load", "validate",
           "load_workflows", "init_workflow", "report", "register_cli"]
