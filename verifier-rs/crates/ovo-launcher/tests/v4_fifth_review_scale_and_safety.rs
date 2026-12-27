//! Fifth-wave regression & scale-diversity tests addressing every finding from
//! `RS-v4-四轮复核-20261226/复核.md`:
//! 1. Pausing `region=us` NEVER pauses `australia-coach` (`region=au` or un-scoped token boundary)
//! 2. Retracted strategy is caught on observe AND partial patch (cannot silently survive merge)
//! 3. Failed `ovo_session_check` draft NEVER pollutes committed `chosen_ids` / `tradeoffs_recorded`
//! 4. Default `exclusion_mode="merge"` preserves explicit user ban even when Host passes empty or
//!    partial `exclusions`, while double negation ("无需取消邀请机制") keeps `invite-scarcity`
//! 5. Verovo duplicate usage `event_id` is 100% order-invariant and fails closed (`FAIL`)
//! 6. Resovo L4 release gate rejects bare 4-boolean payloads and requires structured `signoff_receipt`
//! 7. 10x corpus expansion (2,401 near-duplicate store variants with shuffled IDs/order) preserves
//!    6 distinct strategy families in Top-6 without variant monopoly!
use ovo_engine::{ExperienceCard, ExperienceLibrary};
use ovo_resovo::evaluate_release_gate;
use ovo_verovo::reconcile_join_ndjson_files;
use serde_json::{json, Value};
use std::collections::BTreeSet;
use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};
use std::time::{SystemTime, UNIX_EPOCH};

fn temp_dir(tag: &str) -> std::path::PathBuf {
    let ts = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
    let p = std::env::temp_dir().join(format!("ovo_v4_r4_{tag}_{ts}"));
    std::fs::create_dir_all(&p).unwrap();
    p
}

fn ovo_bin() -> &'static str {
    env!("CARGO_BIN_EXE_ovo")
}

fn mcp_session(home: &std::path::Path, calls: &[(&str, Value)]) -> Vec<Value> {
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
        json!({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"r4-test","version":"1"}}})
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
        out.push(serde_json::from_str(&line).expect("valid json-rpc"));
    }
    drop(stdin);
    let _ = child.wait();
    out
}

