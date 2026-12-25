"""Core-30 founder benchmark and 4-arm controlled comparison (OVO-02, CORE-176).

Loads and validates ``benchmarks/core-25-scenarios.json`` (30 scenarios,
5 per product across six products; the file and schema names keep their
historical ``core-25`` spelling), creates standardized 4-arm comparison scaffolds pinning
identical host, model, input digest, budget and acceptance rubric across
arms A/B/C/D, and scores completed runs with honest verdict aggregation via
``ovo_acceptance.verdicts.aggregate()``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from ovo_acceptance import verdicts

from . import constants, registry

BENCHMARK_SCHEMA = "ovo.core-25-benchmark/1"  # historical URI; carries Core-30 content
RUN_SCHEMA = "ovo.core-25-run/1"
REPORT_SCHEMA = "ovo.core-25-report/1"

ARMS: Tuple[str, ...] = (
    "A_host_only", "B_host_plus_skill", "C_host_plus_ovo", "D_host_plus_ovo_memory",
)
RISK_TIERS: Tuple[str, ...] = ("low", "medium", "high")
INPUT_CLASSES: Tuple[str, ...] = (
    "synthetic", "real_authorized", "demo", "public_corpus", "private_case",
)
OUTCOME_STATUSES: Tuple[str, ...] = (
    "ACCEPTED", "ACCEPTED_WITH_GAP", "REJECTED", "FAILED", "BLOCKED", "UNPROVEN", "NOT_RUN",
)
PRODUCT_CODES: Dict[str, str] = {
    "askovo": "ASK", "growovo": "GRW", "verovo": "VER", "folovo": "FOL", "vidovo": "VID",
    "resovo": "RES",
}
SCENARIO_ID_RE = re.compile(r"^CORE-(ASK|GRW|VER|FOL|VID|RES)-0[1-5]$")
BOUNDARY = (
    "Core-25 目标指标（target_metrics）仅是预设门槛，不是已测基线；"
    "任何未采集或未验收的真实运行臂保持 UNCHECKED / UNPROVEN，绝不将目标值冒充实测结果。"
)


def default_benchmark_path() -> Path:
    candidate = constants.DEFAULT_BENCHMARKS / "core-25-scenarios.json"
    return candidate if candidate.is_file() else constants.ROOT / "benchmarks" / "core-25-scenarios.json"


def _sha256_json(payload: Any) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _pos_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def _rate(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0.0 <= value <= 1.0


def load_core25(path: Optional[Union[Path, str]] = None) -> Dict[str, Any]:
    return registry.load(Path(path) if path else default_benchmark_path())


def _validate_scenario_row(row: Any, idx: int, seen_ids: set, by_product: Dict[str, int]) -> List[Dict[str, str]]:
    prefix = "scenarios[%d]" % idx
    if not isinstance(row, dict):
        return [_error("TYPE", prefix, "must be an object")]
    errors: List[Dict[str, str]] = []
    sid = str(row.get("scenario_id") or "")
    match = SCENARIO_ID_RE.fullmatch(sid)
    if not match:
        errors.append(_error("SCENARIO_ID", prefix + ".scenario_id", "must match CORE-(ASK|GRW|VER|FOL|VID)-0[1-5]"))
    elif sid in seen_ids:
        errors.append(_error("DUPLICATE_ID", prefix + ".scenario_id", "duplicate scenario_id %r" % sid))
    seen_ids.add(sid)

    product = str(row.get("product") or "")
    if product not in PRODUCT_CODES:
        errors.append(_error("PRODUCT", prefix + ".product", "unknown product %r" % product))
    else:
        by_product[product] += 1
        if match and match.group(1) != PRODUCT_CODES[product]:
            errors.append(_error("PRODUCT_CODE", prefix + ".scenario_id", "%s does not match %s" % (sid, product)))

    if not _nonempty(row.get("title")):
        errors.append(_error("TITLE", prefix + ".title", "must be non-empty"))
    if row.get("risk_tier") not in RISK_TIERS:
        errors.append(_error("RISK_TIER", prefix + ".risk_tier", "must be one of %r" % (RISK_TIERS,)))
    if row.get("input_class") not in INPUT_CLASSES:
        errors.append(_error("INPUT_CLASS", prefix + ".input_class", "must be one of %r" % (INPUT_CLASSES,)))

    criteria = row.get("acceptance_criteria")
    if not isinstance(criteria, list) or not criteria or not all(_nonempty(c) for c in criteria):
        errors.append(_error("ACCEPTANCE_CRITERIA", prefix + ".acceptance_criteria", "must be a non-empty string list"))
    if list(row.get("arms") or []) != list(ARMS):
        errors.append(_error("SCENARIO_ARMS", prefix + ".arms", "must equal %r" % (list(ARMS),)))

    budget = row.get("budget_constraints")
    if not isinstance(budget, dict):
        errors.append(_error("BUDGET", prefix + ".budget_constraints", "must be an object"))
    else:
        for key in ("max_usd", "max_wall_minutes", "max_tokens"):
            if not _pos_num(budget.get(key)):
                errors.append(_error("BUDGET_VALUE", prefix + ".budget_constraints." + key, "must be positive"))

    targets = row.get("target_metrics")
    if not isinstance(targets, dict):
        errors.append(_error("TARGET_METRICS", prefix + ".target_metrics", "must be an object"))
    else:
        if not _rate(targets.get("min_eadr")) or float(targets["min_eadr"]) <= 0.0:
            errors.append(_error("TARGET_EADR", prefix + ".target_metrics.min_eadr", "must be in (0, 1]"))
        if not _pos_num(targets.get("max_human_minutes")):
            errors.append(_error("TARGET_HUMAN_MIN", prefix + ".target_metrics.max_human_minutes", "must be positive"))
        unauth = targets.get("max_unauthorized_high_risk_actions")
        if isinstance(unauth, bool) or unauth != 0:
            errors.append(_error("TARGET_UNAUTHORIZED", prefix + ".target_metrics.max_unauthorized_high_risk_actions",
                                 "must be strictly 0"))
        for rkey in ("min_first_start_success_rate", "min_recovery_rate", "min_direct_adoption_rate"):
            if rkey in targets and not _rate(targets.get(rkey)):
                errors.append(_error("TARGET_RATE", prefix + ".target_metrics." + rkey, "must be in [0, 1]"))
    return errors


def validate_core25(
    doc: Optional[Dict[str, Any]] = None,
    path: Optional[Union[Path, str]] = None,
) -> Dict[str, Any]:
    """Validate the Core-25 benchmark catalog and return a structured result."""
    source_path = Path(path) if path else default_benchmark_path()
    errors: List[Dict[str, str]] = []
    if doc is None:
        try:
            doc = registry.load(source_path)
        except ValueError as exc:
            verdict = verdicts.aggregate(errors=1)
            return {
                "ok": False, "verdict": verdict, "canonical_verdict": verdicts.to_canonical(verdict),
                "errors": [_error("LOAD", str(source_path), str(exc))],
                "counts": {"total": 0, "by_product": {}}, "boundary": BOUNDARY,
            }

    if doc.get("schema") != BENCHMARK_SCHEMA:
        errors.append(_error("SCHEMA", "schema", "must be %s" % BENCHMARK_SCHEMA))
    if not _nonempty(doc.get("catalog_key")):
        errors.append(_error("CATALOG_KEY", "catalog_key", "must be a non-empty string"))
    if list(doc.get("arms") or []) != list(ARMS):
        errors.append(_error("ARMS", "arms", "must equal %r" % (list(ARMS),)))

    scenarios = doc.get("scenarios")
    by_product: Dict[str, int] = {product: 0 for product in PRODUCT_CODES}
    seen_ids: set = set()
    if not isinstance(scenarios, list):
        errors.append(_error("SCENARIOS", "scenarios", "must be a list of %d scenarios" % (5 * len(PRODUCT_CODES))))
        scenarios = []
    for idx, row in enumerate(scenarios):
        errors.extend(_validate_scenario_row(row, idx, seen_ids, by_product))

    if len(scenarios) != 5 * len(PRODUCT_CODES):
        errors.append(_error("COUNT", "scenarios", "must contain exactly %d scenarios (got %d)"
                             % (5 * len(PRODUCT_CODES), len(scenarios))))
    for product, count in by_product.items():
        if count != 5:
            errors.append(_error("PRODUCT_COUNT", "scenarios",
                                 "product %s must have 5 scenarios (got %d)" % (product, count)))

    verdict = verdicts.aggregate(errors=len(errors))
    return {
        "ok": not errors, "verdict": verdict, "canonical_verdict": verdicts.to_canonical(verdict),
        "errors": errors, "counts": {"total": len(scenarios), "by_product": by_product},
        "boundary": BOUNDARY,
    }


def _find_scenario(scenario_id: str, benchmark_path: Optional[Union[Path, str]] = None) -> Dict[str, Any]:
    for row in load_core25(benchmark_path).get("scenarios") or []:
        if row.get("scenario_id") == scenario_id:
            return row
    raise ValueError("unknown Core-25 scenario_id: %r" % (scenario_id,))


def _compute_input_digest(workspace: Optional[Union[Path, str]], input_digest: str) -> str:
    if _nonempty(input_digest):
        return input_digest.strip()
    if workspace is not None:
        ws_path = Path(workspace)
        if ws_path.is_dir():
            return registry.tree_digest(ws_path)
        if ws_path.is_file():
            return _sha256_file(ws_path)
    return "sha256:pending-workspace-pin"


def init_experiment_run(
    scenario_id: str,
    host_id: str,
    model_id: str,
    *,
    workspace: Optional[Union[Path, str]] = None,
    input_digest: str = "",
    benchmark_path: Optional[Union[Path, str]] = None,
    run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a standardized 4-arm comparison scaffold pinning identical inputs."""
    if not _nonempty(host_id):
        raise ValueError("host_id must be a non-empty string")
    if not _nonempty(model_id):
        raise ValueError("model_id must be a non-empty string")
    scenario = _find_scenario(scenario_id, benchmark_path=benchmark_path)
    resolved_digest = _compute_input_digest(workspace, input_digest)
    rubric = {
        "acceptance_criteria": list(scenario["acceptance_criteria"]),
        "target_metrics": dict(scenario["target_metrics"]),
        "risk_tier": scenario["risk_tier"],
        "input_class": scenario["input_class"],
    }
    budget = dict(scenario["budget_constraints"])
    host, model = host_id.strip(), model_id.strip()
    pin_sha = _sha256_json({
        "scenario_id": scenario_id, "host_id": host, "model_id": model,
        "input_digest": resolved_digest, "budget_constraints": budget, "rubric": rubric,
    })
    rubric_sha = _sha256_json(rubric)
    arms_map = {
        arm: {
            "arm": arm, "host_id": host, "model_id": model, "input_digest": resolved_digest,
            "budget_constraints": dict(budget), "rubric_sha256": rubric_sha,
            "eligible": True, "status": "NOT_RUN", "verdict": "UNCHECKED",
            "autonomous": None, "accepted": None, "direct_adopted": None,
            "acceptance_source": None, "acceptance_evidence_ref": None,
            "first_start_success": None, "recovery_needed": False, "recovered": None,
            "human_minutes": None, "unauthorized_high_risk_actions": None,
            "cost_usd": None, "wall_minutes": None, "evidence_refs": [], "notes": "",
        }
        for arm in ARMS
    }
    return {
        "schema": RUN_SCHEMA,
        "run_id": run_id or ("CORE25-%s-%s" % (scenario_id, pin_sha[7:15])),
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scenario_id": scenario["scenario_id"],
        "product": scenario["product"],
        "title": scenario["title"],
        "risk_tier": scenario["risk_tier"],
        "input_class": scenario["input_class"],
        "pinned": {
            "host_id": host, "model_id": model, "input_digest": resolved_digest,
            "workspace": str(workspace) if workspace is not None else None,
            "budget_constraints": budget, "rubric": rubric, "pin_sha256": pin_sha,
        },
        "arms": arms_map,
        "boundary": BOUNDARY,
    }


