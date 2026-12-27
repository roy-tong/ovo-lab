//! Resovo empirical buyer & commercial pain research module (absorbed from Askovo):
//! - Negation-aware multi-hypothesis question decomposition (`advisory_only: true`)
//! - Strict citation-closure verification & canonical 7-node spine (`scene->user->pain->need->feature->product->business`)
//! - Persisted study workspace (`00-meta`, `02-data`, `04-findings/product-reasoning.json`, `06-report/evidence-gap.md`)
//! - Orthogonal `E5` commercial transaction qualification, PSM pricing, MVP say-do gap, churn cohorts, and intel delta.
use ovo_engine::{atomic_write, utc_now_iso8601, ExperienceLibrary, Money};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;

fn has_any(haystack: &str, needles: &[&str]) -> bool {
    needles.iter().any(|n| haystack.contains(n))
}

fn detect_tracks_in_text(text: &str) -> Vec<(&'static str, &'static str, Vec<&'static str>, &'static str)> {
    let mut out = Vec::new();
    if has_any(text, &["竞品", "改版", "对手", "competitor", "rival", "redesign"]) {
        out.push((
            "competitor-change",
            "竞品与品类变化",
            vec!["desk-secondary-research", "expert-review"],
            "竞品改版改变了替代方案的价值对比",
        ));
    }
    if has_any(text, &["流失", "留存", "退订", "漏斗", "churn", "retention", "funnel"]) {
        out.push((
            "churn-and-funnel",
            "行为、流失与漏斗",
            vec!["analytics-cohort", "telemetry-monitoring"],
            "特定分群或漏斗节点出现了集中流失",
        ));
    }
    if has_any(text, &["价格", "定价", "涨价", "收费", "太贵", "price", "pricing"]) {
        out.push((
            "pricing-sensitivity",
            "定价与支付意愿",
            vec!["lost-deal-interviews", "price-elasticity-check"],
            "价格变化或价值感知错位驱动了流失",
        ));
    }
    if has_any(text, &["体验", "难用", "卡顿", "onboarding", "ux", "friction"]) {
        out.push((
            "experience-friction",
            "体验与激活摩擦",
            vec!["session-review", "qualitative-interviews"],
            "产品体验摩擦降低了激活或续费意愿",
        ));
    }
    out
}

/// Decompose a complex research question into ALL positively requested hypotheses and methods,
/// separating explicitly negated/excluded research tracks (`"没有流失问题"`, `"不研究竞品"`).
/// Marked `advisory_only: true` so the Host AI retains final semantic authority.
pub fn decompose_question(question: &str) -> Value {
    let parsed = ExperienceLibrary::parse_intent(question);
    let mut excluded_kinds: BTreeSet<&'static str> = BTreeSet::new();
    for cl in &parsed.excluded_clauses {
        for (kind, _, _, _) in detect_tracks_in_text(cl) {
            excluded_kinds.insert(kind);
        }
    }

    let mut seen_pos: BTreeSet<&'static str> = BTreeSet::new();
    let mut tracks: Vec<Value> = Vec::new();
    let mut hypotheses: Vec<String> = Vec::new();

    for cl in &parsed.positive_clauses {
        for (kind, label, methods, hyp) in detect_tracks_in_text(cl) {
            if seen_pos.insert(kind) {
                tracks.push(json!({
                    "kind": kind,
                    "label": label,
                    "methods": methods,
                }));
                hypotheses.push(hyp.to_string());
            }
        }
    }
    if tracks.is_empty() {
        tracks.push(json!({
            "kind": "exploratory-discovery",
            "label": "开放式探索研究",
            "methods": ["desk-secondary-research", "qualitative-interviews"],
        }));
        hypotheses.push("问题形态尚未收敛，先做证据盘点再收敛假设".to_string());
    }
    let excluded_vec: Vec<&str> = excluded_kinds
        .into_iter()
        .filter(|k| !seen_pos.contains(k))
        .collect();
    json!({
        "question": question,
        "tracks": tracks,
        "excluded_tracks": excluded_vec,
        "multi_track": tracks.len() > 1,
        "hypotheses": hypotheses,
        "primary_track": tracks[0]["kind"],
        "positive_clauses": parsed.positive_clauses,
        "excluded_clauses": parsed.excluded_clauses,
        "advisory_only": true,
        "authority": "host_ai_final",
    })
}

