//! Pure-Rust independent delivery gate (`ovo verify delivery <DIR>`).
//!
//! Validates a deliverable directory against:
//! 1. Non-empty directory & non-empty required artifacts
//! 2. Authoritative `family-schemas.json` registry (fail-closed if missing/empty)
//! 3. Contract JSON Schema `required` / `const` / `enum` / `type` / `minLength`
//! 4. Rejection of `synthetic_test` watermarks in live mode
//! 5. Task/action/version/expiry-bound `ovo.default-override/1` verification
use serde_json::{json, Value};
use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone)]
pub struct GateOptions {
    pub required_files: Vec<String>,
    pub contracts_dir: PathBuf,
    pub expected_task_id: String,
    pub expected_action_id: String,
    pub live_mode: bool,
    pub now_iso: String,
}

fn str_vec(val: Option<&Value>) -> Vec<String> {
    val.and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_str)
                .map(str::to_string)
                .collect()
        })
        .unwrap_or_default()
}

fn matches_type(val: &Value, expected: &Value) -> bool {
    if let Some(arr) = expected.as_array() {
        return arr.iter().any(|t| matches_type(val, t));
    }
    match expected.as_str() {
        Some("object") => val.is_object(),
        Some("array") => val.is_array(),
        Some("string") => val.is_string(),
        Some("boolean") => val.is_boolean(),
        Some("integer") => val.as_i64().is_some() || val.as_u64().is_some(),
        Some("number") => val.is_number(),
        Some("null") => val.is_null(),
        _ => true,
    }
}

fn validate_contract_schema(doc: &Value, entry: &Value, contracts_dir: &Path) -> Vec<String> {
    if entry.get("status").and_then(Value::as_str) != Some("schema") {
        return vec![];
    }
    let Some(contract_rel) = entry.get("contract").and_then(Value::as_str).filter(|s| !s.is_empty()) else {
        return vec![];
    };
    let name = Path::new(contract_rel).file_name().unwrap_or_default();
    let mut path = contracts_dir.join(name);
    if !path.is_file() {
        if let Some(parent) = contracts_dir.parent() {
            let alt = parent.join(contract_rel);
            if alt.is_file() {
                path = alt;
            }
        }
    }
    let Ok(raw) = fs::read_to_string(&path) else {
        return vec![format!("missing_contract_file:{contract_rel}")];
    };
    let Ok(schema) = serde_json::from_str::<Value>(&raw) else {
        return vec![format!("invalid_contract_json:{contract_rel}")];
    };
    let mut errs = Vec::new();
    for req in str_vec(schema.get("required")) {
        let missing = match doc.get(&req) {
            None | Some(Value::Null) => true,
            Some(Value::String(s)) => s.trim().is_empty(),
            _ => false,
        };
        if missing {
            errs.push(format!("missing_required:{req}"));
        }
    }
    if let Some(props) = schema.get("properties").and_then(Value::as_object) {
        for (key, spec) in props {
            let Some(val) = doc.get(key) else {
                continue;
            };
            if let Some(c) = spec.get("const") {
                if val != c {
                    errs.push(format!("const_mismatch:{key}"));
                }
            }
            if let Some(en) = spec.get("enum").and_then(Value::as_array) {
                if !en.iter().any(|item| item == val) {
                    errs.push(format!("enum_mismatch:{key}"));
                }
            }
            if let Some(tp) = spec.get("type") {
                if !matches_type(val, tp) {
                    errs.push(format!("type_mismatch:{key}"));
                }
            }
            if let (Some(s), Some(min_len)) = (val.as_str(), spec.get("minLength").and_then(Value::as_u64)) {
                if s.chars().count() < min_len as usize {
                    errs.push(format!("min_length:{key}"));
                }
            }
        }
    }
    errs
}

fn collect_files(dir: &Path, root: &Path, out: &mut Vec<PathBuf>) {
    let Ok(entries) = fs::read_dir(dir) else {
        return;
    };
    for entry in entries.flatten() {
        let p = entry.path();
        if p.is_dir() {
            collect_files(&p, root, out);
        } else if p.is_file() {
            out.push(p);
        }
    }
}

