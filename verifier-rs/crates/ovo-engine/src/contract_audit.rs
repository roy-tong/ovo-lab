//! Full structural & namespace auditor for `contracts/family-schemas.json` (`RS-04`).
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

pub fn audit_registry(contracts_dir: &Path) -> Value {
    let reg_path = contracts_dir.join("family-schemas.json");
    let Ok(raw) = fs::read_to_string(&reg_path) else {
        return json!({"status": "FAIL", "error": format!("missing {}", reg_path.display())});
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
            let file_name = Path::new(contract_name).file_name().unwrap_or_default();
            let cpath = contracts_dir.join(file_name);
            match fs::read_to_string(&cpath).ok().and_then(|s| serde_json::from_str::<Value>(&s).ok()) {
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
            let got = *actual_counts.get(k).unwrap_or(&0);
            if exp != got {
                errors.push(format!("counts.{k}: declared {exp} != actual {got}"));
            }
        }
    }

    json!({
        "status": if errors.is_empty() { "PASS" } else { "FAIL" },
        "total": schemas.len(),
        "counts": actual_counts,
        "errors": errors,
        "engine": "rust-native",
    })
}