/// Strictly verify every finding citation resolves to a registered signal or source ID.
pub fn verify_study_citations(
    signal_ids: &[String],
    source_ids: &[String],
    findings: &[(String, Vec<String>)],
) -> Value {
    let known: BTreeSet<&str> = signal_ids
        .iter()
        .chain(source_ids.iter())
        .map(String::as_str)
        .collect();
    let mut missing = BTreeSet::new();
    let mut uncited_findings = Vec::new();
    for (stmt, refs) in findings {
        if refs.is_empty() {
            uncited_findings.push(stmt.clone());
            continue;
        }
        for r in refs {
            if !known.contains(r.as_str()) {
                missing.insert(r.clone());
            }
        }
    }
    let missing_vec: Vec<String> = missing.into_iter().collect();
    let formal_ready = missing_vec.is_empty() && uncited_findings.is_empty() && !findings.is_empty();
    json!({
        "status": if formal_ready { "PASS" } else { "FAIL" },
        "formal_ready": formal_ready,
        "missing_citations": missing_vec,
        "uncited_findings": uncited_findings,
        "findings_count": findings.len(),
    })
}

/// Build and validate the canonical 7-node reasoning chain:
/// `scene -> user -> pain -> need -> feature -> product -> business`.
pub fn build_seven_node_chain(
    nodes: &[(String, String, Vec<String>)],
    known_evidence_ids: &[String],
) -> Value {
    const ORDER: &[&str] = &["scene", "user", "pain", "need", "feature", "product", "business"];
    let known: BTreeSet<&str> = known_evidence_ids.iter().map(String::as_str).collect();
    let mut missing_nodes = Vec::new();
    let mut empty_nodes = Vec::new();
    let mut missing_refs = BTreeSet::new();
    let mut out_nodes = Vec::new();

    for &expected in ORDER {
        match nodes.iter().find(|(k, _, _)| k.eq_ignore_ascii_case(expected)) {
            None => missing_nodes.push(expected.to_string()),
            Some((name, stmt, refs)) => {
                if stmt.trim().is_empty() {
                    empty_nodes.push(name.clone());
                }
                for r in refs {
                    if !known.contains(r.as_str()) {
                        missing_refs.insert(r.clone());
                    }
                }
                out_nodes.push(json!({
                    "node": expected,
                    "statement": stmt,
                    "evidence_refs": refs,
                }));
            }
        }
    }
    let missing_refs_vec: Vec<String> = missing_refs.into_iter().collect();
    let ok = missing_nodes.is_empty() && empty_nodes.is_empty() && missing_refs_vec.is_empty();
    json!({
        "status": if ok { "PASS" } else { "FAIL" },
        "chain": out_nodes,
        "missing_nodes": missing_nodes,
        "empty_nodes": empty_nodes,
        "missing_evidence_refs": missing_refs_vec,
    })
}

