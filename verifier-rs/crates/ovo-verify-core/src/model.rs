//! The eleven document validators, the bundle verdict and time semantics.
//!
//! Ported from `ovo_acceptance/model.py`. Field-level rules live in the
//! embedded contracts; everything here is the cross-document logic a single
//! document cannot check:
//!
//! * every PASS cites evidence registered in the same ledger;
//! * product observations carry version, permission, platform and region, and
//!   one observation never generalises to a universal capability;
//! * every FAIL has an escalation with a named decision maker;
//! * the bundle verdict treats UNPROVEN as not-passed.
//!
//! Finding order is part of the output contract, so the loops below run in the
//! same sequence as their Python counterparts.

use crate::contracts;
use crate::datetime::{is_naive_instant, parse_instant, Instant};
use crate::py;
use crate::schema::{py_eq, walk};
use serde_json::{Map, Value};
use std::collections::{BTreeSet, HashMap, HashSet};
use std::sync::OnceLock;

pub use crate::schema::Finding;

pub const VERDICTS: [&str; 4] = ["PASS", "FAIL", "UNPROVEN", "NOT_APPLICABLE"];
pub const DECISIONS: [&str; 4] = ["accept_with_gap", "rework", "stop", "external_review"];
pub const GENERALIZATIONS: [&str; 3] = ["single_case", "repeated", "multi_context"];
pub const CONTEXT_FIELDS: [&str; 4] = [
    "product_version",
    "account_permission",
    "platform",
    "region",
];

const HASH_PATTERN: &str = r"^sha256:[0-9a-f]{64}$";

fn hash_regex() -> &'static regex_lite::Regex {
    static RE: OnceLock<regex_lite::Regex> = OnceLock::new();
    RE.get_or_init(|| regex_lite::Regex::new(HASH_PATTERN).expect("static pattern"))
}

// ---------------------------------------------------------------------------
// small helpers mirroring Python idioms
// ---------------------------------------------------------------------------

fn error(code: &str, path: impl Into<String>, message: impl Into<String>) -> Finding {
    Finding::new(code, path, message)
}

fn join(path: &str, key: &str) -> String {
    if path.is_empty() {
        key.to_string()
    } else {
        format!("{path}.{key}")
    }
}

/// Python `x or ""` followed by `str()`, then `.strip()`.
fn text_of(value: Option<&Value>) -> String {
    py::str_or_empty(value)
}

fn stripped(value: Option<&Value>) -> String {
    py::strip(&py::str_or_empty(value)).to_string()
}

/// Python `value is True`.
fn is_true(value: Option<&Value>) -> bool {
    matches!(value, Some(Value::Bool(true)))
}

/// Python `value is False`.
fn is_false(value: Option<&Value>) -> bool {
    matches!(value, Some(Value::Bool(false)))
}

/// Python `value is None`.
fn is_none(value: Option<&Value>) -> bool {
    matches!(value, None | Some(Value::Null))
}

/// Python `value == text`.
fn eq_text(value: Option<&Value>, text: &str) -> bool {
    match value {
        Some(Value::String(actual)) => actual == text,
        _ => false,
    }
}

/// Python `(value or {}).get(key)` — the `{}` fallback for a missing key.
fn map_get<'a>(value: Option<&'a Value>, key: &str) -> Option<&'a Value> {
    value
        .and_then(Value::as_object)
        .and_then(|map| map.get(key))
}

/// Python iteration of `value or []` for the shapes these documents hold.
///
/// An array yields its items, a string yields its characters and an object
/// yields its keys, exactly as `for item in value` would. Cloning keeps the
/// call sites simple; a bundle is kilobytes, not megabytes.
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

/// `[str(item.get(field)) for item in items if isinstance(item, dict)]`.
fn objects(items: &[Value]) -> impl Iterator<Item = &Map<String, Value>> {
    items.iter().filter_map(Value::as_object)
}

fn check_unique<I: IntoIterator<Item = String>>(ids: I, path: &str, errors: &mut Vec<Finding>) {
    let mut seen: HashSet<String> = HashSet::new();
    for item in ids {
        if seen.contains(&item) {
            errors.push(error(
                "DUPLICATE_ID",
                path,
                format!("duplicate id {}", py::repr_str(&item)),
            ));
        }
        seen.insert(item);
    }
}

/// Python `_parse_instant(value)` where `value` must already be a string.
fn instant_of_text(value: Option<&Value>) -> Option<Instant> {
    match value {
        Some(Value::String(text)) => parse_instant(text),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// schema plumbing
// ---------------------------------------------------------------------------

fn schema_for(kind: &str) -> Option<&'static Value> {
    static CACHE: OnceLock<HashMap<&'static str, Value>> = OnceLock::new();
    let cache = CACHE.get_or_init(|| {
        let mut map = HashMap::new();
        for kind in contracts::KINDS {
            if let Some(text) = contracts::schema_text(kind) {
                let value: Value =
                    serde_json::from_str(text).expect("embedded schema is valid JSON");
                map.insert(kind, value);
            }
        }
        map
    });
    cache.get(kind)
}

fn schema_errors(doc: &Value, kind: &str) -> Vec<Finding> {
    let mut errors = Vec::new();
    if let Some(schema) = schema_for(kind) {
        walk(doc, schema, "", &mut errors);
    }
    errors
}

pub fn detect_kind(doc: &Value) -> Option<&'static str> {
    contracts::kind_of(&text_of(doc.get("schema")))
}

// ---------------------------------------------------------------------------
// validators
// ---------------------------------------------------------------------------

pub fn validate_task_contract(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "task");
    if !eq_text(doc.get("schema"), contracts::TASK_SCHEMA) {
        return errors;
    }
    let deliverables = py_list(doc.get("deliverables"));
    check_unique(
        objects(&deliverables).map(|item| text_of(item.get("id"))),
        "deliverables.id",
        &mut errors,
    );
    for (index, item) in deliverables.iter().enumerate() {
        let Some(item) = item.as_object() else {
            continue;
        };
        let criteria = py_list(item.get("acceptance_criteria"));
        check_unique(
            criteria.iter().map(|value| py::as_str(Some(value))),
            &format!("deliverables[{index}].acceptance_criteria"),
            &mut errors,
        );
    }
    errors
}

