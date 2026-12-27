//! Exact integer minor-unit multi-currency reconciliation, full-cost CPAO,
//! zero-pay-to-play route-bench & content-audit, and unified Proof Bundle verification.
//! Never substitutes missing amounts with zero, NEVER defaults blank currency to USD,
//! never sums mixed currencies, parses RFC-4180 multi-line quoted CSV records properly,
//! and never infers excess retry charges from free-text descriptions alone.
pub mod cpao;
pub mod proof_and_bench;
pub use cpao::compute_full_cost_cpao;
pub use proof_and_bench::{
    audit_content_value, evaluate_route_bench, verify_delivery_bundle_dir, verify_proof_bundle_path,
};
use ovo_engine::{Money, MultiCurrencyTotals};
use serde_json::{json, Value};
use std::fs::{self, File};
use std::io::{BufRead, BufReader};
use std::path::Path;
use std::time::Instant;

/// ISO-4217 minor-unit scale delegating to the canonical `ovo_engine::currency_scale`.
pub fn currency_scale(ccy: &str) -> u8 {
    ovo_engine::currency_scale(ccy)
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

/// Fast, deterministic FNV-1a 64-bit hasher for 200k+ row-by-row join maps (zero extra crates).
#[derive(Default)]
struct Fnv1aHasher(u64);

impl std::hash::Hasher for Fnv1aHasher {
    #[inline]
    fn finish(&self) -> u64 {
        self.0
    }
    #[inline]
    fn write(&mut self, bytes: &[u8]) {
        let mut h = if self.0 == 0 { 0xcbf2_9ce4_8422_2325 } else { self.0 };
        for &b in bytes {
            h ^= b as u64;
            h = h.wrapping_mul(0x0000_0100_0000_01b3);
        }
        self.0 = h;
    }
}

#[derive(Default, Clone)]
struct FnvBuildHasher;

impl std::hash::BuildHasher for FnvBuildHasher {
    type Hasher = Fnv1aHasher;
    #[inline]
    fn build_hasher(&self) -> Fnv1aHasher {
        Fnv1aHasher(0xcbf2_9ce4_8422_2325)
    }
}

/// Compact currency code interning (avoids allocating a `String` per 200k ledger row).
#[derive(Default)]
struct CurrencyTable {
    codes: Vec<(String, u8)>,
}

impl CurrencyTable {
    #[inline]
    fn intern(&mut self, raw: &str, explicit_scale: Option<u8>) -> Result<u16, String> {
        let trimmed = raw.trim();
        if trimmed.is_empty() {
            return Err("MISSING_CURRENCY".into());
        }
        for (idx, (code, sc)) in self.codes.iter().enumerate() {
            if code.eq_ignore_ascii_case(trimmed) {
                if let Some(es) = explicit_scale {
                    if es != *sc {
                        return Err(format!("scale mismatch for {code}: {sc} vs {es}"));
                    }
                }
                return Ok(idx as u16);
            }
        }
        let upper = trimmed.to_ascii_uppercase();
        let sc = explicit_scale.unwrap_or_else(|| currency_scale(&upper));
        let idx = self.codes.len() as u16;
        self.codes.push((upper, sc));
        Ok(idx)
    }

    #[inline]
    fn code_of(&self, id: u16) -> &str {
        &self.codes[id as usize].0
    }

    fn totals_to_json(&self, sums: &[i128]) -> Value {
        let mut totals = MultiCurrencyTotals::default();
        for (idx, &minor) in sums.iter().enumerate() {
            if minor != 0 || idx < self.codes.len() {
                let (code, sc) = &self.codes[idx];
                if minor != 0 {
                    let _ = totals.add(&Money::new(minor, code, *sc));
                }
            }
        }
        totals.to_json()
    }
}

#[inline]
fn add_ccy_sum(sums: &mut Vec<i128>, cid: u16, delta: i128) -> Result<(), String> {
    let idx = cid as usize;
    if sums.len() <= idx {
        sums.resize(idx + 1, 0);
    }
    sums[idx] = sums[idx]
        .checked_add(delta)
        .ok_or_else(|| "i128 sum overflow".to_string())?;
    Ok(())
}

/// Fast zero-allocation flat JSON object field extractor with automatic fallback to `serde_json::Value`
/// when a line contains backslash escapes or nested objects/arrays.
struct ParsedLedgerLine<'a> {
    event_id: Option<&'a str>,
    expected_minor: Option<i128>,
    billed_minor: Option<i128>,
    refund_minor: Option<i128>,
    amount_minor: Option<i128>,
    currency: Option<&'a str>,
    scale: Option<u8>,
    provider_error: Option<bool>,
    legitimate_retry: Option<bool>,
}

