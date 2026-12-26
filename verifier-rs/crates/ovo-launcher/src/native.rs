//! Native pure-Rust handlers for the embedded 240-card family corpus, runtime
//! user experience overlay, persisted decision sessions, pure-Rust delivery gate,
//! and all 7 product CLI commands.
use crate::paths::OvoLayout;
use ovo_adovo::{diagnose_parallel, DiagnosticInput};
use ovo_askovo::{decompose_question, verify_study_citations};
use ovo_engine::{
    atomic_write, build_lineage_report, check_delivery, run_dag, ActionNode, DagNode,
    DecisionSession, ExperienceLibrary, GateOptions, Money, PlanProposal, TradeoffNote, WalLog,
};
use std::sync::atomic::AtomicBool;
use std::sync::Arc;
use ovo_folovo::{check_url_whitelist, route_multi_intent};
use ovo_growovo::{preflight_wave, OutboundCandidate};
use ovo_resovo::{ClaimNode, ResearchGraph};
use ovo_verovo::{reconcile_charges, ChargeRow};
use ovo_vidovo::{build_cut_plan, CutSegment};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};

const EMBEDDED_CORPUS: &str = include_str!("../../../../knowledge/experiences/family-experiences.json");

pub fn user_overlay_path(layout: &OvoLayout) -> PathBuf {
    layout.home.join("experiences").join("user-experiences.jsonl")
}

pub fn session_path(layout: &OvoLayout, session_id: &str) -> PathBuf {
    let safe: String = session_id
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
        .collect();
    layout.home.join("state").join("sessions").join(format!("{safe}.json"))
}

pub fn lineage_log_path(layout: &OvoLayout) -> PathBuf {
    layout.home.join("state").join("decision-lineage.jsonl")
}

pub fn auth_ledger_path(layout: &OvoLayout) -> PathBuf {
    layout.home.join("state").join("auth-ledger.json")
}

pub fn load_auth_gate(layout: &OvoLayout) -> ovo_engine::AuthAndIdempotencyGate {
    let p = auth_ledger_path(layout);
    fs::read_to_string(&p)
        .ok()
        .and_then(|s| serde_json::from_str::<Value>(&s).ok())
        .map(|v| ovo_engine::AuthAndIdempotencyGate::from_json(&v))
        .unwrap_or_default()
}

pub fn save_auth_gate(layout: &OvoLayout, gate: &ovo_engine::AuthAndIdempotencyGate) -> Result<(), String> {
    let p = auth_ledger_path(layout);
    atomic_write(&p, serde_json::to_string_pretty(&gate.to_json()).unwrap().as_bytes())
}

pub fn load_library(layout: &OvoLayout, corpus_override: Option<&Path>) -> Result<ExperienceLibrary, String> {
    let mut lib = if let Some(p) = corpus_override {
        ExperienceLibrary::load_json_file(p)?
    } else {
        let doc: Value = serde_json::from_str(EMBEDDED_CORPUS)
            .map_err(|e| format!("parse embedded corpus: {e}"))?;
        let mut l = ExperienceLibrary::from_json_value(&doc)?;
        // Merge curated symptom-rich Growovo seeds WITHOUT creating duplicate slug entries
        // (e.g., enriches existing `growovo:invite-scarcity` in place).
        for c in ovo_growovo::default_experience_library().active_cards() {
            l.merge_seed_dedup(c.clone());
        }
        l
    };
    let overlay = user_overlay_path(layout);
    let _ = lib.apply_jsonl_overlay(&overlay)?;
    Ok(lib)
}

pub fn append_jsonl(path: &Path, record: &Value) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("mkdir {}: {e}", parent.display()))?;
    }
    let mut file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .map_err(|e| format!("open {}: {e}", path.display()))?;
    writeln!(file, "{}", serde_json::to_string(record).unwrap())
        .map_err(|e| format!("append {}: {e}", path.display()))
}

fn read_json_file(path: &str) -> Result<Value, String> {
    let raw = fs::read_to_string(path).map_err(|e| format!("read {path}: {e}"))?;
    serde_json::from_str(&raw).map_err(|e| format!("parse {path}: {e}"))
}

fn arg_value(args: &[String], flag: &str) -> Option<String> {
    args.windows(2)
        .find(|w| w[0] == flag)
        .map(|w| w[1].clone())
}

fn arg_values(args: &[String], flag: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut i = 0;
    while i + 1 < args.len() {
        if args[i] == flag {
            out.push(args[i + 1].clone());
            i += 2;
        } else {
            i += 1;
        }
    }
    out
}

pub fn cmd_experience(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    let sub = args.first().map(String::as_str).unwrap_or("stats");
    let corpus = arg_value(args, "--corpus").map(PathBuf::from);
    match sub {
        "stats" => {
            let lib = load_library(layout, corpus.as_deref())?;
            let mut by_product: BTreeMap<String, usize> = BTreeMap::new();
            for c in lib.active_cards() {
                *by_product.entry(c.product.clone()).or_default() += 1;
            }
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "active_count": lib.active_count(),
                    "by_product": by_product,
                    "user_overlay": user_overlay_path(layout).display().to_string(),
                }))
                .unwrap()
            );
            Ok(0)
        }
        "search" => {
            let query = args.get(1).ok_or("usage: ovo experience search <QUERY> [--limit N] [--expand Q]... [--exclude E]... [--product P]")?;
            let limit = arg_value(args, "--limit")
                .and_then(|s| s.parse::<usize>().ok())
                .unwrap_or(6);
            let expanded = arg_values(args, "--expand");
            let exclusions = arg_values(args, "--exclude");
            let product = arg_value(args, "--product");
            let lib = load_library(layout, corpus.as_deref())?;
            let res = lib.retrieve_with_context(query, &expanded, &exclusions, product.as_deref(), limit);
            println!("{}", serde_json::to_string_pretty(&res.to_json()).unwrap());
            Ok(0)
        }
        "catalog" => {
            let product = arg_value(args, "--product");
            let lib = load_library(layout, corpus.as_deref())?;
            let items = lib.list_catalog_summary(product.as_deref());
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "count": items.len(),
                    "product_filter": product,
                    "cards": items,
                }))
                .unwrap()
            );
            Ok(0)
        }
        "add" => {
            let input_path = arg_value(args, "--input").ok_or("usage: ovo experience add --input <JSON>")?;
            let doc = read_json_file(&input_path)?;
            if doc.get("id").and_then(Value::as_str).map_or(true, |s| s.trim().is_empty()) {
                return Err("experience JSON requires nonempty 'id'".into());
            }
            append_jsonl(&user_overlay_path(layout), &doc)?;
            println!("{}", serde_json::to_string_pretty(&json!({"status":"ADDED","id":doc["id"]})).unwrap());
            Ok(0)
        }
        "retract" => {
            let id = args.get(1).ok_or("usage: ovo experience retract <ID>")?;
            let rec = json!({"op": "retract", "id": id});
            append_jsonl(&user_overlay_path(layout), &rec)?;
            println!("{}", serde_json::to_string_pretty(&json!({"status":"RETRACTED","id":id})).unwrap());
            Ok(0)
        }
        "lineage-report" => {
            let lib = load_library(layout, corpus.as_deref())?;
            let rep = build_lineage_report(&lineage_log_path(layout), &lib);
            println!("{}", serde_json::to_string_pretty(&rep).unwrap());
            Ok(0)
        }
        "hybrid-search" => {
            let query = args.get(1).ok_or("usage: ovo experience hybrid-search <QUERY> [--limit N]")?;
            let limit = arg_value(args, "--limit")
                .and_then(|s| s.parse::<usize>().ok())
                .unwrap_or(6);
            let lib = load_library(layout, corpus.as_deref())?;
            let base = lib.retrieve(query, limit);
            let excluded_ids: BTreeSet<String> = base
                .excluded_by_user_constraint
                .iter()
                .filter_map(|v| v.get("id").and_then(Value::as_str).map(str::to_string))
                .collect();
            let positive_q = if base.intent.positive_clauses.is_empty() {
                query.to_string()
            } else {
                base.intent.positive_clauses.join(" ")
            };
            let idx = ovo_engine::HybridIndex::build_from_library(&lib);
            let hits: Vec<Value> = idx
                .search_filtered(&positive_q, limit, &excluded_ids, None)
                .into_iter()
                .map(|h| h.to_json())
                .collect();
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "mode": "hybrid_bm25_hashvec_rrf",
                    "experimental": true,
                    "doc_count": idx.doc_count(),
                    "positive_clauses": base.intent.positive_clauses,
                    "excluded_clauses": base.intent.excluded_clauses,
                    "excluded_by_user_constraint": base.excluded_by_user_constraint,
                    "hits": hits,
                }))
                .unwrap()
            );
            Ok(0)
        }
        other => Err(format!("unknown experience subcommand: {other}")),
    }
}