pub fn validate_execution_trace(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "trace");
    if !eq_text(doc.get("schema"), contracts::TRACE_SCHEMA) {
        return errors;
    }
    let started = instant_of_text(doc.get("started_at"));
    let finished = instant_of_text(doc.get("finished_at"));
    if let (Some(started), Some(finished)) = (started, finished) {
        if finished < started {
            errors.push(error(
                "TIME_ORDER",
                "finished_at",
                "finished_at is earlier than started_at",
            ));
        }
    }

    let steps = py_list(doc.get("steps"));
    let mut index_by_id: HashMap<String, usize> = HashMap::new();
    for (position, step) in steps.iter().enumerate() {
        let Some(step) = step.as_object() else {
            continue;
        };
        let step_id = text_of(step.get("step_id"));
        if index_by_id.contains_key(&step_id) {
            errors.push(error(
                "DUPLICATE_ID",
                format!("steps[{position}].step_id"),
                format!("duplicate step_id {}", py::repr_str(&step_id)),
            ));
        }
        index_by_id.entry(step_id).or_insert(position);
    }

    for (position, step) in steps.iter().enumerate() {
        let Some(step) = step.as_object() else {
            continue;
        };
        let path = format!("steps[{position}]");
        let step_started = instant_of_text(step.get("started_at"));
        let step_ended = instant_of_text(step.get("ended_at"));
        if let (Some(started), Some(ended)) = (step_started, step_ended) {
            if ended < started {
                errors.push(error(
                    "TIME_ORDER",
                    format!("{path}.ended_at"),
                    "ended_at is earlier than started_at",
                ));
            }
        }
        for link in ["retry_of", "cache_hit_of"] {
            let target = text_of(step.get(link));
            if target.is_empty() {
                continue;
            }
            let Some(&target_position) = index_by_id.get(&target) else {
                errors.push(error(
                    "DANGLING_LINK",
                    format!("{path}.{link}"),
                    format!("step {} does not exist", py::repr_str(&target)),
                ));
                continue;
            };
            if target_position >= position {
                errors.push(error(
                    "LINK_ORDER",
                    format!("{path}.{link}"),
                    "must point to an earlier step",
                ));
            }
            if let Some(original) = steps[target_position].as_object() {
                let original_action = original.get("action");
                if py::truthy(original_action) {
                    let action = step.get("action");
                    let same = match (original_action, action) {
                        (Some(left), Some(right)) => py_eq(left, right),
                        (None, None) => true,
                        _ => false,
                    };
                    if !same {
                        errors.push(error(
                            "ACTION_MISMATCH",
                            format!("{path}.{link}"),
                            format!(
                                "{link} must repeat the same action ({}), not {}",
                                py::py_repr(original_action.unwrap_or(&Value::Null)),
                                py::py_repr(action.unwrap_or(&Value::Null))
                            ),
                        ));
                    }
                }
            }
        }
        if !text_of(step.get("vendor")).is_empty() && text_of(step.get("external_id")).is_empty() {
            errors.push(error(
                "VENDOR_ID_MISSING",
                format!("{path}.external_id"),
                "a vendor record must keep the vendor-side id for reconciliation",
            ));
        }
    }
    errors
}

fn validate_observation_entry(entry: &Map<String, Value>, path: &str, errors: &mut Vec<Finding>) {
    if !eq_text(entry.get("trust"), "observed") {
        errors.push(error(
            "OBSERVATION_TRUST",
            format!("{path}.trust"),
            "an observation is something the collector saw; reported/derived evidence uses another kind",
        ));
    }
    match entry.get("context") {
        Some(Value::Object(context)) => {
            for field in CONTEXT_FIELDS {
                if stripped(context.get(field)).is_empty() {
                    errors.push(error(
                        "OBSERVATION_CONTEXT",
                        format!("{path}.context.{field}"),
                        format!("product observations must record {field}"),
                    ));
                }
            }
        }
        _ => errors.push(error(
            "OBSERVATION_CONTEXT",
            format!("{path}.context"),
            "product observations need a context object",
        )),
    }
    let generalization = text_of(entry.get("generalization"));
    if !GENERALIZATIONS.contains(&generalization.as_str()) {
        errors.push(error(
            "OBSERVATION_GENERALIZATION",
            format!("{path}.generalization"),
            format!(
                "must be one of {}; a product observation never becomes a universal capability claim",
                GENERALIZATIONS.join(", ")
            ),
        ));
        return;
    }
    let repeat = entry.get("repeat_count");
    let repeat_value = match repeat {
        Some(Value::Number(number)) if number.is_i64() || number.is_u64() => number.as_i64(),
        _ => None,
    };
    let Some(repeat_value) = repeat_value else {
        errors.push(error(
            "OBSERVATION_REPEAT",
            format!("{path}.repeat_count"),
            "repeat_count must be an integer >= 1",
        ));
        return;
    };
    if repeat_value < 1 {
        errors.push(error(
            "OBSERVATION_REPEAT",
            format!("{path}.repeat_count"),
            "repeat_count must be an integer >= 1",
        ));
        return;
    }
    if generalization == "single_case" && repeat_value != 1 {
        errors.push(error(
            "OBSERVATION_REPEAT",
            format!("{path}.repeat_count"),
            "single_case means exactly one observation",
        ));
    }
    if generalization == "repeated" && repeat_value < 2 {
        errors.push(error(
            "OBSERVATION_REPEAT",
            format!("{path}.repeat_count"),
            "repeated means at least two observations",
        ));
    }
    if generalization == "multi_context" {
        if repeat_value < 2 {
            errors.push(error(
                "OBSERVATION_REPEAT",
                format!("{path}.repeat_count"),
                "multi_context needs at least two observations",
            ));
        }
        match entry.get("contexts") {
            Some(Value::Array(contexts)) => {
                let mut keys: HashSet<Vec<String>> = HashSet::new();
                for (index, item) in contexts.iter().enumerate() {
                    let Some(item) = item.as_object() else {
                        continue;
                    };
                    let values: Vec<String> = CONTEXT_FIELDS
                        .iter()
                        .map(|field| stripped(item.get(*field)))
                        .collect();
                    if values.iter().all(|value| !value.is_empty()) {
                        keys.insert(values);
                    } else {
                        errors.push(error(
                            "OBSERVATION_CONTEXTS",
                            format!("{path}.contexts[{index}]"),
                            format!("each context needs {}", CONTEXT_FIELDS.join(", ")),
                        ));
                    }
                }
                if keys.len() < 2 {
                    errors.push(error(
                        "OBSERVATION_CONTEXTS",
                        format!("{path}.contexts"),
                        "multi_context needs at least two distinct contexts",
                    ));
                }
            }
            _ => {
                errors.push(error(
                    "OBSERVATION_CONTEXTS",
                    format!("{path}.contexts"),
                    "multi_context needs a contexts list",
                ));
            }
        }
    }
}

pub fn validate_evidence_ledger(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "evidence");
    if !eq_text(doc.get("schema"), contracts::LEDGER_SCHEMA) {
        return errors;
    }
    let entries = py_list(doc.get("entries"));
    check_unique(
        objects(&entries).map(|item| text_of(item.get("evidence_id"))),
        "entries.evidence_id",
        &mut errors,
    );
    for (index, entry) in entries.iter().enumerate() {
        let Some(entry) = entry.as_object() else {
            continue;
        };
        let path = format!("entries[{index}]");
        if let Some(Value::String(source_hash)) = entry.get("source_hash") {
            if !source_hash.is_empty() && !hash_regex().is_match(source_hash) {
                errors.push(error(
                    "HASH_FORMAT",
                    format!("{path}.source_hash"),
                    "must be sha256:<64 lowercase hex>",
                ));
            }
        }
        let is_observation = eq_text(entry.get("kind"), "observation");
        let has_generalization = !is_none(entry.get("generalization"));
        if is_observation || has_generalization {
            validate_observation_entry(entry, &path, &mut errors);
        }
    }
    errors
}

