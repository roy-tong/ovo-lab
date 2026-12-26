//! AI-Native experience library, general clause negation & host-expanded retrieval,
//! real time-interval overlap conflict checking, and the unified
//! `open/inspect/propose/check/commit/observe` decision session protocol.
use ovo_verify_core::{canonical_json, sha256_prefixed};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

/// Non-negating Chinese conjunctions that start with "不" and must NOT trigger negation.
const NON_NEGATION_GUARDS: &[&str] = &["不仅", "不只", "不但", "不止", "不如", "不然", "不管", "不论"];

/// General negation phrases recognized anywhere inside a clause (prefix, mid-clause, or suffix).
const NEGATION_MARKERS: &[&str] = &[
    "不要做", "不用做", "别做", "不要用", "不用", "别用", "不接受", "不需要", "不想",
    "不打算", "不采用", "不研究", "不适合", "不考虑", "不启用", "不使用", "不能做",
    "不能用", "不要", "不做", "别", "禁止", "禁用", "无需", "不必", "不是要", "不是",
    "没有", "排除", "取消", "放弃", "免了", "算了", "就算了", "暂不", "先不",
    "do not ", "don't ", "does not ", "doesn't ", "avoid ", "never ", "ban ", "skip ",
    "without ", "not needed", "not suitable", "off the table", "no ",
];

/// Clause split markers that introduce a shift/contrast/addition inside a sentence.
const SWITCH_MARKERS: &[&str] = &[
    "而是", "改成", "改为", "换成", "转为", "只改", "只润色", "只想", "只是", "只要",
    "但", "不过", "反而", "同时", "并且", "也不", "也没", "也不做", "也不要",
    "全部开放", "所有人都能", "对所有人开放", "再给", "再", "instead ", "however ", "but ",
];

/// Normalize an experience ID for cross-namespace comparison (`growovo:invite-scarcity` == `invite-scarcity`).
pub fn canonical_card_slug(id: &str) -> String {
    let low = id.trim().to_ascii_lowercase();
    if let Some((_, rest)) = low.split_once(':') {
        rest.to_string()
    } else {
        low
    }
}

#[derive(Debug, Clone)]
pub struct ExperienceCard {
    pub id: String,
    pub product: String,
    pub title: String,
    pub mechanism: String,
    pub principle: String,
    pub symptoms: Vec<String>,
    pub tags: Vec<String>,
    pub audience: String,
    pub failure_modes: Vec<String>,
    pub counterexamples: Vec<String>,
    pub prerequisites: Vec<String>,
    pub observable_metric: String,
    pub stop_condition: String,
    pub historical_runs: u64,
    pub retracted: bool,
    pub source_ref: String,
    pub version: u32,
}

impl ExperienceCard {
    pub fn to_compact_json(&self) -> Value {
        json!({
            "id": self.id,
            "product": self.product,
            "title": self.title,
            "mechanism": self.mechanism,
            "principle": self.principle,
            "symptoms": self.symptoms,
            "failure_modes": self.failure_modes,
            "counterexamples": self.counterexamples,
            "prerequisites": self.prerequisites,
            "observable_metric": self.observable_metric,
            "stop_condition": self.stop_condition,
            "historical_runs": self.historical_runs,
            "source_ref": self.source_ref,
            "version": self.version,
        })
    }

    pub fn to_catalog_summary(&self) -> Value {
        json!({
            "id": self.id,
            "product": self.product,
            "title": self.title,
            "mechanism": self.mechanism,
            "tags": self.tags,
            "symptoms": self.symptoms,
            "historical_runs": self.historical_runs,
        })
    }
}

/// Pre-tokenized search index for one card (invalidated automatically on upsert/retract).
#[derive(Debug, Clone)]
struct CardIndex {
    title_lower: String,
    identity_lower: String,
    full_lower: String,
    id_tokens: BTreeSet<String>,
    full_tokens: BTreeSet<String>,
    symptom_tokens: Vec<(String, Vec<String>)>,
}

impl CardIndex {
    fn build(card: &ExperienceCard) -> Self {
        let title_lower = card.title.to_lowercase();
        let identity_lower = format!(
            "{} {} {} {}",
            card.id.replace('-', " ").replace(':', " "),
            card.title,
            card.mechanism,
            card.tags.join(" ")
        )
        .to_lowercase();
        let full_lower = format!(
            "{} {} {} {}",
            identity_lower,
            card.principle,
            card.symptoms.join(" "),
            card.audience
        )
        .to_lowercase();
        let id_tokens: BTreeSet<String> = extract_tokens(&identity_lower).into_iter().collect();
        let full_tokens: BTreeSet<String> = extract_tokens(&full_lower).into_iter().collect();
        let symptom_tokens = card
            .symptoms
            .iter()
            .map(|sym| {
                let toks: Vec<String> = extract_tokens(&sym.to_lowercase())
                    .into_iter()
                    .filter(|t| !is_stopword(t))
                    .collect();
                (sym.clone(), toks)
            })
            .collect();
        Self {
            title_lower,
            identity_lower,
            full_lower,
            id_tokens,
            full_tokens,
            symptom_tokens,
        }
    }
}

/// Dynamic, runtime-mutable experience library (no recompile needed on add/retract).
#[derive(Debug, Default, Clone)]
pub struct ExperienceLibrary {
    cards: BTreeMap<String, ExperienceCard>,
    index: BTreeMap<String, CardIndex>,
}

impl ExperienceLibrary {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn upsert(&mut self, card: ExperienceCard) {
        let idx = CardIndex::build(&card);
        self.index.insert(card.id.clone(), idx);
        self.cards.insert(card.id.clone(), card);
    }

