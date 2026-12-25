#!/usr/bin/env python3
"""Measure the current runtime baseline for the main product paths (all 7 products).

This is not a benchmark suite and not a target. It records wall time (p50/p95),
peak RSS, input size and status for the paths that repeatedly show up in real
tasks, so later optimization has a before/after number instead of an opinion.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
sys.path.insert(0, str(ROOT))
ASKKOVO = FAMILY / "Askovo"
VEROVO = FAMILY / "Verovo/代码仓库/healthcheck"
VEROVO_LEDGER = FAMILY / "Verovo/代码仓库/buyer-ledger"
GROWOVO = FAMILY / "Growovo/代码仓库/Growovo"
VIDOVO = FAMILY / "Vidovo"
RESOVO = FAMILY / "Resovo"
ADOVO = FAMILY / "Adovo"
FOLOVO = FAMILY / "Folovo"


def _rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports KiB.
    if sys.platform == "darwin":
        return round(usage / (1024.0 * 1024.0), 2)
    return round(usage / 1024.0, 2)


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 1)


def timed(name: str, units: str, fn: Callable[[], Dict[str, Any]], runs: int = 1) -> Dict[str, Any]:
    samples: List[float] = []
    detail: Dict[str, Any] = {}
    status = "ok"
    for _ in range(max(1, runs)):
        started = time.perf_counter()
        try:
            detail = dict(fn())
            status = "ok"
        except Exception as exc:  # noqa: BLE001 - a baseline records failures too
            detail = {"error": "%s: %s" % (type(exc).__name__, str(exc)[:300])}
            status = "error"
            samples.append(round((time.perf_counter() - started) * 1000, 1))
            break
        samples.append(round((time.perf_counter() - started) * 1000, 1))
    p50 = round(statistics.median(samples), 1)
    p95 = _percentile(samples, 95)
    detail.setdefault("runs", len(samples))
    detail.setdefault("p50_ms", p50)
    detail.setdefault("p95_ms", p95)
    detail.setdefault("peak_rss_mb", _rss_mb())
    return {
        "name": name,
        "units": units,
        "status": status,
        "duration_ms": p50,
        "detail": detail,
    }


def bench_deck_review():
    from ovo_content import deck
    pages = []
    for index in range(1, 41):
        pages.append({
            "index": index, "section": "S1", "role": "argument", "theme": "light",
            "component": "argument.split", "title": "判断 %d" % index,
            "claim": "这一页要让读者带走一句判断", "items": 3, "text_chars": 180,
            "notes": "讲这一页", "covers": ["A1"],
        })
    doc = {
        "schema": deck.SCHEMA, "canvas": {"width": 1600, "height": 900},
        "type_scale": {"body": 20, "title": 44},
        "anchors": [{"id": "A1", "text": "企业开始按结果采购专业劳动", "must_cover": True}],
        "spine": [{"section": "S1", "takeaway": "采购标准从工具转向结果",
                   "pages": list(range(1, 41))}],
        "pages": pages,
    }
    result = deck.review(doc)
    return {"verdict": result.get("verdict"), "pages": len(pages)}


def _run_verovo_telemetry(count: int) -> Dict[str, Any]:
    if str(VEROVO) not in sys.path:
        sys.path.insert(0, str(VEROVO))
    from verovo_healthcheck import telemetry_adapter, telemetry_identity
    rows = [{"request_id": "r%d" % index, "model": "m", "response_cost": 0.01,
             "currency": "USD", "charge_id": "c%d" % index}
            for index in range(count)]
    started = time.perf_counter()
    batch = telemetry_adapter.normalize(rows, "litellm")
    normalize_ms = round((time.perf_counter() - started) * 1000, 1)
    mappings = {
        "requests": [{"id": "req-%d" % i, "source": "litellm", "request_id": "r%d" % i,
                      "attempt_id": "a%d" % i} for i in range(count)],
        "attempts": [{"attempt_id": "a%d" % i, "operation_id": "op%d" % i} for i in range(count)],
        "operations": [{"operation_id": "op%d" % i, "task_id": "task%d" % (i // 10)}
                       for i in range(count)],
        "tasks": [{"task_id": "task%d" % i} for i in range(max(1, count // 10))],
        "period": {"start": "2026-12-01", "end": "2026-12-02"},
    }
    started = time.perf_counter()
    result = telemetry_identity.associate(batch, mappings)
    associate_ms = round((time.perf_counter() - started) * 1000, 1)
    return {"observations": count, "normalize_ms": normalize_ms,
            "associate_ms": associate_ms, "partitions": len(result["economics"])}


def bench_verovo():
    return _run_verovo_telemetry(2000)


def bench_verovo_ledger_close():
    if str(VEROVO_LEDGER) not in sys.path:
        sys.path.insert(0, str(VEROVO_LEDGER))
    from buyer_ledger import close
    with tempfile.TemporaryDirectory(prefix="ovo-perf-ledger-") as tmp:
        bundle = Path(tmp) / "bundle"
        bundle.mkdir()
        bill_lines = ["date,vendor,amount,currency,description"]
        usage_lines = ["date,task_id,cost,currency,model"]
        for i in range(500):
            bill_lines.append("2026-12-01,vendor-%d,1.25,USD,line-%d" % (i % 5, i))
            usage_lines.append("2026-12-01,task-%d,0.25,USD,m1" % (i % 50))
        (bundle / "bills.csv").write_text("\n".join(bill_lines) + "\n", encoding="utf-8")
        (bundle / "usage.csv").write_text("\n".join(usage_lines) + "\n", encoding="utf-8")
        t0 = time.perf_counter()
        cols_b, rows_b, _ = close._parse_table(bundle / "bills.csv")
        cols_u, rows_u, _ = close._parse_table(bundle / "usage.csv")
        parse_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"bill_rows": len(rows_b), "usage_rows": len(rows_u),
                "bill_cols": len(cols_b), "usage_cols": len(cols_u), "parse_ms": parse_ms}


def bench_growovo():
    with tempfile.TemporaryDirectory(prefix="ovo-perf-growovo-") as tmp:
        data = Path(tmp)
        (data / "policies").mkdir()
        jobs = []
        for index in range(7):
            queue = [{"channel": "x", "action": "reply",
                      "target": "https://x.com/a/status/%d%d" % (index, row),
                      "text": "peer context reply", "their_text": "peer context",
                      "actor": "a%d" % row} for row in range(40)]
            (data / ("q%d.json" % index)).write_text(json.dumps(queue), encoding="utf-8")
            jobs.append({"id": "w%d" % index, "kind": "wave",
                         "at": "2026-12-01T22:%02d:00+08:00" % index,
                         "queue": "q%d.json" % index, "accounts": {"x": "owner"}})
        config = data / "jobs.json"
        config.write_text(json.dumps({"version": 1, "jobs": jobs}), encoding="utf-8")
        probe = """
