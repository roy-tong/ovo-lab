//! Claim/evidence dependency DAG with selective invalidation propagation.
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