#[inline]
fn try_parse_flat_json_line<'a>(line: &'a str) -> Option<ParsedLedgerLine<'a>> {
    let bytes = line.as_bytes();
    if bytes.len() < 2 || bytes[0] != b'{' || bytes[bytes.len() - 1] != b'}' {
        return None;
    }
    // Fallback to full serde_json parser if escapes or nested structures exist.
    if bytes[1..bytes.len() - 1]
        .iter()
        .any(|&b| b == b'\\' || b == b'{' || b == b'[')
    {
        return None;
    }
    let mut out = ParsedLedgerLine {
        event_id: None,
        expected_minor: None,
        billed_minor: None,
        refund_minor: None,
        amount_minor: None,
        currency: None,
        scale: None,
        provider_error: None,
        legitimate_retry: None,
    };
    let mut i = 1usize;
    let end = bytes.len() - 1;
    while i < end {
        while i < end && matches!(bytes[i], b' ' | b'\t' | b',') {
            i += 1;
        }
        if i >= end {
            break;
        }
        if bytes[i] != b'"' {
            return None;
        }
        i += 1;
        let k_start = i;
        while i < end && bytes[i] != b'"' {
            i += 1;
        }
        if i >= end {
            return None;
        }
        let key = &line[k_start..i];
        i += 1;
        while i < end && matches!(bytes[i], b' ' | b'\t') {
            i += 1;
        }
        if i >= end || bytes[i] != b':' {
            return None;
        }
        i += 1;
        while i < end && matches!(bytes[i], b' ' | b'\t') {
            i += 1;
        }
        if i >= end {
            return None;
        }
        if bytes[i] == b'"' {
            i += 1;
            let v_start = i;
            while i < end && bytes[i] != b'"' {
                i += 1;
            }
            if i >= end {
                return None;
            }
            let val = &line[v_start..i];
            i += 1;
            match key {
                "event_id" | "id" => {
                    if key == "event_id" || out.event_id.is_none() {
                        out.event_id = Some(val);
                    }
                }
                "currency" => out.currency = Some(val),
                _ => {}
            }
        } else {
            let v_start = i;
            while i < end && bytes[i] != b',' && !matches!(bytes[i], b' ' | b'\t') {
                i += 1;
            }
            let raw = &line[v_start..i];
            match key {
                "expected_minor" => out.expected_minor = raw.parse::<i128>().ok(),
                "billed_minor" => out.billed_minor = raw.parse::<i128>().ok(),
                "refund_minor" => out.refund_minor = raw.parse::<i128>().ok(),
                "amount_minor" => out.amount_minor = raw.parse::<i128>().ok(),
                "scale" => out.scale = raw.parse::<u8>().ok(),
                "provider_error" => {
                    out.provider_error = match raw {
                        "true" => Some(true),
                        "false" => Some(false),
                        _ => None,
                    }
                }
                "legitimate_retry" => {
                    out.legitimate_retry = match raw {
                        "true" => Some(true),
                        "false" => Some(false),
                        _ => None,
                    }
                }
                _ => {}
            }
        }
    }
    Some(out)
}

struct UsageSlot {
    expected_minor: Option<i128>,
    ccy_id: u16,
    usage_count: u32,
    bill_count: u32,
    billed_total: i128,
    refunded_total: i128,
}

