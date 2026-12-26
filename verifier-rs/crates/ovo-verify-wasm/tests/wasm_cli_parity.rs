//! Verifies exact parity between `ovo-verify-wasm` exported JSON functions
//! and `ovo-verify-core` (used directly by `ovo` CLI & `ovo-verify` CLI).
use ovo_verify_core::{canonical_json, ledger, model, pool_settle, proof, source::MemSource, usage, VERSION};
use ovo_verify_wasm::{
    pool_settle_json, validate_document_json, verifier_version, verify_bundle_json,
    verify_execution_usage_json, verify_ledger_json, verify_proof_json,
};
use serde_json::{json, Value};

#[test]
fn wasm_version_matches_core() {
    assert_eq!(verifier_version(), VERSION);
}

#[test]
fn wasm_and_core_match_every_extended_vector() {
    let raw = include_str!("../../../conformance/extended-vectors.jsonl");
    let mut count = 0usize;
    for line in raw.lines().filter(|l| !l.trim().is_empty()) {
        let vec_doc: Value = serde_json::from_str(line).unwrap();
        let input = &vec_doc["input"];
        let kind = vec_doc["kind"].as_str().unwrap();
        let (wasm_out, core_out) = if kind == "ledger" {
            let w: Value = serde_json::from_str(&verify_ledger_json(&input.to_string())).unwrap();
            let c = ledger::verify(input).unwrap();
            (w, c)
        } else {
            let w: Value = serde_json::from_str(&verify_execution_usage_json(&input.to_string())).unwrap();
            let c = usage::validate_usage(input);
            (w, c)
        };
        assert_eq!(wasm_out, core_out, "WASM/core mismatch on {}", vec_doc["name"]);
        count += 1;
    }
    assert!(count > 0);
}

#[test]
fn wasm_and_core_match_pool_settlement_canonical_json() {
    let raw = include_str!("../../../conformance/pool-settlement.jsonl");
    let mut count = 0usize;
    for line in raw.lines().filter(|l| !l.trim().is_empty()) {
        let vec_doc: Value = serde_json::from_str(line).unwrap();
        let input = &vec_doc["input"];
        let wasm_str = pool_settle_json(&input.to_string());
        let core_str = canonical_json(&pool_settle::settle(input).unwrap());
        assert_eq!(wasm_str, core_str, "pool_settle parity mismatch");
        count += 1;
    }
    assert!(count > 0);
}

#[test]
fn wasm_and_core_match_on_empty_and_invalid_proof_bundle() {
    let src = MemSource::new();
    let core_res = proof::validate_proof_bundle(&src);
    let wasm_res: Value = serde_json::from_str(&verify_proof_json(r#"{"files":{},"binary":{}}"#)).unwrap();
    assert_eq!(wasm_res, *core_res.to_json());

    let doc = json!({"schema": "ovo.unknown/99", "foo": "bar"});
    let w_doc: Value = serde_json::from_str(&validate_document_json(&doc.to_string(), "")).unwrap();
    assert_eq!(w_doc["ok"], false);
    assert_eq!(w_doc["kind"], "unknown");

    let bundle = json!({"schema": "ovo.acceptance-bundle/1"});
    let w_bundle: Value = serde_json::from_str(&verify_bundle_json(&bundle.to_string())).unwrap();
    let c_bundle = model::validate_bundle(&bundle);
    assert_eq!(w_bundle, c_bundle);
}

#[test]
fn wasm_and_core_match_all_recorded_proof_conformance_vectors() {
    let raw = include_str!("../../../conformance/vectors.jsonl");
    let mut proof_checked = 0usize;
    let mut bundle_checked = 0usize;
    for line in raw.lines().filter(|l| !l.trim().is_empty()) {
        let v: Value = serde_json::from_str(line).unwrap();
        let cmd = v.get("command").and_then(Value::as_str).unwrap_or("");
        let Some(files) = v.get("files").and_then(Value::as_object) else {
            continue;
        };
        if cmd == "proof" {
            let mut src = MemSource::new();
            for (k, val) in files {
                if let Some(s) = val.as_str() {
                    src.insert_text(k, s);
                }
            }
            let core_res = proof::validate_proof_bundle(&src);
            let payload = json!({"files": files, "binary": {}});
            let wasm_res: Value = serde_json::from_str(&verify_proof_json(&payload.to_string())).unwrap();
            assert_eq!(wasm_res, *core_res.to_json(), "proof vector mismatch on {}", v["name"]);
            proof_checked += 1;
        } else if cmd == "bundle" {
            if let Some(b_text) = files.get("bundle.json").and_then(Value::as_str) {
                if let Ok(b_doc) = serde_json::from_str::<Value>(b_text) {
                    let core_res = model::validate_bundle(&b_doc);
                    let wasm_res: Value = serde_json::from_str(&verify_bundle_json(b_text)).unwrap();
                    assert_eq!(wasm_res, core_res, "bundle vector mismatch on {}", v["name"]);
                    bundle_checked += 1;
                }
            }
        }
    }
    assert!(proof_checked > 0, "expected proof vectors in vectors.jsonl");
    assert!(bundle_checked > 0, "expected bundle vectors in vectors.jsonl");
}
