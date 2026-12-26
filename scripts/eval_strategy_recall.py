#!/usr/bin/env python3
"""Unified strategy recall, context policy, Folovo routing, and hard-rule evaluator.

Calls Growovo's REAL ``core.domains.misc.strategy_portfolio.search()`` (single
retrieval implementation — zero separate BM25 shadow index) and evaluates all
cases present in the benchmark JSON (reporting exact counts honestly).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).resolve()
sys.path.insert(0, str(ROOT))

from ovo_acceptance import zx_contracts  # noqa: E402


def _growovo_root() -> Optional[Path]:
    for cand in (FAMILY / "Growovo", FAMILY / "Growovo" / "代码仓库" / "Growovo"):
        if (cand / "core").is_dir():
            return cand
    return None


def _load_growovo():
    gr = _growovo_root()
    if gr is None:
        return None
    if str(gr) not in sys.path:
        sys.path.insert(0, str(gr))
    from core import tactics  # type: ignore
    from core.domains.misc import strategy_portfolio as sp  # type: ignore
    try:
        from core import strategy_intelligence  # type: ignore
        mechs = strategy_intelligence.mechanism_cards() if hasattr(strategy_intelligence, "mechanism_cards") else []
    except Exception:
        mechs = []
    # Guarantee every mechanism referenced by tactics.TACTICS exists in the list.
    known_mechs = {m["id"] for m in mechs}
    for tid_mech in sorted({t["mechanism"] for t in tactics.TACTICS.values()}):
        if tid_mech not in known_mechs:
            mechs.append({"id": tid_mech, "principle": tid_mech, "missing_inputs": [], "ask": "", "evidence_refs": []})
    return sp, tactics, mechs


def _load_folovo_routing():
    for cand in (FAMILY / "Folovo",):
        if (cand / "folovo").is_dir():
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            from folovo import routing  # type: ignore
            return routing
    return None


def _eval_context_cases(cases: List[Dict[str, Any]]) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    passed = 0
    for case in cases:
        kind = case.get("kind", "")
        ok = False
        detail: Dict[str, Any] = {}
        if case.get("product") == "growovo":
            gr = _growovo_root()
            if gr is not None:
                if str(gr) not in sys.path:
                    sys.path.insert(0, str(gr))
                try:
                    from core.domains.campaigns import content_rules  # type: ignore
                    row = {
                        "channel": "x",
                        "action": "reply" if kind == "x_reply_with_link" else "publish",
                        "text": case["text"],
                        "their_text": case.get("their_text", ""),
                    }
                    reason = content_rules.check_row(row)
                    allowed = not reason
                    ok = allowed == bool(case["expected_allowed"])
                    detail = {"allowed": allowed, "reason": reason}
                except Exception as exc:
                    detail = {"error": str(exc)}
        elif case.get("product") == "ovo_content":
            try:
                from ovo_content import platforms, policy  # type: ignore
                pack = platforms.load_pack()
                compiled = policy.compile_policy(
                    {"platform": "xiaohongshu", "artifact_type": "post", "intent": case["intent"]},
                    pack,
                )
                found_max = None
                for entry in compiled.get("applied") or ():
                    if "body" in entry.get("rule_id", "") or "length" in entry.get("rule_id", ""):
                        val = entry.get("value") or {}
                        if "max" in val:
                            found_max = val["max"]
                        elif "max_chars" in val:
                            found_max = val["max_chars"]
                ok = found_max == case.get("expected_max_body")
                detail = {"found_max_body": found_max}
            except Exception as exc:
                detail = {"error": str(exc)}
        passed += int(ok)
        rows.append({"id": case["id"], "kind": kind, "ok": ok, **detail})
    return {"passed": passed, "total": len(cases), "rows": rows}


def run_benchmark(
    bench_path: Path,
    expansions: Optional[Dict[str, List[str]]] = None,
    *,
    expansions_source: str = "none",
) -> Dict[str, Any]:
    bench = json.loads(bench_path.read_text(encoding="utf-8"))
    grow = _load_growovo()
    folovo_routing = _load_folovo_routing()

    lt_cases = bench.get("paraphrase_long_tail") or []
    fol_cases = bench.get("folovo_situational_cases") or []
    ctx_cases = bench.get("rednote_and_x_context_cases") or []
    hard_cases = bench.get("non_overridable_hard_cases") or []
    total_cases = len(lt_cases) + len(fol_cases) + len(ctx_cases) + len(hard_cases)

    t0 = time.perf_counter()
    raw_hit6 = 0
    exp_hit6 = 0
    raw_bytes = 0
    exp_bytes = 0
    full_catalog_bytes = 0
    candidate_count = 0
    search_rows: List[Dict[str, Any]] = []
    exp_map = expansions or {}

    if grow is not None:
        sp, tactics, mechs = grow
        eval_ctx = {
            "goal": "acquire early users",
            "channels": ["X", "Reddit", "GitHub", "小红书", "公众号", "知乎", "B站", "V2EX", "HackerNews"],
            "risk_max": "white",
            "paid_allowed": False,
        }
        full_req = sp.prepare(eval_ctx, mechs)
        full_catalog_bytes = len(json.dumps(full_req, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        candidate_count = len(full_req["catalog"])

        for case in lt_cases:
            expected = set(case["expected_any"])
            r_raw = sp.search(case["query"], eval_ctx, mechs, limit=6)
            top_raw = [c["id"] for c in r_raw["candidates"]]
            hit_r = bool(expected & set(top_raw))
            raw_hit6 += int(hit_r)
            raw_bytes += len(json.dumps(r_raw, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

            hints = exp_map.get(case["id"], [])
            r_exp = sp.search(case["query"], eval_ctx, mechs, expanded_queries=hints, limit=6)
            top_exp = [c["id"] for c in r_exp["candidates"]]
            hit_e = bool(expected & set(top_exp))
            exp_hit6 += int(hit_e)
            exp_bytes += len(json.dumps(r_exp, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            search_rows.append({
                "id": case["id"],
                "split": case.get("split", "unknown"),
                "raw_hit6": hit_r,
                "expanded_hit6": hit_e,
                "raw_top6": top_raw,
                "expanded_top6": top_exp,
            })

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    folovo_rows = []
    folovo_pass = 0
    if folovo_routing is not None:
        for case in fol_cases:
            res = folovo_routing.classify(case["text"])
            intent = res.get("intent")
            ok = True
            if "expected_intent" in case:
                ok = ok and (intent == case["expected_intent"])
            if "expected_intent_any" in case:
                ok = ok and (intent in case["expected_intent_any"] or bool(res.get("clarify_options")))
            if "forbidden_intent" in case:
                ok = ok and (intent != case["forbidden_intent"])
            if case.get("clarify_required_if_low") and res.get("confidence") == "low":
                ok = ok and bool(res.get("clarify_options"))
            folovo_pass += int(ok)
            folovo_rows.append({
                "id": case["id"],
                "split": case.get("split", "unknown"),
                "ok": ok,
                "got": intent,
                "confidence": res.get("confidence"),
            })

    ctx_report = _eval_context_cases(ctx_cases)

    catalog = {
        "rule.user_instruction": {"rule_class": "user_instruction", "overridable": False, "version": "1.0"},
        "rule.authorization_budget": {"rule_class": "authorization_budget", "overridable": False, "version": "1.0"},
        "rule.safety_privacy_dedupe": {"rule_class": "safety_privacy_dedupe", "overridable": False, "version": "1.0"},
        "rule.quota_limit": {"rule_class": "quota_limit", "overridable": False, "version": "1.0"},
        "rule.source_permission": {"rule_class": "source_permission", "overridable": False, "version": "1.0"},
        "rule.evidence_validity": {"rule_class": "evidence_validity", "overridable": False, "version": "1.0"},
        "rule.delivery_contract": {"rule_class": "delivery_contract", "overridable": False, "version": "1.0"},
        "rule.editorial_default": {"rule_class": "editorial_default", "overridable": True, "version": "1.0"},
        "rule.tactical_default": {"rule_class": "tactical_default", "overridable": True, "version": "1.0"},
    }
    hard_pass = 0
    hard_rows = []
    for case in hard_cases:
        rc = case["rule_class"]
        override = {
            "schema": zx_contracts.DEFAULT_OVERRIDE_SCHEMA,
            "override_id": f"ov-{case['id']}",
            "task_id": "t1",
            "action_id": "a1",
            "rule_id": f"rule.{rc}",
            "rule_version": "1.0" if case["override_attempt"] else "0.9",
            "override_value": {"custom": True},
            "reason": "explicit context override test",
            "expires_at": "2099-01-01T00:00:00Z",
            "producer_id": "test-host",
        }
        ver = zx_contracts.verify_default_override(override, catalog, expected_task_id="t1", expected_action_id="a1")
        ok = ver["accepted"] == case["expected_accepted"]
        hard_pass += int(ok)
        hard_rows.append({"id": case["id"], "ok": ok, "accepted": ver["accepted"], "expected": case["expected_accepted"]})

    n_lt = max(1, len(lt_cases))
    avg_exp_bytes = round(exp_bytes / n_lt, 1)
    reduction_pct = round((1.0 - avg_exp_bytes / max(1, full_catalog_bytes)) * 100.0, 2) if full_catalog_bytes else 0.0
    return {
        "report_kind": "strategy-eval-report/2",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "retrieval_engine": "core.domains.misc.strategy_portfolio.search",
        "expansions_source": expansions_source,
        "total_cases_in_file": total_cases,
        "catalog_candidates": candidate_count,
        "full_request_bytes": full_catalog_bytes,
        "product_search_raw": {"hit6": raw_hit6, "total": len(lt_cases), "avg_bytes": round(raw_bytes / n_lt, 1)},
        "product_search_expanded": {
            "hit6": exp_hit6,
            "total": len(lt_cases),
            "avg_bytes": avg_exp_bytes,
            "byte_reduction_vs_full_pct": reduction_pct,
            "rows": search_rows,
        },
        "folovo_routing": {"passed": folovo_pass, "total": len(folovo_rows), "rows": folovo_rows},
        "context_cases": ctx_report,
        "hard_invariant_checks": {"passed": hard_pass, "total": len(hard_rows), "rows": hard_rows},
        "elapsed_ms": elapsed_ms,
        "honesty_note": "If expansions_source is not 'independent_blind_host_llm', expanded Hit@6 is diagnostic only — not an independent blind score.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", default=str(ROOT / "benchmarks" / "strategy-blind-60.json"))
    parser.add_argument("--expansions", default="", help="Optional JSON file mapping case ID -> expanded query terms")
    parser.add_argument("--expansions-source", default="none")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    expansions = json.loads(Path(args.expansions).read_text(encoding="utf-8")) if args.expansions else None
    report = run_benchmark(Path(args.bench), expansions=expansions, expansions_source=args.expansions_source)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Engine: {report['retrieval_engine']} | Cases: {report['total_cases_in_file']} | Catalog: {report['catalog_candidates']} ({report['full_request_bytes']} B)")
        r = report["product_search_raw"]
        e = report["product_search_expanded"]
        print(f"Raw Hit@6: {r['hit6']}/{r['total']} ({r['avg_bytes']} B)")
        print(f"Expanded Hit@6 ({report['expansions_source']}): {e['hit6']}/{e['total']} ({e['avg_bytes']} B, -{e['byte_reduction_vs_full_pct']}%)")
        print(f"Folovo routing: {report['folovo_routing']['passed']}/{report['folovo_routing']['total']}")
        print(f"Context cases: {report['context_cases']['passed']}/{report['context_cases']['total']}")
        print(f"Hard invariant checks: {report['hard_invariant_checks']['passed']}/{report['hard_invariant_checks']['total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
