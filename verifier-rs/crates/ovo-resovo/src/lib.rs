//! Empirical research & knowledge workbench (`Resovo`):
//! - Deterministic Research Kernel: 7 primitives, claim/evidence DAG with selective `STALE_UPSTREAM` invalidation,
//!   signoff clearing, atomic episode budgets, SHA-256 checkpoints, and L1-L4 Ed25519 release gates
//! - Buyer & commercial pain research (absorbed from `Askovo`): question decomposition, citation closure,
//!   canonical 7-node spine (`04-findings/product-reasoning.json`), orthogonal E5 commercial qualification,
//!   E1+ `evidence-gap.md` halt, PSM pricing, MVP say-do gap, churn cohorts, and intel delta
//! - Research publication & Deck compiler (absorbed from `Folovo`): editorial state machine (`host-context/2`
//!   stale-approval invalidation, direct-polish numeric parity), `ovo.deck-review/1` layout reviewer,
//!   and native HTML / PDF / DOCX / PPTX exporters.
pub mod capabilities;
pub mod deck_review;
pub mod export_office;
pub mod market;
pub mod publish;
pub mod workspace;
pub use capabilities::{
    build_session_handoff, compute_checkpoint_progress, compute_research_economics,
    deliver_research_pack, evaluate_release_gate, export_science_fact_pack,
    register_failure_boundary,
};
pub use deck_review::{diff_deck_reviews, review_deck, review_html_deck, type_floor};
pub use export_office::{
    export_markdown_to_docx_bytes, export_markdown_to_pdf_bytes, export_slides_to_pptx_bytes,
};
pub use market::{
    add_study_evidence, add_study_signal, analyze_churn_cohorts, analyze_pricing_validation,
    build_intel_delta, build_seven_node_chain, decompose_question, deliver_study_pack,
    deliver_workspace_formal, evaluate_mvp_behavior, init_study_workspace, save_workspace_chain,
    study_workspace_status, verify_study_citations,
};
pub use publish::{
    adapt_multi_platform, add_project_evidence, approve_editorial_project,
    build_content_asset_manifest, check_draft_hygiene, check_polish_numeric_parity,
    check_url_whitelist, compile_pack, compile_visual_deck_spec, editorial_project_status,
    export_deck_html, export_markdown_to_html, mutate_project_context, plan_content_retainer_cycle,
    route_multi_intent, start_editorial_project,
};
pub use workspace::{
    enforce_episode_budget, init_research_workspace, save_research_checkpoint,
    upsert_research_claim,
};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

/// Compare two SHA-256 artifact manifests (`path -> sha256`) and classify exact deltas.
pub fn diff_checkpoints(
    prev: &BTreeMap<String, String>,
    next: &BTreeMap<String, String>,
) -> Value {
    let mut added = Vec::new();
    let mut removed = Vec::new();
    let mut modified = Vec::new();
    let mut unchanged = 0usize;

    for (path, next_hash) in next {
        match prev.get(path) {
            None => added.push(path.clone()),
            Some(prev_hash) if prev_hash != next_hash => modified.push(path.clone()),
            Some(_) => unchanged += 1,
        }
    }
    for path in prev.keys() {
        if !next.contains_key(path) {
            removed.push(path.clone());
        }
    }
    json!({
        "added": added,
        "removed": removed,
        "modified": modified,
        "unchanged_count": unchanged,
        "identical": added.is_empty() && removed.is_empty() && modified.is_empty(),
    })
}

#[derive(Debug, Clone)]
pub struct ClaimNode {
    pub id: String,
    pub status: String,
    pub depends_on: Vec<String>,
    pub signed_version: Option<u32>,
    pub version: u32,
}

#[derive(Debug, Default)]
pub struct ResearchGraph {
    nodes: BTreeMap<String, ClaimNode>,
}

impl ResearchGraph {
    pub fn add_node(&mut self, node: ClaimNode) {
        self.nodes.insert(node.id.clone(), node);
    }

    /// When `root_id` changes, propagate `STALE_UPSTREAM` ONLY to transitive
    /// dependents and clear stale signoffs; unaffected nodes remain intact.
    pub fn propagate_change(&mut self, root_id: &str) -> Value {
        let mut dependents: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for node in self.nodes.values() {
            for dep in &node.depends_on {
                dependents.entry(dep.clone()).or_default().push(node.id.clone());
            }
        }
        let mut invalidated = BTreeSet::new();
        let mut cleared_signoffs = Vec::new();
        let mut queue = VecDeque::new();
        queue.push_back(root_id.to_string());

        if let Some(root) = self.nodes.get_mut(root_id) {
            root.version += 1;
            if root.signed_version.take().is_some() {
                cleared_signoffs.push(root_id.to_string());
            }
        }

        while let Some(curr) = queue.pop_front() {
            if let Some(kids) = dependents.get(&curr) {
                for kid in kids {
                    if invalidated.insert(kid.clone()) {
                        if let Some(n) = self.nodes.get_mut(kid) {
                            n.status = "STALE_UPSTREAM".to_string();
                            n.version += 1;
                            if n.signed_version.take().is_some() {
                                cleared_signoffs.push(kid.clone());
                            }
                        }
                        queue.push_back(kid.clone());
                    }
                }
            }
        }

        let unaffected: Vec<String> = self
            .nodes
            .keys()
            .filter(|k| *k != root_id && !invalidated.contains(*k))
            .cloned()
            .collect();

        json!({
            "changed_node": root_id,
            "invalidated_nodes": invalidated.into_iter().collect::<Vec<_>>(),
            "cleared_signoffs": cleared_signoffs,
            "unaffected_nodes": unaffected,
        })
    }
}
