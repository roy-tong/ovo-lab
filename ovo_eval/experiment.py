"""Plan paired evaluation experiments without running them.

A plan is a deterministic allocation of cases x hosts x arms x repetitions.
It records the randomization seed and the pairing key, but it never invents a
run result. ``ovo-eval run`` consumes the plan; ``ovo-eval compare`` only uses
records that actually exist.
"""
from __future__ import annotations

import json
import random
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import constants, registry

SCHEMA = constants.PLAN_SCHEMA
PLACEHOLDERS = ("{prompt_file}", "{prompt}", "{workspace}", "{run_id}",
                "{product}", "{case_id}")


def normalize_arm(value: str) -> str:
    arm = constants.ARM_ALIASES.get(str(value or "").strip())
    if not arm:
        raise ValueError("unknown arm %r (use %s)"
                         % (value, ", ".join(sorted(constants.ARM_ALIASES))))
    return arm


def _suite(data: Dict[str, Any], suite_id: str) -> Dict[str, Any]:
    suite = data["suites"].get(suite_id)
    if suite is None:
        raise ValueError("unknown suite %r" % suite_id)
    if suite.get("status") == "planned":
        raise ValueError("suite %r is planned, not runnable" % suite_id)
    if not suite.get("case_ids"):
        raise ValueError("suite %r has no runnable cases" % suite_id)
    return suite


def _experiment_id() -> str:
    return "EXP-%s" % datetime.now().strftime("%Y%m%d-%H%M%S")


def build_plan(root: Optional[Path] = None, suite_id: str = "flagship",
               hosts: Optional[Iterable[str]] = None,
               arms: Optional[Iterable[str]] = None,
               repetitions: int = 1, seed: int = 7,
               experiment_id: str = "",
               host_models: Optional[Dict[str, str]] = None,
               product_versions: Optional[Dict[str, str]] = None,
               host_versions: Optional[Dict[str, str]] = None,
               per_session_cost: Optional[float] = None,
               currency: str = "USD") -> Dict[str, Any]:
    root = Path(root) if root else registry.default_root()
    data = registry.load_catalog(root)
    suite = _suite(data, suite_id)
    host_list = [str(item).strip() for item in (hosts or constants.HOSTS_DEFAULT)]
    host_list = [item for item in host_list if item]
    if not host_list:
        raise ValueError("at least one host is required")
    arm_list = [normalize_arm(item) for item in
                (arms or ("host_only", "host_plus_ovo"))]
    if len(set(arm_list)) != len(arm_list):
        raise ValueError("arms must be unique")
    if not isinstance(repetitions, int) or isinstance(repetitions, bool) \
            or repetitions < 1:
        raise ValueError("repetitions must be a positive integer")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    host_models = host_models or {}
    product_versions = product_versions or {}
    host_versions = host_versions or {}
    experiment_id = experiment_id or _experiment_id()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{2,80}", experiment_id):
        raise ValueError("experiment_id has invalid characters")

    cases = []
    for case_id in suite["case_ids"]:
        loaded = registry.load_case(root, case_id)
        doc = loaded["doc"]
        scenario = data["scenarios"].get(doc.get("scenario_id"))
        if scenario is None:
            raise ValueError("case %s references an unknown scenario" % case_id)
        if not scenario.get("eval_contract_ref"):
            raise ValueError("scenario %s has no built evaluation contract"
                             % doc.get("scenario_id"))
        cases.append((case_id, doc, scenario))

    items = []
    for case_id, case, scenario in cases:
        for arm in arm_list:
            for host in host_list:
                for repetition in range(1, repetitions + 1):
                    items.append({
                        "case_id": case_id,
                        "scenario_id": case.get("scenario_id"),
                        "product": case.get("product"),
                        "arm": arm,
                        "host": host,
                        "model": host_models.get(host, ""),
                        "host_version": host_versions.get(host, ""),
                        "product_version": product_versions.get(case.get("product"), ""),
                        "repetition_index": repetition,
                        "paired_key": "%s|%s|%s|%d" % (
                            case_id, host, host_models.get(host, ""), repetition),
                        "input_class": case.get("input_class"),
                    })
    rng = random.Random(seed)
    rng.shuffle(items)
    for index, item in enumerate(items, start=1):
        item["order_index"] = index - 1
        item["run_id"] = "RUN-%s-%04d" % (
            re.sub(r"[^A-Za-z0-9]+", "", experiment_id)[-12:], index)
    sessions = sum(item["arm"] != constants.HUMAN_BASELINE_ARM for item in items)
    comparisons = [
        {"baseline": baseline, "treatment": treatment, "kind": kind}
        for baseline, treatment, kind in constants.COMPARISONS
        if baseline in arm_list and treatment in arm_list
    ]
    return {
        "schema": SCHEMA,
        "experiment_id": experiment_id,
        "suite_id": suite_id,
        "design": "paired_controlled" if len(arm_list) > 1 else "single_arm",
        "hosts": host_list,
        "host_models": host_models,
        "product_versions": product_versions,
        "host_versions": host_versions,
        "arms": arm_list,
        "comparisons": comparisons,
        "enhanced_baseline": "host_plus_external" in arm_list,
        "repetitions": repetitions,
        "seed": seed,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "environment": {
            "type": "sandbox",
            "external_writes": "disabled",
            "network_policy": "allowlisted",
        },
        "cases": [case_id for case_id, _case, _scenario in cases],
        "runs": items,
        "budget": {
            "agent_sessions": sessions,
            "estimated_cost": round(sessions * per_session_cost, 4)
            if isinstance(per_session_cost, (int, float)) and not isinstance(per_session_cost, bool)
            else None,
            "currency": currency if isinstance(per_session_cost, (int, float)) else None,
            "assumptions": [
                "Only Agent sessions are counted; human expert review, judge calls and "
                "environment setup are excluded.",
            ],
        },
        "status": "planned",
        "boundary": "A plan is not a result. It allocates sessions; it does not claim "
                    "that any run happened, passed, or represented a user.",
    }