/// Single-call read-only study delivery packer (`deliver-study`).
pub fn deliver_study_pack(
    study_id: &str,
    title: &str,
    signals: &[Value],
    citations: &[String],
    findings: &[Value],
    out_dir: Option<&Path>,
) -> Result<Value, String> {
    let signal_ids: BTreeSet<String> = signals
        .iter()
        .filter_map(|s| {
            s.get("id")
                .and_then(Value::as_str)
                .or_else(|| s.as_str())
                .map(str::trim)
                .filter(|x| !x.is_empty())
                .map(str::to_string)
        })
        .collect();
    let cit_set: BTreeSet<&str> = citations.iter().map(String::as_str).collect();
    let mut missing = BTreeSet::new();
    for f in findings {
        if let Some(arr) = f.get("evidence_refs").and_then(Value::as_array) {
            for r in arr.iter().filter_map(Value::as_str) {
                if !signal_ids.contains(r) && !cit_set.contains(r) {
                    missing.insert(r.to_string());
                }
            }
        }
    }
    let missing_vec: Vec<String> = missing.into_iter().collect();
    let mut lines = vec![
        format!("# {title}"),
        String::new(),
        format!("- Study ID: `{study_id}`"),
        format!("- Signals: {}", signals.len()),
        format!("- Verified citations: {}", citations.len()),
        format!("- Findings: {}", findings.len()),
        String::new(),
        "## Findings".to_string(),
    ];
    for (idx, f) in findings.iter().enumerate() {
        let stmt = f.get("statement").and_then(Value::as_str).unwrap_or("");
        let refs: Vec<&str> = f
            .get("evidence_refs")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).collect())
            .unwrap_or_default();
        let ref_str = if refs.is_empty() {
            "no refs".to_string()
        } else {
            refs.join(", ")
        };
        lines.push(format!("{}. {} ({})", idx + 1, stmt, ref_str));
    }
    if !missing_vec.is_empty() {
        lines.push(String::new());
        lines.push("## Citation Gaps".to_string());
        for m in &missing_vec {
            lines.push(format!("- `{m}`"));
        }
    }
    let brief_md = format!("{}\n", lines.join("\n"));
    let formal_ready = missing_vec.is_empty();
    let mut summary = json!({
        "study_id": study_id,
        "title": title,
        "signals_count": signals.len(),
        "citations_count": citations.len(),
        "findings_count": findings.len(),
        "missing_citations": missing_vec,
        "formal_ready": formal_ready,
        "status": if formal_ready { "PASS" } else { "FAIL" },
        "brief_markdown": brief_md,
        "boundary": "Checks internal reference closure only; missing citations block formal delivery. Does not verify external URLs.",
    });
    if let Some(dest) = out_dir {
        atomic_write(&dest.join("brief.md"), brief_md.as_bytes())?;
        let mut disk_doc = summary.clone();
        if let Some(obj) = disk_doc.as_object_mut() {
            obj.remove("brief_markdown");
        }
        atomic_write(
            &dest.join("delivery-summary.json"),
            serde_json::to_string_pretty(&disk_doc).unwrap().as_bytes(),
        )?;
        summary
            .as_object_mut()
            .unwrap()
            .insert("out_dir".into(), json!(dest.display().to_string()));
    }
    Ok(summary)
}

fn median_sorted(xs: &[i128]) -> i128 {
    if xs.is_empty() {
        return 0;
    }
    let mid = xs.len() / 2;
    if xs.len() % 2 == 1 {
        xs[mid]
    } else {
        (xs[mid - 1] + xs[mid]) / 2
    }
}

/// Van Westendorp / WTP validation in exact integer minor units.
pub fn analyze_pricing_validation(responses: &[Value]) -> Value {
    if responses.is_empty() {
        return json!({"status": "UNPROVEN", "reason": "NO_RESPONSES"});
    }
    let mut currencies: BTreeSet<String> = BTreeSet::new();
    let mut too_cheap = Vec::new();
    let mut bargain = Vec::new();
    let mut expensive = Vec::new();
    let mut too_expensive = Vec::new();

    for r in responses {
        let c = r.get("currency").and_then(Value::as_str).unwrap_or("USD").to_ascii_uppercase();
        currencies.insert(c);
        if let Some(v) = r.get("too_cheap_minor").and_then(Value::as_i64) { too_cheap.push(v as i128); }
        if let Some(v) = r.get("bargain_minor").and_then(Value::as_i64) { bargain.push(v as i128); }
        if let Some(v) = r.get("expensive_minor").and_then(Value::as_i64) { expensive.push(v as i128); }
        if let Some(v) = r.get("too_expensive_minor").and_then(Value::as_i64) { too_expensive.push(v as i128); }
    }
    if currencies.len() > 1 {
        return json!({
            "status": "FAIL",
            "reason": "MIXED_CURRENCIES",
            "currencies": currencies.into_iter().collect::<Vec<_>>(),
        });
    }
    let ccy = currencies.into_iter().next().unwrap_or_else(|| "USD".into());
    let scale = ovo_engine::currency_scale(&ccy);
    too_cheap.sort();
    bargain.sort();
    expensive.sort();
    too_expensive.sort();
    let low = median_sorted(&bargain);
    let high = median_sorted(&expensive);
    let status = if responses.len() < 10 { "PASS_WITH_GAP" } else { "PASS" };
    json!({
        "status": status,
        "sample_size": responses.len(),
        "sample_warning": if responses.len() < 10 { "small_sample_under_10" } else { "" },
        "currency": ccy,
        "medians": {
            "too_cheap": Money::new(median_sorted(&too_cheap), &ccy, scale).to_json(),
            "bargain": Money::new(low, &ccy, scale).to_json(),
            "expensive": Money::new(high, &ccy, scale).to_json(),
            "too_expensive": Money::new(median_sorted(&too_expensive), &ccy, scale).to_json(),
        },
        "acceptable_range_minor": [low.to_string(), high.to_string()],
    })
}

