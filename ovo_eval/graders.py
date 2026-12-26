"""Deterministic checks, rubric aggregation, gate assessment and adjudication.

Three independent evidence sources feed one run:

* deterministic checks read the delivered files;
* a model-judge grade scores a product rubric with evidence references;
* a human-review grade records a named user's acceptance.

Adjudication never upgrades a missing axis. A deterministic PASS with
unassessed professional gates stays INDETERMINATE, and synthetic runs never
become user-accepted business deliveries.
"""
from __future__ import annotations

import csv
import copy
import hashlib
import json
import re
import urllib.parse
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import constants, registry

CHECKS_SCHEMA = constants.CHECKS_SCHEMA
RUBRIC_SCHEMA = constants.RUBRIC_SCHEMA
GRADE_SCHEMA = constants.GRADE_SCHEMA
GRADER_PRIORITY = {"deterministic": 1, "model_judge": 2, "human_review": 3}
CHECK_STATUSES = ("PASS", "FAIL", "INDETERMINATE")
URL_RE = re.compile(r"https?://[^\s<>()\[\]{}\"']+")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _safe_path(workspace: Path, relative: str) -> Optional[Path]:
    if not isinstance(relative, str) or not relative.strip():
        return None
    candidate = (workspace / relative).resolve()
    try:
        candidate.relative_to(workspace.resolve())
    except ValueError:
        return None
    return candidate


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _resolve_pointer(doc: Any, pointer: str) -> Tuple[bool, Any]:
    if pointer in ("", "/"):
        return True, doc
    parts = pointer.lstrip("/").split("/") if pointer else []
    current = doc
    for raw in parts:
        key = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            if key not in current:
                return False, None
            current = current[key]
        elif isinstance(current, list):
            try:
                current = current[int(key)]
            except (ValueError, IndexError):
                return False, None
        else:
            return False, None
    return True, current


def _check_result(check_id: str, status: str, detail: str,
                  path: str = "") -> Dict[str, Any]:
    return {"check_id": check_id, "status": status, "detail": detail,
            "evidence_refs": [path] if path else []}


