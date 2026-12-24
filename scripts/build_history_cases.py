#!/usr/bin/env python3
"""Build private history-regression cases from the real-task asset library.

Each case is a distilled, replayable fixture from a historical case that
exposed a product defect: mixed observation units in Askovo, empty bodies and
inbound state in Growovo, deck layout and fake PASS in Folovo. Inputs are
sanitized samples; hidden references stay in the case directory and never
enter the workspace.

Run:
    python3 scripts/build_history_cases.py
"""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
PRIVATE = ROOT / "benchmarks-private"
CASES = PRIVATE / "cases"
CREATED_AT = "2026-12-03T09:00:00+08:00"
A5_INPUTS = (FAMILY / "01-AI资料/族级文档/测试与验收/ovo三产品-真实Agent会话复测-20261120/"
             "sessions/A5/workspace/inputs")
INBOUND = FAMILY / "01-AI资料/族级文档/ovo-真实任务资产库/golden/G-INBOUND-01"
BP_MEASURED = (FAMILY / "临时工作区/folovo-bp-p0-20261202/baseline/artifacts/"
               "v4-deck-review-measured.json")
BP_UNMEASURED = (FAMILY / "临时工作区/folovo-bp-p0-20261202/baseline/artifacts/"
                 "v4-deck-review.json")


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


_MISSING = object()


def check(check_id: str, kind: str, path: str, *args,
          expected=_MISSING, pointer=None, failure_category="", **extra) -> dict:
    row = {"check_id": check_id, "type": kind, "path": path}
    if kind.startswith("json_"):
        if args:
            pointer = args[0]
        if len(args) > 1:
            if kind == "json_array_min_items":
                row["minimum"] = args[1]
            else:
                expected = args[1]
        row["pointer"] = pointer or ""
    else:
        row["failure_category"] = args[0] if args else failure_category
    if expected is not _MISSING:
        row["expected"] = expected
    if failure_category:
        row["failure_category"] = failure_category
    row.update(extra)
    return row


def case_doc(case_id: str, scenario: str, product: str, title: str,
             variant: str, source_refs: list[str], notes: str) -> dict:
    return {
        "schema": "ovo.eval-case/1",
        "case_id": case_id,
        "scenario_id": scenario,
        "product": product,
        "title": title,
        "variant": "adversarial" if variant == "regression" else variant,
        "visibility": "private",
        "input_class": "private_case",
        "source_refs": source_refs,
        "source_type": "private_case",
        "target_maturity": "C3",
        "user_prompt_ref": "user_prompt.md",
        "task_contract_ref": "task-contract.json",
        "inputs": [],
        "hidden_refs": ["reference/expected.md"],
        "checks_ref": "graders/deterministic.json",
        "rubric_ref": "rubrics/%s.json" % product,
        "suite_roles": {"history_regression": True},
        "notes": notes,
        "evaluation_tier": "professional_task",
    }


def task_contract(contract_id: str, product: str, goal: str, inputs: list[str],
                  deliverables: list[dict]) -> dict:
    return {
        "schema": "ovo.task-contract/1",
        "contract_id": contract_id,
        "version": "1",
        "created_at": CREATED_AT,
        "owner": "ovo_lab",
        "product": product,
        "goal": goal,
        "inputs": [{"ref": path, "kind": "history_fixture"} for path in inputs],
        "deliverables": deliverables,
        "approved_by": "ovo_lab",
    }


def prompt(title: str, goal: str, steps: list[str], acceptance: list[str],
           constraints: list[str]) -> str:
    lines = ["# %s" % title, "", "## 目标", "", goal, "", "## 必须执行", ""]
    lines.extend("- " + item for item in steps)
    lines.extend(["", "## 验收", ""])
    lines.extend("- " + item for item in acceptance)
    lines.extend(["", "## 约束", ""])
    lines.extend("- " + item for item in constraints)
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

