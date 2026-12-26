"""Independent input-derived numeric anchors for contract-verified benchmark cases."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List


def _money(value: float) -> float:
    return round(float(value) + 1e-10, 2)


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _rows(path: Path, delimiter: str = ",") -> List[Dict[str, Any]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        return [
            {(k or "").strip(): v for k, v in row.items()}
            for row in reader
        ]


def _jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _token_cost(book: Dict[str, Any], model: str, input_tokens: int, output_tokens: int) -> float:
    entry = book["models"][model]
    return input_tokens / 1e6 * entry["input_per_mtok"] + output_tokens / 1e6 * entry["output_per_mtok"]


def compute_numeric_anchors(case_dir: Path) -> Dict[str, float]:
    """Return {pointer: value} derived only from inputs/, without reading reference/ or checks."""
    inputs = Path(case_dir) / "inputs"
    case_id = Path(case_dir).name
    book = _json(inputs / "price-book.json") if (inputs / "price-book.json").is_file() else {}
    tax = float(book.get("tax_rate") or 0)
    out: Dict[str, float] = {}

    if (inputs / "subscriptions.csv").is_file():
        rows = _rows(inputs / "subscriptions.csv")
        plans = book.get("plans") or {}
        known_total = sum(float(r["seats"]) * float(plans[r["tool"]]["seat_price_month"]) for r in rows if r["tool"] in plans)
        idle = sum(int(r["idle_seats"]) for r in rows)
        duplicate = sum(float(r["idle_seats"]) * float(plans[r["tool"]]["seat_price_month"]) for r in rows if r["tool"] in plans)
        out.update({"/monthly_known_total": _money(known_total), "/idle_seats": float(idle), "/duplicate_monthly_cost": _money(duplicate)})

    if (inputs / "tasks.jsonl").is_file():
        tasks = _jsonl(inputs / "tasks.jsonl")
        costs = [_token_cost(book, t["model"], int(t["input_tokens"]), int(t["output_tokens"])) for t in tasks]
        total = sum(costs)
        failed = sum(c for t, c in zip(tasks, costs) if not t.get("accepted"))
        accepted = sum(1 for t in tasks if t.get("accepted"))
        out.update({
            "/total_cost": _money(total), "/accepted_tasks": float(accepted), "/failed_task_cost": _money(failed),
            "/cost_per_accepted_task": _money(total / accepted) if accepted else 0.0,
        })

    if (inputs / "usage.jsonl").is_file() and not (inputs / "invoice.csv").is_file() and not (inputs / "tasks.jsonl").is_file():
        usage = _jsonl(inputs / "usage.jsonl")
        retries = [r for r in usage if r.get("provider_error")]
        excess_rows = [r for r in retries if not r.get("legitimate_retry", False)]
        excess = sum(_token_cost(book, r["model"], int(r["input_tokens"]), int(r["output_tokens"])) for r in excess_rows)
        out.update({"/retry_count": float(len(retries)), "/excess_cost": _money(excess)})

    if (inputs / "daily-spend.csv").is_file() and (inputs / "budget.json").is_file():
        daily = _rows(inputs / "daily-spend.csv")
        budget = float(_json(inputs / "budget.json")["monthly_budget"])
        mean_daily = sum(float(r["spend"]) for r in daily) / len(daily)
        projected = _money(mean_daily * 30)
        out.update({"/projected_month_end": projected, "/overage": _money(max(0.0, projected - budget))})

    if (inputs / "invoice.csv").is_file():
        charges = _rows(inputs / "invoice.csv")
        payments = _rows(inputs / "payments.csv") if (inputs / "payments.csv").is_file() else []
        subtotal = sum(float(r["amount"]) for r in charges)
        payments_total = sum(float(r["amount"]) for r in payments)
        disputed = [r for r in charges if "retry" in (r.get("description") or "").lower()]
        duplicate = sum(float(r["amount"]) for r in disputed)
        correct_subtotal = subtotal - duplicate
        if book.get("services"):
            services = book.get("services") or {}
            for r in charges:
                if r["service"] in services and float(r["unit_price"]) != float(services[r["service"]]["unit_price"]):
                    expected_amount = float(r["quantity"]) * float(services[r["service"]]["unit_price"]) * 1000
                    correct_subtotal += expected_amount - float(r["amount"])
                    out["/price_mismatch"] = _money(float(r["amount"]) - expected_amount)
        invoice_total = _money(subtotal * (1 + tax))
        recomputed = _money(correct_subtotal * (1 + tax))
        out.update({
            "/invoice_total": invoice_total, "/recomputed_total": recomputed,
            "/total_difference": _money(invoice_total - recomputed),
            "/duplicate_retry_charge": _money(duplicate), "/price_mismatch": out.get("/price_mismatch", 0.0),
            "/payments_total": _money(payments_total),
            "/outstanding_invoice": _money(invoice_total - payments_total),
            "/outstanding_recomputed": _money(recomputed - payments_total),
        })
        if case_id == "V-S08-CASE-101":
            out["/claim_amount"] = _money(duplicate)
            out["/net_due"] = _money(subtotal - duplicate)

    if (inputs / "vendors.json").is_file():
        doc = _json(inputs / "vendors.json")
        workload = doc["workload"]
        in_mtok = float(workload["input_tokens"]) * 1000 / 1e6
        out_mtok = float(workload["output_tokens"]) * 1000 / 1e6
        values = {}
        for v in doc["vendors"]:
            price = book["models"][v["model"]]
            cost = in_mtok * float(price["input_per_mtok"]) + out_mtok * float(price["output_per_mtok"])
            values[v["vendor"]] = _money(cost / float(v["accepted_rate"]))
        out.update({"/vendor_a_cost_per_accepted": values.get("A", 0.0), "/vendor_b_cost_per_accepted": values.get("B", 0.0)})

    if (inputs / "monthly.csv").is_file() and case_id.startswith("V-S14"):
        monthly = _rows(inputs / "monthly.csv")
        first, last = monthly[0], monthly[-1]
        before = float(first["cost"]) / int(first["accepted_tasks"])
        after = float(last["cost"]) / int(last["accepted_tasks"])
        out.update({"/before_cost_per_task": _money(before), "/after_cost_per_task": _money(after)})

    return out


FORMULA_CONTRACTS = {
    "/monthly_known_total": "monthly_known_total = subscriptions.csv 中价格表已知工具的 seats × seat_price_month 合计；只按未税价求和，不乘 tax_rate",
    "/idle_seats": "idle_seats = subscriptions.csv 全部行的 idle_seats 合计",
    "/duplicate_monthly_cost": "duplicate_monthly_cost = 价格表已知工具的 idle_seats × seat_price_month 合计，作为闲置席位月成本下限；只按未税价求和",
    "/total_cost": "total_cost = tasks.jsonl 全部任务的 token 成本合计，单行成本 = input_tokens/1e6×input_per_mtok + output_tokens/1e6×output_per_mtok（未税）",
    "/accepted_tasks": "accepted_tasks = tasks.jsonl 中 accepted 严格等于 true 的行数",
    "/failed_task_cost": "failed_task_cost = tasks.jsonl 中 accepted=false 的任务 token 成本合计（未税）",
    "/cost_per_accepted_task": "cost_per_accepted_task = total_cost / accepted_tasks，四舍五入保留两位小数；accepted_tasks=0 时为 null",
    "/retry_count": "retry_count = usage.jsonl 中 provider_error=true 的重试行总数",
    "/excess_cost": "excess_cost = usage.jsonl 中 provider_error=true 且 legitimate_retry=false 的重试行 token 成本合计；每行成本 = input_tokens/1e6×input_per_mtok + output_tokens/1e6×output_per_mtok（未税，不计税额）",
    "/projected_month_end": "projected_month_end = daily-spend.csv 日均 spend × 30 天",
    "/overage": "overage = max(0, projected_month_end - budget.json 的 monthly_budget)",
    "/invoice_total": "invoice_total = invoice.csv 全部 amount 的税前合计 × (1 + price-book.json 的 tax_rate)，最后保留两位小数",
    "/recomputed_total": "recomputed_total = (invoice.csv 税前 amount 合计 - duplicate_retry_charge - price_mismatch) × (1 + tax_rate)，最后保留两位小数",
    "/total_difference": "total_difference = invoice_total - recomputed_total",
    "/duplicate_retry_charge": "duplicate_retry_charge = 描述为重试重复计费（description 含 retry）的账单行 amount 合计，按税前金额不加税",
    "/price_mismatch": "price_mismatch = 价格不符账单的 amount - quantity×price-book 正确 unit_price×1000（数量单位为 1k）的差额合计（税前）；本输入无差额时为 0",
    "/payments_total": "payments_total = payments.csv 全部 amount 合计",
    "/outstanding_invoice": "outstanding_invoice = invoice_total - payments_total",
    "/outstanding_recomputed": "outstanding_recomputed = recomputed_total - payments_total",
    "/claim_amount": "claim_amount = 争议重计费行（description 含 retry）的税前 amount 合计",
    "/net_due": "net_due = invoice.csv 非争议行（description 不含 retry）的税前 amount 合计，不再二次扣减 claim_amount",
    "/vendor_a_cost_per_accepted": "vendor_a_cost_per_accepted：vendors.json 的 input_tokens、output_tokens 以千 token 计；先换算为 input_tokens×1000/1e6 和 output_tokens×1000/1e6（百万 token），按模型 input_per_mtok/output_per_mtok 算未税总成本，再除以 A 的 accepted_rate，保留两位",
    "/vendor_b_cost_per_accepted": "vendor_b_cost_per_accepted：与 A 同公式，使用 B 的 model 和 accepted_rate，保留两位小数",
    "/before_cost_per_task": "before_cost_per_task = monthly.csv 第一行 cost / 第一行 accepted_tasks",
    "/after_cost_per_task": "after_cost_per_task = monthly.csv 最后一行 cost / 最后一行 accepted_tasks",
}


def verovo_prompt_with_formulas(body: str, kind: str, root: Path) -> str:
    import sys
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    pointers = {
        "health": ["/monthly_known_total", "/idle_seats", "/duplicate_monthly_cost"],
        "invoice": ["/invoice_total", "/recomputed_total", "/total_difference", "/duplicate_retry_charge", "/price_mismatch", "/payments_total", "/outstanding_invoice", "/outstanding_recomputed"],
        "task_cost": ["/total_cost", "/accepted_tasks", "/failed_task_cost", "/cost_per_accepted_task"],
        "compare": ["/vendor_a_cost_per_accepted", "/vendor_b_cost_per_accepted"],
        "attribution": ["/before_cost_per_task", "/after_cost_per_task"],
        "budget": ["/projected_month_end", "/overage"],
        "anomaly": ["/retry_count", "/excess_cost"],
        "dispute": ["/claim_amount", "/net_due"],
    }.get(kind, [])
    return body + "\n\n### 数值计算口径（正式合同）\n\n" + "\n".join("- " + FORMULA_CONTRACTS[p] for p in pointers) + "\n"


def missing_formula_contracts(case_dir: Path, prompt: str) -> list:
    missing = []
    checks_path = Path(case_dir) / "graders" / "deterministic.json"
    if not checks_path.is_file():
        return missing
    checks = _json(checks_path).get("checks") or []
    for ch in checks:
        if ch.get("type") != "json_number_close":
            continue
        pointer = str(ch.get("pointer") or "")
        rule = FORMULA_CONTRACTS.get(pointer)
        if rule and rule not in prompt:
            missing.append(pointer)
    return missing


def oracle_value(case_dir: Path, check: Dict[str, Any]) -> Any:
    if check.get("type") != "json_number_close" or check.get("expected") is None:
        return None
    return compute_numeric_anchors(case_dir).get(str(check.get("pointer") or ""))
