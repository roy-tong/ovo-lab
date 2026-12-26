//! Multi-intent content routing (negation scopes + multiple deliverables),
//! strict source + draft-body URL domain whitelist enforcement, deterministic
//! `ovo.deck-review/1` layout reviewer, and pure-Rust DOCX/PPTX/PDF exporters.
pub mod deck_review;
pub mod export_office;

pub use deck_review::{diff_deck_reviews, review_deck, review_html_deck, type_floor};
pub use export_office::{
    export_markdown_to_docx_bytes, export_markdown_to_pdf_bytes, export_slides_to_pptx_bytes,
};

use ovo_engine::ExperienceLibrary;
use regex_lite::Regex;
use serde_json::{json, Value};
use std::collections::BTreeSet;

/// Parse user content request into ALL requested deliverables and excluded intents.
/// Distinguishes editing an existing document ("把这份报告润色好" -> polish) from
/// creating a brand-new deliverable ("出一份BP" -> deck), and marks results as
/// `advisory_only: true` so the Host AI retains final semantic authority.
pub fn route_multi_intent(text: &str) -> Value {
    let parsed = ExperienceLibrary::parse_intent(text);
    let mut deliverables: Vec<String> = Vec::new();
    let mut excluded: BTreeSet<String> = BTreeSet::new();

    for cl in &parsed.excluded_clauses {
        for intent in detect_intents_in_clause(cl, true) {
            excluded.insert(intent.to_string());
        }
    }
    for cl in &parsed.positive_clauses {
        for intent in detect_intents_in_clause(cl, false) {
            if !deliverables.iter().any(|d| d == intent) {
                deliverables.push(intent.to_string());
            }
        }
    }
    let excluded_vec: Vec<String> = excluded
        .into_iter()
        .filter(|e| !deliverables.iter().any(|d| d == e))
        .collect();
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
        "advisory_only": true,
        "authority": "host_ai_final",
    })
}

fn detect_intents_in_clause(clause: &str, is_excluded_clause: bool) -> Vec<&'static str> {
    let mut hits = Vec::new();
    let has_polish = has_any(
        clause,
        &[
            "润色", "改顺", "改写", "改这段", "改一下", "改短", "顺顺", "措辞", "语气",
            "修改现有", "润色好", "polish", "rephrase", "proofread",
        ],
    );
    let has_creation = has_any(
        clause,
        &[
            "写一份", "写篇", "写个", "写深度", "写文章", "出一份", "出份", "单独出",
            "做一份", "做份", "做两张", "做几张", "生成", "新建", "起草", "改成", "改为",
            "write ", "draft ", "create ", "build ", "make ",
        ],
    );
    if has_polish {
        hits.push("polish");
        // If the clause is purely editing an existing artifact (e.g. "把这份报告润色好")
        // without asking to create a new deliverable, do NOT emit the object noun as a second deliverable.
        if !is_excluded_clause && !has_creation {
            return hits;
        }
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

fn escape_html(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&#39;"),
            c => out.push(c),
        }
    }
    out
}