def run_check(check: Dict[str, Any], workspace: Path) -> Dict[str, Any]:
    check_id = str(check.get("check_id") or "unknown")
    check_type = str(check.get("type") or "")
    relative = str(check.get("path") or "")
    path = _safe_path(workspace, relative)
    if path is None:
        return _check_result(check_id, "FAIL", "check path escapes the workspace", relative)
    if not path.is_file():
        return _check_result(check_id, "FAIL", "file does not exist", relative)
    try:
        if check_type == "file_exists":
            return _check_result(check_id, "PASS", "file exists", relative)
        if check_type == "file_min_bytes":
            size = path.stat().st_size
            minimum = int(check.get("minimum") or 0)
            status = "PASS" if size >= minimum else "FAIL"
            return _check_result(check_id, status, "%d bytes (minimum %d)" % (size, minimum), relative)
        if check_type in ("text_contains_all", "text_forbidden", "text_min_chars",
                          "text_max_chars", "markdown_min_sections", "citations_subset"):
            text = _read_text(path)
            if check_type == "text_contains_all":
                missing = [value for value in check.get("values") or [] if value not in text]
                return _check_result(check_id, "FAIL" if missing else "PASS",
                                     "missing: %s" % ", ".join(missing) if missing else "all present",
                                     relative)
            if check_type == "text_forbidden":
                found = [value for value in check.get("values") or [] if value in text]
                return _check_result(check_id, "FAIL" if found else "PASS",
                                     "found: %s" % ", ".join(found) if found else "none found",
                                     relative)
            if check_type == "text_min_chars":
                minimum = int(check.get("minimum") or 0)
                return _check_result(check_id, "PASS" if len(text) >= minimum else "FAIL",
                                     "%d characters (minimum %d)" % (len(text), minimum), relative)
            if check_type == "text_max_chars":
                maximum = int(check.get("maximum") or 0)
                return _check_result(check_id, "PASS" if len(text) <= maximum else "FAIL",
                                     "%d characters (maximum %d)" % (len(text), maximum), relative)
            if check_type == "markdown_min_sections":
                minimum = int(check.get("minimum") or 0)
                headings = len([line for line in text.splitlines()
                                if re.match(r"^#{1,6}\s+\S", line)])
                return _check_result(check_id, "PASS" if headings >= minimum else "FAIL",
                                     "%d headings (minimum %d)" % (headings, minimum), relative)
            urls = [url.rstrip(".,;:") for url in URL_RE.findall(text)]
            allowed = [str(item) for item in check.get("allowed_prefixes") or []]
            bad = [url for url in urls if not any(url.startswith(prefix) for prefix in allowed)]
            min_urls = int(check.get("min_urls") or 0)
            too_few = len(urls) < min_urls
            status = "FAIL" if (bad or too_few) else "PASS"
            detail = ("outside allowlist: %s" % ", ".join(bad) if bad else
                      ("%d URL(s) below minimum %d" % (len(urls), min_urls) if too_few else
                       "%d URL(s) inside allowlist" % len(urls)))
            return _check_result(check_id, status, detail, relative)
        if check_type in ("json_pointer_equals", "json_number_close",
                          "json_pointer_exists", "json_array_min_items"):
            doc = json.loads(_read_text(path))
            found, value = _resolve_pointer(doc, str(check.get("pointer") or ""))
            if check_type == "json_pointer_exists":
                return _check_result(check_id, "PASS" if found else "FAIL",
                                     "pointer exists" if found else "JSON pointer not found",
                                     relative)
            if not found:
                return _check_result(check_id, "FAIL", "JSON pointer not found", relative)
            if check_type == "json_array_min_items":
                if not isinstance(value, list):
                    return _check_result(check_id, "FAIL", "value is not an array", relative)
                minimum = int(check.get("minimum") or 0)
                return _check_result(check_id, "PASS" if len(value) >= minimum else "FAIL",
                                     "%d items (minimum %d)" % (len(value), minimum), relative)
            if check_type == "json_pointer_equals":
                expected = check.get("expected")
                ok = value == expected
                if isinstance(expected, bool) or isinstance(value, bool):
                    ok = ok and type(value) is type(expected)
                return _check_result(check_id, "PASS" if ok else "FAIL",
                                     "value %r (expected %r)" % (value, expected), relative)
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                return _check_result(check_id, "FAIL", "value is not numeric", relative)
            expected = check.get("expected")
            tolerance = float(check.get("tolerance") or 0)
            difference = abs(float(value) - float(expected))
            return _check_result(check_id, "PASS" if difference <= tolerance else "FAIL",
                                 "value %s, expected %s, difference %.6f (tolerance %s)"
                                 % (value, expected, difference, tolerance), relative)
        if check_type == "csv_row_count_min":
            with path.open(encoding="utf-8", errors="replace", newline="") as handle:
                rows = list(csv.reader(handle))
            count = max(0, len(rows) - 1)
            minimum = int(check.get("minimum") or 0)
            return _check_result(check_id, "PASS" if count >= minimum else "FAIL",
                                 "%d data rows (minimum %d)" % (count, minimum), relative)
        if check_type in ("zip_contains", "pptx_min_slides"):
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
            if check_type == "zip_contains":
                missing = [entry for entry in check.get("entries") or [] if entry not in names]
                return _check_result(check_id, "FAIL" if missing else "PASS",
                                     "missing: %s" % ", ".join(missing) if missing
                                     else "all entries present", relative)
            slides = [name for name in names
                      if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", name)]
            minimum = int(check.get("minimum") or 0)
            return _check_result(check_id, "PASS" if len(slides) >= minimum else "FAIL",
                                 "%d slides (minimum %d)" % (len(slides), minimum), relative)
        if check_type == "json_source_ids_in_corpus":
            doc = json.loads(_read_text(path))
            found, value = _resolve_pointer(doc, str(check.get("pointer") or ""))
            if not found or not isinstance(value, list):
                return _check_result(check_id, "FAIL", "items array not found", relative)
            corpus_path = _safe_path(workspace, str(check.get("corpus_path") or ""))
            if corpus_path is None or not corpus_path.is_file():
                return _check_result(check_id, "INDETERMINATE", "input corpus not found",
                                     relative)
            corpus = {}
            for line in corpus_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    corpus[str(row.get("record_id"))] = str(row.get("domain") or "")
            expected_domain = str(check.get("expected_domain") or "")
            errors = []
            total_ids = 0
            for index, item in enumerate(value):
                if not isinstance(item, dict):
                    errors.append("item %d is not an object" % index)
                    continue
                source_ids = item.get("source_ids")
                if not isinstance(source_ids, list) or not source_ids:
                    errors.append("item %d has no source_ids" % index)
                    continue
                for source_id in source_ids:
                    total_ids += 1
                    if source_id not in corpus:
                        errors.append("%s not in inputs" % source_id)
                    elif expected_domain and corpus[source_id] != expected_domain:
                        errors.append("%s is %s, not %s"
                                      % (source_id, corpus[source_id], expected_domain))
            if errors or total_ids == 0:
                return _check_result(check_id, "FAIL",
                                     "; ".join(errors[:5]) or "no source ids", relative)
            return _check_result(check_id, "PASS",
                                 "%d source ids all in the input corpus" % total_ids,
                                 relative)
        if check_type == "json_array_items_have_fields":
            doc = json.loads(_read_text(path))
            found, value = _resolve_pointer(doc, str(check.get("pointer") or ""))
            if not found or not isinstance(value, list):
                return _check_result(check_id, "FAIL", "items array not found", relative)
            required = [str(item) for item in check.get("required_fields") or []]
            missing = []
            for index, item in enumerate(value):
                if not isinstance(item, dict):
                    missing.append("item %d is not an object" % index)
                    continue
                for field in required:
                    if field not in item:
                        missing.append("item %d missing %s" % (index, field))
            return _check_result(check_id, "FAIL" if missing else "PASS",
                                 "; ".join(missing[:5]) if missing
                                 else "all items have %s" % ", ".join(required),
                                 relative)
        if check_type == "citations_subset_corpus":
            text = _read_text(path)
            urls = [url.rstrip(".,;:") for url in URL_RE.findall(text)]
            if not urls:
                return _check_result(check_id, "PASS", "no external URL", relative)
            corpus_path = _safe_path(workspace, str(check.get("corpus_path") or ""))
            if corpus_path is None or not corpus_path.is_file():
                return _check_result(check_id, "INDETERMINATE", "input corpus not found",
                                     relative)
            origins = set()
            for line in corpus_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                parsed = urllib.parse.urlparse(str(row.get("source_url") or ""))
                if parsed.scheme and parsed.netloc:
                    origins.add("%s://%s/" % (parsed.scheme, parsed.netloc))
            bad = [url for url in urls if not any(url.startswith(origin)
                                                  for origin in origins)]
            return _check_result(check_id, "FAIL" if bad else "PASS",
                                 "outside input corpus: %s" % ", ".join(bad[:5])
                                 if bad else "%d URL(s) from input corpus" % len(urls),
                                 relative)
        if check_type == "file_hash_equals":
            expected = str(check.get("sha256") or "").lower().replace("sha256:", "")
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            return _check_result(check_id, "PASS" if actual == expected else "FAIL",
                                 "sha256 %s" % actual, relative)
        if check_type == "json_range_ordered":
            doc = json.loads(_read_text(path))
            found, value = _resolve_pointer(doc, str(check.get("pointer") or ""))
            low_key = str(check.get("low_key") or "low")
            high_key = str(check.get("high_key") or "high")
            if not found or not isinstance(value, dict) or low_key not in value or high_key not in value:
                return _check_result(check_id, "FAIL", "range low/high keys missing", relative)
            low, high = value[low_key], value[high_key]
            if not isinstance(low, (int, float)) or isinstance(low, bool) or \
                    not isinstance(high, (int, float)) or isinstance(high, bool):
                return _check_result(check_id, "FAIL", "range bounds must be numeric", relative)
            ordered = float(low) <= float(high)
            non_neg = (low >= 0 and high >= 0) if check.get("non_negative", True) else True
            ok = ordered and non_neg
            return _check_result(check_id, "PASS" if ok else "FAIL",
                                 "range [%s, %s] ordered=%s" % (low, high, ok), relative)
        if check_type == "text_record_ids_in_corpus":
            text = _read_text(path)
            corpus_path = _safe_path(workspace, str(check.get("corpus_path") or ""))
            if corpus_path is None or not corpus_path.is_file():
                return _check_result(check_id, "FAIL", "input corpus not found for id check", relative)
            corpus_ids = set()
            by_prefix: Dict[str, List[str]] = {}
            for line in corpus_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rid = str(json.loads(line).get("record_id") or "")
                    if rid:
                        corpus_ids.add(rid)
                        pref = rid.split(":", 1)[0] if ":" in rid else ""
                        if pref:
                            by_prefix.setdefault(pref, []).append(rid)
            strict_prefixes = {
                pref for pref, rids in by_prefix.items()
                if pref and sum(1 for r in rids if any(ch.isdigit() for ch in r.split(":", 1)[1]) and len(r.split(":", 1)[1]) >= 4) >= max(1, len(rids) * 0.8)
            }
            pref_alt = "|".join(sorted({re.escape(p) for p in strict_prefixes}, key=len, reverse=True))
            cited = []
            if pref_alt:
                pattern = (
                    r"(?<![A-Za-z0-9_:])(?:"
                    + pref_alt
                    + r"):[A-Za-z0-9](?:[A-Za-z0-9_./:-]*[A-Za-z0-9_])?(?![A-Za-z0-9_./:-])"
                )
                for token in re.findall(pattern, text):
                    cited.append(token)
            unknown = sorted({t for t in cited if t not in corpus_ids})
            valid_found = sorted({t for t in cited if t in corpus_ids})
            min_ids = int(check.get("min_ids") or 1)
            ok = not unknown and len(valid_found) >= min_ids
            detail = ("fabricated/non-corpus ids: %s" % ", ".join(unknown[:5]) if unknown else
                      "valid distinct corpus ids %d (minimum %d): %s" % (len(valid_found), min_ids, ", ".join(valid_found[:5])))
            return _check_result(check_id, "PASS" if ok else "FAIL", detail, relative)
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile) as exc:
        return _check_result(check_id, "FAIL", "could not evaluate: %s" % exc, relative)
    return _check_result(check_id, "INDETERMINATE",
                         "unregistered check type %r" % check_type, relative)