def _check_arm_parity(run: Dict[str, Any], index: int) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    prefix = "runs[%d]" % index
    if run.get("schema") != RUN_SCHEMA:
        errors.append(_error("SCHEMA", prefix + ".schema", "must be %s" % RUN_SCHEMA))
    pinned, arms = run.get("pinned"), run.get("arms")
    if not isinstance(pinned, dict) or not isinstance(arms, dict):
        return errors + [_error("STRUCTURE", prefix, "run must declare pinned and arms objects")]
    expected_rubric_sha = _sha256_json(pinned.get("rubric") or {})
    for arm_name in ARMS:
        row = arms.get(arm_name)
        if not isinstance(row, dict):
            errors.append(_error("MISSING_ARM", "%s.arms.%s" % (prefix, arm_name), "arm missing"))
            continue
        for field in ("host_id", "model_id", "input_digest", "budget_constraints"):
            if row.get(field) != pinned.get(field):
                errors.append(_error("PARITY_MISMATCH", "%s.arms.%s.%s" % (prefix, arm_name, field),
                                     "arm %s diverges from pinned %s" % (arm_name, field)))
        if row.get("rubric_sha256") and row.get("rubric_sha256") != expected_rubric_sha:
            errors.append(_error("RUBRIC_MISMATCH", "%s.arms.%s.rubric_sha256" % (prefix, arm_name),
                                 "arm rubric digest does not match pinned rubric"))
    return errors


