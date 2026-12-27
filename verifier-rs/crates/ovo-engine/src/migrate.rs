//! Non-destructive historical workspace migrator into a fresh SQLite 3 WAL database.
//! Supports BOTH the active `$OVO_HOME` layout:
//!   - `experiences/user-experiences.jsonl`
//!   - `state/sessions/*.json`
//!   - `state/decision-lineage.jsonl`
//!   - `state/auth-ledger.json`
//! AND legacy flat layouts (`experiences.jsonl`, `sessions/*.json`, `revocations.jsonl`).
//! Imports everything in ONE atomic transaction, reconciles counts against SQLite readback,
//! refuses to report `PASS` when zero migratable records were discovered, and NEVER modifies
//! or deletes the source directory.
#[cfg(all(feature = "sqlite", unix))]
pub mod imp {
    use crate::sqlite_store::SqliteStore;
    use ovo_verify_core::sha256_prefixed;
    use serde_json::{json, Value};
    use std::collections::BTreeSet;
    use std::fs;
    use std::path::{Path, PathBuf};

    fn collect_existing(candidates: &[PathBuf]) -> Vec<PathBuf> {
        candidates.iter().filter(|p| p.is_file()).cloned().collect()
    }

    pub fn migrate_workspace_to_sqlite(src_dir: &Path, dst_db: &Path) -> Result<Value, String> {
        if !src_dir.is_dir() {
            return Err(format!("source workspace directory does not exist: {}", src_dir.display()));
        }
        let store = SqliteStore::open(dst_db)?;

        let mut src_experiences = 0usize;
        let mut src_sessions = 0usize;
        let mut src_revocations = 0usize;
        let mut src_idempotency = 0usize;
        let mut src_lineage = 0usize;
        let mut file_digests: Vec<Value> = Vec::new();

        // 1. Experience overlays (both active and legacy locations)
        let exp_files = collect_existing(&[
            src_dir.join("experiences").join("user-experiences.jsonl"),
            src_dir.join("experiences.jsonl"),
        ]);
        let mut exp_rows: Vec<(String, String, bool, Value)> = Vec::new();
        let mut distinct_exp_ids: BTreeSet<String> = BTreeSet::new();
        for exp_path in &exp_files {
            let rel = exp_path
                .strip_prefix(src_dir)
                .unwrap_or(exp_path)
                .display()
                .to_string();
            let raw = fs::read_to_string(exp_path).map_err(|e| e.to_string())?;
            file_digests.push(json!({"file": rel, "sha256": sha256_prefixed(raw.as_bytes())}));
            for line in raw.lines().filter(|l| !l.trim().is_empty()) {
                let v: Value = serde_json::from_str(line).map_err(|e| format!("bad {rel}: {e}"))?;
                let id = v.get("id").and_then(Value::as_str).unwrap_or("").trim();
                if id.is_empty() {
                    continue;
                }
                let retracted = v.get("op").and_then(Value::as_str) == Some("retract")
                    || v.get("retracted").and_then(Value::as_bool) == Some(true);
                let prod = v.get("product").and_then(Value::as_str).unwrap_or("family").to_string();
                distinct_exp_ids.insert(id.to_string());
                exp_rows.push((id.to_string(), prod, retracted, v));
                src_experiences += 1;
            }
        }

        // 2. Decision sessions (both `state/sessions/*.json` and legacy `sessions/*.json`)
        let session_dirs = [
            src_dir.join("state").join("sessions"),
            src_dir.join("sessions"),
        ];
        let mut session_rows: Vec<(String, String, String, i64, Value)> = Vec::new();
        let mut distinct_session_ids: BTreeSet<String> = BTreeSet::new();
        for sdir in &session_dirs {
            if !sdir.is_dir() {
                continue;
            }
            let mut entries: Vec<_> = fs::read_dir(sdir)
                .map_err(|e| e.to_string())?
                .flatten()
                .filter(|e| e.path().extension().and_then(|s| s.to_str()) == Some("json"))
                .collect();
            entries.sort_by_key(|e| e.path());
            for entry in entries {
                let p = entry.path();
                let rel = p.strip_prefix(src_dir).unwrap_or(&p).display().to_string();
                let raw = fs::read_to_string(&p).map_err(|e| e.to_string())?;
                file_digests.push(json!({"file": rel, "sha256": sha256_prefixed(raw.as_bytes())}));
                let v: Value = serde_json::from_str(&raw).map_err(|e| format!("bad session {rel}: {e}"))?;
                let inner = v.get("session").unwrap_or(&v);
                let fname = p.file_name().unwrap_or_default().to_string_lossy().to_string();
                let tid = inner
                    .get("session_id")
                    .or_else(|| inner.get("task_id"))
                    .and_then(Value::as_str)
                    .filter(|s| !s.trim().is_empty())
                    .map(str::to_string)
                    .unwrap_or_else(|| fname.trim_end_matches(".json").to_string());
                let prod = inner.get("product").and_then(Value::as_str).unwrap_or("ovo-lab").to_string();
                let status = inner
                    .get("state")
                    .or_else(|| inner.get("status"))
                    .and_then(Value::as_str)
                    .unwrap_or("Opened")
                    .to_string();
                let fver = inner.get("fact_version").and_then(Value::as_i64).unwrap_or(1);
                distinct_session_ids.insert(tid.clone());
                session_rows.push((tid, prod, status, fver, v));
                src_sessions += 1;
            }
        }

        // 3. Revocations & idempotency keys (from `state/auth-ledger.json` + legacy `revocations.jsonl`)
        let mut rev_rows: Vec<(String, String, String)> = Vec::new();
        let mut distinct_rev_ids: BTreeSet<String> = BTreeSet::new();
        let mut idem_rows: Vec<(String, String, String, Value)> = Vec::new();
        let mut distinct_idem_keys: BTreeSet<String> = BTreeSet::new();

        let ledger_path = src_dir.join("state").join("auth-ledger.json");
        if ledger_path.is_file() {
            let raw = fs::read_to_string(&ledger_path).map_err(|e| e.to_string())?;
            file_digests.push(json!({"file": "state/auth-ledger.json", "sha256": sha256_prefixed(raw.as_bytes())}));
            let v: Value = serde_json::from_str(&raw).map_err(|e| format!("bad state/auth-ledger.json: {e}"))?;
            if let Some(arr) = v.get("revoked_receipts").and_then(Value::as_array) {
                for r in arr.iter().filter_map(Value::as_str) {
                    if !r.trim().is_empty() {
                        distinct_rev_ids.insert(r.to_string());
                        rev_rows.push((r.to_string(), "receipt".into(), "migrated_from_auth_ledger".into()));
                        src_revocations += 1;
                    }
                }
            }
            if let Some(map) = v.get("action_states").and_then(Value::as_object) {
                for (k, st) in map {
                    let st_s = st.as_str().unwrap_or("UnknownNeedsReconcile").to_string();
                    distinct_idem_keys.insert(k.clone());
                    idem_rows.push((k.clone(), String::new(), st_s.clone(), json!({"status": st_s, "migrated": true})));
                    src_idempotency += 1;
                }
            }
        }

        for rev_path in collect_existing(&[
            src_dir.join("state").join("revocations.jsonl"),
            src_dir.join("revocations.jsonl"),
        ]) {
            let rel = rev_path.strip_prefix(src_dir).unwrap_or(&rev_path).display().to_string();
            let raw = fs::read_to_string(&rev_path).map_err(|e| e.to_string())?;
            file_digests.push(json!({"file": rel, "sha256": sha256_prefixed(raw.as_bytes())}));
            for line in raw.lines().filter(|l| !l.trim().is_empty()) {
                let v: Value = serde_json::from_str(line).map_err(|e| format!("bad {rel}: {e}"))?;
                let tid = v
                    .get("target_id")
                    .or_else(|| v.get("receipt_id"))
                    .and_then(Value::as_str)
                    .unwrap_or("");
                if tid.is_empty() {
                    continue;
                }
                let kind = v.get("kind").and_then(Value::as_str).unwrap_or("receipt").to_string();
                let reason = v.get("reason").and_then(Value::as_str).unwrap_or("migrated").to_string();
                distinct_rev_ids.insert(tid.to_string());
                rev_rows.push((tid.to_string(), kind, reason));
                src_revocations += 1;
            }
        }

        // 4. Decision lineage log (`state/decision-lineage.jsonl`)
        let mut lineage_rows: Vec<(String, String, String, Value)> = Vec::new();
        let lin_path = src_dir.join("state").join("decision-lineage.jsonl");
        if lin_path.is_file() {
            let raw = fs::read_to_string(&lin_path).map_err(|e| e.to_string())?;
            file_digests.push(json!({"file": "state/decision-lineage.jsonl", "sha256": sha256_prefixed(raw.as_bytes())}));
            for line in raw.lines().filter(|l| !l.trim().is_empty()) {
                let v: Value = serde_json::from_str(line).map_err(|e| format!("bad state/decision-lineage.jsonl: {e}"))?;
                let event = v.get("event").and_then(Value::as_str).unwrap_or("event").to_string();
                let sid = v
                    .get("session")
                    .and_then(|s| s.get("session_id"))
                    .and_then(Value::as_str)
                    .unwrap_or("unknown")
                    .to_string();
                let outcome = v
                    .get("session")
                    .and_then(|s| s.get("state"))
                    .and_then(Value::as_str)
                    .unwrap_or("recorded")
                    .to_string();
                lineage_rows.push((sid, event, outcome, v));
                src_lineage += 1;
            }
        }

        let total_found = src_experiences + src_sessions + src_revocations + src_idempotency + src_lineage;
        if total_found == 0 {
            return Ok(json!({
                "schema": "ovo.workspace-migration-report/1",
                "status": "FAIL",
                "reason": "NO_MIGRATABLE_RECORDS_FOUND",
                "source_dir": src_dir.display().to_string(),
                "dest_db": dst_db.display().to_string(),
                "source_untouched": true,
                "source_counts": {
                    "experience_events": 0,
                    "sessions": 0,
                    "revocations": 0,
                    "idempotency_keys": 0,
                    "lineage_events": 0,
                },
                "dest_counts": {
                    "experience_overlay": 0,
                    "tasks": 0,
                    "revocations": 0,
                    "idempotency_keys": 0,
                    "decisions": 0,
                },
                "source_digests": file_digests,
            }));
        }

        let now = crate::auth::utc_now_iso8601();
        store.transaction(|tx| {
            for (id, prod, retracted, v) in &exp_rows {
                tx.upsert_experience_overlay(id, prod, *retracted, v, &now)?;
            }
            for (tid, prod, status, fver, v) in &session_rows {
                tx.upsert_task(tid, prod, status, *fver, v, &now)?;
                let pver = v
                    .get("session")
                    .and_then(|s| s.get("plan_version"))
                    .and_then(Value::as_u64)
                    .unwrap_or(0);
                tx.put_session_json(tid, pver, (*fver).max(1) as u64, v, &now)?;
            }
            for (tid, kind, reason) in &rev_rows {
                tx.record_revocation(tid, kind, reason, &now)?;
            }
            for (key, nonce, st, rec) in &idem_rows {
                tx.record_idempotency(key, nonce, st, rec, &now)?;
            }
            for (sid, ev, outcome, detail) in &lineage_rows {
                tx.insert_decision(sid, ev, None, outcome, detail, &now)?;
            }
            Ok(())
        })?;

        let stats = store.stats()?;
        let dst_exp = stats["tables"]["experience_overlay"].as_u64().unwrap_or(0) as usize;
        let dst_tasks = stats["tables"]["tasks"].as_u64().unwrap_or(0) as usize;
        let dst_rev = stats["tables"]["revocations"].as_u64().unwrap_or(0) as usize;
        let dst_idem = stats["tables"]["idempotency_keys"].as_u64().unwrap_or(0) as usize;
        let dst_dec = stats["tables"]["decisions"].as_u64().unwrap_or(0) as usize;

        let ok = dst_exp >= distinct_exp_ids.len()
            && dst_tasks >= distinct_session_ids.len()
            && dst_rev >= distinct_rev_ids.len()
            && dst_idem >= distinct_idem_keys.len()
            && dst_dec >= src_lineage;

        Ok(json!({
            "schema": "ovo.workspace-migration-report/1",
            "status": if ok { "PASS" } else { "FAIL" },
            "source_dir": src_dir.display().to_string(),
            "dest_db": dst_db.display().to_string(),
            "source_untouched": true,
            "source_counts": {
                "experience_events": src_experiences,
                "distinct_experiences": distinct_exp_ids.len(),
                "sessions": src_sessions,
                "revocations": src_revocations,
                "idempotency_keys": src_idempotency,
                "lineage_events": src_lineage,
            },
            "dest_counts": {
                "experience_overlay": dst_exp,
                "tasks": dst_tasks,
                "revocations": dst_rev,
                "idempotency_keys": dst_idem,
                "decisions": dst_dec,
            },
            "source_digests": file_digests,
        }))
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn migrates_active_ovo_home_layout_and_rejects_empty_source() {
            let tmp = std::env::temp_dir().join(format!("ovo_mig_v2_{}", std::process::id()));
            let src = tmp.join("ovo-data");
            let empty_dir = tmp.join("empty");
            let dst = tmp.join("new/state.db");
            let dst_empty = tmp.join("new/empty.db");
            let _ = fs::remove_dir_all(&tmp);
            fs::create_dir_all(src.join("experiences")).unwrap();
            fs::create_dir_all(src.join("state/sessions")).unwrap();
            fs::create_dir_all(&empty_dir).unwrap();

            // Empty directory must FAIL rather than falsely reporting PASS.
            let empty_rep = migrate_workspace_to_sqlite(&empty_dir, &dst_empty).unwrap();
            assert_eq!(empty_rep["status"], "FAIL");
            assert_eq!(empty_rep["reason"], "NO_MIGRATABLE_RECORDS_FOUND");

            // Active $OVO_HOME layout written by `ovo` CLI / MCP.
            fs::write(
                src.join("experiences/user-experiences.jsonl"),
                "{\"id\":\"newcard\",\"product\":\"growovo\",\"title\":\"t1\"}\n",
            )
            .unwrap();
            fs::write(
                src.join("state/sessions/s1.json"),
                r#"{"session":{"session_id":"s1","state":"Committed","fact_version":2}}"#,
            )
            .unwrap();
            fs::write(
                src.join("state/sessions/s2.json"),
                r#"{"session":{"session_id":"s2","state":"Opened","fact_version":1}}"#,
            )
            .unwrap();
            fs::write(
                src.join("state/decision-lineage.jsonl"),
                "{\"event\":\"open\",\"session\":{\"session_id\":\"s1\",\"state\":\"Opened\"}}\n",
            )
            .unwrap();
            fs::write(
                src.join("state/auth-ledger.json"),
                r#"{"revoked_receipts":["rcp-1"],"action_states":{"act-1":"Committed"}}"#,
            )
            .unwrap();

            let rep = migrate_workspace_to_sqlite(&src, &dst).unwrap();
            assert_eq!(rep["status"], "PASS");
            assert_eq!(rep["source_untouched"], true);
            assert_eq!(rep["dest_counts"]["experience_overlay"], 1);
            assert_eq!(rep["dest_counts"]["tasks"], 2);
            assert_eq!(rep["dest_counts"]["revocations"], 1);
            assert_eq!(rep["dest_counts"]["idempotency_keys"], 1);
            assert_eq!(rep["dest_counts"]["decisions"], 1);
            let _ = fs::remove_dir_all(&tmp);
        }
    }
}

#[cfg(all(feature = "sqlite", unix))]
pub use imp::migrate_workspace_to_sqlite;