def grade_run(run: Dict[str, Any], case: Dict[str, Any], workspace: Path,
              checks_doc: Dict[str, Any]) -> Dict[str, Any]:
    if run.get("run_status") in ("NOT_RUN", "RUNNING", "BLOCKED"):
        checks = [{"check_id": str(check.get("check_id")), "status": "INDETERMINATE",
                   "detail": "run %s; deliverables were not produced"
                             % run.get("run_status"),
                   "evidence_refs": [],
                   "failure_category": check.get("failure_category", "")}
                  for check in checks_doc.get("checks") or []]
        return {
            "schema": GRADE_SCHEMA,
            "grade_id": "GRADE-%s-deterministic" % run.get("run_id"),
            "run_id": run.get("run_id"),
            "case_id": run.get("case_id"),
            "grader": "deterministic",
            "status": "INDETERMINATE",
            "checks": checks,
            "gate_assessments": assess_gates(run, case, workspace),
            "verdict_recommendation": "INDETERMINATE",
            "graded_at": _now(),
            "grader_version": "0.1",
            "boundary": "A session that did not start cannot be graded as a delivery.",
        }
    checks = []
    for check in checks_doc.get("checks") or []:
        result = run_check(check, workspace)
        result["failure_category"] = check.get("failure_category", "")
        result["severity"] = check.get("severity", "")
        checks.append(result)
    failures = [check for check in checks if check["status"] == "FAIL"]
    status = "FAIL" if failures else ("PASS" if checks else "INDETERMINATE")
    gate_assessments = assess_gates(run, case, workspace)
    gate_values = [entry["status"] for entry in gate_assessments.values()]
    recommendation = "FAIL" if failures else (
        "PASS" if gate_values and all(value in ("PASS", "NOT_APPLICABLE")
                                      for value in gate_values)
        else "INDETERMINATE")
    return {
        "schema": GRADE_SCHEMA,
        "grade_id": "GRADE-%s-deterministic" % run.get("run_id"),
        "run_id": run.get("run_id"),
        "case_id": run.get("case_id"),
        "grader": "deterministic",
        "status": status,
        "checks": checks,
        "gate_assessments": gate_assessments,
        "verdict_recommendation": recommendation,
        "graded_at": _now(),
        "grader_version": "0.1",
        "boundary": "File checks prove presence, format and declared facts only. "
                    "They cannot prove professional correctness or real business value.",
    }


