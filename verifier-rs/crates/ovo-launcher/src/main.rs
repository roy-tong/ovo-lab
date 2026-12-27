//! `ovo` — zero-environment pure-Rust assembly CLI & MCP server for OVO Lab.
#![recursion_limit = "512"]
mod capabilities;
mod compat;
mod connect;
mod doctor;
mod executor;
mod mcp;
mod native;
mod paths;
mod runtime;
mod shims;

use crate::paths::OvoLayout;
use ovo_verify_core::{model, proof, source::FsSource, VERSION};
use std::path::PathBuf;
use std::process::ExitCode;

fn usage() -> String {
    format!(
        "ovo {VERSION} — OVO Lab native Rust CLI & MCP server (3 Core Mainlines + 1 Creator Track)\n\
         \n\
         usage:\n  \
         ovo mcp [--product adovo|verovo|resovo|vidovo]\n  \
         ovo adovo <diagnose|run-audit|search|preflight|quota-check|winback|adapt|pdp-gate|rebalance|serve|...> ...\n  \
         ovo verovo <close|run-close|close-join|cpao|pool-settle|route-bench|content-audit|verify-proof|verify-delivery|...> ...\n  \
         ovo resovo <init|decompose|save-chain|deliver-formal|route|compile-pack|export-pdf|export-docx|export-pptx|review-deck|release-gate|...> ...\n  \
         ovo vidovo <mcp|plan-cut|project|probe-mp4|render-mp4|render-segmented|export-nle|verify-nle|...> ...\n  \
         ovo experience <stats|search|catalog|add|ingest|retract|embed-info>\n  \
         ovo session <open|check|commit|observe|execute|lineage>\n  \
         ovo install [all|adovo|verovo|resovo|vidovo] [--json]\n  \
         ovo connect [--host NAME]... [--profile task|full] [--auto] [--disconnect] [--verify-only] [--skip-handshake] [--json]\n  \
         ovo doctor [--fix] [--json]\n  \
         ovo verify <validate|bundle|proof|ledger|usage|delivery|registry> <PATH> [--kind KIND] [--json]\n  \
         ovo compat <LEGACY_CMD> [args...]\n"
    )
}

fn main() -> ExitCode {
    let raw_args: Vec<String> = std::env::args().collect();
    let invoked = raw_args
        .first()
        .and_then(|p| std::path::Path::new(p).file_name())
        .and_then(|n| n.to_str())
        .unwrap_or("ovo")
        .trim_end_matches(".exe");
    let args: Vec<String> = raw_args.iter().skip(1).cloned().collect();
    let layout = OvoLayout::resolve();
    let res = if invoked != "ovo" {
        compat::dispatch_legacy(&layout, invoked, &args)
            .unwrap_or_else(|| dispatch(&args))
    } else {
        dispatch(&args)
    };
    match res {
        Ok(code) => ExitCode::from(code),
        Err(msg) => {
            eprintln!("ERROR: {msg}");
            ExitCode::from(2)
        }
    }
}

