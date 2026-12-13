"""Inventory validation for the evaluation catalogs.

``validate_all`` checks the public and private case directories against the
capability, scenario and suite catalogs, and reports orphan case directories
instead of letting an unregistered case drift. It lives here so
``ovo_eval.registry`` stays within its size ratchet; callers keep using
``registry.validate_all``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ovo_acceptance import model

from . import registry


def _suite_case_ids(doc: Dict[str, Any]) -> set:
    ids = set()
    for row in doc.get("suites") or []:
        ids.update(str(item) for item in row.get("case_ids") or [])
    return ids


def _scenario_case_refs(doc: Dict[str, Any]) -> set:
    refs = set()
    for row in doc.get("scenarios") or []:
        refs.update(str(item) for item in row.get("case_refs") or [])
    return refs


def _jsonl_rows(path: Path) -> int:
    if not path.is_file():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def validate_all(root: Optional[Path] = None,
                 private_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(root) if root else registry.default_root()
    errors: List[Dict[str, str]] = []
    private_count = 0
    private_case_ids: set = set()
    private_counts = {"scenarios": 0, "suites": 0, "requests": 0}
    try:
        data = registry.load_catalog(root)
    except ValueError as exc:
        return {"schema": "ovo.eval-validation/1", "ok": False,
                "errors": [registry._error("REGISTRY", "root", str(exc))],
                "root": str(root)}
    errors.extend(registry.validate_capability_catalog(data["capabilities_doc"]))
    if data.get("family_capabilities_doc"):
        errors.extend(registry.validate_capability_catalog(data["family_capabilities_doc"]))
    errors.extend(registry.validate_scenario_catalog(data["scenarios_doc"],
                                                    data["capabilities"]))

    case_ids = set()
    for case_dir in registry.list_cases(root):
        doc = registry.load(case_dir / "case.json")
        case_ids.add(doc.get("case_id"))
        for item in registry.validate_case(case_dir, doc, data["scenarios"],
                                           data["capabilities"]):
            errors.append(registry._error("CASE." + item["code"],
                                          "%s/%s" % (doc.get("case_id"), item["path"]),
                                          item["message"]))
    public_case_ids = set(case_ids)
    private_scenarios_doc: Dict[str, Any] = {}
    private_suites_doc: Dict[str, Any] = {}
    if private_root is not None:
        private_root = Path(private_root)
        for case_dir in registry.list_cases(private_root):
            doc = registry.load(case_dir / "case.json")
            case_ids.add(doc.get("case_id"))
            private_case_ids.add(doc.get("case_id"))
            private_count += 1
            for item in registry.validate_case(case_dir, doc, data["scenarios"],
                                               data["capabilities"]):
                errors.append(registry._error("PRIVATE_CASE." + item["code"],
                                              "%s/%s" % (doc.get("case_id"), item["path"]),
                                              item["message"]))
        private_registry = private_root / "registry"
        for name, key in (("scenarios-private.json", "scenarios"),
                          ("private-suites.json", "suites")):
            path = private_registry / name
            if not path.is_file():
                continue
            document = registry.load(path)
            private_counts[key] = len(document.get(key) or [])
            if key == "scenarios":
                private_scenarios_doc = document
            else:
                private_suites_doc = document
        private_counts["requests"] = _jsonl_rows(
            private_root / "datasets" / "real-requests" / "requests-private.jsonl")

    for path in registry.iter_scenario_contracts(root):
        try:
            contract = registry.load(path)
        except ValueError as exc:
            errors.append(registry._error("SCENARIO_CONTRACT", str(path), str(exc)))
            continue
        for item in model.validate_document(contract):
            errors.append(registry._error("SCENARIO_CONTRACT." + item["code"],
                                          "%s:%s" % (path.name, item["path"]),
                                          item["message"]))
        scenario_id = contract.get("scenario_id")
        scenario = data["scenarios"].get(scenario_id)
        if scenario is None:
            errors.append(registry._error("SCENARIO_CONTRACT", str(path),
                                          "%r is not in the scenario catalog" % scenario_id))
            continue
        if scenario.get("eval_contract_ref") != str(
                path.relative_to(root)).replace("\\", "/"):
            errors.append(registry._error("CONTRACT_REF", str(path),
                                          "scenario catalog eval_contract_ref does not point here"))
        if set(contract.get("case_refs") or []) - set(scenario.get("case_refs") or []):
            errors.append(registry._error(
                "CONTRACT_CASES", str(path),
                "contract case_refs are not indexed by the scenario catalog: %s"
                % ", ".join(sorted(set(contract.get("case_refs") or [])
                                   - set(scenario.get("case_refs") or [])))))
        for case_id in contract.get("case_refs") or []:
            if case_id not in case_ids:
                errors.append(registry._error("UNKNOWN_CASE", str(path),
                                              "%r is not a built case" % case_id))
        for capability_id in contract.get("capability_ids") or []:
            entry = data["capabilities"].get(capability_id)
            if entry is None or entry.get("product") != contract.get("product"):
                errors.append(registry._error(
                    "UNKNOWN_CAPABILITY", str(path),
                    "%r is not a capability of %s" % (capability_id,
                                                      contract.get("product"))))

    errors.extend(registry.validate_suite_catalog(data["suites_doc"], case_ids))
    public_registered = _suite_case_ids(data["suites_doc"]) | _scenario_case_refs(
        data["scenarios_doc"])
    orphan_cases = sorted(public_case_ids - public_registered)
    private_registered = set()
    if private_root is not None:
        private_registered = _suite_case_ids(private_suites_doc) | _scenario_case_refs(
            private_scenarios_doc)
    private_orphans = sorted(private_case_ids - private_registered) if private_root else []
    return {
        "schema": "ovo.eval-validation/1",
        "ok": not errors,
        "root": str(root),
        "counts": {
            "capabilities": len(data["capabilities"]),
            "scenarios": len(data["scenarios"]),
            "cases": len(public_case_ids),
            "private_cases": private_count,
            "private_scenarios": private_counts["scenarios"],
            "private_suites": private_counts["suites"],
            "private_requests": private_counts["requests"],
            "suites": len(data["suites"]),
            "orphan_cases": len(orphan_cases),
            "private_orphan_cases": len(private_orphans),
        },
        "orphan_cases": orphan_cases,
        "private_orphan_cases": private_orphans,
        "errors": errors,
        "boundary": "结构校验通过不等于评测通过；它只说明资产可以被调度。私有集只读校验，不进入公开仓库。",
    }


__all__ = ["validate_all"]
