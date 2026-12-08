"""Load, validate and inventory the evaluation assets.

The registry is file-based and deliberately small: capabilities, scenarios,
suites, cases, checks and rubrics are JSON documents with an explicit schema
string. This module checks cross-document references (capability -> scenario ->
case -> suite) before anything is run, so a broken evaluation asset fails at
``ovo-eval validate`` rather than halfway through a paid session.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from ovo_acceptance import model

from . import constants

SCENARIO_RE = re.compile(r"^([AGVFD]-S[0-9]{2}|LAB-S[0-9]{2})$")
CAPABILITY_RE = re.compile(r"^((ASK|GRO|VER|FOL|VID)-C[0-9]{2}|LAB-C[0-9]{2})$")
CASE_RE = re.compile(r"^(?:[AGVFD]-S[0-9]{2}|LAB-S[0-9]{2})-CASE-[A-Za-z0-9._-]+$")

CHECK_TYPES = {
    "file_exists": ("path",),
    "file_min_bytes": ("path", "minimum"),
    "text_contains_all": ("path", "values"),
    "text_forbidden": ("path", "values"),
    "text_min_chars": ("path", "minimum"),
    "text_max_chars": ("path", "maximum"),
    "markdown_min_sections": ("path", "minimum"),
    "json_pointer_equals": ("path", "pointer", "expected"),
    "json_pointer_exists": ("path", "pointer"),
    "json_array_min_items": ("path", "pointer", "minimum"),
    "json_number_close": ("path", "pointer", "expected", "tolerance"),
    "csv_row_count_min": ("path", "minimum"),
    "zip_contains": ("path", "entries"),
    "pptx_min_slides": ("path", "minimum"),
    "citations_subset": ("path", "allowed_prefixes"),
    "citations_subset_corpus": ("path", "corpus_path"),
    "json_source_ids_in_corpus": ("path", "pointer", "corpus_path"),
    "json_array_items_have_fields": ("path", "pointer", "required_fields"),
    "file_hash_equals": ("path", "sha256"),
}


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def load(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError("file not found: %s" % path) from exc
    except json.JSONDecodeError as exc:
        raise ValueError("%s is not valid JSON: %s" % (path, exc)) from exc
    if not isinstance(payload, dict):
        raise ValueError("%s must contain one JSON object" % path)
    return payload


def default_root() -> Path:
    return constants.DEFAULT_BENCHMARKS


def tree_digest(root: Path) -> str:
    """Deterministic sha256 over every JSON/Markdown file name and content."""
    import hashlib

    digest = hashlib.sha256()
    root = Path(root)
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in (".json", ".md", ".txt", ".csv", ".yaml", ".yml"):
            continue
        digest.update(str(path.relative_to(root)).encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _unique(values: Iterable[str], path: str, errors: List[Dict[str, str]]) -> None:
    seen = set()
    for value in values:
        if value in seen:
            errors.append(_error("DUPLICATE_ID", path, "duplicate id %r" % value))
        seen.add(value)


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _catalog_meta(doc: Dict[str, Any], label: str) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    version = doc.get("version")
    updated = doc.get("updated_at")
    if not isinstance(version, str) or not _DATE_RE.fullmatch(version):
        errors.append(_error("VERSION_DATE", label + ".version",
                             "version must be an ISO date (YYYY-MM-DD)"))
    if not isinstance(updated, str) or not _DATE_RE.fullmatch(updated):
        errors.append(_error("UPDATED_AT", label + ".updated_at",
                             "updated_at must be an ISO date (YYYY-MM-DD)"))
    elif isinstance(version, str) and _DATE_RE.fullmatch(version) and updated < version:
        errors.append(_error("UPDATED_BEFORE_VERSION", label + ".updated_at",
                             "updated_at cannot predate the catalog version"))
    return errors


def _product_prefix(product: str) -> str:
    return constants.SCENARIO_PREFIX.get(product, "?")


def _capability_prefix(product: str) -> str:
    return constants.CAPABILITY_PREFIX.get(product, "?")


def validate_capability_catalog(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if doc.get("schema") != constants.CAPABILITY_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % constants.CAPABILITY_SCHEMA)]
    errors.extend(_catalog_meta(doc, "catalog"))
    rows = doc.get("capabilities")
    if not isinstance(rows, list) or not rows:
        return [_error("CAPABILITIES", "capabilities", "must be a non-empty array")]
    ids = []
    for index, row in enumerate(rows):
        path = "capabilities[%d]" % index
        if not isinstance(row, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        capability_id = str(row.get("capability_id") or "")
        if not CAPABILITY_RE.fullmatch(capability_id):
            errors.append(_error("CAPABILITY_ID", path + ".capability_id",
                                 "must match ASK|GRO|VER|FOL|VID-Cxx"))
            continue
        ids.append(capability_id)
        product = str(row.get("product") or "")
        if product not in constants.PRODUCTS and product != constants.FAMILY:
            errors.append(_error("PRODUCT", path + ".product", "unknown product"))
            continue
        if not capability_id.startswith(_capability_prefix(product) + "-C"):
            errors.append(_error("CAPABILITY_PRODUCT", path + ".capability_id",
                                 "does not match product %s" % product))
        if row.get("service") != constants.SERVICES[product]:
            errors.append(_error("SERVICE", path + ".service",
                                 "must be %s" % constants.SERVICES[product]))
        for key in ("name", "statement", "owner"):
            if not _text(row.get(key)):
                errors.append(_error("TEXT", path + "." + key, "must be non-empty"))
        scenarios = row.get("scenario_ids")
        if not isinstance(scenarios, list) or not scenarios:
            errors.append(_error("SCENARIOS", path + ".scenario_ids",
                                 "must map to at least one scenario"))
            continue
        for scenario_id in scenarios:
            if not isinstance(scenario_id, str) or not SCENARIO_RE.fullmatch(scenario_id):
                errors.append(_error("SCENARIO_ID", path + ".scenario_ids",
                                     "invalid scenario id %r" % (scenario_id,)))
            elif not scenario_id.startswith(_product_prefix(product) + "-S"):
                errors.append(_error("SCENARIO_PRODUCT", path + ".scenario_ids",
                                     "%s is not a %s scenario" % (scenario_id, product)))
    _unique(ids, "capabilities.capability_id", errors)
    return errors


def validate_scenario_catalog(doc: Dict[str, Any],
                              capabilities: Optional[Dict[str, Dict[str, Any]]] = None
                              ) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if doc.get("schema") != constants.SCENARIO_CATALOG_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % constants.SCENARIO_CATALOG_SCHEMA)]
    errors.extend(_catalog_meta(doc, "catalog"))
    rows = doc.get("scenarios")
    if not isinstance(rows, list) or not rows:
        return [_error("SCENARIOS", "scenarios", "must be a non-empty array")]
    ids = []
    for index, row in enumerate(rows):
        path = "scenarios[%d]" % index
        if not isinstance(row, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        scenario_id = str(row.get("scenario_id") or "")
        if not SCENARIO_RE.fullmatch(scenario_id):
            errors.append(_error("SCENARIO_ID", path + ".scenario_id",
                                 "must match A|G|V|F|D-Sxx"))
            continue
        ids.append(scenario_id)
        product = str(row.get("product") or "")
        if product not in constants.PRODUCTS and product != constants.FAMILY:
            errors.append(_error("PRODUCT", path + ".product", "unknown product"))
            continue
        if not scenario_id.startswith(_product_prefix(product) + "-S"):
            errors.append(_error("SCENARIO_PRODUCT", path + ".scenario_id",
                                 "%s is not a %s scenario" % (scenario_id, product)))
        if not _text(row.get("title")):
            errors.append(_error("TITLE", path + ".title", "must be non-empty"))
        capability_ids = row.get("capability_ids")
        if not isinstance(capability_ids, list) or not capability_ids:
            errors.append(_error("CAPABILITIES", path + ".capability_ids",
                                 "must list at least one capability"))
        elif capabilities is not None:
            for capability_id in capability_ids:
                entry = capabilities.get(str(capability_id))
                if entry is None:
                    errors.append(_error("UNKNOWN_CAPABILITY", path + ".capability_ids",
                                         "%r is not registered" % (capability_id,)))
                elif entry.get("product") != product:
                    errors.append(_error("CAPABILITY_PRODUCT", path + ".capability_ids",
                                         "%r belongs to %s" % (capability_id, entry.get("product"))))
        if row.get("implementation_status") not in constants.IMPLEMENTATION_STATUSES:
            errors.append(_error("IMPLEMENTATION_STATUS", path + ".implementation_status",
                                 "unknown implementation status"))
        if row.get("acceptance_status") not in constants.ACCEPTANCE_STATUSES:
            errors.append(_error("ACCEPTANCE_STATUS", path + ".acceptance_status",
                                 "unknown acceptance status"))
        entrypoints = row.get("entrypoints")
        if not isinstance(entrypoints, list) or not entrypoints \
                or not all(_text(item) for item in entrypoints):
            errors.append(_error("ENTRYPOINTS", path + ".entrypoints",
                                 "must list at least one entrypoint"))
        for key in ("existing_evidence", "test_refs", "case_refs", "missing"):
            if not isinstance(row.get(key), list):
                errors.append(_error("ARRAY", path + "." + key, "must be an array"))
        if row.get("acceptance_status") in ("accepted_real", "accepted_external"):
            if row.get("missing"):
                errors.append(_error("ACCEPTED_WITH_MISSING", path + ".missing",
                                     "an accepted scenario cannot retain missing conditions"))
            if not row.get("case_refs"):
                errors.append(_error("ACCEPTED_WITHOUT_CASE", path + ".case_refs",
                                     "an accepted scenario needs a case reference"))
        contract_ref = row.get("eval_contract_ref")
        if contract_ref is not None and not _text(contract_ref):
            errors.append(_error("CONTRACT_REF", path + ".eval_contract_ref",
                                 "must be null or a path string"))
        if row.get("input_class") is not None and row.get("input_class") not in (
                "synthetic", "real_authorized", "demo"):
            errors.append(_error("INPUT_CLASS", path + ".input_class",
                                 "unknown input class"))
        if row.get("target_maturity") is not None \
                and row.get("target_maturity") not in constants.MATURITY_LEVELS:
            errors.append(_error("MATURITY", path + ".target_maturity",
                                 "unknown maturity level"))
        roles = row.get("suite_roles")
        if roles is not None:
            if not isinstance(roles, dict) or not all(
                    isinstance(value, bool) for value in roles.values()):
                errors.append(_error("SUITE_ROLES", path + ".suite_roles",
                                     "must map role names to booleans"))
        case_refs = row.get("case_refs") or []
        _unique([str(item) for item in case_refs], path + ".case_refs", errors)
    _unique(ids, "scenarios.scenario_id", errors)
    return errors


def validate_suite_catalog(doc: Dict[str, Any],
                           case_ids: Optional[set] = None) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if doc.get("schema") != constants.SUITE_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % constants.SUITE_SCHEMA)]
    errors.extend(_catalog_meta(doc, "catalog"))
    rows = doc.get("suites")
    if not isinstance(rows, list) or not rows:
        return [_error("SUITES", "suites", "must be a non-empty array")]
    ids = []
    for index, row in enumerate(rows):
        path = "suites[%d]" % index
        if not isinstance(row, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        suite_id = str(row.get("suite_id") or "")
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,40}", suite_id):
            errors.append(_error("SUITE_ID", path + ".suite_id", "invalid suite id"))
            continue
        ids.append(suite_id)
        kind = row.get("kind")
        if kind not in constants.SUITE_KINDS:
            errors.append(_error("SUITE_KIND", path + ".kind", "unknown suite kind"))
        status = row.get("status")
        if status not in ("ready", "planned", "partial"):
            errors.append(_error("SUITE_STATUS", path + ".status",
                                 "must be ready, planned or partial"))
        cases = row.get("case_ids")
        if not isinstance(cases, list):
            errors.append(_error("CASE_IDS", path + ".case_ids", "must be an array"))
            continue
        _unique([str(item) for item in cases], path + ".case_ids", errors)
        if status == "ready" and not cases:
            errors.append(_error("READY_WITHOUT_CASE", path + ".case_ids",
                                 "a ready suite needs at least one case"))
        planned = row.get("planned_case_count")
        if not isinstance(planned, int) or isinstance(planned, bool) or planned < 0:
            errors.append(_error("PLANNED_COUNT", path + ".planned_case_count",
                                 "planned_case_count must be a non-negative integer"))
        elif planned != len(cases):
            errors.append(_error("PLANNED_COUNT_MISMATCH", path + ".planned_case_count",
                                 "planned_case_count %d does not match %d case_ids"
                                 % (planned, len(cases))))
        if case_ids is not None:
            for case_id in cases:
                if str(case_id) not in case_ids:
                    errors.append(_error("SUITE_UNKNOWN_CASE", path + ".case_ids",
                                         "%r is not a built case" % (case_id,)))
        if not _text(row.get("purpose")):
            errors.append(_error("PURPOSE", path + ".purpose", "must be non-empty"))
    _unique(ids, "suites.suite_id", errors)
    return errors


def validate_checks(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if doc.get("schema") != constants.CHECKS_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % constants.CHECKS_SCHEMA)]
    rows = doc.get("checks")
    if not isinstance(rows, list) or not rows:
        return [_error("CHECKS", "checks", "must be a non-empty array")]
    ids = []
    for index, row in enumerate(rows):
        path = "checks[%d]" % index
        if not isinstance(row, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        check_id = str(row.get("check_id") or "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,60}", check_id):
            errors.append(_error("CHECK_ID", path + ".check_id", "invalid check id"))
            continue
        ids.append(check_id)
        check_type = row.get("type")
        if check_type not in CHECK_TYPES:
            errors.append(_error("CHECK_TYPE", path + ".type",
                                 "unknown check type %r" % (check_type,)))
            continue
        for field in CHECK_TYPES[check_type]:
            if field not in row:
                errors.append(_error("CHECK_FIELD", path + "." + field,
                                     "%s needs %s" % (check_type, field)))
        if "path" in row and (not isinstance(row["path"], str) or Path(row["path"]).is_absolute()
                              or ".." in Path(row["path"]).parts):
            errors.append(_error("CHECK_PATH", path + ".path",
                                 "must be a relative path inside the workspace"))
        if "corpus_path" in row and (not isinstance(row["corpus_path"], str)
                                     or Path(row["corpus_path"]).is_absolute()
                                     or ".." in Path(row["corpus_path"]).parts):
            errors.append(_error("CHECK_PATH", path + ".corpus_path",
                                 "must be a relative path inside the workspace"))
        if "required_fields" in row and (
                not isinstance(row["required_fields"], list)
                or not row["required_fields"]
                or not all(isinstance(item, str) and item.strip()
                           for item in row["required_fields"])):
            errors.append(_error("CHECK_FIELDS", path + ".required_fields",
                                 "must be a non-empty string array"))
        if "severity" in row and row["severity"] not in ("P0", "P1", "P2"):
            errors.append(_error("SEVERITY", path + ".severity", "must be P0, P1 or P2"))
        category = row.get("failure_category")
        if category is not None and category not in constants.FAILURE_CATEGORIES:
            errors.append(_error("FAILURE_CATEGORY", path + ".failure_category",
                                 "unregistered category"))
        if check_type in ("json_pointer_equals", "json_number_close",
                          "json_pointer_exists", "json_array_min_items"):
            pointer = row.get("pointer")
            if not isinstance(pointer, str) or not pointer.startswith("/"):
                errors.append(_error("JSON_POINTER", path + ".pointer",
                                     "must be a JSON pointer starting with /"))
        if check_type == "json_number_close":
            tolerance = row.get("tolerance")
            if not isinstance(tolerance, (int, float)) or isinstance(tolerance, bool) \
                    or tolerance < 0:
                errors.append(_error("TOLERANCE", path + ".tolerance",
                                     "must be a non-negative number"))
        for key in ("values", "entries", "allowed_prefixes"):
            if key in row and (not isinstance(row[key], list) or not row[key]):
                errors.append(_error("LIST", path + "." + key,
                                     "must be a non-empty array"))
        if "minimum" in row and (not isinstance(row["minimum"], int)
                                 or isinstance(row["minimum"], bool)
                                 or row["minimum"] < 0):
            errors.append(_error("MINIMUM", path + ".minimum",
                                 "must be a non-negative integer"))
        if "maximum" in row and (not isinstance(row["maximum"], int)
                                 or isinstance(row["maximum"], bool)
                                 or row["maximum"] < 0):
            errors.append(_error("MAXIMUM", path + ".maximum",
                                 "must be a non-negative integer"))
    _unique(ids, "checks.check_id", errors)
    return errors


def validate_rubric(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if doc.get("schema") != constants.RUBRIC_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % constants.RUBRIC_SCHEMA)]
    product = doc.get("product")
    if product not in constants.PRODUCTS and product != constants.FAMILY:
        errors.append(_error("PRODUCT", "product", "unknown product"))
    for key in ("rubric_id", "version"):
        if not _text(doc.get(key)):
            errors.append(_error("TEXT", key, "must be non-empty"))
    dimensions = doc.get("dimensions")
    if not isinstance(dimensions, list) or not dimensions:
        return errors + [_error("DIMENSIONS", "dimensions", "must be a non-empty array")]
    total = 0
    ids = []
    for index, row in enumerate(dimensions):
        path = "dimensions[%d]" % index
        if not isinstance(row, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        dimension_id = str(row.get("dimension_id") or "")
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", dimension_id):
            errors.append(_error("DIMENSION_ID", path + ".dimension_id", "invalid id"))
            continue
        ids.append(dimension_id)
        weight = row.get("weight")
        if not isinstance(weight, int) or isinstance(weight, bool) or weight < 0:
            errors.append(_error("WEIGHT", path + ".weight", "must be a non-negative integer"))
        else:
            total += weight
        if not _text(row.get("name")):
            errors.append(_error("NAME", path + ".name", "must be non-empty"))
        if not isinstance(row.get("criteria"), list) or not row["criteria"]:
            errors.append(_error("CRITERIA", path + ".criteria",
                                 "must be a non-empty array"))
        applies_to = row.get("applies_to")
        if applies_to is not None and not isinstance(applies_to, list):
            errors.append(_error("APPLIES_TO", path + ".applies_to", "must be an array"))
    _unique(ids, "dimensions.dimension_id", errors)
    if dimensions and total != 100:
        errors.append(_error("WEIGHT_SUM", "dimensions",
                             "weights must sum to 100 (got %d)" % total))
    policy = doc.get("judge_policy")
    if not isinstance(policy, dict):
        errors.append(_error("JUDGE_POLICY", "judge_policy", "must be an object"))
    else:
        for key in ("blind", "evidence_required", "calibration_required"):
            if not isinstance(policy.get(key), bool):
                errors.append(_error("JUDGE_POLICY", "judge_policy." + key,
                                     "must be a boolean"))
    return errors


def _resolve_inside(base: Path, relative: str) -> Optional[Path]:
    if not isinstance(relative, str) or not relative.strip():
        return None
    candidate = (base / relative).resolve()
    try:
        candidate.relative_to(base.resolve())
    except ValueError:
        return None
    return candidate


def validate_case(case_dir: Path, doc: Dict[str, Any],
                  scenarios: Optional[Dict[str, Dict[str, Any]]] = None,
                  capabilities: Optional[Dict[str, Dict[str, Any]]] = None
                  ) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if doc.get("schema") != constants.CASE_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % constants.CASE_SCHEMA)]
    case_id = str(doc.get("case_id") or "")
    if not CASE_RE.fullmatch(case_id):
        errors.append(_error("CASE_ID", "case_id", "must match X-Sxx-CASE-..."))
    scenario_id = str(doc.get("scenario_id") or "")
    product = str(doc.get("product") or "")
    if product not in constants.PRODUCTS and product != constants.FAMILY:
        errors.append(_error("PRODUCT", "product", "unknown product"))
    elif not case_id.startswith(_product_prefix(product) + "-S"):
        errors.append(_error("CASE_PRODUCT", "case_id",
                             "does not match product %s" % product))
    if case_id and scenario_id and not case_id.startswith(scenario_id + "-CASE-"):
        errors.append(_error("CASE_SCENARIO", "case_id",
                             "must start with %s-CASE-" % scenario_id))
    if doc.get("variant") not in constants.CASE_VARIANTS:
        errors.append(_error("VARIANT", "variant", "unknown case variant"))
    if doc.get("visibility") not in ("public", "private"):
        errors.append(_error("VISIBILITY", "visibility", "must be public or private"))
    if doc.get("input_class") not in ("synthetic", "public_corpus", "private_case", "real_authorized", "demo"):
        errors.append(_error("INPUT_CLASS", "input_class", "unknown input class"))
    if doc.get("target_maturity") not in constants.MATURITY_LEVELS:
        errors.append(_error("MATURITY", "target_maturity", "unknown maturity level"))
    prompt_family = doc.get("prompt_family")
    reuse_reason = doc.get("reuse_reason")
    if bool(prompt_family) != bool(reuse_reason):
        errors.append(_error("PROMPT_FAMILY_PAIR", "prompt_family",
                             "prompt_family and reuse_reason must be declared together"))
    for key in ("prompt_family", "reuse_reason"):
        if doc.get(key) is not None and (not isinstance(doc.get(key), str)
                                         or not doc.get(key).strip()):
            errors.append(_error("PROMPT_FAMILY", key, "must be a non-empty string"))
    scenario = (scenarios or {}).get(scenario_id)
    if scenarios is not None:
        if scenario is None:
            errors.append(_error("UNKNOWN_SCENARIO", "scenario_id",
                                 "%r is not in the scenario catalog" % scenario_id))
        else:
            if scenario.get("product") != product:
                errors.append(_error("SCENARIO_PRODUCT", "scenario_id",
                                     "scenario belongs to %s" % scenario.get("product")))
            if doc.get("input_class") and scenario.get("input_class") \
                    and doc["input_class"] != scenario["input_class"]:
                # A scenario can carry several case variants with different input
                # classes (synthetic, public corpus, real authorized). The case
                # value overrides the scenario default; it is not a contradiction.
                pass
            if doc.get("target_maturity") and scenario.get("target_maturity"):
                if _maturity_index(doc["target_maturity"]) > _maturity_index(
                        scenario["target_maturity"]):
                    errors.append(_error("MATURITY_ABOVE_SCENARIO", "target_maturity",
                                         "case target is above the scenario target"))

    def require_file(key: str) -> Optional[Path]:
        relative = doc.get(key)
        path = _resolve_inside(case_dir, relative) if isinstance(relative, str) else None
        if path is None:
            errors.append(_error("REF", key, "must be a relative path inside the case"))
            return None
        if not path.is_file():
            errors.append(_error("REF_MISSING", key, "%s does not exist" % relative))
            return None
        return path

    prompt = require_file("user_prompt_ref")
    if prompt is not None and not prompt.read_text(encoding="utf-8").strip():
        errors.append(_error("PROMPT_EMPTY", "user_prompt_ref", "prompt is empty"))
    contract_path = require_file("task_contract_ref")
    if contract_path is not None:
        try:
            contract = load(contract_path)
            contract_errors = model.validate_document(contract, "task")
            if contract_errors:
                errors.append(_error("TASK_CONTRACT", "task_contract_ref",
                                     contract_errors[0].get("message", "invalid")))
            if contract.get("product") != product:
                errors.append(_error("TASK_CONTRACT_PRODUCT", "task_contract_ref",
                                     "contract product is %r" % contract.get("product")))
        except ValueError as exc:
            errors.append(_error("TASK_CONTRACT", "task_contract_ref", str(exc)))
    checks_path = require_file("checks_ref")
    if checks_path is not None:
        try:
            for item in validate_checks(load(checks_path)):
                errors.append(_error("CHECKS." + item["code"],
                                     "checks_ref." + item["path"], item["message"]))
        except ValueError as exc:
            errors.append(_error("CHECKS", "checks_ref", str(exc)))
    rubric_ref = doc.get("rubric_ref")
    rubric_path = None
    if isinstance(rubric_ref, str):
        benchmark_root = case_dir.parents[1] if len(case_dir.parents) > 1 else case_dir
        candidate = (benchmark_root / rubric_ref).resolve()
        try:
            candidate.relative_to(benchmark_root.resolve())
            rubric_path = candidate
        except ValueError:
            rubric_path = None
    if rubric_path is None or not rubric_path.is_file():
        errors.append(_error("REF", "rubric_ref",
                             "must be a path inside the benchmarks directory"))
    else:
        try:
            rubric = load(rubric_path)
            for item in validate_rubric(rubric):
                errors.append(_error("RUBRIC." + item["code"],
                                     "rubric_ref." + item["path"], item["message"]))
            if rubric.get("product") != product:
                errors.append(_error("RUBRIC_PRODUCT", "rubric_ref",
                                     "rubric belongs to %s" % rubric.get("product")))
        except ValueError as exc:
            errors.append(_error("RUBRIC", "rubric_ref", str(exc)))
    inputs = doc.get("inputs")
    if not isinstance(inputs, list) or not inputs:
        errors.append(_error("INPUTS", "inputs", "must be a non-empty array"))
        inputs = []
    for index, relative in enumerate(inputs):
        path = _resolve_inside(case_dir, relative)
        if path is None or not path.is_file():
            errors.append(_error("INPUT_MISSING", "inputs[%d]" % index,
                                 "%r does not exist" % (relative,)))
    hidden = doc.get("hidden_refs") or []
    if not isinstance(hidden, list):
        errors.append(_error("HIDDEN_REFS", "hidden_refs", "must be an array"))
        hidden = []
    overlap = set(str(item) for item in inputs) & set(str(item) for item in hidden)
    if overlap:
        errors.append(_error("HIDDEN_OVERLAP", "hidden_refs",
                             "hidden files cannot also be copied as inputs: %s"
                             % ", ".join(sorted(overlap))))
    for index, relative in enumerate(hidden):
        path = _resolve_inside(case_dir, relative)
        if path is None or not path.is_file():
            errors.append(_error("HIDDEN_MISSING", "hidden_refs[%d]" % index,
                                 "%r does not exist" % (relative,)))
    return errors


def _maturity_index(level: str) -> int:
    try:
        return constants.MATURITY_LEVELS.index(level)
    except ValueError:
        return -1


def load_catalog(root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(root) if root else default_root()
    capabilities_doc = load(root / "registry" / "capabilities.json")
    family_path = root / "registry" / "family-capabilities.json"
    family_capabilities_doc = load(family_path) if family_path.is_file() else None
    scenarios_doc = load(root / "registry" / "scenarios.json")
    suites_doc = load(root / "registry" / "suites.json")
    capabilities = {
        str(row.get("capability_id")): row
        for row in (capabilities_doc.get("capabilities") or [])
        + ((family_capabilities_doc or {}).get("capabilities") or [])
        if isinstance(row, dict)
    }
    scenarios = {
        str(row.get("scenario_id")): row
        for row in scenarios_doc.get("scenarios") or []
        if isinstance(row, dict)
    }
    return {
        "root": root,
        "capabilities_doc": capabilities_doc,
        "family_capabilities_doc": family_capabilities_doc,
        "scenarios_doc": scenarios_doc,
        "suites_doc": suites_doc,
        "capabilities": capabilities,
        "scenarios": scenarios,
        "suites": {str(row.get("suite_id")): row
                   for row in suites_doc.get("suites") or []
                   if isinstance(row, dict)},
    }


def list_cases(root: Optional[Path] = None) -> List[Path]:
    root = Path(root) if root else default_root()
    cases_dir = root / "cases"
    if not cases_dir.is_dir():
        return []
    return sorted(path for path in cases_dir.iterdir()
                  if path.is_dir() and (path / "case.json").is_file())


def load_case(root: Optional[Path] = None, case_id: str = "") -> Dict[str, Any]:
    root = Path(root) if root else default_root()
    case_dir = root / "cases" / case_id
    doc = load(case_dir / "case.json")
    if doc.get("case_id") != case_id:
        raise ValueError("%s/case.json declares %r" % (case_dir, doc.get("case_id")))
    return {"case_dir": case_dir, "doc": doc}


def iter_scenario_contracts(root: Optional[Path] = None) -> List[Path]:
    root = Path(root) if root else default_root()
    paths: List[Path] = []
    for product in constants.PRODUCTS + (constants.FAMILY,):
        directory = root / product / "scenarios"
        if directory.is_dir():
            paths.extend(sorted(directory.glob("*.json")))
    return paths


def coverage(root: Optional[Path] = None) -> Dict[str, Any]:
    data = load_catalog(root)
    root = data["root"]
    cases = list_cases(root)
    case_docs = [load(path / "case.json") for path in cases]
    scenario_rows = list(data["scenarios"].values())
    capability_rows = list(data["capabilities"].values())
    suites = list(data["suites"].values())
    by_product = {}
    products = list(constants.PRODUCTS)
    if any(row.get("product") == constants.FAMILY
           for row in capability_rows + scenario_rows):
        products.append(constants.FAMILY)
    for product in products:
        product_caps = [row for row in capability_rows if row.get("product") == product]
        product_scenarios = [row for row in scenario_rows if row.get("product") == product]
        product_cases = [row for row in case_docs if row.get("product") == product]
        by_product[product] = {
            "capabilities": len(product_caps),
            "scenarios": len(product_scenarios),
            "cases": len(product_cases),
            "scenarios_with_case": len({row.get("scenario_id") for row in product_cases}),
            "capabilities_with_scenario": sum(bool(row.get("scenario_ids"))
                                              for row in product_caps),
            "flagship_cases": sum(1 for row in product_cases
                                  if row.get("suite_roles", {}).get("flagship") is True),
        }
    contract_paths = iter_scenario_contracts(root)
    contract_ids = []
    for path in contract_paths:
        try:
            contract_ids.append(load(path).get("scenario_id"))
        except ValueError:
            contract_ids.append(None)
    case_ids = {row.get("case_id") for row in case_docs}
    missing = {
        "capabilities_without_scenario": sorted(
            row.get("capability_id") for row in capability_rows if not row.get("scenario_ids")),
        "scenarios_without_case": sorted(
            row.get("scenario_id") for row in scenario_rows if not row.get("case_refs")),
        "scenarios_without_contract": sorted(
            row.get("scenario_id") for row in scenario_rows
            if row.get("scenario_id") not in contract_ids),
        "products_without_flagship_case": sorted(
            product for product in constants.PRODUCTS
            if by_product.get(product, {}).get("flagship_cases", 0) == 0),
    }
    return {
        "schema": "ovo.eval-registry-coverage/1",
        "root": str(root),
        "totals": {
            "capabilities": len(capability_rows),
            "scenarios": len(scenario_rows),
            "cases": len(case_docs),
            "scenario_contracts": len(contract_paths),
            "suites": len(suites),
        },
        "by_product": by_product,
        "suites": {row.get("suite_id"): {
            "kind": row.get("kind"),
            "status": row.get("status"),
            "cases": len(row.get("case_ids") or []),
            "missing_cases": sorted(set(row.get("case_ids") or []) - case_ids),
        } for row in suites},
        "missing": missing,
        "boundary": "覆盖计数不是能力证明：有场景、有用例不等于在真实宿主中通过。",
    }


def validate_all(root: Optional[Path] = None,
                 private_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(root) if root else default_root()
    errors: List[Dict[str, str]] = []
    private_count = 0
    try:
        data = load_catalog(root)
    except ValueError as exc:
        return {"schema": "ovo.eval-validation/1", "ok": False,
                "errors": [_error("REGISTRY", "root", str(exc))],
                "root": str(root)}
    errors.extend(validate_capability_catalog(data["capabilities_doc"]))
    if data.get("family_capabilities_doc"):
        errors.extend(validate_capability_catalog(data["family_capabilities_doc"]))
    errors.extend(validate_scenario_catalog(data["scenarios_doc"], data["capabilities"]))

    product_by_scenario = {key: row.get("product")
                           for key, row in data["scenarios"].items()}
    case_ids = set()
    for case_dir in list_cases(root):
        doc = load(case_dir / "case.json")
        case_ids.add(doc.get("case_id"))
        for item in validate_case(case_dir, doc, data["scenarios"], data["capabilities"]):
            errors.append(_error("CASE." + item["code"],
                                 "%s/%s" % (doc.get("case_id"), item["path"]),
                                 item["message"]))
    if private_root is not None:
        private_root = Path(private_root)
        for case_dir in list_cases(private_root):
            doc = load(case_dir / "case.json")
            case_ids.add(doc.get("case_id"))
            private_count += 1
            for item in validate_case(case_dir, doc, data["scenarios"],
                                      data["capabilities"]):
                errors.append(_error("PRIVATE_CASE." + item["code"],
                                     "%s/%s" % (doc.get("case_id"), item["path"]),
                                     item["message"]))

    for path in iter_scenario_contracts(root):
        try:
            contract = load(path)
        except ValueError as exc:
            errors.append(_error("SCENARIO_CONTRACT", str(path), str(exc)))
            continue
        for item in model.validate_document(contract):
            errors.append(_error("SCENARIO_CONTRACT." + item["code"],
                                 "%s:%s" % (path.name, item["path"]), item["message"]))
        scenario_id = contract.get("scenario_id")
        scenario = data["scenarios"].get(scenario_id)
        if scenario is None:
            errors.append(_error("SCENARIO_CONTRACT", str(path),
                                 "%r is not in the scenario catalog" % scenario_id))
            continue
        if scenario.get("eval_contract_ref") != str(
                path.relative_to(root)).replace("\\", "/"):
            errors.append(_error("CONTRACT_REF", str(path),
                                 "scenario catalog eval_contract_ref does not point here"))
        if set(contract.get("case_refs") or []) - set(scenario.get("case_refs") or []):
            errors.append(_error("CONTRACT_CASES", str(path),
                                 "contract case_refs are not indexed by the scenario catalog: %s"
                                 % ", ".join(sorted(set(contract.get("case_refs") or [])
                                                    - set(scenario.get("case_refs") or [])))))
        for case_id in contract.get("case_refs") or []:
            if case_id not in case_ids:
                errors.append(_error("UNKNOWN_CASE", str(path),
                                     "%r is not a built case" % case_id))
        for capability_id in contract.get("capability_ids") or []:
            entry = data["capabilities"].get(capability_id)
            if entry is None or entry.get("product") != contract.get("product"):
                errors.append(_error("UNKNOWN_CAPABILITY", str(path),
                                     "%r is not a capability of %s"
                                     % (capability_id, contract.get("product"))))

    errors.extend(validate_suite_catalog(data["suites_doc"], case_ids))
    return {
        "schema": "ovo.eval-validation/1",
        "ok": not errors,
        "root": str(root),
        "counts": {
            "capabilities": len(data["capabilities"]),
            "scenarios": len(data["scenarios"]),
            "cases": len(case_ids),
            "private_cases": private_count,
            "suites": len(data["suites"]),
        },
        "errors": errors,
        "boundary": "结构校验通过不等于评测通过；它只说明资产可以被调度。私有集只读校验，不进入公开仓库。",
    }


def products_in_catalog(root: Optional[Path] = None) -> Dict[str, int]:
    data = load_catalog(root)
    result = {product: 0 for product in constants.PRODUCTS}
    for row in data["capabilities"].values():
        product = row.get("product")
        if product in result:
            result[product] += 1
    return result


__all__ = [
    "CHECK_TYPES", "load", "default_root", "tree_digest", "load_catalog",
    "list_cases", "load_case", "iter_scenario_contracts", "coverage",
    "validate_all", "validate_capability_catalog", "validate_scenario_catalog",
    "validate_suite_catalog", "validate_case", "validate_checks",
    "validate_rubric", "products_in_catalog",
]
