//! Pure-Rust implementations for Resovo registered capabilities:
//! - RES-C05: Checkpoint anchoring & progress delta metric
//! - RES-C06: L1–L4 tiered release gate (blocks promotion without matching evidence)
//! - RES-C07: Scientific fact pack export bound to receipt hashes
//! - RES-C08: Cross-session memory handoff packet
//! - RES-C09: Research economics & `ovo.execution-usage/1` export summary
//! - RES-C10: Failure boundary register with deduplication
use ovo_engine::{atomic_write, AuthorizationReceipt, Money, MultiCurrencyTotals, TrustStore};
use ovo_verify_core::{canonical_json, sha256_prefixed};
use serde_json::{json, Value};
use std::collections::BTreeSet;
use std::path::Path;

/// RES-C05: Checkpoint anchor integrity & milestone progress report.
pub fn compute_checkpoint_progress(checkpoints: &[Value]) -> Value {
    let mut anchored = 0usize;
    let mut unanchored = 0usize;
    let mut passed = 0usize;
    for cp in checkpoints {
        let has_hash = cp
            .get("sha256")
            .and_then(Value::as_str)
            .map_or(false, |h| h.starts_with("sha256:") && h.len() == 71);
        if has_hash { anchored += 1; } else { unanchored += 1; }
        if cp.get("status").and_then(Value::as_str) == Some("PASS") {
            passed += 1;
        }
    }
    let total = checkpoints.len();
    let ratio = if total > 0 { passed as f64 / total as f64 } else { 0.0 };
    json!({
        "status": if total > 0 && unanchored == 0 { "PASS" } else if total == 0 { "UNPROVEN" } else { "PASS_WITH_GAP" },
        "total_checkpoints": total,
        "anchored_count": anchored,
        "unanchored_count": unanchored,
        "passed_count": passed,
        "progress_ratio": (ratio * 1000.0).round() / 1000.0,
    })
}