pub fn parse_proposal(doc: &Value) -> PlanProposal {
    let str_vec = |v: Option<&Value>| -> Vec<String> {
        v.and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default()
    };
    let nodes = doc
        .get("nodes")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .enumerate()
                .map(|(i, n)| ActionNode::from_json(n, i))
                .collect()
        })
        .unwrap_or_default();
    let tradeoffs = doc
        .get("tradeoffs")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|t| TradeoffNote {
                    choices: str_vec(t.get("choices")),
                    rationale: t.get("rationale").and_then(Value::as_str).unwrap_or("").into(),
                })
                .collect()
        })
        .unwrap_or_default();
    PlanProposal {
        producer_id: doc.get("producer_id").and_then(Value::as_str).unwrap_or("host").into(),
        fact_digest: doc.get("fact_digest").and_then(Value::as_str).unwrap_or("").into(),
        choices: str_vec(doc.get("choices")),
        novel_proposals: str_vec(doc.get("novel_proposals")),
        nodes,
        tradeoffs,
        alternative: doc.get("alternative").and_then(Value::as_str).unwrap_or("").into(),
        revisit_when: doc.get("revisit_when").and_then(Value::as_str).unwrap_or("").into(),
    }
}

pub fn session_open_impl(
    layout: &OvoLayout,
    id: &str,
    query: &str,
    expanded_queries: &[String],
    facts: &Value,
    caps: BTreeMap<String, u64>,
    forbid: BTreeSet<String>,
    explicit_exclusions: &[String],
    corpus: Option<&Path>,
) -> Result<Value, String> {
    let lib = load_library(layout, corpus)?;
    let retrieved = lib.retrieve_with_context(query, expanded_queries, explicit_exclusions, None, 6);
    let session = DecisionSession::open(id, facts, caps, forbid, &retrieved);
    let stored = session.to_persisted_json(Some(&retrieved.to_json()));
    let path = session_path(layout, id);
    atomic_write(&path, serde_json::to_string_pretty(&stored).unwrap().as_bytes())?;
    append_jsonl(
        &lineage_log_path(layout),
        &json!({"event": "open", "session": session.lineage_json()}),
    )?;
    Ok(stored)
}

pub fn session_check_or_commit_impl(
    layout: &OvoLayout,
    id: &str,
    prop_doc: &Value,
    commit: bool,
    corpus: Option<&Path>,
) -> Result<(bool, Value), String> {
    let path = session_path(layout, id);
    let saved = read_json_file(&path.display().to_string())?;
    let mut session = DecisionSession::from_persisted_json(&saved)?;
    let lib = load_library(layout, corpus)?;
    let proposal = parse_proposal(prop_doc);
    let res = if commit {
        session.commit_with_library(&proposal, Some(&lib)).map(|_| ())
    } else {
        session.check_proposal_with_library(&proposal, Some(&lib))
    };
    let lineage = session.lineage_json();
    let next_saved = session.to_persisted_json(saved.get("retrieved"));
    atomic_write(&path, serde_json::to_string_pretty(&next_saved).unwrap().as_bytes())?;
    let kind = if commit { "commit" } else { "check" };
    append_jsonl(
        &lineage_log_path(layout),
        &json!({"event": kind, "session": lineage}),
    )?;
    Ok((res.is_ok(), lineage))
}

pub fn session_observe_impl(
    layout: &OvoLayout,
    id: &str,
    new_facts: &Value,
    updated_caps: BTreeMap<String, u64>,
    added_forbids: BTreeSet<String>,
    removed_forbids: BTreeSet<String>,
    manual_invalidated: Vec<String>,
    note: &str,
) -> Result<Value, String> {
    let path = session_path(layout, id);
    let saved = read_json_file(&path.display().to_string())?;
    let mut session = DecisionSession::from_persisted_json(&saved)?;
    session.observe_with_updates(
        new_facts,
        updated_caps,
        added_forbids,
        removed_forbids,
        manual_invalidated,
        note,
    );
    let lineage = session.lineage_json();
    let next_saved = session.to_persisted_json(saved.get("retrieved"));
    atomic_write(&path, serde_json::to_string_pretty(&next_saved).unwrap().as_bytes())?;
    append_jsonl(
        &lineage_log_path(layout),
        &json!({"event": "observe", "session": lineage}),
    )?;
    Ok(lineage)
}

pub fn cmd_session(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    let sub = args.first().map(String::as_str).unwrap_or("");
    let id = arg_value(args, "--id").ok_or("session commands require --id <SESSION_ID>")?;
    let path = session_path(layout, &id);

    match sub {
        "open" => {
            let query = arg_value(args, "--query").ok_or("session open requires --query <TEXT>")?;
            let expanded = arg_values(args, "--expand");
            let facts = match arg_value(args, "--facts") {
                Some(p) => read_json_file(&p)?,
                None => json!({"query": query}),
            };
            let mut caps = BTreeMap::new();
            for spec in arg_values(args, "--cap") {
                if let Some((k, v)) = spec.split_once('=') {
                    if let Ok(num) = v.trim().parse::<u64>() {
                        caps.insert(k.trim().to_ascii_lowercase(), num);
                    }
                }
            }
            let forbid: BTreeSet<String> = arg_values(args, "--forbid").into_iter().collect();
            let exclusions = arg_values(args, "--exclude");
            let corpus = arg_value(args, "--corpus").map(PathBuf::from);
            let stored = session_open_impl(
                layout,
                &id,
                &query,
                &expanded,
                &facts,
                caps,
                forbid,
                &exclusions,
                corpus.as_deref(),
            )?;
            println!("{}", serde_json::to_string_pretty(&stored).unwrap());
            Ok(0)
        }
        "check" | "commit" => {
            let prop_path = arg_value(args, "--proposal").ok_or("requires --proposal <JSON>")?;
            let prop_doc = read_json_file(&prop_path)?;
            let corpus = arg_value(args, "--corpus").map(PathBuf::from);
            let (ok, lineage) = session_check_or_commit_impl(
                layout,
                &id,
                &prop_doc,
                sub == "commit",
                corpus.as_deref(),
            )?;
            println!("{}", serde_json::to_string_pretty(&lineage).unwrap());
            Ok(if ok { 0 } else { 1 })
        }
        "observe" => {
            let facts_path = arg_value(args, "--facts").ok_or("observe requires --facts <JSON>")?;
            let new_facts = read_json_file(&facts_path)?;
            let mut updated_caps = BTreeMap::new();
            for spec in arg_values(args, "--cap") {
                if let Some((k, v)) = spec.split_once('=') {
                    if let Ok(num) = v.trim().parse::<u64>() {
                        updated_caps.insert(k.trim().to_ascii_lowercase(), num);
                    }
                }
            }
            let added_forbids: BTreeSet<String> = arg_values(args, "--forbid").into_iter().collect();
            let removed_forbids: BTreeSet<String> = arg_values(args, "--unforbid").into_iter().collect();
            let invalidated: Vec<String> = arg_value(args, "--invalidate")
                .map(|s| s.split(',').map(str::trim).filter(|x| !x.is_empty()).map(str::to_string).collect())
                .unwrap_or_default();
            let note = arg_value(args, "--note").unwrap_or_default();
            let lineage = session_observe_impl(
                layout,
                &id,
                &new_facts,
                updated_caps,
                added_forbids,
                removed_forbids,
                invalidated,
                &note,
            )?;
            println!("{}", serde_json::to_string_pretty(&lineage).unwrap());
            Ok(0)
        }
        "lineage" => {
            let saved = read_json_file(&path.display().to_string())?;
            println!("{}", serde_json::to_string_pretty(&saved.get("session").cloned().unwrap_or(saved)).unwrap());
            Ok(0)
        }
        other => Err(format!("unknown session subcommand: {other}")),
    }
}