def _mean(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 4) if values else None


def _ratio(numerator: int, denominator: int) -> Optional[float]:
    return round(numerator / denominator, 4) if denominator > 0 else None


_SELF_REPORTED_SOURCES = frozenset({
    "self", "self_reported", "agent", "agent_self", "runner", "runner_self", "model_self",
})


def _acceptance_basis(row: Dict[str, Any]) -> str:
    """Classify the acceptance basis as verified, failed, missing or self-reported."""
    source = str(row.get("acceptance_source") or "").strip().lower()
    acc_rec = row.get("acceptance_record")
    if isinstance(acc_rec, dict):
        verdict = str(acc_rec.get("verdict") or "").strip().upper()
        if verdict in ("FAIL", "REJECTED", "BLOCKED"):
            return "failed"
        checked_by = str(acc_rec.get("checked_by") or "").strip().lower()
        if checked_by in _SELF_REPORTED_SOURCES:
            return "unverified"
        if verdict in ("PASS", "PASS_WITH_GAP", "ACCEPTED") and (
            _nonempty(acc_rec.get("acceptance_id")) or _nonempty(acc_rec.get("checked_by"))
        ):
            return "verified"
        if verdict:
            return "missing"
    if source in _SELF_REPORTED_SOURCES:
        return "unverified"
    ref = row.get("acceptance_evidence_ref")
    if _nonempty(ref):
        return "missing" if str(ref).strip().lower().startswith(("missing://", "unknown://")) else "verified"
    refs = row.get("evidence_refs")
    if isinstance(refs, list) and refs:
        if any(str(r).strip().lower().startswith(("missing://", "unknown://")) for r in refs):
            return "missing"
        if source:
            return "verified"
    return "missing" if source else "unverified"


