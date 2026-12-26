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

pub fn load_library(layout: &OvoLayout, corpus_override: Option<&Path>) -> Result<ExperienceLibrary, String> {
    let mut lib = if let Some(p) = corpus_override {
        ExperienceLibrary::load_json_file(p)?
    } else {
        let doc: Value = serde_json::from_str(EMBEDDED_CORPUS)
            .map_err(|e| format!("parse embedded corpus: {e}"))?;
        let mut l = ExperienceLibrary::from_json_value(&doc)?;
        // Also merge curated symptom-rich Growovo seeds for capacity/open-signup scenarios.
        for c in ovo_growovo::default_experience_library().active_cards() {
            if l.get(&c.id).is_none() {
                l.upsert(c.clone());
            }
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
            let query = args.get(1).ok_or("usage: ovo experience search <QUERY> [--limit N]")?;
            let limit = arg_value(args, "--limit")
                .and_then(|s| s.parse::<usize>().ok())
                .unwrap_or(6);
            let lib = load_library(layout, corpus.as_deref())?;
            println!("{}", serde_json::to_string_pretty(&lib.retrieve(query, limit).to_json()).unwrap());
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
        other => Err(format!("unknown experience subcommand: {other}")),
    }
}

fn parse_proposal(doc: &Value) -> PlanProposal {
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
                .map(|(i, n)| ActionNode {
                    id: n.get("id").and_then(Value::as_str).unwrap_or(&format!("n{i}")).into(),
                    action: n.get("action").and_then(Value::as_str).unwrap_or("").into(),
                    subject: n.get("subject").and_then(Value::as_str).unwrap_or("").into(),
                    resource: n.get("resource").and_then(Value::as_str).unwrap_or("").into(),
                    time_window: n.get("time_window").and_then(Value::as_str).unwrap_or("default").into(),
                    units: n.get("units").and_then(Value::as_u64).unwrap_or(0),
                    rationale: n.get("rationale").and_then(Value::as_str).unwrap_or("").into(),
                    observe: n.get("observe").and_then(Value::as_str).unwrap_or("").into(),
                    stop_if: n.get("stop_if").and_then(Value::as_str).unwrap_or("").into(),
                })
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
        nodes,
        tradeoffs,
        alternative: doc.get("alternative").and_then(Value::as_str).unwrap_or("").into(),
        revisit_when: doc.get("revisit_when").and_then(Value::as_str).unwrap_or("").into(),
    }
}

