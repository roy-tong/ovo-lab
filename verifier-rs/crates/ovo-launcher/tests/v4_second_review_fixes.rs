//! Regression tests covering ALL SIX P0 defects identified in the second
//! independent review (`RS-v4-二轮复核-20261226`).
use ovo_adovo::{default_experience_library, evaluate_geo_holdout, plan_retention_winback};
use ovo_engine::{check_delivery, ActionNode, DecisionSession, GateOptions, PlanProposal};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

fn ovo_bin() -> PathBuf {
    PathBuf::from(env!("CARGO_BIN_EXE_ovo"))
}

/// Defect #1: Revoking/forbidding a chosen strategy MUST propagate to all action
/// nodes bound to that strategy AND their transitive `depends_on` descendants,
/// while leaving unrelated strategy nodes untouched.
#[test]
fn defect1_strategy_revocation_propagates_to_nodes_and_dag_dependents() {
    let lib = default_experience_library();
    let res = lib.retrieve_with_context("安排试用与开放注册", &["cohort-onboarding".into(), "invite-scarcity".into()], &[], None, 6);
    let facts = json!({"capacity": 5});
    let mut session = DecisionSession::open("rev-prop", &facts, BTreeMap::new(), BTreeSet::new(), &res);

    // Case A: Node omits explicit `strategy_ids`, inherits top-level `choices: ["invite-scarcity"]`,
    // plus a downstream node depends_on=["A"].
    let plan = PlanProposal {
        producer_id: "host".into(),
        fact_digest: session.fact_digest.clone(),
        choices: vec!["invite-scarcity".into()],
        novel_proposals: vec![],
        nodes: vec![
            ActionNode {
                id: "A".into(),
                action: "issue_invite_code".into(),
                subject: "beta".into(),
                resource: "team".into(),
                time_window: "09:00-10:00".into(),
                units: 1,
                rationale: "small beta".into(),
                observe: "feedback".into(),
                stop_if: "no capacity".into(),
                strategy_ids: vec![], // intentionally empty -> must inherit "invite-scarcity"!
                depends_on: vec![],
                scope: BTreeMap::new(),
                ..Default::default()
            },
            ActionNode {
                id: "A_followup".into(),
                action: "send_onboarding_email".into(),
                subject: "beta".into(),
                resource: "email".into(),
                time_window: "10:00-11:00".into(),
                units: 1,
                rationale: "send code instructions".into(),
                observe: "open_rate".into(),
                stop_if: "bounce".into(),
                strategy_ids: vec!["open-registration".into()], // different strategy, BUT depends_on A!
                depends_on: vec!["A".into()],
                scope: BTreeMap::new(),
                ..Default::default()
            },
            ActionNode {
                id: "B_independent".into(),
                action: "open_public_signup".into(),
                subject: "all_users".into(),
                resource: "web".into(),
                time_window: "daily".into(),
                units: 0,
                rationale: "independent self-serve".into(),
                observe: "signups".into(),
                stop_if: "outage".into(),
                strategy_ids: vec!["open-registration".into()],
                depends_on: vec![],
                scope: BTreeMap::new(),
                ..Default::default()
            },
        ],
        tradeoffs: vec![],
        alternative: "".into(),
        revisit_when: "".into(),
        mode: None,
        remove_nodes: vec![],
        base_plan_version: None,
    };
    assert!(session.commit_with_library(&plan, Some(&lib)).is_ok());

    // Now user changes mind and forbids the STRATEGY ID `invite-scarcity` (NOT the action name `issue_invite_code`).
    let mut forbid = BTreeSet::new();
    forbid.insert("invite-scarcity".to_string());
    let invalidated = session.observe_with_updates(&facts, BTreeMap::new(), forbid, BTreeSet::new(), vec![], "user cancelled invite-only");

    assert!(invalidated.contains(&"A".to_string()), "node A must be invalidated via inherited strategy_id: {invalidated:?}");
    assert!(invalidated.contains(&"A_followup".to_string()), "downstream dependent must be invalidated transitively: {invalidated:?}");
    assert!(!invalidated.contains(&"B_independent".to_string()), "unrelated strategy node must remain valid: {invalidated:?}");
}