pub fn validate_acceptance_record(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "acceptance");
    if !eq_text(doc.get("schema"), contracts::ACCEPTANCE_SCHEMA) {
        return errors;
    }
    let verdict = text_of(doc.get("verdict"));
    let refs = py_list(doc.get("evidence_refs"));
    if verdict == "PASS" && refs.is_empty() {
        errors.push(error(
            "PASS_WITHOUT_EVIDENCE",
            "evidence_refs",
            "PASS must cite at least one evidence id",
        ));
    }
    if verdict == "FAIL" && stripped(doc.get("notes")).is_empty() {
        errors.push(error(
            "FAIL_NEEDS_NOTE",
            "notes",
            "FAIL must say what failed",
        ));
    }
    if verdict == "NOT_APPLICABLE" && stripped(doc.get("notes")).is_empty() {
        errors.push(error(
            "NA_NEEDS_REASON",
            "notes",
            "NOT_APPLICABLE must say why the criterion does not apply",
        ));
    }
    if has_duplicates(&refs) {
        errors.push(error(
            "DUPLICATE_REF",
            "evidence_refs",
            "evidence_refs contains duplicates",
        ));
    }
    errors
}

fn has_duplicates(items: &[Value]) -> bool {
    for (index, item) in items.iter().enumerate() {
        if items[..index].iter().any(|other| py_eq(other, item)) {
            return true;
        }
    }
    false
}

pub fn validate_escalation_record(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "escalation");
    if !eq_text(doc.get("schema"), contracts::ESCALATION_SCHEMA) {
        return errors;
    }
    let decision = text_of(doc.get("decision"));
    if !DECISIONS.contains(&decision.as_str()) {
        errors.push(error(
            "ENUM",
            "decision",
            format!("must be one of: {}", DECISIONS.join(", ")),
        ));
    }
    if decision == "accept_with_gap" && stripped(doc.get("next_action")).is_empty() {
        errors.push(error(
            "GAP_NEEDS_ACTION",
            "next_action",
            "accept_with_gap still needs a tracked next action",
        ));
    }
    errors
}

pub fn validate_agent_e2e_run(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "agent_e2e");
    if !eq_text(doc.get("schema"), contracts::AGENT_E2E_SCHEMA) {
        return errors;
    }
    let started = instant_of_text(doc.get("started_at"));
    let finished = instant_of_text(doc.get("finished_at"));
    if let (Some(started), Some(finished)) = (started, finished) {
        if finished < started {
            errors.push(error(
                "TIME_ORDER",
                "finished_at",
                "finished_at is earlier than started_at",
            ));
        }
    }
    let outcome = text_of(doc.get("outcome"));
    let evidence = doc.get("evidence");
    let review = doc.get("human_review");
    let defects = py_list(doc.get("defect_ids"));
    check_unique(
        defects.iter().map(|value| py::as_str(Some(value))),
        "defect_ids",
        &mut errors,
    );
    if outcome != "REVIEW_REQUIRED" {
        for field in ["reviewed_by", "reviewed_at"] {
            if matches!(map_get(review, field), Some(Value::Null)) {
                errors.push(error(
                    "TYPE",
                    format!("human_review.{field}"),
                    "expected string, got NoneType",
                ));
            }
        }
    }
    if outcome != "REVIEW_REQUIRED" && map_get(review, "minutes").is_none() {
        errors.push(error(
            "REQUIRED",
            "human_review.minutes",
            "missing required field",
        ));
    }
    if outcome == "REVIEW_REQUIRED" {
        if !py::truthy(map_get(evidence, "deliverable_refs")) {
            errors.push(error(
                "REVIEW_REQUIRED_WITHOUT_DELIVERABLE",
                "evidence.deliverable_refs",
                "REVIEW_REQUIRED requires at least one deliverable awaiting acceptance",
            ));
        }
        if !is_false(map_get(review, "accepted")) {
            errors.push(error(
                "REVIEW_REQUIRED_ACCEPTANCE_CONFLICT",
                "human_review.accepted",
                "REVIEW_REQUIRED requires human_review.accepted=false",
            ));
        }
    }
    if outcome == "REAL_SUCCESS" {
        if !eq_text(doc.get("input_class"), "real_authorized") {
            errors.push(error(
                "SYNTHETIC_NOT_REAL_SUCCESS",
                "input_class",
                "REAL_SUCCESS requires authorized real inputs",
            ));
        }
        if !is_true(map_get(review, "accepted")) {
            errors.push(error(
                "SUCCESS_WITHOUT_HUMAN_ACCEPTANCE",
                "human_review.accepted",
                "REAL_SUCCESS requires named human acceptance",
            ));
        }
        if !py::truthy(map_get(evidence, "deliverable_refs")) {
            errors.push(error(
                "SUCCESS_WITHOUT_DELIVERABLE",
                "evidence.deliverable_refs",
                "REAL_SUCCESS requires at least one final deliverable",
            ));
        }
        if !defects.is_empty() {
            errors.push(error(
                "SUCCESS_WITH_OPEN_DEFECTS",
                "defect_ids",
                "REAL_SUCCESS cannot carry unresolved defect ids",
            ));
        }
        if eq_text(doc.get("product"), "growovo") {
            if !is_true(doc.get("external_result_observed")) {
                errors.push(error(
                    "GROWOVO_EXTERNAL_RESULT_REQUIRED",
                    "external_result_observed",
                    "Growovo REAL_SUCCESS requires an independently observed external result",
                ));
            }
            if !py::truthy(map_get(evidence, "external_receipt_refs")) {
                errors.push(error(
                    "GROWOVO_RECEIPT_REQUIRED",
                    "evidence.external_receipt_refs",
                    "Growovo REAL_SUCCESS requires external receipts",
                ));
            }
        }
    }
    if outcome == "JUSTIFIED_REFUSAL" && stripped(doc.get("notes")).is_empty() {
        errors.push(error(
            "REFUSAL_NEEDS_REASON",
            "notes",
            "a justified refusal must explain the boundary or missing input",
        ));
    }
    let minutes_positive = match map_get(review, "minutes") {
        Some(Value::Number(number)) => number.as_f64().map(|value| value > 0.0).unwrap_or(false),
        _ => false,
    };
    if outcome == "HUMAN_TAKEOVER" && !minutes_positive {
        errors.push(error(
            "TAKEOVER_NEEDS_TIME",
            "human_review.minutes",
            "human takeover must record the human time spent",
        ));
    }
    if outcome == "INCORRECT_DELIVERY" && defects.is_empty() {
        errors.push(error(
            "INCORRECT_WITHOUT_DEFECT",
            "defect_ids",
            "incorrect delivery must open at least one tracked defect",
        ));
    }
    if is_true(doc.get("reuse_or_adoption_claim")) && !py::truthy(doc.get("second_task_ref")) {
        errors.push(error(
            "SECOND_TASK_REQUIRED",
            "second_task_ref",
            "a reuse or adoption claim must link a second accepted task run",
        ));
    }
    errors
}

