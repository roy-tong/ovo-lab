//! Where proof-bundle documents come from.
//!
//! `proof.py` reads six documents and every artifact from a directory. This
//! crate takes the same documents through a trait instead, so the file tree,
//! an in-memory map (tests, CI) and a browser (wasm) run the same verification
//! code. [`FsSource`] reproduces the Python path rules, including the
//! symlink-escape check; [`MemSource`] has no symlinks, so its check is lexical.

use crate::py;
use std::collections::BTreeMap;
use std::path::{Component, Path, PathBuf};

/// Documents and artifacts the verifier reads, resolved relative to a bundle.
pub trait BundleSource {
    /// How this source names a document in error output.
    ///
    /// The Python implementation prints an absolute path here; a file source
    /// matches that, and an in-memory source names the relative path.
    fn display(&self, rel: &str) -> String;

    /// Whether `rel` names an existing regular file inside the bundle.
    fn is_file(&self, rel: &str) -> bool;

    /// Bytes of `rel`, or a message fit for an `INVALID_JSON` finding.
    fn read(&self, rel: &str) -> Result<Vec<u8>, String>;

    /// Validate a document-recorded path and return the relative form to read.
    ///
    /// `Err` carries the message for an `UNSAFE_PATH` finding, matching the
    /// `ValueError` text `_safe_path` raises.
    fn resolve(&self, value: &str) -> Result<String, String>;
}

fn unsafe_message() -> String {
    "path must stay inside the proof bundle".to_string()
}

/// A root that could not be canonicalised, made absolute against the working
/// directory so containment can still be decided.
fn absolute_root(root: &Path) -> PathBuf {
    if root.is_absolute() {
        return root.to_path_buf();
    }
    match std::env::current_dir() {
        Ok(cwd) => cwd.join(root),
        Err(_) => root.to_path_buf(),
    }
}

/// Reject absolute paths and `..` before any filesystem resolution.
///
/// Pure lexical checks: on bare `wasm32-unknown-unknown` `Path::is_absolute`
/// returns false even for `/etc/hosts` (fallback `is_absolute` requires a path
/// prefix that only Windows has), which silently turned unsafe absolute paths
/// into relative lookups in browser WASM. Never rely on platform `Path` cfg here.
fn lexical_check(value: &str) -> Result<(), String> {
    if py::strip(value).is_empty() {
        return Err("path must be a non-empty relative string".to_string());
    }
    let path = Path::new(value);
    if value.starts_with('/') || path.is_absolute() {
        return Err(unsafe_message());
    }
    if value.split('/').any(|part| part == "..") {
        return Err(unsafe_message());
    }
    for component in path.components() {
        if matches!(component, Component::ParentDir) {
            return Err(unsafe_message());
        }
    }
    Ok(())
}

/// A proof bundle on a real file tree.
#[derive(Debug, Clone)]
pub struct FsSource {
    root: PathBuf,
}

impl FsSource {
    pub fn new(root: impl Into<PathBuf>) -> Self {
        Self { root: root.into() }
    }

    fn absolute(&self, rel: &str) -> PathBuf {
        // `Path(".").join("x")` renders as "./x" where Python's `Path(".")/"x"`
        // renders as "x"; the difference would show up in every finding that
        // names a file, so the root is dropped when it adds nothing.
        if self.root == Path::new(".") || self.root.as_os_str().is_empty() {
            return PathBuf::from(rel);
        }
        self.root.join(rel)
    }
}

impl BundleSource for FsSource {
    fn display(&self, rel: &str) -> String {
        self.absolute(rel).to_string_lossy().to_string()
    }

    fn is_file(&self, rel: &str) -> bool {
        match self.resolve(rel) {
            Ok(rel) => self.absolute(&rel).is_file(),
            Err(_) => false,
        }
    }

