//! End-to-end Rust tests proving EVERY SINGLE defect recorded in
//! `OVO-20261226-全量Rust重写/strategy-probes.json` is fixed in the pure-Rust v4 core.
use ovo_adovo::{
    audit_ledger, default_experience_library, diagnose_parallel, search_experiences,
    DiagnosticInput,
};
use ovo_engine::{
    ActionNode, AuthAndIdempotencyGate, AuthorizationReceipt, AuthorizationRequest,
    DecisionSession, ExperienceCard, ExecutionStatus, Money, PlanProposal, TradeoffNote,
};
use ovo_resovo::{
    check_url_whitelist, decompose_question, route_multi_intent, verify_study_citations, ClaimNode,
    ResearchGraph,
};
use ovo_verovo::{reconcile_charges, ChargeRow};
use ovo_vidovo::{build_cut_plan, CutSegment, TimeBase};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};

#[test]
fn growovo_negated_invite_scarcity_is_excluded_never_top_ranked() {
    let lib = default_experience_library();
    let res = search_experiences(&lib, "不要做邀请制稀缺，注册全部开放", 6);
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
    assert!(!pos_ids.contains(&"invite-scarcity"), "negated strategy leaked into positive: {pos_ids:?}");
    assert!(exc_ids.contains(&"invite-scarcity"), "excluded_constraints missing invite-scarcity: {exc_ids:?}");
    assert!(pos_ids.contains(&"open-registration"), "expected open-registration in {pos_ids:?}");
}

#[test]
fn growovo_capacity_symptom_surfaces_invite_and_cohort_onboarding() {
    let lib = default_experience_library();
    let res = search_experiences(&lib, "现在客服一天只能接十个人，怎么让新用户有序加入？", 6);
    let pos_ids: Vec<&str> = res
        .positive_candidates
        .iter()
        .filter_map(|c| c["id"].as_str())
        .collect();
    assert!(pos_ids.contains(&"invite-scarcity"), "missing invite-scarcity in {pos_ids:?}");
    assert!(pos_ids.contains(&"cohort-onboarding"), "missing cohort-onboarding in {pos_ids:?}");
}

#[test]
fn runtime_added_zero_history_card_works_without_recompile() {
    let mut lib = default_experience_library();
    lib.upsert(ExperienceCard {
        id: "founder-office-hours".into(),
        product: "growovo".into(),
        title: "创始人答疑时段".into(),
        mechanism: "high_touch_trust".into(),
        principle: "每周固定答疑解决早期大客户疑虑".into(),
        symptoms: vec!["早期大客户不敢签约".into()],
        tags: vec!["答疑".into()],
        audience: "种子企业客户".into(),
        failure_modes: vec![],
        counterexamples: vec![],
        prerequisites: vec![],
        observable_metric: "qualified_demos".into(),
        stop_condition: "自助转化稳定".into(),
        historical_runs: 0,
        retracted: false,
        source_ref: "user:note:20261226".into(),
        version: 1,
    });
    let res = search_experiences(&lib, "早期大客户不敢签约怎么办", 6);
    assert_eq!(res.positive_candidates[0]["id"], "founder-office-hours");
    // Retract takes effect immediately.
    assert!(lib.retract("founder-office-hours"));
    let after = search_experiences(&lib, "早期大客户不敢签约怎么办", 6);
    assert!(!after.positive_candidates.iter().any(|c| c["id"] == "founder-office-hours"));
}

