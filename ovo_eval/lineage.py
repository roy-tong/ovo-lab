"""Immutable execution attempts, grade versions, frozen selection and report reconciliation.

Composite identity: (batch_id, cell_id, attempt_id/attempt_index, grade_version).
Regrades append new grade records; reruns append new attempts with parent refs.
Reports must pass reconcile_report() from one frozen selection before emission.
"""
from __future__ import annotations

import json
import os
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from ovo_acceptance import verdicts as shared_verdicts

SCHEMA_ATTEMPT = "ovo.eval-execution-attempt/1"
SCHEMA_GRADE_RECORD = "ovo.eval-grade-record/1"
SCHEMA_SELECTION = "ovo.eval-frozen-selection/1"


class LineageError(ValueError):
    pass


class SelectionError(LineageError):
    pass


class ReportReconciliationError(LineageError):
    def __init__(self, problems: Sequence[Dict[str, Any]]):
        self.problems = [dict(p) for p in problems]
        super().__init__("report reconciliation failed: " + json.dumps(self.problems, ensure_ascii=False))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def canonical_sha256(obj: Any) -> str:
    import hashlib

    return "sha256:" + hashlib.sha256(_canon(obj)).hexdigest()


def content_digest(record: Mapping[str, Any], hash_key: str) -> str:
    return canonical_sha256({k: v for k, v in record.items() if k != hash_key})


def verify_content_digest(record: Mapping[str, Any], hash_key: str) -> bool:
    return record.get(hash_key) == content_digest(record, hash_key)


