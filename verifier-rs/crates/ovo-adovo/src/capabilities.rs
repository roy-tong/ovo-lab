//! Pure-Rust implementations for Adovo registered capabilities:
//! - ADV-C04: Askovo canonical `product-reasoning.json` pain-node projection
//! - ADV-C06: PDP inventory / price / promise alignment gate
//! - ADV-C07: Creative DNA anti-folding diversity gate
//! - ADV-C10: Geo-Holdout incrementality analyzer (exact minor units)
//! - ADV-C11: `ovo.proof/1`-compatible verification proof pack builder
use ovo_engine::Money;
use ovo_verify_core::{canonical_json, sha256_prefixed};
use serde_json::{json, Value};
use std::collections::BTreeSet;

/// ADV-C04: Read-only projection of Askovo `04-findings/product-reasoning.json`
/// pain/need nodes into ad angles. Never invents angles without an upstream node ID.
pub fn project_askovo_angles(reasoning_doc: &Value) -> Value {
    let nodes = reasoning_doc
        .get("nodes")
        .or_else(|| reasoning_doc.get("chain"))
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let mut angles = Vec::new();
    let mut rejected = Vec::new();
    let mut scene_ctx = String::new();
    let mut user_ctx = String::new();

    for n in &nodes {
        let kind = n
            .get("node")
            .or_else(|| n.get("kind"))
            .and_then(Value::as_str)
            .unwrap_or("");
        let stmt = n.get("statement").and_then(Value::as_str).unwrap_or("").trim();
        let id = n
            .get("id")
            .or_else(|| n.get("node_id"))
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim();
        match kind {
            "scene" if !stmt.is_empty() => scene_ctx = stmt.to_string(),
            "user" if !stmt.is_empty() => user_ctx = stmt.to_string(),
            "pain" | "need" => {
                if id.is_empty() || stmt.is_empty() {
                    rejected.push(json!({"kind": kind, "reason": "missing_source_node_id_or_statement"}));
                    continue;
                }
                let refs: Vec<String> = n
                    .get("evidence_refs")
                    .and_then(Value::as_array)
                    .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                    .unwrap_or_default();
                angles.push(json!({
                    "angle_id": format!("ang:{id}"),
                    "source_node_id": id,
                    "source_kind": kind,
                    "hook_claim": stmt,
                    "scene": scene_ctx,
                    "audience": user_ctx,
                    "evidence_refs": refs,
                    "provenance": "askovo_canonical_projection",
                    "local_truth_copy": false,
                }));
            }
            _ => {}
        }
    }
    json!({
        "schema": "adovo.angle-projection/1",
        "status": if !angles.is_empty() && rejected.is_empty() { "PASS" } else if angles.is_empty() { "FAIL" } else { "PASS_WITH_GAP" },
        "angle_count": angles.len(),
        "rejected_count": rejected.len(),
        "angles": angles,
        "rejected": rejected,
    })
}

