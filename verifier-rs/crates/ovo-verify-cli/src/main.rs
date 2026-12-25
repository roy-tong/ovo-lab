//! `ovo-verify` — a single binary that answers the three questions the Python
//! CLI answers, with the same arguments, output and exit codes:
//!
//! ```text
//! ovo-verify validate FILE [--kind KIND] [--json]
//! ovo-verify bundle PATH [--json]
//! ovo-verify proof PATH [--json]
//! ```
//!
//! Exit codes: 0 accepted, 1 validation failed, 2 usage or unreadable input.
//!
//! Everything outside those three subcommands stays in the Python CLI: this
//! binary verifies, it does not publish, export or summarise.

use ovo_verify_core::{model, proof, py, source::BundleSource, source::FsSource, VERSION};
use serde_json::Value;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

const BUNDLE_FILENAMES: [&str; 2] = ["bundle.json", "acceptance-bundle.json"];

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(code) => ExitCode::from(code),
        Err(message) => {
            eprintln!("ERROR: {message}");
            ExitCode::from(2)
        }
    }
}

fn usage() -> String {
    format!(
        "ovo-verify {VERSION}\n\
         \n\
         usage:\n  \
         ovo-verify validate FILE [--kind KIND] [--json]\n  \
         ovo-verify bundle PATH [--json]\n  \
         ovo-verify proof PATH [--json]\n\
         \n\
         exit codes: 0 accepted, 1 validation failed, 2 usage or unreadable input"
    )
}

struct Parsed {
    command: String,
    target: String,
    kind: String,
    json: bool,
}

fn parse(args: &[String]) -> Result<Parsed, String> {
    let Some(command) = args.first() else {
        return Err(usage());
    };
    if command == "--version" || command == "-V" || command == "version" {
        return Ok(Parsed {
            command: "version".to_string(),
            target: String::new(),
            kind: String::new(),
            json: false,
        });
    }
    if command == "--help" || command == "-h" || command == "help" {
        return Err(usage());
    }
    let mut target: Option<String> = None;
    let mut kind = String::new();
    let mut json = false;
    let mut index = 1;
    while index < args.len() {
        let argument = &args[index];
        match argument.as_str() {
            "--json" => json = true,
            "--kind" => {
                index += 1;
                kind = args
                    .get(index)
                    .cloned()
                    .ok_or_else(|| "--kind needs a value".to_string())?;
            }
            flag if flag.starts_with("--kind=") => {
                kind = flag["--kind=".len()..].to_string();
            }
            flag if flag.starts_with('-') && flag != "-" => {
                return Err(format!("unrecognised option: {flag}\n\n{}", usage()));
            }
            value => {
                if target.is_some() {
                    return Err(format!("unexpected argument: {value}\n\n{}", usage()));
                }
                target = Some(value.to_string());
            }
        }
        index += 1;
    }
    let command = command.as_str();
    if !matches!(command, "validate" | "bundle" | "proof" | "ledger" | "usage") {
        return Err(format!("unknown command: {command}\n\n{}", usage()));
    }
    let target = match target { Some(value) => value, None if matches!(command, "ledger" | "usage") => "-".to_string(), None => return Err(format!("{command} needs a path\n\n{}", usage())) };
    Ok(Parsed {
        command: command.to_string(),
        target,
        kind,
        json,
    })
}

fn run(args: &[String]) -> Result<u8, String> {
    let parsed = parse(args)?;
    match parsed.command.as_str() {
        "version" => {
            println!("{VERSION}");
            Ok(0)
        }
        "validate" => cmd_validate(&parsed),
        "bundle" => cmd_bundle(&parsed),
        "proof" => cmd_proof(&parsed),
        "ledger" => cmd_extended(&parsed, true),
        "usage" => cmd_extended(&parsed, false),
        other => Err(format!("unknown command: {other}")),
    }
}

/// `model.load_json`, with the same messages the Python raises.
fn load_json(path: &Path) -> Result<Value, String> {
    let display = path.to_string_lossy();
    let bytes = std::fs::read(path).map_err(|error| {
        if error.kind() == std::io::ErrorKind::NotFound {
            format!("file not found: {display}")
        } else {
            format!("{display}: {error}")
        }
    })?;
    let text = String::from_utf8(bytes).map_err(|_| format!("{display} is not UTF-8 text"))?;
    let value: Value = serde_json::from_str(&text)
        .map_err(|error| format!("{display} is not valid JSON: {error}"))?;
    if !value.is_object() {
        return Err(format!("{display} must contain one JSON object"));
    }
    Ok(value)
}

fn load_bundle(path_text: &str) -> Result<Value, String> {
    let path = PathBuf::from(path_text);
    if path.is_dir() {
        for name in BUNDLE_FILENAMES {
            let candidate = path.join(name);
            if candidate.is_file() {
                return load_json(&candidate);
            }
        }
        return Err(format!(
            "{} has no {}",
            path.to_string_lossy(),
            BUNDLE_FILENAMES.join(" or ")
        ));
    }
    load_json(&path)
}

fn print_errors(errors: &[Value]) {
    for item in errors {
        println!(
            "  [{}] {}: {}",
            text(item.get("code")),
            text(item.get("path")),
            text(item.get("message"))
        );
    }
}

/// Python `"%s" % value`, including `None` rendering as `"None"`.
///
/// `%s` never prints an empty string for a missing field, and the CLI's output
/// is compared byte for byte against the Python one, so this mirrors `str()`.
fn text(value: Option<&Value>) -> String {
    match value {
        Some(value) => py::as_str(Some(value)),
        None => "None".to_string(),
    }
}

/// Python `value or "?"` inside a `%s`.
fn or_question(value: Option<&Value>) -> String {
    if py::truthy(value) {
        text(value)
    } else {
        "?".to_string()
    }
}