/// RES-C06: L1–L4 tiered scientific release gate.
/// L4 requires real cryptographic Ed25519 verification against an external `TrustStore`
/// (never trusts caller-supplied booleans like `verified_by_trust_store: true` or dummy hex!)
/// and verifies on-disk `artifact_path` SHA-256 against `artifact_digest` when provided.
pub fn evaluate_release_gate(evidence: &Value, target_level: &str) -> Value {
    let has = |k: &str| evidence.get(k).and_then(Value::as_bool).unwrap_or(false);
    let mut missing = Vec::new();
    let mut verify_errors = Vec::new();
    let level = target_level.to_ascii_uppercase();
    if !matches!(level.as_str(), "L1" | "L2" | "L3" | "L4") {
        return json!({"verdict": "FAIL", "reason": format!("invalid_level:{target_level}")});
    }
    if !has("deterministic_checks") {
        missing.push("deterministic_checks");
    }
    if matches!(level.as_str(), "L2" | "L3" | "L4") && !has("independent_recompute") {
        missing.push("independent_recompute");
    }
    if matches!(level.as_str(), "L3" | "L4") && !has("empirical_replication") {
        missing.push("empirical_replication");
    }
    if level == "L4" {
        if !has("human_signoff_current_version") {
            missing.push("human_signoff_current_version");
        }
        let ts_opt = evidence
            .get("trust_store")
            .and_then(|v| TrustStore::from_json(v).ok());
        if ts_opt.is_none() {
            missing.push("trust_store(ed25519_issuers)");
        }
        if let Some(rcp_obj) = evidence.get("signoff_receipt").and_then(Value::as_object) {
            let signer = rcp_obj.get("signer").and_then(Value::as_str).unwrap_or("").trim();
            let signed_at = rcp_obj.get("signed_at").and_then(Value::as_str).unwrap_or("").trim();
            let digest = rcp_obj.get("artifact_digest").and_then(Value::as_str).unwrap_or("").trim();
            let key_id = rcp_obj.get("issuer_key_id").and_then(Value::as_str).unwrap_or("").trim();
            let sig_hex = rcp_obj.get("signature_hex").and_then(Value::as_str).unwrap_or("").trim();
            let receipt_id = rcp_obj.get("receipt_id").and_then(Value::as_str).unwrap_or("resovo-l4-signoff").trim();
            let role = rcp_obj.get("issuer_role").and_then(Value::as_str).unwrap_or("owner").trim();
            let expires_at = rcp_obj.get("expires_at").and_then(Value::as_str).unwrap_or(signed_at).trim();
            let synthetic = rcp_obj.get("synthetic_test").and_then(Value::as_bool).unwrap_or(false);
            let self_signed = rcp_obj.get("self_signed").and_then(Value::as_bool).unwrap_or(false);

            let digest_fmt_ok = digest.starts_with("sha256:")
                && digest.len() == 71
                && digest[7..].chars().all(|c| c.is_ascii_hexdigit());
            if signer.is_empty() || signed_at.len() < 10 || !digest_fmt_ok || key_id.is_empty() || sig_hex.is_empty() {
                missing.push("signoff_receipt(signer,signed_at,artifact_digest,issuer_key_id,signature_hex)");
            } else if synthetic || self_signed {
                verify_errors.push("synthetic_or_self_signed_receipt_forbidden_for_L4".to_string());
            } else {
                // Optional on-disk artifact binding check:
                if let Some(ap) = evidence.get("artifact_path").and_then(Value::as_str).filter(|s| !s.trim().is_empty()) {
                    match std::fs::read(ap) {
                        Ok(bytes) => {
                            let actual_digest = sha256_prefixed(&bytes);
                            if actual_digest != digest {
                                verify_errors.push(format!("artifact_digest_mismatch: expected {digest}, actual {actual_digest}"));
                            }
                        }
                        Err(e) => verify_errors.push(format!("artifact_unreadable:{e}")),
                    }
                }
                if let Some(ts) = &ts_opt {
                    let auth_rcp = AuthorizationReceipt {
                        receipt_id: receipt_id.to_string(),
                        intent_digest: digest.to_string(),
                        issuer_role: role.to_string(),
                        issuer_verified: false,
                        synthetic_test: false,
                        self_signed: false,
                        expires_at: expires_at.to_string(),
                        issuer_key_id: key_id.to_string(),
                        signature_hex: sig_hex.to_string(),
                    };
                    if let Err(e) = ts.verify_receipt(&auth_rcp) {
                        verify_errors.push(format!("ed25519_verification_failed:{e}"));
                    }
                }
            }
        } else {
            missing.push("signoff_receipt(signer,signed_at,artifact_digest,issuer_key_id,signature_hex)");
        }
    }
    let ok = missing.is_empty() && verify_errors.is_empty();
    json!({
        "target_level": level,
        "verdict": if ok { "PASS" } else { "FAIL" },
        "missing_requirements": missing,
        "verification_errors": verify_errors,
    })
}