/// ADV-C06: PDP inventory, price, and promise alignment gate before ad spend.
pub fn check_pdp_gate(pdp: &Value, ad_claims: &Value, max_price_drift_bps: i128) -> Value {
    let mut blocks: Vec<Value> = Vec::new();
    let in_stock = pdp.get("in_stock").and_then(Value::as_bool).unwrap_or(false);
    let qty = pdp.get("stock_qty").and_then(Value::as_i64).unwrap_or(0);
    let pdp_price = pdp.get("price_minor").and_then(Value::as_i64).unwrap_or(0) as i128;
    let pdp_ccy = pdp.get("currency").and_then(Value::as_str).unwrap_or("USD");
    let ad_price = ad_claims.get("price_minor").and_then(Value::as_i64).map(|v| v as i128);
    let ad_ccy = ad_claims.get("currency").and_then(Value::as_str).unwrap_or(pdp_ccy);

    if !in_stock || qty <= 0 {
        blocks.push(json!({"code": "OUT_OF_STOCK", "detail": format!("in_stock={in_stock}, stock_qty={qty}")}));
    }
    if !ad_ccy.eq_ignore_ascii_case(pdp_ccy) {
        blocks.push(json!({"code": "CURRENCY_MISMATCH", "detail": format!("ad={ad_ccy} vs pdp={pdp_ccy}")}));
    } else if let Some(ap) = ad_price {
        if pdp_price > 0 {
            let drift_bps = ((ap - pdp_price).abs() * 10_000) / pdp_price;
            if drift_bps > max_price_drift_bps {
                blocks.push(json!({
                    "code": "PRICE_DRIFT_EXCEEDED",
                    "detail": format!("ad={ap} vs pdp={pdp_price} ({drift_bps} bps > {max_price_drift_bps} bps)")
                }));
            }
        }
    }
    let ad_promises: Vec<String> = ad_claims
        .get("promises")
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(Value::as_str).map(|s| s.trim().to_lowercase()).collect())
        .unwrap_or_default();
    let pdp_text = pdp.get("page_promises").and_then(Value::as_array).map(|a| {
        a.iter()
            .filter_map(Value::as_str)
            .map(|s| s.trim().to_lowercase())
            .collect::<BTreeSet<_>>()
    }).unwrap_or_default();
    for p in ad_promises {
        if !p.is_empty() && !pdp_text.contains(&p) {
            blocks.push(json!({"code": "UNBACKED_PROMISE", "detail": p}));
        }
    }
    if pdp.get("checked_at").and_then(Value::as_str).map_or(true, |s| s.trim().is_empty()) {
        blocks.push(json!({"code": "MISSING_CHECK_TIMESTAMP", "detail": "PDP snapshot lacks checked_at"}));
    }

    let ok = blocks.is_empty();
    json!({
        "status": if ok { "PASS" } else { "FAIL" },
        "allow_spend": ok,
        "blocks": blocks,
        "pdp_price": Money::new(pdp_price, pdp_ccy, 2).to_json(),
    })
}

fn dna_tokens(c: &Value) -> BTreeSet<String> {
    let mut toks = BTreeSet::new();
    for key in ["hook", "angle", "format", "visual_cue", "cta"] {
        if let Some(s) = c.get(key).and_then(Value::as_str) {
            for w in s.to_lowercase().split(|ch: char| !ch.is_alphanumeric()) {
                if !w.is_empty() {
                    toks.insert(format!("{key}:{w}"));
                }
            }
            // CJK character bigrams
            let cjk: Vec<char> = s.chars().filter(|ch| (*ch as u32) >= 0x4E00 && (*ch as u32) <= 0x9FFF).collect();
            for win in cjk.windows(2) {
                toks.insert(format!("{key}:{}{}", win[0], win[1]));
            }
        }
    }
    toks
}

/// ADV-C07: Creative DNA anti-folding diversity gate.
/// Flags pairs whose Jaccard token similarity >= `max_similarity` (default 0.65).
pub fn check_creative_dna_diversity(creatives: &[Value], max_similarity: f64) -> Value {
    let tokenized: Vec<(String, BTreeSet<String>)> = creatives
        .iter()
        .enumerate()
        .map(|(i, c)| {
            let id = c.get("id").and_then(Value::as_str).unwrap_or(&format!("cr_{i}")).to_string();
            (id, dna_tokens(c))
        })
        .collect();
    let mut folded_pairs = Vec::new();
    let mut max_seen = 0.0_f64;

    for i in 0..tokenized.len() {
        for j in (i + 1)..tokenized.len() {
            let (ref id_a, ref ta) = tokenized[i];
            let (ref id_b, ref tb) = tokenized[j];
            if ta.is_empty() && tb.is_empty() {
                continue;
            }
            let inter = ta.intersection(tb).count() as f64;
            let union = ta.union(tb).count() as f64;
            let sim = inter / union.max(1.0);
            if sim > max_seen {
                max_seen = sim;
            }
            if sim >= max_similarity {
                folded_pairs.push(json!({
                    "a": id_a,
                    "b": id_b,
                    "jaccard_similarity": (sim * 1000.0).round() / 1000.0,
                }));
            }
        }
    }
    let ok = folded_pairs.is_empty();
    json!({
        "status": if ok { "PASS" } else { "FAIL" },
        "creative_count": creatives.len(),
        "max_similarity_seen": (max_seen * 1000.0).round() / 1000.0,
        "threshold": max_similarity,
        "folded_pairs": folded_pairs,
    })
}

