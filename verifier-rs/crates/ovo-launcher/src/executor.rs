//! Typed Execution DAG unifying `DecisionSession` committed `ActionNode`s with
//! the 3+1 pure-Rust product engines (`Adovo`, `Verovo`, `Resovo`, `Vidovo`),
//! Ed25519 write authorization gates, SQLite idempotency protection, and automatic closed-loop
//! receipt feedback into `ovo_session_observe` for dynamic Host-AI replanning.
use crate::native::{load_auth_gate, save_auth_gate, session_observe_impl};
use crate::paths::OvoLayout;
use ovo_adovo::{
    adapt_multi_platform, check_content_and_quota, check_creative_dna_diversity, check_pdp_gate,
    diagnose_funnel_conversion, evaluate_geo_holdout, plan_retention_winback, run_readonly_audit,
};
use ovo_engine::{
    run_dag, utc_now_iso8601, ActionNode, AuthorizationReceipt, AuthorizationRequest, DagNode,
    DecisionSession, NodeOutcome, SessionState, TrustStore,
};
use ovo_resovo::{
    analyze_pricing_validation, build_seven_node_chain, compile_pack, compute_research_economics,
    decompose_question, deliver_research_pack, evaluate_release_gate, review_deck,
};
use ovo_verovo::{evaluate_route_bench, run_close_summary};
use ovo_verify_core::sha256_prefixed;
use ovo_vidovo::{build_cut_plan, export_nle_project, verify_nle_readback, CutSegment};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;
use std::sync::atomic::AtomicBool;
use std::sync::Arc;

fn is_external_write_action(action: &str) -> bool {
    let low = action.trim().to_ascii_lowercase();
    for prefix in [
        "rebalance",
        "mutate_",
        "live_send",
        "live_publish",
        "dispatch_outbound",
        "execute_payment",
        "charge_",
        "write_platform",
    ] {
        if low.starts_with(prefix) || low.contains(prefix) {
            return true;
        }
    }
    false
}

