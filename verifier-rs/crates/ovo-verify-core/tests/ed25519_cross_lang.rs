//! Cross-language strict Ed25519 equivalence: `ed25519-dalek` vs pure-Python stdlib.

use ed25519_dalek::{Signature, Signer, SigningKey, VerifyingKey};
use serde_json::{json, Value};
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

fn hex_lower(bytes: &[u8]) -> String {
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push_str(&format!("{byte:02x}"));
    }
    out
}

fn hex_decode(text: &str) -> Vec<u8> {
    (0..text.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&text[i..i + 2], 16).unwrap())
        .collect()
}

#[test]
fn python_stdlib_verify_matches_dalek_verify_strict_on_boundary_cases() {
    let mut cases: Vec<Value> = Vec::new();
    let l_bytes: [u8; 32] = {
        // Curve order L in little-endian 32 bytes.
        let l: u128 = 27742317777372353535851937790883648493u128;
        let mut out = [0u8; 32];
        out[16..].copy_from_slice(&l.to_le_bytes()[..16]);
        out
    };

    for index in 0..80u32 {
        let seed_hash = ovo_verify_core::sha256_prefixed(format!("seed-{index}").as_bytes());
        let raw_seed = hex_decode(&seed_hash[7..]);
        let mut seed_arr = [0u8; 32];
        seed_arr.copy_from_slice(&raw_seed);
        let signing_key = SigningKey::from_bytes(&seed_arr);
        let pub_bytes = signing_key.verifying_key().to_bytes();
        let message = format!("contract payload {index} 中文 é").into_bytes();
        let signature = signing_key.sign(&message).to_bytes();

        let cases_specs: Vec<Vec<u8>> = vec![
            signature.to_vec(),
            signature[..63].iter().cloned().chain(std::iter::once(signature[63] ^ 1)).collect(),
            {
                let mut s = signature;
                s[0] ^= 0x40;
                s.to_vec()
            },
            {
                let mut s = signature;
                s[10] ^= 0xff;
                s.to_vec()
            },
            {
                // Non-canonical S = S + L (mod 2^256)
                let mut s = signature;
                let mut carry = 0u16;
                for i in 0..32 {
                    let sum = s[32 + i] as u16 + l_bytes[i] as u16 + carry;
                    s[32 + i] = (sum & 0xff) as u8;
                    carry = sum >> 8;
                }
                s.to_vec()
            },
        ];
        for (j, sig) in cases_specs.iter().enumerate() {
            let vk = VerifyingKey::from_bytes(&pub_bytes).unwrap();
            let dalek_ok = vk.verify_strict(&message, &Signature::from_slice(sig).unwrap()).is_ok();
            let py_case = json!({
                "pub": hex_lower(&pub_bytes),
                "msg": hex_lower(&message),
                "sig": hex_lower(sig),
            });
            if j == 0 {
                assert!(dalek_ok, "dalek must verify its own signature");
            }
            cases.push(py_case);
            // store expected alongside in parallel map via message suffix not needed: collect expected below
        }
    }

    // Boundary keys and encodings
    let boundary_keys: Vec<Vec<u8>> = vec![
        vec![0u8; 32],
        vec![1u8] .into_iter().chain(std::iter::repeat(0u8).take(31)).collect(),
        {
            let mut id = vec![0u8; 32];
            id[0] = 1;
            id
        },
        {
            let mut q_le = vec![0xed; 32];
            q_le[31] = 0x7f;
            q_le
        },
    ];
    for key in &boundary_keys {
        for _ in 0..4 {
            let sig = [7u8; 64];
            cases.push(json!({
                "pub": hex_lower(key),
                "msg": hex_lower(b"boundary"),
                "sig": hex_lower(&sig),
            }));
        }
    }

    // Compute dalek expectations for every case and assemble a single batch.
    let mut expected: Vec<bool> = Vec::new();
    for c in &cases {
        let pub_vec = hex_decode(c["pub"].as_str().unwrap());
        let msg_vec = hex_decode(c["msg"].as_str().unwrap());
        let sig_vec = hex_decode(c["sig"].as_str().unwrap());
        let mut key_arr = [0u8; 32];
        key_arr.copy_from_slice(&pub_vec);
        let dalek_res = match VerifyingKey::from_bytes(&key_arr) {
            Ok(vk) => match Signature::from_slice(&sig_vec) {
                Ok(sig) => vk.verify_strict(&msg_vec, &sig).is_ok(),
                Err(_) => false,
            },
            Err(_) => false,
        };
        expected.push(dalek_res);
    }

    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let repo_root = manifest_dir.join("../../..").canonicalize().unwrap();
    let script = r#"
import json, sys
sys.path.insert(0, sys.argv[1])
from ovo_acceptance import ed25519
rows = json.load(sys.stdin)
out = []
for r in rows:
    out.append(ed25519.verify_hex(r["pub"], bytes.fromhex(r["msg"]), r["sig"]))
print(json.dumps(out))
"#;
    let mut child = Command::new("python3")
        .arg("-c")
        .arg(script)
        .arg(&repo_root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("spawn python3 for cross-language Ed25519 check");
    child
        .stdin
        .take()
        .unwrap()
        .write_all(serde_json::to_string(&cases).unwrap().as_bytes())
        .unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(
        output.status.success(),
        "python cross-check failed: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    let py_results: Vec<bool> = serde_json::from_slice(&output.stdout).unwrap();
    assert_eq!(py_results.len(), expected.len());
    for (index, (py, rs)) in py_results.iter().zip(expected.iter()).enumerate() {
        assert_eq!(py, rs, "case {index} diverged: python={py} rust(dalek)={rs}");
    }

    // Also check Python-generated signatures are accepted by dalek.
    let fixed_seed = hex_lower(&[42u8; 32]);
    let py_sign = Command::new("python3")
        .arg("-c")
        .arg("import sys; sys.path.insert(0, sys.argv[1]); from ovo_acceptance import ed25519; print(ed25519.sign_hex(sys.argv[2], b'cross-sign'))")
        .arg(&repo_root)
        .arg(&fixed_seed)
        .output()
        .unwrap();
    assert!(py_sign.status.success());
    let sig_hex = String::from_utf8(py_sign.stdout).unwrap().trim().to_string();
    let seed_arr = [42u8; 32];
    let sk = SigningKey::from_bytes(&seed_arr);
    let vk = VerifyingKey::from_bytes(&sk.verifying_key().to_bytes()).unwrap();
    let sig = Signature::from_slice(&hex_decode(&sig_hex)).unwrap();
    assert!(vk.verify_strict(b"cross-sign", &sig).is_ok());
}
