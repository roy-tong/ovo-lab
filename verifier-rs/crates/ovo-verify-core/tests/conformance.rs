//! Replay every recorded Python answer through the Rust core.
//!
//! `conformance/vectors.jsonl` is written by `conformance/generate.py` from the
//! Python implementation: each line is one input plus exactly what Python said
//! about it. This test reads the same lines, builds the bundle in memory, and
//! asserts the Rust core produces the identical document.
//!
//! Every vector must carry a Python answer. A `python_error` entry means the
//! Python verifier crashed on that input; `generate.py` refuses to record new
//! crashes and this suite fails closed if one ever reaches the file.

use ovo_verify_core::{model, proof, source::MemSource};
use serde_json::{json, Value};
use std::path::PathBuf;

// Shared with the CLI test: the parser-text rule, written once.
#[path = "../../../conformance/normalise.rs"]
mod normalise;

fn vectors_path() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../conformance/vectors.jsonl")
        .canonicalize()
        .expect("conformance/vectors.jsonl is missing; run conformance/generate.py")
}

fn load_vectors() -> Vec<Value> {
    let text = std::fs::read_to_string(vectors_path()).expect("read vectors.jsonl");
    text.lines()
        .filter(|line| !line.trim().is_empty())
        .map(|line| serde_json::from_str(line).expect("each vector is one JSON object"))
        .collect()
}

fn source_of(vector: &Value) -> MemSource {
    let mut source = MemSource::new();
    if let Some(files) = vector.get("files").and_then(Value::as_object) {
        for (name, text) in files {
            source.insert_text(name, text.as_str().unwrap_or_default());
        }
    }
    source
}

fn argument(vector: &Value, index: usize) -> String {
    vector
        .get("args")
        .and_then(Value::as_array)
        .and_then(|args| args.get(index))
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_string()
}

/// Python `os.path.join`, for the shapes the vectors use.
fn joined(target: &str, name: &str) -> String {
    if target.is_empty() || target == "." {
        name.to_string()
    } else if target.ends_with('/') {
        format!("{target}{name}")
    } else {
        format!("{target}/{name}")
    }
}

/// The file `bundle` reads when its argument names a directory.
///
/// The Python CLI tries `bundle.json` and then `acceptance-bundle.json` inside
/// the directory it was given; a file map cannot list a directory, so the same
/// two names are tried directly.
fn bundle_argument(vector: &Value) -> String {
    let target = argument(vector, 0);
    let files = vector.get("files").and_then(Value::as_object);
    for name in ["bundle.json", "acceptance-bundle.json"] {
        let candidate = joined(&target, name);
        if files
            .map(|map| map.contains_key(&candidate))
            .unwrap_or(false)
        {
            return candidate;
        }
    }
    target
}

/// The two checks `proof` makes before it reads anything.
///
/// The Python CLI asks the filesystem whether the path is a directory and
/// whether it holds `bundle.json`. A map has no directories: `dir/` is the
/// directory, which is what its keys say.
fn proof_root(vector: &Value, target: &str) -> Result<(), Value> {
    let files = vector.get("files").and_then(Value::as_object);
    let prefix = if target.is_empty() || target == "." {
        String::new()
    } else {
        format!("{}/", target.trim_end_matches('/'))
    };
    let is_dir = files
        .map(|map| map.keys().any(|key| key.starts_with(&prefix)))
        .unwrap_or(false);
    if !is_dir {
        return Err(proof::usage(target, proof::NOT_A_DIRECTORY));
    }
    let bundle = joined(target, "bundle.json");
    let has_bundle = files.map(|map| map.contains_key(&bundle)).unwrap_or(false);
    if !has_bundle {
        return Err(proof::usage(&bundle, proof::MISSING_BUNDLE));
    }
    Ok(())
}