/// Stateful exact multi-currency row-by-row reconciler supporting both 200k+ streaming NDJSON joins
/// and O(1) incremental `+1 refund` recomputation. Order-invariant on duplicate usage event IDs!
pub struct JoinReconciler {
    ccy: CurrencyTable,
    usage_by_event: std::collections::HashMap<String, UsageSlot, FnvBuildHasher>,
    usage_rows: u64,
    billing_rows: u64,
    refund_rows: u64,
    matched_events: u64,
    duplicate_usage_events: u64,
    orphan_billing_lines: u64,
    orphan_refund_lines: u64,
    duplicate_billing_events: u64,
    currency_mismatch_count: u64,
    missing_currency_count: u64,
    missing_amount_count: u64,
    pending_retry_count: u64,
    invalid_lines: u64,
    expected_sums: Vec<i128>,
    billed_sums: Vec<i128>,
    excess_sums: Vec<i128>,
    refund_sums: Vec<i128>,
    overbilled_sums: Vec<i128>,
    underbilled_sums: Vec<i128>,
    duplicate_usage_ids: std::collections::BTreeSet<String>,
    errors: Vec<String>,
}

impl JoinReconciler {
    pub fn with_capacity(expected_events: usize) -> Self {
        Self {
            ccy: CurrencyTable::default(),
            usage_by_event: std::collections::HashMap::with_capacity_and_hasher(
                expected_events,
                FnvBuildHasher,
            ),
            usage_rows: 0,
            billing_rows: 0,
            refund_rows: 0,
            matched_events: 0,
            duplicate_usage_events: 0,
            orphan_billing_lines: 0,
            orphan_refund_lines: 0,
            duplicate_billing_events: 0,
            currency_mismatch_count: 0,
            missing_currency_count: 0,
            missing_amount_count: 0,
            pending_retry_count: 0,
            invalid_lines: 0,
            expected_sums: Vec::new(),
            billed_sums: Vec::new(),
            excess_sums: Vec::new(),
            refund_sums: Vec::new(),
            overbilled_sums: Vec::new(),
            underbilled_sums: Vec::new(),
            duplicate_usage_ids: std::collections::BTreeSet::new(),
            errors: Vec::new(),
        }
    }

    fn insert_usage_slot(&mut self, eid: &str, amount: Option<i128>, cid: u16) {
        if let Some(minor) = amount {
            if let Err(e) = add_ccy_sum(&mut self.expected_sums, cid, minor) {
                self.record_error(e);
            }
        } else {
            self.missing_amount_count += 1;
        }
        let mismatch = if let Some(slot) = self.usage_by_event.get_mut(eid) {
            self.duplicate_usage_events += 1;
            if self.duplicate_usage_ids.len() < 16 {
                self.duplicate_usage_ids.insert(eid.to_string());
            }
            slot.usage_count = slot.usage_count.saturating_add(1);
            if slot.ccy_id != cid {
                Some(slot.ccy_id)
            } else {
                // Commutative accumulation guarantees order-invariant expected/underbilled/overbilled totals!
                slot.expected_minor = match (slot.expected_minor, amount) {
                    (Some(a), Some(b)) => Some(a.saturating_add(b)),
                    _ => None,
                };
                None
            }
        } else {
            self.usage_by_event.insert(
                eid.to_string(),
                UsageSlot {
                    expected_minor: amount,
                    ccy_id: cid,
                    usage_count: 1,
                    bill_count: 0,
                    billed_total: 0,
                    refunded_total: 0,
                },
            );
            None
        };
        if let Some(prev_cid) = mismatch {
            self.currency_mismatch_count += 1;
            let msg = format!(
                "duplicate usage event {eid}: CURRENCY_MISMATCH {} vs {}",
                self.ccy.code_of(prev_cid),
                self.ccy.code_of(cid)
            );
            self.record_error(msg);
        }
    }

    fn record_error(&mut self, msg: String) {
        if self.errors.len() < 16 {
            self.errors.push(msg);
        }
    }