/// MVP behavioral validation comparing stated intent vs actual observed action.
pub fn evaluate_mvp_behavior(participants: &[Value], min_sample: usize) -> Value {
    let mut total = 0usize;
    let mut stated_yes = 0usize;
    let mut acted_yes = 0usize;
    let mut both_yes = 0usize;
    for p in participants {
        total += 1;
        let stated = p.get("stated_intent").and_then(Value::as_bool).unwrap_or(false);
        let acted = p.get("observed_action").and_then(Value::as_bool).unwrap_or(false);
        if stated { stated_yes += 1; }
        if acted { acted_yes += 1; }
        if stated && acted { both_yes += 1; }
    }
    if total < min_sample {
        return json!({
            "verdict": "UNPROVEN",
            "reason": "BELOW_MIN_SAMPLE",
            "sample_size": total,
            "min_sample": min_sample,
        });
    }
    let stated_rate = stated_yes as f64 / total as f64;
    let action_rate = acted_yes as f64 / total as f64;
    let say_do_gap = ((stated_rate - action_rate) * 1000.0).round() / 1000.0;
    let status = if say_do_gap >= 0.30 { "PASS_WITH_GAP" } else { "PASS" };
    json!({
        "verdict": status,
        "sample_size": total,
        "stated_intent_rate": (stated_rate * 1000.0).round() / 1000.0,
        "observed_action_rate": (action_rate * 1000.0).round() / 1000.0,
        "say_do_gap": say_do_gap,
        "converted_from_intent": both_yes,
        "say_do_warning": say_do_gap >= 0.30,
    })
}

/// Existing-product churn driver segmentation separating involuntary vs voluntary churn.
pub fn analyze_churn_cohorts(cohorts: &[Value], currency: &str) -> Value {
    let mut rows = Vec::new();
    let mut total_voluntary = 0u64;
    let mut total_involuntary = 0u64;
    let scale = ovo_engine::currency_scale(currency);

    for c in cohorts {
        let name = c.get("cohort").and_then(Value::as_str).unwrap_or("unknown");
        let active = c.get("active_start").and_then(Value::as_u64).unwrap_or(0);
        let vol = c.get("voluntary_churn").and_then(Value::as_u64).unwrap_or(0);
        let invol = c.get("involuntary_churn").and_then(Value::as_u64).unwrap_or(0);
        let mrr_lost = c.get("mrr_lost_minor").and_then(Value::as_i64).unwrap_or(0) as i128;
        total_voluntary += vol;
        total_involuntary += invol;
        let rate = if active > 0 { (vol + invol) as f64 / active as f64 } else { 0.0 };
        rows.push(json!({
            "cohort": name,
            "active_start": active,
            "voluntary_churn": vol,
            "involuntary_churn": invol,
            "churn_rate": (rate * 10000.0).round() / 10000.0,
            "mrr_lost": Money::new(mrr_lost, currency, scale).to_json(),
            "_sort_rate": rate,
        }));
    }
    rows.sort_by(|a, b| {
        b["_sort_rate"]
            .as_f64()
            .unwrap_or(0.0)
            .total_cmp(&a["_sort_rate"].as_f64().unwrap_or(0.0))
    });
    for r in &mut rows {
        if let Some(o) = r.as_object_mut() {
            o.remove("_sort_rate");
        }
    }
    json!({
        "status": "PASS",
        "cohort_count": rows.len(),
        "total_voluntary_churn": total_voluntary,
        "total_involuntary_churn": total_involuntary,
        "ranked_cohorts": rows,
    })
}

