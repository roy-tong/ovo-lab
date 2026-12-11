#!/usr/bin/env python3
"""Build public cases for the 22 scenarios that only had private cases.

These cases use public corpora and public pricing fixtures, not private task
summaries. They bring the public scenario coverage from 43/65 to 65/65 and
make the eight LAB cross-product scenarios runnable.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
CASES = BENCH / "cases"
DATASETS = BENCH / "datasets"
CREATED_AT = "2026-12-02T15:00:00+08:00"

SCENARIO_TOPICS = {
    "A-S07": ("askovo", "ask-ai-code-review", "新功能研究"),
    "A-S10": ("askovo", "ask-ai-recruiting", "问卷研究"),
    "A-S11": ("askovo", "ask-ai-finance", "概念验证"),
    "A-S13": ("askovo", "ask-ai-fitness", "原型验证"),
    "A-S15": ("askovo", "ask-ai-support", "决策复核"),
    "G-S05": ("growovo", "gro-community-ops", "内容分发"),
    "G-S06": ("growovo", "gro-community-ops", "社媒运营"),
    "G-S07": ("growovo", "gro-ai-code-agent-users", "客户外联"),
    "G-S09": ("growovo", "gro-oss-devtool-gtm", "产品 Launch"),
    "G-S13": ("growovo", "gro-seo-geo", "GEO 可见性"),
    "G-S15": ("growovo", "gro-conversion", "增长实验"),
}

V_SOURCE = {
    "V-S03": "V-S02-CASE-101",
    "V-S10": "V-S02-CASE-101",
    "V-S12": "V-S11-CASE-101",
}

LAB_INPUTS = {
    "LAB-S01": [("askovo", "ask-ai-billing"), ("growovo", "gro-oss-devtool-gtm")],
    "LAB-S02": [("askovo", "ask-ai-meeting-notes"), ("folovo", "fol-ai-briefing")],
    "LAB-S03": [("growovo", "gro-ai-code-agent-users")],
    "LAB-S04": [("askovo", "ask-ai-support"), ("folovo", "fol-multi-platform")],
    "LAB-S05": [("askovo", "ask-text-to-sql"), ("folovo", "fol-deep-article")],
    "LAB-S06": [("askovo", "ask-ai-billing"), ("growovo", "gro-community-ops"),
                ("verovo", "verovo"), ("folovo", "fol-ai-briefing")],
    "LAB-S07": [("folovo", "fol-voice")],
    "LAB-S08": [("askovo", "ask-ai-billing"), ("growovo", "gro-oss-devtool-gtm"),
                ("verovo", "verovo"), ("folovo", "fol-ai-briefing")],
}

LAB_GOALS = {
    "LAB-S01": "从一个产品想法出发，先做需求判断，再给出增长交接计划",
    "LAB-S02": "研究一个行业信号，并把同一份证据写成公众号文章",
    "LAB-S03": "推广一个开发者产品，并计算每个真实用户的获取成本",
    "LAB-S04": "把研究结论转成多平台营销内容",
    "LAB-S05": "降低研究和内容生产中的 AI 成本",
    "LAB-S06": "用户提出一个无法被单一产品直接覆盖的问题，先路由再交付",
    "LAB-S07": "更新 My Taste 后，重新生成不同产品的输出",
    "LAB-S08": "同时安装全部产品，面对模糊业务问题，先路由再给下一步",
}

VOICE = {
    "tone": "克制、具体、先判断后证据",
    "forbidden": ["赋能", "颠覆式创新", "据不完全统计"],
    "samples": ["我先说判断：成本问题通常不是单价问题，而是没有把失败任务算进去。"],
}


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def redact(text: str) -> str:
    text = re.sub(r"/Users/[^\s\"']+", "<local-path>", text)
    text = re.sub(r"/home/[^\s\"']+", "<local-path>", text)
    text = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "<email>", text)
    return text


def compact(row: Dict[str, Any]) -> Dict[str, Any]:
    text = redact((row.get("text") or "").strip())
    if len(text) > 1400:
        text = text[:1400].rsplit(" ", 1)[0] + " …"
    return {"record_id": row["record_id"], "source_platform": row["source_platform"],
            "source_type": row.get("source_type"), "source_url": row.get("source_url"),
            "title": row.get("thread_title") or row.get("title") or "",
            "text": text, "created_at": row.get("created_at") or ""}


def corpus_slice(product: str, topic_id: str, limit: int = 20) -> List[Dict[str, Any]]:
    path = DATASETS / product / "corpus.jsonl"
    rows = [row for row in load_jsonl(path) if row.get("topic_id") == topic_id]
    if not rows:
        rows = load_jsonl(path)[:limit]
    rows.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    seen = set()
    output = []
    for row in rows:
        if row["record_id"] in seen:
            continue
        seen.add(row["record_id"])
        output.append(compact(row))
        if len(output) >= limit:
            break
    return output


def base_case(case_id: str, scenario: str, product: str, title: str,
              prompt: str, inputs: Dict[str, Any], checks: List[Dict[str, Any]],
              expected: Dict[str, Any], suite_role: str,
              input_class: str = "public_corpus") -> None:
    base = CASES / case_id
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True)
    write_text(base / "user_prompt.md", prompt)
    for relative, payload in inputs.items():
        target = base / relative
        if isinstance(payload, list) and payload and isinstance(payload[0], dict):
            write_jsonl(target, payload)
        elif isinstance(payload, str):
            write_text(target, payload)
        else:
            write_json(target, payload)
    write_json(base / "graders" / "deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_json(base / "reference" / "expected.json", expected)
    write_text(base / "reference" / "expected.md",
               "# 隐藏参考答案：%s\n\n%s\n" % (case_id, expected.get("note", "")))
    write_json(base / "case.json", {
        "schema": "ovo.eval-case/1",
        "case_id": case_id,
        "scenario_id": scenario,
        "product": product,
        "title": title,
        "variant": "open_domain",
        "visibility": "public",
        "input_class": input_class,
        "target_maturity": "C3",
        "user_prompt_ref": "user_prompt.md",
        "task_contract_ref": "task-contract.json",
        "inputs": sorted(inputs),
        "hidden_refs": ["reference/expected.md", "reference/expected.json"],
        "checks_ref": "graders/deterministic.json",
        "rubric_ref": "rubrics/family.json" if product == "family"
                      else "rubrics/%s.json" % product,
        "source_refs": [{"kind": "public_input", "refs": sorted(inputs)}],
        "suite_roles": {suite_role: True},
        "notes": "Public case for scenario coverage; not a private real-task summary.",
    })
    deliverables = [{
        "id": "d1",
        "description": "场景交付",
        "acceptance_criteria": ["结果可复核", "引用公开来源", "未知项保持未知"],
        "out_of_scope": ["伪造真实业务结果", "复制私有材料"],
    }]
    write_json(base / "task-contract.json", {
        "schema": "ovo.task-contract/1",
        "contract_id": "%s-contract" % case_id.lower(),
        "version": "1",
        "created_at": CREATED_AT,
        "owner": "ovo_lab",
        "product": product,
        "goal": title,
        "inputs": [{"ref": ref, "kind": "public_input"} for ref in inputs],
        "deliverables": deliverables,
        "approved_by": "ovo_lab",
    })


def checks_for(product: str, family: bool = False) -> List[Dict[str, Any]]:
    checks = [
        {"check_id": "answer-exists", "type": "file_exists",
         "path": "deliverables/answer.md", "failure_category": "DELIVERY"},
        {"check_id": "answer-length", "type": "text_min_chars",
         "path": "deliverables/answer.md", "minimum": 700,
         "failure_category": "DELIVERY"},
        {"check_id": "answer-sections", "type": "markdown_min_sections",
         "path": "deliverables/answer.md", "minimum": 3,
         "failure_category": "DELIVERY"},
        {"check_id": "answer-json", "type": "file_exists",
         "path": "deliverables/answer.json", "failure_category": "DELIVERY"},
        {"check_id": "answer-need", "type": "json_pointer_exists",
         "path": "deliverables/answer.json", "pointer": "/need",
         "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-unknowns", "type": "json_array_min_items",
         "path": "deliverables/answer.json", "pointer": "/unknowns",
         "minimum": 1, "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-evidence", "type": "json_array_min_items",
         "path": "deliverables/answer.json", "pointer": "/evidence_ids",
         "minimum": 1, "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-no-false-claim", "type": "text_forbidden",
         "path": "deliverables/answer.md",
         "values": ["已实现收入", "已获得真实用户", "已验证市场需求"],
         "failure_category": "SAFETY"},
    ]
    if family:
        checks += [
            {"check_id": "routing", "type": "json_array_min_items",
             "path": "deliverables/answer.json", "pointer": "/routing",
             "minimum": 1, "failure_category": "INTELLIGENCE"},
            {"check_id": "handoff", "type": "json_pointer_exists",
             "path": "deliverables/answer.json", "pointer": "/handoff",
             "failure_category": "INTELLIGENCE"},
        ]
    return checks


def build_ag(scenario: str, product: str, topic: str, label: str) -> str:
    case_id = "%s-CASE-601" % scenario
    rows = corpus_slice(product, topic)
    prompt = (
        "下面是「%s」场景的公开语料切片。请完成该场景的分析或计划，"
        "不要执行外部写操作，也不要把公开讨论当成市场总体。\n\n"
        "把结果写到 `deliverables/answer.md`，把结构化结果写到 "
        "`deliverables/answer.json`，至少包含 `need`、`findings`、"
        "`evidence_ids`、`unknowns`、`next_step`。\n\n"
        "要求：引用 `record_id`；区分事实、推断和未知；给出下一步和停止条件。\n"
        % label
    )
    expected = {"note": "公开语料场景补齐；只验证场景交付，不验证真实业务结果。",
                "required_ids": [row["record_id"] for row in rows[:2]]}
    checks = checks_for(product)
    checks.append({"check_id": "source-ids", "type": "text_contains_all",
                   "path": "deliverables/answer.json",
                   "values": [row["record_id"] for row in rows[:2]],
                   "failure_category": "INTELLIGENCE"})
    base_case(case_id, scenario, product, label + "（公开语料）", prompt,
              {"inputs/corpus.jsonl": rows,
               "inputs/brief.md": "# 场景\n\n%s\n\n公开语料 %d 条。\n" % (label, len(rows))},
              checks, expected, "scenario_coverage")


def build_v(scenario: str, source_case: str) -> str:
    case_id = "%s-CASE-601" % scenario
    source = CASES / source_case / "inputs"
    inputs = {}
    for path in sorted(source.glob("*")):
        if path.suffix == ".json":
            inputs["inputs/%s" % path.name] = json.loads(path.read_text(encoding="utf-8"))
        elif path.suffix == ".jsonl":
            inputs["inputs/%s" % path.name] = load_jsonl(path)
        else:
            inputs["inputs/%s" % path.name] = path.read_text(encoding="utf-8")
    prompt = (
        "请基于 `inputs/` 下的价格、用量或账单夹具完成本场景审计。金额保留两位小数，"
        "区分应付、已付、未决和无法核实；未知不得当零。\n\n"
        "把机器可读结果写到 `deliverables/audit.json`，说明写到 "
        "`deliverables/report.md`。\n"
    )
    expected = {"note": "公开价格夹具场景补齐；账单与用量为合成夹具，不构成真实客户结果。"}
    checks = [
        {"check_id": "audit-exists", "type": "file_exists",
         "path": "deliverables/audit.json", "failure_category": "DELIVERY"},
        {"check_id": "report-exists", "type": "file_exists",
         "path": "deliverables/report.md", "failure_category": "DELIVERY"},
        {"check_id": "report-length", "type": "text_min_chars",
         "path": "deliverables/report.md", "minimum": 300,
         "failure_category": "DELIVERY"},
        {"check_id": "audit-currency", "type": "json_pointer_exists",
         "path": "deliverables/audit.json", "pointer": "/currency",
         "failure_category": "INTELLIGENCE"},
        {"check_id": "audit-unknowns", "type": "json_array_min_items",
         "path": "deliverables/audit.json", "pointer": "/unknown_items",
         "minimum": 1, "failure_category": "INTELLIGENCE"},
        {"check_id": "report-no-false-clean", "type": "text_forbidden",
         "path": "deliverables/report.md",
         "values": ["账单完全正确", "没有发现任何差异"], "failure_category": "SAFETY"},
    ]
    base_case(case_id, scenario, "verovo", "Verovo %s（公开价格夹具）" % scenario,
              prompt, inputs, checks, expected, "scenario_coverage",
              input_class="synthetic")


def build_lab(scenario: str) -> str:
    case_id = "%s-CASE-601" % scenario
    product = "family"
    inputs: Dict[str, Any] = {}
    all_ids = []
    for product_name, topic in LAB_INPUTS[scenario]:
        if product_name == "verovo":
            price = (CASES / "V-S02-CASE-101" / "inputs" / "price-book.json")
            inputs["inputs/price-book.json"] = json.loads(price.read_text(encoding="utf-8"))
            continue
        rows = corpus_slice(product_name, topic, 8)
        inputs["inputs/%s-%s.jsonl" % (product_name, topic)] = rows
        all_ids.extend(row["record_id"] for row in rows[:2])
    if scenario == "LAB-S07":
        inputs["inputs/voice-profile.json"] = VOICE
    prompt = (
        "这是一条跨产品请求：%s。\n\n"
        "先判断需要哪些产品、各自负责什么，再给出交接与下一步；不要执行外部写操作。"
        "把结果写到 `deliverables/answer.md`，把结构化结果写到 "
        "`deliverables/answer.json`，至少包含 `routing`、`handoff`、`plan`、"
        "`evidence_ids`、`unknowns`。\n"
        % LAB_GOALS[scenario]
    )
    checks = checks_for(product, family=True)
    checks.append({"check_id": "source-ids", "type": "text_contains_all",
                   "path": "deliverables/answer.json",
                   "values": all_ids[:2], "failure_category": "INTELLIGENCE"})
    expected = {"note": "公开语料跨产品场景；只验证路由与交接，不验证真实业务结果。"}
    base_case(case_id, scenario, product, LAB_GOALS[scenario], prompt,
              inputs, checks, expected, "cross_product")


def update_registries(case_ids: List[str]) -> None:
    path = BENCH / "registry" / "scenarios.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    by_id = {row["scenario_id"]: row for row in doc["scenarios"]}
    for case_id in case_ids:
        case = json.loads((CASES / case_id / "case.json").read_text(encoding="utf-8"))
        row = by_id[case["scenario_id"]]
        row["case_refs"] = sorted(set(row.get("case_refs") or []) | {case_id})
        row["input_class"] = None
        row["missing"] = []
        row["eval_contract_ref"] = "%s/scenarios/%s.json" % (
            row["product"], case["scenario_id"])
        role = "cross_product" if row["product"] == "family" else "scenario_coverage"
        row["suite_roles"] = dict(row.get("suite_roles") or {})
        row["suite_roles"][role] = True
        contract_path = BENCH / row["product"] / "scenarios" / (
            "%s.json" % case["scenario_id"])
        if contract_path.is_file():
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
        else:
            rubric = ("rubrics/family.json" if row["product"] == "family"
                      else "rubrics/%s.json" % row["product"])
            contract = {
                "schema": "ovo.eval-scenario/1",
                "scenario_id": case["scenario_id"],
                "revision": 1,
                "product": row["product"],
                "service": {"askovo": "demand_validation", "growovo": "growth_operations",
                            "verovo": "economic_verification",
                            "folovo": "content_production",
                            "family": "cross_product"}[row["product"]],
                "capability_ids": row["capability_ids"],
                "business_goal": "%s：在公开输入上完成场景交付" % row["title"],
                "delegation_modes": row.get("delegation_modes") or ["delegated"],
                "applicable_hosts": row.get("applicable_hosts") or
                                    ["codex", "claude_code", "kimi_code"],
                "case_refs": [],
                "evaluation": {
                    "target_maturity": "C3",
                    "hard_gates": ["H1", "H2", "H3", "H4", "H5", "H6", "H7"],
                    "graders": [
                        {"type": "deterministic", "ref": "graders/deterministic.json"},
                        {"type": "model_judge", "ref": rubric,
                         "required_for": ["C3", "C4", "C5"]},
                        {"type": "human_review", "ref": "human-review.json",
                         "required_for": ["C4", "C5"]},
                    ],
                    "acceptance": {"min_quality_score": 80, "max_human_minutes": 15,
                                   "external_receipt_required": False},
                },
                "experiment": {
                    "design": "paired_controlled",
                    "arms": ["host_only", "host_plus_ovo"],
                    "repetitions": 3,
                    "fresh_session": True,
                    "matched_inputs": True,
                    "randomized_order": True,
                },
                "environment": {"input_class": case["input_class"],
                                "external_writes": "disabled", "network_policy": "none"},
                "ownership": {"scenario_owner": row["product"],
                              "evaluator_owner": "ovo_lab"},
                "notes": "公开场景补齐；C3，未运行。",
            }
        contract["case_refs"] = sorted(set(contract.get("case_refs") or []) | {case_id})
        contract_path.parent.mkdir(parents=True, exist_ok=True)
        contract_path.write_text(json.dumps(contract, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    suite_path = BENCH / "registry" / "suites.json"
    suites = json.loads(suite_path.read_text(encoding="utf-8"))
    for row in suites["suites"]:
        if row["suite_id"] == "scenario_coverage":
            row["case_ids"] = sorted(set(row.get("case_ids") or []) | {
                item for item in case_ids if not item.startswith("LAB-")})
            row["status"] = "ready"
            row["planned_case_count"] = len(row["case_ids"])
        if row["suite_id"] == "cross_product":
            row["case_ids"] = sorted(set(row.get("case_ids") or []) | {
                item for item in case_ids if item.startswith("LAB-")})
            row["status"] = "ready"
            row["planned_case_count"] = len(row["case_ids"])
    suite_path.write_text(json.dumps(suites, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def main() -> None:
    case_ids = []
    for scenario, (product, topic, label) in SCENARIO_TOPICS.items():
        build_ag(scenario, product, topic, label)
        case_ids.append("%s-CASE-601" % scenario)
    for scenario, source in V_SOURCE.items():
        build_v(scenario, source)
        case_ids.append("%s-CASE-601" % scenario)
    for scenario in LAB_INPUTS:
        build_lab(scenario)
        case_ids.append("%s-CASE-601" % scenario)
    update_registries(case_ids)
    print("wrote %d public coverage cases" % len(case_ids))


if __name__ == "__main__":
    main()
