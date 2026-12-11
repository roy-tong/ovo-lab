#!/usr/bin/env python3
"""Measure the current runtime baseline for the main product paths.

This is not a benchmark suite and not a target. It records wall time, input
size and status for the paths that repeatedly show up in real tasks, so later
optimization has a before/after number instead of an opinion.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
sys.path.insert(0, str(ROOT))
ASKKOVO = FAMILY / "Askovo"
VEROVO = FAMILY / "Verovo/代码仓库/healthcheck"
GROWOVO = FAMILY / "Growovo/代码仓库/Growovo"
MYVOICE = Path(os.environ.get("MYVOICE_HOME")
               or os.environ.get("FOLOVO_MYVOICE_HOME")
               or (Path.home() / ".agents/skills/my-voice"))


def timed(name, units, fn):
    started = time.perf_counter()
    try:
        detail = fn()
        status = "ok"
    except Exception as exc:  # noqa: BLE001 - a baseline records failures too
        detail = {"error": "%s: %s" % (type(exc).__name__, str(exc)[:300])}
        status = "error"
    return {
        "name": name,
        "units": units,
        "status": status,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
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


def bench_verovo():
    sys.path.insert(0, str(VEROVO))
    from verovo_healthcheck import telemetry_adapter, telemetry_identity
    rows = [{"request_id": "r%d" % index, "model": "m", "response_cost": 0.01,
             "currency": "USD", "charge_id": "c%d" % index}
            for index in range(2000)]
    started = time.perf_counter()
    batch = telemetry_adapter.normalize(rows, "litellm")
    normalize_ms = round((time.perf_counter() - started) * 1000, 1)
    mappings = {
        "requests": [{"id": "req-%d" % i, "source": "litellm", "request_id": "r%d" % i,
                      "attempt_id": "a%d" % i} for i in range(2000)],
        "attempts": [{"attempt_id": "a%d" % i, "operation_id": "op%d" % i} for i in range(2000)],
        "operations": [{"operation_id": "op%d" % i, "task_id": "task%d" % (i // 10)}
                       for i in range(2000)],
        "tasks": [{"task_id": "task%d" % i} for i in range(200)],
        "period": {"start": "2026-12-01", "end": "2026-12-02"},
    }
    started = time.perf_counter()
    result = telemetry_identity.associate(batch, mappings)
    associate_ms = round((time.perf_counter() - started) * 1000, 1)
    return {"observations": len(rows), "normalize_ms": normalize_ms,
            "associate_ms": associate_ms, "partitions": len(result["economics"])}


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
        for step in steps:
            done = subprocess.run(step, capture_output=True, text=True, timeout=600)
            if done.returncode != 0:
                raise RuntimeError((done.stderr or done.stdout)[-500:])
        return {"records": 2000, "steps": len(steps),
                "total_ms": round((time.perf_counter() - started) * 1000, 1)}


def bench_myvoice():
    sys.path.insert(0, str(MYVOICE / "registry"))
    import registry  # noqa: E402
    import render_deck  # noqa: E402
    samples = registry.load_samples()
    base = registry.sample_brief(samples)
    slides = []
    for index in range(20):
        source = dict(base["slides"][index % len(base["slides"])])
        slides.append(source)
    brief = dict(base, slides=slides, title="性能基线 20 页")
    started = time.perf_counter()
    html = render_deck.render_deck(brief)
    return {"pages": len(slides), "bytes": len(html.encode("utf-8")),
            "render_ms": round((time.perf_counter() - started) * 1000, 1)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    cases = [
        ("deck-review-40-pages", "pages", bench_deck_review),
        ("verovo-telemetry-2000", "observations", bench_verovo),
        ("growovo-feasibility-7x40", "queued_actions", bench_growovo),
        ("askovo-import-analyze-2000", "records", bench_askovo),
        ("myvoice-render-20-pages", "pages", bench_myvoice),
    ]
    results = [timed(name, units, fn) for name, units, fn in cases]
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
        path = FAMILY / "01-族级文档" / "研发交付" / ("性能基线-%s.json" % stamp)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("性能基线：%s" % path)
        for row in results:
            print("- %-32s %-6s %8.1f ms  %s" % (
                row["name"], row["status"], row["duration_ms"], row["units"]))
    return 0 if all(row["status"] == "ok" for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