import json, sys
from pathlib import Path
from unittest import mock
sys.path.insert(0, %r)
from core import cycle_feasibility
with mock.patch("core.platform_compliance.owner_attested_active", return_value=True):
    receipt, _ = cycle_feasibility.evaluate(Path(%r), Path(%r))
print(json.dumps({"status": receipt["status"], "waves": receipt["waves"],
                  "actions": receipt["actions"], "scheduled": receipt["layers"]["queue"]["scheduled"]}))
""" % (str(GROWOVO), str(data), str(config))
        script = data / "probe.py"
        script.write_text(probe, encoding="utf-8")
        done = subprocess.run([sys.executable, str(script)], cwd=str(GROWOVO),
                              capture_output=True, text=True, timeout=300)
        if done.returncode != 0:
            raise RuntimeError((done.stderr or done.stdout)[-500:])
        return json.loads(done.stdout.strip())


def bench_askovo():
    with tempfile.TemporaryDirectory(prefix="ovo-perf-askovo-") as tmp:
        data = Path(tmp)
        csv_path = data / "records.csv"
        lines = ["record_id,text"]
        for index in range(2000):
            lines.append("R%04d,用户 %d 在结账流程中放弃并说明了原因" % (index, index))
        csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        study = data / "study"
        cli = ASKKOVO / "skills/askovo/scripts/askovo.py"
        steps = [
            [sys.executable, str(cli), "init", str(study), "--study-id", "perf",
             "--title", "性能基线", "--decision", "导入与分析的当前耗时"],
            [sys.executable, str(cli), "import", str(study), str(csv_path),
             "--source-family", "interview"],
            [sys.executable, str(cli), "analyze", str(study),
             "--question", "用户为什么放弃结账"],
        ]
        started = time.perf_counter()
        step_ms: Dict[str, float] = {}
        for name, step in zip(("init", "import", "analyze"), steps):
            st0 = time.perf_counter()
            done = subprocess.run(step, capture_output=True, text=True, timeout=600)
            step_ms[name + "_ms"] = round((time.perf_counter() - st0) * 1000, 1)
            if done.returncode != 0:
                raise RuntimeError((done.stderr or done.stdout)[-500:])
        return {"records": 2000, "steps": len(steps), "step_ms": step_ms,
                "total_ms": round((time.perf_counter() - started) * 1000, 1)}


def bench_deck_renderer():
    from ovo_content.slide_renderer import render_html_deck
    slides = [{"theme": "executive-editorial",
               "html": "<h1>第 %d 页</h1><p>证据、结论与下一步</p>" % index}
              for index in range(1, 21)]
    started = time.perf_counter()
    result = render_html_deck("性能基线 20 页", slides)
    html = result["html"]
    return {"pages": len(slides), "bytes": len(html.encode("utf-8")),
            "render_ms": round((time.perf_counter() - started) * 1000, 1)}


def bench_vidovo_uep():
    vpy = VIDOVO / ".venv/bin/python"
    py = str(vpy) if vpy.is_file() else sys.executable
    probe = """