pub fn default_contracts_dir() -> PathBuf {
    if Path::new("contracts/family-schemas.json").is_file() {
        PathBuf::from("contracts")
    } else {
        // Return empty path so `delivery_gate` / `contract_audit` cleanly use compile-time
        // embedded contracts without ever leaking a build-machine absolute path.
        PathBuf::new()
    }
}

pub fn cmd_verify_delivery(args: &[String]) -> Result<u8, String> {
    let dir = args.first().ok_or("usage: ovo verify delivery <DIR> [--contracts DIR] [--required FILE]")?;
    let contracts_dir = arg_value(args, "--contracts")
        .map(PathBuf::from)
        .unwrap_or_else(default_contracts_dir);
    let opts = GateOptions {
        required_files: arg_values(args, "--required"),
        contracts_dir,
        expected_task_id: arg_value(args, "--task-id").unwrap_or_default(),
        expected_action_id: arg_value(args, "--action-id").unwrap_or_default(),
        live_mode: !args.iter().any(|a| a == "--allow-synthetic"),
        now_iso: arg_value(args, "--now").unwrap_or_default(),
    };
    let res = check_delivery(Path::new(dir), &opts);
    println!("{}", serde_json::to_string_pretty(&res).unwrap());
    Ok(if res["verdict"] == "PASS" { 0 } else { 1 })
}

pub fn cmd_adovo(args: &[String]) -> Result<u8, String> {
    let sub = args.first().map(String::as_str).unwrap_or("");
    if sub == "audit-stream" {
        let path = arg_value(args, "--input").ok_or("usage: ovo adovo audit-stream --input <NDJSON>")?;
        let (_state, summary) = ovo_adovo::audit_ndjson_file(Path::new(&path))?;
        println!("{}", serde_json::to_string_pretty(&summary).unwrap());
        return Ok(if summary["status"] == "PASS" { 0 } else { 1 });
    }
    if sub != "diagnose" {
        return Err("usage: ovo adovo <diagnose|audit-stream> --input <FILE>".into());
    }
    let path = arg_value(args, "--input").ok_or("requires --input <JSON>")?;
    let d = read_json_file(&path)?;
    let inp = DiagnosticInput {
        currency: d.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
        scale: d.get("scale").and_then(Value::as_u64).unwrap_or(2) as u8,
        spend_minor: d.get("spend_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
        budget_cap_minor: d.get("budget_cap_minor").and_then(Value::as_i64).unwrap_or(50000) as i128,
        stop_loss_minor: d.get("stop_loss_minor").and_then(Value::as_i64).unwrap_or(15000) as i128,
        verified_conversions: d.get("verified_conversions").and_then(Value::as_u64).unwrap_or(0),
        platform_conversions: d.get("platform_conversions").and_then(Value::as_u64).unwrap_or(0),
        creative_fatigued: d.get("creative_fatigued").and_then(Value::as_bool).unwrap_or(false),
        refund_rate: d.get("refund_rate").and_then(Value::as_f64).unwrap_or(0.0),
        out_of_stock: d.get("out_of_stock").and_then(Value::as_bool).unwrap_or(false),
        persist: d.get("persist").and_then(Value::as_bool).unwrap_or(false),
    };
    println!("{}", serde_json::to_string_pretty(&diagnose_parallel(&inp)).unwrap());
    Ok(0)
}

pub fn cmd_verify_registry(args: &[String]) -> Result<u8, String> {
    let contracts_dir = arg_value(args, "--contracts")
        .map(PathBuf::from)
        .unwrap_or_else(default_contracts_dir);
    let res = ovo_engine::audit_registry(&contracts_dir);
    println!("{}", serde_json::to_string_pretty(&res).unwrap());
    Ok(if res["status"] == "PASS" { 0 } else { 1 })
}

pub fn cmd_verovo(args: &[String]) -> Result<u8, String> {
    let sub = args.first().map(String::as_str).unwrap_or("");
    if sub == "close-csv" {
        let path = arg_value(args, "--input").ok_or("usage: ovo verovo close-csv --input <CSV>")?;
        let res = ovo_verovo::reconcile_csv_file(Path::new(&path))?;
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "close-stream" {
        let path = arg_value(args, "--input").ok_or("usage: ovo verovo close-stream --input <NDJSON>")?;
        let res = ovo_verovo::reconcile_ndjson_file(Path::new(&path))?;
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub != "close" {
        return Err("usage: ovo verovo <close|close-stream|close-csv> --input <FILE>".into());
    }
    let path = arg_value(args, "--input").ok_or("requires --input <JSON>")?;
    let d = read_json_file(&path)?;
    let charges: Vec<ChargeRow> = d
        .get("charges")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .enumerate()
                .map(|(i, r)| ChargeRow {
                    id: r.get("id").and_then(Value::as_str).unwrap_or(&format!("r{i}")).into(),
                    amount_minor: r.get("amount_minor").and_then(Value::as_i64).map(|v| v as i128),
                    currency: r.get("currency").and_then(Value::as_str).unwrap_or("").into(),
                    scale: r.get("scale").and_then(Value::as_u64).map(|s| s as u8).unwrap_or_else(|| {
                        let c = r.get("currency").and_then(Value::as_str).unwrap_or("");
                        ovo_verovo::currency_scale(c)
                    }),
                    description: r.get("description").and_then(Value::as_str).unwrap_or("").into(),
                    provider_error: r.get("provider_error").and_then(Value::as_bool),
                    legitimate_retry: r.get("legitimate_retry").and_then(Value::as_bool),
                })
                .collect()
        })
        .unwrap_or_default();
    let payments: Vec<Money> = d
        .get("payments")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|p| {
                    Some(Money::new(
                        p.get("amount_minor").and_then(Value::as_i64)? as i128,
                        p.get("currency").and_then(Value::as_str).unwrap_or("USD"),
                        p.get("scale").and_then(Value::as_u64).unwrap_or(2) as u8,
                    ))
                })
                .collect()
        })
        .unwrap_or_default();
    let res = reconcile_charges(&charges, &payments);
    println!("{}", serde_json::to_string_pretty(&res).unwrap());
    Ok(if res["status"] == "FAIL" { 1 } else { 0 })
}

