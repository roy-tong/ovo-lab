//! Real high-scale performance & correctness benchmarks for v4 pure-Rust engines.
use ovo_adovo::{audit_ndjson_file, default_experience_library};
use ovo_engine::{ExperienceCard, ExperienceLibrary, Money};
use ovo_resovo::export_markdown_to_html;
use ovo_verovo::reconcile_ndjson_file;
use std::fs::{self, File};
use std::io::{BufWriter, Write};
use std::time::Instant;

const CORPUS: &str = include_str!("../../../../knowledge/experiences/family-experiences.json");

#[test]
fn scale_10x_corpus_preserves_negation_and_reports_latency() {
    let doc: serde_json::Value = serde_json::from_str(CORPUS).unwrap();
    let mut lib = ExperienceLibrary::from_json_value(&doc).unwrap();
    for c in default_experience_library().active_cards() {
        lib.merge_seed_dedup(c.clone());
    }
    let base_count = lib.active_count();
    assert!(base_count >= 240);

    // Add 9x near-neighbor distractors -> >2,400 active cards!
    for i in 0..(base_count * 9) {
        lib.upsert(ExperienceCard {
            id: format!("distractor:{i}"),
            product: "growovo".into(),
            title: format!("通用增长经验变体 {i}"),
            mechanism: "generic".into(),
            principle: format!("第 {i} 号通用获客与内容分发经验，适用于常规产品测试。"),
            symptoms: vec!["提升转化率".into(), "扩大曝光".into()],
            tags: vec!["generic".into()],
            audience: "general".into(),
            failure_modes: vec![],
            counterexamples: vec![],
            prerequisites: vec![],
            observable_metric: "ctr".into(),
            stop_condition: "low ctr".into(),
            historical_runs: 10,
            retracted: false,
            source_ref: format!("synth:{i}"),
            version: 1,
        });
    }
    assert!(lib.active_count() >= 2400);

    let mut samples_ms = Vec::with_capacity(50);
    for _ in 0..50 {
        let t0 = Instant::now();
        let res = lib.retrieve("不要做邀请制稀缺，注册全部开放", 6);
        samples_ms.push(t0.elapsed().as_secs_f64() * 1000.0);
        let excl_matches = res
            .excluded_by_user_constraint
            .iter()
            .filter(|c| c["id"].as_str().unwrap_or("").ends_with("invite-scarcity"))
            .count();
        assert_eq!(excl_matches, 1, "invite-scarcity should be deduplicated and excluded once");
        assert!(!res
            .positive_candidates
            .iter()
            .any(|c| c["id"].as_str().unwrap_or("").ends_with("invite-scarcity")));
    }
    samples_ms.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let p50 = samples_ms[25];
    let p95 = samples_ms[47];
    eprintln!(
        "BENCH 10x corpus ({} cards): p50={p50:.3}ms p95={p95:.3}ms",
        lib.active_count()
    );
}

#[test]
fn verovo_200k_streaming_exact_reconciliation() {
    let dir = std::env::temp_dir().join(format!("ovo-v200k-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let path = dir.join("charges-200k.ndjson");
    {
        let mut w = BufWriter::with_capacity(256 * 1024, File::create(&path).unwrap());
        for i in 0..200_000u64 {
            let excess = if i % 100 == 0 { "true,\"legitimate_retry\":false" } else { "false" };
            writeln!(w, "{{\"amount_minor\":125,\"currency\":\"USD\",\"provider_error\":{excess}}}").unwrap();
        }
    }
    let res = reconcile_ndjson_file(&path).unwrap();
    assert_eq!(res["status"], "PASS");
    assert_eq!(res["rows_processed"], 200_000);
    // 200,000 * 125 = 25,000,000 minor ($250,000.00)
    assert_eq!(res["billed_by_currency"]["USD"]["minor"], "25000000");
    // 2,000 * 125 = 250,000 minor ($2,500.00)
    assert_eq!(res["confirmed_excess_by_currency"]["USD"]["minor"], "250000");
    eprintln!(
        "BENCH verovo 200k NDJSON: elapsed={}ms rows/s={}",
        res["elapsed_ms"], res["rows_per_sec"]
    );
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn adovo_210k_streaming_audit_and_incremental_refund_parity() {
    let dir = std::env::temp_dir().join(format!("ovo-a210k-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let path = dir.join("events-210k.ndjson");
    {
        let mut w = BufWriter::with_capacity(256 * 1024, File::create(&path).unwrap());
        for _ in 0..100_000 {
            writeln!(w, "{{\"kind\":\"ad\",\"amount_minor\":50,\"currency\":\"USD\",\"in_stock\":true}}").unwrap();
        }
        for _ in 0..100_000 {
            writeln!(w, "{{\"kind\":\"order\",\"amount_minor\":200,\"currency\":\"USD\"}}").unwrap();
        }
        for _ in 0..10_000 {
            writeln!(w, "{{\"kind\":\"refund\",\"amount_minor\":100,\"currency\":\"USD\"}}").unwrap();
        }
    }
    let (mut state, summary) = audit_ndjson_file(&path).unwrap();
    assert_eq!(summary["status"], "PASS");
    assert_eq!(summary["ad_rows"], 100_000);
    assert_eq!(summary["order_rows"], 100_000);
    assert_eq!(summary["refund_rows"], 10_000);
    // Gross 20,000,000 - Refund 1,000,000 = Net 19,000,000 ($190,000.00)
    assert_eq!(summary["verified_net_revenue_by_currency"]["USD"]["minor"], "19000000");

    // Incremental 1-refund update must match exact delta in O(1)!
    let t_inc = Instant::now();
    state.apply_event("refund", &Money::new(500, "USD", 2), true).unwrap();
    let after = state.summary_json();
    let inc_ms = t_inc.elapsed().as_secs_f64() * 1000.0;
    assert_eq!(after["verified_net_revenue_by_currency"]["USD"]["minor"], "18999500");
    eprintln!(
        "BENCH adovo 210k NDJSON: elapsed={}ms incremental_1_refund={inc_ms:.4}ms",
        summary["elapsed_ms"]
    );
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn folovo_html_export_escapes_xss_and_blocks_disallowed_urls() {
    let md = "# 标题 <script>alert(1)</script>\n\n- 条目 https://docs.example.com/ok\n";
    let ok = export_markdown_to_html("测试文档", md, &["example.com".into()]);
    assert_eq!(ok["status"], "PASS");
    let html = ok["html"].as_str().unwrap();
    assert!(!html.contains("<script>"));
    assert!(html.contains("&lt;script&gt;alert(1)&lt;/script&gt;"));

    let bad = export_markdown_to_html("坏链接", "参见 https://evil.invalid/x", &["example.com".into()]);
    assert_eq!(bad["status"], "FAIL");
    assert_eq!(bad["reason"], "URL_WHITELIST_VIOLATION");
}
