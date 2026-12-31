//! Proof Bundle verification: projections, five-state status, proof levels,
//! replay manifests and artifact digests.
//!
//! Ported from `ovo_acceptance/proof.py`. The only structural change is the
//! [`BundleSource`] indirection: the Python reads a directory, this reads any
//! source that can answer "do these bytes exist", so the same verification
//! runs in CI and in a browser.
//!
//! A proof bundle is where "the agent says it is done" becomes checkable: the
//! projections must match the acceptance bundle byte for byte, every claim
//! cites registered evidence, a PASS at P2 or above must come from a checker
//! independent enough for that level, and every artifact must hash to the
//! digest recorded for it.

use crate::model;
use crate::py;
use crate::source::{read_json, BundleSource};
use serde_json::{Map, Value};

pub use crate::contracts::{CHECKS_SCHEMA, PROOF_SCHEMA, REPLAY_SCHEMA};

pub const LEVELS: [&str; 5] = ["P0", "P1", "P2", "P3", "P4"];
pub const STATUSES: [&str; 5] = ["PASS", "FAIL", "UNCHECKED", "INDETERMINATE", "EXPIRED"];
pub const EXECUTOR_OBSERVED: &str = "executor_observed";
pub const INDEPENDENT_STATE: &str = "independent_state";
pub const INDEPENDENT_VALIDATOR: &str = "independent_validator";
pub const EXTERNAL_OBSERVATION: &str = "external_observation";
pub const INDEPENDENCE: [&str; 4] = [
    EXECUTOR_OBSERVED,
    INDEPENDENT_STATE,
    INDEPENDENT_VALIDATOR,
    EXTERNAL_OBSERVATION,
];

/// The six outcomes a proof bundle can end in.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProofStatus {
    Invalid,
    Blocked,
    Fail,
    Expired,
    Indeterminate,
    Pass,
}

impl ProofStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            ProofStatus::Invalid => "INVALID",
            ProofStatus::Blocked => "BLOCKED",
            ProofStatus::Fail => "FAIL",
            ProofStatus::Expired => "EXPIRED",
            ProofStatus::Indeterminate => "INDETERMINATE",
            ProofStatus::Pass => "PASS",
        }
    }
}

/// The findings `proof` prints when the path it was given is not a proof bundle.
///
/// Python raises these before it reads anything, so the result carries no
/// schema, no verdict and no counts — just `status` and `errors`. The wording is
/// part of the CLI's output contract and both callers use these constants rather
/// than retyping them.
pub const NOT_A_DIRECTORY: &str = "proof 只接受目录；传 bundle 文件本身或不存在路径无法校验";
pub const MISSING_BUNDLE: &str =
    "目录必须包含 bundle.json（proof 只认 bundle.json，不认 acceptance-bundle.json）";

/// A usage failure in the shape the CLI prints.
pub fn usage(path: &str, message: &str) -> Value {
    serde_json::json!({
        "status": "INVALID",
        "errors": [{"code": "USAGE", "path": path, "message": message}],
    })
}

/// The result document, exactly as the CLI and the wasm module serialise it.
#[derive(Debug, Clone)]
pub struct ProofResult {
    pub value: Value,
}

impl ProofResult {
    pub fn status(&self) -> &str {
        self.value
            .get("status")
            .and_then(Value::as_str)
            .unwrap_or("")
    }

    pub fn ok(&self) -> bool {
        self.value
            .get("ok")
            .and_then(Value::as_bool)
            .unwrap_or(false)
    }

    pub fn to_json(&self) -> &Value {
        &self.value
    }
}

fn error(code: &str, path: &str, message: &str) -> Value {
    serde_json::json!({"code": code, "path": path, "message": message})
}

fn required_independence(level: &str) -> Option<&'static str> {
    Some(match level {
        "P2" => INDEPENDENT_STATE,
        "P3" => INDEPENDENT_VALIDATOR,
        "P4" => EXTERNAL_OBSERVATION,
        _ => return None,
    })
}

