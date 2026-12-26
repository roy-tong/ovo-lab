//! All 20 legacy command names dispatched natively in pure Rust (`RS-02`).
use crate::mcp;
use crate::native;
use crate::paths::OvoLayout;
use serde_json::json;
use std::fs;
use std::os::unix::fs::symlink;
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
        "verovo" | "verovo-ledger" => Some(native::cmd_verovo(args)),
        "folovo" => Some(native::cmd_folovo(args)),
        "360agent" | "vidovo" | "uep" => Some(native::cmd_vidovo(args)),
        "resovo" => Some(native::cmd_resovo(args)),
        "adovo" => Some(native::cmd_adovo(args)),
        "ovo-lab" | "ovo-content" | "ovo-eval" | "ovo-telemetry" => {
            if args.first().map(String::as_str) == Some("check-delivery") {
                Some(native::cmd_verify_delivery(&args[1..]))
            } else {
                Some(Ok({
                    println!("{}", serde_json::to_string_pretty(&json!({
                        "command": name,
                        "runtime": "rust-native",
                        "supported_subcommands": ["check-delivery", "--version"],
                    })).unwrap());
                    0
                }))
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
        let link = target_dir.join(cmd);
        if link.exists() || link.symlink_metadata().is_ok() {
            let _ = fs::remove_file(&link);
        }
        symlink(&exe, &link).map_err(|e| format!("symlink {}: {e}", link.display()))?;
        created.push(cmd.to_string());
    }
    Ok(created)
}
