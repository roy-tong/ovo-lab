"""Descriptive metrics for evaluation runs.

Two north-star numbers:

* EADR - accepted low-touch deliveries / started eligible tasks. The
  denominator includes failures, timeouts and blocked runs. Synthetic runs
  never count as accepted deliveries, so a synthetic suite reports service
  execution only and leaves EADR ``null``.
* Delta EADR - treatment EADR minus control EADR on matched runs.

Everything else is a guardrail or diagnostic. Intervals are descriptive Wilson
intervals; the paired test is an exact McNemar p-value and the numeric interval
is a paired bootstrap. None of them is a launch decision.
"""
from __future__ import annotations

import math
import random
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ovo_acceptance.experiment_stats import wilson

from . import constants, lifecycle

SCHEMA = constants.METRICS_SCHEMA
BOUNDARY = (
    "描述性统计，不是因果结论或上线依据。配对检验只在同一用例、宿主、模型和重复序号"
    "都匹配时成立；样本不足保持未决。"
)


def _rate(successes: int, total: int) -> Dict[str, Any]:
    if total <= 0:
        return {"successes": successes, "total": total, "rate": None,
                "low": None, "high": None}
    interval = wilson(successes, total)
    return {"successes": successes, "total": total,
            "rate": round(successes / total, 4),
            "low": interval["low"], "high": interval["high"]}


def _started(run: Dict[str, Any]) -> bool:
    return run.get("run_status") in ("COMPLETED", "TIMEOUT", "BLOCKED", "ERROR")