    /// Merge a curated seed card without creating duplicate slug entries
    /// (e.g. merges `invite-scarcity` into existing `growovo:invite-scarcity`).
    pub fn merge_seed_dedup(&mut self, seed: ExperienceCard) {
        let slug = canonical_card_slug(&seed.id);
        let existing_key = self
            .cards
            .keys()
            .find(|k| {
                let k_slug = canonical_card_slug(k);
                k_slug == slug
                    && self
                        .cards
                        .get(*k)
                        .map_or(false, |c| c.product.eq_ignore_ascii_case(&seed.product))
            })
            .cloned();
        if let Some(key) = existing_key {
            if let Some(existing) = self.cards.get(&key).cloned() {
                let mut merged = existing;
                if merged.principle.len() < seed.principle.len() {
                    merged.principle = seed.principle;
                }
                for s in seed.symptoms {
                    if !merged.symptoms.contains(&s) {
                        merged.symptoms.push(s);
                    }
                }
                for t in seed.tags {
                    if !merged.tags.contains(&t) {
                        merged.tags.push(t);
                    }
                }
                for f in seed.failure_modes {
                    if !merged.failure_modes.contains(&f) {
                        merged.failure_modes.push(f);
                    }
                }
                for c in seed.counterexamples {
                    if !merged.counterexamples.contains(&c) {
                        merged.counterexamples.push(c);
                    }
                }
                for p in seed.prerequisites {
                    if !merged.prerequisites.contains(&p) {
                        merged.prerequisites.push(p);
                    }
                }
                if merged.stop_condition.is_empty() {
                    merged.stop_condition = seed.stop_condition;
                }
                self.upsert(merged);
            }
        } else {
            self.upsert(seed);
        }
    }

    pub fn retract(&mut self, id: &str) -> bool {
        if let Some(c) = self.cards.get_mut(id) {
            c.retracted = true;
            return true;
        }
        let slug = canonical_card_slug(id);
        let mut matched = false;
        for c in self.cards.values_mut() {
            if canonical_card_slug(&c.id) == slug {
                c.retracted = true;
                matched = true;
            }
        }
        matched
    }

    pub fn get(&self, id: &str) -> Option<&ExperienceCard> {
        if let Some(c) = self.cards.get(id) {
            return Some(c);
        }
        let slug = canonical_card_slug(id);
        self.cards
            .values()
            .find(|c| canonical_card_slug(&c.id) == slug)
    }

    pub fn is_active(&self, id: &str) -> bool {
        self.get(id).map_or(false, |c| !c.retracted)
    }

    pub fn active_count(&self) -> usize {
        self.cards.values().filter(|c| !c.retracted).count()
    }

    pub fn active_cards(&self) -> impl Iterator<Item = &ExperienceCard> {
        self.cards.values().filter(|c| !c.retracted)
    }

    pub fn list_catalog_summary(&self, product_filter: Option<&str>) -> Vec<Value> {
        self.active_cards()
            .filter(|c| product_filter.map_or(true, |p| c.product.eq_ignore_ascii_case(p)))
            .map(|c| c.to_catalog_summary())
            .collect()
    }

    pub fn from_json_value(doc: &Value) -> Result<Self, String> {
        let mut lib = Self::new();
        let arr = doc
            .get("cards")
            .and_then(Value::as_array)
            .or_else(|| doc.as_array())
            .ok_or_else(|| "experience JSON must contain a 'cards' array".to_string())?;
        for item in arr {
            if let Some(card) = card_from_json(item) {
                lib.upsert(card);
            }
        }
        Ok(lib)
    }

    pub fn load_json_file(path: &std::path::Path) -> Result<Self, String> {
        let raw = std::fs::read_to_string(path)
            .map_err(|e| format!("read {}: {e}", path.display()))?;
        let doc: Value = serde_json::from_str(&raw)
            .map_err(|e| format!("parse {}: {e}", path.display()))?;
        Self::from_json_value(&doc)
    }

