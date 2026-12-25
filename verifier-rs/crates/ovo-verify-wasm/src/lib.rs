//! The ovo verifier as a WebAssembly module.
//!
//! The point of this crate is that a proof bundle can be checked where it
//! already is — in the browser — without uploading documents and artifacts
//! that may not be publishable. The module carries its contract schemas
//! compiled in, so it needs no network and no filesystem either.
//!
//! JavaScript surface:
//!
//! ```js
//! import init, { verify_proof_json, validate_document_json, verifier_version }
//!   from "./ovo_verify_wasm.js";
//! await init();
//! const result = JSON.parse(verify_proof_json(JSON.stringify({
//!   files:  {"bundle.json": "...", "checks.json": "...", "proof.json": "..."},
//!   binary: {"artifacts/report.pdf": "<base64>"},
//! })));
//! ```
//!
//! `files` values are UTF-8 text; `binary` values are base64. Anything the
//! verifier would read from disk comes through those two maps.

use ovo_verify_core::{canonical_json, model, pool_settle, proof, source::MemSource, VERSION};
use serde_json::Value;
use wasm_bindgen::prelude::*;

/// Version of the verifier core this module was built from.
#[wasm_bindgen]
pub fn verifier_version() -> String {
    VERSION.to_string()
}

/// Verify one proof bundle held in memory.
///
/// Input: `{"files": {rel: text}, "binary": {rel: base64}}`.
/// Output: the same result document the CLI prints with `--json`.
#[wasm_bindgen]
pub fn verify_proof_json(files_json: &str) -> String {
    let source = match build_source(files_json) {
        Ok(source) => source,
        Err(message) => return error_json(&message),
    };
    let result = proof::validate_proof_bundle(&source);
    serde_json::to_string(result.to_json()).unwrap_or_else(|error| error_json(&error.to_string()))
}

/// Validate one document against its contract.
///
/// Output: `{"ok": bool, "kind": str, "errors": [...]}`.
#[wasm_bindgen]
pub fn validate_document_json(document_json: &str, kind: &str) -> String {
    let document: Value = match serde_json::from_str(document_json) {
        Ok(value) => value,
        Err(error) => return error_json(&format!("not valid JSON: {error}")),
    };
    let resolved = if kind.is_empty() {
        model::detect_kind(&document).unwrap_or("").to_string()
    } else {
        kind.to_string()
    };
    let errors = model::validate_document(&document, &resolved);
    let payload = serde_json::json!({
        "ok": errors.is_empty(),
        "kind": if resolved.is_empty() { "unknown" } else { resolved.as_str() },
        "errors": errors.iter().map(|item| item.to_json()).collect::<Vec<Value>>(),
    });
    serde_json::to_string(&payload).unwrap_or_else(|error| error_json(&error.to_string()))
}

/// Verify one acceptance bundle (not a proof bundle).
#[wasm_bindgen]
pub fn verify_bundle_json(bundle_json: &str) -> String {
    let bundle: Value = match serde_json::from_str(bundle_json) {
        Ok(value) => value,
        Err(error) => return error_json(&format!("not valid JSON: {error}")),
    };
    let result = model::validate_bundle(&bundle);
    serde_json::to_string(&result).unwrap_or_else(|error| error_json(&error.to_string()))
}

/// Recompute one fixed-pool trial settlement with integer minor units.
#[wasm_bindgen]
pub fn pool_settle_json(document_json: &str) -> String {
    let document: Value = match serde_json::from_str(document_json) {
        Ok(value) => value,
        Err(error) => return error_json(&format!("not valid JSON: {error}")),
    };
    match pool_settle::settle(&document) {
        Ok(result) => canonical_json(&result),
        Err(message) => error_json(&message),
    }
}

#[wasm_bindgen]
pub fn verify_ledger_json(payload_json: &str) -> String {
    match serde_json::from_str::<Value>(payload_json) {
        Ok(value) => match ovo_verify_core::ledger::verify(&value) {
            Ok(result) => canonical_json(&result), Err(message) => error_json(&message),
        }, Err(error) => error_json(&error.to_string()),
    }
}

