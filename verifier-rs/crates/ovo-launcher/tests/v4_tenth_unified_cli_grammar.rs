//! End-to-end verification of `ovo.family-cli-grammar/1` on the native Rust `ovo` launcher
//! and symlinked `3+1` / legacy binaries (`adovo`, `resovo`, `verovo`, `vidovo`, `mkt`,
//! `askovo`, `folovo`, `verovo-ledger`, `uep`, `360agent`).
use serde_json::{json, Value};
use std::fs;
use std::path::PathBuf;
use std::process::Command;

fn ovo_bin() -> PathBuf {
    PathBuf::from(env!("CARGO_BIN_EXE_ovo"))
}

fn temp_dir(label: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "ovo_cli_grammar_{}_{}_{}",
        label,
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn u1_every_declared_domain_group_appears_in_ovo_and_symlink_help() {
    let contract_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../contracts/family-cli-grammar.json");
    let raw = fs::read_to_string(&contract_path).expect("read family-cli-grammar.json");
    let contract: Value = serde_json::from_str(&raw).expect("parse family-cli-grammar.json");
    assert_eq!(contract["schema"], "ovo.family-cli-grammar/1");

    let dir = temp_dir("help_parity");
    let home = dir.join("home");
    let bin_dir = dir.join("bin");
    fs::create_dir_all(&home).unwrap();

    let inst = Command::new(ovo_bin())
        .args(["install-aliases", bin_dir.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    assert!(inst.status.success());

    let products = contract["products"].as_object().unwrap();
    for (product, spec) in products {
        let out_top = Command::new(ovo_bin())
            .args([product.as_str(), "--help"])
            .env("OVO_HOME", &home)
            .output()
            .unwrap();
        assert!(out_top.status.success(), "ovo {product} --help failed");
        let help_top = String::from_utf8_lossy(&out_top.stdout);

        let sym_bin = bin_dir.join(product);
        let out_sym = Command::new(&sym_bin)
            .arg("--help")
            .env("OVO_HOME", &home)
            .output()
            .unwrap();
        assert!(out_sym.status.success(), "{product} --help failed");
        let help_sym = String::from_utf8_lossy(&out_sym.stdout);

        for grp in spec["top_level_groups"].as_array().unwrap() {
            let g = grp.as_str().unwrap();
            assert!(
                help_top.contains(g),
                "`ovo {product} --help` missing declared group `{g}`:\n{help_top}"
            );
            assert!(
                help_sym.contains(g),
                "`{product} --help` missing declared group `{g}`:\n{help_sym}"
            );
        }
    }
}

#[test]
fn u2_grouped_commands_and_dialect_aliases_match_native_subcommands() {
    let dir = temp_dir("grouped_dispatch");
    let home = dir.join("home");
    fs::create_dir_all(&home).unwrap();

    // 1. Adovo: `ovo adovo audit readiness --input ...` == `ovo adovo run-audit --input ...`
    let camp_file = dir.join("campaigns.json");
    fs::write(
        &camp_file,
        serde_json::to_string(&json!({
            "currency": "USD",
            "campaigns": [
                {"id": "c1", "spend_minor": 20000, "platform_roas_bps": 32000, "verified_net_cash_minor": 15000, "new_customer_orders": 2}
            ]
        }))
        .unwrap(),
    )
    .unwrap();

    let ad_grouped = Command::new(ovo_bin())
        .args(["adovo", "audit", "readiness", "--input", camp_file.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    let ad_flat = Command::new(ovo_bin())
        .args(["adovo", "run-audit", "--input", camp_file.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    assert!(ad_grouped.status.success());
    assert_eq!(ad_grouped.stdout, ad_flat.stdout);

    // 2. Resovo: `ovo resovo market chain --input ...` == `ovo resovo chain --input ...`
    let chain_file = dir.join("chain.json");
    fs::write(
        &chain_file,
        serde_json::to_string(&json!({
            "known_evidence_ids": ["EV-1"],
            "nodes": [
                {"node": "scene", "statement": "Cross-border checkout", "evidence_refs": ["EV-1"]},
                {"node": "user", "statement": "DTC media buyer", "evidence_refs": ["EV-1"]},
                {"node": "pain", "statement": "Redirect strips click IDs", "evidence_refs": ["EV-1"]},
                {"node": "need", "statement": "Deterministic hop audit", "evidence_refs": ["EV-1"]},
                {"node": "feature", "statement": "Live URL redirect probe", "evidence_refs": ["EV-1"]},
                {"node": "product", "statement": "Adovo SignalAudit", "evidence_refs": ["EV-1"]},
                {"node": "business", "statement": "Prevent wasted spend", "evidence_refs": ["EV-1"]}
            ]
        }))
        .unwrap(),
    )
    .unwrap();

    let res_grouped = Command::new(ovo_bin())
        .args(["resovo", "market", "chain", "--input", chain_file.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    let res_flat = Command::new(ovo_bin())
        .args(["resovo", "chain", "--input", chain_file.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    assert!(res_grouped.status.success(), "stderr: {}", String::from_utf8_lossy(&res_grouped.stderr));
    assert_eq!(res_grouped.stdout, res_flat.stdout);

    // 3. Verovo: `ovo verovo bench route --input ...` == `ovo verovo route-bench --input ...`
    let routes_file = dir.join("routes.json");
    fs::write(
        &routes_file,
        serde_json::to_string(&json!({
            "currency": "USD",
            "routes": [
                {"route_id": "tier-a", "runs": 10, "accepted_outcomes": 9, "total_cost_minor": 450},
                {"route_id": "tier-b", "runs": 10, "accepted_outcomes": 5, "total_cost_minor": 400}
            ]
        }))
        .unwrap(),
    )
    .unwrap();

    let ver_grouped = Command::new(ovo_bin())
        .args(["verovo", "bench", "route", "--input", routes_file.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    let ver_flat = Command::new(ovo_bin())
        .args(["verovo", "route-bench", "--input", routes_file.to_str().unwrap()])
        .env("OVO_HOME", &home)
        .output()
        .unwrap();
    assert!(ver_grouped.status.success());
    assert_eq!(ver_grouped.stdout, ver_flat.stdout);

    // 4. Pure group help (`ovo vidovo inspect --help`, `ovo adovo paid --help`)
    for (prod, grp) in [("vidovo", "inspect"), ("adovo", "paid"), ("resovo", "publish"), ("verovo", "ledger")] {
        let h = Command::new(ovo_bin())
            .args([prod, grp, "--help"])
            .env("OVO_HOME", &home)
            .output()
            .unwrap();
        assert!(h.status.success(), "`ovo {prod} {grp} --help` failed");
    }
}