pub fn cmd_resovo(args: &[String]) -> Result<u8, String> {
    match args.first().map(String::as_str) {
        Some("propagate") => {
            let path = arg_value(args, "--input").ok_or("requires --input <JSON>")?;
            let d = read_json_file(&path)?;
            let mut g = ResearchGraph::default();
            if let Some(nodes) = d.get("nodes").and_then(Value::as_array) {
                for n in nodes {
                    g.add_node(ClaimNode {
                        id: n.get("id").and_then(Value::as_str).unwrap_or("").into(),
                        status: n.get("status").and_then(Value::as_str).unwrap_or("VERIFIED").into(),
                        depends_on: n
                            .get("depends_on")
                            .and_then(Value::as_array)
                            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                            .unwrap_or_default(),
                        signed_version: n.get("signed_version").and_then(Value::as_u64).map(|v| v as u32),
                        version: n.get("version").and_then(Value::as_u64).unwrap_or(1) as u32,
                    });
                }
            }
            let changed = d.get("changed_node").and_then(Value::as_str).unwrap_or("");
            println!("{}", serde_json::to_string_pretty(&g.propagate_change(changed)).unwrap());
            Ok(0)
        }
        Some("diff-checkpoints") => {
            let path = arg_value(args, "--input").ok_or("usage: ovo resovo diff-checkpoints --input <JSON>")?;
            let d = read_json_file(&path)?;
            let to_map = |k: &str| -> BTreeMap<String, String> {
                d.get(k)
                    .and_then(Value::as_object)
                    .map(|m| {
                        m.iter()
                            .filter_map(|(p, v)| v.as_str().map(|s| (p.clone(), s.to_string())))
                            .collect()
                    })
                    .unwrap_or_default()
            };
            let res = ovo_resovo::diff_checkpoints(&to_map("prev"), &to_map("next"));
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("--help") | Some("-h") => {
            println!("usage: ovo resovo <propagate|diff-checkpoints> --input <JSON>");
            Ok(0)
        }
        _ => Err("usage: ovo resovo <propagate|diff-checkpoints> --input <JSON>".into()),
    }
}

pub fn cmd_vidovo(args: &[String]) -> Result<u8, String> {
    match args.first().map(String::as_str) {
        Some("plan-cut") => {
            let path = arg_value(args, "--input").ok_or("requires --input <JSON>")?;
            let d = read_json_file(&path)?;
            let segs: Vec<CutSegment> = d
                .get("segments")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .enumerate()
                        .map(|(i, s)| CutSegment {
                            id: s.get("id").and_then(Value::as_str).unwrap_or(&format!("s{i}")).into(),
                            start_ms: s.get("start_ms").and_then(Value::as_u64).unwrap_or(0),
                            end_ms: s.get("end_ms").and_then(Value::as_u64).unwrap_or(0),
                            hfov_deg: s.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
                        })
                        .collect()
                })
                .unwrap_or_default();
            let rejects: BTreeSet<String> = d
                .get("reject_ids")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            println!("{}", serde_json::to_string_pretty(&build_cut_plan(&segs, &rejects)).unwrap());
            Ok(0)
        }
        Some("project") => {
            let f_arg = |flag: &str, def: f64| -> f64 {
                arg_value(args, flag).and_then(|s| s.parse::<f64>().ok()).unwrap_or(def)
            };
            let out_w = arg_value(args, "--width").and_then(|s| s.parse::<usize>().ok()).unwrap_or(1920);
            let out_h = arg_value(args, "--height").and_then(|s| s.parse::<usize>().ok()).unwrap_or(1080);
            let pose = ovo_vidovo::CameraPose {
                yaw_deg: f_arg("--yaw", 0.0),
                pitch_deg: f_arg("--pitch", 0.0),
                roll_deg: f_arg("--roll", 0.0),
                hfov_deg: f_arg("--hfov", 90.0),
            };
            println!("{}", serde_json::to_string_pretty(&ovo_vidovo::project_probe_report(out_w, out_h, pose)).unwrap());
            Ok(0)
        }
        Some("reproject-frame") => {
            let inp = arg_value(args, "--input").ok_or("requires --input <PPM_P6>")?;
            let out = arg_value(args, "--out").ok_or("requires --out <PPM_P6>")?;
            let f_arg = |flag: &str, def: f64| -> f64 {
                arg_value(args, flag).and_then(|s| s.parse::<f64>().ok()).unwrap_or(def)
            };
            let out_w = arg_value(args, "--width").and_then(|s| s.parse::<usize>().ok()).unwrap_or(640);
            let out_h = arg_value(args, "--height").and_then(|s| s.parse::<usize>().ok()).unwrap_or(360);
            let pose = ovo_vidovo::CameraPose {
                yaw_deg: f_arg("--yaw", 0.0),
                pitch_deg: f_arg("--pitch", 0.0),
                roll_deg: f_arg("--roll", 0.0),
                hfov_deg: f_arg("--hfov", 90.0),
            };
            let bytes = fs::read(&inp).map_err(|e| format!("read {inp}: {e}"))?;
            let (sw, sh, rgb) = ovo_vidovo::decode_ppm_p6(&bytes)?;
            let rendered = ovo_vidovo::reproject_frame_rgb(&rgb, sw, sh, out_w, out_h, pose)?;
            let ppm = ovo_vidovo::encode_ppm_p6(&rendered, out_w, out_h)?;
            atomic_write(Path::new(&out), &ppm)?;
            let seam = ovo_vidovo::seam_discontinuity_score(&rgb, sw, sh);
            println!("{}", serde_json::to_string_pretty(&json!({
                "status": "PASS",
                "src": [sw, sh],
                "out": [out_w, out_h],
                "out_path": out,
                "bytes": ppm.len(),
                "source_seam_discontinuity": (seam * 1000.0).round() / 1000.0,
                "hw_codec_executed": false,
            })).unwrap());
            Ok(0)
        }
        Some("seam-score") => {
            let inp = arg_value(args, "--input").ok_or("requires --input <PPM_P6>")?;
            let bytes = fs::read(&inp).map_err(|e| format!("read {inp}: {e}"))?;
            let (sw, sh, rgb) = ovo_vidovo::decode_ppm_p6(&bytes)?;
            let score = ovo_vidovo::seam_discontinuity_score(&rgb, sw, sh);
            println!("{}", serde_json::to_string_pretty(&json!({
                "src": [sw, sh],
                "seam_discontinuity_mae": (score * 1000.0).round() / 1000.0,
            })).unwrap());
            Ok(0)
        }
        _ => Err("usage: ovo vidovo <plan-cut|project|reproject-frame|seam-score> ...".into()),
    }
}