/// Single-call research checkpoint packer (`resovo deliver-pack`) supporting `--schema-version 1|2|both`
/// and writing `pack-v1.json` / `pack-v2.json` to `out_dir` without promoting `UNPROVEN` to `PASS`.
pub fn deliver_research_pack(
    pack_id: &str,
    title: &str,
    claims: &[Value],
    schema_version: &str,
    out_dir: Option<&Path>,
) -> Result<Value, String> {
    let ver = schema_version.trim().to_ascii_lowercase();
    let ver = if ver.is_empty() { "2".to_string() } else { ver };
    if !matches!(ver.as_str(), "1" | "2" | "both") {
        return Err("schema_version must be '1', '2', or 'both'".into());
    }
    let mut artifacts = serde_json::Map::new();
    let mut files = Vec::new();
    if matches!(ver.as_str(), "1" | "both") {
        let v1_claims: Vec<Value> = claims
            .iter()
            .map(|c| {
                json!({
                    "id": c.get("id").cloned().unwrap_or(Value::Null),
                    "text": c.get("text").or_else(|| c.get("statement")).cloned().unwrap_or(Value::Null),
                    "status": c.get("status").and_then(Value::as_str).unwrap_or("UNPROVEN"),
                })
            })
            .collect();
        let doc = json!({
            "pack_version": "1",
            "pack_id": pack_id,
            "title": title,
            "claims": v1_claims,
        });
        files.push("pack-v1.json".to_string());
        artifacts.insert("pack-v1.json".to_string(), doc);
    }
    if matches!(ver.as_str(), "2" | "both") {
        let v2_claims: Vec<Value> = claims
            .iter()
            .map(|c| {
                json!({
                    "id": c.get("id").cloned().unwrap_or(Value::Null),
                    "text": c.get("text").or_else(|| c.get("statement")).cloned().unwrap_or(Value::Null),
                    "status": c.get("status").and_then(Value::as_str).unwrap_or("UNPROVEN"),
                    "evidence_refs": c.get("evidence_refs").and_then(Value::as_array).cloned().unwrap_or_default(),
                    "assumptions": c.get("assumptions").and_then(Value::as_array).cloned().unwrap_or_default(),
                })
            })
            .collect();
        let doc = json!({
            "pack_version": "2",
            "pack_id": pack_id,
            "title": title,
            "claims": v2_claims,
        });
        files.push("pack-v2.json".to_string());
        artifacts.insert("pack-v2.json".to_string(), doc);
    }
    if let Some(dest) = out_dir {
        for (fname, doc) in &artifacts {
            let bytes = serde_json::to_string_pretty(doc).unwrap();
            atomic_write(&dest.join(fname), bytes.as_bytes())?;
        }
    }
    files.sort();
    Ok(json!({
        "pack_id": pack_id,
        "schema_version": ver,
        "files": files,
        "claims_count": claims.len(),
        "artifacts": Value::Object(artifacts),
        "boundary": "Deterministic pack export; preserves claim status without promoting UNPROVEN to PASS.",
    }))
}

/// RES-C07: Scientific fact pack exporter binding claims to execution receipt digests.
pub fn export_science_fact_pack(claims: &[Value], known_receipt_digests: &[String]) -> Value {
    let known: BTreeSet<&str> = known_receipt_digests.iter().map(String::as_str).collect();
    let mut verified = Vec::new();
    let mut quarantined = Vec::new();

    for c in claims {
        let id = c.get("id").and_then(Value::as_str).unwrap_or("");
        let stmt = c.get("statement").and_then(Value::as_str).unwrap_or("");
        let receipt = c.get("receipt_digest").and_then(Value::as_str).unwrap_or("");
        if !id.is_empty() && !receipt.is_empty() && known.contains(receipt) {
            verified.push(json!({"id": id, "statement": stmt, "receipt_digest": receipt}));
        } else {
            quarantined.push(json!({"id": id, "statement": stmt, "reason": "unverified_or_missing_receipt"}));
        }
    }
    let pack = json!({
        "schema": "resovo.science-fact-pack/1",
        "verified_count": verified.len(),
        "quarantined_count": quarantined.len(),
        "verified_claims": verified,
        "quarantined_claims": quarantined,
    });
    let digest = sha256_prefixed(canonical_json(&pack).as_bytes());
    let mut out = pack;
    out.as_object_mut().unwrap().insert("pack_digest".into(), json!(digest));
    out
}

/// RES-C08: Cross-session memory handoff packet with deterministic state digest.
pub fn build_session_handoff(
    session_id: &str,
    open_hypotheses: &[String],
    invalidated_nodes: &[String],
    blockers: &[String],
) -> Value {
    let pkt = json!({
        "schema": "resovo.session-handoff/1",
        "session_id": session_id,
        "open_hypotheses": open_hypotheses,
        "invalidated_nodes": invalidated_nodes,
        "blockers": blockers,
    });
    let digest = sha256_prefixed(canonical_json(&pkt).as_bytes());
    let mut out = pkt;
    out.as_object_mut().unwrap().insert("state_digest".into(), json!(digest));
    out
}