/// Continuous product intelligence delta tracker across snapshots.
pub fn build_intel_delta(prev_signals: &[Value], curr_signals: &[Value]) -> Value {
    let index = |arr: &[Value]| -> BTreeMap<String, (String, u64)> {
        let mut m = BTreeMap::new();
        for s in arr {
            if let Some(id) = s.get("id").and_then(Value::as_str) {
                let sum = s.get("summary").and_then(Value::as_str).unwrap_or("").to_string();
                let sev = s.get("severity").and_then(Value::as_u64).unwrap_or(1);
                m.insert(id.to_string(), (sum, sev));
            }
        }
        m
    };
    let prev = index(prev_signals);
    let curr = index(curr_signals);
    let mut new_sigs = Vec::new();
    let mut escalated = Vec::new();
    let mut resolved = Vec::new();
    let mut unchanged = 0usize;

    for (id, (sum, sev)) in &curr {
        match prev.get(id) {
            None => new_sigs.push(json!({"id": id, "summary": sum, "severity": sev})),
            Some((_, p_sev)) if sev > p_sev => escalated.push(json!({"id": id, "from": p_sev, "to": sev, "summary": sum})),
            Some(_) => unchanged += 1,
        }
    }
    for id in prev.keys() {
        if !curr.contains_key(id) {
            resolved.push(id.clone());
        }
    }
    json!({
        "new_signals": new_sigs,
        "escalated": escalated,
        "resolved": resolved,
        "unchanged_count": unchanged,
    })
}

fn append_jsonl(path: &Path, val: &Value) -> Result<(), String> {
    if let Some(p) = path.parent() {
        fs::create_dir_all(p).map_err(|e| e.to_string())?;
    }
    let mut f = OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .map_err(|e| format!("open {}: {e}", path.display()))?;
    writeln!(f, "{}", serde_json::to_string(val).unwrap()).map_err(|e| e.to_string())
}

fn read_jsonl(path: &Path) -> Vec<Value> {
    let Ok(raw) = fs::read_to_string(path) else {
        return Vec::new();
    };
    raw.lines()
        .filter(|l| !l.trim().is_empty())
        .filter_map(|l| serde_json::from_str::<Value>(l).ok())
        .collect()
}

pub fn init_study_workspace(
    dir: &Path,
    study_id: &str,
    question: &str,
    mode: &str,
) -> Result<Value, String> {
    for sub in ["00-meta", "01-sources", "02-data", "04-findings", "06-report"] {
        fs::create_dir_all(dir.join(sub)).map_err(|e| e.to_string())?;
    }
    let meta = json!({
        "schema": "askovo.research-context/1",
        "study_id": study_id,
        "question": question,
        "mode": if mode.trim().is_empty() { "discover" } else { mode.trim() },
        "created_at": utc_now_iso8601(),
    });
    atomic_write(
        &dir.join("00-meta/study.json"),
        serde_json::to_string_pretty(&meta).unwrap().as_bytes(),
    )?;
    if !dir.join("02-data/signals.jsonl").exists() {
        fs::write(dir.join("02-data/signals.jsonl"), b"").map_err(|e| e.to_string())?;
    }
    if !dir.join("02-data/evidence.jsonl").exists() {
        fs::write(dir.join("02-data/evidence.jsonl"), b"").map_err(|e| e.to_string())?;
    }
    Ok(meta)
}

