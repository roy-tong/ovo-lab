//! Unified `ovo doctor [--fix] [--json]` diagnostic and self-healing module.
use crate::paths::{OvoLayout, PRODUCTS};
use crate::runtime::locate_uv;
use crate::shims::install_shims;
use serde_json::{json, Value};
use std::path::PathBuf;

fn find_browser() -> Option<PathBuf> {
    let candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ];
    for c in candidates {
        let p = PathBuf::from(c);
        if p.is_file() {
            return Some(p);
        }
    }
    None
}

fn find_on_path(bin: &str) -> Option<PathBuf> {
    let name = if cfg!(windows) { format!("{bin}.exe") } else { bin.to_string() };
    std::env::var_os("PATH").and_then(|pv| {
        std::env::split_paths(&pv)
            .map(|d| d.join(&name))
            .find(|p| p.is_file())
    })
}

pub fn run_doctor(layout: &OvoLayout, fix: bool, json_out: bool) -> Result<u8, String> {
    let mut fixed: Vec<String> = Vec::new();
    if fix {
        let missing_dirs = !layout.home.is_dir()
            || !layout.bin_dir.is_dir()
            || !layout.workspaces_dir.is_dir()
            || PRODUCTS.iter().any(|p| !layout.workspace_for(p.id).is_dir());
        if missing_dirs {
            layout.ensure_dirs()?;
            fixed.push("created_missing_ovo_directories".to_string());
        }
        let missing_shims = PRODUCTS
            .iter()
            .flat_map(|p| p.cli_bins.iter().copied().chain(std::iter::once(p.mcp_bin)))
            .any(|b| !layout.shim_path(b).is_file());
        if missing_shims {
            let _ = install_shims(layout)?;
            fixed.push("rebuilt_missing_shims".to_string());
        }
    }

    let mut checks: Vec<Value> = Vec::new();
    checks.push(json!({
        "check": "ovo_home",
        "level": if layout.home.is_dir() { "ok" } else { "error" },
        "value": layout.home.display().to_string(),
        "detail": if layout.home.is_dir() { "" } else { "missing ~/.ovo directory; run ovo doctor --fix" }
    }));
    checks.push(json!({
        "check": "sealed_python",
        "level": if layout.venv_python().is_file() { "ok" } else { "warning" },
        "value": layout.venv_python().display().to_string(),
        "detail": if layout.venv_python().is_file() { "" } else { "sealed runtime venv not initialized; run ovo install all" }
    }));
    let uv = locate_uv();
    checks.push(json!({
        "check": "uv_bootstrapper",
        "level": if uv.is_some() { "ok" } else { "warning" },
        "value": uv.map(|p| p.display().to_string()).unwrap_or_else(|| "missing".to_string()),
        "detail": ""
    }));
    for p in PRODUCTS {
        let ok = p.cli_bins.iter().all(|b| layout.shim_path(b).is_file())
            && layout.workspace_for(p.id).is_dir();
        checks.push(json!({
            "check": format!("product:{}", p.id),
            "level": if ok { "ok" } else { "error" },
            "value": layout.workspace_for(p.id).display().to_string(),
            "detail": if ok { "" } else { "missing shim or workspace; run ovo doctor --fix" }
        }));
    }
    let browser = find_browser();
    let has_browser = browser.is_some();
    checks.push(json!({
        "check": "browser",
        "level": if has_browser { "ok" } else { "warning" },
        "value": browser.as_ref().map(|p| p.display().to_string()).unwrap_or_else(|| "not_found".to_string()),
        "detail": if has_browser { "" } else { "optional; needed only for CDP browser channels or visual QA" }
    }));
    let ffmpeg = find_on_path("ffmpeg");
    let has_ffmpeg = ffmpeg.is_some();
    checks.push(json!({
        "check": "ffmpeg",
        "level": if has_ffmpeg { "ok" } else { "warning" },
        "value": ffmpeg.as_ref().map(|p| p.display().to_string()).unwrap_or_else(|| "system_missing_use_bundled".to_string()),
        "detail": if has_ffmpeg { "" } else { "Vidovo/UEP falls back to bundled imageio-ffmpeg static binary" }
    }));

    let has_err = checks.iter().any(|c| c.get("level").and_then(Value::as_str) == Some("error"));
    let has_warn = checks.iter().any(|c| c.get("level").and_then(Value::as_str) == Some("warning"));
    let status = if has_err { "FAIL" } else if has_warn { "PASS_WITH_GAP" } else { "PASS" };
    let payload = json!({
        "schema": "ovo.preflight/1",
        "generated_at": "local",
        "status": status,
        "fixed": fixed,
        "checks": checks,
        "boundary": "Checks local ovo launcher, shims, workspaces, runtime, browser and ffmpeg availability; does not verify external accounts or live APIs."
    });
    if json_out {
        println!("{}", serde_json::to_string_pretty(&payload).unwrap());
    } else {
        println!("ovo doctor: {status}");
        for f in &fixed {
            println!("  [fixed] {f}");
        }
        for c in &checks {
            let lvl = c["level"].as_str().unwrap_or("?");
            let name = c["check"].as_str().unwrap_or("?");
            let val = c["detail"].as_str().filter(|s| !s.is_empty()).unwrap_or_else(|| c["value"].as_str().unwrap_or(""));
            println!("  - {name:<22} {lvl:<8} {val}");
        }
    }
    Ok(if has_err { 1 } else { 0 })
}
