//! Verovo unified external `ovo.proof/1` Proof Bundle & delivery verifier,
//! zero-pay-to-play tool/model route benchmark (`route-bench`), and fraud-decoupled
//! AI content value measurement (`content-audit`).
use crate::currency_scale;
use ovo_engine::{check_delivery, utc_now_iso8601, GateOptions, Money};
use ovo_verify_core::{proof, source::FsSource};
use serde_json::{json, Value};
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};

/// Unified external `ovo.proof/1` Proof Bundle verification entrypoint hosted by Verovo.
/// Automatically detects and verifies both:
/// - Full Prove Anything `ovo.proof-validation/1` archives (`bundle.json` + `contract.json` + `trace.jsonl` + `replay-manifest.json` + `proof.json`)
/// - Product `export-proof` delivery proof directories (`proof.json` + SHA-256-bound artifact files checked against `ovo.proof/1` schema & disk digests).
pub fn verify_proof_bundle_path(bundle_path: &Path) -> Value {
    let dir = if bundle_path.is_file() {
        bundle_path.parent().unwrap_or(bundle_path)
    } else {
        bundle_path
    };
    if dir.join("bundle.json").is_file() || dir.join("replay-manifest.json").is_file() {
        let source = FsSource::new(dir.to_path_buf());
        let res = proof::validate_proof_bundle(&source);
        let mut out = res.value.clone();
        if let Some(obj) = out.as_object_mut() {
            obj.insert("verifier".into(), json!("verovo.proof-verifier/1"));
            obj.insert("mode".into(), json!("full_prove_anything_archive"));
            obj.insert("bundle_path".into(), json!(bundle_path.display().to_string()));
        }
        return out;
    }
    let mut res = verify_delivery_bundle_dir(
        dir,
        &["proof.json".to_string()],
        None,
        "",
        true,
    );
    if let Some(obj) = res.as_object_mut() {
        let status = obj
            .get("verdict")
            .and_then(Value::as_str)
            .unwrap_or("FAIL")
            .to_string();
        obj.insert("status".into(), json!(status));
        obj.insert("verifier".into(), json!("verovo.proof-verifier/1"));
        obj.insert("mode".into(), json!("product_proof_delivery_dir"));
        obj.insert("bundle_path".into(), json!(bundle_path.display().to_string()));
    }
    res
}

/// Unified external delivery directory gate hosted by Verovo (checks all 881 registered schemas,
/// required files, Proof Bundle integrity, and placeholder hygiene).
pub fn verify_delivery_bundle_dir(
    delivery_dir: &Path,
    required_files: &[String],
    contracts_dir: Option<&Path>,
    expected_task_id: &str,
    live_mode: bool,
) -> Value {
    let opts = GateOptions {
        required_files: required_files.to_vec(),
        contracts_dir: contracts_dir
            .map(Path::to_path_buf)
            .unwrap_or_else(PathBuf::new),
        expected_task_id: expected_task_id.to_string(),
        expected_action_id: String::new(),
        live_mode,
        now_iso: utc_now_iso8601(),
    };
    check_delivery(delivery_dir, &opts)
}

/// Zero-pay-to-play tool/model route benchmark (`verovo route-bench`):
/// Ranks candidate tool/model routes strictly by verified outcome acceptance and exact `i128`
/// minor-unit CPAO (`total_cost_minor / accepted_outcomes`). Rejects mixed or blank currencies
/// and marks zero-outcome routes `UNPROVEN` instead of fabricating rankings.
pub fn evaluate_route_bench(routes: &[Value], default_currency: &str) -> Value {
    if routes.is_empty() {
        return json!({
            "schema": "verovo.route-bench/1",
            "status": "UNPROVEN",
            "reason": "NO_ROUTES_SUPPLIED",
            "ranked_routes": [],
        });
    }
    let mut seen_currencies: BTreeSet<String> = BTreeSet::new();
    let mut missing_currency = false;
    let mut scored: Vec<(i128, u64, Value)> = Vec::new();
    let mut unproven_routes: Vec<Value> = Vec::new();

    for (idx, r) in routes.iter().enumerate() {
        let rid = r
            .get("route_id")
            .or_else(|| r.get("id"))
            .and_then(Value::as_str)
            .unwrap_or("unknown");
        let ccy = r
            .get("currency")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| default_currency.trim());
        if ccy.is_empty() {
            missing_currency = true;
            continue;
        }
        let upper = ccy.to_ascii_uppercase();
        seen_currencies.insert(upper.clone());
        let scale = currency_scale(&upper);
        let cost_minor = r
            .get("total_cost_minor")
            .or_else(|| r.get("cost_minor"))
            .and_then(Value::as_i64)
            .unwrap_or(0) as i128;
        let runs = r.get("runs").and_then(Value::as_u64).unwrap_or(0);
        let accepted = r.get("accepted_outcomes").and_then(Value::as_u64).unwrap_or(0);
        let p95_ms = r.get("latency_p95_ms").and_then(Value::as_u64).unwrap_or(0);

        if accepted == 0 || runs == 0 || accepted > runs {
            unproven_routes.push(json!({
                "route_id": rid,
                "index": idx,
                "runs": runs,
                "accepted_outcomes": accepted,
                "reason": if accepted > runs { "accepted_exceeds_runs" } else { "zero_accepted_outcomes" },
            }));
            continue;
        }
        let cpao_minor = cost_minor / (accepted as i128);
        let acc_bps = ((accepted as u128 * 10_000) / (runs as u128)) as u64;
        scored.push((
            cpao_minor,
            p95_ms,
            json!({
                "route_id": rid,
                "runs": runs,
                "accepted_outcomes": accepted,
                "acceptance_rate_bps": acc_bps,
                "total_cost": Money::new(cost_minor, &upper, scale).to_json(),
                "cpao": Money::new(cpao_minor, &upper, scale).to_json(),
                "latency_p95_ms": p95_ms,
                "pay_to_play_weight": 0,
            }),
        ));
    }

    if missing_currency {
        return json!({
            "schema": "verovo.route-bench/1",
            "status": "FAIL",
            "error": "MISSING_CURRENCY",
        });
    }
    if seen_currencies.len() > 1 {
        return json!({
            "schema": "verovo.route-bench/1",
            "status": "FAIL",
            "error": "MIXED_CURRENCIES",
            "currencies": seen_currencies.into_iter().collect::<Vec<_>>(),
        });
    }

    scored.sort_by(|a, b| a.0.cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
    let ranked: Vec<Value> = scored.into_iter().map(|(_, _, v)| v).collect();
    let winner = ranked.first().and_then(|w| w.get("route_id")).cloned().unwrap_or(Value::Null);
    let status = if ranked.is_empty() {
        "UNPROVEN"
    } else if !unproven_routes.is_empty() {
        "PASS_WITH_GAP"
    } else {
        "PASS"
    };

    json!({
        "schema": "verovo.route-bench/1",
        "status": status,
        "zero_pay_to_play": true,
        "recommended_route_id": winner,
        "ranked_routes": ranked,
        "quarantined_routes": unproven_routes,
    })
}

