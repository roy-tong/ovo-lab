//! Contract and proof-bundle verification for the ovo acceptance layer.
//!
//! This crate is a port of `ovo_acceptance/model.py` and
//! `ovo_acceptance/proof.py` with one structural difference: it never touches
//! the filesystem. Documents arrive through [`source::BundleSource`], so the
//! same code runs on a file tree, in a browser through wasm, and in tests from
//! an in-memory map.
//!
//! Parity with the Python implementation is the contract, not a goal: the
//! `conformance/` corpus runs both implementations over the same inputs and
//! compares findings, verdicts and result JSON. Where Python's own behaviour
//! depends on the interpreter version, the Rust side follows the version this
//! package actually runs on (3.9) and the divergence from newer interpreters is
//! recorded in `conformance/DIVERGENCES.md` rather than papered over.

pub mod contracts;
pub mod datetime;
pub mod ledger;
pub mod model;
pub mod pool_settle;
pub mod proof;
pub mod proof_chain;
pub mod py;
pub mod schema;
pub mod source;
pub mod usage;

pub use model::{validate_bundle, validate_document, Finding};
pub use proof::{validate_proof_bundle, ProofResult, ProofStatus};
pub use source::{BundleSource, FsSource, MemSource};

/// Version reported by the CLI and the wasm module.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Canonical JSON, byte-identical to Python
/// `json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`.
///
/// The experiment design fingerprint is a digest of exactly this string, so a
/// single differing byte changes a verdict.
pub fn canonical_json(value: &serde_json::Value) -> String {
    let mut out = String::new();
    write_canonical(value, &mut out);
    out
}

fn write_canonical(value: &serde_json::Value, out: &mut String) {
    match value {
        serde_json::Value::Null => out.push_str("null"),
        serde_json::Value::Bool(true) => out.push_str("true"),
        serde_json::Value::Bool(false) => out.push_str("false"),
        serde_json::Value::Number(number) => out.push_str(&py::num_repr(number)),
        serde_json::Value::String(text) => write_json_string(text, out),
        serde_json::Value::Array(items) => {
            out.push('[');
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                write_canonical(item, out);
            }
            out.push(']');
        }
        serde_json::Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            // Rust's `String` ordering is byte ordering, which for UTF-8 is
            // code-point ordering — the same order Python's `sorted` produces.
            keys.sort();
            out.push('{');
            for (index, key) in keys.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                write_json_string(key, out);
                out.push(':');
                write_canonical(&map[key.as_str()], out);
            }
            out.push('}');
        }
    }
}

/// Python `json.dumps(..., ensure_ascii=False)` string escaping.
fn write_json_string(text: &str, out: &mut String) {
    out.push('"');
    for ch in text.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{0008}' => out.push_str("\\b"),
            '\u{000C}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
}

/// `sha256:` + lowercase hex, the repository's hash format.
pub fn sha256_prefixed(bytes: &[u8]) -> String {
    use sha2::{Digest, Sha256};
    let digest = Sha256::digest(bytes);
    let mut out = String::with_capacity(7 + 64);
    out.push_str("sha256:");
    for byte in digest {
        out.push_str(&format!("{byte:02x}"));
    }
    out
}

/// One JSON object, or an error the caller reports as a usage failure.
pub fn parse_object(text: &str) -> Result<serde_json::Value, String> {
    let value: serde_json::Value =
        serde_json::from_str(text).map_err(|error| format!("not valid JSON: {error}"))?;
    if !value.is_object() {
        return Err("must contain one JSON object".to_string());
    }
    Ok(value)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn canonical_json_matches_python_dumps() {
        let value = json!({"b": 1, "a": [true, null, "é"], "c": {"z": 1.0}});
        assert_eq!(
            canonical_json(&value),
            r#"{"a":[true,null,"é"],"b":1,"c":{"z":1.0}}"#
        );
    }

    #[test]
    fn canonical_json_sorts_by_code_point() {
        let value = json!({"Z": 1, "a": 2, "é": 3, "0": 4});
        assert_eq!(canonical_json(&value), r#"{"0":4,"Z":1,"a":2,"é":3}"#);
    }

    #[test]
    fn sha256_matches_known_digest() {
        assert_eq!(
            sha256_prefixed(b""),
            "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
    }
}
