//! External buyer-key pinning (`trusted_keys`) behaves identically in Python and Rust.

use ovo_verify_core::{proof_chain, source::MemSource};
use serde_json::{json, Value};
use std::path::PathBuf;
use std::process::{Command, Stdio};

#[test]
fn trusted_buyer_key_pin_matches_python_on_substituted_key_chain() {
    let raw = include_str!("../../../conformance/vectors.jsonl");
    let mut target: Option<Value> = None;
    for line in raw.lines().filter(|line| !line.trim().is_empty()) {
        let value: Value = serde_json::from_str(line).unwrap();
        if value["name"].as_str() == Some("chain-self-consistent-attacker-key-default-unpinned") {
            target = Some(value);
            break;
        }
    }
    let vector = target.expect("chain self-consistent vector exists");
    let files = vector["files"].as_object().unwrap();
    let mut source = MemSource::new();
    for (name, text) in files {
        source.insert_text(name, text.as_str().unwrap());
    }

    let buyer_seed_pub = {
        // Public key derived by Python for seed "11"*32; fetch via subprocess to avoid hex fixtures drift.
        String::from_utf8(
            Command::new("python3")
                .arg("-c")
                .arg("import sys; sys.path.insert(0, sys.argv[1]); from ovo_acceptance import ed25519; print(ed25519.public_key_hex('11'*32))")
                .arg(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..").to_str().unwrap())
                .output()
                .unwrap()
                .stdout,
        )
        .unwrap()
        .trim()
        .to_string()
    };

    let trusted = vec![buyer_seed_pub.clone()];
    let mut rust_findings: Vec<Value> = Vec::new();
    let contract: Value = serde_json::from_str(files["contract.json"].as_str().unwrap()).unwrap();
    let bundle: Value = serde_json::from_str(files["bundle.json"].as_str().unwrap()).unwrap();
    let proof_doc: Value = serde_json::from_str(files["proof.json"].as_str().unwrap()).unwrap();
    proof_chain::append_findings(&source, &contract, &bundle, &proof_doc, Some(&trusted), &mut rust_findings);

    assert_eq!(rust_findings.len(), 1, "only untrusted signer finding expected: {rust_findings:?}");

    let root_tmp = std::env::temp_dir().join(format!("ovo-chain-pin-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&root_tmp);
    std::fs::create_dir_all(&root_tmp).unwrap();
    for (name, text) in files {
        let path = root_tmp.join(name);
        std::fs::create_dir_all(path.parent().unwrap()).unwrap();
        std::fs::write(&path, text.as_str().unwrap()).unwrap();
    }
    let py_script = r#"
import json, sys
sys.path.insert(0, sys.argv[1])
from ovo_acceptance.proof import validate_proof_bundle
r = validate_proof_bundle(sys.argv[2], trusted_keys=[sys.argv[3]])
print(json.dumps(r["contract_validation"]["errors"]))
"#;
    let output = Command::new("python3")
        .arg("-c")
        .arg(py_script)
        .arg(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..").to_str().unwrap())
        .arg(&root_tmp)
        .arg(&buyer_seed_pub)
        .output()
        .unwrap();
    assert!(output.status.success(), "{}", String::from_utf8_lossy(&output.stderr));
    let py_findings: Value = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(py_findings, Value::Array(rust_findings));
    assert_eq!(py_findings[0]["code"], json!("CONTRACT_LOCK_UNTRUSTED_SIGNER"));
    let _ = std::fs::remove_dir_all(&root_tmp);
}
