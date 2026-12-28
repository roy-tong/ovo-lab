//! Explicit canonical-CLI bridge for workflows without a native Rust implementation.
use crate::paths::OvoLayout;
use std::process::Command;

pub fn dispatch(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    let action = args.first().map(String::as_str).unwrap_or("");
    let tail = &args[1..];
    let (module, prefix): (&str, Vec<String>) = match action {
        "python-reconcile" => ("adovo.cli", vec!["reconcile".into()]),
        "python-profit-signals" => ("adovo.cli", vec!["export-profit-signals".into()]),
        "python-apply-impact" => ("adovo.cli", vec!["apply-impact".into()]),
        "python-mandate-status" => ("adovo.cli", vec!["mandate".into(), "status".into()]),
        "python-impact" => ("resovo.cli", vec!["impact".into()]),
        "python-recalculate-period" => ("buyer_ledger", vec!["recalculate-period".into()]),
        _ => return Err(format!("unsupported canonical bridge action: {action}")),
    };
    let interpreter = layout.venv_python();
    if !interpreter.is_file() {
        return Err(format!(
            "{} is not implemented in the native Rust engine; canonical Python runtime is missing at {}. Run `ovo install all --legacy-python` or invoke the product CLI directly; no fallback action was executed.",
            action,
            interpreter.display()
        ));
    }
    let forwarded: Vec<String> = if action == "python-profit-signals" {
        tail.iter().map(|arg| if arg == "--input" { "--orders".into() } else { arg.clone() }).collect()
    } else {
        tail.to_vec()
    };
    let status = Command::new(&interpreter)
        .arg("-m")
        .arg(module)
        .args(prefix)
        .args(forwarded)
        .status()
        .map_err(|e| format!("run canonical {module} for {action}: {e}"))?;
    Ok(status.code().unwrap_or(1) as u8)
}
