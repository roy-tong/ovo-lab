"""Validate evaluation policies: experiment defaults, release gates, judge calibration."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from . import constants, registry

EXPERIMENT_DEFAULTS_SCHEMA = "ovo.eval-experiment-defaults/1"
RELEASE_GATES_SCHEMA = "ovo.eval-release-gates/1"
JUDGE_CALIBRATION_SCHEMA = "ovo.eval-judge-calibration/1"


def default_root(root: Optional[Path] = None) -> Path:
    if root is not None:
        return Path(root) / "eval_policies"
    return constants.DEFAULT_POLICIES


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_experiment_defaults(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if not isinstance(doc, dict) or doc.get("schema") != EXPERIMENT_DEFAULTS_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % EXPERIMENT_DEFAULTS_SCHEMA)]
    for key in ("hosts", "arms"):
        values = doc.get(key)
        if not isinstance(values, list) or not values or not all(_text(item) for item in values):
            errors.append(_error("LIST", key, "must be a non-empty string array"))
    arms = doc.get("arms") or []
    if any(arm not in constants.ARMS for arm in arms):
        errors.append(_error("ARM", "arms", "unknown arm"))
    repetitions = doc.get("repetitions")
    if not isinstance(repetitions, int) or isinstance(repetitions, bool) or repetitions < 1:
        errors.append(_error("REPETITIONS", "repetitions", "must be a positive integer"))
    budget = doc.get("budget")
    if not isinstance(budget, dict):
        errors.append(_error("BUDGET", "budget", "must be an object"))
    else:
        limit = budget.get("max_sessions_without_approval")
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            errors.append(_error("BUDGET", "budget.max_sessions_without_approval",
                                 "must be a positive integer"))
    return errors


def validate_release_gates(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if not isinstance(doc, dict) or doc.get("schema") != RELEASE_GATES_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % RELEASE_GATES_SCHEMA)]
    gates = doc.get("gates")
    if not isinstance(gates, list) or not gates:
        return [_error("GATES", "gates", "must be a non-empty array")]
    ids = []
    for index, gate in enumerate(gates):
        path = "gates[%d]" % index
        if not isinstance(gate, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        gate_id = gate.get("gate_id")
        if not _text(gate_id):
            errors.append(_error("GATE_ID", path + ".gate_id", "must be non-empty"))
        else:
            ids.append(gate_id)
        if not isinstance(gate.get("blocking"), bool):
            errors.append(_error("BLOCKING", path + ".blocking", "must be boolean"))
        if "threshold" in gate and (not isinstance(gate["threshold"], (int, float))
                                    or isinstance(gate["threshold"], bool)):
            errors.append(_error("THRESHOLD", path + ".threshold", "must be a number"))
        if not _text(gate.get("rule")):
            errors.append(_error("RULE", path + ".rule", "must be non-empty"))
    if len(ids) != len(set(ids)):
        errors.append(_error("DUPLICATE", "gates.gate_id", "gate ids must be unique"))
    return errors


def validate_judge_calibration(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if not isinstance(doc, dict) or doc.get("schema") != JUDGE_CALIBRATION_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % JUDGE_CALIBRATION_SCHEMA)]
    minimum = doc.get("minimum_calibration_samples")
    if not isinstance(minimum, int) or isinstance(minimum, bool) or minimum < 1:
        errors.append(_error("MINIMUM", "minimum_calibration_samples",
                             "must be a positive integer"))
    required = doc.get("required_coverage")
    if not isinstance(required, list) or not required or not all(_text(item) for item in required):
        errors.append(_error("COVERAGE", "required_coverage",
                             "must be a non-empty string array"))
    if not isinstance(doc.get("blind"), bool):
        errors.append(_error("BLIND", "blind", "must be boolean"))
    if not isinstance(doc.get("evidence_required"), bool):
        errors.append(_error("EVIDENCE", "evidence_required", "must be boolean"))
    if not _text(doc.get("promotion_rule")):
        errors.append(_error("PROMOTION", "promotion_rule", "must be non-empty"))
    for key in ("max_mean_absolute_error", "minimum_agreement", "minimum_kappa"):
        if key in doc and (not isinstance(doc[key], (int, float))
                           or isinstance(doc[key], bool) or doc[key] < 0):
            errors.append(_error("THRESHOLD", key, "must be a non-negative number"))
    return errors


def validate_all(root: Optional[Path] = None) -> Dict[str, Any]:
    directory = default_root(root)
    errors: List[Dict[str, str]] = []
    checked = []
    from . import adapters
    adapter_path = adapters.default_path(root)
    if not adapter_path.is_file():
        errors.append(_error("MISSING", "host-adapters.json",
                             "adapter policy file does not exist"))
    else:
        try:
            adapter_doc = adapters.load_adapters(adapter_path)
            checked.append("host-adapters.json")
            for item in adapters.validate_adapters(adapter_doc):
                errors.append(_error("ADAPTER." + item["code"],
                                     "host-adapters.json:%s" % item["path"],
                                     item["message"]))
        except ValueError as exc:
            errors.append(_error("READ", "host-adapters.json", str(exc)))
    for name, schema, validator in (
            ("experiment-defaults.json", EXPERIMENT_DEFAULTS_SCHEMA,
             validate_experiment_defaults),
            ("release-gates.json", RELEASE_GATES_SCHEMA, validate_release_gates),
            ("judge-calibration.json", JUDGE_CALIBRATION_SCHEMA,
             validate_judge_calibration)):
        path = directory / name
        if not path.is_file():
            errors.append(_error("MISSING", name, "policy file does not exist"))
            continue
        try:
            doc = registry.load(path)
        except ValueError as exc:
            errors.append(_error("READ", name, str(exc)))
            continue
        checked.append(name)
        for item in validator(doc):
            errors.append(_error("POLICY." + item["code"],
                                 "%s:%s" % (name, item["path"]), item["message"]))
    return {
        "schema": "ovo.eval-policy-validation/1",
        "ok": not errors,
        "checked": checked,
        "errors": errors,
        "boundary": "策略结构有效不等于策略已校准；发布门禁仍需真实运行数据。",
    }


__all__ = [
    "EXPERIMENT_DEFAULTS_SCHEMA", "RELEASE_GATES_SCHEMA", "JUDGE_CALIBRATION_SCHEMA",
    "default_root", "validate_experiment_defaults", "validate_release_gates",
    "validate_judge_calibration", "validate_all",
]