#[test]
fn tradeoff_notes_do_not_create_false_conflicts_while_real_capacity_overflow_blocks() {
    let lib = default_experience_library();
    let res = search_experiences(&lib, "注册全部开放，但人工辅导每天十人", 6);
    let facts = json!({"signup": "open", "daily_coaching_cap": 10});
    let mut caps = BTreeMap::new();
    caps.insert("human_coaching".to_string(), 10);
    let mut session = DecisionSession::open("s1", &facts, caps, BTreeSet::new(), &res);

    // Valid coexistence + explicit tradeoff note MUST PASS!
    let ok_plan = PlanProposal {
        producer_id: "host".into(),
        fact_digest: session.fact_digest.clone(),
        choices: vec!["open-registration".into(), "cohort-onboarding".into()],
        novel_proposals: vec![],
        nodes: vec![
            ActionNode {
                id: "n1".into(),
                action: "open_signup".into(),
                subject: "all_users".into(),
                resource: "self_serve".into(),
                time_window: "daily".into(),
                units: 0,
                rationale: "unblock reach".into(),
                observe: "signup_count".into(),
                stop_if: "error_rate>5%".into(),
                strategy_ids: vec![],
                depends_on: vec![],
                scope: BTreeMap::new(),
                ..Default::default()
            },
            ActionNode {
                id: "n2".into(),
                action: "schedule_coaching".into(),
                subject: "cohort_a".into(),
                resource: "human_coaching".into(),
                time_window: "daily".into(),
                units: 10,
                rationale: "cap only coaching".into(),
                observe: "queue_wait".into(),
                stop_if: "wait>7d".into(),
                strategy_ids: vec![],
                depends_on: vec![],
                scope: BTreeMap::new(),
                ..Default::default()
            },
        ],
        tradeoffs: vec![TradeoffNote {
            choices: vec!["open-registration".into(), "cohort-onboarding".into()],
            rationale: "Different resources: signup is self-serve while coaching is bounded to 10/day.".into(),
        }],
        alternative: "invite-only waitlist".into(),
        revisit_when: "coaching capacity expands".into(),
        mode: None,
        remove_nodes: vec![],
        base_plan_version: None,
    };
    assert!(session.commit(&ok_plan).is_ok());

    // Real capacity overflow across intersecting nodes MUST FAIL!
    let mut bad_plan = ok_plan.clone();
    bad_plan.nodes.push(ActionNode {
        id: "n3".into(),
        action: "vip_coaching".into(),
        subject: "enterprise".into(),
        resource: "human_coaching".into(),
        time_window: "daily".into(),
        units: 5,
        rationale: "extra load".into(),
        observe: "load".into(),
        stop_if: "overload".into(),
        strategy_ids: vec![],
        depends_on: vec![],
        scope: BTreeMap::new(),
        ..Default::default()
    });
    let errs = session.check_proposal(&bad_plan).unwrap_err();
    assert!(errs.iter().any(|e| e.code == "RESOURCE_CAPACITY_EXCEEDED"));

    // Capacity expands -> observe invalidates ONLY affected node.
    session.observe(&json!({"daily_coaching_cap": 30}), vec!["n2".into()], "hired 2 coaches");
    assert_eq!(session.invalidated_nodes, vec!["n2".to_string()]);
    assert_eq!(session.fact_version, 2);
}

#[test]
fn folovo_fixes_all_three_strategy_probes_and_url_whitelist() {
    let r1 = route_multi_intent("不要写深度文章。");
    assert_eq!(r1["deliverables"], json!([]));
    assert!(r1["excluded_intents"].as_array().unwrap().iter().any(|v| v == "article"));
    assert_eq!(r1["needs_clarification"], true);

    let r2 = route_multi_intent("不是要写深度文章，只是把现有那段改顺。");
    assert_eq!(r2["deliverables"], json!(["polish"]));
    assert!(r2["excluded_intents"].as_array().unwrap().iter().any(|v| v == "article"));

    let r3 = route_multi_intent("先帮我润色，再给投资人单独出一份BP");
    assert_eq!(r3["multi_deliverable"], true);
    let delivs = r3["deliverables"].as_array().unwrap();
    assert!(delivs.iter().any(|v| v == "polish"));
    assert!(delivs.iter().any(|v| v == "deck"));

    let wl = check_url_whitelist(
        &["https://docs.example.com/a".into()],
        "See https://evil.invalid/leak",
        &["example.com".into()],
    );
    assert_eq!(wl["status"], "FAIL");
    assert_eq!(wl["rejected_body_urls"].as_array().unwrap().len(), 1);
}

#[test]
fn askovo_decomposes_composite_question_and_checks_citations() {
    let d = decompose_question("竞品改版后，我们的流失是因为价格还是体验问题？");
    assert_eq!(d["multi_track"], true);
    let kinds: Vec<&str> = d["tracks"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|t| t["kind"].as_str())
        .collect();
    assert!(kinds.contains(&"competitor-change"));
    assert!(kinds.contains(&"churn-and-funnel"));
    assert!(kinds.contains(&"pricing-sensitivity"));
    assert!(kinds.contains(&"experience-friction"));

    let bad = verify_study_citations(&["sig-1".into()], &[], &[("claim".into(), vec!["ghost-9".into()])]);
    assert_eq!(bad["status"], "FAIL");
    assert_eq!(bad["formal_ready"], false);
}

#[test]
fn adovo_reports_all_parallel_risks_with_zero_writes() {
    let res = diagnose_parallel(&DiagnosticInput {
        currency: "USD".into(),
        scale: 2,
        spend_minor: 10000,
        budget_cap_minor: 50000,
        stop_loss_minor: 15000,
        verified_conversions: 10,
        platform_conversions: 30,
        creative_fatigued: true,
        refund_rate: 0.30,
        out_of_stock: false,
        persist: false,
    });
    assert_eq!(res["saves_performed"], 0);
    assert_eq!(res["write_executed"], false);
    let factors: Vec<&str> = res["risks"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|r| r["factor"].as_str())
        .collect();
    assert!(factors.contains(&"refund_rate"), "{factors:?}");
    assert!(factors.contains(&"platform_inflation"), "{factors:?}");
    assert!(factors.contains(&"creative_fatigue"), "{factors:?}");

    let led = audit_ledger(&[Money::new(10000, "USD", 2)], &[Money::new(50000, "USD", 2)], &[Money::new(15000, "USD", 2)]);
    assert_eq!(led["verified_net_revenue_by_currency"]["USD"]["decimal"], "350.00");
}