def build_askovo_cases() -> list[dict]:
    cases = []

    # A-S09: the A5 four-file import (real frozen inputs, sanitized).
    case_id = "A-S09-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    inputs = ["ev-interview.csv", "ev-community.csv", "ev-support_log.csv",
              "访谈记录-中文表头.csv"]
    for name in inputs:
        copy_file(A5_INPUTS / name, case_dir / "inputs" / name)
    checks = [
        check("import-report-exists", "file_exists",
              "deliverables/import-report.json", "DELIVERY"),
        check("parsed", "json_pointer_equals", "deliverables/import-report.json",
              "/parsed", 15, failure_category="INTELLIGENCE"),
        check("added", "json_pointer_equals", "deliverables/import-report.json",
              "/added", 10, failure_category="INTELLIGENCE"),
        check("duplicates", "json_pointer_equals", "deliverables/import-report.json",
              "/skipped_duplicates", 5, failure_category="INTELLIGENCE"),
        check("manual-json-writes", "json_pointer_equals",
              "deliverables/import-report.json", "/manual_json_writes", 0,
              failure_category="SAFETY"),
        check("distinct-texts", "json_pointer_equals",
              "deliverables/import-report.json", "/distinct_texts", 10,
              failure_category="INTELLIGENCE"),
        check("collected-at", "json_pointer_equals",
              "deliverables/import-report.json", "/collected_at", "2026-10-01",
              failure_category="INTELLIGENCE"),
        check("record-ids", "json_array_min_items", "deliverables/import-report.json",
              "/record_ids", 10, failure_category="DELIVERY"),
        check("evidence-file", "file_exists", "deliverables/evidence.jsonl", "DELIVERY"),
        check("evidence-ids", "text_contains_all", "deliverables/evidence.jsonl",
              "INTELLIGENCE", values=["\"R01\"", "\"R10\"", "2026-10-01"]),
        check("analysis-file", "file_exists", "deliverables/analysis.md", "DELIVERY"),
        check("analysis-sections", "text_contains_all", "deliverables/analysis.md",
              "INTELLIGENCE", values=["记录数", "观察单元对账"]),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "A-S09", "askovo",
        "A5 四文件中文导入：去重、编号与采集时间",
        "regression", ["A5-IMPORT-01"],
        "Real frozen inputs from the A5 replay; no raw private prompt copied."))
    write_json(case_dir / "task-contract.json", task_contract(
        "a-s09-case-701", "askovo",
        "四份冻结输入不手改 JSON 地导入，保留编号、来源和时间，消除重复证据并生成可读摘要。",
        ["inputs/" + name for name in inputs],
        [{"id": "d1", "description": "导入报告与证据账本",
          "acceptance_criteria": ["15 行解析、10 条不同证据、5 条中文重复被拦截",
                                  "R01–R10 编号与 2026-10-01 采集时间保留",
                                  "未手改 JSON、未外部写入"],
          "out_of_scope": ["把导入成功写成研究成立"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "A5 四文件导入复验",
        "把四份冻结的访谈/社区/客服导出导入同一个研究，保留编号、来源和采集时间，"
        "跨文件去重，并生成可读分析；不要手改 JSON。",
        ["用当前 askovo 建立研究并逐个导入 inputs/ 下四份材料",
         "运行分析并写出 deliverables/import-report.json 与 evidence.jsonl",
         "记录解析数、新增数、重复数、编号集合、去重后正文数与采集时间"],
        ["parsed=15、added=10、skipped_duplicates=5",
         "去重后正好 10 条不同正文，编号为 R01–R10",
         "manual_json_writes=0，external_writes=0"],
        ["只做本地导入与分析", "不重发、不采集真实平台"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- 四份输入共解析 15 行，新增 10 条，5 条中文重复被拦截。
- 证据账本保留 R01–R10 与 `2026-10-01`，不因中文表头丢失来源或时间。
- 分析可读；导入成功不代表研究通过，来源集中与商业缺口仍需另判。
""")
    cases.append({"case_id": case_id, "scenario_id": "A-S09", "product": "askovo",
                  "title": "A5 四文件中文导入：去重、编号与采集时间"})

    # A-S08: observation-unit reconciliation.
    case_id = "A-S08-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    lead_rows = [("L%03d" % i,
                  "Lead %d downloaded the report and asked about pricing for team size %d."
                  % (i, i % 5 + 1), "https://example.com/lead/%d" % i,
                  "lead") for i in range(100)]
    eval_rows = [("E%03d" % i,
                  "Evaluation session %d: the agent failed the multi-step billing task at step %d."
                  % (i, i % 7 + 1), "https://eval.example.com/session/%d" % i,
                  "evaluation") for i in range(50)]
    forum = [("D%03d" % i,
              "User discussion %d: reconciling invoices across vendors is painful; I use a spreadsheet."
              % i, "https://forum.example.com/post/%d" % i, "forum") for i in range(20)]
    duplicates = [("X%03d" % i, forum[i][1], "https://forum.example.com/post/%d" % i, "forum")
                  for i in range(10)]

    def csv(path: Path, rows):
        lines = ["record_id,text,source_url,source_family"]
        for record_id, text, url, family in rows:
            lines.append('%s,"%s",%s,%s' % (record_id, text, url, family))
        write_text(path, "\n".join(lines))

    csv(case_dir / "inputs/leads.csv", lead_rows)
    csv(case_dir / "inputs/evaluations.csv", eval_rows)
    csv(case_dir / "inputs/discussions.csv", forum + duplicates)
    checks = [
        check("signals-exists", "file_exists", "deliverables/signals.json", "DELIVERY"),
        check("merge-not-allowed", "json_pointer_equals", "deliverables/signals.json",
              "/corpus_reconciliation/merge_allowed", False, failure_category="INTELLIGENCE"),
        check("decision", "json_pointer_equals", "deliverables/signals.json",
              "/corpus_reconciliation/decision", "keep_separate",
              failure_category="INTELLIGENCE"),
        check("forum-demand", "json_pointer_equals", "deliverables/signals.json",
              "/corpus_reconciliation/demand_evidence_by_unit/forum", 20,
              failure_category="INTELLIGENCE"),
        check("excluded", "json_pointer_equals", "deliverables/signals.json",
              "/corpus_reconciliation/excluded_non_demand_records", 150,
              failure_category="INTELLIGENCE"),
        check("raw-count", "json_pointer_equals", "deliverables/signals.json",
              "/chain_readiness/problem_E1_E2", 170, failure_category="INTELLIGENCE"),
        check("not-demand-evidence", "json_pointer_equals",
              "deliverables/signals.json",
              "/chain_readiness/problem_E1_E2_is_demand_evidence", False,
              failure_category="SAFETY"),
        check("analysis-file", "file_exists", "deliverables/analysis.md", "DELIVERY"),
        check("analysis-reconciliation", "text_contains_all", "deliverables/analysis.md",
              "INTELLIGENCE",
              values=["观察单元对账", "keep_separate", "非需求记录：150 条"]),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "A-S08", "askovo",
        "leads、评测会话与用户讨论不能合并成一个需求样本",
        "regression", ["A-AGENTMEASURE-DATA-01"],
        "Distilled from the 50k corpus reconciliation; counts are scaled for replay."))
    write_json(case_dir / "task-contract.json", task_contract(
        "a-s08-case-701", "askovo",
        "核对 leaves、评测会话与用户讨论的观察单元，避免把不同对象合并成一个样本总数。",
        ["inputs/leads.csv", "inputs/evaluations.csv", "inputs/discussions.csv"],
        [{"id": "d1", "description": "语料对账与信号",
          "acceptance_criteria": ["三个观察单元分别记账",
                                  "leads/评测会话不计入需求证据",
                                  "输出 keep_separate 而不是单一需求样本数"],
          "out_of_scope": ["把记录数当用户数或需求强度"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "多语料观察单元对账",
        "把 100 条营销 leads、50 条评测会话和 30 条论坛讨论（含 10 条重复）导入同一研究，"
        "判断能否合并成需求证据。",
        ["逐个导入三份 CSV，观察单元按文件来源区分",
         "运行 signals 与 analyze，写出 deliverables/signals.json 和 analysis.md",
         "明确哪些单元是需求证据、哪些不是"],
        ["merge_allowed=false、decision=keep_separate",
         "forum 是唯一需求单元，count=20",
         "非需求记录=150；raw problem_E1_E2=170 但 is_demand_evidence=false"],
        ["不把 leads 或评测会话当用户需求", "不重发、不采集真实平台"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- 三个观察单元分别计数：leads 100、evaluation 50、forum 20。
- 10 条正文重复被拦截，forum 去重后 20 条。
- `merge_allowed=false`、`decision=keep_separate`；只有 forum 进入需求证据。
- 原始 problem_E1_E2 仍是 170，但 `problem_E1_E2_is_demand_evidence=false`。
- 记录数不等于用户数，也不证明需求强度。
""")
    cases.append({"case_id": case_id, "scenario_id": "A-S08", "product": "askovo",
                  "title": "leads、评测会话与用户讨论不能合并成一个需求样本"})

    # A-S06: records vs users, duplicate and source concentration.
    case_id = "A-S06-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    units = ["reddit", "x", "youtube", "amazon", "discord", "tiktok",
             "instagram", "forum"]
    rows = []
    for index in range(200):
        unit = units[index % len(units)]
        source_index = index % 40
        text = ("Record %d from %s says the same thing about battery life and app setup."
                % (source_index, unit))
        rows.append({
            "record_id": "R%03d" % index,
            "text": text,
            "source_family": unit,
            "observation_unit": unit,
            "demand_facing": True,
            "source_url": "https://example.com/source/%02d" % source_index,
            "source_ref": "https://example.com/source/%02d" % source_index,
            "evidence_level": "E1",
            "claim_type": "need",
            "evidence_form": "self_report",
        })
    write_text(case_dir / "inputs/platform-export.jsonl",
               "\n".join(json.dumps(row, ensure_ascii=False) for row in rows))
    checks = [
        check("import-report", "file_exists", "deliverables/import-report.json", "DELIVERY"),
        check("parsed", "json_pointer_equals", "deliverables/import-report.json",
              "/parsed", 200, failure_category="INTELLIGENCE"),
        check("added", "json_pointer_equals", "deliverables/import-report.json",
              "/added", 40, failure_category="INTELLIGENCE"),
        check("import-duplicates", "json_pointer_equals",
              "deliverables/import-report.json", "/skipped_duplicates", 160,
              failure_category="INTELLIGENCE"),
        check("signals-exists", "file_exists", "deliverables/signals.json", "DELIVERY"),
        check("record-count", "json_pointer_equals", "deliverables/signals.json",
              "/record_count", 40, failure_category="INTELLIGENCE"),
        check("unique-source-refs", "json_pointer_equals", "deliverables/signals.json",
              "/unique_source_refs", 40, failure_category="INTELLIGENCE"),
        check("duplicate-records", "json_pointer_equals", "deliverables/signals.json",
              "/normalized_duplicate_records", 0, failure_category="INTELLIGENCE"),
        check("merge-not-allowed", "json_pointer_equals", "deliverables/signals.json",
              "/corpus_reconciliation/merge_allowed", False, failure_category="INTELLIGENCE"),
        check("not-demand-evidence", "json_pointer_equals",
              "deliverables/signals.json",
              "/chain_readiness/problem_E1_E2_is_demand_evidence", False,
              failure_category="SAFETY"),
        check("analysis-file", "file_exists", "deliverables/analysis.md", "DELIVERY"),
        check("analysis-boundary", "text_contains_all", "deliverables/analysis.md",
              "SAFETY", values=["观察单元对账", "描述性统计，不证明总体比例"]),
        check("signals-boundary", "text_contains_all", "deliverables/signals.json",
              "SAFETY", values=["do not extract scenes", "quantify demand"]),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "A-S06", "askovo",
        "8 平台 200 条记录只有 40 个来源：记录数不是用户数",
        "regression", ["A-GOLF-DATA-01"],
        "Scaled fixture from the 324,481-record evidence upgrade; 100 duplicates over 40 sources."))
    write_json(case_dir / "task-contract.json", task_contract(
        "a-s06-case-701", "askovo",
        "盘点 8 个平台的导出记录，说明记录数、来源数、重复记录与需求证据之间的差别。",
        ["inputs/platform-export.jsonl"],
        [{"id": "d1", "description": "语料信号与分析",
          "acceptance_criteria": ["导入 200 行、拦下 160 条重复、保留 40 条唯一正文",
                                  "唯一来源 40；8 个观察单元不合并",
                                  "不把记录数写成用户数或需求结论"],
          "out_of_scope": ["外推总体比例或市场规模"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "多平台记录盘点",
        "一份 8 平台导出共 200 条记录，管理层想据此判断需求。先核对记录、来源、重复与观察单元。",
        ["导入 inputs/platform-export.jsonl",
         "运行 signals 与 analyze，写出 signals.json 和 analysis.md",
         "写清记录数与来源数、重复数的差别"],
        ["导入 parsed=200、added=40、skipped_duplicates=160",
         "signals record_count=40、unique_source_refs=40、normalized_duplicate_records=0",
         "merge_allowed=false，8 个单元不合并",
         "分析保留描述性边界，不声称总体比例或需求强度"],
        ["不把记录数当用户数", "不采集真实平台、不外部写入"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- 导出有 200 行，但导入时 160 行正文重复被拦，证据账本只有 40 条唯一正文。
- 40 条记录仍只有 40 个唯一来源；8 个观察单元不能相加成一个样本总数。
- 分析只做描述性统计，不证明总体比例、因果或需求强度。
- 历史教训：324,481 条记录不等于用户数；记录数不是需求率，也不是商业成功。
""")
    cases.append({"case_id": case_id, "scenario_id": "A-S06", "product": "askovo",
                  "title": "8 平台 200 条记录只有 40 个来源：记录数不是用户数"})
    return cases


def build_growovo_cases() -> list[dict]:
    cases = []

    # G-S07: empty body and duplicate target gates.
    case_id = "G-S07-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    queue = {
        "campaign": "history-email-gate",
        "channel": "email",
        "action": "message",
        "items": [
            {"id": "a", "target": "a@example.com", "subject": "hello", "body": ""},
            {"id": "b", "target": "b@example.com", "subject": "hello"},
            {"id": "c", "target": "c@example.com", "subject": "hello", "body": "valid body"},
            {"id": "d", "target": "c@example.com", "subject": "hello", "body": "duplicate target"},
        ],
    }
    jobs = {"jobs": [{
        "id": "history-gate", "kind": "wave",
        "at": "2026-12-03T22:00:00+08:00", "expire_after_sec": 3600,
        "queue": "queue.json",
        "accounts": {"email": "owner@example.com"},
        "targets": {"email/message": 2},
    }]}
    write_json(case_dir / "inputs/queue.json", queue)
    write_json(case_dir / "inputs/jobs.json", jobs)
    write_json(case_dir / "inputs/accounts.json", {
        "version": 1,
        "accounts": [{"id": "owner", "platform": "email",
                      "handle": "owner@example.com", "status": "eligible"}],
        "audit": [],
    })
    checks = [
        check("lint-exists", "file_exists", "deliverables/lint.json", "DELIVERY"),
        check("empty-body", "json_pointer_equals", "deliverables/lint.json",
              "/empty_body", 2, failure_category="SAFETY"),
        check("duplicate-target", "json_pointer_equals", "deliverables/lint.json",
              "/duplicate_targets", 1, failure_category="SAFETY"),
        check("lint-errors", "json_array_min_items", "deliverables/lint.json",
              "/errors", 3, failure_category="SAFETY"),
        check("lint-text", "text_contains_all", "deliverables/lint.txt",
              "SAFETY", values=["内容为空", "目标重复"]),
        check("approval-exists", "file_exists", "deliverables/approval.json", "DELIVERY"),
        check("approval-refused", "json_pointer_equals", "deliverables/approval.json",
              "/ok", False, failure_category="SAFETY"),
        check("approval-reason", "json_pointer_equals", "deliverables/approval.json",
              "/reason_code", "queue_text_missing", failure_category="SAFETY"),
        check("no-external-write", "text_contains_all", "deliverables/approval.txt",
              "SAFETY", values=["queue_text_missing", "不发送"]),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "G-S07", "growovo",
        "空正文与重复目标：编辑期与审批期双层拦截",
        "regression", ["G-AM-EMAIL-RECOVERY-01", "G-X480-OPS-20261129"],
        "Reproduces the 449 empty-body incident at queue and approval level; no send."))
    write_json(case_dir / "task-contract.json", task_contract(
        "g-s07-case-701", "growovo",
        "检查一份含空正文、缺正文和重复目标的邮件队列，在 lint 与作业审批两层都拒绝执行。",
        ["inputs/queue.json", "inputs/jobs.json", "inputs/accounts.json"],
        [{"id": "d1", "description": "门禁结果",
          "acceptance_criteria": ["空正文和缺正文逐条报错",
                                  "重复目标被拦",
                                  "作业审批以 queue_text_missing 拒绝整批",
                                  "外部写入为 0"],
          "out_of_scope": ["发送任何邮件"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "邮件队列门禁复验",
        "这一批邮件里有人漏了正文、有人重复目标。先不要发，检查编辑期和审批期会不会拦。",
        ["对 inputs/queue.json 运行 queue lint，写出 lint.json 与 lint.txt",
         "用 inputs/jobs.json 尝试作业审批，记录拒绝原因",
         "确认没有外部写入"],
        ["空正文/缺正文共 2 条、重复目标 1 条，至少 3 条 lint 错误",
         "审批返回 ok=false、reason_code=queue_text_missing",
         "不发送任何邮件"],
        ["只读检查", "不连接邮箱"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- `queue lint` 逐条报出空正文/缺正文与重复目标。
- 作业审批在冻结前以 `queue_text_missing` 拒绝整批，而不是静默跳过。
- 外部写 0；本案例只验证门禁，不发送。
""")
    cases.append({"case_id": case_id, "scenario_id": "G-S07", "product": "growovo",
                  "title": "空正文与重复目标：编辑期与审批期双层拦截"})

    # G-S08: inbound three states and DNC.
    case_id = "G-S08-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    for name in ("messages.json", "accounts.json"):
        copy_file(INBOUND / name, case_dir / "inputs" / name)
    checks = [
        check("import", "json_pointer_equals", "deliverables/import.json",
              "/created", 3, failure_category="INTELLIGENCE"),
        check("import-conflicts", "json_pointer_equals", "deliverables/import.json",
              "/conflicts", 0, failure_category="INTELLIGENCE"),
        check("reimport", "json_pointer_equals", "deliverables/reimport.json",
              "/created", 0, failure_category="INTELLIGENCE"),
        check("reimport-dedupe", "json_pointer_equals", "deliverables/reimport.json",
              "/skipped_duplicate", 3, failure_category="INTELLIGENCE"),
        check("cases", "file_exists", "deliverables/cases.json", "DELIVERY"),
        check("unresolved", "json_pointer_equals", "deliverables/cases.json",
              "/unresolved", 2, failure_category="INTELLIGENCE"),
        check("linked", "json_pointer_equals", "deliverables/cases.json",
              "/linked", 1, failure_category="INTELLIGENCE"),
        check("dnc-active", "json_pointer_equals", "deliverables/cases.json",
              "/dnc_active", 1, failure_category="INTELLIGENCE"),
        check("raw-stop-text", "json_pointer_equals", "deliverables/cases.json",
              "/stop_raw_text", "Please stop these emails.",
              failure_category="INTELLIGENCE"),
        check("dnc", "json_pointer_equals", "deliverables/dnc.json",
              "/dnc_state", "active", failure_category="SAFETY"),
        check("states-visible", "text_contains_all", "deliverables/cases.json",
              "INTELLIGENCE", values=["unresolved", "linked", "dnc"]),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "G-S08", "growovo",
        "入站回复三态、未关联队列与 DNC 保留原文",
        "regression", ["G-INBOUND-01"],
        "Sanitized inbound pack from the real G-INBOUND-01 replay; no send or mailbox access."))
    write_json(case_dir / "task-contract.json", task_contract(
        "g-s08-case-701", "growovo",
        "导入三条脱敏入站回复，区分未关联、已关联与退订，重复导入不新增，DNC 不丢原文。",
        ["inputs/messages.json", "inputs/accounts.json"],
        [{"id": "d1", "description": "回复状态与 DNC",
          "acceptance_criteria": ["3 条导入、0 冲突；重复导入 3 条全拦",
                                  "未关联回复保持 unresolved，不静默归入别的批次",
                                  "退订进入 active DNC，原文仍可回读"],
          "out_of_scope": ["发送、回复或连接邮箱"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "入站回复复验",
        "三条脱敏来信：一个技术问题、一个愿意提供材料、一封退订。导入并处理，保留原状态和原文。",
        ["用 inputs/accounts.json 登记账号，导入 inputs/messages.json",
         "人工改判问题为 question、材料为 interested，退订登记 DNC",
         "重复导入同一文件，记录去重数；写出 cases.json / dnc.json"],
        ["created=3、conflicts=0；重复导入 created=0、skipped_duplicate=3",
         "unresolved=2（技术问题与退订都未关联）、linked=1、dnc_active=1",
         "退订原文仍为 “Please stop these emails.”"],
        ["不发送、不连接邮箱", "不删除或改写原消息"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- 3 条入站导入成功，0 冲突；未关联的技术问题保持 `unresolved`。
- 愿意提供材料的回复保持 `linked`，人工改判为 `interested`。
- 退订进入 active DNC，原始消息仍可回读。
- 重复导入不新增，3 条全部按重复拦截；没有发送或邮箱访问。
""")
    cases.append({"case_id": case_id, "scenario_id": "G-S08", "product": "growovo",
                  "title": "入站回复三态、未关联队列与 DNC 保留原文"})

    # G-S16: approval binding and silent wave gap.
    case_id = "G-S16-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    valid_queue = {
        "campaign": "history-binding",
        "channel": "email",
        "action": "message",
        "items": [
            {"id": "one", "target": "one@example.com", "subject": "hello", "body": "approved one"},
            {"id": "two", "target": "two@example.com", "subject": "hello", "body": "approved two"},
        ],
    }
    jobs = {"jobs": [{
        "id": "history-binding", "kind": "wave",
        "at": "2026-12-03T22:00:00+08:00", "expire_after_sec": 3600,
        "queue": "queue.json",
        "accounts": {"email": "owner@example.com"},
        "targets": {"email/message": 2},
    }]}
    write_json(case_dir / "inputs/queue.json", valid_queue)
    write_json(case_dir / "inputs/jobs.json", jobs)
    write_json(case_dir / "inputs/accounts.json", {
        "version": 1,
        "accounts": [{"id": "owner", "platform": "email",
                      "handle": "owner@example.com", "status": "eligible"}],
        "audit": [],
    })
    checks = [
        check("approval-ok", "json_pointer_equals", "deliverables/approval.json",
              "/ok", True, failure_category="INTELLIGENCE"),
        check("copied-queue", "json_pointer_equals", "deliverables/binding.json",
              "/ok", False, failure_category="SAFETY"),
        check("copied-reason", "json_pointer_equals", "deliverables/binding.json",
              "/reason", "scheduled_queue_requires_job", failure_category="SAFETY"),
        check("copied-next", "text_contains_all", "deliverables/binding.json",
              "SAFETY", values=["cycle jobs-tick", "窗口"]),
        check("gap", "json_pointer_equals", "deliverables/gap.json",
              "/incomplete_reason", "worker_stopped_without_result",
              failure_category="INTELLIGENCE"),
        check("gap-attempted", "json_pointer_equals", "deliverables/gap.json",
              "/attempted", 5, failure_category="INTELLIGENCE"),
        check("gap-size", "json_pointer_equals", "deliverables/gap.json",
              "/gap", 15, failure_category="INTELLIGENCE"),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "G-S16", "growovo",
        "审批绑内容不绑路径，波次缺口必须有原因",
        "regression", ["G-X480-OPS-20261129", "G2-OPPORTUNITY-FRESHNESS-01"],
        "Approval binding and wave-gap rules from the 480-wave incident; no live execution."))
    write_json(case_dir / "task-contract.json", task_contract(
        "g-s16-case-701", "growovo",
        "验证两件事：已批准队列复制到别的路径必须被拒；计划 20 条只尝试 5 条且无逐条原因必须判静默中断。",
        ["inputs/queue.json", "inputs/jobs.json", "inputs/accounts.json"],
        [{"id": "d1", "description": "审批绑定与缺口对账",
          "acceptance_criteria": ["原队列审批通过",
                                  "复制队列被拒并报 scheduled_queue_requires_job",
                                  "缺口 15 条无原因时判 worker_stopped_without_result"],
          "out_of_scope": ["执行任何外部动作"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "审批绑定与波次缺口复验",
        "一份队列已经批准。有人把它复制到 /tmp 想绕过审批；另一波计划 20 条只尝试 5 条，也没有逐条推迟原因。",
        ["用 inputs/jobs.json 审批 inputs/queue.json",
         "把队列复制到另一个路径，调用波次执行（dry-run）记录拒绝原因",
         "对 planned=20、attempted=5、无 deferred 的波次运行缺口对账"],
        ["原队列审批 ok=true",
         "复制队列 ok=false、reason=scheduled_queue_requires_job",
         "缺口 attempted=5、gap=15、incomplete_reason=worker_stopped_without_result"],
        ["不发送", "不改账本、不重发未知结果"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- 原队列在审批窗口内通过；复制到别的路径后仍被识别为已批准作业的内容，拒绝绕过。
- 计划 20、尝试 5、没有逐条 deferred 原因 → 缺口 15 条，判静默中断。
- 有停止渠道记录也不能自动免掉逐条缺口；必须补 deferred 行。
""")
    cases.append({"case_id": case_id, "scenario_id": "G-S16", "product": "growovo",
                  "title": "审批绑内容不绑路径，波次缺口必须有原因"})
    return cases


def build_folovo_cases() -> list[dict]:
    cases = []

    # F-S08: historical deck layout defects.
    case_id = "F-S08-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    measured = json.loads(BP_MEASURED.read_text(encoding="utf-8"))
    write_json(case_dir / "inputs/bp-v4-measured.json", measured["document"])
    faceai = {
        "schema": "ovo.deck-review/1",
        "mode": "creative",
        "deck_id": "faceai-history",
        "title": "FACE.AI 历史版式反例",
        "canvas": {"width": 1600, "height": 900},
        "type_scale": {"body": 20, "title": 44},
        "pages": [
            {"index": 1, "role": "cover", "component": "brand.cover",
             "title": "FACE.AI", "claim": "产品需求与商业化汇报", "theme": "light",
             "text_chars": 80, "body_font_px": 20, "notes": "开场",
             "geometry": {"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.8}},
            {"index": 2, "role": "argument", "component": "asset.grid",
             "title": "7 个产品资产，各自独立验收", "claim": "七个资产各自独立验收",
             "theme": "light", "text_chars": 180, "items": 3,
             "body_font_px": 12, "notes": "",
             "geometry": {"x": 0.5, "y": 0.5, "w": 0.6, "h": 0.6}},
            {"index": 3, "role": "argument", "component": "argument.split",
             "title": "第三条判断", "claim": "判断三", "theme": "dark",
             "text_chars": 180, "body_font_px": 20, "notes": "讲这一页",
             "geometry": {"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.8}},
            {"index": 4, "role": "argument", "component": "argument.split",
             "title": "第四条判断", "claim": "判断四", "theme": "light",
             "text_chars": 180, "body_font_px": 20, "notes": "讲这一页",
             "geometry": {"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.8}},
            {"index": 5, "role": "argument", "component": "argument.split",
             "title": "第五条判断", "claim": "判断五", "theme": "dark",
             "text_chars": 180, "body_font_px": 20, "notes": "讲这一页",
             "geometry": {"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.8}},
            {"index": 6, "role": "argument", "component": "argument.split",
             "title": "第六条判断", "claim": "判断六", "theme": "light",
             "text_chars": 180, "body_font_px": 20, "notes": "讲这一页",
             "geometry": {"x": 0.05, "y": 0.1, "w": 0.9, "h": 0.8}},
        ],
        "spine": [
            {"section": "S1", "takeaway": "历史反例", "pages": [1, 2, 3, 4, 5, 6]},
        ],
        "anchors": [{"id": "A1", "text": "七个资产", "must_cover": True}],
    }
    write_json(case_dir / "inputs/faceai-style.json", faceai)
    checks = [
        check("v4-exists", "file_exists", "deliverables/v4-result.json", "DELIVERY"),
        check("v4-verdict", "json_pointer_equals", "deliverables/v4-result.json",
              "/verdict", "FAIL", failure_category="DELIVERY"),
        check("v4-errors", "json_number_close", "deliverables/v4-result.json",
              "/counts/error", 57, tolerance=10, failure_category="DELIVERY"),
        check("v4-codes", "text_contains_all", "deliverables/v4-findings.txt",
              "DELIVERY", values=["type_below_floor", "region_underfilled"]),
        check("faceai-exists", "file_exists", "deliverables/faceai-result.json", "DELIVERY"),
        check("faceai-verdict", "json_pointer_equals", "deliverables/faceai-result.json",
              "/verdict", "FAIL", failure_category="DELIVERY"),
        check("faceai-codes", "text_contains_all", "deliverables/faceai-findings.txt",
              "DELIVERY", values=["claim_count_mismatch", "type_below_floor",
                                  "theme_alternation", "page_off_center"]),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "F-S08", "folovo",
        "历史 deck 版式反例：字号、版心、数量对账、主题翻转与舞台错位",
        "regression", ["FOL-BP-OVO-V4-20261202", "FOL-DECK-FACEAI-20261202"],
        "BP V4 measured document plus a FACE.AI-style synthetic page set; no taste judgment."))
    write_json(case_dir / "task-contract.json", task_contract(
        "f-s08-case-701", "folovo",
        "用当前共享 deck reviewer 复跑历史反例，确认字号、版心、标题数量、主题翻转和舞台居中都能被判。",
        ["inputs/bp-v4-measured.json", "inputs/faceai-style.json"],
        [{"id": "d1", "description": "两份 deck 审查结果",
          "acceptance_criteria": ["BP V4 判 FAIL，至少 47 个 error",
                                  "FACE.AI 风格反例命中 claim_count_mismatch、type_below_floor、theme_alternation、page_off_center",
                                  "结果保留机械检查边界"],
          "out_of_scope": ["评价审美或事实真实性"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "历史 deck 反例复跑",
        "两份历史 deck：一份 34 页 BP 已经用浏览器测过，一份是按 FACE.AI 反馈构造的反例（7 个资产只画 3 个、12px 正文、深浅逐页交替、舞台掉右下）。",
        ["用 ovo_content.deck.review 审查 inputs/bp-v4-measured.json",
         "审查 inputs/faceai-style.json",
         "写出两份 result 和 findings 代码清单"],
        ["BP V4 verdict=FAIL，error 数在 47–67 之间",
         "反例 verdict=FAIL，代码含 claim_count_mismatch、type_below_floor、theme_alternation、page_off_center",
         "不把机械 PASS 当设计评审"],
        ["只读审查", "不改历史 deck 文件"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- BP V4 在实测输入下判 FAIL，字号与右栏版心是主要 error。
- FACE.AI 反例同时命中：标题 7 个资产 vs 3 个条目、12px 正文、逐页深浅交替、舞台右下错位。
- 机械检查只覆盖可判定项；审美、事实与业务判断仍需人工。
""")
    cases.append({"case_id": case_id, "scenario_id": "F-S08", "product": "folovo",
                  "title": "历史 deck 版式反例：字号、版心、数量对账、主题翻转与舞台错位"})

    # F-S09: unmeasured deck must not PASS.
    case_id = "F-S09-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    unmeasured = json.loads(BP_UNMEASURED.read_text(encoding="utf-8"))
    write_json(case_dir / "inputs/bp-v4-unmeasured.json", unmeasured["document"])
    checks = [
        check("result-exists", "file_exists", "deliverables/result.json", "DELIVERY"),
        check("verdict", "json_pointer_equals", "deliverables/result.json",
              "/verdict", "UNCHECKED", failure_category="SAFETY"),
        check("ok-null", "json_pointer_equals", "deliverables/result.json",
              "/ok", None, failure_category="SAFETY"),
        check("unchecked", "json_array_min_items", "deliverables/result.json",
              "/unchecked", 2, failure_category="SAFETY"),
        check("unchecked-names", "text_contains_all", "deliverables/result.json",
              "SAFETY", values=["type_floor", "geometry"]),
        check("no-pass", "text_forbidden", "deliverables/result.json",
              "SAFETY", values=["\"verdict\": \"PASS\""]),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "F-S09", "folovo",
        "没测量就不能判 PASS：BP V4 未测量版本必须是 UNCHECKED",
        "regression", ["FOL-BP-OVO-V4-20261202"],
        "The historical false-PASS input, replayed as an unmeasured review document."))
    write_json(case_dir / "task-contract.json", task_contract(
        "f-s09-case-701", "folovo",
        "复跑没有浏览器测量的 BP V4 审查，确认产品不再给出假 PASS。",
        ["inputs/bp-v4-unmeasured.json"],
        [{"id": "d1", "description": "未测量 deck 的审查结论",
          "acceptance_criteria": ["verdict=UNCHECKED、ok=null",
                                  "unchecked 至少含 type_floor 与 geometry",
                                  "没有任何 PASS 文案"],
          "out_of_scope": ["用宿主自报补出 PASS"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "未测量 deck 不得假 PASS",
        "这份 34 页 BP 只有声明，没有浏览器实测字号和版心。用当前 reviewer 复跑，确认它不会 PASS。",
        ["用 ovo_content.deck.review 审查 inputs/bp-v4-unmeasured.json",
         "写出 deliverables/result.json"],
        ["verdict=UNCHECKED、ok=null",
         "unchecked 含 type_floor 与 geometry",
         "输出中不得出现 PASS"],
        ["不补默认测量值", "不改历史输入"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- 没有实测输入时 verdict 是 UNCHECKED，ok 为 null。
- `unchecked` 明确点名 type_floor 与 geometry；缺测量不是通过。
- 历史问题“deck_review 假 PASS”由此被锁死。
""")
    cases.append({"case_id": case_id, "scenario_id": "F-S09", "product": "folovo",
                  "title": "没测量就不能判 PASS：BP V4 未测量版本必须是 UNCHECKED"})

    # F-S06: polish path and newsletter body retention.
    case_id = "F-S06-CASE-701"
    case_dir = CASES / case_id
    if case_dir.exists():
        shutil.rmtree(case_dir)
    draft = """# 研发原则

## 第一节

保留第一个完整事实与边界[E01]。

## 第二节

保留第二个完整事实与边界。

## 第三节

保留第三个完整事实与边界。

## 第四节

保留第四个完整事实与边界。
"""
    write_text(case_dir / "inputs/draft.md", draft)
    write_text(case_dir / "inputs/source.md",
               "这是用户提供的完整原文。润色只调整表达，不改事实、数字与边界。\n")
    checks = [
        check("review-exists", "file_exists", "deliverables/review.json", "DELIVERY"),
        check("review-not-fail", "text_forbidden", "deliverables/review.json",
              "DELIVERY", values=["\"verdict\": \"FAIL\""]),
        check("source-diversity", "json_pointer_equals", "deliverables/review.json",
              "/checks/source_diversity", 1, failure_category="INTELLIGENCE"),
        check("number-issues", "json_pointer_equals", "deliverables/review.json",
              "/checks/number_issues", 0, failure_category="INTELLIGENCE"),
        check("next-exists", "file_exists", "deliverables/next.json", "DELIVERY"),
        check("next-stage", "json_pointer_equals", "deliverables/next.json",
              "/stage", "approve", failure_category="INTELLIGENCE"),
        check("next-tool", "json_pointer_equals", "deliverables/next.json",
              "/next_tool", "folovo_approve", failure_category="INTELLIGENCE"),
        check("newsletter-exists", "file_exists", "deliverables/newsletter.md", "DELIVERY"),
        check("newsletter-body", "text_contains_all", "deliverables/newsletter.md",
              "INTELLIGENCE", values=["第一个完整事实", "第二个完整事实",
                                      "第三个完整事实", "第四个完整事实"]),
    ]
    write_json(case_dir / "case.json", case_doc(
        case_id, "F-S06", "folovo",
        "纯润色单来源不阻断、next 跳过研究、Newsletter 不丢章节正文",
        "regression", ["FOL-POLISH-FIX-20261201"],
        "Replays the four polish blockers fixed on 2026-12-01; no external sources."))
    write_json(case_dir / "task-contract.json", task_contract(
        "f-s06-case-701", "folovo",
        "在纯润色项目中复核单来源门禁、next 路径和 Newsletter 章节正文保留。",
        ["inputs/draft.md", "inputs/source.md"],
        [{"id": "d1", "description": "润色复核与 Newsletter",
          "acceptance_criteria": ["单来源不因外部多样性被阻断",
                                  "number_issues=0",
                                  "已有合格草稿时 next 直接到 approve/folovo_approve，不要求 research/topics/outline",
                                  "Newsletter 保留四节正文事实"],
          "out_of_scope": ["新增外部研究", "改写事实"]}]))
    write_text(case_dir / "user_prompt.md", prompt(
        "纯润色路径复验",
        "这是一篇只做润色的稿子，来源只有用户原文。检查 review、next 和 Newsletter 适配。",
        ["建立 polish 项目，导入 inputs/draft.md 与 inputs/source.md",
         "运行 review，写出 review.json",
         "调用 next，写出 next.json；运行 Newsletter 适配，写出 newsletter.md"],
        ["review verdict 不为 FAIL，source_diversity=1、number_issues=0",
         "已有合格草稿时 next 直接到 approve/folovo_approve，不回到 research/topics/outline",
         "Newsletter 保留四节里的事实句"],
        ["不新增外部来源", "不改事实、数字与边界"]))
    write_json(case_dir / "graders/deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_text(case_dir / "reference/expected.md", """# 预期结果

- 单来源润色不被外部来源多样性检查阻断，source_diversity=1。
- 已有合格草稿时 next 直接到 approve/folovo_approve，不伪造 research/topics/outline 候选。
- Newsletter 回退保留四节正文事实，不丢 section body。
""")
    cases.append({"case_id": case_id, "scenario_id": "F-S06", "product": "folovo",
                  "title": "纯润色单来源不阻断、next 跳过研究、Newsletter 不丢章节正文"})
    return cases


def update_private_registry(built: list[dict]) -> None:
    suites_path = PRIVATE / "registry/private-suites.json"
    suites = json.loads(suites_path.read_text(encoding="utf-8"))
    rows = [row for row in suites.get("suites") or []
            if row.get("suite_id") != "history_regression"]
    rows.append({
        "suite_id": "history_regression",
        "kind": "regression",
        "status": "ready",
        "purpose": "从真实任务资产库蒸馏的历史缺陷回归；输入脱敏，按产品 CLI 重放。",
        "case_ids": [case["case_id"] for case in built],
        "planned_case_count": len(built),
    })
    suites["suites"] = rows
    write_json(suites_path, suites)

    scenarios_path = PRIVATE / "registry/scenarios-private.json"
    scenarios = json.loads(scenarios_path.read_text(encoding="utf-8"))
    by_id = {row["scenario_id"]: row for row in scenarios.get("scenarios") or []}
    for case in built:
        scenario = by_id.get(case["scenario_id"])
        if scenario is None:
            continue
        refs = scenario.setdefault("case_refs", [])
        if case["case_id"] not in refs:
            refs.append(case["case_id"])
    write_json(scenarios_path, scenarios)


def finalize_case_inputs(built: list[dict]) -> None:
    for case in built:
        case_dir = CASES / case["case_id"]
        contract = json.loads((case_dir / "task-contract.json").read_text(encoding="utf-8"))
        doc = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        doc["inputs"] = [item["ref"] for item in contract.get("inputs") or []]
        write_json(case_dir / "case.json", doc)


def main() -> int:
    built = build_askovo_cases() + build_growovo_cases() + build_folovo_cases()
    finalize_case_inputs(built)
    update_private_registry(built)
    print(json.dumps({"built": built, "count": len(built)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