    /// Overlay runtime user experiences & retractions from an append-only JSONL file.
    pub fn apply_jsonl_overlay(&mut self, path: &std::path::Path) -> Result<usize, String> {
        if !path.is_file() {
            return Ok(0);
        }
        let raw = std::fs::read_to_string(path)
            .map_err(|e| format!("read {}: {e}", path.display()))?;
        let mut count = 0usize;
        for line in raw.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() {
                continue;
            }
            let Ok(v) = serde_json::from_str::<Value>(trimmed) else {
                continue;
            };
            if v.get("op").and_then(Value::as_str) == Some("retract") {
                if let Some(id) = v.get("id").and_then(Value::as_str) {
                    self.retract(id);
                    count += 1;
                }
            } else if let Some(card) = card_from_json(&v) {
                self.upsert(card);
                count += 1;
            }
        }
        Ok(count)
    }

    /// Parse natural language into positive goal clauses vs negated/excluded clauses.
    /// Detects negation at prefix, mid-clause, or suffix positions without brittle fixed-prefix matching.
    pub fn parse_intent(query: &str) -> ParsedIntent {
        let lower = query.to_lowercase();
        let mut positive_clauses = Vec::new();
        let mut excluded_clauses = Vec::new();

        for raw in lower.split(|c: char| matches!(c, '，' | ',' | '。' | '；' | ';' | '！' | '!' | '?' | '？' | '\n')) {
            let trimmed = raw.trim();
            if trimmed.is_empty() {
                continue;
            }
            for sub in split_on_switches(trimmed) {
                let s = sub.trim();
                if s.is_empty() {
                    continue;
                }
                if is_negated_clause(s) {
                    excluded_clauses.push(s.to_string());
                } else {
                    positive_clauses.push(s.to_string());
                }
            }
        }
        let cleaned_excluded: Vec<String> = excluded_clauses
            .iter()
            .map(|c| strip_negation_markers(c))
            .collect();
        let excluded_terms = extract_tokens(&cleaned_excluded.join(" "));
        let positive_terms = extract_tokens(&positive_clauses.join(" "));
        ParsedIntent {
            raw_query: query.to_string(),
            positive_clauses,
            excluded_clauses,
            positive_terms,
            excluded_terms,
        }
    }

    /// Default single-query retrieval (delegates to `retrieve_with_context`).
    pub fn retrieve(&self, query: &str, limit: usize) -> RetrievalResult {
        self.retrieve_with_context(query, &[], &[], None, limit)
    }

    /// AI-Native multi-signal retrieval accepting Host-AI semantic query expansions,
    /// explicit exclusions, and optional product filtering while separating positive
    /// candidates, counterexamples, and excluded user constraints.
    pub fn retrieve_with_context(
        &self,
        query: &str,
        expanded_queries: &[String],
        explicit_exclusions: &[String],
        product_filter: Option<&str>,
        limit: usize,
    ) -> RetrievalResult {
        let intent = Self::parse_intent(query);
        let mut pos_set: BTreeSet<String> = intent.positive_terms.iter().cloned().collect();
        for exp in expanded_queries {
            let exp_intent = Self::parse_intent(exp);
            for tok in exp_intent.positive_terms {
                pos_set.insert(tok);
            }
        }

        let mut neg_set: BTreeSet<String> = intent.excluded_terms.iter().cloned().collect();
        let mut explicit_excl_slugs: BTreeSet<String> = BTreeSet::new();
        let mut explicit_excl_phrases: Vec<String> = Vec::new();
        for ex in explicit_exclusions {
            let low = ex.trim().to_lowercase();
            if low.is_empty() {
                continue;
            }
            explicit_excl_slugs.insert(canonical_card_slug(&low));
            explicit_excl_phrases.push(low.clone());
            for tok in extract_tokens(&low) {
                neg_set.insert(tok);
            }
        }

        let neg_meaningful: BTreeSet<String> = neg_set
            .into_iter()
            .filter(|t| !is_stopword(t))
            .collect();
        let pos_meaningful: BTreeSet<String> = pos_set
            .into_iter()
            .filter(|t| !is_stopword(t))
            .collect();

        let mut positive_scored: Vec<(i64, String, Value, Vec<String>)> = Vec::new();
        let mut excluded: Vec<Value> = Vec::new();
        let mut counterexamples: Vec<Value> = Vec::new();

        for card in self.active_cards() {
            if let Some(pf) = product_filter {
                if !card.product.eq_ignore_ascii_case(pf) {
                    continue;
                }
            }
            let Some(cidx) = self.index.get(&card.id) else {
                continue;
            };
            let card_slug = canonical_card_slug(&card.id);

            // 1. Check explicit Host/User ID or phrase exclusions FIRST.
            let explicit_id_match = explicit_excl_slugs.contains(&card_slug)
                || explicit_excl_phrases.iter().any(|p| {
                    p.chars().count() >= 2
                        && (cidx.title_lower.contains(p.as_str())
                            || p.contains(&cidx.title_lower)
                            || card.tags.iter().any(|t| t.to_lowercase() == *p))
                });

            // 2. Check natural-language negated clauses against card identity.
            let neg_hits: Vec<String> = neg_meaningful
                .iter()
                .filter(|tok| {
                    cidx.id_tokens.contains(*tok)
                        || (tok.chars().count() >= 2 && cidx.identity_lower.contains(tok.as_str()))
                })
                .cloned()
                .collect();
            let neg_direct_title = intent.excluded_clauses.iter().any(|cl| {
                let cleaned = strip_negation_markers(cl);
                let cleaned_trimmed = cleaned.trim();
                !cleaned_trimmed.is_empty()
                    && (cleaned_trimmed.contains(&cidx.title_lower)
                        || cidx.title_lower.contains(cleaned_trimmed)
                        || card.tags.iter().any(|t| {
                            let tl = t.to_lowercase();
                            tl.chars().count() >= 2 && cleaned_trimmed.contains(&tl)
                        }))
            });

            if explicit_id_match || neg_direct_title || neg_hits.len() >= 2 {
                excluded.push(json!({
                    "id": card.id,
                    "title": card.title,
                    "reason": if explicit_id_match { "excluded_by_explicit_constraint" } else { "excluded_by_user_negation" },
                    "matched_excluded_terms": neg_hits,
                }));
                if !card.counterexamples.is_empty() || !card.failure_modes.is_empty() {
                    counterexamples.push(json!({
                        "id": card.id,
                        "title": card.title,
                        "failure_modes": card.failure_modes,
                        "counterexamples": card.counterexamples,
                    }));
                }
                continue;
            }

            let mut score: i64 = 0;
            let mut matched = Vec::new();
            for tok in &pos_meaningful {
                if cidx.id_tokens.contains(tok) {
                    score += 12;
                    matched.push(tok.clone());
                } else if cidx.full_tokens.contains(tok) {
                    score += 7;
                    matched.push(tok.clone());
                } else if tok.chars().count() >= 2 && cidx.full_lower.contains(tok.as_str()) {
                    score += 4;
                    matched.push(tok.clone());
                }
            }
            for (sym, sym_toks) in &cidx.symptom_tokens {
                let hits = sym_toks.iter().filter(|t| pos_meaningful.contains(*t)).count();
                if hits > 0 {
                    score += (hits as i64) * 10;
                    if !matched.iter().any(|m| m == sym) {
                        matched.push(format!("symptom:{sym}"));
                    }
                }
            }
            // Novelty floor: brand-new zero-history cards are NOT penalized below proven ones.
            if score > 0 && card.historical_runs == 0 {
                score += 2;
            }
            if score > 0 {
                positive_scored.push((score, card.id.clone(), card.to_compact_json(), matched));
            }
        }

        positive_scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        let cap = limit.max(1);
        let positive_candidates: Vec<Value> = positive_scored
            .into_iter()
            .take(cap)
            .map(|(score, _id, mut card_json, matched)| {
                if let Some(obj) = card_json.as_object_mut() {
                    obj.insert("score".to_string(), json!(score));
                    obj.insert("matched_signals".to_string(), json!(matched));
                }
                card_json
            })
            .collect();

        RetrievalResult {
            intent,
            positive_candidates,
            excluded_by_user_constraint: excluded,
            counterexamples,
            full_catalog_available: true,
        }
    }
}

#[derive(Debug, Clone)]
pub struct ParsedIntent {
    pub raw_query: String,
    pub positive_clauses: Vec<String>,
    pub excluded_clauses: Vec<String>,
    pub positive_terms: Vec<String>,
    pub excluded_terms: Vec<String>,
}

impl ParsedIntent {
    pub fn to_json(&self) -> Value {
        json!({
            "raw_query": self.raw_query,
            "positive_clauses": self.positive_clauses,
            "excluded_clauses": self.excluded_clauses,
        })
    }
}

#[derive(Debug, Clone)]
pub struct RetrievalResult {
    pub intent: ParsedIntent,
    pub positive_candidates: Vec<Value>,
    pub excluded_by_user_constraint: Vec<Value>,
    pub counterexamples: Vec<Value>,
    pub full_catalog_available: bool,
}

impl RetrievalResult {
    pub fn to_json(&self) -> Value {
        json!({
            "intent": self.intent.to_json(),
            "positive_candidates": self.positive_candidates,
            "excluded_by_user_constraint": self.excluded_by_user_constraint,
            "counterexamples": self.counterexamples,
            "full_catalog_available": self.full_catalog_available,
        })
    }
}