fn dispatch(args: &[String]) -> Result<u8, String> {
    let Some(cmd) = args.first() else {
        println!("{}", usage());
        return Ok(0);
    };
    let layout = OvoLayout::resolve();
    match cmd.as_str() {
        "--version" | "-V" | "version" => {
            println!("ovo {VERSION}");
            Ok(0)
        }
        "--help" | "-h" | "help" => {
            println!("{}", usage());
            Ok(0)
        }
        "shims" => {
            let list = shims::install_shims(&layout)?;
            println!("installed {} shims in {}", list.len(), layout.bin_dir.display());
            Ok(0)
        }
        "run" => {
            let bin = args.get(1).ok_or_else(|| "run requires a binary name".to_string())?;
            shims::exec_in_runtime(&layout, bin, &args[2..])
        }
        "doctor" => {
            let fix = args.iter().any(|a| a == "--fix");
            let json_out = args.iter().any(|a| a == "--json");
            doctor::run_doctor(&layout, fix, json_out)
        }
        "install" => cmd_install(&layout, &args[1..]),
        "bundle" => cmd_bundle(&layout, &args[1..]),
        "connect" => cmd_connect(&layout, &args[1..]),
        "verify" => cmd_verify(&args[1..]),
        "mcp" => {
            let prod = args
                .windows(2)
                .find(|w| w[0] == "--product")
                .map(|w| w[1].as_str());
            let full_profile = args
                .windows(2)
                .find(|w| w[0] == "--profile")
                .map(|w| w[1].eq_ignore_ascii_case("full"))
                .unwrap_or(false);
            mcp::run_mcp_stdio_for_product_with_profile(prod, full_profile)
        }
        "experience" => native::cmd_experience(&layout, &args[1..]),
        "session" => native::cmd_session(&layout, &args[1..]),
        "adovo" => native::cmd_adovo(&layout, &args[1..]),
        "verovo" => native::cmd_verovo(&args[1..]),
        "resovo" => native::cmd_resovo(&args[1..]),
        "vidovo" => native::cmd_vidovo(&args[1..]),
        "growovo" | "mkt" => Err(format!(
            "top-level '{cmd}' was consolidated into 'ovo adovo' (3+1 architecture); use 'ovo adovo ...' or legacy alias 'mkt' / 'ovo compat {cmd}'"
        )),
        "askovo" | "folovo" => Err(format!(
            "top-level '{cmd}' was consolidated into 'ovo resovo' (3+1 architecture); use 'ovo resovo ...' or legacy alias '{cmd}' / 'ovo compat {cmd}'"
        )),
        "wal" => native::cmd_wal(&args[1..]),
        "db" => native::cmd_db(&layout, &args[1..]),
        "auth" => native::cmd_auth_verify(&layout, &args[1..]),
        "eval" => native::cmd_eval(&args[1..]),
        "audit-cross-border" => native::cmd_audit_cross_border(&args[1..]),
        "compat" => {
            let cmd = args.get(1).ok_or("usage: ovo compat <LEGACY_CMD> [args...]")?;
            compat::dispatch_legacy(&layout, cmd, &args[2..])
                .ok_or_else(|| format!("unknown legacy command: {cmd}"))?
        }
        "install-aliases" => {
            let dir = args
                .get(1)
                .map(PathBuf::from)
                .unwrap_or_else(|| layout.bin_dir.clone());
            let list = compat::install_legacy_symlinks(&dir)?;
            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::json!({
                    "target_dir": dir.display().to_string(),
                    "aliases_installed": list.len(),
                    "commands": list,
                }))
                .unwrap()
            );
            Ok(0)
        }
        other => Err(format!("unknown subcommand: {other}\n\n{}", usage())),
    }
}

fn cmd_install(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    let mut targets = Vec::new();
    let mut from_bundle: Option<PathBuf> = None;
    let mut wheelhouse: Option<PathBuf> = None;
    let mut manifest: Option<PathBuf> = None;
    let mut offline = false;
    let mut legacy_python = false;
    let mut json_out = false;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--from-bundle" => {
                i += 1;
                from_bundle = Some(PathBuf::from(args.get(i).ok_or("--from-bundle needs a path")?));
            }
            "--wheelhouse" => {
                i += 1;
                wheelhouse = Some(PathBuf::from(args.get(i).ok_or("--wheelhouse needs a dir")?));
            }
            "--manifest" => {
                i += 1;
                manifest = Some(PathBuf::from(args.get(i).ok_or("--manifest needs a file")?));
            }
            "--offline" => offline = true,
            "--legacy-python" => legacy_python = true,
            "--json" => json_out = true,
            v if v.starts_with('-') => return Err(format!("unknown install flag: {v}")),
            v => targets.push(v.to_string()),
        }
        i += 1;
    }
    if !legacy_python && from_bundle.is_none() && wheelhouse.is_none() {
        return runtime::install_native(layout, &targets, json_out);
    }
    runtime::install_products(
        layout,
        &targets,
        from_bundle.as_deref(),
        wheelhouse.as_deref(),
        manifest.as_deref(),
        offline,
        json_out,
    )
}

fn cmd_bundle(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    if args.first().map(String::as_str) != Some("export") {
        return Err("usage: ovo bundle export --wheelhouse DIR --out FILE".to_string());
    }
    let mut wheelhouse: Option<PathBuf> = None;
    let mut out: Option<PathBuf> = None;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--wheelhouse" => {
                i += 1;
                wheelhouse = Some(PathBuf::from(args.get(i).ok_or("--wheelhouse needs a dir")?));
            }
            "--out" => {
                i += 1;
                out = Some(PathBuf::from(args.get(i).ok_or("--out needs a path")?));
            }
            v => return Err(format!("unknown bundle flag: {v}")),
        }
        i += 1;
    }
    runtime::export_bundle(
        layout,
        &out.ok_or("--out is required")?,
        &wheelhouse.ok_or("--wheelhouse is required")?,
    )
}

