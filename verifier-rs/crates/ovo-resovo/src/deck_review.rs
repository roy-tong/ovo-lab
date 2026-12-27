//! Deterministic pure-Rust `ovo.deck-review/1` layout & narrative reviewer,
//! matching the family thresholds in `ovo-lab/ovo_content/deck.py`.
use regex_lite::Regex;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

pub const SCHEMA: &str = "ovo.deck-review/1";
pub const CANVAS_WIDTH: f64 = 1600.0;
pub const CANVAS_HEIGHT: f64 = 900.0;
pub const TYPE_FLOOR_BODY: f64 = 18.0;
pub const TYPE_FLOOR_TITLE: f64 = 34.0;
pub const TEXT_BUDGET_MIN: usize = 40;
pub const TEXT_BUDGET_MAX: usize = 420;
pub const THEME_FLIP_RATIO: f64 = 0.34;
pub const THEME_FLIP_RUN: usize = 3;
pub const SAME_COMPONENT_RUN: usize = 3;
pub const EDGE_TOLERANCE: f64 = 0.02;
pub const CENTER_TOLERANCE: f64 = 0.03;
pub const MIN_FILL: f64 = 0.50;
pub const BLOCK_COLLISION_RATIO: f64 = 0.15;
pub const BLOCK_COLLISION_MIN_HEIGHT: f64 = 0.008;
pub const CHROME_OVERLAP_RATIO: f64 = 0.03;
pub const DISPLAY_NUMBER_SCALE: f64 = 1.35;
pub const COLLISION_LIMIT: usize = 3;

const TREND_MARKERS: &[&str] = &[
    "集中", "增长", "下降", "提升", "超过", "多数", "转向",
    "取代", "更多", "更少", "最快", "最高", "最大", "加速",
];
const CITED_ROLES: &[&str] = &["argument", "evidence", "chart"];
const SPARSE_OK: &[&str] = &["cover", "section", "agenda"];
const CLAIM_ROLES: &[&str] = &["argument", "evidence", "chart", "decision"];
const TEXT_ROLES: &[&str] = &["text", "title", "label", "metric"];

pub fn type_floor(canvas_width: f64, key: &str) -> f64 {
    let base = if key == "title" { TYPE_FLOOR_TITLE } else { TYPE_FLOOR_BODY };
    let w = if canvas_width > 0.0 { canvas_width } else { CANVAS_WIDTH };
    (base * (w / CANVAS_WIDTH)).round()
}

fn finding_id(code: &str, page: Option<usize>, detail: &str) -> String {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for b in format!("{code}|{}|{detail}", page.map_or("-".to_string(), |p| p.to_string())).bytes() {
        h ^= b as u64;
        h = h.wrapping_mul(0x0100_0000_01b3);
    }
    format!("{code}:{}:{h:08x}", page.map_or(0, |p| p))
}

fn mk_finding(code: &str, severity: &str, detail: &str, page: Option<usize>, label: &str) -> Value {
    json!({
        "id": finding_id(code, page, detail),
        "code": code,
        "severity": severity,
        "page": page,
        "label": label,
        "detail": detail,
    })
}

fn f64_at(v: &Value, key: &str) -> Option<f64> {
    v.get(key).and_then(Value::as_f64)
}

fn overlap_metrics(a: (f64, f64, f64, f64), b: (f64, f64, f64, f64)) -> (f64, f64, f64) {
    let (ax, ay, aw, ah) = a;
    let (bx, by, bw, bh) = b;
    let ox = (ax + aw).min(bx + bw) - ax.max(bx);
    let oy = (ay + ah).min(by + bh) - ay.max(by);
    if ox <= 0.0 || oy <= 0.0 {
        return (0.0, 0.0, 0.0);
    }
    let area = ox * oy;
    let min_area = (aw * ah).min(bw * bh).max(1e-9);
    (area / min_area, ox, oy)
}

