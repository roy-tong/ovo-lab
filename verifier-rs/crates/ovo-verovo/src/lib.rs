//! Exact integer minor-unit multi-currency reconciliation.
//! Never substitutes missing amounts with zero, never sums mixed currencies,
//! and never infers excess retry charges from free-text descriptions alone.
use ovo_engine::{Money, MultiCurrencyTotals};
use serde_json::{json, Value};

#[derive(Debug, Clone)]
pub struct ChargeRow {
    pub id: String,
    pub amount_minor: Option<i128>,
    pub currency: String,
    pub scale: u8,
    pub description: String,
    pub provider_error: Option<bool>,
    pub legitimate_retry: Option<bool>,
}

pub fn reconcile_charges(charges: &[ChargeRow], payments: &[Money]) -> Value {
    let mut billed = MultiCurrencyTotals::default();
    let mut confirmed_excess = MultiCurrencyTotals::default();
    let mut paid = MultiCurrencyTotals::default();
    let mut pending_review: Vec<Value> = Vec::new();
    let mut row_errors: Vec<String> = Vec::new();

    for row in charges {
        let Some(minor) = row.amount_minor else {
            pending_review.push(json!({
                "id": row.id,
                "reason": "missing_amount_never_treated_as_zero",
            }));
            continue;
        };
        let amt = Money::new(minor, &row.currency, row.scale);
        if let Err(e) = billed.add(&amt) {
            row_errors.push(format!("{}: {e}", row.id));
            continue;
        }
        let desc_has_retry = row.description.to_lowercase().contains("retry");
        match (row.provider_error, row.legitimate_retry, desc_has_retry) {
            (Some(true), Some(false), _) => {
                let _ = confirmed_excess.add(&amt);
            }
            (Some(true), None, _) => {
                pending_review.push(json!({
                    "id": row.id,
                    "currency": amt.currency,
                    "decimal": amt.format_decimal(),
                    "reason": "missing_legitimate_retry_flag",
                }));
            }
            (None, _, true) => {
                pending_review.push(json!({
                    "id": row.id,
                    "currency": amt.currency,
                    "decimal": amt.format_decimal(),
                    "reason": "description_only_retry_unverified",
                }));
            }
            _ => {}
        }
    }

    for p in payments {
        if let Err(e) = paid.add(p) {
            row_errors.push(e);
        }
    }

    if !row_errors.is_empty() {
        return json!({
            "status": "FAIL",
            "error": "SCALE_OR_ADDITION_ERROR",
            "errors": row_errors,
            "by_currency_billed": billed.to_json(),
            "pending_review": pending_review,
        });
    }

    let mut all_ccys = billed.currencies();
    for c in paid.currencies() {
        if !all_ccys.contains(&c) {
            all_ccys.push(c);
        }
    }
    all_ccys.sort();

    if all_ccys.len() > 1 {
        return json!({
            "status": "FAIL",
            "error": "MIXED_CURRENCIES",
            "currencies": all_ccys,
            "by_currency_billed": billed.to_json(),
            "by_currency_confirmed_excess": confirmed_excess.to_json(),
            "by_currency_paid": paid.to_json(),
            "pending_review": pending_review,
        });
    }

    let ccy = all_ccys.first().cloned().unwrap_or_else(|| "USD".to_string());
    let b = billed.get(&ccy).cloned().unwrap_or_else(|| Money::zero(&ccy, 2));
    let ex = confirmed_excess.get(&ccy).cloned().unwrap_or_else(|| Money::zero(&ccy, b.scale));
    let p = paid.get(&ccy).cloned().unwrap_or_else(|| Money::zero(&ccy, b.scale));
    let adj = b.checked_sub(&ex).unwrap_or_else(|_| b.clone());
    let due = adj.checked_sub(&p).unwrap_or_else(|_| adj.clone());

    json!({
        "status": if pending_review.is_empty() { "PASS" } else { "PASS_WITH_GAP" },
        "currency": ccy,
        "billed": b.to_json(),
        "confirmed_retry_excess": ex.to_json(),
        "adjusted": adj.to_json(),
        "paid": p.to_json(),
        "balance_due": due.to_json(),
        "pending_review": pending_review,
    })
}