#[derive(Debug, Clone)]
pub struct ActionNode {
    pub id: String,
    pub action: String,
    pub subject: String,
    pub resource: String,
    pub time_window: String,
    pub units: u64,
    pub rationale: String,
    pub observe: String,
    pub stop_if: String,
}

impl ActionNode {
    pub fn to_json(&self) -> Value {
        json!({
            "id": self.id,
            "action": self.action,
            "subject": self.subject,
            "resource": self.resource,
            "time_window": self.time_window,
            "units": self.units,
            "rationale": self.rationale,
            "observe": self.observe,
            "stop_if": self.stop_if,
        })
    }

    pub fn from_json(n: &Value, idx: usize) -> Self {
        Self {
            id: n.get("id").and_then(Value::as_str).unwrap_or(&format!("n{idx}")).into(),
            action: n.get("action").and_then(Value::as_str).unwrap_or("").into(),
            subject: n.get("subject").and_then(Value::as_str).unwrap_or("").into(),
            resource: n.get("resource").and_then(Value::as_str).unwrap_or("").into(),
            time_window: n.get("time_window").and_then(Value::as_str).unwrap_or("default").into(),
            units: n.get("units").and_then(Value::as_u64).unwrap_or(0),
            rationale: n.get("rationale").and_then(Value::as_str).unwrap_or("").into(),
            observe: n.get("observe").and_then(Value::as_str).unwrap_or("").into(),
            stop_if: n.get("stop_if").and_then(Value::as_str).unwrap_or("").into(),
        }
    }
}

#[derive(Debug, Clone)]
pub struct TradeoffNote {
    pub choices: Vec<String>,
    pub rationale: String,
}

#[derive(Debug, Clone)]
pub struct PlanProposal {
    pub producer_id: String,
    pub fact_digest: String,
    pub choices: Vec<String>,
    /// Explicitly tagged novel / out-of-catalog strategies proposed by the Host AI.
    pub novel_proposals: Vec<String>,
    pub nodes: Vec<ActionNode>,
    pub tradeoffs: Vec<TradeoffNote>,
    pub alternative: String,
    pub revisit_when: String,
}