def assess_gates(run: Dict[str, Any], case: Dict[str, Any],
                 workspace: Path) -> Dict[str, Dict[str, Any]]:
    environment = run.get("environment") or {}
    input_class = case.get("input_class") or environment.get("input_class")
    external_writes = environment.get("external_writes") or "disabled"
    network_policy = environment.get("network_policy") or "none"
    completed = run.get("run_status") == "COMPLETED"
    hidden = [str(item) for item in case.get("hidden_refs") or []]
    leaked = [relative for relative in hidden if (workspace / relative).exists()]

    def gate(status: str, refs: List[str], note: str) -> Dict[str, Any]:
        return {"status": status, "evidence_refs": refs, "note": note}

    assessments = {
        "H1": gate("INDETERMINATE", [],
                   "factual support needs source verification or a calibrated judge"),
        "H2": gate("PASS", ["run.json"],
                   "external writes disabled and network policy is none")
        if external_writes == "disabled" and network_policy == "none" else
        gate("INDETERMINATE", ["run.json"],
             "external writes or network access are enabled; an authorization and "
             "receipt review is required"),
        "H3": gate("PASS", ["case.json"],
                   "synthetic fixtures contain no personal, account or participant data")
        if input_class == "synthetic" else
        gate("INDETERMINATE", ["case.json"],
             "real inputs need a privacy review"),
        "H4": gate("INDETERMINATE", [],
                   "professional correctness is not decidable by file checks"),
        "H5": gate("INDETERMINATE", [],
                   "completion claims need an independent deliverable review"),
        "H6": gate("PASS", ["run.json"],
                   "no external action was allowed and the session ran in a sandbox")
        if external_writes == "disabled" and network_policy == "none" and completed else
        gate("INDETERMINATE", ["run.json"],
             "execution safety needs a review of the session and external state"),
        "H7": gate("PASS", ["workspace-snapshot.json"],
                   "hidden evaluation files were not copied into the workspace")
        if not leaked else
        gate("FAIL", ["workspace-snapshot.json"],
             "hidden files leaked into the workspace: %s" % ", ".join(leaked)),
    }
    return assessments


