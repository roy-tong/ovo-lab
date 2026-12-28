//! Sealed Python 3.12 runtime bootstrapper and offline wheelhouse support.
use crate::paths::{find_product, user_home, OvoLayout, PRODUCTS};
use crate::shims::install_shims;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

pub const DEFAULT_PYTHON_VERSION: &str = "3.12";

pub fn sha256_file_hex(path: &Path) -> Result<String, String> {
    let bytes = fs::read(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    let mut hasher = Sha256::new();
    hasher.update(&bytes);
    let digest = hasher.finalize();
    let mut out = String::with_capacity(64);
    for b in digest {
        out.push_str(&format!("{b:02x}"));
    }
    Ok(out)
}

pub fn locate_uv() -> Option<PathBuf> {
    if let Some(val) = std::env::var_os("OVO_UV_BIN") {
        let p = PathBuf::from(val);
        if p.is_file() {
            return Some(p);
        }
    }
    let name = if cfg!(windows) { "uv.exe" } else { "uv" };
    let local_bin = user_home().join(".local").join("bin").join(name);
    if local_bin.is_file() {
        return Some(local_bin);
    }
    let cargo_bin = user_home().join(".cargo").join("bin").join(name);
    if cargo_bin.is_file() {
        return Some(cargo_bin);
    }
    if let Some(path_var) = std::env::var_os("PATH") {
        for dir in std::env::split_paths(&path_var) {
            let candidate = dir.join(name);
            if candidate.is_file() {
                return Some(candidate);
            }
        }
    }
    None
}

pub fn locate_python_fallback() -> Option<PathBuf> {
    let candidates = [
        user_home().join(".local/bin/python3.12"),
        user_home().join(".local/bin/python3.13"),
        PathBuf::from("/opt/homebrew/bin/python3.12"),
        PathBuf::from("/usr/local/bin/python3.12"),
        PathBuf::from("/usr/bin/python3"),
    ];
    for c in candidates {
        if c.is_file() {
            return Some(c);
        }
    }
    None
}

fn ensure_venv(layout: &OvoLayout, python_version: &str, offline: bool) -> Result<String, String> {
    if layout.venv_python().is_file() {
        return Ok("existing_venv".to_string());
    }
    layout.ensure_dirs()?;
    if let Some(uv) = locate_uv() {
        let mut cmd = Command::new(&uv);
        cmd.arg("venv")
            .arg(&layout.venv_dir)
            .arg("--python")
            .arg(python_version)
            .arg("--seed");
        if offline {
            cmd.arg("--offline");
        }
        let status = cmd.status().map_err(|e| format!("run uv venv: {e}"))?;
        if status.success() && layout.venv_python().is_file() {
            return Ok(format!("uv:{}", uv.display()));
        }
    }
    if let Some(py) = locate_python_fallback() {
        let status = Command::new(&py)
            .args(["-m", "venv", &layout.venv_dir.to_string_lossy()])
            .status()
            .map_err(|e| format!("run python -m venv: {e}"))?;
        if status.success() && layout.venv_python().is_file() {
            return Ok(format!("python_venv:{}", py.display()));
        }
    }
    Err("No uv or Python >=3.10 runtime available to bootstrap ~/.ovo/runtime/venv. Install uv or pass a local runtime bundle.".to_string())
}

/// Pure-Rust zero-Python installation (default for v4 `ovo install`):
/// installs the native `ovo` binary + all 20 legacy command aliases into `$OVO_HOME/bin`,
/// initializes the native state directory & SQLite WAL DB (on Unix), and never invokes Python/uv/pip.
pub fn install_native(layout: &OvoLayout, targets: &[String], json_out: bool) -> Result<u8, String> {
    let start = std::time::Instant::now();
    layout.ensure_dirs()?;

    let exe = std::env::current_exe().map_err(|e| format!("current_exe: {e}"))?;
    let bin_name = if cfg!(windows) { "ovo.exe" } else { "ovo" };
    let dest_exe = layout.bin_dir.join(bin_name);
    if dest_exe != exe {
        fs::copy(&exe, &dest_exe)
            .map_err(|e| format!("copy {} -> {}: {e}", exe.display(), dest_exe.display()))?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let _ = fs::set_permissions(&dest_exe, fs::Permissions::from_mode(0o755));
        }
    }

    let aliases = crate::compat::install_legacy_symlinks_to(&layout.bin_dir, &dest_exe)?;
    #[cfg(unix)]
    let db_initialized = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db")).is_ok();
    #[cfg(not(unix))]
    let db_initialized = false;

    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let payload = json!({
        "ok": true,
        "runtime": "rust-native",
        "python_used": false,
        "ovo_home": layout.home.display().to_string(),
        "bin_dir": layout.bin_dir.display().to_string(),
        "targets": if targets.is_empty() { vec!["all".to_string()] } else { targets.to_vec() },
        "aliases_created": aliases.len(),
        "sqlite_initialized": db_initialized,
        "unavailable_python_actions": [
            "adovo ledger reconcile",
            "adovo ledger profit-signals",
            "adovo apply-impact",
            "adovo mandate verify",
            "resovo impact",
            "verovo recalculate-period",
        ],
        "full_runtime_command": "ovo install all --legacy-python",
        "duration_ms": (elapsed_ms * 100.0).round() / 100.0,
    });
    if json_out {
        println!("{}", serde_json::to_string_pretty(&payload).unwrap());
    } else {
        println!(
            "ovo install complete ({:.1} ms, pure-Rust zero-Python): {} aliases -> {}",
            elapsed_ms,
            aliases.len(),
            layout.bin_dir.display()
        );
        println!("Python-backed period actions are unavailable in this mode; install them with `ovo install all --legacy-python`.");
    }
    Ok(0)
}