fn dispatch_domain_kernel(node: &ActionNode, input: &Value) -> Result<Value, String> {
    let act = node.action.trim().to_ascii_lowercase();

    // 1. Adovo actions
    if act.starts_with("adovo:") || act.contains("run_audit") || act.contains("ad_audit") {
        let res = run_readonly_audit(input);
        if res["status"] == "FAIL" {
            return Err(format!("adovo audit failed: {}", res));
        }
        return Ok(json!({"product": "adovo", "kernel": "run_readonly_audit", "output": res}));
    }
    if act.contains("pdp_gate") {
        let bps = input.get("max_price_drift_bps").and_then(Value::as_i64).unwrap_or(500) as i128;
        let res = check_pdp_gate(&input["pdp"], &input["ad_claims"], bps);
        if res["status"] != "PASS" {
            return Err(format!("pdp_gate blocked: {}", res));
        }
        return Ok(json!({"product": "adovo", "kernel": "check_pdp_gate", "output": res}));
    }
    if act.contains("geo_holdout") {
        let cells = input.get("cells").and_then(Value::as_array).cloned().unwrap_or_default();
        let ccy = input.get("currency").and_then(Value::as_str).unwrap_or("");
        let res = evaluate_geo_holdout(&cells, ccy);
        if res["verdict"] == "FAIL" {
            return Err(format!("geo_holdout failed: {}", res));
        }
        return Ok(json!({"product": "adovo", "kernel": "evaluate_geo_holdout", "output": res}));
    }
    if act.contains("check_dna") {
        let arr = input.get("creatives").and_then(Value::as_array).cloned().unwrap_or_default();
        let thr = input.get("max_similarity").and_then(Value::as_f64).unwrap_or(0.65);
        let res = check_creative_dna_diversity(&arr, thr);
        return Ok(json!({"product": "adovo", "kernel": "check_creative_dna_diversity", "output": res}));
    }

    // 2. Verovo actions
    if act.contains("route_bench") {
        let routes = input.get("routes").and_then(Value::as_array).cloned().unwrap_or_default();
        let ccy = input.get("currency").and_then(Value::as_str).unwrap_or("");
        let res = evaluate_route_bench(&routes, ccy);
        if res["status"] == "FAIL" {
            return Err(format!("verovo route_bench failed: {}", res));
        }
        return Ok(json!({"product": "verovo", "kernel": "evaluate_route_bench", "output": res}));
    }
    if act.starts_with("verovo:") || act.contains("reconcile") || act.contains("run_close") {
        let res = run_close_summary(input);
        if res["status"] == "FAIL" {
            return Err(format!("verovo close failed: {}", res));
        }
        return Ok(json!({"product": "verovo", "kernel": "run_close_summary", "output": res}));
    }

    // 3. Resovo buyer-research & publication actions (absorbed from Askovo + Folovo)
    if act.starts_with("askovo:") || act.contains("decompose") {
        let q = input
            .get("question")
            .and_then(Value::as_str)
            .unwrap_or(&node.subject);
        return Ok(json!({"product": "resovo", "kernel": "decompose_question", "output": decompose_question(q)}));
    }
    if act.contains("pricing_validation") {
        let rows = input.get("responses").and_then(Value::as_array).cloned().unwrap_or_default();
        let res = analyze_pricing_validation(&rows);
        if res["status"] == "FAIL" {
            return Err(format!("resovo pricing failed: {}", res));
        }
        return Ok(json!({"product": "resovo", "kernel": "analyze_pricing_validation", "output": res}));
    }
    if act.contains("seven_node_chain") {
        let known: Vec<String> = input
            .get("known_evidence_ids")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        let nodes: Vec<(String, String, Vec<String>)> = input
            .get("nodes")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .map(|n| {
                        (
                            n.get("node").and_then(Value::as_str).unwrap_or("").to_string(),
                            n.get("statement").and_then(Value::as_str).unwrap_or("").to_string(),
                            n.get("evidence_refs")
                                .and_then(Value::as_array)
                                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                                .unwrap_or_default(),
                        )
                    })
                    .collect()
            })
            .unwrap_or_default();
        let res = build_seven_node_chain(&nodes, &known);
        if res["status"] != "PASS" {
            return Err(format!("seven_node_chain failed: {}", res));
        }
        return Ok(json!({"product": "resovo", "kernel": "build_seven_node_chain", "output": res}));
    }
    if act.starts_with("folovo:") || act.contains("compile_pack") {
        let prompt = input.get("prompt").and_then(Value::as_str).unwrap_or(&node.rationale);
        let draft = input.get("draft").or_else(|| input.get("draft_text")).and_then(Value::as_str).unwrap_or("");
        let urls: Vec<String> = input
            .get("source_urls")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        let allowed: Vec<String> = input
            .get("allowed_domains")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        let res = compile_pack(prompt, draft, &urls, &allowed);
        if res["status"] == "FAIL" {
            return Err(format!("resovo compile_pack failed: {}", res));
        }
        return Ok(json!({"product": "resovo", "kernel": "compile_pack", "output": res}));
    }
    if act.contains("review_deck") {
        let res = review_deck(input);
        if res["verdict"] == "FAIL" {
            return Err(format!("resovo review_deck failed: {}", res));
        }
        return Ok(json!({"product": "resovo", "kernel": "review_deck", "output": res}));
    }

    // 4. Adovo organic & marketing copy actions (absorbed from Growovo + Folovo marketing)
    if act.contains("adapt") {
        let draft = input.get("draft").and_then(Value::as_str).unwrap_or(&node.subject);
        let plats: Vec<String> = input
            .get("platforms")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_else(|| vec!["x".to_string(), "wechat".to_string()]);
        return Ok(json!({"product": "adovo", "kernel": "adapt_multi_platform", "output": adapt_multi_platform(draft, &plats)}));
    }
    if act.contains("winback") {
        let contacts = input.get("contacts").and_then(Value::as_array).cloned().unwrap_or_default();
        let sup: Vec<String> = input
            .get("suppressed")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        return Ok(json!({"product": "adovo", "kernel": "plan_retention_winback", "output": plan_retention_winback(&contacts, &sup)}));
    }
    if act.contains("funnel") {
        let steps = input.get("steps").and_then(Value::as_array).cloned().unwrap_or_default();
        let res = diagnose_funnel_conversion(&steps);
        return Ok(json!({"product": "adovo", "kernel": "diagnose_funnel_conversion", "output": res}));
    }
    if act.contains("check_content") {
        let res = check_content_and_quota(
            input.get("channel").and_then(Value::as_str).unwrap_or("x"),
            input.get("action").and_then(Value::as_str).unwrap_or("publish"),
            input.get("text").and_then(Value::as_str).unwrap_or(""),
            input.get("their_text").and_then(Value::as_str).unwrap_or(""),
            input.get("used_today").and_then(Value::as_u64).unwrap_or(0),
            input.get("daily_limit").and_then(Value::as_u64),
        );
        if res["allowed"] != true {
            return Err(format!("adovo quota/content gate blocked: {}", res));
        }
        return Ok(json!({"product": "adovo", "kernel": "check_content_and_quota", "output": res}));
    }

    // 6. Vidovo actions
    if act.starts_with("vidovo:") || act.contains("export_nle") || act.contains("plan_cut") {
        let segs: Vec<CutSegment> = input
            .get("segments")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .enumerate()
                    .map(|(i, s)| CutSegment {
                        id: s.get("id").and_then(Value::as_str).unwrap_or(&format!("s{i}")).into(),
                        start_ms: s.get("start_ms").and_then(Value::as_u64).unwrap_or(0),
                        end_ms: s.get("end_ms").and_then(Value::as_u64).unwrap_or(1000),
                        hfov_deg: s.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
                    })
                    .collect()
            })
            .unwrap_or_else(|| vec![CutSegment { id: "s0".into(), start_ms: 0, end_ms: 2000, hfov_deg: 85.0 }]);
        let rejects: BTreeSet<String> = input
            .get("reject_ids")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        if act.contains("export_nle") {
            let fmt = input.get("format").and_then(Value::as_str).unwrap_or("fcpxml");
            let (body, meta) = export_nle_project(fmt, &node.id, "/media/src360.mp4", 30, 1920, 1080, &segs, &rejects)?;
            let rb = verify_nle_readback(&body, &rejects);
            if rb["status"] != "PASS" {
                return Err(format!("NLE readback failed: {}", rb));
            }
            return Ok(json!({"product": "vidovo", "kernel": "export_nle_project", "meta": meta, "readback": rb}));
        }
        return Ok(json!({"product": "vidovo", "kernel": "build_cut_plan", "output": build_cut_plan(&segs, &rejects)}));
    }

    // 7. Resovo actions
    if act.starts_with("resovo:") || act.contains("release_gate") {
        let lvl = input.get("target_level").and_then(Value::as_str).unwrap_or("L1");
        let res = evaluate_release_gate(&input["evidence"], lvl);
        if res["verdict"] != "PASS" {
            return Err(format!("resovo release_gate blocked: {}", res));
        }
        return Ok(json!({"product": "resovo", "kernel": "evaluate_release_gate", "output": res}));
    }
    if act.contains("deliver_pack") {
        let claims = input.get("claims").and_then(Value::as_array).cloned().unwrap_or_default();
        let res = deliver_research_pack(&node.id, &node.subject, &claims, "both", None)?;
        return Ok(json!({"product": "resovo", "kernel": "deliver_research_pack", "output": res}));
    }
    if act.contains("economics") {
        let runs = input.get("runs").and_then(Value::as_array).cloned().unwrap_or_default();
        let res = compute_research_economics(&runs);
        return Ok(json!({"product": "resovo", "kernel": "compute_research_economics", "output": res}));
    }

    // Default local deterministic operational plan step (e.g. "run_coaching", "open_signup")
    if input.get("simulate_failure").and_then(Value::as_bool) == Some(true) {
        return Err(format!("simulated execution failure on node '{}'", node.id));
    }
    Ok(json!({
        "product": "family",
        "kernel": "verified_local_step",
        "action": node.action,
        "subject": node.subject,
        "scope": node.scope,
        "resource": node.resource,
        "units_reserved": node.units,
        "strategy_ids": node.strategy_ids,
        "status": "PASS",
    }))
}

