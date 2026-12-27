//! Omnichannel commercial growth engine (`Adovo`):
//! - Paid media PACE kernel: multi-factor parallel risk diagnostics (NEVER short-circuits, NEVER writes on read-only plan),
//!   exact minor-unit multi-currency verified-net-revenue reconciliation, PDP/DNA/Geo-Holdout/FX/Rebalance/Console
//! - Organic growth & B2B outreach (absorbed from `Growovo`): persisted `account-quotas.json` policy, wave preflight,
//!   2-pass DNC-safe winback, funnel/activation/agent-dist, and large-cycle feasibility/postmortem
//! - Multi-platform marketing copy & landing-page compliance (absorbed from `Folovo` marketing side)
pub mod capabilities;
pub mod console;
pub mod marketing_copy;
pub mod organic;
pub use capabilities::{
    check_creative_dna_diversity, check_pdp_gate, evaluate_geo_holdout, export_proof_bundle_dir,
    export_proof_pack, project_askovo_angles,
};
pub use console::{consolidate_fx_explicit, execute_controlled_rebalance, serve_local_console};
pub use marketing_copy::{
    adapt_multi_platform, check_landing_page_compliance, check_marketing_copy_hygiene,
    check_marketing_url_whitelist, plan_content_retainer_cycle,
};
pub use organic::{
    audit_agent_distribution, build_cycle_postmortem, check_content_and_quota,
    check_managed_growth_cycle, default_experience_library, diagnose_funnel_conversion,
    evaluate_account_quota_policy, evaluate_activation_onboarding, evaluate_cycle_feasibility,
    plan_retention_winback, preflight_wave, search_experiences, search_experiences_with_context,
    OutboundCandidate,
};
use ovo_engine::{Money, MultiCurrencyTotals};
use serde_json::{json, Value};
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::time::Instant;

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

/// Streaming multi-currency ledger accumulator supporting O(1) incremental refund updates.
#[derive(Debug, Default, Clone)]
pub struct StreamingLedgerState {
    pub spend: MultiCurrencyTotals,
    pub gross: MultiCurrencyTotals,
    pub refund: MultiCurrencyTotals,
    pub ad_rows: u64,
    pub order_rows: u64,
    pub refund_rows: u64,
    pub stockout_spend_rows: u64,
}

impl StreamingLedgerState {
    pub fn apply_event(&mut self, kind: &str, amount: &Money, in_stock: bool) -> Result<(), String> {
        match kind {
            "ad" => {
                self.spend.add(amount)?;
                self.ad_rows += 1;
                if !in_stock && amount.minor > 0 {
                    self.stockout_spend_rows += 1;
                }
            }
            "order" => {
                self.gross.add(amount)?;
                self.order_rows += 1;
            }
            "refund" => {
                self.refund.add(amount)?;
                self.refund_rows += 1;
            }
            other => return Err(format!("unknown event kind: {other}")),
        }
        Ok(())
    }

    pub fn summary_json(&self) -> Value {
        let mut ccys = self.spend.currencies();
        for c in self.gross.currencies().into_iter().chain(self.refund.currencies()) {
            if !ccys.contains(&c) {
                ccys.push(c);
            }
        }
        ccys.sort();
        let mut net_by_ccy = serde_json::Map::new();
        for c in &ccys {
            let g = self.gross.get(c).cloned().unwrap_or_else(|| Money::zero(c, 2));
            let r = self.refund.get(c).cloned().unwrap_or_else(|| Money::zero(c, g.scale));
            if let Ok(net) = g.checked_sub(&r) {
                net_by_ccy.insert(c.clone(), net.to_json());
            }
        }
        json!({
            "ad_rows": self.ad_rows,
            "order_rows": self.order_rows,
            "refund_rows": self.refund_rows,
            "stockout_spend_rows": self.stockout_spend_rows,
            "currencies": ccys,
            "spend_by_currency": self.spend.to_json(),
            "gross_revenue_by_currency": self.gross.to_json(),
            "refunds_by_currency": self.refund.to_json(),
            "verified_net_revenue_by_currency": Value::Object(net_by_ccy),
            "write_executed": false,
        })
    }
}

