//! Decision lineage & low-exposure experience discovery report (`RS-09`).
use crate::strategy::ExperienceLibrary;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

pub fn build_lineage_report(lineage_jsonl: &Path, lib: &ExperienceLibrary) -> Value {
    let mut retrieved_counts: BTreeMap<String, u64> = BTreeMap::new();
    let mut chosen_counts: BTreeMap<String, u64> = BTreeMap::new();
    let mut events_total: u64 = 0;
    let mut sessions_seen: BTreeSet<String> = BTreeSet::new();
    let mut events_by_kind: BTreeMap<String, u64> = BTreeMap::new();
    let mut conflicts_total: u64 = 0;
    let mut unknown_outcomes: u64 = 0;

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
                if let Some(sid) = s.get("session_id").and_then(Value::as_str) {
                    sessions_seen.insert(sid.to_string());
                }
                if kind == "open" {
                    if let Some(arr) = s.get("retrieved_ids").and_then(Value::as_array) {
                        for id in arr.iter().filter_map(Value::as_str) {
                            *retrieved_counts.entry(id.to_string()).or_default() += 1;
                        }
                    }
                }
                if kind == "commit" || kind == "check" {
                    if let Some(arr) = s.get("chosen_ids").and_then(Value::as_array) {
                        for id in arr.iter().filter_map(Value::as_str) {
                            *chosen_counts.entry(id.to_string()).or_default() += 1;
                        }
                    }
                    if let Some(arr) = s.get("conflicts").and_then(Value::as_array) {
                        conflicts_total += arr.len() as u64;
                    }
                }
                if kind == "commit" && s.get("observations_count").and_then(Value::as_u64).unwrap_or(0) == 0 {
                    unknown_outcomes += 1;
                }
            }
        }
    }

    let mut never_exposed = Vec::new();
    let mut by_product: BTreeMap<String, (usize, usize)> = BTreeMap::new(); // (total, exposed)
    for card in lib.active_cards() {
        let entry = by_product.entry(card.product.clone()).or_insert((0, 0));
        entry.0 += 1;
        if retrieved_counts.contains_key(&card.id) {
            entry.1 += 1;
        } else {
            never_exposed.push(card.id.clone());
        }
    }
    never_exposed.sort();

    let product_coverage: serde_json::Map<String, Value> = by_product
        .into_iter()
        .map(|(p, (tot, exp))| {
            let pct = if tot == 0 { 0.0 } else { ((exp as f64 / tot as f64) * 10000.0).round() / 100.0 };
            (p, json!({"active": tot, "exposed": exp, "exposure_pct": pct}))
        })
        .collect();

    json!({
        "events_total": events_total,
        "sessions_count": sessions_seen.len(),
        "events_by_kind": events_by_kind,
        "conflicts_total": conflicts_total,
        "commits_without_outcome_unknown": unknown_outcomes,
        "catalog_active_count": lib.active_count(),
        "exposed_unique_count": retrieved_counts.len(),
        "chosen_unique_count": chosen_counts.len(),
        "never_exposed_count": never_exposed.len(),
        "never_exposed_sample": never_exposed.into_iter().take(20).collect::<Vec<_>>(),
        "by_product_coverage": Value::Object(product_coverage),
        "note": "Zero history or unexposed status means UNKNOWN — never treated as ineffective.",
    })
}