pub fn validate_result_receipt(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "result_receipt");
    if !eq_text(doc.get("schema"), contracts::RESULT_RECEIPT_SCHEMA) {
        return errors;
    }
    let occurred = instant_of_text(doc.get("occurred_at"));
    let observed = instant_of_text(doc.get("observed_at"));
    if let (Some(occurred), Some(observed)) = (occurred, observed) {
        if observed < occurred {
            errors.push(error(
                "TIME_ORDER",
                "observed_at",
                "observed_at is earlier than occurred_at",
            ));
        }
    }
    if eq_text(doc.get("verification_state"), "verified_business_outcome") {
        let review = doc.get("human_review");
        if !matches!(review, Some(Value::Object(_))) || !is_true(map_get(review, "accepted")) {
            errors.push(error(
                "BUSINESS_OUTCOME_WITHOUT_REVIEW",
                "human_review.accepted",
                "verified_business_outcome needs a named human acceptance; an observed receipt is not a business outcome",
            ));
        }
    }
    errors
}

pub fn validate_delegated_task(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "delegated_task");
    if !eq_text(doc.get("schema"), contracts::DELEGATED_TASK_SCHEMA) {
        return errors;
    }
    let authorization = stripped(doc.get("authorization_ref"));
    let state = doc.get("state");
    let permitted =
        is_none(state) || eq_text(state, "draft") || eq_text(state, "awaiting_authorization");
    if authorization.is_empty() && !permitted {
        errors.push(error(
            "AUTH_STATE_CONFLICT",
            "state",
            format!(
                "an empty authorization_ref keeps the task in draft or awaiting_authorization, not {}",
                py::py_repr(state.unwrap_or(&Value::Null))
            ),
        ));
    }
    errors
}

pub fn validate_service_capability(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "service_capability");
    if !eq_text(doc.get("schema"), contracts::SERVICE_CAPABILITY_SCHEMA) {
        return errors;
    }
    if eq_text(doc.get("maturity"), "production_proven") && !py::truthy(doc.get("evidence_refs")) {
        errors.push(error(
            "MATURITY_WITHOUT_EVIDENCE",
            "evidence_refs",
            "production_proven requires evidence_refs; registration alone is not production proof",
        ));
    }
    errors
}

pub fn experiment_design_hash(doc: &Value) -> String {
    let mut projection = Map::new();
    for key in ["hypothesis", "design", "window", "stop_conditions"] {
        projection.insert(
            key.to_string(),
            doc.get(key).cloned().unwrap_or(Value::Null),
        );
    }
    let canonical = crate::canonical_json(&Value::Object(projection));
    crate::sha256_prefixed(canonical.as_bytes())
}

