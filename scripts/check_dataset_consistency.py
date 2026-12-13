#!/usr/bin/env python3
"""Detect dataset drift that a human review would otherwise have to catch.

The checks are intentionally about references and counts, not quality:
every suite member exists, the builder-owned CASE-201 cases are all present,
the catalog matches ``requests.jsonl``, the private split matches the private
tree, and the quality report matches the case/suite counts on disk.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
CASES = BENCH / "cases"
SUITES = BENCH / "registry" / "suites.json"
REAL = BENCH / "datasets" / "real-requests"
PRIVATE = ROOT / "benchmarks-private"
SCHEMA = "ovo.dataset-consistency/1"


def _load(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def check(root: Path = ROOT) -> Dict[str, Any]:
    bench = root / "benchmarks"
    cases_dir = bench / "cases"
    real = bench / "datasets" / "real-requests"
    suites = _load(bench / "registry" / "suites.json")
    case_docs = {path.parent.name: _load(path)
                 for path in sorted(cases_dir.glob("*/case.json"))}
    requests = _jsonl(real / "requests.jsonl")
    private_available = (root / "benchmarks-private").is_dir()
    private_requests = _jsonl(root / "benchmarks-private" / "datasets"
                              / "real-requests" / "requests-private.jsonl")
    private_cases = list((root / "benchmarks-private" / "cases").glob("*/case.json"))
    problems: List[str] = []

    for suite in suites.get("suites") or []:
        case_ids = list(suite.get("case_ids") or [])
        missing = sorted(set(case_ids) - set(case_docs))
        if missing:
            problems.append("suite %s references missing cases: %s"
                            % (suite.get("suite_id"), ", ".join(missing[:5])))
        planned = suite.get("planned_case_count")
        if isinstance(planned, int) and planned != len(case_ids):
            problems.append("suite %s planned_case_count=%d, case_ids=%d"
                            % (suite.get("suite_id"), planned, len(case_ids)))

    capability = next((row for row in suites.get("suites") or []
                       if row.get("suite_id") == "capability"), {})
    case201 = {case_id for case_id in case_docs if "CASE-201" in case_id}
    missing_201 = sorted(case201 - set(capability.get("case_ids") or []))
    if missing_201:
        problems.append("capability suite is missing builder-owned CASE-201 cases: %s"
                        % ", ".join(missing_201[:5]))

    by_product = Counter(row["product"] for row in requests)
    catalog_path = real / "catalog.json"
    if catalog_path.is_file():
        catalog = _load(catalog_path)
        for dataset in catalog.get("datasets") or []:
            product = str(dataset.get("product") or "")
            if product in by_product and dataset.get("record_count") != by_product[product]:
                problems.append("catalog %s record_count=%s, requests.jsonl=%d"
                                % (dataset.get("dataset_id"), dataset.get("record_count"),
                                   by_product[product]))
        split = catalog.get("private_split") or {}
        if private_available:
            if split.get("private_requests") != len(private_requests):
                problems.append("catalog private_requests=%s, private tree=%d"
                                % (split.get("private_requests"), len(private_requests)))
            if split.get("private_cases") != len(private_cases):
                problems.append("catalog private_cases=%s, private tree=%d"
                                % (split.get("private_cases"), len(private_cases)))
    else:
        problems.append("missing %s" % catalog_path.relative_to(root))

    quality_path = real / "quality.json"
    if quality_path.is_file():
        quality = _load(quality_path)
        coverage = quality.get("coverage") or {}
        if coverage.get("cases") != len(case_docs):
            problems.append("quality cases=%s, cases on disk=%d"
                            % (coverage.get("cases"), len(case_docs)))
        suite_cases = ((coverage.get("suites") or {}).get("capability") or {}).get("cases")
        if suite_cases != len(capability.get("case_ids") or []):
            problems.append("quality capability cases=%s, suite=%d"
                            % (suite_cases, len(capability.get("case_ids") or [])))
        private_root = quality.get("private_root") or {}
        if private_available:
            if private_root.get("requests") != len(private_requests):
                problems.append("quality private requests=%s, private tree=%d"
                                % (private_root.get("requests"), len(private_requests)))
            if private_root.get("cases") != len(private_cases):
                problems.append("quality private cases=%s, private tree=%d"
                                % (private_root.get("cases"), len(private_cases)))
    else:
        problems.append("missing %s" % quality_path.relative_to(root))

    return {
        "schema": SCHEMA,
        "cases": len(case_docs),
        "requests": len(requests),
        "private_root_available": private_available,
        "private_requests": len(private_requests),
        "private_cases": len(private_cases),
        "capability_cases": len(capability.get("case_ids") or []),
        "problems": problems,
        "boundary": "引用与计数一致性检查；不表示用例已运行或业务通过。",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    payload = check(Path(args.root))
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.json:
        print(text)
    else:
        print("dataset: %d cases, %d requests, capability %d"
              % (payload["cases"], payload["requests"], payload["capability_cases"]))
    for problem in payload["problems"]:
        print("DRIFT: %s" % problem, file=sys.stderr)
    return 0 if not payload["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