import json, time
from uep.projection import MediaProbeSummary, EvidenceItem, fuse_projection_evidence
probe = MediaProbeSummary(
    container="mp4", video_codec="h264", width=5760, height=2880,
    display_width=5760, display_height=2880, frame_rate_num=30, frame_rate_den=1,
    duration_ns=600_000_000_000, stream_count=2, video_stream_count=1,
)
ev = [
    EvidenceItem(evidence_id="e1", layer="L0_PROBE", kind="aspect", supports="EQUIRECTANGULAR", score=0.9, confidence=0.9, weight=0.6),
    EvidenceItem(evidence_id="e2", layer="L1_METADATA", kind="tag", supports="EQUIRECTANGULAR", score=0.8, confidence=0.8, weight=0.8),
]
t0 = time.perf_counter()
for _ in range(200):
    res = fuse_projection_evidence(ev, probe)
ms = round((time.perf_counter() - t0) * 1000, 1)
print(json.dumps({"iterations": 200, "compute_ms": ms, "projection": res[0].type}))
"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(VIDOVO / "uep/src")
    done = subprocess.run([py, "-c", probe], env=env, capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise RuntimeError((done.stderr or done.stdout)[-500:])
    return json.loads(done.stdout.strip().splitlines()[-1])


def bench_adovo_pace():
    if str(ADOVO) not in sys.path:
        sys.path.insert(0, str(ADOVO))
    from adovo.store import PaceStore
    from adovo.pace.multi_market import consolidate_multi_market_storefronts
    with tempfile.TemporaryDirectory(prefix="ovo-perf-adovo-") as tmp:
        store = PaceStore(Path(tmp) / "ws")
        markets = [
            {"market": f"M{i}", "currency": ("USD", "EUR", "GBP")[i % 3],
             "ad_spend_minor": 100_000 + i * 1000, "net_revenue_minor": 350_000 + i * 2000,
             "gross_profit_minor": 180_000 + i * 1000, "verified_new_customers": 50 + i}
            for i in range(10)
        ]
        fx = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27}
        t0 = time.perf_counter()
        for _ in range(50):
            res = consolidate_multi_market_storefronts(
                store, reporting_currency="USD", fx_rates_to_reporting=fx,
                fx_effective_date="2026-12-25", markets=markets, require_approval=False,
            )
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"iterations": 50, "markets": 10, "currencies": 3, "compute_ms": ms,
                "schema": res.get("schema")}


def bench_resovo_gate():
    if str(RESOVO) not in sys.path:
        sys.path.insert(0, str(RESOVO))
    from resovo.gate import _compute_active_closure
    arts = [{"id": f"A{i}", "role": "manuscript" if i == 0 else "table"} for i in range(50)]
    claims = [{"id": f"C{i}", "status": "SUPPORTED"} for i in range(200)]
    evs = [{"id": f"E{i}", "status": "VALID"} for i in range(250)]
    links = [{"source_id": f"A{i % 50}", "target_id": f"C{i % 200}", "relation": "depends_on"} for i in range(200)]
    links += [{"source_id": f"C{i % 200}", "target_id": f"E{i}", "relation": "supported_by"} for i in range(250)]
    t0 = time.perf_counter()
    for _ in range(20):
        a_ids, c_ids, e_ids = _compute_active_closure(arts, claims, evs, links)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    return {"iterations": 20, "nodes": len(arts) + len(claims) + len(evs),
            "edges": len(links), "compute_ms": ms,
            "closure_nodes": len(a_ids) + len(c_ids) + len(e_ids)}



