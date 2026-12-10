"""Read-only operator dashboard for a telemetry Gateway database.

The HTML report aggregates what the Gateway already stores. It does not rerun
anything, does not join events into an Operation, and does not upgrade
provider-side observations into buyer acceptance or economic value.
"""
from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List


def _escape(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _bar(value: int, maximum: int) -> str:
    width = 0 if maximum <= 0 else max(1, round(100 * int(value) / int(maximum)))
    return "<span class=\"bar\"><span style=\"width:%d%%\"></span></span>" % width


def _table(headers: List[str], rows: List[List[Any]]) -> str:
    return "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (
        "".join("<th>%s</th>" % _escape(item) for item in headers),
        "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % cell for cell in row)
                for row in rows),
    )


def build(snapshot: Dict[str, Any], title: str = "OVO Telemetry") -> str:
    totals = snapshot.get("totals") or {}
    products = snapshot.get("by_product") or {}
    event_types = snapshot.get("event_types") or []
    feedback = snapshot.get("feedback") or {}
    diagnostics = snapshot.get("diagnostics") or {}
    failures = snapshot.get("recent_failures") or []
    max_events = max([int((row or {}).get("events", 0)) for row in products.values()] or [0])
    max_types = max([int(row[1]) for row in event_types] or [0])

    cards = "".join(
        "<div class=\"card\"><div class=\"label\">%s</div><div class=\"value\">%s</div></div>"
        % (_escape(label), _escape(value))
        for label, value in (
            ("事件", totals.get("events", 0)),
            ("批次", totals.get("batches", 0)),
            ("反馈", totals.get("feedback", 0)),
            ("诊断包", totals.get("diagnostics", 0)),
            ("参与设备", totals.get("participating_installations", 0)),
            ("序列缺口", totals.get("sequence_gap_events", 0)),
            ("Drop 报告", totals.get("dropped_since_last_report", 0)),
        ))

    product_rows = []
    for product, row in sorted(products.items()):
        product_rows.append([
            _escape(product),
            "%s %s" % (_bar(int(row.get("events", 0)), max_events),
                       _escape(row.get("events", 0))),
            _escape(row.get("feedback", 0)),
            _escape(row.get("diagnostics", 0)),
            _escape(row.get("gap_events", 0)),
            _escape(row.get("out_of_order", 0)),
        ])
    type_rows = [[_escape(name), "%s %s" % (_bar(int(count), max_types), _escape(count))]
                 for name, count in event_types]

    failure_rows = [[
        _escape(item.get("occurred_at")),
        _escape(item.get("product")),
        _escape(item.get("event_type")),
        _escape(item.get("capability_id")),
        _escape(item.get("error_code")),
        _escape(item.get("status")),
    ] for item in failures]

    feedback_rows = [[_escape(key), _escape(value)]
                     for key, value in sorted((feedback.get("by_category") or {}).items())]
    evidence_rows = [[_escape(key), _escape(value)]
                     for key, value in sorted((feedback.get("by_evidence") or {}).items())]
    diagnostic_rows = [[_escape(key), _escape(value)]
                       for key, value in sorted((diagnostics.get("by_status") or {}).items())]

    generated = snapshot.get("generated_at") or datetime.now().astimezone().isoformat(
        timespec="seconds")
    return """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{title}</title>
<style>
body {{ font: 14px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
       margin: 0; padding: 32px; background: #f7f7f8; color: #1d1d1f; }}
main {{ max-width: 1180px; margin: 0 auto; }}
h1 {{ font-size: 26px; margin: 0 0 4px; }}
h2 {{ font-size: 17px; margin: 28px 0 10px; }}
.muted {{ color: #6b6b70; font-size: 12px; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
          gap: 12px; margin: 24px 0; }}
.card {{ background: #fff; border: 1px solid #e3e3e6; border-radius: 10px; padding: 14px 16px; }}
.card .label {{ color: #6b6b70; font-size: 12px; }}
.card .value {{ font-size: 22px; font-weight: 600; margin-top: 4px; }}
table {{ width: 100%; border-collapse: collapse; background: #fff;
         border: 1px solid #e3e3e6; }}
th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #ececef; }}
th {{ background: #fafafa; font-size: 12px; color: #4a4a4f; }}
.bar {{ display: inline-block; width: 90px; height: 8px; background: #ececef;
        border-radius: 4px; overflow: hidden; vertical-align: middle; }}
.bar span {{ display: block; height: 100%; background: #3b6ef2; }}
footer {{ margin-top: 32px; color: #6b6b70; font-size: 12px; }}
</style></head><body><main>
<h1>{title}</h1>
<div class="muted">生成时间 {generated} · 窗口 {window} 天 · {truncated}</div>
<div class="cards">{cards}</div>
<h2>按产品</h2>
{table_products}
<h2>事件类型</h2>
{table_types}
<h2>反馈</h2>
{table_feedback}
<h2>反馈证据等级</h2>
{table_evidence}
<h2>诊断包状态</h2>
{table_diagnostics}
<h2>最近失败</h2>
{table_failures}
<footer>Provider-side observations only. 事件数不是任务数，Attempt 不是 Operation，
交付不等于买方验收，验收不等于经济价值。Drop 报告是事件携带的增量，不做二次放大。</footer>
</main></body></html>
""".format(
        title=_escape(title), generated=_escape(generated),
        window=_escape(snapshot.get("window_days", 30)),
        truncated="扫描已截断，当前数字只覆盖最近样本" if snapshot.get("truncated")
        else "全量窗口",
        cards=cards,
        table_products=_table(["产品", "事件", "反馈", "诊断", "序列缺口", "乱序"],
                              product_rows) if product_rows else "<p class=\"muted\">暂无数据</p>",
        table_types=_table(["事件类型", "数量"], type_rows) if type_rows
        else "<p class=\"muted\">暂无数据</p>",
        table_feedback=_table(["类别", "数量"], feedback_rows) if feedback_rows
        else "<p class=\"muted\">暂无数据</p>",
        table_evidence=_table(["证据等级", "数量"], evidence_rows) if evidence_rows
        else "<p class=\"muted\">暂无数据</p>",
        table_diagnostics=_table(["状态", "数量"], diagnostic_rows) if diagnostic_rows
        else "<p class=\"muted\">暂无数据</p>",
        table_failures=_table(["时间", "产品", "事件", "能力", "错误码", "状态"],
                              failure_rows) if failure_rows
        else "<p class=\"muted\">暂无失败事件</p>",
    )


def write(snapshot: Dict[str, Any], path: Path, title: str = "OVO Telemetry") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build(snapshot, title), encoding="utf-8")
    return path


__all__ = ["build", "write"]