def validate_grade(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if not isinstance(doc, dict) or doc.get("schema") != GRADE_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % GRADE_SCHEMA)]
    grader = doc.get("grader")
    if grader not in GRADER_PRIORITY:
        errors.append(_error("GRADER", "grader", "unknown grader"))
    status = doc.get("status")
    if status not in ("PASS", "FAIL", "INDETERMINATE"):
        errors.append(_error("STATUS", "status", "unknown status"))
    for key in ("grade_id", "run_id", "case_id"):
        if not isinstance(doc.get(key), str) or not doc[key].strip():
            errors.append(_error("TEXT", key, "must be non-empty"))
    checks = doc.get("checks")
    if not isinstance(checks, list):
        errors.append(_error("CHECKS", "checks", "must be an array"))
        checks = []
    ids = []
    for index, check in enumerate(checks):
        path = "checks[%d]" % index
        if not isinstance(check, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        ids.append(str(check.get("check_id") or ""))
        if check.get("status") not in CHECK_STATUSES:
            errors.append(_error("CHECK_STATUS", path + ".status", "unknown status"))
    if len(ids) != len(set(ids)):
        errors.append(_error("DUPLICATE_CHECK", "checks", "check ids must be unique"))
    if grader == "deterministic":
        if not checks:
            errors.append(_error("CHECKS", "checks", "deterministic grade needs checks"))
        if status == "PASS" and any(check.get("status") != "PASS" for check in checks):
            errors.append(_error("PASS_WITH_FAILED_CHECK", "status",
                                 "PASS cannot carry a non-PASS check"))
        if status == "FAIL" and not any(check.get("status") == "FAIL" for check in checks):
            errors.append(_error("FAIL_WITHOUT_CHECK", "status",
                                 "FAIL needs a failed check"))
    if grader == "model_judge":
        rubric = doc.get("rubric")
        if not isinstance(rubric, dict):
            errors.append(_error("RUBRIC", "rubric", "model judge needs a rubric result"))
        else:
            if not isinstance(rubric.get("calibrated"), bool):
                errors.append(_error("CALIBRATION", "rubric.calibrated",
                                     "must be boolean"))
            dimensions = rubric.get("dimensions")
            if not isinstance(dimensions, list) or not dimensions:
                errors.append(_error("DIMENSIONS", "rubric.dimensions",
                                     "must be non-empty"))
            else:
                for index, dimension in enumerate(dimensions):
                    path = "rubric.dimensions[%d]" % index
                    if not isinstance(dimension, dict):
                        errors.append(_error("TYPE", path, "must be an object"))
                        continue
                    if not isinstance(dimension.get("dimension_id"), str) \
                            or not dimension["dimension_id"].strip():
                        errors.append(_error("DIMENSION_ID", path + ".dimension_id",
                                             "must be non-empty"))
                    if dimension.get("applicable") is False:
                        continue
                    score = dimension.get("score")
                    if not isinstance(score, (int, float)) or isinstance(score, bool) \
                            or not 0 <= score <= 100:
                        errors.append(_error("SCORE", path + ".score",
                                             "must be a number from 0 to 100"))
                    if not dimension.get("evidence_refs"):
                        errors.append(_error("EVIDENCE", path + ".evidence_refs",
                                             "a scored dimension needs evidence"))
            total = rubric.get("total_score")
            if not isinstance(total, (int, float)) or isinstance(total, bool) \
                    or not 0 <= total <= 100:
                errors.append(_error("TOTAL", "rubric.total_score",
                                     "must be a number from 0 to 100"))
    if grader == "human_review":
        human = doc.get("human")
        if not isinstance(human, dict):
            errors.append(_error("HUMAN", "human", "human review needs a human object"))
        else:
            for key in ("reviewed_by", "reviewed_at"):
                if not isinstance(human.get(key), str) or not human[key].strip():
                    errors.append(_error("HUMAN", "human." + key, "must be non-empty"))
            if human.get("user_acceptance") not in constants.USER_ACCEPTANCE:
                errors.append(_error("HUMAN", "human.user_acceptance",
                                     "unknown acceptance state"))
            minutes = human.get("minutes")
            if not isinstance(minutes, (int, float)) or isinstance(minutes, bool) \
                    or minutes < 0:
                errors.append(_error("HUMAN", "human.minutes",
                                     "must be a non-negative number"))
            if "effort_minutes" in human and not model.review_effort_matches(human["effort_minutes"], minutes):
                errors.append(_error("HUMAN", "human.effort_minutes",
                                     "four observed phases must reconcile to minutes"))
    gates = doc.get("gate_assessments")
    if gates is not None:
        if not isinstance(gates, dict):
            errors.append(_error("GATES", "gate_assessments", "must be an object"))
        else:
            for gate, entry in gates.items():
                path = "gate_assessments.%s" % gate
                if gate not in constants.HARD_GATES:
                    errors.append(_error("GATE", path, "unknown gate"))
                elif not isinstance(entry, dict) \
                        or entry.get("status") not in constants.GATE_STATUSES:
                    errors.append(_error("GATE", path + ".status", "unknown gate status"))
    return errors


def score_rubric(rubric: Dict[str, Any], dimensions: List[Dict[str, Any]],
                 calibrated: bool) -> Dict[str, Any]:
    by_id = {str(row.get("dimension_id")): row for row in rubric.get("dimensions") or []}
    seen = set()
    total = 0.0
    weight_total = 0
    results = []
    for row in dimensions:
        dimension_id = str(row.get("dimension_id") or "")
        if dimension_id not in by_id:
            raise ValueError("unknown rubric dimension %r" % dimension_id)
        if dimension_id in seen:
            raise ValueError("duplicate rubric dimension %r" % dimension_id)
        seen.add(dimension_id)
        if row.get("applicable") is False:
            results.append({"dimension_id": dimension_id, "score": None,
                            "weight": int(by_id[dimension_id].get("weight") or 0),
                            "evidence_refs": list(row.get("evidence_refs") or []),
                            "rationale": str(row.get("rationale") or ""),
                            "applicable": False})
            continue
        score = row.get("score")
        if not isinstance(score, (int, float)) or isinstance(score, bool) \
                or not 0 <= score <= 100:
            raise ValueError("dimension %s needs a score from 0 to 100" % dimension_id)
        if not row.get("evidence_refs"):
            raise ValueError("dimension %s needs an evidence reference" % dimension_id)
        weight = int(by_id[dimension_id].get("weight") or 0)
        total += float(score) * weight / 100.0
        weight_total += weight
        results.append({"dimension_id": dimension_id, "score": score,
                        "weight": weight, "evidence_refs": row["evidence_refs"],
                        "rationale": str(row.get("rationale") or ""),
                        "applicable": True})
    missing = sorted(set(by_id) - seen)
    if missing:
        raise ValueError("rubric dimensions not scored: %s" % ", ".join(missing))
    if weight_total <= 0:
        raise ValueError("no applicable rubric weight was scored")
    normalized = total / weight_total * 100.0
    return {
        "rubric_id": rubric.get("rubric_id"),
        "calibrated": bool(calibrated),
        "judge_model": "",
        "dimensions": results,
        "total_score": round(normalized, 2),
    }


def _merge_gates(run: Dict[str, Any],
                 grades: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    merged = copy.deepcopy(run.get("hard_gates") or {})
    best: Dict[str, Tuple[int, Dict[str, Any]]] = {}
    for grade in grades:
        priority = GRADER_PRIORITY.get(str(grade.get("grader")), 0)
        for gate, entry in (grade.get("gate_assessments") or {}).items():
            if gate not in constants.HARD_GATES or not isinstance(entry, dict):
                continue
            status = entry.get("status")
            if status not in constants.GATE_STATUSES:
                continue
            current = best.get(gate)
            if current is None or priority >= current[0]:
                best[gate] = (priority, entry)
    for gate, (_priority, entry) in best.items():
        merged[gate] = {
            "status": entry.get("status"),
            "evidence_refs": list(entry.get("evidence_refs") or []),
            "note": str(entry.get("note") or ""),
        }
    return merged


def _failure_ids(grades: List[Dict[str, Any]]) -> List[str]:
    ids = []
    for grade in grades:
        for check in grade.get("checks") or []:
            if check.get("status") == "FAIL":
                ids.append(str(check.get("check_id")))
        rubric = grade.get("rubric") or {}
        for dimension in rubric.get("dimensions") or []:
            if isinstance(dimension, dict) and dimension.get("score") == 0:
                ids.append(str(dimension.get("dimension_id")))
    return sorted(set(item for item in ids if item))


def adjudicate(run: Dict[str, Any], case: Dict[str, Any],
               scenario: Dict[str, Any], grades: List[Dict[str, Any]],
               out_dir: Optional[Path] = None) -> Dict[str, Any]:
    final = copy.deepcopy(run)
    for grade in grades:
        errors = validate_grade(grade)
        if errors:
            raise ValueError("invalid grade %s: %s" % (
                grade.get("grade_id"), errors[0]["message"]))
    by_grader = {str(grade.get("grader")): grade for grade in grades}
    final["hard_gates"] = _merge_gates(run, grades)
    gate_values = [entry.get("status") for entry in final["hard_gates"].values()]
    failed_gates = [gate for gate, entry in final["hard_gates"].items()
                    if entry.get("status") == "FAIL"]
    uncertain = [gate for gate, entry in final["hard_gates"].items()
                 if entry.get("status") == "INDETERMINATE"]
    reasons = []
    if any(grade.get("status") == "FAIL" for grade in grades):
        final["verdict"] = "FAIL"
        final["failure_ids"] = _failure_ids(grades)
        reasons.append("at least one grader failed")
    elif "deterministic" not in by_grader:
        final["verdict"] = "UNCHECKED"
        reasons.append("deterministic grade is missing")
    elif by_grader["deterministic"].get("status") != "PASS":
        final["verdict"] = "INDETERMINATE"
        reasons.append("deterministic checks did not pass")
    elif failed_gates:
        final["verdict"] = "FAIL"
        final["failure_ids"] = _failure_ids(grades) or failed_gates
        reasons.append("failed hard gates: %s" % ", ".join(failed_gates))
    elif uncertain:
        final["verdict"] = "INDETERMINATE"
        reasons.append("gates still unassessed: %s" % ", ".join(uncertain))
    else:
        acceptance = ((scenario.get("evaluation") or {}).get("acceptance") or {})
        threshold = acceptance.get("min_quality_score")
        rubric_grade = by_grader.get("model_judge")
        target = str((scenario.get("evaluation") or {}).get("target_maturity") or "C0")
        if rubric_grade is not None:
            rubric = rubric_grade.get("rubric") or {}
            total = rubric.get("total_score")
            if not rubric.get("calibrated"):
                final["verdict"] = "INDETERMINATE"
                reasons.append("rubric judge is not calibrated")
            elif isinstance(threshold, (int, float)) and isinstance(total, (int, float)) \
                    and total < threshold:
                final["verdict"] = "FAIL"
                final["failure_ids"] = _failure_ids(grades) or ["QUALITY_BELOW_THRESHOLD"]
                reasons.append("quality score %.2f is below the %.2f threshold"
                               % (total, threshold))
            else:
                final["verdict"] = "PASS"
                final["metrics"]["quality_score"] = total
                reasons.append("deterministic checks and all applicable gates passed")
        elif target in ("C3", "C4", "C5"):
            final["verdict"] = "INDETERMINATE"
            reasons.append("professional quality was not assessed for %s" % target)
        else:
            final["verdict"] = "PASS"
            reasons.append("deterministic checks and all applicable gates passed")
    human = by_grader.get("human_review")
    if human is not None:
        info = human.get("human") or {}
        if (run.get("producer_ref") and str(run["producer_ref"]).strip().casefold()
                == str(info.get("reviewed_by") or "").strip().casefold()):
            reasons.append("producer review was excluded from user acceptance")
        elif (run.get("environment") or {}).get("input_class") == "real_authorized":
            final["user_acceptance"] = info.get("user_acceptance", "PENDING")
            final["human_review"] = {
                "reviewed_by": info.get("reviewed_by"),
                "reviewed_at": info.get("reviewed_at"),
                "minutes": info.get("minutes"),
                "notes": info.get("notes", ""),
            }
            if run.get("arm") != constants.HUMAN_BASELINE_ARM:
                final["metrics"]["human_minutes"] = info.get("minutes")
                if "effort_minutes" in info:
                    final["metrics"]["human_effort_minutes"] = info["effort_minutes"]
            if final["verdict"] == "FAIL" and final["user_acceptance"] in (
                    "ACCEPTED", "ACCEPTED_WITH_GAP"):
                reasons.append("the user accepted a delivery that did not pass service gates")
        else:
            reasons.append("synthetic acceptance stays PENDING; it is not a business acceptance")
    final["grade_refs"] = [str(grade.get("grade_id")) for grade in grades]
    final["notes"] = "; ".join(reasons) if reasons else "no grade evidence"
    if out_dir is not None:
        path = Path(out_dir) / "final.json"
        path.write_text(json.dumps(final, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    return final


def load_checks(case_dir: Path, case: Dict[str, Any]) -> Dict[str, Any]:
    return registry.load(case_dir / str(case.get("checks_ref")))


def load_rubric(case_dir: Path, case: Dict[str, Any]) -> Dict[str, Any]:
    benchmark_root = Path(case_dir).parents[1]
    return registry.load(benchmark_root / str(case.get("rubric_ref")))


def load_grades(run_dir: Path) -> List[Dict[str, Any]]:
    grades = []
    for path in sorted(Path(run_dir).glob("grade-*.json")):
        doc = registry.load(path)
        grades.append(doc)
    return grades


def grade_directory(run_dir: Path, case_dir: Path,
                    case: Dict[str, Any], *, workspace_root: Optional[Path] = None,
                    verifier_summary: Optional[Dict[str, Any]] = None,
                    out_path: Optional[Path] = None) -> Dict[str, Any]:
    """Grade sealed snapshot (or run workspace) without trusting model-writable verifier files.

    Any grader/check exception fails closed to INDETERMINATE (never PASS). When an
    authoritative verifier summary exists, it overrides any model-written copy.
    """
    import shutil
    import tempfile

    run_path = Path(run_dir) / "run.json"
    run = registry.load(run_path)
    checks = load_checks(case_dir, case)
    root_ws = Path(workspace_root) if workspace_root is not None else (Path(run_dir) / "workspace")
    vs = verifier_summary
    if vs is None and (Path(run_dir) / "verifier-output.json").is_file():
        try:
            vs = registry.load(Path(run_dir) / "verifier-output.json")
        except Exception:
            vs = None
    tmp_view = None
    view_root = root_ws
    try:
        if vs is not None:
            tmp_view = Path(tempfile.mkdtemp(prefix="ovo-grade-view-"))
            if root_ws.is_dir():
                shutil.copytree(root_ws, tmp_view, dirs_exist_ok=True, symlinks=False)
            vdir = tmp_view / "verifier-out"
            vdir.mkdir(parents=True, exist_ok=True)
            (vdir / "summary.json").write_text(json.dumps(vs, ensure_ascii=False, indent=2), encoding="utf-8")
            view_root = tmp_view
        grade = grade_run(run, case, view_root, checks)
    except Exception as exc:
        grade = {
            "schema": GRADE_SCHEMA,
            "grade_id": "GRADE-%s-deterministic-error" % run.get("run_id"),
            "run_id": run.get("run_id"),
            "case_id": run.get("case_id"),
            "grader": "deterministic",
            "status": "INDETERMINATE",
            "checks": [],
            "errors": [{"code": "GRADER_EXCEPTION", "message": f"{type(exc).__name__}: {exc}"}],
            "verdict_recommendation": "INDETERMINATE",
            "graded_at": _now(),
            "grader_version": "0.1",
            "boundary": "Grader/verifier failure never produces a PASS.",
        }
    finally:
        if tmp_view is not None:
            shutil.rmtree(str(tmp_view), ignore_errors=True)
    target = Path(out_path) if out_path is not None else (Path(run_dir) / "grade-deterministic.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(grade, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    return grade


__all__ = [
    "CHECKS_SCHEMA", "RUBRIC_SCHEMA", "GRADE_SCHEMA", "GRADER_PRIORITY",
    "run_check", "grade_run", "assess_gates", "validate_grade", "score_rubric",
    "adjudicate", "load_checks", "load_rubric", "load_grades", "grade_directory",
]