    pub fn ingest_usage_ndjson(&mut self, path: &Path) -> Result<(), String> {
        let file = File::open(path).map_err(|e| format!("open usage {}: {e}", path.display()))?;
        let mut reader = BufReader::with_capacity(256 * 1024, file);
        let mut buf = String::with_capacity(512);
        loop {
            buf.clear();
            let n = reader.read_line(&mut buf).map_err(|e| format!("read usage: {e}"))?;
            if n == 0 {
                break;
            }
            let trimmed = buf.trim();
            if trimmed.is_empty() {
                continue;
            }
            self.usage_rows += 1;
            if let Some(p) = try_parse_flat_json_line(trimmed) {
                let Some(eid) = p.event_id.filter(|s| !s.is_empty()) else {
                    self.invalid_lines += 1;
                    continue;
                };
                let amount = p.expected_minor.or(p.amount_minor);
                let Some(ccy_raw) = p.currency.map(str::trim).filter(|s| !s.is_empty()) else {
                    self.missing_currency_count += 1;
                    self.record_error(format!("usage row {}: MISSING_CURRENCY", self.usage_rows));
                    continue;
                };
                let cid = match self.ccy.intern(ccy_raw, p.scale) {
                    Ok(c) => c,
                    Err(e) => {
                        self.record_error(format!("usage row {}: {e}", self.usage_rows));
                        continue;
                    }
                };
                self.insert_usage_slot(eid, amount, cid);
            } else {
                let Ok(v) = serde_json::from_str::<Value>(trimmed) else {
                    self.invalid_lines += 1;
                    continue;
                };
                let Some(eid) = v
                    .get("event_id")
                    .or_else(|| v.get("id"))
                    .and_then(Value::as_str)
                    .filter(|s| !s.is_empty())
                else {
                    self.invalid_lines += 1;
                    continue;
                };
                let amount = v
                    .get("expected_minor")
                    .or_else(|| v.get("amount_minor"))
                    .and_then(Value::as_i64)
                    .map(|x| x as i128);
                let Some(ccy_raw) = v.get("currency").and_then(Value::as_str).map(str::trim).filter(|s| !s.is_empty()) else {
                    self.missing_currency_count += 1;
                    self.record_error(format!("usage row {}: MISSING_CURRENCY", self.usage_rows));
                    continue;
                };
                let sc = v.get("scale").and_then(Value::as_u64).map(|x| x as u8);
                let cid = match self.ccy.intern(ccy_raw, sc) {
                    Ok(c) => c,
                    Err(e) => {
                        self.record_error(format!("usage row {}: {e}", self.usage_rows));
                        continue;
                    }
                };
                self.insert_usage_slot(eid, amount, cid);
            }
        }
        Ok(())
    }

    pub fn ingest_billing_ndjson(&mut self, path: &Path) -> Result<(), String> {
        let file = File::open(path).map_err(|e| format!("open billing {}: {e}", path.display()))?;
        let mut reader = BufReader::with_capacity(256 * 1024, file);
        let mut buf = String::with_capacity(512);
        loop {
            buf.clear();
            let n = reader.read_line(&mut buf).map_err(|e| format!("read billing: {e}"))?;
            if n == 0 {
                break;
            }
            let trimmed = buf.trim();
            if trimmed.is_empty() {
                continue;
            }
            self.billing_rows += 1;
            let (eid_opt, amount, ccy_opt, scale, prov_err, legit);
            let owned_val: Option<Value>;
            if let Some(p) = try_parse_flat_json_line(trimmed) {
                eid_opt = p.event_id;
                amount = p.billed_minor.or(p.amount_minor);
                ccy_opt = p.currency;
                scale = p.scale;
                prov_err = p.provider_error;
                legit = p.legitimate_retry;
            } else {
                let Ok(v) = serde_json::from_str::<Value>(trimmed) else {
                    self.invalid_lines += 1;
                    continue;
                };
                owned_val = Some(v);
                let vref = owned_val.as_ref().unwrap();
                eid_opt = vref.get("event_id").or_else(|| vref.get("id")).and_then(Value::as_str);
                amount = vref
                    .get("billed_minor")
                    .or_else(|| vref.get("amount_minor"))
                    .and_then(Value::as_i64)
                    .map(|x| x as i128);
                ccy_opt = vref.get("currency").and_then(Value::as_str);
                scale = vref.get("scale").and_then(Value::as_u64).map(|x| x as u8);
                prov_err = vref.get("provider_error").and_then(Value::as_bool);
                legit = vref.get("legitimate_retry").and_then(Value::as_bool);
            }

            let Some(eid) = eid_opt.filter(|s| !s.is_empty()) else {
                self.invalid_lines += 1;
                continue;
            };
            let Some(minor) = amount else {
                self.missing_amount_count += 1;
                continue;
            };
            let Some(ccy_raw) = ccy_opt.map(str::trim).filter(|s| !s.is_empty()) else {
                self.missing_currency_count += 1;
                self.record_error(format!("billing row {}: MISSING_CURRENCY", self.billing_rows));
                continue;
            };
            let cid = match self.ccy.intern(ccy_raw, scale) {
                Ok(c) => c,
                Err(e) => {
                    self.record_error(format!("billing row {}: {e}", self.billing_rows));
                    continue;
                }
            };
            if let Err(e) = add_ccy_sum(&mut self.billed_sums, cid, minor) {
                self.record_error(e);
            }
            match (prov_err, legit) {
                (Some(true), Some(false)) => {
                    let _ = add_ccy_sum(&mut self.excess_sums, cid, minor);
                }
                (Some(true), None) => {
                    self.pending_retry_count += 1;
                }
                _ => {}
            }
            let mismatch_ccy = if let Some(slot) = self.usage_by_event.get_mut(eid) {
                if slot.ccy_id != cid {
                    Some(slot.ccy_id)
                } else {
                    if slot.bill_count == 0 {
                        self.matched_events += 1;
                    } else {
                        self.duplicate_billing_events += 1;
                    }
                    slot.bill_count += 1;
                    slot.billed_total = slot.billed_total.saturating_add(minor);
                    None
                }
            } else {
                self.orphan_billing_lines += 1;
                None
            };
            if let Some(usage_cid) = mismatch_ccy {
                self.currency_mismatch_count += 1;
                let msg = format!(
                    "event {eid}: CURRENCY_MISMATCH usage={} vs billing={}",
                    self.ccy.code_of(usage_cid),
                    self.ccy.code_of(cid)
                );
                self.record_error(msg);
            }
        }
        Ok(())
    }

