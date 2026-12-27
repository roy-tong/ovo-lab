//! Verovo full-cost CPAO (`Cost Per Accepted Outcome`) & `>= 70%` software-delivery margin
//! verifier connecting `adovo.media-spend/1` + `ovo.execution-usage/1` to verified business
//! outcomes in exact `i128` minor units per currency.
use crate::currency_scale;
use ovo_engine::{Money, MultiCurrencyTotals};
use serde_json::{json, Value};

pub fn compute_full_cost_cpao(
    media_spend_doc: &Value,
    execution_usage_doc: &Value,
    outcomes_doc: &Value,
) -> Value {
    let mut media_totals = MultiCurrencyTotals::default();
    let mut ai_totals = MultiCurrencyTotals::default();
    let mut full_totals = MultiCurrencyTotals::default();
    let mut net_rev_totals = MultiCurrencyTotals::default();
    let mut errors: Vec<String> = Vec::new();

    if let Some(rows) = media_spend_doc.get("rows").or_else(|| media_spend_doc.get("campaigns")).and_then(Value::as_array) {
        for (i, r) in rows.iter().enumerate() {
            let ccy = r.get("currency").and_then(Value::as_str).unwrap_or("").trim();
            if ccy.is_empty() {
                errors.push(format!("media_spend[{i}]: MISSING_CURRENCY"));
                continue;
            }
            let Some(minor) = r.get("spend_minor").or_else(|| r.get("amount_minor")).and_then(Value::as_i64) else {
                errors.push(format!("media_spend[{i}]: MISSING_AMOUNT"));
                continue;
            };
            let m = Money::new(minor as i128, ccy, currency_scale(ccy));
            let _ = media_totals.add(&m);
            let _ = full_totals.add(&m);
        }
    }

    if let Some(rows) = execution_usage_doc.get("rows").or_else(|| execution_usage_doc.get("events")).and_then(Value::as_array) {
        for (i, r) in rows.iter().enumerate() {
            let ccy = r.get("currency").and_then(Value::as_str).unwrap_or("").trim();
            if ccy.is_empty() {
                errors.push(format!("execution_usage[{i}]: MISSING_CURRENCY"));
                continue;
            }
            let Some(minor) = r.get("cost_minor").or_else(|| r.get("amount_minor")).and_then(Value::as_i64) else {
                errors.push(format!("execution_usage[{i}]: MISSING_AMOUNT"));
                continue;
            };
            let m = Money::new(minor as i128, ccy, currency_scale(ccy));
            let _ = ai_totals.add(&m);
            let _ = full_totals.add(&m);
        }
    }

    let mut accepted_outcomes: u64 = 0;
    if let Some(recs) = outcomes_doc.get("receipts").or_else(|| outcomes_doc.get("outcomes")).and_then(Value::as_array) {
        for (i, r) in recs.iter().enumerate() {
            let verified = r.get("verified").and_then(Value::as_bool).unwrap_or(false)
                || r.get("status").and_then(Value::as_str) == Some("ACCEPTED");
            if !verified {
                continue;
            }
            accepted_outcomes += 1;
            if let Some(rev_minor) = r.get("verified_net_revenue_minor").and_then(Value::as_i64) {
                let ccy = r.get("currency").and_then(Value::as_str).unwrap_or("").trim();
                if ccy.is_empty() {
                    errors.push(format!("outcomes[{i}]: MISSING_CURRENCY"));
                } else {
                    let _ = net_rev_totals.add(&Money::new(rev_minor as i128, ccy, currency_scale(ccy)));
                }
            }
        }
    }

    if !errors.is_empty() {
        return json!({
            "status": "FAIL",
            "errors": errors,
        });
    }

    let mut ccys = full_totals.currencies();
    for c in net_rev_totals.currencies() {
        if !ccys.contains(&c) {
            ccys.push(c);
        }
    }
    ccys.sort();

    let mut cpao_by_ccy = serde_json::Map::new();
    let mut margin_by_ccy = serde_json::Map::new();
    let mut margin_floor_met = true;

    for c in &ccys {
        let sc = currency_scale(c);
        let cost = full_totals.get(c).cloned().unwrap_or_else(|| Money::zero(c, sc));
        if accepted_outcomes > 0 {
            let per_outcome = Money::new(cost.minor / (accepted_outcomes as i128), c, sc);
            cpao_by_ccy.insert(c.clone(), per_outcome.to_json());
        }
        if let Some(rev) = net_rev_totals.get(c) {
            let ai_cost = ai_totals.get(c).map(|m| m.minor).unwrap_or(0);
            let delivery_margin_bps = if rev.minor > 0 {
                ((rev.minor - ai_cost) * 10000) / rev.minor
            } else {
                0
            };
            if delivery_margin_bps < 7000 {
                margin_floor_met = false;
            }
            margin_by_ccy.insert(
                c.clone(),
                json!({
                    "verified_net_revenue": rev.to_json(),
                    "full_cost": cost.to_json(),
                    "net_contribution": Money::new(rev.minor - cost.minor, c, sc).to_json(),
                    "software_delivery_margin_bps": delivery_margin_bps,
                    "meets_70pct_floor": delivery_margin_bps >= 7000,
                }),
            );
        }
    }

    let status = if accepted_outcomes == 0 {
        "UNPROVEN"
    } else if margin_floor_met {
        "PASS"
    } else {
        "PASS_WITH_GAP"
    };

    json!({
        "schema": "verovo.family-task-economics/1",
        "status": status,
        "accepted_outcomes": accepted_outcomes,
        "media_spend_by_currency": media_totals.to_json(),
        "ai_execution_cost_by_currency": ai_totals.to_json(),
        "full_cost_by_currency": full_totals.to_json(),
        "cpao_by_currency": Value::Object(cpao_by_ccy),
        "margin_by_currency": Value::Object(margin_by_ccy),
        "software_delivery_70pct_floor_met": margin_floor_met,
    })
}
