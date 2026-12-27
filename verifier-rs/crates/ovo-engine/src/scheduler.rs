//! Bounded parallel DAG scheduler (`std::thread`, zero external runtime deps).
//!
//! Executes independent nodes concurrently up to `max_workers`, propagates
//! upstream failure to dependents while letting unaffected branches complete,
//! and honors cooperative cancellation.
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc};
use std::thread;
use std::time::Instant;

pub type NodeFn = Box<dyn FnOnce() -> Result<Value, String> + Send + 'static>;

pub struct DagNode {
    pub id: String,
    pub depends_on: Vec<String>,
    pub condition_met: bool,
    pub run: NodeFn,
}

#[derive(Debug, Clone)]
pub struct NodeOutcome {
    pub id: String,
    pub status: String, // "PASS" | "FAIL" | "SKIPPED_CONDITION" | "SKIPPED_UPSTREAM_FAIL" | "CANCELLED"
    pub duration_ms: f64,
    pub value: Value,
    pub error: Option<String>,
}

impl NodeOutcome {
    pub fn to_json(&self) -> Value {
        json!({
            "id": self.id,
            "status": self.status,
            "duration_ms": (self.duration_ms * 100.0).round() / 100.0,
            "value": self.value,
            "error": self.error,
        })
    }
}

pub fn run_dag(nodes: Vec<DagNode>, max_workers: usize, cancel: Arc<AtomicBool>) -> Vec<NodeOutcome> {
    let workers = max_workers.max(1);
    let mut pending: BTreeMap<String, DagNode> = BTreeMap::new();
    let order: Vec<String> = nodes.iter().map(|n| n.id.clone()).collect();
    for n in nodes {
        pending.insert(n.id.clone(), n);
    }

    let mut results: BTreeMap<String, NodeOutcome> = BTreeMap::new();
    let mut in_flight: BTreeSet<String> = BTreeSet::new();
    let (tx, rx) = mpsc::channel::<NodeOutcome>();

    while !pending.is_empty() || !in_flight.is_empty() {
        // First settle any node whose dependencies are already resolved as skipped/failed.
        let ready_ids: Vec<String> = pending.keys().cloned().collect();
        for id in ready_ids {
            let Some(node) = pending.get(&id) else {
                continue;
            };
            if !node.condition_met {
                let _ = pending.remove(&id);
                results.insert(
                    id.clone(),
                    NodeOutcome {
                        id,
                        status: "SKIPPED_CONDITION".into(),
                        duration_ms: 0.0,
                        value: Value::Null,
                        error: None,
                    },
                );
                continue;
            }
            if cancel.load(Ordering::Relaxed) {
                let _ = pending.remove(&id);
                results.insert(
                    id.clone(),
                    NodeOutcome {
                        id,
                        status: "CANCELLED".into(),
                        duration_ms: 0.0,
                        value: Value::Null,
                        error: Some("cancelled".into()),
                    },
                );
                continue;
            }
            let upstream_failed = node.depends_on.iter().any(|d| {
                results
                    .get(d)
                    .map_or(false, |r| r.status != "PASS")
            });
            if upstream_failed {
                let _ = pending.remove(&id);
                results.insert(
                    id.clone(),
                    NodeOutcome {
                        id,
                        status: "SKIPPED_UPSTREAM_FAIL".into(),
                        duration_ms: 0.0,
                        value: Value::Null,
                        error: None,
                    },
                );
                continue;
            }
            let all_deps_done = node.depends_on.iter().all(|d| results.contains_key(d));
            if all_deps_done && in_flight.len() < workers {
                let node = pending.remove(&id).unwrap();
                in_flight.insert(node.id.clone());
                let tx_clone = tx.clone();
                let nid = node.id.clone();
                let f = node.run;
                thread::spawn(move || {
                    let t0 = Instant::now();
                    let res = f();
                    let ms = t0.elapsed().as_secs_f64() * 1000.0;
                    let outcome = match res {
                        Ok(val) => NodeOutcome {
                            id: nid,
                            status: "PASS".into(),
                            duration_ms: ms,
                            value: val,
                            error: None,
                        },
                        Err(e) => {
                            let status = if e.starts_with("PENDING_HOST_ACTION:") {
                                "PENDING_HOST_ACTION"
                            } else if e.starts_with("PENDING_HUMAN_ACTION:") {
                                "PENDING_HUMAN_ACTION"
                            } else if e.starts_with("UNSUPPORTED_ACTION:") {
                                "UNSUPPORTED_ACTION"
                            } else if e.starts_with("BLOCKED_RECONCILE_REQUIRED:") {
                                "BLOCKED_RECONCILE_REQUIRED"
                            } else {
                                "FAIL"
                            };
                            NodeOutcome {
                                id: nid,
                                status: status.into(),
                                duration_ms: ms,
                                value: Value::Null,
                                error: Some(e),
                            }
                        }
                    };
                    let _ = tx_clone.send(outcome);
                });
            }
        }

        if in_flight.is_empty() {
            if !pending.is_empty() {
                // Cycle or missing dependency — fail remaining nodes deterministically.
                let leftover: Vec<String> = pending.keys().cloned().collect();
                for id in leftover {
                    pending.remove(&id);
                    results.insert(
                        id.clone(),
                        NodeOutcome {
                            id,
                            status: "FAIL".into(),
                            duration_ms: 0.0,
                            value: Value::Null,
                            error: Some("UNRESOLVED_DEPENDENCY_OR_CYCLE".into()),
                        },
                    );
                }
            }
            break;
        }

        if let Ok(done) = rx.recv() {
            in_flight.remove(&done.id);
            results.insert(done.id.clone(), done);
        }
    }

    order
        .into_iter()
        .filter_map(|id| results.remove(&id))
        .collect()
}
