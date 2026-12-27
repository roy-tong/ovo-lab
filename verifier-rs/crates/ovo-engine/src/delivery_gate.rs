//! Pure-Rust independent delivery gate (`ovo verify delivery <DIR>`).
//!
//! Validates a deliverable directory against:
//! 1. Non-empty directory & non-empty required artifacts
//! 2. Authoritative `family-schemas.json` registry (on-disk OR embedded fallback for single-binary portability)
//! 3. Full recursive JSON Schema validation (`$ref`, `required`, `properties`, `additionalProperties`,
//!    `items`, `minItems`, `maxItems`, `type`, `const`, `enum`, `minLength`, `maxLength`, `minimum`,
//!    `maximum`, `allOf`, `anyOf`, `oneOf`)
//! 4. Structural payload guard for non-schema registry entries (rejects empty stubs like `{"schema":"..."}`)
//! 5. Rejection of `synthetic_test` watermarks in live mode
//! 6. Task/action/version/expiry-bound `ovo.default-override/1` verification
use crate::auth::utc_now_iso8601;
use serde_json::{json, Value};
use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

pub mod embedded {
    include!(concat!(env!("OUT_DIR"), "/embedded_contracts.rs"));
}

#[derive(Debug, Clone)]
pub struct GateOptions {
    pub required_files: Vec<String>,
    pub contracts_dir: PathBuf,
    pub expected_task_id: String,
    pub expected_action_id: String,
    pub live_mode: bool,
    pub now_iso: String,
}

pub fn load_registry_raw(contracts_dir: &Path) -> Option<(String, &'static str)> {
    let reg_path = contracts_dir.join("family-schemas.json");
    if let Ok(raw) = fs::read_to_string(&reg_path) {
        return Some((raw, "disk"));
    }
    if !embedded::EMBEDDED_FAMILY_SCHEMAS.is_empty() && embedded::EMBEDDED_FAMILY_SCHEMAS != "{}" {
        return Some((embedded::EMBEDDED_FAMILY_SCHEMAS.to_string(), "embedded"));
    }
    None
}

pub fn load_contract_file_raw(contracts_dir: &Path, contract_rel: &str) -> Option<String> {
    let name = Path::new(contract_rel).file_name()?.to_str()?;
    let path = contracts_dir.join(name);
    if let Ok(raw) = fs::read_to_string(&path) {
        return Some(raw);
    }
    if let Some(parent) = contracts_dir.parent() {
        let alt = parent.join(contract_rel);
        if let Ok(raw) = fs::read_to_string(&alt) {
            return Some(raw);
        }
    }
    embedded::embedded_contract_schema(name).map(str::to_string)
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

fn resolve_local_ref<'a>(root: &'a Value, ref_str: &str) -> Option<&'a Value> {
    let pointer = ref_str.strip_prefix('#')?;
    if pointer.is_empty() {
        return Some(root);
    }
    root.pointer(pointer)
}

fn join_path(base: &str, seg: &str) -> String {
    if base.is_empty() {
        seg.to_string()
    } else if seg.starts_with('[') {
        format!("{base}{seg}")
    } else {
        format!("{base}.{seg}")
    }
}

