use serde_json::{json, Map, Value};

const NUMERIC_FIELDS: [&str; 5] = ["input_tokens", "output_tokens", "retries", "duration_seconds", "human_minutes"];

fn invalid_number(value: &Value) -> bool {
    match value {
        Value::Number(n) => n.as_f64().map(|v| !v.is_finite() || v < 0.0).unwrap_or(true),
        _ => true,
    }
}

pub fn validate_usage(document: &Value) -> Value {
    let mut errors: Vec<String> = Vec::new();
    let Some(object) = document.as_object() else {
        return json!({"status": "FAIL", "errors": ["record must be a JSON object"]});
    };
    if object.get("schema").and_then(Value::as_str) != Some("ovo.execution-usage/1") {
        errors.push("schema must be ovo.execution-usage/1".into());
    }
    for field in ["product", "task_id"] {
        let ok = object.get(field).and_then(Value::as_str).map(|s| !s.trim().is_empty()).unwrap_or(false);
        if !ok {
            errors.push(format!("{field} must be a non-empty string"));
        }
    }
    if object.get("financialized").and_then(Value::as_bool) == Some(true) {
        errors.push("execution-usage records must not claim financialized=true without a verified vendor invoice".into());
    }
    for field in NUMERIC_FIELDS {
        if let Some(value) = object.get(field).filter(|v| !v.is_null()) {
            if invalid_number(value) {
                errors.push(format!("{field} must be a finite non-negative number"));
            }
        }
    }
    if let Some(resources) = object.get("resources").filter(|v| !v.is_null()) {
        match resources {
            Value::Object(map) => {
                for (name, value) in map {
                    if !value.is_null() && invalid_number(value) {
                        errors.push(format!("resources.{name} must be a finite non-negative number"));
                    }
                }
            }
            _ => errors.push("resources must be an object".into()),
        }
    }
    json!({"status": if errors.is_empty() { "PASS" } else { "FAIL" }, "errors": errors})
}

pub fn verify_envelope(payload: &Value) -> Result<Value, String> {
    let _ = payload.as_object().ok_or("usage input must be an object")?;
    Ok(validate_usage(payload))
}

#[allow(dead_code)]
fn _map(_: &Map<String, Value>) {}
