//! Multi-hypothesis research decomposition and strict citation-closure checks.
use serde_json::{json, Value};
use std::collections::BTreeSet;

/// Decompose a complex research question into ALL applicable hypotheses and methods
/// (never collapsing a composite question like competitor-change + churn + pricing
/// into a single rigid route).
pub fn decompose_question(question: &str) -> Value {
    let q = question.to_lowercase();
    let mut tracks: Vec<Value> = Vec::new();
    let mut hypotheses: Vec<String> = Vec::new();

    if has_any(&q, &["竞品", "改版", "对手", "competitor", "rival", "redesign"]) {
        tracks.push(json!({
            "kind": "competitor-change",
            "label": "竞品与品类变化",
            "methods": ["desk-secondary-research", "expert-review"],
        }));
        hypotheses.push("竞品改版改变了替代方案的价值对比".to_string());
    }
    if has_any(&q, &["流失", "留存", "退订", "漏斗", "churn", "retention", "funnel"]) {
        tracks.push(json!({
            "kind": "churn-and-funnel",
            "label": "行为、流失与漏斗",
            "methods": ["analytics-cohort", "telemetry-monitoring"],
        }));
        hypotheses.push("特定分群或漏斗节点出现了集中流失".to_string());
    }
    if has_any(&q, &["价格", "定价", "涨价", "收费", "太贵", "price", "pricing"]) {
        tracks.push(json!({
            "kind": "pricing-sensitivity",
            "label": "定价与支付意愿",
            "methods": ["lost-deal-interviews", "price-elasticity-check"],
        }));
        hypotheses.push("价格变化或价值感知错位驱动了流失".to_string());
    }
    if has_any(&q, &["体验", "难用", "卡顿", "onboarding", "ux", "friction"]) {
        tracks.push(json!({
            "kind": "experience-friction",
            "label": "体验与激活摩擦",
            "methods": ["session-review", "qualitative-interviews"],
        }));
        hypotheses.push("产品体验摩擦降低了激活或续费意愿".to_string());
    }
    if tracks.is_empty() {
        tracks.push(json!({
            "kind": "exploratory-discovery",
            "label": "开放式探索研究",
            "methods": ["desk-secondary-research", "qualitative-interviews"],
        }));
        hypotheses.push("问题形态尚未收敛，先做证据盘点再收敛假设".to_string());
    }
    json!({
        "question": question,
        "tracks": tracks,
        "multi_track": tracks.len() > 1,
        "hypotheses": hypotheses,
        "primary_track": tracks[0]["kind"],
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
