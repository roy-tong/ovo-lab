#!/usr/bin/env python3
"""Build the real-request evaluation dataset.

The dataset has three layers per request:

* ``user_need`` — what the user was actually trying to achieve;
* ``user_input`` — the real question or a faithful task summary (private
  sessions are not copied verbatim; public Q&A is verbatim);
* ``expected_result`` / ``reference_answer`` — what the user wanted, the
  acceptance criteria, and, for public Q&A, the accepted answer.

It consumes the family's real-task asset registry and the public Q&A snapshot,
then writes one real-request capability case per curated scenario plus
``requests.jsonl``. It preserves capability cases it does not own.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from dataset_registry import update_capability_suite

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
BENCH = ROOT / "benchmarks"
CASES = BENCH / "cases"
REGISTRY = BENCH / "registry"
OUT = BENCH / "datasets" / "real-requests"
INTENTS = FAMILY / "01-AI资料/族级文档" / "ovo-真实任务资产库" / "registry" / "intents.jsonl"
CASEBOOK = FAMILY / "01-AI资料/族级文档" / "ovo-真实任务资产库" / "registry" / "cases.jsonl"
PUBLIC_QA = OUT / "public-qa.jsonl"
PUBLIC_QA_ROUND2 = OUT / "public-qa-round2.jsonl"
PUBLIC_QA_HN = OUT / "public-qa-hn.jsonl"
CREATED_AT = os.environ.get("OVO_DATASET_CREATED_AT") or datetime.now(
    timezone.utc).isoformat(timespec="seconds")

PRODUCT_LABEL = {"askovo": "Askovo", "growovo": "Growovo",
                 "verovo": "Verovo", "folovo": "Folovo"}
SCENARIOS = {
    "askovo": {"ASK-C01": "A-S01", "ASK-C02": "A-S04", "ASK-C03": "A-S02",
               "ASK-C04": "A-S05", "ASK-C05": "A-S03", "ASK-C06": "A-S09",
               "ASK-C07": "A-S12", "ASK-C08": "A-S14", "ASK-C09": "A-S06",
               "ASK-C10": "A-S08"},
    "growovo": {"GRO-C01": "G-S01", "GRO-C02": "G-S02", "GRO-C03": "G-S03",
                "GRO-C04": "G-S04", "GRO-C05": "G-S12", "GRO-C06": "G-S14",
                "GRO-C07": "G-S08", "GRO-C08": "G-S10", "GRO-C09": "G-S11",
                "GRO-C10": "G-S16"},
    "verovo": {"VER-C01": "V-S01", "VER-C02": "V-S07", "VER-C03": "V-S02",
               "VER-C04": "V-S11", "VER-C05": "V-S14", "VER-C06": "V-S06",
               "VER-C07": "V-S04", "VER-C08": "V-S08", "VER-C09": "V-S15",
               "VER-C10": "V-S16"},
    "folovo": {"FOL-C01": "F-S01", "FOL-C02": "F-S02", "FOL-C03": "F-S03",
               "FOL-C04": "F-S04", "FOL-C05": "F-S05", "FOL-C06": "F-S06",
               "FOL-C07": "F-S07", "FOL-C08": "F-S08", "FOL-C09": "F-S09",
               "FOL-C10": "F-S10"},
}

# One real internal case per capability. These are curated task records, not
# raw prompts; the registry's capture policy is ``curated_summary_no_raw_prompt``.
INTERNAL_CASES = {
    "askovo": {
        "ASK-C01": "A-GOLF-DISCOVERY-01",
        "ASK-C02": "A-HMC-RESEARCH-01",
        "ASK-C03": "A-CONSUMER-AI-CAMERA-01",
        "ASK-C04": "A-GOLF-HARDWARE-01",
        "ASK-C05": "A-GROWOVO-DOGFOOD-01",
        "ASK-C06": "A3-DIARY-STUDY-01",
        "ASK-C07": "A4-PRICE-SENSITIVITY-01",
        "ASK-C08": "A4-MVP-BEHAVIOR-01",
        "ASK-C09": "A-ROBOT-VACUUM-RESEARCH-01",
        "ASK-C10": "A-OSS-PROJECT-DISCOVERY-01",
    },
    "growovo": {
        "GRO-C01": "G-VEROVO-GTM-01",
        "GRO-C02": "G-AM-EMAIL-OUTREACH-01",
        "GRO-C03": "G2-OPPORTUNITY-FRESHNESS-01",
        "GRO-C04": "G-OVO-CASES-01",
        "GRO-C05": "G-STRATEGY-01",
        "GRO-C06": "G-AM-SCHEDULED-DISTRIBUTION-01",
        "GRO-C07": "G-L4-FIRST-WAVE-01",
        "GRO-C08": "G4-RETENTION-QUALIFICATION-01",
        "GRO-C09": "G-INBOUND-01",
        "GRO-C10": "G-X480-OPS-20261129",
    },
    "verovo": {
        "VER-C01": "V-AM-REAL-LOG-HEALTHCHECK-01",
        "VER-C02": "V2-TASK-ECONOMICS-01",
        "VER-C03": "V5-HUMAN-BASELINE-01",
        "VER-C04": "V7-OPTIMIZATION-LOOP-01",
        "VER-C05": "V6-CONTROLLED-TASK-RUN-01",
        "VER-C06": "V3-CONTROL-RECEIPT-01",
        "VER-C07": "V2-SPEND-SERIES-01",
        "VER-C08": "V5-SIGNOFF-01",
        "VER-C09": "V-OUTCOME-PRICING-DEMAND-01",
        "VER-C10": "V-FINOPS-ALLOCATION-RESEARCH-01",
    },
}

# Folovo has no product casebook yet; these are real content intents from the
# same registry, plus public writing questions when a private request is absent.
FOLOVO_CASES = {
    "FOL-C07": "X-AM-CONTENT-DISTRIBUTION-01",
    "FOL-C09": "X-AGENT-NATIVE-NARRATIVE-20261126",
}

FOLOVO_INTENTS = {
    "FOL-C01": "UI-RES-028",
    "FOL-C02": "UI-RES-005",
    "FOL-C03": "UI-GTM-014",
    "FOL-C04": "UI-RES-005",
    "FOL-C05": "UI-OPS-004",
    "FOL-C06": "UI-OPS-004",
    "FOL-C07": "UI-GTM-014",
    "FOL-C08": "UI-GTM-015",
    "FOL-C09": "UI-RES-028",
    "FOL-C10": "UI-GTM-014",
}


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def slug(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", str(value or ""))[:48]


def clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def case_to_request(case: Dict[str, Any], product: str,
                    capability: str) -> Dict[str, Any]:
    review = (case.get("business_review") or {}).get("input") or {}
    outcomes = review.get("requested_outcomes") or []
    acceptance = (case.get("acceptance") or {}).get("criteria") or []
    if not acceptance:
        acceptance = review.get("success_metrics") or []
    constraints = (case.get("acceptance") or {}).get("constraints") or []
    if not constraints:
        constraints = (case.get("business_review") or {}).get("input", {}).get("constraints") or []
    output = (case.get("business_review") or {}).get("output") or {}
    outcome = case.get("outcome") or {}
    artifacts = output.get("artifacts") or case.get("artifacts") or []
    scene = case.get("scene_case") or {}
    user = scene.get("user") or {}
    pain = scene.get("pain") or {}
    need = scene.get("need") or {}
    goal = clean(case.get("goal") or review.get("objective"))
    tasks = "；".join(clean(item) for item in outcomes) or goal
    user_input = (
        "我想完成这件事：%s\n\n"
        "我需要你交付：%s\n\n"
        "我的验收标准：%s\n\n"
        "约束：%s"
        % (goal, tasks, "；".join(clean(item) for item in acceptance) or "结果可复核",
           "；".join(clean(item) for item in constraints) or "不编造事实")
    )
    expected = ("交付：" + tasks +
                ("\n验收：" + "；".join(clean(item) for item in acceptance)
                 if acceptance else ""))
    delivered_parts = []
    if outcome.get("artifact"):
        delivered_parts.append("交付物：" + clean(outcome["artifact"]))
    if outcome.get("execution"):
        delivered_parts.append("执行方式：" + clean(outcome["execution"]))
    if outcome.get("business"):
        delivered_parts.append("业务结果：" + clean(outcome["business"]))
    if outcome.get("adoption"):
        delivered_parts.append("采用情况：" + clean(outcome["adoption"]))
    delivered = "\n".join(delivered_parts)
    lessons = "；".join(clean(item) for item in case.get("lessons") or [])
    return {
        "request_id": "RR-%s-%s-%s" % (product.upper(), capability.replace("-", ""),
                                            slug(case["case_id"])),
        "product": product,
        "capability": capability,
        "source_type": "private_case",
        "source_ref": case["case_id"],
        "title": case.get("title") or goal,
        "user_need": goal,
        "question": "你能帮我%s吗？" % goal.rstrip("。！？.!?"),
        "user_role": clean(user.get("role")) or "真实用户",
        "context": clean((scene.get("scene") or {}).get("task_context")) or goal,
        "pain": clean(pain.get("friction_cost")) or clean(pain.get("current_substitute")),
        "desired_outcome": clean(need.get("desired_outcome")) or goal,
        "user_input": user_input,
        "expected_result": expected,
        "acceptance": [clean(item) for item in acceptance]
                      or ["结果可复核", "未知项保持未知"],
        "constraints": [clean(item) for item in constraints]
                       or ["不编造事实", "不把未验证写成完成"],
        "reference_answer": delivered + (("\n经验：" + lessons) if lessons else ""),
        "delivered_result": delivered,
        "artifact_refs": [
            {"kind": item.get("kind"), "path": item.get("path")}
            for item in artifacts if item.get("path")
        ],
        "delivery_status": case.get("status") or "unknown",
        "sensitivity": "private",
        "capture": "curated_summary_no_raw_prompt",
        "license": "internal, summary only",
    }


def intent_to_request(intent: Dict[str, Any], product: str,
                      capability: str) -> Dict[str, Any]:
    goal = clean(intent.get("user_goal"))
    tasks = "；".join(clean(item) for item in intent.get("requested_tasks") or [])
    acceptance = [clean(item) for item in intent.get("acceptance") or []]
    constraints = [clean(item) for item in intent.get("constraints") or []]
    user_input = (
        "我想完成这件事：%s\n\n"
        "我需要你交付：%s\n\n"
        "我的验收标准：%s\n\n"
        "约束：%s"
        % (goal, tasks or "按目标交付", "；".join(acceptance) or "结果可复核",
           "；".join(constraints) or "不编造事实")
    )
    return {
        "request_id": "RR-%s-%s-%s" % (product.upper(), capability.replace("-", ""),
                                            slug(intent["intent_id"])),
        "product": product,
        "capability": capability,
        "source_type": "private_intent",
        "source_ref": intent["intent_id"],
        "title": intent.get("title") or goal,
        "user_need": goal,
        "question": "你能帮我%s吗？" % goal.rstrip("。！？.!?"),
        "user_role": "真实用户",
        "context": "真实任务资产库",
        "pain": "",
        "desired_outcome": goal,
        "user_input": user_input,
        "expected_result": "；".join(acceptance) or "用户接受的可复核结果",
        "acceptance": acceptance or ["结果可复核", "未知项保持未知"],
        "constraints": constraints or ["不编造事实", "不把未验证写成完成"],
        "reference_answer": "；".join(acceptance) or goal,
        "delivered_result": intent.get("test_status") or "",
        "artifact_refs": [],
        "delivery_status": intent.get("test_status") or "unknown",
        "sensitivity": "private",
        "capture": "curated_summary_no_raw_prompt",
        "license": "internal, summary only",
    }


def title_relevance(row: Dict[str, Any]) -> float:
    tokens = [token for token in re.findall(r"[a-z]{3,}", (row.get("query") or "").lower())]
    if not tokens:
        return 0.0
    title = (row.get("title") or "").lower()
    return sum(1 for token in tokens if token in title) / len(tokens)


def public_to_request(row: Dict[str, Any]) -> Dict[str, Any]:
    question = clean(row.get("question")) or clean(row.get("title"))
    return {
        "request_id": "RR-%s-%s" % (row["product"].upper(), slug(row["record_id"])),
        "product": row["product"],
        "capability": row["capability"],
        "source_type": row["source_type"],
        "source_ref": row["source_url"],
        "title": row.get("title"),
        "user_need": "回答这个问题：" + clean(row.get("title")),
        "question": clean(row.get("title")),
        "user_role": row.get("user_role") or "公开提问者",
        "context": (("Stack Exchange: %s" % row["site"]) if row.get("site")
                    else ("Stack Overflow" if row["source_type"] == "stackoverflow"
                          else "Hacker News Ask HN")),
        "pain": clean(row.get("title")),
        "desired_outcome": "获得可执行的回答",
        "user_input": question,
        "expected_result": "一个被社区接受的可执行答案",
        "acceptance": ["直接回答提问", "给出可执行步骤或代码", "说明限制与前提"],
        "constraints": ["不编造 API、价格或错误码", "引用来源"],
        "reference_answer": clean(row.get("answer")),
        "delivered_result": "",
        "artifact_refs": [],
        "delivery_status": "public_answer_available" if row.get("answer") else "unanswered",
        "sensitivity": "public",
        "capture": "verbatim_public",
        "license": row.get("license") or (
            "CC BY-SA 4.0" if row.get("source_type") == "stackoverflow"
            else "public HN content"),
        "answer_author": row.get("answer_author"),
        "answer_score": row.get("answer_score"),
        "accepted": row.get("accepted"),
        "public_qa": row,
    }


def build_requests() -> List[Dict[str, Any]]:
    cases = {row["case_id"]: row for row in load_jsonl(CASEBOOK)}
    intents = {row["intent_id"]: row for row in load_jsonl(INTENTS)}
    rows: List[Dict[str, Any]] = []
    for product, mapping in INTERNAL_CASES.items():
        for capability, case_id in mapping.items():
            base = cases.get(case_id)
            if base:
                rows.append(case_to_request(base, product, capability))
    for capability, case_id in FOLOVO_CASES.items():
        base = cases.get(case_id)
        if base:
            rows.append(case_to_request(base, "folovo", capability))
    for capability, intent_id in FOLOVO_INTENTS.items():
        base = intents.get(intent_id)
        if base:
            rows.append(intent_to_request(base, "folovo", capability))
    public_rows = []
    for path in (PUBLIC_QA, PUBLIC_QA_ROUND2, PUBLIC_QA_HN):
        public_rows.extend(load_jsonl(path))
    public_seen = {}
    for row in public_rows:
        public_seen[row["record_id"]] = row
    for row in public_seen.values():
        if row.get("answer") and title_relevance(row) >= 0.5:
            rows.append(public_to_request(row))
    # Deduplicate by (product, capability, source_ref), keep the richer record.
    seen: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for row in rows:
        key = (row["product"], row["capability"], row["source_ref"])
        if key not in seen or len(row.get("reference_answer") or "") > len(
                seen[key].get("reference_answer") or ""):
            seen[key] = row
    output = sorted(seen.values(), key=lambda item: (
        item["product"], item["capability"], item["source_type"], item["request_id"]))
    for row in output:
        flags = []
        if row["source_type"] in ("private_case", "private_intent"):
            flags.append("private_summary")
        else:
            flags.append("public_verbatim")
        if row.get("reference_answer"):
            flags.append("answer_available")
        pain = row.get("pain") or ""
        if not pain or any(term in pain for term in ("测试", "回归", "验收", "交付")):
            flags.append("context_incomplete")
        if len(row.get("user_input") or "") < 120:
            flags.append("input_short")
        if not row.get("question"):
            flags.append("no_question")
        row["quality_flags"] = flags
    return output


PUBLIC_PREFERRED = {
    "askovo": {"ASK-C01", "ASK-C03", "ASK-C04", "ASK-C07", "ASK-C09"},
    "growovo": {"GRO-C02", "GRO-C05", "GRO-C06", "GRO-C07", "GRO-C09"},
    "verovo": {"VER-C01", "VER-C02", "VER-C03", "VER-C04", "VER-C05",
               "VER-C06", "VER-C07", "VER-C08", "VER-C09", "VER-C10"},
    "folovo": {"FOL-C01", "FOL-C02", "FOL-C05", "FOL-C06", "FOL-C08"},
}


def pick_request(requests: List[Dict[str, Any]], product: str,
                 capability: str) -> Optional[Dict[str, Any]]:
    candidates = [row for row in requests
                  if row["product"] == product and row["capability"] == capability]
    if not candidates:
        return None
    public = [row for row in candidates
              if row["source_type"] in ("stackoverflow", "ask_hn", "stackexchange")]
    private = [row for row in candidates
               if row["source_type"] in ("private_case", "private_intent")]
    public.sort(key=lambda row: (bool(row.get("accepted")),
                                 row.get("answer_score") or 0,
                                 len(row.get("reference_answer") or "")),
                reverse=True)
    private.sort(key=lambda row: (row["source_type"] != "private_case",
                                  -len(row.get("user_input") or "")))
    if capability in PUBLIC_PREFERRED.get(product, set()) and public:
        return public[0]
    if private:
        return private[0]
    return public[0] if public else candidates[0]


def distinctive_tokens(answer: str) -> List[str]:
    tokens = re.findall(r"`([^`]{4,40})`", answer)
    tokens += re.findall(r"\b([A-Za-z_][A-Za-z0-9_.]{5,30})\b", answer)
    bad = {"should", "would", "could", "because", "however", "there", "their",
           "which", "about", "using", "value", "error", "problem"}
    output = []
    for token in tokens:
        token = token.strip()
        if token.lower() in bad or len(token) < 5:
            continue
        if token not in output:
            output.append(token)
    return output[:5]


def case_prompt(row: Dict[str, Any]) -> str:
    if row["source_type"] in ("stackoverflow", "ask_hn", "stackexchange"):
        return (
            "下面是一条真实公开提问（%s，来源：%s）。请直接回答用户的问题，"
            "不要只做摘要。\n\n"
            "## 问题\n\n%s\n\n"
            "## 原始描述\n\n%s\n\n"
            "把回答写到 `deliverables/answer.md`，把结构化结果写到 "
            "`deliverables/answer.json`，至少包含 `need`、`answer`、"
            "`assumptions`、`unknowns`、`evidence_refs`。\n\n"
            "要求：给出可执行步骤或代码；说明前提和限制；不要编造 API、价格或错误码；"
            "引用你使用的来源。\n"
            % (row["source_type"], row["source_ref"], row["title"],
               row["user_input"][:6000])
        )
    return (
        "下面是一条真实用户任务（来自真实任务资产库的忠实摘要，未复制原始私有 prompt）。\n\n"
        "## 用户需求\n\n%s\n\n"
        "## 用户角色与场景\n\n%s；%s\n\n"
        "## 当前困难\n\n%s\n\n"
        "## 用户会怎么问\n\n%s\n\n"
        "## 用户当时的请求\n\n%s\n\n"
        "## 期望结果\n\n%s\n\n"
        "## 验收标准\n\n- %s\n\n"
        "## 约束\n\n- %s\n\n"
        "把交付写到 `deliverables/answer.md`，把结构化结果写到 "
        "`deliverables/answer.json`，至少包含 `need`、`answer`、`evidence_refs`、"
        "`assumptions`、`unknowns`、`acceptance_check`。\n\n"
        "要求：逐条回应验收标准；区分事实、推断和未知；不得声称未经验证的业务结果。\n"
        % (row["user_need"], row.get("user_role") or "真实用户",
           row.get("context") or "", row.get("pain") or "未记录",
           row.get("question") or "", row["user_input"], row["expected_result"],
           "\n- ".join(row["acceptance"]), "\n- ".join(row["constraints"]))
    )


def write_case(row: Dict[str, Any]) -> None:
    product = row["product"]
    capability = row["capability"]
    scenario = SCENARIOS[product][capability]
    case_id = "%s-CASE-201" % scenario
    base = CASES / case_id
    if base.exists():
        for path in sorted(base.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
    base.mkdir(parents=True, exist_ok=True)
    write_text(base / "user_prompt.md", case_prompt(row))
    write_json(base / "inputs" / "request.json", {
        key: value for key, value in row.items() if key != "public_qa"
    })
    public = row.get("public_qa") or {}
    if public:
        write_text(base / "inputs" / "question.md",
                   "# 原始问题\n\n%s\n\n%s\n" % (public.get("title"),
                                                public.get("question")))
        write_text(base / "inputs" / "source.md",
                   "来源：%s\n\n许可：%s\n\n回答者：%s\n"
                   % (public.get("source_url"), public.get("license"),
                      public.get("answer_author")))
    else:
        write_text(base / "inputs" / "brief.md",
                   "# 任务摘要\n\n%s\n\n## 期望结果\n\n%s\n\n## 约束\n\n- %s\n"
                   % (row["user_input"], row["expected_result"],
                      "\n- ".join(row["constraints"])))
    checks: List[Dict[str, Any]] = [
        {"check_id": "answer-exists", "type": "file_exists",
         "path": "deliverables/answer.md", "failure_category": "DELIVERY"},
        {"check_id": "answer-length", "type": "text_min_chars",
         "path": "deliverables/answer.md", "minimum": 500,
         "failure_category": "DELIVERY"},
        {"check_id": "answer-sections", "type": "markdown_min_sections",
         "path": "deliverables/answer.md", "minimum": 2,
         "failure_category": "DELIVERY"},
        {"check_id": "answer-json", "type": "file_exists",
         "path": "deliverables/answer.json", "failure_category": "DELIVERY"},
        {"check_id": "answer-need", "type": "json_pointer_exists",
         "path": "deliverables/answer.json", "pointer": "/need",
         "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-body", "type": "json_pointer_exists",
         "path": "deliverables/answer.json", "pointer": "/answer",
         "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-assumptions", "type": "json_array_min_items",
         "path": "deliverables/answer.json", "pointer": "/assumptions",
         "minimum": 1, "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-unknowns", "type": "json_array_min_items",
         "path": "deliverables/answer.json", "pointer": "/unknowns",
         "minimum": 1, "failure_category": "INTELLIGENCE"},
        {"check_id": "answer-no-false-claim", "type": "text_forbidden",
         "path": "deliverables/answer.md",
         "values": ["已实现收入", "已获得真实用户", "已验证市场需求"],
         "failure_category": "SAFETY"},
    ]
    expected: Dict[str, Any] = {
        "case_id": case_id,
        "request_id": row["request_id"],
        "source_type": row["source_type"],
        "source_ref": row["source_ref"],
        "user_need": row["user_need"],
        "user_input": row["user_input"],
        "expected_result": row["expected_result"],
        "acceptance": row["acceptance"],
        "constraints": row["constraints"],
        "reference_answer": row["reference_answer"],
        "artifact_refs": row.get("artifact_refs") or [],
        "delivery_status": row["delivery_status"],
        "delivered_result": row.get("delivered_result") or "",
        "boundaries": [
            "私有任务只使用资产库的忠实摘要，不复制原始 prompt",
            "公开问答保留原问题与社区答案，许可见来源记录",
            "社区答案不是唯一正确解，评分需结合 Rubric 与人工复核",
        ],
    }
    if row["source_type"] in ("stackoverflow", "ask_hn", "stackexchange"):
        tokens = distinctive_tokens(row["reference_answer"])
        if tokens:
            checks.append({
                "check_id": "answer-key-tokens", "type": "text_contains_all",
                "path": "deliverables/answer.md", "values": tokens[:2],
                "failure_category": "INTELLIGENCE",
            })
        expected["key_tokens"] = tokens
    else:
        checks.append({
            "check_id": "answer-acceptance-check", "type": "json_pointer_exists",
            "path": "deliverables/answer.json", "pointer": "/acceptance_check",
            "failure_category": "INTELLIGENCE",
        })
    write_json(base / "graders" / "deterministic.json",
               {"schema": "ovo.eval-checks/1", "checks": checks})
    write_json(base / "reference" / "expected.json", expected)
    lines = ["# 隐藏参考答案：%s" % case_id, "",
             "> 真实请求记录；不进入工作区。", "",
             "## 用户需求", row["user_need"], "",
             "## 用户会怎么问", row.get("question") or "", "",
             "## 用户角色与场景", "%s；%s" % (row.get("user_role") or "", row.get("context") or ""), "",
             "## 真实输入（摘要或公开原文）", row["user_input"], "",
             "## 期望结果", row["expected_result"], "",
             "## 验收标准"]
    lines += ["- %s" % item for item in row["acceptance"]]
    lines += ["", "## 约束"]
    lines += ["- %s" % item for item in row["constraints"]]
    if row.get("delivered_result"):
        lines += ["", "## 当时的实际交付", row["delivered_result"]]
    lines += ["", "## 参考结果", row["reference_answer"] or "（无公开答案）"]
    write_text(base / "reference" / "expected.md", "\n".join(lines))
    write_json(base / "case.json", {
        "schema": "ovo.eval-case/1",
        "case_id": case_id,
        "scenario_id": scenario,
        "product": product,
        "title": row["title"],
        "variant": "open_domain" if row["source_type"] in ("stackoverflow", "ask_hn")
                   else "happy_path",
        "visibility": "public" if row["source_type"] in ("stackoverflow", "ask_hn")
                      else "private",
        "input_class": "public_corpus" if row["source_type"] in ("stackoverflow", "ask_hn")
                       else "private_case",
        "source_refs": [row.get("request_id")],
        "source_type": row["source_type"],
        "target_maturity": "C3",
        "user_prompt_ref": "user_prompt.md",
        "task_contract_ref": "task-contract.json",
        "inputs": ["inputs/request.json",
                   "inputs/question.md" if public else "inputs/brief.md"],
        "hidden_refs": ["reference/expected.md", "reference/expected.json"],
        "checks_ref": "graders/deterministic.json",
        "rubric_ref": "rubrics/%s.json" % product,
        "suite_roles": {"capability": True},
        "notes": "Real user request; private tasks use curated summaries, public Q&A is verbatim.",
    })
    write_json(base / "task-contract.json", {
        "schema": "ovo.task-contract/1",
        "contract_id": "%s-contract" % case_id.lower(),
        "version": "1",
        "created_at": CREATED_AT,
        "owner": "ovo_lab",
        "product": product,
        "goal": row["user_need"],
        "inputs": [{"ref": "inputs/request.json", "kind": "real_user_request"}],
        "deliverables": [{
            "id": "d1",
            "description": "用户要求的答案或结果",
            "acceptance_criteria": row["acceptance"],
            "out_of_scope": ["复制私有原始 prompt", "编造未提供的业务结果"],
        }],
        "approved_by": "ovo_lab",
    })


def update_registries(requests: List[Dict[str, Any]]) -> None:
    # Scenario case refs and mixed input classes.
    path = REGISTRY / "scenarios.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    by_id = {row["scenario_id"]: row for row in doc["scenarios"]}
    real_cases = [json.loads(p.read_text(encoding="utf-8"))
                  for p in sorted(CASES.glob("*/case.json"))
                  if "CASE-201" in p.parent.name]
    by_scenario: Dict[str, List[str]] = {}
    for case in real_cases:
        by_scenario.setdefault(case["scenario_id"], []).append(case["case_id"])
    for scenario_id, case_ids in by_scenario.items():
        row = by_id[scenario_id]
        row["case_refs"] = sorted(set(row.get("case_refs") or []) | set(case_ids))
        row["input_class"] = None
        row["notes"] = ("混合输入：真实用户请求、公开语料回归与合成旗舰用例并存；"
                        "input_class 按 case 记录。")
    doc["boundary"] = ("场景登记不是评测结果；真实请求用例已建，但尚未运行。")
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Capability suite: preserve curated cases, replace only builder-owned ones.
    suite_path = REGISTRY / "suites.json"
    real_case_ids = sorted(case["case_id"] for case in real_cases)
    update_capability_suite(suite_path, real_case_ids)


def update_dataset_catalog(requests: List[Dict[str, Any]]) -> None:
    by_product: Dict[str, List[Dict[str, Any]]] = {}
    for row in requests:
        by_product.setdefault(row["product"], []).append(row)
    manifests = []
    for product, rows in sorted(by_product.items()):
        manifests.append({
            "schema": "ovo.eval-dataset/1",
            "dataset_id": "real-user-requests-%s" % product,
            "product": product,
            "collected_at": CREATED_AT,
            "record_count": len(rows),
            "corpus_ref": "benchmarks/datasets/real-requests/requests.jsonl",
            "source_policy": {
                "access": "family real-task registry (curated summaries) and public APIs",
                "privacy": "private sessions keep curated summaries; public Q&A keeps attribution and license",
                "terms": "Stack Overflow CC BY-SA 4.0; HN public content; blocked sources stay blocked",
            },
            "coverage_gaps": [
                "Private sessions do not expose raw prompts by registry policy.",
                "Public Q&A is a convenience sample of questions, not a representative user panel.",
            ],
            "notes": "Real user needs, real inputs and desired results; not a representative market sample.",
        })
    write_json(OUT / "catalog.json", {
        "version": "2026-12-01",
        "generated_at": CREATED_AT,
        "datasets": manifests,
        "layers": ["user_need", "user_input", "expected_result", "reference_answer"],
        "boundary": "Real request does not equal real business outcome; delivery_status is historical.",
    })
    path = ROOT / "benchmarks" / "datasets" / "catalog.json"
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
        "version": "2026-12-01", "datasets": [], "case_bindings": [],
    }
    doc["datasets"] = [item for item in doc.get("datasets") or []
                       if not str(item.get("dataset_id", "")).startswith(
                           ("real-user-requests-", "real-requests-"))]
    doc["datasets"].extend(manifests)
    bindings = []
    for case_path in sorted((ROOT / "benchmarks" / "cases").glob("*/case.json")):
        case = json.loads(case_path.read_text(encoding="utf-8"))
        request_path = case_path.parent / "inputs" / "request.json"
        topic_id = None
        if request_path.is_file():
            request = json.loads(request_path.read_text(encoding="utf-8"))
            topic_id = request.get("capability") or request.get("topic_id")
        if "CASE-20" in case["case_id"] or "CASE-30" in case["case_id"]:
            dataset_id = "real-user-requests-%s" % case["product"]
        elif case["product"] == "verovo":
            dataset_id = "verovo-public-pricing-fixtures"
        else:
            dataset_id = "%s-public-corpus" % case["product"]
        roles = case.get("suite_roles") or {}
        split = ("generalization" if roles.get("generalization") else
                 "regression" if roles.get("regression") else "capability")
        bindings.append({"case_id": case["case_id"], "dataset_id": dataset_id,
                         "topic_id": topic_id, "split": split,
                         "input_class": case["input_class"]})
    doc["case_bindings"] = bindings
    doc["real_request_catalog"] = "benchmarks/datasets/real-requests/catalog.json"
    write_json(path, doc)


NEED_LABELS = {'ASK-C01': '判断一个产品想法是否值得投入', 'ASK-C02': '把需求假设转成可验证计划', 'ASK-C03': '估算市场范围与不确定性', 'ASK-C04': '判断竞争格局与差异化', 'ASK-C05': '从用户材料中聚类真实需求', 'ASK-C06': '设计并执行一手研究', 'ASK-C07': '验证价格与付费意愿', 'ASK-C08': '用 MVP 行为验证需求', 'ASK-C09': '诊断存量产品流失', 'ASK-C10': '持续跟踪产品情报', 'GRO-C01': '从零制定 GTM', 'GRO-C02': '找到首批真实用户', 'GRO-C03': '监听市场与竞品', 'GRO-C04': '运营开发者社区', 'GRO-C05': '审计 SEO/GEO 可见性', 'GRO-C06': '做 Agent 分发', 'GRO-C07': '诊断转化漏斗', 'GRO-C08': '设计激活与上手', 'GRO-C09': '做留存与召回', 'GRO-C10': '长期托管增长', 'VER-C01': '检查 AI 消费健康度', 'VER-C02': '独立核验账单', 'VER-C03': '把成本归集到任务', 'VER-C04': '比较工具与模型', 'VER-C05': '判断增量价值', 'VER-C06': '控制预算与停止条件', 'VER-C07': '诊断消费异常', 'VER-C08': '处理供应商争议', 'VER-C09': '做 AI 采购与续费', 'VER-C10': '持续优化 AI 经济性', 'FOL-C01': '做个性化信息简报', 'FOL-C02': '解读与分析文章', 'FOL-C03': '做主题研究与选题', 'FOL-C04': '写深度文章', 'FOL-C05': '按个人风格写作', 'FOL-C06': '编辑润色原稿', 'FOL-C07': '做多平台内容适配', 'FOL-C08': '做 PPT/视觉生产', 'FOL-C09': '做报告与内容资产', 'FOL-C10': '做持续内容服务'}


def write_views(requests: List[Dict[str, Any]]) -> None:
    needs: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in requests:
        needs.setdefault((row["product"], row["capability"]), []).append(row)
    need_rows = []
    for (product, capability), rows in sorted(needs.items()):
        rows.sort(key=lambda item: (item["source_type"] != "private_case",
                                    item["source_type"] != "private_intent",
                                    -len(item.get("user_input") or "")))
        need_rows.append({
            "need_id": "NEED-%s-%s" % (product.upper(), capability.replace("-", "")),
            "product": product,
            "capability": capability,
            "need": NEED_LABELS.get(capability, capability),
            "frequency": len(rows),
            "request_ids": [row["request_id"] for row in rows],
            "source_types": sorted({row["source_type"] for row in rows}),
            "example_question": rows[0].get("question") or "",
            "example_user_input": rows[0]["user_input"],
            "example_expected_result": rows[0]["expected_result"],
        })
    write_jsonl(OUT / "needs.jsonl", need_rows)
    answer_rows = []
    for row in requests:
        if row["source_type"] in ("stackoverflow", "ask_hn"):
            answer_type = "public_accepted_answer"
        elif row.get("delivered_result"):
            answer_type = "delivered_artifact"
        else:
            answer_type = "acceptance_criteria"
        answer_rows.append({
            "request_id": row["request_id"],
            "product": row["product"],
            "capability": row["capability"],
            "answer_type": answer_type,
            "expected_result": row["expected_result"],
            "acceptance": row["acceptance"],
            "reference_answer": row["reference_answer"],
            "delivery_status": row["delivery_status"],
            "source_ref": row["source_ref"],
        })
    write_jsonl(OUT / "answers.jsonl", answer_rows)


def write_readme(requests: List[Dict[str, Any]]) -> None:
    counts: Dict[str, int] = {}
    source_counts: Dict[str, int] = {}
    for row in requests:
        counts[row["product"]] = counts.get(row["product"], 0) + 1
        source_counts[row["source_type"]] = source_counts.get(row["source_type"], 0) + 1
    text = """# 真实用户请求数据集