fn bigrams(text: &str) -> BTreeSet<String> {
    let chars: Vec<char> = text
        .chars()
        .filter(|c| !c.is_whitespace() && !".,;:!?，。；：！？、（）()[]【】\"'".contains(*c))
        .collect();
    if chars.len() < 2 {
        return BTreeSet::new();
    }
    chars
        .windows(2)
        .map(|w| {
            let mut s = String::with_capacity(8);
            s.push(w[0].to_ascii_lowercase());
            s.push(w[1].to_ascii_lowercase());
            s
        })
        .collect()
}

fn narrative_beats(kind: &str) -> &'static [&'static str] {
    match kind {
        "investor" => &["problem", "customer", "solution", "proof", "market", "competition", "model", "traction", "team", "ask"],
        "report" => &["question", "method", "findings", "implication", "boundary"],
        "product" => &["scene", "user", "pain", "need", "feature", "product", "business"],
        _ => &[],
    }
}

/// Review an `ovo.deck-review/1` structured JSON document deterministically.
pub fn review_deck(doc: &Value) -> Value {
    let mut findings: Vec<Value> = Vec::new();
    let canvas_w = doc
        .get("canvas")
        .and_then(|c| f64_at(c, "width"))
        .unwrap_or(CANVAS_WIDTH);
    let floor_body = type_floor(canvas_w, "body");
    let floor_title = type_floor(canvas_w, "title");
    let pages = doc.get("pages").and_then(Value::as_array).cloned().unwrap_or_default();
    let creative_mode = doc.get("mode").and_then(Value::as_str) == Some("creative");

    let mut measured_type = false;
    let mut measured_geom = false;
    let mut measured_budget = false;
    let mut measured_collisions = false;

    let mut themes: Vec<&str> = Vec::new();
    let mut comps: Vec<&str> = Vec::new();
    let mut seen_beats: BTreeSet<String> = BTreeSet::new();
    let mut prev_claim_bgs: Option<(usize, String, BTreeSet<String>)> = None;

    let count_re = Regex::new(r"(\d{1,3})\s*(个|项|类|条|层|张|款|种|步|阶段|问|域)").unwrap();

    for (idx, page) in pages.iter().enumerate() {
        let pno = idx + 1;
        let label = page
            .get("label")
            .and_then(Value::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| format!("p{pno}"));
        let role = page.get("role").and_then(Value::as_str).unwrap_or("argument");
        let claim = page.get("claim").and_then(Value::as_str).unwrap_or("").trim();
        let theme = page.get("theme").and_then(Value::as_str).unwrap_or("");
        let comp = page.get("component").and_then(Value::as_str).unwrap_or("");
        let body_text = page.get("text").and_then(Value::as_str).unwrap_or("");

        if !theme.is_empty() {
            themes.push(theme);
        }
        if !comp.is_empty() {
            comps.push(comp);
        }
        if let Some(beat) = page.get("beat").and_then(Value::as_str) {
            seen_beats.insert(beat.to_string());
        }

        // Claim presence & duplicate-argument check
        if CLAIM_ROLES.contains(&role) && claim.is_empty() {
            findings.push(mk_finding("MISSING_CLAIM", "warning", "page role requires one explicit claim", Some(pno), &label));
        }
        if !claim.is_empty() {
            let cur_bg = bigrams(claim);
            if let Some((prev_p, ref prev_l, ref prev_bg)) = prev_claim_bgs {
                if !cur_bg.is_empty() && !prev_bg.is_empty() {
                    let inter = cur_bg.intersection(prev_bg).count() as f64;
                    let union = cur_bg.union(prev_bg).count() as f64;
                    let jacc = inter / union.max(1.0);
                    if jacc >= 0.72 {
                        findings.push(mk_finding(
                            "DUPLICATE_ARGUMENT",
                            "warning",
                            &format!("claim heavily overlaps {prev_l} (p{prev_p}, jaccard={jacc:.2})"),
                            Some(pno),
                            &label,
                        ));
                    }
                }
            }
            prev_claim_bgs = Some((pno, label.clone(), cur_bg));
        }

        // Claim-count reconciliation against declared items
        if let Some(items) = page.get("items").and_then(Value::as_array) {
            if let Some(cap) = count_re.captures(claim) {
                if let Ok(promised) = cap[1].parse::<usize>() {
                    if promised > 0 && promised != items.len() {
                        findings.push(mk_finding(
                            "COUNT_MISMATCH",
                            "error",
                            &format!("claim promises {promised} {} but page lists {} items", &cap[2], items.len()),
                            Some(pno),
                            &label,
                        ));
                    }
                }
            }
        }

        // Trend markers require evidence coverage or metrics
        if CITED_ROLES.contains(&role) && TREND_MARKERS.iter().any(|m| claim.contains(m)) {
            let has_metrics = page.get("metrics").and_then(Value::as_array).map_or(false, |a| !a.is_empty());
            let has_covers = page.get("covers").and_then(Value::as_array).map_or(false, |a| !a.is_empty());
            if !has_metrics && !has_covers {
                findings.push(mk_finding(
                    "UNSUPPORTED_TREND_CLAIM",
                    "warning",
                    "trend/comparison claim has no declared metrics or covers evidence",
                    Some(pno),
                    &label,
                ));
            }
        }

        // Display-number metric binding (name + population + source)
        if let Some(metrics) = page.get("metrics").and_then(Value::as_array) {
            for m in metrics {
                let font = f64_at(m, "font_size").unwrap_or(0.0);
                let is_display = font == 0.0 || font >= floor_body * DISPLAY_NUMBER_SCALE;
                if is_display {
                    let has_name = m.get("name").and_then(Value::as_str).map_or(false, |s| !s.trim().is_empty());
                    let has_pop = m.get("population").and_then(Value::as_str).map_or(false, |s| !s.trim().is_empty());
                    let has_src = m.get("source").and_then(Value::as_str).map_or(false, |s| !s.trim().is_empty());
                    if !has_name || !has_pop || !has_src {
                        findings.push(mk_finding(
                            "METRIC_UNBOUND",
                            "error",
                            "display metric missing name, population, or source binding",
                            Some(pno),
                            &label,
                        ));
                    }
                }
            }
        }

        // Text budget
        let char_count = if !body_text.is_empty() {
            Some(body_text.chars().count())
        } else {
            page.get("text_chars").and_then(Value::as_u64).map(|u| u as usize)
        };
        if let Some(cc) = char_count {
            measured_budget = true;
            if cc > TEXT_BUDGET_MAX {
                findings.push(mk_finding(
                    "TEXT_BUDGET_OVER",
                    "error",
                    &format!("{cc} chars exceeds max budget {TEXT_BUDGET_MAX}"),
                    Some(pno),
                    &label,
                ));
            } else if cc < TEXT_BUDGET_MIN && !SPARSE_OK.contains(&role) {
                findings.push(mk_finding(
                    "TEXT_BUDGET_UNDER",
                    "warning",
                    &format!("{cc} chars below min budget {TEXT_BUDGET_MIN}"),
                    Some(pno),
                    &label,
                ));
            }
        }

        // Type floor checks from page fields or blocks
        if let Some(bf) = f64_at(page, "body_font") {
            measured_type = true;
            if bf < floor_body {
                findings.push(mk_finding(
                    "BODY_FONT_BELOW_FLOOR",
                    "error",
                    &format!("body font {bf}px < floor {floor_body}px"),
                    Some(pno),
                    &label,
                ));
            }
        }
        if let Some(tf) = f64_at(page, "title_font") {
            measured_type = true;
            if tf < floor_title {
                findings.push(mk_finding(
                    "TITLE_FONT_BELOW_FLOOR",
                    "error",
                    &format!("title font {tf}px < floor {floor_title}px"),
                    Some(pno),
                    &label,
                ));
            }
        }

        // Stage fill & edge overflow geometry
        if let Some(geom) = page.get("geometry") {
            measured_geom = true;
            if let Some(fill) = f64_at(geom, "fill_ratio") {
                if fill < MIN_FILL && !SPARSE_OK.contains(&role) {
                    findings.push(mk_finding(
                        "LOW_STAGE_FILL",
                        "warning",
                        &format!("content fill {fill:.2} < {MIN_FILL:.2}"),
                        Some(pno),
                        &label,
                    ));
                }
            }
            if let Some(off) = f64_at(geom, "center_offset") {
                if off > CENTER_TOLERANCE {
                    findings.push(mk_finding(
                        "STAGE_OFF_CENTER",
                        "error",
                        &format!("stage center offset {off:.3} > {CENTER_TOLERANCE:.3}"),
                        Some(pno),
                        &label,
                    ));
                }
            }
            if geom.get("overflow").and_then(Value::as_bool) == Some(true) {
                findings.push(mk_finding("CANVAS_OVERFLOW", "error", "content overflows canvas bounds", Some(pno), &label));
            }
        }

        // Measured bounding-box collisions & chrome overlap
        if let Some(blocks) = page.get("blocks").and_then(Value::as_array) {
            if !blocks.is_empty() {
                measured_collisions = true;
                let mut rects: Vec<(&str, (f64, f64, f64, f64), f64)> = Vec::new();
                for b in blocks {
                    let b_role = b.get("role").and_then(Value::as_str).unwrap_or("text");
                    let (x, y, w, h) = (
                        f64_at(b, "x").unwrap_or(0.0),
                        f64_at(b, "y").unwrap_or(0.0),
                        f64_at(b, "w").unwrap_or(0.0),
                        f64_at(b, "h").unwrap_or(0.0),
                    );
                    if w <= 0.0 || h <= 0.0 {
                        continue;
                    }
                    if x < -EDGE_TOLERANCE || y < -EDGE_TOLERANCE || x + w > 1.0 + EDGE_TOLERANCE || y + h > 1.0 + EDGE_TOLERANCE {
                        measured_geom = true;
                        findings.push(mk_finding("BLOCK_OUT_OF_BOUNDS", "error", &format!("block role={b_role} crosses canvas edge"), Some(pno), &label));
                    }
                    let font = f64_at(b, "font_size").unwrap_or(0.0);
                    if font > 0.0 {
                        measured_type = true;
                        let floor = if b_role == "title" { floor_title } else if TEXT_ROLES.contains(&b_role) { floor_body } else { 0.0 };
                        if floor > 0.0 && font < floor {
                            findings.push(mk_finding("BLOCK_FONT_BELOW_FLOOR", "error", &format!("block role={b_role} font {font}px < {floor}px"), Some(pno), &label));
                        }
                    }
                    rects.push((b_role, (x, y, w, h), font));
                }
                let mut collisions = 0usize;
                for i in 0..rects.len() {
                    if collisions >= COLLISION_LIMIT {
                        break;
                    }
                    for j in (i + 1)..rects.len() {
                        if collisions >= COLLISION_LIMIT {
                            break;
                        }
                        let (ra, ba, _) = rects[i];
                        let (rb, bb, _) = rects[j];
                        let (ratio, _, oy) = overlap_metrics(ba, bb);
                        let a_text = TEXT_ROLES.contains(&ra);
                        let b_text = TEXT_ROLES.contains(&rb);
                        let a_chrome = ra == "footer" || ra == "chrome";
                        let b_chrome = rb == "footer" || rb == "chrome";
                        if (a_text && b_chrome) || (b_text && a_chrome) {
                            if ratio >= CHROME_OVERLAP_RATIO {
                                findings.push(mk_finding("CHROME_OVERLAP", "error", &format!("{ra} overlaps {rb} (ratio={ratio:.2})"), Some(pno), &label));
                                collisions += 1;
                            }
                        } else if a_text && b_text && ratio >= BLOCK_COLLISION_RATIO && oy >= BLOCK_COLLISION_MIN_HEIGHT {
                            findings.push(mk_finding("TEXT_COLLISION", "error", &format!("{ra} collides with {rb} (ratio={ratio:.2})"), Some(pno), &label));
                            collisions += 1;
                        }
                    }
                }
            }
        }
    }

    // Theme flip ratio and alternating runs
    if themes.len() >= 2 {
        let mut flips = 0usize;
        let mut run = 1usize;
        for w in themes.windows(2) {
            if w[0] != w[1] {
                flips += 1;
                run += 1;
                if run >= THEME_FLIP_RUN {
                    findings.push(mk_finding("THEME_FLIP_RUN", "warning", &format!("{run} consecutive alternating light/dark pages"), None, "deck"));
                }
            } else {
                run = 1;
            }
        }
        let ratio = flips as f64 / (themes.len() - 1) as f64;
        if ratio > THEME_FLIP_RATIO {
            findings.push(mk_finding("THEME_FLIP_RATIO", "warning", &format!("theme flip ratio {ratio:.2} > {THEME_FLIP_RATIO:.2}"), None, "deck"));
        }
    }

    // Repeated layout component run
    if comps.len() >= SAME_COMPONENT_RUN {
        let mut run = 1usize;
        for w in comps.windows(2) {
            if w[0] == w[1] {
                run += 1;
                if run >= SAME_COMPONENT_RUN {
                    findings.push(mk_finding("SAME_COMPONENT_RUN", "warning", &format!("component '{}' repeated {run} pages in a row", w[0]), None, "deck"));
                }
            } else {
                run = 1;
            }
        }
    }

    // Narrative beat coverage
    if let Some(kind) = doc.get("deck_kind").and_then(Value::as_str) {
        for beat in narrative_beats(kind) {
            if !seen_beats.contains(*beat) {
                findings.push(mk_finding("MISSING_NARRATIVE_BEAT", "warning", &format!("missing {kind} beat: {beat}"), None, "deck"));
            }
        }
    }

    // Required anchors coverage
    if let Some(anchors) = doc.get("anchors").and_then(Value::as_array) {
        let all_text: String = pages
            .iter()
            .map(|p| {
                format!(
                    "{} {} {}",
                    p.get("title").and_then(Value::as_str).unwrap_or(""),
                    p.get("claim").and_then(Value::as_str).unwrap_or(""),
                    p.get("text").and_then(Value::as_str).unwrap_or("")
                )
            })
            .collect::<Vec<_>>()
            .join(" ");
        for a in anchors {
            if let Some(needle) = a.as_str().or_else(|| a.get("text").and_then(Value::as_str)) {
                if !needle.is_empty() && !all_text.contains(needle) {
                    findings.push(mk_finding("MISSING_ANCHOR", "error", &format!("required anchor absent: {needle}"), None, "deck"));
                }
            }
        }
    }

    let mut unchecked = Vec::new();
    if !measured_type { unchecked.push("type_floor"); }
    if !measured_geom { unchecked.push("geometry"); }
    if !measured_budget { unchecked.push("text_budget"); }
    if !measured_collisions { unchecked.push("collisions"); }

    let has_err = findings.iter().any(|f| f["severity"] == "error");
    let has_warn = findings.iter().any(|f| f["severity"] == "warning");
    let verdict = if has_err {
        "FAIL"
    } else if creative_mode && !unchecked.is_empty() {
        "UNPROVEN"
    } else if has_warn {
        "PASS_WITH_GAP"
    } else {
        "PASS"
    };

    json!({
        "schema": SCHEMA,
        "verdict": verdict,
        "page_count": pages.len(),
        "canvas": {"width": canvas_w, "height": CANVAS_HEIGHT},
        "type_floor": {"body": floor_body, "title": floor_title},
        "checked_dimensions": {
            "type_floor": measured_type,
            "geometry": measured_geom,
            "text_budget": measured_budget,
            "collisions": measured_collisions,
        },
        "unchecked_dimensions": unchecked,
        "findings": findings,
        "engine": "rust-native",
    })
}