pub fn validate_experiment_contract(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "experiment");
    if !eq_text(doc.get("schema"), contracts::EXPERIMENT_SCHEMA) {
        return errors;
    }

    let design_hash = experiment_design_hash(doc);
    if !eq_text(doc.get("design_sha256"), &design_hash) {
        errors.push(error(
            "DESIGN_FINGERPRINT_MISMATCH",
            "design_sha256",
            "the fingerprint must cover hypothesis, design, window and stop_conditions",
        ));
    }

    let window = doc.get("window");
    let start = parse_instant(&text_of(map_get(window, "start")));
    let end = parse_instant(&text_of(map_get(window, "end")));
    if let (Some(start), Some(end)) = (start, end) {
        if end <= start {
            errors.push(error(
                "TIME_ORDER",
                "window.end",
                "the experiment window must end after it starts",
            ));
        }
    }
    let registered_at = parse_instant(&text_of(doc.get("registered_at")));

    let design = doc.get("design");
    let arms: Vec<Value> = py_list(map_get(design, "arms"))
        .into_iter()
        .filter(Value::is_object)
        .collect();
    let metrics: Vec<Value> = py_list(map_get(design, "primary_metrics"))
        .into_iter()
        .filter(Value::is_object)
        .collect();
    let arm_ids: Vec<String> = objects(&arms)
        .map(|item| text_of(item.get("arm_id")))
        .collect();
    let metric_ids: Vec<String> = objects(&metrics)
        .map(|item| text_of(item.get("metric_id")))
        .collect();
    check_unique(arm_ids.iter().cloned(), "design.arms.arm_id", &mut errors);
    check_unique(
        metric_ids.iter().cloned(),
        "design.primary_metrics.metric_id",
        &mut errors,
    );
    let arm_id_set: HashSet<&String> = arm_ids.iter().collect();
    let metric_id_set: HashSet<&String> = metric_ids.iter().collect();
    let roles: HashSet<String> = objects(&arms)
        .map(|item| text_of(item.get("role")))
        .collect();
    let has_control_treatment = roles.contains("control") && roles.contains("treatment");
    let experiment_type = text_of(map_get(design, "experiment_type"));
    if experiment_type == "controlled_trial" && !has_control_treatment {
        errors.push(error(
            "CONTROL_REQUIRED",
            "design.arms",
            "a controlled trial needs at least one control and one treatment arm",
        ));
    }
    if experiment_type == "single_arm"
        && (arms.len() != 1 || roles.len() != 1 || !roles.contains("treatment"))
    {
        errors.push(error(
            "SINGLE_ARM_CONFLICT",
            "design.arms",
            "a single-arm experiment needs exactly one treatment arm",
        ));
    }

    if is_true(doc.get("external_actions")) && !py::truthy(doc.get("authorization_refs")) {
        errors.push(error(
            "EXTERNAL_ACTION_WITHOUT_AUTHORIZATION",
            "authorization_refs",
            "external recruitment, distribution, spend or channel actions need an authorization ref",
        ));
    }

    let observations: Vec<Value> = py_list(doc.get("observations"))
        .into_iter()
        .filter(Value::is_object)
        .collect();
    let observation_ids: Vec<String> = objects(&observations)
        .map(|item| text_of(item.get("observation_id")))
        .collect();
    check_unique(
        observation_ids.iter().cloned(),
        "observations.observation_id",
        &mut errors,
    );
    let mut observation_by_id: HashMap<String, &Value> = HashMap::new();
    for item in &observations {
        let map = item.as_object().expect("filtered to objects");
        observation_by_id.insert(text_of(map.get("observation_id")), item);
    }
    let mut eligible_primary: HashSet<String> = HashSet::new();
    let mut eligible_arms: HashSet<String> = HashSet::new();
    for (index, observation) in observations.iter().enumerate() {
        let observation = observation.as_object().expect("filtered to objects");
        let path = format!("observations[{index}]");
        let arm_id = text_of(observation.get("arm_id"));
        let metric_id = text_of(observation.get("metric_id"));
        if !arm_id_set.contains(&arm_id) {
            errors.push(error(
                "UNKNOWN_ARM",
                format!("{path}.arm_id"),
                "observation references an unregistered arm",
            ));
        }
        if !metric_id_set.contains(&metric_id) {
            errors.push(error(
                "UNKNOWN_METRIC",
                format!("{path}.metric_id"),
                "observation references an unregistered primary metric",
            ));
        }
        if is_none(observation.get("value_number"))
            && stripped(observation.get("value_text")).is_empty()
        {
            errors.push(error(
                "OBSERVATION_VALUE_REQUIRED",
                path.clone(),
                "an observation needs value_number or value_text",
            ));
        }
        if is_false(observation.get("eligible"))
            && stripped(observation.get("exclusion_reason")).is_empty()
        {
            errors.push(error(
                "EXCLUSION_REASON_REQUIRED",
                format!("{path}.exclusion_reason"),
                "an excluded observation must explain why it is ineligible",
            ));
        }
        let observed_at = parse_instant(&text_of(observation.get("observed_at")));
        if let (Some(registered_at), Some(observed_at)) = (registered_at, observed_at) {
            if observed_at < registered_at {
                errors.push(error(
                    "OBSERVATION_BEFORE_REGISTRATION",
                    format!("{path}.observed_at"),
                    "a registered experiment cannot use observations from before registration",
                ));
            }
        }
        if let Some(observed_at) = observed_at {
            let before_start = start.map(|value| observed_at < value).unwrap_or(false);
            let after_end = end.map(|value| observed_at > value).unwrap_or(false);
            if before_start || after_end {
                errors.push(error(
                    "OBSERVATION_OUTSIDE_WINDOW",
                    format!("{path}.observed_at"),
                    "observation time is outside the registered experiment window",
                ));
            }
        }
        if is_true(observation.get("eligible")) && metric_id_set.contains(&metric_id) {
            eligible_primary.insert(text_of(observation.get("observation_id")));
            eligible_arms.insert(arm_id);
        }
    }

    let outcome = doc.get("outcome");
    let outcome_status = text_of(map_get(outcome, "status"));
    let causality = text_of(map_get(outcome, "causality"));
    let evidence_refs: Vec<String> = py_list(map_get(outcome, "evidence_refs"))
        .iter()
        .map(|value| py::as_str(Some(value)))
        .collect();
    check_unique(
        evidence_refs.iter().cloned(),
        "outcome.evidence_refs",
        &mut errors,
    );
    for reference in &evidence_refs {
        if !observation_by_id.contains_key(reference) {
            errors.push(error(
                "UNKNOWN_EVIDENCE",
                "outcome.evidence_refs",
                format!(
                    "outcome references unknown observation {}",
                    py::repr_str(reference)
                ),
            ));
        }
    }
    if outcome_status == "supports_hypothesis" || outcome_status == "refutes_hypothesis" {
        let cites_primary = evidence_refs
            .iter()
            .any(|reference| eligible_primary.contains(reference));
        if evidence_refs.is_empty() || !cites_primary {
            errors.push(error(
                "OUTCOME_WITHOUT_EVIDENCE",
                "outcome.evidence_refs",
                "a decisive outcome needs an eligible primary-metric observation",
            ));
        }
        let evaluator = stripped(map_get(outcome, "evaluated_by"));
        let evaluated_at = parse_instant(&text_of(map_get(outcome, "evaluated_at")));
        if evaluator.is_empty() || evaluated_at.is_none() {
            errors.push(error(
                "OUTCOME_REVIEW_REQUIRED",
                "outcome",
                "a decisive outcome needs a named evaluator and evaluation timestamp",
            ));
        }
    }
    if outcome_status == "not_evaluated" && causality != "not_claimed" {
        errors.push(error(
            "OUTCOME_CAUSALITY_CONFLICT",
            "outcome.causality",
            "an unevaluated outcome cannot claim association or causality",
        ));
    }

    if causality == "causal_supported" || causality == "causal_refuted" {
        let comparability = map_get(design, "comparability");
        let comparable = ["same_task_set", "same_acceptance_rubric", "same_budget"]
            .iter()
            .all(|field| is_true(map_get(comparability, field)));
        let design_allowed = experiment_type == "controlled_trial"
            && eq_text(map_get(design, "assignment"), "randomized")
            && has_control_treatment
            && comparable
            && arm_id_set.iter().all(|arm| eligible_arms.contains(*arm));
        if !design_allowed {
            errors.push(error(
                "CAUSAL_DESIGN_INSUFFICIENT",
                "outcome.causality",
                "causal claims need randomized comparable control/treatment arms and eligible observations in every arm",
            ));
        }
        let expected_status = if causality == "causal_supported" {
            "supports_hypothesis"
        } else {
            "refutes_hypothesis"
        };
        if outcome_status != expected_status {
            errors.push(error(
                "CAUSAL_RESULT_MISMATCH",
                "outcome.status",
                format!("{causality} requires outcome status {expected_status}"),
            ));
        }
    }
    errors
}

fn validate_task_state(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "task_state");
    if !eq_text(doc.get("schema"), contracts::TASK_STATE_SCHEMA) {
        return errors;
    }

    let mut run_ids = HashSet::new();
    let mut attempts = HashSet::new();
    let mut duplicate_run = false;
    let mut duplicate_attempt = false;
    if let Some(runs) = doc.get("runs").and_then(Value::as_array) {
        for run in runs.iter().filter(|run| run.is_object()) {
            duplicate_run |= !run_ids.insert(text_of(run.get("run_id")));
            if let Some(attempt) = run.get("attempt").and_then(Value::as_number) {
                if attempt.is_i64() || attempt.is_u64() {
                    duplicate_attempt |= !attempts.insert(attempt.to_string());
                }
            }
        }
    }
    if duplicate_run {
        errors.push(error(
            "DUPLICATE_RUN",
            "runs.run_id",
            "run_id values must be unique within a task",
        ));
    }
    if duplicate_attempt {
        errors.push(error(
            "DUPLICATE_ATTEMPT",
            "runs.attempt",
            "attempt numbers must be unique within a task",
        ));
    }
    if let Some(checkpoints) = doc.get("checkpoints").and_then(Value::as_array) {
        for (index, checkpoint) in checkpoints.iter().enumerate() {
            if checkpoint.is_object() && !run_ids.contains(&text_of(checkpoint.get("run_id"))) {
                errors.push(error(
                    "UNKNOWN_RUN",
                    format!("checkpoints[{index}].run_id"),
                    "checkpoint must point to a run in this task",
                ));
            }
        }
    }

    let status = doc.get("status").and_then(Value::as_str);
    let acceptance = doc.get("acceptance");
    let acceptance_status = map_get(acceptance, "status").and_then(Value::as_str);
    let accepted = matches!(acceptance_status, Some("accepted" | "accepted_with_gap"));
    if accepted && stripped(map_get(acceptance, "decided_by")).is_empty() {
        errors.push(error(
            "ACCEPTANCE_WITHOUT_REVIEWER",
            "acceptance.decided_by",
            "an accepted delivery needs a named reviewer",
        ));
    }
    if status == Some("delivered") && acceptance_status == Some("rejected") {
        errors.push(error(
            "REJECTED_BUT_DELIVERED",
            "status",
            "a rejected acceptance cannot leave the task delivered",
        ));
    }
    if let Some(settlement) = doc.get("settlement").and_then(Value::as_object) {
        if eq_text(settlement.get("status"), "settled") {
            if !accepted {
                errors.push(error(
                    "SETTLEMENT_WITHOUT_ACCEPTANCE",
                    "settlement.status",
                    "a settled task needs an accepted delivery",
                ));
            }
            if !settlement.contains_key("amount") || !settlement.contains_key("currency") {
                errors.push(error(
                    "SETTLEMENT_INCOMPLETE",
                    "settlement",
                    "a settled task needs amount and currency",
                ));
            }
        }
    }
    if matches!(status, Some("needs_input" | "needs_review"))
        && stripped(doc.get("blocked_reason_code")).is_empty()
    {
        errors.push(error(
            "GATE_WITHOUT_REASON",
            "blocked_reason_code",
            "a human gate needs a blocked reason code",
        ));
    }
    errors
}