fn kind_argument(vector: &Value) -> Option<String> {
    let args = vector.get("args")?.as_array()?;
    let mut iterator = args.iter();
    while let Some(item) = iterator.next() {
        let text = item.as_str().unwrap_or_default();
        if text == "--kind" {
            return iterator
                .next()
                .and_then(Value::as_str)
                .map(|value| value.to_string());
        }
        if let Some(value) = text.strip_prefix("--kind=") {
            return Some(value.to_string());
        }
    }
    None
}

/// The `--json` document each subcommand prints, built from the core.
fn run_core(vector: &Value) -> Value {
    let command = vector
        .get("command")
        .and_then(Value::as_str)
        .unwrap_or_default();
    match command {
        "validate" => {
            let file = argument(vector, 0);
            let text = vector
                .get("files")
                .and_then(|files| files.get(&file))
                .and_then(Value::as_str)
                .unwrap_or_default();
            let document: Value = serde_json::from_str(text).unwrap_or(Value::Null);
            let kind = kind_argument(vector)
                .unwrap_or_else(|| model::detect_kind(&document).unwrap_or("").to_string());
            let errors = model::validate_document(&document, &kind);
            let payload = json!({
                "file": file,
                "kind": if kind.is_empty() { "unknown".to_string() } else { kind },
                "ok": errors.is_empty(),
                "errors": errors.iter().map(|item| item.to_json()).collect::<Vec<Value>>(),
            });
            payload
        }
        "bundle" => {
            let text = vector
                .get("files")
                .and_then(|files| files.get(bundle_argument(vector)))
                .and_then(Value::as_str)
                .unwrap_or_default();
            let bundle: Value = serde_json::from_str(text).unwrap_or(Value::Null);
            erase_parser_text(model::validate_bundle(&bundle))
        }
        "proof" => {
            let target = argument(vector, 0);
            match proof_root(vector, &target) {
                Err(payload) => payload,
                Ok(()) => {
                    let result = proof::validate_proof_bundle(&source_of(vector));
                    erase_parser_text(result.to_json().clone())
                }
            }
        }
        other => panic!("unknown command in vectors: {other}"),
    }
}

fn erase_parser_text(mut value: Value) -> Value {
    normalise::findings(&mut value);
    value
}

#[test]
fn every_recorded_python_answer_is_reproduced() {
    let vectors = load_vectors();
    assert!(vectors.len() > 400, "only {} vectors", vectors.len());
    let mut failures: Vec<String> = Vec::new();
    for vector in &vectors {
        let name = vector.get("name").and_then(Value::as_str).unwrap_or("?");
        if let Some(crash) = vector.get("python_error").and_then(Value::as_str) {
            failures.push(format!(
                "{name}: python crashed ({crash}); python_error is not accepted in vectors"
            ));
            continue;
        }
        let expected = vector.get("result").cloned().unwrap_or(Value::Null);
        if expected.is_null() {
            let exit_code = vector.get("exit").and_then(Value::as_i64).unwrap_or(0);
            let has_stderr = vector
                .get("stderr")
                .and_then(Value::as_str)
                .map(|text| !text.is_empty())
                .unwrap_or(false);
            assert!(
                exit_code == 2 && has_stderr,
                "{name}: null result is only allowed for CLI exit-2 load errors"
            );
            continue;
        }
        let actual = run_core(vector);
        if !json_equal(&expected, &actual) {
            failures.push(format!(
                "{name}:\n  python: {}\n  rust:   {}",
                serde_json::to_string(&expected).unwrap_or_default(),
                serde_json::to_string(&actual).unwrap_or_default()
            ));
        }
    }
    assert!(
        failures.is_empty(),
        "{} of {} vectors diverged:\n{}",
        failures.len(),
        vectors.len(),
        failures.join("\n")
    );
}

/// Structural equality, with the parser-text placeholder applied to both sides.
fn json_equal(expected: &Value, actual: &Value) -> bool {
    erase_parser_text(expected.clone()) == erase_parser_text(actual.clone())
}
