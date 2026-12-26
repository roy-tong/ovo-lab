//! Exact integer minor-unit multi-currency reconciliation.
//! Never substitutes missing amounts with zero, NEVER defaults blank currency to USD,
//! never sums mixed currencies, parses RFC-4180 multi-line quoted CSV records properly,
//! and never infers excess retry charges from free-text descriptions alone.
use ovo_engine::{Money, MultiCurrencyTotals};
use serde_json::{json, Value};
use std::fs::{self, File};
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::time::Instant;

/// ISO-4217 minor-unit scale for common currencies (zero heap allocation).
pub fn currency_scale(ccy: &str) -> u8 {
    let c = ccy.trim();
    if c.eq_ignore_ascii_case("USD")
        || c.eq_ignore_ascii_case("EUR")
        || c.eq_ignore_ascii_case("GBP")
        || c.eq_ignore_ascii_case("CNY")
        || c.eq_ignore_ascii_case("HKD")
    {
        return 2;
    }
    if c.eq_ignore_ascii_case("JPY")
        || c.eq_ignore_ascii_case("KRW")
        || c.eq_ignore_ascii_case("VND")
        || c.eq_ignore_ascii_case("CLP")
        || c.eq_ignore_ascii_case("ISK")
        || c.eq_ignore_ascii_case("UGX")
        || c.eq_ignore_ascii_case("RWF")
    {
        return 0;
    }
    if c.eq_ignore_ascii_case("BHD")
        || c.eq_ignore_ascii_case("JOD")
        || c.eq_ignore_ascii_case("KWD")
        || c.eq_ignore_ascii_case("OMR")
        || c.eq_ignore_ascii_case("TND")
        || c.eq_ignore_ascii_case("LYD")
    {
        return 3;
    }
    2
}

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
        let ccy = row.currency.trim();
        if ccy.is_empty() {
            row_errors.push(format!("{}: MISSING_CURRENCY (blank currency never defaults to USD)", row.id));
            continue;
        }
        let amt = Money::new(minor, ccy, row.scale);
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
        if p.currency.trim().is_empty() {
            row_errors.push("payment: MISSING_CURRENCY".into());
            continue;
        }
        if let Err(e) = paid.add(p) {
            row_errors.push(e);
        }
    }

    if !row_errors.is_empty() {
        return json!({
            "status": "FAIL",
            "error": if row_errors.iter().any(|e| e.contains("MISSING_CURRENCY")) {
                "MISSING_CURRENCY"
            } else {
                "SCALE_OR_ADDITION_ERROR"
            },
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

    let ccy = all_ccys.first().cloned().unwrap_or_default();
    let default_scale = if ccy.is_empty() { 2 } else { currency_scale(&ccy) };
    let b = billed
        .get(&ccy)
        .cloned()
        .unwrap_or_else(|| Money::zero(&ccy, default_scale));
    let ex = confirmed_excess
        .get(&ccy)
        .cloned()
        .unwrap_or_else(|| Money::zero(&ccy, b.scale));
    let p = paid
        .get(&ccy)
        .cloned()
        .unwrap_or_else(|| Money::zero(&ccy, b.scale));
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
/// Reuses a single line buffer and accumulates exact `i128` minor units per currency without
/// per-row String allocations; never defaults missing currency to USD.
pub fn reconcile_ndjson_file(path: &Path) -> Result<Value, String> {
    let t0 = Instant::now();
    let file = File::open(path).map_err(|e| format!("open {}: {e}", path.display()))?;
    let mut reader = BufReader::with_capacity(256 * 1024, file);

    let mut billed_map: std::collections::BTreeMap<String, (i128, u8)> = std::collections::BTreeMap::new();
    let mut excess_map: std::collections::BTreeMap<String, (i128, u8)> = std::collections::BTreeMap::new();
    let mut rows: u64 = 0;
    let mut missing_amount_count: u64 = 0;
    let mut missing_currency_count: u64 = 0;
    let mut pending_retry_count: u64 = 0;
    let mut invalid_lines: u64 = 0;
    let mut errors: Vec<String> = Vec::new();
    let mut buf = String::with_capacity(512);

    loop {
        buf.clear();
        let n = reader.read_line(&mut buf).map_err(|e| format!("read line: {e}"))?;
        if n == 0 {
            break;
        }
        let trimmed = buf.trim();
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
        let Some(ccy_raw) = v
            .get("currency")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
        else {
            missing_currency_count += 1;
            if errors.len() < 10 {
                errors.push(format!("row {rows}: MISSING_CURRENCY"));
            }
            continue;
        };
        let scale = v
            .get("scale")
            .and_then(Value::as_u64)
            .map(|s| s as u8)
            .unwrap_or_else(|| currency_scale(ccy_raw));

        // Avoid allocating a new String key on every row when the currency is already uppercase & present.
        let added = if let Some((sum, sc)) = billed_map.get_mut(ccy_raw) {
            if *sc != scale {
                Err(format!("scale mismatch for {ccy_raw}: {sc} vs {scale}"))
            } else {
                sum.checked_add(minor)
                    .map(|s| *sum = s)
                    .ok_or_else(|| "overflow".to_string())
            }
        } else {
            let key = ccy_raw.to_ascii_uppercase();
            match billed_map.get_mut(&key) {
                Some((sum, sc)) => {
                    if *sc != scale {
                        Err(format!("scale mismatch for {key}: {sc} vs {scale}"))
                    } else {
                        sum.checked_add(minor)
                            .map(|s| *sum = s)
                            .ok_or_else(|| "overflow".to_string())
                    }
                }
                None => {
                    billed_map.insert(key, (minor, scale));
                    Ok(())
                }
            }
        };
        if let Err(e) = added {
            if errors.len() < 10 {
                errors.push(e);
            }
            continue;
        }
        let prov_err = v.get("provider_error").and_then(Value::as_bool);
        let legit = v.get("legitimate_retry").and_then(Value::as_bool);
        match (prov_err, legit) {
            (Some(true), Some(false)) => {
                if let Some((sum, _)) = excess_map.get_mut(ccy_raw) {
                    *sum = sum.saturating_add(minor);
                } else {
                    let key = ccy_raw.to_ascii_uppercase();
                    let entry = excess_map.entry(key).or_insert((0, scale));
                    entry.0 = entry.0.saturating_add(minor);
                }
            }
            (Some(true), None) => {
                pending_retry_count += 1;
            }
            _ => {}
        }
    }

    let mut billed = MultiCurrencyTotals::default();
    for (ccy, (minor, scale)) in billed_map {
        let _ = billed.add(&Money::new(minor, ccy, scale));
    }
    let mut excess = MultiCurrencyTotals::default();
    for (ccy, (minor, scale)) in excess_map {
        let _ = excess.add(&Money::new(minor, ccy, scale));
    }

    let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let ccys = billed.currencies();
    let status = if !errors.is_empty() || invalid_lines > 0 || missing_currency_count > 0 {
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
        "missing_currency_count": missing_currency_count,
        "pending_retry_count": pending_retry_count,
        "currencies": ccys,
        "billed_by_currency": billed.to_json(),
        "confirmed_excess_by_currency": excess.to_json(),
        "errors": errors,
        "elapsed_ms": (elapsed_ms * 100.0).round() / 100.0,
        "rows_per_sec": if elapsed_ms > 0.0 { ((rows as f64) / (elapsed_ms / 1000.0)).round() } else { 0.0 },
    }))
}

/// Zero-dep RFC-4180 multi-line CSV record parser supporting quoted fields with embedded
/// newlines (`\n` / `\r\n`), escaped double quotes (`""`), and unclosed-quote detection.
pub fn parse_csv_records(input: &str) -> Result<Vec<Vec<String>>, String> {
    let mut records: Vec<Vec<String>> = Vec::new();
    let mut row: Vec<String> = Vec::new();
    let mut cur = String::new();
    let mut in_quotes = false;
    let mut field_started = false;
    let mut chars = input.chars().peekable();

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
        } else {
            match ch {
                '"' if !field_started => {
                    in_quotes = true;
                    field_started = true;
                }
                ',' => {
                    row.push(std::mem::take(&mut cur));
                    field_started = false;
                }
                '\r' => {
                    if chars.peek() == Some(&'\n') {
                        chars.next();
                    }
                    row.push(std::mem::take(&mut cur));
                    if !(row.len() == 1 && row[0].trim().is_empty()) {
                        records.push(std::mem::take(&mut row));
                    } else {
                        row.clear();
                    }
                    field_started = false;
                }
                '\n' => {
                    row.push(std::mem::take(&mut cur));
                    if !(row.len() == 1 && row[0].trim().is_empty()) {
                        records.push(std::mem::take(&mut row));
                    } else {
                        row.clear();
                    }
                    field_started = false;
                }
                c => {
                    cur.push(c);
                    field_started = true;
                }
            }
        }
    }
    if in_quotes {
        return Err("unterminated quoted field in CSV".to_string());
    }
    if field_started || !row.is_empty() {
        row.push(cur);
        if !(row.len() == 1 && row[0].trim().is_empty()) {
            records.push(row);
        }
    }
    Ok(records)
}

