//! Full structural & namespace auditor for `contracts/family-schemas.json` (`RS-04`).
//! Portable: uses on-disk `contracts_dir` when available, otherwise falls back to
//! compile-time embedded contracts so single-binary verification works in any empty directory.
use crate::delivery_gate::{load_contract_file_raw, load_registry_raw};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::path::Path;

pub fn audit_registry(contracts_dir: &Path) -> Value {
    let Some((raw, source)) = load_registry_raw(contracts_dir) else {
        return json!({
            "status": "FAIL",
            "error": format!("missing {}", contracts_dir.join("family-schemas.json").display())
        });
    };
    let Ok(doc) = serde_json::from_str::<Value>(&raw) else {
        return json!({"status": "FAIL", "error": "family-schemas.json is not valid JSON"});
    };
    let Some(schemas) = doc.get("schemas").and_then(Value::as_object) else {
        return json!({"status": "FAIL", "error": "missing schemas map"});
    };

    let mut errors = Vec::new();
    let mut actual_counts: BTreeMap<String, usize> = BTreeMap::new();

    for (uri, entry) in schemas {
        let owner = entry.get("owner").and_then(Value::as_str).unwrap_or("");
        let status = entry.get("status").and_then(Value::as_str).unwrap_or("");
        *actual_counts.entry(status.to_string()).or_default() += 1;

        if owner == "family" && !uri.starts_with("ovo.") {
            errors.push(format!("{uri}: family owner must use ovo. prefix"));
        }
        if owner != "family" && uri.starts_with("ovo.") {
            errors.push(format!("{uri}: non-family owner '{owner}' cannot use ovo. prefix"));
        }
        if status == "schema" {
            let contract_name = entry.get("contract").and_then(Value::as_str).unwrap_or("");
            match load_contract_file_raw(contracts_dir, contract_name)
                .and_then(|s| serde_json::from_str::<Value>(&s).ok())
            {
                None => errors.push(format!("{uri}: missing or invalid contract file {contract_name}")),
                Some(cdoc) => {
                    if cdoc.get("$id").and_then(Value::as_str) != Some(uri.as_str()) {
                        errors.push(format!(
                            "{uri}: contract $id mismatch ({:?})",
                            cdoc.get("$id")
                        ));
                    }
                }
            }
        }
    }

    if let Some(declared) = doc.get("counts").and_then(Value::as_object) {
        for (k, v) in declared {
            let exp = v.as_u64().unwrap_or(0) as usize;
            let got = if k == "total" {
                schemas.len()
            } else {
                *actual_counts.get(k).unwrap_or(&0)
            };
            if exp != got {
                errors.push(format!("counts.{k}: declared {exp} != actual {got}"));
            }
        }
    }

    json!({
        "status": if errors.is_empty() { "PASS" } else { "FAIL" },
        "total": schemas.len(),
        "counts": actual_counts,
        "registry_source": source,
        "errors": errors,
        "engine": "rust-native",
    })
}
