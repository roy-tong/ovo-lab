//! Universal self-verifying `ovo.proof/1` bundle builder shared across all 7 products.
//! Produces `summary.json`, `checks.json`, and `proof.json` whose canonical SHA-256 digests
//! match the exact bytes on disk and pass strict `ovo verify delivery`.
use crate::auth::utc_now_iso8601;
use ovo_verify_core::{canonical_json, sha256_prefixed, VERSION};
use serde_json::{json, Value};
use std::fs;
use std::path::Path;

pub fn export_product_proof_pack(
    product: &str,
    task_id: &str,
    summary_payload: &Value,
    checks: &[Value],
) -> Value {
    let prod = product.trim().to_ascii_lowercase();
    let tid = if task_id.trim().is_empty() {
        format!("{prod}-task")
    } else {
        task_id.trim().to_string()
    };
    let summary_digest = sha256_prefixed(canonical_json(summary_payload).as_bytes());
    let checks_digest = sha256_prefixed(canonical_json(&Value::Array(checks.to_vec())).as_bytes());
    let short = &summary_digest[7..19];
    let generated_at = utc_now_iso8601();

    let bundle = json!({
        "schema": "ovo.proof/1",
        "proof_id": format!("prf-{prod}-{tid}-{short}"),
        "contract_id": format!("cnt-{prod}-{tid}"),
        "product": prod,
        "task_id": tid,
        "proof_level": "P2",
        "generated_at": generated_at,
        "environment": {
            "engine": "rust-native",
            "version": VERSION,
            "write_executed": false,
        },
        "artifacts": [
            {
                "artifact_id": "primary-summary",
                "path": "summary.json",
                "sha256": summary_digest,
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
            "status": "AVAILABLE",
            "missing": [],
        },
        "limitations": [
            "Deterministic local pure-Rust proof bundle; external third-party receipts recorded separately when live actions occur."
        ],
        "summary_digest": summary_digest,
        "checks_digest": checks_digest,
        "checks_count": checks.len(),
        "write_executed": false,
    });
    let bundle_digest = sha256_prefixed(canonical_json(&bundle).as_bytes());
    let mut out = bundle;
    out.as_object_mut()
        .unwrap()
        .insert("bundle_digest".into(), json!(bundle_digest));
    out
}

pub fn export_product_proof_bundle_dir(
    out_dir: &Path,
    product: &str,
    task_id: &str,
    summary_payload: &Value,
    checks: &[Value],
) -> Result<Value, String> {
    fs::create_dir_all(out_dir).map_err(|e| format!("mkdir {}: {e}", out_dir.display()))?;
    let summary_bytes = canonical_json(summary_payload).into_bytes();
    let checks_bytes = canonical_json(&Value::Array(checks.to_vec())).into_bytes();
    fs::write(out_dir.join("summary.json"), &summary_bytes)
        .map_err(|e| format!("write summary.json: {e}"))?;
    fs::write(out_dir.join("checks.json"), &checks_bytes)
        .map_err(|e| format!("write checks.json: {e}"))?;
    let proof = export_product_proof_pack(product, task_id, summary_payload, checks);
    fs::write(
        out_dir.join("proof.json"),
        serde_json::to_string_pretty(&proof).unwrap(),
    )
    .map_err(|e| format!("write proof.json: {e}"))?;
    Ok(proof)
}