    fn read(&self, rel: &str) -> Result<Vec<u8>, String> {
        let path = self.absolute(rel);
        match std::fs::read(&path) {
            Ok(bytes) => Ok(bytes),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                Err(format!("file not found: {}", path.to_string_lossy()))
            }
            Err(error) => Err(format!("{}: {}", path.to_string_lossy(), error)),
        }
    }

    /// Mirrors `_safe_path`: lexical rejection, then `resolve()` containment.
    fn resolve(&self, value: &str) -> Result<String, String> {
        lexical_check(value)?;
        // Python compares `(root / value).resolve()` against `root.resolve()`.
        // `Path.resolve()` does not require the file to exist: a missing path
        // still comes back absolute. `canonicalize()` does require it, so the
        // root is resolved once and the value joined onto it, which leaves an
        // absolute candidate either way. Comparing an unresolved relative path
        // against an absolute root is what reported UNSAFE_PATH for files that
        // are merely absent.
        let root = match self.root.canonicalize() {
            Ok(path) => path,
            Err(_) => absolute_root(&self.root),
        };
        let candidate = root.join(value);
        let resolved = candidate.canonicalize().unwrap_or(candidate);
        if resolved != root && !resolved.starts_with(&root) {
            return Err(unsafe_message());
        }
        Ok(value.to_string())
    }
}

/// A proof bundle held in memory — tests, CI and the wasm module.
#[derive(Debug, Clone, Default)]
pub struct MemSource {
    files: BTreeMap<String, Vec<u8>>,
}

impl MemSource {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn insert_text(&mut self, rel: &str, text: impl Into<String>) {
        self.files.insert(rel.to_string(), text.into().into_bytes());
    }

    pub fn insert_bytes(&mut self, rel: &str, bytes: Vec<u8>) {
        self.files.insert(rel.to_string(), bytes);
    }

    pub fn is_empty(&self) -> bool {
        self.files.is_empty()
    }
}

impl BundleSource for MemSource {
    fn display(&self, rel: &str) -> String {
        rel.to_string()
    }

    fn is_file(&self, rel: &str) -> bool {
        match self.resolve(rel) {
            Ok(rel) => self.files.contains_key(&rel),
            Err(_) => false,
        }
    }

    fn read(&self, rel: &str) -> Result<Vec<u8>, String> {
        match self.files.get(rel) {
            Some(bytes) => Ok(bytes.clone()),
            None => Err(format!("file not found: {rel}")),
        }
    }

    fn resolve(&self, value: &str) -> Result<String, String> {
        lexical_check(value)?;
        Ok(value.to_string())
    }
}

/// A document read from a source, or the finding that replaces it.
pub fn read_json(
    source: &dyn BundleSource,
    rel: &str,
    errors: &mut Vec<serde_json::Value>,
) -> serde_json::Value {
    let payload = match source.read(rel) {
        Ok(bytes) => bytes,
        Err(message) => {
            errors.push(finding("INVALID_JSON", &source.display(rel), &message));
            return serde_json::json!({});
        }
    };
    let text = match String::from_utf8(payload) {
        Ok(text) => text,
        Err(_) => {
            errors.push(finding(
                "INVALID_JSON",
                &source.display(rel),
                "must be UTF-8 text",
            ));
            return serde_json::json!({});
        }
    };
    match serde_json::from_str::<serde_json::Value>(&text) {
        Ok(value) if value.is_object() => value,
        Ok(_) => {
            errors.push(finding(
                "INVALID_JSON",
                &source.display(rel),
                &format!("{} must contain one JSON object", source.display(rel)),
            ));
            serde_json::json!({})
        }
        Err(error) => {
            errors.push(finding(
                "INVALID_JSON",
                &source.display(rel),
                &format!("{} is not valid JSON: {error}", source.display(rel)),
            ));
            serde_json::json!({})
        }
    }
}

fn finding(code: &str, path: &str, message: &str) -> serde_json::Value {
    serde_json::json!({"code": code, "path": path, "message": message})
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lexical_check_rejects_escapes() {
        assert!(lexical_check("").is_err());
        assert!(lexical_check("   ").is_err());
        assert!(lexical_check("/etc/passwd").is_err());
        assert!(lexical_check("../outside.json").is_err());
        assert!(lexical_check("artifacts/../bundle.json").is_err());
        assert!(lexical_check("artifacts/report.pdf").is_ok());
    }

    #[test]
    fn mem_source_reads_and_misses() {
        let mut source = MemSource::new();
        source.insert_text("bundle.json", "{}");
        assert!(source.is_file("bundle.json"));
        assert_eq!(source.read("bundle.json").unwrap(), b"{}".to_vec());
        assert_eq!(
            source.read("missing.json").unwrap_err(),
            "file not found: missing.json"
        );
    }
}