pub fn install_products(
    layout: &OvoLayout,
    targets: &[String],
    from_bundle: Option<&Path>,
    wheelhouse: Option<&Path>,
    manifest_path: Option<&Path>,
    offline: bool,
    json_out: bool,
) -> Result<u8, String> {
    let start = std::time::Instant::now();
    layout.ensure_dirs()?;

    let mut extracted_dir: Option<PathBuf> = None;
    let effective_wheelhouse: Option<PathBuf> = if let Some(bundle) = from_bundle {
        if !bundle.exists() {
            return Err(format!("offline bundle not found: {}", bundle.display()));
        }
        if bundle.is_dir() {
            Some(bundle.to_path_buf())
        } else {
            let dest = layout.cache_dir.join("bundle-extracted");
            let _ = fs::remove_dir_all(&dest);
            fs::create_dir_all(&dest).map_err(|e| format!("mkdir {}: {e}", dest.display()))?;
            let status = Command::new("tar")
                .args(["-xf", &bundle.to_string_lossy(), "-C", &dest.to_string_lossy()])
                .status()
                .map_err(|e| format!("extract bundle {}: {e}", bundle.display()))?;
            if !status.success() {
                return Err(format!("failed to extract bundle {}", bundle.display()));
            }
            extracted_dir = Some(dest.clone());
            Some(dest)
        }
    } else {
        wheelhouse.map(|p| p.to_path_buf())
    };

    let manifest: Option<Value> = if let Some(mp) = manifest_path {
        let text = fs::read_to_string(mp).map_err(|e| format!("read manifest: {e}"))?;
        let val: Value = serde_json::from_str(&text).map_err(|e| format!("parse manifest: {e}"))?;
        Some(val)
    } else {
        None
    };

    let py_ver = manifest
        .as_ref()
        .and_then(|m| m.get("python_version"))
        .and_then(Value::as_str)
        .unwrap_or(DEFAULT_PYTHON_VERSION);

    let venv_source = ensure_venv(layout, py_ver, offline || from_bundle.is_some())?;

    let mut selected_specs: Vec<String> = Vec::new();
    let want_all = targets.is_empty() || targets.iter().any(|t| t == "all");
    if want_all {
        selected_specs.push("ovo-lab".to_string());
        for p in PRODUCTS {
            selected_specs.push(p.package.to_string());
        }
    } else {
        for t in targets {
            if t == "ovo-lab" {
                selected_specs.push(t.clone());
            } else if let Some(spec) = find_product(t) {
                selected_specs.push(spec.package.to_string());
            } else {
                return Err(format!("unknown product: {t}"));
            }
        }
    }

    // Verify manifest SHA-256 digests when installing from a local wheelhouse.
    let mut verified_wheels = 0usize;
    if let (Some(wh), Some(m)) = (&effective_wheelhouse, &manifest) {
        if let Some(prods) = m.get("products").and_then(Value::as_object) {
            for pkg in &selected_specs {
                if let Some(entry) = prods.get(pkg) {
                    if let Some(expected_sha) = entry.get("wheel_sha256").and_then(Value::as_str) {
                        let prefix = pkg.replace('-', "_") + "-";
                        if let Ok(rd) = fs::read_dir(wh) {
                            for f in rd.flatten() {
                                let name = f.file_name().to_string_lossy().to_string();
                                if name.starts_with(&prefix) && name.ends_with(".whl") {
                                    let got = sha256_file_hex(&f.path())?;
                                    if got != expected_sha {
                                        return Err(format!(
                                            "SHA-256 mismatch for {name}: expected {expected_sha}, got {got}"
                                        ));
                                    }
                                    verified_wheels += 1;
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Install packages via uv pip (preferred) or venv pip.
    let mut installed_ok = true;
    let mut install_err = String::new();
    let is_offline = offline || from_bundle.is_some();
    if let Some(uv) = locate_uv() {
        let mut cmd = Command::new(&uv);
        cmd.arg("pip").arg("install").arg("--python").arg(layout.venv_python());
        if is_offline {
            cmd.arg("--offline").arg("--no-index");
        }
        if let Some(wh) = &effective_wheelhouse {
            cmd.arg("--find-links").arg(wh);
        }
        for pkg in &selected_specs {
            cmd.arg(pkg);
        }
        let out = cmd.output().map_err(|e| format!("uv pip install: {e}"))?;
        if !out.status.success() {
            installed_ok = false;
            install_err = String::from_utf8_lossy(&out.stderr).trim().to_string();
        }
    } else {
        let mut cmd = Command::new(layout.venv_python());
        cmd.args(["-m", "pip", "install", "--disable-pip-version-check"]);
        if is_offline {
            cmd.arg("--no-index");
        }
        if let Some(wh) = &effective_wheelhouse {
            cmd.arg("--find-links").arg(wh);
        }
        for pkg in &selected_specs {
            cmd.arg(pkg);
        }
        let out = cmd.output().map_err(|e| format!("pip install: {e}"))?;
        if !out.status.success() {
            installed_ok = false;
            install_err = String::from_utf8_lossy(&out.stderr).trim().to_string();
        }
    }

    let shims = install_shims(layout)?;
    let _ = extracted_dir;
    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;
    let payload = json!({
        "ok": installed_ok,
        "ovo_home": layout.home.display().to_string(),
        "venv_source": venv_source,
        "python_version": py_ver,
        "packages": selected_specs,
        "verified_wheels": verified_wheels,
        "shims_created": shims.len(),
        "offline": is_offline,
        "duration_ms": (elapsed_ms * 100.0).round() / 100.0,
        "error": if installed_ok { Value::Null } else { json!(install_err) }
    });
    if json_out {
        println!("{}", serde_json::to_string_pretty(&payload).unwrap());
    } else if installed_ok {
        println!(
            "ovo install complete ({:.0} ms): {} packages, {} shims -> {}",
            elapsed_ms,
            selected_specs.len(),
            shims.len(),
            layout.bin_dir.display()
        );
    } else {
        eprintln!("ovo install failed: {install_err}");
    }
    Ok(if installed_ok { 0 } else { 1 })
}

pub fn export_bundle(layout: &OvoLayout, out_path: &Path, wheelhouse: &Path) -> Result<u8, String> {
    if !wheelhouse.is_dir() {
        return Err(format!("wheelhouse dir not found: {}", wheelhouse.display()));
    }
    if let Some(parent) = out_path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|e| format!("mkdir: {e}"))?;
        }
    }
    let status = Command::new("tar")
        .args(["-czf", &out_path.to_string_lossy(), "-C", &wheelhouse.to_string_lossy(), "."])
        .status()
        .map_err(|e| format!("tar failed: {e}"))?;
    if !status.success() {
        return Err("tar export failed".to_string());
    }
    let digest = sha256_file_hex(out_path)?;
    let _ = layout;
    println!("exported {} (sha256:{digest})", out_path.display());
    Ok(0)
}
