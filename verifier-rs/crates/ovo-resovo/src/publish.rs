//! Resovo evidence-backed research publication, editorial state machine, URL domain whitelist,
//! direct-polish numeric parity, visual deck blueprint compiler, and HTML report/deck exporters
//! (absorbed from Folovo's research & publication side).
use ovo_engine::{atomic_write, utc_now_iso8601, ExperienceLibrary};
use ovo_verify_core::{canonical_json, sha256_prefixed};
use regex_lite::Regex;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;

fn has_any(hay: &str, needles: &[&str]) -> bool {
    needles.iter().any(|n| hay.contains(n))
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

/// Parse user content request into ALL requested deliverables and excluded intents.
/// Marked `advisory_only: true` so the Host AI retains final semantic authority.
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

/// Pure-Rust self-contained Markdown -> safe editorial HTML exporter with URL whitelist check.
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
    slides: &[(String, Vec<String>)],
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

/// Single-call intent routing + source & draft-body URL domain whitelist precheck (`compile-pack`).
pub fn compile_pack(
    prompt: &str,
    draft_text: &str,
    source_urls: &[String],
    allowed_domains: &[String],
) -> Value {
    let route = route_multi_intent(prompt);
    let url_check = check_url_whitelist(source_urls, draft_text, allowed_domains);
    let hygiene = if draft_text.trim().is_empty() {
        json!({"status": "PASS", "findings": []})
    } else {
        check_draft_hygiene(draft_text)
    };
    let urls_ok = url_check["status"] == "PASS";
    let hygiene_ok = hygiene["status"] == "PASS";
    let formal_ready = urls_ok && hygiene_ok;
    let intent = route["primary_intent"]
        .as_str()
        .map(Value::from)
        .unwrap_or(Value::Null);
    json!({
        "status": if formal_ready { "PASS" } else { "FAIL" },
        "formal_ready": formal_ready,
        "intent": intent,
        "deliverables": route["deliverables"],
        "excluded_intents": route["excluded_intents"],
        "needs_clarification": route["needs_clarification"],
        "rejected_sources": url_check["rejected_sources"],
        "rejected_body_urls": url_check["rejected_body_urls"],
        "hygiene_findings": hygiene["findings"],
        "advisory_routing": route,
    })
}

/// Multi-platform research briefing adaptation (preserved for legacy compatibility alongside `ovo_adovo::adapt_multi_platform`).
pub fn adapt_multi_platform(draft: &str, platforms: &[String]) -> Value {
    let char_len = draft.chars().count();
    let has_heading = draft.lines().any(|l| l.trim_start().starts_with('#'));
    let has_url = draft.contains("http://") || draft.contains("https://");
    let mut results = Vec::new();

    for p in platforms {
        let key = p.trim().to_ascii_lowercase();
        let mut issues = Vec::new();
        let (max_chars, min_chars, policy_note) = match key.as_str() {
            "x" | "twitter" => (280, 10, "Keep single post <=280 chars or split into thread; consider link placement separately"),
            "xiaohongshu" | "xhs" => (1000, 120, "Lead with concrete title hook + scannable paragraphs; avoid raw external URLs"),
            "zhihu" => (20000, 300, "Structured argument with explicit sources and counter-arguments"),
            "wechat_mp" | "wechat" | "mp" => (15000, 400, "Editorial structure with section headers and source attribution block"),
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

/// Compile structured slides into a `ovo.deck-review/1`-compatible visual deck blueprint.
pub fn compile_visual_deck_spec(title: &str, slides: &[Value], theme: &str) -> Value {
    let mut pages = Vec::new();
    let palette = if theme.eq_ignore_ascii_case("light") {
        json!({"bg": "#FFFFFF", "fg": "#111111", "accent": "#2563EB", "muted": "#6B7280"})
    } else {
        json!({"bg": "#0E0F12", "fg": "#F5F6F8", "accent": "#3B82F6", "muted": "#9CA3AF"})
    };
    for (i, s) in slides.iter().enumerate() {
        let pno = i + 1;
        let heading = s.get("heading").and_then(Value::as_str).unwrap_or("");
        let claim = s.get("claim").and_then(Value::as_str).unwrap_or(heading);
        let role = s.get("role").and_then(Value::as_str).unwrap_or(if i == 0 { "cover" } else { "argument" });
        let bullets: Vec<String> = s
            .get("bullets")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        let body_text = format!("{heading} {}", bullets.join(" "));
        pages.push(json!({
            "label": format!("p{pno}"),
            "role": role,
            "theme": if theme.eq_ignore_ascii_case("light") { "light" } else { "dark" },
            "component": if i == 0 { "hero_cover" } else { "bullet_card" },
            "title": heading,
            "claim": claim,
            "text": body_text,
            "title_font": 44,
            "body_font": 22,
            "geometry": {"fill_ratio": 0.62, "center_offset": 0.0, "overflow": false},
            "blocks": [
                {"role": "title", "x": 0.06, "y": 0.08, "w": 0.88, "h": 0.14, "font_size": 44},
                {"role": "text", "x": 0.06, "y": 0.28, "w": 0.88, "h": 0.54, "font_size": 22},
                {"role": "footer", "x": 0.06, "y": 0.90, "w": 0.88, "h": 0.06}
            ],
            "items": bullets,
        }));
    }
    json!({
        "schema": "ovo.deck-review/1",
        "title": title,
        "mode": "creative",
        "canvas": {"width": 1600, "height": 900},
        "palette": palette,
        "pages": pages,
    })
}

/// Report & research asset manifest with SHA-256 digests and URL whitelist enforcement.
pub fn build_content_asset_manifest(assets: &[Value], allowed_domains: &[String]) -> Value {
    let mut entries = Vec::new();
    let mut failures = Vec::new();

    for (i, a) in assets.iter().enumerate() {
        let fallback_id = format!("asset_{i}");
        let id = a.get("id").and_then(Value::as_str).unwrap_or(&fallback_id);
        let content = a.get("content").and_then(Value::as_str).unwrap_or("");
        let kind = a.get("kind").and_then(Value::as_str).unwrap_or("article");
        let sources: Vec<String> = a
            .get("source_urls")
            .and_then(Value::as_array)
            .map(|arr| arr.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        let wl = check_url_whitelist(&sources, content, allowed_domains);
        if wl["status"] != "PASS" {
            failures.push(json!({"id": id, "reason": "URL_WHITELIST_VIOLATION", "details": wl}));
        }
        let digest = sha256_prefixed(content.as_bytes());
        entries.push(json!({
            "id": id,
            "kind": kind,
            "sha256": digest,
            "bytes": content.len(),
            "source_count": sources.len(),
            "url_check": wl["status"],
        }));
    }
    let manifest = json!({
        "schema": "folovo.asset-manifest/1",
        "status": if failures.is_empty() { "PASS" } else { "FAIL" },
        "asset_count": entries.len(),
        "assets": entries,
        "failures": failures,
    });
    let digest = sha256_prefixed(canonical_json(&manifest).as_bytes());
    let mut out = manifest;
    out.as_object_mut().unwrap().insert("manifest_digest".into(), json!(digest));
    out
}

pub fn plan_content_retainer_cycle(backlog: &[Value], slots_per_week: usize, already_published: &[String]) -> Value {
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

pub fn check_polish_numeric_parity(source_text: &str, polished_text: &str) -> Value {
    let num_re = Regex::new(r"\d+(?:[.,]\d+)*%?").unwrap();
    let extract = |s: &str| -> BTreeMap<String, usize> {
        let mut counts = BTreeMap::new();
        for m in num_re.find_iter(s) {
            let norm = m.as_str().replace(',', "");
            *counts.entry(norm).or_default() += 1;
        }
        counts
    };
    let src_nums = extract(source_text);
    let pol_nums = extract(polished_text);
    let mut dropped = Vec::new();
    let mut added = Vec::new();

    for (k, &sc) in &src_nums {
        let pc = pol_nums.get(k).copied().unwrap_or(0);
        if pc < sc {
            dropped.push(json!({"number": k, "source_count": sc, "polished_count": pc}));
        }
    }
    for (k, &pc) in &pol_nums {
        let sc = src_nums.get(k).copied().unwrap_or(0);
        if pc > sc {
            added.push(json!({"number": k, "source_count": sc, "polished_count": pc}));
        }
    }
    let ok = dropped.is_empty() && added.is_empty();
    json!({
        "status": if ok { "PASS" } else { "FAIL" },
        "parity_ok": ok,
        "dropped_numbers": dropped,
        "added_numbers": added,
    })
}

fn required_evidence_floor(intent: &str) -> (usize, usize, bool) {
    match intent.trim().to_ascii_lowercase().as_str() {
        "polish" => (0, 0, false),
        "news" | "take" => (2, 1, false),
        "article" => (4, 3, false),
        "deck" => (6, 4, true),
        "report" => (8, 5, true),
        _ => (4, 3, false),
    }
}

pub fn start_editorial_project(
    dir: &Path,
    project_id: &str,
    intent: &str,
    title: &str,
    source_draft: &str,
) -> Result<Value, String> {
    fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    let draft_sha = sha256_prefixed(source_draft.as_bytes());
    atomic_write(&dir.join("source-seed.md"), source_draft.as_bytes())?;
    atomic_write(&dir.join("draft.md"), source_draft.as_bytes())?;
    if !dir.join("items.jsonl").exists() {
        fs::write(dir.join("items.jsonl"), b"").map_err(|e| e.to_string())?;
    }
    let host_ctx = json!({
        "schema": "folovo.host-context/2",
        "project_id": project_id,
        "revision": 1,
        "sections": {},
        "updated_at": utc_now_iso8601(),
    });
    atomic_write(
        &dir.join("host-context.json"),
        serde_json::to_string_pretty(&host_ctx).unwrap().as_bytes(),
    )?;
    let state = json!({
        "schema": "folovo.production-plan/1",
        "project_id": project_id,
        "intent": intent.trim().to_ascii_lowercase(),
        "title": title,
        "content_revision": 1,
        "draft_sha256": draft_sha,
        "approval": Value::Null,
        "approval_invalidated_by_edit": false,
        "created_at": utc_now_iso8601(),
    });
    atomic_write(
        &dir.join("project.json"),
        serde_json::to_string_pretty(&state).unwrap().as_bytes(),
    )?;
    Ok(state)
}

pub fn add_project_evidence(
    dir: &Path,
    item_id: &str,
    url: &str,
    origin_cluster: &str,
    is_official: bool,
    summary: &str,
) -> Result<Value, String> {
    let rec = json!({
        "id": item_id.trim(),
        "url": url.trim(),
        "origin_cluster": if origin_cluster.trim().is_empty() { url.trim() } else { origin_cluster.trim() },
        "is_official": is_official,
        "summary": summary.trim(),
        "added_at": utc_now_iso8601(),
    });
    let mut f = OpenOptions::new()
        .create(true)
        .append(true)
        .open(dir.join("items.jsonl"))
        .map_err(|e| e.to_string())?;
    writeln!(f, "{}", serde_json::to_string(&rec).unwrap()).map_err(|e| e.to_string())?;
    editorial_project_status(dir)
}

pub fn mutate_project_context(
    dir: &Path,
    op: &str,
    section: &str,
    content: &str,
) -> Result<Value, String> {
    let state_raw = fs::read_to_string(dir.join("project.json"))
        .map_err(|e| format!("read project.json: {e}"))?;
    let mut state: Value = serde_json::from_str(&state_raw).map_err(|e| e.to_string())?;
    let ctx_raw = fs::read_to_string(dir.join("host-context.json"))
        .map_err(|e| format!("read host-context.json: {e}"))?;
    let mut ctx: Value = serde_json::from_str(&ctx_raw).map_err(|e| e.to_string())?;

    let op_low = op.trim().to_ascii_lowercase();
    if section.eq_ignore_ascii_case("draft") {
        let prev_draft = fs::read_to_string(dir.join("draft.md")).unwrap_or_default();
        let next_draft = match op_low.as_str() {
            "replace" => content.to_string(),
            "patch" => {
                if prev_draft.is_empty() {
                    content.to_string()
                } else {
                    format!("{prev_draft}\n{content}")
                }
            }
            "remove" => String::new(),
            other => return Err(format!("unsupported context op '{other}' (expected patch|replace|remove)")),
        };
        atomic_write(&dir.join("draft.md"), next_draft.as_bytes())?;
    } else {
        let secs = ctx["sections"].as_object_mut().ok_or("invalid sections map")?;
        match op_low.as_str() {
            "replace" => {
                secs.insert(section.to_string(), json!(content));
            }
            "patch" => {
                let prev = secs.get(section).and_then(Value::as_str).unwrap_or("");
                let merged = if prev.is_empty() {
                    content.to_string()
                } else {
                    format!("{prev}\n{content}")
                };
                secs.insert(section.to_string(), json!(merged));
            }
            "remove" => {
                secs.remove(section);
            }
            other => return Err(format!("unsupported context op '{other}' (expected patch|replace|remove)")),
        }
    }

    let next_rev = state["content_revision"].as_u64().unwrap_or(1) + 1;
    ctx["revision"] = json!(next_rev);
    ctx["updated_at"] = json!(utc_now_iso8601());
    atomic_write(
        &dir.join("host-context.json"),
        serde_json::to_string_pretty(&ctx).unwrap().as_bytes(),
    )?;

    let draft_now = fs::read_to_string(dir.join("draft.md")).unwrap_or_default();
    let combined_bytes = format!("{}\n---CTX---\n{}", draft_now, serde_json::to_string(&ctx["sections"]).unwrap());
    let next_sha = sha256_prefixed(combined_bytes.as_bytes());
    let had_approval = !state["approval"].is_null();

    state["content_revision"] = json!(next_rev);
    state["draft_sha256"] = json!(next_sha);
    if had_approval {
        state["approval"] = Value::Null;
        state["approval_invalidated_by_edit"] = json!(true);
    }
    atomic_write(
        &dir.join("project.json"),
        serde_json::to_string_pretty(&state).unwrap().as_bytes(),
    )?;
    Ok(state)
}

pub fn editorial_project_status(dir: &Path) -> Result<Value, String> {
    let state_raw = fs::read_to_string(dir.join("project.json"))
        .map_err(|e| format!("read project.json: {e}"))?;
    let state: Value = serde_json::from_str(&state_raw).map_err(|e| e.to_string())?;
    let intent = state["intent"].as_str().unwrap_or("article");
    let (min_items, min_origins, need_official) = required_evidence_floor(intent);

    let items_raw = fs::read_to_string(dir.join("items.jsonl")).unwrap_or_default();
    let items: Vec<Value> = items_raw
        .lines()
        .filter(|l| !l.trim().is_empty())
        .filter_map(|l| serde_json::from_str(l).ok())
        .collect();
    let origins: BTreeSet<String> = items
        .iter()
        .filter_map(|i| i.get("origin_cluster").and_then(Value::as_str).map(str::to_string))
        .collect();
    let official_count = items
        .iter()
        .filter(|i| i.get("is_official").and_then(Value::as_bool) == Some(true))
        .count();

    let mut blockers: Vec<String> = Vec::new();
    if items.len() < min_items {
        blockers.push(format!("external_items {} < floor {}", items.len(), min_items));
    }
    if origins.len() < min_origins {
        blockers.push(format!("independent_origins {} < floor {}", origins.len(), min_origins));
    }
    if need_official && official_count == 0 {
        blockers.push("missing required first-party official source".into());
    }

    let draft = fs::read_to_string(dir.join("draft.md")).unwrap_or_default();
    let hygiene = check_draft_hygiene(&draft);
    if hygiene["status"] != "PASS" {
        blockers.push("draft_hygiene_violations_present".into());
    }
    let mut polish_parity = Value::Null;
    if intent == "polish" {
        let seed = fs::read_to_string(dir.join("source-seed.md")).unwrap_or_default();
        let par = check_polish_numeric_parity(&seed, &draft);
        if par["status"] != "PASS" {
            blockers.push("polish_numeric_multiset_drift".into());
        }
        polish_parity = par;
    }

    let approved = !state["approval"].is_null()
        && state["approval"]["approved_sha256"] == state["draft_sha256"];

    Ok(json!({
        "project": state,
        "evidence_items": items.len(),
        "independent_origins": origins.len(),
        "official_sources": official_count,
        "hygiene": hygiene,
        "polish_numeric_parity": polish_parity,
        "gate_blockers": blockers,
        "approved_for_current_version": approved,
    }))
}

pub fn approve_editorial_project(dir: &Path, reviewer: &str) -> Result<Value, String> {
    if reviewer.trim().is_empty() {
        return Err("named human reviewer is required for editorial approval".into());
    }
    let status = editorial_project_status(dir)?;
    let blockers = status["gate_blockers"].as_array().cloned().unwrap_or_default();
    if !blockers.is_empty() {
        return Ok(json!({
            "status": "BLOCKED",
            "reason": "EDITORIAL_GATE_FAILED",
            "blockers": blockers,
        }));
    }
    let state_raw = fs::read_to_string(dir.join("project.json")).map_err(|e| e.to_string())?;
    let mut state: Value = serde_json::from_str(&state_raw).map_err(|e| e.to_string())?;
    let approval = json!({
        "schema": "folovo.approval-confirmation/1",
        "reviewer": reviewer.trim(),
        "approved_revision": state["content_revision"],
        "approved_sha256": state["draft_sha256"],
        "approved_at": utc_now_iso8601(),
    });
    state["approval"] = approval.clone();
    state["approval_invalidated_by_edit"] = json!(false);
    atomic_write(
        &dir.join("project.json"),
        serde_json::to_string_pretty(&state).unwrap().as_bytes(),
    )?;
    Ok(json!({
        "status": "APPROVED",
        "approval": approval,
        "project": state,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resovo_publish_visual_manifest_and_retainer() {
        let spec = compile_visual_deck_spec(
            "OVO",
            &[json!({"heading": "Intro", "bullets": ["Clean pure-Rust deterministic layout compiler with full checks."]})],
            "dark",
        );
        let review = crate::review_deck(&spec);
        assert_eq!(review["verdict"], "PASS");

        let man = build_content_asset_manifest(
            &[json!({"id": "a1", "content": "ok https://ok.example/1", "source_urls": ["https://ok.example/1"]})],
            &["ok.example".into()],
        );
        assert_eq!(man["status"], "PASS");
    }
}