pub fn check_delivery(delivery_dir: &Path, opts: &GateOptions) -> Value {
    let mut findings: Vec<Value> = Vec::new();
    if !delivery_dir.is_dir() {
        findings.push(json!({
            "level": "error", "code": "MISSING_DIR",
            "path": delivery_dir.display().to_string(),
            "message": "delivery directory does not exist"
        }));
        return json!({"verdict": "FAIL", "checked_files": 0, "registry_count": 0, "findings": findings});
    }

    let reg_path = opts.contracts_dir.join("family-schemas.json");
    let schemas = match fs::read_to_string(&reg_path)
        .ok()
        .and_then(|s| serde_json::from_str::<Value>(&s).ok())
        .and_then(|v| v.get("schemas").and_then(Value::as_object).cloned())
    {
        Some(map) if !map.is_empty() => map,
        _ => {
            findings.push(json!({
                "level": "error", "code": "MISSING_REGISTRY",
                "path": reg_path.display().to_string(),
                "message": "family-schemas.json missing or contains 0 schemas"
            }));
            return json!({"verdict": "FAIL", "checked_files": 0, "registry_count": 0, "findings": findings});
        }
    };

    for rel in &opts.required_files {
        let p = delivery_dir.join(rel);
        let ok = fs::metadata(&p).map(|m| m.is_file() && m.len() > 0).unwrap_or(false);
        if !ok {
            findings.push(json!({
                "level": "error", "code": "MISSING_REQUIRED_FILE",
                "path": rel, "message": "required deliverable missing or empty"
            }));
        }
    }

    let mut all_files = Vec::new();
    collect_files(delivery_dir, delivery_dir, &mut all_files);
    all_files.sort();
    if all_files.is_empty() {
        findings.push(json!({
            "level": "error", "code": "EMPTY_DELIVERY_DIR",
            "path": delivery_dir.display().to_string(),
            "message": "delivery directory contains no files"
        }));
    }

    let mut checked = 0usize;
    let non_overridable: BTreeSet<&str> = [
        "user_instruction", "authorization_budget", "safety_privacy_dedupe",
        "quota_limit", "source_permission", "evidence_validity", "delivery_contract",
    ]
    .into_iter()
    .collect();

    for path in &all_files {
        if path.extension().and_then(|s| s.to_str()) != Some("json") {
            continue;
        }
        checked += 1;
        let rel = path
            .strip_prefix(delivery_dir)
            .unwrap_or(path)
            .display()
            .to_string();
        let Ok(raw) = fs::read_to_string(path) else {
            findings.push(json!({"level":"error","code":"UNREADABLE_FILE","path":rel,"message":"failed to read file"}));
            continue;
        };
        let Ok(doc) = serde_json::from_str::<Value>(&raw) else {
            findings.push(json!({"level":"error","code":"INVALID_JSON","path":rel,"message":"not valid JSON"}));
            continue;
        };
        if !doc.is_object() {
            continue;
        }
        if let Some(uri_val) = doc.get("schema") {
            match uri_val.as_str() {
                Some(uri) if schemas.contains_key(uri) => {
                    for serr in validate_contract_schema(&doc, &schemas[uri], &opts.contracts_dir) {
                        findings.push(json!({"level":"error","code":"SCHEMA_VIOLATION","path":rel,"message":serr}));
                    }
                    if uri == "ovo.default-override/1" {
                        let mut ov_errs = Vec::new();
                        if !opts.expected_task_id.is_empty()
                            && doc.get("task_id").and_then(Value::as_str) != Some(opts.expected_task_id.as_str())
                        {
                            ov_errs.push("task_id_mismatch");
                        }
                        if !opts.expected_action_id.is_empty()
                            && doc.get("action_id").and_then(Value::as_str) != Some(opts.expected_action_id.as_str())
                        {
                            ov_errs.push("action_id_mismatch");
                        }
                        if let Some(exp) = doc.get("expires_at").and_then(Value::as_str) {
                            if !opts.now_iso.is_empty() && exp <= opts.now_iso.as_str() {
                                ov_errs.push("override_expired");
                            }
                        }
                        if doc.get("overridable").and_then(Value::as_bool) == Some(false)
                            || doc
                                .get("rule_class")
                                .and_then(Value::as_str)
                                .map_or(false, |rc| non_overridable.contains(rc))
                        {
                            ov_errs.push("rule_not_overridable");
                        }
                        if !ov_errs.is_empty() {
                            findings.push(json!({
                                "level":"error","code":"INVALID_OVERRIDE","path":rel,
                                "message": ov_errs.join(",")
                            }));
                        }
                    }
                }
                _ => {
                    findings.push(json!({
                        "level":"error","code":"UNREGISTERED_SCHEMA","path":rel,
                        "message": format!("unregistered schema: {uri_val}")
                    }));
                }
            }
        }
        if opts.live_mode
            && (doc.get("synthetic_test").and_then(Value::as_bool) == Some(true)
                || doc.get("watermark").and_then(Value::as_str) == Some("synthetic_test"))
        {
            findings.push(json!({
                "level":"error","code":"SYNTHETIC_WATERMARK","path":rel,
                "message":"synthetic_test artifact cannot pass live delivery gate"
            }));
        }
        if doc.get("placeholder").and_then(Value::as_bool) == Some(true) {
            findings.push(json!({
                "level":"warning","code":"PLACEHOLDER_FLAG","path":rel,
                "message":"artifact marked as placeholder"
            }));
        }
    }

    let has_err = findings.iter().any(|f| f["level"] == "error");
    let has_warn = findings.iter().any(|f| f["level"] == "warning");
    let verdict = if has_err {
        "FAIL"
    } else if has_warn {
        "PASS_WITH_GAP"
    } else {
        "PASS"
    };
    json!({
        "verdict": verdict,
        "checked_files": checked,
        "registry_count": schemas.len(),
        "findings": findings,
        "engine": "rust-native",
    })
}