fn text_of(value: Option<&Value>) -> String {
    py::str_or_empty(value)
}

fn stripped(value: Option<&Value>) -> String {
    py::strip(&py::str_or_empty(value)).to_string()
}

fn map_get<'a>(value: Option<&'a Value>, key: &str) -> Option<&'a Value> {
    value
        .and_then(Value::as_object)
        .and_then(|map| map.get(key))
}

fn py_list(value: Option<&Value>) -> Vec<Value> {
    match value {
        Some(Value::Array(items)) => items.clone(),
        Some(Value::String(text)) => text
            .chars()
            .map(|ch| Value::String(ch.to_string()))
            .collect(),
        Some(Value::Object(map)) => map.keys().map(|key| Value::String(key.clone())).collect(),
        _ => Vec::new(),
    }
}

fn py_list_eq(left: &[Value], right: &[Value]) -> bool {
    left.len() == right.len()
        && left
            .iter()
            .zip(right.iter())
            .all(|(a, b)| crate::schema::py_eq(a, b))
}

fn contains_text(items: &[&str], value: &str) -> bool {
    items.contains(&value)
}

fn check_shape(check: &Map<String, Value>, index: usize, errors: &mut Vec<Value>) {
    let path = format!("checks[{index}]");
    for field in ["check_id", "claim", "scope"] {
        if !matches!(check.get(field), Some(Value::String(_)))
            || stripped(check.get(field)).is_empty()
        {
            errors.push(error(
                "REQUIRED",
                &format!("{path}.{field}"),
                "must be a non-empty string",
            ));
        }
    }
    let level = text_of(check.get("level"));
    if !contains_text(&LEVELS, &level) {
        errors.push(error(
            "ENUM",
            &format!("{path}.level"),
            &format!("must be one of {}", LEVELS.join(", ")),
        ));
    }
    let status = text_of(check.get("status"));
    if !contains_text(&STATUSES, &status) {
        errors.push(error(
            "ENUM",
            &format!("{path}.status"),
            &format!("must be one of {}", STATUSES.join(", ")),
        ));
    }
    let checker = check.get("checker").and_then(Value::as_object);
    if checker.is_none() {
        errors.push(error(
            "TYPE",
            &format!("{path}.checker"),
            "must be an object",
        ));
    }
    for field in ["name", "version"] {
        let value = checker.and_then(|map| map.get(field));
        if !matches!(value, Some(Value::String(_))) || stripped(value).is_empty() {
            errors.push(error(
                "REQUIRED",
                &format!("{path}.checker.{field}"),
                "must be a non-empty string",
            ));
        }
    }
    let independence = text_of(checker.and_then(|map| map.get("independence")));
    if !contains_text(&INDEPENDENCE, &independence) {
        errors.push(error(
            "ENUM",
            &format!("{path}.checker.independence"),
            &format!("must be one of {}", INDEPENDENCE.join(", ")),
        ));
    }
    let refs = check.get("evidence_refs");
    let refs_is_strings = match refs {
        Some(Value::Array(items)) => items.iter().all(Value::is_string),
        _ => false,
    };
    if !refs_is_strings {
        errors.push(error(
            "TYPE",
            &format!("{path}.evidence_refs"),
            "must be an array of evidence ids",
        ));
    }
    if (status == "PASS" || status == "FAIL") && !py::truthy(refs) {
        let code = if status == "PASS" {
            "PASS_WITHOUT_EVIDENCE"
        } else {
            "FAIL_WITHOUT_EVIDENCE"
        };
        errors.push(error(
            code,
            &format!("{path}.evidence_refs"),
            &format!("{status} must cite registered evidence"),
        ));
    }
    let needs_reason = status == "UNCHECKED" || status == "INDETERMINATE" || status == "EXPIRED";
    if needs_reason {
        match check.get("reason") {
            Some(Value::String(reason)) => {
                if py::strip(reason).is_empty() {
                    errors.push(error(
                        "REASON_REQUIRED",
                        &format!("{path}.reason"),
                        &format!("{status} needs a human-readable reason"),
                    ));
                }
            }
            _ => errors.push(error(
                "REASON_REQUIRED",
                &format!("{path}.reason"),
                &format!("{status} needs a human-readable reason"),
            )),
        }
    }
    if status == "PASS" {
        if let Some(required) = required_independence(&level) {
            if independence != required {
                errors.push(error(
                    "INDEPENDENCE_REQUIRED",
                    &format!("{path}.checker.independence"),
                    &format!("{level} PASS requires {required}"),
                ));
            }
        }
    }
}