pub fn add_study_signal(
    dir: &Path,
    signal_id: &str,
    source_family: &str,
    corpus_role: &str,
    text: &str,
) -> Result<Value, String> {
    if signal_id.trim().is_empty() || text.trim().is_empty() {
        return Err("signal_id and text must be non-empty".into());
    }
    let rec = json!({
        "id": signal_id.trim(),
        "source_family": if source_family.trim().is_empty() { "community" } else { source_family.trim() },
        "corpus_role": if corpus_role.trim().is_empty() { "open_scene" } else { corpus_role.trim() },
        "text": text.trim(),
        "captured_at": utc_now_iso8601(),
    });
    append_jsonl(&dir.join("02-data/signals.jsonl"), &rec)?;
    let all = read_jsonl(&dir.join("02-data/signals.jsonl"));
    let mut by_fam: BTreeMap<String, usize> = BTreeMap::new();
    for s in &all {
        let fam = s.get("source_family").and_then(Value::as_str).unwrap_or("unknown");
        *by_fam.entry(fam.to_string()).or_default() += 1;
    }
    let max_share = by_fam
        .values()
        .copied()
        .max()
        .map(|m| (m as f64) / (all.len().max(1) as f64))
        .unwrap_or(0.0);
    Ok(json!({
        "status": "ADDED",
        "signal": rec,
        "total_signals": all.len(),
        "dominant_source_family_share": (max_share * 1000.0).round() / 1000.0,
        "triangulation_skew_warning": all.len() >= 4 && max_share > 0.65,
    }))
}

/// Orthogonal commercial evidence qualification (`paid-transaction-claim-qualification`).
pub fn add_study_evidence(
    dir: &Path,
    evidence_id: &str,
    evidence_level: &str,
    behavior_kind: &str,
    measurement_integrity: &str,
    quote: &str,
) -> Result<Value, String> {
    if evidence_id.trim().is_empty() || quote.trim().is_empty() {
        return Err("evidence_id and verbatim quote must be non-empty".into());
    }
    let lvl = evidence_level.trim().to_ascii_uppercase();
    if !matches!(lvl.as_str(), "E0" | "E1" | "E2" | "E3" | "E4" | "E5") {
        return Err(format!("invalid evidence_level '{evidence_level}': expected E0..E5"));
    }
    let is_confirmed_commercial = behavior_kind.trim() == "commercial_transaction"
        && measurement_integrity.trim() == "confirmed_source";
    let claim_eligibility = if is_confirmed_commercial {
        "commercial"
    } else if matches!(lvl.as_str(), "E1" | "E2" | "E3" | "E4") {
        "problem_or_behavioral"
    } else {
        "descriptive_only"
    };
    let needs_requalification = lvl == "E5" && !is_confirmed_commercial;
    let effective_level = if needs_requalification { "E2".to_string() } else { lvl };

    let rec = json!({
        "id": evidence_id.trim(),
        "requested_level": evidence_level.trim().to_ascii_uppercase(),
        "evidence_level": effective_level,
        "behavior_kind": behavior_kind.trim(),
        "measurement_integrity": measurement_integrity.trim(),
        "claim_eligibility": claim_eligibility,
        "needs_requalification": needs_requalification,
        "quote": quote.trim(),
        "reviewed_at": utc_now_iso8601(),
    });
    append_jsonl(&dir.join("02-data/evidence.jsonl"), &rec)?;
    Ok(json!({
        "status": if needs_requalification { "DOWNGRADED_QUARANTINE" } else { "ADDED" },
        "record": rec,
    }))
}

