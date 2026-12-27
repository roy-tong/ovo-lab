//! Adovo multi-platform marketing copy adaptation, URL domain whitelist compliance,
//! placeholder hygiene, content retainer cadence planning, and unified landing-page/PDP
//! marketing compliance gate (absorbed from Folovo's marketing side).
use crate::check_pdp_gate;
use regex_lite::Regex;
use serde_json::{json, Value};
use std::collections::BTreeSet;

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

/// Check marketing source and copy/landing-page body URLs against an allowed domain whitelist.
pub fn check_marketing_url_whitelist(
    source_urls: &[String],
    copy_text: &str,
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
    for m in url_re.find_iter(copy_text) {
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

/// Deterministic placeholder & prohibited superlative compliance check for marketing copy / landers.
pub fn check_marketing_copy_hygiene(text: &str) -> Value {
    let lower = text.to_lowercase();
    let mut findings = Vec::new();
    for marker in ["todo", "tbd", "fixme", "lorem ipsum", "【待补充】", "占位符"] {
        if lower.contains(marker) {
            findings.push(json!({"code": "PLACEHOLDER_DETECTED", "marker": marker}));
        }
    }
    for banned_claim in ["100%保证治愈", "稳赚不赔", "国家级最高级", "guaranteed 100% profit"] {
        if lower.contains(banned_claim) {
            findings.push(json!({"code": "UNSUBSTANTIATED_SUPERLATIVE", "marker": banned_claim}));
        }
    }
    if text.trim().is_empty() {
        findings.push(json!({"code": "EMPTY_COPY", "marker": ""}));
    }
    json!({
        "status": if findings.is_empty() { "PASS" } else { "FAIL" },
        "findings": findings,
    })
}

/// Multi-platform ad script & organic social copy adaptation across all 11+ paid & organic channels.
pub fn adapt_multi_platform(draft: &str, platforms: &[String]) -> Value {
    let char_len = draft.chars().count();
    let has_heading = draft.lines().any(|l| l.trim_start().starts_with('#'));
    let has_url = draft.contains("http://") || draft.contains("https://");
    let mut results = Vec::new();

    for p in platforms {
        let key = p.trim().to_ascii_lowercase();
        let mut issues = Vec::new();
        let (max_chars, min_chars, policy_note) = match key.as_str() {
            "x" | "twitter" => (280, 10, "Keep single post <=280 chars or split into thread; place outbound URL in reply when appropriate"),
            "xiaohongshu" | "xhs" => (1000, 120, "Lead with concrete title hook + scannable paragraphs; avoid raw external URLs"),
            "zhihu" => (20000, 300, "Structured argument with explicit sources and counter-arguments"),
            "wechat_mp" | "wechat" | "mp" => (15000, 400, "Editorial structure with section headers and source attribution block"),
            "meta" | "instagram" => (2200, 20, "Hook in first 125 chars before 'See More'; align promise with PDP"),
            "tiktok" | "douyin" | "channels" => (1000, 15, "Spoken 3-second hook + caption <=1000 chars; avoid unverified superlatives"),
            "google" | "youtube" => (5000, 15, "Match search/intent headline tightly to landing-page H1 & price"),
            "bilibili" => (10000, 50, "Concrete demo/benchmark framing with transparent disclosure"),
            _ => (10000, 50, "Generic platform profile"),
        };
        if char_len > max_chars {
            issues.push(format!("exceeds_max_chars:{char_len}>{max_chars}"));
        }
        if char_len < min_chars {
            issues.push(format!("below_min_chars:{char_len}<{min_chars}"));
        }
        if matches!(key.as_str(), "xiaohongshu" | "xhs") && has_url {
            issues.push("external_url_discouraged_on_xiaohongshu".into());
        }
        if matches!(key.as_str(), "wechat_mp" | "wechat" | "mp") && !has_heading {
            issues.push("missing_section_headings".into());
        }
        results.push(json!({
            "platform": key,
            "status": if issues.is_empty() { "PASS" } else { "PASS_WITH_GAP" },
            "char_count": char_len,
            "max_chars": max_chars,
            "min_chars": min_chars,
            "issues": issues,
            "policy_note": policy_note,
        }));
    }
    json!({
        "draft_chars": char_len,
        "platform_count": results.len(),
        "adaptations": results,
    })
}

/// Continuous marketing & content retainer cadence planner with deduplication & owner checkpoints.
pub fn plan_content_retainer_cycle(
    backlog: &[Value],
    slots_per_week: usize,
    already_published: &[String],
) -> Value {
    let done: BTreeSet<String> = already_published.iter().map(|s| s.trim().to_lowercase()).collect();
    let mut seen = BTreeSet::new();
    let mut scheduled = Vec::new();
    let mut skipped = Vec::new();

    for item in backlog {
        let id = item.get("id").and_then(Value::as_str).unwrap_or("").trim();
        let topic = item.get("topic").and_then(Value::as_str).unwrap_or("").trim();
        let key = id.to_lowercase();
        if id.is_empty() {
            skipped.push(json!({"topic": topic, "reason": "missing_id"}));
            continue;
        }
        if done.contains(&key) {
            skipped.push(json!({"id": id, "reason": "already_published"}));
            continue;
        }
        if !seen.insert(key) {
            skipped.push(json!({"id": id, "reason": "duplicate_in_backlog"}));
            continue;
        }
        let week = (scheduled.len() / slots_per_week.max(1)) + 1;
        scheduled.push(json!({
            "id": id,
            "topic": topic,
            "week": week,
            "requires_human_review": true,
            "auto_publish": false,
        }));
    }
    json!({
        "slots_per_week": slots_per_week.max(1),
        "scheduled_count": scheduled.len(),
        "skipped_count": skipped.len(),
        "scheduled": scheduled,
        "skipped": skipped,
    })
}

/// Unified Adovo landing-page + ad copy compliance check combining:
/// 1. PDP stock, currency, price drift, and promise alignment (`check_pdp_gate`)
/// 2. Copy placeholder & superlative hygiene (`check_marketing_copy_hygiene`)
/// 3. Destination/body URL domain whitelist (`check_marketing_url_whitelist`)
pub fn check_landing_page_compliance(
    pdp: &Value,
    ad_claims: &Value,
    copy_text: &str,
    allowed_domains: &[String],
    max_price_drift_bps: i128,
) -> Value {
    let pdp_res = check_pdp_gate(pdp, ad_claims, max_price_drift_bps);
    let hygiene_res = check_marketing_copy_hygiene(copy_text);
    let url_res = check_marketing_url_whitelist(&[], copy_text, allowed_domains);
    let ok = pdp_res["status"] == "PASS"
        && hygiene_res["status"] == "PASS"
        && url_res["status"] == "PASS";
    json!({
        "status": if ok { "PASS" } else { "FAIL" },
        "allow_launch": ok,
        "pdp_gate": pdp_res,
        "copy_hygiene": hygiene_res,
        "url_whitelist": url_res,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn adovo_marketing_copy_and_landing_page_compliance() {
        let adapt = adapt_multi_platform("Short post with https://store.example/p1", &["x".into(), "xiaohongshu".into()]);
        assert_eq!(adapt["adaptations"][0]["status"], "PASS");
        assert_eq!(adapt["adaptations"][1]["status"], "PASS_WITH_GAP");

        let ok_lp = check_landing_page_compliance(
            &json!({"in_stock": true, "stock_qty": 25, "price_minor": 4900, "currency": "USD", "page_promises": ["30-day return"], "checked_at": "2026-12-27T00:00:00Z"}),
            &json!({"price_minor": 4900, "currency": "USD", "promises": ["30-day return"]}),
            "Transparent cross-border offer https://store.example/p1",
            &["store.example".into()],
            500,
        );
        assert_eq!(ok_lp["status"], "PASS");
        assert_eq!(ok_lp["allow_launch"], true);
    }
}
