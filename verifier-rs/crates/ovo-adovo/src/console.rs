//! Adovo explicit FX consolidation (`ADV-C09`), Ed25519-gated controlled rebalance (`ADV-C12`),
//! and pure-Rust local interactive experience console (`adovo serve`).
use ovo_engine::{
    currency_scale, utc_now_iso8601, AuthAndIdempotencyGate, AuthorizationReceipt,
    AuthorizationRequest, Money, MultiCurrencyTotals, TrustStore,
};
use serde_json::{json, Value};
use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::Path;

/// ADV-C09: Multi-market FX consolidation requiring explicit `target_currency`, `as_of`,
/// `source`, and per-currency fixed-point `rates_micro` (or decimal `rates`), while
/// permanently preserving original-currency groupings.
pub fn consolidate_fx_explicit(doc: &Value) -> Value {
    let target = doc
        .get("target_currency")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_ascii_uppercase();
    let as_of = doc.get("as_of").and_then(Value::as_str).unwrap_or("").trim();
    let source = doc.get("source").and_then(Value::as_str).unwrap_or("").trim();
    let Some(rates_obj) = doc.get("rates").and_then(Value::as_object) else {
        return json!({
            "status": "FAIL",
            "reason": "MISSING_EXPLICIT_FX_TABLE",
        });
    };
    if target.is_empty() || as_of.is_empty() || source.is_empty() {
        return json!({
            "status": "FAIL",
            "reason": "MISSING_EXPLICIT_FX_METADATA",
            "message": "target_currency, as_of timestamp, and FX rate source are all required",
        });
    }

    let mut orig_totals = MultiCurrencyTotals::default();
    let target_scale = currency_scale(&target);
    let mut converted_minor_sum: i128 = 0;
    let mut errors: Vec<String> = Vec::new();

    if let Some(rows) = doc.get("entries").and_then(Value::as_array) {
        for (idx, r) in rows.iter().enumerate() {
            let ccy = r
                .get("currency")
                .and_then(Value::as_str)
                .unwrap_or("")
                .trim()
                .to_ascii_uppercase();
            if ccy.is_empty() {
                errors.push(format!("entries[{idx}]: MISSING_CURRENCY"));
                continue;
            }
            let Some(minor) = r.get("amount_minor").and_then(Value::as_i64) else {
                errors.push(format!("entries[{idx}]: MISSING_AMOUNT"));
                continue;
            };
            let sc = currency_scale(&ccy);
            let m = Money::new(minor as i128, &ccy, sc);
            let _ = orig_totals.add(&m);

            if ccy == target {
                converted_minor_sum += minor as i128;
            } else {
                let Some(rate_val) = rates_obj.get(&ccy).and_then(Value::as_f64).filter(|&x| x > 0.0) else {
                    errors.push(format!("entries[{idx}]: missing explicit FX rate for {ccy}->{target}"));
                    continue;
                };
                // Convert major units via integer micro-rate (10^6) to avoid float accumulation drift
                let rate_micro = (rate_val * 1_000_000.0).round() as i128;
                let src_factor = 10_i128.pow(sc as u32);
                let dst_factor = 10_i128.pow(target_scale as u32);
                let dst_minor = ((minor as i128) * rate_micro * dst_factor + (src_factor * 500_000))
                    / (src_factor * 1_000_000);
                converted_minor_sum += dst_minor;
            }
        }
    }

    if !errors.is_empty() {
        return json!({
            "status": "FAIL",
            "reason": "FX_CONSOLIDATION_ERROR",
            "errors": errors,
            "original_by_currency": orig_totals.to_json(),
        });
    }

    json!({
        "schema": "adovo.fx-consolidation/1",
        "status": "PASS",
        "target_currency": target,
        "as_of": as_of,
        "source": source,
        "original_by_currency": orig_totals.to_json(),
        "consolidated_equivalent": Money::new(converted_minor_sum, &target, target_scale).to_json(),
    })
}

