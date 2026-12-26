//! Content-addressed SHA-256 artifact store and atomic JSON persistence.
use ovo_verify_core::{canonical_json, sha256_prefixed};
use serde_json::{json, Value};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};

pub const GENESIS_HASH: &str = "sha256:0000000000000000000000000000000000000000000000000000000000000000";

/// Append-only SHA-256 hash-chained WAL log with crash-tolerant replay.
pub struct WalLog {
    path: PathBuf,
}

impl WalLog {
    pub fn new(path: impl Into<PathBuf>) -> Self {
        Self { path: path.into() }
    }

    pub fn tail(&self) -> (u64, String) {
        let Ok(raw) = fs::read_to_string(&self.path) else {
            return (0, GENESIS_HASH.to_string());
        };
        let mut seq = 0u64;
        let mut hash = GENESIS_HASH.to_string();
        for line in raw.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            if let Ok(v) = serde_json::from_str::<Value>(trimmed) {
                if let (Some(s), Some(h)) = (v.get("seq").and_then(Value::as_u64), v.get("hash").and_then(Value::as_str)) {
                    seq = s;
                    hash = h.to_string();
                }
            }
        }
        (seq, hash)
    }

    pub fn append(&self, event: &str, payload: Value) -> Result<Value, String> {
        if let Some(parent) = self.path.parent() {
            fs::create_dir_all(parent).map_err(|e| format!("mkdir {}: {e}", parent.display()))?;
        }
        let (last_seq, prev_hash) = self.tail();
        let seq = last_seq + 1;
        let body = json!({
            "seq": seq,
            "prev_hash": prev_hash,
            "event": event,
            "payload": payload,
        });
        let hash = sha256_prefixed(canonical_json(&body).as_bytes());
        let mut entry = body;
        entry.as_object_mut().unwrap().insert("hash".to_string(), json!(hash));

        let mut file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&self.path)
            .map_err(|e| format!("open wal: {e}"))?;
        writeln!(file, "{}", serde_json::to_string(&entry).unwrap())
            .map_err(|e| format!("write wal: {e}"))?;
        file.sync_data().map_err(|e| format!("fsync wal: {e}"))?;
        Ok(entry)
    }

    pub fn verify_chain(&self) -> Value {
        let Ok(raw) = fs::read_to_string(&self.path) else {
            return json!({"status": "PASS", "entries": 0, "tail_hash": GENESIS_HASH, "tampered_line": null});
        };
        let mut prev = GENESIS_HASH.to_string();
        let mut count = 0u64;
        for (idx, line) in raw.lines().enumerate() {
            let line_no = idx + 1;
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            let Ok(v) = serde_json::from_str::<Value>(trimmed) else {
                return json!({"status": "FAIL", "entries": count, "tampered_line": line_no, "reason": "invalid_json"});
            };
            let Some(mut obj) = v.as_object().cloned() else {
                return json!({"status": "FAIL", "entries": count, "tampered_line": line_no, "reason": "not_object"});
            };
            let stored_hash = obj.remove("hash").and_then(|h| h.as_str().map(str::to_string)).unwrap_or_default();
            let got_prev = obj.get("prev_hash").and_then(Value::as_str).unwrap_or("");
            let got_seq = obj.get("seq").and_then(Value::as_u64).unwrap_or(0);
            if got_seq != count + 1 {
                return json!({"status": "FAIL", "entries": count, "tampered_line": line_no, "reason": "seq_gap"});
            }
            if got_prev != prev {
                return json!({"status": "FAIL", "entries": count, "tampered_line": line_no, "reason": "prev_hash_mismatch"});
            }
            let expected = sha256_prefixed(canonical_json(&Value::Object(obj)).as_bytes());
            if stored_hash != expected {
                return json!({"status": "FAIL", "entries": count, "tampered_line": line_no, "reason": "hash_mismatch"});
            }
            prev = stored_hash;
            count += 1;
        }
        json!({"status": "PASS", "entries": count, "tail_hash": prev, "tampered_line": null})
    }
}

pub fn atomic_write(path: &Path, bytes: &[u8]) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("mkdir {}: {e}", parent.display()))?;
    }
    let tmp = path.with_extension(format!(
        "{}.tmp.{}",
        path.extension().and_then(|s| s.to_str()).unwrap_or("dat"),
        std::process::id()
    ));
    fs::write(&tmp, bytes).map_err(|e| format!("write {}: {e}", tmp.display()))?;
    fs::rename(&tmp, path).map_err(|e| format!("rename {}: {e}", path.display()))?;
    Ok(())
}

pub struct ArtifactStore {
    root: PathBuf,
}

impl ArtifactStore {
    pub fn new(root: impl Into<PathBuf>) -> Self {
        Self { root: root.into() }
    }

    pub fn put(&self, bytes: &[u8]) -> Result<String, String> {
        let digest = sha256_prefixed(bytes);
        let hex = digest.strip_prefix("sha256:").unwrap_or(&digest);
        let dest = self.root.join(&hex[..2]).join(hex);
        if !dest.is_file() {
            atomic_write(&dest, bytes)?;
        }
        Ok(digest)
    }

    pub fn get(&self, digest: &str) -> Result<Vec<u8>, String> {
        let hex = digest.strip_prefix("sha256:").unwrap_or(digest);
        if hex.len() != 64 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err("invalid sha256 digest".to_string());
        }
        let path = self.root.join(&hex[..2]).join(hex);
        let data = fs::read(&path).map_err(|e| format!("read artifact {digest}: {e}"))?;
        if sha256_prefixed(&data) != format!("sha256:{hex}") {
            return Err(format!("artifact digest mismatch for {digest}"));
        }
        Ok(data)
    }
}