/// Extract slides directly from a rendered HTML deck (`<section class="slide">...`)
/// and run deterministic structural + budget checks without pretending browser
/// bounding-box geometry was measured.
pub fn review_html_deck(html: &str) -> Value {
    let sec_re = Regex::new(r"(?is)<section[^>]*>(.*?)</section>").unwrap();
    let h_re = Regex::new(r"(?is)<h[12][^>]*>(.*?)</h[12]>").unwrap();
    let tag_re = Regex::new(r"(?is)<[^>]+>").unwrap();
    let mut pages = Vec::new();
    for (i, cap) in sec_re.captures_iter(html).enumerate() {
        let inner = &cap[1];
        let heading = h_re
            .captures(inner)
            .map(|hc| tag_re.replace_all(&hc[1], "").trim().to_string())
            .unwrap_or_default();
        let plain = tag_re.replace_all(inner, " ");
        let collapsed: String = plain.split_whitespace().collect::<Vec<_>>().join(" ");
        pages.push(json!({
            "label": format!("p{}", i + 1),
            "role": if i == 0 { "cover" } else { "argument" },
            "title": heading,
            "claim": heading,
            "text": collapsed,
        }));
    }
    let doc = json!({
        "mode": "creative",
        "pages": pages,
    });
    review_deck(&doc)
}

