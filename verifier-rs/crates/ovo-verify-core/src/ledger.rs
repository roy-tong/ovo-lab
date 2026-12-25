use serde_json::{json, Value};
use std::collections::BTreeSet;

pub fn verify(payload: &Value) -> Result<Value, String> {
    let object = payload.as_object().ok_or("ledger input must be an object")?;
    let empty = Vec::new();
    let events = match object.get("events") {
        Some(Value::Array(rows)) => rows,
        None => &empty,
        Some(_) => return Err("events must be an array".into()),
    };
    let genesis = object.get("genesis_hash").and_then(Value::as_str).unwrap_or("sha256:0000000000000000000000000000000000000000000000000000000000000000").to_string();
    let mut findings: Vec<String> = Vec::new();
    let mut seen_ids = BTreeSet::new();
    let mut previous = genesis.clone();
    for (index, event) in events.iter().enumerate() {
        let label = format!("event {index}");
        let Some(row) = event.as_object() else {
            findings.push(format!("{label} must be an object"));
            continue;
        };
        if row.get("schema").and_then(Value::as_str) != Some("ovo.task-event/1") {
            findings.push(format!("{label} schema must be ovo.task-event/1"));
        }
        let event_id = row.get("event_id").and_then(Value::as_str).filter(|s| !s.is_empty())
            .or_else(|| row.get("id").and_then(Value::as_str).filter(|s| !s.is_empty()));
        if let Some(event_id) = event_id {
            if !seen_ids.insert(event_id.to_string()) {
                findings.push(format!("{label} duplicate event_id"));
            }
        }
        if row.get("seq").and_then(Value::as_u64) != Some((index + 1) as u64) {
            findings.push(format!("{label} seq must be consecutive from 1"));
        }
        if row.get("prev_hash").and_then(Value::as_str) != Some(previous.as_str()) {
            findings.push(format!("{label} prev_hash does not match the previous event"));
        }
        let mut body = row.clone();
        body.remove("hash");
        let expected = crate::sha256_prefixed(&crate::canonical_json(&Value::Object(body)).into_bytes());
        if row.get("hash").and_then(Value::as_str) != Some(expected.as_str()) {
            findings.push(format!("{label} hash does not match canonical event body"));
        }
        if let Some(hash) = row.get("hash").and_then(Value::as_str) {
            if hash.len() == 71 && hash.starts_with("sha256:") && hash[7..].bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
                previous = hash.to_string();
            }
        }
    }
    if let Some(state) = object.get("state").filter(|v| !v.is_null()) {
        let expected_tail = events.last().and_then(Value::as_object).and_then(|r| r.get("hash")).and_then(Value::as_str).unwrap_or(&genesis);
        if state.get("last_event_hash").and_then(Value::as_str) != Some(expected_tail) {
            findings.push("state last_event_hash does not match the ledger tail".into());
        }
    }
    Ok(json!({
        "status": if findings.is_empty() { "PASS" } else { "FAIL" },
        "findings": findings, "events": events.len(), "tail_hash": previous,
    }))
}
