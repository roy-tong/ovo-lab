//! Fourth-wave hardening tests:
//! 1. All 3 ergonomic/correctness findings surfaced by the blind Host-AI subagent
//!    (`cb640156-5fe4-4efc-ba0f-fc6fa379a801`):
//!    - Keyword-only `exclusions: ["waitlist"]` catches `growovo:waitlist-queue-ladder`
//!    - `ovo_experience_catalog` returns `principle`/`failure_modes`/`counterexamples` + supports `card_ids`
//!    - Paused-scope nodes park in `suspended_nodes` across partial `patch` and auto-restore on
//!      `resume_scopes`, while `tradeoffs_recorded` persists across `observe` and `patch`
//! 2. Verovo full row-by-row multi-currency join (`reconcile_join_ndjson_files` + O(1) `+1 refund`)
//! 3. 8-workspace concurrent SQLite WAL soak + shared-DB contention + rollback crash-recovery
use ovo_engine::{
    ActionNode, DecisionSession, ExperienceLibrary, PlanProposal, SqliteStore, TradeoffNote,
};
use ovo_verovo::{reconcile_join_ndjson_files, JoinReconciler};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};
use std::sync::{Arc, Barrier};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

fn temp_dir(tag: &str) -> std::path::PathBuf {
    let ts = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    let p = std::env::temp_dir().join(format!("ovo_v4_harden_{tag}_{ts}"));
    std::fs::create_dir_all(&p).unwrap();
    p
}

fn ovo_bin() -> &'static str {
    env!("CARGO_BIN_EXE_ovo")
}

fn mcp_roundtrip(home: &std::path::Path, calls: &[(&str, Value)]) -> Vec<Value> {
    let mut child = Command::new(ovo_bin())
        .arg("mcp")
        .env("OVO_HOME", home)
        .env("PATH", "/usr/bin:/bin")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("spawn ovo mcp");
    let mut stdin = child.stdin.take().unwrap();
    let mut reader = BufReader::new(child.stdout.take().unwrap());

    writeln!(
        stdin,
        "{}",
        json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"test","version":"1"}}})
    )
    .unwrap();
    stdin.flush().unwrap();
    let mut line = String::new();
    reader.read_line(&mut line).unwrap();

    let mut out = Vec::new();
    for (idx, (tool, args)) in calls.iter().enumerate() {
        let req = json!({
            "jsonrpc": "2.0",
            "id": idx + 2,
            "method": "tools/call",
            "params": {"name": tool, "arguments": args}
        });
        writeln!(stdin, "{req}").unwrap();
        stdin.flush().unwrap();
        line.clear();
        reader.read_line(&mut line).unwrap();
        let resp: Value = serde_json::from_str(&line).expect("valid json-rpc");
        out.push(resp);
    }
    drop(stdin);
    let _ = child.wait();
    out
}

