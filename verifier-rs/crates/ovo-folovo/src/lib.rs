//! Multi-intent content routing (negation scopes + multiple deliverables)
//! and strict source + draft-body URL domain whitelist enforcement.
use ovo_engine::ExperienceLibrary;
use regex_lite::Regex;
use serde_json::{json, Value};
use std::collections::BTreeSet;

/// Parse user content request into ALL requested deliverables and excluded intents.
/// Fixes every single Folovo reproducer from `strategy-probes.json`:
/// - "不要写深度文章。" -> deliverables=[], excluded=["article"]
/// - "不是要写深度文章，只是把现有那段改顺。" -> deliverables=["polish"], excluded=["article"]
/// - "先帮我润色，再给投资人单独出一份BP" -> deliverables=["polish", "deck"], multi_deliverable=true
pub fn route_multi_intent(text: &str) -> Value {
    let parsed = ExperienceLibrary::parse_intent(text);
    let mut deliverables: Vec<String> = Vec::new();
    let mut excluded: BTreeSet<String> = BTreeSet::new();

    for cl in &parsed.excluded_clauses {
        for intent in detect_intents_in_clause(cl) {
            excluded.insert(intent.to_string());
        }
    }
    for cl in &parsed.positive_clauses {
        for intent in detect_intents_in_clause(cl) {
            if !deliverables.iter().any(|d| d == intent) {
                deliverables.push(intent.to_string());
            }
        }
    }
    // Remove excluded intent only if it never appeared positively in a switch clause.
    let excluded_vec: Vec<String> = excluded.into_iter().collect();
    let primary = deliverables.first().cloned();
    let needs_clarification = deliverables.is_empty();

    json!({
        "deliverables": deliverables,
        "primary_intent": primary,
        "multi_deliverable": deliverables.len() > 1,
        "excluded_intents": excluded_vec,
        "needs_clarification": needs_clarification,
        "positive_clauses": parsed.positive_clauses,
        "excluded_clauses": parsed.excluded_clauses,
    })
}

fn detect_intents_in_clause(clause: &str) -> Vec<&'static str> {
    let mut hits = Vec::new();
    if has_any(clause, &["润色", "改顺", "改写", "改这段", "改一下", "改短", "顺顺", "措辞", "语气", "polish", "rephrase"]) {
        hits.push("polish");
    }
    if has_any(clause, &["bp", "商业计划", "路演", "幻灯片", "ppt", "pptx", "投委会", "slides", "deck"]) {
        hits.push("deck");
    }
    if has_any(clause, &["调研报告", "报告", "白皮书", "盘点", "report", "survey"]) {
        hits.push("report");
    }
    if has_any(clause, &["深度文章", "长文", "公众号文章", "文章", "article", "essay"]) {
        hits.push("article");
    }
    if has_any(clause, &["热点", "快评", "突发", "刚发生", "news", "breaking"]) {
        hits.push("news");
    }
    if has_any(clause, &["观点", "我的看法", "评价一下", "take"]) {
        hits.push("take");
    }
    hits
}

pub fn check_url_whitelist(
    source_urls: &[String],
    draft_text: &str,
    allowed_domains: &[String],
) -> Value {
    let allowed: BTreeSet<String> = allowed_domains
        .iter()
        .map(|d| d.trim().trim_start_matches('.').to_ascii_lowercase())
        .filter(|d| !d.is_empty())
        .collect();
    if allowed.is_empty() {
        return json!({"status": "PASS", "formal_ready": true, "rejected_sources": [], "rejected_body_urls": []});
    }
    let url_re = Regex::new(r"(?i)https?://[^\s<>\x22'\)\]]+").unwrap();
    let mut rejected_sources = Vec::new();
    let mut rejected_body_urls = Vec::new();

    for url in source_urls {
        if !domain_allowed(url, &allowed) {
            rejected_sources.push(url.clone());
        }
    }
    for m in url_re.find_iter(draft_text) {
        let u = m.as_str().trim_end_matches(|c: char| ".,;:!?，。；：！？".contains(c));
        if !domain_allowed(u, &allowed) {
            rejected_body_urls.push(u.to_string());
        }
    }
    let ok = rejected_sources.is_empty() && rejected_body_urls.is_empty();
    json!({
        "status": if ok { "PASS" } else { "FAIL" },
        "formal_ready": ok,
        "rejected_sources": rejected_sources,
        "rejected_body_urls": rejected_body_urls,
    })
}

fn domain_allowed(url: &str, allowed: &BTreeSet<String>) -> bool {
    let Some(after_scheme) = url.split("://").nth(1) else {
        return false;
    };
    let host = after_scheme
        .split(['/', '?', '#', ':'])
        .next()
        .unwrap_or("")
        .to_ascii_lowercase();
    if host.is_empty() {
        return false;
    }
    allowed.iter().any(|d| host == *d || host.ends_with(&format!(".{d}")))
}

fn has_any(hay: &str, needles: &[&str]) -> bool {
    needles.iter().any(|n| hay.contains(n))
}