fn pretty(value: &Value) -> String {
    serde_json::to_string_pretty(value).unwrap_or_else(|_| "{}".to_string())
}

fn cmd_validate(parsed: &Parsed) -> Result<u8, String> {
    let path = PathBuf::from(&parsed.target);
    let doc = load_json(&path)?;
    let kind = if parsed.kind.is_empty() {
        model::detect_kind(&doc).unwrap_or("").to_string()
    } else {
        parsed.kind.clone()
    };
    let errors = model::validate_document(&doc, &kind);
    let payload = serde_json::json!({
        "file": parsed.target,
        "kind": if kind.is_empty() { "unknown" } else { kind.as_str() },
        "ok": errors.is_empty(),
        "errors": errors.iter().map(|item| item.to_json()).collect::<Vec<Value>>(),
    });
    let ok = errors.is_empty();
    if parsed.json {
        println!("{}", pretty(&payload));
    } else {
        let label = if kind.is_empty() {
            "unknown"
        } else {
            kind.as_str()
        };
        if ok {
            println!("校验通过：{}（{}）", parsed.target, label);
        } else {
            println!("校验失败：{}（{}）", parsed.target, label);
            if let Some(items) = payload.get("errors").and_then(Value::as_array) {
                print_errors(items);
            }
        }
    }
    Ok(if ok { 0 } else { 1 })
}

fn cmd_bundle(parsed: &Parsed) -> Result<u8, String> {
    let bundle = load_bundle(&parsed.target)?;
    let result = model::validate_bundle(&bundle);
    let ok = result.get("ok").and_then(Value::as_bool).unwrap_or(false);
    if parsed.json {
        println!("{}", pretty(&result));
        return Ok(if ok { 0 } else { 1 });
    }
    let verdict = text(result.get("verdict"));
    println!(
        "验收结论：{}（contract {}）",
        verdict,
        or_question(result.get("contract_id"))
    );
    if let Some(items) = result.get("deliverables").and_then(Value::as_array) {
        for item in items {
            let verdicts = item
                .get("verdicts")
                .and_then(Value::as_array)
                .map(|list| {
                    list.iter()
                        .map(|value| text(Some(value)))
                        .collect::<Vec<String>>()
                        .join(", ")
                })
                .unwrap_or_default();
            println!(
                "  - {}: {}（{} 条记录：{}）",
                text(item.get("deliverable_id")),
                text(item.get("status")),
                item.get("records").and_then(Value::as_i64).unwrap_or(0),
                if verdicts.is_empty() {
                    "—"
                } else {
                    verdicts.as_str()
                }
            );
        }
    }
    let errors = result
        .get("errors")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if !errors.is_empty() {
        println!("问题：");
        print_errors(&errors);
    } else if verdict == "PASS_WITH_GAP" {
        println!("注意：存在已署名接受的差距，结论不能当作完整通过。");
    } else if verdict == "BLOCKED" {
        println!("注意：存在未证明项或待重做项，尚未通过验收。");
    }
    Ok(if ok { 0 } else { 1 })
}

fn cmd_proof(parsed: &Parsed) -> Result<u8, String> {
    let root = PathBuf::from(&parsed.target);
    if !root.is_dir() {
        return usage_failure(parsed, proof::usage(&parsed.target, proof::NOT_A_DIRECTORY));
    }
    let source = FsSource::new(&root);
    // `source.display` drops a root of "." the way `str(Path(".") / name)`
    // does, so the finding names `bundle.json` rather than `./bundle.json`.
    if !source.is_file("bundle.json") {
        return usage_failure(
            parsed,
            proof::usage(&source.display("bundle.json"), proof::MISSING_BUNDLE),
        );
    }
    let result = proof::validate_proof_bundle(&source);
    let ok = result.ok();
    if parsed.json {
        println!("{}", pretty(result.to_json()));
        return Ok(if ok { 0 } else { 1 });
    }
    println!(
        "证明校验：{}（proof {}）",
        result.status(),
        or_question(result.to_json().get("proof_id"))
    );
    if let Some(checks) = result.to_json().get("checks").and_then(Value::as_array) {
        for check in checks {
            println!(
                "  - {}: {} / {}",
                text(check.get("check_id")),
                text(check.get("level")),
                text(check.get("status"))
            );
            if py::truthy(check.get("reason")) {
                println!("    {}", text(check.get("reason")));
            }
        }
    }
    let errors = result
        .to_json()
        .get("errors")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if !errors.is_empty() {
        print_errors(&errors);
    }
    Ok(if ok { 0 } else { 1 })
}

fn usage_failure(parsed: &Parsed, payload: Value) -> Result<u8, String> {
    if parsed.json {
        println!("{}", pretty(&payload));
    } else {
        println!("证明校验：INVALID（用法错误）");
        if let Some(errors) = payload.get("errors").and_then(Value::as_array) {
            print_errors(errors);
        }
    }
    Ok(2)
}

fn cmd_extended(parsed: &Parsed, is_ledger: bool) -> Result<u8, String> {
    let raw = if parsed.target == "-" {
        let mut text = String::new();
        std::io::Read::read_to_string(&mut std::io::stdin(), &mut text).map_err(|e| e.to_string())?;
        text
    } else {
        std::fs::read_to_string(&parsed.target).map_err(|e| e.to_string())?
    };
    let value: Value = serde_json::from_str(&raw).map_err(|e| format!("invalid JSON: {e}"))?;
    let result = if is_ledger { ovo_verify_core::ledger::verify(&value)? } else { ovo_verify_core::usage::validate_usage(&value) };
    println!("{}", ovo_verify_core::canonical_json(&result));
    Ok(if result.get("status").and_then(Value::as_str) == Some("PASS") { 0 } else { 1 })
}
