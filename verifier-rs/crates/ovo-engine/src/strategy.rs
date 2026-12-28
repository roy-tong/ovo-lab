//! AI-Native experience library, general clause negation & host-expanded retrieval,
//! real time-interval overlap conflict checking, and the unified
//! `open/inspect/propose/check/commit/observe` decision session protocol.
use crate::neural_embed::{
    active_backend_name, segment_morphological_words, MultiAspectNeuralIndex,
};
use ovo_verify_core::{canonical_json, sha256_prefixed};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::sync::{Arc, RwLock};

/// Non-negating Chinese compound words containing "不" or "别" that must NOT trigger negation.
const NON_NEGATION_GUARDS: &[&str] = &[
    "不仅", "不只", "不但", "不止", "不如", "不然", "不管", "不论",
    "分别", "特别", "区别", "类别", "识别", "级别", "个别", "差别",
    "告别", "性别", "别人", "别的", "判别", "鉴别", "辨别",
    "点取消", "点击取消", "取消订阅", "取消订单", "取消续费",
];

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

/// Map any current or historical product label into the 4 canonical 3+1 domains:
/// `adovo` (omnichannel paid + organic growth + marketing copy),
/// `verovo` (economic verification + route-bench/content-audit + Proof Bundle),
/// `resovo` (Research Kernel + buyer research spine + editorial/Deck publication),
/// `vidovo` (spatial cinematography & intelligent editing).
pub fn canonical_product_domain(raw_product: &str, card_id: &str) -> &'static str {
    let p = raw_product.trim().to_ascii_lowercase();
    let cid = card_id.trim().to_ascii_lowercase();
    match p.as_str() {
        "adovo" | "growovo" | "mkt" => "adovo",
        "verovo" | "ovo-lab" | "verovo-ledger" => "verovo",
        "vidovo" | "uep" | "360agent" => "vidovo",
        "resovo" | "askovo" => "resovo",
        "folovo" => {
            if cid.starts_with("content:")
                || cid.contains("xiaohongshu")
                || cid.contains(".x.")
                || cid.contains("wechat")
                || cid.contains("lander")
                || cid.contains("retainer")
            {
                "adovo"
            } else {
                "resovo"
            }
        }
        _ => {
            if cid.starts_with("adovo:") || cid.starts_with("growovo:") || cid.starts_with("content:") {
                "adovo"
            } else if cid.starts_with("vidovo:") || cid.starts_with("uep:") {
                "vidovo"
            } else if cid.starts_with("verovo:") {
                "verovo"
            } else {
                "resovo"
            }
        }
    }
}

