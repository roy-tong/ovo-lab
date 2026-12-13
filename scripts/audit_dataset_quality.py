#!/usr/bin/env python3
"""Audit request-dataset quality and scenario coverage.

Writes ``benchmarks/datasets/real-requests/quality.json`` and ``QUALITY.md``.
The audit is descriptive: it flags thin capabilities and missing public
examples, but does not turn a count into a capability claim.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
REAL = BENCH / "datasets" / "real-requests"
CASES = BENCH / "cases"
sys.path.insert(0, str(ROOT / "scripts"))
from build_real_requests import title_relevance  # noqa: E402


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def main() -> None:
    requests = load_jsonl(REAL / "requests.jsonl")
    needs = load_jsonl(REAL / "needs.jsonl")
    raw = (load_jsonl(REAL / "public-qa.jsonl")
           + load_jsonl(REAL / "public-qa-round2.jsonl")
           + load_jsonl(REAL / "public-qa-hn.jsonl"))
    raw = list({row["record_id"]: row for row in raw}.values())
    filtered = [row for row in raw if row.get("answer") and title_relevance(row) >= 0.5]
    by_cap = defaultdict(list)
    for row in requests:
        by_cap[(row["product"], row["capability"])].append(row)
    capability_rows = []
    for (product, capability), rows in sorted(by_cap.items()):
        sources = Counter(row["source_type"] for row in rows)
        flags = Counter(flag for row in rows for flag in row.get("quality_flags") or [])
        capability_rows.append({
            "product": product,
            "capability": capability,
            "request_count": len(rows),
            "private": sum(count for source, count in sources.items()
                           if source.startswith("private_")),
            "public": sum(count for source, count in sources.items()
                          if not source.startswith("private_")),
            "sources": dict(sources),
            "answer_available": sum(1 for row in rows if row.get("reference_answer")),
            "flags": dict(flags),
            "thin": len(rows) < 2 or not any(not source.startswith("private_")
                                             for source in sources),
        })
    cases = []
    for path in sorted(CASES.glob("*/case.json")):
        cases.append(json.loads(path.read_text(encoding="utf-8")))
    suites = json.loads((BENCH / "registry" / "suites.json").read_text(encoding="utf-8"))
    scenarios = json.loads((BENCH / "registry" / "scenarios.json").read_text(encoding="utf-8"))
    coverage = {
        "scenarios": len(scenarios["scenarios"]),
        "scenarios_with_case": sum(1 for row in scenarios["scenarios"]
                                   if row.get("case_refs")),
        "scenarios_with_contract": sum(1 for row in scenarios["scenarios"]
                                       if row.get("eval_contract_ref")),
        "cases": len(cases),
        "suites": {row["suite_id"]: {"status": row["status"],
                                     "cases": len(row.get("case_ids") or [])}
                   for row in suites["suites"]},
    }
    domain_manifest = BENCH / "datasets" / "domains" / "manifest.json"
    domain_doc = (json.loads(domain_manifest.read_text(encoding="utf-8"))
                  if domain_manifest.is_file() else {})
    cjk_manifest = BENCH / "datasets" / "cjk" / "manifest.json"
    cjk_doc = (json.loads(cjk_manifest.read_text(encoding="utf-8"))
               if cjk_manifest.is_file() else {})
    cjk_corpus_rows = load_jsonl(BENCH / "datasets" / "cjk" / "corpus.jsonl")
    cjk_corpus_cjk = sum(1 for row in cjk_corpus_rows if row.get("cjk"))
    domain_rows = load_jsonl(BENCH / "datasets" / "domains" / "corpus.jsonl")
    domain_cjk = sum(1 for row in domain_rows if row.get("cjk"))
    industry_manifest = BENCH / "datasets" / "industry" / "manifest.json"
    industry_doc = (json.loads(industry_manifest.read_text(encoding="utf-8"))
                    if industry_manifest.is_file() else {})
    cjk = 0
    corpus_rows_total = 0
    for product in ("askovo", "growovo", "folovo"):
        path = BENCH / "datasets" / product / "corpus.jsonl"
        if path.is_file():
            for row in load_jsonl(path):
                corpus_rows_total += 1
                if re.search(r"[\u4e00-\u9fff]", str(row.get("text") or "")):
                    cjk += 1
    corpus_rows_total += len(domain_rows) + len(cjk_corpus_rows)
    cjk += domain_cjk + cjk_corpus_cjk
    industry_path = BENCH / "datasets" / "industry" / "corpus.jsonl"
    industry_cjk = 0
    if industry_path.is_file():
        for row in load_jsonl(industry_path):
            corpus_rows_total += 1
            if re.search(r"[\u4e00-\u9fff]", str(row.get("text") or "")):
                cjk += 1
                industry_cjk += 1
    private_rows = load_jsonl(ROOT / "benchmarks-private" / "datasets"
                              / "real-requests" / "requests-private.jsonl")
    private_cases = len(list((ROOT / "benchmarks-private" / "cases").glob("*/case.json")))
    payload = {
        "generated_at": date.today().isoformat(),
        "requests": {
            "total": len(requests),
            "private": sum(1 for row in requests
                           if row["source_type"].startswith("private_")),
            "public": sum(1 for row in requests
                          if not row["source_type"].startswith("private_")),
            "source_counts": dict(Counter(row["source_type"] for row in requests)),
        },
        "public_qa_funnel": {
            "raw": len(raw),
            "answer_available": sum(1 for row in raw if row.get("answer")),
            "title_relevant": len(filtered),
            "by_source": dict(Counter(row["source_type"] for row in filtered)),
        },
        "capabilities": capability_rows,
        "thin_capabilities": [row["capability"] for row in capability_rows if row["thin"]],
        "coverage": coverage,
        "private_root": {
            "requests": len(private_rows),
            "cases": private_cases,
            "total_requests": len(requests) + len(private_rows),
            "total_cases": len(cases) + private_cases,
        },
        "representativeness": {
            "corpus_rows": corpus_rows_total,
            "cjk_rows": cjk,
            "cjk_ratio": round(cjk / corpus_rows_total, 4) if corpus_rows_total else 0,
            "industry_rows": industry_doc.get("record_count", 0),
            "industry_by_topic": industry_doc.get("by_topic", {}),
            "industry_cjk_rows": industry_cjk,
            "domain_rows": len(domain_rows),
            "domain_by_topic": domain_doc.get("by_topic", {}),
            "domain_cjk_rows": domain_cjk,
            "cjk_corpus_rows": len(cjk_corpus_rows),
            "cjk_corpus_cjk": cjk_corpus_cjk,
            "cjk_corpus_by_topic": cjk_doc.get("by_topic", {}),
        },
        "boundary": ("Counts are descriptive. A capability with requests is not proven; "
                     "a thin capability is a data gap, not a product failure."),
    }
    (REAL / "quality.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Keep the dataset catalog on the same counts as the audit. The catalog is a
    # projection, not a second hand-maintained ledger.
    catalog_path = REAL / "catalog.json"
    if catalog_path.is_file():
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        by_product = Counter(row["product"] for row in requests)
        for dataset in catalog.get("datasets") or []:
            product = str(dataset.get("product") or "")
            if product in by_product:
                dataset["record_count"] = by_product[product]
        catalog["private_split"] = {
            "private_cases": private_cases,
            "private_requests": len(private_rows),
            "private_root": "benchmarks-private",
        }
        catalog["generated_at"] = payload["generated_at"]
        catalog_path.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["# 真实请求数据质量审计", "",
             "生成日期：%s" % payload["generated_at"], "",
             "## 总览", "",
             "| 指标 | 数值 |", "| --- | ---: |",
             "| 真实请求 | %d |" % payload["requests"]["total"],
             "| 私有摘要 | %d |" % payload["requests"]["private"],
             "| 公开原文 | %d |" % payload["requests"]["public"],
             "| 公开问答原始 | %d |" % payload["public_qa_funnel"]["raw"],
             "| 标题相关 | %d |" % payload["public_qa_funnel"]["title_relevant"],
             "| 场景覆盖 | %d/%d |" % (coverage["scenarios_with_case"],
                                        coverage["scenarios"]),
             "| 场景合同 | %d/%d |" % (coverage["scenarios_with_contract"],
                                        coverage["scenarios"]),
             "| 用例（公开） | %d |" % coverage["cases"],
             "| 私有请求 | %d |" % len(private_rows),
             "| 私有 cases | %d |" % private_cases,
             "| 合计请求 | %d |" % (len(requests) + len(private_rows)),
             "| 合计 cases | %d |" % (len(cases) + private_cases), "",
             "## 每个能力的请求数", "",
             "| 产品 | 能力 | 请求 | 私有 | 公开 | 有答案 | 标记 |",
             "| --- | --- | ---: | ---: | ---: | ---: | --- |"]
    for row in capability_rows:
        lines.append("| %s | %s | %d | %d | %d | %d | %s |" % (
            row["product"], row["capability"], row["request_count"],
            row["private"], row["public"], row["answer_available"],
            ", ".join(sorted(row["flags"])) or "-"))
    lines += ["", "## 薄能力", ""]
    if payload["thin_capabilities"]:
        lines += ["- " + item for item in payload["thin_capabilities"]]
    else:
        lines.append("- 无（每个能力至少 2 条请求且至少有 1 条公开请求）")
    rep = payload["representativeness"]
    lines += ["", "## 语言与行业代表性", "",
              "| 指标 | 数值 |", "| --- | ---: |",
              "| 语料总行数 | %d |" % rep["corpus_rows"],
              "| CJK 行数 | %d |" % rep["cjk_rows"],
              "| CJK 比例 | %.1f%% |" % (rep["cjk_ratio"] * 100),
              "| 行业补充语料 | %d |" % rep["industry_rows"],
              "| 行业补充 CJK | %d |" % rep["industry_cjk_rows"],
              "| 领域语料 | %d |" % rep["domain_rows"],
              "| 领域语料 CJK | %d |" % rep["domain_cjk_rows"],
              "| 中文专项语料 | %d |" % rep["cjk_corpus_rows"],
              "| 中文专项语料 CJK | %d |" % rep["cjk_corpus_cjk"], "",
              "行业分布：" + "，".join(
                  "%s=%d" % item for item in sorted(rep["industry_by_topic"].items())), "",
              "## 套件", "", "| 套件 | 状态 | 用例 |", "| --- | --- | ---: |"]
    for suite, entry in coverage["suites"].items():
        lines.append("| %s | %s | %d |" % (suite, entry["status"], entry["cases"]))
    lines += ["", "## 边界", "",
              "计数只描述数据供给，不代表产品能力或真实业务结果。",
              "`context_incomplete` 表示真实任务库的 pain 字段更像执行记录，而不是用户痛点；",
              "这些请求仍保留，但不应单独作为需求证据。"]
    (REAL / "QUALITY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("quality: %d requests, %d thin capabilities, %d/%d scenarios covered"
          % (len(requests), len(payload["thin_capabilities"]),
             coverage["scenarios_with_case"], coverage["scenarios"]))


if __name__ == "__main__":
    main()