#[test]
fn verovo_enforces_exact_minor_units_and_mixed_currency_rejection() {
    let mixed = reconcile_charges(
        &[
            ChargeRow {
                id: "1".into(),
                amount_minor: Some(10000),
                currency: "USD".into(),
                scale: 2,
                description: "api".into(),
                provider_error: None,
                legitimate_retry: None,
            },
            ChargeRow {
                id: "2".into(),
                amount_minor: Some(10000),
                currency: "EUR".into(),
                scale: 2,
                description: "api".into(),
                provider_error: None,
                legitimate_retry: None,
            },
        ],
        &[],
    );
    assert_eq!(mixed["status"], "FAIL");
    assert_eq!(mixed["error"], "MIXED_CURRENCIES");

    let missing = reconcile_charges(
        &[ChargeRow {
            id: "m".into(),
            amount_minor: None,
            currency: "USD".into(),
            scale: 2,
            description: "retry charge".into(),
            provider_error: None,
            legitimate_retry: None,
        }],
        &[],
    );
    assert_eq!(missing["status"], "PASS_WITH_GAP");
    assert_eq!(missing["pending_review"].as_array().unwrap().len(), 1);
}

#[test]
fn resovo_vidovo_and_auth_invariants_hold() {
    let mut g = ResearchGraph::default();
    g.add_node(ClaimNode { id: "a1".into(), status: "VERIFIED".into(), depends_on: vec![], signed_version: Some(1), version: 1 });
    g.add_node(ClaimNode { id: "t1".into(), status: "VERIFIED".into(), depends_on: vec!["a1".into()], signed_version: Some(1), version: 1 });
    g.add_node(ClaimNode { id: "indep".into(), status: "VERIFIED".into(), depends_on: vec![], signed_version: Some(1), version: 1 });
    let prop = g.propagate_change("a1");
    assert_eq!(prop["invalidated_nodes"], json!(["t1"]));
    assert_eq!(prop["unaffected_nodes"], json!(["indep"]));
    assert!(prop["cleared_signoffs"].as_array().unwrap().iter().any(|v| v == "t1"));

    let tb = TimeBase { num: 1, den: 30 };
    assert_eq!(tb.ns_to_frame_rounded(tb.frame_to_ns(15)), 15);
    let cut = build_cut_plan(
        &[CutSegment { id: "s1".into(), start_ms: 0, end_ms: 5000, hfov_deg: 180.0 }],
        &BTreeSet::new(),
    );
    assert_eq!(cut["kept"][0]["hfov_deg"], 120.0);

    let (key_id, sk_hex, pk_hex) = ovo_engine::ed25519_keygen().unwrap();
    let mut ts = ovo_engine::TrustStore::new();
    ts.add_issuer(ovo_engine::TrustedIssuer {
        key_id: key_id.clone(),
        public_key_hex: pk_hex,
        role: "owner".into(),
        label: "test-owner".into(),
        revoked: false,
    })
    .unwrap();
    let mut gate = AuthAndIdempotencyGate::default();
    let req = AuthorizationRequest {
        action: "budget_shift".into(),
        target: "meta:1".into(),
        amount_minor: 50000,
        currency: "USD".into(),
        expires_at: "2099-01-01T00:00:00Z".into(),
        payload_digest: "sha256:abc".into(),
        nonce: "n1".into(),
    };
    let mut good = AuthorizationReceipt {
        receipt_id: "r1".into(),
        intent_digest: req.intent_digest(),
        issuer_role: "owner".into(),
        issuer_verified: false,
        synthetic_test: false,
        self_signed: false,
        expires_at: "2099-01-01T00:00:00Z".into(),
        issuer_key_id: key_id,
        signature_hex: String::new(),
    };
    ovo_engine::sign_receipt_ed25519(&mut good, &sk_hex).unwrap();
    assert!(gate
        .verify_write_with_trust_store(&req, &good, &ts, &ovo_engine::utc_now_iso8601(), true)
        .is_ok());
    gate.record_outcome("act:1", "n1", ExecutionStatus::UnknownNeedsReconcile);
    assert_eq!(gate.check_dispatch_key("act:1").unwrap_err(), "UNKNOWN_RECEIPT_RECONCILE_FIRST");
    gate.revoke("r1");
    assert!(gate
        .verify_write_with_trust_store(&req, &good, &ts, &ovo_engine::utc_now_iso8601(), true)
        .is_err());
}
