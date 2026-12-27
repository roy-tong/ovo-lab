//! Comprehensive regression suite covering ALL FIVE deep architectural fixes
//! from the third independent review (`RS-v4-三轮复核-20261226`).
use ovo_adovo::evaluate_geo_holdout;
use ovo_engine::{check_delivery, GateOptions};
use serde_json::{json, Value};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

fn ovo_bin() -> PathBuf {
    PathBuf::from(env!("CARGO_BIN_EXE_ovo"))
}

fn run_mcp(home: &Path, requests: &[Value]) -> Vec<Value> {
    let mut child = Command::new(ovo_bin())
        .env("OVO_HOME", home)
        .arg("mcp")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    {
        let stdin = child.stdin.as_mut().unwrap();
        for req in requests {
            writeln!(stdin, "{req}").unwrap();
        }
    }
    let out = child.wait_with_output().unwrap();
    assert!(out.status.success(), "mcp failed: {}", String::from_utf8_lossy(&out.stderr));
    String::from_utf8_lossy(&out.stdout)
        .lines()
        .filter(|l| !l.trim().is_empty())
        .map(|l| serde_json::from_str(l).unwrap())
        .collect()
}

/// Issue #1: Providing `expanded_queries` WITHOUT `exclusions` MUST NOT cancel
/// explicit user prohibitions in `query`, while passing explicit `exclusions: []`
/// lets Host AI override surface double-negation.
#[test]
fn arch1_expanded_queries_never_cancel_user_prohibition() {
    let tmp = std::env::temp_dir().join(format!("ovo_arch1_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp).unwrap();

    let res = run_mcp(
        &tmp,
        &[
            json!({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {
                    "name": "ovo_growovo_search",
                    "arguments": {
                        "query": "明确禁止邀请制，今天向所有人开放注册",
                        "expanded_queries": ["普遍开放", "自助注册", "容量管理"]
                    }
                }
            }),
            json!({
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {
                    "name": "ovo_session_open",
                    "arguments": {
                        "session_id": "ban-kept",
                        "query": "明确禁止邀请制，今天向所有人开放注册",
                        "expanded_queries": ["普遍开放", "自助注册", "容量管理"]
                    }
                }
            }),
            json!({
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {
                    "name": "ovo_growovo_search",
                    "arguments": {
                        "query": "无需取消邀请制，仍保留邀请码",
                        "expanded_queries": ["邀请制 邀请码 稀缺机制"],
                        "exclusions": []
                    }
                }
            }),
        ],
    );

    let r1 = &res[0]["result"]["structuredContent"];
    let excl1: Vec<&str> = r1["excluded_by_user_constraint"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|v| v["id"].as_str())
        .collect();
    let pos1: Vec<&str> = r1["positive_candidates"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|v| v["id"].as_str())
        .collect();
    assert!(excl1.iter().any(|id| id.contains("invite-scarcity")), "expanded_queries cancelled user ban! excl={excl1:?}");
    assert!(!pos1.iter().any(|id| id.contains("invite-scarcity")), "banned invite-scarcity leaked into positive! pos={pos1:?}");

    let open_sess = &res[1]["result"]["structuredContent"]["session"];
    let digest = open_sess["fact_digest"].as_str().unwrap().to_string();
    let res_commit = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {
                "name": "ovo_session_commit",
                "arguments": {
                    "session_id": "ban-kept",
                    "proposal": {
                        "fact_digest": digest,
                        "choices": ["growovo:invite-scarcity"],
                        "nodes": [{"id": "n1", "action": "issue_invite", "strategy_ids": ["growovo:invite-scarcity"]}]
                    }
                }
            }
        })],
    );
    assert_eq!(res_commit[0]["result"]["structuredContent"]["ok"], false, "banned strategy must not commit!");

    // Case with explicit `exclusions: []` on double-negation STILL keeps invite-scarcity!
    let r3 = &res[2]["result"]["structuredContent"];
    let pos3: Vec<&str> = r3["positive_candidates"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|v| v["id"].as_str())
        .collect();
    assert!(pos3.iter().any(|id| id.contains("invite-scarcity")), "explicit exclusions=[] must keep double-negated strategy");
    let _ = fs::remove_dir_all(&tmp);
}