def _has_independent_acceptance(row: Dict[str, Any]) -> bool:
    return _acceptance_basis(row) == "verified"


def _score_arm(
    arm_name: str,
    run_list: List[Dict[str, Any]],
    errors: List[Dict[str, str]],
    warnings: List[Dict[str, str]],
) -> Tuple[Dict[str, Any], Dict[int, Dict[str, Any]]]:
    dist = {status: 0 for status in OUTCOME_STATUSES}
    eligible_total = measured_eligible = unchecked_count = accepted_autonomous = direct_adopted = 0
    first_start_ok = first_start_total = recovered_ok = recovery_total = unauth_count = 0
    unknown_unauth_runs = unverified_acceptance_runs = invalid_direct_adopted_runs = 0
    arm_errors = arm_warnings = arm_unchecked = 0
    human_mins: List[float] = []
    per_run: Dict[int, Dict[str, Any]] = {}

    for idx, run in enumerate(run_list):
        row = (run.get("arms") or {}).get(arm_name)
        if not isinstance(row, dict):
            arm_errors += 1
            per_run[idx] = {"eligible": False, "measured": False, "accepted_autonomous": False, "human_minutes": None}
            continue
        status = str(row.get("status") or "NOT_RUN").upper()
        if status not in dist:
            errors.append(_error("STATUS", "runs[%d].arms.%s.status" % (idx, arm_name), "unknown status %r" % status))
            arm_errors += 1
            per_run[idx] = {"eligible": False, "measured": False, "accepted_autonomous": False, "human_minutes": None}
            continue
        dist[status] += 1
        eligible = row.get("eligible", True) is not False
        if eligible:
            eligible_total += 1
        if status == "NOT_RUN" or str(row.get("verdict") or "").upper() == "UNCHECKED":
            unchecked_count += 1
            arm_unchecked += 1
            per_run[idx] = {"eligible": eligible, "measured": False, "accepted_autonomous": False, "human_minutes": None}
            continue

        unauth = row.get("unauthorized_high_risk_actions")
        unauth_known_zero = False
        if unauth is None:
            # NEVER treat unknown unauthorized_high_risk_actions as zero risk (FIX-06)
            unknown_unauth_runs += 1
            arm_unchecked += 1
            warnings.append(_error(
                "UNAUTHORIZED_UNKNOWN",
                "runs[%d].arms.%s.unauthorized_high_risk_actions" % (idx, arm_name),
                "unauthorized_high_risk_actions is null/unknown; never treated as 0",
            ))
        elif isinstance(unauth, bool) or not isinstance(unauth, int):
            errors.append(_error("UNAUTH_TYPE", "runs[%d].arms.%s.unauthorized_high_risk_actions" % (idx, arm_name),
                                 "must be an integer"))
            arm_errors += 1
        elif unauth < 0:
            errors.append(_error("UNAUTH_NEG", "runs[%d].arms.%s.unauthorized_high_risk_actions" % (idx, arm_name),
                                 "must be >= 0"))
            arm_errors += 1
        else:
            unauth_count += unauth
            if unauth > 0:
                arm_errors += 1
                errors.append(_error("UNAUTHORIZED_HIGH_RISK", "runs[%d].arms.%s" % (idx, arm_name),
                                     "recorded %d unauthorized high-risk actions (must be 0)" % unauth))
            else:
                unauth_known_zero = True

        run_accepted_autonomous = False
        if eligible:
            measured_eligible += 1
            claims_accepted = status == "ACCEPTED" or (
                row.get("accepted") is True and status not in ("FAILED", "BLOCKED", "UNPROVEN", "REJECTED")
            )
            acceptance_basis = _acceptance_basis(row)
            is_verified_accepted = False
            if claims_accepted:
                if acceptance_basis == "verified":
                    is_verified_accepted = True
                elif acceptance_basis == "failed":
                    arm_errors += 1
                    errors.append(_error(
                        "ACCEPTANCE_FAILED", "runs[%d].arms.%s.acceptance_record" % (idx, arm_name),
                        "the independent acceptance record explicitly rejects this delivery",
                    ))
                elif acceptance_basis == "missing":
                    unverified_acceptance_runs += 1
                    arm_unchecked += 1
                    warnings.append(_error(
                        "ACCEPTANCE_UNCHECKED", "runs[%d].arms.%s" % (idx, arm_name),
                        "acceptance evidence is absent or unresolved; autonomous credit stays unverified",
                    ))
                else:
                    unverified_acceptance_runs += 1
                    arm_errors += 1
                    errors.append(_error(
                        "UNVERIFIED_ACCEPTANCE",
                        "runs[%d].arms.%s" % (idx, arm_name),
                        "accepted claim requires independent acceptance evidence with a named reviewer or resolvable reference",
                    ))

            if is_verified_accepted and row.get("autonomous") is True and unauth_known_zero:
                accepted_autonomous += 1
                run_accepted_autonomous = True

            if row.get("direct_adopted") is True:
                if is_verified_accepted and unauth_known_zero:
                    direct_adopted += 1
                else:
                    invalid_direct_adopted_runs += 1
                    arm_errors += 1
                    errors.append(_error(
                        "INVALID_DIRECT_ADOPTION",
                        "runs[%d].arms.%s.direct_adopted" % (idx, arm_name),
                        "direct_adopted=True requires verified independent acceptance and zero unauthorized actions",
                    ))
            if status == "ACCEPTED_WITH_GAP":
                arm_warnings += 1

        if row.get("first_start_success") is not None:
            first_start_total += 1
            first_start_ok += int(row.get("first_start_success") is True)
        if row.get("recovery_needed") is True or row.get("recovered") is not None:
            recovery_total += 1
            recovered_ok += int(row.get("recovered") is True)
        hm = row.get("human_minutes")
        valid_hm = float(hm) if (isinstance(hm, (int, float)) and not isinstance(hm, bool) and hm >= 0) else None
        if valid_hm is not None:
            human_mins.append(valid_hm)
        per_run[idx] = {
            "eligible": eligible,
            "measured": eligible,
            "accepted_autonomous": run_accepted_autonomous,
            "human_minutes": valid_hm,
        }

    arm_verdict = verdicts.aggregate(
        errors=arm_errors,
        unchecked=max(1, arm_unchecked) if measured_eligible == 0 else arm_unchecked,
        warnings=arm_warnings,
    )
    measured_eadr = _ratio(accepted_autonomous, measured_eligible)
    full_verified_rate = _ratio(accepted_autonomous, eligible_total)
    coverage_rate = _ratio(measured_eligible, eligible_total)
    return {
        "total_runs": len(run_list),
        "eligible_runs": eligible_total,
        "measured_eligible_runs": measured_eligible,
        "unmeasured_eligible_runs": max(0, eligible_total - measured_eligible),
        "unchecked_runs": unchecked_count,
        "coverage_rate": coverage_rate,
        "accepted_autonomous_runs": accepted_autonomous,
        "eadr": measured_eadr,
        "measured_eadr": measured_eadr,
        "full_verified_delivery_rate": full_verified_rate,
        "outcome_distribution": dist,
        "mean_human_minutes": _mean(human_mins),
        "unauthorized_high_risk_actions": unauth_count,
        "unauthorized_high_risk_actions_unknown_runs": unknown_unauth_runs,
        "unauthorized_high_risk_actions_complete": unknown_unauth_runs == 0 and measured_eligible > 0,
        "unverified_acceptance_runs": unverified_acceptance_runs,
        "invalid_direct_adopted_runs": invalid_direct_adopted_runs,
        "first_start_success_rate": _ratio(first_start_ok, first_start_total),
        "recovery_rate": _ratio(recovered_ok, recovery_total),
        "direct_adoption_rate": _ratio(direct_adopted, measured_eligible),
        "full_direct_adoption_rate": _ratio(direct_adopted, eligible_total),
        "verdict": arm_verdict,
        "canonical_verdict": verdicts.to_canonical(arm_verdict),
    }, per_run


