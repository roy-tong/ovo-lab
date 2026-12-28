//! Comprehensive verification suite for EVERY redline & P0 defect raised in
//! `RS-v4-首轮复核-20261226/复核.md`, PLUS anti-overfitting generalization probes
//! (unseen paraphrases, opposite scenarios, key-fact flips, irrelevant-fact invariance,
//! portable empty-directory execution, and a full 3-round MCP stdio closed loop).
use ovo_adovo::default_experience_library;
use ovo_engine::{
    audit_registry, build_lineage_report, check_delivery, windows_overlap, ActionNode,
    DecisionSession, GateOptions, PlanProposal, TradeoffNote,
};
use ovo_resovo::{decompose_question, route_multi_intent};
use ovo_verovo::reconcile_csv_file;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

fn ovo_bin() -> PathBuf {
    PathBuf::from(env!("CARGO_BIN_EXE_ovo"))
}

fn temp_dir(label: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "ovo-redline-{label}-{}",
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn p0_general_negation_across_prefix_midclause_suffix_and_unseen_paraphrases() {
    let lib = default_experience_library();
    let negated_variants = [
        "不要做邀请制稀缺，注册全部开放",
        "这次请不要做邀请制稀缺，注册全部开放",
        "不接受邀请制",
        "注册对所有人开放，邀请制这次就算了",
        "邀请制稀缺不适合我们，所有人都能注册",
        // Unseen paraphrases (not in the review report):
        "这轮发布先不搞邀请制，直接开放注册吧",
        "把邀请制排除掉，让新用户都能自助注册",
        "我们目前不打算采用邀请制稀缺，全面开放入口",
    ];
    for q in negated_variants {
        let res = lib.retrieve(q, 6);
        let pos_ids: Vec<&str> = res
            .positive_candidates
            .iter()
            .filter_map(|c| c["id"].as_str())
            .collect();
        let exc_ids: Vec<&str> = res
            .excluded_by_user_constraint
            .iter()
            .filter_map(|c| c["id"].as_str())
            .collect();
        assert!(
            !pos_ids.iter().any(|id| id.contains("invite-scarcity")),
            "Query `{q}` leaked invite-scarcity into positives: {pos_ids:?}"
        );
        assert!(
            exc_ids.iter().any(|id| id.contains("invite-scarcity")),
            "Query `{q}` failed to record invite-scarcity in excluded_by_user_constraint: {exc_ids:?}"
        );
    }

    // Opposite positive scenario: invite-scarcity SHOULD be surfaced when capacity is constrained.
    let positive_res = lib.retrieve("人手太少客服一天只能接十个人，怎么控制新用户有序接入？", 6);
    assert!(
        positive_res
            .positive_candidates
            .iter()
            .any(|c| c["id"].as_str().unwrap_or("").contains("invite-scarcity")),
        "Opposite positive scenario should surface invite-scarcity"
    );
}

#[test]
fn p0_folovo_and_askovo_general_negation_and_edit_object_distinction() {
    // Folovo review counterexamples + unseen paraphrases:
    let r1 = route_multi_intent("请把这份报告润色好");
    assert_eq!(r1["deliverables"], json!(["polish"]));
    assert_eq!(r1["advisory_only"], true);

    let r2 = route_multi_intent("请不要写文章，帮我润色现有内容");
    assert_eq!(r2["deliverables"], json!(["polish"]));
    assert!(r2["excluded_intents"].as_array().unwrap().iter().any(|v| v == "article"));

    let r3 = route_multi_intent("我只想润色原文，BP 这次不需要");
    assert_eq!(r3["deliverables"], json!(["polish"]));
    assert!(r3["excluded_intents"].as_array().unwrap().iter().any(|v| v == "deck"));

    let r4 = route_multi_intent("不要做PPT，只改一下这段话");
    assert_eq!(r4["deliverables"], json!(["polish"]));
    assert!(r4["excluded_intents"].as_array().unwrap().iter().any(|v| v == "deck"));

    let r5 = route_multi_intent("别写报告改成PPT");
    assert_eq!(r5["deliverables"], json!(["deck"]));
    assert!(r5["excluded_intents"].as_array().unwrap().iter().any(|v| v == "report"));

    // Unseen multi-deliverable paraphrase:
    let r6 = route_multi_intent("帮我把这份商业计划书改顺一点，另外写一份行业调研报告");
    let delivs6 = r6["deliverables"].as_array().unwrap();
    assert!(delivs6.iter().any(|v| v == "polish"), "{r6}");
    assert!(delivs6.iter().any(|v| v == "report"), "{r6}");
    assert!(!delivs6.iter().any(|v| v == "deck"), "editing existing BP should not add deck: {r6}");

    // Askovo review counterexample + unseen paraphrase:
    let a1 = decompose_question("我们没有流失问题，也不研究竞品，只想了解价格");
    let kinds1: Vec<&str> = a1["tracks"].as_array().unwrap().iter().filter_map(|t| t["kind"].as_str()).collect();
    assert_eq!(kinds1, vec!["pricing-sensitivity"], "unexpected tracks: {a1}");
    let excl1: Vec<&str> = a1["excluded_tracks"].as_array().unwrap().iter().filter_map(Value::as_str).collect();
    assert!(excl1.contains(&"churn-and-funnel"), "{a1}");
    assert!(excl1.contains(&"competitor-change"), "{a1}");

    let a2 = decompose_question("不用管体验摩擦，也不用看对手，重点排查退订原因");
    let kinds2: Vec<&str> = a2["tracks"].as_array().unwrap().iter().filter_map(|t| t["kind"].as_str()).collect();
    assert_eq!(kinds2, vec!["churn-and-funnel"], "unexpected tracks: {a2}");
}

#[test]
fn p0_session_enforces_excluded_strategies_unknown_ids_overlapping_windows_and_auto_invalidation() {
    let lib = default_experience_library();
    let res = lib.retrieve("不要做邀请制稀缺，注册全部开放", 6);
    let facts = json!({"signup": "open", "resource_capacities": {"human_coaching": 10}});
    let mut session = DecisionSession::open("s-redline", &facts, BTreeMap::new(), BTreeSet::new(), &res);

    // 1. Excluded strategy MUST be blocked at check & commit!
    let bad_excluded = PlanProposal {
        producer_id: "host".into(),
        fact_digest: session.fact_digest.clone(),
        choices: vec!["invite-scarcity".into()],
        novel_proposals: vec![],
        nodes: vec![ActionNode {
            id: "invite".into(),
            action: "invite-scarcity".into(),
            subject: "all_users".into(),
            resource: "".into(),
            time_window: "daily".into(),
            units: 0,
            rationale: "try anyway".into(),
            observe: "signups".into(),
            stop_if: "never".into(),
            strategy_ids: vec![],
            depends_on: vec![],
            scope: BTreeMap::new(),
            ..Default::default()
        }],
        tradeoffs: vec![],
        alternative: "".into(),
        revisit_when: "".into(),
        mode: None,
        remove_nodes: vec![],
        base_plan_version: None,
    };
    let errs = session.commit_with_library(&bad_excluded, Some(&lib)).unwrap_err();
    assert!(errs.iter().any(|e| e.code == "EXCLUDED_STRATEGY_CHOSEN"), "{errs:?}");

    // 2. Nonexistent catalog ID MUST be blocked in `choices`, while allowed in `novel_proposals`!
    let ghost_choice = PlanProposal {
        producer_id: "host".into(),
        fact_digest: session.fact_digest.clone(),
        choices: vec!["nonexistent-ghost-card-999".into()],
        novel_proposals: vec![],
        nodes: vec![],
        tradeoffs: vec![],
        alternative: "".into(),
        revisit_when: "".into(),
        mode: None,
        remove_nodes: vec![],
        base_plan_version: None,
    };
    let errs2 = session.commit_with_library(&ghost_choice, Some(&lib)).unwrap_err();
    assert!(errs2.iter().any(|e| e.code == "UNKNOWN_OR_RETRACTED_STRATEGY"), "{errs2:?}");

    // 3. Overlapping time windows: 09:00-11:00 (7) + 10:00-12:00 (7) > 10 MUST FAIL!
    assert!(windows_overlap("09:00-11:00", "10:00-12:00"));
    assert!(!windows_overlap("09:00-11:00", "11:00-13:00"));
    let overlap_plan = PlanProposal {
        producer_id: "host".into(),
        fact_digest: session.fact_digest.clone(),
        choices: vec!["open-registration".into(), "cohort-onboarding".into()],
        novel_proposals: vec!["custom-staggered-office-hours".into()],
        nodes: vec![
            ActionNode {
                id: "slot-a".into(),
                action: "schedule_coaching".into(),
                subject: "batch_a".into(),
                resource: "human_coaching".into(),
                time_window: "09:00-11:00".into(),
                units: 7,
                rationale: "morning".into(),
                observe: "wait".into(),
                stop_if: "overflow".into(),
                strategy_ids: vec![],
                depends_on: vec![],
                scope: BTreeMap::new(),
                ..Default::default()
            },
            ActionNode {
                id: "slot-b".into(),
                action: "schedule_coaching".into(),
                subject: "batch_b".into(),
                resource: "human_coaching".into(),
                time_window: "10:00-12:00".into(),
                units: 7,
                rationale: "late morning".into(),
                observe: "wait".into(),
                stop_if: "overflow".into(),
                strategy_ids: vec![],
                depends_on: vec![],
                scope: BTreeMap::new(),
                ..Default::default()
            },
        ],
        tradeoffs: vec![TradeoffNote {
            choices: vec!["open-registration".into(), "cohort-onboarding".into()],
            rationale: "open signup + bounded coaching slots".into(),
        }],
        alternative: "".into(),
        revisit_when: "".into(),
        mode: None,
        remove_nodes: vec![],
        base_plan_version: None,
    };
    let errs3 = session.check_proposal_with_library(&overlap_plan, Some(&lib)).unwrap_err();
    assert!(errs3.iter().any(|e| e.code == "RESOURCE_CAPACITY_EXCEEDED"), "{errs3:?}");

    // 4. Non-overlapping windows: 09:00-11:00 (7) + 11:00-13:00 (7) <= 10 MUST COMMIT!
    let mut non_overlap = overlap_plan.clone();
    non_overlap.nodes[1].time_window = "11:00-13:00".into();
    let committed = session.commit_with_library(&non_overlap, Some(&lib)).unwrap();
    assert_eq!(committed, vec!["slot-a", "slot-b"]);

    // 5. Key-fact flip: capacity drops from 10 -> 2 WITHOUT passing --invalidate!
    // Must AUTOMATICALLY invalidate committed nodes violating 7 > 2!
    let invalidated = session.observe_with_updates(
        &json!({"resource_capacities": {"human_coaching": 2}}),
        BTreeMap::new(),
        BTreeSet::new(),
        BTreeSet::new(),
        vec![],
        "coach out sick, cap reduced to 2",
    );
    assert!(invalidated.contains(&"slot-a".to_string()), "auto-invalidation missed slot-a: {invalidated:?}");

    // 6. Re-checking a 7-unit proposal against new facts MUST FAIL AND PRESERVE committed_nodes!
    let mut recheck_plan = non_overlap.clone();
    recheck_plan.fact_digest = session.fact_digest.clone();
    let errs4 = session.check_proposal_with_library(&recheck_plan, Some(&lib)).unwrap_err();
    assert!(errs4.iter().any(|e| e.code == "RESOURCE_CAPACITY_EXCEEDED"), "{errs4:?}");
    assert_eq!(
        session.committed_nodes,
        vec!["slot-a".to_string(), "slot-b".to_string()],
        "check_proposal must NEVER wipe committed_nodes!"
    );
}

#[test]
fn p0_delivery_gate_recursive_schema_stub_rejection_and_empty_dir_portability() {
    let dir = temp_dir("delivery-deep");
    // 1. Nested array item missing required `name` and `argv` -> MUST FAIL!
    fs::write(
        dir.join("replay.json"),
        serde_json::to_string_pretty(&json!({
            "schema": "ovo.replay-manifest/1",
            "contract_id": "c-1",
            "status": "AVAILABLE",
            "commands": [{}],
            "inputs": [],
            "missing": []
        }))
        .unwrap(),
    )
    .unwrap();
    // 2. Non-schema stub containing ONLY `{"schema": "folovo.delivery/1"}` -> MUST FAIL!
    fs::write(dir.join("stub.json"), r#"{"schema": "folovo.delivery/1"}"#).unwrap();

    // Pass a NON-EXISTENT contracts_dir to prove compile-time embedded portability!
    let bogus_contracts = dir.join("does-not-exist-contracts");
    let audit = audit_registry(&bogus_contracts);
    assert_eq!(audit["status"], "PASS", "portable embedded registry audit failed: {audit}");
    assert_eq!(audit["registry_source"], "embedded");
    assert!(audit["total"].as_u64().unwrap_or(0) >= 875);

    let gate = check_delivery(
        &dir,
        &GateOptions {
            required_files: vec![],
            contracts_dir: bogus_contracts,
            expected_task_id: String::new(),
            expected_action_id: String::new(),
            live_mode: true,
            now_iso: String::new(),
        },
    );
    assert_eq!(gate["verdict"], "FAIL", "gate must reject nested missing fields and stubs: {gate}");
    assert_eq!(gate["registry_source"], "embedded");
    let msgs: Vec<String> = gate["findings"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|f| f["message"].as_str().map(str::to_string))
        .collect();
    assert!(
        msgs.iter().any(|m| m.contains("commands[0].name")),
        "missing recursive commands[0].name check: {msgs:?}"
    );
    assert!(
        msgs.iter().any(|m| m.contains("commands[0].argv")),
        "missing recursive commands[0].argv check: {msgs:?}"
    );
    assert!(
        msgs.iter().any(|m| m.contains("empty_schema_stub:folovo.delivery/1")),
        "missing empty_schema_stub rejection: {msgs:?}"
    );
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn p0_verovo_csv_multiline_rfc4180_missing_currency_and_multi_scale() {
    let dir = temp_dir("verovo-csv");

    // 1. Blank currency MUST FAIL with MISSING_CURRENCY (never default to USD!)
    let blank_ccy = dir.join("blank_ccy.csv");
    fs::write(&blank_ccy, "amount,currency,description\n5.30,,api call\n").unwrap();
    let res1 = reconcile_csv_file(&blank_ccy).unwrap();
    assert_eq!(res1["status"], "FAIL", "{res1}");
    assert_eq!(res1["error"], "MISSING_CURRENCY", "{res1}");
    assert_eq!(res1["missing_currency_count"], 1, "{res1}");

    // 2. Quoted multi-line description MUST parse as 1 row, NOT 2!
    let multiline = dir.join("multiline.csv");
    fs::write(
        &multiline,
        "amount,currency,description,provider_error,legitimate_retry\n12.50,USD,\"line one\nline two with \"\"quotes\"\"\",false,\n",
    )
    .unwrap();
    let res2 = reconcile_csv_file(&multiline).unwrap();
    assert_eq!(res2["status"], "PASS", "{res2}");
    assert_eq!(res2["rows_processed"], 1, "RFC-4180 multiline record split into >1 rows: {res2}");
    assert_eq!(res2["billed_by_currency"]["USD"]["minor"], "1250");

    // 3. 0-decimal JPY and 3-decimal KWD exact minor units + unverified retry gap:
    let kwd_csv = dir.join("kwd.csv");
    fs::write(
        &kwd_csv,
        "amount,currency,description,provider_error,legitimate_retry\n1.255,KWD,api call,true,\n",
    )
    .unwrap();
    let res3 = reconcile_csv_file(&kwd_csv).unwrap();
    assert_eq!(res3["status"], "PASS_WITH_GAP", "{res3}");
    assert_eq!(res3["pending_retry_count"], 1, "{res3}");
    assert_eq!(res3["billed_by_currency"]["KWD"]["minor"], "1255");
    assert_eq!(res3["billed_by_currency"]["KWD"]["decimal"], "1.255");

    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn p0_lineage_does_not_double_count_check_plus_commit() {
    let dir = temp_dir("lineage");
    let log = dir.join("lineage.jsonl");
    let lines = [
        json!({"event":"open","session":{"session_id":"s1","retrieved_ids":["open-registration"]}}),
        json!({"event":"check","session":{"session_id":"s1","chosen_ids":["open-registration"],"conflicts":[]}}),
        json!({"event":"commit","session":{"session_id":"s1","chosen_ids":["open-registration"],"conflicts":[]}}),
    ];
    let body: String = lines.iter().map(|v| format!("{v}\n")).collect();
    fs::write(&log, body).unwrap();
    let rep = build_lineage_report(&log, &default_experience_library());
    assert_eq!(rep["committed_card_session_counts"]["open-registration"], 1, "{rep}");
    assert_eq!(rep["committed_sessions_count"], 1, "{rep}");
    assert_eq!(rep["commits_without_outcome_unknown"], 1, "{rep}");
    let _ = fs::remove_dir_all(&dir);
}

#[test]
fn p0_auth_cli_requires_ed25519_trust_store_uses_real_clock_and_persists_revocation() {
    let home = temp_dir("auth-cli");
    let run = |args: &[&str]| -> (i32, Value) {
        let out = Command::new(ovo_bin())
            .env("OVO_HOME", &home)
            .args(args)
            .output()
            .unwrap();
        let code = out.status.code().unwrap_or(-1);
        let text = String::from_utf8_lossy(&out.stdout);
        let val: Value = serde_json::from_str(&text).unwrap_or_else(|_| json!({"raw": text.to_string()}));
        (code, val)
    };

    // 1. Keygen
    let (c0, kg) = run(&["auth", "keygen"]);
    assert_eq!(c0, 0);
    let key_id = kg["key_id"].as_str().unwrap();
    let sk = kg["secret_key_hex"].as_str().unwrap();
    let pk = kg["public_key_hex"].as_str().unwrap();

    // 2. Trust store
    let ts_path = home.join("ts.json");
    let (c1, _) = run(&[
        "auth", "trust-add",
        "--store", ts_path.to_str().unwrap(),
        "--key-id", key_id,
        "--public-key", pk,
        "--role", "owner",
    ]);
    assert_eq!(c1, 0);

    // 3. Request + Unsigned receipt with spoofed `issuer_verified: true` MUST FAIL in live mode!
    let req_path = home.join("req.json");
    fs::write(
        &req_path,
        serde_json::to_string_pretty(&json!({
            "action": "budget_shift",
            "target": "meta:cmp1",
            "amount_minor": 10000,
            "currency": "USD",
            "expires_at": "2099-01-01T00:00:00Z",
            "payload_digest": "sha256:aaa",
            "nonce": "nonce-persist-1"
        }))
        .unwrap(),
    )
    .unwrap();
    let spoof_rcp = home.join("spoof.json");
    fs::write(
        &spoof_rcp,
        serde_json::to_string_pretty(&json!({
            "receipt_id": "rcp-1",
            "intent_digest": "sha256:placeholder",
            "issuer_role": "owner",
            "issuer_verified": true,
            "expires_at": "2099-01-01T00:00:00Z"
        }))
        .unwrap(),
    )
    .unwrap();
    let (c_spoof, v_spoof) = run(&[
        "auth", "verify",
        "--request", req_path.to_str().unwrap(),
        "--receipt", spoof_rcp.to_str().unwrap(),
    ]);
    assert_eq!(c_spoof, 1, "Spoofed issuer_verified without trust store MUST fail live mode: {v_spoof}");
    let expected_digest = v_spoof["expected_intent_digest"].as_str().unwrap().to_string();

    // 4. Sign legitimately with Ed25519
    let raw_rcp = home.join("raw_rcp.json");
    let signed_rcp = home.join("signed_rcp.json");
    fs::write(
        &raw_rcp,
        serde_json::to_string_pretty(&json!({
            "receipt_id": "rcp-real-1",
            "intent_digest": expected_digest,
            "issuer_role": "owner",
            "expires_at": "2099-01-01T00:00:00Z"
        }))
        .unwrap(),
    )
    .unwrap();
    let (c_sign, _) = run(&[
        "auth", "sign",
        "--receipt", raw_rcp.to_str().unwrap(),
        "--secret-key", sk,
        "--out", signed_rcp.to_str().unwrap(),
    ]);
    assert_eq!(c_sign, 0);

    // 5. Verify with real wall clock & trust store + consume nonce -> PASS!
    let (c_ok, v_ok) = run(&[
        "auth", "verify",
        "--request", req_path.to_str().unwrap(),
        "--receipt", signed_rcp.to_str().unwrap(),
        "--trust-store", ts_path.to_str().unwrap(),
        "--consume-nonce",
    ]);
    assert_eq!(c_ok, 0, "Valid Ed25519 receipt must pass: {v_ok}");
    // Verify real wall clock was used (not hardcoded 2026-12-26T00:00:00Z)
    assert_ne!(v_ok["now_iso"], "2026-12-26T00:00:00Z");

    // 6. Replaying same nonce in a NEW process MUST FAIL (cross-process persistence)!
    let (c_replay, v_replay) = run(&[
        "auth", "verify",
        "--request", req_path.to_str().unwrap(),
        "--receipt", signed_rcp.to_str().unwrap(),
        "--trust-store", ts_path.to_str().unwrap(),
    ]);
    assert_eq!(c_replay, 1, "Consumed nonce replay across processes MUST fail: {v_replay}");
    assert!(v_replay["reasons"].as_array().unwrap().iter().any(|r| r == "nonce_already_consumed"));

    let _ = fs::remove_dir_all(&home);
}

#[test]
fn p0_pure_rust_install_zero_python_and_compat_non_zero_unknown() {
    let home = temp_dir("native-install");
    let out = Command::new(ovo_bin())
        .env("OVO_HOME", &home)
        .env("PATH", "") // NO python, NO uv, NO pip on PATH!
        .args(["install", "--json"])
        .output()
        .unwrap();
    assert!(out.status.success(), "Zero-PATH pure-Rust install failed: {}", String::from_utf8_lossy(&out.stderr));
    let val: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(val["ok"], true);
    assert_eq!(val["python_used"], false);
    assert!(val["aliases_created"].as_u64().unwrap_or(0) >= 20);
    assert_eq!(val["full_runtime_command"], "ovo install all --legacy-python");
    assert!(val["unavailable_python_actions"].as_array().unwrap().len() >= 6);
    assert!(!home.join("runtime/venv").exists(), "Must NOT create Python venv");

    // Unknown subcommand on ovo-eval compat MUST exit non-zero!
    let bad = Command::new(ovo_bin())
        .env("OVO_HOME", &home)
        .args(["compat", "ovo-eval", "totally-unknown-cmd"])
        .output()
        .unwrap();
    assert!(!bad.status.success(), "Unknown ovo-eval subcommand must exit non-zero");

    // Known `--help` on legacy commands MUST exit 0!
    for legacy in ["askovo", "mkt", "verovo", "folovo", "vidovo", "resovo", "adovo", "ovo-eval"] {
        let help = Command::new(ovo_bin())
            .env("OVO_HOME", &home)
            .args(["compat", legacy, "--help"])
            .output()
            .unwrap();
        assert!(help.status.success(), "compat {legacy} --help failed");
    }

    let _ = fs::remove_dir_all(&home);
}

#[test]
fn p0_mcp_stdio_three_round_closed_loop_simulation() {
    let home = temp_dir("mcp-loop");
    let mut child = Command::new(ovo_bin())
        .env("OVO_HOME", &home)
        .arg("mcp")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();

    let mut stdin = child.stdin.take().unwrap();
    let reqs = vec![
        json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}),
        json!({"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}),
        // Round 1: open signup + limited coaching (cap 10), host supplies expanded queries
        json!({
            "jsonrpc":"2.0","id":3,"method":"tools/call",
            "params":{
                "name":"ovo_session_open",
                "arguments":{
                    "session_id":"loop-3r",
                    "query":"注册全部开放，人工辅导每天十人",
                    "expanded_queries":["开放注册 自助引导","分批引导 预约排期"],
                    "facts":{"signup":"open","resource_capacities":{"human_coaching":10}},
                    "resource_capacities":{"human_coaching":10}
                }
            }
        }),
        // Verify full catalog is accessible on demand
        json!({
            "jsonrpc":"2.0","id":4,"method":"tools/call",
            "params":{"name":"ovo_experience_catalog","arguments":{"product":"growovo"}}
        }),
    ];
    for r in &reqs {
        writeln!(stdin, "{r}").unwrap();
    }
    drop(stdin);
    let output = child.wait_with_output().unwrap();
    assert!(output.status.success());
    let lines: Vec<Value> = String::from_utf8_lossy(&output.stdout)
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect();
    assert_eq!(lines.len(), 4);

    // Check tools/list exposes the full closed loop (20 tools including session_open/check/commit/observe)
    let tool_names: Vec<&str> = lines[1]["result"]["tools"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|t| t["name"].as_str())
        .collect();
    for required in [
        "ovo_session_open",
        "ovo_session_check",
        "ovo_session_commit",
        "ovo_session_observe",
        "ovo_experience_catalog",
    ] {
        assert!(tool_names.contains(&required), "MCP missing {required}: {tool_names:?}");
    }

    let digest1 = lines[2]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();
    assert!(lines[3]["result"]["structuredContent"]["count"].as_u64().unwrap() >= 100);

    // Second MCP process: commit Round 1 -> observe Round 2 (cut capacity to 2 + forbid invite) -> observe Round 3 (restore cap to 15, KEEP invite ban!)
    let mut child2 = Command::new(ovo_bin())
        .env("OVO_HOME", &home)
        .arg("mcp")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin2 = child2.stdin.take().unwrap();
    let reqs2 = vec![
        // Commit 7 coaching slots in Round 1
        json!({
            "jsonrpc":"2.0","id":10,"method":"tools/call",
            "params":{
                "name":"ovo_session_commit",
                "arguments":{
                    "session_id":"loop-3r",
                    "proposal":{
                        "producer_id":"host-ai",
                        "fact_digest": digest1,
                        "choices":["open-registration","cohort-onboarding"],
                        "nodes":[
                            {"id":"signup","action":"open_signup","subject":"all","resource":"self_serve","time_window":"daily","units":0},
                            {"id":"coach-am","action":"schedule_coaching","subject":"cohort_1","resource":"human_coaching","time_window":"09:00-11:00","units":7}
                        ],
                        "tradeoffs":[{"choices":["open-registration","cohort-onboarding"],"rationale":"open reach with bounded human coaching"}]
                    }
                }
            }
        }),
        // Round 2: cut capacity to 2 AND forbid invite-scarcity -> must AUTO-invalidate `coach-am`!
        json!({
            "jsonrpc":"2.0","id":11,"method":"tools/call",
            "params":{
                "name":"ovo_session_observe",
                "arguments":{
                    "session_id":"loop-3r",
                    "facts":{"resource_capacities":{"human_coaching":2}},
                    "add_forbidden_actions":["invite-scarcity"],
                    "note":"round 2: capacity dropped to 2 and invite banned"
                }
            }
        }),
        // Round 3: restore capacity to 15 while KEEPING invite ban!
        json!({
            "jsonrpc":"2.0","id":12,"method":"tools/call",
            "params":{
                "name":"ovo_session_observe",
                "arguments":{
                    "session_id":"loop-3r",
                    "facts":{"resource_capacities":{"human_coaching":15}},
                    "note":"round 3: capacity restored to 15, invite remains banned"
                }
            }
        }),
    ];
    for r in &reqs2 {
        writeln!(stdin2, "{r}").unwrap();
    }
    drop(stdin2);
    let out2 = child2.wait_with_output().unwrap();
    assert!(out2.status.success());
    let lines2: Vec<Value> = String::from_utf8_lossy(&out2.stdout)
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect();
    assert_eq!(lines2[0]["result"]["structuredContent"]["ok"], true);
    // Round 2 auto-invalidated ONLY `coach-am` (not `signup`!)
    let inv_r2 = lines2[1]["result"]["structuredContent"]["session"]["invalidated_nodes"]
        .as_array()
        .unwrap();
    assert_eq!(inv_r2, &vec![json!("coach-am")], "Round 2 should auto-invalidate coach-am only: {inv_r2:?}");

    // Round 3 restored capacity to 15 AND kept invite-scarcity banned!
    let r3_session = &lines2[2]["result"]["structuredContent"]["session"];
    assert_eq!(r3_session["resource_capacities"]["human_coaching"], 15);
    assert!(
        r3_session["excluded_strategy_ids"]
            .as_array()
            .unwrap()
            .iter()
            .any(|v| v == "invite-scarcity"),
        "Round 3 must retain invite-scarcity ban: {r3_session}"
    );
    let digest3 = r3_session["fact_digest"].as_str().unwrap().to_string();

    // Attempt to use banned invite-scarcity in Round 3 MUST still fail!
    let mut child3 = Command::new(ovo_bin())
        .env("OVO_HOME", &home)
        .arg("mcp")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin3 = child3.stdin.take().unwrap();
    writeln!(
        stdin3,
        "{}",
        json!({
            "jsonrpc":"2.0","id":20,"method":"tools/call",
            "params":{
                "name":"ovo_session_commit",
                "arguments":{
                    "session_id":"loop-3r",
                    "proposal":{
                        "producer_id":"host-ai",
                        "fact_digest": digest3,
                        "choices":["invite-scarcity"],
                        "nodes":[]
                    }
                }
            }
        })
    )
    .unwrap();
    drop(stdin3);
    let out3 = child3.wait_with_output().unwrap();
    let v3: Value = serde_json::from_slice(&out3.stdout).unwrap();
    assert_eq!(v3["result"]["structuredContent"]["ok"], false);
    assert!(v3["result"]["structuredContent"]["session"]["conflicts"]
        .as_array()
        .unwrap()
        .iter()
        .any(|c| c["code"] == "EXCLUDED_STRATEGY_CHOSEN"));

    let _ = fs::remove_dir_all(&home);
}
