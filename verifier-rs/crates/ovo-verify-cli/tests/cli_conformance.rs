//! Replay every recorded Python run through the Rust binary.
//!
//! The core test proves the two implementations agree on the answer. This one
//! proves they agree on what the user sees: same stdout, byte for byte, and the
//! same exit code. Each vector is materialised into a directory and the binary
//! is run inside it with the recorded arguments, so relative paths resolve
//! exactly as they did for Python.

use serde_json::Value;
use std::path::{Path, PathBuf};
use std::process::Command;

// Shared with the core test: the parser-text rule, written once.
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

fn materialise(vector: &Value, root: &Path) {
    let Some(files) = vector.get("files").and_then(Value::as_object) else {
        return;
    };
    for (name, text) in files {
        let target = root.join(name);
        if let Some(parent) = target.parent() {
            std::fs::create_dir_all(parent).expect("create vector directory");
        }
        std::fs::write(&target, text.as_str().unwrap_or_default()).expect("write vector file");
    }
}

fn arguments(vector: &Value) -> Vec<String> {
    vector
        .get("args")
        .and_then(Value::as_array)
        .map(|items| {
            items
                .iter()
                .map(|item| item.as_str().unwrap_or_default().to_string())
                .collect()
        })
        .unwrap_or_default()
}

/// Python prints an absolute path for a file it could not read; the recorded
/// vector was normalised against the bundle root for the same reason.
fn normalise(text: &str, root: &Path) -> String {
    let prefix = format!("{}/", root.to_string_lossy());
    normalise::text(&text.replace(&prefix, ""))
}

#[test]
fn every_recorded_python_run_produces_the_same_output() {
    let vectors = load_vectors();
    assert!(vectors.len() > 400, "only {} vectors", vectors.len());
    let base = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("cli-conformance");
    let binary = env!("CARGO_BIN_EXE_ovo-verify");
    let mut failures: Vec<String> = Vec::new();
    let mut checked = 0;

    for vector in &vectors {
        let name = vector.get("name").and_then(Value::as_str).unwrap_or("?");
        if vector.get("python_error").is_some() {
            failures.push(format!("{name}: python_error is not accepted in vectors"));
            continue;
        }
        let root = base.join(name);
        let _ = std::fs::remove_dir_all(&root);
        std::fs::create_dir_all(&root).expect("create case directory");
        materialise(vector, &root);

        let command = vector
            .get("command")
            .and_then(Value::as_str)
            .unwrap_or_default();
        let output = Command::new(binary)
            .arg(command)
            .args(arguments(vector))
            .current_dir(&root)
            .output()
            .expect("run ovo-verify");

        let actual = normalise(&String::from_utf8_lossy(&output.stdout), &root);
        let expected = normalise(
            vector
                .get("stdout")
                .and_then(Value::as_str)
                .unwrap_or_default(),
            &root,
        );
        let expected_exit = vector.get("exit").and_then(Value::as_i64).unwrap_or(0);
        let actual_exit = output.status.code().unwrap_or(-1) as i64;
        checked += 1;
        if actual != expected || actual_exit != expected_exit {
            failures.push(format!(
                "{name}: exit {actual_exit} (expected {expected_exit})\n  python: {:?}\n  rust:   {:?}",
                expected, actual
            ));
        }
        if let Some(expected_err) = vector.get("stderr").and_then(Value::as_str) {
            let actual_err = normalise(&String::from_utf8_lossy(&output.stderr), &root);
            let expected_err = normalise(expected_err, &root);
            if actual_err != expected_err {
                failures.push(format!(
                    "{name}: stderr differs\n  python: {:?}\n  rust:   {:?}",
                    expected_err, actual_err
                ));
            }
        }
        let _ = std::fs::remove_dir_all(&root);
    }

    assert!(checked > 400, "only {checked} vectors compared");
    assert!(
        failures.is_empty(),
        "{} of {checked} runs diverged:\n{}",
        failures.len(),
        failures.join("\n")
    );
}