/// Match a card against a requested product filter, supporting both the 4 canonical
/// domains (`adovo`, `verovo`, `resovo`, `vidovo`) and historical aliases (`growovo`, `mkt`,
/// `askovo`, `folovo`, `uep`, `360agent`) seamlessly.
pub fn matches_product_filter(card: &ExperienceCard, filter: &str) -> bool {
    let f = filter.trim().to_ascii_lowercase();
    if f.is_empty() || f == "all" || f == "family" {
        return true;
    }
    match f.as_str() {
        "adovo" | "growovo" | "mkt" => card.product.eq_ignore_ascii_case("adovo"),
        "verovo" | "verovo-ledger" => card.product.eq_ignore_ascii_case("verovo"),
        "vidovo" | "uep" | "360agent" => card.product.eq_ignore_ascii_case("vidovo"),
        "resovo" | "askovo" => card.product.eq_ignore_ascii_case("resovo"),
        "folovo" => {
            card.product.eq_ignore_ascii_case("resovo")
                || (card.product.eq_ignore_ascii_case("adovo")
                    && (card.id.starts_with("folovo:") || card.id.starts_with("content:folovo.")))
        }
        other => card.product.eq_ignore_ascii_case(other),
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
            "applicability_contract": {
                "requires_all_prerequisites": !self.prerequisites.is_empty(),
                "reject_on_failure_mode_or_counterexample": !self.failure_modes.is_empty() || !self.counterexamples.is_empty(),
            },
        })
    }

    pub fn to_catalog_summary(&self) -> Value {
        json!({
            "id": self.id,
            "product": self.product,
            "title": self.title,
            "mechanism": self.mechanism,
            "principle": self.principle,
            "tags": self.tags,
            "symptoms": self.symptoms,
            "failure_modes": self.failure_modes,
            "counterexamples": self.counterexamples,
            "observable_metric": self.observable_metric,
            "stop_condition": self.stop_condition,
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
    /// Content-only mechanism/principle/symptom tokens used for ID-agnostic family clustering.
    core_tokens: BTreeSet<String>,
    symptom_tokens: Vec<(String, Vec<String>)>,
    prereq_clause_tokens: Vec<BTreeSet<String>>,
    prereq_aud_tokens: BTreeSet<String>,
}

impl CardIndex {
    fn build(card: &ExperienceCard) -> Self {
        let title_lower = card.title.to_lowercase();
        // Strip product namespace prefix from identity tokens so `growovo:...` cards never
        // share false-negative token hits on `"growovo"`!
        let bare_slug = canonical_card_slug(&card.id);
        let identity_lower = format!(
            "{} {} {} {}",
            bare_slug.replace('-', " ").replace(':', " "),
            card.title,
            card.mechanism,
            card.tags.join(" ")
        )
        .to_lowercase();
        let core_text = format!(
            "{} {} {}",
            card.principle,
            card.symptoms.join(" "),
            card.tags.join(" ")
        )
        .to_lowercase();
        let full_lower = format!(
            "{} {} {} {} {}",
            identity_lower,
            core_text,
            card.audience,
            card.prerequisites.join(" "),
            card.failure_modes.join(" ")
        )
        .to_lowercase();
        let id_tokens: BTreeSet<String> = extract_tokens(&identity_lower).into_iter().collect();
        let full_tokens: BTreeSet<String> = extract_tokens(&full_lower).into_iter().collect();
        let core_tokens: BTreeSet<String> = extract_tokens(&core_text)
            .into_iter()
            .filter(|t| !is_stopword(t))
            .collect();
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
        let prereq_clause_tokens: Vec<BTreeSet<String>> = card
            .prerequisites
            .iter()
            .map(|p| {
                extract_tokens(&p.to_lowercase())
                    .into_iter()
                    .filter(|t| !is_stopword(t) && t.chars().count() >= 2)
                    .collect()
            })
            .filter(|s: &BTreeSet<String>| !s.is_empty())
            .collect();
        let mut prereq_aud_tokens: BTreeSet<String> = extract_tokens(&card.audience.to_lowercase())
            .into_iter()
            .filter(|t| !is_stopword(t) && t.chars().count() >= 2)
            .collect();
        for ps in &prereq_clause_tokens {
            for t in ps {
                prereq_aud_tokens.insert(t.clone());
            }
        }
        Self {
            title_lower,
            identity_lower,
            full_lower,
            id_tokens,
            full_tokens,
            core_tokens,
            symptom_tokens,
            prereq_clause_tokens,
            prereq_aud_tokens,
        }
    }
}

/// Content-derived near-duplicate / strategy-family predicate (100% invariant to card IDs,
/// document provenance `source_ref`, store/region prefixes, and insertion order).
/// Document provenance (`source_ref`) is NEVER equated with functional substitutability:
/// one playbook/handbook can legitimately define many distinct strategies.
fn cards_in_same_strategy_family(
    a: &ExperienceCard,
    idx_a: &CardIndex,
    b: &ExperienceCard,
    idx_b: &CardIndex,
) -> bool {
    if !a.product.eq_ignore_ascii_case(&b.product) {
        return false;
    }
    let min_len = idx_a.core_tokens.len().min(idx_b.core_tokens.len());
    if min_len == 0 {
        return false;
    }
    let inter = idx_a
        .core_tokens
        .iter()
        .filter(|t| idx_b.core_tokens.contains(*t))
        .count();
    let overlap_coeff = inter as f64 / min_len as f64;
    let union = idx_a.core_tokens.len() + idx_b.core_tokens.len() - inter;
    let jaccard = if union > 0 { inter as f64 / union as f64 } else { 0.0 };
    let same_mech = !a.mechanism.trim().is_empty()
        && a.mechanism.eq_ignore_ascii_case(&b.mechanism);
    (same_mech && (jaccard >= 0.45 || overlap_coeff >= 0.60)) || overlap_coeff >= 0.72
}

/// First-class AI-Native structured intent input (zero surface-text keyword heuristics!).
#[derive(Debug, Clone, Default)]
pub struct StructuredQuery {
    pub goals: Vec<String>,
    pub symptoms: Vec<String>,
    pub context_facts: Value,
    pub hard_exclusions: Vec<String>,
}

/// Dynamic, runtime-mutable experience library (no recompile needed on add/retract).
#[derive(Debug, Default, Clone)]
pub struct ExperienceLibrary {
    cards: BTreeMap<String, ExperienceCard>,
    index: BTreeMap<String, CardIndex>,
    doc_freq: BTreeMap<String, usize>,
    neural_cache: Arc<RwLock<Option<Arc<MultiAspectNeuralIndex>>>>,
}

impl ExperienceLibrary {
    pub fn new() -> Self {
        Self::default()
    }

    fn invalidate_neural_cache(&mut self) {
        self.neural_cache = Arc::new(RwLock::new(None));
    }

    pub fn neural_index(&self) -> Arc<MultiAspectNeuralIndex> {
        if let Ok(guard) = self.neural_cache.read() {
            if let Some(hit) = guard.as_ref() {
                return Arc::clone(hit);
            }
        }
        let prepared: Vec<(String, Vec<String>, Vec<String>)> = self
            .active_cards()
            .map(|c| {
                let when_w = segment_morphological_words(&format!(
                    "{} {} {}",
                    c.title,
                    c.symptoms.join(" "),
                    c.audience
                ));
                let how_w = segment_morphological_words(&format!(
                    "{} {} {}",
                    c.mechanism.replace('_', " "),
                    c.principle,
                    c.tags.join(" ")
                ));
                (c.id.clone(), when_w, how_w)
            })
            .collect();
        let built = Arc::new(MultiAspectNeuralIndex::build(
            prepared.iter().map(|(id, w, h)| (id, w, h)),
        ));
        if let Ok(mut guard) = self.neural_cache.write() {
            *guard = Some(Arc::clone(&built));
        }
        built
    }

    pub fn upsert(&mut self, card: ExperienceCard) {
        if let Some(old_idx) = self.index.remove(&card.id) {
            for tok in old_idx.full_tokens {
                if let Some(cnt) = self.doc_freq.get_mut(&tok) {
                    if *cnt <= 1 {
                        self.doc_freq.remove(&tok);
                    } else {
                        *cnt -= 1;
                    }
                }
            }
        }
        let idx = CardIndex::build(&card);
        for tok in &idx.full_tokens {
            *self.doc_freq.entry(tok.clone()).or_insert(0) += 1;
        }
        self.index.insert(card.id.clone(), idx);
        self.cards.insert(card.id.clone(), card);
        self.invalidate_neural_cache();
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
            self.invalidate_neural_cache();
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
        if matched {
            self.invalidate_neural_cache();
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
            .filter(|c| product_filter.map_or(true, |p| matches_product_filter(c, p)))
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

    /// Parse natural language into positive goal clauses vs bounded negated target spans.
    /// Crucially bounds negated targets to the immediate post-negation (or pre-suffix) object window
    /// while keeping preceding descriptive context positive — preventing descriptive subordinate clauses
    /// (like "...把历史数据全部锁死不交钱不让看") from collateral-excluding dozens of unrelated cards!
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
                    let (pre_pos, neg_span) = extract_bounded_negation_span(s);
                    if let Some(p) = pre_pos {
                        positive_clauses.push(p);
                    }
                    if !neg_span.is_empty() {
                        excluded_clauses.push(neg_span);
                    }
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

    /// Pure AI-Native structured retrieval: ZERO surface-text negation heuristics run!
    /// Uses Host AI's structured `goals` + `symptoms` + `context_facts` + `hard_exclusions`.
    pub fn retrieve_structured(
        &self,
        sq: &StructuredQuery,
        product_filter: Option<&str>,
        limit: usize,
    ) -> RetrievalResult {
        let primary_q = if !sq.goals.is_empty() {
            sq.goals.join(" ")
        } else {
            sq.symptoms.join(" ")
        };
        let mut expanded = sq.goals.clone();
        expanded.extend(sq.symptoms.iter().cloned());
        let facts_opt = if sq.context_facts.is_null() {
            None
        } else {
            Some(&sq.context_facts)
        };
        self.retrieve_with_authoritative_context_and_facts(
            &primary_q,
            &expanded,
            &sq.hard_exclusions,
            true,
            product_filter,
            facts_opt,
            limit,
        )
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
        // Query expansion NEVER cancels user prohibitions from `query`.
        // Surface negation fallback is ONLY disabled when the caller explicitly passes
        // `host_exclusions_authoritative = true` via `retrieve_with_authoritative_context`.
        self.retrieve_with_authoritative_context(
            query,
            expanded_queries,
            explicit_exclusions,
            false,
            product_filter,
            limit,
        )
    }

    /// Retrieval separating Host-AI authoritative semantic reformulations (`host_exclusions_authoritative = true`)
    /// from raw surface-text fallback heuristics (`host_exclusions_authoritative = false`).
    pub fn retrieve_with_authoritative_context(
        &self,
        query: &str,
        expanded_queries: &[String],
        explicit_exclusions: &[String],
        host_exclusions_authoritative: bool,
        product_filter: Option<&str>,
        limit: usize,
    ) -> RetrievalResult {
        self.retrieve_with_authoritative_context_and_facts(
            query,
            expanded_queries,
            explicit_exclusions,
            host_exclusions_authoritative,
            product_filter,
            None,
            limit,
        )
    }

    /// Context-aware multi-signal retrieval with orthogonal channels:
    /// 1. Exact strategy ID exclusions (`product:slug` or known card ID) ONLY exclude that exact slug
    ///    and NEVER tokenize into fuzzy keyword bans across sibling strategies.
    /// 2. Concept/phrase exclusions match semantic fields without namespace/number collisions.
    /// 3. Scoped contrast in surface text (e.g. "上海暂停邀请制，深圳的邀请制继续") is NOT treated as
    ///    a global ban when the same concept is simultaneously affirmed in a positive clause.
    /// 4. Context facts guide representative selection inside near-duplicate variant clusters
    ///    (preferring general base cards when no store/region prerequisite is specified, and
    ///    preferring matching regional/store variants when context facts specify them).
    pub fn retrieve_with_authoritative_context_and_facts(
        &self,
        query: &str,
        expanded_queries: &[String],
        explicit_exclusions: &[String],
        host_exclusions_authoritative: bool,
        product_filter: Option<&str>,
        context_facts: Option<&Value>,
        limit: usize,
    ) -> RetrievalResult {
        let intent = Self::parse_intent(query);
        let mut pos_set: BTreeSet<String> = if host_exclusions_authoritative {
            extract_tokens(&query.to_lowercase()).into_iter().collect()
        } else {
            intent.positive_terms.iter().cloned().collect()
        };
        for exp in expanded_queries {
            for tok in extract_tokens(&exp.to_lowercase()) {
                pos_set.insert(tok);
            }
        }

        // Extract structured context value tokens from `context_facts` (ignoring `"query"` echo and
        // generic schema keys like `"region"`/`"stage"`) for context-specificity reranking on query hits.
        let mut fact_context_tokens: BTreeSet<String> = BTreeSet::new();
        if let Some(facts) = context_facts {
            if let Some(obj) = facts.as_object() {
                for (k, v) in obj {
                    if k == "query" {
                        continue;
                    }
                    for tok in extract_tokens(&canonical_json(v).to_lowercase()) {
                        if !is_stopword(&tok) && tok.chars().count() >= 2 {
                            fact_context_tokens.insert(tok);
                        }
                    }
                }
            }
        }

        let pos_clause_joined = intent.positive_clauses.join(" ");
        let pos_clause_tokens: BTreeSet<String> = intent.positive_terms.iter().cloned().collect();

        // Surface negation terms: ONLY include terms from excluded clauses that are NOT simultaneously
        // affirmed in a positive clause (prevents regional contrast like "上海暂停邀请制，深圳邀请制继续"
        // from globally banning invite-scarcity across all scopes!).
        let mut neg_set: BTreeSet<String> = if host_exclusions_authoritative {
            BTreeSet::new()
        } else {
            intent
                .excluded_terms
                .iter()
                .filter(|t| !pos_clause_tokens.contains(*t))
                .cloned()
                .collect()
        };
        let mut explicit_excl_slugs: BTreeSet<String> = BTreeSet::new();
        let mut explicit_excl_phrases: Vec<String> = Vec::new();
        for ex in explicit_exclusions {
            let low = ex.trim().to_lowercase();
            if low.is_empty() {
                continue;
            }
            // Orthogonal Channel A: if `ex` resolves to a known card in the library OR is a
            // structured `namespace:slug` identifier without spaces, treat it STRICTLY as an
            // exact card ID ban — NEVER split it into fuzzy tokens that collateral-ban other cards!
            let is_exact_card_id = self.get(&low).is_some()
                || (low.contains(':') && !low.contains(char::is_whitespace));
            if is_exact_card_id {
                explicit_excl_slugs.insert(canonical_card_slug(&low));
                continue;
            }
            // Orthogonal Channel B: natural-language concept / tactic exclusion phrase.
            explicit_excl_slugs.insert(canonical_card_slug(&low));
            explicit_excl_phrases.push(low.clone());
            for tok in extract_tokens(&low) {
                neg_set.insert(tok);
            }
        }

        let is_noise_neg_token = |t: &str| -> bool {
            is_stopword(t)
                || t.chars().all(|c| c.is_ascii_digit())
                || (t.is_ascii() && t.len() <= 2)
                || matches!(
                    t,
                    "growovo"
                        | "askovo"
                        | "verovo"
                        | "folovo"
                        | "vidovo"
                        | "resovo"
                        | "adovo"
                        | "family"
                        | "ovo"
                        | "自动"
                        | "手动"
                        | "人工"
                        | "实时"
                        | "动态"
                        | "静态"
                        | "全局"
                        | "局部"
                        | "默认"
                        | "强制"
                        | "直接"
                        | "独立"
                        | "统一"
                        | "批量"
                        | "单次"
                )
        };
        let neg_meaningful: BTreeSet<String> = neg_set
            .into_iter()
            .filter(|t| !is_noise_neg_token(t))
            .collect();
        let pos_meaningful: BTreeSet<String> = pos_set
            .into_iter()
            .filter(|t| !is_stopword(t))
            .collect();

        let mut lex_candidates: Vec<(i64, i64, String, Vec<String>)> = Vec::new();
        let mut sem_candidates: Vec<(f32, String)> = Vec::new();
        let mut excluded: Vec<Value> = Vec::new();
        let mut counterexamples: Vec<Value> = Vec::new();

        // Build / fetch cached whitened multi-aspect neural semantic index (`v_when` + `v_how`).
        let neural_idx = self.neural_index();
        let mut neural_query_texts: Vec<String> = if host_exclusions_authoritative || intent.positive_clauses.is_empty() {
            vec![query.to_string()]
        } else {
            intent.positive_clauses.clone()
        };
        for exp in expanded_queries {
            if !exp.trim().is_empty() {
                neural_query_texts.push(exp.clone());
            }
        }
        let q_neural_vec = neural_idx.embed_query(&neural_query_texts);

        // Precompute IDF weights for query tokens across the active corpus so common store/boilerplate
        // terms automatically down-weight at 10x+ corpus scale while discriminative symptoms stand out.
        let n_docs = self.cards.len().max(1) as f64;
        let avg_doc_tokens: f64 = {
            let sum_toks: usize = self.index.values().map(|ci| ci.full_tokens.len().max(1)).sum();
            (sum_toks as f64 / (self.index.len().max(1) as f64)).max(12.0)
        };
        let idf_weights: BTreeMap<&str, i64> = pos_meaningful
            .iter()
            .map(|tok| {
                let df = self.doc_freq.get(tok).copied().unwrap_or(0) as f64;
                let idf = (1.0 + ((n_docs - df + 0.5).max(0.5) / (df + 0.5))).ln();
                // Fixed-point 10x scale clamped to [4, 45] (0.4x .. 4.5x).
                let scaled = (idf * 10.0).round().clamp(4.0, 45.0) as i64;
                (tok.as_str(), scaled)
            })
            .collect();

        for card in self.active_cards() {
            if let Some(pf) = product_filter {
                if !matches_product_filter(card, pf) {
                    continue;
                }
            }
            let Some(cidx) = self.index.get(&card.id) else {
                continue;
            };
            let card_slug = canonical_card_slug(&card.id);

            // 1. Check explicit Host/User ID, slug-segment, or phrase exclusions FIRST.
            let slug_segments: Vec<&str> = card_slug.split('-').collect();
            let explicit_id_match = explicit_excl_slugs.contains(&card_slug)
                || explicit_excl_phrases.iter().any(|p| {
                    let norm_p = p.replace('_', "-");
                    let p_words: Vec<&str> = norm_p
                        .split(|c: char| c == '-' || c.is_whitespace())
                        .filter(|w| !w.is_empty() && !is_stopword(w))
                        .collect();
                    let slug_seg_hit = if p_words.len() == 1 {
                        let w = p_words[0];
                        let long_enough = if w.is_ascii() {
                            w.len() >= 4
                        } else {
                            w.chars().count() >= 2
                        };
                        long_enough
                            && (slug_segments.iter().any(|seg| *seg == w)
                                || card.tags.iter().any(|t| {
                                    let tl = t.to_lowercase();
                                    tl == w || tl.contains(w)
                                }))
                    } else if p_words.len() >= 2 {
                        p_words.iter().all(|w| {
                            slug_segments.iter().any(|seg| *seg == *w)
                                || cidx.id_tokens.contains(*w)
                        })
                    } else {
                        false
                    };
                    slug_seg_hit
                        || (p.chars().count() >= 2
                            && (cidx.title_lower.contains(p.as_str())
                                || p.contains(&cidx.title_lower)
                                || card.tags.iter().any(|t| t.to_lowercase() == *p)))
                });

            // 2. Check negated tokens / surface-text heuristic ONLY when not overridden by Host AI.
            let neg_hits: Vec<String> = neg_meaningful
                .iter()
                .filter(|tok| {
                    cidx.id_tokens.contains(*tok)
                        || (tok.chars().count() >= 2 && cidx.identity_lower.contains(tok.as_str()))
                })
                .cloned()
                .collect();
            let neg_direct_title = if host_exclusions_authoritative {
                false
            } else {
                intent.excluded_clauses.iter().any(|cl| {
                    let cleaned = strip_negation_markers(cl);
                    let cleaned_trimmed = cleaned.trim();
                    let also_affirmed = !pos_clause_joined.is_empty()
                        && (pos_clause_joined.contains(&cidx.title_lower)
                            || card.tags.iter().any(|t| {
                                let tl = t.to_lowercase();
                                tl.chars().count() >= 2 && pos_clause_joined.contains(&tl)
                            }));
                    !also_affirmed
                        && !cleaned_trimmed.is_empty()
                        && (cleaned_trimmed.contains(&cidx.title_lower)
                            || (cleaned_trimmed.chars().count() >= 2 && cidx.title_lower.contains(cleaned_trimmed))
                            || card.tags.iter().any(|t| {
                                let tl = t.to_lowercase();
                                tl.chars().count() >= 2
                                    && !is_noise_neg_token(&tl)
                                    && cleaned_trimmed.contains(&tl)
                            }))
                })
            };

            let should_exclude = if host_exclusions_authoritative {
                explicit_id_match
                    || (!explicit_excl_phrases.is_empty() && neg_hits.len() >= 2)
            } else {
                explicit_id_match || neg_direct_title || neg_hits.len() >= 2
            };

            if should_exclude {
                excluded.push(json!({
                    "id": card.id,
                    "title": card.title,
                    "reason": if explicit_id_match || host_exclusions_authoritative {
                        "excluded_by_explicit_constraint"
                    } else {
                        "excluded_by_user_negation"
                    },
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

            let mut id_title_score: i64 = 0;
            let mut body_score: i64 = 0;
            let mut matched = Vec::new();
            for tok in &pos_meaningful {
                let w = *idf_weights.get(tok.as_str()).unwrap_or(&10);
                if cidx.id_tokens.contains(tok) {
                    id_title_score += (12 * w) / 10;
                    matched.push(tok.clone());
                } else if cidx.full_tokens.contains(tok) {
                    body_score += (7 * w) / 10;
                    matched.push(tok.clone());
                } else if tok.chars().count() >= 2 && cidx.full_lower.contains(tok.as_str()) {
                    body_score += (4 * w) / 10;
                    matched.push(tok.clone());
                }
            }
            // Deduplicate matched symptom tokens across the card so verbose cards with 7 long
            // symptom sentences never receive 7x credit for repeating a single shared bigram!
            let mut seen_sym_toks: BTreeSet<&str> = BTreeSet::new();
            let mut sym_total: i64 = 0;
            for (sym, sym_toks) in &cidx.symptom_tokens {
                let mut hit_this_sym = false;
                for t in sym_toks {
                    if pos_meaningful.contains(t) {
                        hit_this_sym = true;
                        if seen_sym_toks.insert(t.as_str()) {
                            let w = *idf_weights.get(t.as_str()).unwrap_or(&10);
                            sym_total += (10 * w) / 10;
                        }
                    }
                }
                if hit_this_sym && !matched.iter().any(|m| m == sym) {
                    matched.push(format!("symptom:{sym}"));
                }
            }
            // Okapi BM25 document-length normalization (b = 0.45) on body + symptom lexical scores
            // so concise 750-char cards and rich 2,100-char cards compete on an equal footing.
            let doc_len_ratio = (cidx.full_tokens.len().max(1) as f64) / avg_doc_tokens;
            let bm25_norm = (0.55 + 0.45 * doc_len_ratio).clamp(0.65, 2.20);
            let lex_score: i64 = id_title_score + (((body_score + sym_total) as f64) / bm25_norm).round() as i64;

            // Context-specificity delta (`ctx_delta`) applied to both lexical and neural-fused scores:
            let mut ctx_delta: i64 = 0;
            if !cidx.prereq_clause_tokens.is_empty() || !fact_context_tokens.is_empty() {
                let ctx_hits = cidx
                    .prereq_aud_tokens
                    .iter()
                    .filter(|t| fact_context_tokens.contains(*t))
                    .count();
                if ctx_hits > 0 {
                    ctx_delta += (ctx_hits as i64) * 28;
                    matched.push("context_facts_match".to_string());
                }
                for clause_toks in &cidx.prereq_clause_tokens {
                    let has_ctx = clause_toks.iter().any(|t| fact_context_tokens.contains(t));
                    if !has_ctx {
                        let q_hits = clause_toks.iter().filter(|t| pos_meaningful.contains(*t)).count();
                        if q_hits * 2 < clause_toks.len() {
                            ctx_delta -= 14;
                        }
                    }
                }
            }

            let sem_sim = neural_idx.score_card(&q_neural_vec, &card.id);
            if sem_sim >= 0.12 {
                sem_candidates.push((sem_sim + (ctx_delta as f32) * 0.002, card.id.clone()));
            }
            if lex_score > 0 {
                lex_candidates.push(((lex_score + ctx_delta).max(1), ctx_delta, card.id.clone(), matched));
            } else if sem_sim >= 0.16 {
                // Zero-word-overlap neural semantic rescue!
                lex_candidates.push((0, ctx_delta, card.id.clone(), vec![format!("neural_semantic:{:.3}", sem_sim)]));
            }
        }

        // Fuse IDF-Lexical ranking and Multi-Aspect Neural Semantic ranking via weighted RRF!
        let mut lex_only: Vec<(i64, String)> = lex_candidates
            .iter()
            .filter(|(ls, _, _, _)| *ls > 0)
            .map(|(ls, _, id, _)| (*ls, id.clone()))
            .collect();
        lex_only.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        let mut lex_rank_of: BTreeMap<String, usize> = BTreeMap::new();
        for (rk, (_, cid)) in lex_only.iter().enumerate() {
            lex_rank_of.insert(cid.clone(), rk + 1);
        }

        sem_candidates.sort_by(|a, b| b.0.total_cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        // Never cap `sem_rank_of` at a small fixed constant (like 120): under 10x+ regional/store
        // variant duplication, 10 families x 13 variants = 130 cards would starve the 11th distinct
        // family of its semantic RRF rank before Stage-2 family clustering!
        let mut sem_rank_of: BTreeMap<String, (usize, f32)> = BTreeMap::new();
        for (rk, (sim, cid)) in sem_candidates.iter().enumerate() {
            sem_rank_of.insert(cid.clone(), (rk + 1, *sim));
        }

        let mut positive_scored: Vec<(i64, String, Vec<String>)> = Vec::new();
        for (lex_s, ctx_delta, cid, mut matched) in lex_candidates {
            let mut rrf = 0.0f64;
            if let Some(&lr) = lex_rank_of.get(&cid) {
                rrf += 1.0 / (16.0 + lr as f64);
            }
            if let Some(&(sr, sim)) = sem_rank_of.get(&cid) {
                rrf += 0.85 / (16.0 + sr as f64);
                if !matched.iter().any(|m| m.starts_with("neural_semantic:")) {
                    matched.push(format!("neural_semantic:{:.3}", sim));
                }
            }
            if rrf > 0.0 || lex_s > 0 {
                // Combine smooth RRF rank score (0..1050) + dampened lexical tie-breaker + exact ctx_delta
                let fused = (rrf * 1000.0).round() as i64 + (lex_s / 3) + ctx_delta;
                positive_scored.push((fused.max(1), cid, matched));
            }
        }

        positive_scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        let cap = limit.max(1);

        // Stage 2: ID-agnostic Strategy-Family Clustering & Diversity Reranking.
        // Prevents near-duplicate store/regional variants from monopolizing all Top-K slots
        // while preserving sibling variant IDs so the Host AI can drill into specific variants.
        struct FamilyCluster {
            rep_score: i64,
            rep_id: String,
            rep_matched: Vec<String>,
            cluster_size: usize,
            sibling_variant_ids: Vec<String>,
            runner_ups: Vec<(i64, String, Vec<String>)>,
        }
        let mut clusters: Vec<FamilyCluster> = Vec::new();
        let min_sibling_scan = (cap * 60).max(300);
        for (visited, (score, cid, matched)) in positive_scored.into_iter().enumerate() {
            if clusters.len() >= cap && visited >= min_sibling_scan {
                break;
            }
            let Some(card) = self.cards.get(&cid) else { continue };
            let Some(cidx) = self.index.get(&cid) else { continue };
            let mut matched_cluster = None;
            for (ci, cl) in clusters.iter().enumerate() {
                if let (Some(rep_card), Some(rep_idx)) = (self.cards.get(&cl.rep_id), self.index.get(&cl.rep_id)) {
                    if cards_in_same_strategy_family(card, cidx, rep_card, rep_idx) {
                        matched_cluster = Some(ci);
                        break;
                    }
                }
            }
            if let Some(ci) = matched_cluster {
                let cl = &mut clusters[ci];
                cl.cluster_size += 1;
                if cl.sibling_variant_ids.len() < 5 {
                    cl.sibling_variant_ids.push(cid.clone());
                }
                if cl.runner_ups.len() < 2 {
                    cl.runner_ups.push((score, cid, matched));
                }
            } else {
                clusters.push(FamilyCluster {
                    rep_score: score,
                    rep_id: cid,
                    rep_matched: matched,
                    cluster_size: 1,
                    sibling_variant_ids: Vec::new(),
                    runner_ups: Vec::new(),
                });
            }
        }

        let mut positive_candidates: Vec<Value> = Vec::with_capacity(cap);
        for cl in clusters.iter().take(cap) {
            if let Some(card) = self.cards.get(&cl.rep_id) {
                let mut card_json = card.to_compact_json();
                if let Some(obj) = card_json.as_object_mut() {
                    obj.insert("score".to_string(), json!(cl.rep_score));
                    obj.insert("matched_signals".to_string(), json!(cl.rep_matched));
                    obj.insert("cluster_size".to_string(), json!(cl.cluster_size));
                    obj.insert("sibling_variant_ids".to_string(), json!(cl.sibling_variant_ids));
                    obj.insert("diversity_grouped".to_string(), json!(true));
                }
                positive_candidates.push(card_json);
            }
        }
        // Backfill ONLY if fewer than `cap` distinct strategy families matched.
        if positive_candidates.len() < cap {
            'backfill: for cl in &clusters {
                for (score, cid, matched) in &cl.runner_ups {
                    if positive_candidates.len() >= cap {
                        break 'backfill;
                    }
                    if let Some(card) = self.cards.get(cid) {
                        let mut card_json = card.to_compact_json();
                        if let Some(obj) = card_json.as_object_mut() {
                            obj.insert("score".to_string(), json!(score));
                            obj.insert("matched_signals".to_string(), json!(matched));
                            obj.insert("cluster_size".to_string(), json!(cl.cluster_size));
                            obj.insert("diversity_grouped".to_string(), json!(true));
                        }
                        positive_candidates.push(card_json);
                    }
                }
            }
        }

        let retrieval_mode = if !expanded_queries.is_empty() || !explicit_exclusions.is_empty() {
            "host_expanded"
        } else {
            "raw_lexical_only"
        };
        RetrievalResult {
            intent,
            positive_candidates,
            excluded_by_user_constraint: excluded,
            counterexamples,
            full_catalog_available: true,
            retrieval_mode: retrieval_mode.to_string(),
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
    pub retrieval_mode: String,
}

impl RetrievalResult {
    pub fn to_json(&self) -> Value {
        let mut obj = json!({
            "intent": self.intent.to_json(),
            "retrieval_mode": self.retrieval_mode,
            "semantic_backend": active_backend_name(),
            "negation_heuristic_only": true,
            "positive_candidates": self.positive_candidates,
            "excluded_by_user_constraint": self.excluded_by_user_constraint,
            "counterexamples": self.counterexamples,
            "full_catalog_available": self.full_catalog_available,
        });
        if self.retrieval_mode == "raw_lexical_only" {
            obj.as_object_mut().unwrap().insert(
                "host_guidance".to_string(),
                json!("Surface lexical match only. Host AI owns semantic understanding: reformulate the user's symptoms/goals into 3-6 `expanded_queries` and pass authoritative `exclusions` (or inspect `ovo_experience_catalog`)."),
            );
        }
        obj
    }
}

#[derive(Debug, Clone, Default)]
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
    /// Strategy card ID(s) that justify/originate this action node.
    /// Revoking or forbidding any linked strategy automatically invalidates this node.
    pub strategy_ids: Vec<String>,
    /// Upstream ActionNode ID(s) this node depends on for transitive invalidation.
    pub depends_on: Vec<String>,
    /// Dynamic context scope bindings (e.g. `{"region": "shanghai", "segment": "enterprise"}`)
    /// so the same strategy can operate independently across multiple scopes.
    pub scope: BTreeMap<String, String>,
    /// Explicit canonical executable tool ID from the typed Tool Registry (e.g. `"resovo.export_html"`).
    pub tool: Option<String>,
    /// Explicit execution classification: `"rust_tool"` | `"host_step"` | `"human_step"` | `"unsupported"`.
    pub execution_kind: Option<String>,
    /// Optional node-bound structured input payload (merged with runtime `node_inputs[node.id]`).
    pub inputs: Option<Value>,
    /// Optional list of verifiable output file paths expected to exist and be non-empty after execution.
    pub expected_outputs: Vec<String>,
    /// Optional deterministic acceptance contract verified by Rust before accepting a `host_step`
    /// or `human_step` completion (`required_files`, `min_bytes`, `must_contain`, `must_not_contain`, `required_json_keys`).
    pub acceptance_criteria: Option<Value>,
}

impl ActionNode {
    pub fn to_json(&self) -> Value {
        let mut obj = json!({
            "id": self.id,
            "action": self.action,
            "subject": self.subject,
            "resource": self.resource,
            "time_window": self.time_window,
            "units": self.units,
            "rationale": self.rationale,
            "observe": self.observe,
            "stop_if": self.stop_if,
            "strategy_ids": self.strategy_ids,
            "depends_on": self.depends_on,
            "scope": self.scope,
        });
        if let Some(m) = obj.as_object_mut() {
            if let Some(t) = &self.tool {
                m.insert("tool".to_string(), json!(t));
            }
            if let Some(k) = &self.execution_kind {
                m.insert("execution_kind".to_string(), json!(k));
            }
            if let Some(inp) = &self.inputs {
                m.insert("inputs".to_string(), inp.clone());
            }
            if !self.expected_outputs.is_empty() {
                m.insert("expected_outputs".to_string(), json!(self.expected_outputs));
            }
            if let Some(ac) = &self.acceptance_criteria {
                m.insert("acceptance_criteria".to_string(), ac.clone());
            }
        }
        obj
    }

    pub fn from_json(n: &Value, idx: usize) -> Self {
        let mut strategy_ids: Vec<String> = n
            .get("strategy_ids")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        if let Some(single) = n.get("strategy_id").and_then(Value::as_str) {
            if !single.trim().is_empty() && !strategy_ids.iter().any(|s| s == single) {
                strategy_ids.push(single.to_string());
            }
        }
        let depends_on: Vec<String> = n
            .get("depends_on")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
            .unwrap_or_default();
        let scope: BTreeMap<String, String> = n
            .get("scope")
            .and_then(Value::as_object)
            .map(|m| {
                m.iter()
                    .filter_map(|(k, v)| {
                        v.as_str().map(|s| {
                            (
                                k.trim().to_ascii_lowercase(),
                                s.trim().to_ascii_lowercase(),
                            )
                        })
                    })
                    .filter(|(k, v)| !k.is_empty() && !v.is_empty())
                    .collect()
            })
            .unwrap_or_default();
        let tool = n
            .get("tool")
            .and_then(Value::as_str)
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_string);
        let execution_kind = n
            .get("execution_kind")
            .and_then(Value::as_str)
            .map(|s| s.trim().to_ascii_lowercase())
            .filter(|s| !s.is_empty());
        let inputs = n.get("inputs").filter(|v| !v.is_null()).cloned();
        let expected_outputs: Vec<String> = n
            .get("expected_outputs")
            .and_then(Value::as_array)
            .map(|a| {
                a.iter()
                    .filter_map(Value::as_str)
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .map(str::to_string)
                    .collect()
            })
            .unwrap_or_default();
        let acceptance_criteria = n.get("acceptance_criteria").filter(|v| !v.is_null()).cloned();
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
            strategy_ids,
            depends_on,
            scope,
            tool,
            execution_kind,
            inputs,
            expected_outputs,
            acceptance_criteria,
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
    /// Optional revision mode: `"patch"` (merge into unaffected committed nodes) or `"replace"`.
    /// When `None` and the session currently has invalidated nodes, defaults to incremental patch.
    pub mode: Option<String>,
    /// Optional explicit node IDs to retire during a patch revision.
    pub remove_nodes: Vec<String>,
    /// Optional optimistic-concurrency guard matching `DecisionSession.plan_version`.
    pub base_plan_version: Option<u64>,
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
    /// Monotonically increasing committed plan version (prevents stale plans overwriting newer commits).
    pub plan_version: u64,
    /// The `fact_version` at which the most recent commit occurred (requires explicit `base_plan_version`
    /// when revising an already-committed plan on the same fact snapshot).
    pub committed_fact_version: u64,
    pub resource_capacities: BTreeMap<String, u64>,
    pub forbidden_actions: BTreeSet<String>,
    /// Canonical slugs of strategies explicitly excluded by user query or constraints.
    pub excluded_strategy_ids: BTreeSet<String>,
    pub retrieved_ids: Vec<String>,
    pub chosen_ids: Vec<String>,
    pub novel_proposals: Vec<String>,
    pub tradeoff_notes: Vec<TradeoffNote>,
    pub conflicts: Vec<ConflictFinding>,
    /// Isolated dry-run draft check result (never mutates committed `chosen_ids` / `tradeoff_notes`).
    pub last_check: Option<Value>,
    pub invalidated_nodes: Vec<String>,
    pub committed_nodes: Vec<String>,
    /// Full committed ActionNodes preserved across checks & observations for automatic re-evaluation.
    pub committed_plan_nodes: Vec<ActionNode>,
    /// Committed ActionNodes parked while their scope is paused; automatically restored on `resume_scopes`.
    pub suspended_plan_nodes: Vec<ActionNode>,
    /// Persisted paused scopes (e.g. `{"region": "shanghai"}`) that invalidate ONLY matching nodes
    /// and survive unrelated fact updates until explicitly resumed.
    pub paused_scopes: Vec<BTreeMap<String, String>>,
    /// Scoped strategy/action prohibitions (`(scope_filter, canonical_slug)`), allowing the same
    /// strategy to be banned in one scope (e.g. `region=shanghai`) while active in another (`region=shenzhen`).
    pub scoped_exclusions: Vec<(BTreeMap<String, String>, String)>,
    /// Persisted manual node invalidations that survive unrelated fact updates until cleared or re-committed.
    pub manual_invalidated_nodes: BTreeSet<String>,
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

/// Check whether a dynamic scope filter (e.g. `{"region": "us"}`) matches an `ActionNode`.
/// When the node declares an explicit value for scope key `k`, that exact value is authoritative
/// and NEVER falls through to substring matching (so `region="au"` on `australia-coach` never matches `region="us"`).
fn scope_matches_node(filter: &BTreeMap<String, String>, node: &ActionNode) -> bool {
    if filter.is_empty() {
        return false;
    }
    let subj_low = node.subject.trim().to_ascii_lowercase();
    let id_low = node.id.trim().to_ascii_lowercase();
    let act_low = node.action.trim().to_ascii_lowercase();
    let has_whole_token = |text: &str, needle: &str| -> bool {
        if needle.is_empty() {
            return false;
        }
        text == needle
            || text
                .split(|c: char| matches!(c, '-' | '_' | ':' | '/' | ' ' | '.'))
                .any(|tok| tok == needle)
    };

    filter.iter().all(|(k, v)| {
        if let Some(nv) = node.scope.get(k) {
            return nv == v;
        }
        match k.as_str() {
            "subject" => subj_low == *v,
            "action" => act_low == *v || canonical_card_slug(&act_low) == canonical_card_slug(v),
            "strategy" | "strategy_id" => node
                .strategy_ids
                .iter()
                .any(|s| canonical_card_slug(s) == canonical_card_slug(v)),
            "node" | "node_id" | "id" => id_low == *v,
            "region" | "city" | "market" | "segment" | "channel" => {
                // Only when node.scope does NOT declare key `k`: match exact whole-token boundaries only!
                has_whole_token(&subj_low, v) || has_whole_token(&id_low, v)
            }
            _ => false,
        }
    })
}

fn normalize_scope_map(obj: &serde_json::Map<String, Value>) -> BTreeMap<String, String> {
    obj.iter()
        .filter_map(|(k, v)| {
            v.as_str().map(|s| {
                (
                    k.trim().to_ascii_lowercase(),
                    s.trim().to_ascii_lowercase(),
                )
            })
        })
        .filter(|(k, v)| !k.is_empty() && !v.is_empty())
        .collect()
}

/// Extract paused & resumed scope filters from structured `facts` JSON:
/// supports `paused_scopes`, `paused_regions`/`suspended_regions`, and `regions`/`scopes`
/// maps like `{"shanghai": {"paused": true}}` or `{"shanghai": {"status": "paused"}}`.
fn extract_scope_updates_from_facts(facts: &Value) -> (Vec<BTreeMap<String, String>>, Vec<BTreeMap<String, String>>) {
    let mut paused = Vec::new();
    let mut resumed = Vec::new();

    for key in ["paused_scopes", "suspended_scopes"] {
        if let Some(arr) = facts.get(key).and_then(Value::as_array) {
            for item in arr {
                if let Some(obj) = item.as_object() {
                    let m = normalize_scope_map(obj);
                    if !m.is_empty() {
                        paused.push(m);
                    }
                }
            }
        }
    }
    for key in ["paused_regions", "suspended_regions"] {
        if let Some(arr) = facts.get(key).and_then(Value::as_array) {
            for item in arr.iter().filter_map(Value::as_str) {
                let v = item.trim().to_ascii_lowercase();
                if !v.is_empty() {
                    let mut m = BTreeMap::new();
                    m.insert("region".to_string(), v);
                    paused.push(m);
                }
            }
        }
    }
    for (container_key, scope_key) in [("regions", "region"), ("cities", "region"), ("markets", "market"), ("segments", "segment")] {
        if let Some(map) = facts.get(container_key).and_then(Value::as_object) {
            for (name, val) in map {
                let norm_name = name.trim().to_ascii_lowercase();
                if norm_name.is_empty() {
                    continue;
                }
                let mut m = BTreeMap::new();
                m.insert(scope_key.to_string(), norm_name);
                if let Some(b) = val.as_bool() {
                    if b { paused.push(m); } else { resumed.push(m); }
                } else if let Some(s) = val.as_str() {
                    let sl = s.trim().to_ascii_lowercase();
                    if matches!(sl.as_str(), "paused" | "suspended" | "stopped" | "disabled" | "暂停" | "停用") {
                        paused.push(m);
                    } else if matches!(sl.as_str(), "active" | "running" | "resumed" | "正常" | "恢复") {
                        resumed.push(m);
                    }
                } else if let Some(o) = val.as_object() {
                    let is_paused = o.get("paused").and_then(Value::as_bool) == Some(true)
                        || o.get("suspended").and_then(Value::as_bool) == Some(true)
                        || o.get("status").and_then(Value::as_str).map_or(false, |s| {
                            let sl = s.trim().to_ascii_lowercase();
                            matches!(sl.as_str(), "paused" | "suspended" | "stopped" | "disabled" | "暂停" | "停用")
                        });
                    let is_resumed = o.get("paused").and_then(Value::as_bool) == Some(false)
                        || o.get("status").and_then(Value::as_str).map_or(false, |s| {
                            let sl = s.trim().to_ascii_lowercase();
                            matches!(sl.as_str(), "active" | "running" | "resumed" | "正常" | "恢复")
                        });
                    if is_paused {
                        paused.push(m);
                    } else if is_resumed {
                        resumed.push(m);
                    }
                }
            }
        }
    }
    (paused, resumed)
}

/// Evaluate a list of ActionNodes against capacities, paused scopes, and forbidden actions/strategies,
/// computing real overlapping time-window peak concurrency.
fn evaluate_nodes_constraints(
    nodes: &[ActionNode],
    resource_capacities: &BTreeMap<String, u64>,
    forbidden_actions: &BTreeSet<String>,
    excluded_strategy_ids: &BTreeSet<String>,
    paused_scopes: &[BTreeMap<String, String>],
    scoped_exclusions: &[(BTreeMap<String, String>, String)],
) -> Vec<ConflictFinding> {
    let mut findings = Vec::new();

    for node in nodes {
        let act_low = node.action.trim().to_ascii_lowercase();
        let act_slug = canonical_card_slug(&act_low);
        let id_slug = canonical_card_slug(&node.id);
        let strategy_violated = node.strategy_ids.iter().find(|sid| {
            let low = sid.trim().to_ascii_lowercase();
            let slug = canonical_card_slug(sid);
            forbidden_actions.contains(&low)
                || forbidden_actions.contains(&slug)
                || excluded_strategy_ids.contains(&slug)
        });
        if forbidden_actions.contains(&act_low)
            || forbidden_actions.contains(&act_slug)
            || excluded_strategy_ids.contains(&act_slug)
            || excluded_strategy_ids.contains(&id_slug)
            || strategy_violated.is_some()
        {
            let via = strategy_violated
                .map(|s| format!(" via strategy '{s}'"))
                .unwrap_or_default();
            findings.push(ConflictFinding {
                code: "FORBIDDEN_ACTION".to_string(),
                nodes: vec![node.id.clone()],
                message: format!(
                    "action '{}' (node '{}'{}) violates explicit user prohibition or excluded strategy",
                    node.action, node.id, via
                ),
            });
        }
        for (sc_filter, banned_raw) in scoped_exclusions {
            if scope_matches_node(sc_filter, node) {
                let banned_low = banned_raw.trim().to_ascii_lowercase();
                let banned_slug = canonical_card_slug(banned_raw);
                let hits = act_low == banned_low
                    || act_slug == banned_slug
                    || node.strategy_ids.iter().any(|sid| {
                        sid.trim().eq_ignore_ascii_case(&banned_low)
                            || canonical_card_slug(sid) == banned_slug
                    });
                if hits {
                    findings.push(ConflictFinding {
                        code: "SCOPED_STRATEGY_FORBIDDEN".to_string(),
                        nodes: vec![node.id.clone()],
                        message: format!(
                            "node '{}' uses '{}' which is forbidden in scope {:?}",
                            node.id, banned_raw, sc_filter
                        ),
                    });
                }
            }
        }
        if let Some(ps) = paused_scopes.iter().find(|p| scope_matches_node(p, node)) {
            findings.push(ConflictFinding {
                code: "PAUSED_SCOPE".to_string(),
                nodes: vec![node.id.clone()],
                message: format!(
                    "node '{}' matches paused/suspended scope {:?}",
                    node.id, ps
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

        let (paused_scopes, _) = extract_scope_updates_from_facts(facts);
        let fact_digest = sha256_prefixed(canonical_json(facts).as_bytes());
        Self {
            session_id: session_id.into(),
            state: SessionState::Opened,
            fact_version: 1,
            fact_digest,
            plan_version: 0,
            committed_fact_version: 0,
            resource_capacities,
            forbidden_actions: norm_forbid,
            excluded_strategy_ids,
            retrieved_ids,
            chosen_ids: Vec::new(),
            novel_proposals: Vec::new(),
            tradeoff_notes: Vec::new(),
            conflicts: Vec::new(),
            last_check: None,
            invalidated_nodes: Vec::new(),
            committed_nodes: Vec::new(),
            committed_plan_nodes: Vec::new(),
            suspended_plan_nodes: Vec::new(),
            paused_scopes,
            scoped_exclusions: Vec::new(),
            manual_invalidated_nodes: BTreeSet::new(),
            observations: Vec::new(),
        }
    }

    fn is_patch_mode(&self, proposal: &PlanProposal) -> bool {
        match proposal.mode.as_deref() {
            Some(m) if m.eq_ignore_ascii_case("replace") => false,
            Some(m) if m.eq_ignore_ascii_case("patch") => true,
            _ => !self.committed_plan_nodes.is_empty() && !self.invalidated_nodes.is_empty(),
        }
    }

    /// Identify nodes invalidated solely because they match `paused_scopes` (or depend on one).
    fn compute_paused_node_ids(&self) -> BTreeSet<String> {
        let mut paused: BTreeSet<String> = BTreeSet::new();
        for n in &self.committed_plan_nodes {
            if self.paused_scopes.iter().any(|p| scope_matches_node(p, n)) {
                paused.insert(n.id.clone());
            }
        }
        let mut queue: std::collections::VecDeque<String> = paused.iter().cloned().collect();
        while let Some(pid) = queue.pop_front() {
            for n in &self.committed_plan_nodes {
                if n.depends_on.iter().any(|d| d == &pid) && paused.insert(n.id.clone()) {
                    queue.push_back(n.id.clone());
                }
            }
        }
        paused
    }

    /// Compute the effective node list for checking/committing a proposal.
    /// Supports explicit `mode: "patch"` / `"replace"` and automatically preserves
    /// unaffected committed nodes when revising a session that has invalidated nodes!
    fn resolve_effective_nodes(&self, proposal: &PlanProposal) -> Vec<ActionNode> {
        let is_patch = self.is_patch_mode(proposal);
        let bind_incoming = |n: &ActionNode| -> ActionNode {
            let mut c = n.clone();
            if c.strategy_ids.is_empty() && !proposal.choices.is_empty() {
                c.strategy_ids = proposal.choices.clone();
            }
            c
        };
        if !is_patch {
            return proposal.nodes.iter().map(bind_incoming).collect();
        }
        let inv_set: BTreeSet<&str> = self.invalidated_nodes.iter().map(String::as_str).collect();
        let rem_set: BTreeSet<&str> = proposal.remove_nodes.iter().map(String::as_str).collect();
        let incoming_ids: BTreeSet<&str> = proposal.nodes.iter().map(|n| n.id.as_str()).collect();

        let mut merged: Vec<ActionNode> = Vec::new();
        for existing in &self.committed_plan_nodes {
            if inv_set.contains(existing.id.as_str())
                || rem_set.contains(existing.id.as_str())
                || incoming_ids.contains(existing.id.as_str())
            {
                continue;
            }
            merged.push(existing.clone());
        }
        for incoming in &proposal.nodes {
            merged.push(bind_incoming(incoming));
        }
        merged
    }

    pub fn check_proposal(&mut self, proposal: &PlanProposal) -> Result<(), Vec<ConflictFinding>> {
        self.check_proposal_with_library(proposal, None)
    }

    /// Check a proposed plan against fact freshness, user exclusions, catalog integrity,
    /// node structural & DAG invariants (non-empty action, unique IDs, valid dependencies,
    /// acyclicity, valid node strategies), tradeoff rationale, paused scopes, and real
    /// overlapping time-window capacities. NEVER wipes previously `committed_nodes`!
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
        if let Some(base_ver) = proposal.base_plan_version {
            if base_ver != self.plan_version {
                findings.push(ConflictFinding {
                    code: "STALE_PLAN_VERSION".to_string(),
                    nodes: vec![],
                    message: format!(
                        "proposal base_plan_version={} does not match current committed plan_version={}",
                        base_ver, self.plan_version
                    ),
                });
            }
        } else if self.plan_version >= 1 && self.committed_fact_version == self.fact_version {
            findings.push(ConflictFinding {
                code: "MISSING_BASE_PLAN_VERSION".to_string(),
                nodes: vec![],
                message: format!(
                    "revising committed plan_version={} on unchanged fact_version={} requires explicit base_plan_version={}",
                    self.plan_version, self.fact_version, self.plan_version
                ),
            });
        }
        // Validate chosen catalog strategies:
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

        // Structural validation on incoming proposal nodes: non-empty action & unique IDs.
        let mut seen_incoming_ids: BTreeSet<String> = BTreeSet::new();
        for n in &proposal.nodes {
            if n.id.trim().is_empty() {
                findings.push(ConflictFinding {
                    code: "EMPTY_NODE_ID".to_string(),
                    nodes: vec![],
                    message: "action node requires a non-empty 'id'".to_string(),
                });
            } else if !seen_incoming_ids.insert(n.id.clone()) {
                findings.push(ConflictFinding {
                    code: "DUPLICATE_NODE_ID".to_string(),
                    nodes: vec![n.id.clone()],
                    message: format!("duplicate node id '{}' in proposal", n.id),
                });
            }
            if n.action.trim().is_empty() {
                findings.push(ConflictFinding {
                    code: "EMPTY_ACTION_NODE".to_string(),
                    nodes: vec![n.id.clone()],
                    message: format!("node '{}' has empty 'action' field", n.id),
                });
            }
        }

        let effective_nodes = self.resolve_effective_nodes(proposal);

        // Validate node-level `strategy_ids` against catalog + novel proposals (both current & preserved).
        let mut novel_slugs: BTreeSet<String> = BTreeSet::new();
        for np in self.novel_proposals.iter().chain(proposal.novel_proposals.iter()) {
            let trimmed = np.trim();
            if !trimmed.is_empty() {
                novel_slugs.insert(trimmed.to_ascii_lowercase());
                novel_slugs.insert(canonical_card_slug(trimmed));
                if let Some((prefix, _)) = trimmed.split_once(':') {
                    novel_slugs.insert(prefix.trim().to_ascii_lowercase());
                    novel_slugs.insert(canonical_card_slug(prefix));
                }
            }
        }
        // Validate ALL effective_nodes (both incoming AND preserved committed nodes!) against the
        // current active library so retracted strategies can NEVER survive a partial patch or merge!
        if let Some(library) = lib {
            for n in &effective_nodes {
                for sid in &n.strategy_ids {
                    let low = sid.trim().to_ascii_lowercase();
                    let slug = canonical_card_slug(sid);
                    if !library.is_active(sid)
                        && !novel_slugs.contains(&low)
                        && !novel_slugs.contains(&slug)
                    {
                        findings.push(ConflictFinding {
                            code: "UNKNOWN_OR_RETRACTED_STRATEGY".to_string(),
                            nodes: vec![n.id.clone()],
                            message: format!(
                                "node '{}' references unknown or retracted strategy '{}'; remove/replace this node or register novel strategies in 'novel_proposals'",
                                n.id, sid
                            ),
                        });
                    }
                }
            }
        }

        // Reject silently re-submitting an unchanged manually-invalidated node without resolving it.
        if !self.manual_invalidated_nodes.is_empty() {
            for inc in &proposal.nodes {
                if self.manual_invalidated_nodes.contains(&inc.id) {
                    if let Some(prev) = self.committed_plan_nodes.iter().find(|c| c.id == inc.id) {
                        let unchanged = prev.action == inc.action
                            && prev.subject == inc.subject
                            && prev.resource == inc.resource
                            && prev.time_window == inc.time_window
                            && prev.units == inc.units
                            && prev.scope == inc.scope
                            && prev.strategy_ids == inc.strategy_ids
                            && prev.tool == inc.tool
                            && prev.execution_kind == inc.execution_kind
                            && prev.inputs == inc.inputs
                            && prev.expected_outputs == inc.expected_outputs
                            && prev.acceptance_criteria == inc.acceptance_criteria;
                        if unchanged {
                            findings.push(ConflictFinding {
                                code: "MANUAL_INVALIDATION_UNRESOLVED".to_string(),
                                nodes: vec![inc.id.clone()],
                                message: format!(
                                    "node '{}' was manually invalidated and cannot be re-committed unchanged without modifying it or clearing via clear_invalidated_nodes",
                                    inc.id
                                ),
                            });
                        }
                    }
                }
            }
        }

        // Validate DAG dependencies: every `depends_on` must exist in effective_nodes & graph must be acyclic.
        let effective_id_set: BTreeSet<&str> = effective_nodes.iter().map(|n| n.id.as_str()).collect();
        for n in &effective_nodes {
            for dep in &n.depends_on {
                if !effective_id_set.contains(dep.as_str()) {
                    findings.push(ConflictFinding {
                        code: "MISSING_DEPENDENCY_NODE".to_string(),
                        nodes: vec![n.id.clone()],
                        message: format!("node '{}' depends on nonexistent node '{}'", n.id, dep),
                    });
                }
            }
        }
        if let Some(cycle_nodes) = detect_dependency_cycle(&effective_nodes) {
            findings.push(ConflictFinding {
                code: "CYCLIC_NODE_DEPENDENCY".to_string(),
                nodes: cycle_nodes.clone(),
                message: format!("cyclic dependency detected among nodes: {}", cycle_nodes.join(" -> ")),
            });
        }

        findings.extend(evaluate_nodes_constraints(
            &effective_nodes,
            &self.resource_capacities,
            &self.forbidden_actions,
            &self.excluded_strategy_ids,
            &self.paused_scopes,
            &self.scoped_exclusions,
        ));

        // CRITICAL ISOLATION: `check_proposal` is a dry-run draft check and MUST NEVER mutate
        // committed `chosen_ids`, `novel_proposals`, `tradeoff_notes`, or committed `state`!
        self.conflicts = findings.clone();
        self.last_check = Some(json!({
            "ok": findings.is_empty(),
            "fact_version": self.fact_version,
            "plan_version": self.plan_version,
            "draft_choices": proposal.choices,
            "draft_node_ids": proposal.nodes.iter().map(|n| &n.id).collect::<Vec<_>>(),
            "conflicts": findings.iter().map(|c| json!({
                "code": c.code, "nodes": c.nodes, "message": c.message
            })).collect::<Vec<_>>(),
        }));
        if self.state == SessionState::Opened {
            self.state = SessionState::Checked;
        }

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
        let is_patch = self.is_patch_mode(proposal);
        let paused_ids = if is_patch {
            self.compute_paused_node_ids()
        } else {
            BTreeSet::new()
        };
        let rem_set: BTreeSet<&str> = proposal.remove_nodes.iter().map(String::as_str).collect();
        let incoming_ids: BTreeSet<&str> = proposal.nodes.iter().map(|n| n.id.as_str()).collect();
        let effective_nodes = self.resolve_effective_nodes(proposal);

        if is_patch {
            // Park paused-scope committed nodes in `suspended_plan_nodes` so a later
            // `resume_scopes` can restore them cleanly instead of silently losing them.
            for existing in &self.committed_plan_nodes {
                if paused_ids.contains(&existing.id)
                    && !rem_set.contains(existing.id.as_str())
                    && !incoming_ids.contains(existing.id.as_str())
                    && !self.suspended_plan_nodes.iter().any(|s| s.id == existing.id)
                {
                    self.suspended_plan_nodes.push(existing.clone());
                }
            }
            self.suspended_plan_nodes
                .retain(|s| !rem_set.contains(s.id.as_str()) && !incoming_ids.contains(s.id.as_str()));
            if !proposal.novel_proposals.is_empty() {
                for np in &proposal.novel_proposals {
                    if !self.novel_proposals.contains(np) {
                        self.novel_proposals.push(np.clone());
                    }
                }
            }
            if !proposal.tradeoffs.is_empty() {
                self.tradeoff_notes = proposal.tradeoffs.clone();
            }
        } else {
            self.suspended_plan_nodes.clear();
            self.novel_proposals = proposal.novel_proposals.clone();
            self.tradeoff_notes = proposal.tradeoffs.clone();
        }

        self.committed_nodes = effective_nodes.iter().map(|n| n.id.clone()).collect();
        self.committed_plan_nodes = effective_nodes;
        // Recompute merged active chosen_ids across all committed nodes + proposal choices.
        let mut merged_choices: BTreeSet<String> = proposal.choices.iter().cloned().collect();
        for n in &self.committed_plan_nodes {
            for sid in &n.strategy_ids {
                if !self.excluded_strategy_ids.contains(&canonical_card_slug(sid)) {
                    merged_choices.insert(sid.clone());
                }
            }
        }
        self.chosen_ids = merged_choices.into_iter().collect();
        self.invalidated_nodes.clear();
        self.manual_invalidated_nodes.clear();
        self.plan_version += 1;
        self.committed_fact_version = self.fact_version;
        self.state = SessionState::Committed;
        Ok(self.committed_nodes.clone())
    }

    /// Non-destructive session resume when `ovo_session_open` is called on an existing `session_id`
    /// without `reset: true`: preserves `plan_version`, committed/suspended nodes, `paused_scopes`,
    /// `tradeoff_notes`, capacities, and prohibitions while merging any new constraints/facts!
    pub fn resume_merge(
        &mut self,
        facts: Option<&Value>,
        caps: BTreeMap<String, u64>,
        forbid: BTreeSet<String>,
        scoped_excl: Vec<(BTreeMap<String, String>, String)>,
        retrieved: &RetrievalResult,
        lib: Option<&ExperienceLibrary>,
    ) {
        self.retrieved_ids = retrieved
            .positive_candidates
            .iter()
            .filter_map(|c| c.get("id").and_then(Value::as_str).map(str::to_string))
            .collect();
        let mut added_forbids = forbid;
        for ex_id in retrieved
            .excluded_by_user_constraint
            .iter()
            .filter_map(|c| c.get("id").and_then(Value::as_str))
        {
            added_forbids.insert(ex_id.to_string());
        }
        let mut scoped_added = false;
        for se in scoped_excl {
            if !se.0.is_empty() && !se.1.trim().is_empty() && !self.scoped_exclusions.contains(&se) {
                self.scoped_exclusions.push(se);
                scoped_added = true;
            }
        }
        if let Some(f) = facts {
            let new_digest = sha256_prefixed(canonical_json(f).as_bytes());
            if new_digest != self.fact_digest || !caps.is_empty() || !added_forbids.is_empty() || scoped_added {
                self.observe_with_updates_and_library(
                    f,
                    caps,
                    added_forbids,
                    BTreeSet::new(),
                    vec![],
                    "session reopened (resumed existing state)",
                    lib,
                );
            }
        } else if !caps.is_empty() || !added_forbids.is_empty() || scoped_added {
            for (k, v) in caps {
                self.resource_capacities.insert(k.trim().to_ascii_lowercase(), v);
            }
            for f in added_forbids {
                let low = f.trim().to_ascii_lowercase();
                if !low.is_empty() {
                    self.excluded_strategy_ids.insert(canonical_card_slug(&low));
                    self.forbidden_actions.insert(low);
                }
            }
        }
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
        self.observe_with_updates_and_library(
            new_facts,
            updated_capacities,
            added_forbids,
            removed_forbids,
            manual_invalidated,
            note,
            None,
        )
    }

    /// Observe new facts, capacity changes, prohibition changes, AND verify all committed
    /// (plus resumed) nodes against the current active `ExperienceLibrary` so retracted
    /// strategies automatically invalidate dependent nodes & transitive descendants.
    pub fn observe_with_updates_and_library(
        &mut self,
        new_facts: &Value,
        updated_capacities: BTreeMap<String, u64>,
        added_forbids: BTreeSet<String>,
        removed_forbids: BTreeSet<String>,
        manual_invalidated: Vec<String>,
        note: impl Into<String>,
        lib: Option<&ExperienceLibrary>,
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

        // Update persisted paused scopes from `new_facts`.
        let (fact_paused, fact_resumed) = extract_scope_updates_from_facts(new_facts);
        for rs in fact_resumed {
            self.paused_scopes.retain(|p| p != &rs);
        }
        for ps in fact_paused {
            if !self.paused_scopes.contains(&ps) {
                self.paused_scopes.push(ps);
            }
        }

        // Persist manual invalidations so unrelated subsequent observations NEVER erase them.
        for nid in manual_invalidated {
            let trimmed = nid.trim();
            if !trimmed.is_empty() {
                self.manual_invalidated_nodes.insert(trimmed.to_string());
            }
        }

        // Automatically restore any previously suspended nodes whose scope is no longer paused.
        if !self.suspended_plan_nodes.is_empty() {
            let mut still_paused = Vec::new();
            let mut restored = Vec::new();
            for node in std::mem::take(&mut self.suspended_plan_nodes) {
                if self.paused_scopes.iter().any(|p| scope_matches_node(p, &node)) {
                    still_paused.push(node);
                } else {
                    restored.push(node);
                }
            }
            // Keep nodes that transitively depend on still-paused nodes in `suspended_plan_nodes`.
            loop {
                let paused_ids: BTreeSet<String> = still_paused.iter().map(|n| n.id.clone()).collect();
                let mut moved = false;
                let mut next_restored = Vec::new();
                for node in restored {
                    if node.depends_on.iter().any(|d| paused_ids.contains(d)) {
                        still_paused.push(node);
                        moved = true;
                    } else {
                        next_restored.push(node);
                    }
                }
                restored = next_restored;
                if !moved {
                    break;
                }
            }
            self.suspended_plan_nodes = still_paused;
            for node in restored {
                if !self.committed_plan_nodes.iter().any(|c| c.id == node.id) {
                    self.committed_nodes.push(node.id.clone());
                    self.committed_plan_nodes.push(node);
                }
            }
        }

        // Automatically re-check committed plan nodes against capacities, forbids, AND paused scopes!
        let mut auto_invalid: BTreeSet<String> = self.manual_invalidated_nodes.clone();
        if !self.committed_plan_nodes.is_empty() {
            let recheck = evaluate_nodes_constraints(
                &self.committed_plan_nodes,
                &self.resource_capacities,
                &self.forbidden_actions,
                &self.excluded_strategy_ids,
                &self.paused_scopes,
                &self.scoped_exclusions,
            );
            for finding in recheck {
                for nid in finding.nodes {
                    auto_invalid.insert(nid);
                }
            }
            let any_chosen_revoked = self.chosen_ids.iter().any(|c| {
                let low = c.trim().to_ascii_lowercase();
                let slug = canonical_card_slug(c);
                self.forbidden_actions.contains(&low)
                    || self.forbidden_actions.contains(&slug)
                    || self.excluded_strategy_ids.contains(&slug)
            });
            if any_chosen_revoked {
                for n in &self.committed_plan_nodes {
                    if n.strategy_ids.is_empty() {
                        auto_invalid.insert(n.id.clone());
                    }
                }
            }
            // Re-validate committed nodes against the current library (catches retracted cards!).
            if let Some(library) = lib {
                let mut novel_slugs: BTreeSet<String> = BTreeSet::new();
                for np in &self.novel_proposals {
                    let trimmed = np.trim();
                    if !trimmed.is_empty() {
                        novel_slugs.insert(trimmed.to_ascii_lowercase());
                        novel_slugs.insert(canonical_card_slug(trimmed));
                        if let Some((prefix, _)) = trimmed.split_once(':') {
                            novel_slugs.insert(prefix.trim().to_ascii_lowercase());
                            novel_slugs.insert(canonical_card_slug(prefix));
                        }
                    }
                }
                for n in &self.committed_plan_nodes {
                    let has_retracted = n.strategy_ids.iter().any(|sid| {
                        let low = sid.trim().to_ascii_lowercase();
                        let slug = canonical_card_slug(sid);
                        !library.is_active(sid)
                            && !novel_slugs.contains(&low)
                            && !novel_slugs.contains(&slug)
                    });
                    if has_retracted {
                        auto_invalid.insert(n.id.clone());
                    }
                }
            }
        }
        // Transitive DAG propagation across `depends_on` edges!
        let mut queue: std::collections::VecDeque<String> = auto_invalid.iter().cloned().collect();
        while let Some(bad_id) = queue.pop_front() {
            for n in &self.committed_plan_nodes {
                if n.depends_on.iter().any(|d| d == &bad_id) && auto_invalid.insert(n.id.clone()) {
                    queue.push_back(n.id.clone());
                }
            }
        }
        let invalid_vec: Vec<String> = auto_invalid.into_iter().collect();
        self.invalidated_nodes = invalid_vec.clone();
        self.observations.push(json!({
            "fact_version": self.fact_version,
            "affected_nodes": invalid_vec,
            "resource_capacities": self.resource_capacities,
            "paused_scopes": self.paused_scopes,
            "note": note.into(),
        }));
        self.state = SessionState::Observed;
        self.invalidated_nodes.clone()
    }

    pub fn apply_scope_controls(
        &mut self,
        pause_scopes: Vec<BTreeMap<String, String>>,
        resume_scopes: Vec<BTreeMap<String, String>>,
        clear_invalidated_nodes: Vec<String>,
    ) {
        for rs in resume_scopes {
            self.paused_scopes.retain(|p| p != &rs);
        }
        for ps in pause_scopes {
            if !ps.is_empty() && !self.paused_scopes.contains(&ps) {
                self.paused_scopes.push(ps);
            }
        }
        for cid in clear_invalidated_nodes {
            self.manual_invalidated_nodes.remove(cid.trim());
        }
    }

    pub fn add_scoped_exclusions(&mut self, items: Vec<(BTreeMap<String, String>, String)>) {
        for (sc, sid) in items {
            let trimmed = sid.trim().to_string();
            if !sc.is_empty() && !trimmed.is_empty() {
                let entry = (sc, trimmed);
                if !self.scoped_exclusions.contains(&entry) {
                    self.scoped_exclusions.push(entry);
                }
            }
        }
    }

    /// Live pre-execution policy & strategy integrity verification.
    /// Re-checks ALL committed nodes against the latest `ExperienceLibrary` (catching cards
    /// retracted between commit and execute), unresolved invalidations, capacities,
    /// prohibitions, paused scopes, and scoped exclusions BEFORE any node runs.
    pub fn validate_committed_for_execution(
        &self,
        lib: &ExperienceLibrary,
    ) -> Vec<ConflictFinding> {
        let mut findings = Vec::new();
        if !self.invalidated_nodes.is_empty() || !self.manual_invalidated_nodes.is_empty() {
            let mut inv: BTreeSet<String> = self.invalidated_nodes.iter().cloned().collect();
            for m in &self.manual_invalidated_nodes {
                inv.insert(m.clone());
            }
            findings.push(ConflictFinding {
                code: "UNRESOLVED_INVALIDATED_NODES".to_string(),
                nodes: inv.into_iter().collect(),
                message: "committed plan still contains unresolved invalidated nodes; replan before executing".to_string(),
            });
        }

        let mut novel_slugs: BTreeSet<String> = BTreeSet::new();
        for np in &self.novel_proposals {
            let trimmed = np.trim();
            if !trimmed.is_empty() {
                novel_slugs.insert(trimmed.to_ascii_lowercase());
                novel_slugs.insert(canonical_card_slug(trimmed));
                if let Some((prefix, _)) = trimmed.split_once(':') {
                    novel_slugs.insert(prefix.trim().to_ascii_lowercase());
                    novel_slugs.insert(canonical_card_slug(prefix));
                }
            }
        }

        let mut retracted_node_ids: BTreeSet<String> = BTreeSet::new();
        for node in &self.committed_plan_nodes {
            for sid in &node.strategy_ids {
                let low = sid.trim().to_ascii_lowercase();
                let slug = canonical_card_slug(sid);
                if !lib.is_active(sid)
                    && !novel_slugs.contains(&low)
                    && !novel_slugs.contains(&slug)
                {
                    retracted_node_ids.insert(node.id.clone());
                    findings.push(ConflictFinding {
                        code: "RETRACTED_STRATEGY_AT_EXECUTION".to_string(),
                        nodes: vec![node.id.clone()],
                        message: format!(
                            "node '{}' references strategy '{}' which was retracted or removed after commit; replan before executing",
                            node.id, sid
                        ),
                    });
                }
            }
        }
        // Also check session-level `chosen_ids` for nodes that omitted per-node `strategy_ids`.
        for cid in &self.chosen_ids {
            let low = cid.trim().to_ascii_lowercase();
            let slug = canonical_card_slug(cid);
            if !lib.is_active(cid)
                && !novel_slugs.contains(&low)
                && !novel_slugs.contains(&slug)
            {
                let fallback_nodes: Vec<String> = self
                    .committed_plan_nodes
                    .iter()
                    .filter(|n| n.strategy_ids.is_empty())
                    .map(|n| n.id.clone())
                    .collect();
                if !fallback_nodes.is_empty() {
                    for nid in &fallback_nodes {
                        retracted_node_ids.insert(nid.clone());
                    }
                    findings.push(ConflictFinding {
                        code: "RETRACTED_STRATEGY_AT_EXECUTION".to_string(),
                        nodes: fallback_nodes,
                        message: format!(
                            "session strategy '{}' was retracted after commit; replan before executing",
                            cid
                        ),
                    });
                }
            }
        }

        findings.extend(evaluate_nodes_constraints(
            &self.committed_plan_nodes,
            &self.resource_capacities,
            &self.forbidden_actions,
            &self.excluded_strategy_ids,
            &self.paused_scopes,
            &self.scoped_exclusions,
        ));
        findings
    }

    pub fn lineage_json(&self) -> Value {
        json!({
            "session_id": self.session_id,
            "state": format!("{:?}", self.state),
            "fact_version": self.fact_version,
            "fact_digest": self.fact_digest,
            "plan_version": self.plan_version,
            "committed_fact_version": self.committed_fact_version,
            "resource_capacities": self.resource_capacities,
            "forbidden_actions": self.forbidden_actions.iter().collect::<Vec<_>>(),
            "excluded_strategy_ids": self.excluded_strategy_ids.iter().collect::<Vec<_>>(),
            "paused_scopes": self.paused_scopes,
            "scoped_exclusions": self.scoped_exclusions.iter().map(|(sc, sid)| json!({
                "scope": sc,
                "strategy_id": sid,
            })).collect::<Vec<_>>(),
            "retrieved_ids": self.retrieved_ids,
            "chosen_ids": self.chosen_ids,
            "novel_proposals": self.novel_proposals,
            "tradeoffs_recorded": self.tradeoff_notes.len(),
            "conflicts": self.conflicts.iter().map(|c| json!({
                "code": c.code, "nodes": c.nodes, "message": c.message
            })).collect::<Vec<_>>(),
            "last_check": self.last_check,
            "committed_nodes": self.committed_nodes,
            "suspended_nodes": self.suspended_plan_nodes.iter().map(|n| &n.id).collect::<Vec<_>>(),
            "invalidated_nodes": self.invalidated_nodes,
            "manual_invalidated_nodes": self.manual_invalidated_nodes.iter().collect::<Vec<_>>(),
            "observations_count": self.observations.len(),
        })
    }

    pub fn to_persisted_json(&self, retrieved: Option<&Value>) -> Value {
        json!({
            "session": self.lineage_json(),
            "resource_capacities": self.resource_capacities,
            "forbidden_actions": self.forbidden_actions.iter().collect::<Vec<_>>(),
            "excluded_strategy_ids": self.excluded_strategy_ids.iter().collect::<Vec<_>>(),
            "paused_scopes": self.paused_scopes,
            "scoped_exclusions": self.scoped_exclusions.iter().map(|(sc, sid)| json!({
                "scope": sc,
                "strategy_id": sid,
            })).collect::<Vec<_>>(),
            "manual_invalidated_nodes": self.manual_invalidated_nodes.iter().collect::<Vec<_>>(),
            "tradeoff_notes": self.tradeoff_notes.iter().map(|t| json!({
                "choices": t.choices,
                "rationale": t.rationale,
            })).collect::<Vec<_>>(),
            "committed_plan_nodes": self.committed_plan_nodes.iter().map(ActionNode::to_json).collect::<Vec<_>>(),
            "suspended_plan_nodes": self.suspended_plan_nodes.iter().map(ActionNode::to_json).collect::<Vec<_>>(),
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
        let paused_scopes: Vec<BTreeMap<String, String>> = saved
            .get("paused_scopes")
            .or_else(|| s_obj.get("paused_scopes"))
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(Value::as_object)
                    .map(normalize_scope_map)
                    .filter(|m| !m.is_empty())
                    .collect()
            })
            .unwrap_or_default();
        let scoped_exclusions: Vec<(BTreeMap<String, String>, String)> = saved
            .get("scoped_exclusions")
            .or_else(|| s_obj.get("scoped_exclusions"))
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(|item| {
                        let sc = item.get("scope").and_then(Value::as_object).map(normalize_scope_map)?;
                        let sid = item
                            .get("strategy_id")
                            .or_else(|| item.get("id"))
                            .or_else(|| item.get("action"))
                            .and_then(Value::as_str)?
                            .trim()
                            .to_string();
                        if sc.is_empty() || sid.is_empty() {
                            None
                        } else {
                            Some((sc, sid))
                        }
                    })
                    .collect()
            })
            .unwrap_or_default();
        let manual_invalidated_nodes: BTreeSet<String> = saved
            .get("manual_invalidated_nodes")
            .or_else(|| s_obj.get("manual_invalidated_nodes"))
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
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
        let suspended_plan_nodes: Vec<ActionNode> = saved
            .get("suspended_plan_nodes")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .enumerate()
                    .map(|(i, n)| ActionNode::from_json(n, i))
                    .collect()
            })
            .unwrap_or_default();
        let tradeoff_notes: Vec<TradeoffNote> = saved
            .get("tradeoff_notes")
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .map(|t| TradeoffNote {
                        choices: str_vec(t, "choices"),
                        rationale: t.get("rationale").and_then(Value::as_str).unwrap_or("").into(),
                    })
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
            plan_version: s_obj.get("plan_version").and_then(Value::as_u64).unwrap_or(0),
            committed_fact_version: s_obj.get("committed_fact_version").and_then(Value::as_u64).unwrap_or(0),
            resource_capacities: caps,
            forbidden_actions: forbid,
            excluded_strategy_ids: excluded,
            retrieved_ids: str_vec(s_obj, "retrieved_ids"),
            chosen_ids: str_vec(s_obj, "chosen_ids"),
            novel_proposals: str_vec(s_obj, "novel_proposals"),
            tradeoff_notes,
            conflicts: Vec::new(),
            last_check: s_obj.get("last_check").filter(|v| !v.is_null()).cloned(),
            invalidated_nodes: str_vec(s_obj, "invalidated_nodes"),
            committed_nodes: str_vec(s_obj, "committed_nodes"),
            committed_plan_nodes,
            suspended_plan_nodes,
            paused_scopes,
            scoped_exclusions,
            manual_invalidated_nodes,
            observations,
        })
    }
}

/// Detect cycles in `ActionNode.depends_on` via 3-color DFS (0=unvisited, 1=visiting, 2=done).
fn detect_dependency_cycle(nodes: &[ActionNode]) -> Option<Vec<String>> {
    let mut adj: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    for n in nodes {
        adj.insert(
            n.id.as_str(),
            n.depends_on.iter().map(String::as_str).collect(),
        );
    }
    let mut state: BTreeMap<&str, u8> = BTreeMap::new();
    let mut stack: Vec<&str> = Vec::new();

    fn dfs<'a>(
        u: &'a str,
        adj: &BTreeMap<&'a str, Vec<&'a str>>,
        state: &mut BTreeMap<&'a str, u8>,
        stack: &mut Vec<&'a str>,
    ) -> Option<Vec<String>> {
        state.insert(u, 1);
        stack.push(u);
        if let Some(deps) = adj.get(u) {
            for &v in deps {
                match state.get(v).copied().unwrap_or(0) {
                    1 => {
                        let start = stack.iter().position(|&x| x == v).unwrap_or(0);
                        let mut cyc: Vec<String> = stack[start..].iter().map(|s| (*s).to_string()).collect();
                        cyc.push(v.to_string());
                        return Some(cyc);
                    }
                    0 if adj.contains_key(v) => {
                        if let Some(c) = dfs(v, adj, state, stack) {
                            return Some(c);
                        }
                    }
                    _ => {}
                }
            }
        }
        stack.pop();
        state.insert(u, 2);
        None
    }

    for n in nodes {
        if state.get(n.id.as_str()).copied().unwrap_or(0) == 0 {
            if let Some(c) = dfs(n.id.as_str(), &adj, &mut state, &mut stack) {
                return Some(c);
            }
        }
    }
    None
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

/// Bound a negated clause into `(optional_preceding_positive_context, immediate_negated_target_span)`
/// so long descriptive sentences ending in a subordinate negation (e.g. "...把历史业务数据全部锁死不交钱不让看")
/// never dump 30+ preceding descriptive words into `excluded_terms`!
fn extract_bounded_negation_span(clause: &str) -> (Option<String>, String) {
    let total_chars = clause.trim().chars().count();
    // Short single-thought negated clauses (e.g. "邀请制稀缺不适合我们", "商业计划书暂时不用做")
    // are kept whole so predicate negations ("<Subject> 不适合/不用做") cleanly exclude <Subject>.
    if total_chars <= 20 {
        return (None, clause.trim().to_string());
    }
    let mut scrubbed = clause.trim().to_string();
    for guard in NON_NEGATION_GUARDS {
        if scrubbed.contains(guard) {
            scrubbed = scrubbed.replace(guard, " ");
        }
    }
    const SUFFIX_NEGS: &[&str] = &["就算了", "免了", "算了", "not needed", "off the table"];
    for sm in SUFFIX_NEGS {
        if let Some(pos) = scrubbed.find(sm) {
            let before = scrubbed[..pos].trim();
            let b_chars: Vec<char> = before.chars().collect();
            let keep_start = b_chars.len().saturating_sub(10);
            let pre = if keep_start >= 5 {
                Some(b_chars[..keep_start].iter().collect::<String>())
            } else {
                None
            };
            let target: String = b_chars[keep_start..].iter().collect();
            return (pre, format!("{target} {sm}"));
        }
    }
    let mut earliest: Option<(usize, &str)> = None;
    for m in NEGATION_MARKERS {
        if SUFFIX_NEGS.contains(m) {
            continue;
        }
        let found = if m.ends_with(' ') {
            if scrubbed.starts_with(m) {
                Some(0)
            } else {
                scrubbed.find(&format!(" {m}")).map(|p| p + 1)
            }
        } else {
            scrubbed.find(m)
        };
        if let Some(pos) = found {
            if earliest.map_or(true, |(best, _)| pos < best) {
                earliest = Some((pos, m));
            }
        }
    }
    if let Some((pos, marker)) = earliest {
        let before = clause.get(..pos).unwrap_or("").trim();
        let after = scrubbed.get(pos + marker.len()..).unwrap_or("").trim();
        let after_clean = strip_negation_markers(after);
        // If there is a concrete object AFTER the negation verb in a long clause (>20 chars),
        // everything BEFORE the negation verb is descriptive symptom context (kept positive),
        // and ONLY the immediate post-negation object window is excluded!
        if after_clean.chars().count() >= 2 {
            let pre = if before.chars().count() >= 5 {
                Some(before.to_string())
            } else {
                None
            };
            let target_window: String = if after.is_ascii() {
                after.split_whitespace().take(6).collect::<Vec<_>>().join(" ")
            } else {
                after.chars().take(12).collect()
            };
            return (pre, format!("{marker} {target_window}"));
        }
        // Predicate negation at the end of a long clause: take only the 8 chars right before the marker.
        let b_chars: Vec<char> = before.chars().collect();
        let keep_start = b_chars.len().saturating_sub(8);
        let pre = if keep_start >= 5 {
            Some(b_chars[..keep_start].iter().collect::<String>())
        } else {
            None
        };
        let target: String = b_chars[keep_start..].iter().collect();
        return (pre, format!("{target} {marker} {after}"));
    }
    (None, clause.to_string())
}

/// Zero-friction natural-language experience ingestion (`终版架构与验收.md` §3.2):
/// converts a raw conversational note, postmortem, or user correction into a versioned
/// `ExperienceCard` preserving verbatim provenance without requiring manual IDs or keyword tables.
pub fn ingest_natural_language_experience(
    raw_note: &str,
    product_hint: Option<&str>,
    source_ref: Option<&str>,
) -> Result<(ExperienceCard, Value), String> {
    let trimmed = raw_note.trim();
    if trimmed.is_empty() {
        return Err("raw experience note cannot be empty".into());
    }
    let prod = match product_hint.map(str::trim).filter(|s| !s.is_empty()) {
        Some(h) => canonical_product_domain(h, "").to_string(),
        None => {
            let low = trimmed.to_lowercase();
            if low.contains("账单") || low.contains("对账") || low.contains("cpao") || low.contains("verovo") {
                "verovo".to_string()
            } else if low.contains("全景") || low.contains("360") || low.contains("剪辑") || low.contains("vidovo") {
                "vidovo".to_string()
            } else if low.contains("投流") || low.contains("广告") || low.contains("roas") || low.contains("外联") || low.contains("注册") || low.contains("adovo") {
                "adovo".to_string()
            } else {
                "resovo".to_string()
            }
        }
    };
    let digest = sha256_prefixed(format!("{prod}:{trimmed}").as_bytes());
    let hex10 = digest
        .strip_prefix("sha256:")
        .map(|h| &h[..10])
        .unwrap_or("0000000000");
    let id = format!("{prod}:note-{hex10}");

    let clauses: Vec<&str> = trimmed
        .split(|c: char| matches!(c, '。' | '；' | ';' | '\n' | '！' | '!'))
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .collect();

    let mut symptoms = Vec::new();
    let mut prerequisites = Vec::new();
    let mut failure_modes = Vec::new();
    let mut principles = Vec::new();

    for cl in &clauses {
        let low = cl.to_lowercase();
        if low.contains("前提") || low.contains("条件") || low.contains("必须先") || low.contains("prerequisite") {
            prerequisites.push((*cl).to_string());
        } else if low.contains("千万别")
            || low.contains("切忌")
            || low.contains("否则")
            || low.contains("翻车")
            || low.contains("严禁")
            || low.contains("避免")
            || low.contains("failure")
        {
            failure_modes.push((*cl).to_string());
        } else if low.contains("痛点")
            || low.contains("遇到")
            || low.contains("卡在")
            || low.contains("担心")
            || low.contains("流失")
            || low.contains("当客户")
        {
            symptoms.push((*cl).to_string());
        } else {
            principles.push((*cl).to_string());
        }
    }
    if principles.is_empty() {
        principles.push(trimmed.to_string());
    }
    if symptoms.is_empty() {
        symptoms.push(clauses.first().copied().unwrap_or(trimmed).to_string());
    }
    let first_clause = clauses.first().copied().unwrap_or(trimmed);
    let title: String = first_clause.chars().take(24).collect();
    let morph_tags: Vec<String> = segment_morphological_words(trimmed)
        .into_iter()
        .filter(|w| w.chars().count() >= 2 && !is_stopword(w))
        .take(8)
        .collect();

    let card = ExperienceCard {
        id: id.clone(),
        product: prod.clone(),
        title,
        mechanism: format!("ingested_note_{hex10}"),
        principle: principles.join("；"),
        symptoms,
        tags: morph_tags,
        audience: String::new(),
        failure_modes: failure_modes.clone(),
        counterexamples: failure_modes,
        prerequisites,
        observable_metric: format!("note_{hex10}_adoption_outcome"),
        stop_condition: format!("note_{hex10}_negative_signal"),
        historical_runs: 0,
        retracted: false,
        source_ref: source_ref.unwrap_or("user:natural-language-note").to_string(),
        version: 1,
    };
    let mut persisted = card.to_compact_json();
    if let Some(obj) = persisted.as_object_mut() {
        obj.insert("raw_note".to_string(), json!(trimmed));
        obj.insert("inferred_structure_advisory".to_string(), json!(true));
        obj.insert("enforced_as_global_hard_rule".to_string(), json!(false));
    }
    Ok((card, persisted))
}

fn is_negated_clause(clause: &str) -> bool {
    let trimmed = clause.trim();
    if trimmed.is_empty() {
        return false;
    }
    // Structural double-negation guard: "无需取消X" / "不用取消X" / "不要取消X" / "don't cancel X"
    // affirms retaining X rather than banning X!
    const DOUBLE_NEG_AFFIRM: &[&str] = &[
        "无需取消", "不用取消", "不必取消", "不要取消", "不取消", "别取消",
        "无需撤掉", "不用撤掉", "不撤掉", "无需停用", "不用停用", "并非禁止",
        "不是不要", "don't cancel", "do not cancel", "no need to cancel", "no need to remove",
    ];
    if DOUBLE_NEG_AFFIRM.iter().any(|p| trimmed.contains(p)) {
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
    let raw_product = v.get("product").and_then(Value::as_str).unwrap_or("resovo");
    let canonical_prod = canonical_product_domain(raw_product, id);
    Some(ExperienceCard {
        id: id.to_string(),
        product: canonical_prod.to_string(),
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
