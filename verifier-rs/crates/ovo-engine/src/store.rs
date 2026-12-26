//! Content-addressed SHA-256 artifact store and atomic JSON persistence.
use ovo_verify_core::sha256_prefixed;
use std::fs;
use std::path::{Path, PathBuf};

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