fn validate_schema_node(
    val: &Value,
    schema: &Value,
    root: &Value,
    path: &str,
    errs: &mut Vec<String>,
    depth: usize,
) {
    if depth > 32 {
        return;
    }
    if let Some(ref_str) = schema.get("$ref").and_then(Value::as_str) {
        if let Some(target) = resolve_local_ref(root, ref_str) {
            validate_schema_node(val, target, root, path, errs, depth + 1);
            return;
        }
    }
    if let Some(all_of) = schema.get("allOf").and_then(Value::as_array) {
        for sub in all_of {
            validate_schema_node(val, sub, root, path, errs, depth + 1);
        }
    }
    if let Some(any_of) = schema.get("anyOf").and_then(Value::as_array) {
        let ok = any_of.iter().any(|sub| {
            let mut probe = Vec::new();
            validate_schema_node(val, sub, root, path, &mut probe, depth + 1);
            probe.is_empty()
        });
        if !ok {
            errs.push(format!("any_of_mismatch:{}", if path.is_empty() { "$" } else { path }));
        }
    }
    if let Some(one_of) = schema.get("oneOf").and_then(Value::as_array) {
        let hits = one_of
            .iter()
            .filter(|sub| {
                let mut probe = Vec::new();
                validate_schema_node(val, sub, root, path, &mut probe, depth + 1);
                probe.is_empty()
            })
            .count();
        if hits != 1 {
            errs.push(format!("one_of_mismatch:{}", if path.is_empty() { "$" } else { path }));
        }
    }

    if let Some(tp) = schema.get("type") {
        if !matches_type(val, tp) {
            errs.push(format!("type_mismatch:{}", if path.is_empty() { "$" } else { path }));
            return;
        }
    }
    if let Some(c) = schema.get("const") {
        if val != c {
            errs.push(format!("const_mismatch:{}", if path.is_empty() { "$" } else { path }));
        }
    }
    if let Some(en) = schema.get("enum").and_then(Value::as_array) {
        if !en.iter().any(|item| item == val) {
            errs.push(format!("enum_mismatch:{}", if path.is_empty() { "$" } else { path }));
        }
    }
    if let Some(s) = val.as_str() {
        if let Some(min_len) = schema.get("minLength").and_then(Value::as_u64) {
            if s.trim().chars().count() < min_len as usize {
                errs.push(format!("min_length:{}", if path.is_empty() { "$" } else { path }));
            }
        }
        if let Some(max_len) = schema.get("maxLength").and_then(Value::as_u64) {
            if s.chars().count() > max_len as usize {
                errs.push(format!("max_length:{}", if path.is_empty() { "$" } else { path }));
            }
        }
        if let Some(pat) = schema.get("pattern").and_then(Value::as_str) {
            if let Ok(re) = regex_lite::Regex::new(pat) {
                if !re.is_match(s) {
                    errs.push(format!("pattern_mismatch:{}", if path.is_empty() { "$" } else { path }));
                }
            }
        }
    }
    if let Some(num) = val.as_f64() {
        if let Some(min_v) = schema.get("minimum").and_then(Value::as_f64) {
            if num < min_v {
                errs.push(format!("minimum:{}", if path.is_empty() { "$" } else { path }));
            }
        }
        if let Some(max_v) = schema.get("maximum").and_then(Value::as_f64) {
            if num > max_v {
                errs.push(format!("maximum:{}", if path.is_empty() { "$" } else { path }));
            }
        }
    }

    if let Some(obj) = val.as_object() {
        if let Some(min_p) = schema.get("minProperties").and_then(Value::as_u64) {
            if obj.len() < min_p as usize {
                errs.push(format!("min_properties:{}", if path.is_empty() { "$" } else { path }));
            }
        }
        for req in str_vec(schema.get("required")) {
            let missing = match obj.get(&req) {
                None | Some(Value::Null) => true,
                Some(Value::String(s)) => s.trim().is_empty(),
                _ => false,
            };
            if missing {
                errs.push(format!("missing_required:{}", join_path(path, &req)));
            }
        }
        let props = schema.get("properties").and_then(Value::as_object);
        if let Some(pmap) = props {
            for (key, spec) in pmap {
                if let Some(child) = obj.get(key) {
                    let cpath = join_path(path, key);
                    validate_schema_node(child, spec, root, &cpath, errs, depth + 1);
                }
            }
        }
        if let Some(add_prop) = schema.get("additionalProperties") {
            match add_prop {
                Value::Bool(false) => {
                    for key in obj.keys() {
                        let allowed = props.map_or(false, |p| p.contains_key(key));
                        if !allowed {
                            errs.push(format!("additional_property_not_allowed:{}", join_path(path, key)));
                        }
                    }
                }
                Value::Object(_) => {
                    for (key, child) in obj {
                        let declared = props.map_or(false, |p| p.contains_key(key));
                        if !declared {
                            let cpath = join_path(path, key);
                            validate_schema_node(child, add_prop, root, &cpath, errs, depth + 1);
                        }
                    }
                }
                _ => {}
            }
        }
    }

    if let Some(arr) = val.as_array() {
        if let Some(min_i) = schema.get("minItems").and_then(Value::as_u64) {
            if arr.len() < min_i as usize {
                errs.push(format!("min_items:{}", if path.is_empty() { "$" } else { path }));
            }
        }
        if let Some(max_i) = schema.get("maxItems").and_then(Value::as_u64) {
            if arr.len() > max_i as usize {
                errs.push(format!("max_items:{}", if path.is_empty() { "$" } else { path }));
            }
        }
        if let Some(item_schema) = schema.get("items") {
            if item_schema.is_object() {
                for (idx, item) in arr.iter().enumerate() {
                    let ipath = join_path(path, &format!("[{idx}]"));
                    validate_schema_node(item, item_schema, root, &ipath, errs, depth + 1);
                }
            }
        }
    }
}

