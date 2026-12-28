//! Native pure-Rust handlers for the embedded 360-card 4-domain corpus, runtime
//! user experience overlay, persisted decision sessions, pure-Rust delivery gate,
//! and the 3+1 consolidated product CLI commands (`adovo`, `verovo`, `resovo`, `vidovo`).
use crate::paths::OvoLayout;
use ovo_adovo::{diagnose_parallel, preflight_wave, DiagnosticInput, OutboundCandidate};
use ovo_engine::{
    atomic_write, build_lineage_report, check_delivery, run_dag, ActionNode, DagNode,
    DecisionSession, ExperienceLibrary, GateOptions, Money, PlanProposal, TradeoffNote, WalLog,
};
use ovo_resovo::{
    check_url_whitelist, decompose_question, route_multi_intent, verify_study_citations, ClaimNode,
    ResearchGraph,
};
use ovo_verovo::{reconcile_charges, ChargeRow};
use ovo_vidovo::{build_cut_plan, CutSegment};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::AtomicBool;
use std::sync::{Arc, Mutex, OnceLock};

const EMBEDDED_CORPUS: &str = include_str!("../../../../knowledge/experiences/family-experiences.json");

pub fn user_overlay_path(layout: &OvoLayout) -> PathBuf {
    layout.home.join("experiences").join("user-experiences.jsonl")
}

pub fn session_path(layout: &OvoLayout, session_id: &str) -> PathBuf {
    let mut prefix: String = session_id
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_')
        .take(24)
        .collect();
    if prefix.is_empty() {
        prefix = "sess".to_string();
    }
    let digest = ovo_verify_core::sha256_prefixed(session_id.as_bytes());
    let hex16 = digest
        .strip_prefix("sha256:")
        .map(|h| &h[..16])
        .unwrap_or("0000000000000000");
    layout
        .home
        .join("state")
        .join("sessions")
        .join(format!("{prefix}-{hex16}.json"))
}

fn legacy_session_path(layout: &OvoLayout, session_id: &str) -> PathBuf {
    let safe: String = session_id
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
        .collect();
    layout.home.join("state").join("sessions").join(format!("{safe}.json"))
}

fn read_verified_session_file(layout: &OvoLayout, session_id: &str) -> Option<Value> {
    for candidate in [session_path(layout, session_id), legacy_session_path(layout, session_id)] {
        if let Ok(raw) = fs::read_to_string(&candidate) {
            if let Ok(val) = serde_json::from_str::<Value>(&raw) {
                let file_sid = val
                    .get("session")
                    .and_then(|s| s.get("session_id"))
                    .and_then(Value::as_str);
                if file_sid == Some(session_id) {
                    return Some(val);
                }
            }
        }
    }
    None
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

struct CachedLibrary {
    corpus_key: String,
    corpus_stamp: (u64, u128),
    overlay_key: String,
    overlay_stamp: (u64, u128),
    lib: Arc<ExperienceLibrary>,
}

static LIBRARY_CACHE: OnceLock<Mutex<Option<CachedLibrary>>> = OnceLock::new();

fn file_stamp(path: &Path) -> (u64, u128) {
    match fs::metadata(path) {
        Ok(m) => {
            let nanos = m
                .modified()
                .ok()
                .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
                .map(|d| d.as_nanos())
                .unwrap_or(0);
            (m.len(), nanos)
        }
        Err(_) => (0, 0),
    }
}

pub fn invalidate_library_cache() {
    if let Some(lock) = LIBRARY_CACHE.get() {
        if let Ok(mut guard) = lock.lock() {
            *guard = None;
        }
    }
}

pub fn load_library(layout: &OvoLayout, corpus_override: Option<&Path>) -> Result<Arc<ExperienceLibrary>, String> {
    let corpus_key = corpus_override
        .map(|p| p.display().to_string())
        .unwrap_or_else(|| "<embedded>".to_string());
    let corpus_stamp = corpus_override.map(file_stamp).unwrap_or((0, 0));
    let overlay = user_overlay_path(layout);
    let overlay_key = overlay.display().to_string();
    let overlay_stamp = file_stamp(&overlay);

    let cache = LIBRARY_CACHE.get_or_init(|| Mutex::new(None));
    if let Ok(guard) = cache.lock() {
        if let Some(cached) = guard.as_ref() {
            if cached.corpus_key == corpus_key
                && cached.corpus_stamp == corpus_stamp
                && cached.overlay_key == overlay_key
                && cached.overlay_stamp == overlay_stamp
            {
                return Ok(Arc::clone(&cached.lib));
            }
        }
    }

    let mut lib = if let Some(p) = corpus_override {
        ExperienceLibrary::load_json_file(p)?
    } else {
        let doc: Value = serde_json::from_str(EMBEDDED_CORPUS)
            .map_err(|e| format!("parse embedded corpus: {e}"))?;
        let mut l = ExperienceLibrary::from_json_value(&doc)?;
        // Merge curated symptom-rich Adovo organic growth seeds WITHOUT creating duplicate slug entries
        // (enriches existing `growovo:invite-scarcity` in place under canonical `adovo` domain).
        for c in ovo_adovo::default_experience_library().active_cards() {
            l.merge_seed_dedup(c.clone());
        }
        l
    };
    let _ = lib.apply_jsonl_overlay(&overlay)?;
    let arc_lib = Arc::new(lib);
    if let Ok(mut guard) = cache.lock() {
        *guard = Some(CachedLibrary {
            corpus_key,
            corpus_stamp,
            overlay_key,
            overlay_stamp,
            lib: Arc::clone(&arc_lib),
        });
    }
    Ok(arc_lib)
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
            invalidate_library_cache();
            println!("{}", serde_json::to_string_pretty(&json!({"status":"ADDED","id":doc["id"]})).unwrap());
            Ok(0)
        }
        "ingest" => {
            let raw_note = if let Some(n) = arg_value(args, "--note") {
                n
            } else if let Some(fp) = arg_value(args, "--file") {
                fs::read_to_string(&fp).map_err(|e| format!("read {fp}: {e}"))?
            } else {
                args.get(1)
                    .filter(|s| !s.starts_with('-'))
                    .cloned()
                    .ok_or("usage: ovo experience ingest <RAW_NOTE_TEXT> | --note <TEXT> | --file <PATH> [--product P] [--source REF]")?
            };
            let prod = arg_value(args, "--product");
            let src = arg_value(args, "--source");
            let (card, persisted) = ovo_engine::ingest_natural_language_experience(
                &raw_note,
                prod.as_deref(),
                src.as_deref(),
            )?;
            append_jsonl(&user_overlay_path(layout), &persisted)?;
            #[cfg(unix)]
            {
                if let Ok(store) = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db")) {
                    let now = ovo_engine::utc_now_iso8601();
                    let _ = store.upsert_experience_overlay(&card.id, &card.product, false, &persisted, &now);
                }
            }
            invalidate_library_cache();
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "status": "INGESTED",
                    "id": card.id,
                    "product": card.product,
                    "card": persisted,
                }))
                .unwrap()
            );
            Ok(0)
        }
        "embed-info" => {
            println!(
                "{}",
                serde_json::to_string_pretty(&ovo_engine::embedding_diagnostics()).unwrap()
            );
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
        mode: doc.get("mode").and_then(Value::as_str).map(str::to_string),
        remove_nodes: str_vec(doc.get("remove_nodes")),
        base_plan_version: doc.get("base_plan_version").and_then(Value::as_u64),
    }
}