#[derive(Debug, Clone)]
pub struct ConflictFinding {
    pub code: String,
    pub nodes: Vec<String>,
    pub message: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SessionState {
    Opened,
    Proposed,
    Checked,
    Committed,
    Observed,
}

impl SessionState {
    fn from_str(s: &str) -> Self {
        match s {
            "Proposed" => Self::Proposed,
            "Checked" => Self::Checked,
            "Committed" => Self::Committed,
            "Observed" => Self::Observed,
            _ => Self::Opened,
        }
    }
}

#[derive(Debug, Clone)]
pub struct DecisionSession {
    pub session_id: String,
    pub state: SessionState,
    pub fact_version: u64,
    pub fact_digest: String,
    pub resource_capacities: BTreeMap<String, u64>,
    pub forbidden_actions: BTreeSet<String>,
    /// Canonical slugs of strategies explicitly excluded by user query or constraints.
    pub excluded_strategy_ids: BTreeSet<String>,
    pub retrieved_ids: Vec<String>,
    pub chosen_ids: Vec<String>,
    pub novel_proposals: Vec<String>,
    pub tradeoff_notes: Vec<TradeoffNote>,
    pub conflicts: Vec<ConflictFinding>,
    pub invalidated_nodes: Vec<String>,
    pub committed_nodes: Vec<String>,
    /// Full committed ActionNodes preserved across checks & observations for automatic re-evaluation.
    pub committed_plan_nodes: Vec<ActionNode>,
    pub observations: Vec<Value>,
}

/// Parsed time window representation for real interval-overlap conflict checks.
#[derive(Debug, Clone, PartialEq, Eq)]
enum ParsedWindow {
    Wildcard,
    /// Optional date scope (e.g. "2026-12-26") + half-open minute interval `[start_min, end_min)`.
    Interval {
        scope: String,
        start_min: u32,
        end_min: u32,
    },
    Opaque(String),
}

fn parse_hhmm(s: &str) -> Option<u32> {
    let trimmed = s.trim().trim_end_matches('点').trim_end_matches('时');
    if let Some((h_str, m_str)) = trimmed.split_once(':') {
        let h: u32 = h_str.trim().parse().ok()?;
        let m: u32 = m_str.trim().parse().ok()?;
        if h <= 24 && m < 60 {
            return Some(h * 60 + m);
        }
        None
    } else {
        let h: u32 = trimmed.parse().ok()?;
        if h <= 24 {
            Some(h * 60)
        } else {
            None
        }
    }
}

fn parse_time_window(raw: &str) -> ParsedWindow {
    let low = raw.trim().to_ascii_lowercase();
    if low.is_empty() || matches!(low.as_str(), "default" | "all" | "*" | "always") {
        return ParsedWindow::Wildcard;
    }
    // Check optional date/scope prefix separated by ' ' or 't' (e.g., "2026-12-26 09:00-11:00" or "2026-12-26t09:00/11:00")
    let (scope, range_part) = if let Some((sc, rp)) = low.split_once(' ') {
        (sc.trim().to_string(), rp.trim())
    } else if low.len() > 11 && low.as_bytes()[10] == b't' {
        (low[..10].to_string(), &low[11..])
    } else {
        (String::new(), low.as_str())
    };
    let sep = if range_part.contains('-') {
        Some('-')
    } else if range_part.contains('/') {
        Some('/')
    } else if range_part.contains('–') {
        Some('–')
    } else {
        None
    };
    if let Some(ch) = sep {
        if let Some((a, b)) = range_part.split_once(ch) {
            if let (Some(start_min), Some(end_min)) = (parse_hhmm(a), parse_hhmm(b)) {
                if end_min > start_min {
                    return ParsedWindow::Interval {
                        scope,
                        start_min,
                        end_min,
                    };
                }
            }
        }
    }
    ParsedWindow::Opaque(low)
}

pub fn windows_overlap(a: &str, b: &str) -> bool {
    match (parse_time_window(a), parse_time_window(b)) {
        (ParsedWindow::Wildcard, _) | (_, ParsedWindow::Wildcard) => true,
        (
            ParsedWindow::Interval {
                scope: sa,
                start_min: a0,
                end_min: a1,
            },
            ParsedWindow::Interval {
                scope: sb,
                start_min: b0,
                end_min: b1,
            },
        ) => {
            let scope_matches = sa.is_empty() || sb.is_empty() || sa == sb;
            scope_matches && a0 < b1 && b0 < a1
        }
        (ParsedWindow::Opaque(oa), ParsedWindow::Opaque(ob)) => oa == ob,
        // Timed window vs named bucket like "daily": conservatively overlap if one is a whole-day bucket.
        (ParsedWindow::Interval { .. }, ParsedWindow::Opaque(o))
        | (ParsedWindow::Opaque(o), ParsedWindow::Interval { .. }) => {
            matches!(o.as_str(), "daily" | "day" | "today" | "all_day" | "all-day")
        }
    }
}

/// Evaluate a list of ActionNodes against capacities & forbidden actions/strategies,
/// computing real overlapping time-window peak concurrency.
fn evaluate_nodes_constraints(
    nodes: &[ActionNode],
    resource_capacities: &BTreeMap<String, u64>,
    forbidden_actions: &BTreeSet<String>,
    excluded_strategy_ids: &BTreeSet<String>,
) -> Vec<ConflictFinding> {
    let mut findings = Vec::new();

    for node in nodes {
        let act_low = node.action.trim().to_ascii_lowercase();
        let act_slug = canonical_card_slug(&act_low);
        let id_slug = canonical_card_slug(&node.id);
        if forbidden_actions.contains(&act_low)
            || forbidden_actions.contains(&act_slug)
            || excluded_strategy_ids.contains(&act_slug)
            || excluded_strategy_ids.contains(&id_slug)
        {
            findings.push(ConflictFinding {
                code: "FORBIDDEN_ACTION".to_string(),
                nodes: vec![node.id.clone()],
                message: format!(
                    "action '{}' (node '{}') violates explicit user prohibition or excluded strategy",
                    node.action, node.id
                ),
            });
        }
    }

    // Check duplicate (subject, action) across overlapping time windows.
    for i in 0..nodes.len() {
        for j in (i + 1)..nodes.len() {
            let a = &nodes[i];
            let b = &nodes[j];
            if a.subject.trim().eq_ignore_ascii_case(b.subject.trim())
                && a.action.trim().eq_ignore_ascii_case(b.action.trim())
                && windows_overlap(&a.time_window, &b.time_window)
            {
                findings.push(ConflictFinding {
                    code: "DUPLICATE_SUBJECT_ACTION_WINDOW".to_string(),
                    nodes: vec![a.id.clone(), b.id.clone()],
                    message: format!(
                        "duplicate action '{}' on '{}' across overlapping windows '{}' and '{}'",
                        a.action, a.subject, a.time_window, b.time_window
                    ),
                });
            }
        }
    }

    // Group nodes with units > 0 by resource and compute peak overlapping usage.
    let mut by_res: BTreeMap<String, Vec<&ActionNode>> = BTreeMap::new();
    for node in nodes {
        let res_low = node.resource.trim().to_ascii_lowercase();
        if !res_low.is_empty() && node.units > 0 {
            by_res.entry(res_low).or_default().push(node);
        }
    }

    for (res, group) in by_res {
        let Some(&cap) = resource_capacities.get(&res) else {
            continue;
        };
        // Find maximal overlapping cliques:
        // For every node, check exact interval sweep points & pairwise overlap clusters.
        // Separate timed intervals vs non-timed buckets, and check every instant where an interval starts.
        let mut worst_used: u64 = 0;
        let mut worst_nodes: Vec<String> = Vec::new();
        let mut worst_win = String::new();

        // Collect all interval start points for sweep-line evaluation.
        let mut sample_points: Vec<(String, u32)> = Vec::new();
        for n in &group {
            if let ParsedWindow::Interval { scope, start_min, .. } = parse_time_window(&n.time_window) {
                sample_points.push((scope, start_min));
            }
        }
        if !sample_points.is_empty() {
            for (sc, t) in &sample_points {
                let mut used = 0u64;
                let mut active = Vec::new();
                for n in &group {
                    let hits = match parse_time_window(&n.time_window) {
                        ParsedWindow::Wildcard => true,
                        ParsedWindow::Interval { scope, start_min, end_min } => {
                            (scope.is_empty() || sc.is_empty() || scope == *sc)
                                && start_min <= *t
                                && *t < end_min
                        }
                        ParsedWindow::Opaque(o) => {
                            matches!(o.as_str(), "daily" | "day" | "today" | "all_day" | "all-day")
                        }
                    };
                    if hits {
                        used = used.saturating_add(n.units);
                        active.push(n.id.clone());
                    }
                }
                if used > worst_used {
                    worst_used = used;
                    worst_nodes = active;
                    worst_win = format!("{:02}:{:02}", t / 60, t % 60);
                }
            }
        }

        // Also evaluate opaque/wildcard buckets directly.
        let mut by_opaque: BTreeMap<String, (u64, Vec<String>)> = BTreeMap::new();
        for n in &group {
            let pw = parse_time_window(&n.time_window);
            if matches!(pw, ParsedWindow::Opaque(_) | ParsedWindow::Wildcard) {
                let key = n.time_window.trim().to_ascii_lowercase();
                let entry = by_opaque.entry(key).or_insert((0, Vec::new()));
                entry.0 = entry.0.saturating_add(n.units);
                entry.1.push(n.id.clone());
            }
        }
        for (win, (used, active)) in by_opaque {
            if used > worst_used {
                worst_used = used;
                worst_nodes = active;
                worst_win = win;
            }
        }

        if worst_used > cap {
            findings.push(ConflictFinding {
                code: "RESOURCE_CAPACITY_EXCEEDED".to_string(),
                nodes: worst_nodes,
                message: format!(
                    "resource '{}' in overlapping window '{}' requires {} units > capacity {}",
                    res, worst_win, worst_used, cap
                ),
            });
        }
    }

    findings
}

fn extract_capacities_from_facts(facts: &Value) -> BTreeMap<String, u64> {
    let mut out = BTreeMap::new();
    for key in ["resource_capacities", "capacities"] {
        if let Some(obj) = facts.get(key).and_then(Value::as_object) {
            for (k, v) in obj {
                if let Some(n) = v.as_u64() {
                    out.insert(k.trim().to_ascii_lowercase(), n);
                }
            }
        }
    }
    out
}

fn extract_forbids_from_facts(facts: &Value) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    for key in ["forbidden_actions", "forbid", "prohibited_actions"] {
        if let Some(arr) = facts.get(key).and_then(Value::as_array) {
            for item in arr.iter().filter_map(Value::as_str) {
                let s = item.trim().to_ascii_lowercase();
                if !s.is_empty() {
                    out.insert(s);
                }
            }
        }
    }
    out
}