pub fn cmd_askovo(args: &[String]) -> Result<u8, String> {
    match args.first().map(String::as_str) {
        Some("decompose") => {
            let q = args.get(1).ok_or("askovo decompose requires <QUESTION>")?;
            println!("{}", serde_json::to_string_pretty(&decompose_question(q)).unwrap());
            Ok(0)
        }
        Some("verify-study") => {
            let path = arg_value(args, "--input").ok_or("requires --input <JSON>")?;
            let d = read_json_file(&path)?;
            let sv = |k: &str| -> Vec<String> {
                d.get(k)
                    .and_then(Value::as_array)
                    .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                    .unwrap_or_default()
            };
            let findings: Vec<(String, Vec<String>)> = d
                .get("findings")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .map(|f| {
                            let stmt = f.get("statement").and_then(Value::as_str).unwrap_or("").to_string();
                            let refs = f
                                .get("evidence_refs")
                                .and_then(Value::as_array)
                                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                                .unwrap_or_default();
                            (stmt, refs)
                        })
                        .collect()
                })
                .unwrap_or_default();
            let res = verify_study_citations(&sv("signal_ids"), &sv("source_ids"), &findings);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("chain") => {
            let path = arg_value(args, "--input").ok_or("usage: ovo askovo chain --input <JSON>")?;
            let d = read_json_file(&path)?;
            let known: Vec<String> = d
                .get("known_evidence_ids")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            let nodes: Vec<(String, String, Vec<String>)> = d
                .get("nodes")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .map(|n| {
                            let name = n.get("node").and_then(Value::as_str).unwrap_or("").to_string();
                            let stmt = n.get("statement").and_then(Value::as_str).unwrap_or("").to_string();
                            let refs = n
                                .get("evidence_refs")
                                .and_then(Value::as_array)
                                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                                .unwrap_or_default();
                            (name, stmt, refs)
                        })
                        .collect()
                })
                .unwrap_or_default();
            let res = ovo_askovo::build_seven_node_chain(&nodes, &known);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("--help") | Some("-h") => {
            println!("usage: ovo askovo <decompose|verify-study|chain> ...");
            Ok(0)
        }
        _ => Err("usage: ovo askovo <decompose|verify-study|chain> ...".into()),
    }
}

pub fn cmd_growovo(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    match args.first().map(String::as_str) {
        Some("search") => {
            let query = args.get(1).ok_or("growovo search requires <QUERY>")?;
            let limit = arg_value(args, "--limit")
                .and_then(|s| s.parse::<usize>().ok())
                .unwrap_or(6);
            let expanded = arg_values(args, "--expand");
            let exclusions = arg_values(args, "--exclude");
            let product = arg_value(args, "--product");
            let corpus = arg_value(args, "--corpus").map(PathBuf::from);
            let lib = load_library(layout, corpus.as_deref())?;
            let res = lib.retrieve_with_context(query, &expanded, &exclusions, product.as_deref(), limit);
            println!("{}", serde_json::to_string_pretty(&res.to_json()).unwrap());
            Ok(0)
        }
        Some("check-content") => {
            let path = arg_value(args, "--input").ok_or("usage: ovo growovo check-content --input <JSON>")?;
            let d = read_json_file(&path)?;
            let res = ovo_growovo::check_content_and_quota(
                d.get("channel").and_then(Value::as_str).unwrap_or("x"),
                d.get("action").and_then(Value::as_str).unwrap_or("publish"),
                d.get("text").and_then(Value::as_str).unwrap_or(""),
                d.get("their_text").and_then(Value::as_str).unwrap_or(""),
                d.get("used_today").and_then(Value::as_u64).unwrap_or(0),
                d.get("daily_limit").and_then(Value::as_u64),
            );
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["allowed"] == true { 0 } else { 1 })
        }
        Some("--help") | Some("-h") => {
            println!("usage: ovo growovo <search|preflight|check-content> ...");
            Ok(0)
        }
        Some("preflight") => {
            let path = arg_value(args, "--input").ok_or("requires --input <JSON>")?;
            let d = read_json_file(&path)?;
            let ch = d.get("channel").and_then(Value::as_str).unwrap_or("x");
            let cands: Vec<OutboundCandidate> = d
                .get("candidates")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .map(|c| OutboundCandidate {
                            id: c.get("id").and_then(Value::as_str).unwrap_or("").into(),
                            text: c.get("text").and_then(Value::as_str).unwrap_or("").into(),
                        })
                        .collect()
                })
                .unwrap_or_default();
            let bs = |k: &str| -> BTreeSet<String> {
                d.get(k)
                    .and_then(Value::as_array)
                    .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                    .unwrap_or_default()
            };
            let target = d.get("wave_target").and_then(Value::as_u64).unwrap_or(0) as usize;
            let paused = d.get("channel_paused").and_then(Value::as_bool).unwrap_or(false);
            println!("{}", serde_json::to_string_pretty(&preflight_wave(ch, &cands, &bs("already_done"), &bs("suppressed"), target, paused)).unwrap());
            Ok(0)
        }
        _ => Err("usage: ovo growovo <search|preflight> ...".into()),
    }
}

