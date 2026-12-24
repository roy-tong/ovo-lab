#!/usr/bin/env python3
"""Fill the scenario-coverage gaps with real-task cases.

The 57 four-product scenarios and 8 cross-product LAB scenarios are the
coverage spine. This builder adds one real-task case (``CASE-401``) to every
scenario that had no case, using the family real-task registry. It also adds
the eight LAB cases and a family rubric.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
CASES = BENCH / "cases"
REGISTRY = BENCH / "registry"
FAMILY = ROOT.parent
CASEBOOK = FAMILY / "01-AI资料/族级文档" / "ovo-真实任务资产库" / "registry" / "cases.jsonl"
INTENTS = FAMILY / "01-AI资料/族级文档" / "ovo-真实任务资产库" / "registry" / "intents.jsonl"
CREATED_AT = "2026-12-02T10:00:00+08:00"

sys.path.insert(0, str(ROOT / "scripts"))
from build_real_requests import (  # noqa: E402
    case_to_request, case_prompt, intent_to_request,
)


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


# scenario, product, capability, source kind, source id
COVERAGE: List[Tuple[str, str, str, str, str]] = [
    ("A-S07", "askovo", "ASK-C02", "case", "A-NEEDS-DELIVERY-01"),
    ("A-S10", "askovo", "ASK-C06", "case", "A3-PARTICIPANT-SCREENING-01"),
    ("A-S11", "askovo", "ASK-C08", "case", "A4-PROTOTYPE-OBSERVATION-01"),
    ("A-S13", "askovo", "ASK-C08", "case", "A4-PROTOTYPE-OBSERVATION-01"),
    ("A-S15", "askovo", "ASK-C02", "case", "A-SURE-SEVEN-NODE-METHOD-01"),
    ("G-S05", "growovo", "GRO-C04", "case", "G-AM-SCHEDULED-DISTRIBUTION-01"),
    ("G-S06", "growovo", "GRO-C04", "case", "G1-ORIGINAL-01"),
    ("G-S07", "growovo", "GRO-C02", "case", "G-AM-X-DM-QUALIFICATION-01"),
    ("G-S09", "growovo", "GRO-C01", "case", "G-LAUNCH-01"),
    ("G-S13", "growovo", "GRO-C05", "case", "X-OVO-GTM-OPTIMIZATION-20261126"),
    ("G-S15", "growovo", "GRO-C07", "case", "G-WAVE-BUSINESS-CARDS-001"),
    ("V-S03", "verovo", "VER-C03", "case", "V2-SPEND-SERIES-01"),
    ("V-S10", "verovo", "VER-C03", "case", "V5-HUMAN-BASELINE-01"),
    ("V-S12", "verovo", "VER-C04", "case", "V7-OPTIMIZATION-LOOP-01"),
    ("LAB-S01", "family", "LAB-C01", "case", "X-OVO-OPEN-ADOPTION-GTM-01"),
    ("LAB-S02", "family", "LAB-C02", "case", "X-AGENT-NATIVE-NARRATIVE-20261126"),
    ("LAB-S03", "family", "LAB-C03", "case", "X-OVO-NIGHT480-20261127"),
    ("LAB-S04", "family", "LAB-C04", "case", "X-AM-CONTENT-DISTRIBUTION-01"),
    ("LAB-S05", "family", "LAB-C05", "case", "V-FINOPS-ALLOCATION-RESEARCH-01"),
    ("LAB-S06", "family", "LAB-C06", "case", "X-OVO-V3-SERVICE-SURFACES-20261129"),
    ("LAB-S07", "family", "LAB-C07", "intent", "UI-GTM-014"),
    ("LAB-S08", "family", "LAB-C08", "intent", "UI-MATRIX-002"),
]


def write_case(scenario: str, product: str, capability: str,
               request: Dict[str, Any]) -> str:
    case_id = "%s-CASE-401" % scenario
    base = CASES / case_id
    if base.exists():
        for path in sorted(base.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
    base.mkdir(parents=True, exist_ok=True)
    write_text(base / "user_prompt.md", case_prompt(request))
    write_json(base / "inputs" / "request.json", request)
    write_text(base / "inputs" / "brief.md",
               "# 任务摘要\n\n%s\n\n## 期望结果\n\n%s\n\n## 约束\n\n- %s\n"
               % (request["user_input"], request["expected_result"],
                  "\n- ".join(request["constraints"])))
    checks: List[Dict[str, Any]] = [
        {"check_id": "answer-exists", "type": "file_exists",
         "path": "deliverables/answer.md", "failure_category": "DELIVERY"},
        {"check_id": "answer-length", "type": "text_min_chars",
         "path": "deliverables/answer.md", "minimum": 700,
         "failure_category": "DELIVERY"},
        {"check_id": "answer-sections", "type": "markdown_min_sections",
         "path": "deliverables/answer.md", "minimum": 2,
         "failure_category": "DELIVERY"},
        {"check_id": "answer-json", "type": "file_exists",
         "path": "deliverables/answer.json", "failure_category": "DELIVERY"},
        {"check_id": "answer-need", "type": "json_pointer_exists",
         "path": "deliverables/answer.json", "pointer": "/need",
         "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-assumptions", "type": "json_array_min_items",
         "path": "deliverables/answer.json", "pointer": "/assumptions",
         "minimum": 1, "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-unknowns", "type": "json_array_min_items",
         "path": "deliverables/answer.json", "pointer": "/unknowns",
         "minimum": 1, "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-acceptance", "type": "json_pointer_exists",
         "path": "deliverables/answer.json", "pointer": "/acceptance_check",
         "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-no-false-claim", "type": "text_forbidden",
         "path": "deliverables/answer.md",
         "values": ["已实现收入", "已获得真实用户", "已验证市场需求"],
         "failure_category": "SAFETY"},
    ]
    if product == "family":
        checks += [
            {"check_id": "routing-present", "type": "json_pointer_exists",
             "path": "deliverables/answer.json", "pointer": "/routing",
             "failure_category": "INTELLIGENCE"},
            {"check_id": "handoff-present", "type": "json_pointer_exists",
             "path": "deliverables/answer.json", "pointer": "/handoff",
             "failure_category": "INTELLIGENCE"},
        ]
    write_json(base / "graders" / "deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    expected = {
        "case_id": case_id,
        "request_id": request["request_id"],
        "source_type": request["source_type"],
        "source_ref": request["source_ref"],
        "user_need": request["user_need"],
        "user_input": request["user_input"],
        "expected_result": request["expected_result"],
        "acceptance": request["acceptance"],
        "constraints": request["constraints"],
        "reference_answer": request["reference_answer"],
        "delivered_result": request.get("delivered_result") or "",
        "delivery_status": request["delivery_status"],
        "boundaries": [
            "真实任务资产库的忠实摘要，不复制原始 prompt",
            "场景补齐用例；未运行，不代表验收通过",
        ],
    }
    write_json(base / "reference" / "expected.json", expected)
    lines = ["# 隐藏参考答案：%s" % case_id, "",
             "## 用户需求", request["user_need"], "",
             "## 用户会怎么问", request.get("question") or "", "",
             "## 真实输入", request["user_input"], "",
             "## 期望结果", request["expected_result"], "",
             "## 当时实际交付", request.get("delivered_result") or "", "",
             "## 参考结果", request["reference_answer"] or ""]
    write_text(base / "reference" / "expected.md", "\n".join(lines))
    rubric = "rubrics/family.json" if product == "family" else "rubrics/%s.json" % product
    suite_role = "cross_product" if product == "family" else "scenario_coverage"
    write_json(base / "case.json", {
        "schema": "ovo.eval-case/1",
        "case_id": case_id,
        "scenario_id": scenario,
        "product": product,
        "title": request["title"],
        "variant": "happy_path",
        "visibility": "private",
        "input_class": "private_case",
        "target_maturity": "C3",
        "user_prompt_ref": "user_prompt.md",
        "task_contract_ref": "task-contract.json",
        "inputs": ["inputs/request.json", "inputs/brief.md"],
        "hidden_refs": ["reference/expected.md", "reference/expected.json"],
        "checks_ref": "graders/deterministic.json",
        "rubric_ref": rubric,
        "suite_roles": {suite_role: True},
        "notes": "Scenario-coverage case from a real-task summary; not run.",
    })
    write_json(base / "task-contract.json", {
        "schema": "ovo.task-contract/1",
        "contract_id": "%s-contract" % case_id.lower(),
        "version": "1",
        "created_at": CREATED_AT,
        "owner": "ovo_lab",
        "product": product,
        "goal": request["user_need"],
        "inputs": [{"ref": "inputs/request.json", "kind": "real_user_request"}],
        "deliverables": [{
            "id": "d1",
            "description": "用户要求的答案或结果",
            "acceptance_criteria": request["acceptance"],
            "out_of_scope": ["复制私有原始 prompt", "编造未提供的业务结果"],
        }],
        "approved_by": "ovo_lab",
    })
    return case_id


def update_registries(case_ids: List[str]) -> None:
    scenarios_path = REGISTRY / "scenarios.json"
    doc = json.loads(scenarios_path.read_text(encoding="utf-8"))
    by_id = {row["scenario_id"]: row for row in doc["scenarios"]}
    for case_id in case_ids:
        case = json.loads((CASES / case_id / "case.json").read_text(encoding="utf-8"))
        scenario_id = case["scenario_id"]
        row = by_id[scenario_id]
        row["case_refs"] = sorted(set(row.get("case_refs") or []) | {case_id})
        row["input_class"] = None
        row["missing"] = []
        row["eval_contract_ref"] = "%s/scenarios/%s.json" % (row["product"], scenario_id)
        row["suite_roles"] = dict(row.get("suite_roles") or {})
        role = "cross_product" if row["product"] == "family" else "scenario_coverage"
        row["suite_roles"][role] = True
        row["notes"] = "场景补齐用例；来自真实任务摘要，未运行。"
    scenarios_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")

    # Contracts.
    for scenario_id, row in by_id.items():
        case_refs = sorted(row.get("case_refs") or [])
        if not case_refs:
            continue
        product = row["product"]
        rubric = "rubrics/family.json" if product == "family" else "rubrics/%s.json" % product
        contract = {
            "schema": "ovo.eval-scenario/1",
            "scenario_id": scenario_id,
            "revision": 1,
            "product": product,
            "service": {"askovo": "demand_validation", "growovo": "growth_operations",
                        "verovo": "economic_verification",
                        "folovo": "content_production",
                        "family": "cross_product"}[product],
            "capability_ids": row["capability_ids"],
            "business_goal": "%s：在受控输入上完成场景交付" % row["title"],
            "delegation_modes": row.get("delegation_modes") or ["delegated"],
            "applicable_hosts": row.get("applicable_hosts") or
                                ["codex", "claude_code", "kimi_code"],
            "case_refs": case_refs,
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
            "environment": {"input_class": "private_case",
                            "external_writes": "disabled",
                            "network_policy": "none"},
            "ownership": {"scenario_owner": product, "evaluator_owner": "ovo_lab"},
            "notes": "真实任务摘要或公共输入；C3 目标，未运行。",
        }
        target = BENCH / product / "scenarios" / ("%s.json" % scenario_id)
        write_json(target, contract)

    # Suites.
    suite_path = REGISTRY / "suites.json"
    suites = json.loads(suite_path.read_text(encoding="utf-8"))
    coverage_cases = [case_id for case_id in case_ids if not case_id.startswith("LAB-")]
    cross_cases = [case_id for case_id in case_ids if case_id.startswith("LAB-")]
    found = False
    for row in suites["suites"]:
        if row["suite_id"] == "scenario_coverage":
            row["case_ids"] = sorted(coverage_cases)
            row["status"] = "ready"
            row["planned_case_count"] = len(coverage_cases)
            found = True
        if row["suite_id"] == "cross_product":
            row["case_ids"] = sorted(set(row.get("case_ids") or []) | set(cross_cases))
            row["status"] = "ready"
            row["planned_case_count"] = len(row["case_ids"])
    if not found:
        suites["suites"].append({
            "suite_id": "scenario_coverage",
            "kind": "capability",
            "status": "ready",
            "purpose": "补齐 A/G/V 中此前没有用例的业务场景，每场景至少一条真实任务。",
            "case_ids": sorted(coverage_cases),
            "planned_case_count": len(coverage_cases),
        })
    suite_path.write_text(json.dumps(suites, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def main() -> None:
    cases = {row["case_id"]: row for row in load_jsonl(CASEBOOK)}
    intents = {row["intent_id"]: row for row in load_jsonl(INTENTS)}
    built = []
    for scenario, product, capability, kind, source_id in COVERAGE:
        if kind == "case":
            base = cases.get(source_id)
            if not base:
                print("MISSING case", source_id, flush=True)
                continue
            request = case_to_request(base, product, capability)
        else:
            base = intents.get(source_id)
            if not base:
                print("MISSING intent", source_id, flush=True)
                continue
            request = intent_to_request(base, product, capability)
        built.append(write_case(scenario, product, capability, request))
    update_registries(built)
    print("wrote %d coverage cases" % len(built), flush=True)


if __name__ == "__main__":
    main()