/// Diff two `ovo.deck-review/1` outputs by finding ID; any new error is a regression.
pub fn diff_deck_reviews(old: &Value, new: &Value) -> Value {
    let index = |r: &Value| -> BTreeMap<String, Value> {
        r.get("findings")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(|f| Some((f.get("id")?.as_str()?.to_string(), f.clone())))
                    .collect()
            })
            .unwrap_or_default()
    };
    let old_map = index(old);
    let new_map = index(new);
    let mut added = Vec::new();
    let mut resolved = Vec::new();
    let mut unchanged = 0usize;
    let mut new_errors = 0usize;
    for (id, f) in &new_map {
        if old_map.contains_key(id) {
            unchanged += 1;
        } else {
            if f.get("severity").and_then(Value::as_str) == Some("error") {
                new_errors += 1;
            }
            added.push(f.clone());
        }
    }
    for (id, f) in &old_map {
        if !new_map.contains_key(id) {
            resolved.push(f.clone());
        }
    }
    json!({
        "regression": new_errors > 0,
        "new_error_count": new_errors,
        "added_count": added.len(),
        "resolved_count": resolved.len(),
        "unchanged_count": unchanged,
        "added": added,
        "resolved": resolved,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deck_review_detects_collisions_count_mismatch_and_unbound_metric() {
        let doc = json!({
            "deck_kind": "product",
            "mode": "creative",
            "anchors": ["Prove Anything"],
            "pages": [
                {
                    "label": "p1",
                    "role": "argument",
                    "theme": "dark",
                    "beat": "scene",
                    "claim": "交付必须包含3个指标",
                    "items": ["a", "b"],
                    "metrics": [{"value": "95%", "font_size": 48}],
                    "text": "这一页说明我们的三个核心指标以及为何在当前阶段必须采用独立核验与证据账本机制来避免失真。",
                    "blocks": [
                        {"role": "text", "x": 0.1, "y": 0.2, "w": 0.4, "h": 0.3, "font_size": 14},
                        {"role": "text", "x": 0.2, "y": 0.25, "w": 0.4, "h": 0.3, "font_size": 20},
                        {"role": "footer", "x": 0.0, "y": 0.92, "w": 1.0, "h": 0.06}
                    ]
                }
            ]
        });
        let res = review_deck(&doc);
        assert_eq!(res["verdict"], "FAIL");
        let codes: BTreeSet<&str> = res["findings"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(|f| f["code"].as_str())
            .collect();
        assert!(codes.contains("COUNT_MISMATCH"));
        assert!(codes.contains("METRIC_UNBOUND"));
        assert!(codes.contains("BLOCK_FONT_BELOW_FLOOR"));
        assert!(codes.contains("TEXT_COLLISION"));
        assert!(codes.contains("MISSING_ANCHOR"));

        let diff = diff_deck_reviews(&json!({"findings": []}), &res);
        assert_eq!(diff["regression"], true);
    }

    #[test]
    fn html_deck_without_geometry_reports_unproven_not_pass() {
        let html = "<html><body><section class=\"slide\"><h1>Title</h1><p>This is a clean introductory cover slide for OVO Lab native Rust architecture.</p></section></body></html>";
        let res = review_html_deck(html);
        assert_eq!(res["verdict"], "UNPROVEN");
        let unchecked = res["unchecked_dimensions"].as_array().unwrap();
        assert!(unchecked.iter().any(|v| v == "geometry"));
        assert!(unchecked.iter().any(|v| v == "collisions"));
    }
}
