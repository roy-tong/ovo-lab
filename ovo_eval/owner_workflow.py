"""Owner workflow evaluation: real owner tasks, product versus baseline.

The synthetic suite answers "can the capability run". This layer answers the
question a product owner actually asks: for a real task, did the product arm
deliver an accepted low-touch result, and did it beat the general-agent
baseline on matched runs?

One ``ovo.owner-workflow/1`` document carries one task, per-arm version
bindings and workspaces, input hashes, both arm outcomes, human edits and
acceptance. Validation resolves the authorization record, re-hashes every
deliverable and evidence file, and keeps hard gates independent from user
acceptance. The report labels its result ``owner_attested``: a named record
proves which owner authorized the task, not that a third party independently
verified the business outcome.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import constants, metrics

SCHEMA = "ovo.owner-workflow/1"
REPORT_SCHEMA = "ovo.owner-workflow-report/1"
AUTHORIZATION_SCHEMA = "ovo.owner-authorization/1"
ARMS = ("host_only", "host_plus_ovo")
RUN_STATUSES = ("NOT_RUN", "COMPLETED", "TIMEOUT", "ERROR", "BLOCKED")
VERDICTS = ("PASS", "FAIL", "UNCHECKED", "INDETERMINATE", "EXPIRED")
WORKFLOW_STATUSES = ("draft", "ready", "completed")
ACCEPTANCE_STATUSES = ("pending", "accepted", "accepted_with_gap", "rejected")
AUTHORIZATION_SCOPES = ("read_only", "research", "external_write")
EXTERNAL_WRITES = ("disabled", "read_only", "authorized")
NETWORK_POLICIES = ("none", "read_only", "authorized")
GATE_STATUSES = ("PASS", "FAIL", "UNCHECKED", "INDETERMINATE", "NOT_APPLICABLE")
EVIDENCE_STATUSES = ("CURRENT", "EXPIRED", "MISSING", "UNVERIFIED")
WORKFLOW_RE = re.compile(r"^OW-[A-Za-z0-9._:-]{3,80}$")
SHA_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
AUTH_ID_RE = re.compile(r"^AUTH-[A-Za-z0-9._:-]{3,80}$")
ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
BOUNDARY = (
    "Owner workflow 只比较同一任务、宿主、模型和版本绑定下的两臂；"
    "草稿与未验收运行不产生 EADR。授权引用只有在记录存在、范围覆盖输入且未过期时才计为"
    "real_authorized；用户接受不等于 Hard Gates 通过，结果只到 owner_attested。"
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


def _moment(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment.astimezone(timezone.utc)


def _bases(document: Dict[str, Any], extra: Optional[Iterable[Any]] = None) -> List[Path]:
    rows: List[Path] = []
    source = document.get("_source_dir")
    if source:
        rows.append(Path(str(source)))
    rows.append(Path.cwd())
    rows.append(ROOT)
    rows.append(FAMILY)
    for item in extra or ():
        rows.append(Path(item))
    seen = set()
    unique = []
    for row in rows:
        key = str(row.resolve()) if row.exists() else str(row)
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique


def _resolve(value: Any, bases: Iterable[Path]) -> Optional[Path]:
    path = Path(str(value or "")).expanduser()
    if path.is_absolute():
        return path
    for base in bases:
        candidate = base / path
        if candidate.exists():
            return candidate
    first = next(iter(bases), None)
    return (first / path) if first is not None and str(value or "").strip() else None


def _file_state(value: Any, expected: str, bases: Iterable[Path]) -> Dict[str, Any]:
    path = _resolve(value, bases)
    if path is None or not path.is_file():
        return {"status": "missing", "path": str(path or ""),
                "reason": "file does not exist"}
    digest = _sha256_file(path)
    if not str(expected or "").strip():
        return {"status": "unhashed", "path": str(path), "sha256": digest,
                "reason": "no expected hash"}
    if not SHA_RE.match(str(expected)):
        return {"status": "unhashed", "path": str(path), "sha256": digest,
                "reason": "expected hash is not sha256"}
    if digest != str(expected):
        return {"status": "mismatch", "path": str(path), "sha256": digest,
                "expected": str(expected), "reason": "sha256 mismatch"}
    return {"status": "verified", "path": str(path), "sha256": digest}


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


def _authorization_record(document: Dict[str, Any], bases: Iterable[Path]) -> Dict[str, Any]:
    """Resolve and validate one owner authorization record.

    A non-empty string is not authorization. The record must name the owner,
    cover this product, task and every input hash, and be unexpired/unrevoked.
    An optional HMAC signature upgrades the strength; without one the record is
    still owner-attested, never independently verified.
    """
    inline = document.get("authorization")
    reference = document.get("authorization_ref")
    record: Optional[Dict[str, Any]] = None
    source = ""
    errors: List[Dict[str, str]] = []
    if isinstance(inline, dict):
        record = inline
        source = "inline"
    elif _nonempty(reference):
        path = _resolve(reference, bases)
        if path is None or not path.is_file():
            errors.append(_error("AUTH_RECORD", "authorization_ref",
                                 "authorization record does not resolve"))
        else:
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(_error("AUTH_RECORD", "authorization_ref",
                                     "authorization record is unreadable: %s" % exc))
                loaded = None
            if isinstance(loaded, dict):
                record = loaded
                source = str(path)
            else:
                errors.append(_error("AUTH_RECORD", "authorization_ref",
                                     "authorization record must be one JSON object"))
    if record is None:
        return {"valid": False, "record": None, "source": source, "strength": "none",
                "errors": errors or [_error("AUTH_RECORD", "authorization_ref",
                                            "no authorization record supplied")]}

    if record.get("schema") != AUTHORIZATION_SCHEMA:
        errors.append(_error("AUTH_SCHEMA", "authorization.schema",
                             "must be %s" % AUTHORIZATION_SCHEMA))
    if not AUTH_ID_RE.match(str(record.get("authorization_id") or "")):
        errors.append(_error("AUTH_ID", "authorization.authorization_id",
                             "must match AUTH-..."))
    if not _nonempty(record.get("authorized_by")):
        errors.append(_error("AUTH_OWNER", "authorization.authorized_by",
                             "must name the authorizing owner"))
    if record.get("scope") not in AUTHORIZATION_SCOPES:
        errors.append(_error("AUTH_SCOPE", "authorization.scope", "unknown scope"))
    issued = _moment(record.get("authorized_at"))
    expires = _moment(record.get("expires_at"))
    if issued is None:
        errors.append(_error("AUTH_ISSUED", "authorization.authorized_at",
                             "must be an ISO-8601 instant with a timezone"))
    if expires is None:
        errors.append(_error("AUTH_EXPIRES", "authorization.expires_at",
                             "must be an ISO-8601 instant with a timezone"))
    now = datetime.now(timezone.utc)
    if expires is not None and expires <= now:
        errors.append(_error("AUTH_EXPIRED", "authorization.expires_at",
                             "authorization has expired"))
    revoked = _moment(record.get("revoked_at"))
    if str(record.get("revoked_at") or "").strip() and revoked is None:
        errors.append(_error("AUTH_REVOKED", "authorization.revoked_at",
                             "must be an ISO-8601 instant when present"))
    if revoked is not None and revoked <= now:
        errors.append(_error("AUTH_REVOKED", "authorization.revoked_at",
                             "authorization was revoked"))

    products = record.get("products")
    if not isinstance(products, list) or not products \
            or not all(isinstance(item, str) for item in products):
        errors.append(_error("AUTH_PRODUCTS", "authorization.products",
                             "must list at least one product"))
    elif "*" not in products and document.get("product") not in products:
        errors.append(_error("AUTH_PRODUCT_SCOPE", "authorization.products",
                             "does not cover %s" % document.get("product")))

    tasks = record.get("task_refs")
    if not isinstance(tasks, list) or not tasks \
            or not all(isinstance(item, str) for item in tasks):
        errors.append(_error("AUTH_TASKS", "authorization.task_refs",
                             "must list at least one workflow id"))
    elif "*" not in tasks and document.get("workflow_id") not in tasks:
        errors.append(_error("AUTH_TASK_SCOPE", "authorization.task_refs",
                             "does not cover %s" % document.get("workflow_id")))

    input_hashes = {str(item.get("sha256") or "")
                    for item in (document.get("task") or {}).get("input_refs") or []
                    if isinstance(item, dict)}
    covered = record.get("input_sha256")
    if not isinstance(covered, list) or not all(isinstance(item, str) for item in covered):
        errors.append(_error("AUTH_INPUTS", "authorization.input_sha256",
                             "must list input hashes"))
    elif not input_hashes.issubset(set(covered)):
        errors.append(_error("AUTH_INPUT_SCOPE", "authorization.input_sha256",
                             "does not cover every task input"))
    if record.get("scope") == "external_write":
        actions = record.get("allowed_actions")
        if not isinstance(actions, list) or not actions:
            errors.append(_error("AUTH_ACTIONS", "authorization.allowed_actions",
                                 "external_write needs allowed_actions"))

    strength = "owner_attested"
    signature = str(record.get("signature") or "")
    if signature:
        secret = str(os.environ.get("OVO_AUTHORIZATION_SECRET") or "")
        if not secret:
            errors.append(_error("AUTH_SIGNATURE", "authorization.signature",
                                 "signature present but OVO_AUTHORIZATION_SECRET is unset"))
        else:
            payload = {key: value for key, value in record.items() if key != "signature"}
            expected = "hmac-sha256:" + hmac.new(
                secret.encode("utf-8"),
                json.dumps(payload, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":")).encode("utf-8"),
                hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, signature):
                errors.append(_error("AUTH_SIGNATURE", "authorization.signature",
                                     "signature mismatch"))
            else:
                strength = "signed_owner_attested"
    return {"valid": not errors, "record": record, "source": source,
            "strength": strength, "errors": errors}


def _environment(document: Dict[str, Any], arm: Dict[str, Any]) -> Dict[str, str]:
    base = document.get("environment") if isinstance(document.get("environment"), dict) else {}
    override = arm.get("environment") if isinstance(arm.get("environment"), dict) else {}
    merged = {
        "external_writes": str(override.get("external_writes")
                               or base.get("external_writes") or "disabled"),
        "network_policy": str(override.get("network_policy")
                              or base.get("network_policy") or "none"),
        "workspace_ref": str(override.get("workspace_ref")
                             or base.get("workspace_ref") or ""),
    }
    return merged


def _arm_binding(document: Dict[str, Any], arm: str, entry: Dict[str, Any]) -> Dict[str, str]:
    global_binding = document.get("version_binding") \
        if isinstance(document.get("version_binding"), dict) else {}
    local = entry.get("version_binding") if isinstance(entry.get("version_binding"), dict) else {}
    binding = {key: str(local.get(key) or global_binding.get(key) or "")
               for key in ("product_version", "product_commit", "host",
                           "host_version", "model")}
    if arm == "host_only" and not str(local.get("product_version") or "").strip():
        binding["product_version"] = "baseline"
        if not str(local.get("product_commit") or "").strip():
            binding["product_commit"] = "baseline"
    return binding


def _verify_evidence(entry: Dict[str, Any], bases: Iterable[Path]) -> Dict[str, Any]:
    deliverable = entry.get("deliverable") if isinstance(entry.get("deliverable"), dict) else {}
    states = [_file_state(deliverable.get("path"), str(deliverable.get("sha256") or ""),
                          bases)]
    refs = entry.get("evidence_refs") if isinstance(entry.get("evidence_refs"), list) else []
    evidence_states = []
    for ref in refs:
        state = _file_state(ref, "", bases)
        if state.get("status") == "unhashed":
            state = {**state, "status": "present"}
        evidence_states.append({"ref": ref, **state})
    missing = [row for row in [states[0], *evidence_states]
               if row.get("status") == "missing"]
    bad_hash = [row for row in states if row.get("status") == "mismatch"]
    unhashed = [row for row in states if row.get("status") == "unhashed"]
    if missing:
        status = "MISSING"
    elif bad_hash:
        status = "UNVERIFIED"
    elif unhashed:
        status = "UNVERIFIED"
    else:
        status = "CURRENT"
    return {"status": status, "deliverable": states[0],
            "evidence": evidence_states, "missing": missing,
            "hash_mismatch": bad_hash}


def _validate_gates(name: str, arm: Dict[str, Any], bases: Iterable[Path]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    gates = arm.get("hard_gates")
    if gates is None:
        return errors
    path = "arms.%s.hard_gates" % name
    if not isinstance(gates, dict):
        return [_error("GATES", path, "must be an object")]
    for gate, entry in gates.items():
        if gate not in constants.HARD_GATES:
            errors.append(_error("GATE_UNKNOWN", path + "." + str(gate),
                                 "unknown hard gate"))
            continue
        if not isinstance(entry, dict):
            errors.append(_error("GATE", path + "." + str(gate), "must be an object"))
            continue
        status = entry.get("status")
        if status not in GATE_STATUSES:
            errors.append(_error("GATE_STATUS", path + "." + str(gate) + ".status",
                                 "unknown gate status"))
            continue
        refs = entry.get("evidence_refs") or []
        if status == "PASS":
            if not isinstance(refs, list) or not refs:
                errors.append(_error("GATE_EVIDENCE", path + "." + str(gate),
                                     "PASS needs at least one evidence ref"))
            else:
                for ref in refs:
                    state = _file_state(ref, "", bases)
                    if state["status"] == "missing":
                        errors.append(_error("GATE_EVIDENCE", path + "." + str(gate),
                                             "evidence does not exist: %s" % ref))
        if status == "FAIL" and not _nonempty(entry.get("note")):
            errors.append(_error("GATE_NOTE", path + "." + str(gate),
                                 "FAIL needs a note"))
    return errors


def _validate_arm(name: str, arm: Dict[str, Any], budget: float,
                  document: Dict[str, Any], bases: Iterable[Path],
                  authorization: Dict[str, Any]) -> List[Dict[str, str]]:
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

    local_binding = arm.get("version_binding")
    if local_binding is not None:
        if not isinstance(local_binding, dict):
            errors.append(_error("BINDING", path + ".version_binding",
                                 "must be an object"))
        else:
            for key in ("product_version", "product_commit", "host",
                        "host_version", "model"):
                if not _nonempty(local_binding.get(key)):
                    errors.append(_error("BINDING", path + ".version_binding." + key,
                                         "must be non-empty when supplied"))
            commit = str(local_binding.get("product_commit") or "")
            if commit and commit not in ("unknown", "baseline") \
                    and not COMMIT_RE.match(commit):
                errors.append(_error("COMMIT", path + ".version_binding.product_commit",
                                     "must be a commit hash, unknown or baseline"))

    environment = arm.get("environment")
    if environment is not None:
        if not isinstance(environment, dict):
            errors.append(_error("ENVIRONMENT", path + ".environment",
                                 "must be an object"))
        else:
            if environment.get("external_writes") not in (None, *EXTERNAL_WRITES):
                errors.append(_error("ENV_WRITES", path + ".environment.external_writes",
                                     "unknown external_writes"))
            if environment.get("network_policy") not in (None, *NETWORK_POLICIES):
                errors.append(_error("ENV_NETWORK", path + ".environment.network_policy",
                                     "unknown network_policy"))
            if not _nonempty(environment.get("workspace_ref")):
                errors.append(_error("ENV_WORKSPACE", path + ".environment.workspace_ref",
                                     "must name the arm workspace"))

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
        elif isinstance(deliverable, dict):
            state = _file_state(deliverable.get("path"), deliverable.get("sha256"), bases)
            if state["status"] == "missing":
                errors.append(_error("DELIVERABLE_MISSING", path + ".deliverable",
                                     "deliverable does not exist"))
            elif state["status"] == "mismatch":
                errors.append(_error("DELIVERABLE_HASH", path + ".deliverable",
                                     "deliverable sha256 does not match the file"))
            elif state["status"] == "unhashed":
                errors.append(_error("DELIVERABLE_HASH", path + ".deliverable",
                                     "deliverable hash is not verifiable"))
        if not refs:
            errors.append(_error("REFS", path + ".evidence_refs",
                                 "a started run needs evidence"))
        else:
            for ref in refs:
                state = _file_state(ref, "", bases)
                if state["status"] == "missing":
                    errors.append(_error("EVIDENCE_MISSING", path + ".evidence_refs",
                                         "evidence does not exist: %s" % ref))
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
    errors.extend(_validate_gates(name, arm, bases))
    return errors


def validate(document: Dict[str, Any],
             bases: Optional[Iterable[Any]] = None) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    roots = _bases(document, bases)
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
            continue
        state = _file_state(item.get("path"), item.get("sha256"), roots)
        if state["status"] == "missing":
            errors.append(_error("INPUT_MISSING", path, "input does not exist"))
        elif state["status"] == "mismatch":
            errors.append(_error("INPUT_HASH", path, "input sha256 does not match"))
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
        if commit and commit not in ("unknown", "baseline") \
                and not COMMIT_RE.match(commit):
            errors.append(_error("COMMIT", "version_binding.product_commit",
                                 "must be a 7-40 character lowercase commit hash"))

    environment = document.get("environment")
    if environment is not None:
        if not isinstance(environment, dict):
            errors.append(_error("ENVIRONMENT", "environment", "must be an object"))
        else:
            if environment.get("external_writes") not in (None, *EXTERNAL_WRITES):
                errors.append(_error("ENV_WRITES", "environment.external_writes",
                                     "unknown external_writes"))
            if environment.get("network_policy") not in (None, *NETWORK_POLICIES):
                errors.append(_error("ENV_NETWORK", "environment.network_policy",
                                     "unknown network_policy"))

    authorization = document.get("authorization_ref")
    if not isinstance(authorization, str):
        errors.append(_error("AUTH", "authorization_ref", "must be a string"))
    auth = _authorization_record(document, roots)
    if _nonempty(authorization) or isinstance(document.get("authorization"), dict):
        errors.extend(auth["errors"])
    required = status == "completed" or \
        str((environment or {}).get("external_writes") or "") == "authorized"
    if required and not auth["valid"]:
        errors.extend(auth["errors"])
        if not auth["errors"]:
            errors.append(_error("AUTH", "authorization_ref",
                                 "completed or authorized-write workflows need a valid authorization record"))
    if status == "completed" and auth["valid"] \
            and (auth["record"] or {}).get("scope") == "external_write" \
            and str((environment or {}).get("external_writes") or "") == "disabled":
        errors.append(_error("ENV_CONFLICT", "environment.external_writes",
                             "external_write authorization needs external_writes enabled"))
    if str((environment or {}).get("external_writes") or "") == "authorized" \
            and auth["valid"] and (auth["record"] or {}).get("scope") != "external_write":
        errors.append(_error("ENV_SCOPE", "environment.external_writes",
                             "external_writes=authorized needs an external_write authorization"))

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
            errors.extend(_validate_arm(arm, arms[arm], budget, document, roots, auth))

    if status == "completed" and isinstance(arms, dict):
        started = [arm for arm in ARMS
                   if isinstance(arms.get(arm), dict)
                   and arms[arm].get("run_status") != "NOT_RUN"]
        if len(started) == 2:
            spaces = [_environment(document, arms[arm]).get("workspace_ref") or ""
                      for arm in ARMS]
            if not all(spaces):
                errors.append(_error("WORKSPACE", "arms",
                                     "completed workflows need one workspace per arm"))
            elif spaces[0] == spaces[1]:
                errors.append(_error("WORKSPACE", "arms",
                                     "the two arms must not share one workspace"))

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
    if acceptance.get("status") in ("accepted", "accepted_with_gap", "rejected") \
            and not _nonempty(acceptance.get("decided_at")):
        errors.append(_error("DECIDED_AT", "acceptance.decided_at",
                             "a decision needs a timestamp"))
    if not _nonempty(document.get("boundary")):
        errors.append(_error("BOUNDARY", "boundary", "must be non-empty"))
    return errors


def load_workflows(root: Any, extra_bases: Optional[Iterable[Any]] = None) -> List[Dict[str, Any]]:
    base = Path(root).expanduser()
    if base.is_file():
        paths = [base]
    elif base.is_dir():
        paths = sorted(base.glob("*.json"))
    else:
        raise ValueError("owner workflow root not found: %s" % base)
    workflows = []
    for path in paths:
        document = load(path)
        document["_source_dir"] = str(path.parent)
        workflows.append(document)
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
        "environment": {"external_writes": "disabled", "network_policy": "none"},
        "authorization_ref": "",
        "acceptance_budget_minutes": budget_minutes,
        "arms": {
            "host_only": {
                "run_status": "NOT_RUN", "verdict": "UNCHECKED",
                "accepted": False, "human_minutes": None, "human_edits": [],
                "deliverable": {"path": "", "sha256": ""},
                "reviewed_by": "", "evidence_refs": [],
                "version_binding": {
                    "product_version": "baseline", "product_commit": "baseline",
                    "host": "unknown", "host_version": "unknown", "model": "unknown"},
                "environment": {"workspace_ref": "owner/%s/host_only" % workflow_id},
                "hard_gates": {gate: {"status": "UNCHECKED", "evidence_refs": [],
                                      "note": ""} for gate in constants.HARD_GATES},
            },
            "host_plus_ovo": {
                "run_status": "NOT_RUN", "verdict": "UNCHECKED",
                "accepted": False, "human_minutes": None, "human_edits": [],
                "deliverable": {"path": "", "sha256": ""},
                "reviewed_by": "", "evidence_refs": [],
                "version_binding": {
                    "product_version": "unknown", "product_commit": "unknown",
                    "host": "unknown", "host_version": "unknown", "model": "unknown"},
                "environment": {"workspace_ref": "owner/%s/host_plus_ovo" % workflow_id},
                "hard_gates": {gate: {"status": "UNCHECKED", "evidence_refs": [],
                                      "note": ""} for gate in constants.HARD_GATES},
            },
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


def _arm_run(document: Dict[str, Any], arm: str,
             bases: Iterable[Path]) -> Optional[Dict[str, Any]]:
    entry = (document.get("arms") or {}).get(arm) or {}
    if entry.get("run_status") == "NOT_RUN":
        return None
    binding = _arm_binding(document, arm, entry)
    environment = _environment(document, entry)
    evidence = _verify_evidence(entry, bases)
    authorization = _authorization_record(document, bases)
    accepted = bool(entry.get("accepted")) and \
        (document.get("acceptance") or {}).get("status") in ("accepted", "accepted_with_gap")
    gates = entry.get("hard_gates") if isinstance(entry.get("hard_gates"), dict) else {}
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
            "input_class": "real_authorized" if authorization["valid"] else "synthetic",
            "fresh_session": True,
            "session_kind": "first_use",
            "external_writes": environment["external_writes"],
            "network_policy": environment["network_policy"],
            "workspace_ref": environment["workspace_ref"] or
                             "owner/%s/%s" % (document["workflow_id"], arm),
            "authorization_refs": [authorization["source"]]
            if authorization["source"] else [],
            "authorization_strength": authorization["strength"],
        },
        "host": {"name": binding.get("host", ""), "model": binding.get("model", ""),
                 "version": binding.get("host_version", "")},
        "product": {"name": document.get("product") if arm != "host_only" else "baseline",
                    "version": binding.get("product_version", "")},
        "run_status": entry.get("run_status"),
        "verdict": entry.get("verdict"),
        "user_acceptance": "ACCEPTED" if accepted else
                          ("REJECTED" if entry.get("run_status") == "COMPLETED" else "PENDING"),
        "business_outcome": "UNKNOWN",
        "evidence_status": evidence["status"],
        "hard_gates": {
            gate: {
                "status": str((gates.get(gate) or {}).get("status")
                              or "UNCHECKED"),
                "evidence_refs": list((gates.get(gate) or {}).get("evidence_refs") or []),
                "note": str((gates.get(gate) or {}).get("note") or ""),
            }
            for gate in constants.HARD_GATES
        },
        "metrics": {"human_minutes": entry.get("human_minutes")},
        "evidence_refs": list(entry.get("evidence_refs") or []),
        "evidence_verification": evidence,
        "failure_ids": [],
        "notes": "",
        "grader_version": "0.2",
        "verification_level": "owner_attested",
        "config_sha256": "sha256:" + hashlib.sha256(
            ("%s|%s|%s|%s|%s" % (
                document["workflow_id"], binding.get("host"),
                binding.get("host_version"), binding.get("model"),
                "|".join(str((item or {}).get("sha256") or "")
                         for item in (document.get("task") or {}).get("input_refs") or []))
            ).encode("utf-8")).hexdigest(),
        "arm_config_sha256": "sha256:" + hashlib.sha256(
            ("%s|%s|%s|%s|%s|%s|%s|%s" % (
                document["workflow_id"], arm, binding.get("product_version"),
                binding.get("product_commit"), binding.get("host"),
                binding.get("model"), environment.get("workspace_ref"),
                environment.get("external_writes"))).encode("utf-8")
        ).hexdigest(),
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


def report(workflows: List[Dict[str, Any]],
           bases: Optional[Iterable[Any]] = None) -> Dict[str, Any]:
    roots = [Path(item) for item in (bases or [])]
    for document in workflows:
        problems = validate(document, roots)
        if problems:
            raise ValueError("%s: %s" % (document.get("workflow_id"),
                                         problems[0]["message"]))
    runs = []
    for document in workflows:
        local = _bases(document, roots)
        for arm in ARMS:
            run = _arm_run(document, arm, local)
            if run:
                runs.append(run)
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
        "verification_level": "owner_attested",
        "independent_verification": False,
        "evidence_verified": sum(1 for run in runs
                                 if run.get("evidence_status") == "CURRENT"),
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
    workflows = load_workflows(args.root, extra_bases=[args.base] if args.base else None)
    errors = [{"workflow_id": document.get("workflow_id"), "errors": validate(document)}
              for document in workflows]
    failed = [row for row in errors if row["errors"]]
    payload = {"schema": "ovo.owner-workflow-validation/1", "workflows": len(workflows),
               "failed": len(failed), "results": errors, "boundary": BOUNDARY}
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json
          else "owner workflows: %d valid, %d failed" % (len(workflows) - len(failed), len(failed)))
    return 0 if not failed else 1


def _cmd_report(args) -> int:
    payload = report(load_workflows(
        args.root, extra_bases=[args.base] if args.base else None))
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
        print("verification: %s" % payload["verification_level"])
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

    validate_parser = actions.add_parser("validate", help="校验授权、哈希、证据与两臂记录")
    validate_parser.add_argument("--root", required=True)
    validate_parser.add_argument("--base", default="", help="relative-path base for files")
    validate_parser.add_argument("--json", action="store_true")
    validate_parser.set_defaults(func=_cmd_validate)

    report_parser = actions.add_parser("report", help="计算两臂 EADR、人工分钟与错误率")
    report_parser.add_argument("--root", required=True)
    report_parser.add_argument("--base", default="", help="relative-path base for files")
    report_parser.add_argument("--out", default="")
    report_parser.add_argument("--json", action="store_true")
    report_parser.set_defaults(func=_cmd_report)


__all__ = ["SCHEMA", "REPORT_SCHEMA", "AUTHORIZATION_SCHEMA", "ARMS", "BOUNDARY",
           "load", "validate", "load_workflows", "init_workflow", "report",
           "register_cli"]