pub fn session_open_impl(
    layout: &OvoLayout,
    id: &str,
    query: &str,
    expanded_queries: &[String],
    facts: Option<&Value>,
    caps: BTreeMap<String, u64>,
    forbid: BTreeSet<String>,
    scoped_exclusions: Vec<(BTreeMap<String, String>, String)>,
    explicit_exclusions: &[String],
    exclusions_authoritative: bool,
    reset: bool,
    corpus: Option<&Path>,
) -> Result<Value, String> {
    let lib = load_library(layout, corpus)?;
    let retrieved = lib.retrieve_with_authoritative_context_and_facts(
        query,
        expanded_queries,
        explicit_exclusions,
        exclusions_authoritative,
        None,
        facts,
        6,
    );
    let path = session_path(layout, id);
    let now = ovo_engine::utc_now_iso8601();

    #[cfg(unix)]
    let (event_kind, lineage, stored) = {
        let store = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db"))?;
        store.transaction(|tx| {
            let existing = if reset {
                None
            } else {
                match tx.get_session_json(id)? {
                    Some(v) => Some(v),
                    None => read_verified_session_file(layout, id),
                }
            };
            let (ev, session, stored_doc) = if let Some(saved) = existing {
                let mut session = DecisionSession::from_persisted_json(&saved)?;
                session.resume_merge(
                    facts,
                    caps,
                    forbid,
                    scoped_exclusions,
                    &retrieved,
                    Some(&lib),
                );
                let doc = session.to_persisted_json(Some(&retrieved.to_json()));
                ("reopen", session, doc)
            } else {
                let eff_facts = facts.cloned().unwrap_or_else(|| json!({"query": query}));
                let mut session = DecisionSession::open(id, &eff_facts, caps, forbid, &retrieved);
                session.add_scoped_exclusions(scoped_exclusions);
                let doc = session.to_persisted_json(Some(&retrieved.to_json()));
                ("open", session, doc)
            };
            tx.put_session_json(id, session.plan_version, session.fact_version, &stored_doc, &now)?;
            atomic_write(&path, serde_json::to_string_pretty(&stored_doc).unwrap().as_bytes())?;
            Ok((ev, session.lineage_json(), stored_doc))
        })?
    };

    #[cfg(not(unix))]
    let (event_kind, lineage, stored) = {
        let existing = if reset { None } else { read_verified_session_file(layout, id) };
        let (ev, session, stored_doc) = if let Some(saved) = existing {
            let mut session = DecisionSession::from_persisted_json(&saved)?;
            session.resume_merge(facts, caps, forbid, scoped_exclusions, &retrieved, Some(&lib));
            let doc = session.to_persisted_json(Some(&retrieved.to_json()));
            ("reopen", session, doc)
        } else {
            let eff_facts = facts.cloned().unwrap_or_else(|| json!({"query": query}));
            let mut session = DecisionSession::open(id, &eff_facts, caps, forbid, &retrieved);
            session.add_scoped_exclusions(scoped_exclusions);
            let doc = session.to_persisted_json(Some(&retrieved.to_json()));
            ("open", session, doc)
        };
        let _ = now;
        atomic_write(&path, serde_json::to_string_pretty(&stored_doc).unwrap().as_bytes())?;
        (ev, session.lineage_json(), stored_doc)
    };

    append_jsonl(
        &lineage_log_path(layout),
        &json!({"event": event_kind, "session": lineage}),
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
    let lib = load_library(layout, corpus)?;
    let proposal = parse_proposal(prop_doc);
    let path = session_path(layout, id);
    let now = ovo_engine::utc_now_iso8601();

    #[cfg(unix)]
    let (ok, lineage) = {
        let store = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db"))?;
        store.transaction(|tx| {
            let saved = match tx.get_session_json(id)? {
                Some(v) => v,
                None => read_verified_session_file(layout, id)
                    .ok_or_else(|| format!("session not found: {id}"))?,
            };
            let mut session = DecisionSession::from_persisted_json(&saved)?;
            let res = if commit {
                session.commit_with_library(&proposal, Some(&lib)).map(|_| ())
            } else {
                session.check_proposal_with_library(&proposal, Some(&lib))
            };
            let lin = session.lineage_json();
            if (commit && res.is_ok()) || !commit {
                let next_saved = session.to_persisted_json(saved.get("retrieved"));
                tx.put_session_json(id, session.plan_version, session.fact_version, &next_saved, &now)?;
                atomic_write(&path, serde_json::to_string_pretty(&next_saved).unwrap().as_bytes())?;
            }
            Ok((res.is_ok(), lin))
        })?
    };

    #[cfg(not(unix))]
    let (ok, lineage) = {
        let saved = read_verified_session_file(layout, id)
            .ok_or_else(|| format!("session not found: {id}"))?;
        let mut session = DecisionSession::from_persisted_json(&saved)?;
        let res = if commit {
            session.commit_with_library(&proposal, Some(&lib)).map(|_| ())
        } else {
            session.check_proposal_with_library(&proposal, Some(&lib))
        };
        let lin = session.lineage_json();
        let _ = now;
        if (commit && res.is_ok()) || !commit {
            let next_saved = session.to_persisted_json(saved.get("retrieved"));
            atomic_write(&path, serde_json::to_string_pretty(&next_saved).unwrap().as_bytes())?;
        }
        (res.is_ok(), lin)
    };

    let kind = if commit { "commit" } else { "check" };
    append_jsonl(
        &lineage_log_path(layout),
        &json!({"event": kind, "ok": ok, "session": lineage}),
    )?;
    Ok((ok, lineage))
}

pub fn session_observe_impl(
    layout: &OvoLayout,
    id: &str,
    new_facts: &Value,
    updated_caps: BTreeMap<String, u64>,
    added_forbids: BTreeSet<String>,
    removed_forbids: BTreeSet<String>,
    scoped_exclusions: Vec<(BTreeMap<String, String>, String)>,
    manual_invalidated: Vec<String>,
    pause_scopes: Vec<BTreeMap<String, String>>,
    resume_scopes: Vec<BTreeMap<String, String>>,
    clear_invalidated_nodes: Vec<String>,
    note: &str,
) -> Result<Value, String> {
    let lib = load_library(layout, None)?;
    let path = session_path(layout, id);
    let now = ovo_engine::utc_now_iso8601();

    #[cfg(unix)]
    let lineage = {
        let store = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db"))?;
        store.transaction(|tx| {
            let saved = match tx.get_session_json(id)? {
                Some(v) => v,
                None => read_verified_session_file(layout, id)
                    .ok_or_else(|| format!("session not found: {id}"))?,
            };
            let mut session = DecisionSession::from_persisted_json(&saved)?;
            session.add_scoped_exclusions(scoped_exclusions);
            session.apply_scope_controls(pause_scopes, resume_scopes, clear_invalidated_nodes);
            session.observe_with_updates_and_library(
                new_facts,
                updated_caps,
                added_forbids,
                removed_forbids,
                manual_invalidated,
                note,
                Some(&lib),
            );
            let lin = session.lineage_json();
            let next_saved = session.to_persisted_json(saved.get("retrieved"));
            tx.put_session_json(id, session.plan_version, session.fact_version, &next_saved, &now)?;
            atomic_write(&path, serde_json::to_string_pretty(&next_saved).unwrap().as_bytes())?;
            Ok(lin)
        })?
    };

    #[cfg(not(unix))]
    let lineage = {
        let saved = read_verified_session_file(layout, id)
            .ok_or_else(|| format!("session not found: {id}"))?;
        let mut session = DecisionSession::from_persisted_json(&saved)?;
        session.add_scoped_exclusions(scoped_exclusions);
        session.apply_scope_controls(pause_scopes, resume_scopes, clear_invalidated_nodes);
        session.observe_with_updates_and_library(
            new_facts,
            updated_caps,
            added_forbids,
            removed_forbids,
            manual_invalidated,
            note,
            Some(&lib),
        );
        let lin = session.lineage_json();
        let next_saved = session.to_persisted_json(saved.get("retrieved"));
        let _ = now;
        atomic_write(&path, serde_json::to_string_pretty(&next_saved).unwrap().as_bytes())?;
        lin
    };

    append_jsonl(
        &lineage_log_path(layout),
        &json!({"event": "observe", "session": lineage}),
    )?;
    Ok(lineage)
}

pub fn cmd_session(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    let sub = args.first().map(String::as_str).unwrap_or("");
    let id = arg_value(args, "--id").ok_or("session commands require --id <SESSION_ID>")?;
    let _ = &session_path;
    match sub {
        "open" => {
            let query = arg_value(args, "--query").ok_or("session open requires --query <TEXT>")?;
            let expanded = arg_values(args, "--expand");
            let facts_opt = match arg_value(args, "--facts") {
                Some(p) => Some(read_json_file(&p)?),
                None => None,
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
            let reset = args.iter().any(|a| a == "--reset");
            let corpus = arg_value(args, "--corpus").map(PathBuf::from);
            let stored = session_open_impl(
                layout,
                &id,
                &query,
                &expanded,
                facts_opt.as_ref(),
                caps,
                forbid,
                vec![],
                &exclusions,
                false,
                reset,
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
                vec![],
                invalidated,
                vec![],
                vec![],
                vec![],
                &note,
            )?;
            println!("{}", serde_json::to_string_pretty(&lineage).unwrap());
            Ok(0)
        }
        "lineage" => {
            #[cfg(unix)]
            let saved = {
                let store = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db"))?;
                match store.get_session_json(&id)? {
                    Some(v) => v,
                    None => read_verified_session_file(layout, &id)
                        .ok_or_else(|| format!("session not found: {id}"))?,
                }
            };
            #[cfg(not(unix))]
            let saved = read_verified_session_file(layout, &id)
                .ok_or_else(|| format!("session not found: {id}"))?;
            println!("{}", serde_json::to_string_pretty(&saved.get("session").cloned().unwrap_or(saved)).unwrap());
            Ok(0)
        }
        "execute" => {
            let inputs = match arg_value(args, "--inputs") {
                Some(p) => read_json_file(&p)?,
                None => json!({}),
            };
            let completions = match arg_value(args, "--completions") {
                Some(p) => read_json_file(&p)?,
                None => json!({}),
            };
            let auth = match arg_value(args, "--auth") {
                Some(p) => read_json_file(&p)?,
                None => json!({}),
            };
            let metrics = match arg_value(args, "--metrics") {
                Some(p) => read_json_file(&p)?,
                None => json!({}),
            };
            let res = crate::executor::execute_committed_session(
                layout,
                &id,
                &inputs,
                &completions,
                &auth,
                &metrics,
            )?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["ok"] == true { 0 } else { 1 })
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

pub fn cmd_adovo(layout: &OvoLayout, raw_args: &[String]) -> Result<u8, String> {
    let norm = match crate::grammar::preprocess_product_args("adovo", "ovo adovo", raw_args) {
        crate::grammar::PreprocessOutcome::HandledHelp(h) => {
            print!("{h}");
            return Ok(0);
        }
        crate::grammar::PreprocessOutcome::Normalized(v) => v,
    };
    let args = norm.as_slice();
    let sub = args.first().map(String::as_str).unwrap_or("");
    if sub.starts_with("python-") {
        return crate::python_bridge::dispatch(layout, args);
    }
    if sub == "search" || sub == "strategy-search" {
        if args.iter().skip(1).any(|a| a == "--help" || a == "-h") {
            println!("usage: ovo adovo search <QUERY> [--expand <Q>]... [--exclude <ID>]... [--product <P>] [--limit N]");
            return Ok(0);
        }
        let query = arg_value(args, "--query")
            .or_else(|| args.get(1).filter(|s| !s.starts_with('-')).cloned())
            .ok_or("adovo search requires <QUERY> or --query <QUERY>")?;
        let limit = arg_value(args, "--limit")
            .and_then(|s| s.parse::<usize>().ok())
            .unwrap_or(6);
        let expanded = arg_values(args, "--expand");
        let exclusions = arg_values(args, "--exclude");
        let product = arg_value(args, "--product");
        let corpus = arg_value(args, "--corpus").map(PathBuf::from);
        let lib = load_library(layout, corpus.as_deref())?;
        let res = lib.retrieve_with_context(&query, &expanded, &exclusions, product.as_deref(), limit);
        println!("{}", serde_json::to_string_pretty(&res.to_json()).unwrap());
        return Ok(0);
    }
    if sub == "check-content" {
        let path = arg_value(args, "--input").ok_or("usage: ovo adovo check-content --input <JSON>")?;
        let d = read_json_file(&path)?;
        let res = ovo_adovo::check_content_and_quota(
            d.get("channel").and_then(Value::as_str).unwrap_or("x"),
            d.get("action").and_then(Value::as_str).unwrap_or("publish"),
            d.get("text").and_then(Value::as_str).unwrap_or(""),
            d.get("their_text").and_then(Value::as_str).unwrap_or(""),
            d.get("used_today").and_then(Value::as_u64).unwrap_or(0),
            d.get("daily_limit").and_then(Value::as_u64),
        );
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["allowed"] == true { 0 } else { 1 });
    }
    if sub == "preflight" {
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
        return Ok(0);
    }
    if sub == "agent-dist" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        println!("{}", serde_json::to_string_pretty(&ovo_adovo::audit_agent_distribution(&d)).unwrap());
        return Ok(0);
    }
    if sub == "funnel" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let steps = d.get("steps").and_then(Value::as_array).cloned().unwrap_or_default();
        let res = ovo_adovo::diagnose_funnel_conversion(&steps);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "activation" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let events = d.get("events").and_then(Value::as_array).cloned().unwrap_or_default();
        println!("{}", serde_json::to_string_pretty(&ovo_adovo::evaluate_activation_onboarding(&events)).unwrap());
        return Ok(0);
    }
    if sub == "winback" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let contacts = d.get("contacts").and_then(Value::as_array).cloned().unwrap_or_default();
        let sup: Vec<String> = d
            .get("suppressed")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        println!("{}", serde_json::to_string_pretty(&ovo_adovo::plan_retention_winback(&contacts, &sup)).unwrap());
        return Ok(0);
    }
    if sub == "cycle-check" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let waves = d.get("waves").and_then(Value::as_u64).unwrap_or(1) as usize;
        let acts = d.get("planned_actions").and_then(Value::as_u64).unwrap_or(0) as usize;
        let feas = d.get("feasibility_status").and_then(Value::as_str).unwrap_or("UNKNOWN");
        let appr = d.get("owner_approved").and_then(Value::as_bool).unwrap_or(false);
        let res = ovo_adovo::check_managed_growth_cycle(waves, acts, feas, appr);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "quota-check" {
        let policy = read_json_file(&arg_value(args, "--policy").ok_or("usage: ovo adovo quota-check --policy <account-quotas.json> --platform <P> --account <A> --action <publish|collect> [--used N] [--requested N]")?)?;
        let plat = arg_value(args, "--platform").unwrap_or_else(|| "x".into());
        let acct = arg_value(args, "--account").unwrap_or_default();
        let act = arg_value(args, "--action").unwrap_or_else(|| "publish".into());
        let used = arg_value(args, "--used").and_then(|s| s.parse::<u64>().ok()).unwrap_or(0);
        let req = arg_value(args, "--requested").and_then(|s| s.parse::<u64>().ok()).unwrap_or(1);
        let res = ovo_adovo::evaluate_account_quota_policy(&policy, &plat, &acct, &act, used, req);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["allowed"] == true { 0 } else { 1 });
    }
    if sub == "cycle-feasibility" {
        let policy = read_json_file(&arg_value(args, "--policy").ok_or("usage: ovo adovo cycle-feasibility --policy <account-quotas.json> --input <CYCLE_JSON>")?)?;
        let cyc = read_json_file(&arg_value(args, "--input").ok_or("requires --input <CYCLE_JSON>")?)?;
        let res = ovo_adovo::evaluate_cycle_feasibility(&policy, &cyc);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["approve_allowed"] == true { 0 } else { 1 });
    }
    if sub == "cycle-postmortem" {
        let cyc = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo adovo cycle-postmortem --input <CYCLE_JSON>")?)?;
        let res = ovo_adovo::build_cycle_postmortem(&cyc);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(0);
    }
    if sub == "adapt" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let draft = d.get("draft").and_then(Value::as_str).unwrap_or("");
        let plats: Vec<String> = d
            .get("platforms")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        println!("{}", serde_json::to_string_pretty(&ovo_adovo::adapt_multi_platform(draft, &plats)).unwrap());
        return Ok(0);
    }
    if sub == "landing-gate" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let bps = d.get("max_price_drift_bps").and_then(Value::as_i64).unwrap_or(500) as i128;
        let copy = d.get("copy_text").and_then(Value::as_str).unwrap_or("");
        let allowed: Vec<String> = d
            .get("allowed_domains")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        let res = ovo_adovo::check_landing_page_compliance(&d["pdp"], &d["ad_claims"], copy, &allowed, bps);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "check-copy" {
        let input = arg_value(args, "--input").ok_or("usage: ovo adovo check-copy --input <FILE>")?;
        let text = fs::read_to_string(&input).map_err(|e| format!("read {input}: {e}"))?;
        let res = ovo_adovo::check_marketing_copy_hygiene(&text);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "check-urls" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let sv = |k: &str| -> Vec<String> {
            d.get(k)
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default()
        };
        let draft = d.get("draft_text").or_else(|| d.get("copy_text")).and_then(Value::as_str).unwrap_or("");
        let res = ovo_adovo::check_marketing_url_whitelist(&sv("source_urls"), draft, &sv("allowed_domains"));
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "retainer-plan" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let backlog = d.get("backlog").and_then(Value::as_array).cloned().unwrap_or_default();
        let slots = d.get("slots_per_week").and_then(Value::as_u64).unwrap_or(2) as usize;
        let pubd: Vec<String> = d
            .get("already_published")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        println!("{}", serde_json::to_string_pretty(&ovo_adovo::plan_content_retainer_cycle(&backlog, slots, &pubd)).unwrap());
        return Ok(0);
    }
    if sub == "audit-stream" {
        let path = arg_value(args, "--input").ok_or("usage: ovo adovo audit-stream --input <NDJSON>")?;
        let (_state, summary) = ovo_adovo::audit_ndjson_file(Path::new(&path))?;
        println!("{}", serde_json::to_string_pretty(&summary).unwrap());
        return Ok(if summary["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "project-angles" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let res = ovo_adovo::project_askovo_angles(&d);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "pdp-gate" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let bps = d.get("max_price_drift_bps").and_then(Value::as_i64).unwrap_or(500) as i128;
        let res = ovo_adovo::check_pdp_gate(&d["pdp"], &d["ad_claims"], bps);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "check-dna" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let arr = d.get("creatives").and_then(Value::as_array).cloned().unwrap_or_default();
        let thr = d.get("max_similarity").and_then(Value::as_f64).unwrap_or(0.65);
        let res = ovo_adovo::check_creative_dna_diversity(&arr, thr);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "geo-holdout" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let cells = d.get("cells").and_then(Value::as_array).cloned().unwrap_or_default();
        let ccy = d.get("currency").and_then(Value::as_str).unwrap_or("");
        let res = ovo_adovo::evaluate_geo_holdout(&cells, ccy);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["verdict"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "export-proof" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
        let tid_owned = arg_value(args, "--task-id")
            .or_else(|| d.get("task_id").and_then(Value::as_str).map(str::to_string))
            .unwrap_or_else(|| "adovo-task".into());
        let checks = d.get("checks").and_then(Value::as_array).cloned().unwrap_or_default();
        let audit_payload = d.get("audit").unwrap_or(&d);
        let res = if let Some(out_dir) = arg_value(args, "--out-dir") {
            ovo_adovo::export_proof_bundle_dir(Path::new(&out_dir), &tid_owned, audit_payload, &checks)?
        } else {
            ovo_adovo::export_proof_pack(&tid_owned, audit_payload, &checks)
        };
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(0);
    }
    if sub == "run-audit" {
        if args.iter().skip(1).any(|a| a == "--help" || a == "-h") {
            println!("usage: ovo adovo run-audit --input <CAMPAIGNS_OR_DIAGNOSTIC_JSON>");
            return Ok(0);
        }
        let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo adovo run-audit --input <JSON>")?)?;
        let res = ovo_adovo::run_readonly_audit(&d);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "fx-consolidate" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo adovo fx-consolidate --input <JSON>")?)?;
        let res = ovo_adovo::consolidate_fx_explicit(&d);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "rebalance" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo adovo rebalance --input <PLAN_JSON> [--trust-store <TS_JSON>]")?)?;
        let default_ts = crate::paths::OvoLayout::resolve().home.join("trust-store.json");
        let ts_opt = arg_value(args, "--trust-store")
            .or_else(|| default_ts.is_file().then(|| default_ts.display().to_string()))
            .and_then(|p| read_json_file(&p).ok())
            .and_then(|v| ovo_engine::TrustStore::from_json(&v).ok());
        let res = ovo_adovo::execute_controlled_rebalance(&d, ts_opt.as_ref(), &ovo_engine::utc_now_iso8601());
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "AUTHORIZED_READY" { 0 } else { 1 });
    }
    if sub == "serve" {
        let port = arg_value(args, "--port").and_then(|s| s.parse::<u16>().ok()).unwrap_or(8787);
        let ws = arg_value(args, "--workspace")
            .map(PathBuf::from)
            .unwrap_or_else(|| std::env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
        let once = args.iter().any(|a| a == "--once");
        let res = ovo_adovo::serve_local_console(port, &ws, once)?;
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(0);
    }
    if sub != "diagnose" {
        return Err("usage: ovo adovo <diagnose|run-audit|audit-stream|project-angles|pdp-gate|check-dna|geo-holdout|fx-consolidate|rebalance|serve|search|strategy-search|quota-check|cycle-feasibility|cycle-postmortem|preflight|check-content|agent-dist|funnel|activation|winback|cycle-check|adapt|landing-gate|check-copy|check-urls|retainer-plan|export-proof> ...".into());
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

pub fn cmd_verovo(raw_args: &[String]) -> Result<u8, String> {
    let norm = match crate::grammar::preprocess_product_args("verovo", "ovo verovo", raw_args) {
        crate::grammar::PreprocessOutcome::HandledHelp(h) => {
            print!("{h}");
            return Ok(0);
        }
        crate::grammar::PreprocessOutcome::Normalized(v) => v,
    };
    let args = norm.as_slice();
    let sub = args.first().map(String::as_str).unwrap_or("");
    if sub.starts_with("python-") {
        return crate::python_bridge::dispatch(&crate::paths::OvoLayout::resolve(), args);
    }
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
    if sub == "close-join" {
        let usage = arg_value(args, "--usage")
            .ok_or("usage: ovo verovo close-join --usage <NDJSON> --billing <NDJSON> [--refunds <NDJSON>] [--out <JSON>]")?;
        let billing = arg_value(args, "--billing")
            .ok_or("usage: ovo verovo close-join --usage <NDJSON> --billing <NDJSON> [--refunds <NDJSON>] [--out <JSON>]")?;
        let refunds = arg_value(args, "--refunds");
        let res = ovo_verovo::reconcile_join_ndjson_files(
            Path::new(&usage),
            Path::new(&billing),
            refunds.as_deref().map(Path::new),
        )?;
        let serialized = serde_json::to_string_pretty(&res).unwrap();
        if let Some(out_path) = arg_value(args, "--out") {
            atomic_write(Path::new(&out_path), serialized.as_bytes())?;
        }
        println!("{serialized}");
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "run-close" {
        if args.iter().skip(1).any(|a| a == "--help" || a == "-h") {
            println!("usage: ovo verovo run-close --input <LEDGER_JSON>");
            return Ok(0);
        }
        let path = arg_value(args, "--input").ok_or("usage: ovo verovo run-close --input <JSON>")?;
        let d = read_json_file(&path)?;
        let res = ovo_verovo::run_close_summary(&d);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "cpao" {
        let ms = read_json_file(&arg_value(args, "--media-spend").ok_or("usage: ovo verovo cpao --media-spend <JSON> --execution-usage <JSON> --outcomes <JSON>")?)?;
        let eu = read_json_file(&arg_value(args, "--execution-usage").ok_or("requires --execution-usage <JSON>")?)?;
        let oc = read_json_file(&arg_value(args, "--outcomes").ok_or("requires --outcomes <JSON>")?)?;
        let res = ovo_verovo::compute_full_cost_cpao(&ms, &eu, &oc);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "pool-settle" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo verovo pool-settle --input <JSON>")?)?;
        let settled = ovo_verify_core::pool_settle::settle(&d)?;
        println!("{}", serde_json::to_string_pretty(&settled).unwrap());
        return Ok(0);
    }
    if sub == "route-bench" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo verovo route-bench --input <ROUTES_JSON>")?)?;
        let routes = if let Some(arr) = d.as_array() {
            arr.clone()
        } else {
            d.get("routes").and_then(Value::as_array).cloned().unwrap_or_default()
        };
        let ccy = d.get("currency").and_then(Value::as_str).unwrap_or("");
        let res = ovo_verovo::evaluate_route_bench(&routes, ccy);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "content-audit" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo verovo content-audit --input <EVENTS_JSON>")?)?;
        let events = if let Some(arr) = d.as_array() {
            arr.clone()
        } else {
            d.get("events").and_then(Value::as_array).cloned().unwrap_or_default()
        };
        let res = ovo_verovo::audit_content_value(&events);
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "FAIL" { 1 } else { 0 });
    }
    if sub == "verify-proof" {
        let path = arg_value(args, "--path")
            .or_else(|| arg_value(args, "--input"))
            .or_else(|| args.get(1).filter(|s| !s.starts_with('-')).cloned())
            .ok_or("usage: ovo verovo verify-proof <PROOF_DIR_OR_JSON>")?;
        let res = ovo_verovo::verify_proof_bundle_path(Path::new(&path));
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(if res["status"] == "PASS" { 0 } else { 1 });
    }
    if sub == "verify-delivery" {
        return cmd_verify_delivery(&args[1..]);
    }
    if sub == "export-proof" {
        let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo verovo export-proof --input <JSON> --out-dir <DIR>")?)?;
        let tid = arg_value(args, "--task-id").unwrap_or_else(|| "verovo-close".into());
        let out_dir = arg_value(args, "--out-dir").ok_or("requires --out-dir <DIR>")?;
        let res = ovo_engine::export_product_proof_bundle_dir(Path::new(&out_dir), "verovo", &tid, &d, &[])?;
        println!("{}", serde_json::to_string_pretty(&res).unwrap());
        return Ok(0);
    }
    if matches!(sub, "--help" | "-h") {
        println!("usage: ovo verovo <close|run-close|close-stream|close-csv|close-join|cpao|pool-settle|route-bench|content-audit|verify-proof|verify-delivery|export-proof> ...");
        return Ok(0);
    }
    if sub != "close" {
        return Err("usage: ovo verovo <close|run-close|close-stream|close-csv|close-join|cpao|pool-settle|route-bench|content-audit|verify-proof|verify-delivery|export-proof> ...".into());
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
    cmd_resovo_with_hint(args, None)
}

pub fn cmd_resovo_with_hint(raw_args: &[String], legacy_hint: Option<&str>) -> Result<u8, String> {
    let norm = match crate::grammar::preprocess_product_args("resovo", "ovo resovo", raw_args) {
        crate::grammar::PreprocessOutcome::HandledHelp(h) => {
            print!("{h}");
            return Ok(0);
        }
        crate::grammar::PreprocessOutcome::Normalized(v) => v,
    };
    let args = norm.as_slice();
    if args.first().map(String::as_str).unwrap_or("").starts_with("python-") {
        return crate::python_bridge::dispatch(&crate::paths::OvoLayout::resolve(), args);
    }
    match args.first().map(String::as_str) {
        Some("init")
            if legacy_hint == Some("askovo")
                || args.iter().any(|a| a == "--study-id" || a == "--question" || a == "--mode") =>
        {
            return cmd_resovo_market(args);
        }
        Some("study-init") => {
            let mut fwd = vec!["init".to_string()];
            fwd.extend_from_slice(&args[1..]);
            return cmd_resovo_market(&fwd);
        }
        Some("status") => {
            let dir_s = arg_value(args, "--dir").ok_or("usage: ovo resovo status --dir <DIR>")?;
            let dir = Path::new(&dir_s);
            if dir.join("project.json").is_file() || legacy_hint == Some("folovo") && !dir.join("00-meta/study.json").is_file() {
                println!("{}", serde_json::to_string_pretty(&ovo_resovo::editorial_project_status(dir)?).unwrap());
                return Ok(0);
            }
            if dir.join("00-meta/study.json").is_file() || legacy_hint == Some("askovo") {
                println!("{}", serde_json::to_string_pretty(&ovo_resovo::study_workspace_status(dir)).unwrap());
                return Ok(0);
            }
            let raw = fs::read_to_string(dir.join("kernel-state.json"))
                .map_err(|e| format!("read kernel-state.json: {e}"))?;
            let doc: Value = serde_json::from_str(&raw).map_err(|e| e.to_string())?;
            println!("{}", serde_json::to_string_pretty(&doc).unwrap());
            return Ok(0);
        }
        Some("decompose" | "verify-study" | "chain" | "pricing" | "mvp-behavior" | "churn" | "intel-delta" | "deliver-study" | "add-signal" | "add-source" | "save-chain" | "deliver-formal") => {
            return cmd_resovo_market(args);
        }
        Some("route" | "check-urls" | "export-html" | "export-deck" | "export-pdf" | "export-docx" | "export-pptx" | "review-deck" | "check-hygiene" | "adapt" | "visual-spec" | "asset-manifest" | "retainer-plan" | "compile-pack" | "start" | "add-evidence" | "context" | "approve" | "polish-parity") => {
            return cmd_resovo_publish(args);
        }
        _ => {}
    }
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
        Some("checkpoint-progress") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let cps = d.get("checkpoints").and_then(Value::as_array).cloned().unwrap_or_default();
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::compute_checkpoint_progress(&cps)).unwrap());
            Ok(0)
        }
        Some("release-gate") => {
            if args.iter().skip(1).any(|a| a == "--help" || a == "-h") {
                println!("usage: ovo resovo release-gate --input <JSON> [--trust-store <TRUST_STORE_JSON>]");
                return Ok(0);
            }
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let lvl = d.get("target_level").and_then(Value::as_str).unwrap_or("L1");
            let mut evidence = d.get("evidence").cloned().unwrap_or(Value::Null);
            if evidence.get("trust_store").is_none() {
                let default_ts = crate::paths::OvoLayout::resolve().home.join("trust-store.json");
                let ts_path = arg_value(args, "--trust-store").or_else(|| {
                    if default_ts.is_file() {
                        Some(default_ts.display().to_string())
                    } else {
                        None
                    }
                });
                if let Some(tsp) = ts_path {
                    let ts_doc = read_json_file(&tsp)?;
                    if let Some(obj) = evidence.as_object_mut() {
                        obj.insert("trust_store".to_string(), ts_doc);
                    }
                }
            }
            let res = ovo_resovo::evaluate_release_gate(&evidence, lvl);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["verdict"] == "PASS" { 0 } else { 1 })
        }
        Some("deliver-pack") => {
            if args.iter().skip(1).any(|a| a == "--help" || a == "-h") {
                println!("usage: ovo resovo deliver-pack [--pack-id <ID>] [--title <TITLE>] [--input <CLAIMS_JSON>] [--schema-version 1|2|both] [--out-dir <DIR>]");
                return Ok(0);
            }
            let d = match arg_value(args, "--input") {
                Some(p) => read_json_file(&p)?,
                None => json!({}),
            };
            let pack_id = arg_value(args, "--pack-id")
                .or_else(|| d.get("pack_id").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_else(|| "pack-default".into());
            let title = arg_value(args, "--title")
                .or_else(|| d.get("title").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_else(|| "Research Pack".into());
            let schema_ver = arg_value(args, "--schema-version")
                .or_else(|| d.get("schema_version").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_else(|| "2".into());
            let out_dir = arg_value(args, "--out-dir");
            let claims = if let Some(arr) = d.as_array() {
                arr.clone()
            } else {
                d.get("claims").and_then(Value::as_array).cloned().unwrap_or_default()
            };
            let res = ovo_resovo::deliver_research_pack(
                &pack_id,
                &title,
                &claims,
                &schema_ver,
                out_dir.as_deref().map(Path::new),
            )?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("fact-pack") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let claims = d.get("claims").and_then(Value::as_array).cloned().unwrap_or_default();
            let refs: Vec<String> = d.get("receipt_digests").and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::export_science_fact_pack(&claims, &refs)).unwrap());
            Ok(0)
        }
        Some("handoff") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let sv = |k: &str| -> Vec<String> {
                d.get(k).and_then(Value::as_array)
                    .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                    .unwrap_or_default()
            };
            let sid = d.get("session_id").and_then(Value::as_str).unwrap_or("s0");
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::build_session_handoff(sid, &sv("open_hypotheses"), &sv("invalidated_nodes"), &sv("blockers"))).unwrap());
            Ok(0)
        }
        Some("economics") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let runs = d.get("runs").and_then(Value::as_array).cloned().unwrap_or_default();
            let res = ovo_resovo::compute_research_economics(&runs);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("register-failure") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let existing = d.get("existing").and_then(Value::as_array).cloned().unwrap_or_default();
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::register_failure_boundary(&existing, &d["entry"])).unwrap());
            Ok(0)
        }
        Some("init") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo init --dir <DIR> [--project-id <ID>] [--title <T>]")?;
            let pid = arg_value(args, "--project-id").unwrap_or_else(|| "resovo-proj".into());
            let title = arg_value(args, "--title").unwrap_or_else(|| "Research Project".into());
            let res = ovo_resovo::init_research_workspace(Path::new(&dir), &pid, &title)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("upsert-claim") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo upsert-claim --dir <DIR> --id <ID> --statement <S> [--kind <K>] [--depends-on <A,B>] [--sign]")?;
            let cid = arg_value(args, "--id").ok_or("requires --id <CLAIM_ID>")?;
            let stmt = arg_value(args, "--statement").ok_or("requires --statement <TEXT>")?;
            let kind = arg_value(args, "--kind").unwrap_or_else(|| "Theorem".into());
            let deps: Vec<String> = arg_value(args, "--depends-on")
                .map(|s| s.split(',').map(str::trim).filter(|x| !x.is_empty()).map(str::to_string).collect())
                .unwrap_or_default();
            let sign = args.iter().any(|a| a == "--sign");
            let res = ovo_resovo::upsert_research_claim(Path::new(&dir), &cid, &kind, &stmt, &deps, sign)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("episode-budget") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo episode-budget --dir <DIR> --episode-id <ID> --max-tokens <N> --max-ms <N> --used-tokens <N> --used-ms <N>")?;
            let eid = arg_value(args, "--episode-id").unwrap_or_else(|| "ep-1".into());
            let u64_arg = |f: &str, def: u64| arg_value(args, f).and_then(|s| s.parse::<u64>().ok()).unwrap_or(def);
            let res = ovo_resovo::enforce_episode_budget(
                Path::new(&dir),
                &eid,
                u64_arg("--max-tokens", 100_000),
                u64_arg("--max-ms", 60_000),
                u64_arg("--used-tokens", 0),
                u64_arg("--used-ms", 0),
            )?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "WITHIN_BUDGET" { 0 } else { 1 })
        }
        Some("save-checkpoint") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo save-checkpoint --dir <DIR> --tag <TAG>")?;
            let tag = arg_value(args, "--tag").unwrap_or_else(|| "cp-latest".into());
            let res = ovo_resovo::save_research_checkpoint(Path::new(&dir), &tag)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("export-proof") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo resovo export-proof --input <JSON> --out-dir <DIR>")?)?;
            let tid = arg_value(args, "--task-id").unwrap_or_else(|| "resovo-pack".into());
            let out_dir = arg_value(args, "--out-dir").ok_or("requires --out-dir <DIR>")?;
            let res = ovo_engine::export_product_proof_bundle_dir(Path::new(&out_dir), "resovo", &tid, &d, &[])?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("--help") | Some("-h") => {
            println!("usage: ovo resovo <init|study-init|upsert-claim|episode-budget|save-checkpoint|propagate|diff-checkpoints|checkpoint-progress|release-gate|fact-pack|deliver-pack|handoff|economics|register-failure|decompose|verify-study|deliver-study|chain|pricing|mvp-behavior|churn|intel-delta|add-signal|add-source|save-chain|deliver-formal|start|add-evidence|context|approve|status|polish-parity|route|compile-pack|check-urls|check-hygiene|export-html|export-deck|export-pdf|export-docx|export-pptx|review-deck|visual-spec|asset-manifest|export-proof> ...");
            Ok(0)
        }
        _ => Err("usage: ovo resovo <init|study-init|upsert-claim|episode-budget|save-checkpoint|propagate|diff-checkpoints|checkpoint-progress|release-gate|fact-pack|deliver-pack|handoff|economics|register-failure|decompose|verify-study|deliver-study|chain|pricing|mvp-behavior|churn|intel-delta|add-signal|add-source|save-chain|deliver-formal|start|add-evidence|context|approve|status|polish-parity|route|compile-pack|check-urls|check-hygiene|export-html|export-deck|export-pdf|export-docx|export-pptx|review-deck|visual-spec|asset-manifest|export-proof> ...".into()),
    }
}