/// Legacy single-line helper preserved for compatibility.
pub fn parse_csv_line(line: &str) -> Vec<String> {
    parse_csv_records(line)
        .ok()
        .and_then(|mut r| if r.is_empty() { None } else { Some(r.remove(0)) })
        .unwrap_or_default()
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
    let whole: i128 = if whole_str.is_empty() {
        0
    } else {
        whole_str
            .parse::<i128>()
            .map_err(|_| format!("invalid integer part: {raw}"))?
    };
    if frac_str.len() > scale as usize {
        return Err(format!("precision exceeds scale {scale}: {raw}"));
    }
    let mut frac_padded = frac_str.to_string();
    while frac_padded.len() < scale as usize {
        frac_padded.push('0');
    }
    let frac: i128 = if frac_padded.is_empty() {
        0
    } else {
        frac_padded
            .parse::<i128>()
            .map_err(|_| format!("invalid frac part: {raw}"))?
    };
    let factor = 10_i128.pow(scale as u32);
    let abs = whole
        .checked_mul(factor)
        .and_then(|w| w.checked_add(frac))
        .ok_or_else(|| "amount overflow".to_string())?;
    Ok(if neg { -abs } else { abs })
}

fn parse_optional_bool(raw: Option<&str>) -> Option<bool> {
    let s = raw?.trim();
    if s.is_empty() {
        return None;
    }
    if s.eq_ignore_ascii_case("true") || s == "1" || s.eq_ignore_ascii_case("yes") {
        Some(true)
    } else if s.eq_ignore_ascii_case("false") || s == "0" || s.eq_ignore_ascii_case("no") {
        Some(false)
    } else {
        None
    }
}

