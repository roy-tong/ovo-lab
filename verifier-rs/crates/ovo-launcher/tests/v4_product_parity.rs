use ovo_adovo::check_content_and_quota;
use ovo_engine::audit_registry;
use ovo_resovo::{build_seven_node_chain, check_draft_hygiene, diff_checkpoints, export_deck_html};
use ovo_verovo::{parse_csv_line, parse_decimal_minor, reconcile_csv_file};
use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;

#[test]
fn registry_audit_passes_all_881_real_family_schemas() {
    let contracts = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../contracts");
    let res = audit_registry(&contracts);
    assert_eq!(res["status"], "PASS", "{res}");
    assert!(res["total"].as_u64().unwrap_or(0) >= 881, "{res}");
    assert!(res["counts"]["schema"].as_u64().unwrap_or(0) >= 50, "{res}");
    assert!(res["counts"]["module"].as_u64().unwrap_or(0) >= 129, "{res}");
    assert!(res["counts"]["product-local"].as_u64().unwrap_or(0) >= 702, "{res}");
}

#[test]
fn askovo_seven_node_chain_validates_order_and_citations() {
    let good = vec![
        ("scene".into(), "B2B billing".into(), vec!["sig-1".into()]),
        ("user".into(), "Finance lead".into(), vec!["sig-1".into()]),
        ("pain".into(), "Retry overcharge".into(), vec!["sig-1".into()]),
        ("need".into(), "Exact audit".into(), vec!["sig-1".into()]),
        ("feature".into(), "Streaming close".into(), vec!["sig-1".into()]),
        ("product".into(), "Verovo".into(), vec!["sig-1".into()]),
        ("business".into(), "Verified CPAO".into(), vec!["sig-1".into()]),
    ];
    let ok = build_seven_node_chain(&good, &["sig-1".into()]);
    assert_eq!(ok["status"], "PASS");
    assert_eq!(ok["chain"].as_array().unwrap().len(), 7);

    let bad = build_seven_node_chain(&good[..5], &["ghost".into()]);
    assert_eq!(bad["status"], "FAIL");
    assert_eq!(bad["missing_nodes"].as_array().unwrap().len(), 2);
}

#[test]
fn growovo_contextual_x_link_and_quota_rules() {
    let pub_block = check_content_and_quota("x", "publish", "Check https://github.com/a/b", "", 0, Some(10));
    assert_eq!(pub_block["allowed"], false);
    assert!(pub_block["reasons"].as_array().unwrap().iter().any(|r| r == "x_link_in_body"));

    let reply_ok = check_content_and_quota("x", "reply", "Repo: https://github.com/a/b", "Where is your repo?", 2, Some(10));
    assert_eq!(reply_ok["allowed"], true);
    assert_eq!(reply_ok["quota_remaining"], 8);

    let quota_hit = check_content_and_quota("x", "reply", "Helpful reply", "Question?", 10, Some(10));
    assert_eq!(quota_hit["allowed"], false);
}

#[test]
fn verovo_csv_exact_decimal_and_mixed_currency_rejection() {
    assert_eq!(parse_csv_line("\"a,b\",c,\"d\"\"e\""), vec!["a,b", "c", "d\"e"]);
    assert_eq!(parse_decimal_minor("123.45", 2).unwrap(), 12345);
    assert_eq!(parse_decimal_minor("-0.05", 2).unwrap(), -5);
    assert_eq!(parse_decimal_minor("1000", 0).unwrap(), 1000);
    assert!(parse_decimal_minor("1.234", 2).is_err());

    let dir = std::env::temp_dir().join(format!("ovo-csv-test-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let p = dir.join("inv.csv");
    fs::write(
        &p,
        "amount,currency,provider_error,legitimate_retry\n100.00,USD,false,\n20.50,USD,true,false\n,USD,false,\n",
    )
    .unwrap();
    let res = reconcile_csv_file(&p).unwrap();
    assert_eq!(res["status"], "PASS_WITH_GAP");
    assert_eq!(res["billed_by_currency"]["USD"]["decimal"], "120.50");
    assert_eq!(res["confirmed_excess_by_currency"]["USD"]["decimal"], "20.50");
    assert_eq!(res["missing_amount_count"], 1);
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn folovo_deck_html_and_resovo_checkpoint_diff() {
    let deck = export_deck_html(
        "IC Brief",
        &[("Overview".into(), vec!["Key fact <safe>".into()])],
        &["example.com".into()],
    );
    assert_eq!(deck["status"], "PASS");
    assert!(deck["html"].as_str().unwrap().contains("&lt;safe&gt;"));
    assert_eq!(check_draft_hygiene("这里还有 TODO 待完善")["status"], "FAIL");
    assert_eq!(check_draft_hygiene("完整可交付正文。")["status"], "PASS");

    let mut prev = BTreeMap::new();
    prev.insert("a.md".into(), "h1".into());
    prev.insert("b.md".into(), "h2".into());
    let mut next = BTreeMap::new();
    next.insert("a.md".into(), "h1".into());
    next.insert("b.md".into(), "h2-mod".into());
    next.insert("c.md".into(), "h3".into());
    let d = diff_checkpoints(&prev, &next);
    assert_eq!(d["unchanged_count"], 1);
    assert_eq!(d["modified"], serde_json::json!(["b.md"]));
    assert_eq!(d["added"], serde_json::json!(["c.md"]));
}
