//! Buyer contract lock, hash-chained receipts and closing seal verification.
//!
//! Exact Rust counterpart of `ovo_acceptance/receipt_chain.py`
//! `evaluate_chain_provenance`. Runs identically against `FsSource` (CLI) and
//! `MemSource` (browser WASM) with fixed finding codes, paths and messages and
//! deterministic ordering, so all three surfaces emit the same result JSON.

use std::collections::BTreeMap;

use ed25519_dalek::{Signature, VerifyingKey};
use serde_json::{json, Map, Value};

use crate::source::BundleSource;

const LOCK_KIND: &str = "contract-lock-v1";
const CHAIN_KIND: &str = "receipt-chain-v1";
const SEAL_KIND: &str = "chain-seal-v1";
const LOCK_REL: &str = "artifacts/contract-lock.json";
const CHAIN_REL: &str = "artifacts/receipt-chain.json";

fn error(code: &str, path: &str, message: &str) -> Value {
    json!({"code": code, "path": path, "message": message})
}

fn canonical_sha(value: &Value) -> String {
    crate::sha256_prefixed(crate::canonical_json(value).as_bytes())
}

fn hash_ok(text: &str) -> bool {
    if !text.starts_with("sha256:") || text.len() != 71 {
        return false;
    }
    text[7..]
        .bytes()
        .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn is_sha(value: Option<&Value>) -> bool {
    value.and_then(Value::as_str).map(hash_ok).unwrap_or(false)
}

fn is_hex(text: &str, length: usize) -> bool {
    text.len() == length
        && text
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn is_hex_value(value: Option<&Value>, length: usize) -> bool {
    value.and_then(Value::as_str).map(|s| is_hex(s, length)).unwrap_or(false)
}

fn is_count(value: Option<&Value>, expected: usize) -> bool {
    value.and_then(Value::as_u64) == Some(expected as u64)
}

fn same(left: Option<&Value>, right: &Value) -> bool {
    let null = Value::Null;
    crate::canonical_json(left.unwrap_or(&null)) == crate::canonical_json(right)
}

fn body_without(map: &Map<String, Value>, omit: &str) -> Value {
    let mut body = map.clone();
    body.remove(omit);
    Value::Object(body)
}

fn verify_hex_signature(public_key: &str, message: &[u8], signature_hex: &str) -> bool {
    let mut pub_bytes = Vec::with_capacity(32);
    let mut sig_bytes = Vec::with_capacity(64);
    for pair in public_key.as_bytes().chunks_exact(2) {
        match (char::from(pair[0]).to_digit(16), char::from(pair[1]).to_digit(16)) {
            (Some(hi), Some(lo)) => pub_bytes.push(((hi << 4) | lo) as u8),
            _ => return false,
        }
    }
    for pair in signature_hex.as_bytes().chunks_exact(2) {
        match (char::from(pair[0]).to_digit(16), char::from(pair[1]).to_digit(16)) {
            (Some(hi), Some(lo)) => sig_bytes.push(((hi << 4) | lo) as u8),
            _ => return false,
        }
    }
    if pub_bytes.len() != 32 || sig_bytes.len() != 64 {
        return false;
    }
    let mut key_arr = [0u8; 32];
    key_arr.copy_from_slice(&pub_bytes);
    let verifying_key = match VerifyingKey::from_bytes(&key_arr) {
        Ok(key) => key,
        Err(_) => return false,
    };
    let signature = match Signature::from_slice(&sig_bytes) {
        Ok(sig) => sig,
        Err(_) => return false,
    };
    verifying_key.verify_strict(message, &signature).is_ok()
}

fn read_json_object(bytes: Option<Vec<u8>>) -> Option<Value> {
    let raw = bytes?;
    let text = String::from_utf8(raw).ok()?;
    let value: Value = serde_json::from_str(&text).ok()?;
    if value.is_object() {
        Some(value)
    } else {
        None
    }
}

pub fn append_findings(
    source: &dyn BundleSource,
    contract: &Value,
    bundle: &Value,
    proof_doc: &Value,
    trusted_keys: Option<&[String]>,
    out: &mut Vec<Value>,
) {
    let exists_fn = |rel: &str| -> bool {
        source
            .resolve(rel)
            .ok()
            .map(|resolved| source.is_file(&resolved))
            .unwrap_or(false)
    };
    let read_fn = |rel: &str| -> Option<Vec<u8>> {
        let resolved = source.resolve(rel).ok()?;
        source.read(&resolved).ok()
    };
    let resolve_fn = |value: &Value| -> (Option<String>, Option<String>) {
        let text = value.as_str().unwrap_or("");
        match source.resolve(text) {
            Ok(relative) => (Some(relative), None),
            Err(message) => (None, Some(message)),
        }
    };

    let lock_present = exists_fn(LOCK_REL);
    let chain_present = exists_fn(CHAIN_REL);
    if !lock_present && !chain_present {
        return;
    }
    if !chain_present {
        out.push(error(
            "RECEIPT_CHAIN_FILE_MISSING",
            CHAIN_REL,
            "receipt chain file is required when buyer contract lock is present",
        ));
        return;
    }
    if !lock_present {
        out.push(error(
            "CONTRACT_LOCK_FILE_MISSING",
            LOCK_REL,
            "buyer contract lock file is required when receipt chain is present",
        ));
        return;
    }

    let empty_vec: Vec<Value> = Vec::new();
    let artifacts: &[Value] = match proof_doc.get("artifacts") {
        Some(Value::Array(items)) => items.as_slice(),
        _ => &empty_vec,
    };
    let listed_paths: Vec<&str> = artifacts
        .iter()
        .filter_map(|item| item.as_object())
        .filter_map(|map| map.get("path"))
        .filter_map(Value::as_str)
        .collect();
    if !listed_paths.contains(&LOCK_REL) {
        out.push(error(
            "CONTRACT_LOCK_NOT_LISTED",
            "proof.artifacts",
            "contract-lock.json must be listed in proof.artifacts",
        ));
    }
    if !listed_paths.contains(&CHAIN_REL) {
        out.push(error(
            "RECEIPT_CHAIN_NOT_LISTED",
            "proof.artifacts",
            "receipt-chain.json must be listed in proof.artifacts",
        ));
    }

    let lock_doc = read_json_object(read_fn(LOCK_REL));
    if lock_doc.is_none() {
        out.push(error(
            "CONTRACT_LOCK_INVALID_JSON",
            LOCK_REL,
            "contract lock must be a UTF-8 JSON object",
        ));
    }
    let chain_doc = read_json_object(read_fn(CHAIN_REL));
    if chain_doc.is_none() {
        out.push(error(
            "RECEIPT_CHAIN_INVALID_JSON",
            CHAIN_REL,
            "receipt chain must be a UTF-8 JSON object",
        ));
    }
    let (lock_doc, chain_doc) = match (lock_doc, chain_doc) {
        (Some(lock_val), Some(chain_val)) => (lock_val, chain_val),
        _ => return,
    };
    let lock_map = lock_doc.as_object().expect("checked object");
    let chain_map = chain_doc.as_object().expect("checked object");

    let lock_digest = canonical_sha(&lock_doc);
    let contract_ref = if contract.is_object() {
        contract.clone()
    } else {
        json!({})
    };
    let expected_contract_sha = canonical_sha(&contract_ref);

    if lock_map.get("kind").and_then(Value::as_str) != Some(LOCK_KIND) {
        out.push(error("CONTRACT_LOCK_KIND", "contract_lock.kind", "must be contract-lock-v1"));
    }
    let c_sha = lock_map.get("contract_sha256");
    let c_sha_valid = is_sha(c_sha);
    if !c_sha_valid {
        out.push(error(
            "CONTRACT_LOCK_HASH_FORMAT",
            "contract_lock.contract_sha256",
            "must be sha256:<64 lowercase hex>",
        ));
    }
    if c_sha_valid && !same(c_sha, &Value::String(expected_contract_sha)) {
        out.push(error(
            "CONTRACT_LOCK_CONTRACT_MISMATCH",
            "contract_lock.contract_sha256",
            "locked contract_sha256 does not match contract.json",
        ));
    }
    let l_key = lock_map.get("signer_public_key");
    let l_key_ok = is_hex_value(l_key, 64);
    if !l_key_ok {
        out.push(error(
            "CONTRACT_LOCK_KEY_FORMAT",
            "contract_lock.signer_public_key",
            "must be 64 lowercase hex characters",
        ));
    }
    let l_sig = lock_map.get("signature");
    let l_sig_ok = is_hex_value(l_sig, 128);
    if !l_sig_ok {
        out.push(error(
            "CONTRACT_LOCK_SIGNATURE_FORMAT",
            "contract_lock.signature",
            "must be 128 lowercase hex characters",
        ));
    }
    if l_key_ok && l_sig_ok {
        let valid = verify_hex_signature(
            l_key.and_then(Value::as_str).unwrap_or(""),
            &crate::canonical_json(&body_without(lock_map, "signature")).into_bytes(),
            l_sig.and_then(Value::as_str).unwrap_or(""),
        );
        if !valid {
            out.push(error(
                "CONTRACT_LOCK_SIGNATURE_INVALID",
                "contract_lock.signature",
                "buyer Ed25519 signature over contract lock is invalid",
            ));
        }
    }

    if let Some(trusted) = trusted_keys {
        let matches_trusted = l_key
            .and_then(Value::as_str)
            .map(|key_text| trusted.iter().any(|item| item == key_text))
            .unwrap_or(false);
        if !matches_trusted {
            out.push(error(
                "CONTRACT_LOCK_UNTRUSTED_SIGNER",
                "contract_lock.signer_public_key",
                "contract lock signer is not in the caller's trusted buyer keys",
            ));
        }
    }

    if chain_map.get("kind").and_then(Value::as_str) != Some(CHAIN_KIND) {
        out.push(error("RECEIPT_CHAIN_KIND", "receipt_chain.kind", "must be receipt-chain-v1"));
    }
    if !same(chain_map.get("lock_sha256"), &Value::String(lock_digest.clone())) {
        out.push(error(
            "RECEIPT_CHAIN_LOCK_MISMATCH",
            "receipt_chain.lock_sha256",
            "receipt chain is not bound to the buyer contract lock",
        ));
    }

    let receipts_slice: &[Value] = match chain_map.get("receipts") {
        Some(Value::Array(items)) => items.as_slice(),
        _ => {
            out.push(error("RECEIPT_CHAIN_TYPE", "receipt_chain.receipts", "must be an array"));
            &empty_vec
        }
    };
    let receipts_is_list = matches!(chain_map.get("receipts"), Some(Value::Array(_)));
    if receipts_is_list && receipts_slice.is_empty() {
        out.push(error(
            "RECEIPT_CHAIN_EMPTY",
            "receipt_chain.receipts",
            "receipt chain must contain at least one receipt",
        ));
    }

    let empty_map = Map::new();
    let ledger_map = bundle
        .get("evidence_ledger")
        .and_then(Value::as_object)
        .unwrap_or(&empty_map);
    let empty_entries: Vec<Value> = Vec::new();
    let entries: &[Value] = match ledger_map.get("entries") {
        Some(Value::Array(items)) => items.as_slice(),
        _ => &empty_entries,
    };
    let mut evidence_hash_by_ref: BTreeMap<String, Value> = BTreeMap::new();
    for entry in entries {
        if let Some(entry_map) = entry.as_object() {
            if let Some(Value::String(reference)) = entry_map.get("source_ref") {
                if !evidence_hash_by_ref.contains_key(reference) {
                    let stored = entry_map.get("source_hash").cloned().unwrap_or(Value::Null);
                    evidence_hash_by_ref.insert(reference.clone(), stored);
                }
            }
        }
    }

    let mut expected_prev = lock_digest.clone();
    for (index, item_value) in receipts_slice.iter().enumerate() {
        let base_path = format!("receipt_chain.receipts[{index}]");
        let Some(item) = item_value.as_object() else {
            out.push(error("RECEIPT_TYPE", &base_path, "must be an object"));
            continue;
        };
        if !is_count(item.get("seq"), index + 1) {
            out.push(error(
                "RECEIPT_SEQ_MISMATCH",
                &format!("{base_path}.seq"),
                "seq must be consecutive from 1",
            ));
        }
        if !same(item.get("prev_hash"), &Value::String(expected_prev.clone())) {
            out.push(error(
                "RECEIPT_PREV_HASH_MISMATCH",
                &format!("{base_path}.prev_hash"),
                "prev_hash does not link to the previous receipt",
            ));
        }
        let rh = item.get("receipt_hash");
        let expected_rh = canonical_sha(&body_without(item, "receipt_hash"));
        if !matches!(rh.and_then(Value::as_str), Some(value) if value == expected_rh) {
            out.push(error(
                "RECEIPT_HASH_MISMATCH",
                &format!("{base_path}.receipt_hash"),
                "receipt_hash does not match canonical receipt body",
            ));
        }

        let p_path = item.get("payload_path");
        let (resolved, resolve_err) = resolve_fn(p_path.unwrap_or(&Value::Null));
        if let Some(message) = resolve_err {
            out.push(error("RECEIPT_PAYLOAD_UNSAFE", &format!("{base_path}.payload_path"), &message));
        } else if let Some(relative) = resolved {
            match read_fn(&relative) {
                None => out.push(error(
                    "RECEIPT_PAYLOAD_MISSING",
                    &format!("{base_path}.payload_path"),
                    "receipt payload file is not present in the proof bundle",
                )),
                Some(payload_bytes) => {
                    let actual_payload_sha = crate::sha256_prefixed(&payload_bytes);
                    let matches_hash = matches!(item.get("payload_sha256").and_then(Value::as_str), Some(value) if value == actual_payload_sha);
                    if !matches_hash {
                        out.push(error(
                            "RECEIPT_PAYLOAD_HASH_MISMATCH",
                            &format!("{base_path}.payload_sha256"),
                            "payload bytes do not match receipt payload_sha256",
                        ));
                    }
                }
            }
        }

        if let Some(reference) = p_path.and_then(Value::as_str) {
            if let Some(stored_ev) = evidence_hash_by_ref.get(reference) {
                let item_sha = item.get("payload_sha256");
                let matches_ev = matches!(
                    (item_sha.and_then(Value::as_str), stored_ev.as_str()),
                    (Some(left), Some(right)) if left == right
                );
                if !matches_ev {
                    out.push(error(
                        "RECEIPT_EVIDENCE_HASH_MISMATCH",
                        &format!("{base_path}.payload_sha256"),
                        "receipt payload_sha256 disagrees with evidence ledger source_hash",
                    ));
                }
            }
        }

        if is_sha(rh) {
            expected_prev = rh.and_then(Value::as_str).unwrap_or("").to_string();
        }
    }

    let Some(seal_value) = chain_map.get("seal").filter(|value| value.is_object()) else {
        out.push(error(
            "RECEIPT_SEAL_MISSING",
            "receipt_chain.seal",
            "buyer closing seal is required; seal with buyer private key before verification",
        ));
        return;
    };
    let seal = seal_value.as_object().expect("filtered object");

    if seal.get("kind").and_then(Value::as_str) != Some(SEAL_KIND) {
        out.push(error("RECEIPT_SEAL_KIND", "receipt_chain.seal.kind", "must be chain-seal-v1"));
    }
    let s_key = seal.get("signer_public_key");
    if !same(s_key, l_key.unwrap_or(&Value::Null)) {
        out.push(error(
            "RECEIPT_SEAL_SIGNER_MISMATCH",
            "receipt_chain.seal.signer_public_key",
            "seal signer must equal the contract lock buyer key",
        ));
    }
    if !is_count(seal.get("receipt_count"), receipts_slice.len()) {
        out.push(error(
            "RECEIPT_COUNT_MISMATCH",
            "receipt_chain.seal.receipt_count",
            "seal receipt_count does not match chain length",
        ));
    }
    let expected_head = receipts_slice
        .last()
        .and_then(Value::as_object)
        .and_then(|map| map.get("receipt_hash"))
        .and_then(Value::as_str)
        .unwrap_or("");
    if !same(seal.get("head_hash"), &Value::String(expected_head.to_string())) {
        out.push(error(
            "RECEIPT_HEAD_HASH_MISMATCH",
            "receipt_chain.seal.head_hash",
            "seal head_hash does not match the tail receipt_hash",
        ));
    }
    if !same(seal.get("lock_sha256"), &Value::String(lock_digest)) {
        out.push(error(
            "RECEIPT_SEAL_LOCK_MISMATCH",
            "receipt_chain.seal.lock_sha256",
            "seal lock_sha256 does not match the contract lock",
        ));
    }
    let s_sig = seal.get("signature");
    let s_key_ok = is_hex_value(s_key, 64);
    let s_sig_ok = is_hex_value(s_sig, 128);
    if s_key_ok && s_sig_ok {
        let valid = verify_hex_signature(
            s_key.and_then(Value::as_str).unwrap_or(""),
            &crate::canonical_json(&body_without(seal, "signature")).into_bytes(),
            s_sig.and_then(Value::as_str).unwrap_or(""),
        );
        if !valid {
            out.push(error(
                "RECEIPT_SEAL_SIGNATURE_INVALID",
                "receipt_chain.seal.signature",
                "buyer Ed25519 signature over chain seal is invalid",
            ));
        }
    }
}