fn has_meaningful_value(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::String(s) => !s.trim().is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(m) => !m.is_empty(),
        Value::Bool(_) | Value::Number(_) => true,
    }
}

/// Validate a non-JSON-Schema registered document (`module` / `product-local` / `example`):
/// rejects empty stubs such as `{"schema": "folovo.delivery/1"}` and verifies common structural invariants.
fn validate_non_schema_entry(doc: &Value, uri: &str) -> Vec<String> {
    let mut errs = Vec::new();
    let Some(obj) = doc.as_object() else {
        errs.push(format!("non_object_document:{uri}"));
        return errs;
    };
    let payload_fields: usize = obj
        .iter()
        .filter(|(k, v)| k.as_str() != "schema" && has_meaningful_value(v))
        .count();
    if payload_fields == 0 {
        errs.push(format!("empty_schema_stub:{uri}: requires non-empty domain payload fields beyond 'schema'"));
    }
    if let Some(verdict) = obj.get("verdict") {
        if !verdict.as_str().map_or(false, |s| !s.trim().is_empty()) {
            errs.push(format!("invalid_verdict_field:{uri}"));
        }
    }
    if let Some(findings) = obj.get("findings") {
        if !findings.is_array() {
            errs.push(format!("invalid_findings_type:{uri}: expected array"));
        }
    }
    if let Some(refs) = obj.get("evidence_refs") {
        if !refs.is_array() {
            errs.push(format!("invalid_evidence_refs_type:{uri}: expected array"));
        }
    }
    errs
}