pub fn save_workspace_chain(dir: &Path, nodes_doc: &Value) -> Result<Value, String> {
    let signals = read_jsonl(&dir.join("02-data/signals.jsonl"));
    let evidence = read_jsonl(&dir.join("02-data/evidence.jsonl"));
    let mut known_ids: Vec<String> = Vec::new();
    let mut commercial_ids: BTreeSet<String> = BTreeSet::new();
    for s in &signals {
        if let Some(id) = s.get("id").and_then(Value::as_str) {
            known_ids.push(id.to_string());
        }
    }
    for e in &evidence {
        if let Some(id) = e.get("id").and_then(Value::as_str) {
            known_ids.push(id.to_string());
            if e.get("claim_eligibility").and_then(Value::as_str) == Some("commercial") {
                commercial_ids.insert(id.to_string());
            }
        }
    }
    let arr = nodes_doc
        .get("nodes")
        .or(Some(nodes_doc))
        .and_then(Value::as_array)
        .ok_or("nodes JSON must contain a 'nodes' array")?;

    let mut parsed_nodes: Vec<(String, String, Vec<String>)> = Vec::new();
    let mut business_validated_without_commercial = false;
    for n in arr {
        let name = n.get("node").and_then(Value::as_str).unwrap_or("").to_string();
        let stmt = n.get("statement").and_then(Value::as_str).unwrap_or("").to_string();
        let status = n.get("status").and_then(Value::as_str).unwrap_or("hypothesis");
        let refs: Vec<String> = n
            .get("evidence_refs")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        if name.eq_ignore_ascii_case("business") && status.eq_ignore_ascii_case("validated") {
            let has_comm = refs.iter().any(|r| commercial_ids.contains(r));
            if !has_comm {
                business_validated_without_commercial = true;
            }
        }
        parsed_nodes.push((name, stmt, refs));
    }

    let mut chain_res = build_seven_node_chain(&parsed_nodes, &known_ids);
    if business_validated_without_commercial {
        chain_res["status"] = json!("FAIL");
        chain_res["commercial_qualification_error"] =
            json!("business node marked 'validated' requires >=1 confirmed commercial_transaction evidence_ref");
    }
    if chain_res["status"] == "PASS" {
        let canonical = json!({
            "schema": "askovo.decision-brief/1",
            "updated_at": utc_now_iso8601(),
            "nodes": arr,
            "chain": chain_res["chain"],
        });
        atomic_write(
            &dir.join("04-findings/product-reasoning.json"),
            serde_json::to_string_pretty(&canonical).unwrap().as_bytes(),
        )?;
    }
    Ok(chain_res)
}

/// Formal delivery gate (`evidence-gap-halt-over-report`):
/// Blocks authoritative PRD/MRD/BRD/report rendering whenever `02-data/evidence.jsonl` lacks
/// at least one `E1+` decision-grade record, writing `06-report/evidence-gap.md` instead.
pub fn deliver_workspace_formal(dir: &Path, kind: &str) -> Result<Value, String> {
    fs::create_dir_all(dir.join("06-report")).map_err(|e| e.to_string())?;
    let meta: Value = fs::read_to_string(dir.join("00-meta/study.json"))
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_else(|| json!({"study_id": "unknown", "question": ""}));
    let signals = read_jsonl(&dir.join("02-data/signals.jsonl"));
    let evidence = read_jsonl(&dir.join("02-data/evidence.jsonl"));
    let e1_plus_count = evidence
        .iter()
        .filter(|e| {
            let lvl = e.get("evidence_level").and_then(Value::as_str).unwrap_or("E0");
            matches!(lvl, "E1" | "E2" | "E3" | "E4" | "E5")
        })
        .count();

    if e1_plus_count == 0 {
        let gap_path = dir.join("06-report/evidence-gap.md");
        let gap_md = format!(
            "# Evidence Gap Halt (`{}`)\n\n- Study: `{}`\n- Raw ungraded signals: {}\n- Total evidence records: {}\n- Decision-grade (`E1+`) records: **0**\n\nFormal `{}` rendering is blocked until at least one `E1+` human-reviewed evidence record is registered in `02-data/evidence.jsonl`.\n",
            meta["study_id"].as_str().unwrap_or("study"),
            meta["question"].as_str().unwrap_or(""),
            signals.len(),
            evidence.len(),
            kind
        );
        atomic_write(&gap_path, gap_md.as_bytes())?;
        return Ok(json!({
            "status": "BLOCKED_EVIDENCE_GAP",
            "formal_ready": false,
            "kind": kind,
            "raw_signals_count": signals.len(),
            "e1_plus_evidence_count": 0,
            "gap_report": gap_path.display().to_string(),
        }));
    }

    let out_md_path = dir.join(format!("06-report/{kind}.md"));
    let mut lines = vec![
        format!("# Resovo Empirical Deliverable (`{kind}`)"),
        String::new(),
        format!("- Study ID: `{}`", meta["study_id"].as_str().unwrap_or("study")),
        format!("- Question: {}", meta["question"].as_str().unwrap_or("")),
        format!("- Decision-Grade Evidence (`E1+`): {e1_plus_count}"),
        String::new(),
        "## Verified Evidence Ledger".to_string(),
    ];
    for e in &evidence {
        lines.push(format!(
            "- `{}` [{} / {}]: {}",
            e["id"].as_str().unwrap_or(""),
            e["evidence_level"].as_str().unwrap_or("E0"),
            e["claim_eligibility"].as_str().unwrap_or("descriptive_only"),
            e["quote"].as_str().unwrap_or("")
        ));
    }
    let body = format!("{}\n", lines.join("\n"));
    atomic_write(&out_md_path, body.as_bytes())?;
    let summary = json!({
        "status": "PASS",
        "formal_ready": true,
        "kind": kind,
        "e1_plus_evidence_count": e1_plus_count,
        "deliverable_path": out_md_path.display().to_string(),
    });
    atomic_write(
        &dir.join("06-report/delivery-summary.json"),
        serde_json::to_string_pretty(&summary).unwrap().as_bytes(),
    )?;
    Ok(summary)
}

