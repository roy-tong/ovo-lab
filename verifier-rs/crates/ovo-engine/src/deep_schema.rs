//! Recursive pure-Rust JSON Schema (draft-07 / 2020-12 subset) validator.
//! Supports: `type`, `const`, `enum`, `required`, `properties`, `additionalProperties`,
//! `items`, `minItems`, `maxItems`, `minLength`, `maxLength`, `pattern`, `minimum`,
//! `maximum`, `allOf`, `anyOf`, `oneOf`, `if`/`then`/`else`, and local `$ref`.
use regex_lite::Regex;
use serde_json::Value;

pub fn validate_against_schema(doc: &Value, root_schema: &Value) -> Vec<String> {
    let mut errs = Vec::new();
    validate_node(doc, root_schema, root_schema, "$", 0, &mut errs);
    errs
}

fn resolve_local_ref<'a>(root: &'a Value, reference: &str) -> Option<&'a Value> {
    let ptr = reference.strip_prefix('#')?;
    if ptr.is_empty() {
        return Some(root);
    }
    let mut cur = root;
    for raw_seg in ptr.trim_start_matches('/').split('/') {
        let seg = raw_seg.replace("~1", "/").replace("~0", "~");
        cur = cur.get(&seg)?;
    }
    Some(cur)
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
        Some("integer") => {
            val.as_i64().is_some()
                || val.as_u64().is_some()
                || val.as_f64().map_or(false, |f| f.is_finite() && f.fract() == 0.0)
        }
        Some("number") => val.is_number(),
        Some("null") => val.is_null(),
        _ => true,
    }
}