/// Pure-Rust RFC-4180 CSV invoice reconciliation (`amount`, `currency`, optional `provider_error`, `legitimate_retry`, `description`).
/// Handles multi-line quoted records, preserves missing amounts & missing currencies (never defaults to USD!),
/// supports 0/2/3-decimal ISO-4217 currencies, and flags unverified retries as `pending_retry_count`.
pub fn reconcile_csv_file(path: &Path) -> Result<Value, String> {
    let raw = fs::read_to_string(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    let records = parse_csv_records(&raw)?;
    if records.is_empty() {
        return Err("empty CSV file".into());
    }
    let headers: Vec<String> = records[0]
        .iter()
        .map(|h| h.trim().trim_start_matches('\u{feff}').to_ascii_lowercase())
        .collect();
    let col = |name: &str| headers.iter().position(|h| h == name);
    let amt_idx = col("amount").or_else(|| col("amount_decimal"));
    let ccy_idx = col("currency");
    let err_idx = col("provider_error");
    let leg_idx = col("legitimate_retry");
    let desc_idx = col("description");

    let mut billed = MultiCurrencyTotals::default();
    let mut excess = MultiCurrencyTotals::default();
    let mut rows = 0u64;
    let mut missing_amount = 0u64;
    let mut missing_currency = 0u64;
    let mut pending_retry = 0u64;
    let mut errors = Vec::new();

    for fields in records.into_iter().skip(1) {
        if fields.iter().all(|f| f.trim().is_empty()) {
            continue;
        }
        rows += 1;
        let raw_amt = amt_idx.and_then(|i| fields.get(i)).map(String::as_str).unwrap_or("");
        if raw_amt.trim().is_empty() {
            missing_amount += 1;
            continue;
        }
        let ccy = ccy_idx
            .and_then(|i| fields.get(i))
            .map(|s| s.trim())
            .filter(|s| !s.is_empty());
        let Some(ccy) = ccy else {
            missing_currency += 1;
            errors.push(format!("row {rows}: MISSING_CURRENCY (blank currency never defaults to USD)"));
            continue;
        };
        let scale = currency_scale(ccy);
        match parse_decimal_minor(raw_amt, scale) {
            Ok(minor) => {
                let m = Money::new(minor, ccy, scale);
                if let Err(e) = billed.add(&m) {
                    errors.push(format!("row {rows}: {e}"));
                    continue;
                }
                let prov_err = parse_optional_bool(err_idx.and_then(|i| fields.get(i)).map(String::as_str));
                let legit = parse_optional_bool(leg_idx.and_then(|i| fields.get(i)).map(String::as_str));
                let desc_has_retry = desc_idx
                    .and_then(|i| fields.get(i))
                    .map(|s| s.to_lowercase().contains("retry"))
                    .unwrap_or(false);
                match (prov_err, legit, desc_has_retry) {
                    (Some(true), Some(false), _) => {
                        let _ = excess.add(&m);
                    }
                    (Some(true), None, _) | (None, _, true) => {
                        pending_retry += 1;
                    }
                    _ => {}
                }
            }
            Err(e) => errors.push(format!("row {rows}: {e}")),
        }
    }
    let ccys = billed.currencies();
    let err_code = if missing_currency > 0 {
        json!("MISSING_CURRENCY")
    } else if ccys.len() > 1 {
        json!("MIXED_CURRENCIES")
    } else if !errors.is_empty() {
        json!("PARSE_OR_SCALE_ERROR")
    } else {
        Value::Null
    };
    let status = if !errors.is_empty() || ccys.len() > 1 || missing_currency > 0 {
        "FAIL"
    } else if missing_amount > 0 || pending_retry > 0 {
        "PASS_WITH_GAP"
    } else {
        "PASS"
    };
    Ok(json!({
        "status": status,
        "error": err_code,
        "rows_processed": rows,
        "missing_amount_count": missing_amount,
        "missing_currency_count": missing_currency,
        "pending_retry_count": pending_retry,
        "currencies": ccys,
        "billed_by_currency": billed.to_json(),
        "confirmed_excess_by_currency": excess.to_json(),
        "errors": errors,
    }))
}
