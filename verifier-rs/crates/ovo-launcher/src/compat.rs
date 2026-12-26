//! All 20 legacy command names dispatched natively in pure Rust (`RS-02`).
//! Cross-platform: uses Unix symlinks on Unix and `.cmd` dispatch wrappers on Windows.
use crate::mcp;
use crate::native;
use crate::paths::OvoLayout;
use serde_json::json;
use std::fs;
use std::path::Path;

pub const LEGACY_COMMANDS: &[&str] = &[
    "askovo", "askovo-mcp",
    "mkt", "growovo-mcp",
    "verovo", "verovo-ledger", "verovo-mcp",
    "folovo", "folovo-mcp",
    "360agent", "vidovo", "uep",
    "resovo", "resovo-mcp",
    "adovo", "adovo-mcp",
    "ovo-lab", "ovo-content", "ovo-eval", "ovo-telemetry",
];

pub fn dispatch_legacy(layout: &OvoLayout, name: &str, args: &[String]) -> Option<Result<u8, String>> {
    match name {
        "askovo-mcp" | "growovo-mcp" | "verovo-mcp" | "folovo-mcp" | "resovo-mcp" | "adovo-mcp" => {
            Some(mcp::run_mcp_stdio())
        }
        "askovo" => Some(native::cmd_askovo(args)),
        "mkt" => Some(native::cmd_growovo(layout, args)),
        "verovo" | "verovo-ledger" => {
            if matches!(args.first().map(String::as_str), Some("--help") | Some("-h")) {
                println!("usage: {name} <close|close-stream|close-csv> --input <FILE>");
                Some(Ok(0))
            } else {
                Some(native::cmd_verovo(args))
            }
        }
        "folovo" => Some(native::cmd_folovo(args)),
        "360agent" | "vidovo" | "uep" => {
            if matches!(args.first().map(String::as_str), Some("--help") | Some("-h")) {
                println!("usage: {name} <plan-cut|project|reproject-frame|seam-score> ...");
                Some(Ok(0))
            } else {
                Some(native::cmd_vidovo(args))
            }
        }
        "resovo" => Some(native::cmd_resovo(args)),
        "adovo" => {
            if matches!(args.first().map(String::as_str), Some("--help") | Some("-h")) {
                println!("usage: adovo <diagnose|audit-stream> --input <FILE>");
                Some(Ok(0))
            } else {
                Some(native::cmd_adovo(args))
            }
        }
        "ovo-lab" | "ovo-content" | "ovo-eval" | "ovo-telemetry" => {
            match args.first().map(String::as_str) {
                Some("check-delivery") => Some(native::cmd_verify_delivery(&args[1..])),
                Some("review-deck") if name == "ovo-content" || name == "ovo-lab" => {
                    let mut fwd = vec!["review-deck".to_string()];
                    fwd.extend_from_slice(&args[1..]);
                    Some(native::cmd_folovo(&fwd))
                }
                Some("parity") | Some("capabilities") if name == "ovo-eval" || name == "ovo-lab" => {
                    Some(native::cmd_eval(args))
                }
                Some("--version") | Some("-V") => {
                    println!("{name} {} (rust-native)", ovo_verify_core::VERSION);
                    Some(Ok(0))
                }
                None | Some("--help") | Some("-h") | Some("help") => {
                    println!(
                        "{}",
                        serde_json::to_string_pretty(&json!({
                            "command": name,
                            "runtime": "rust-native",
                            "supported_subcommands": ["check-delivery", "review-deck", "parity", "capabilities", "--version", "--help"],
                        }))
                        .unwrap()
                    );
                    Some(Ok(0))
                }
                Some(other) => Some(Err(format!(
                    "unknown {name} subcommand: {other} (supported: check-delivery, review-deck, parity, capabilities, --version, --help)"
                ))),
            }
        }
        _ => None,
    }
}

pub fn install_legacy_symlinks(target_dir: &Path) -> Result<Vec<String>, String> {
    let exe = std::env::current_exe().map_err(|e| format!("current_exe: {e}"))?;
    fs::create_dir_all(target_dir).map_err(|e| format!("mkdir {}: {e}", target_dir.display()))?;
    let mut created = Vec::new();
    for cmd in LEGACY_COMMANDS {
        #[cfg(unix)]
        {
            let link = target_dir.join(cmd);
            if link.exists() || link.symlink_metadata().is_ok() {
                let _ = fs::remove_file(&link);
            }
            std::os::unix::fs::symlink(&exe, &link)
                .map_err(|e| format!("symlink {}: {e}", link.display()))?;
        }
        #[cfg(not(unix))]
        {
            let wrapper = target_dir.join(format!("{cmd}.cmd"));
            let body = format!("@echo off\r\n\"{}\" compat {cmd} %*\r\n", exe.display());
            fs::write(&wrapper, body)
                .map_err(|e| format!("write {}: {e}", wrapper.display()))?;
        }
        created.push(cmd.to_string());
    }
    Ok(created)
}