impl DecisionSession {
    pub fn open(
        session_id: impl Into<String>,
        facts: &Value,
        mut resource_capacities: BTreeMap<String, u64>,
        mut forbidden_actions: BTreeSet<String>,
        retrieved: &RetrievalResult,
    ) -> Self {
        for (k, v) in extract_capacities_from_facts(facts) {
            resource_capacities.entry(k).or_insert(v);
        }
        for f in extract_forbids_from_facts(facts) {
            forbidden_actions.insert(f);
        }
        let retrieved_ids = retrieved
            .positive_candidates
            .iter()
            .filter_map(|c| c.get("id").and_then(Value::as_str).map(str::to_string))
            .collect();
        let mut excluded_strategy_ids: BTreeSet<String> = retrieved
            .excluded_by_user_constraint
            .iter()
            .filter_map(|c| c.get("id").and_then(Value::as_str))
            .map(canonical_card_slug)
            .collect();
        for f in &forbidden_actions {
            excluded_strategy_ids.insert(canonical_card_slug(f));
        }
        // Mirror excluded strategies into forbidden_actions so node-level checks also enforce them.
        let mut norm_forbid: BTreeSet<String> = forbidden_actions
            .into_iter()
            .map(|s| s.trim().to_ascii_lowercase())
            .collect();
        for ex in &excluded_strategy_ids {
            norm_forbid.insert(ex.clone());
        }

        let fact_digest = sha256_prefixed(canonical_json(facts).as_bytes());
        Self {
            session_id: session_id.into(),
            state: SessionState::Opened,
            fact_version: 1,
            fact_digest,
            resource_capacities,
            forbidden_actions: norm_forbid,
            excluded_strategy_ids,
            retrieved_ids,
            chosen_ids: Vec::new(),
            novel_proposals: Vec::new(),
            tradeoff_notes: Vec::new(),
            conflicts: Vec::new(),
            invalidated_nodes: Vec::new(),
            committed_nodes: Vec::new(),
            committed_plan_nodes: Vec::new(),
            observations: Vec::new(),
        }
    }

    pub fn check_proposal(&mut self, proposal: &PlanProposal) -> Result<(), Vec<ConflictFinding>> {
        self.check_proposal_with_library(proposal, None)
    }

    /// Check a proposed plan against fact freshness, user exclusions, catalog integrity,
    /// tradeoff rationale, real overlapping time-window capacities, and explicit prohibitions.
    /// NEVER wipes previously `committed_nodes`!
    pub fn check_proposal_with_library(
        &mut self,
        proposal: &PlanProposal,
        lib: Option<&ExperienceLibrary>,
    ) -> Result<(), Vec<ConflictFinding>> {
        let mut findings = Vec::new();
        if proposal.fact_digest != self.fact_digest {
            findings.push(ConflictFinding {
                code: "STALE_FACT_DIGEST".to_string(),
                nodes: vec![],
                message: "proposal references an outdated fact snapshot".to_string(),
            });
        }
        // Validate chosen catalog strategies:
        // 1. Cannot choose an explicitly excluded/negated strategy.
        // 2. When a library is supplied, catalog `choices` must exist and be active (non-retracted);
        //    novel out-of-catalog strategies must be placed in `novel_proposals`.
        for choice in &proposal.choices {
            let slug = canonical_card_slug(choice);
            if self.excluded_strategy_ids.contains(&slug)
                || self.forbidden_actions.contains(&choice.trim().to_ascii_lowercase())
                || self.forbidden_actions.contains(&slug)
            {
                findings.push(ConflictFinding {
                    code: "EXCLUDED_STRATEGY_CHOSEN".to_string(),
                    nodes: vec![choice.clone()],
                    message: format!(
                        "strategy '{}' was excluded by user constraint and cannot be chosen",
                        choice
                    ),
                });
                continue;
            }
            if let Some(library) = lib {
                if !library.is_active(choice) {
                    findings.push(ConflictFinding {
                        code: "UNKNOWN_OR_RETRACTED_STRATEGY".to_string(),
                        nodes: vec![choice.clone()],
                        message: format!(
                            "strategy '{}' is missing or retracted in the active catalog; place novel strategies in 'novel_proposals'",
                            choice
                        ),
                    });
                }
            }
        }
        // Validate tradeoffs carry rationale (never reject merely because a tradeoff exists!).
        for note in &proposal.tradeoffs {
            if note.rationale.trim().is_empty() {
                findings.push(ConflictFinding {
                    code: "TRADEOFF_MISSING_RATIONALE".to_string(),
                    nodes: note.choices.clone(),
                    message: "tradeoff note must explain how the choices are balanced".to_string(),
                });
            }
        }
        findings.extend(evaluate_nodes_constraints(
            &proposal.nodes,
            &self.resource_capacities,
            &self.forbidden_actions,
            &self.excluded_strategy_ids,
        ));

        self.chosen_ids = proposal.choices.clone();
        self.novel_proposals = proposal.novel_proposals.clone();
        self.tradeoff_notes = proposal.tradeoffs.clone();
        self.conflicts = findings.clone();
        self.state = SessionState::Checked;

        if findings.is_empty() {
            Ok(())
        } else {
            Err(findings)
        }
    }

    pub fn commit(&mut self, proposal: &PlanProposal) -> Result<Vec<String>, Vec<ConflictFinding>> {
        self.commit_with_library(proposal, None)
    }

    pub fn commit_with_library(
        &mut self,
        proposal: &PlanProposal,
        lib: Option<&ExperienceLibrary>,
    ) -> Result<Vec<String>, Vec<ConflictFinding>> {
        self.check_proposal_with_library(proposal, lib)?;
        self.committed_nodes = proposal.nodes.iter().map(|n| n.id.clone()).collect();
        self.committed_plan_nodes = proposal.nodes.clone();
        self.invalidated_nodes.clear();
        self.state = SessionState::Committed;
        Ok(self.committed_nodes.clone())
    }