fn result(
    bundle: &Value,
    checks_doc: &Value,
    errors: &mut Vec<Value>,
    time_semantics: Value,
) -> Map<String, Value> {
    let rows = checks_doc.get("checks");
    let checks: Vec<Value> = match rows {
        Some(Value::Array(items)) => items
            .iter()
            .filter(|item| item.is_object())
            .cloned()
            .collect(),
        _ => Vec::new(),
    };
    let mut counts_by_level = Map::new();
    for level in LEVELS {
        counts_by_level.insert(level.to_string(), Value::from(0));
    }
    let mut counts_by_status = Map::new();
    for status in STATUSES {
        counts_by_status.insert(status.to_string(), Value::from(0));
    }
    for check in &checks {
        let Some(map) = check.as_object() else {
            continue;
        };
        let level = text_of(map.get("level"));
        if contains_text(&LEVELS, &level) {
            bump(&mut counts_by_level, &level);
        }
        let status = text_of(map.get("status"));
        if contains_text(&STATUSES, &status) {
            bump(&mut counts_by_status, &status);
        }
    }

    let count = |map: &Map<String, Value>, key: &str| -> i64 {
        map.get(key).and_then(Value::as_i64).unwrap_or(0)
    };
    let status = if !errors.is_empty() {
        ProofStatus::Invalid
    } else if checks.is_empty() {
        errors.push(error(
            "NO_CHECKS",
            "checks",
            "at least one check is required",
        ));
        ProofStatus::Blocked
    } else if count(&counts_by_status, "FAIL") != 0 {
        ProofStatus::Fail
    } else if count(&counts_by_status, "UNCHECKED") != 0
        || count(&counts_by_status, "INDETERMINATE") != 0
    {
        ProofStatus::Blocked
    } else if count(&counts_by_status, "EXPIRED") != 0 {
        ProofStatus::Expired
    } else {
        ProofStatus::Pass
    };

    let mut status = status;
    let uncertain = time_semantics.get("status").and_then(Value::as_str) == Some("UNCERTAIN");
    if uncertain && status == ProofStatus::Pass {
        status = ProofStatus::Indeterminate;
    }

    let mut output = Map::new();
    output.insert(
        "schema".to_string(),
        Value::String("ovo.proof-validation/1".to_string()),
    );
    output.insert(
        "ok".to_string(),
        Value::Bool(status == ProofStatus::Pass && errors.is_empty()),
    );
    output.insert(
        "status".to_string(),
        Value::String(status.as_str().to_string()),
    );
    output.insert(
        "proof_id".to_string(),
        bundle.get("proof_id").cloned().unwrap_or(Value::Null),
    );
    output.insert(
        "contract_id".to_string(),
        checks_doc
            .get("contract_id")
            .cloned()
            .unwrap_or(Value::Null),
    );
    output.insert(
        "counts_by_level".to_string(),
        Value::Object(counts_by_level),
    );
    output.insert(
        "counts_by_status".to_string(),
        Value::Object(counts_by_status),
    );
    output.insert("checks".to_string(), Value::Array(checks));
    output.insert("errors".to_string(), Value::Array(errors.clone()));
    output.insert("time_semantics".to_string(), time_semantics);
    output.insert(
        "causality".to_string(),
        Value::String("not_claimed".to_string()),
    );
    output
}