/// Execute a committed `DecisionSession` through the bounded DAG scheduler, enforcing Ed25519
/// authorization on external/write actions, SQLite idempotency keys (preventing duplicate execution),
/// and automatically feeding failures / `stop_if` breaches back into `ovo_session_observe`!
pub fn execute_committed_session(
    layout: &OvoLayout,
    session_id: &str,
    node_inputs: &Value,
    auth_bundles: &Value,
    observed_metrics: &Value,
) -> Result<Value, String> {
    #[cfg(unix)]
    let saved = {
        let store = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db"))?;
        match store.get_session_json(session_id)? {
            Some(v) => v,
            None => return Err(format!("session not found in SQLite store: {session_id}")),
        }
    };
    #[cfg(not(unix))]
    let saved = {
        let p = crate::native::session_path(layout, session_id);
        let raw = fs::read_to_string(&p).map_err(|e| format!("read session {session_id}: {e}"))?;
        serde_json::from_str::<Value>(&raw).map_err(|e| e.to_string())?
    };

    let session = DecisionSession::from_persisted_json(&saved)?;
    if session.state != SessionState::Committed || session.committed_plan_nodes.is_empty() {
        return Err(format!(
            "session '{}' must be in Committed state with non-empty nodes before execution (current state: {:?}, nodes: {})",
            session_id,
            session.state,
            session.committed_plan_nodes.len()
        ));
    }

    let default_ts_path = layout.home.join("trust-store.json");
    let trust_store_opt: Option<TrustStore> = if default_ts_path.is_file() {
        fs::read_to_string(&default_ts_path)
            .ok()
            .and_then(|s| serde_json::from_str::<Value>(&s).ok())
            .and_then(|v| TrustStore::from_json(&v).ok())
    } else {
        None
    };

    let plan_ver = session.plan_version;
    let sid_owned = session.session_id.clone();
    let mut dag_nodes: Vec<DagNode> = Vec::with_capacity(session.committed_plan_nodes.len());

    for node in &session.committed_plan_nodes {
        let n_clone = node.clone();
        let n_in = node_inputs.get(&node.id).cloned().unwrap_or_else(|| json!({}));
        let n_auth = auth_bundles.get(&node.id).cloned();
        let ts_clone = trust_store_opt.clone();
        let sub_layout = layout.clone();
        let layout_home = layout.home.clone();
        let sid_c = sid_owned.clone();

        let action_key = sha256_prefixed(
            format!(
                "{}:{}:{}:{}:{}",
                sid_c, plan_ver, n_clone.id, n_clone.action, n_clone.subject
            )
            .as_bytes(),
        );

        dag_nodes.push(DagNode {
            id: node.id.clone(),
            depends_on: node.depends_on.clone(),
            condition_met: true,
            run: Box::new(move || {
                #[cfg(unix)]
                let db = ovo_engine::SqliteStore::open(&layout_home.join("ovo-state.db"))?;

                #[cfg(unix)]
                if let Some(prev_status) = db.get_idempotency_status(&action_key)? {
                    if prev_status == "Committed" {
                        return Ok(json!({
                            "status": "SKIPPED_IDEMPOTENT",
                            "already_executed": true,
                            "action_key": action_key,
                            "node_id": n_clone.id,
                        }));
                    }
                    if prev_status == "UnknownNeedsReconcile" {
                        return Err(format!(
                            "BLOCKED_RECONCILE_REQUIRED: node '{}' ({}) has uncertain external receipt; blind retry forbidden",
                            n_clone.id, action_key
                        ));
                    }
                }

                // External / write-class action MUST pass Ed25519 TrustStore verification BEFORE running!
                if is_external_write_action(&n_clone.action) {
                    let Some(ts) = ts_clone.as_ref() else {
                        return Err(format!(
                            "UNAUTHORIZED_EXTERNAL_WRITE: node '{}' ('{}') requires $OVO_HOME/trust-store.json Ed25519 trust root",
                            n_clone.id, n_clone.action
                        ));
                    };
                    let Some(bundle) = n_auth.as_ref() else {
                        return Err(format!(
                            "UNAUTHORIZED_EXTERNAL_WRITE: node '{}' ('{}') missing auth_bundles['{}'] Ed25519 receipt",
                            n_clone.id, n_clone.action, n_clone.id
                        ));
                    };
                    let req_d = &bundle["request"];
                    let rcp_d = &bundle["receipt"];
                    let req = AuthorizationRequest {
                        action: req_d.get("action").and_then(Value::as_str).unwrap_or(&n_clone.action).into(),
                        target: req_d.get("target").and_then(Value::as_str).unwrap_or(&n_clone.subject).into(),
                        amount_minor: req_d.get("amount_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
                        currency: req_d.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
                        expires_at: req_d.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
                        payload_digest: req_d.get("payload_digest").and_then(Value::as_str).unwrap_or("").into(),
                        nonce: req_d.get("nonce").and_then(Value::as_str).unwrap_or("").into(),
                    };
                    let rcp = AuthorizationReceipt {
                        receipt_id: rcp_d.get("receipt_id").and_then(Value::as_str).unwrap_or("").into(),
                        intent_digest: rcp_d.get("intent_digest").and_then(Value::as_str).unwrap_or("").into(),
                        issuer_role: rcp_d.get("issuer_role").and_then(Value::as_str).unwrap_or("").into(),
                        issuer_verified: false,
                        synthetic_test: rcp_d.get("synthetic_test").and_then(Value::as_bool).unwrap_or(false),
                        self_signed: rcp_d.get("self_signed").and_then(Value::as_bool).unwrap_or(false),
                        expires_at: rcp_d.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
                        issuer_key_id: rcp_d.get("issuer_key_id").and_then(Value::as_str).unwrap_or("").into(),
                        signature_hex: rcp_d.get("signature_hex").and_then(Value::as_str).unwrap_or("").into(),
                    };
                    let now = utc_now_iso8601();
                    let mut gate = load_auth_gate(&sub_layout);
                    if let Err(reasons) = gate.verify_write_with_trust_store(&req, &rcp, ts, &now, true) {
                        return Err(format!(
                            "UNAUTHORIZED_EXTERNAL_WRITE on '{}': {}",
                            n_clone.id,
                            reasons.join("; ")
                        ));
                    }
                    if !req.nonce.is_empty() {
                        gate.consume_nonce(&req.nonce);
                        save_auth_gate(&sub_layout, &gate)?;
                    }
                }

                let out = dispatch_domain_kernel(&n_clone, &n_in)?;
                let now = utc_now_iso8601();
                let receipt = json!({
                    "action_key": action_key,
                    "session_id": sid_c,
                    "plan_version": plan_ver,
                    "node_id": n_clone.id,
                    "executed_at": now,
                    "result": out,
                });
                #[cfg(unix)]
                {
                    db.transaction(|tx| {
                        tx.record_idempotency(&action_key, &n_clone.id, "Committed", &receipt, &now)?;
                        for sid_card in &n_clone.strategy_ids {
                            tx.insert_decision(
                                &sid_c,
                                "executed_node",
                                Some(sid_card),
                                "Committed",
                                &receipt,
                                &now,
                            )?;
                        }
                        Ok(())
                    })?;
                }
                Ok(receipt)
            }),
        });
    }

    let outcomes: Vec<NodeOutcome> = run_dag(dag_nodes, 4, Arc::new(AtomicBool::new(false)));

    // Closed-loop outcome evaluation: detect failed nodes OR `stop_if` metric triggers!
    let mut breached_nodes: Vec<String> = Vec::new();
    for o in &outcomes {
        if o.status != "PASS" {
            breached_nodes.push(o.id.clone());
        }
    }
    for node in &session.committed_plan_nodes {
        let stop_key = node.stop_if.trim();
        if !stop_key.is_empty() {
            let triggered = observed_metrics
                .get(stop_key)
                .and_then(Value::as_bool)
                .unwrap_or(false)
                || observed_metrics
                    .get(&node.id)
                    .and_then(|m| m.get("stop_triggered"))
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
            if triggered && !breached_nodes.contains(&node.id) {
                breached_nodes.push(node.id.clone());
            }
        }
    }

    let (needs_replan, updated_lineage) = if !breached_nodes.is_empty() {
        let obs_facts = json!({
            "execution_plan_version": plan_ver,
            "breached_or_failed_nodes": breached_nodes,
            "observed_metrics": observed_metrics,
        });
        let lin = session_observe_impl(
            layout,
            session_id,
            &obs_facts,
            BTreeMap::new(),
            BTreeSet::new(),
            BTreeSet::new(),
            vec![],
            breached_nodes.clone(),
            vec![],
            vec![],
            vec![],
            "automatic execution DAG feedback triggered dynamic invalidation",
        )?;
        (true, lin)
    } else {
        (false, session.lineage_json())
    };

    let all_ok = outcomes.iter().all(|o| o.status == "PASS") && !needs_replan;
    let _ = Path::new("");
    Ok(json!({
        "ok": all_ok,
        "session_id": session_id,
        "executed_plan_version": plan_ver,
        "needs_replan": needs_replan,
        "breached_or_failed_nodes": breached_nodes,
        "dag_outcomes": outcomes.iter().map(NodeOutcome::to_json).collect::<Vec<_>>(),
        "session": updated_lineage,
    }))
}
