use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet};

const LEDGERS: [(&str, &str); 3] = [
    ("impact", "impact_weight"),
    ("original_retention", "original_weight"),
    ("distribution_reach", "distribution_weight"),
];

#[derive(Clone)]
struct Participant {
    id: String,
    status: String,
    disputed_ledgers: BTreeSet<String>,
    weights: [i128; 3],
}

fn integer(document: &Map<String, Value>, field: &str) -> Result<i128, String> {
    document
        .get(field)
        .and_then(Value::as_i64)
        .map(i128::from)
        .ok_or_else(|| format!("{field} must be an integer"))
}

fn nonnegative(value: i128, field: &str) -> Result<i128, String> {
    if value < 0 {
        Err(format!("{field} must be non-negative"))
    } else {
        Ok(value)
    }
}

fn expected_minor_units(currency: &str) -> i128 {
    match currency {
        "BHD" | "IQD" | "JOD" | "KWD" | "LYD" | "OMR" | "TND" => 3,
        _ => 2,
    }
}

fn allocate(pool: i128, participants: &[Participant], weight_index: usize) -> BTreeMap<String, i128> {
    let total: i128 = participants.iter().map(|row| row.weights[weight_index]).sum();
    if total == 0 {
        return participants
            .iter()
            .map(|row| (row.id.clone(), 0))
            .collect();
    }
    let mut exact: Vec<(String, i128, i128)> = participants
        .iter()
        .map(|row| {
            let numerator = pool * row.weights[weight_index];
            (row.id.clone(), numerator / total, numerator % total)
        })
        .collect();
    let remainder = pool - exact.iter().map(|row| row.1).sum::<i128>();
    exact.sort_by(|left, right| right.2.cmp(&left.2).then(left.0.cmp(&right.0)));
    for row in exact.iter_mut().take(remainder as usize) {
        row.1 += 1;
    }
    exact.into_iter().map(|(id, amount, _)| (id, amount)).collect()
}