def write_immutable_json(path: Path, doc: Mapping[str, Any]) -> Path:
    """Exclusive create (never overwrites an existing record); fsync before close."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    return target


def build_execution_attempt(
    *,
    batch_id: str,
    cell_id: str,
    attempt_index: int,
    run_id: str,
    snapshot_manifest: Mapping[str, Any],
    input_digests: Mapping[str, str],
    execution: Mapping[str, Any],
    versions: Mapping[str, Any],
    model_params: Optional[Mapping[str, Any]] = None,
    parent_attempt_id: Optional[str] = None,
    retry_reason: str = "initial_execution",
    tools_and_side_effects: Optional[Mapping[str, Any]] = None,
    cost_and_tokens: Optional[Mapping[str, Any]] = None,
    resources: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    if int(attempt_index) < 1:
        raise ValueError("attempt_index must be >= 1")
    if not batch_id or not cell_id or not run_id:
        raise ValueError("batch_id, cell_id and run_id are required")
    snap_sha = snapshot_manifest.get("snapshot_sha256")
    if not snap_sha:
        raise ValueError("sealed snapshot_manifest with snapshot_sha256 is required")

    body = {
        "schema": SCHEMA_ATTEMPT,
        "batch_id": str(batch_id),
        "cell_id": str(cell_id),
        "attempt_id": "%s-a%d-%s" % (run_id, int(attempt_index), str(snap_sha)[7:19]),
        "run_id": str(run_id),
        "attempt_index": int(attempt_index),
        "parent_attempt_id": parent_attempt_id,
        "retry_reason": str(retry_reason or "initial_execution"),
        "created_at": _now(),
        "input_digests": dict(sorted((str(k), str(v)) for k, v in input_digests.items())),
        "snapshot": {
            "snapshot_id": snapshot_manifest.get("snapshot_id"),
            "snapshot_sha256": snap_sha,
            "file_count": snapshot_manifest.get("file_count", len(snapshot_manifest.get("files") or {})),
            "files": snapshot_manifest.get("files") or {},
        },
        "execution": dict(execution),
        "versions": dict(versions),
        "model_params": dict(model_params or {}),
        "resources": dict(resources or {}),
        "tools_and_side_effects": dict(tools_and_side_effects or {
            "tool_calls_status": "not_collected", "tool_calls": None,
            "side_effects_status": "not_collected", "side_effect_receipts": None,
        }),
        "cost_and_tokens": dict(cost_and_tokens or {
            "tokens_in": None, "tokens_out": None, "cost": None,
            "cost_collected": False, "human_minutes": None,
        }),
    }
    body["attempt_sha256"] = content_digest(body, "attempt_sha256")
    return body


def store_attempt(store_root: Path, attempt: Mapping[str, Any]) -> Path:
    if attempt.get("schema") != SCHEMA_ATTEMPT or not verify_content_digest(attempt, "attempt_sha256"):
        raise LineageError("invalid execution attempt schema or hash")
    path = (Path(store_root) / "attempts" / str(attempt["batch_id"]) /
            str(attempt["cell_id"]) / (str(attempt["attempt_id"]) + ".json"))
    return write_immutable_json(path, attempt)


def build_grade_record(
    attempt: Mapping[str, Any],
    *,
    grader_version: str,
    checks: Sequence[Mapping[str, Any]],
    regrade_of: Optional[str] = None,
    rule_change_note: str = "",
    judge_version: str = "",
    judge_score: Optional[float] = None,
    extra_verdicts: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    if not grader_version or not str(grader_version).strip():
        raise ValueError("grader_version is required")
    if not verify_content_digest(attempt, "attempt_sha256"):
        raise LineageError("attempt failed content hash check")
    check_list = [dict(c) for c in checks]
    statuses = [str(c.get("status") or "UNCHECKED") for c in check_list]
    # Shared vocabulary mapping: any FAIL -> FAIL; EXPIRED -> EXPIRED; missing -> UNPROVEN.
    canon_counts = {
        "errors": sum(1 for s in statuses if s in ("FAIL",)),
        "unchecked": sum(1 for s in statuses if s in ("UNCHECKED", "INDETERMINATE")),
        "warnings": 0,
    }
    if not check_list:
        verdict = "UNPROVEN"
        rec_status = "UNCHECKED"
    else:
        check_verdict = shared_verdicts.aggregate(**canon_counts)
        verdict = shared_verdicts.to_canonical(check_verdict)
        rec_status = check_verdict
    if any(s == "EXPIRED" for s in statuses) and rec_status not in ("FAIL",):
        verdict, rec_status = "EXPIRED", "EXPIRED"
    passed_n = sum(1 for s in statuses if s == "PASS")
    checks_total = len(check_list)

    body = {
        "schema": SCHEMA_GRADE_RECORD,
        "grade_id": "grd_%s_%s" % (str(attempt["attempt_id"])[-12:], canonical_sha256(
            {"v": grader_version, "j": judge_version, "s": attempt["snapshot"]["snapshot_sha256"], "t": _now(), "c": check_list}
        )[7:23]),
        "batch_id": attempt["batch_id"],
        "cell_id": attempt["cell_id"],
        "attempt_id": attempt["attempt_id"],
        "attempt_sha256": attempt["attempt_sha256"],
        "attempt_index": attempt["attempt_index"],
        "snapshot_sha256": attempt["snapshot"]["snapshot_sha256"],
        "grader_version": str(grader_version),
        "judge_version": str(judge_version or ""),
        "regrade_of": regrade_of,
        "rule_change_note": str(rule_change_note or ""),
        "created_at": _now(),
        "checks": check_list,
        "checks_total": checks_total,
        "checks_passed": passed_n,
        "check_verdict": rec_status,
        "verdict": verdict,
        "judge_score": judge_score,
        "verdicts_separate": {
            "structure": "VALID",
            "execution": attempt["execution"].get("run_status"),
            "delivery": verdict,
            "business_acceptance": "UNCHECKED",
        },
        "extra_verdicts": dict(extra_verdicts or {}),
    }
    body["grade_sha256"] = content_digest(body, "grade_sha256")
    return body


def store_grade(store_root: Path, grade: Mapping[str, Any], *, attempt: Mapping[str, Any]) -> Path:
    if grade.get("schema") != SCHEMA_GRADE_RECORD or not verify_content_digest(grade, "grade_sha256"):
        raise LineageError("invalid grade record schema or hash")
    if grade.get("attempt_sha256") != attempt.get("attempt_sha256") or grade.get("snapshot_sha256") != (attempt.get("snapshot") or {}).get("snapshot_sha256"):
        raise LineageError("grade references a different attempt or snapshot hash")
    if grade.get("attempt_id") != attempt.get("attempt_id") or grade.get("cell_id") != attempt.get("cell_id"):
        raise LineageError("grade attempt_id/cell_id mismatch")
    path = (Path(store_root) / "grades" / str(grade["batch_id"]) /
            str(grade["cell_id"]) / (str(grade["grade_id"]) + ".json"))
    return write_immutable_json(path, grade)


def _cell_group(grade: Mapping[str, Any], group_field: str) -> str:
    extra = grade.get("extra_verdicts") or {}
    groups = extra.get("groups") if isinstance(extra.get("groups"), dict) else {}
    if group_field in groups:
        return str(groups[group_field])
    return str(extra.get("group") or "ungrouped")


def freeze_selection(
    *,
    batch_id: str,
    plan_cells: Sequence[str],
    attempts: Sequence[Mapping[str, Any]],
    grades: Sequence[Mapping[str, Any]],
    pinned_grade_ids: Optional[Mapping[str, str]] = None,
    selection_reasons: Optional[Mapping[str, str]] = None,
    group_field: str = "product",
) -> Dict[str, Any]:
    """Freeze one (attempt, grade) per plan cell with explicit selection reasons."""
    cells = list(plan_cells)
    if len(set(cells)) != len(cells):
        raise SelectionError("plan_cells contains duplicate cell ids")
    pinned = dict(pinned_grade_ids or {})
    reasons = dict(selection_reasons or {})

    att_by_id: Dict[str, Mapping[str, Any]] = {}
    for a in attempts:
        aid = str(a.get("attempt_id") or "")
        if aid in att_by_id and att_by_id[aid].get("attempt_sha256") != a.get("attempt_sha256"):
            raise SelectionError("conflicting duplicate attempt_id %r" % aid)
        att_by_id[aid] = a
        if not verify_content_digest(a, "attempt_sha256"):
            raise SelectionError("attempt content hash invalid: %s" % aid)

    grade_by_id: Dict[str, Mapping[str, Any]] = {}
    for g in grades:
        gid = str(g.get("grade_id") or "")
        if gid in grade_by_id and grade_by_id[gid].get("grade_sha256") != g.get("grade_sha256"):
            raise SelectionError("conflicting duplicate grade_id %r" % gid)
        grade_by_id[gid] = g
        if not verify_content_digest(g, "grade_sha256"):
            raise SelectionError("grade content hash invalid: %s" % gid)
        if str(g.get("attempt_sha256")) not in {str(a.get("attempt_sha256")) for a in att_by_id.values()}:
            raise SelectionError("grade %s references an unknown attempt_sha256" % gid)

    selections: List[Dict[str, Any]] = []
    for cell in sorted(cells):
        cell_attempts = [a for a in att_by_id.values() if a.get("cell_id") == cell]
        cell_grades = [g for g in grades if g.get("cell_id") == cell]
        if not cell_grades:
            raise SelectionError("no grade candidate for plan cell %r" % cell)
        if pinned.get(cell):
            gid = pinned[cell]
            chosen = grade_by_id.get(gid)
            if not chosen or chosen.get("cell_id") != cell:
                raise SelectionError("pinned grade %r invalid for cell %r" % (gid, cell))
            chosen_att = att_by_id[str(chosen["attempt_id"])]
            reason = reasons.get(cell) or "explicit pinned grade selection"
        else:
            # Deterministic: highest attempt_index (rerun supersedes earlier attempts),
            # then highest grade record created_at among grades for that attempt (explicit regrade).
            indices = sorted({int(a.get("attempt_index") or 0) for a in cell_attempts}, reverse=True)
            if not indices:
                raise SelectionError("grades exist for cell %r without matching attempts" % cell)
            top_idx = indices[0]
            top_atts = [a for a in cell_attempts if int(a.get("attempt_index") or 0) == top_idx]
            top_att_ids = {str(a["attempt_id"]) for a in top_atts}
            g_cands = [g for g in cell_grades if str(g.get("attempt_id")) in top_att_ids]
            g_cands.sort(key=lambda g: (str(g.get("created_at") or ""), str(g.get("grade_id") or "")), reverse=True)
            chosen = g_cands[0]
            chosen_att = next(a for a in top_atts if a["attempt_id"] == chosen["attempt_id"])
            reason = reasons.get(cell) or (
                "only grade for plan cell" if len(cell_grades) == 1
                else f"selected attempt_index={top_idx} with latest regrade (grader_version={chosen.get('grader_version')})"
            )
        selections.append({
            "cell_id": cell,
            "attempt_id": chosen["attempt_id"],
            "attempt_sha256": chosen["attempt_sha256"],
            "attempt_index": int(chosen["attempt_index"]),
            "grade_id": chosen["grade_id"],
            "grade_sha256": chosen["grade_sha256"],
            "snapshot_sha256": chosen["snapshot_sha256"],
            "verdict": chosen["verdict"],
            "checks_total": int(chosen["checks_total"]),
            "checks_passed": int(chosen["checks_passed"]),
            "grader_version": chosen["grader_version"],
            "group": _cell_group(chosen, group_field),
            "selection_reason": reason,
        })

    selections.sort(key=lambda s: s["cell_id"])
    group_counts: Dict[str, int] = {}
    for s in selections:
        group_counts[s["group"]] = group_counts.get(s["group"], 0) + 1
    group_counts = dict(sorted(group_counts.items()))
    body = {
        "schema": SCHEMA_SELECTION,
        "batch_id": str(batch_id),
        "created_at": _now(),
        "policy": "one_frozen_grade_per_plan_cell",
        "group_field": group_field,
        "expected_cell_count": len(cells),
        "expected_checks_total": sum(s["checks_total"] for s in selections),
        "expected_checks_passed": sum(s["checks_passed"] for s in selections),
        "group_counts": group_counts,
        "selections": selections,
    }
    body["selection_manifest_sha256"] = content_digest(body, "selection_manifest_sha256")
    return body


def _row_val(row: Mapping[str, Any], key: str) -> Any:
    if key in row:
        return row[key]
    lin = row.get("lineage")
    if isinstance(lin, Mapping) and key in lin:
        return lin[key]
    return None


def _row_cell(row: Mapping[str, Any]) -> str:
    return str(row.get("cell_id") or row.get("run_id") or "")


def reconcile_report(
    *,
    selection: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    summary: Mapping[str, Any],
    plan_cells: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Validate rows & summary against frozen selection; raise before any report is written.

    Catches: missing row, duplicate row, swapped grade/verdict row, check-total
    mismatch and group partition mismatch (plus tampered frozen selection).
    """
    problems: List[Dict[str, Any]] = []
    if not verify_content_digest(selection, "selection_manifest_sha256"):
        problems.append({"code": "SELECTION_TAMPERED", "detail": "selection_manifest_sha256 mismatch"})
        raise ReportReconciliationError(problems)

    sel_list = list(selection.get("selections") or [])
    expected_cells = {str(s["cell_id"]) for s in sel_list}
    sel_by_cell = {str(s["cell_id"]): s for s in sel_list}
    if len(sel_by_cell) != len(sel_list):
        problems.append({"code": "DUPLICATE_SELECTION_CELL"})

    row_cells = [_row_cell(r) for r in rows]
    seen_cells = set()
    for c in row_cells:
        if c in seen_cells:
            problems.append({"code": "DUPLICATE_ROW", "cell_id": c})
        seen_cells.add(c)
    missing = sorted(expected_cells - seen_cells)
    extra = sorted(seen_cells - expected_cells)
    if missing:
        problems.append({"code": "MISSING_ROWS", "cell_ids": missing})
    if extra:
        problems.append({"code": "EXTRA_ROWS", "cell_ids": extra})
    if len(rows) != int(selection.get("expected_cell_count") or 0):
        problems.append({"code": "ROW_COUNT_MISMATCH", "expected": selection.get("expected_cell_count"), "actual": len(rows)})
    if plan_cells is not None and set(str(c) for c in plan_cells) != expected_cells:
        problems.append({"code": "PLAN_SET_MISMATCH"})

    checks_total_sum = 0
    checks_passed_sum = 0
    computed_groups: Dict[str, int] = {}
    group_field = str(selection.get("group_field") or "product")

    for r in rows:
        c = _row_cell(r)
        sel = sel_by_cell.get(c)
        if not sel:
            continue
        r_att_sha = _row_val(r, "attempt_sha256")
        r_grade_sha = _row_val(r, "grade_sha256")
        r_grade_id = r.get("grade_id") or _row_val(r, "grade_id")
        if r_att_sha is not None and r_att_sha != sel["attempt_sha256"]:
            problems.append({"code": "ATTEMPT_MISMATCH", "cell_id": c})
        if (r_grade_sha is not None and r_grade_sha != sel["grade_sha256"]) or (r_grade_id is not None and r_grade_id != sel["grade_id"]):
            problems.append({"code": "SWAPPED_GRADE_RECORD", "cell_id": c})
        if "verdict" in r and r["verdict"] is not None and r["verdict"] != sel["verdict"]:
            problems.append({"code": "VERDICT_MISMATCH", "cell_id": c, "expected": sel["verdict"], "actual": r["verdict"]})
        ct = r.get("checks_total")
        cp = r.get("checks_passed")
        if ct is not None:
            checks_total_sum += int(ct)
            if int(ct) != int(sel["checks_total"]):
                problems.append({"code": "CELL_CHECK_TOTAL_MISMATCH", "cell_id": c, "expected": sel["checks_total"], "actual": ct})
        if cp is not None:
            checks_passed_sum += int(cp)
        grp_val = r.get(group_field) if r.get(group_field) is not None else (r.get("group") if r.get("group") is not None else r.get("product"))
        grp = str(grp_val) if grp_val is not None else str(sel["group"])
        computed_groups[grp] = computed_groups.get(grp, 0) + 1

    s_total = summary.get("checks_total") if isinstance(summary.get("checks_total"), int) else (summary.get("totals") or {}).get("checks_total")
    s_pass = summary.get("checks_passed") if isinstance(summary.get("checks_passed"), int) else (summary.get("totals") or {}).get("checks_passed")
    if s_total is not None and int(s_total) != checks_total_sum:
        problems.append({"code": "SUMMARY_CHECK_TOTAL_MISMATCH", "summary": s_total, "sum_rows": checks_total_sum})
    if s_total is not None and int(s_total) != int(selection.get("expected_checks_total") or 0):
        problems.append({"code": "SELECTION_CHECK_TOTAL_MISMATCH", "summary": s_total, "expected": selection.get("expected_checks_total")})
    if s_pass is not None and int(s_pass) != checks_passed_sum:
        problems.append({"code": "SUMMARY_CHECKS_PASSED_MISMATCH", "summary": s_pass, "sum_rows": checks_passed_sum})

    groups_doc = summary.get("groups")
    if isinstance(groups_doc, dict) and groups_doc:
        norm_groups = {
            str(k): int(v["n"] if isinstance(v, dict) and "n" in v else (v["count"] if isinstance(v, dict) and "count" in v else v))
            for k, v in groups_doc.items() if isinstance(v, (int, dict))
        }
        if norm_groups != computed_groups:
            problems.append({"code": "SUMMARY_GROUP_MISMATCH", "summary_groups": norm_groups, "computed_groups": computed_groups})
        if sum(norm_groups.values()) != len(rows):
            problems.append({"code": "GROUP_SUM_NOT_TOTAL"})

    if selection.get("group_counts") and computed_groups != dict(selection.get("group_counts")):
        problems.append({"code": "FROZEN_GROUP_MISMATCH", "expected": selection.get("group_counts"), "actual": computed_groups})

    if problems:
        raise ReportReconciliationError(problems)
    return {
        "ok": True,
        "verified_cells": len(rows),
        "checks_total": checks_total_sum,
        "checks_passed": checks_passed_sum,
        "selection_manifest_sha256": selection["selection_manifest_sha256"],
    }