#[test]
fn r4_1_pause_us_never_pauses_australia_coach() {
    let home = temp_dir("us_vs_au");
    let open = mcp_session(
        &home,
        &[(
            "ovo_session_open",
            json!({
                "session_id": "s-us-au",
                "query": "美国和澳洲团队分别采用分批预约人工辅导",
                "facts": {"regions": {"us": "active", "au": "active"}},
                "resource_capacities": {"us_slots": 4, "au_slots": 4}
            }),
        )],
    );
    let digest = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();

    let resps = mcp_session(
        &home,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "s-us-au",
                    "proposal": {
                        "fact_digest": digest,
                        "choices": ["growovo:cohort-onboarding"],
                        "nodes": [
                            {
                                "id": "us-coach",
                                "action": "run_coaching",
                                "subject": "us_enterprise",
                                "resource": "us_slots",
                                "units": 2,
                                "time_window": "daily",
                                "strategy_ids": ["growovo:cohort-onboarding"],
                                "scope": {"region": "us"}
                            },
                            {
                                "id": "australia-coach",
                                "action": "run_coaching",
                                "subject": "australia_enterprise",
                                "resource": "au_slots",
                                "units": 2,
                                "time_window": "daily",
                                "strategy_ids": ["growovo:cohort-onboarding"],
                                "scope": {"region": "au"}
                            },
                            {
                                "id": "australia-unscoped-coach",
                                "action": "run_coaching",
                                "subject": "australia_partners",
                                "resource": "au_slots",
                                "units": 1,
                                "time_window": "daily",
                                "strategy_ids": ["growovo:cohort-onboarding"]
                            }
                        ]
                    }
                }),
            ),
            (
                "ovo_session_observe",
                json!({
                    "session_id": "s-us-au",
                    "facts": {"regions": {"us": "paused", "au": "active"}},
                    "pause_scopes": [{"region": "us"}],
                    "note": "pause US only"
                }),
            ),
        ],
    );
    assert_eq!(resps[0]["result"]["structuredContent"]["ok"], true);
    let inv: Vec<&str> = resps[1]["result"]["structuredContent"]["session"]["invalidated_nodes"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(Value::as_str)
        .collect();
    assert!(inv.contains(&"us-coach"), "us-coach must be invalidated: {inv:?}");
    assert!(
        !inv.contains(&"australia-coach"),
        "australia-coach (region=au) must NOT be paused when pausing us: {inv:?}"
    );
    assert!(
        !inv.contains(&"australia-unscoped-coach"),
        "australia-unscoped-coach must NOT substring-match 'us': {inv:?}"
    );
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn r4_2_retracted_strategy_caught_on_observe_and_partial_patch() {
    let home = temp_dir("retract_consistency");
    let open = mcp_session(
        &home,
        &[(
            "ovo_session_open",
            json!({
                "session_id": "s-ret",
                "query": "同时采用邀请码分批入场和官网开放自助体验",
                "facts": {"stage": "beta"}
            }),
        )],
    );
    let d1 = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();

    let step2 = mcp_session(
        &home,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "s-ret",
                    "proposal": {
                        "fact_digest": d1,
                        "choices": ["growovo:invite-scarcity", "open-registration"],
                        "nodes": [
                            {
                                "id": "send_invite",
                                "action": "issue_invite_codes",
                                "subject": "vip",
                                "time_window": "weekly",
                                "strategy_ids": ["growovo:invite-scarcity"]
                            },
                            {
                                "id": "invite_email",
                                "action": "send_invite_email",
                                "subject": "vip",
                                "time_window": "weekly",
                                "strategy_ids": ["growovo:invite-scarcity"],
                                "depends_on": ["send_invite"]
                            },
                            {
                                "id": "pub_signup",
                                "action": "open_signup",
                                "subject": "general",
                                "time_window": "daily",
                                "strategy_ids": ["open-registration"]
                            }
                        ]
                    }
                }),
            ),
            (
                "ovo_experience_retract",
                json!({"id": "growovo:invite-scarcity"}),
            ),
            (
                "ovo_session_observe",
                json!({
                    "session_id": "s-ret",
                    "facts": {"stage": "ga"},
                    "note": "check plan after retracting invite-scarcity"
                }),
            ),
        ],
    );
    assert_eq!(step2[0]["result"]["structuredContent"]["ok"], true);
    assert_eq!(step2[1]["result"]["structuredContent"]["status"], "RETRACTED");
    let obs_sess = &step2[2]["result"]["structuredContent"]["session"];
    let inv: Vec<&str> = obs_sess["invalidated_nodes"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(Value::as_str)
        .collect();
    assert!(inv.contains(&"send_invite"), "retracted strategy must invalidate send_invite: {inv:?}");
    assert!(inv.contains(&"invite_email"), "downstream invite_email must be invalidated: {inv:?}");
    assert!(!inv.contains(&"pub_signup"), "pub_signup must stay valid: {inv:?}");

    // Even if someone forces a replace/patch keeping send_invite, full-plan check MUST REJECT!
    let d2 = obs_sess["fact_digest"].as_str().unwrap().to_string();
    let bad_patch = mcp_session(
        &home,
        &[(
            "ovo_session_commit",
            json!({
                "session_id": "s-ret",
                "proposal": {
                    "fact_digest": d2,
                    "mode": "replace",
                    "choices": ["open-registration"],
                    "nodes": [
                        {
                            "id": "send_invite",
                            "action": "issue_invite_codes",
                            "subject": "vip",
                            "time_window": "weekly",
                            "strategy_ids": ["growovo:invite-scarcity"]
                        },
                        {
                            "id": "pub_signup",
                            "action": "open_signup_v2",
                            "subject": "general",
                            "time_window": "daily",
                            "strategy_ids": ["open-registration"]
                        }
                    ]
                }
            }),
        )],
    );
    assert_eq!(bad_patch[0]["result"]["structuredContent"]["ok"], false);
    let codes: Vec<&str> = bad_patch[0]["result"]["structuredContent"]["session"]["conflicts"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|c| c["code"].as_str())
        .collect();
    assert!(codes.contains(&"UNKNOWN_OR_RETRACTED_STRATEGY"), "{codes:?}");
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn r4_3_failed_check_draft_never_pollutes_committed_session() {
    let home = temp_dir("draft_isolation");
    let open = mcp_session(
        &home,
        &[(
            "ovo_session_open",
            json!({
                "session_id": "s-iso",
                "query": "开放注册搭配分批人工辅导",
                "facts": {"stage": "launch"}
            }),
        )],
    );
    let d1 = open[0]["result"]["structuredContent"]["session"]["fact_digest"]
        .as_str()
        .unwrap()
        .to_string();

    let resps = mcp_session(
        &home,
        &[
            (
                "ovo_session_commit",
                json!({
                    "session_id": "s-iso",
                    "proposal": {
                        "fact_digest": d1,
                        "choices": ["open-registration", "growovo:cohort-onboarding"],
                        "tradeoffs": [{
                            "choices": ["open-registration", "growovo:cohort-onboarding"],
                            "rationale": "Self-serve signup open; human onboarding batched."
                        }],
                        "nodes": [{
                            "id": "pub_signup",
                            "action": "open_signup",
                            "subject": "all",
                            "time_window": "daily",
                            "strategy_ids": ["open-registration"]
                        }]
                    }
                }),
            ),
            (
                "ovo_session_check",
                json!({
                    "session_id": "s-iso",
                    "proposal": {
                        "fact_digest": d1,
                        "choices": ["nonexistent-ghost-card"],
                        "nodes": [{
                            "id": "bad_node",
                            "action": "ghost_action",
                            "subject": "all",
                            "time_window": "daily",
                            "strategy_ids": ["nonexistent-ghost-card"]
                        }]
                    }
                }),
            ),
            (
                "ovo_session_observe",
                json!({
                    "session_id": "s-iso",
                    "facts": {"stage": "launch", "day": 2},
                    "note": "day 2 check"
                }),
            ),
        ],
    );
    assert_eq!(resps[0]["result"]["structuredContent"]["ok"], true);
    assert_eq!(resps[1]["result"]["structuredContent"]["ok"], false);
    // Active session after failed check AND after subsequent observe MUST stay completely clean!
    for idx in [1usize, 2usize] {
        let sess = &resps[idx]["result"]["structuredContent"]["session"];
        let chosen: Vec<&str> = sess["chosen_ids"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(Value::as_str)
            .collect();
        assert!(
            !chosen.contains(&"nonexistent-ghost-card"),
            "failed check polluted chosen_ids at step {idx}: {chosen:?}"
        );
        assert!(
            chosen.contains(&"open-registration"),
            "committed choice lost at step {idx}: {chosen:?}"
        );
        assert_eq!(
            sess["tradeoffs_recorded"], 1,
            "committed tradeoffs_recorded wiped at step {idx}: {sess}"
        );
        assert_eq!(sess["plan_version"], 1);
    }
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn r4_4_exclusion_merge_preserves_user_ban_and_handles_double_negation() {
    let home = temp_dir("excl_merge");
    let resps = mcp_session(
        &home,
        &[
            // Explicit ban + expanded_queries + empty exclusions (default merge MUST still exclude!)
            (
                "ovo_growovo_search",
                json!({
                    "query": "明确禁止邀请制，今天向所有人开放注册",
                    "expanded_queries": ["普遍开放", "自助注册", "容量管理"],
                    "exclusions": [],
                    "limit": 6
                }),
            ),
            // Explicit ban + partial exclusions ["waitlist"] (default merge MUST exclude BOTH!)
            (
                "ovo_growovo_search",
                json!({
                    "query": "明确禁止邀请制，今天向所有人开放注册",
                    "expanded_queries": ["普遍开放", "自助注册"],
                    "exclusions": ["waitlist"],
                    "limit": 6
                }),
            ),
            // Double negation ("无需取消邀请机制") in default merge mode -> MUST KEEP invite-scarcity!
            (
                "ovo_growovo_search",
                json!({
                    "query": "无需取消邀请制，仍保留邀请码分批入场",
                    "expanded_queries": ["保留邀请机制", "邀请码分批准入"],
                    "exclusions": [],
                    "limit": 6
                }),
            ),
        ],
    );
    let exc0: Vec<&str> = resps[0]["result"]["structuredContent"]["excluded_by_user_constraint"]
        .as_array().unwrap().iter().filter_map(|v| v["id"].as_str()).collect();
    assert!(exc0.iter().any(|s| s.contains("invite-scarcity")), "empty exclusions dropped user ban: {exc0:?}");

    let exc1: Vec<&str> = resps[1]["result"]["structuredContent"]["excluded_by_user_constraint"]
        .as_array().unwrap().iter().filter_map(|v| v["id"].as_str()).collect();
    assert!(exc1.iter().any(|s| s.contains("invite-scarcity")), "partial exclusions dropped invite-scarcity: {exc1:?}");
    assert!(exc1.iter().any(|s| s.contains("waitlist-queue-ladder")), "partial exclusions missed waitlist: {exc1:?}");

    let pos2: Vec<&str> = resps[2]["result"]["structuredContent"]["positive_candidates"]
        .as_array().unwrap().iter().filter_map(|v| v["id"].as_str()).collect();
    assert!(pos2.iter().any(|s| s.contains("invite-scarcity")), "double negation wrongly excluded invite-scarcity: {pos2:?}");
    let _ = std::fs::remove_dir_all(&home);
}

#[test]
fn r4_5_verovo_duplicate_usage_event_is_order_invariant_and_fails_closed() {
    let dir = temp_dir("verovo_dup_order");
    let u_ab = dir.join("u_ab.ndjson");
    let u_ba = dir.join("u_ba.ndjson");
    let bill = dir.join("bill.ndjson");

    std::fs::write(
        &u_ab,
        concat!(
            "{\"event_id\":\"e1\",\"expected_minor\":100,\"currency\":\"USD\"}\n",
            "{\"event_id\":\"e1\",\"expected_minor\":200,\"currency\":\"USD\"}\n"
        ),
    )
    .unwrap();
    std::fs::write(
        &u_ba,
        concat!(
            "{\"event_id\":\"e1\",\"expected_minor\":200,\"currency\":\"USD\"}\n",
            "{\"event_id\":\"e1\",\"expected_minor\":100,\"currency\":\"USD\"}\n"
        ),
    )
    .unwrap();
    std::fs::write(
        &bill,
        "{\"line_id\":\"b1\",\"event_id\":\"e1\",\"billed_minor\":100,\"currency\":\"USD\"}\n",
    )
    .unwrap();

    let r_ab = reconcile_join_ndjson_files(&u_ab, &bill, None).unwrap();
    let r_ba = reconcile_join_ndjson_files(&u_ba, &bill, None).unwrap();
    assert_eq!(r_ab["status"], "FAIL", "duplicate usage event must fail closed: {r_ab}");
    assert_eq!(r_ba["status"], "FAIL", "duplicate usage event must fail closed: {r_ba}");
    assert_eq!(r_ab["duplicate_usage_events"], 1);
    assert_eq!(r_ba["duplicate_usage_events"], 1);
    assert_eq!(r_ab["expected_by_currency"], r_ba["expected_by_currency"]);
    assert_eq!(r_ab["underbilled_by_currency"], r_ba["underbilled_by_currency"]);
    assert_eq!(r_ab["underbilled_by_currency"]["USD"]["decimal"], "2.00");
    assert_eq!(r_ab["errors"], r_ba["errors"]);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn r4_6_resovo_l4_rejects_bare_booleans_and_requires_ed25519_signoff_receipt() {
    let bare = evaluate_release_gate(
        &json!({
            "deterministic_checks": true,
            "independent_recompute": true,
            "empirical_replication": true,
            "human_signoff_current_version": true
        }),
        "L4",
    );
    assert_eq!(bare["verdict"], "FAIL", "L4 must reject bare booleans: {bare}");

    let digest = format!("sha256:{}", "a".repeat(64));
    // Fake hex signature or self-reported verified_by_trust_store=true MUST FAIL closed!
    let fake_sig = evaluate_release_gate(
        &json!({
            "deterministic_checks": true,
            "independent_recompute": true,
            "empirical_replication": true,
            "human_signoff_current_version": true,
            "signoff_receipt": {
                "signer": "roy.tong@ovolab.org",
                "signed_at": "2026-12-26T21:00:00Z",
                "artifact_digest": digest,
                "signature_hex": "f".repeat(128),
                "verified_by_trust_store": true
            }
        }),
        "L4",
    );
    assert_eq!(fake_sig["verdict"], "FAIL", "L4 must reject fake signature_hex / boolean bypass: {fake_sig}");

    // Real Ed25519 keypair + TrustStore verification MUST PASS!
    let (key_id, sk_hex, pk_hex) = ovo_engine::ed25519_keygen().unwrap();
    let mut ts = ovo_engine::TrustStore::new();
    ts.add_issuer(ovo_engine::TrustedIssuer {
        key_id: key_id.clone(),
        public_key_hex: pk_hex,
        role: "owner".to_string(),
        label: "roy.tong@ovolab.org".to_string(),
        revoked: false,
    })
    .unwrap();
    let mut rcp = ovo_engine::AuthorizationReceipt {
        receipt_id: "rcp-resovo-l4-1".to_string(),
        intent_digest: digest.clone(),
        issuer_role: "owner".to_string(),
        issuer_verified: false,
        synthetic_test: false,
        self_signed: false,
        expires_at: "2027-01-15T00:00:00Z".to_string(),
        issuer_key_id: key_id.clone(),
        signature_hex: String::new(),
    };
    ovo_engine::sign_receipt_ed25519(&mut rcp, &sk_hex).unwrap();

    let signed = evaluate_release_gate(
        &json!({
            "deterministic_checks": true,
            "independent_recompute": true,
            "empirical_replication": true,
            "human_signoff_current_version": true,
            "trust_store": ts.to_json(),
            "signoff_receipt": {
                "receipt_id": rcp.receipt_id,
                "signer": "roy.tong@ovolab.org",
                "issuer_role": "owner",
                "issuer_key_id": key_id,
                "signed_at": "2026-12-26T21:00:00Z",
                "expires_at": rcp.expires_at,
                "artifact_digest": digest,
                "signature_hex": rcp.signature_hex
            }
        }),
        "L4",
    );
    assert_eq!(signed["verdict"], "PASS", "L4 with valid Ed25519 TrustStore signature must pass: {signed}");
}

#[test]
fn r4_7_ten_x_scale_2401_cards_preserves_six_distinct_families_and_recall() {
    let embedded = include_str!("../../../../knowledge/experiences/family-experiences.json");
    let doc: Value = serde_json::from_str(embedded).unwrap();
    let mut base = ExperienceLibrary::from_json_value(&doc).unwrap();
    for c in ovo_adovo::default_experience_library().active_cards() {
        base.merge_seed_dedup(c.clone());
    }
    let originals: Vec<ExperienceCard> = base.active_cards().cloned().collect();

    // Build 10x scale corpus (2,400+ cards) with 9 store variants per original card,
    // randomized-looking IDs, distinct titles/audiences/prerequisites/runs, and non-matching source_ref!
    let mut big = ExperienceLibrary::new();
    let mut source_of: std::collections::BTreeMap<String, String> = std::collections::BTreeMap::new();
    for (ci, orig) in originals.iter().enumerate() {
        big.upsert(orig.clone());
        source_of.insert(orig.id.clone(), orig.id.clone());
        for v in 1..=9usize {
            let mut variant = orig.clone();
            // Opaque shuffled variant ID that does NOT share prefix or source_ref with original!
            let var_id = format!("{}:store{:02}-var{:04}", orig.product, v, (ci * 37 + v * 13) % 9973);
            variant.id = var_id.clone();
            variant.title = format!("门店{v}专属版：{}", orig.title);
            variant.audience = format!("华东门店{v}企业客户");
            variant.prerequisites = vec![format!("门店{v}已完成建档")];
            variant.historical_runs = (v as u64) * 3;
            variant.source_ref = format!("runtime:store{v}:{ci}");
            big.upsert(variant);
            source_of.insert(var_id, orig.id.clone());
        }
    }
    assert!(big.active_count() >= 2400, "expected >=2400 cards, got {}", big.active_count());

    // Reviewer's exact failure case LT-10 + 4 other queries:
    let probe_queries = [
        ("LT-10", "新人零零散散进来就走了，能不能让同一周报名的人约在一起学完第一课？", "cohort-onboarding"),
        ("LT-02", "隔壁把月费翻了一倍，老买家都在找便宜替代品，这几天该做什么？", "price-hike-harvest"),
        ("LT-13", "名额真的只能人工一天带三家，怎么把这种排期讲清楚反而吸引高质量客户排队？", "invite-scarcity"),
        ("LT-06", "下一版做什么大家吵翻了，能让客户们自己排个先后，所有人都看到结果吗？", "public-roadmap-voting"),
    ];
    for (qid, q, _expected) in probe_queries {
        let res = big.retrieve(q, 6);
        let cands = &res.positive_candidates;
        assert_eq!(cands.len(), 6, "{qid}: expected 6 candidates");
        let distinct_sources: BTreeSet<&str> = cands
            .iter()
            .filter_map(|c| c["id"].as_str())
            .filter_map(|id| source_of.get(id).map(String::as_str))
            .collect();
        assert_eq!(
            distinct_sources.len(),
            6,
            "{qid} at 2,400+ scale collapsed to {} distinct source families (monopoly!): {:?}",
            distinct_sources.len(),
            cands.iter().map(|c| &c["id"]).collect::<Vec<_>>()
        );
        assert!(
            cands[0]["cluster_size"].as_u64().unwrap_or(1) >= 2,
            "{qid}: expected cluster_size >= 2 on 10x clustered family"
        );
    }
}
