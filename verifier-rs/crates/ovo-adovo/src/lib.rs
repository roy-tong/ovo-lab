//! Multi-factor parallel ad diagnostics (NEVER short-circuits, NEVER writes on read-only plan)
//! and exact minor-unit multi-currency verified-net-revenue reconciliation.
use ovo_engine::{Money, MultiCurrencyTotals};
use serde_json::{json, Value};

#[derive(Debug, Clone)]
pub struct DiagnosticInput {
    pub currency: String,
    pub scale: u8,
    pub spend_minor: i128,
    pub budget_cap_minor: i128,
    pub stop_loss_minor: i128,
    pub verified_conversions: u64,
    pub platform_conversions: u64,
    pub creative_fatigued: bool,
    pub refund_rate: f64,
    pub out_of_stock: bool,
    pub persist: bool,
}

/// Evaluate ALL risk factors in parallel without short-circuiting.
/// Pure function: planning performs **0** disk writes even when `persist == false`!
pub fn diagnose_parallel(input: &DiagnosticInput) -> Value {
    let mut risks: Vec<Value> = Vec::new();
    let mut veto_flags: Vec<String> = Vec::new();
    let mut recommended_actions: Vec<String> = Vec::new();

    if input.out_of_stock && input.spend_minor > 0 {
        veto_flags.push("OUT_OF_STOCK_SPEND".to_string());
        risks.push(json!({
            "factor": "out_of_stock",
            "severity": "critical",
            "action": "PAUSE_IMMEDIATELY",
            "reason": "活跃投放指向已断货 SKU，立即止血暂停。",
        }));
        recommended_actions.push("PAUSE_OUT_OF_STOCK".to_string());
    }
    if input.spend_minor >= input.stop_loss_minor && input.verified_conversions == 0 {
        veto_flags.push("STOP_LOSS_BREACHED".to_string());
        risks.push(json!({
            "factor": "stop_loss",
            "severity": "critical",
            "action": "STOP_LOSS_PAUSE",
            "reason": "花费达到止损线且核实转化为 0。",
        }));
        recommended_actions.push("STOP_LOSS_PAUSE".to_string());
    }
    if input.refund_rate >= 0.20 {
        veto_flags.push("HIGH_REFUND_RATE".to_string());
        risks.push(json!({
            "factor": "refund_rate",
            "severity": "high",
            "action": "PAUSE_SCALE_NARROW_AUDIENCE",
            "reason": format!("退款率 {:.1}% 偏高，须按净留存重算真实获客成本并停止扩量。", input.refund_rate * 100.0),
        }));
        recommended_actions.push("PAUSE_SCALE_NARROW_AUDIENCE".to_string());
    }
    if input.verified_conversions > 0 && input.platform_conversions > input.verified_conversions {
        let inflation = (input.platform_conversions as f64) / (input.verified_conversions as f64);
        if inflation >= 1.3 {
            risks.push(json!({
                "factor": "platform_inflation",
                "severity": "high",
                "action": "AUDIT_ATTRIBUTION_AND_DEDUPE",
                "inflation_ratio": (inflation * 100.0).round() / 100.0,
                "reason": format!(
                    "平台回报 {} 单 vs 独立核实 {} 单（虚高 {:.2}x），须核对去重与归因窗口。",
                    input.platform_conversions, input.verified_conversions, inflation
                ),
            }));
            recommended_actions.push("AUDIT_ATTRIBUTION_AND_DEDUPE".to_string());
        }
    }
    if input.creative_fatigued {
        risks.push(json!({
            "factor": "creative_fatigue",
            "severity": "medium",
            "action": "ROTATE_CREATIVE",
            "reason": "老素材表现持续衰退，并行准备新标题/封面/开头钩子替换。",
        }));
        recommended_actions.push("ROTATE_CREATIVE".to_string());
    }

    let primary_action = if !recommended_actions.is_empty() {
        recommended_actions[0].clone()
    } else if input.spend_minor > input.budget_cap_minor {
        "CAP_REACHED_HOLD".to_string()
    } else {
        "HOLD_AND_OBSERVE".to_string()
    };

    json!({
        "mode": "read_only_parallel_diagnosis",
        "primary_action": primary_action,
        "recommended_actions": recommended_actions,
        "risks": risks,
        "veto_flags": veto_flags,
        "spend": Money::new(input.spend_minor, &input.currency, input.scale).to_json(),
        "saves_performed": 0,
        "write_executed": false,
        "note": if input.persist {
            "Planning stays pure; explicit commit endpoint required to persist or mutate."
        } else {
            "Pure read-only diagnostic; 0 writes performed."
        },
    })
}

/// Exact minor-unit multi-currency spend vs verified net revenue audit.
pub fn audit_ledger(spend_rows: &[Money], verified_orders: &[Money], refunds: &[Money]) -> Value {
    let mut spend = MultiCurrencyTotals::default();
    let mut gross = MultiCurrencyTotals::default();
    let mut refund = MultiCurrencyTotals::default();
    let mut errors = Vec::new();

    for m in spend_rows {
        if let Err(e) = spend.add(m) {
            errors.push(e);
        }
    }
    for m in verified_orders {
        if let Err(e) = gross.add(m) {
            errors.push(e);
        }
    }
    for m in refunds {
        if let Err(e) = refund.add(m) {
            errors.push(e);
        }
    }

    let mut ccys = spend.currencies();
    for c in gross.currencies().into_iter().chain(refund.currencies()) {
        if !ccys.contains(&c) {
            ccys.push(c);
        }
    }
    ccys.sort();

    let mut net_by_ccy = serde_json::Map::new();
    for c in &ccys {
        let g = gross.get(c).cloned().unwrap_or_else(|| Money::zero(c, 2));
        let r = refund.get(c).cloned().unwrap_or_else(|| Money::zero(c, g.scale));
        match g.checked_sub(&r) {
            Ok(net) => {
                net_by_ccy.insert(c.clone(), net.to_json());
            }
            Err(e) => errors.push(e),
        }
    }

    json!({
        "status": if errors.is_empty() { "PASS" } else { "FAIL" },
        "currencies": ccys,
        "spend_by_currency": spend.to_json(),
        "gross_revenue_by_currency": gross.to_json(),
        "refunds_by_currency": refund.to_json(),
        "verified_net_revenue_by_currency": Value::Object(net_by_ccy),
        "errors": errors,
        "write_executed": false,
    })
}