def validate_plan(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return [{"code": "SCHEMA", "path": "schema", "message": "must be %s" % SCHEMA}]
    for key in ("experiment_id", "suite_id"):
        if not isinstance(doc.get(key), str) or not doc[key].strip():
            errors.append({"code": "TEXT", "path": key, "message": "must be non-empty"})
    runs = doc.get("runs")
    if not isinstance(runs, list) or not runs:
        return errors + [{"code": "RUNS", "path": "runs", "message": "must be non-empty"}]
    ids = []
    orders = []
    seen_keys = set()
    for index, item in enumerate(runs):
        path = "runs[%d]" % index
        if not isinstance(item, dict):
            errors.append({"code": "TYPE", "path": path, "message": "must be an object"})
            continue
        run_id = str(item.get("run_id") or "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{2,80}", run_id):
            errors.append({"code": "RUN_ID", "path": path + ".run_id", "message": "invalid"})
        ids.append(run_id)
        orders.append(item.get("order_index"))
        if item.get("arm") not in constants.ARMS:
            errors.append({"code": "ARM", "path": path + ".arm", "message": "unknown arm"})
        if not isinstance(item.get("repetition_index"), int) \
                or item["repetition_index"] < 1:
            errors.append({"code": "REPETITION", "path": path + ".repetition_index",
                           "message": "must be a positive integer"})
        key = item.get("paired_key")
        if not isinstance(key, str) or not key:
            errors.append({"code": "PAIRED_KEY", "path": path + ".paired_key",
                           "message": "must be non-empty"})
        else:
            arm_key = (key, item.get("arm"))
            if arm_key in seen_keys:
                errors.append({"code": "PAIRED_KEY", "path": path + ".paired_key",
                               "message": "duplicate pairing key within one arm"})
            seen_keys.add(arm_key)
    if len(ids) != len(set(ids)):
        errors.append({"code": "RUN_ID", "path": "runs.run_id",
                       "message": "run ids must be unique"})
    if sorted(orders) != list(range(len(runs))):
        errors.append({"code": "ORDER", "path": "runs.order_index",
                       "message": "order_index must be a permutation of 0..n-1"})
    expected = len(doc.get("cases") or []) * len(doc.get("hosts") or []) \
        * len(doc.get("arms") or []) * int(doc.get("repetitions") or 0)
    if expected and expected != len(runs):
        errors.append({"code": "ALLOCATION", "path": "runs",
                       "message": "expected %d runs, found %d" % (expected, len(runs))})
    return errors


def write_plan(plan: Dict[str, Any], path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


def load_plan(path: Path) -> Dict[str, Any]:
    doc = registry.load(Path(path))
    errors = validate_plan(doc)
    if errors:
        raise ValueError("invalid plan: %s: %s" % (errors[0]["path"], errors[0]["message"]))
    return doc


__all__ = ["SCHEMA", "normalize_arm", "build_plan", "validate_plan",
           "write_plan", "load_plan"]