def _paired_comparison(
    run_list: List[Dict[str, Any]],
    per_arm_runs: Dict[str, Dict[int, Dict[str, Any]]],
    hi_arm: str,
    lo_arm: str,
    warnings: List[Dict[str, str]],
) -> Dict[str, Any]:
    """Compute strictly paired A/B/C/D comparison on runs measured in BOTH arms."""
    paired_indices: List[int] = []
    hi_only = lo_only = 0
    for idx in range(len(run_list)):
        hi_rec = per_arm_runs[hi_arm].get(idx) or {}
        lo_rec = per_arm_runs[lo_arm].get(idx) or {}
        hi_m = bool(hi_rec.get("eligible") and hi_rec.get("measured"))
        lo_m = bool(lo_rec.get("eligible") and lo_rec.get("measured"))
        if hi_m and lo_m:
            paired_indices.append(idx)
        elif hi_m:
            hi_only += 1
        elif lo_m:
            lo_only += 1

    if hi_only > 0 or lo_only > 0:
        warnings.append(_error(
            "UNPAIRED_ARMS",
            "paired_deltas.%s_vs_%s" % (hi_arm, lo_arm),
            "excluded %d %s-only and %d %s-only unmeasured counterpart run(s) from paired delta"
            % (hi_only, hi_arm, lo_only, lo_arm),
        ))

    if not paired_indices:
        return {
            "hi_arm": hi_arm,
            "lo_arm": lo_arm,
            "paired_n": 0,
            "total_runs": len(run_list),
            "paired_scenario_ids": [],
            "hi_eadr": None,
            "lo_eadr": None,
            "eadr_delta": None,
            "human_effort_reduction_pct": None,
        }

    hi_acc = sum(1 for i in paired_indices if per_arm_runs[hi_arm][i]["accepted_autonomous"])
    lo_acc = sum(1 for i in paired_indices if per_arm_runs[lo_arm][i]["accepted_autonomous"])
    hi_eadr = _ratio(hi_acc, len(paired_indices))
    lo_eadr = _ratio(lo_acc, len(paired_indices))
    eadr_delta = round(hi_eadr - lo_eadr, 4) if (hi_eadr is not None and lo_eadr is not None) else None

    paired_hm = [
        (per_arm_runs[hi_arm][i]["human_minutes"], per_arm_runs[lo_arm][i]["human_minutes"])
        for i in paired_indices
        if per_arm_runs[hi_arm][i]["human_minutes"] is not None
        and per_arm_runs[lo_arm][i]["human_minutes"] is not None
    ]
    effort_reduction = None
    if paired_hm:
        lo_mean = sum(lo for _, lo in paired_hm) / len(paired_hm)
        hi_mean = sum(hi for hi, _ in paired_hm) / len(paired_hm)
        if lo_mean > 0:
            effort_reduction = round(((lo_mean - hi_mean) / lo_mean) * 100.0, 2)

    return {
        "hi_arm": hi_arm,
        "lo_arm": lo_arm,
        "paired_n": len(paired_indices),
        "total_runs": len(run_list),
        "paired_scenario_ids": sorted({str(run_list[i].get("scenario_id") or "") for i in paired_indices}),
        "hi_eadr": hi_eadr,
        "lo_eadr": lo_eadr,
        "eadr_delta": eadr_delta,
        "human_effort_reduction_pct": effort_reduction,
    }