pub fn audit_ndjson_file(path: &Path) -> Result<(StreamingLedgerState, Value), String> {
    let t0 = Instant::now();
    let file = File::open(path).map_err(|e| format!("open {}: {e}", path.display()))?;
    let reader = BufReader::with_capacity(256 * 1024, file);
    let mut state = StreamingLedgerState::default();
    let mut invalid_lines: u64 = 0;

    for line in reader.lines() {
        let line = line.map_err(|e| format!("read line: {e}"))?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let Ok(v) = serde_json::from_str::<Value>(trimmed) else {
            invalid_lines += 1;
            continue;
        };
        let kind = v.get("kind").and_then(Value::as_str).unwrap_or("ad");
        let minor = v.get("amount_minor").and_then(Value::as_i64).unwrap_or(0) as i128;
        let ccy = v.get("currency").and_then(Value::as_str).unwrap_or("USD");
        let scale = v.get("scale").and_then(Value::as_u64).unwrap_or(2) as u8;
        let in_stock = v.get("in_stock").and_then(Value::as_bool).unwrap_or(true);
        state.apply_event(kind, &Money::new(minor, ccy, scale), in_stock)?;
    }

    let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let mut summary = state.summary_json();
    if let Some(obj) = summary.as_object_mut() {
        obj.insert("invalid_lines".to_string(), json!(invalid_lines));
        obj.insert("elapsed_ms".to_string(), json!((elapsed_ms * 100.0).round() / 100.0));
        obj.insert("status".to_string(), json!(if invalid_lines == 0 { "PASS" } else { "FAIL" }));
    }
    Ok((state, summary))
}

