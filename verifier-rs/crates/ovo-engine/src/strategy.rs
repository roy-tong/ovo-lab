//! AI-Native experience library, negation-aware retrieval, intersection-based
//! conflict checking, and the unified `open/inspect/propose/check/commit/observe`
//! decision session protocol.
use ovo_verify_core::{canonical_json, sha256_prefixed};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

const NEGATION_PREFIXES: &[&str] = &[
    "不要做", "不用做", "别做", "不要用", "不用", "别用", "禁止", "不能做", "不能用",
    "不要", "别", "不做", "无需", "不必", "不是要", "不是", "do not ", "don't ", "no ", "avoid ",
];

const SWITCH_MARKERS: &[&str] = &[
    "而是", "改成", "改为", "换成", "转为", "只改", "只润色", "只是", "只", "直接做", "直接写",
    "全部开放", "但", "同时", "并且", "再",
];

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
            card.id.replace('-', " "),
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

    pub fn retract(&mut self, id: &str) -> bool {
        if let Some(c) = self.cards.get_mut(id) {
            c.retracted = true;
            return true;
        }
        false
    }

    pub fn get(&self, id: &str) -> Option<&ExperienceCard> {
        self.cards.get(id)
    }

    pub fn active_count(&self) -> usize {
        self.cards.values().filter(|c| !c.retracted).count()
    }

    pub fn active_cards(&self) -> impl Iterator<Item = &ExperienceCard> {
        self.cards.values().filter(|c| !c.retracted)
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
        let excluded_terms = extract_tokens(&excluded_clauses.join(" "));
        let positive_terms = extract_tokens(&positive_clauses.join(" "));
        ParsedIntent {
            raw_query: query.to_string(),
            positive_clauses,
            excluded_clauses,
            positive_terms,
            excluded_terms,
        }
    }

    /// Multi-signal retrieval separating positive candidates, counterexamples, and excluded cards.
    pub fn retrieve(&self, query: &str, limit: usize) -> RetrievalResult {
        let intent = Self::parse_intent(query);
        let pos_set: BTreeSet<String> = intent.positive_terms.iter().cloned().collect();
        let neg_set: BTreeSet<String> = intent.excluded_terms.iter().cloned().collect();

        // Filter out generic negation words so they do not spuriously exclude unrelated cards.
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
            let Some(cidx) = self.index.get(&card.id) else {
                continue;
            };

            // Check explicit user prohibition FIRST (strong identity overlap with excluded clause).
            let neg_hits: Vec<String> = neg_meaningful
                .iter()
                .filter(|tok| {
                    cidx.id_tokens.contains(*tok)
                        || (tok.chars().count() >= 2 && cidx.identity_lower.contains(tok.as_str()))
                })
                .cloned()
                .collect();
            let neg_direct_title = intent.excluded_clauses.iter().any(|cl| {
                let cleaned = strip_negation_prefix(cl);
                !cleaned.is_empty()
                    && (cleaned.contains(&cidx.title_lower) || cidx.title_lower.contains(cleaned))
            });
            if neg_direct_title || neg_hits.len() >= 2 {
                excluded.push(json!({
                    "id": card.id,
                    "title": card.title,
                    "reason": "excluded_by_user_negation",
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

#[derive(Debug, Clone)]
pub struct DecisionSession {
    pub session_id: String,
    pub state: SessionState,
    pub fact_version: u64,
    pub fact_digest: String,
    pub resource_capacities: BTreeMap<String, u64>,
    pub forbidden_actions: BTreeSet<String>,
    pub retrieved_ids: Vec<String>,
    pub chosen_ids: Vec<String>,
    pub tradeoff_notes: Vec<TradeoffNote>,
    pub conflicts: Vec<ConflictFinding>,
    pub invalidated_nodes: Vec<String>,
    pub committed_nodes: Vec<String>,
    pub observations: Vec<Value>,
}

impl DecisionSession {
    pub fn open(
        session_id: impl Into<String>,
        facts: &Value,
        resource_capacities: BTreeMap<String, u64>,
        forbidden_actions: BTreeSet<String>,
        retrieved: &RetrievalResult,
    ) -> Self {
        let retrieved_ids = retrieved
            .positive_candidates
            .iter()
            .filter_map(|c| c.get("id").and_then(Value::as_str).map(str::to_string))
            .collect();
        let fact_digest = sha256_prefixed(canonical_json(facts).as_bytes());
        Self {
            session_id: session_id.into(),
            state: SessionState::Opened,
            fact_version: 1,
            fact_digest,
            resource_capacities,
            forbidden_actions: forbidden_actions
                .into_iter()
                .map(|s| s.trim().to_ascii_lowercase())
                .collect(),
            retrieved_ids,
            chosen_ids: Vec::new(),
            tradeoff_notes: Vec::new(),
            conflicts: Vec::new(),
            invalidated_nodes: Vec::new(),
            committed_nodes: Vec::new(),
            observations: Vec::new(),
        }
    }

    /// Check a proposed plan:
    /// - `tradeoffs` (formerly `tensions`) NEVER block execution — they document rationale!
    /// - Real conflicts trigger ONLY on exact `(subject, action, resource, time_window)`
    ///   intersection, capacity overflow, or explicit hard prohibition.
    pub fn check_proposal(&mut self, proposal: &PlanProposal) -> Result<(), Vec<ConflictFinding>> {
        let mut findings = Vec::new();
        if proposal.fact_digest != self.fact_digest {
            findings.push(ConflictFinding {
                code: "STALE_FACT_DIGEST".to_string(),
                nodes: vec![],
                message: "proposal references an outdated fact snapshot".to_string(),
            });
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
        // Aggregate resource consumption across intersecting (resource, time_window) buckets.
        let mut usage_by_bucket: BTreeMap<(String, String), (u64, Vec<String>)> = BTreeMap::new();
        let mut seen_exact: BTreeMap<(String, String, String), String> = BTreeMap::new();

        for node in &proposal.nodes {
            let act_low = node.action.trim().to_ascii_lowercase();
            let subj_low = node.subject.trim().to_ascii_lowercase();
            let res_low = node.resource.trim().to_ascii_lowercase();
            let win_low = node.time_window.trim().to_ascii_lowercase();

            if self.forbidden_actions.contains(&act_low) {
                findings.push(ConflictFinding {
                    code: "FORBIDDEN_ACTION".to_string(),
                    nodes: vec![node.id.clone()],
                    message: format!("action '{}' is explicitly prohibited by user constraint", node.action),
                });
            }
            let exact_key = (subj_low, act_low, win_low.clone());
            if let Some(prev_id) = seen_exact.insert(exact_key, node.id.clone()) {
                findings.push(ConflictFinding {
                    code: "DUPLICATE_SUBJECT_ACTION_WINDOW".to_string(),
                    nodes: vec![prev_id, node.id.clone()],
                    message: format!(
                        "duplicate action '{}' on '{}' in window '{}'",
                        node.action, node.subject, node.time_window
                    ),
                });
            }
            if !res_low.is_empty() && node.units > 0 {
                let entry = usage_by_bucket
                    .entry((res_low, win_low))
                    .or_insert((0, Vec::new()));
                entry.0 = entry.0.saturating_add(node.units);
                entry.1.push(node.id.clone());
            }
        }
        for ((res, win), (used, node_ids)) in usage_by_bucket {
            if let Some(&cap) = self.resource_capacities.get(&res) {
                if used > cap {
                    findings.push(ConflictFinding {
                        code: "RESOURCE_CAPACITY_EXCEEDED".to_string(),
                        nodes: node_ids,
                        message: format!(
                            "resource '{}' in window '{}' requires {} units > capacity {}",
                            res, win, used, cap
                        ),
                    });
                }
            }
        }

        self.chosen_ids = proposal.choices.clone();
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
        self.check_proposal(proposal)?;
        self.committed_nodes = proposal.nodes.iter().map(|n| n.id.clone()).collect();
        self.state = SessionState::Committed;
        Ok(self.committed_nodes.clone())
    }

    /// Observe new facts/capacity changes; invalidate ONLY affected nodes (keep unaffected ones!).
    pub fn observe(
        &mut self,
        new_facts: &Value,
        affected_node_ids: Vec<String>,
        note: impl Into<String>,
    ) {
        self.fact_version += 1;
        self.fact_digest = sha256_prefixed(canonical_json(new_facts).as_bytes());
        self.invalidated_nodes = affected_node_ids.clone();
        self.observations.push(json!({
            "fact_version": self.fact_version,
            "affected_nodes": affected_node_ids,
            "note": note.into(),
        }));
        self.state = SessionState::Observed;
    }

    pub fn lineage_json(&self) -> Value {
        json!({
            "session_id": self.session_id,
            "state": format!("{:?}", self.state),
            "fact_version": self.fact_version,
            "fact_digest": self.fact_digest,
            "retrieved_ids": self.retrieved_ids,
            "chosen_ids": self.chosen_ids,
            "tradeoffs_recorded": self.tradeoff_notes.len(),
            "conflicts": self.conflicts.iter().map(|c| json!({
                "code": c.code, "nodes": c.nodes, "message": c.message
            })).collect::<Vec<_>>(),
            "committed_nodes": self.committed_nodes,
            "invalidated_nodes": self.invalidated_nodes,
            "observations_count": self.observations.len(),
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
                // Skip match at index 0 to advance past current marker.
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
    NEGATION_PREFIXES.iter().any(|p| trimmed.starts_with(p))
}

fn strip_negation_prefix(clause: &str) -> &str {
    let trimmed = clause.trim();
    for p in NEGATION_PREFIXES {
        if let Some(rest) = trimmed.strip_prefix(p) {
            return rest.trim();
        }
    }
    trimmed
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
            | "那个" | "还是" | "已经" | "没有" | "需要" | "应该" | "进行" | "关于" | "the"
            | "and" | "for" | "with" | "not" | "dont"
    )
}