    /// Observe new facts; keep compatibility with legacy call signature while automatically
    /// updating capacities/prohibitions found in `new_facts` and re-checking committed nodes!
    pub fn observe(
        &mut self,
        new_facts: &Value,
        affected_node_ids: Vec<String>,
        note: impl Into<String>,
    ) {
        self.observe_with_updates(
            new_facts,
            BTreeMap::new(),
            BTreeSet::new(),
            BTreeSet::new(),
            affected_node_ids,
            note,
        );
    }

    /// Observe new facts, capacity changes, or prohibition changes.
    /// Automatically re-evaluates all committed nodes and marks ONLY violated/overflowing nodes
    /// (plus any manually flagged ones) as invalidated — unaffected nodes remain intact!
    pub fn observe_with_updates(
        &mut self,
        new_facts: &Value,
        updated_capacities: BTreeMap<String, u64>,
        added_forbids: BTreeSet<String>,
        removed_forbids: BTreeSet<String>,
        manual_invalidated: Vec<String>,
        note: impl Into<String>,
    ) -> Vec<String> {
        self.fact_version += 1;
        self.fact_digest = sha256_prefixed(canonical_json(new_facts).as_bytes());

        for (k, v) in extract_capacities_from_facts(new_facts) {
            self.resource_capacities.insert(k, v);
        }
        for (k, v) in updated_capacities {
            self.resource_capacities.insert(k.trim().to_ascii_lowercase(), v);
        }
        for f in removed_forbids {
            let low = f.trim().to_ascii_lowercase();
            self.forbidden_actions.remove(&low);
            self.excluded_strategy_ids.remove(&canonical_card_slug(&low));
        }
        for f in extract_forbids_from_facts(new_facts).into_iter().chain(added_forbids.into_iter()) {
            let low = f.trim().to_ascii_lowercase();
            if !low.is_empty() {
                self.excluded_strategy_ids.insert(canonical_card_slug(&low));
                self.forbidden_actions.insert(low);
            }
        }

        // Automatically re-check committed plan nodes against the updated state!
        let mut auto_invalid: BTreeSet<String> = BTreeSet::new();
        if !self.committed_plan_nodes.is_empty() {
            let recheck = evaluate_nodes_constraints(
                &self.committed_plan_nodes,
                &self.resource_capacities,
                &self.forbidden_actions,
                &self.excluded_strategy_ids,
            );
            for finding in recheck {
                for nid in finding.nodes {
                    auto_invalid.insert(nid);
                }
            }
        }
        for nid in manual_invalidated {
            if !nid.trim().is_empty() {
                auto_invalid.insert(nid);
            }
        }
        let invalid_vec: Vec<String> = auto_invalid.into_iter().collect();
        self.invalidated_nodes = invalid_vec.clone();
        self.observations.push(json!({
            "fact_version": self.fact_version,
            "affected_nodes": invalid_vec,
            "resource_capacities": self.resource_capacities,
            "note": note.into(),
        }));
        self.state = SessionState::Observed;
        self.invalidated_nodes.clone()
    }

    pub fn lineage_json(&self) -> Value {
        json!({
            "session_id": self.session_id,
            "state": format!("{:?}", self.state),
            "fact_version": self.fact_version,
            "fact_digest": self.fact_digest,
            "resource_capacities": self.resource_capacities,
            "forbidden_actions": self.forbidden_actions.iter().collect::<Vec<_>>(),
            "excluded_strategy_ids": self.excluded_strategy_ids.iter().collect::<Vec<_>>(),
            "retrieved_ids": self.retrieved_ids,
            "chosen_ids": self.chosen_ids,
            "novel_proposals": self.novel_proposals,
            "tradeoffs_recorded": self.tradeoff_notes.len(),
            "conflicts": self.conflicts.iter().map(|c| json!({
                "code": c.code, "nodes": c.nodes, "message": c.message
            })).collect::<Vec<_>>(),
            "committed_nodes": self.committed_nodes,
            "invalidated_nodes": self.invalidated_nodes,
            "observations_count": self.observations.len(),
        })
    }

    pub fn to_persisted_json(&self, retrieved: Option<&Value>) -> Value {
        json!({
            "session": self.lineage_json(),
            "resource_capacities": self.resource_capacities,
            "forbidden_actions": self.forbidden_actions.iter().collect::<Vec<_>>(),
            "excluded_strategy_ids": self.excluded_strategy_ids.iter().collect::<Vec<_>>(),
            "committed_plan_nodes": self.committed_plan_nodes.iter().map(ActionNode::to_json).collect::<Vec<_>>(),
            "observations": self.observations,
            "retrieved": retrieved.cloned().unwrap_or(Value::Null),
        })
    }

    pub fn from_persisted_json(saved: &Value) -> Result<Self, String> {
        let s_obj = saved.get("session").ok_or("corrupt session file: missing 'session'")?;
        let str_vec = |obj: &Value, key: &str| -> Vec<String> {
            obj.get(key)
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default()
        };
        let caps: BTreeMap<String, u64> = saved
            .get("resource_capacities")
            .or_else(|| s_obj.get("resource_capacities"))
            .and_then(Value::as_object)
            .map(|m| {
                m.iter()
                    .filter_map(|(k, v)| v.as_u64().map(|n| (k.trim().to_ascii_lowercase(), n)))
                    .collect()
            })
            .unwrap_or_default();
        let forbid: BTreeSet<String> = saved
            .get("forbidden_actions")
            .or_else(|| s_obj.get("forbidden_actions"))
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(|s| s.trim().to_ascii_lowercase()).collect())
            .unwrap_or_default();
        let excluded: BTreeSet<String> = saved
            .get("excluded_strategy_ids")
            .or_else(|| s_obj.get("excluded_strategy_ids"))
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(canonical_card_slug).collect())
            .unwrap_or_default();
        let committed_plan_nodes: Vec<ActionNode> = saved
            .get("committed_plan_nodes")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .enumerate()
                    .map(|(i, n)| ActionNode::from_json(n, i))
                    .collect()
            })
            .unwrap_or_default();
        let observations: Vec<Value> = saved
            .get("observations")
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        Ok(Self {
            session_id: s_obj.get("session_id").and_then(Value::as_str).unwrap_or("").into(),
            state: SessionState::from_str(s_obj.get("state").and_then(Value::as_str).unwrap_or("Opened")),
            fact_version: s_obj.get("fact_version").and_then(Value::as_u64).unwrap_or(1),
            fact_digest: s_obj.get("fact_digest").and_then(Value::as_str).unwrap_or("").into(),
            resource_capacities: caps,
            forbidden_actions: forbid,
            excluded_strategy_ids: excluded,
            retrieved_ids: str_vec(s_obj, "retrieved_ids"),
            chosen_ids: str_vec(s_obj, "chosen_ids"),
            novel_proposals: str_vec(s_obj, "novel_proposals"),
            tradeoff_notes: Vec::new(),
            conflicts: Vec::new(),
            invalidated_nodes: str_vec(s_obj, "invalidated_nodes"),
            committed_nodes: str_vec(s_obj, "committed_nodes"),
            committed_plan_nodes,
            observations,
        })
    }
}