/// Complete read-only `adovo run-audit` campaign & storefront conversion audit:
/// detects `TRACKING_GAP` (clicks > 0 with zero landing page views), `OUT_OF_STOCK_SPEND`,
/// and `PLATFORM_ROAS_INFLATION` against verified storefront orders, using exact ISO-4217
/// minor-unit precision (`ovo_engine::currency_scale`) and performing 0 external writes.
pub fn run_readonly_audit(doc: &Value) -> Value {
    let rows_opt = doc
        .as_array()
        .or_else(|| doc.get("campaigns").and_then(Value::as_array))
        .or_else(|| doc.get("rows").and_then(Value::as_array));

    let Some(rows) = rows_opt else {
        // Fallback to single-campaign parallel risk diagnostic when given DiagnosticInput JSON.
        let ccy = doc.get("currency").and_then(Value::as_str).unwrap_or("").trim();
        if ccy.is_empty() {
            return json!({
                "status": "FAIL",
                "error": "MISSING_CURRENCY",
                "write_executed": false,
            });
        }
        let scale = doc
            .get("scale")
            .and_then(Value::as_u64)
            .map(|s| s as u8)
            .unwrap_or_else(|| ovo_engine::currency_scale(ccy));
        let inp = DiagnosticInput {
            currency: ccy.to_string(),
            scale,
            spend_minor: doc.get("spend_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
            budget_cap_minor: doc.get("budget_cap_minor").and_then(Value::as_i64).unwrap_or(50000) as i128,
            stop_loss_minor: doc.get("stop_loss_minor").and_then(Value::as_i64).unwrap_or(15000) as i128,
            verified_conversions: doc.get("verified_conversions").and_then(Value::as_u64).unwrap_or(0),
            platform_conversions: doc.get("platform_conversions").and_then(Value::as_u64).unwrap_or(0),
            creative_fatigued: doc.get("creative_fatigued").and_then(Value::as_bool).unwrap_or(false),
            refund_rate: doc.get("refund_rate").and_then(Value::as_f64).unwrap_or(0.0),
            out_of_stock: doc.get("out_of_stock").and_then(Value::as_bool).unwrap_or(false),
            persist: false,
        };
        let mut res = diagnose_parallel(&inp);
        if let Some(obj) = res.as_object_mut() {
            let has_veto = !obj
                .get("veto_flags")
                .and_then(Value::as_array)
                .map_or(true, Vec::is_empty);
            obj.insert(
                "status".to_string(),
                json!(if has_veto { "PASS_WITH_GAP" } else { "PASS" }),
            );
        }
        return res;
    };

    let default_ccy = doc.get("currency").and_then(Value::as_str).unwrap_or("").trim();
    let mut spend_totals = MultiCurrencyTotals::default();
    let mut plat_rev_totals = MultiCurrencyTotals::default();
    let mut ver_rev_totals = MultiCurrencyTotals::default();
    let mut findings: Vec<Value> = Vec::new();
    let mut errors: Vec<String> = Vec::new();

    for (idx, row) in rows.iter().enumerate() {
        let cid = row
            .get("campaign_id")
            .or_else(|| row.get("id"))
            .and_then(Value::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| format!("c{idx}"));
        let ccy = row
            .get("currency")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .unwrap_or(default_ccy);
        if ccy.is_empty() {
            errors.push(format!("{cid}: MISSING_CURRENCY"));
            continue;
        }
        let scale = ovo_engine::currency_scale(ccy);
        let factor = 10_i128.pow(scale as u32);
        let read_minor = |obj: &Value, minor_k: &str, major_k: &str| -> i128 {
            if let Some(m) = obj.get(minor_k).and_then(Value::as_i64) {
                m as i128
            } else if let Some(f) = obj.get(major_k).and_then(Value::as_f64) {
                (f * (factor as f64)).round() as i128
            } else {
                0
            }
        };
        let spend_m = read_minor(row, "spend_minor", "spend");
        let plat_m = read_minor(row, "platform_revenue_minor", "platform_revenue");
        let ver_m = read_minor(row, "verified_revenue_minor", "verified_revenue");
        if let Err(e) = spend_totals.add(&Money::new(spend_m, ccy, scale)) {
            errors.push(format!("{cid}: {e}"));
        }
        let _ = plat_rev_totals.add(&Money::new(plat_m, ccy, scale));
        let _ = ver_rev_totals.add(&Money::new(ver_m, ccy, scale));

        let clicks = row.get("clicks").and_then(Value::as_u64).unwrap_or(0);
        let lpv = row
            .get("landing_page_views")
            .or_else(|| row.get("lpv"))
            .and_then(Value::as_u64)
            .unwrap_or(clicks);
        if clicks > 0 && lpv == 0 {
            findings.push(json!({
                "code": "TRACKING_GAP",
                "campaign_id": cid,
                "clicks": clicks,
                "landing_page_views": lpv,
            }));
        }
        let in_stock = row.get("in_stock").and_then(Value::as_bool).unwrap_or(true)
            && !row.get("out_of_stock").and_then(Value::as_bool).unwrap_or(false);
        if !in_stock && spend_m > 0 {
            findings.push(json!({
                "code": "OUT_OF_STOCK_SPEND",
                "campaign_id": cid,
                "spend": Money::new(spend_m, ccy, scale).to_json(),
            }));
        }
    }

    if let Some(orders) = doc.get("verified_orders").and_then(Value::as_array) {
        for (idx, ord) in orders.iter().enumerate() {
            let ccy = ord
                .get("currency")
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .unwrap_or(default_ccy);
            if ccy.is_empty() {
                errors.push(format!("order[{idx}]: MISSING_CURRENCY"));
                continue;
            }
            let scale = ovo_engine::currency_scale(ccy);
            let factor = 10_i128.pow(scale as u32);
            let amt = ord
                .get("net_revenue_minor")
                .or_else(|| ord.get("amount_minor"))
                .and_then(Value::as_i64)
                .map(|m| m as i128)
                .unwrap_or_else(|| {
                    ord.get("net_revenue")
                        .or_else(|| ord.get("amount"))
                        .and_then(Value::as_f64)
                        .map(|f| (f * (factor as f64)).round() as i128)
                        .unwrap_or(0)
                });
            let _ = ver_rev_totals.add(&Money::new(amt, ccy, scale));
        }
    }

    let ccys = spend_totals.currencies();
    if !errors.is_empty() || ccys.len() > 1 {
        if ccys.len() > 1 {
            errors.push(format!("MIXED_CURRENCIES: {:?}", ccys));
        }
        return json!({
            "status": "FAIL",
            "errors": errors,
            "currencies": ccys,
            "spend_by_currency": spend_totals.to_json(),
            "findings": findings,
            "write_executed": false,
        });
    }

    let ccy = ccys.first().map(String::as_str).unwrap_or(default_ccy);
    let sp = spend_totals.get(ccy).map(|m| m.minor).unwrap_or(0);
    let pr = plat_rev_totals.get(ccy).map(|m| m.minor).unwrap_or(0);
    let vr = ver_rev_totals.get(ccy).map(|m| m.minor).unwrap_or(0);
    let platform_roas = if sp > 0 { ((pr as f64 / sp as f64) * 10000.0).round() / 10000.0 } else { 0.0 };
    let verified_roas = if sp > 0 { ((vr as f64 / sp as f64) * 10000.0).round() / 10000.0 } else { 0.0 };
    let inflation_ratio = if vr > 0 { Some(((pr as f64 / vr as f64) * 10000.0).round() / 10000.0) } else { None };
    if let Some(ir) = inflation_ratio {
        if ir >= 1.3 {
            findings.push(json!({
                "code": "PLATFORM_ROAS_INFLATION",
                "inflation_ratio": ir,
            }));
        }
    }

    json!({
        "status": if findings.is_empty() { "PASS" } else { "PASS_WITH_GAP" },
        "mode": "read_only_audit",
        "currency": ccy,
        "campaigns_audited": rows.len(),
        "spend_by_currency": spend_totals.to_json(),
        "platform_revenue_by_currency": plat_rev_totals.to_json(),
        "verified_revenue_by_currency": ver_rev_totals.to_json(),
        "platform_roas": platform_roas,
        "verified_roas": verified_roas,
        "platform_inflation_ratio": inflation_ratio,
        "findings": findings,
        "write_executed": false,
    })
}
