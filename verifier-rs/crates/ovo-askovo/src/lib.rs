//! Multi-hypothesis research decomposition (negation-aware, host-advisory)
//! and strict citation-closure checks.
use ovo_engine::ExperienceLibrary;
use serde_json::{json, Value};
use std::collections::BTreeSet;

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
    nodes: &[(String, String, Vec<String>)], // (node_name, statement, evidence_refs)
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

fn has_any(haystack: &str, needles: &[&str]) -> bool {
    needles.iter().any(|n| haystack.contains(n))
}