pub fn cmd_folovo(args: &[String]) -> Result<u8, String> {
    match args.first().map(String::as_str) {
        Some("route") => {
            let text = args.get(1).ok_or("folovo route requires <TEXT>")?;
            println!("{}", serde_json::to_string_pretty(&route_multi_intent(text)).unwrap());
            Ok(0)
        }
        Some("check-urls") => {
            let path = arg_value(args, "--input").ok_or("requires --input <JSON>")?;
            let d = read_json_file(&path)?;
            let sv = |k: &str| -> Vec<String> {
                d.get(k)
                    .and_then(Value::as_array)
                    .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                    .unwrap_or_default()
            };
            let draft = d.get("draft_text").and_then(Value::as_str).unwrap_or("");
            let res = check_url_whitelist(&sv("source_urls"), draft, &sv("allowed_domains"));
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("export-html") => {
            let input = arg_value(args, "--input").ok_or("usage: ovo folovo export-html --input <MD> --out <HTML> --title <T>")?;
            let out = arg_value(args, "--out").ok_or("export-html requires --out <HTML>")?;
            let title = arg_value(args, "--title").unwrap_or_else(|| "OVO Export".into());
            let allowed = arg_values(args, "--allow-domain");
            let md = fs::read_to_string(&input).map_err(|e| format!("read {input}: {e}"))?;
            let res = ovo_folovo::export_markdown_to_html(&title, &md, &allowed);
            if res["status"] != "PASS" {
                println!("{}", serde_json::to_string_pretty(&res).unwrap());
                return Ok(1);
            }
            let html = res["html"].as_str().unwrap_or("");
            atomic_write(Path::new(&out), html.as_bytes())?;
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({"status":"PASS","out":out,"bytes":html.len()})).unwrap()
            );
            Ok(0)
        }
        Some("export-deck") => {
            let input = arg_value(args, "--input").ok_or("usage: ovo folovo export-deck --input <JSON> --out <HTML>")?;
            let out = arg_value(args, "--out").ok_or("export-deck requires --out <HTML>")?;
            let d = read_json_file(&input)?;
            let title = d.get("title").and_then(Value::as_str).unwrap_or("OVO Deck");
            let allowed = arg_values(args, "--allow-domain");
            let slides: Vec<(String, Vec<String>)> = d
                .get("slides")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .map(|s| {
                            let h = s.get("heading").and_then(Value::as_str).unwrap_or("").to_string();
                            let b = s.get("bullets").and_then(Value::as_array)
                                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                                .unwrap_or_default();
                            (h, b)
                        })
                        .collect()
                })
                .unwrap_or_default();
            let res = ovo_folovo::export_deck_html(title, &slides, &allowed);
            if res["status"] != "PASS" {
                println!("{}", serde_json::to_string_pretty(&res).unwrap());
                return Ok(1);
            }
            let html = res["html"].as_str().unwrap_or("");
            atomic_write(Path::new(&out), html.as_bytes())?;
            println!("{}", serde_json::to_string_pretty(&json!({"status":"PASS","out":out,"slides_count":slides.len(),"bytes":html.len()})).unwrap());
            Ok(0)
        }
        Some("export-pdf") => {
            let input = arg_value(args, "--input").ok_or("usage: ovo folovo export-pdf --input <MD> --out <PDF> --title <T>")?;
            let out = arg_value(args, "--out").ok_or("export-pdf requires --out <PDF>")?;
            let title = arg_value(args, "--title").unwrap_or_else(|| "OVO Report".into());
            let allowed = arg_values(args, "--allow-domain");
            let md = fs::read_to_string(&input).map_err(|e| format!("read {input}: {e}"))?;
            match ovo_folovo::export_markdown_to_pdf_bytes(&title, &md, &allowed) {
                Ok((bytes, meta)) => {
                    atomic_write(Path::new(&out), &bytes)?;
                    println!("{}", serde_json::to_string_pretty(&json!({"meta": meta, "out": out})).unwrap());
                    Ok(0)
                }
                Err(err) => {
                    println!("{}", serde_json::to_string_pretty(&err).unwrap());
                    Ok(1)
                }
            }
        }
        Some("export-docx") => {
            let input = arg_value(args, "--input").ok_or("usage: ovo folovo export-docx --input <MD> --out <DOCX> --title <T>")?;
            let out = arg_value(args, "--out").ok_or("export-docx requires --out <DOCX>")?;
            let title = arg_value(args, "--title").unwrap_or_else(|| "OVO Document".into());
            let allowed = arg_values(args, "--allow-domain");
            let md = fs::read_to_string(&input).map_err(|e| format!("read {input}: {e}"))?;
            match ovo_folovo::export_markdown_to_docx_bytes(&title, &md, &allowed) {
                Ok((bytes, meta)) => {
                    atomic_write(Path::new(&out), &bytes)?;
                    println!("{}", serde_json::to_string_pretty(&json!({"meta": meta, "out": out})).unwrap());
                    Ok(0)
                }
                Err(err) => {
                    println!("{}", serde_json::to_string_pretty(&err).unwrap());
                    Ok(1)
                }
            }
        }
        Some("export-pptx") => {
            let input = arg_value(args, "--input").ok_or("usage: ovo folovo export-pptx --input <JSON> --out <PPTX>")?;
            let out = arg_value(args, "--out").ok_or("export-pptx requires --out <PPTX>")?;
            let d = read_json_file(&input)?;
            let title = d.get("title").and_then(Value::as_str).unwrap_or("OVO Deck");
            let allowed = arg_values(args, "--allow-domain");
            let slides: Vec<(String, Vec<String>)> = d
                .get("slides")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .map(|s| {
                            let h = s.get("heading").and_then(Value::as_str).unwrap_or("").to_string();
                            let b = s.get("bullets").and_then(Value::as_array)
                                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                                .unwrap_or_default();
                            (h, b)
                        })
                        .collect()
                })
                .unwrap_or_default();
            match ovo_folovo::export_slides_to_pptx_bytes(title, &slides, &allowed) {
                Ok((bytes, meta)) => {
                    atomic_write(Path::new(&out), &bytes)?;
                    println!("{}", serde_json::to_string_pretty(&json!({"meta": meta, "out": out})).unwrap());
                    Ok(0)
                }
                Err(err) => {
                    println!("{}", serde_json::to_string_pretty(&err).unwrap());
                    Ok(1)
                }
            }
        }
        Some("review-deck") => {
            let input = arg_value(args, "--input").ok_or("usage: ovo folovo review-deck --input <JSON|HTML> [--diff-old <REVIEW_JSON>]")?;
            let raw = fs::read_to_string(&input).map_err(|e| format!("read {input}: {e}"))?;
            let res = if input.ends_with(".html") || input.ends_with(".htm") || raw.trim_start().starts_with('<') {
                ovo_folovo::review_html_deck(&raw)
            } else {
                let doc: Value = serde_json::from_str(&raw).map_err(|e| format!("invalid JSON: {e}"))?;
                ovo_folovo::review_deck(&doc)
            };
            if let Some(old_path) = arg_value(args, "--diff-old") {
                let old = read_json_file(&old_path)?;
                let diff = ovo_folovo::diff_deck_reviews(&old, &res);
                println!("{}", serde_json::to_string_pretty(&json!({"review": res, "diff": diff})).unwrap());
                let fail = res["verdict"] == "FAIL" || diff["regression"] == true;
                return Ok(if fail { 1 } else { 0 });
            }
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["verdict"] == "FAIL" { 1 } else { 0 })
        }
        Some("check-hygiene") => {
            let input = arg_value(args, "--input").ok_or("usage: ovo folovo check-hygiene --input <FILE>")?;
            let text = fs::read_to_string(&input).map_err(|e| format!("read {input}: {e}"))?;
            let res = ovo_folovo::check_draft_hygiene(&text);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("--help") | Some("-h") => {
            println!("usage: ovo folovo <route|check-urls|check-hygiene|export-html|export-deck|export-pdf|export-docx|export-pptx|review-deck> ...");
            Ok(0)
        }
        _ => Err("usage: ovo folovo <route|check-urls|check-hygiene|export-html|export-deck|export-pdf|export-docx|export-pptx|review-deck> ...".into()),
    }
}

pub fn cmd_wal(args: &[String]) -> Result<u8, String> {
    let sub = args.first().map(String::as_str).unwrap_or("");
    let path = args.get(1).ok_or("usage: ovo wal verify <PATH>")?;
    if sub != "verify" {
        return Err("usage: ovo wal verify <PATH>".into());
    }
    let res = WalLog::new(path).verify_chain();
    println!("{}", serde_json::to_string_pretty(&res).unwrap());
    Ok(if res["status"] == "PASS" { 0 } else { 1 })
}