    pub fn ingest_refunds_ndjson(&mut self, path: &Path) -> Result<(), String> {
        let file = File::open(path).map_err(|e| format!("open refunds {}: {e}", path.display()))?;
        let mut reader = BufReader::with_capacity(256 * 1024, file);
        let mut buf = String::with_capacity(512);
        loop {
            buf.clear();
            let n = reader.read_line(&mut buf).map_err(|e| format!("read refunds: {e}"))?;
            if n == 0 {
                break;
            }
            let trimmed = buf.trim();
            if trimmed.is_empty() {
                continue;
            }
            let (eid_opt, amount, ccy_opt, scale);
            let owned_val: Option<Value>;
            if let Some(p) = try_parse_flat_json_line(trimmed) {
                eid_opt = p.event_id;
                amount = p.refund_minor.or(p.amount_minor);
                ccy_opt = p.currency;
                scale = p.scale;
            } else {
                let Ok(v) = serde_json::from_str::<Value>(trimmed) else {
                    self.invalid_lines += 1;
                    continue;
                };
                owned_val = Some(v);
                let vref = owned_val.as_ref().unwrap();
                eid_opt = vref.get("event_id").or_else(|| vref.get("id")).and_then(Value::as_str);
                amount = vref
                    .get("refund_minor")
                    .or_else(|| vref.get("amount_minor"))
                    .and_then(Value::as_i64)
                    .map(|x| x as i128);
                ccy_opt = vref.get("currency").and_then(Value::as_str);
                scale = vref.get("scale").and_then(Value::as_u64).map(|x| x as u8);
            }
            let Some(eid) = eid_opt.filter(|s| !s.is_empty()) else {
                self.invalid_lines += 1;
                continue;
            };
            self.apply_incremental_refund(eid, amount, ccy_opt.unwrap_or(""), scale);
        }
        Ok(())
    }

    /// O(1) incremental `+1 refund` update against an already-joined ledger.
    pub fn apply_incremental_refund(
        &mut self,
        event_id: &str,
        refund_minor: Option<i128>,
        currency: &str,
        scale: Option<u8>,
    ) {
        self.refund_rows += 1;
        let Some(minor) = refund_minor else {
            self.missing_amount_count += 1;
            return;
        };
        let ccy_raw = currency.trim();
        if ccy_raw.is_empty() {
            self.missing_currency_count += 1;
            self.record_error(format!("refund {}: MISSING_CURRENCY", self.refund_rows));
            return;
        }
        let cid = match self.ccy.intern(ccy_raw, scale) {
            Ok(c) => c,
            Err(e) => {
                self.record_error(format!("refund {}: {e}", self.refund_rows));
                return;
            }
        };
        let _ = add_ccy_sum(&mut self.refund_sums, cid, minor);
        let mismatch_ccy = if let Some(slot) = self.usage_by_event.get_mut(event_id) {
            if slot.ccy_id != cid {
                Some(slot.ccy_id)
            } else {
                slot.refunded_total = slot.refunded_total.saturating_add(minor);
                None
            }
        } else {
            self.orphan_refund_lines += 1;
            None
        };
        if let Some(usage_cid) = mismatch_ccy {
            self.currency_mismatch_count += 1;
            let msg = format!(
                "refund event {event_id}: CURRENCY_MISMATCH usage={} vs refund={}",
                self.ccy.code_of(usage_cid),
                self.ccy.code_of(cid)
            );
            self.record_error(msg);
        }
    }