pub fn validate_task_result(doc: &Value) -> Vec<Finding> {
    let mut errors = schema_errors(doc, "task_result");
    if !eq_text(doc.get("schema"), contracts::TASK_RESULT_SCHEMA) {
        return errors;
    }
    let status = text_of(doc.get("status"));
    let decision_required = is_true(doc.get("user_decision_required"));
    if decision_required != (status == "needs_decision") {
        errors.push(error(
            "DECISION_FLAG_CONFLICT",
            "user_decision_required",
            "user_decision_required must be true exactly for needs_decision",
        ));
    }
    let missing = py_list(doc.get("missing_conditions"));
    if status == "completed"
        && missing
            .iter()
            .filter_map(Value::as_object)
            .any(|item| is_true(item.get("blocking")))
    {
        errors.push(error(
            "COMPLETED_WITH_BLOCKER",
            "missing_conditions",
            "a completed task cannot retain a blocking missing condition",
        ));
    }
    if status == "partial_result"
        && !py::truthy(doc.get("completed"))
        && !py::truthy(doc.get("evidence_refs"))
    {
        errors.push(error(
            "PARTIAL_WITHOUT_RESULT",
            "completed",
            "a partial result needs completed work or evidence references",
        ));
    }
    if status == "unable_to_complete" && !py::truthy(doc.get("next_actions")) {
        errors.push(error(
            "RECOVERY_REQUIRED",
            "next_actions",
            "an unable-to-complete task needs an actionable recovery path",
        ));
    }
    errors
}

pub fn validate_document(doc: &Value, kind: &str) -> Vec<Finding> {
    let resolved = if kind.is_empty() {
        detect_kind(doc).unwrap_or("")
    } else {
        kind
    };
    if resolved.is_empty() {
        let mut schemas: Vec<&str> = contracts::KINDS
            .iter()
            .filter_map(|kind| contracts::schema_id(kind))
            .collect();
        schemas.sort_unstable();
        return vec![error(
            "UNKNOWN_SCHEMA",
            "schema",
            format!(
                "missing or unknown schema (expected one of {})",
                schemas.join(", ")
            ),
        )];
    }
    match resolved {
        "task" => validate_task_contract(doc),
        "task_state" => validate_task_state(doc),
        "trace" => validate_execution_trace(doc),
        "evidence" => validate_evidence_ledger(doc),
        "acceptance" => validate_acceptance_record(doc),
        "escalation" => validate_escalation_record(doc),
        "agent_e2e" => validate_agent_e2e_run(doc),
        "result_receipt" => validate_result_receipt(doc),
        "delegated_task" => validate_delegated_task(doc),
        "service_capability" => validate_service_capability(doc),
        "experiment" => validate_experiment_contract(doc),
        "task_result" => validate_task_result(doc),
        // The eval documents currently reuse the schema validator. Their
        // cross-document rules remain owned by the Python model until a vector
        // needs the Rust port.
        "eval_scenario" | "eval_run" | "eval_dataset" => schema_errors(doc, resolved),
        "capability_usage_v2" | "telemetry_batch" | "telemetry_consent"
        | "feedback_event" | "diagnostic_bundle" | "partner_consent" => {
            schema_errors(doc, resolved)
        }
        other => {
            let mut kinds: Vec<&str> = contracts::KINDS.to_vec();
            kinds.sort_unstable();
            vec![error(
                "UNKNOWN_KIND",
                "kind",
                format!(
                    "unknown kind {} (use {})",
                    py::repr_str(other),
                    kinds.join(", ")
                ),
            )]
        }
    }
}

// ---------------------------------------------------------------------------
// bundle
// ---------------------------------------------------------------------------

/// Recursively flag `*_at` values that carry no timezone.
pub fn time_semantics(document: &Value) -> Value {
    let mut uncertain: BTreeSet<String> = BTreeSet::new();
    walk_semantics(document, "", &mut uncertain);
    serde_json::json!({
        "status": if uncertain.is_empty() { "EXPLICIT" } else { "UNCERTAIN" },
        "timezone_assumed": if uncertain.is_empty() { Value::Null } else { Value::String("UTC".to_string()) },
        "paths": uncertain.into_iter().collect::<Vec<String>>(),
    })
}

fn walk_semantics(value: &Value, path: &str, uncertain: &mut BTreeSet<String>) {
    match value {
        Value::Object(map) => {
            for (key, item) in map {
                let child = join(path, key);
                if key.ends_with("_at") {
                    if let Value::String(text) = item {
                        if is_naive_instant(text) {
                            uncertain.insert(child.clone());
                        }
                    }
                }
                walk_semantics(item, &child, uncertain);
            }
        }
        Value::Array(items) => {
            for (index, item) in items.iter().enumerate() {
                let child = if path.is_empty() {
                    format!("[{index}]")
                } else {
                    format!("{path}[{index}]")
                };
                walk_semantics(item, &child, uncertain);
            }
        }
        _ => {}
    }
}

fn pick_escalation<'a>(
    escalations: &'a [Value],
    record: &Map<String, Value>,
    contract_id: &str,
) -> Option<&'a Value> {
    let mut best: Option<(&'a Value, String)> = None;
    for escalation in escalations {
        let Some(map) = escalation.as_object() else {
            continue;
        };
        if !eq_text(map.get("contract_id"), contract_id) {
            continue;
        }
        let target = text_of(map.get("deliverable_id"));
        if !target.is_empty() && !eq_text(record.get("deliverable_id"), &target) {
            continue;
        }
        let criterion = text_of(map.get("criterion"));
        if !criterion.is_empty() && !eq_text(record.get("criterion"), &criterion) {
            continue;
        }
        let decided_at = text_of(map.get("decided_at"));
        // Python `max` keeps the first maximal element; a tie must not replace.
        match &best {
            Some((_, best_key)) if *best_key >= decided_at => {}
            _ => best = Some((escalation, decided_at)),
        }
    }
    best.map(|(escalation, _)| escalation)
}

