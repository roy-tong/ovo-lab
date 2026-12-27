//! Persisted Resovo Research Kernel workspace (`init`, `upsert-claim`, `episode-budget`,
//! `save-checkpoint`) enforcing deterministic `STALE_UPSTREAM` propagation on disk,
//! clearing stale signoffs when upstream assumptions mutate, and `RES-C04` atomic episode budget gates.
use crate::{diff_checkpoints, ClaimNode, ResearchGraph};
use ovo_engine::{atomic_write, utc_now_iso8601};
use ovo_verify_core::sha256_prefixed;
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

pub fn init_research_workspace(dir: &Path, project_id: &str, title: &str) -> Result<Value, String> {
    fs::create_dir_all(dir.join(".checkpoints")).map_err(|e| e.to_string())?;
    let doc = json!({
        "schema": "resovo.research-memory/1",
        "project_id": project_id,
        "title": title,
        "claims": [],
        "episodes": [],
        "failures": [],
        "created_at": utc_now_iso8601(),
    });
    atomic_write(
        &dir.join("kernel-state.json"),
        serde_json::to_string_pretty(&doc).unwrap().as_bytes(),
    )?;
    Ok(doc)
}

pub fn upsert_research_claim(
    dir: &Path,
    claim_id: &str,
    primitive_kind: &str,
    statement: &str,
    depends_on: &[String],
    sign_current: bool,
) -> Result<Value, String> {
    let state_path = dir.join("kernel-state.json");
    let raw = fs::read_to_string(&state_path).map_err(|e| format!("read kernel-state.json: {e}"))?;
    let mut doc: Value = serde_json::from_str(&raw).map_err(|e| e.to_string())?;
    let claims = doc["claims"].as_array_mut().ok_or("invalid claims array")?;

    let mut mutated_existing = false;
    if let Some(existing) = claims.iter_mut().find(|c| c.get("id").and_then(Value::as_str) == Some(claim_id)) {
        let old_stmt = existing.get("statement").and_then(Value::as_str).unwrap_or("");
        if old_stmt != statement {
            mutated_existing = true;
        }
        existing["statement"] = json!(statement);
        existing["kind"] = json!(primitive_kind);
        existing["depends_on"] = json!(depends_on);
        existing["status"] = json!("VERIFIED");
        if sign_current {
            let v = existing.get("version").and_then(Value::as_u64).unwrap_or(1);
            existing["signed_version"] = json!(v);
        }
    } else {
        claims.push(json!({
            "id": claim_id,
            "kind": primitive_kind,
            "statement": statement,
            "status": "VERIFIED",
            "depends_on": depends_on,
            "version": 1,
            "signed_version": if sign_current { json!(1) } else { Value::Null },
        }));
    }

    let mut propagation = Value::Null;
    if mutated_existing {
        let mut g = ResearchGraph::default();
        for c in claims.iter() {
            g.add_node(ClaimNode {
                id: c["id"].as_str().unwrap_or("").into(),
                status: c["status"].as_str().unwrap_or("VERIFIED").into(),
                depends_on: c["depends_on"]
                    .as_array()
                    .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                    .unwrap_or_default(),
                signed_version: c.get("signed_version").and_then(Value::as_u64).map(|v| v as u32),
                version: c.get("version").and_then(Value::as_u64).unwrap_or(1) as u32,
            });
        }
        let prop = g.propagate_change(claim_id);
        let inv_set: Vec<String> = prop["invalidated_nodes"]
            .as_array()
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        let cleared_set: Vec<String> = prop["cleared_signoffs"]
            .as_array()
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        for c in claims.iter_mut() {
            let cid = c["id"].as_str().unwrap_or("").to_string();
            if cid == claim_id {
                let v = c["version"].as_u64().unwrap_or(1) + 1;
                c["version"] = json!(v);
                c["signed_version"] = if sign_current { json!(v) } else { Value::Null };
            } else if inv_set.contains(&cid) {
                let v = c["version"].as_u64().unwrap_or(1) + 1;
                c["version"] = json!(v);
                c["status"] = json!("STALE_UPSTREAM");
                if cleared_set.contains(&cid) {
                    c["signed_version"] = Value::Null;
                }
            }
        }
        propagation = prop;
    }

    atomic_write(&state_path, serde_json::to_string_pretty(&doc).unwrap().as_bytes())?;
    Ok(json!({
        "status": "UPDATED",
        "claim_id": claim_id,
        "mutated_existing": mutated_existing,
        "propagation": propagation,
        "workspace": doc,
    }))
}

/// RES-C04: Episode budget atomic circuit-breaker.
pub fn enforce_episode_budget(
    dir: &Path,
    episode_id: &str,
    max_tokens: u64,
    max_ms: u64,
    used_tokens: u64,
    used_ms: u64,
) -> Result<Value, String> {
    let state_path = dir.join("kernel-state.json");
    let raw = fs::read_to_string(&state_path).map_err(|e| format!("read kernel-state.json: {e}"))?;
    let mut doc: Value = serde_json::from_str(&raw).map_err(|e| e.to_string())?;
    let within = used_tokens <= max_tokens && used_ms <= max_ms;
    let rec = json!({
        "episode_id": episode_id,
        "max_tokens": max_tokens,
        "max_ms": max_ms,
        "used_tokens": used_tokens,
        "used_ms": used_ms,
        "status": if within { "WITHIN_BUDGET" } else { "BLOCKED_BUDGET_EXCEEDED" },
        "recorded_at": utc_now_iso8601(),
    });
    if let Some(arr) = doc["episodes"].as_array_mut() {
        arr.push(rec.clone());
    }
    atomic_write(&state_path, serde_json::to_string_pretty(&doc).unwrap().as_bytes())?;
    Ok(rec)
}

pub fn save_research_checkpoint(dir: &Path, tag: &str) -> Result<Value, String> {
    let cp_dir = dir.join(".checkpoints");
    fs::create_dir_all(&cp_dir).map_err(|e| e.to_string())?;
    let mut manifest: BTreeMap<String, String> = BTreeMap::new();
    for entry in fs::read_dir(dir).map_err(|e| e.to_string())? {
        let entry = entry.map_err(|e| e.to_string())?;
        let p = entry.path();
        if p.is_file() {
            if let Some(name) = p.file_name().and_then(|s| s.to_str()) {
                let bytes = fs::read(&p).map_err(|e| e.to_string())?;
                manifest.insert(name.to_string(), sha256_prefixed(&bytes));
            }
        }
    }
    let last_link = cp_dir.join("_latest.json");
    let prev_map: BTreeMap<String, String> = fs::read_to_string(&last_link)
        .ok()
        .and_then(|s| serde_json::from_str::<Value>(&s).ok())
        .and_then(|v| v.get("manifest").and_then(Value::as_object).cloned())
        .map(|m| {
            m.into_iter()
                .filter_map(|(k, v)| v.as_str().map(|s| (k, s.to_string())))
                .collect()
        })
        .unwrap_or_default();

    let delta = diff_checkpoints(&prev_map, &manifest);
    let snap = json!({
        "tag": tag,
        "saved_at": utc_now_iso8601(),
        "manifest": manifest,
        "delta_from_previous": delta,
    });
    let serialized = serde_json::to_string_pretty(&snap).unwrap();
    atomic_write(&cp_dir.join(format!("{tag}.json")), serialized.as_bytes())?;
    atomic_write(&last_link, serialized.as_bytes())?;
    Ok(snap)
}