#[wasm_bindgen]
pub fn verify_execution_usage_json(document_json: &str) -> String {
    match serde_json::from_str::<Value>(document_json) {
        Ok(value) => canonical_json(&ovo_verify_core::usage::validate_usage(&value)),
        Err(error) => error_json(&error.to_string()),
    }
}

fn error_json(message: &str) -> String {
    format!(
        "{{\"status\":\"INVALID\",\"errors\":[{{\"code\":\"INPUT\",\"path\":\"\",\"message\":{}}}]}}",
        serde_json::to_string(message).unwrap_or_else(|_| "\"invalid input\"".to_string())
    )
}

fn build_source(files_json: &str) -> Result<MemSource, String> {
    let payload: Value =
        serde_json::from_str(files_json).map_err(|error| format!("not valid JSON: {error}"))?;
    let mut source = MemSource::new();
    if let Some(files) = payload.get("files").and_then(Value::as_object) {
        for (name, value) in files {
            let Some(text) = value.as_str() else {
                return Err(format!("{name} must be a string in \"files\""));
            };
            source.insert_text(name, text);
        }
    }
    if let Some(blobs) = payload.get("binary").and_then(Value::as_object) {
        for (name, value) in blobs {
            let Some(encoded) = value.as_str() else {
                return Err(format!("{name} must be a base64 string in \"binary\""));
            };
            let bytes =
                base64_decode(encoded).ok_or_else(|| format!("{name} is not valid base64"))?;
            source.insert_bytes(name, bytes);
        }
    }
    Ok(source)
}

/// Standard-alphabet base64 with padding, decoded without a dependency.
fn base64_decode(text: &str) -> Option<Vec<u8>> {
    fn value_of(byte: u8) -> Option<u32> {
        Some(match byte {
            b'A'..=b'Z' => (byte - b'A') as u32,
            b'a'..=b'z' => (byte - b'a') as u32 + 26,
            b'0'..=b'9' => (byte - b'0') as u32 + 52,
            b'+' => 62,
            b'/' => 63,
            _ => return None,
        })
    }
    let bytes: Vec<u8> = text
        .bytes()
        .filter(|byte| !matches!(byte, b'\n' | b'\r' | b' ' | b'\t'))
        .collect();
    let body = bytes
        .iter()
        .rposition(|byte| *byte != b'=')
        .map(|index| &bytes[..=index])
        .unwrap_or(&[]);
    if body.len() % 4 == 1 {
        return None;
    }
    let mut out = Vec::with_capacity(body.len() * 3 / 4);
    let mut chunk: u32 = 0;
    let mut bits = 0;
    for byte in body {
        chunk = (chunk << 6) | value_of(*byte)?;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((chunk >> bits) as u8);
            chunk &= (1 << bits) - 1;
        }
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn base64_round_trips_known_cases() {
        assert_eq!(base64_decode("").unwrap(), b"".to_vec());
        assert_eq!(base64_decode("aGVsbG8=").unwrap(), b"hello".to_vec());
        assert_eq!(base64_decode("aGVsbG8h").unwrap(), b"hello!".to_vec());
        assert!(base64_decode("a").is_none());
        assert!(base64_decode("!!!!").is_none());
    }

    #[test]
    fn empty_input_reports_missing_bundle() {
        let result: Value = serde_json::from_str(&verify_proof_json("{}")).unwrap();
        assert_eq!(result["status"], "INVALID");
    }


    #[test]
    fn extended_wasm_entrypoints_match_vectors() {
        for line in include_str!("../../../conformance/extended-vectors.jsonl").lines() {
            let vector: Value = serde_json::from_str(line).unwrap();
            let rendered = if vector["kind"] == "ledger" {
                verify_ledger_json(&vector["input"].to_string())
            } else {
                verify_execution_usage_json(&vector["input"].to_string())
            };
            let parsed: Value = serde_json::from_str(&rendered).unwrap();
            assert_eq!(parsed, vector["output"], "wasm vector {}", vector["name"]);
        }
    }
    #[test]
    fn pool_settlement_matches_python_canonical_json() {
        let vector: Value = serde_json::from_str(
            include_str!("../../../conformance/pool-settlement.jsonl")
                .lines()
                .next()
                .unwrap(),
        )
        .unwrap();
        assert_eq!(
            pool_settle_json(&vector["input"].to_string()),
            vector["canonical"].as_str().unwrap()
        );
    }
}