fn cmd_connect(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    let mut hosts = Vec::new();
    let mut profile = "task".to_string();
    let mut auto = false;
    let mut disconnect = false;
    let mut verify_only = false;
    let mut skip_handshake = false;
    let mut json_out = false;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--host" => {
                i += 1;
                hosts.push(args.get(i).ok_or("--host needs a name")?.clone());
            }
            "--profile" => {
                i += 1;
                let v = args.get(i).ok_or("--profile needs task|full")?;
                if v != "task" && v != "full" {
                    return Err(format!("invalid profile: {v} (expected task|full)"));
                }
                profile = v.clone();
            }
            "--auto" => auto = true,
            "--disconnect" => disconnect = true,
            "--verify-only" => verify_only = true,
            "--skip-handshake" => skip_handshake = true,
            "--json" => json_out = true,
            v => return Err(format!("unknown connect flag: {v}")),
        }
        i += 1;
    }
    connect::run_connect(
        layout,
        &hosts,
        &profile,
        auto,
        disconnect,
        verify_only,
        skip_handshake,
        json_out,
    )
}

fn cmd_verify(args: &[String]) -> Result<u8, String> {
    let sub = args.first().ok_or("verify needs validate|bundle|proof|ledger|usage|delivery|registry")?;
    if sub == "registry" {
        return native::cmd_verify_registry(&args[1..]);
    }
    if sub == "delivery" {
        return native::cmd_verify_delivery(&args[1..]);
    }
    let path = args.get(1).ok_or("verify needs a file or directory path")?;
    let json_out = args.iter().any(|a| a == "--json");
    let mut kind = String::new();
    for i in 0..args.len() {
        if args[i] == "--kind" {
            if let Some(v) = args.get(i + 1) {
                kind = v.clone();
            }
        }
    }
    match sub.as_str() {
        "validate" => {
            let text = std::fs::read_to_string(path).map_err(|e| format!("read {path}: {e}"))?;
            let doc = ovo_verify_core::parse_object(&text)?;
            let eff_kind = if kind.is_empty() {
                model::detect_kind(&doc).unwrap_or("").to_string()
            } else {
                kind
            };
            let errors = model::validate_document(&doc, &eff_kind);
            let ok = errors.is_empty();
            if json_out {
                let err_json: Vec<_> = errors
                    .iter()
                    .map(|e| serde_json::json!({"code": e.code, "path": e.path, "message": e.message}))
                    .collect();
                println!("{}", serde_json::to_string_pretty(&serde_json::json!({
                    "file": path,
                    "kind": eff_kind,
                    "ok": ok,
                    "errors": err_json,
                })).unwrap());
            } else {
                println!("{}: {} ({})", if ok { "PASS" } else { "FAIL" }, path, eff_kind);
            }
            Ok(if ok { 0 } else { 1 })
        }
        "bundle" => {
            let p = PathBuf::from(path);
            let bundle_file = if p.is_dir() {
                let a = p.join("bundle.json");
                if a.is_file() { a } else { p.join("acceptance-bundle.json") }
            } else {
                p
            };
            let text = std::fs::read_to_string(&bundle_file)
                .map_err(|e| format!("read {}: {e}", bundle_file.display()))?;
            let doc = ovo_verify_core::parse_object(&text)?;
            let res = model::validate_bundle(&doc);
            let ok = res.get("verdict").and_then(serde_json::Value::as_str) == Some("PASS");
            if json_out {
                println!("{}", serde_json::to_string_pretty(&res).unwrap());
            } else {
                println!("verdict: {}", res.get("verdict").and_then(serde_json::Value::as_str).unwrap_or("?"));
            }
            Ok(if ok { 0 } else { 1 })
        }
        "proof" => {
            let source = FsSource::new(PathBuf::from(path));
            let res = proof::validate_proof_bundle(&source);
            let ok = res.status() == "PASS";
            if json_out {
                println!("{}", serde_json::to_string_pretty(&res.value).unwrap());
            } else {
                println!("proof: {}", res.status());
            }
            Ok(if ok { 0 } else { 1 })
        }
        "ledger" => {
            let text = std::fs::read_to_string(path).map_err(|e| format!("read {path}: {e}"))?;
            let doc = ovo_verify_core::parse_object(&text)?;
            let res = ovo_verify_core::ledger::verify(&doc)?;
            let ok = res.get("status").and_then(serde_json::Value::as_str) == Some("PASS");
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if ok { 0 } else { 1 })
        }
        "usage" => {
            let text = std::fs::read_to_string(path).map_err(|e| format!("read {path}: {e}"))?;
            let doc = ovo_verify_core::parse_object(&text)?;
            let res = ovo_verify_core::usage::validate_usage(&doc);
            let ok = res.get("status").and_then(serde_json::Value::as_str) == Some("PASS");
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if ok { 0 } else { 1 })
        }
        "delivery" => native::cmd_verify_delivery(&args[1..]),
        "registry" => native::cmd_verify_registry(&args[1..]),
        other => Err(format!("unknown verify subcommand: {other}")),
    }
}