/// ADV-C10: Geo-Holdout incrementality analyzer in exact minor units.
/// Rejects mixed currencies and refuses to treat missing/null revenue or spend as zero.
pub fn evaluate_geo_holdout(cells: &[Value], currency: &str) -> Value {
    let mut treat_spend: i128 = 0;
    let mut treat_rev: i128 = 0;
    let mut ctrl_rev: i128 = 0;
    let mut treat_n: u64 = 0;
    let mut ctrl_n: u64 = 0;
    let mut treat_pop: u64 = 0;
    let mut ctrl_pop: u64 = 0;
    let mut seen_currencies: BTreeSet<String> = BTreeSet::new();
    let mut missing_fields: Vec<String> = Vec::new();

    for (idx, c) in cells.iter().enumerate() {
        let group = c.get("group").and_then(Value::as_str).unwrap_or("");
        let is_treat = group.eq_ignore_ascii_case("treatment");
        let is_ctrl = group.eq_ignore_ascii_case("holdout") || group.eq_ignore_ascii_case("control");
        if !is_treat && !is_ctrl {
            continue;
        }
        let cell_ccy = c
            .get("currency")
            .and_then(Value::as_str)
            .map(|s| s.trim().to_ascii_uppercase())
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| currency.trim().to_ascii_uppercase());
        if cell_ccy.is_empty() {
            missing_fields.push(format!("cell[{idx}].currency"));
        } else {
            seen_currencies.insert(cell_ccy);
        }

        let Some(rev) = c.get("net_revenue_minor").and_then(Value::as_i64) else {
            missing_fields.push(format!("cell[{idx}].net_revenue_minor"));
            continue;
        };
        let Some(pop) = c.get("population").and_then(Value::as_u64).filter(|&p| p > 0) else {
            missing_fields.push(format!("cell[{idx}].population"));
            continue;
        };

        if is_treat {
            let Some(spend) = c.get("spend_minor").and_then(Value::as_i64) else {
                missing_fields.push(format!("cell[{idx}].spend_minor"));
                continue;
            };
            treat_n += 1;
            treat_spend += spend as i128;
            treat_rev += rev as i128;
            treat_pop += pop;
        } else {
            ctrl_n += 1;
            ctrl_rev += rev as i128;
            ctrl_pop += pop;
        }
    }

    if seen_currencies.len() > 1 {
        return json!({
            "verdict": "FAIL",
            "reason": "MIXED_CURRENCIES",
            "currencies": seen_currencies.into_iter().collect::<Vec<_>>(),
        });
    }
    if seen_currencies.is_empty() {
        return json!({
            "verdict": "FAIL",
            "reason": "MISSING_CURRENCY",
            "message": "explicit ISO-4217 currency is required; never defaults to USD",
        });
    }
    if !missing_fields.is_empty() {
        return json!({
            "verdict": "FAIL",
            "reason": "MISSING_REQUIRED_CELL_FIELDS",
            "missing_fields": missing_fields,
        });
    }

    let eff_ccy = seen_currencies
        .into_iter()
        .next()
        .unwrap_or_else(|| currency.trim().to_ascii_uppercase());
    if eff_ccy.is_empty() {
        return json!({
            "verdict": "FAIL",
            "reason": "MISSING_CURRENCY",
            "message": "explicit ISO-4217 currency is required; never defaults to USD",
        });
    }
    let scale = ovo_engine::currency_scale(&eff_ccy);

    if treat_n == 0 || ctrl_n == 0 || treat_pop == 0 || ctrl_pop == 0 {
        return json!({
            "verdict": "UNPROVEN",
            "reason": "MISSING_TREATMENT_OR_HOLDOUT_GROUP",
            "treatment_cells": treat_n,
            "holdout_cells": ctrl_n,
        });
    }
    let expected_baseline_minor = (ctrl_rev * (treat_pop as i128)) / (ctrl_pop as i128);
    let lift_minor = treat_rev - expected_baseline_minor;
    let iroas = if treat_spend > 0 {
        Some(((lift_minor as f64 / treat_spend as f64) * 1000.0).round() / 1000.0)
    } else {
        None
    };
    let verdict = if treat_n < 2 || ctrl_n < 2 {
        "UNPROVEN"
    } else if lift_minor > 0 {
        "PASS"
    } else {
        "FAIL"
    };
    json!({
        "verdict": verdict,
        "currency": eff_ccy,
        "scale": scale,
        "treatment_cells": treat_n,
        "holdout_cells": ctrl_n,
        "treatment_spend": Money::new(treat_spend, &eff_ccy, scale).to_json(),
        "treatment_net_revenue": Money::new(treat_rev, &eff_ccy, scale).to_json(),
        "expected_baseline_revenue": Money::new(expected_baseline_minor, &eff_ccy, scale).to_json(),
        "incremental_lift": Money::new(lift_minor, &eff_ccy, scale).to_json(),
        "incremental_roas": iroas,
    })
}