pub fn cmd_vidovo(raw_args: &[String]) -> Result<u8, String> {
    let norm = match crate::grammar::preprocess_product_args("vidovo", "ovo vidovo", raw_args) {
        crate::grammar::PreprocessOutcome::HandledHelp(h) => {
            print!("{h}");
            return Ok(0);
        }
        crate::grammar::PreprocessOutcome::Normalized(v) => v,
    };
    let args = norm.as_slice();
    match args.first().map(String::as_str) {
        Some("mcp") => crate::mcp::run_mcp_stdio_for_product(Some("vidovo")),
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
        Some("probe-mp4") => {
            let inp = arg_value(args, "--input").ok_or("usage: ovo vidovo probe-mp4 --input <MP4>")?;
            let res = ovo_vidovo::probe_mp4_file(Path::new(&inp))?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("generate-test-mp4") => {
            let out = arg_value(args, "--out").ok_or("usage: ovo vidovo generate-test-mp4 --out <MP4> [--width W] [--height H] [--fps F] [--duration SEC]")?;
            let w = arg_value(args, "--width").and_then(|s| s.parse::<usize>().ok()).unwrap_or(1920);
            let h = arg_value(args, "--height").and_then(|s| s.parse::<usize>().ok()).unwrap_or(960);
            let fps = arg_value(args, "--fps").and_then(|s| s.parse::<usize>().ok()).unwrap_or(30);
            let dur = arg_value(args, "--duration").and_then(|s| s.parse::<f64>().ok()).unwrap_or(2.0);
            let res = ovo_vidovo::generate_synthetic_equirect_mp4(Path::new(&out), w, h, fps, dur)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("render-mp4") => {
            let inp = arg_value(args, "--input").ok_or("usage: ovo vidovo render-mp4 --input <SRC_360_MP4> --out <OUT_1080P_MP4> [--keyframes <JSON>] [--width 1920] [--height 1080]")?;
            let out = arg_value(args, "--out").ok_or("render-mp4 requires --out <MP4>")?;
            let out_w = arg_value(args, "--width").and_then(|s| s.parse::<usize>().ok()).unwrap_or(1920);
            let out_h = arg_value(args, "--height").and_then(|s| s.parse::<usize>().ok()).unwrap_or(1080);
            let kfs: Vec<ovo_vidovo::CameraKeyframe> = if let Some(kf_path) = arg_value(args, "--keyframes") {
                let d = read_json_file(&kf_path)?;
                d.get("keyframes")
                    .or(Some(&d))
                    .and_then(Value::as_array)
                    .map(|arr| {
                        arr.iter()
                            .map(|k| ovo_vidovo::CameraKeyframe {
                                time_ms: k.get("time_ms").and_then(Value::as_u64).unwrap_or(0),
                                pose: ovo_vidovo::CameraPose {
                                    yaw_deg: k.get("yaw_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                    pitch_deg: k.get("pitch_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                    roll_deg: k.get("roll_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                    hfov_deg: k.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
                                },
                            })
                            .collect()
                    })
                    .unwrap_or_default()
            } else {
                let f_arg = |flag: &str, def: f64| -> f64 {
                    arg_value(args, flag).and_then(|s| s.parse::<f64>().ok()).unwrap_or(def)
                };
                vec![ovo_vidovo::CameraKeyframe {
                    time_ms: 0,
                    pose: ovo_vidovo::CameraPose {
                        yaw_deg: f_arg("--yaw", 0.0),
                        pitch_deg: f_arg("--pitch", 0.0),
                        roll_deg: f_arg("--roll", 0.0),
                        hfov_deg: f_arg("--hfov", 90.0),
                    },
                }]
            };
            let res = ovo_vidovo::transcode_reproject_mp4(Path::new(&inp), Path::new(&out), out_w, out_h, &kfs)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("export-nle") => {
            let inp = arg_value(args, "--input").ok_or("usage: ovo vidovo export-nle --input <PLAN_JSON> --format <fcpxml|premiere|capcut> [--out <FILE>]")?;
            let fmt = arg_value(args, "--format").unwrap_or_else(|| "fcpxml".into());
            let d = read_json_file(&inp)?;
            let proj_name = d.get("project_name").and_then(Value::as_str).unwrap_or("VidovoTimeline");
            let media_src = d.get("media_src").and_then(Value::as_str).unwrap_or("/media/source360.mp4");
            let fps = d.get("fps").and_then(Value::as_u64).unwrap_or(30) as u32;
            let out_w = d.get("width").and_then(Value::as_u64).unwrap_or(1920) as usize;
            let out_h = d.get("height").and_then(Value::as_u64).unwrap_or(1080) as usize;
            let segs: Vec<CutSegment> = d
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
                .unwrap_or_default();
            let rejects: BTreeSet<String> = d
                .get("reject_ids")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            let (content, meta) = ovo_vidovo::export_nle_project(&fmt, proj_name, media_src, fps, out_w, out_h, &segs, &rejects)?;
            let readback = ovo_vidovo::verify_nle_readback(&content, &rejects);
            if let Some(out_p) = arg_value(args, "--out") {
                atomic_write(Path::new(&out_p), content.as_bytes())?;
            }
            println!(
                "{}",
                serde_json::to_string_pretty(&json!({
                    "meta": meta,
                    "readback": readback,
                    "project_bytes": content.len(),
                }))
                .unwrap()
            );
            Ok(if readback["status"] == "PASS" { 0 } else { 1 })
        }
        Some("verify-nle") => {
            let inp = arg_value(args, "--input").ok_or("usage: ovo vidovo verify-nle --input <PROJECT_FILE> [--reject <ID>]...")?;
            let content = fs::read_to_string(&inp).map_err(|e| format!("read {inp}: {e}"))?;
            let rejects: BTreeSet<String> = arg_values(args, "--reject").into_iter().collect();
            let res = ovo_vidovo::verify_nle_readback(&content, &rejects);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("render-segmented") => {
            let inp = arg_value(args, "--input").ok_or("usage: ovo vidovo render-segmented --input <MP4> --out-dir <DIR> [--plan <JSON>] [--resume]")?;
            let out_dir = arg_value(args, "--out-dir").ok_or("requires --out-dir <DIR>")?;
            let out_w = arg_value(args, "--width").and_then(|s| s.parse::<usize>().ok()).unwrap_or(1920);
            let out_h = arg_value(args, "--height").and_then(|s| s.parse::<usize>().ok()).unwrap_or(1080);
            let resume = args.iter().any(|a| a == "--resume");
            let segs: Vec<CutSegment> = if let Some(p) = arg_value(args, "--plan") {
                let d = read_json_file(&p)?;
                d.get("segments")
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
                    .unwrap_or_default()
            } else {
                vec![
                    CutSegment { id: "s0".into(), start_ms: 0, end_ms: 500, hfov_deg: 85.0 },
                    CutSegment { id: "s1".into(), start_ms: 500, end_ms: 1000, hfov_deg: 90.0 },
                ]
            };
            let res = ovo_vidovo::render_segmented_with_resume(Path::new(&inp), Path::new(&out_dir), out_w, out_h, &segs, &[], resume)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("export-proof") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo vidovo export-proof --input <JSON> --out-dir <DIR>")?)?;
            let tid = arg_value(args, "--task-id").unwrap_or_else(|| "vidovo-render".into());
            let out_dir = arg_value(args, "--out-dir").ok_or("requires --out-dir <DIR>")?;
            let res = ovo_engine::export_product_proof_bundle_dir(Path::new(&out_dir), "vidovo", &tid, &d, &[])?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        _ => Err("usage: ovo vidovo <mcp|plan-cut|project|reproject-frame|seam-score|probe-mp4|generate-test-mp4|render-mp4|render-segmented|export-nle|verify-nle|export-proof> ...".into()),
    }
}

fn cmd_resovo_market(args: &[String]) -> Result<u8, String> {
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
            let res = ovo_resovo::build_seven_node_chain(&nodes, &known);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("pricing") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let rows = d.get("responses").and_then(Value::as_array).cloned().unwrap_or_default();
            let res = ovo_resovo::analyze_pricing_validation(&rows);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "FAIL" { 1 } else { 0 })
        }
        Some("mvp-behavior") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let parts = d.get("participants").and_then(Value::as_array).cloned().unwrap_or_default();
            let min_s = d.get("min_sample").and_then(Value::as_u64).unwrap_or(5) as usize;
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::evaluate_mvp_behavior(&parts, min_s)).unwrap());
            Ok(0)
        }
        Some("churn") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let cohorts = d.get("cohorts").and_then(Value::as_array).cloned().unwrap_or_default();
            let ccy = d.get("currency").and_then(Value::as_str).unwrap_or("USD");
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::analyze_churn_cohorts(&cohorts, ccy)).unwrap());
            Ok(0)
        }
        Some("intel-delta") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let prev = d.get("prev").and_then(Value::as_array).cloned().unwrap_or_default();
            let curr = d.get("curr").and_then(Value::as_array).cloned().unwrap_or_default();
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::build_intel_delta(&prev, &curr)).unwrap());
            Ok(0)
        }
        Some("deliver-study") => {
            if args.iter().skip(1).any(|a| a == "--help" || a == "-h") {
                println!("usage: ovo askovo deliver-study --input <STUDY_JSON> [--study-id <ID>] [--title <TITLE>] [--out-dir <DIR>]");
                return Ok(0);
            }
            let path = arg_value(args, "--input").ok_or("usage: ovo askovo deliver-study --input <STUDY_JSON> [--out-dir <DIR>]")?;
            let d = read_json_file(&path)?;
            let study_id = arg_value(args, "--study-id")
                .or_else(|| d.get("study_id").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_else(|| "study-default".into());
            let title = arg_value(args, "--title")
                .or_else(|| d.get("title").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_else(|| "Askovo Study Brief".into());
            let out_dir = arg_value(args, "--out-dir");
            let signals = d
                .get("signals")
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_else(|| {
                    d.get("signal_ids")
                        .and_then(Value::as_array)
                        .map(|a| a.iter().filter_map(Value::as_str).map(|s| json!({"id": s})).collect())
                        .unwrap_or_default()
                });
            let citations: Vec<String> = d
                .get("source_ids")
                .or_else(|| d.get("citations"))
                .or_else(|| d.get("sources"))
                .and_then(Value::as_array)
                .map(|a| {
                    a.iter()
                        .filter_map(|v| {
                            v.as_str()
                                .or_else(|| v.get("id").and_then(Value::as_str))
                                .map(str::to_string)
                        })
                        .collect()
                })
                .unwrap_or_default();
            let findings = d.get("findings").and_then(Value::as_array).cloned().unwrap_or_default();
            let res = ovo_resovo::deliver_study_pack(
                &study_id,
                &title,
                &signals,
                &citations,
                &findings,
                out_dir.as_deref().map(Path::new),
            )?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("init") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo study-init --dir <DIR> [--study-id <ID>] [--question <Q>] [--mode <M>]")?;
            let sid = arg_value(args, "--study-id").unwrap_or_else(|| "study-01".into());
            let q = arg_value(args, "--question").unwrap_or_default();
            let mode = arg_value(args, "--mode").unwrap_or_else(|| "discover".into());
            let res = ovo_resovo::init_study_workspace(Path::new(&dir), &sid, &q, &mode)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("add-signal") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo add-signal --dir <DIR> --id <ID> --text <T> [--source-family <F>] [--role <R>]")?;
            let id = arg_value(args, "--id").ok_or("requires --id")?;
            let text = arg_value(args, "--text").ok_or("requires --text")?;
            let fam = arg_value(args, "--source-family").unwrap_or_else(|| "reddit".into());
            let role = arg_value(args, "--role").unwrap_or_else(|| "open_scene".into());
            let res = ovo_resovo::add_study_signal(Path::new(&dir), &id, &fam, &role, &text)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("add-source") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo add-source --dir <DIR> --id <ID> --level <E0..E5> --quote <Q> [--behavior-kind <K>] [--integrity <I>]")?;
            let id = arg_value(args, "--id").ok_or("requires --id")?;
            let lvl = arg_value(args, "--level").unwrap_or_else(|| "E2".into());
            let quote = arg_value(args, "--quote").ok_or("requires --quote")?;
            let bk = arg_value(args, "--behavior-kind").unwrap_or_else(|| "observed_behavior".into());
            let integ = arg_value(args, "--integrity").unwrap_or_else(|| "confirmed_source".into());
            let res = ovo_resovo::add_study_evidence(Path::new(&dir), &id, &lvl, &bk, &integ, &quote)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("save-chain") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo save-chain --dir <DIR> --input <NODES_JSON>")?;
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let res = ovo_resovo::save_workspace_chain(Path::new(&dir), &d)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("deliver-formal") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo deliver-formal --dir <DIR> [--kind <prd|mrd|brd|report>]")?;
            let kind = arg_value(args, "--kind").unwrap_or_else(|| "report".into());
            let res = ovo_resovo::deliver_workspace_formal(Path::new(&dir), &kind)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("status") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo status --dir <DIR>")?;
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::study_workspace_status(Path::new(&dir))).unwrap());
            Ok(0)
        }
        Some("export-proof") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo resovo export-proof --input <JSON> --out-dir <DIR>")?)?;
            let tid = arg_value(args, "--task-id").unwrap_or_else(|| "resovo-study".into());
            let out_dir = arg_value(args, "--out-dir").ok_or("requires --out-dir <DIR>")?;
            let res = ovo_engine::export_product_proof_bundle_dir(Path::new(&out_dir), "resovo", &tid, &d, &[])?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("--help") | Some("-h") => {
            println!("usage: ovo resovo <study-init|add-signal|add-source|save-chain|deliver-formal|status|decompose|verify-study|deliver-study|chain|pricing|mvp-behavior|churn|intel-delta|export-proof> ...");
            Ok(0)
        }
        _ => Err("usage: ovo resovo <study-init|add-signal|add-source|save-chain|deliver-formal|status|decompose|verify-study|deliver-study|chain|pricing|mvp-behavior|churn|intel-delta|export-proof> ...".into()),
    }
}

