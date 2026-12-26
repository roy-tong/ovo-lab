//! Exact integer minor-unit multi-currency reconciliation.
//! Never substitutes missing amounts with zero, never sums mixed currencies,
//! and never infers excess retry charges from free-text descriptions alone.
use ovo_engine::{Money, MultiCurrencyTotals};
use serde_json::{json, Value};
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::time::Instant;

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

/// Streaming NDJSON reconciliation over arbitrarily large ledgers (constant RSS).
/// Parses compact lines without constructing huge in-memory row vectors.
pub fn reconcile_ndjson_file(path: &Path) -> Result<Value, String> {
    let t0 = Instant::now();
    let file = File::open(path).map_err(|e| format!("open {}: {e}", path.display()))?;
    let reader = BufReader::with_capacity(256 * 1024, file);

    let mut billed = MultiCurrencyTotals::default();
    let mut excess = MultiCurrencyTotals::default();
    let mut rows: u64 = 0;
    let mut missing_amount_count: u64 = 0;
    let mut pending_retry_count: u64 = 0;
    let mut invalid_lines: u64 = 0;
    let mut errors: Vec<String> = Vec::new();

    for line in reader.lines() {
        let line = line.map_err(|e| format!("read line: {e}"))?;
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        rows += 1;
        let Ok(v) = serde_json::from_str::<Value>(trimmed) else {
            invalid_lines += 1;
            continue;
        };
        let Some(minor) = v.get("amount_minor").and_then(Value::as_i64).map(|x| x as i128) else {
            missing_amount_count += 1;
            continue;
        };
        let ccy = v.get("currency").and_then(Value::as_str).unwrap_or("USD");
        let scale = v.get("scale").and_then(Value::as_u64).unwrap_or(2) as u8;
        let amt = Money::new(minor, ccy, scale);
        if let Err(e) = billed.add(&amt) {
            if errors.len() < 10 {
                errors.push(e);
            }
            continue;
        }
        let prov_err = v.get("provider_error").and_then(Value::as_bool);
        let legit = v.get("legitimate_retry").and_then(Value::as_bool);
        match (prov_err, legit) {
            (Some(true), Some(false)) => {
                let _ = excess.add(&amt);
            }
            (Some(true), None) => {
                pending_retry_count += 1;
            }
            _ => {}
        }
    }

    let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let ccys = billed.currencies();
    let status = if !errors.is_empty() || invalid_lines > 0 {
        "FAIL"
    } else if missing_amount_count > 0 || pending_retry_count > 0 {
        "PASS_WITH_GAP"
    } else {
        "PASS"
    };
    Ok(json!({
        "status": status,
        "rows_processed": rows,
        "invalid_lines": invalid_lines,
        "missing_amount_count": missing_amount_count,
        "pending_retry_count": pending_retry_count,
        "currencies": ccys,
        "billed_by_currency": billed.to_json(),
        "confirmed_excess_by_currency": excess.to_json(),
        "errors": errors,
        "elapsed_ms": (elapsed_ms * 100.0).round() / 100.0,
        "rows_per_sec": if elapsed_ms > 0.0 { ((rows as f64) / (elapsed_ms / 1000.0)).round() } else { 0.0 },
    }))
}

/// Zero-dep RFC-4180 CSV line parser handling quoted fields and escaped quotes.
pub fn parse_csv_line(line: &str) -> Vec<String> {
    let mut fields = Vec::new();
    let mut cur = String::new();
    let mut chars = line.chars().peekable();
    let mut in_quotes = false;
    while let Some(ch) = chars.next() {
        if in_quotes {
            if ch == '"' {
                if chars.peek() == Some(&'"') {
                    chars.next();
                    cur.push('"');
                } else {
                    in_quotes = false;
                }
            } else {
                cur.push(ch);
            }
        } else if ch == '"' && cur.is_empty() {
            in_quotes = true;
        } else if ch == ',' {
            fields.push(std::mem::take(&mut cur));
        } else if ch != '\r' {
            cur.push(ch);
        }
    }
    fields.push(cur);
    fields
}