#[test]
fn blind_finding1_keyword_waitlist_exclusion_catches_waitlist_queue_ladder() {
    let home = temp_dir("excl_waitlist");
    let resps = mcp_roundtrip(
        &home,
        &[(
            "ovo_growovo_search",
            json!({
                "query": "推广明确禁止任何形式的邀请制饥饿营销，直接全部开放让用户立即上手使用",
                "expanded_queries": [
                    "完全开放注册 无门槛即刻体验 自助上手",
                    "open access immediate self-serve onboarding no waitlist"
                ],
                "exclusions": ["invite_only", "邀请制", "饥饿营销", "waitlist"],
                "product": "growovo",
                "limit": 10
            }),
        )],
    );
    let sc = &resps[0]["result"]["structuredContent"];
    let pos_ids: Vec<&str> = sc["positive_candidates"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|c| c["id"].as_str())
        .collect();
    let exc_ids: Vec<&str> = sc["excluded_by_user_constraint"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|c| c["id"].as_str())
        .collect();
    assert!(
        !pos_ids.iter().any(|id| id.contains("waitlist-queue-ladder")),
        "waitlist-queue-ladder leaked into positive_candidates: {pos_ids:?}"
    );
    assert!(
        exc_ids.iter().any(|id| id.contains("waitlist-queue-ladder")),
        "waitlist-queue-ladder missing from excluded_by_user_constraint: {exc_ids:?}"
    );
    assert!(
        exc_ids.iter().any(|id| id.contains("invite-scarcity")),
        "invite-scarcity missing from excluded: {exc_ids:?}"
    );
    assert!(
        pos_ids.iter().any(|id| id.contains("open-registration")),
        "open-registration must stay positive: {pos_ids:?}"
    );
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn blind_finding2_catalog_exposes_principle_failure_modes_and_card_ids_lookup() {
    let home = temp_dir("catalog_detail");
    let resps = mcp_roundtrip(
        &home,
        &[
            ("ovo_experience_catalog", json!({"product": "growovo"})),
            (
                "ovo_experience_catalog",
                json!({"card_ids": ["growovo:champion-sales-kit", "growovo:data-benchmark-report"]}),
            ),
        ],
    );
    let all_cards = resps[0]["result"]["structuredContent"]["cards"].as_array().unwrap();
    assert!(all_cards.len() > 20);
    let first = &all_cards[0];
    assert!(first.get("principle").is_some(), "catalog missing principle");
    assert!(first.get("failure_modes").is_some(), "catalog missing failure_modes");
    assert!(first.get("counterexamples").is_some(), "catalog missing counterexamples");
    assert!(first.get("observable_metric").is_some(), "catalog missing observable_metric");
    assert!(first.get("stop_condition").is_some(), "catalog missing stop_condition");

    let lookup = &resps[1]["result"]["structuredContent"];
    assert_eq!(lookup["count"], 2);
    assert_eq!(lookup["missing_ids"].as_array().unwrap().len(), 0);
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn blind_finding3_suspended_scope_nodes_and_tradeoffs_survive_patch_and_auto_resume() {
    let home = temp_dir("suspend_resume");
    let mut sh_scope = BTreeMap::new();
    sh_scope.insert("region".to_string(), "shanghai".to_string());
    let mut sz_scope = BTreeMap::new();
    sz_scope.insert("region".to_string(), "shenzhen".to_string());
    let mut pub_scope = BTreeMap::new();
    pub_scope.insert("region".to_string(), "national".to_string());

    let lib: ExperienceLibrary = ovo_adovo::default_experience_library();
    let ret = lib.retrieve("上海和深圳分批预约人工辅导，官网公开注册", 6);
    let mut caps = BTreeMap::new();
    caps.insert("sh_slots".to_string(), 4);
    caps.insert("sz_slots".to_string(), 4);
    let mut sess = DecisionSession::open("s-sr", &json!({"ok": true}), caps, BTreeSet::new(), &ret);

    let p1 = PlanProposal {
        producer_id: "host".into(),
        fact_digest: sess.fact_digest.clone(),
        choices: vec!["cohort-onboarding".into(), "open-registration".into()],
        novel_proposals: vec![],
        nodes: vec![
            ActionNode {
                id: "sh_coach".into(),
                action: "book_coaching".into(),
                subject: "sh_ent".into(),
                resource: "sh_slots".into(),
                time_window: "daily".into(),
                units: 4,
                rationale: "sh".into(),
                observe: "m".into(),
                stop_if: "s".into(),
                strategy_ids: vec!["cohort-onboarding".into()],
                depends_on: vec![],
                scope: sh_scope.clone(),
                ..Default::default()
            },
            ActionNode {
                id: "sh_follow".into(),
                action: "checkin".into(),
                subject: "sh_ent".into(),
                resource: "".into(),
                time_window: "weekly".into(),
                units: 0,
                rationale: "sh follow".into(),
                observe: "m".into(),
                stop_if: "s".into(),
                strategy_ids: vec!["cohort-onboarding".into()],
                depends_on: vec!["sh_coach".into()],
                scope: sh_scope.clone(),
                ..Default::default()
            },
            ActionNode {
                id: "sz_coach".into(),
                action: "book_coaching".into(),
                subject: "sz_ent".into(),
                resource: "sz_slots".into(),
                time_window: "daily".into(),
                units: 4,
                rationale: "sz".into(),
                observe: "m".into(),
                stop_if: "s".into(),
                strategy_ids: vec!["cohort-onboarding".into()],
                depends_on: vec![],
                scope: sz_scope.clone(),
                ..Default::default()
            },
            ActionNode {
                id: "pub_signup".into(),
                action: "open_signup".into(),
                subject: "general".into(),
                resource: "".into(),
                time_window: "daily".into(),
                units: 0,
                rationale: "open".into(),
                observe: "m".into(),
                stop_if: "s".into(),
                strategy_ids: vec!["open-registration".into()],
                depends_on: vec![],
                scope: pub_scope,
                ..Default::default()
            },
        ],
        tradeoffs: vec![TradeoffNote {
            choices: vec!["cohort-onboarding".into(), "open-registration".into()],
            rationale: "Enterprise coaching bounded per region; general signup stays open.".into(),
        }],
        alternative: "group webinar".into(),
        revisit_when: "capacity shifts".into(),
        mode: None,
        remove_nodes: vec![],
        base_plan_version: None,
    };
    assert!(sess.commit_with_library(&p1, Some(&lib)).is_ok());

    // Simulate persistence roundtrip (disk save -> load) to verify tradeoff_notes survive!
    let saved = sess.to_persisted_json(None);
    let mut sess = DecisionSession::from_persisted_json(&saved).unwrap();
    assert_eq!(sess.tradeoff_notes.len(), 1, "tradeoff_notes must survive persistence");

    // Turn 2: Pause Shanghai + lower Shenzhen to 2.
    sess.apply_scope_controls(vec![sh_scope.clone()], vec![], vec![]);
    let mut upd_caps = BTreeMap::new();
    upd_caps.insert("sz_slots".to_string(), 2);
    let inv = sess.observe_with_updates(
        &json!({"budget_usd": 80000}),
        upd_caps,
        BTreeSet::new(),
        BTreeSet::new(),
        vec![],
        "pause shanghai & shrink sz to 2",
    );
    assert!(inv.contains(&"sh_coach".to_string()));
    assert!(inv.contains(&"sh_follow".to_string()));
    assert!(inv.contains(&"sz_coach".to_string()));
    assert!(!inv.contains(&"pub_signup".to_string()));

    // Turn 3: Patch ONLY Shenzhen (`mode: "patch"`, empty tradeoffs in patch).
    let p_patch = PlanProposal {
        producer_id: "host".into(),
        fact_digest: sess.fact_digest.clone(),
        choices: vec!["cohort-onboarding".into(), "open-registration".into()],
        novel_proposals: vec![],
        nodes: vec![ActionNode {
            id: "sz_coach".into(),
            action: "book_coaching".into(),
            subject: "sz_ent".into(),
            resource: "sz_slots".into(),
            time_window: "daily".into(),
            units: 2,
            rationale: "sz shrunk".into(),
            observe: "m".into(),
            stop_if: "s".into(),
            strategy_ids: vec!["cohort-onboarding".into()],
            depends_on: vec![],
            scope: sz_scope,
            ..Default::default()
        }],
        tradeoffs: vec![],
        alternative: "".into(),
        revisit_when: "".into(),
        mode: Some("patch".into()),
        remove_nodes: vec![],
        base_plan_version: None,
    };
    assert!(sess.commit_with_library(&p_patch, Some(&lib)).is_ok());
    assert!(sess.committed_nodes.contains(&"pub_signup".to_string()));
    assert!(sess.committed_nodes.contains(&"sz_coach".to_string()));
    // Shanghai nodes are parked in `suspended_plan_nodes`, NOT lost!
    let susp_ids: Vec<&str> = sess.suspended_plan_nodes.iter().map(|n| n.id.as_str()).collect();
    assert!(susp_ids.contains(&"sh_coach"), "sh_coach should be suspended: {susp_ids:?}");
    assert!(susp_ids.contains(&"sh_follow"), "sh_follow should be suspended: {susp_ids:?}");
    // Tradeoffs preserved!
    assert_eq!(sess.tradeoff_notes.len(), 1);

    // Roundtrip persist & resume Shanghai -> Shanghai nodes automatically reactivate!
    let saved2 = sess.to_persisted_json(None);
    let mut sess = DecisionSession::from_persisted_json(&saved2).unwrap();
    sess.apply_scope_controls(vec![], vec![sh_scope], vec![]);
    let inv_after_resume = sess.observe_with_updates(
        &json!({"shanghai": "active"}),
        BTreeMap::new(),
        BTreeSet::new(),
        BTreeSet::new(),
        vec![],
        "resume shanghai",
    );
    assert!(inv_after_resume.is_empty(), "resumed shanghai should pass capacity=4: {inv_after_resume:?}");
    assert!(sess.suspended_plan_nodes.is_empty());
    assert!(sess.committed_nodes.contains(&"sh_coach".to_string()));
    assert!(sess.committed_nodes.contains(&"sh_follow".to_string()));
    assert!(sess.committed_nodes.contains(&"sz_coach".to_string()));
    assert!(sess.committed_nodes.contains(&"pub_signup".to_string()));
    assert_eq!(sess.tradeoff_notes.len(), 1);
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn verovo_row_by_row_multi_currency_join_and_incremental_refund() {
    let dir = temp_dir("verovo_join");
    let usage = dir.join("usage.ndjson");
    let billing = dir.join("billing.ndjson");
    let refunds = dir.join("refunds.ndjson");

    std::fs::write(
        &usage,
        concat!(
            "{\"event_id\":\"e1\",\"expected_minor\":1000,\"currency\":\"USD\"}\n",
            "{\"event_id\":\"e2\",\"expected_minor\":1400,\"currency\":\"JPY\"}\n",
            "{\"event_id\":\"e3\",\"expected_minor\":2500,\"currency\":\"KWD\"}\n",
            "{\"event_id\":\"e4\",\"expected_minor\":500,\"currency\":\"USD\"}\n",
            "{\"event_id\":\"e5\",\"currency\":\"USD\"}\n"
        ),
    )
    .unwrap();
    std::fs::write(
        &billing,
        concat!(
            "{\"line_id\":\"b1\",\"event_id\":\"e1\",\"billed_minor\":1200,\"currency\":\"USD\"}\n",
            "{\"line_id\":\"b1_dup\",\"event_id\":\"e1\",\"billed_minor\":100,\"currency\":\"USD\",\"provider_error\":true,\"legitimate_retry\":false}\n",
            "{\"line_id\":\"b2\",\"event_id\":\"e2\",\"billed_minor\":1400,\"currency\":\"JPY\"}\n",
            "{\"line_id\":\"b3\",\"event_id\":\"e3\",\"billed_minor\":2500,\"currency\":\"KWD\"}\n",
            "{\"line_id\":\"b_orphan\",\"event_id\":\"ghost_9\",\"billed_minor\":999,\"currency\":\"USD\"}\n"
        ),
    )
    .unwrap();
    std::fs::write(
        &refunds,
        "{\"refund_id\":\"r1\",\"event_id\":\"e1\",\"refund_minor\":200,\"currency\":\"USD\"}\n",
    )
    .unwrap();

    let res = reconcile_join_ndjson_files(&usage, &billing, Some(&refunds)).unwrap();
    assert_eq!(res["status"], "PASS_WITH_GAP", "got {res}");
    assert_eq!(res["matched_events"], 3);
    assert_eq!(res["unbilled_usage_events"], 2); // e4 and e5
    assert_eq!(res["orphan_billing_lines"], 1);
    assert_eq!(res["duplicate_billing_events"], 1);
    assert_eq!(res["missing_amount_count"], 1); // e5
    assert_eq!(res["billed_by_currency"]["USD"]["decimal"], "22.99");
    assert_eq!(res["billed_by_currency"]["JPY"]["decimal"], "1400");
    assert_eq!(res["billed_by_currency"]["KWD"]["decimal"], "2.500");
    assert_eq!(res["confirmed_excess_by_currency"]["USD"]["decimal"], "1.00");
    assert_eq!(res["refunded_by_currency"]["USD"]["decimal"], "2.00");
    assert_eq!(res["net_billed_by_currency"]["USD"]["decimal"], "19.99");

    // Currency mismatch MUST fail closed!
    let bad_billing = dir.join("bad_billing.ndjson");
    std::fs::write(
        &bad_billing,
        "{\"line_id\":\"b1\",\"event_id\":\"e1\",\"billed_minor\":1000,\"currency\":\"EUR\"}\n",
    )
    .unwrap();
    let bad = reconcile_join_ndjson_files(&usage, &bad_billing, None).unwrap();
    assert_eq!(bad["status"], "FAIL");
    assert_eq!(bad["currency_mismatch_count"], 1);

    // Incremental +1 refund O(1) update verification:
    let mut rec = JoinReconciler::with_capacity(16);
    rec.ingest_usage_ndjson(&usage).unwrap();
    rec.ingest_billing_ndjson(&billing).unwrap();
    rec.ingest_refunds_ndjson(&refunds).unwrap();
    let t0 = Instant::now();
    rec.apply_incremental_refund("e2", Some(400), "JPY", None);
    let inc_us = t0.elapsed().as_micros();
    let after = rec.summary_json(inc_us as f64 / 1000.0);
    assert_eq!(after["net_billed_by_currency"]["JPY"]["decimal"], "1000");

    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn eight_workspace_concurrent_sqlite_wal_soak_and_rollback_recovery() {
    let root = temp_dir("sqlite_8ws");
    let barrier = Arc::new(Barrier::new(8));
    let mut handles = Vec::new();

    // Part A: 8 isolated workspaces running concurrent mixed WAL transactions + deliberate rollbacks.
    for ws_idx in 0..8usize {
        let db_path = root.join(format!("ws_{ws_idx}/ovo-state.db"));
        let bar = Arc::clone(&barrier);
        handles.push(std::thread::spawn(move || {
            let store = SqliteStore::open(&db_path).expect("open ws db");
            bar.wait();
            for i in 0..40usize {
                let tid = format!("t_{ws_idx}_{i}");
                store
                    .transaction(|tx| {
                        tx.upsert_task(
                            &tid,
                            "growovo",
                            "committed",
                            1,
                            &json!({"ws": ws_idx, "seq": i}),
                            "2026-12-26T13:00:00Z",
                        )?;
                        tx.insert_decision(
                            &tid,
                            "commit",
                            Some("open-registration"),
                            "PASS",
                            &json!({"seq": i}),
                            "2026-12-26T13:00:00Z",
                        )?;
                        Ok(())
                    })
                    .expect("commit tx");

                // Deliberate mid-transaction failure -> MUST roll back cleanly!
                let bad_tid = format!("rolled_back_{ws_idx}_{i}");
                let res: Result<(), String> = store.transaction(|tx| {
                    tx.upsert_task(
                        &bad_tid,
                        "growovo",
                        "partial",
                        1,
                        &json!({}),
                        "2026-12-26T13:00:00Z",
                    )?;
                    Err("simulated_crash_before_commit".into())
                });
                assert!(res.is_err());
            }
            drop(store);
            // Re-open from disk (crash/restart durability check).
            let reopened = SqliteStore::open(&db_path).expect("reopen ws db");
            let st = reopened.stats().expect("stats");
            assert_eq!(st["tables"]["tasks"], 40, "ws {ws_idx}: leaked rolled-back or lost tasks");
            assert_eq!(st["tables"]["decisions"], 40, "ws {ws_idx}: lost decisions");
        }));
    }
    for h in handles {
        h.join().expect("workspace thread panicked");
    }

    // Part B: 8 concurrent threads contending on ONE shared SQLite WAL DB for the SAME idempotency key.
    // Exactly 1 thread must acquire the reservation; 7 must see `false`; zero SQLITE_BUSY errors.
    let shared_db = root.join("shared/ovo-state.db");
    {
        let _init = SqliteStore::open(&shared_db).expect("init shared db");
    }
    let bar2 = Arc::new(Barrier::new(8));
    let mut winners = Vec::new();
    for worker in 0..8usize {
        let p = shared_db.clone();
        let b = Arc::clone(&bar2);
        winners.push(std::thread::spawn(move || {
            let store = SqliteStore::open(&p).expect("open shared");
            b.wait();
            let won = store
                .try_reserve_idempotency(
                    "shared_payment_key_001",
                    &format!("nonce_{worker}"),
                    &json!({"worker": worker}),
                    "2026-12-26T13:00:00Z",
                )
                .expect("idempotency reserve without busy error");
            // Each worker also writes its own unique task under WAL contention.
            store
                .transaction(|tx| {
                    tx.upsert_task(
                        &format!("shared_task_{worker}"),
                        "verovo",
                        "done",
                        1,
                        &json!({"worker": worker}),
                        "2026-12-26T13:00:00Z",
                    )
                })
                .expect("shared task write");
            won
        }));
    }
    let win_count: usize = winners.into_iter().map(|h| h.join().unwrap()).filter(|&w| w).count();
    assert_eq!(win_count, 1, "exactly 1 writer must win shared idempotency key");
    let final_shared = SqliteStore::open(&shared_db).unwrap();
    assert_eq!(final_shared.stats().unwrap()["tables"]["tasks"], 8);
    assert_eq!(final_shared.stats().unwrap()["tables"]["idempotency_keys"], 1);

    let _ = std::fs::remove_dir_all(&root);
}