fn cmd_resovo_publish(args: &[String]) -> Result<u8, String> {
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
            let res = ovo_resovo::export_markdown_to_html(&title, &md, &allowed);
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
            let res = ovo_resovo::export_deck_html(title, &slides, &allowed);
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
            match ovo_resovo::export_markdown_to_pdf_bytes(&title, &md, &allowed) {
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
            match ovo_resovo::export_markdown_to_docx_bytes(&title, &md, &allowed) {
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
            match ovo_resovo::export_slides_to_pptx_bytes(title, &slides, &allowed) {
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
                ovo_resovo::review_html_deck(&raw)
            } else {
                let doc: Value = serde_json::from_str(&raw).map_err(|e| format!("invalid JSON: {e}"))?;
                ovo_resovo::review_deck(&doc)
            };
            if let Some(old_path) = arg_value(args, "--diff-old") {
                let old = read_json_file(&old_path)?;
                let diff = ovo_resovo::diff_deck_reviews(&old, &res);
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
            let res = ovo_resovo::check_draft_hygiene(&text);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("adapt") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let draft = d.get("draft").and_then(Value::as_str).unwrap_or("");
            let plats: Vec<String> = d.get("platforms").and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::adapt_multi_platform(draft, &plats)).unwrap());
            Ok(0)
        }
        Some("visual-spec") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let title = d.get("title").and_then(Value::as_str).unwrap_or("OVO Deck");
            let theme = d.get("theme").and_then(Value::as_str).unwrap_or("dark");
            let slides = d.get("slides").and_then(Value::as_array).cloned().unwrap_or_default();
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::compile_visual_deck_spec(title, &slides, theme)).unwrap());
            Ok(0)
        }
        Some("asset-manifest") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let assets = d.get("assets").and_then(Value::as_array).cloned().unwrap_or_default();
            let allowed: Vec<String> = d.get("allowed_domains").and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            let res = ovo_resovo::build_content_asset_manifest(&assets, &allowed);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("retainer-plan") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("requires --input <JSON>")?)?;
            let backlog = d.get("backlog").and_then(Value::as_array).cloned().unwrap_or_default();
            let slots = d.get("slots_per_week").and_then(Value::as_u64).unwrap_or(2) as usize;
            let pubd: Vec<String> = d.get("already_published").and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::plan_content_retainer_cycle(&backlog, slots, &pubd)).unwrap());
            Ok(0)
        }
        Some("compile-pack") => {
            if args.iter().skip(1).any(|a| a == "--help" || a == "-h") {
                println!("usage: ovo folovo compile-pack [--prompt <TEXT>] [--draft-file <MD>] [--sources-file <JSON>] [--allow-domain <DOMAIN>]... [--input <PACK_JSON>] [--json]");
                return Ok(0);
            }
            let d = match arg_value(args, "--input") {
                Some(p) => read_json_file(&p)?,
                None => json!({}),
            };
            let prompt = arg_value(args, "--prompt")
                .or_else(|| d.get("prompt").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_default();
            let draft_text = if let Some(df) = arg_value(args, "--draft-file") {
                fs::read_to_string(&df).map_err(|e| format!("read {df}: {e}"))?
            } else {
                d.get("draft_text")
                    .or_else(|| d.get("draft"))
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string()
            };
            let mut source_urls: Vec<String> = arg_values(args, "--source-url");
            if let Some(sf) = arg_value(args, "--sources-file") {
                let sdoc = read_json_file(&sf)?;
                if let Some(arr) = sdoc.as_array().or_else(|| sdoc.get("sources").and_then(Value::as_array)).or_else(|| sdoc.get("source_urls").and_then(Value::as_array)) {
                    for item in arr {
                        if let Some(u) = item.as_str().or_else(|| item.get("url").and_then(Value::as_str)) {
                            source_urls.push(u.to_string());
                        }
                    }
                }
            }
            if let Some(arr) = d.get("source_urls").or_else(|| d.get("sources")).and_then(Value::as_array) {
                for item in arr {
                    if let Some(u) = item.as_str().or_else(|| item.get("url").and_then(Value::as_str)) {
                        source_urls.push(u.to_string());
                    }
                }
            }
            let mut allowed_domains = arg_values(args, "--allow-domain");
            if let Some(arr) = d.get("allowed_domains").or_else(|| d.get("allow_domains")).and_then(Value::as_array) {
                for item in arr.iter().filter_map(Value::as_str) {
                    if !allowed_domains.iter().any(|x| x == item) {
                        allowed_domains.push(item.to_string());
                    }
                }
            }
            if prompt.is_empty() && draft_text.is_empty() && source_urls.is_empty() {
                return Err("compile-pack requires --prompt / --draft-file or --input <PACK_JSON>".into());
            }
            let res = ovo_resovo::compile_pack(&prompt, &draft_text, &source_urls, &allowed_domains);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("start") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo start --dir <DIR> --intent <polish|article|report|deck|news> [--title <T>] [--seed-file <MD>]")?;
            let pid = arg_value(args, "--project-id").unwrap_or_else(|| "resovo-editorial".into());
            let intent = arg_value(args, "--intent").unwrap_or_else(|| "article".into());
            let title = arg_value(args, "--title").unwrap_or_else(|| "Resovo Draft".into());
            let seed = match arg_value(args, "--seed-file") {
                Some(p) => fs::read_to_string(&p).map_err(|e| format!("read {p}: {e}"))?,
                None => arg_value(args, "--seed").unwrap_or_default(),
            };
            let res = ovo_resovo::start_editorial_project(Path::new(&dir), &pid, &intent, &title, &seed)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("add-evidence") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo add-evidence --dir <DIR> --id <ID> --url <URL> [--origin <CLUSTER>] [--official] [--summary <S>]")?;
            let id = arg_value(args, "--id").unwrap_or_else(|| "ev-1".into());
            let url = arg_value(args, "--url").ok_or("requires --url")?;
            let origin = arg_value(args, "--origin").unwrap_or_default();
            let official = args.iter().any(|a| a == "--official");
            let summary = arg_value(args, "--summary").unwrap_or_default();
            let res = ovo_resovo::add_project_evidence(Path::new(&dir), &id, &url, &origin, official, &summary)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("context") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo context --dir <DIR> --op <patch|replace|remove> --section <draft|outline|...> [--content <TEXT>] [--content-file <FILE>]")?;
            let op = arg_value(args, "--op").unwrap_or_else(|| "replace".into());
            let sec = arg_value(args, "--section").unwrap_or_else(|| "draft".into());
            let content = match arg_value(args, "--content-file") {
                Some(p) => fs::read_to_string(&p).map_err(|e| format!("read {p}: {e}"))?,
                None => arg_value(args, "--content").unwrap_or_default(),
            };
            let res = ovo_resovo::mutate_project_context(Path::new(&dir), &op, &sec, &content)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("approve") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo approve --dir <DIR> --reviewer <NAME>")?;
            let rev = arg_value(args, "--reviewer").ok_or("requires --reviewer <NAME>")?;
            let res = ovo_resovo::approve_editorial_project(Path::new(&dir), &rev)?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "APPROVED" { 0 } else { 1 })
        }
        Some("status") => {
            let dir = arg_value(args, "--dir").ok_or("usage: ovo resovo status --dir <DIR>")?;
            println!("{}", serde_json::to_string_pretty(&ovo_resovo::editorial_project_status(Path::new(&dir))?).unwrap());
            Ok(0)
        }
        Some("polish-parity") => {
            let src = fs::read_to_string(&arg_value(args, "--source").ok_or("usage: ovo resovo polish-parity --source <FILE> --polished <FILE>")?).map_err(|e| e.to_string())?;
            let pol = fs::read_to_string(&arg_value(args, "--polished").ok_or("requires --polished <FILE>")?).map_err(|e| e.to_string())?;
            let res = ovo_resovo::check_polish_numeric_parity(&src, &pol);
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(if res["status"] == "PASS" { 0 } else { 1 })
        }
        Some("export-proof") => {
            let d = read_json_file(&arg_value(args, "--input").ok_or("usage: ovo resovo export-proof --input <JSON> --out-dir <DIR>")?)?;
            let tid = arg_value(args, "--task-id").unwrap_or_else(|| "resovo-delivery".into());
            let out_dir = arg_value(args, "--out-dir").ok_or("requires --out-dir <DIR>")?;
            let res = ovo_engine::export_product_proof_bundle_dir(Path::new(&out_dir), "resovo", &tid, &d, &[])?;
            println!("{}", serde_json::to_string_pretty(&res).unwrap());
            Ok(0)
        }
        Some("--help") | Some("-h") => {
            println!("usage: ovo folovo <start|add-evidence|context|approve|status|polish-parity|route|compile-pack|check-urls|check-hygiene|export-html|export-deck|export-pdf|export-docx|export-pptx|review-deck|adapt|visual-spec|asset-manifest|retainer-plan|export-proof> ...");
            Ok(0)
        }
        _ => Err("usage: ovo folovo <start|add-evidence|context|approve|status|polish-parity|route|compile-pack|check-urls|check-hygiene|export-html|export-deck|export-pdf|export-docx|export-pptx|review-deck|adapt|visual-spec|asset-manifest|retainer-plan|export-proof> ...".into()),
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
            "migrate" => {
                let src = arg_value(args, "--from").ok_or("usage: ovo db migrate --from <LEGACY_DIR> --db <NEW_DB>")?;
                let res = ovo_engine::migrate_workspace_to_sqlite(Path::new(&src), &db_path)?;
                println!("{}", serde_json::to_string_pretty(&res).unwrap());
                Ok(if res["status"] == "PASS" { 0 } else { 1 })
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
            let report = if let Some(inv) = arg_value(args, "--inventory") {
                crate::capabilities::build_parity_report(Path::new(&inv))?
            } else {
                let fallback = default_inventory_path();
                if fallback.is_file() {
                    crate::capabilities::build_parity_report(&fallback)?
                } else {
                    crate::capabilities::build_parity_report_default()?
                }
            };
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