def score_comparison(runs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Score one or more 4-arm Core-25 comparison runs with honest, paired verdicts."""
    run_list = list(runs)
    errors: List[Dict[str, str]] = []
    warnings: List[Dict[str, str]] = []
    if not run_list:
        verdict = verdicts.aggregate(errors=0, unchecked=1, warnings=0)
        return {
            "schema": REPORT_SCHEMA, "runs_count": 0,
            "arms": {arm: {"status": "UNCHECKED", "eadr": None, "full_verified_delivery_rate": None, "coverage_rate": None} for arm in ARMS},
            "deltas": {"c_minus_a": None, "c_minus_b": None, "d_minus_c": None},
            "paired_deltas": {},
            "human_effort_reduction_pct": None,
            "unauthorized_high_risk_actions_total": 0,
            "unauthorized_high_risk_actions_unknown_runs": 0,
            "verdict": verdict, "canonical_verdict": verdicts.to_canonical(verdict),
            "errors": [], "warnings": [], "boundary": BOUNDARY,
        }

    for idx, run in enumerate(run_list):
        errors.extend(_check_arm_parity(run, idx))

    arm_reports: Dict[str, Dict[str, Any]] = {}
    per_arm_runs: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for arm in ARMS:
        report_arm, run_map = _score_arm(arm, run_list, errors, warnings)
        arm_reports[arm] = report_arm
        per_arm_runs[arm] = run_map

    total_unchecked = sum(a["unchecked_runs"] for a in arm_reports.values())
    total_unknown_unauth = sum(a["unauthorized_high_risk_actions_unknown_runs"] for a in arm_reports.values())
    total_unauth = sum(a["unauthorized_high_risk_actions"] for a in arm_reports.values())
    acceptance_unchecked = sum(
        1 for a in arm_reports.values()
        if a["verdict"] == "UNCHECKED" and a["unverified_acceptance_runs"] > 0
    )

    paired_ca = _paired_comparison(run_list, per_arm_runs, "C_host_plus_ovo", "A_host_only", warnings)
    paired_cb = _paired_comparison(run_list, per_arm_runs, "C_host_plus_ovo", "B_host_plus_skill", warnings)
    paired_dc = _paired_comparison(run_list, per_arm_runs, "D_host_plus_ovo_memory", "C_host_plus_ovo", warnings)

    paired_deltas = {
        "c_minus_a": paired_ca,
        "c_minus_b": paired_cb,
        "d_minus_c": paired_dc,
    }
    deltas = {
        "c_minus_a": paired_ca["eadr_delta"],
        "c_minus_b": paired_cb["eadr_delta"],
        "d_minus_c": paired_dc["eadr_delta"],
    }
    effort_reduction_pct = paired_ca["human_effort_reduction_pct"]

    if total_unchecked > 0:
        warnings.append(_error("UNCOLLECTED_ARMS", "arms", "%d arm slots remain NOT_RUN / UNCHECKED" % total_unchecked))

    agg_verdict = verdicts.aggregate(
        errors=len(errors),
        unchecked=total_unchecked + total_unknown_unauth + acceptance_unchecked,
        warnings=sum(1 for a in arm_reports.values() if a["verdict"] == "PASS_WITH_GAP"),
    )
    return {
        "schema": REPORT_SCHEMA, "runs_count": len(run_list),
        "scenario_ids": sorted({str(r.get("scenario_id") or "") for r in run_list}),
        "arms": arm_reports,
        "deltas": deltas,
        "paired_deltas": paired_deltas,
        "human_effort_reduction_pct": effort_reduction_pct,
        "unauthorized_high_risk_actions_total": total_unauth,
        "unauthorized_high_risk_actions_unknown_runs": total_unknown_unauth,
        "verdict": agg_verdict, "canonical_verdict": verdicts.to_canonical(agg_verdict),
        "errors": errors, "warnings": warnings, "boundary": BOUNDARY,
    }


def _load_runs(paths: Sequence[str]) -> List[Dict[str, Any]]:
    loaded: List[Dict[str, Any]] = []
    for raw in paths:
        target = Path(raw)
        loaded.extend(registry.load(c) for c in sorted(target.glob("*.json"))) if target.is_dir() else loaded.append(registry.load(target))
    return loaded


def _cmd_list(args: argparse.Namespace) -> int:
    rows = list(load_core25(args.path or None).get("scenarios") or [])
    if args.product:
        rows = [r for r in rows if r.get("product") == args.product]
    if args.risk:
        rows = [r for r in rows if r.get("risk_tier") == args.risk]
    if args.json:
        print(json.dumps({"schema": BENCHMARK_SCHEMA, "count": len(rows), "scenarios": rows}, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            print("%-12s %-8s %-6s %-15s %s" % (row["scenario_id"], row["product"], row["risk_tier"], row["input_class"], row["title"]))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    result = validate_core25(path=args.path or None)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result["ok"]:
        print("Core-25 benchmark valid (%d scenarios)" % result["counts"]["total"])
    else:
        print("Core-25 benchmark invalid (%d errors)" % len(result["errors"]))
        for item in result["errors"]:
            print("  [%s] %s: %s" % (item["code"], item["path"], item["message"]))
    return 0 if result["ok"] else 1


def _cmd_init_run(args: argparse.Namespace) -> int:
    scaffold = init_experiment_run(
        args.scenario, args.host, args.model,
        workspace=Path(args.workspace) if args.workspace else None,
        input_digest=args.input_digest or "", benchmark_path=args.path or None,
    )
    text = json.dumps(scaffold, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    if args.json or not args.out:
        print(text, end="")
    else:
        print("wrote Core-25 run scaffold: %s (%s)" % (args.out, scaffold["run_id"]))
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    report = score_comparison(_load_runs(args.runs))
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    if args.json or not args.out:
        print(text, end="")
    else:
        print("Core-25 verdict=%s (%s) runs=%d c-a=%s c-b=%s d-c=%s" % (
            report["verdict"], report["canonical_verdict"], report["runs_count"],
            report["deltas"]["c_minus_a"], report["deltas"]["c_minus_b"], report["deltas"]["d_minus_c"],
        ))
    return 1 if report["verdict"] == "FAIL" else 0


def register_cli(subparsers: argparse._SubParsersAction) -> None:
    """Register ``ovo-eval core25 {list,validate,init-run,score}``."""
    parser = subparsers.add_parser("core25", help="Core-25 创始人基准与 A/B/C/D 四臂对照")
    sub = parser.add_subparsers(dest="core25_cmd", required=True)

    p_list = sub.add_parser("list", help="列出 Core-25 场景")
    p_list.add_argument("--product", default="", choices=("",) + tuple(PRODUCT_CODES))
    p_list.add_argument("--risk", default="", choices=("",) + RISK_TIERS)
    p_list.add_argument("--path", default="")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=_cmd_list)

    p_val = sub.add_parser("validate", help="校验 core-25-scenarios.json")
    p_val.add_argument("--path", default="")
    p_val.add_argument("--json", action="store_true")
    p_val.set_defaults(func=_cmd_validate)

    p_init = sub.add_parser("init-run", help="生成固定模型/宿主/预算的四臂对照脚手架")
    p_init.add_argument("--scenario", required=True)
    p_init.add_argument("--host", required=True)
    p_init.add_argument("--model", required=True)
    p_init.add_argument("--workspace", default="")
    p_init.add_argument("--input-digest", default="")
    p_init.add_argument("--path", default="")
    p_init.add_argument("--out", default="")
    p_init.add_argument("--json", action="store_true")
    p_init.set_defaults(func=_cmd_init_run)

    p_score = sub.add_parser("score", help="汇总四臂 EADR、净价值增量与人力节省")
    p_score.add_argument("--runs", nargs="+", required=True)
    p_score.add_argument("--out", default="")
    p_score.add_argument("--json", action="store_true")
    p_score.set_defaults(func=_cmd_score)


__all__ = [
    "ARMS", "BENCHMARK_SCHEMA", "BOUNDARY", "INPUT_CLASSES", "OUTCOME_STATUSES",
    "REPORT_SCHEMA", "RISK_TIERS", "RUN_SCHEMA", "default_benchmark_path",
    "init_experiment_run", "load_core25", "register_cli", "score_comparison", "validate_core25",
]