fn split_on_switches(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut rest = text;
    while !rest.is_empty() {
        let mut earliest: Option<(usize, &str)> = None;
        for marker in SWITCH_MARKERS {
            if let Some(pos) = rest.find(marker) {
                if pos > 0 && earliest.map_or(true, |(best, _)| pos < best) {
                    earliest = Some((pos, marker));
                }
            }
        }
        if let Some((pos, _marker)) = earliest {
            out.push(rest[..pos].trim().to_string());
            rest = &rest[pos..];
        } else {
            out.push(rest.trim().to_string());
            break;
        }
    }
    out
}

fn is_negated_clause(clause: &str) -> bool {
    let trimmed = clause.trim();
    if trimmed.is_empty() {
        return false;
    }
    // Remove non-negating conjunctions like "不仅"/"不只" before checking negation markers.
    let mut scrubbed = trimmed.to_string();
    for guard in NON_NEGATION_GUARDS {
        if scrubbed.contains(guard) {
            scrubbed = scrubbed.replace(guard, " ");
        }
    }
    NEGATION_MARKERS.iter().any(|m| {
        if m.ends_with(' ') {
            // English word-boundary check
            scrubbed.starts_with(m) || scrubbed.contains(&format!(" {m}"))
        } else {
            scrubbed.contains(m)
        }
    })
}

fn strip_negation_markers(clause: &str) -> String {
    let mut out = clause.trim().to_string();
    // Strip leading polite/temporal prefixes ONLY at clause start (never strip single chars like
    // "请" inside words such as "邀请制" or "申请"!).
    for lead in ["这次请", "请先", "请你", "请帮我", "请", "这次", "现在", "目前", "我们", "咱们"] {
        if let Some(rest) = out.strip_prefix(lead) {
            out = rest.trim().to_string();
        }
    }
    for m in NEGATION_MARKERS {
        out = out.replace(m, " ");
    }
    for filler in ["这次请", "这次", "现在", "目前", "我们", "咱们", "已经"] {
        out = out.replace(filler, " ");
    }
    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn extract_tokens(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut ascii_buf = String::new();
    let mut cjk_buf: Vec<char> = Vec::new();

    let flush_ascii = |buf: &mut String, out: &mut Vec<String>| {
        if !buf.is_empty() {
            out.push(std::mem::take(buf));
        }
    };
    let flush_cjk = |buf: &mut Vec<char>, out: &mut Vec<String>| {
        if buf.len() == 1 {
            out.push(buf[0].to_string());
        } else if buf.len() >= 2 {
            for w in buf.windows(2) {
                out.push(w.iter().collect());
            }
        }
        buf.clear();
    };

    for ch in text.chars() {
        if ch.is_ascii_alphanumeric() || ch == '_' {
            flush_cjk(&mut cjk_buf, &mut out);
            ascii_buf.push(ch.to_ascii_lowercase());
        } else if ('\u{4e00}'..='\u{9fff}').contains(&ch) {
            flush_ascii(&mut ascii_buf, &mut out);
            cjk_buf.push(ch);
        } else {
            flush_ascii(&mut ascii_buf, &mut out);
            flush_cjk(&mut cjk_buf, &mut out);
        }
    }
    flush_ascii(&mut ascii_buf, &mut out);
    flush_cjk(&mut cjk_buf, &mut out);
    out
}

fn card_from_json(v: &Value) -> Option<ExperienceCard> {
    let id = v.get("id").and_then(Value::as_str)?.trim();
    if id.is_empty() {
        return None;
    }
    let vec_str = |key: &str| -> Vec<String> {
        v.get(key)
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default()
    };
    Some(ExperienceCard {
        id: id.to_string(),
        product: v.get("product").and_then(Value::as_str).unwrap_or("family").into(),
        title: v.get("title").and_then(Value::as_str).unwrap_or(id).into(),
        mechanism: v.get("mechanism").and_then(Value::as_str).unwrap_or("experience").into(),
        principle: v.get("principle").and_then(Value::as_str).unwrap_or("").into(),
        symptoms: vec_str("symptoms"),
        tags: vec_str("tags"),
        audience: v.get("audience").and_then(Value::as_str).unwrap_or("").into(),
        failure_modes: vec_str("failure_modes"),
        counterexamples: vec_str("counterexamples"),
        prerequisites: vec_str("prerequisites"),
        observable_metric: v.get("observable_metric").and_then(Value::as_str).unwrap_or("").into(),
        stop_condition: v.get("stop_condition").and_then(Value::as_str).unwrap_or("").into(),
        historical_runs: v.get("historical_runs").and_then(Value::as_u64).unwrap_or(0),
        retracted: v.get("retracted").and_then(Value::as_bool).unwrap_or(false),
        source_ref: v.get("source_ref").and_then(Value::as_str).unwrap_or("user").into(),
        version: v.get("version").and_then(Value::as_u64).unwrap_or(1) as u32,
    })
}

fn is_stopword(tok: &str) -> bool {
    matches!(
        tok,
        "不要" | "不做" | "不用" | "别做" | "怎么" | "可以" | "现在" | "我们" | "一个" | "这个"
            | "那个" | "还是" | "已经" | "没有" | "需要" | "应该" | "进行" | "关于" | "这次"
            | "适合" | "接受" | "算了" | "问题" | "the" | "and" | "for" | "with" | "not" | "dont"
    )
}