fn deliverable_status(
    records: &[&Value],
    escalations: &[Value],
    contract_id: &str,
    errors: &mut Vec<Finding>,
) -> &'static str {
    let mut has_gap = false;
    let mut blocked = false;
    let mut failed = false;
    for record in records {
        let map = record.as_object().expect("records are objects");
        let verdict = text_of(map.get("verdict"));
        let criterion = text_of(map.get("criterion"));
        if verdict == "NOT_APPLICABLE" || verdict == "PASS" {
            continue;
        }
        let escalation = pick_escalation(escalations, map, contract_id);
        if verdict == "FAIL" {
            let Some(escalation) = escalation else {
                errors.push(error(
                    "FAIL_WITHOUT_ESCALATION",
                    format!("acceptance[{}]", text_of(map.get("acceptance_id"))),
                    format!(
                        "FAIL on {} has no escalation record",
                        py::repr_str(&criterion)
                    ),
                ));
                failed = true;
                continue;
            };
            let expected = "failed_criterion";
            if let Some(escalation_map) = escalation.as_object() {
                if !eq_text(escalation_map.get("trigger"), expected) {
                    errors.push(error(
                        "ESCALATION_TRIGGER",
                        format!(
                            "escalation[{}].trigger",
                            text_of(escalation_map.get("escalation_id"))
                        ),
                        format!(
                            "a failed criterion needs trigger {}, got {}",
                            py::repr_str(expected),
                            py::py_repr(escalation_map.get("trigger").unwrap_or(&Value::Null))
                        ),
                    ));
                }
            }
        } else if verdict == "UNPROVEN" {
            let Some(escalation) = escalation else {
                blocked = true;
                continue;
            };
            if let Some(escalation_map) = escalation.as_object() {
                let trigger = escalation_map.get("trigger");
                let accepted = eq_text(trigger, "unproven_evidence")
                    || eq_text(trigger, "conflicting_evidence");
                if !accepted {
                    errors.push(error(
                        "ESCALATION_TRIGGER",
                        format!(
                            "escalation[{}].trigger",
                            text_of(escalation_map.get("escalation_id"))
                        ),
                        format!(
                            "unproven evidence needs trigger unproven_evidence or conflicting_evidence, got {}",
                            py::py_repr(trigger.unwrap_or(&Value::Null))
                        ),
                    ));
                }
            }
        }
        match escalation
            .and_then(Value::as_object)
            .and_then(|map| map.get("decision"))
        {
            Some(Value::String(decision)) if decision == "accept_with_gap" => has_gap = true,
            Some(Value::String(decision)) if decision == "stop" => failed = true,
            // Python reaches `escalation.get("decision")` with `escalation` set
            // to None for a record whose verdict is neither PASS,
            // NOT_APPLICABLE, FAIL nor UNPROVEN, and raises AttributeError.
            // The port treats that as blocked and the divergence is recorded in
            // `conformance/DIVERGENCES.md`.
            _ => blocked = true,
        }
    }
    // Python also inspects the verdict set here, but both of its remaining
    // branches assign `ACCEPTED`, which is the starting value.
    if failed {
        "FAILED"
    } else if blocked {
        "BLOCKED"
    } else if has_gap {
        "ACCEPTED_WITH_GAP"
    } else {
        "ACCEPTED"
    }
}

fn worst(statuses: &[&str]) -> &'static str {
    for candidate in ["FAILED", "BLOCKED", "ACCEPTED_WITH_GAP", "ACCEPTED"] {
        if statuses.contains(&candidate) {
            return candidate;
        }
    }
    "ACCEPTED"
}