/// ADV-C11: Export a schema-valid `ovo.proof/1` verification proof pack
/// conforming to `contracts/proof.schema.json` (passes `ovo verify delivery`).
pub fn export_proof_pack(task_id: &str, audit_result: &Value, checks: &[Value]) -> Value {
    let audit_digest = sha256_prefixed(canonical_json(audit_result).as_bytes());
    let checks_digest = sha256_prefixed(canonical_json(&Value::Array(checks.to_vec())).as_bytes());
    let short = &audit_digest[7..19];
    let tid = if task_id.trim().is_empty() { "adovo-task" } else { task_id.trim() };
    let generated_at = ovo_engine::utc_now_iso8601();

    let bundle = json!({
        "schema": "ovo.proof/1",
        "proof_id": format!("prf-{tid}-{short}"),
        "contract_id": format!("cnt-{tid}"),
        "product": "adovo",
        "task_id": tid,
        "proof_level": "P2",
        "generated_at": generated_at,
        "environment": {
            "engine": "rust-native",
            "version": ovo_verify_core::VERSION,
            "write_executed": false,
            "external_l3_verified": false,
        },
        "artifacts": [
            {
                "artifact_id": "audit-summary",
                "path": "audit.json",
                "sha256": audit_digest,
                "classification": "public-redacted",
            },
            {
                "artifact_id": "checks-report",
                "path": "checks.json",
                "sha256": checks_digest,
                "classification": "public-redacted",
            }
        ],
        "replay": {
            "manifest": "replay-manifest.json",
            "status": "UNAVAILABLE",
            "missing": ["live_platform_billing_period_l3"],
        },
        "limitations": [
            "Local deterministic audit pack only; external customer billing period L3 verification remains pending."
        ],
        "audit_digest": audit_digest,
        "checks_digest": checks_digest,
        "checks_count": checks.len(),
        "write_executed": false,
        "external_l3_verified": false,
    });
    let bundle_digest = sha256_prefixed(canonical_json(&bundle).as_bytes());
    let mut out = bundle;
    out.as_object_mut().unwrap().insert("bundle_digest".into(), json!(bundle_digest));
    out
}