/// RES-C09: Research economics & family `ovo.execution-usage/1` export summary.
pub fn compute_research_economics(runs: &[Value]) -> Value {
    let mut totals = MultiCurrencyTotals::default();
    let mut total_tokens: u64 = 0;
    let mut errors = Vec::new();
    for r in runs {
        let tokens = r.get("total_tokens").and_then(Value::as_u64).unwrap_or(0);
        total_tokens += tokens;
        if let Some(cost) = r.get("cost_minor").and_then(Value::as_i64) {
            let ccy = r.get("currency").and_then(Value::as_str).unwrap_or("USD");
            let scale = r.get("scale").and_then(Value::as_u64).unwrap_or(2) as u8;
            if let Err(e) = totals.add(&Money::new(cost as i128, ccy, scale)) {
                errors.push(e);
            }
        }
    }
    json!({
        "schema": "ovo.execution-usage/1",
        "product": "resovo",
        "run_count": runs.len(),
        "total_tokens": total_tokens,
        "cost_by_currency": totals.to_json(),
        "errors": errors,
        "status": if errors.is_empty() { "PASS" } else { "FAIL" },
    })
}

/// RES-C10: Failure boundary register preserving dead ends and preventing silent retries.
pub fn register_failure_boundary(existing: &[Value], entry: &Value) -> Value {
    let fp = sha256_prefixed(
        canonical_json(&json!({
            "hypothesis": entry.get("hypothesis").unwrap_or(&Value::Null),
            "failure_code": entry.get("failure_code").unwrap_or(&Value::Null),
            "boundary": entry.get("boundary").unwrap_or(&Value::Null),
        }))
        .as_bytes(),
    );
    let duplicate = existing
        .iter()
        .any(|e| e.get("fingerprint").and_then(Value::as_str) == Some(fp.as_str()));
    let mut rec = entry.clone();
    if let Some(o) = rec.as_object_mut() {
        o.insert("fingerprint".into(), json!(fp));
    }
    json!({
        "duplicate": duplicate,
        "fingerprint": fp,
        "record": rec,
        "retry_allowed": false,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resovo_gates_fact_pack_handoff_economics_and_failure_register() {
        let g3 = evaluate_release_gate(
            &json!({"deterministic_checks": true, "independent_recompute": true, "empirical_replication": false}),
            "L3",
        );
        assert_eq!(g3["verdict"], "FAIL");
        assert_eq!(g3["missing_requirements"], json!(["empirical_replication"]));

        let cp = compute_checkpoint_progress(&[
            json!({"sha256": format!("sha256:{}", "a".repeat(64)), "status": "PASS"}),
            json!({"sha256": "bad", "status": "OPEN"}),
        ]);
        assert_eq!(cp["unanchored_count"], 1);

        let good_h = format!("sha256:{}", "b".repeat(64));
        let fp = export_science_fact_pack(
            &[
                json!({"id": "c1", "statement": "Thm 1 holds", "receipt_digest": good_h}),
                json!({"id": "c2", "statement": "Unbacked", "receipt_digest": "sha256:0000"}),
            ],
            &[good_h],
        );
        assert_eq!(fp["verified_count"], 1);
        assert_eq!(fp["quarantined_count"], 1);

        let econ = compute_research_economics(&[
            json!({"total_tokens": 1200, "cost_minor": 150, "currency": "USD"}),
            json!({"total_tokens": 800, "cost_minor": 200, "currency": "EUR"}),
        ]);
        assert_eq!(econ["total_tokens"], 2000);
        assert_eq!(econ["cost_by_currency"].as_object().unwrap().len(), 2);

        let f1 = register_failure_boundary(&[], &json!({"hypothesis": "H1", "failure_code": "NON_CONV", "boundary": "n<10"}));
        let f2 = register_failure_boundary(&[f1["record"].clone()], &json!({"hypothesis": "H1", "failure_code": "NON_CONV", "boundary": "n<10"}));
        assert_eq!(f1["duplicate"], false);
        assert_eq!(f2["duplicate"], true);
    }
}
