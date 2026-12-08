"""Export a public, reproducible benchmark subset without hidden answers."""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from . import registry

EXPORT_SCHEMA = "ovo.eval-export-manifest/1"
CLASSIFICATIONS = ("synthetic", "public-redacted")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes())
    return "sha256:" + digest.hexdigest()


def _copy_file(source: Path, target: Path) -> Dict[str, Any]:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    return {"path": str(target), "sha256": _sha256(target), "bytes": target.stat().st_size}


def export_suite(root: Path, suite_id: str, out_dir: Path, *,
                 classification: str, approved_by: str,
                 strict: bool = True) -> Dict[str, Any]:
    if classification not in CLASSIFICATIONS:
        raise ValueError("classification must be one of %s" % ", ".join(CLASSIFICATIONS))
    if not approved_by.strip():
        raise ValueError("approved_by is required")
    root = Path(root)
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError("export directory must be new or empty: %s" % out_dir)
    data = registry.load_catalog(root)
    suite = data["suites"].get(suite_id)
    if suite is None:
        raise ValueError("unknown suite %r" % suite_id)
    if suite.get("status") != "ready":
        raise ValueError("suite %r is not ready for export" % suite_id)
    case_docs = []
    case_id_set = set()
    for case_id in suite.get("case_ids") or []:
        case_dir = root / "cases" / case_id
        doc = registry.load(case_dir / "case.json")
        if doc.get("visibility") == "private":
            if strict:
                raise ValueError("case %s is private" % case_id)
            continue
        if doc.get("input_class") in ("real_authorized", "private_case", "public_corpus"):
            if strict:
                raise ValueError("case %s is not synthetic (%s)"
                                 % (case_id, doc.get("input_class")))
            continue
        case_docs.append((case_dir, doc))
        case_id_set.add(case_id)
    if not case_docs:
        raise ValueError("suite %r has no public synthetic cases to export" % suite_id)
    scenario_ids = {doc["scenario_id"] for _case_dir, doc in case_docs}
    capability_ids = set()
    for scenario_id in scenario_ids:
        capability_ids.update(data["scenarios"][scenario_id].get("capability_ids") or [])
    files = []

    def write_json(relative: str, payload: Any) -> None:
        target = out_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        files.append({"path": relative, "sha256": _sha256(target),
                      "bytes": target.stat().st_size})

    write_json("registry/capabilities.json", {
        "schema": data["capabilities_doc"]["schema"],
        "version": data["capabilities_doc"].get("version"),
        "updated_at": data["capabilities_doc"].get("updated_at"),
        "capabilities": [row for row in data["capabilities"].values()
                         if row.get("capability_id") in capability_ids],
        "boundary": "Exported subset; capability registration is not proof.",
    })
    write_json("registry/scenarios.json", {
        "schema": data["scenarios_doc"]["schema"],
        "version": data["scenarios_doc"].get("version"),
        "updated_at": data["scenarios_doc"].get("updated_at"),
        "scenarios": [
            dict(data["scenarios"][scenario_id],
                 case_refs=[case_id for case_id in
                            (data["scenarios"][scenario_id].get("case_refs") or [])
                            if case_id in case_id_set])
            for scenario_id in sorted(scenario_ids)
        ],
        "boundary": "Exported subset; cases are synthetic.",
    })
    write_json("registry/suites.json", {
        "schema": data["suites_doc"]["schema"],
        "version": data["suites_doc"].get("version"),
        "updated_at": data["suites_doc"].get("updated_at"),
        "suites": [suite],
        "boundary": "Exported suite only.",
    })
    for scenario_id in sorted(scenario_ids):
        scenario = data["scenarios"][scenario_id]
        ref = scenario.get("eval_contract_ref")
        if ref:
            source = root / ref
            contract = registry.load(source)
            contract["case_refs"] = [case_id for case_id in
                                     (contract.get("case_refs") or [])
                                     if case_id in case_id_set]
            write_json(ref, contract)
    for case_dir, case in case_docs:
        relative = "cases/%s" % case["case_id"]
        target_dir = out_dir / relative
        target_dir.mkdir(parents=True, exist_ok=True)
        hidden = set(str(item) for item in case.get("hidden_refs") or [])
        for source in sorted(case_dir.rglob("*")):
            if not source.is_file():
                continue
            child = str(source.relative_to(case_dir))
            if child in hidden or child.startswith("reference/") or child == "case.json":
                continue
            target = target_dir / child
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            files.append({"path": str(target.relative_to(out_dir)),
                          "sha256": _sha256(target),
                          "bytes": target.stat().st_size})
        public_case = dict(case)
        public_case["hidden_refs"] = []
        write_json(relative + "/case.json", public_case)
    rubric_paths = set()
    for _case_dir, case in case_docs:
        rubric_paths.add(str(case.get("rubric_ref")))
    for relative in sorted(rubric_paths):
        source = root / relative
        target = out_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        files.append({"path": relative, "sha256": _sha256(target),
                      "bytes": target.stat().st_size})
    manifest = {
        "schema": EXPORT_SCHEMA,
        "suite_id": suite_id,
        "classification": classification,
        "approved_by": approved_by,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "case_ids": [case["case_id"] for _case_dir, case in case_docs],
        "scenario_ids": sorted(scenario_ids),
        "files": files,
        "hidden_answers_included": False,
        "real_inputs_included": False,
        "boundary": "A synthetic benchmark subset. It can be rerun, but a pass does "
                    "not prove real business acceptance.",
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


__all__ = ["EXPORT_SCHEMA", "CLASSIFICATIONS", "export_suite"]