/// Issue #2: Same strategy in Shanghai & Shenzhen scopes: pausing Shanghai invalidates ONLY
/// Shanghai, leaves Shenzhen active, and persists across unrelated budget observations.
#[test]
fn arch2_scoped_strategy_pause_persists_across_unrelated_facts() {
    let tmp = std::env::temp_dir().join(format!("ovo_arch2_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp).unwrap();

    let open = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {
                "name": "ovo_session_open",
                "arguments": {
                    "session_id": "multi-city",
                    "query": "上海和深圳两地分别采用分批预约人工辅导",
                    "facts": {"regions": {"shanghai": {"status": "active"}, "shenzhen": {"status": "active"}}}
                }
            }
        })],
    );
    let digest = open[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();

    let commit = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {
                "name": "ovo_session_commit",
                "arguments": {
                    "session_id": "multi-city",
                    "proposal": {
                        "fact_digest": digest,
                        "choices": ["growovo:cohort-onboarding"],
                        "nodes": [
                            {
                                "id": "sh_coaching",
                                "action": "schedule_coaching",
                                "subject": "shanghai_team",
                                "scope": {"region": "shanghai"},
                                "strategy_ids": ["growovo:cohort-onboarding"],
                                "resource": "sh_staff",
                                "units": 3
                            },
                            {
                                "id": "sz_coaching",
                                "action": "schedule_coaching",
                                "subject": "shenzhen_team",
                                "scope": {"region": "shenzhen"},
                                "strategy_ids": ["growovo:cohort-onboarding"],
                                "resource": "sz_staff",
                                "units": 3
                            }
                        ]
                    }
                }
            }
        })],
    );
    assert_eq!(commit[0]["result"]["structuredContent"]["ok"], true);

    // 1. Pause Shanghai via facts -> ONLY sh_coaching invalidated, sz_coaching untouched!
    let obs1 = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {
                "name": "ovo_session_observe",
                "arguments": {
                    "session_id": "multi-city",
                    "facts": {"regions": {"shanghai": {"status": "paused"}, "shenzhen": {"status": "active"}}},
                    "note": "上海暂停人工辅导，深圳正常"
                }
            }
        })],
    );
    assert_eq!(obs1[0]["result"]["structuredContent"]["session"]["invalidated_nodes"], json!(["sh_coaching"]));

    // 2. Unrelated budget fact update -> Shanghai pause MUST persist, NOT vanish!
    let obs2 = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {
                "name": "ovo_session_observe",
                "arguments": {
                    "session_id": "multi-city",
                    "facts": {"monthly_budget_usd": 50000},
                    "note": "无关预算更新"
                }
            }
        })],
    );
    assert_eq!(
        obs2[0]["result"]["structuredContent"]["session"]["invalidated_nodes"],
        json!(["sh_coaching"]),
        "paused scope vanished after unrelated budget update!"
    );

    // 3. Resume Shanghai -> clears invalidation cleanly!
    let obs3 = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {
                "name": "ovo_session_observe",
                "arguments": {
                    "session_id": "multi-city",
                    "facts": {"monthly_budget_usd": 50000},
                    "resume_scopes": [{"region": "shanghai"}],
                    "note": "上海恢复"
                }
            }
        })],
    );
    assert_eq!(obs3[0]["result"]["structuredContent"]["session"]["invalidated_nodes"], json!([]));
    let _ = fs::remove_dir_all(&tmp);
}

/// Issue #3: Incrementally revising ONLY the invalidated coaching node MUST preserve
/// the unaffected `public_signup` node!
#[test]
fn arch3_incremental_plan_revision_preserves_unaffected_nodes() {
    let tmp = std::env::temp_dir().join(format!("ovo_arch3_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp).unwrap();

    let open = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {
                "name": "ovo_session_open",
                "arguments": {
                    "session_id": "inc-patch",
                    "query": "企业人工辅导与普通用户公开注册",
                    "resource_capacities": {"coaching": 5}
                }
            }
        })],
    );
    let d1 = open[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();

    let c1 = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {
                "name": "ovo_session_commit",
                "arguments": {
                    "session_id": "inc-patch",
                    "proposal": {
                        "fact_digest": d1,
                        "choices": ["growovo:cohort-onboarding", "open-registration"],
                        "nodes": [
                            {"id": "ent_coaching", "action": "manual_coaching", "subject": "enterprise", "resource": "coaching", "units": 5, "strategy_ids": ["growovo:cohort-onboarding"]},
                            {"id": "pub_signup", "action": "open_signup", "subject": "general", "resource": "web", "units": 0, "strategy_ids": ["open-registration"]}
                        ]
                    }
                }
            }
        })],
    );
    assert_eq!(c1[0]["result"]["structuredContent"]["ok"], true);

    let obs = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {
                "name": "ovo_session_observe",
                "arguments": {
                    "session_id": "inc-patch",
                    "facts": {"coaching_staff": 2},
                    "resource_capacities": {"coaching": 2}
                }
            }
        })],
    );
    let d2 = obs[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();
    assert_eq!(obs[0]["result"]["structuredContent"]["session"]["invalidated_nodes"], json!(["ent_coaching"]));

    // Host submits ONLY the adjusted coaching node -> `pub_signup` MUST be preserved!
    let c2 = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {
                "name": "ovo_session_commit",
                "arguments": {
                    "session_id": "inc-patch",
                    "proposal": {
                        "fact_digest": d2,
                        "choices": ["growovo:cohort-onboarding"],
                        "nodes": [
                            {"id": "ent_coaching", "action": "manual_coaching", "subject": "enterprise", "resource": "coaching", "units": 2, "strategy_ids": ["growovo:cohort-onboarding"]}
                        ]
                    }
                }
            }
        })],
    );
    assert_eq!(c2[0]["result"]["structuredContent"]["ok"], true);
    let committed: Vec<&str> = c2[0]["result"]["structuredContent"]["session"]["committed_nodes"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(Value::as_str)
        .collect();
    assert!(committed.contains(&"pub_signup"), "unaffected pub_signup was wiped! committed={committed:?}");
    assert!(committed.contains(&"ent_coaching"), "revised ent_coaching missing! committed={committed:?}");
    let _ = fs::remove_dir_all(&tmp);
}