    pub fn summary_json(&mut self, elapsed_ms: f64) -> Value {
        self.overbilled_sums.clear();
        self.underbilled_sums.clear();
        let mut unbilled_usage_events: u64 = 0;
        for slot in self.usage_by_event.values() {
            if slot.bill_count == 0 {
                unbilled_usage_events += 1;
                continue;
            }
            if let Some(exp) = slot.expected_minor {
                let net_event = slot.billed_total.saturating_sub(slot.refunded_total);
                let diff = net_event.saturating_sub(exp);
                if diff > 0 {
                    let _ = add_ccy_sum(&mut self.overbilled_sums, slot.ccy_id, diff);
                } else if diff < 0 {
                    let _ = add_ccy_sum(&mut self.underbilled_sums, slot.ccy_id, -diff);
                }
            }
        }
        let n_ccy = self.ccy.codes.len();
        let mut net_sums = vec![0i128; n_ccy];
        for i in 0..n_ccy {
            let b = self.billed_sums.get(i).copied().unwrap_or(0);
            let ex = self.excess_sums.get(i).copied().unwrap_or(0);
            let rf = self.refund_sums.get(i).copied().unwrap_or(0);
            net_sums[i] = b.saturating_sub(ex).saturating_sub(rf);
        }
        let mut currencies: Vec<String> = self.ccy.codes.iter().map(|(c, _)| c.clone()).collect();
        currencies.sort();
        let total_rows = self.usage_rows + self.billing_rows + self.refund_rows;
        let has_hard_fail = !self.errors.is_empty()
            || self.invalid_lines > 0
            || self.missing_currency_count > 0
            || self.currency_mismatch_count > 0
            || self.duplicate_usage_events > 0;
        let has_gap = self.missing_amount_count > 0
            || self.pending_retry_count > 0
            || self.orphan_billing_lines > 0
            || self.orphan_refund_lines > 0
            || self.duplicate_billing_events > 0
            || unbilled_usage_events > 0;
        let status = if has_hard_fail {
            "FAIL"
        } else if has_gap {
            "PASS_WITH_GAP"
        } else {
            "PASS"
        };
        let mut all_errors = self.errors.clone();
        if self.duplicate_usage_events > 0 {
            let sample: Vec<&str> = self.duplicate_usage_ids.iter().map(String::as_str).collect();
            all_errors.push(format!(
                "DUPLICATE_USAGE_EVENT: {} duplicate usage rows for event_id(s) {:?}",
                self.duplicate_usage_events, sample
            ));
        }
        all_errors.sort();
        json!({
            "status": status,
            "usage_rows": self.usage_rows,
            "billing_rows": self.billing_rows,
            "refund_rows": self.refund_rows,
            "total_rows_joined": total_rows,
            "matched_events": self.matched_events,
            "duplicate_usage_events": self.duplicate_usage_events,
            "duplicate_usage_event_ids": self.duplicate_usage_ids.iter().collect::<Vec<_>>(),
            "unbilled_usage_events": unbilled_usage_events,
            "orphan_billing_lines": self.orphan_billing_lines,
            "orphan_refund_lines": self.orphan_refund_lines,
            "duplicate_billing_events": self.duplicate_billing_events,
            "currency_mismatch_count": self.currency_mismatch_count,
            "missing_currency_count": self.missing_currency_count,
            "missing_amount_count": self.missing_amount_count,
            "pending_retry_count": self.pending_retry_count,
            "invalid_lines": self.invalid_lines,
            "currencies": currencies,
            "expected_by_currency": self.ccy.totals_to_json(&self.expected_sums),
            "billed_by_currency": self.ccy.totals_to_json(&self.billed_sums),
            "confirmed_excess_by_currency": self.ccy.totals_to_json(&self.excess_sums),
            "refunded_by_currency": self.ccy.totals_to_json(&self.refund_sums),
            "net_billed_by_currency": self.ccy.totals_to_json(&net_sums),
            "overbilled_by_currency": self.ccy.totals_to_json(&self.overbilled_sums),
            "underbilled_by_currency": self.ccy.totals_to_json(&self.underbilled_sums),
            "errors": all_errors,
            "elapsed_ms": (elapsed_ms * 100.0).round() / 100.0,
            "rows_per_sec": if elapsed_ms > 0.0 { ((total_rows as f64) / (elapsed_ms / 1000.0)).round() } else { 0.0 },
        })
    }
}