pub fn validate_bundle(bundle: &Value) -> Value {
    let mut errors: Vec<Finding> = Vec::new();
    if !eq_text(bundle.get("schema"), contracts::BUNDLE_SCHEMA) {
        errors.push(error(
            "UNKNOWN_SCHEMA",
            "schema",
            format!("expected {}", contracts::BUNDLE_SCHEMA),
        ));
    }
    let sections = [
        ("task", bundle.get("task_contract")),
        ("trace", bundle.get("execution_trace")),
        ("evidence", bundle.get("evidence_ledger")),
    ];
    for (kind, doc) in sections {
        match doc {
            Some(doc @ Value::Object(_)) => errors.extend(validate_document(doc, kind)),
            _ => errors.push(error(
                "MISSING_SECTION",
                kind,
                format!("bundle section {} is missing", py::repr_str(kind)),
            )),
        }
    }

    let acceptances = match bundle.get("acceptances") {
        Some(Value::Array(_)) => py_list(bundle.get("acceptances")),
        _ => {
            errors.push(error(
                "MISSING_SECTION",
                "acceptances",
                "bundle section 'acceptances' must be a list",
            ));
            Vec::new()
        }
    };
    let escalations = match bundle.get("escalations") {
        Some(Value::Array(_)) => py_list(bundle.get("escalations")),
        _ => Vec::new(),
    };
    for (index, doc) in acceptances.iter().enumerate() {
        if !doc.is_object() {
            errors.push(error(
                "TYPE",
                format!("acceptances[{index}]"),
                "must be an object",
            ));
            continue;
        }
        errors.extend(validate_document(doc, "acceptance"));
    }
    for (index, doc) in escalations.iter().enumerate() {
        if !doc.is_object() {
            errors.push(error(
                "TYPE",
                format!("escalations[{index}]"),
                "must be an object",
            ));
            continue;
        }
        errors.extend(validate_document(doc, "escalation"));
    }

    let contract = bundle.get("task_contract");
    let trace = bundle.get("execution_trace");
    let ledger = bundle.get("evidence_ledger");
    let contract_id = text_of(map_get(contract, "contract_id"));
    let trace_id = text_of(map_get(trace, "trace_id"));
    let trace_present = trace
        .and_then(Value::as_object)
        .map(|map| !map.is_empty())
        .unwrap_or(false);
    let contract_present = contract
        .and_then(Value::as_object)
        .map(|map| !map.is_empty())
        .unwrap_or(false);
    let ledger_present = ledger
        .and_then(Value::as_object)
        .map(|map| !map.is_empty())
        .unwrap_or(false);

    if trace_present && contract_present {
        let actual = map_get(trace, "contract_id");
        if !eq_text(actual, &contract_id) {
            errors.push(error(
                "CONTRACT_MISMATCH",
                "execution_trace.contract_id",
                format!(
                    "trace belongs to {}, not {}",
                    py::py_repr(actual.unwrap_or(&Value::Null)),
                    py::repr_str(&contract_id)
                ),
            ));
        }
    }
    if ledger_present && contract_present {
        let actual = map_get(ledger, "contract_id");
        if !eq_text(actual, &contract_id) {
            errors.push(error(
                "CONTRACT_MISMATCH",
                "evidence_ledger.contract_id",
                format!(
                    "ledger belongs to {}, not {}",
                    py::py_repr(actual.unwrap_or(&Value::Null)),
                    py::repr_str(&contract_id)
                ),
            ));
        }
    }

    let deliverables = py_list(map_get(contract, "deliverables"));
    let deliverable_ids: Vec<String> = objects(&deliverables)
        .map(|item| text_of(item.get("id")))
        .collect();
    let mut criteria_by_deliverable: HashMap<String, Vec<String>> = HashMap::new();
    for item in objects(&deliverables) {
        criteria_by_deliverable.insert(
            text_of(item.get("id")),
            py_list(item.get("acceptance_criteria"))
                .iter()
                .map(|value| py::as_str(Some(value)))
                .collect(),
        );
    }
    let entries = py_list(map_get(ledger, "entries"));
    let evidence_ids: HashSet<String> = objects(&entries)
        .map(|item| text_of(item.get("evidence_id")))
        .collect();

    check_unique(
        objects(&acceptances).map(|item| text_of(item.get("acceptance_id"))),
        "acceptances.acceptance_id",
        &mut errors,
    );
    check_unique(
        objects(&escalations).map(|item| text_of(item.get("escalation_id"))),
        "escalations.escalation_id",
        &mut errors,
    );

    let mut by_deliverable: HashMap<String, Vec<&Value>> = HashMap::new();
    for deliverable_id in &deliverable_ids {
        by_deliverable.entry(deliverable_id.clone()).or_default();
    }
    for record in &acceptances {
        let Some(map) = record.as_object() else {
            continue;
        };
        let acceptance_id = text_of(map.get("acceptance_id"));
        let deliverable_id = text_of(map.get("deliverable_id"));
        if !eq_text(map.get("contract_id"), &contract_id) {
            errors.push(error(
                "CONTRACT_MISMATCH",
                format!("acceptance[{acceptance_id}].contract_id"),
                format!(
                    "record belongs to {}, not {}",
                    py::py_repr(map.get("contract_id").unwrap_or(&Value::Null)),
                    py::repr_str(&contract_id)
                ),
            ));
        }
        if !eq_text(map.get("trace_id"), &trace_id) {
            errors.push(error(
                "TRACE_MISMATCH",
                format!("acceptance[{acceptance_id}].trace_id"),
                format!(
                    "record cites trace {}, bundle has {}",
                    py::py_repr(map.get("trace_id").unwrap_or(&Value::Null)),
                    py::repr_str(&trace_id)
                ),
            ));
        }
        let Some(criteria) = criteria_by_deliverable.get(&deliverable_id) else {
            errors.push(error(
                "UNKNOWN_DELIVERABLE",
                format!("acceptance[{acceptance_id}].deliverable_id"),
                format!(
                    "{} is not in the task contract",
                    py::repr_str(&deliverable_id)
                ),
            ));
            continue;
        };
        let criterion = map.get("criterion");
        let quotes = match criterion {
            Some(Value::String(text)) => criteria.contains(text),
            _ => false,
        };
        if !quotes {
            errors.push(error(
                "CRITERION_MISMATCH",
                format!("acceptance[{acceptance_id}].criterion"),
                format!(
                    "criterion must quote one of the contract criteria for {}",
                    py::repr_str(&deliverable_id)
                ),
            ));
        }
        for reference in py_list(map.get("evidence_refs")) {
            let reference_text = py::as_str(Some(&reference));
            if !evidence_ids.contains(&reference_text) {
                errors.push(error(
                    "UNKNOWN_EVIDENCE",
                    format!("acceptance[{acceptance_id}].evidence_refs"),
                    format!("evidence {} is not in the ledger", py::py_repr(&reference)),
                ));
            }
        }
        by_deliverable
            .entry(deliverable_id)
            .or_default()
            .push(record);
    }

    for escalation in &escalations {
        let Some(map) = escalation.as_object() else {
            continue;
        };
        let escalation_id = text_of(map.get("escalation_id"));
        if !eq_text(map.get("contract_id"), &contract_id) {
            errors.push(error(
                "CONTRACT_MISMATCH",
                format!("escalation[{escalation_id}].contract_id"),
                format!(
                    "escalation belongs to {}, not {}",
                    py::py_repr(map.get("contract_id").unwrap_or(&Value::Null)),
                    py::repr_str(&contract_id)
                ),
            ));
        }
        let target = text_of(map.get("deliverable_id"));
        if !target.is_empty() && !criteria_by_deliverable.contains_key(&target) {
            errors.push(error(
                "UNKNOWN_DELIVERABLE",
                format!("escalation[{escalation_id}].deliverable_id"),
                format!("{} is not in the task contract", py::repr_str(&target)),
            ));
        }
    }

    let mut deliverable_results: Vec<Value> = Vec::with_capacity(deliverable_ids.len());
    let mut statuses: Vec<&str> = Vec::with_capacity(deliverable_ids.len());
    for deliverable_id in &deliverable_ids {
        let records = by_deliverable
            .get(deliverable_id)
            .cloned()
            .unwrap_or_default();
        let status = if records.is_empty() {
            errors.push(error(
                "NO_ACCEPTANCE",
                format!("deliverables.{deliverable_id}"),
                "deliverable has no acceptance record",
            ));
            "BLOCKED"
        } else {
            deliverable_status(&records, &escalations, &contract_id, &mut errors)
        };
        statuses.push(status);
        let verdicts: BTreeSet<String> = records
            .iter()
            .map(|record| text_of(record.get("verdict")))
            .collect();
        deliverable_results.push(serde_json::json!({
            "deliverable_id": deliverable_id,
            "status": status,
            "records": records.len(),
            "verdicts": verdicts.into_iter().collect::<Vec<String>>(),
        }));
    }

    let overall = if statuses.is_empty() {
        "BLOCKED"
    } else {
        worst(&statuses)
    };
    let mut verdict = match overall {
        "FAILED" => "FAIL",
        "BLOCKED" => "BLOCKED",
        "ACCEPTED_WITH_GAP" => "PASS_WITH_GAP",
        _ => "PASS",
    };
    let reported_verdict = verdict;
    if !errors.is_empty() && (reported_verdict == "PASS" || reported_verdict == "PASS_WITH_GAP") {
        verdict = "FAIL";
    }
    let ok = errors.is_empty() && (verdict == "PASS" || verdict == "PASS_WITH_GAP");
    serde_json::json!({
        "schema": contracts::BUNDLE_SCHEMA,
        "contract_id": contract_id,
        "verdict": verdict,
        "reported_verdict": reported_verdict,
        "structural_status": if errors.is_empty() { "VALID" } else { "INVALID" },
        "deliverables": deliverable_results,
        "errors": errors.iter().map(Finding::to_json).collect::<Vec<Value>>(),
        "ok": ok,
    })
}