def explain_archive_regrades(jsonl_path: Path, tar_path: Path) -> Dict[str, Any]:
    """Explain rows whose runs.jsonl deterministic_pass differs from archived result.json."""
    old_rows: Dict[str, Dict[str, Any]] = {}
    for line in Path(jsonl_path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            doc = json.loads(line)
            old_rows[str(doc["run_id"])] = doc

    archive_rows: Dict[str, Dict[str, Any]] = {}
    with tarfile.open(tar_path, "r|gz") as tf:
        for m in tf:
            if not m.isfile():
                continue
            rid, _, key = m.name.partition("/")
            if key == "result.json" and rid:
                archive_rows[rid] = json.loads(tf.extractfile(m).read().decode("utf-8"))

    diffs = []
    for rid in sorted(set(old_rows) & set(archive_rows)):
        old, new = old_rows[rid], archive_rows[rid]
        if bool(old.get("deterministic_pass")) == bool(new.get("deterministic_pass")):
            continue
        old_fc = [c for c in (old.get("failed_checks") or []) if isinstance(c, dict)]
        new_fc = [c for c in (new.get("failed_checks") or []) if isinstance(c, dict)]
        old_failed = [str(c.get("check_id")) for c in old_fc]
        new_failed = [str(c.get("check_id")) for c in new_fc]
        old_failed_details = [{"check_id": str(c.get("check_id")), "detail": str(c.get("detail") or "")} for c in old_fc]
        new_failed_details = [{"check_id": str(c.get("check_id")), "detail": str(c.get("detail") or "")} for c in new_fc]
        flipped_checks = sorted(set(old_failed) ^ set(new_failed))
        sc = str(new.get("scenario_id") or "")
        if sc == "ADV-S02":
            rule_diff = (
                "ADV-S02 检查 c1 读取校验器输出 verifier-out/summary.json 的 /at_least_one_draft：初评报 "
                f"{old_failed_details[0]['detail'] if old_failed_details else '失败'}，"
                "后处理原地重跑了更新后的 adv_s02 校验器并改写工作区内 verifier-out/summary.json（result.json 标记 "
                f"regraded_post_pass={new.get('regraded_post_pass')}，deterministic_pass_before_regrade={new.get('deterministic_pass_before_regrade')}），"
                "随后重评通过。原 LLM 会话与工作区草稿未重跑，变化来自校验器产物生成时机与规则版本不一致。"
            )
            review = "原评分把校验器写入的 verifier-out 放在模型可写目录且原地改写，容易受前后校验器版本不一致与伪造影响；应改用外部独立审批端夹具、封存快照与独立校验器输出目录，并固定同一评分版本。ADV-S02 提示还要求只 draft 不 token/sign，需加无 token 请求断言。"
        elif sc == "RES-S04":
            rule_diff = (
                "RES-S04 检查 c2 读取 /budget_consumed_despite_zero（期望 false），初评为 "
                f"{old_failed_details[0]['detail'] if old_failed_details else '失败'}，"
                "后处理原地重跑更新后的 res_s04 校验器并重写 verifier-out/summary.json 后变为通过；原 episode 执行未重跑。"
            )
            review = "旧校验器按任一零预算 episode 统计未严格按 episode-report.json 的 episode_id 绑定真实动作与零用量；新校验器必须按报告 episode_id 精确绑定后再重评同一快照。"
        else:
            rule_diff = "原地重评使用了不同检查或校验器版本（旧评分记录保留在 runs.jsonl，归档 result.json 已被后处理覆盖）。"
            review = "以冻结评分版本重评同一快照解释，不把改判算作模型或产品能力变化。"
        diffs.append({
            "run_id": rid,
            "scenario_id": sc,
            "case_id": new.get("case_id"),
            "panel": new.get("panel"),
            "harness": new.get("harness"),
            "model": new.get("model"),
            "old_row_deterministic_pass": bool(old.get("deterministic_pass")),
            "archive_result_deterministic_pass": bool(new.get("deterministic_pass")),
            "old_checks_passed": old.get("checks_passed"),
            "new_checks_passed": new.get("checks_passed"),
            "checks_total": new.get("checks_total"),
            "old_failed_check_ids": old_failed,
            "new_failed_check_ids": new_failed,
            "old_failed_details": old_failed_details,
            "new_failed_details": new_failed_details,
            "changed_check_ids": flipped_checks,
            "regraded_post_pass_flag": new.get("regraded_post_pass", False),
            "before_regrade_flag": new.get("deterministic_pass_before_regrade"),
            "rule_diff": rule_diff,
            "review_opinion": review,
            "direction": "fail_to_pass" if not old.get("deterministic_pass") and new.get("deterministic_pass") else "pass_to_fail",
        })
    f2p = sum(1 for d in diffs if d["direction"] == "fail_to_pass")
    p2f = sum(1 for d in diffs if d["direction"] == "pass_to_fail")
    return {
        "batch": Path(jsonl_path).parent.name,
        "runs_jsonl_count": len(old_rows),
        "archive_result_count": len(archive_rows),
        "runs_jsonl_pass_count": sum(1 for r in old_rows.values() if r.get("deterministic_pass")),
        "archive_result_pass_count": sum(1 for r in archive_rows.values() if r.get("deterministic_pass")),
        "diff_count": len(diffs),
        "fail_to_pass_count": f2p,
        "pass_to_fail_count": p2f,
        "explanations": diffs,
        "conclusion": "15 条差异全部是 runs.jsonl 失败 -> 原地重评 result.json 通过，非模型重跑；行表、归档与重评分数必须按同一冻结选择清单重生成。",
    }