pub fn cmd_auth_verify(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    match args.first().map(String::as_str) {
        Some("keygen") => {
            let (key_id, sk_hex, pk_hex) = ovo_engine::ed25519_keygen()?;
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "key_id": key_id,
                    "secret_key_hex": sk_hex,
                    "public_key_hex": pk_hex,
                    "algorithm": "Ed25519",
                }))
                .unwrap()
            );
            return Ok(0);
        }
        Some("sign") => {
            let rcp_path = arg_value(args, "--receipt").ok_or("requires --receipt <JSON>")?;
            let sk_hex = arg_value(args, "--secret-key").ok_or("requires --secret-key <HEX_32B>")?;
            let rcp_doc = read_json_file(&rcp_path)?;
            let mut rcp = ovo_engine::AuthorizationReceipt {
                receipt_id: rcp_doc.get("receipt_id").and_then(Value::as_str).unwrap_or("").into(),
                intent_digest: rcp_doc.get("intent_digest").and_then(Value::as_str).unwrap_or("").into(),
                issuer_role: rcp_doc.get("issuer_role").and_then(Value::as_str).unwrap_or("owner").into(),
                issuer_verified: false,
                synthetic_test: rcp_doc.get("synthetic_test").and_then(Value::as_bool).unwrap_or(false),
                self_signed: rcp_doc.get("self_signed").and_then(Value::as_bool).unwrap_or(false),
                expires_at: rcp_doc.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
                issuer_key_id: rcp_doc.get("issuer_key_id").and_then(Value::as_str).unwrap_or("").into(),
                signature_hex: String::new(),
            };
            ovo_engine::sign_receipt_ed25519(&mut rcp, &sk_hex)?;
            let mut out = rcp_doc;
            if let Some(obj) = out.as_object_mut() {
                obj.insert("issuer_key_id".into(), json!(rcp.issuer_key_id));
                obj.insert("signature_hex".into(), json!(rcp.signature_hex));
            }
            if let Some(out_path) = arg_value(args, "--out") {
                atomic_write(Path::new(&out_path), serde_json::to_string_pretty(&out).unwrap().as_bytes())?;
            }
            println!("{}", serde_json::to_string_pretty(&out).unwrap());
            return Ok(0);
        }
        Some("trust-add") => {
            let store_path = arg_value(args, "--store").ok_or("requires --store <JSON>")?;
            let key_id = arg_value(args, "--key-id").ok_or("requires --key-id <ID>")?;
            let pk_hex = arg_value(args, "--public-key").ok_or("requires --public-key <HEX_32B>")?;
            let role = arg_value(args, "--role").unwrap_or_else(|| "owner".into());
            let label = arg_value(args, "--label").unwrap_or_default();
            let mut ts = if Path::new(&store_path).is_file() {
                ovo_engine::TrustStore::from_json(&read_json_file(&store_path)?)?
            } else {
                ovo_engine::TrustStore::new()
            };
            ts.add_issuer(ovo_engine::TrustedIssuer {
                key_id: key_id.clone(),
                public_key_hex: pk_hex,
                role,
                label,
                revoked: false,
            })?;
            atomic_write(Path::new(&store_path), serde_json::to_string_pretty(&ts.to_json()).unwrap().as_bytes())?;
            println!("{}", serde_json::to_string_pretty(&json!({"status":"ADDED","key_id":key_id,"store":store_path})).unwrap());
            return Ok(0);
        }
        Some("revoke") => {
            let rid = args.get(1).ok_or("usage: ovo auth revoke <RECEIPT_ID>")?;
            let mut gate = load_auth_gate(layout);
            gate.revoke(rid);
            save_auth_gate(layout, &gate)?;
            println!("{}", serde_json::to_string_pretty(&json!({"status":"REVOKED","receipt_id":rid,"ledger":auth_ledger_path(layout).display().to_string()})).unwrap());
            return Ok(0);
        }
        Some("record-dispatch") => {
            let action_key = arg_value(args, "--action-key").ok_or("requires --action-key <KEY>")?;
            let nonce = arg_value(args, "--nonce").unwrap_or_default();
            let st_str = arg_value(args, "--status").ok_or("requires --status <committed|unknown|failed_safe>")?;
            let st = match st_str.as_str() {
                "committed" => ovo_engine::ExecutionStatus::Committed,
                "unknown" | "unknown_needs_reconcile" => ovo_engine::ExecutionStatus::UnknownNeedsReconcile,
                "failed_safe" => ovo_engine::ExecutionStatus::FailedSafe,
                other => return Err(format!("invalid status: {other}")),
            };
            let mut gate = load_auth_gate(layout);
            gate.record_outcome(&action_key, &nonce, st);
            save_auth_gate(layout, &gate)?;
            println!("{}", serde_json::to_string_pretty(&json!({"status":"RECORDED","action_key":action_key,"outcome":st_str})).unwrap());
            return Ok(0);
        }
        Some("verify") => {}
        _ => return Err("usage: ovo auth <keygen|sign|trust-add|revoke|record-dispatch|verify> ...".into()),
    }
    let req_doc = read_json_file(&arg_value(args, "--request").ok_or("requires --request <JSON>")?)?;
    let rcp_doc = read_json_file(&arg_value(args, "--receipt").ok_or("requires --receipt <JSON>")?)?;
    // Use real wall clock whenever `--now` is omitted.
    let now_iso = arg_value(args, "--now").unwrap_or_else(ovo_engine::utc_now_iso8601);

    let req = ovo_engine::AuthorizationRequest {
        action: req_doc.get("action").and_then(Value::as_str).unwrap_or("").into(),
        target: req_doc.get("target").and_then(Value::as_str).unwrap_or("").into(),
        amount_minor: req_doc.get("amount_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
        currency: req_doc.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
        expires_at: req_doc.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
        payload_digest: req_doc.get("payload_digest").and_then(Value::as_str).unwrap_or("").into(),
        nonce: req_doc.get("nonce").and_then(Value::as_str).unwrap_or("").into(),
    };
    // NEVER trust a caller-supplied `issuer_verified: true` flag in live mode.
    let live_mode = !args.iter().any(|a| a == "--allow-synthetic");
    let rcp = ovo_engine::AuthorizationReceipt {
        receipt_id: rcp_doc.get("receipt_id").and_then(Value::as_str).unwrap_or("").into(),
        intent_digest: rcp_doc.get("intent_digest").and_then(Value::as_str).unwrap_or("").into(),
        issuer_role: rcp_doc.get("issuer_role").and_then(Value::as_str).unwrap_or("").into(),
        issuer_verified: if live_mode { false } else { rcp_doc.get("issuer_verified").and_then(Value::as_bool).unwrap_or(false) },
        synthetic_test: rcp_doc.get("synthetic_test").and_then(Value::as_bool).unwrap_or(false),
        self_signed: rcp_doc.get("self_signed").and_then(Value::as_bool).unwrap_or(false),
        expires_at: rcp_doc.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
        issuer_key_id: rcp_doc.get("issuer_key_id").and_then(Value::as_str).unwrap_or("").into(),
        signature_hex: rcp_doc.get("signature_hex").and_then(Value::as_str).unwrap_or("").into(),
    };
    // Load cross-process persisted revocations, consumed nonces, and dispatch keys.
    let mut gate = load_auth_gate(layout);
    for rid in arg_values(args, "--revoke") {
        gate.revoke(rid);
    }
    for pair in arg_values(args, "--forbid") {
        if let Some((t, a)) = pair.split_once(':') {
            gate.forbid_subject_action(t, a);
        }
    }
    let action_key = arg_value(args, "--action-key");
    if let Some(ak) = &action_key {
        if let Err(err) = gate.check_dispatch_key(ak) {
            println!("{}", serde_json::to_string_pretty(&json!({"status":"FAIL","reasons":[err],"now_iso":now_iso})).unwrap());
            return Ok(1);
        }
    }

    let default_ts = layout.home.join("trust-store.json");
    let ts_path = arg_value(args, "--trust-store").or_else(|| {
        if default_ts.is_file() {
            Some(default_ts.display().to_string())
        } else {
            None
        }
    });
    let res = if let Some(tsp) = ts_path {
        let ts = ovo_engine::TrustStore::from_json(&read_json_file(&tsp)?)?;
        gate.verify_write_with_trust_store(&req, &rcp, &ts, &now_iso, live_mode)
    } else if live_mode {
        Err(vec!["missing_external_trust_store: pass --trust-store <JSON> or install $OVO_HOME/trust-store.json".to_string()])
    } else {
        gate.verify_write(&req, &rcp, &now_iso, false)
    };
    let consume_nonce = args.iter().any(|a| a == "--consume-nonce");
    match res {
        Ok(()) => {
            if consume_nonce && !req.nonce.is_empty() {
                gate.consume_nonce(&req.nonce);
                save_auth_gate(layout, &gate)?;
            }
            println!("{}", serde_json::to_string_pretty(&json!({
                "status": "PASS",
                "now_iso": now_iso,
                "expected_intent_digest": req.intent_digest(),
                "nonce_consumed": consume_nonce,
            })).unwrap());
            Ok(0)
        }
        Err(reasons) => {
            println!("{}", serde_json::to_string_pretty(&json!({
                "status": "FAIL",
                "now_iso": now_iso,
                "reasons": reasons,
                "expected_intent_digest": req.intent_digest(),
            })).unwrap());
            Ok(1)
        }
    }
}