pub fn study_workspace_status(dir: &Path) -> Value {
    let meta: Value = fs::read_to_string(dir.join("00-meta/study.json"))
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or(Value::Null);
    let signals = read_jsonl(&dir.join("02-data/signals.jsonl"));
    let evidence = read_jsonl(&dir.join("02-data/evidence.jsonl"));
    let has_chain = dir.join("04-findings/product-reasoning.json").is_file();
    json!({
        "exists": !meta.is_null(),
        "meta": meta,
        "signals_count": signals.len(),
        "evidence_count": evidence.len(),
        "has_seven_node_chain": has_chain,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resovo_market_pricing_mvp_churn_and_intel() {
        let mix = analyze_pricing_validation(&[
            json!({"currency": "USD", "bargain_minor": 1000, "expensive_minor": 3000}),
            json!({"currency": "EUR", "bargain_minor": 1000, "expensive_minor": 3000}),
        ]);
        assert_eq!(mix["status"], "FAIL");
        assert_eq!(mix["reason"], "MIXED_CURRENCIES");

        let mvp = evaluate_mvp_behavior(
            &[
                json!({"stated_intent": true, "observed_action": false}),
                json!({"stated_intent": true, "observed_action": false}),
                json!({"stated_intent": true, "observed_action": true}),
                json!({"stated_intent": false, "observed_action": false}),
            ],
            4,
        );
        assert_eq!(mvp["say_do_warning"], true);

        let churn = analyze_churn_cohorts(
            &[
                json!({"cohort": "smb", "active_start": 100, "voluntary_churn": 2, "involuntary_churn": 1, "mrr_lost_minor": 3000}),
                json!({"cohort": "trial", "active_start": 50, "voluntary_churn": 10, "involuntary_churn": 0, "mrr_lost_minor": 5000}),
            ],
            "USD",
        );
        assert_eq!(churn["ranked_cohorts"][0]["cohort"], "trial");

        let delta = build_intel_delta(
            &[json!({"id": "sig1", "summary": "a", "severity": 1}), json!({"id": "sig2", "summary": "old", "severity": 2})],
            &[json!({"id": "sig1", "summary": "a", "severity": 3}), json!({"id": "sig3", "summary": "new", "severity": 2})],
        );
        assert_eq!(delta["new_signals"].as_array().unwrap().len(), 1);
        assert_eq!(delta["escalated"].as_array().unwrap().len(), 1);
        assert_eq!(delta["resolved"], json!(["sig2"]));
    }
}