/// Issue #4: Strict fail-closed validation on string units, empty nodes, duplicate IDs,
/// missing deps, cyclic deps, and unknown node strategy IDs.
#[test]
fn arch4_fail_closed_proposal_and_dag_validation() {
    let tmp = std::env::temp_dir().join(format!("ovo_arch4_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp).unwrap();

    let open = run_mcp(
        &tmp,
        &[json!({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {
                "name": "ovo_session_open",
                "arguments": {"session_id": "strict", "query": "开放注册", "resource_capacities": {"team": 5}}
            }
        })],
    );
    let d = open[0]["result"]["structuredContent"]["session"]["fact_digest"].as_str().unwrap().to_string();

    let bad_checks = run_mcp(
        &tmp,
        &[
            // 1. String units "6" -> JSON-RPC -32602
            json!({"jsonrpc":"2.0","id":10,"method":"tools/call","params":{"name":"ovo_session_check","arguments":{"session_id":"strict","proposal":{"fact_digest":d,"nodes":[{"id":"a","action":"act","resource":"team","units":"6"}]}}}}),
            // 2. Empty node {} -> EMPTY_ACTION_NODE
            json!({"jsonrpc":"2.0","id":11,"method":"tools/call","params":{"name":"ovo_session_check","arguments":{"session_id":"strict","proposal":{"fact_digest":d,"nodes":[{}]}}}}) ,
            // 3. Cycle A <-> B -> CYCLIC_NODE_DEPENDENCY
            json!({"jsonrpc":"2.0","id":12,"method":"tools/call","params":{"name":"ovo_session_check","arguments":{"session_id":"strict","proposal":{"fact_digest":d,"nodes":[{"id":"A","action":"a","depends_on":["B"]},{"id":"B","action":"b","depends_on":["A"]}]}}}}),
            // 4. Missing dep -> MISSING_DEPENDENCY_NODE
            json!({"jsonrpc":"2.0","id":13,"method":"tools/call","params":{"name":"ovo_session_check","arguments":{"session_id":"strict","proposal":{"fact_digest":d,"nodes":[{"id":"A","action":"a","depends_on":["GHOST"]}]}}}}),
            // 5. Duplicate IDs -> DUPLICATE_NODE_ID
            json!({"jsonrpc":"2.0","id":14,"method":"tools/call","params":{"name":"ovo_session_check","arguments":{"session_id":"strict","proposal":{"fact_digest":d,"nodes":[{"id":"A","action":"a1"},{"id":"A","action":"a2"}]}}}}),
            // 6. Unknown node strategy -> UNKNOWN_OR_RETRACTED_STRATEGY
            json!({"jsonrpc":"2.0","id":15,"method":"tools/call","params":{"name":"ovo_session_check","arguments":{"session_id":"strict","proposal":{"fact_digest":d,"nodes":[{"id":"A","action":"a","strategy_ids":["nonexistent-card-999"]}]}}}}),
        ],
    );

    assert_eq!(bad_checks[0]["error"]["code"], -32602, "string units must fail -32602");
    assert_eq!(bad_checks[1]["result"]["structuredContent"]["ok"], false);
    assert_eq!(bad_checks[2]["result"]["structuredContent"]["ok"], false);
    assert!(bad_checks[2]["result"]["structuredContent"]["session"]["conflicts"].to_string().contains("CYCLIC_NODE_DEPENDENCY"));
    assert_eq!(bad_checks[3]["result"]["structuredContent"]["ok"], false);
    assert!(bad_checks[3]["result"]["structuredContent"]["session"]["conflicts"].to_string().contains("MISSING_DEPENDENCY_NODE"));
    assert_eq!(bad_checks[4]["result"]["structuredContent"]["ok"], false);
    assert!(bad_checks[4]["result"]["structuredContent"]["session"]["conflicts"].to_string().contains("DUPLICATE_NODE_ID"));
    assert_eq!(bad_checks[5]["result"]["structuredContent"]["ok"], false);
    assert!(bad_checks[5]["result"]["structuredContent"]["session"]["conflicts"].to_string().contains("UNKNOWN_OR_RETRACTED_STRATEGY"));
    let _ = fs::remove_dir_all(&tmp);
}

/// Issue #5: Adovo Geo-Holdout ISO-4217 precision (USD=2, JPY=0, KWD=3, missing=FAIL)
/// + Delivery gate rejects placeholder docs, bad sha256 patterns, and missing proof artifacts.
#[test]
fn arch5_iso4217_precision_and_strict_delivery_gate() {
    let mk_cells = |ccy: Option<&str>| -> Vec<Value> {
        let mut out = Vec::new();
        for (grp, sp, rev) in [("treatment", 200, 1200), ("treatment", 200, 1200), ("holdout", 0, 500), ("holdout", 0, 500)] {
            let mut m = json!({"group": grp, "population": 100, "spend_minor": sp, "net_revenue_minor": rev});
            if let Some(c) = ccy {
                m.as_object_mut().unwrap().insert("currency".into(), json!(c));
            }
            out.push(m);
        }
        out
    };
    let usd = evaluate_geo_holdout(&mk_cells(Some("USD")), "USD");
    assert_eq!(usd["incremental_lift"]["decimal"], "14.00");
    let jpy = evaluate_geo_holdout(&mk_cells(Some("JPY")), "JPY");
    assert_eq!(jpy["incremental_lift"]["decimal"], "1400");
    let kwd = evaluate_geo_holdout(&mk_cells(Some("KWD")), "KWD");
    assert_eq!(kwd["incremental_lift"]["decimal"], "1.400");
    let missing = evaluate_geo_holdout(&mk_cells(None), "");
    assert_eq!(missing["verdict"], "FAIL");
    assert_eq!(missing["reason"], "MISSING_CURRENCY");

    // Delivery gate strictness checks
    let tmp = std::env::temp_dir().join(format!("ovo_arch5_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    let d_ph = tmp.join("placeholder");
    let d_bad_proof = tmp.join("bad_proof");
    fs::create_dir_all(&d_ph).unwrap();
    fs::create_dir_all(&d_bad_proof).unwrap();

    fs::write(d_ph.join("report.md"), "TBD").unwrap();
    let opts = GateOptions {
        required_files: vec![],
        contracts_dir: PathBuf::new(),
        expected_task_id: String::new(),
        expected_action_id: String::new(),
        live_mode: true,
        now_iso: String::new(),
    };
    assert_eq!(check_delivery(&d_ph, &opts)["verdict"], "FAIL");

    fs::write(
        d_bad_proof.join("proof.json"),
        serde_json::to_string_pretty(&json!({
            "schema": "ovo.proof/1",
            "proof_id": "p1",
            "contract_id": "c1",
            "product": "adovo",
            "generated_at": "2026-12-26T00:00:00Z",
            "environment": {},
            "artifacts": [{"artifact_id": "a1", "path": "nonexistent.json", "sha256": "not-a-valid-sha", "classification": "synthetic"}],
            "replay": {"manifest": "m.json", "status": "UNAVAILABLE", "missing": []},
            "limitations": ["none"]
        }))
        .unwrap(),
    )
    .unwrap();
    let bad_gate = check_delivery(&d_bad_proof, &opts);
    assert_eq!(bad_gate["verdict"], "FAIL");
    let f_str = bad_gate["findings"].to_string();
    assert!(f_str.contains("pattern_mismatch"), "expected sha256 pattern_mismatch: {f_str}");
    assert!(f_str.contains("MISSING_REFERENCED_ARTIFACT"), "expected MISSING_REFERENCED_ARTIFACT: {f_str}");
    let _ = fs::remove_dir_all(&tmp);
}
