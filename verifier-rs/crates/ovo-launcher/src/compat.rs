//! All 20 legacy command names dispatched natively in pure Rust (`RS-02`) into the 3+1 engines:
//! - `mkt` / `growovo` / `growovo-mcp` -> `adovo`
//! - `askovo` / `folovo` / `askovo-mcp` / `folovo-mcp` -> `resovo`
//! - `verovo` / `verovo-ledger` / `verovo-mcp` -> `verovo`
//! - `vidovo` / `uep` / `360agent` -> `vidovo`
//! Cross-platform: uses relative Unix symlinks on Unix and `.cmd` dispatch wrappers on Windows.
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

/// Additional canonical 3+1 MCP command alias installed alongside the 20 legacy aliases.
pub const CANONICAL_EXTRA_COMMANDS: &[&str] = &["vidovo-mcp"];

pub fn dispatch_legacy(layout: &OvoLayout, name: &str, args: &[String]) -> Option<Result<u8, String>> {
    let full_profile = args
        .windows(2)
        .find(|w| w[0] == "--profile")
        .map(|w| w[1].eq_ignore_ascii_case("full"))
        .unwrap_or(false);
    match name {
        // Legacy & canonical MCP binaries forward transparently to the 4 canonical 3+1 MCP scopes:
        "askovo-mcp" | "folovo-mcp" | "resovo-mcp" => {
            Some(mcp::run_mcp_stdio_for_product_with_profile(Some("resovo"), full_profile))
        }
        "growovo-mcp" | "adovo-mcp" => {
            Some(mcp::run_mcp_stdio_for_product_with_profile(Some("adovo"), full_profile))
        }
        "verovo-mcp" => Some(mcp::run_mcp_stdio_for_product_with_profile(Some("verovo"), full_profile)),
        "vidovo-mcp" => Some(mcp::run_mcp_stdio_for_product_with_profile(Some("vidovo"), full_profile)),

        // Legacy CLI binaries forward transparently to the 4 canonical 3+1 domain engines:
        "mkt" | "growovo" | "adovo" => {
            if matches!(args.first().map(String::as_str), Some("--help") | Some("-h")) {
                println!("usage: {name} <diagnose|run-audit|audit-stream|project-angles|pdp-gate|check-dna|geo-holdout|fx-consolidate|rebalance|serve|search|strategy-search|quota-check|cycle-feasibility|cycle-postmortem|preflight|check-content|agent-dist|funnel|activation|winback|cycle-check|adapt|landing-gate|retainer-plan|export-proof> ...");
                Some(Ok(0))
            } else {
                Some(native::cmd_adovo(layout, args))
            }
        }
        "askovo" | "folovo" | "resovo" => {
            if matches!(args.first().map(String::as_str), Some("--help") | Some("-h")) {
                println!("usage: {name} <init|study-init|upsert-claim|episode-budget|save-checkpoint|propagate|diff-checkpoints|checkpoint-progress|release-gate|fact-pack|deliver-pack|handoff|economics|register-failure|decompose|verify-study|deliver-study|chain|pricing|mvp-behavior|churn|intel-delta|add-signal|add-source|save-chain|deliver-formal|start|add-evidence|context|approve|status|polish-parity|route|compile-pack|check-urls|check-hygiene|export-html|export-deck|export-pdf|export-docx|export-pptx|review-deck|visual-spec|asset-manifest|export-proof> ...");
                Some(Ok(0))
            } else {
                Some(native::cmd_resovo_with_hint(args, Some(name)))
            }
        }
        "verovo" | "verovo-ledger" => {
            if matches!(args.first().map(String::as_str), Some("--help") | Some("-h")) {
                println!("usage: {name} <close|run-close|close-stream|close-csv|close-join|cpao|pool-settle|route-bench|content-audit|verify-proof|verify-delivery|export-proof> ...");
                Some(Ok(0))
            } else {
                Some(native::cmd_verovo(args))
            }
        }
        "360agent" | "vidovo" | "uep" => {
            if args.first().map(String::as_str) == Some("mcp") {
                Some(mcp::run_mcp_stdio_for_product_with_profile(Some("vidovo"), full_profile))
            } else if matches!(args.first().map(String::as_str), Some("--help") | Some("-h")) {
                println!("usage: {name} <mcp|plan-cut|project|reproject-frame|seam-score|probe-mp4|generate-test-mp4|render-mp4|render-segmented|export-nle|verify-nle|export-proof> ...");
                Some(Ok(0))
            } else {
                Some(native::cmd_vidovo(args))
            }
        }
        "ovo-lab" | "ovo-content" | "ovo-eval" | "ovo-telemetry" => {
            match args.first().map(String::as_str) {
                Some("check-delivery") => Some(native::cmd_verify_delivery(&args[1..])),
                Some("review-deck") if name == "ovo-content" || name == "ovo-lab" => {
                    let mut fwd = vec!["review-deck".to_string()];
                    fwd.extend_from_slice(&args[1..]);
                    Some(native::cmd_resovo(&fwd))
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
                            "architecture": "3+1 (adovo, verovo, resovo, vidovo)",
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
    install_legacy_symlinks_to(target_dir, &exe)
}

/// Install all 20 legacy command aliases in `target_dir` pointing to `target_bin`.
/// When `target_bin` lives directly inside `target_dir` (e.g. `$OVO_HOME/bin/ovo`),
/// Unix symlinks use a relative filename (`"ovo"`) so moving or deleting the
/// original downloaded installer never breaks any alias.
pub fn install_legacy_symlinks_to(target_dir: &Path, target_bin: &Path) -> Result<Vec<String>, String> {
    fs::create_dir_all(target_dir).map_err(|e| format!("mkdir {}: {e}", target_dir.display()))?;
    let link_target: std::path::PathBuf = if target_bin.parent() == Some(target_dir) {
        target_bin
            .file_name()
            .map(std::path::PathBuf::from)
            .unwrap_or_else(|| target_bin.to_path_buf())
    } else {
        target_bin.to_path_buf()
    };
    let mut created = Vec::new();
    for cmd in LEGACY_COMMANDS.iter().chain(CANONICAL_EXTRA_COMMANDS.iter()) {
        #[cfg(unix)]
        {
            let link = target_dir.join(cmd);
            if link.exists() || link.symlink_metadata().is_ok() {
                let _ = fs::remove_file(&link);
            }
            std::os::unix::fs::symlink(&link_target, &link)
                .map_err(|e| format!("symlink {}: {e}", link.display()))?;
        }
        #[cfg(not(unix))]
        {
            let wrapper = target_dir.join(format!("{cmd}.cmd"));
            let body = if target_bin.parent() == Some(target_dir) {
                format!("@echo off\r\n\"%~dp0{}\" compat {cmd} %*\r\n", link_target.display())
            } else {
                format!("@echo off\r\n\"{}\" compat {cmd} %*\r\n", target_bin.display())
            };
            fs::write(&wrapper, body)
                .map_err(|e| format!("write {}: {e}", wrapper.display()))?;
        }
        created.push(cmd.to_string());
    }
    Ok(created)
}