fn validate_contract_schema(
    doc: &Value,
    uri: &str,
    entry: &Value,
    contracts_dir: &Path,
) -> Vec<String> {
    if entry.get("status").and_then(Value::as_str) != Some("schema") {
        return validate_non_schema_entry(doc, uri);
    }
    let Some(contract_rel) = entry
        .get("contract")
        .and_then(Value::as_str)
        .filter(|s| !s.is_empty())
    else {
        return validate_non_schema_entry(doc, uri);
    };
    let Some(raw) = load_contract_file_raw(contracts_dir, contract_rel) else {
        return vec![format!("missing_contract_file:{contract_rel}")];
    };
    let Ok(schema) = serde_json::from_str::<Value>(&raw) else {
        return vec![format!("invalid_contract_json:{contract_rel}")];
    };
    let mut errs = Vec::new();
    validate_schema_node(doc, &schema, &schema, "", &mut errs, 0);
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

    let (schemas, registry_source) = match load_registry_raw(&opts.contracts_dir)
        .and_then(|(s, src)| {
            serde_json::from_str::<Value>(&s)
                .ok()
                .and_then(|v| v.get("schemas").and_then(Value::as_object).cloned())
                .map(|m| (m, src))
        }) {
        Some((map, src)) if !map.is_empty() => (map, src),
        _ => {
            findings.push(json!({
                "level": "error", "code": "MISSING_REGISTRY",
                "path": opts.contracts_dir.join("family-schemas.json").display().to_string(),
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

    let effective_now = if opts.now_iso.trim().is_empty() {
        utc_now_iso8601()
    } else {
        opts.now_iso.clone()
    };

    let mut checked = 0usize;
    let non_overridable: BTreeSet<&str> = [
        "user_instruction", "authorization_budget", "safety_privacy_dedupe",
        "quota_limit", "source_permission", "evidence_validity", "delivery_contract",
    ]
    .into_iter()
    .collect();

    for path in &all_files {
        let rel = path
            .strip_prefix(delivery_dir)
            .unwrap_or(path)
            .display()
            .to_string();
        let ext = path.extension().and_then(|s| s.to_str()).unwrap_or("");
        if ext != "json" {
            // Check text/markdown deliverables for placeholder-only content in live mode.
            if opts.live_mode && matches!(ext, "md" | "txt" | "html" | "htm") {
                if let Ok(raw_txt) = fs::read_to_string(path) {
                    if is_placeholder_only_text(&raw_txt) {
                        findings.push(json!({
                            "level": "error", "code": "PLACEHOLDER_CONTENT",
                            "path": rel, "message": "deliverable contains only placeholder text"
                        }));
                    }
                }
            }
            continue;
        }
        checked += 1;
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
                    for serr in validate_contract_schema(&doc, uri, &schemas[uri], &opts.contracts_dir) {
                        findings.push(json!({"level":"error","code":"SCHEMA_VIOLATION","path":rel,"message":serr}));
                    }
                    if uri == "ovo.proof/1" {
                        if let Some(arts) = doc.get("artifacts").and_then(Value::as_array) {
                            for (idx, a) in arts.iter().enumerate() {
                                let apath = a.get("path").and_then(Value::as_str).unwrap_or("");
                                let expected_sha = a.get("sha256").and_then(Value::as_str).unwrap_or("");
                                if apath.is_empty() || apath.contains("..") || Path::new(apath).is_absolute() {
                                    findings.push(json!({
                                        "level": "error", "code": "INVALID_ARTIFACT_PATH",
                                        "path": rel, "message": format!("artifacts[{idx}].path invalid: {apath}")
                                    }));
                                    continue;
                                }
                                let full_art = delivery_dir.join(apath);
                                match fs::read(&full_art) {
                                    Ok(bytes) if !bytes.is_empty() => {
                                        let actual = ovo_verify_core::sha256_prefixed(&bytes);
                                        if !expected_sha.is_empty() && actual != expected_sha {
                                            findings.push(json!({
                                                "level": "error", "code": "ARTIFACT_DIGEST_MISMATCH",
                                                "path": rel,
                                                "message": format!("artifacts[{idx}] ({apath}) sha256 mismatch: expected {expected_sha}, got {actual}")
                                            }));
                                        }
                                    }
                                    Ok(_) => {
                                        findings.push(json!({
                                            "level": "error", "code": "EMPTY_REFERENCED_ARTIFACT",
                                            "path": rel, "message": format!("artifacts[{idx}] ({apath}) is empty")
                                        }));
                                    }
                                    Err(_) => {
                                        findings.push(json!({
                                            "level": "error", "code": "MISSING_REFERENCED_ARTIFACT",
                                            "path": rel, "message": format!("artifacts[{idx}] references missing file: {apath}")
                                        }));
                                    }
                                }
                            }
                        }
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
                            if exp <= effective_now.as_str() {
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
        let is_placeholder_doc = doc.get("placeholder").and_then(Value::as_bool) == Some(true)
            || doc
                .get("status")
                .and_then(Value::as_str)
                .map_or(false, |s| s.eq_ignore_ascii_case("placeholder") || s.eq_ignore_ascii_case("tbd"))
            || is_placeholder_only_json(&doc);
        if is_placeholder_doc {
            findings.push(json!({
                "level": if opts.live_mode { "error" } else { "warning" },
                "code": "PLACEHOLDER_FLAG",
                "path": rel,
                "message": "artifact marked as or contains only placeholder content"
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
        "registry_source": registry_source,
        "embedded_schema_files": embedded::EMBEDDED_SCHEMA_FILE_COUNT,
        "findings": findings,
        "engine": "rust-native",
    })
}

fn is_placeholder_only_text(raw: &str) -> bool {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return true;
    }
    let low = trimmed.to_lowercase();
    let stripped = low
        .replace('#', "")
        .replace('-', "")
        .replace('*', "")
        .replace(':', "")
        .trim()
        .to_string();
    matches!(
        stripped.as_str(),
        "todo" | "tbd" | "fixme" | "placeholder" | "coming soon" | "wip" | "【待补充】" | "待补充" | "占位符" | "占位"
    )
}

fn is_placeholder_only_json(doc: &Value) -> bool {
    let Some(obj) = doc.as_object() else {
        return false;
    };
    let mut substantive_strings: Vec<&str> = Vec::new();
    for (k, v) in obj {
        if matches!(k.as_str(), "schema" | "id" | "version" | "created_at" | "generated_at") {
            continue;
        }
        if let Some(s) = v.as_str() {
            substantive_strings.push(s);
        } else if !v.is_null() {
            return false;
        }
    }
    !substantive_strings.is_empty() && substantive_strings.iter().all(|s| is_placeholder_only_text(s))
}