pub fn cmd_session(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    let sub = args.first().map(String::as_str).unwrap_or("");
    let id = arg_value(args, "--id").ok_or("session commands require --id <SESSION_ID>")?;
    let path = session_path(layout, &id);

    match sub {
        "open" => {
            let query = arg_value(args, "--query").ok_or("session open requires --query <TEXT>")?;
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
            let corpus = arg_value(args, "--corpus").map(PathBuf::from);
            let lib = load_library(layout, corpus.as_deref())?;
            let retrieved = lib.retrieve(&query, 6);
            let session = DecisionSession::open(&id, &facts, caps, forbid, &retrieved);
            let stored = json!({
                "session": session.lineage_json(),
                "resource_capacities": session.resource_capacities,
                "forbidden_actions": session.forbidden_actions.iter().collect::<Vec<_>>(),
                "retrieved": retrieved.to_json(),
            });
            atomic_write(&path, serde_json::to_string_pretty(&stored).unwrap().as_bytes())?;
            append_jsonl(&lineage_log_path(layout), &json!({"event":"open","session":session.lineage_json()}))?;
            println!("{}", serde_json::to_string_pretty(&stored).unwrap());
            Ok(0)
        }
        "check" | "commit" => {
            let prop_path = arg_value(args, "--proposal").ok_or("requires --proposal <JSON>")?;
            let saved = read_json_file(&path.display().to_string())?;
            let s_obj = saved.get("session").ok_or("corrupt session file")?;
            let caps: BTreeMap<String, u64> = saved
                .get("resource_capacities")
                .and_then(Value::as_object)
                .map(|m| m.iter().filter_map(|(k, v)| v.as_u64().map(|n| (k.clone(), n))).collect())
                .unwrap_or_default();
            let forbid: BTreeSet<String> = saved
                .get("forbidden_actions")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            let mut session = DecisionSession {
                session_id: id.clone(),
                state: ovo_engine::SessionState::Opened,
                fact_version: s_obj.get("fact_version").and_then(Value::as_u64).unwrap_or(1),
                fact_digest: s_obj.get("fact_digest").and_then(Value::as_str).unwrap_or("").into(),
                resource_capacities: caps,
                forbidden_actions: forbid,
                retrieved_ids: s_obj
                    .get("retrieved_ids")
                    .and_then(Value::as_array)
                    .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                    .unwrap_or_default(),
                chosen_ids: vec![],
                tradeoff_notes: vec![],
                conflicts: vec![],
                invalidated_nodes: vec![],
                committed_nodes: vec![],
                observations: vec![],
            };
            let prop_doc = read_json_file(&prop_path)?;
            let proposal = parse_proposal(&prop_doc);
            let res = if sub == "commit" {
                session.commit(&proposal).map(|_| ())
            } else {
                session.check_proposal(&proposal)
            };
            let lineage = session.lineage_json();
            let mut next_saved = saved.clone();
            next_saved["session"] = lineage.clone();
            atomic_write(&path, serde_json::to_string_pretty(&next_saved).unwrap().as_bytes())?;
            append_jsonl(&lineage_log_path(layout), &json!({"event": sub, "session": lineage}))?;
            println!("{}", serde_json::to_string_pretty(&lineage).unwrap());
            Ok(if res.is_ok() { 0 } else { 1 })
        }
        "observe" => {
            let facts_path = arg_value(args, "--facts").ok_or("observe requires --facts <JSON>")?;
            let new_facts = read_json_file(&facts_path)?;
            let invalidated: Vec<String> = arg_value(args, "--invalidate")
                .map(|s| s.split(',').map(str::trim).filter(|x| !x.is_empty()).map(str::to_string).collect())
                .unwrap_or_default();
            let note = arg_value(args, "--note").unwrap_or_default();
            let mut saved = read_json_file(&path.display().to_string())?;
            let mut s_obj = saved.get("session").cloned().unwrap_or_else(|| json!({}));
            let ver = s_obj.get("fact_version").and_then(Value::as_u64).unwrap_or(1) + 1;
            let digest = ovo_verify_core::sha256_prefixed(ovo_verify_core::canonical_json(&new_facts).as_bytes());
            s_obj["fact_version"] = json!(ver);
            s_obj["fact_digest"] = json!(digest);
            s_obj["state"] = json!("Observed");
            s_obj["invalidated_nodes"] = json!(invalidated);
            s_obj["last_observation_note"] = json!(note);
            saved["session"] = s_obj.clone();
            atomic_write(&path, serde_json::to_string_pretty(&saved).unwrap().as_bytes())?;
            append_jsonl(&lineage_log_path(layout), &json!({"event":"observe","session":s_obj}))?;
            println!("{}", serde_json::to_string_pretty(&s_obj).unwrap());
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
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../contracts")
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
                    currency: r.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
                    scale: r.get("scale").and_then(Value::as_u64).unwrap_or(2) as u8,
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
    if args.first().map(String::as_str) != Some("propagate") {
        return Err("usage: ovo resovo propagate --input <JSON>".into());
    }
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

pub fn cmd_vidovo(args: &[String]) -> Result<u8, String> {
    if args.first().map(String::as_str) != Some("plan-cut") {
        return Err("usage: ovo vidovo plan-cut --input <JSON>".into());
    }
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
        _ => Err("usage: ovo askovo <decompose|verify-study> ...".into()),
    }
}

pub fn cmd_growovo(layout: &OvoLayout, args: &[String]) -> Result<u8, String> {
    match args.first().map(String::as_str) {
        Some("search") => {
            let query = args.get(1).ok_or("growovo search requires <QUERY>")?;
            let limit = arg_value(args, "--limit")
                .and_then(|s| s.parse::<usize>().ok())
                .unwrap_or(6);
            let corpus = arg_value(args, "--corpus").map(PathBuf::from);
            let lib = load_library(layout, corpus.as_deref())?;
            println!("{}", serde_json::to_string_pretty(&lib.retrieve(query, limit).to_json()).unwrap());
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
        _ => Err("usage: ovo folovo <route|check-urls|export-html|export-deck> ...".into()),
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

pub fn cmd_auth_verify(args: &[String]) -> Result<u8, String> {
    if args.first().map(String::as_str) != Some("verify") {
        return Err("usage: ovo auth verify --request <JSON> --receipt <JSON> [--now ISO] [--revoke ID] [--forbid TARGET:ACTION]".into());
    }
    let req_doc = read_json_file(&arg_value(args, "--request").ok_or("requires --request <JSON>")?)?;
    let rcp_doc = read_json_file(&arg_value(args, "--receipt").ok_or("requires --receipt <JSON>")?)?;
    let now_iso = arg_value(args, "--now").unwrap_or_else(|| "2026-12-26T00:00:00Z".into());

    let req = ovo_engine::AuthorizationRequest {
        action: req_doc.get("action").and_then(Value::as_str).unwrap_or("").into(),
        target: req_doc.get("target").and_then(Value::as_str).unwrap_or("").into(),
        amount_minor: req_doc.get("amount_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
        currency: req_doc.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
        expires_at: req_doc.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
        payload_digest: req_doc.get("payload_digest").and_then(Value::as_str).unwrap_or("").into(),
        nonce: req_doc.get("nonce").and_then(Value::as_str).unwrap_or("").into(),
    };
    let rcp = ovo_engine::AuthorizationReceipt {
        receipt_id: rcp_doc.get("receipt_id").and_then(Value::as_str).unwrap_or("").into(),
        intent_digest: rcp_doc.get("intent_digest").and_then(Value::as_str).unwrap_or("").into(),
        issuer_role: rcp_doc.get("issuer_role").and_then(Value::as_str).unwrap_or("").into(),
        issuer_verified: rcp_doc.get("issuer_verified").and_then(Value::as_bool).unwrap_or(false),
        synthetic_test: rcp_doc.get("synthetic_test").and_then(Value::as_bool).unwrap_or(false),
        self_signed: rcp_doc.get("self_signed").and_then(Value::as_bool).unwrap_or(false),
        expires_at: rcp_doc.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
    };
    let mut gate = ovo_engine::AuthAndIdempotencyGate::default();
    for rid in arg_values(args, "--revoke") {
        gate.revoke(rid);
    }
    for pair in arg_values(args, "--forbid") {
        if let Some((t, a)) = pair.split_once(':') {
            gate.forbid_subject_action(t, a);
        }
    }
    let live_mode = !args.iter().any(|a| a == "--allow-synthetic");
    match gate.verify_write(&req, &rcp, &now_iso, live_mode) {
        Ok(()) => {
            println!("{}", serde_json::to_string_pretty(&json!({"status":"PASS","expected_intent_digest":req.intent_digest()})).unwrap());
            Ok(0)
        }
        Err(reasons) => {
            println!("{}", serde_json::to_string_pretty(&json!({"status":"FAIL","reasons":reasons,"expected_intent_digest":req.intent_digest()})).unwrap());
            Ok(1)
        }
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