pub fn cmd_db(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    #[cfg(not(unix))]
    {
        let _ = (layout, args);
        return Err("system SQLite backend not enabled on this platform".into());
    }
    #[cfg(unix)]
    {
        let db_path = arg_value(args, "--db")
            .map(PathBuf::from)
            .unwrap_or_else(|| layout.home.join("ovo-state.db"));
        let store = ovo_engine::SqliteStore::open(&db_path)?;
        match args.first().map(String::as_str).unwrap_or("stats") {
            "init" | "stats" => {
                println!("{}", serde_json::to_string_pretty(&store.stats()?).unwrap());
                Ok(0)
            }
            "tasks" => {
                let limit = arg_value(args, "--limit").and_then(|s| s.parse::<i64>().ok()).unwrap_or(50);
                println!("{}", serde_json::to_string_pretty(&json!({"tasks": store.list_tasks(limit)?})).unwrap());
                Ok(0)
            }
            "task-put" => {
                let tid = arg_value(args, "--id").ok_or("requires --id <TASK_ID>")?;
                let product = arg_value(args, "--product").unwrap_or_else(|| "ovo-lab".into());
                let status = arg_value(args, "--status").unwrap_or_else(|| "open".into());
                let payload = match arg_value(args, "--payload") {
                    Some(p) => read_json_file(&p)?,
                    None => json!({}),
                };
                let now = ovo_engine::utc_now_iso8601();
                store.transaction(|tx| {
                    tx.upsert_task(&tid, &product, &status, 1, &payload, &now)
                })?;
                println!("{}", serde_json::to_string_pretty(&json!({"status":"COMMITTED","task_id":tid,"updated_at":now})).unwrap());
                Ok(0)
            }
            "revoke" => {
                let target = args.get(1).ok_or("usage: ovo db revoke <TARGET_ID> [--reason R]")?;
                let reason = arg_value(args, "--reason").unwrap_or_else(|| "manual".into());
                let now = ovo_engine::utc_now_iso8601();
                store.record_revocation(target, "receipt", &reason, &now)?;
                println!("{}", serde_json::to_string_pretty(&json!({"status":"REVOKED","target_id":target,"revoked_at":now})).unwrap());
                Ok(0)
            }
            other => Err(format!("unknown db subcommand: {other}")),
        }
    }
}

pub fn default_inventory_path() -> PathBuf {
    let cwd = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    let cand = cwd.join("01-AI资料/族级文档/研发交付/OVO-20261226-全量Rust重写/inventory.json");
    if cand.is_file() {
        return cand;
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../../01-AI资料/族级文档/研发交付/OVO-20261226-全量Rust重写/inventory.json")
}

pub fn cmd_eval(args: &[String]) -> Result<u8, String> {
    match args.first().map(String::as_str).unwrap_or("parity") {
        "parity" | "capabilities" => {
            let inv_path = arg_value(args, "--inventory")
                .map(PathBuf::from)
                .unwrap_or_else(default_inventory_path);
            let report = crate::capabilities::build_parity_report(&inv_path)?;
            println!("{}", serde_json::to_string_pretty(&report).unwrap());
            Ok(0)
        }
        other => Err(format!("unknown eval subcommand: {other} (expected parity|capabilities)")),
    }
}

/// Cross-product read-only audit DAG (`终版架构与验收.md` §3.6).
/// Runs Adovo + Verovo in parallel; triggers Askovo + Folovo ONLY if `landing_page_gap == true`.
pub fn cmd_audit_cross_border(args: &[String]) -> Result<u8, String> {
    let path = arg_value(args, "--input").ok_or("usage: ovo audit-cross-border --input <JSON>")?;
    let d = read_json_file(&path)?;
    let landing_gap = d.get("landing_page_gap").and_then(Value::as_bool).unwrap_or(false);

    let ad_inp = DiagnosticInput {
        currency: d.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
        scale: 2,
        spend_minor: d.get("spend_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
        budget_cap_minor: d.get("budget_cap_minor").and_then(Value::as_i64).unwrap_or(50000) as i128,
        stop_loss_minor: d.get("stop_loss_minor").and_then(Value::as_i64).unwrap_or(15000) as i128,
        verified_conversions: d.get("verified_conversions").and_then(Value::as_u64).unwrap_or(0),
        platform_conversions: d.get("platform_conversions").and_then(Value::as_u64).unwrap_or(0),
        creative_fatigued: d.get("creative_fatigued").and_then(Value::as_bool).unwrap_or(false),
        refund_rate: d.get("refund_rate").and_then(Value::as_f64).unwrap_or(0.0),
        out_of_stock: d.get("out_of_stock").and_then(Value::as_bool).unwrap_or(false),
        persist: false,
    };
    let charges: Vec<ChargeRow> = d
        .get("charges")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .enumerate()
                .map(|(i, r)| ChargeRow {
                    id: r.get("id").and_then(Value::as_str).unwrap_or(&format!("r{i}")).into(),
                    amount_minor: r.get("amount_minor").and_then(Value::as_i64).map(|v| v as i128),
                    currency: r.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
                    scale: 2,
                    description: r.get("description").and_then(Value::as_str).unwrap_or("").into(),
                    provider_error: r.get("provider_error").and_then(Value::as_bool),
                    legitimate_retry: r.get("legitimate_retry").and_then(Value::as_bool),
                })
                .collect()
        })
        .unwrap_or_default();
    let question = d.get("research_question").and_then(Value::as_str).unwrap_or("投放承诺与独立站转化流失核查").to_string();
    let draft_text = d.get("draft_text").and_then(Value::as_str).unwrap_or("").to_string();
    let allowed: Vec<String> = d
        .get("allowed_domains")
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
        .unwrap_or_default();

    let nodes = vec![
        DagNode {
            id: "adovo_diagnose".into(),
            depends_on: vec![],
            condition_met: true,
            run: Box::new(move || Ok(diagnose_parallel(&ad_inp))),
        },
        DagNode {
            id: "verovo_reconcile".into(),
            depends_on: vec![],
            condition_met: true,
            run: Box::new(move || Ok(reconcile_charges(&charges, &[]))),
        },
        DagNode {
            id: "askovo_decompose".into(),
            depends_on: vec!["adovo_diagnose".into()],
            condition_met: landing_gap,
            run: Box::new(move || Ok(decompose_question(&question))),
        },
        DagNode {
            id: "folovo_check_urls".into(),
            depends_on: vec!["adovo_diagnose".into()],
            condition_met: landing_gap,
            run: Box::new(move || Ok(check_url_whitelist(&[], &draft_text, &allowed))),
        },
    ];
    let outcomes = run_dag(nodes, 4, Arc::new(AtomicBool::new(false)));
    let payload = json!({
        "mode": "cross_border_read_only_dag",
        "landing_page_gap": landing_gap,
        "write_executed": false,
        "rebalance_actions_emitted": 0,
        "nodes": outcomes.iter().map(|o| o.to_json()).collect::<Vec<_>>(),
    });
    println!("{}", serde_json::to_string_pretty(&payload).unwrap());
    Ok(0)
}