/// Fraud-decoupled AI content value audit (`verovo content-audit`):
/// Separates `Availability` (context entry) -> `Causal Influence` (counterfactual/citation delta)
/// -> `Verified Outcome` (accepted user/agent action), while quarantining suspected prompt-injection,
/// self-citation loops, or bot traffic into a separate fraud ledger without polluting value metrics.
pub fn audit_content_value(events: &[Value]) -> Value {
    if events.is_empty() {
        return json!({
            "schema": "verovo.content-audit/1",
            "status": "UNPROVEN",
            "reason": "NO_EVENTS",
        });
    }
    let mut total = 0u64;
    let mut quarantined_fraud = 0u64;
    let mut available = 0u64;
    let mut causal_influence = 0u64;
    let mut verified_outcomes = 0u64;
    let mut quarantined_ids: Vec<String> = Vec::new();

    for (i, e) in events.iter().enumerate() {
        total += 1;
        let eid = e
            .get("event_id")
            .or_else(|| e.get("id"))
            .and_then(Value::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| format!("ev_{i}"));
        let fraud = e.get("fraud_flag").and_then(Value::as_bool).unwrap_or(false)
            || e.get("self_citation_loop").and_then(Value::as_bool).unwrap_or(false)
            || e.get("prompt_injected").and_then(Value::as_bool).unwrap_or(false);
        if fraud {
            quarantined_fraud += 1;
            quarantined_ids.push(eid);
            continue;
        }
        let is_avail = e.get("in_context").and_then(Value::as_bool).unwrap_or(false);
        let is_inf = is_avail && e.get("causal_influence").and_then(Value::as_bool).unwrap_or(false);
        let is_out = is_inf && e.get("verified_outcome").and_then(Value::as_bool).unwrap_or(false);
        if is_avail {
            available += 1;
        }
        if is_inf {
            causal_influence += 1;
        }
        if is_out {
            verified_outcomes += 1;
        }
    }

    let clean = total - quarantined_fraud;
    json!({
        "schema": "verovo.content-audit/1",
        "status": if clean == 0 { "FAIL" } else if quarantined_fraud > 0 { "PASS_WITH_GAP" } else { "PASS" },
        "total_events": total,
        "clean_events": clean,
        "fraud_quarantined_count": quarantined_fraud,
        "quarantined_event_ids": quarantined_ids,
        "funnel": {
            "context_availability": available,
            "causal_influence": causal_influence,
            "verified_outcomes": verified_outcomes,
        },
        "value_fraud_decoupled": true,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn verovo_route_bench_and_content_audit_work() {
        let rb = evaluate_route_bench(
            &[
                json!({"route_id": "expensive-model", "currency": "USD", "total_cost_minor": 900, "runs": 10, "accepted_outcomes": 9, "latency_p95_ms": 800}),
                json!({"route_id": "efficient-model", "currency": "USD", "total_cost_minor": 320, "runs": 10, "accepted_outcomes": 8, "latency_p95_ms": 250}),
                json!({"route_id": "zero-outcome", "currency": "USD", "total_cost_minor": 50, "runs": 5, "accepted_outcomes": 0, "latency_p95_ms": 100}),
            ],
            "",
        );
        assert_eq!(rb["status"], "PASS_WITH_GAP");
        assert_eq!(rb["recommended_route_id"], "efficient-model");
        assert_eq!(rb["ranked_routes"][0]["cpao"]["minor"], "40");
        assert_eq!(rb["quarantined_routes"].as_array().unwrap().len(), 1);

        let ca = audit_content_value(&[
            json!({"id": "e1", "in_context": true, "causal_influence": true, "verified_outcome": true}),
            json!({"id": "e2", "in_context": true, "causal_influence": false, "verified_outcome": false}),
            json!({"id": "e3", "in_context": true, "causal_influence": true, "verified_outcome": true, "self_citation_loop": true}),
        ]);
        assert_eq!(ca["status"], "PASS_WITH_GAP");
        assert_eq!(ca["fraud_quarantined_count"], 1);
        assert_eq!(ca["funnel"]["verified_outcomes"], 1);
    }
}
