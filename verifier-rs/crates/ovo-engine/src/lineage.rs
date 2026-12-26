//! Decision lineage & low-exposure experience discovery report (`RS-09`).
//! Strictly separates proposed/checked vs committed (deduplicated per session) vs observed outcomes.
use crate::strategy::ExperienceLibrary;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

pub fn build_lineage_report(lineage_jsonl: &Path, lib: &ExperienceLibrary) -> Value {
    let mut retrieved_sessions: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let mut checked_sessions: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let mut committed_sessions: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    let mut sessions_with_commit: BTreeSet<String> = BTreeSet::new();
    let mut sessions_with_outcome: BTreeSet<String> = BTreeSet::new();
    let mut events_total: u64 = 0;
    let mut sessions_seen: BTreeSet<String> = BTreeSet::new();
    let mut events_by_kind: BTreeMap<String, u64> = BTreeMap::new();
    let mut conflicts_total: u64 = 0;

    if let Ok(raw) = fs::read_to_string(lineage_jsonl) {
        for line in raw.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            let Ok(v) = serde_json::from_str::<Value>(trimmed) else {
                continue;
            };
            events_total += 1;
            let kind = v.get("event").and_then(Value::as_str).unwrap_or("unknown").to_string();
            *events_by_kind.entry(kind.clone()).or_default() += 1;
            if let Some(s) = v.get("session") {
                let sid = s.get("session_id").and_then(Value::as_str).unwrap_or("").to_string();
                if !sid.is_empty() {
                    sessions_seen.insert(sid.clone());
                }
                if kind == "open" {
                    if let Some(arr) = s.get("retrieved_ids").and_then(Value::as_array) {
                        for id in arr.iter().filter_map(Value::as_str) {
                            retrieved_sessions.entry(id.to_string()).or_default().insert(sid.clone());
                        }
                    }
                }
                if kind == "check" {
                    if let Some(arr) = s.get("chosen_ids").and_then(Value::as_array) {
                        for id in arr.iter().filter_map(Value::as_str) {
                            checked_sessions.entry(id.to_string()).or_default().insert(sid.clone());
                        }
                    }
                    if let Some(arr) = s.get("conflicts").and_then(Value::as_array) {
                        conflicts_total += arr.len() as u64;
                    }
                }
                if kind == "commit" {
                    let has_conflicts = s
                        .get("conflicts")
                        .and_then(Value::as_array)
                        .map_or(false, |a| !a.is_empty());
                    if !has_conflicts {
                        sessions_with_commit.insert(sid.clone());
                        if let Some(arr) = s.get("chosen_ids").and_then(Value::as_array) {
                            for id in arr.iter().filter_map(Value::as_str) {
                                committed_sessions.entry(id.to_string()).or_default().insert(sid.clone());
                            }
                        }
                    } else if let Some(arr) = s.get("conflicts").and_then(Value::as_array) {
                        conflicts_total += arr.len() as u64;
                    }
                }
                if kind == "observe" {
                    sessions_with_outcome.insert(sid.clone());
                }
            }
        }
    }

    let unknown_outcomes = sessions_with_commit
        .difference(&sessions_with_outcome)
        .count() as u64;

    let mut never_exposed = Vec::new();
    let mut by_product: BTreeMap<String, (usize, usize)> = BTreeMap::new(); // (total, exposed)
    for card in lib.active_cards() {
        let entry = by_product.entry(card.product.clone()).or_insert((0, 0));
        entry.0 += 1;
        if retrieved_sessions.contains_key(&card.id) {
            entry.1 += 1;
        } else {
            never_exposed.push(card.id.clone());
        }
    }
    never_exposed.sort();

    let product_coverage: serde_json::Map<String, Value> = by_product
        .into_iter()
        .map(|(p, (tot, exp))| {
            let pct = if tot == 0 {
                0.0
            } else {
                ((exp as f64 / tot as f64) * 10000.0).round() / 100.0
            };
            (p, json!({"active": tot, "exposed": exp, "exposure_pct": pct}))
        })
        .collect();

    let committed_counts: BTreeMap<String, usize> = committed_sessions
        .iter()
        .map(|(k, s)| (k.clone(), s.len()))
        .collect();

    json!({
        "events_total": events_total,
        "sessions_count": sessions_seen.len(),
        "events_by_kind": events_by_kind,
        "conflicts_total": conflicts_total,
        "committed_sessions_count": sessions_with_commit.len(),
        "observed_sessions_count": sessions_with_outcome.len(),
        "commits_without_outcome_unknown": unknown_outcomes,
        "catalog_active_count": lib.active_count(),
        "exposed_unique_count": retrieved_sessions.len(),
        "checked_unique_count": checked_sessions.len(),
        "chosen_unique_count": committed_sessions.len(),
        "committed_card_session_counts": committed_counts,
        "never_exposed_count": never_exposed.len(),
        "never_exposed_sample": never_exposed.into_iter().take(20).collect::<Vec<_>>(),
        "by_product_coverage": Value::Object(product_coverage),
        "note": "Committed counts are deduplicated per (session_id, card_id) and separated from check drafts. Zero history or unexposed status means UNKNOWN — never treated as ineffective.",
    })
}
