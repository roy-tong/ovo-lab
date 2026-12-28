#![cfg(unix)]
use serde_json::Value;
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

fn ovo_bin() -> PathBuf { PathBuf::from(env!("CARGO_BIN_EXE_ovo")) }
fn family_root() -> Option<PathBuf> {
    if let Ok(configured) = std::env::var("OVO_FAMILY_ROOT") {
        let p = PathBuf::from(configured);
        if p.join("Adovo/tests/fixtures/period-reconciliation.json").is_file() {
            return Some(p);
        }
        return None;
    }
    let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    for depth in [3usize, 4usize] {
        if let Some(anc) = manifest.ancestors().nth(depth) {
            if anc.join("Adovo/tests/fixtures/period-reconciliation.json").is_file() {
                return Some(anc.to_path_buf());
            }
        }
    }
    None
}
fn temp_dir(label: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("ovo_canonical_{}_{}_{}", label, std::process::id(), std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos()));
    fs::create_dir_all(&dir).unwrap();
    dir
}
fn verovo_root(root: &Path) -> PathBuf {
    if let Ok(configured) = std::env::var("OVO_VEROVO_ROOT") {
        return PathBuf::from(configured);
    }
    let standard = root.join("Verovo/代码仓库");
    if standard.is_dir() { standard } else { root.join("Verovo") }
}
fn python_path(root: &Path) -> String {
    [root.join("Adovo"), root.join("Resovo"), verovo_root(root).join("buyer-ledger")]
        .iter().map(|p| p.to_string_lossy().into_owned()).collect::<Vec<_>>().join(":")
}
fn command(root: &Path, home: &Path, program: &str, args: &[String]) -> Output {
    let mut cmd = Command::new(program);
    cmd.args(args)
        .env("OVO_HOME", home)
        .env("ADOVO_HOME", home.join("adovo-workspace"))
        .env("RESOVO_HOME", home.join("resovo-home"))
        .env("PYTHONPATH", python_path(root));
    cmd.output().unwrap()
}
fn setup_interpreter(root: &Path, home: &Path) {
    let bin = home.join("runtime/venv/bin");
    fs::create_dir_all(&bin).unwrap();
    let python = bin.join("python");
    fs::write(&python, "#!/bin/sh\nexec python3 \"$@\"\n").unwrap();
    fs::set_permissions(&python, fs::Permissions::from_mode(0o755)).unwrap();
    let code = r#"
from adovo.store import PaceStore
from adovo.pace.mandate import create_draft_mandate
import os
s = PaceStore(os.environ['ADOVO_HOME'])
m = create_draft_mandate(s, brand_name='Parity', storefront_platform='shopify', storefront_domain='parity.example.com', currency='USD', channels=[{'channel':'meta','account_id':'a1'}], daily_account_cap_minor=50000, arm_stop_loss_minor=10000, target_nc_cac_minor=3500, min_poas_x100=150, default_cogs_bps=4000, default_shipping_minor=500, payment_fee_bps=300, maturation_window_days=7)
s.update_state(active_mandate_id=m['mandate_id'])
s.save_artifact('plans','demo',{'channel':'meta','arms':[{'arm_id':'arm','pain_node_id':'pain'}]})
"#;
    let out = Command::new("python3").args(["-c", code]).env("PYTHONPATH", python_path(root)).env("ADOVO_HOME", home.join("adovo-workspace")).output().unwrap();
    assert!(out.status.success(), "setup failed: {}", String::from_utf8_lossy(&out.stderr));
}
fn period_file(root: &Path, dir: &Path) -> PathBuf {
    let catalog_path = root.join("Adovo/tests/fixtures/period-reconciliation.json");
    let raw = fs::read_to_string(catalog_path).unwrap();
    let catalog: Value = serde_json::from_str(&raw).unwrap();
    let path = dir.join("period.json");
    fs::write(&path, serde_json::to_string(&catalog["cases"]["base"]).unwrap()).unwrap();
    path
}
fn assert_success_json(out: &Output, label: &str) -> Value {
    assert!(out.status.success(), "{} failed: stdout={} stderr={}", label, String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
    serde_json::from_slice(&out.stdout).unwrap_or_else(|e| panic!("{} returned non-JSON: {} / {}", label, e, String::from_utf8_lossy(&out.stdout)))
}

#[test]
fn canonical_commands_match_python_business_results() {
    let Some(root) = family_root() else {
        eprintln!("skipping canonical_commands_match_python_business_results: sibling product repos not checked out");
        return;
    };
    let dir = temp_dir("parity");
    let home = dir.join("home");
    fs::create_dir_all(&home).unwrap();
    setup_interpreter(&root, &home);
    let input = period_file(&root, &dir);
    let exe = ovo_bin().to_string_lossy().into_owned();
    let rust = command(&root, &home, &exe, &["adovo".into(),"ledger".into(),"reconcile".into(),"--input".into(),input.to_string_lossy().into_owned()]);
    let rust_ledger = assert_success_json(&rust, "Rust ledger reconcile");
    assert_eq!(rust_ledger["schema"], "adovo.attribution-ledger/1");
    assert_eq!(rust_ledger["summary"]["total_verified_gross_profit_minor"], 10400);
    assert_eq!(rust_ledger["summary"]["total_ad_spend_minor"], 3000);
    let direct = command(&root, &home, "python3", &["-m".into(),"adovo.cli".into(),"reconcile".into(),"--input".into(),input.to_string_lossy().into_owned()]);
    let python_ledger = assert_success_json(&direct, "Python ledger reconcile");
    assert_eq!(rust_ledger["summary"], python_ledger["summary"]);
    assert_eq!(rust_ledger["cohort_state"], python_ledger["cohort_state"]);

    let rust_profit = command(&root, &home, &exe, &["adovo".into(),"ledger".into(),"profit-signals".into(),"--input".into(),input.to_string_lossy().into_owned()]);
    let rust_export = assert_success_json(&rust_profit, "Rust profit signals");
    assert_eq!(rust_export["total_exported_profit_minor"], 10400);
    assert_eq!(rust_export["exported_orders"], 2);
    let direct_profit = command(&root, &home, "python3", &["-m".into(),"adovo.cli".into(),"export-profit-signals".into(),"--orders".into(),input.to_string_lossy().into_owned()]);
    let python_export = assert_success_json(&direct_profit, "Python profit signals");
    assert_eq!(rust_export["total_exported_profit_minor"], python_export["total_exported_profit_minor"]);

    let bundle_path = home.join("adovo-workspace").join("exports").join(format!("verovo_{}.json", rust_ledger["ledger_id"].as_str().unwrap()));
    let export = command(&root, &home, "python3", &["-m".into(),"adovo.cli".into(),"export-family".into(),"--ledger-id".into(),rust_ledger["ledger_id"].as_str().unwrap().into()]);
    assert!(export.status.success(), "export-family failed: {}", String::from_utf8_lossy(&export.stderr));
    let rust_replay = command(&root, &home, &exe, &["verovo".into(),"recalculate-period".into(),"--current".into(),bundle_path.to_string_lossy().into_owned()]);
    let replay = assert_success_json(&rust_replay, "Rust period recalculation");
    assert_eq!(replay["financial_recalculation"]["computed_gross_profit_minor"], 10400);
    assert_eq!(replay["recommendation_withdrawal_required"], false);
    let direct_replay = command(&root, &home, "python3", &["-m".into(),"buyer_ledger".into(),"recalculate-period".into(),"--current".into(),bundle_path.to_string_lossy().into_owned()]);
    let python_replay = assert_success_json(&direct_replay, "Python period recalculation");
    assert_eq!(replay["verdict"], python_replay["verdict"]);
    assert_eq!(replay["financial_recalculation"]["computed_gross_profit_minor"], python_replay["financial_recalculation"]["computed_gross_profit_minor"]);

    let recalc_path = dir.join("recalculation.json");
    fs::write(&recalc_path, &direct_replay.stdout).unwrap();
    let init = command(&root, &home, "python3", &["-m".into(),"resovo.cli".into(),"init".into(),"--project".into(),"p1".into(),"--title".into(),"Parity".into()]);
    assert!(init.status.success(), "Resovo init failed: {}", String::from_utf8_lossy(&init.stderr));
    let impact = command(&root, &home, &exe, &["resovo".into(),"impact".into(),"--project".into(),"p1".into(),"--input".into(),recalc_path.to_string_lossy().into_owned()]);
    let impact_doc = assert_success_json(&impact, "Rust Resovo impact");
    assert_eq!(impact_doc["schema"], "resovo.decision-impact/1");
    assert_eq!(impact_doc["changed"], true);
    assert_eq!(impact_doc["recommendation_withdrawal_required"], false);
    let apply = command(&root, &home, &exe, &["adovo".into(),"apply-impact".into(),"--input".into(),recalc_path.to_string_lossy().into_owned()]);
    let apply_doc = assert_success_json(&apply, "Rust apply impact");
    assert_eq!(apply_doc["withdrawn_feedback"], 0);

    let mandate = command(&root, &home, &exe, &["adovo".into(),"mandate".into(),"verify".into()]);
    let mandate_doc = assert_success_json(&mandate, "Rust mandate verify");
    assert!(mandate_doc.get("mandate_id").is_some(), "mandate output: {mandate_doc}");
    assert_eq!(mandate_doc["status"], "PENDING_HUMAN_SIGNOFF");
    assert_eq!(mandate_doc["receipt_verified"], false);
}

#[test]
fn missing_runtime_fails_without_near_command_fallback() {
    let Some(root) = family_root() else {
        eprintln!("skipping missing_runtime_fails_without_near_command_fallback: sibling product repos not checked out");
        return;
    };
    let dir = temp_dir("missing_runtime");
    let home = dir.join("empty-home");
    fs::create_dir_all(&home).unwrap();
    let input = period_file(&root, &dir);
    let exe = ovo_bin().to_string_lossy().into_owned();
    for args in [
        vec!["adovo".into(),"ledger".into(),"reconcile".into(),"--input".into(),input.to_string_lossy().into_owned()],
        vec!["adovo".into(),"ledger".into(),"profit-signals".into(),"--input".into(),input.to_string_lossy().into_owned()],
        vec!["adovo".into(),"apply-impact".into(),"--input".into(),input.to_string_lossy().into_owned()],
        vec!["resovo".into(),"impact".into(),"--project".into(),"p1".into(),"--input".into(),input.to_string_lossy().into_owned()],
        vec!["verovo".into(),"recalculate-period".into(),"--current".into(),input.to_string_lossy().into_owned()],
    ] {
        let out = command(&root, &home, &exe, &args);
        assert!(!out.status.success(), "unexpected success for {args:?}");
        let error = String::from_utf8_lossy(&out.stderr);
        assert!(error.contains("not implemented in the native Rust engine"), "unclear error for {args:?}: {error}");
        assert!(!error.contains("quota-check"), "near-command fallback leaked for {args:?}");
    }
}