def bench_folovo_dedupe():
    if str(FOLOVO) not in sys.path:
        sys.path.insert(0, str(FOLOVO))
    import copy
    from folovo import dedup
    rows = [{
        "source": {"id": "src-%d" % (i % 5), "weight": 1.0},
        "title": "AI Agent inference cost analysis %d" % i,
        "summary": "Token benchmark and evidence %d" % i,
        "url": "https://example.invalid/%d" % i, "tags": [], "native": {"score": i % 7},
    } for i in range(500)]
    out = dedup.dedupe(copy.deepcopy(rows))
    return {"items": len(rows), "deduped": len(out)}


def find_regressions(results: List[Dict[str, Any]], previous: Dict[str, Any], max_regression_pct: float) -> List[Dict[str, Any]]:
    old_rows = {row["name"]: row["duration_ms"] for row in previous.get("benchmarks", [])}
    regressions = []
    for row in results:
        old_ms = old_rows.get(row["name"])
        if old_ms:
            change = (row["duration_ms"] - old_ms) * 100.0 / old_ms
            if change > max_regression_pct:
                regressions.append({"name": row["name"], "baseline_ms": old_ms,
                                    "current_ms": row["duration_ms"], "regression_pct": round(change, 1)})
    return regressions


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--compare", default="", help="compare duration_ms against a previous baseline JSON")
    parser.add_argument("--max-regression-pct", type=float, default=25.0)
    parser.add_argument("--stress", action="store_true",
                        help="include Verovo 20k/200k scale tests")
    args = parser.parse_args()
    cases = [
        ("deck-review-40-pages", "pages", bench_deck_review, max(1, args.runs)),
        ("verovo-telemetry-2000", "observations", bench_verovo, 1),
        ("verovo-buyer-ledger-close", "rows", bench_verovo_ledger_close, max(1, args.runs)),
        ("growovo-feasibility-7x40", "queued_actions", bench_growovo, 1),
        ("askovo-import-analyze-2000", "records", bench_askovo, 1),
        ("deck-renderer-20-pages", "pages", bench_deck_renderer, max(1, args.runs)),
        ("vidovo-uep-projection-plan", "iterations", bench_vidovo_uep, 1),
        ("adovo-pace-gate-rebalance", "iterations", bench_adovo_pace, max(1, args.runs)),
        ("resovo-graph-gate-check", "nodes", bench_resovo_gate, max(1, args.runs)),
        ("folovo-dedupe-500", "signals", bench_folovo_dedupe, max(1, args.runs)),
    ]
    if args.stress:
        cases.append(("verovo-telemetry-20000", "observations", lambda: _run_verovo_telemetry(20000), 1))
        cases.append(("verovo-telemetry-200000", "observations", lambda: _run_verovo_telemetry(200000), 1))
    results = [timed(name, units, fn, runs=r) for name, units, fn, r in cases]
    payload = {
        "schema": "ovo.perf-baseline/1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "benchmarks": results,
        "boundary": ("单机冷启动基线，不是容量上限或 SLA；首次运行可能包含解释器、"
                     "缓存与可选依赖差异。优化前后必须用同一脚本、同一输入比较。"),
    }
    if args.out:
        path = Path(args.out).expanduser()
    else:
        stamp = datetime.now().strftime("%Y%m%d")
        path = FAMILY / "01-AI资料/族级文档" / "研发交付" / ("性能基线-%s.json" % stamp)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    regressions = find_regressions(results, json.loads(Path(args.compare).read_text(encoding="utf-8")), args.max_regression_pct) if args.compare else []
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("性能基线：%s" % path)
        for row in results:
            print("- %-32s %-6s %8.1f ms  %s" % (
                row["name"], row["status"], row["duration_ms"], row["units"]))
    if regressions:
        print("performance regression guard failed: " + json.dumps(regressions, ensure_ascii=False), file=sys.stderr)
    return 0 if all(row["status"] == "ok" for row in results) and not regressions else 1


if __name__ == "__main__":
    raise SystemExit(main())