/// Compute exact minor-unit decimal string -> `i128` minor units without floating point.
pub fn parse_decimal_minor(raw: &str, scale: u8) -> Result<i128, String> {
    let s = raw.trim();
    if s.is_empty() {
        return Err("empty amount".into());
    }
    let (neg, body) = if let Some(r) = s.strip_prefix('-') {
        (true, r)
    } else if let Some(r) = s.strip_prefix('+') {
        (false, r)
    } else {
        (false, s)
    };
    let mut parts = body.split('.');
    let whole_str = parts.next().unwrap_or("");
    let frac_str = parts.next().unwrap_or("");
    if parts.next().is_some() {
        return Err(format!("invalid decimal: {raw}"));
    }
    let whole: i128 = if whole_str.is_empty() { 0 } else {
        whole_str.parse::<i128>().map_err(|_| format!("invalid integer part: {raw}"))?
    };
    if frac_str.len() > scale as usize {
        return Err(format!("precision exceeds scale {scale}: {raw}"));
    }
    let mut frac_padded = frac_str.to_string();
    while frac_padded.len() < scale as usize {
        frac_padded.push('0');
    }
    let frac: i128 = if frac_padded.is_empty() { 0 } else {
        frac_padded.parse::<i128>().map_err(|_| format!("invalid frac part: {raw}"))?
    };
    let factor = 10_i128.pow(scale as u32);
    let abs = whole.checked_mul(factor).and_then(|w| w.checked_add(frac))
        .ok_or_else(|| "amount overflow".to_string())?;
    Ok(if neg { -abs } else { abs })
}

/// Streaming pure-Rust CSV invoice reconciliation (`amount`, `currency`, optional `provider_error`, `legitimate_retry`).
pub fn reconcile_csv_file(path: &Path) -> Result<Value, String> {
    let file = File::open(path).map_err(|e| format!("open {}: {e}", path.display()))?;
    let mut lines = BufReader::new(file).lines();
    let Some(Ok(header_line)) = lines.next() else {
        return Err("empty CSV file".into());
    };
    let headers: Vec<String> = parse_csv_line(&header_line)
        .into_iter()
        .map(|h| h.trim().to_ascii_lowercase())
        .collect();
    let col = |name: &str| headers.iter().position(|h| h == name);
    let amt_idx = col("amount").or_else(|| col("amount_decimal"));
    let ccy_idx = col("currency");
    let err_idx = col("provider_error");
    let leg_idx = col("legitimate_retry");

    let mut billed = MultiCurrencyTotals::default();
    let mut excess = MultiCurrencyTotals::default();
    let mut rows = 0u64;
    let mut missing = 0u64;
    let mut errors = Vec::new();

    for line in lines {
        let line = line.map_err(|e| format!("read line: {e}"))?;
        if line.trim().is_empty() {
            continue;
        }
        rows += 1;
        let fields = parse_csv_line(&line);
        let raw_amt = amt_idx.and_then(|i| fields.get(i)).map(String::as_str).unwrap_or("");
        if raw_amt.trim().is_empty() {
            missing += 1;
            continue;
        }
        let ccy = ccy_idx
            .and_then(|i| fields.get(i))
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .unwrap_or("USD");
        let scale = if ccy.eq_ignore_ascii_case("JPY") { 0 } else { 2 };
        match parse_decimal_minor(raw_amt, scale) {
            Ok(minor) => {
                let m = Money::new(minor, ccy, scale);
                if let Err(e) = billed.add(&m) {
                    errors.push(e);
                    continue;
                }
                let is_err = err_idx.and_then(|i| fields.get(i)).map(|s| s.eq_ignore_ascii_case("true")).unwrap_or(false);
                let is_legit = leg_idx.and_then(|i| fields.get(i)).map(|s| s.eq_ignore_ascii_case("true")).unwrap_or(false);
                let has_leg_col = leg_idx.and_then(|i| fields.get(i)).map(|s| !s.trim().is_empty()).unwrap_or(false);
                if is_err && has_leg_col && !is_legit {
                    let _ = excess.add(&m);
                }
            }
            Err(e) => errors.push(format!("row {rows}: {e}")),
        }
    }
    let ccys = billed.currencies();
    let status = if !errors.is_empty() || ccys.len() > 1 {
        "FAIL"
    } else if missing > 0 {
        "PASS_WITH_GAP"
    } else {
        "PASS"
    };
    Ok(json!({
        "status": status,
        "error": if ccys.len() > 1 { json!("MIXED_CURRENCIES") } else { Value::Null },
        "rows_processed": rows,
        "missing_amount_count": missing,
        "currencies": ccys,
        "billed_by_currency": billed.to_json(),
        "confirmed_excess_by_currency": excess.to_json(),
        "errors": errors,
    }))
}