pub fn settle(document: &Value) -> Result<Value, String> {
    let object = document.as_object().ok_or("pool input must be an object")?;
    if object.get("schema").and_then(Value::as_str) != Some("verovo.pool-settlement-input/1") {
        return Err("pool settlement input schema must be verovo.pool-settlement-input/1".into());
    }
    let settlement_id = object
        .get("settlement_id")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .trim()
        .to_string();
    let currency = object
        .get("currency")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .trim()
        .to_uppercase();
    if settlement_id.is_empty() || currency.len() != 3 || !currency.chars().all(|c| c.is_ascii_alphabetic()) {
        return Err("settlement_id and a three-letter currency are required".into());
    }
    let minor_units = nonnegative(integer(object, "minor_units")?, "minor_units")?;
    if minor_units != expected_minor_units(&currency) {
        return Err("minor_units does not match the currency".into());
    }
    let pool_minor = nonnegative(integer(object, "pool_minor")?, "pool_minor")?;
    let original_bps = nonnegative(integer(object, "original_bps")?, "original_bps")?;
    let distribution_bps = nonnegative(integer(object, "distribution_bps")?, "distribution_bps")?;
    if original_bps > 10000 || distribution_bps > 10000 || original_bps + distribution_bps > 10000 {
        return Err("original_bps + distribution_bps must not exceed 10000".into());
    }
    let raw_participants = object
        .get("participants")
        .and_then(Value::as_array)
        .ok_or("participants must be an array")?;
    let mut participants = Vec::new();
    let mut identifiers = BTreeSet::new();
    for raw in raw_participants {
        let row = raw.as_object().ok_or("participant must be an object")?;
        let id = row
            .get("participant_id")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .trim()
            .to_string();
        if id.is_empty() || !identifiers.insert(id.clone()) {
            return Err("participant_id must be unique and non-empty".into());
        }
        let mut status = row
            .get("status")
            .and_then(Value::as_str)
            .unwrap_or("verified")
            .trim()
            .to_lowercase();
        if row.get("disputed").and_then(Value::as_bool) == Some(true) {
            status = "disputed".to_string();
        }
        if !matches!(status.as_str(), "verified" | "pending" | "disputed") {
            return Err("participant status must be verified, pending or disputed".into());
        }
        let disputed_ledgers = row
            .get("disputed_ledgers")
            .and_then(Value::as_array)
            .map(|items| {
                items
                    .iter()
                    .filter_map(Value::as_str)
                    .map(str::to_string)
                    .collect::<BTreeSet<String>>()
            })
            .unwrap_or_default();
        if disputed_ledgers.iter().any(|ledger| !LEDGERS.iter().any(|(name, _)| name == ledger)) {
            return Err("disputed_ledgers contains an unknown ledger".into());
        }
        let mut weights = [0_i128; 3];
        for (index, (_, field)) in LEDGERS.iter().enumerate() {
            weights[index] = match row.get(*field) {
                Some(value) => nonnegative(
                    value.as_i64().map(i128::from).ok_or_else(|| {
                        format!("{field} must be an integer")
                    })?,
                    field,
                )?,
                None => 0,
            };
        }
        participants.push(Participant {
            id,
            status,
            disputed_ledgers,
            weights,
        });
    }
    participants.sort_by(|left, right| left.id.cmp(&right.id));

    let original_pool = pool_minor * original_bps / 10000;
    let distribution_pool = pool_minor * distribution_bps / 10000;
    let impact_pool = pool_minor - original_pool - distribution_pool;
    let pools = [impact_pool, original_pool, distribution_pool];
    let mut ledgers = Map::new();
    let mut paid_totals = [0_i128; 3];
    let mut escrow_entries = Vec::new();
    for (ledger_index, (ledger, _)) in LEDGERS.iter().enumerate() {
        let pool = pools[ledger_index];
        let weight_total: i128 = participants.iter().map(|row| row.weights[ledger_index]).sum();
        let gross = allocate(pool, &participants, ledger_index);
        let mut output_participants = Vec::new();
        for row in &participants {
            let disputed = row.status != "verified" || row.disputed_ledgers.contains(*ledger);
            let amount = gross.get(&row.id).copied().unwrap_or(0);
            let paid = if disputed { 0 } else { amount };
            paid_totals[ledger_index] += paid;
            output_participants.push(json!({
                "participant_id": row.id,
                "weight": row.weights[ledger_index],
                "gross_minor": amount,
                "paid_minor": paid,
            }));
            if disputed && amount > 0 {
                escrow_entries.push(json!({
                    "participant_id": row.id,
                    "ledger": ledger,
                    "amount_minor": amount,
                    "reason": if row.status == "verified" { "ledger_disputed".to_string() } else { row.status.clone() },
                }));
            }
        }
        if weight_total == 0 && pool > 0 {
            escrow_entries.push(json!({
                "participant_id": null,
                "ledger": ledger,
                "amount_minor": pool,
                "reason": "no_positive_weight",
            }));
        }
        ledgers.insert(
            (*ledger).to_string(),
            json!({
                "pool_minor": pool,
                "weight_total": weight_total,
                "participants": output_participants,
            }),
        );
    }
    let escrow_total: i128 = escrow_entries
        .iter()
        .map(|row| row.get("amount_minor").and_then(Value::as_i64).unwrap_or(0) as i128)
        .sum();
    let conservation: i128 = paid_totals.iter().sum::<i128>() + escrow_total;
    Ok(json!({
        "schema": "verovo.pool-settlement/1",
        "settlement_id": settlement_id,
        "status": "TRIAL",
        "currency": currency,
        "minor_units": minor_units,
        "pool_minor": pool_minor,
        "original_bps": original_bps,
        "distribution_bps": distribution_bps,
        "ledgers": ledgers,
        "escrow": {"total_minor": escrow_total, "entries": escrow_entries},
        "totals": {
            "paid_impact_minor": paid_totals[0],
            "paid_original_retention_minor": paid_totals[1],
            "paid_distribution_reach_minor": paid_totals[2],
            "escrow_minor": escrow_total,
            "conservation_minor": conservation,
        },
        "invariants": {
            "pool_conserved": conservation == pool_minor,
            "integer_minor_units": true,
            "input_order_independent": true,
            "payment_executed": false,
        },
        "boundary": "Deterministic trial allocation only. No payment, payout instruction, dispute resolution or realized saving is executed.",
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::canonical_json;
    use std::path::PathBuf;

    #[test]
    fn python_vectors_are_byte_identical() {
        let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../conformance/pool-settlement.jsonl");
        let text = std::fs::read_to_string(path).expect("pool-settlement vectors");
        for line in text.lines().filter(|line| !line.trim().is_empty()) {
            let vector: Value = serde_json::from_str(line).unwrap();
            let actual = settle(&vector["input"]).unwrap();
            assert_eq!(actual, vector["expected"], "{}", vector["name"]);
            assert_eq!(canonical_json(&actual), vector["canonical"], "{}", vector["name"]);
        }
    }

    #[test]
    fn invalid_rates_are_refused() {
        let input = json!({
            "schema": "verovo.pool-settlement-input/1",
            "settlement_id": "bad",
            "currency": "USD",
            "minor_units": 2,
            "pool_minor": 100,
            "original_bps": 9000,
            "distribution_bps": 2000,
            "participants": []
        });
        assert!(settle(&input).is_err());
    }
}