/// Write a complete self-verifying `ovo.proof/1` bundle directory containing
/// `audit.json`, `checks.json`, and `proof.json` whose SHA-256 digests match
/// the exact bytes on disk (passes strict `ovo verify delivery`).
pub fn export_proof_bundle_dir(
    out_dir: &std::path::Path,
    task_id: &str,
    audit_result: &Value,
    checks: &[Value],
) -> Result<Value, String> {
    std::fs::create_dir_all(out_dir).map_err(|e| format!("mkdir {}: {e}", out_dir.display()))?;
    let audit_bytes = canonical_json(audit_result).into_bytes();
    let checks_bytes = canonical_json(&Value::Array(checks.to_vec())).into_bytes();
    std::fs::write(out_dir.join("audit.json"), &audit_bytes)
        .map_err(|e| format!("write audit.json: {e}"))?;
    std::fs::write(out_dir.join("checks.json"), &checks_bytes)
        .map_err(|e| format!("write checks.json: {e}"))?;
    let proof = export_proof_pack(task_id, audit_result, checks);
    std::fs::write(
        out_dir.join("proof.json"),
        serde_json::to_string_pretty(&proof).unwrap(),
    )
    .map_err(|e| format!("write proof.json: {e}"))?;
    Ok(proof)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn adovo_capabilities_cover_projection_pdp_dna_geo_and_proof() {
        let reasoning = json!({
            "nodes": [
                {"id": "s1", "node": "scene", "statement": "Cross-border Shopify launch"},
                {"id": "u1", "node": "user", "statement": "DTC founder"},
                {"id": "p1", "node": "pain", "statement": "Platform ROAS over-reports net cash", "evidence_refs": ["src:1"]},
                {"node": "pain", "statement": "No source node id should be rejected"}
            ]
        });
        let proj = project_askovo_angles(&reasoning);
        assert_eq!(proj["angle_count"], 1);
        assert_eq!(proj["rejected_count"], 1);

        let pdp_bad = check_pdp_gate(
            &json!({"in_stock": false, "stock_qty": 0, "price_minor": 9900, "currency": "USD", "page_promises": ["30-day return"], "checked_at": "2026-12-26T00:00:00Z"}),
            &json!({"price_minor": 4900, "currency": "USD", "promises": ["free gift"]}),
            500,
        );
        assert_eq!(pdp_bad["status"], "FAIL");
        assert_eq!(pdp_bad["allow_spend"], false);

        let dna = check_creative_dna_diversity(
            &[
                json!({"id": "c1", "hook": "Stop wasting ad spend", "angle": "roas", "format": "ugc"}),
                json!({"id": "c2", "hook": "Stop wasting ad spend", "angle": "roas", "format": "ugc"}),
                json!({"id": "c3", "hook": "Refund audit walkthrough", "angle": "net_cash", "format": "demo"}),
            ],
            0.65,
        );
        assert_eq!(dna["status"], "FAIL");
        assert_eq!(dna["folded_pairs"].as_array().unwrap().len(), 1);

        let geo = evaluate_geo_holdout(
            &[
                json!({"group": "treatment", "population": 1000, "spend_minor": 10000, "net_revenue_minor": 45000}),
                json!({"group": "treatment", "population": 1000, "spend_minor": 10000, "net_revenue_minor": 40000}),
                json!({"group": "holdout", "population": 1000, "spend_minor": 0, "net_revenue_minor": 20000}),
                json!({"group": "holdout", "population": 1000, "spend_minor": 0, "net_revenue_minor": 25000}),
            ],
            "USD",
        );
        assert_eq!(geo["verdict"], "PASS");
        assert_eq!(geo["incremental_lift"]["minor"], "40000");

        let pack = export_proof_pack("task-adv-1", &geo, &[proj, dna]);
        assert_eq!(pack["schema"], "ovo.proof/1");
        assert!(pack["bundle_digest"].as_str().unwrap().starts_with("sha256:"));
    }
}