/// Full exact row-by-row multi-currency join across usage, billing, and optional refunds NDJSON ledgers.
pub fn reconcile_join_ndjson_files(
    usage_path: &Path,
    billing_path: &Path,
    refunds_path: Option<&Path>,
) -> Result<Value, String> {
    let t0 = Instant::now();
    let mut rec = JoinReconciler::with_capacity(220_000);
    rec.ingest_usage_ndjson(usage_path)?;
    rec.ingest_billing_ndjson(billing_path)?;
    if let Some(rp) = refunds_path {
        rec.ingest_refunds_ndjson(rp)?;
    }
    let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
    Ok(rec.summary_json(elapsed_ms))
}

/// Complete `verovo run-close` reconciliation supporting both decimal `"amount"` strings
/// and integer `"amount_minor"` fields, optional `"payments"`, exact basis-point `"tax_rate"`,
/// and overlapping `"seat_rows"` window audits while failing closed on missing or mixed currencies.
pub fn run_close_summary(doc: &Value) -> Value {
    let mut parse_errors: Vec<String> = Vec::new();
    let mut charges: Vec<ChargeRow> = Vec::new();
    if let Some(arr) = doc.get("charges").and_then(Value::as_array) {
        for (i, r) in arr.iter().enumerate() {
            let id = r
                .get("id")
                .and_then(Value::as_str)
                .map(str::to_string)
                .unwrap_or_else(|| format!("r{i}"));
            let ccy = r
                .get("currency")
                .and_then(Value::as_str)
                .unwrap_or("")
                .trim()
                .to_string();
            let scale = r
                .get("scale")
                .and_then(Value::as_u64)
                .map(|s| s as u8)
                .unwrap_or_else(|| if ccy.is_empty() { 2 } else { currency_scale(&ccy) });
            let amount_minor = if let Some(m) = r.get("amount_minor").and_then(Value::as_i64) {
                Some(m as i128)
            } else if let Some(raw_dec) = r.get("amount").and_then(Value::as_str) {
                if raw_dec.trim().is_empty() {
                    None
                } else {
                    match parse_decimal_minor(raw_dec, scale) {
                        Ok(m) => Some(m),
                        Err(e) => {
                            parse_errors.push(format!("{id}: {e}"));
                            None
                        }
                    }
                }
            } else if let Some(num) = r.get("amount").and_then(Value::as_f64) {
                match parse_decimal_minor(&format!("{num}"), scale) {
                    Ok(m) => Some(m),
                    Err(e) => {
                        parse_errors.push(format!("{id}: {e}"));
                        None
                    }
                }
            } else {
                None
            };
            charges.push(ChargeRow {
                id,
                amount_minor,
                currency: ccy,
                scale,
                description: r.get("description").and_then(Value::as_str).unwrap_or("").into(),
                provider_error: r.get("provider_error").and_then(Value::as_bool),
                legitimate_retry: r.get("legitimate_retry").and_then(Value::as_bool),
            });
        }
    }

    let mut payments: Vec<Money> = Vec::new();
    if let Some(arr) = doc.get("payments").and_then(Value::as_array) {
        for (i, p) in arr.iter().enumerate() {
            let ccy = p
                .get("currency")
                .and_then(Value::as_str)
                .unwrap_or("")
                .trim();
            let scale = p
                .get("scale")
                .and_then(Value::as_u64)
                .map(|s| s as u8)
                .unwrap_or_else(|| if ccy.is_empty() { 2 } else { currency_scale(ccy) });
            let minor_opt = if let Some(m) = p.get("amount_minor").and_then(Value::as_i64) {
                Some(m as i128)
            } else if let Some(raw_dec) = p.get("amount").and_then(Value::as_str) {
                match parse_decimal_minor(raw_dec, scale) {
                    Ok(m) => Some(m),
                    Err(e) => {
                        parse_errors.push(format!("payment[{i}]: {e}"));
                        None
                    }
                }
            } else {
                None
            };
            if let Some(m) = minor_opt {
                payments.push(Money::new(m, ccy, scale));
            }
        }
    }

    if !parse_errors.is_empty() {
        return json!({
            "status": "FAIL",
            "error": "PARSE_OR_SCALE_ERROR",
            "errors": parse_errors,
        });
    }

    let mut base = reconcile_charges(&charges, &payments);
    if base["status"] == "FAIL" {
        return base;
    }

    // Optional seat overlap audit (`seat_rows`: `[{seat_id, start, end}]`).
    let mut seat_overlaps: Vec<Value> = Vec::new();
    if let Some(seats) = doc.get("seat_rows").and_then(Value::as_array) {
        for i in 0..seats.len() {
            for j in (i + 1)..seats.len() {
                let a = &seats[i];
                let b = &seats[j];
                let sid_a = a.get("seat_id").and_then(Value::as_str).unwrap_or("");
                let sid_b = b.get("seat_id").and_then(Value::as_str).unwrap_or("");
                if !sid_a.is_empty() && sid_a == sid_b {
                    let a0 = a.get("start").and_then(Value::as_str).unwrap_or("");
                    let a1 = a.get("end").and_then(Value::as_str).unwrap_or("");
                    let b0 = b.get("start").and_then(Value::as_str).unwrap_or("");
                    let b1 = b.get("end").and_then(Value::as_str).unwrap_or("");
                    if !a0.is_empty() && !a1.is_empty() && !b0.is_empty() && !b1.is_empty() && a0 < b1 && b0 < a1 {
                        seat_overlaps.push(json!({
                            "seat_id": sid_a,
                            "window_a": [a0, a1],
                            "window_b": [b0, b1],
                        }));
                    }
                }
            }
        }
    }

    // Optional tax_rate (e.g. "0.08" -> 800 bps) computed in exact integer arithmetic (half-up).
    let tax_bps: i128 = doc
        .get("tax_rate")
        .and_then(|v| {
            v.as_str()
                .and_then(|s| parse_decimal_minor(s, 4).ok())
                .or_else(|| v.as_f64().map(|f| (f * 10_000.0).round() as i128))
        })
        .unwrap_or(0);

    let ccy = base["currency"].as_str().unwrap_or("").to_string();
    let scale = if ccy.is_empty() { 2 } else { currency_scale(&ccy) };
    let read_money_minor = |v: &Value| -> i128 {
        v.get("minor")
            .and_then(|m| {
                m.as_str()
                    .and_then(|s| s.parse::<i128>().ok())
                    .or_else(|| m.as_i64().map(|n| n as i128))
            })
            .unwrap_or(0)
    };
    let adj_minor = read_money_minor(&base["adjusted"]);
    let paid_minor = read_money_minor(&base["paid"]);
    let tax_minor = (adj_minor * tax_bps + 5_000) / 10_000;
    let total_with_tax = Money::new(adj_minor + tax_minor, &ccy, scale);
    let tax_money = Money::new(tax_minor, &ccy, scale);
    let balance_with_tax = Money::new((adj_minor + tax_minor) - paid_minor, &ccy, scale);

    if let Some(obj) = base.as_object_mut() {
        obj.insert("tax".to_string(), tax_money.to_json());
        obj.insert("total_with_tax".to_string(), total_with_tax.to_json());
        if tax_bps > 0 {
            obj.insert("balance_due".to_string(), balance_with_tax.to_json());
        }
        obj.insert("seat_overlap_conflicts".to_string(), json!(seat_overlaps));
        if !seat_overlaps.is_empty() && obj.get("status").and_then(Value::as_str) == Some("PASS") {
            obj.insert("status".to_string(), json!("PASS_WITH_GAP"));
        }
    }
    base
}
