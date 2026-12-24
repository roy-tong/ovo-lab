#!/usr/bin/env python3
"""Product evaluation readiness: synthetic coverage is not business acceptance.

Reads the evaluation registry and the real-task case registry, then states per
product what exists and what is still missing. It never turns a fixture, a unit
test or a local render into a product-quality claim.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()
CASES = FAMILY / "01-AI资料/族级文档/ovo-真实任务资产库/registry/cases.jsonl"
PRODUCTS = ("askovo", "growovo", "verovo", "folovo", "vidovo")


def _coverage() -> Dict[str, Any]:
    done = subprocess.run([sys.executable, "-m", "ovo_eval", "registry", "coverage", "--json"],
                          cwd=ROOT, text=True, capture_output=True, timeout=120)
    if done.returncode != 0:
        return {}
    try:
        return json.loads(done.stdout)
    except ValueError:
        return {}


def _cases() -> Dict[str, Dict[str, int]]:
    rows = {name: {"total": 0, "delivered": 0, "business_verified": 0,
                   "business_unverified": 0, "with_adoption": 0,
                   "public_candidates": []}
            for name in PRODUCTS}
    if not CASES.is_file():
        return rows
    for line in CASES.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            case = json.loads(line)
        except ValueError:
            continue
        product = str(case.get("product") or "").strip().lower()
        if product not in rows:
            continue
        rows[product]["total"] += 1
        if case.get("status") == "delivered":
            rows[product]["delivered"] += 1
        assessment = ((case.get("business_review") or {}).get("assessment") or {})
        verdict = str(assessment.get("business_verdict") or "").lower()
        if verdict in ("verified", "pass", "accepted"):
            rows[product]["business_verified"] += 1
        elif verdict:
            rows[product]["business_unverified"] += 1
        if str((case.get("outcome") or {}).get("adoption") or "").strip() not in ("", "未验证"):
            rows[product]["with_adoption"] += 1
        if case.get("sensitivity") in ("public", "mixed") and case.get("status") == "delivered":
            rows[product]["public_candidates"].append(str(case.get("case_id") or ""))
    return rows


def build_report(*, blind_review: Dict[str, Any] | None = None) -> Dict[str, Any]:
    coverage = _coverage()
    cases = _cases()
    by_product = coverage.get("by_product") or {}
    br_verdict = str(((blind_review or {}).get("review") or {}).get("verdict") or "")
    br_products = set()
    if blind_review and br_verdict in ("PASS", "PASS_WITH_GAP", "FAIL"):
        declared_products = blind_review.get("products_reviewed")
        if isinstance(declared_products, list):
            for pname in declared_products:
                key = str(pname or "").strip().lower()
                if key in PRODUCTS:
                    br_products.add(key)
        for item in blind_review.get("artifacts_reviewed") or []:
            if not isinstance(item, dict):
                continue
            explicit = str(item.get("product") or "").strip().lower()
            if explicit in PRODUCTS:
                br_products.add(explicit)
                continue
            path_text = str(item.get("path") or "").lower()
            for pname in PRODUCTS:
                if pname in path_text:
                    br_products.add(pname)
    products = {}
    for name in PRODUCTS:
        cov = by_product.get(name) or {}
        products[name] = {
            "registry": {
                "capabilities": cov.get("capabilities", 0),
                "scenarios": cov.get("scenarios", 0),
                "cases": cov.get("cases", 0),
                "status": "synthetic_coverage" if cov.get("cases") else "missing",
            },
            "real_tasks": cases.get(name, {}),
            "real_world_suite": "OBSERVED_PUBLIC_INPUT" if name in br_products else "UNCHECKED",
            "blind_review": (
                "MODEL_BLIND_%s" % br_verdict if name in br_products else "UNCHECKED"
            ),
            "business_acceptance": (
                "PARTIAL" if cases.get(name, {}).get("business_verified") else "UNCHECKED"),
            "next_action": (
                "Register at least one real authorized task and an independent reviewer; "
                "synthetic fixtures cannot become L3 evidence."
                + (" Public case candidates: %s" % ", ".join(
                    cases.get(name, {}).get("public_candidates") or [])
                   if cases.get(name, {}).get("public_candidates") else "")),
        }
    totals = coverage.get("totals") or {}
    raw_suites = coverage.get("suites") or {}
    if isinstance(raw_suites, dict):
        suites = {name: str((row or {}).get("status") or "unknown")
                  for name, row in raw_suites.items()}
    else:
        suites = {row.get("suite_id"): row.get("status")
                  for row in raw_suites if isinstance(row, dict)}
    return {
        "schema_version": "1",
        "products": products,
        "suites": suites,
        "blind_review_evidence": ({
            "reviewer_model": blind_review.get("reviewer_model"),
            "generator_model": blind_review.get("generator_model"),
            "verdict": br_verdict,
            "scores": (blind_review.get("review") or {}).get("scores") or {},
            "boundary": blind_review.get("boundary", ""),
        } if blind_review else None),
        "summary": {
            "registry_cases": totals.get("cases", 0),
            "real_world_suite": suites.get("real-world", "UNKNOWN"),
            "products_with_model_blind_review": len(br_products),
            "products_with_business_verified_case": sum(
                1 for row in products.values()
                if row["real_tasks"].get("business_verified")),
            "products": len(products),
        },
        "boundary": (
            "注册表覆盖、单元测试、夹具和本地渲染都不是真实任务质量或业务结果。"
            "模型盲评与公开输入实测不替代外部付费客户 L3 业务验收；缺少具名客户验收时 business_acceptance 保持 UNCHECKED。"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--blind-review", default="",
                        help="Optional independent blind-review JSON evidence file")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    blind_review = (json.loads(Path(args.blind_review).expanduser().read_text(encoding="utf-8"))
                    if args.blind_review else None)
    report = build_report(blind_review=blind_review)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        Path(args.out).expanduser().write_text(text, encoding="utf-8")
    if args.json:
        print(text)
    else:
        print("product eval readiness: registry cases=%s, real-world=%s, business-verified products=%s/%s"
              % (report["summary"]["registry_cases"],
                 report["summary"]["real_world_suite"],
                 report["summary"]["products_with_business_verified_case"],
                 report["summary"]["products"]))
        for name, row in report["products"].items():
            print("- %-8s registry=%s real_tasks=%s business=%s"
                  % (name, row["registry"]["cases"], row["real_tasks"].get("total", 0),
                     row["business_acceptance"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