/// ADV-C12: Controlled write & budget rebalance gate requiring PDP stock alignment AND
/// cryptographic Ed25519 mandate authorization.
pub fn execute_controlled_rebalance(
    plan_doc: &Value,
    trust_store_opt: Option<&TrustStore>,
    now_iso: &str,
) -> Value {
    let in_stock = plan_doc.get("pdp_in_stock").and_then(Value::as_bool).unwrap_or(false);
    let verified_net_roas = plan_doc.get("verified_net_roas").and_then(Value::as_f64).unwrap_or(0.0);
    if !in_stock {
        return json!({
            "schema": "adovo.rebalance-plan/1",
            "status": "BLOCKED",
            "reason": "PDP_OUT_OF_STOCK",
            "write_executed": false,
        });
    }
    if verified_net_roas <= 0.0 {
        return json!({
            "schema": "adovo.rebalance-plan/1",
            "status": "BLOCKED",
            "reason": "UNVERIFIED_NET_ROAS",
            "write_executed": false,
        });
    }
    let Some(ts) = trust_store_opt else {
        return json!({
            "schema": "adovo.rebalance-plan/1",
            "status": "BLOCKED",
            "reason": "MISSING_TRUST_STORE",
            "write_executed": false,
        });
    };
    let req_d = &plan_doc["request"];
    let rcp_d = &plan_doc["receipt"];
    let req = AuthorizationRequest {
        action: req_d.get("action").and_then(Value::as_str).unwrap_or("rebalance_budget").into(),
        target: req_d.get("target").and_then(Value::as_str).unwrap_or("").into(),
        amount_minor: req_d.get("amount_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
        currency: req_d.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
        expires_at: req_d.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
        payload_digest: req_d.get("payload_digest").and_then(Value::as_str).unwrap_or("").into(),
        nonce: req_d.get("nonce").and_then(Value::as_str).unwrap_or("").into(),
    };
    let rcp = AuthorizationReceipt {
        receipt_id: rcp_d.get("receipt_id").and_then(Value::as_str).unwrap_or("").into(),
        intent_digest: rcp_d.get("intent_digest").and_then(Value::as_str).unwrap_or("").into(),
        issuer_role: rcp_d.get("issuer_role").and_then(Value::as_str).unwrap_or("").into(),
        issuer_verified: false,
        synthetic_test: rcp_d.get("synthetic_test").and_then(Value::as_bool).unwrap_or(false),
        self_signed: rcp_d.get("self_signed").and_then(Value::as_bool).unwrap_or(false),
        expires_at: rcp_d.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
        issuer_key_id: rcp_d.get("issuer_key_id").and_then(Value::as_str).unwrap_or("").into(),
        signature_hex: rcp_d.get("signature_hex").and_then(Value::as_str).unwrap_or("").into(),
    };
    let gate = AuthAndIdempotencyGate::from_json(&json!({}));
    match gate.verify_write_with_trust_store(&req, &rcp, ts, now_iso, true) {
        Ok(()) => json!({
            "schema": "adovo.rebalance-plan/1",
            "status": "AUTHORIZED_READY",
            "verified_by": "ed25519_trust_store",
            "target": req.target,
            "amount": Money::new(req.amount_minor, &req.currency, currency_scale(&req.currency)).to_json(),
            "write_executed": false,
            "note": "Local dry-run authorization passed; external live ad-platform API write requires live credentials.",
        }),
        Err(reasons) => json!({
            "schema": "adovo.rebalance-plan/1",
            "status": "BLOCKED",
            "reason": "UNAUTHORIZED_MANDATE",
            "errors": reasons,
            "write_executed": false,
        }),
    }
}

/// Pure-Rust HTTP local interactive console (`adovo serve`).
pub fn serve_local_console(port: u16, workspace_dir: &Path, once: bool) -> Result<Value, String> {
    let listener = TcpListener::bind(("127.0.0.1", port))
        .map_err(|e| format!("bind 127.0.0.1:{port}: {e}"))?;
    let bound_addr = listener.local_addr().map_err(|e| e.to_string())?;
    let status_payload = json!({
        "schema": "adovo.workspace-status/1",
        "engine": "rust-native",
        "version": ovo_verify_core::VERSION,
        "bound_addr": bound_addr.to_string(),
        "workspace": workspace_dir.display().to_string(),
        "served_at": utc_now_iso8601(),
    });
    if !once {
        eprintln!("Adovo pure-Rust console listening on http://{bound_addr}");
    }
    let mut requests_served: u64 = 0;
    for stream in listener.incoming() {
        let Ok(mut stream) = stream else {
            break;
        };
        let mut req_buf = [0u8; 2048];
        let n = stream.read(&mut req_buf).unwrap_or(0);
        let req_line = String::from_utf8_lossy(&req_buf[..n]);
        let is_api = req_line.starts_with("GET /api/");
        let (ctype, body) = if is_api {
            (
                "application/json; charset=utf-8",
                serde_json::to_string_pretty(&status_payload).unwrap(),
            )
        } else {
            (
                "text/html; charset=utf-8",
                format!(
                    "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>Adovo PACE Console (Rust Native)</title><style>body{{background:#0b0d12;color:#f3f4f6;font:15px/1.6 -apple-system,sans-serif;max-width:880px;margin:40px auto;padding:0 24px}}.card{{background:#141824;border:1px solid #252b3b;border-radius:12px;padding:20px;margin-top:16px}}code{{color:#6ee7b7}}</style></head><body><h1>Adovo PACE 确定性买量与独立站核验台</h1><div class=\"card\"><p>运行时：<code>rust-native v{}</code> · 地址：<code>{}</code></p><p>工作区：<code>{}</code></p><p>API 状态端点：<a style=\"color:#93c5fd\" href=\"/api/status\">/api/status</a></p></div></body></html>",
                    ovo_verify_core::VERSION,
                    bound_addr,
                    workspace_dir.display()
                ),
            )
        };
        let resp = format!(
            "HTTP/1.1 200 OK\r\nContent-Type: {ctype}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        );
        let _ = stream.write_all(resp.as_bytes());
        let _ = stream.flush();
        requests_served += 1;
        if once {
            break;
        }
    }
    Ok(json!({
        "status": "PASS",
        "bound_addr": bound_addr.to_string(),
        "requests_served": requests_served,
    }))
}