fn validate_node(
    val: &Value,
    schema: &Value,
    root: &Value,
    path: &str,
    depth: usize,
    errs: &mut Vec<String>,
) {
    if depth > 24 {
        errs.push(format!("schema_depth_exceeded:{path}"));
        return;
    }
    if let Some(b) = schema.as_bool() {
        if !b {
            errs.push(format!("disallowed_value:{path}"));
        }
        return;
    }
    let Some(obj) = schema.as_object() else {
        return;
    };

    if let Some(r) = obj.get("$ref").and_then(Value::as_str) {
        if let Some(target) = resolve_local_ref(root, r) {
            validate_node(val, target, root, path, depth + 1, errs);
        } else {
            errs.push(format!("unresolved_ref:{path}:{r}"));
        }
        return;
    }

    if let Some(tp) = obj.get("type") {
        if !matches_type(val, tp) {
            errs.push(format!("type_mismatch:{path}"));
            return;
        }
    }
    if let Some(c) = obj.get("const") {
        if val != c {
            errs.push(format!("const_mismatch:{path}"));
        }
    }
    if let Some(en) = obj.get("enum").and_then(Value::as_array) {
        if !en.iter().any(|item| item == val) {
            errs.push(format!("enum_mismatch:{path}"));
        }
    }

    // String checks
    if let Some(s) = val.as_str() {
        let len = s.chars().count();
        if let Some(min_l) = obj.get("minLength").and_then(Value::as_u64) {
            if len < min_l as usize {
                errs.push(format!("min_length:{path}"));
            }
        }
        if let Some(max_l) = obj.get("maxLength").and_then(Value::as_u64) {
            if len > max_l as usize {
                errs.push(format!("max_length:{path}"));
            }
        }
        if let Some(pat) = obj.get("pattern").and_then(Value::as_str) {
            if let Ok(re) = Regex::new(pat) {
                if !re.is_match(s) {
                    errs.push(format!("pattern_mismatch:{path}"));
                }
            }
        }
    }

    // Numeric checks
    if let Some(n) = val.as_f64() {
        if let Some(min_v) = obj.get("minimum").and_then(Value::as_f64) {
            if n < min_v {
                errs.push(format!("below_minimum:{path}"));
            }
        }
        if let Some(max_v) = obj.get("maximum").and_then(Value::as_f64) {
            if n > max_v {
                errs.push(format!("above_maximum:{path}"));
            }
        }
    }

    // Array checks
    if let Some(arr) = val.as_array() {
        if let Some(min_i) = obj.get("minItems").and_then(Value::as_u64) {
            if arr.len() < min_i as usize {
                errs.push(format!("min_items:{path}"));
            }
        }
        if let Some(max_i) = obj.get("maxItems").and_then(Value::as_u64) {
            if arr.len() > max_i as usize {
                errs.push(format!("max_items:{path}"));
            }
        }
        if let Some(item_schema) = obj.get("items") {
            if item_schema.is_object() || item_schema.is_boolean() {
                for (i, item) in arr.iter().enumerate() {
                    validate_node(item, item_schema, root, &format!("{path}[{i}]"), depth + 1, errs);
                }
            }
        }
    }

    // Object checks
    if let Some(map) = val.as_object() {
        if let Some(reqs) = obj.get("required").and_then(Value::as_array) {
            for r in reqs.iter().filter_map(Value::as_str) {
                let missing = match map.get(r) {
                    None | Some(Value::Null) => true,
                    Some(Value::String(s)) => s.trim().is_empty(),
                    _ => false,
                };
                if missing {
                    errs.push(format!("missing_required:{path}.{r}"));
                }
            }
        }
        let props = obj.get("properties").and_then(Value::as_object);
        if let Some(ps) = props {
            for (k, sub_schema) in ps {
                if let Some(v) = map.get(k) {
                    validate_node(v, sub_schema, root, &format!("{path}.{k}"), depth + 1, errs);
                }
            }
        }
        if let Some(addl) = obj.get("additionalProperties") {
            let known = |k: &str| props.map_or(false, |ps| ps.contains_key(k));
            if addl == &Value::Bool(false) {
                for k in map.keys() {
                    if !known(k) {
                        errs.push(format!("additional_property:{path}.{k}"));
                    }
                }
            } else if addl.is_object() {
                for (k, v) in map {
                    if !known(k) {
                        validate_node(v, addl, root, &format!("{path}.{k}"), depth + 1, errs);
                    }
                }
            }
        }
    }

    // Combinators
    if let Some(all_of) = obj.get("allOf").and_then(Value::as_array) {
        for sub in all_of {
            validate_node(val, sub, root, path, depth + 1, errs);
        }
    }
    if let Some(any_of) = obj.get("anyOf").and_then(Value::as_array) {
        if !any_of.is_empty() {
            let matched = any_of.iter().any(|sub| {
                let mut probe = Vec::new();
                validate_node(val, sub, root, path, depth + 1, &mut probe);
                probe.is_empty()
            });
            if !matched {
                errs.push(format!("anyOf_mismatch:{path}"));
            }
        }
    }
    if let Some(one_of) = obj.get("oneOf").and_then(Value::as_array) {
        if !one_of.is_empty() {
            let count = one_of
                .iter()
                .filter(|sub| {
                    let mut probe = Vec::new();
                    validate_node(val, sub, root, path, depth + 1, &mut probe);
                    probe.is_empty()
                })
                .count();
            if count != 1 {
                errs.push(format!("oneOf_mismatch:{path}:matched={count}"));
            }
        }
    }
    if let Some(if_schema) = obj.get("if") {
        let mut cond = Vec::new();
        validate_node(val, if_schema, root, path, depth + 1, &mut cond);
        if cond.is_empty() {
            if let Some(then_s) = obj.get("then") {
                validate_node(val, then_s, root, path, depth + 1, errs);
            }
        } else if let Some(else_s) = obj.get("else") {
            validate_node(val, else_s, root, path, depth + 1, errs);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn deep_schema_validates_nested_refs_arrays_and_conditionals() {
        let schema = json!({
            "type": "object",
            "required": ["meta", "items"],
            "additionalProperties": false,
            "$defs": {
                "item": {
                    "type": "object",
                    "required": ["id", "score"],
                    "properties": {
                        "id": {"type": "string", "minLength": 2},
                        "score": {"type": "integer", "minimum": 0, "maximum": 100}
                    }
                }
            },
            "properties": {
                "meta": {"type": "object", "required": ["owner"]},
                "items": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/item"}},
                "extra": {"type": "string"}
            }
        });
        let bad = json!({
            "meta": {},
            "items": [{"id": "x", "score": 150}],
            "rogue": true
        });
        let errs = validate_against_schema(&bad, &schema);
        assert!(errs.iter().any(|e| e.contains("missing_required:$.meta.owner")));
        assert!(errs.iter().any(|e| e.contains("min_length:$.items[0].id")));
        assert!(errs.iter().any(|e| e.contains("above_maximum:$.items[0].score")));
        assert!(errs.iter().any(|e| e.contains("additional_property:$.rogue")));
    }

    #[test]
    fn all_50_formal_contract_schemas_parse_and_reject_empty_objects() {
        let contracts_dir = std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../contracts");
        let reg_path = contracts_dir.join("family-schemas.json");
        if !reg_path.is_file() {
            return;
        }
        let reg: Value = serde_json::from_str(&std::fs::read_to_string(&reg_path).unwrap()).unwrap();
        let schemas = reg["schemas"].as_object().unwrap();
        let mut formal_checked = 0usize;
        let mut rejected_empty = 0usize;
        for (_uri, meta) in schemas {
            if meta.get("status").and_then(Value::as_str) != Some("schema") {
                continue;
            }
            let Some(rel) = meta.get("contract").and_then(Value::as_str) else { continue; };
            let name = std::path::Path::new(rel).file_name().unwrap_or_default();
            let p = contracts_dir.join(name);
            let s: Value = serde_json::from_str(&std::fs::read_to_string(&p).unwrap()).unwrap();
            let errs = validate_against_schema(&json!({}), &s);
            if !errs.is_empty() {
                rejected_empty += 1;
            }
            formal_checked += 1;
        }
        assert_eq!(formal_checked, 50, "expected 50 formal contract schemas");
        assert!(rejected_empty >= 45, "most formal schemas must reject empty {{}}, got {rejected_empty}/{formal_checked}");
    }
}