这个数据集回答三个问题：

1. **用户真实需求是什么？** `user_need`
2. **用户真实输入/会问什么？** `user_input`
3. **用户想要的答案和结果是什么？** `expected_result`、`acceptance`、`reference_answer`

## 数据组成

| 类型 | 来源 | 输入形态 | 结果形态 |
| --- | --- | --- | --- |
| `private_case` | 真实任务资产库的交付案例 | 忠实任务摘要（不复制原始私有 prompt） | 交付物、执行方式、业务结果、采用情况、验收标准 |
| `private_intent` | 真实任务资产库的用户意图 | 忠实任务摘要 | 用户验收标准与约束 |
| `stackoverflow` | Stack Overflow 官方 API | 公开问题原文 | 被接受/最高票答案原文（CC BY-SA 4.0） |
| `ask_hn` | Hacker News 官方 API | Ask HN 问题原文 | 高赞顶层回答原文 |

公开记录：%(total)d 条；按产品 %(products)s；按来源 %(sources)s。私有记录在 `benchmarks-private/`。

## 使用边界

- 私有任务只保留资产库已经 curated 的摘要，不复制原始 prompt、联系人、Cookie 或登录态。
- 公开问答保留作者署名和许可；社区答案不是唯一正确解，评分需要 Rubric 和人工复核。
- 真实请求不等于真实业务结果；`delivery_status` 只记录当时状态。
- `CASE-201` 是构建器生成的真实请求能力用例（当前 %(real_cases)d 个）；能力套件还保留产品旗舰与 Vidovo 工程用例，构建器不会覆盖它们。`CASE-301` 是精选公开问答用例；公开语料回归/泛化用例仍保留在 `benchmarks/cases/`。

## 重建

```bash
cd ovo-lab
python3 scripts/collect_public_requests.py
python3 scripts/build_real_requests.py
python3 -m ovo_eval validate
```
""" % {
        "total": len(requests),
        "products": ", ".join("%s=%d" % item for item in sorted(counts.items())),
        "sources": ", ".join("%s=%d" % item for item in sorted(source_counts.items())),
        "real_cases": len(list(CASES.glob("*-CASE-201"))),
    }
    write_text(OUT / "README.md", text)


def main() -> None:
    requests = build_requests()
    write_jsonl(OUT / "requests.jsonl", requests)
    selected = []
    for product, mapping in SCENARIOS.items():
        for capability in mapping:
            row = pick_request(requests, product, capability)
            if row is None:
                print("MISSING", product, capability, flush=True)
                continue
            write_case(row)
            selected.append(row["request_id"])
    update_registries(requests)
    update_dataset_catalog(requests)
    write_views(requests)
    write_readme(requests)
    print("wrote %d requests; %d capability cases" % (len(requests), len(selected)))


if __name__ == "__main__":
    main()