/// Pure-Rust self-contained Markdown → safe editorial HTML exporter with URL whitelist check.
pub fn export_markdown_to_html(
    title: &str,
    markdown: &str,
    allowed_domains: &[String],
) -> Value {
    let wl = check_url_whitelist(&[], markdown, allowed_domains);
    if wl["status"] != "PASS" {
        return json!({
            "status": "FAIL",
            "reason": "URL_WHITELIST_VIOLATION",
            "rejected_body_urls": wl["rejected_body_urls"],
            "html": Value::Null,
        });
    }
    let mut body = String::new();
    let mut in_list = false;
    let mut in_code = false;

    for raw in markdown.lines() {
        let trimmed = raw.trim_end();
        if trimmed.starts_with("```") {
            if in_list {
                body.push_str("</ul>\n");
                in_list = false;
            }
            if in_code {
                body.push_str("</code></pre>\n");
                in_code = false;
            } else {
                body.push_str("<pre><code>");
                in_code = true;
            }
            continue;
        }
        if in_code {
            body.push_str(&escape_html(trimmed));
            body.push('\n');
            continue;
        }
        if trimmed.is_empty() {
            if in_list {
                body.push_str("</ul>\n");
                in_list = false;
            }
            continue;
        }
        if let Some(h) = trimmed.strip_prefix("### ") {
            if in_list { body.push_str("</ul>\n"); in_list = false; }
            body.push_str(&format!("<h3>{}</h3>\n", escape_html(h)));
        } else if let Some(h) = trimmed.strip_prefix("## ") {
            if in_list { body.push_str("</ul>\n"); in_list = false; }
            body.push_str(&format!("<h2>{}</h2>\n", escape_html(h)));
        } else if let Some(h) = trimmed.strip_prefix("# ") {
            if in_list { body.push_str("</ul>\n"); in_list = false; }
            body.push_str(&format!("<h1>{}</h1>\n", escape_html(h)));
        } else if let Some(li) = trimmed.strip_prefix("- ").or_else(|| trimmed.strip_prefix("* ")) {
            if !in_list {
                body.push_str("<ul>\n");
                in_list = true;
            }
            body.push_str(&format!("<li>{}</li>\n", escape_html(li)));
        } else {
            if in_list { body.push_str("</ul>\n"); in_list = false; }
            body.push_str(&format!("<p>{}</p>\n", escape_html(trimmed)));
        }
    }
    if in_list { body.push_str("</ul>\n"); }
    if in_code { body.push_str("</code></pre>\n"); }

    let html = format!(
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>{}</title><style>body{{max-width:760px;margin:48px auto;padding:0 24px;font:16px/1.7 -apple-system,BlinkMacSystemFont,sans-serif;color:#111}}h1,h2,h3{{line-height:1.3}}pre{{background:#f5f5f7;padding:16px;border-radius:8px;overflow:auto}}</style></head><body>\n{body}</body></html>\n",
        escape_html(title)
    );
    json!({
        "status": "PASS",
        "title": title,
        "bytes": html.len(),
        "html": html,
    })
}

/// Self-contained 16:9 keyboard-navigable HTML slide deck exporter (zero external deps).
pub fn export_deck_html(
    title: &str,
    slides: &[(String, Vec<String>)], // (heading, bullets)
    allowed_domains: &[String],
) -> Value {
    if slides.is_empty() {
        return json!({"status": "FAIL", "reason": "EMPTY_DECK", "html": Value::Null});
    }
    let combined: String = slides
        .iter()
        .map(|(h, bs)| format!("{h}\n{}", bs.join("\n")))
        .collect::<Vec<_>>()
        .join("\n");
    let wl = check_url_whitelist(&[], &combined, allowed_domains);
    if wl["status"] != "PASS" {
        return json!({
            "status": "FAIL",
            "reason": "URL_WHITELIST_VIOLATION",
            "rejected_body_urls": wl["rejected_body_urls"],
            "html": Value::Null,
        });
    }
    let mut sections = String::new();
    let total = slides.len();
    for (i, (heading, bullets)) in slides.iter().enumerate() {
        let li: String = bullets
            .iter()
            .map(|b| format!("<li>{}</li>", escape_html(b)))
            .collect();
        let active = if i == 0 { " active" } else { "" };
        sections.push_str(&format!(
            "<section class=\"slide{active}\"><h2>{}</h2><ul>{li}</ul><footer>{} / {total}</footer></section>\n",
            escape_html(heading),
            i + 1
        ));
    }
    let html = format!(
        "<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\"><title>{}</title><style>body{{margin:0;background:#0e0f12;color:#f5f6f8;font-family:-apple-system,BlinkMacSystemFont,sans-serif}}.slide{{display:none;box-sizing:border-box;width:100vw;height:100vh;padding:8vh 8vw;flex-direction:column;justify-content:center}}.slide.active{{display:flex}}h2{{font-size:clamp(28px,4vw,52px);margin:0 0 24px}}ul{{font-size:clamp(18px,2.1vw,28px);line-height:1.6}}footer{{position:fixed;bottom:24px;right:32px;opacity:.6;font-size:14px}}</style></head><body>{sections}<script>const s=[...document.querySelectorAll('.slide')];let i=0;const show=n=>{{i=(n+s.length)%s.length;s.forEach((e,k)=>e.classList.toggle('active',k===i))}};addEventListener('keydown',e=>{{if(e.key==='ArrowRight'||e.key===' ')show(i+1);if(e.key==='ArrowLeft')show(i-1)}});</script></body></html>\n",
        escape_html(title)
    );
    json!({
        "status": "PASS",
        "title": title,
        "slides_count": total,
        "bytes": html.len(),
        "html": html,
    })
}

/// Deterministic placeholder & boundary quality gate for drafts.
pub fn check_draft_hygiene(text: &str) -> Value {
    let lower = text.to_lowercase();
    let mut findings = Vec::new();
    for marker in ["todo", "tbd", "fixme", "lorem ipsum", "【待补充】", "占位符"] {
        if lower.contains(marker) {
            findings.push(json!({"code": "PLACEHOLDER_DETECTED", "marker": marker}));
        }
    }
    if text.trim().is_empty() {
        findings.push(json!({"code": "EMPTY_DRAFT", "marker": ""}));
    }
    json!({
        "status": if findings.is_empty() { "PASS" } else { "FAIL" },
        "findings": findings,
    })
}