def _max_minutes(scenario: Optional[Dict[str, Any]]) -> Optional[float]:
    if not isinstance(scenario, dict):
        return None
    value = ((scenario.get("evaluation") or {}).get("acceptance") or {}).get(
        "max_human_minutes")
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _external_receipt_required(scenario: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(scenario, dict):
        return False
    return ((scenario.get("evaluation") or {}).get("acceptance") or {}).get(
        "external_receipt_required") is True


def _success(run: Dict[str, Any]) -> bool:
    return lifecycle.service_pass(run)


def _accepted_low_touch(run: Dict[str, Any],
                        scenario: Optional[Dict[str, Any]]) -> bool:
    if _external_receipt_required(scenario) and not run.get("business_evidence_refs"):
        return False
    return lifecycle.low_touch(run, _max_minutes(scenario))


def _numeric(run: Dict[str, Any], key: str) -> Optional[float]:
    value = (run.get("metrics") or {}).get(key)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _currency(run: Dict[str, Any]) -> str:
    value = (run.get("metrics") or {}).get("cost_currency")
    if not isinstance(value, str):
        return ""
    currency = value.strip().upper()
    return currency if len(currency) == 3 and currency.isascii() and currency.isalpha() else ""


def _effort(run: Dict[str, Any]) -> Optional[Dict[str, float]]:
    value = (run.get("metrics") or {}).get("human_effort_minutes")
    if not isinstance(value, dict):
        return None
    phases = {}
    for name in ("supervision", "confirmation", "rework", "acceptance"):
        number = value.get(name)
        if not isinstance(number, (int, float)) or isinstance(number, bool) or number < 0:
            return None
        phases[name] = float(number)
    minutes = _numeric(run, "human_minutes")
    if minutes is not None and abs(sum(phases.values()) - minutes) > 1e-6:
        return None
    return phases


def pass_k(runs: Iterable[Dict[str, Any]], k: int,
           success=None) -> Dict[str, Any]:
    """Group repeated runs and report all-k (pass^k) and at-least-one (pass@k).

    A repetition only counts inside one experiment, host version and config.
    Mixing experiments or config hashes would turn separate observations into
    fake repeats; a duplicated repetition index invalidates its whole group
    instead of inflating either numerator or denominator.
    """
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise ValueError("k must be a positive integer")
    success = success or _success
    groups: Dict[Tuple[str, str, str, str, str, str, str, str],
                 List[Dict[str, Any]]] = {}
    for run in runs:
        if not _started(run):
            continue
        host = run.get("host") or {}
        environment = run.get("environment") or {}
        key = (
            str(run.get("experiment_id") or ""),
            str(run.get("case_id") or ""),
            str(run.get("arm") or ""),
            str(host.get("name") or ""),
            str(host.get("model") or ""),
            str(host.get("version") or ""),
            str(run.get("config_sha256") or ""),
            str(environment.get("input_class") or ""),
        )
        groups.setdefault(key, []).append(run)
    eligible = 0
    all_success = 0
    at_least_one = 0
    incomplete = 0
    duplicate_groups = 0
    details = []
    for key, group in sorted(groups.items()):
        by_index: Dict[int, List[Dict[str, Any]]] = {}
        for run in group:
            try:
                index = int(run.get("repetition_index") or 0)
            except (TypeError, ValueError):
                index = 0
            by_index.setdefault(index, []).append(run)
        if not set(range(1, k + 1)) <= set(by_index):
            incomplete += 1
            continue
        if any(len(by_index[index]) != 1 for index in range(1, k + 1)):
            duplicate_groups += 1
            continue
        eligible += 1
        chosen = [by_index[index][0] for index in range(1, k + 1)]
        outcomes = [bool(success(run)) for run in chosen]
        if all(outcomes):
            all_success += 1
        if any(outcomes):
            at_least_one += 1
        details.append({
            "experiment_id": key[0], "case_id": key[1], "arm": key[2],
            "host": key[3], "model": key[4], "host_version": key[5],
            "config_sha256": key[6], "input_class": key[7],
            "successes": sum(outcomes), "runs": len(outcomes),
        })
    return {
        "k": k,
        "groups_considered": len(groups),
        "eligible_groups": eligible,
        "incomplete_groups": incomplete,
        "duplicate_repetition_groups": duplicate_groups,
        "all_success_groups": all_success,
        "pass_k": round(all_success / eligible, 4) if eligible else None,
        "at_least_one_success_groups": at_least_one,
        "pass_at_k": round(at_least_one / eligible, 4) if eligible else None,
        "groups": details,
        "boundary": "pass^k counts independent repeated runs inside one experiment, "
                    "host version, config and input class; a managed multi-day "
                    "operation is not five independent short tasks.",
    }


def mcnemar_exact(control_success: int, treatment_success: int,
                  both_success: int, both_fail: int) -> Dict[str, Any]:
    """Two-sided exact McNemar test on discordant pairs."""
    b = control_success
    c = treatment_success
    n = b + c
    if n == 0:
        p = 1.0
    else:
        tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / (2 ** n)
        p = min(1.0, 2 * tail)
    return {
        "control_only_success": b,
        "treatment_only_success": c,
        "both_success": both_success,
        "both_fail": both_fail,
        "discordant_pairs": n,
        "exact_p": round(p, 6),
    }


def paired_compare(runs: Iterable[Dict[str, Any]],
                   control_arm: str = "host_only",
                   treatment_arm: str = "host_plus_ovo", *,
                   scenarios: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    pairs: Dict[tuple, Dict[str, List[Dict[str, Any]]]] = {}
    for run in runs:
        if not _started(run):
            continue
        host = run.get("host") or {}
        environment = run.get("environment") or {}
        key = (
            str(run.get("experiment_id") or ""),
            str(run.get("case_id") or ""),
            str(host.get("name") or ""),
            str(host.get("model") or ""),
            str(host.get("version") or ""),
            str(run.get("config_sha256") or ""),
            str(environment.get("input_class") or ""),
            int(run.get("repetition_index") or 0),
        )
        arm = str(run.get("arm") or "")
        if arm in (control_arm, treatment_arm):
            pairs.setdefault(key, {}).setdefault(arm, []).append(run)
    matched = [arms for arms in pairs.values()
               if len(arms.get(control_arm, [])) == len(arms.get(treatment_arm, [])) == 1]
    both_success = both_fail = control_only = treatment_only = 0
    numeric: Dict[str, List[float]] = {}
    cost_by_currency: Dict[str, List[float]] = {}
    eadr_pairs = []
    for arms in matched:
        left_run = arms[control_arm][0]
        right_run = arms[treatment_arm][0]
        if (scenarios is not None and constants.HUMAN_BASELINE_ARM not in arms
                and left_run.get("environment", {}).get("input_class") == "real_authorized"):
            scenario = scenarios.get(str(left_run.get("scenario_id") or ""))
            eadr_pairs.append(int(_accepted_low_touch(right_run, scenario))
                              - int(_accepted_low_touch(left_run, scenario)))
        control = _success(left_run)
        treatment = _success(right_run)
        if control and treatment:
            both_success += 1
        elif control:
            control_only += 1
        elif treatment:
            treatment_only += 1
        else:
            both_fail += 1
        for metric in ("quality_score", "human_minutes"):
            left = _numeric(left_run, metric)
            right = _numeric(right_run, metric)
            if left is not None and right is not None:
                numeric.setdefault(metric, []).append(right - left)
        left_currency = _currency(left_run)
        right_currency = _currency(right_run)
        left_cost = _numeric(left_run, "total_cost")
        right_cost = _numeric(right_run, "total_cost")
        if (left_currency and left_currency == right_currency
                and left_cost is not None and right_cost is not None):
            cost_by_currency.setdefault(left_currency, []).append(right_cost - left_cost)
    result = {
        "control_arm": control_arm,
        "treatment_arm": treatment_arm,
        "matched_pairs": len(matched),
        "unmatched_runs": sum(len(group) for arms in pairs.values()
                              for group in arms.values()) - 2 * len(matched),
        "mcnemar": mcnemar_exact(control_only, treatment_only, both_success, both_fail)
        if matched else None,
        "numeric_differences": {},
        "total_cost_by_currency": {},
        "eadr_pairs": len(eadr_pairs),
        "delta_eadr": round(sum(eadr_pairs) / len(eadr_pairs), 4) if eadr_pairs else None,
    }
    for metric, values in numeric.items():
        result["numeric_differences"][metric] = _bootstrap(values)
    for currency, values in sorted(cost_by_currency.items()):
        result["total_cost_by_currency"][currency] = _bootstrap(values)
    return result


def _bootstrap(values: List[float], iterations: int = 2000,
               seed: int = 7) -> Dict[str, Any]:
    if len(values) < 2:
        return {"n": len(values), "mean": (values[0] if values else None),
                "low": None, "high": None,
                "reason": "paired bootstrap needs at least two pairs"}
    rng = random.Random(seed)
    means = []
    for _ in range(iterations):
        sample = [values[rng.randrange(len(values))] for _ in values]
        means.append(sum(sample) / len(sample))
    means.sort()
    return {
        "n": len(values),
        "mean": round(sum(values) / len(values), 4),
        "low": round(means[int(iterations * 0.025)], 4),
        "high": round(means[int(iterations * 0.975) - 1], 4),
        "boundary": "percentile interval over paired differences; descriptive only",
    }


def _cost_scope(runs: List[Dict[str, Any]], accepted: int) -> Dict[str, Any]:
    """Cost summary for one explicit run scope; never sums across currencies."""
    by_currency: Dict[str, List[float]] = {}
    missing: Dict[str, int] = {}
    unpriced: Dict[str, int] = {}
    for run in runs:
        currency = _currency(run)
        value = _numeric(run, "total_cost")
        if value is None:
            bucket = currency or "UNSPECIFIED"
            missing[bucket] = missing.get(bucket, 0) + 1
        elif not currency:
            unpriced["UNSPECIFIED"] = unpriced.get("UNSPECIFIED", 0) + 1
        else:
            by_currency.setdefault(currency, []).append(value)
    for name in list(missing) + list(unpriced):
        by_currency.setdefault(name, [])
    measured = sum(len(values) for values in by_currency.values())
    currencies = [name for name, values in by_currency.items()
                  if values or missing.get(name) or unpriced.get(name)]
    complete = (measured == len(runs) and len(currencies) == 1
                and currencies[0] != "UNSPECIFIED")
    total = round(sum(by_currency[currencies[0]]), 4) if complete else None
    return {
        "measured": measured, "missing": len(runs) - measured,
        "unpriced": sum(unpriced.values()), "complete": complete,
        "currency": currencies[0] if complete else None,
        "currencies": sorted(currencies), "total": total,
        "per_accepted_delivery": round(total / accepted, 4)
        if complete and accepted else None,
        "by_currency": {
            name: {"measured": len(values), "missing": missing.get(name, 0),
                   "unpriced": unpriced.get(name, 0),
                   "total": round(sum(values), 4) if values else None}
            for name, values in sorted(by_currency.items())
        },
    }


def _human_scope(runs: List[Dict[str, Any]], accepted: int) -> Dict[str, Any]:
    minutes = [value for value in (_numeric(run, "human_minutes") for run in runs)
               if value is not None]
    phases = [value for value in (_effort(run) for run in runs) if value is not None]
    phase_names = ("supervision", "confirmation", "rework", "acceptance")
    totals = {name: round(sum(row[name] for row in phases), 2) for name in phase_names} \
        if phases else {name: None for name in phase_names}
    complete = bool(phases) and len(phases) == len(runs)
    total = round(sum(minutes), 2) if minutes else None
    return {
        "measured": len(minutes), "missing": len(runs) - len(minutes),
        "total": total,
        "mean": round(total / len(minutes), 2) if total is not None else None,
        "per_accepted_delivery": round(total / accepted, 2)
        if total is not None and accepted else None,
        "effort_measured": len(phases), "effort_complete": complete,
        "effort_total": round(sum(totals.values()), 2) if complete else None,
        "effort_by_phase": totals,
        "effort_per_accepted_delivery": round(sum(totals.values()) / accepted, 2)
        if complete and accepted else None,
    }


def _group_runs(runs: List[Dict[str, Any]], key) -> Dict[str, List[Dict[str, Any]]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault(str(key(run)), []).append(run)
    return groups


def _scope_economics(runs: List[Dict[str, Any]],
                     scenarios: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    started = [run for run in runs if _started(run)]
    real = [run for run in started
            if run.get("environment", {}).get("input_class") == "real_authorized"]
    accepted = sum(1 for run in real
                   if _accepted_low_touch(run, scenarios.get(str(run.get("scenario_id")))))
    return {
        "started": len(started),
        "real_authorized_started": len(real),
        "accepted_deliveries": accepted,
        "cost": _cost_scope(real, accepted),
        "human_minutes": _human_scope(real, accepted),
    }


def _group(runs: List[Dict[str, Any]], scenarios: Dict[str, Dict[str, Any]],
           key) -> Dict[str, Any]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault(str(key(run)), []).append(run)
    output = {}
    for name, group in sorted(groups.items()):
        started = [run for run in group if _started(run)]
        service = _rate(sum(1 for run in started if _success(run)), len(started))
        real = [run for run in started
                if run.get("environment", {}).get("input_class") == "real_authorized"]
        accepted = sum(1 for run in real
                       if _accepted_low_touch(run, scenarios.get(str(run.get("scenario_id")))))
        output[name] = {
            "started": len(started),
            "service": service,
            "eadr": _rate(accepted, len(real)) if real else None,
        }
    return output


def summarize(runs: Iterable[Dict[str, Any]],
              scenarios: Optional[Dict[str, Dict[str, Any]]] = None,
              repetitions_for_pass_k: int = 3) -> Dict[str, Any]:
    scenarios = scenarios or {}
    all_rows = [run for run in runs if isinstance(run, dict)]
    rows = [run for run in all_rows if run.get("arm") != constants.HUMAN_BASELINE_ARM]
    started = [run for run in rows if _started(run)]
    service_successes = sum(1 for run in started if _success(run))
    real = [run for run in started
            if run.get("environment", {}).get("input_class") == "real_authorized"]
    accepted = sum(1 for run in real
                   if _accepted_low_touch(run, scenarios.get(str(run.get("scenario_id")))))
    human_values = [value for value in (_numeric(run, "human_minutes") for run in started)
                    if value is not None]
    quality_values = [value for value in (_numeric(run, "quality_score") for run in started)
                      if value is not None]
    cost_by_currency: Dict[str, List[float]] = {}
    cost_missing_by_currency: Dict[str, int] = {}
    cost_unpriced_by_currency: Dict[str, int] = {}
    for run in started:
        currency = _currency(run)
        value = _numeric(run, "total_cost")
        if value is None:
            bucket = currency or "UNSPECIFIED"
            cost_missing_by_currency[bucket] = cost_missing_by_currency.get(bucket, 0) + 1
        elif not currency:
            cost_unpriced_by_currency["UNSPECIFIED"] = (
                cost_unpriced_by_currency.get("UNSPECIFIED", 0) + 1)
        else:
            cost_by_currency.setdefault(currency, []).append(value)
    for currency in list(cost_missing_by_currency) + list(cost_unpriced_by_currency):
        cost_by_currency.setdefault(currency, [])
    measured_cost = sum(len(values) for values in cost_by_currency.values())
    currencies = [name for name, values in cost_by_currency.items()
                  if values or cost_missing_by_currency.get(name)
                  or cost_unpriced_by_currency.get(name)]
    cost_complete = (measured_cost == len(started) and len(currencies) == 1
                     and currencies[0] != "UNSPECIFIED")
    cost_total = (round(sum(cost_by_currency[currencies[0]]), 4)
                  if cost_complete else None)
    effort_phases = ("supervision", "confirmation", "rework", "acceptance")
    effort_values = [value for value in (_effort(run) for run in started)
                     if value is not None]
    effort_missing = len(started) - len(effort_values)
    effort_totals = {name: round(sum(row[name] for row in effort_values), 2)
                     for name in effort_phases} if effort_values else {
        name: None for name in effort_phases}
    effort_complete = bool(effort_values) and not effort_missing
    arms = _group(rows, scenarios, lambda run: run.get("arm") or "unknown")
    products = _group(rows, scenarios, lambda run: (run.get("product") or {}).get("name")
                      or "unknown")
    by_input = _group(rows, scenarios,
                      lambda run: run.get("environment", {}).get("input_class") or "unknown")
    by_host = _group(rows, scenarios,
                     lambda run: (run.get("host") or {}).get("name") or "unknown")
    by_case = _group(rows, scenarios, lambda run: run.get("case_id") or "unknown")
    economics = {
        "experiment": {
            "started": len(started),
            "real_authorized_started": len(real),
            "accepted_deliveries": accepted,
            "cost": _cost_scope(started, 0),
            "human_minutes": _human_scope(started, 0),
            "per_accepted_delivery_reason": "实验总成本覆盖所有已启动运行，"
                                            "不能除以只来自真实授权运行的接受交付数",
        },
        "by_arm": {arm: _scope_economics(group, scenarios)
                   for arm, group in _group_runs(rows, lambda run: run.get("arm") or "unknown").items()},
        "by_input_class": {
            name: _scope_economics(group, scenarios)
            for name, group in _group_runs(
                rows, lambda run: run.get("environment", {}).get("input_class") or "unknown").items()
        },
        "boundary": "单位交付成本只在同一实验臂、真实授权输入和已接受交付内相除；"
                    "实验总成本覆盖所有已启动运行，不能除以接受交付数。",
    }

    maturity = {}
    scenario_runs: Dict[str, List[Dict[str, Any]]] = {}
    for run in rows:
        scenario_runs.setdefault(str(run.get("scenario_id") or ""), []).append(run)
    for scenario_id, group in sorted(scenario_runs.items()):
        scenario = scenarios.get(scenario_id) or {}
        maturity[scenario_id] = lifecycle.project_maturity(
            group, _external_receipt_required(scenario))

    eadr = _rate(accepted, len(real)) if real else None
    observed_arms = {run.get("arm") for run in all_rows}
    comparisons = {
        kind: paired_compare(all_rows, left, right, scenarios=scenarios)
        for left, right, kind in constants.COMPARISONS
        if {left, right} <= observed_arms or kind in ("user_increment", "capability_barrier")
    }
    paired = comparisons["user_increment"]
    delta = paired["delta_eadr"]
    enhanced_delta = comparisons["capability_barrier"]["delta_eadr"]
    return {
        "schema": SCHEMA,
        "scope": {
            "runs": len(rows),
            "started": len(started),
            "real_authorized_started": len(real),
            "synthetic_or_demo_started": len(started) - len(real),
            "input_classes": sorted({run.get("environment", {}).get("input_class")
                                     for run in rows}),
        },
        "service": _rate(service_successes, len(started)),
        "eadr": eadr,
        "eadr_reason": None if eadr is not None else
                       "没有真实授权、已开始且被用户接受的运行；EADR 保持 null，不按 0% 计",
        "delta_eadr": delta,
        "delta_eadr_reason": None if delta is not None else
                            "control/treatment 两臂缺少可比的真实授权运行",
        "delta_eadr_vs_enhanced": enhanced_delta,
        "delta_eadr_vs_enhanced_reason": None if enhanced_delta is not None else
                                        "增强基线（host_plus_external）与 OVO 臂缺少可比的真实授权运行",
        "by_arm": arms,
        "by_product": products,
        "by_input_class": by_input,
        "by_host": by_host,
        "by_case": by_case,
        "economics": economics,
        "pass_k": pass_k(rows, repetitions_for_pass_k),
        "paired": paired,
        "comparisons": comparisons,
        "maturity": maturity,
        "quality": {
            "measured": len(quality_values),
            "mean": round(sum(quality_values) / len(quality_values), 2)
            if quality_values else None,
        },
        "human_minutes": {
            "measured": len(human_values),
            "missing": len(started) - len(human_values),
            "total": round(sum(human_values), 2) if human_values else None,
            "mean": round(sum(human_values) / len(human_values), 2)
            if human_values else None,
            "per_accepted_delivery": None,
            "per_accepted_delivery_reason": "总体人工时间覆盖所有实验臂；"
                                            "接受交付只来自真实授权运行，不能直接相除",
        },
        "human_effort": {
            "measured": len(effort_values),
            "missing": effort_missing,
            "complete": effort_complete,
            "by_phase": effort_totals,
            "total": round(sum(effort_totals.values()), 2)
            if effort_complete else None,
            "rework_minutes": effort_totals["rework"],
            "per_accepted_delivery": None,
            "per_accepted_delivery_reason": "总体人工阶段覆盖所有实验臂；"
                                            "接受交付只来自真实授权运行，不能直接相除",
            "reason": None if effort_complete else
                      "人工投入不是每次都记录；缺失记录不按 0 分钟补全",
        },
        "cost": {
            "measured": measured_cost,
            "missing": len(started) - measured_cost,
            "unpriced": sum(cost_unpriced_by_currency.values()),
            "complete": cost_complete,
            "currency": currencies[0] if cost_complete else None,
            "currencies": sorted(currencies),
            "total": cost_total,
            "per_accepted_delivery": None,
            "per_accepted_delivery_reason": "总体成本覆盖所有实验臂；"
                                            "接受交付只来自真实授权运行，不能直接相除",
            "by_currency": {
                name: {
                    "measured": len(values),
                    "missing": cost_missing_by_currency.get(name, 0),
                    "unpriced": cost_unpriced_by_currency.get(name, 0),
                    "total": round(sum(values), 4) if values else None,
                }
                for name, values in sorted(cost_by_currency.items())
            },
            "reason": None if cost_complete else
                      "成本只按币种分别统计；跨币种不求和，缺失币种或成本的记录不进入单位成本",
        },
        "guardrails": {
            "failed_gates": sum(1 for run in rows if lifecycle.has_failed_gate(run)),
            "uncertain_gates": sum(1 for run in rows if lifecycle.has_uncertain_gate(run)),
            "expired_evidence": sum(1 for run in rows
                                    if run.get("evidence_status") == "EXPIRED"),
            "open_failures": sum(len(run.get("failure_ids") or []) for run in rows),
        },
        "axes": lifecycle.summarize_axes(rows),
        "boundary": BOUNDARY,
    }


__all__ = ["SCHEMA", "BOUNDARY", "pass_k", "mcnemar_exact", "paired_compare",
           "summarize"]