/// Defect #2: Workspace migration reads real `$OVO_HOME` layout (`experiences/user-experiences.jsonl`,
/// `state/sessions/*.json`, `state/decision-lineage.jsonl`) AND rejects empty directories instead of returning PASS.
#[test]
fn defect2_workspace_migration_imports_real_cli_artifacts_and_fails_on_empty() {
    let tmp = std::env::temp_dir().join(format!("ovo_d2_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    let home = tmp.join("ovo-data");
    let empty = tmp.join("empty-dir");
    fs::create_dir_all(&empty).unwrap();

    // Create 1 real experience card + 2 real sessions via the `ovo` binary itself.
    let card_file = tmp.join("card.json");
    fs::write(&card_file, r#"{"id":"newcard","product":"growovo","title":"T","principle":"P"}"#).unwrap();
    let r = Command::new(ovo_bin())
        .env("OVO_HOME", &home)
        .args(["experience", "add", "--input", card_file.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));

    for sid in ["s1", "s2"] {
        let r = Command::new(ovo_bin())
            .env("OVO_HOME", &home)
            .args(["session", "open", "--id", sid, "--query", "开放注册"])
            .output()
            .unwrap();
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    }

    // Empty dir MUST fail (exit != 0, status = FAIL).
    let db_empty = tmp.join("empty.db");
    let empty_out = Command::new(ovo_bin())
        .env("OVO_HOME", &home)
        .args(["db", "migrate", "--from", empty.to_str().unwrap(), "--db", db_empty.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(!empty_out.status.success());
    let empty_doc: Value = serde_json::from_slice(&empty_out.stdout).unwrap();
    assert_eq!(empty_doc["status"], "FAIL");

    // Real $OVO_HOME MUST migrate all records cleanly without touching source.
    let db_fresh = tmp.join("fresh.db");
    let mig_out = Command::new(ovo_bin())
        .env("OVO_HOME", &home)
        .args(["db", "migrate", "--from", home.to_str().unwrap(), "--db", db_fresh.to_str().unwrap()])
        .output()
        .unwrap();
    assert!(mig_out.status.success(), "{}", String::from_utf8_lossy(&mig_out.stdout));
    let mig_doc: Value = serde_json::from_slice(&mig_out.stdout).unwrap();
    assert_eq!(mig_doc["status"], "PASS");
    assert_eq!(mig_doc["source_counts"]["experience_events"], 1);
    assert_eq!(mig_doc["source_counts"]["sessions"], 2);
    assert_eq!(mig_doc["dest_counts"]["experience_overlay"], 1);
    assert_eq!(mig_doc["dest_counts"]["tasks"], 2);
    assert!(mig_doc["dest_counts"]["decisions"].as_u64().unwrap_or(0) >= 2);
    let _ = fs::remove_dir_all(&tmp);
}

/// Defect #3: Deleting the temporary downloaded installer binary MUST NOT break installed aliases,
/// and `vidovo mcp` MUST complete a real MCP handshake.
#[test]
fn defect3_installed_aliases_survive_download_deletion_and_vidovo_mcp_handshakes() {
    let tmp = std::env::temp_dir().join(format!("ovo_d3_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    let dl_dir = tmp.join("download");
    let home = tmp.join("ovo-data");
    fs::create_dir_all(&dl_dir).unwrap();
    let dl_bin = dl_dir.join(if cfg!(windows) { "ovo.exe" } else { "ovo" });
    fs::copy(ovo_bin(), &dl_bin).unwrap();

    let inst = Command::new(&dl_bin)
        .env("OVO_HOME", &home)
        .args(["install", "--json"])
        .output()
        .unwrap();
    assert!(inst.status.success(), "{}", String::from_utf8_lossy(&inst.stderr));

    // Delete the downloaded installer!
    fs::remove_file(&dl_bin).unwrap();
    assert!(!dl_bin.exists());

    // Every legacy alias in `$OVO_HOME/bin` MUST still execute!
    let bin_dir = home.join("bin");
    let ask_out = Command::new(bin_dir.join("askovo"))
        .env("OVO_HOME", &home)
        .arg("--help")
        .output()
        .unwrap();
    assert!(ask_out.status.success(), "askovo alias broke after download removal");

    // `vidovo mcp` MUST succeed with a valid MCP initialize + tools/list handshake!
    let mut child = Command::new(bin_dir.join("vidovo"))
        .env("OVO_HOME", &home)
        .arg("mcp")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    {
        let stdin = child.stdin.as_mut().unwrap();
        writeln!(stdin, r#"{{"jsonrpc":"2.0","id":1,"method":"initialize","params":{{}}}}"#).unwrap();
        writeln!(stdin, r#"{{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{{}}}}"#).unwrap();
    }
    let out = child.wait_with_output().unwrap();
    assert!(out.status.success(), "vidovo mcp failed: {}", String::from_utf8_lossy(&out.stderr));
    let lines: Vec<Value> = String::from_utf8_lossy(&out.stdout)
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect();
    assert_eq!(lines.len(), 2);
    let task_tools = lines[1]["result"]["tools"].as_array().unwrap().len();
    assert!(
        (8..=12).contains(&task_tools),
        "vidovo mcp default task profile must expose 8..=12 tools, got {task_tools}"
    );
    let _ = fs::remove_dir_all(&tmp);
}

/// Defect #4: Adovo Geo-Holdout MUST reject mixed USD+EUR cells and missing holdout revenue.
#[test]
fn defect4_adovo_geo_holdout_rejects_mixed_currencies_and_missing_revenue() {
    let mixed = evaluate_geo_holdout(
        &[
            json!({"group": "treatment", "currency": "USD", "population": 100, "spend_minor": 200, "net_revenue_minor": 1200}),
            json!({"group": "treatment", "currency": "USD", "population": 100, "spend_minor": 200, "net_revenue_minor": 1200}),
            json!({"group": "holdout", "currency": "EUR", "population": 100, "net_revenue_minor": 500}),
            json!({"group": "holdout", "currency": "EUR", "population": 100, "net_revenue_minor": 500}),
        ],
        "USD",
    );
    assert_eq!(mixed["verdict"], "FAIL");
    assert_eq!(mixed["reason"], "MIXED_CURRENCIES");

    let missing_rev = evaluate_geo_holdout(
        &[
            json!({"group": "treatment", "currency": "USD", "population": 100, "spend_minor": 200, "net_revenue_minor": 1200}),
            json!({"group": "treatment", "currency": "USD", "population": 100, "spend_minor": 200, "net_revenue_minor": 1200}),
            json!({"group": "holdout", "currency": "USD", "population": 100}),
            json!({"group": "holdout", "currency": "USD", "population": 100}),
        ],
        "USD",
    );
    assert_eq!(missing_rev["verdict"], "FAIL");
    assert_eq!(missing_rev["reason"], "MISSING_REQUIRED_CELL_FIELDS");
}

/// Defect #5: Growovo winback MUST deduplicate repeat contacts and NEVER leak a DNC contact into eligible.
#[test]
fn defect5_growovo_winback_dedupes_and_never_leaks_dnc() {
    let res = plan_retention_winback(
        &[
            json!({"id": "repeat", "days_idle": 65}),
            json!({"id": "repeat", "days_idle": 65}),
            json!({"id": "excluded", "days_idle": 65, "do_not_contact": true}),
            json!({"id": "excluded", "days_idle": 65}), // second row missing DNC flag!
        ],
        &[],
    );
    assert_eq!(res["eligible_count"], 1, "{res}");
    assert_eq!(res["blocked_count"], 1, "{res}");
    assert_eq!(res["eligible"][0]["id"], "repeat");
    assert_eq!(res["blocked"][0]["id"], "excluded");
}

/// Defect #6: Adovo `export_proof_bundle_dir` output MUST pass the strict family `check_delivery` gate,
/// while a proof referencing missing artifact files MUST FAIL!
#[test]
fn defect6_adovo_export_proof_passes_family_delivery_gate() {
    let tmp = std::env::temp_dir().join(format!("ovo_d6_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp).unwrap();

    // 1. Complete proof bundle directory (proof.json + audit.json + checks.json) -> PASS!
    ovo_adovo::export_proof_bundle_dir(&tmp, "abc", &json!({"ok": true}), &[json!({"check": "pass"})]).unwrap();
    let opts = GateOptions {
        required_files: vec!["proof.json".into()],
        contracts_dir: PathBuf::new(), // portable embedded 881-schema registry
        expected_task_id: String::new(),
        expected_action_id: String::new(),
        live_mode: true,
        now_iso: String::new(),
    };
    let gate = check_delivery(&tmp, &opts);
    assert_eq!(gate["verdict"], "PASS", "exported ovo.proof/1 bundle failed delivery gate: {gate}");

    // 2. Removing referenced audit.json MUST cause delivery gate to FAIL!
    fs::remove_file(tmp.join("audit.json")).unwrap();
    let gate_missing = check_delivery(&tmp, &opts);
    assert_eq!(gate_missing["verdict"], "FAIL", "missing referenced artifact must fail delivery gate");
    let _ = fs::remove_dir_all(&tmp);
}

/// Host-AI Live Eval Discovery A & B:
/// 1. When Host AI supplies `expanded_queries` + authoritative `exclusions: []` on double-negation
///    ("无需取消邀请制，仍保留邀请码"), Rust MUST NOT override with surface-text negation.
/// 2. Unknown ActionNode fields (like `resource_usage`) in `ovo_session_check` MUST fail closed
///    with JSON-RPC -32602 instead of silently treating capacity units as 0.
#[test]
fn host_ai_authoritative_exclusions_and_fail_closed_proposal_schema() {
    let tmp = std::env::temp_dir().join(format!("ovo_host_ab_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp);
    fs::create_dir_all(&tmp).unwrap();

    let mut child = Command::new(ovo_bin())
        .env("OVO_HOME", &tmp)
        .arg("mcp")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    {
        let stdin = child.stdin.as_mut().unwrap();
        writeln!(
            stdin,
            "{}",
            json!({
                "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {
                    "name": "ovo_growovo_search",
                    "arguments": {
                        "query": "无需取消邀请制，仍保留邀请码",
                        "expanded_queries": ["邀请制 邀请码 稀缺机制 invite scarcity"],
                        "exclusions": []
                    }
                }
            })
        )
        .unwrap();
        writeln!(
            stdin,
            "{}",
            json!({
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {
                    "name": "ovo_session_open",
                    "arguments": {
                        "session_id": "schema-guard",
                        "query": "安排辅导",
                        "resource_capacities": {"coaching": 5}
                    }
                }
            })
        )
        .unwrap();
        writeln!(
            stdin,
            "{}",
            json!({
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {
                    "name": "ovo_session_check",
                    "arguments": {
                        "session_id": "schema-guard",
                        "proposal": {
                            "fact_digest": "sha256:dummy",
                            "nodes": [{"id": "n1", "action": "coach", "resource_usage": {"coaching": 10}}]
                        }
                    }
                }
            })
        )
        .unwrap();
    }
    let out = child.wait_with_output().unwrap();
    assert!(out.status.success());
    let lines: Vec<Value> = String::from_utf8_lossy(&out.stdout)
        .lines()
        .map(|l| serde_json::from_str(l).unwrap())
        .collect();
    assert_eq!(lines.len(), 3);

    // Case 4 double-negation: invite-scarcity MUST be kept in positive_candidates and NOT excluded!
    let r1 = &lines[0]["result"]["structuredContent"];
    let pos_ids: Vec<&str> = r1["positive_candidates"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|c| c["id"].as_str())
        .collect();
    let excl_ids: Vec<&str> = r1["excluded_by_user_constraint"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|c| c["id"].as_str())
        .collect();
    assert!(pos_ids.iter().any(|id| id.contains("invite-scarcity")), "expected invite-scarcity kept: {pos_ids:?}");
    assert!(excl_ids.is_empty(), "expected zero exclusions when host passes authoritative []: {excl_ids:?}");

    // Unknown field `resource_usage` MUST be rejected with JSON-RPC -32602!
    assert_eq!(lines[2]["error"]["code"], -32602, "expected -32602 on unknown ActionNode field: {}", lines[2]);
    let _ = fs::remove_dir_all(&tmp);
}