fn bump(map: &mut Map<String, Value>, key: &str) {
    if let Some(Value::Number(number)) = map.get(key) {
        let next = number.as_i64().unwrap_or(0) + 1;
        map.insert(key.to_string(), Value::from(next));
    }
}

/// Verify one proof bundle.
pub fn validate_proof_bundle(source: &dyn BundleSource) -> ProofResult {
    let mut errors: Vec<Value> = Vec::new();
    let bundle = read_json(source, "bundle.json", &mut errors);
    let contract = read_json(source, "contract.json", &mut errors);
    let checks_doc = read_json(source, "checks.json", &mut errors);
    let proof_doc = read_json(source, "proof.json", &mut errors);

    let bundle_present = py::truthy(Some(&bundle));
    let mut acceptance_verdict: Option<String> = None;
    if !bundle_present {
        errors.push(error(
            "MISSING_BUNDLE",
            "bundle.json",
            "a non-empty acceptance bundle is required",
        ));
    } else {
        let acceptance = model::validate_bundle(&bundle);
        acceptance_verdict = acceptance
            .get("verdict")
            .and_then(Value::as_str)
            .map(str::to_string);
        if let Some(items) = acceptance.get("errors").and_then(Value::as_array) {
            for item in items {
                let code = text_of(item.get("code"));
                let path = text_of(item.get("path"));
                let message = text_of(item.get("message"));
                errors.push(error(&format!("ACCEPTANCE_{code}"), &path, &message));
            }
        }
    }

    let projected_contract = bundle.get("task_contract").cloned().unwrap_or(Value::Null);
    if bundle_present && !crate::schema::py_eq(&contract, &projected_contract) {
        errors.push(error(
            "CONTRACT_PROJECTION_MISMATCH",
            "contract.json",
            "must be the exact task_contract projection from bundle.json",
        ));
    }

    let mut trace_steps: Vec<Value> = Vec::new();
    // `proof.py` reads the trace with `read_text()` rather than `load_json`,
    // so a missing file reports the operating system's message, not the
    // packager's. Reproduced verbatim because that text reaches stdout.
    if !source.is_file("trace.jsonl") {
        errors.push(error(
            "INVALID_TRACE",
            "trace.jsonl",
            &format!(
                "[Errno 2] No such file or directory: '{}'",
                source.display("trace.jsonl")
            ),
        ));
    } else {
        match source.read("trace.jsonl") {
            Ok(bytes) => match String::from_utf8(bytes) {
                Ok(text) => {
                    for (offset, line) in text.lines().enumerate() {
                        let line_number = offset + 1;
                        if py::strip(line).is_empty() {
                            continue;
                        }
                        match serde_json::from_str::<Value>(line) {
                            Ok(value) if value.is_object() => trace_steps.push(value),
                            Ok(_) => {
                                errors.push(error(
                                    "INVALID_TRACE",
                                    "trace.jsonl",
                                    &format!("line {line_number} is not an object"),
                                ));
                                break;
                            }
                            // Python reports `str(exc)` here — the parser's
                            // message alone, with no prefix of its own — so the
                            // parser's half is the whole message. Adding a
                            // "line N is not valid JSON" prefix would be
                            // friendlier and would make this the only finding
                            // whose wording the conformance vectors cannot pin.
                            Err(problem) => {
                                errors.push(error(
                                    "INVALID_TRACE",
                                    "trace.jsonl",
                                    &problem.to_string(),
                                ));
                                break;
                            }
                        }
                    }
                }
                Err(_) => errors.push(error("INVALID_TRACE", "trace.jsonl", "must be UTF-8 text")),
            },
            Err(message) => errors.push(error("INVALID_TRACE", "trace.jsonl", &message)),
        }
    }
    let bundle_steps = py_list(map_get(bundle.get("execution_trace"), "steps"));
    if bundle_present && !py_list_eq(&trace_steps, &bundle_steps) {
        errors.push(error(
            "TRACE_PROJECTION_MISMATCH",
            "trace.jsonl",
            "must contain the execution_trace steps in their original order",
        ));
    }

    if !vec_text_eq(checks_doc.get("schema"), CHECKS_SCHEMA) {
        errors.push(error(
            "SCHEMA",
            "checks.schema",
            &format!("must be {CHECKS_SCHEMA}"),
        ));
    }
    let contract_id = map_get(bundle.get("task_contract"), "contract_id");
    if bundle_present && !same_value(checks_doc.get("contract_id"), contract_id) {
        errors.push(error(
            "CONTRACT_MISMATCH",
            "checks.contract_id",
            "must match the task contract",
        ));
    }

    let checks = match checks_doc.get("checks") {
        Some(Value::Array(items)) => items.clone(),
        _ => {
            errors.push(error("TYPE", "checks.checks", "must be an array"));
            Vec::new()
        }
    };
    let mut evidence_ids: Vec<Value> = Vec::new();
    for (index, entry) in py_list(map_get(bundle.get("evidence_ledger"), "entries"))
        .into_iter()
        .filter(Value::is_object)
        .enumerate()
    {
        if let Some(id) = entry.get("evidence_id") {
            push_unique(&mut evidence_ids, id.clone());
        }
        let source_ref = text_of(entry.get("source_ref"));
        let source_hash = text_of(entry.get("source_hash"));
        if !source_ref.contains("://") && hash_ok(&source_hash) {
            if let Ok(relative) = source.resolve(&source_ref) {
                if !source.is_file(&relative) {
                    if source_ref.replace('\\', "/").starts_with("artifacts/") {
                        errors.push(error(
                            "EVIDENCE_SOURCE_MISSING",
                            &format!("evidence_ledger.entries[{index}].source_ref"),
                            &format!("bundled evidence source file not found: {source_ref}"),
                        ));
                    }
                } else if let Ok(bytes) = source.read(&relative) {
                    if crate::sha256_prefixed(&bytes) != source_hash {
                        errors.push(error(
                            "EVIDENCE_SOURCE_HASH_MISMATCH",
                            &format!("evidence_ledger.entries[{index}].source_hash"),
                            &format!("evidence source_hash does not match bytes of {source_ref}"),
                        ));
                    }
                }
            }
        }
    }

    let mut seen_check_ids: Vec<String> = Vec::new();
    for (index, check) in checks.iter().enumerate() {
        let Some(map) = check.as_object() else {
            errors.push(error(
                "TYPE",
                &format!("checks[{index}]"),
                "must be an object",
            ));
            continue;
        };
        check_shape(map, index, &mut errors);
        if let Some(Value::String(check_id)) = map.get("check_id") {
            if seen_check_ids.contains(check_id) {
                errors.push(error(
                    "DUPLICATE_ID",
                    &format!("checks[{index}].check_id"),
                    &format!("duplicate check id {}", py::repr_str(check_id)),
                ));
            }
            seen_check_ids.push(check_id.clone());
        }
        let refs = map.get("evidence_refs");
        let Some(Value::Array(refs)) = refs else {
            continue;
        };
        for reference in refs {
            if let Value::String(text) = reference {
                let known = evidence_ids
                    .iter()
                    .any(|id| crate::schema::py_eq(id, reference));
                if !known {
                    errors.push(error(
                        "UNKNOWN_EVIDENCE",
                        &format!("checks[{index}].evidence_refs"),
                        &format!(
                            "evidence {} is not in the acceptance ledger",
                            py::repr_str(text)
                        ),
                    ));
                }
            }
        }
    }

    if !vec_text_eq(proof_doc.get("schema"), PROOF_SCHEMA) {
        errors.push(error(
            "SCHEMA",
            "proof.schema",
            &format!("must be {PROOF_SCHEMA}"),
        ));
    }
    if bundle_present && !same_value(proof_doc.get("contract_id"), contract_id) {
        errors.push(error(
            "CONTRACT_MISMATCH",
            "proof.contract_id",
            "must match the task contract",
        ));
    }

    let artifacts = match proof_doc.get("artifacts") {
        Some(Value::Array(items)) => items.clone(),
        _ => {
            errors.push(error("TYPE", "proof.artifacts", "must be an array"));
            Vec::new()
        }
    };
    let mut seen_artifact_ids: Vec<Value> = Vec::new();
    for (index, artifact) in artifacts.iter().enumerate() {
        let path = format!("proof.artifacts[{index}]");
        let Some(map) = artifact.as_object() else {
            errors.push(error("TYPE", &path, "must be an object"));
            continue;
        };
        let artifact_id = map.get("artifact_id").cloned().unwrap_or(Value::Null);
        if has_key(&seen_artifact_ids, &artifact_id) {
            errors.push(error(
                "DUPLICATE_ID",
                &format!("{path}.artifact_id"),
                "duplicate artifact id",
            ));
        }
        push_unique(&mut seen_artifact_ids, artifact_id);
        let digest = map.get("sha256");
        let digest_ok = matches!(digest, Some(Value::String(text)) if hash_ok(text));
        if !digest_ok {
            errors.push(error(
                "HASH_FORMAT",
                &format!("{path}.sha256"),
                "must be sha256:<64 lowercase hex>",
            ));
        }
        let recorded_path = text_of(map.get("path"));
        match source.resolve(&recorded_path) {
            Err(message) => errors.push(error("UNSAFE_PATH", &format!("{path}.path"), &message)),
            Ok(relative) => {
                if !source.is_file(&relative) {
                    errors.push(error(
                        "ARTIFACT_MISSING",
                        &format!("{path}.path"),
                        "artifact file not found",
                    ));
                } else if digest_ok {
                    match source.read(&relative) {
                        Ok(bytes) => {
                            let actual = crate::sha256_prefixed(&bytes);
                            if Some(actual.as_str()) != digest.and_then(Value::as_str) {
                                errors.push(error(
                                    "ARTIFACT_HASH_MISMATCH",
                                    &format!("{path}.sha256"),
                                    "artifact bytes do not match the recorded hash",
                                ));
                            }
                        }
                        Err(_) => errors.push(error(
                            "ARTIFACT_MISSING",
                            &format!("{path}.path"),
                            "artifact file not found",
                        )),
                    }
                }
            }
        }
    }

    let replay = proof_doc.get("replay");
    if !matches!(replay, Some(Value::Object(_))) {
        errors.push(error("TYPE", "proof.replay", "must be an object"));
    }
    let mut replay_doc = serde_json::json!({});
    match source.resolve(&text_of(map_get(replay, "manifest"))) {
        Err(message) => errors.push(error("UNSAFE_PATH", "proof.replay.manifest", &message)),
        Ok(relative) => {
            replay_doc = read_json(source, &relative, &mut errors);
        }
    }
    if !vec_text_eq(replay_doc.get("schema"), REPLAY_SCHEMA) {
        errors.push(error(
            "SCHEMA",
            "replay.schema",
            &format!("must be {REPLAY_SCHEMA}"),
        ));
    }
    if bundle_present && !same_value(replay_doc.get("contract_id"), contract_id) {
        errors.push(error(
            "CONTRACT_MISMATCH",
            "replay.contract_id",
            "must match the task contract",
        ));
    }
    let replay_status = text_of(replay_doc.get("status"));
    if replay_status != "AVAILABLE" && replay_status != "UNAVAILABLE" {
        errors.push(error(
            "ENUM",
            "replay.status",
            "must be AVAILABLE or UNAVAILABLE",
        ));
    }
    // Python compares the two raw values (`replay.get("status") !=
    // replay_status`), so an absent status on both sides — a manifest that could
    // not be read at all — compares equal and raises nothing. Stringifying first
    // would turn that into a mismatch finding.
    if !same_value(map_get(replay, "status"), replay_doc.get("status")) {
        errors.push(error(
            "REPLAY_STATUS_MISMATCH",
            "proof.replay.status",
            "must match the replay manifest",
        ));
    }

    let proof_missing = map_get(replay, "missing");
    let manifest_missing = replay_doc.get("missing");
    let missing_lists_ok = strings_or_none(proof_missing) && strings_or_none(manifest_missing);
    if !missing_lists_ok {
        errors.push(error(
            "TYPE",
            "replay.missing",
            "both missing lists must contain strings",
        ));
    } else {
        let left = py_list(proof_missing);
        let right = py_list(manifest_missing);
        if !same_string_set(&left, &right) {
            errors.push(error(
                "REPLAY_GAP_MISMATCH",
                "proof.replay.missing",
                "must identify the same missing inputs as the replay manifest",
            ));
        }
    }
    if replay_status == "AVAILABLE" && py::truthy(replay_doc.get("missing")) {
        errors.push(error(
            "REPLAY_INPUT_MISSING",
            "replay.missing",
            "an available replay cannot require missing inputs",
        ));
    }
    let commands = replay_doc.get("commands");
    if !matches!(commands, Some(Value::Array(_))) {
        errors.push(error("TYPE", "replay.commands", "must be an array"));
    }
    if replay_status == "AVAILABLE" && !py::truthy(commands) {
        errors.push(error(
            "REPLAY_COMMAND_REQUIRED",
            "replay.commands",
            "an available replay needs at least one command",
        ));
    }
    if replay_status == "UNAVAILABLE" && !py::truthy(replay_doc.get("missing")) {
        errors.push(error(
            "REPLAY_GAP_REQUIRED",
            "replay.missing",
            "an unavailable replay must name missing inputs",
        ));
    }

    crate::proof_chain::append_findings(source, &contract, &bundle, &proof_doc, None, &mut errors);
    let mut output = result(
        &bundle,
        &checks_doc,
        &mut errors,
        model::time_semantics(&bundle),
    );
    output.insert(
        "proof_id".to_string(),
        proof_doc.get("proof_id").cloned().unwrap_or(Value::Null),
    );
    output.insert(
        "acceptance_verdict".to_string(),
        acceptance_verdict
            .clone()
            .map(Value::String)
            .unwrap_or(Value::Null),
    );

    let current_status = output
        .get("status")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();
    if errors.is_empty()
        && acceptance_verdict.as_deref() == Some("FAIL")
        && current_status != "FAIL"
    {
        output.insert("status".to_string(), Value::String("FAIL".to_string()));
        output.insert("ok".to_string(), Value::Bool(false));
    } else if errors.is_empty()
        && acceptance_verdict.as_deref() == Some("BLOCKED")
        && current_status == "PASS"
    {
        output.insert("status".to_string(), Value::String("BLOCKED".to_string()));
        output.insert("ok".to_string(), Value::Bool(false));
    }

    let validation_status = if errors.is_empty() { "PASS" } else { "FAIL" };
    output.insert(
        "contract_validation".to_string(),
        serde_json::json!({"status": validation_status, "errors": errors}),
    );
    output.insert(
        "export_result".to_string(),
        serde_json::json!({"status": validation_status, "ok": errors.is_empty()}),
    );
    let business_status = if errors.is_empty() {
        output
            .get("status")
            .cloned()
            .unwrap_or(Value::String("INVALID".to_string()))
    } else {
        let failed_count = output
            .get("counts_by_status")
            .and_then(|c| c.get("FAIL"))
            .and_then(Value::as_u64)
            .unwrap_or(0);
        if failed_count > 0 || acceptance_verdict.as_deref() == Some("FAIL") {
            Value::String("FAIL".to_string())
        } else {
            Value::String("BLOCKED".to_string())
        }
    };
    let counts = output
        .get("counts_by_status")
        .cloned()
        .unwrap_or(Value::Object(Map::new()));
    output.insert(
        "business_verdict".to_string(),
        serde_json::json!({"status": business_status, "counts_by_status": counts}),
    );
    ProofResult {
        value: Value::Object(output),
    }
}

fn vec_text_eq(value: Option<&Value>, expected: &str) -> bool {
    matches!(value, Some(Value::String(text)) if text == expected)
}

fn same_value(left: Option<&Value>, right: Option<&Value>) -> bool {
    // Python has no state distinct from `None`: a missing key and a JSON null
    // both read back as `None`, so they compare equal.
    let absent = Value::Null;
    crate::schema::py_eq(left.unwrap_or(&absent), right.unwrap_or(&absent))
}

fn hash_ok(text: &str) -> bool {
    if !text.starts_with("sha256:") || text.len() != 71 {
        return false;
    }
    text[7..]
        .bytes()
        .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn strings_or_none(value: Option<&Value>) -> bool {
    match value {
        Some(Value::Array(items)) => items.iter().all(Value::is_string),
        _ => false,
    }
}

fn same_string_set(left: &[Value], right: &[Value]) -> bool {
    let left: Vec<&str> = left.iter().filter_map(Value::as_str).collect();
    let right: Vec<&str> = right.iter().filter_map(Value::as_str).collect();
    left.len() == right.len() && left.iter().all(|item| right.contains(item))
}

fn has_key(items: &[Value], item: &Value) -> bool {
    items.iter().any(|other| crate::schema::py_eq(other, item))
}

fn push_unique(items: &mut Vec<Value>, item: Value) {
    if !has_key(items, &item) {
        items.push(item);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::source::MemSource;

    fn minimal_checks() -> String {
        serde_json::json!({
            "schema": CHECKS_SCHEMA,
            "contract_id": "c-1",
            "checks": [{
                "check_id": "k1",
                "claim": "the deliverable exists",
                "scope": "deliverable d1",
                "level": "P0",
                "status": "UNCHECKED",
                "reason": "not run yet",
                "checker": {"name": "ci", "version": "1", "independence": "executor_observed"},
                "evidence_refs": []
            }]
        })
        .to_string()
    }

    /// A bundle that cannot be read at all is INVALID, whatever the checks say.
    ///
    /// This fixture holds only `checks.json`, and Python answers INVALID for it
    /// — verified against `ovo_acceptance.proof.validate_proof_bundle` rather
    /// than assumed. The five-state semantics (UNCHECKED → BLOCKED and the
    /// rest) need a complete bundle and are covered by the conformance vectors
    /// `proof-check-*`, which carry Python's recorded answers.
    #[test]
    fn a_bundle_without_its_bundle_json_is_invalid() {
        let mut source = MemSource::new();
        source.insert_text("checks.json", minimal_checks());
        let result = validate_proof_bundle(&source);
        assert_eq!(result.status(), "INVALID");
        assert!(!result.ok());
        let codes: Vec<String> = result
            .to_json()
            .get("contract_validation")
            .and_then(|value| value.get("errors"))
            .and_then(Value::as_array)
            .map(|items| {
                items
                    .iter()
                    .filter_map(|item| item.get("code").and_then(Value::as_str))
                    .map(|code| code.to_string())
                    .collect()
            })
            .unwrap_or_default();
        assert!(
            codes.iter().any(|code| code == "MISSING_BUNDLE"),
            "{codes:?}"
        );
    }

    #[test]
    fn hash_format_is_strict() {
        assert!(hash_ok(
            "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        ));
        assert!(!hash_ok(
            "sha256:E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855"
        ));
        assert!(!hash_ok("md5:abc"));
        assert!(!hash_ok("sha256:abc"));
    }
}
