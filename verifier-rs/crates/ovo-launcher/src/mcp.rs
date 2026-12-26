//! Native pure-Rust MCP stdio server (`ovo mcp`) — zero Python, ~2ms startup.
//! Exposes the full AI-Native Host closed loop (`ovo_session_open/check/commit/observe`),
//! host-expanded retrieval (`ovo_growovo_search`), full catalog inspection (`ovo_experience_catalog`),
//! Ed25519 trust verification, and all 7 domain kernels.
use ovo_adovo::{diagnose_parallel, DiagnosticInput};
use ovo_askovo::decompose_question;
use ovo_engine::{check_delivery, utc_now_iso8601, GateOptions};
use ovo_folovo::{check_url_whitelist, route_multi_intent};
use ovo_growovo::search_experiences_with_context;
use ovo_resovo::{ClaimNode, ResearchGraph};
use ovo_verovo::{currency_scale, reconcile_charges, ChargeRow};
use ovo_verify_core::VERSION;
use ovo_vidovo::{build_cut_plan, CutSegment};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, BufRead, Write};
use std::path::Path;

fn tool_defs() -> Value {
    json!([
        {
            "name": "ovo_growovo_search",
            "description": "AI-Native negation-aware experience retrieval supporting host semantic query expansions, explicit exclusions, and product filtering.",
            "inputSchema": {
                "type": "object",
                "required": ["query"],
                "properties": {
                    "query": {"type": "string"},
                    "expanded_queries": {"type": "array", "items": {"type": "string"}},
                    "exclusions": {"type": "array", "items": {"type": "string"}},
                    "product": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50}
                }
            }
        },
        {
            "name": "ovo_experience_catalog",
            "description": "Return the full active experience catalog summary so the Host AI can inspect all available strategies without truncation.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "product": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_session_open",
            "description": "Open a persisted AI-Native decision session with facts, resource capacities, prohibitions, and initial retrieval.",
            "inputSchema": {
                "type": "object",
                "required": ["session_id", "query"],
                "properties": {
                    "session_id": {"type": "string"},
                    "query": {"type": "string"},
                    "expanded_queries": {"type": "array", "items": {"type": "string"}},
                    "facts": {"type": "object"},
                    "resource_capacities": {"type": "object"},
                    "forbidden_actions": {"type": "array", "items": {"type": "string"}},
                    "exclusions": {"type": "array", "items": {"type": "string"}}
                }
            }
        },
        {
            "name": "ovo_session_check",
            "description": "Validate a Host-AI plan proposal against fact freshness, user exclusions, catalog integrity, and overlapping time-window capacities (preserves committed nodes).",
            "inputSchema": {
                "type": "object",
                "required": ["session_id", "proposal"],
                "properties": {
                    "session_id": {"type": "string"},
                    "proposal": {"type": "object"}
                }
            }
        },
        {
            "name": "ovo_session_commit",
            "description": "Check and commit a validated Host-AI plan proposal, persisting committed nodes for future automatic invalidation on fact changes.",
            "inputSchema": {
                "type": "object",
                "required": ["session_id", "proposal"],
                "properties": {
                    "session_id": {"type": "string"},
                    "proposal": {"type": "object"}
                }
            }
        },
        {
            "name": "ovo_session_observe",
            "description": "Observe updated facts, capacities, or prohibitions; automatically re-evaluates committed nodes and invalidates only violated/overflowing nodes.",
            "inputSchema": {
                "type": "object",
                "required": ["session_id", "facts"],
                "properties": {
                    "session_id": {"type": "string"},
                    "facts": {"type": "object"},
                    "resource_capacities": {"type": "object"},
                    "add_forbidden_actions": {"type": "array", "items": {"type": "string"}},
                    "remove_forbidden_actions": {"type": "array", "items": {"type": "string"}},
                    "invalidated_nodes": {"type": "array", "items": {"type": "string"}},
                    "note": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_folovo_route",
            "description": "Advisory multi-intent content routing extracting requested deliverables and negated scopes (Host AI retains final authority).",
            "inputSchema": {
                "type": "object",
                "required": ["text"],
                "properties": {"text": {"type": "string"}}
            }
        },
        {
            "name": "ovo_folovo_check_urls",
            "description": "Check source and draft-body URLs against an allowed domain whitelist.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "source_urls": {"type": "array", "items": {"type": "string"}},
                    "draft_text": {"type": "string"},
                    "allowed_domains": {"type": "array", "items": {"type": "string"}}
                }
            }
        },
        {
            "name": "ovo_askovo_decompose",
            "description": "Advisory negation-aware research question decomposition into parallel hypotheses and excluded tracks.",
            "inputSchema": {
                "type": "object",
                "required": ["question"],
                "properties": {"question": {"type": "string"}}
            }
        },
        {
            "name": "ovo_adovo_diagnose",
            "description": "Pure read-only multi-factor parallel paid-media risk diagnosis (0 writes).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "currency": {"type": "string"},
                    "spend_minor": {"type": "integer"},
                    "budget_cap_minor": {"type": "integer"},
                    "stop_loss_minor": {"type": "integer"},
                    "verified_conversions": {"type": "integer"},
                    "platform_conversions": {"type": "integer"},
                    "creative_fatigued": {"type": "boolean"},
                    "refund_rate": {"type": "number"},
                    "out_of_stock": {"type": "boolean"}
                }
            }
        },
        {
            "name": "ovo_verovo_reconcile",
            "description": "Exact integer minor-unit multi-currency charge reconciliation (rejects missing currency and mixed currencies).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "charges": {"type": "array", "items": {"type": "object"}}
                }
            }
        },
        {
            "name": "ovo_vidovo_plan_cut",
            "description": "Build a reject-list & HFOV-bounded cut plan without executing rendering.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "segments": {"type": "array", "items": {"type": "object"}},
                    "reject_ids": {"type": "array", "items": {"type": "string"}}
                }
            }
        },
        {
            "name": "ovo_experience_add",
            "description": "Add a user experience card at runtime (persisted JSONL, zero recompile).",
            "inputSchema": {
                "type": "object",
                "required": ["id", "title", "principle"],
                "properties": {
                    "id": {"type": "string"},
                    "product": {"type": "string"},
                    "title": {"type": "string"},
                    "principle": {"type": "string"},
                    "symptoms": {"type": "array", "items": {"type": "string"}}
                }
            }
        },
        {
            "name": "ovo_experience_retract",
            "description": "Retract an experience card immediately so it stops entering future candidate sets.",
            "inputSchema": {
                "type": "object",
                "required": ["id"],
                "properties": {"id": {"type": "string"}}
            }
        },
        {
            "name": "ovo_resovo_propagate",
            "description": "Propagate STALE_UPSTREAM invalidation across a research claim/evidence DAG.",
            "inputSchema": {
                "type": "object",
                "required": ["changed_node", "nodes"],
                "properties": {
                    "changed_node": {"type": "string"},
                    "nodes": {"type": "array", "items": {"type": "object"}}
                }
            }
        },
        {
            "name": "ovo_verify_delivery",
            "description": "Run the portable pure-Rust independent delivery gate against a directory (recursive JSON Schema + 881 registered schemas).",
            "inputSchema": {
                "type": "object",
                "required": ["delivery_dir"],
                "properties": {
                    "delivery_dir": {"type": "string"},
                    "required_files": {"type": "array", "items": {"type": "string"}},
                    "task_id": {"type": "string"},
                    "action_id": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_experience_hybrid_search",
            "description": "Experimental BM25 + feature-hashed dense vector (RRF) search with negation exclusion applied.",
            "inputSchema": {
                "type": "object",
                "required": ["query"],
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50}
                }
            }
        },
        {
            "name": "ovo_folovo_review_deck",
            "description": "Run deterministic ovo.deck-review/1 layout, budget, collision, and narrative checks.",
            "inputSchema": {
                "type": "object",
                "required": ["deck"],
                "properties": {"deck": {"type": "object"}}
            }
        },
        {
            "name": "ovo_vidovo_project",
            "description": "Project rectilinear output corners and center through SO(3) camera pose into equirectangular UV coordinates.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "yaw_deg": {"type": "number"},
                    "pitch_deg": {"type": "number"},
                    "roll_deg": {"type": "number"},
                    "hfov_deg": {"type": "number"},
                    "width": {"type": "integer"},
                    "height": {"type": "integer"}
                }
            }
        },
        {
            "name": "ovo_auth_verify_ed25519",
            "description": "Verify an authorization receipt cryptographically against an Ed25519 trust store using real wall clock and persisted revocations.",
            "inputSchema": {
                "type": "object",
                "required": ["request", "receipt", "trust_store"],
                "properties": {
                    "request": {"type": "object"},
                    "receipt": {"type": "object"},
                    "trust_store": {"type": "object"},
                    "now_iso": {"type": "string"}
                }
            }
        }
    ])
}

fn str_array(args: &Value, key: &str) -> Vec<String> {
    args.get(key)
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
        .unwrap_or_default()
}

fn caps_map(args: &Value, key: &str) -> BTreeMap<String, u64> {
    args.get(key)
        .and_then(Value::as_object)
        .map(|m| {
            m.iter()
                .filter_map(|(k, v)| v.as_u64().map(|n| (k.trim().to_ascii_lowercase(), n)))
                .collect()
        })
        .unwrap_or_default()
}

fn call_tool(name: &str, args: &Value) -> Result<Value, (i32, String)> {
    let layout = crate::paths::OvoLayout::resolve();
    match name {
        "ovo_growovo_search" => {
            let query = args
                .get("query")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: query".to_string()))?;
            let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(6) as usize;
            let expanded = str_array(args, "expanded_queries");
            let exclusions = str_array(args, "exclusions");
            let product = args.get("product").and_then(Value::as_str);
            let lib = crate::native::load_library(&layout, None).map_err(|e| (-32603, e))?;
            Ok(search_experiences_with_context(&lib, query, &expanded, &exclusions, product, limit).to_json())
        }
        "ovo_experience_catalog" => {
            let product = args.get("product").and_then(Value::as_str);
            let lib = crate::native::load_library(&layout, None).map_err(|e| (-32603, e))?;
            let cards = lib.list_catalog_summary(product);
            Ok(json!({"count": cards.len(), "product_filter": product, "cards": cards}))
        }
        "ovo_session_open" => {
            let sid = args
                .get("session_id")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: session_id".to_string()))?;
            let query = args
                .get("query")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: query".to_string()))?;
            let expanded = str_array(args, "expanded_queries");
            let facts = args.get("facts").cloned().unwrap_or_else(|| json!({"query": query}));
            let caps = caps_map(args, "resource_capacities");
            let forbid: BTreeSet<String> = str_array(args, "forbidden_actions").into_iter().collect();
            let exclusions = str_array(args, "exclusions");
            crate::native::session_open_impl(
                &layout, sid, query, &expanded, &facts, caps, forbid, &exclusions, None,
            )
            .map_err(|e| (-32603, e))
        }
        "ovo_session_check" => {
            let sid = args
                .get("session_id")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: session_id".to_string()))?;
            let proposal = args
                .get("proposal")
                .ok_or((-32602, "missing required object parameter: proposal".to_string()))?;
            let (ok, lineage) = crate::native::session_check_or_commit_impl(&layout, sid, proposal, false, None)
                .map_err(|e| (-32603, e))?;
            Ok(json!({"ok": ok, "session": lineage}))
        }
        "ovo_session_commit" => {
            let sid = args
                .get("session_id")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: session_id".to_string()))?;
            let proposal = args
                .get("proposal")
                .ok_or((-32602, "missing required object parameter: proposal".to_string()))?;
            let (ok, lineage) = crate::native::session_check_or_commit_impl(&layout, sid, proposal, true, None)
                .map_err(|e| (-32603, e))?;
            Ok(json!({"ok": ok, "session": lineage}))
        }
        "ovo_session_observe" => {
            let sid = args
                .get("session_id")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: session_id".to_string()))?;
            let facts = args
                .get("facts")
                .ok_or((-32602, "missing required object parameter: facts".to_string()))?;
            let caps = caps_map(args, "resource_capacities");
            let add_forbid: BTreeSet<String> = str_array(args, "add_forbidden_actions").into_iter().collect();
            let rem_forbid: BTreeSet<String> = str_array(args, "remove_forbidden_actions").into_iter().collect();
            let manual_inv = str_array(args, "invalidated_nodes");
            let note = args.get("note").and_then(Value::as_str).unwrap_or("");
            let lineage = crate::native::session_observe_impl(
                &layout, sid, facts, caps, add_forbid, rem_forbid, manual_inv, note,
            )
            .map_err(|e| (-32603, e))?;
            Ok(json!({"ok": true, "session": lineage}))
        }
        "ovo_folovo_route" => {
            let text = args
                .get("text")
                .and_then(Value::as_str)
                .ok_or((-32602, "missing required string parameter: text".to_string()))?;
            Ok(route_multi_intent(text))
        }
        "ovo_folovo_check_urls" => {
            let sources = str_array(args, "source_urls");
            let draft = args.get("draft_text").and_then(Value::as_str).unwrap_or("");
            let allowed = str_array(args, "allowed_domains");
            Ok(check_url_whitelist(&sources, draft, &allowed))
        }
        "ovo_askovo_decompose" => {
            let q = args
                .get("question")
                .and_then(Value::as_str)
                .ok_or((-32602, "missing required string parameter: question".to_string()))?;
            Ok(decompose_question(q))
        }
        "ovo_adovo_diagnose" => {
            let inp = DiagnosticInput {
                currency: args.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
                scale: 2,
                spend_minor: args.get("spend_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
                budget_cap_minor: args.get("budget_cap_minor").and_then(Value::as_i64).unwrap_or(50000) as i128,
                stop_loss_minor: args.get("stop_loss_minor").and_then(Value::as_i64).unwrap_or(15000) as i128,
                verified_conversions: args.get("verified_conversions").and_then(Value::as_u64).unwrap_or(0),
                platform_conversions: args.get("platform_conversions").and_then(Value::as_u64).unwrap_or(0),
                creative_fatigued: args.get("creative_fatigued").and_then(Value::as_bool).unwrap_or(false),
                refund_rate: args.get("refund_rate").and_then(Value::as_f64).unwrap_or(0.0),
                out_of_stock: args.get("out_of_stock").and_then(Value::as_bool).unwrap_or(false),
                persist: false,
            };
            Ok(diagnose_parallel(&inp))
        }
        "ovo_verovo_reconcile" => {
            let rows: Vec<ChargeRow> = args
                .get("charges")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .enumerate()
                        .map(|(idx, r)| {
                            let ccy = r.get("currency").and_then(Value::as_str).unwrap_or("");
                            let scale = r
                                .get("scale")
                                .and_then(Value::as_u64)
                                .map(|s| s as u8)
                                .unwrap_or_else(|| currency_scale(ccy));
                            ChargeRow {
                                id: r.get("id").and_then(Value::as_str).unwrap_or(&format!("r{idx}")).into(),
                                amount_minor: r.get("amount_minor").and_then(Value::as_i64).map(|v| v as i128),
                                currency: ccy.into(),
                                scale,
                                description: r.get("description").and_then(Value::as_str).unwrap_or("").into(),
                                provider_error: r.get("provider_error").and_then(Value::as_bool),
                                legitimate_retry: r.get("legitimate_retry").and_then(Value::as_bool),
                            }
                        })
                        .collect()
                })
                .unwrap_or_default();
            Ok(reconcile_charges(&rows, &[]))
        }
        "ovo_vidovo_plan_cut" => {
            let segs: Vec<CutSegment> = args
                .get("segments")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .enumerate()
                        .map(|(i, s)| CutSegment {
                            id: s.get("id").and_then(Value::as_str).unwrap_or(&format!("s{i}")).into(),
                            start_ms: s.get("start_ms").and_then(Value::as_u64).unwrap_or(0),
                            end_ms: s.get("end_ms").and_then(Value::as_u64).unwrap_or(0),
                            hfov_deg: s.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
                        })
                        .collect()
                })
                .unwrap_or_default();
            let rejects: BTreeSet<String> = str_array(args, "reject_ids").into_iter().collect();
            Ok(build_cut_plan(&segs, &rejects))
        }
        "ovo_experience_add" => {
            let id = args
                .get("id")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: id".to_string()))?;
            crate::native::append_jsonl(&crate::native::user_overlay_path(&layout), args)
                .map_err(|e| (-32603, e))?;
            Ok(json!({"status": "ADDED", "id": id}))
        }
        "ovo_experience_retract" => {
            let id = args
                .get("id")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: id".to_string()))?;
            crate::native::append_jsonl(
                &crate::native::user_overlay_path(&layout),
                &json!({"op": "retract", "id": id}),
            )
            .map_err(|e| (-32603, e))?;
            Ok(json!({"status": "RETRACTED", "id": id}))
        }
        "ovo_resovo_propagate" => {
            let changed = args
                .get("changed_node")
                .and_then(Value::as_str)
                .ok_or((-32602, "missing required string parameter: changed_node".to_string()))?;
            let mut g = ResearchGraph::default();
            if let Some(nodes) = args.get("nodes").and_then(Value::as_array) {
                for n in nodes {
                    g.add_node(ClaimNode {
                        id: n.get("id").and_then(Value::as_str).unwrap_or("").into(),
                        status: n.get("status").and_then(Value::as_str).unwrap_or("VERIFIED").into(),
                        depends_on: str_array(n, "depends_on"),
                        signed_version: n.get("signed_version").and_then(Value::as_u64).map(|v| v as u32),
                        version: n.get("version").and_then(Value::as_u64).unwrap_or(1) as u32,
                    });
                }
            }
            Ok(g.propagate_change(changed))
        }
        "ovo_verify_delivery" => {
            let dir = args
                .get("delivery_dir")
                .and_then(Value::as_str)
                .ok_or((-32602, "missing required string parameter: delivery_dir".to_string()))?;
            let contracts_dir = crate::native::default_contracts_dir();
            let req_files = str_array(args, "required_files");
            let opts = GateOptions {
                required_files: req_files,
                contracts_dir,
                expected_task_id: args.get("task_id").and_then(Value::as_str).unwrap_or("").into(),
                expected_action_id: args.get("action_id").and_then(Value::as_str).unwrap_or("").into(),
                live_mode: true,
                now_iso: utc_now_iso8601(),
            };
            Ok(check_delivery(Path::new(dir), &opts))
        }
        "ovo_experience_hybrid_search" => {
            let query = args
                .get("query")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: query".to_string()))?;
            let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(6) as usize;
            let lib = crate::native::load_library(&layout, None).map_err(|e| (-32603, e))?;
            let base = lib.retrieve(query, limit);
            let excluded_ids: BTreeSet<String> = base
                .excluded_by_user_constraint
                .iter()
                .filter_map(|v| v.get("id").and_then(Value::as_str).map(str::to_string))
                .collect();
            let pos_q = if base.intent.positive_clauses.is_empty() {
                query.to_string()
            } else {
                base.intent.positive_clauses.join(" ")
            };
            let idx = ovo_engine::HybridIndex::build_from_library(&lib);
            let hits: Vec<Value> = idx
                .search_filtered(&pos_q, limit, &excluded_ids, None)
                .into_iter()
                .map(|h| h.to_json())
                .collect();
            Ok(json!({
                "mode": "hybrid_bm25_hashvec_rrf",
                "experimental": true,
                "doc_count": idx.doc_count(),
                "excluded_by_user_constraint": base.excluded_by_user_constraint,
                "hits": hits
            }))
        }
        "ovo_folovo_review_deck" => {
            let deck = args
                .get("deck")
                .ok_or((-32602, "missing required object parameter: deck".to_string()))?;
            Ok(ovo_folovo::review_deck(deck))
        }
        "ovo_vidovo_project" => {
            let pose = ovo_vidovo::CameraPose {
                yaw_deg: args.get("yaw_deg").and_then(Value::as_f64).unwrap_or(0.0),
                pitch_deg: args.get("pitch_deg").and_then(Value::as_f64).unwrap_or(0.0),
                roll_deg: args.get("roll_deg").and_then(Value::as_f64).unwrap_or(0.0),
                hfov_deg: args.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
            };
            let w = args.get("width").and_then(Value::as_u64).unwrap_or(1920) as usize;
            let h = args.get("height").and_then(Value::as_u64).unwrap_or(1080) as usize;
            Ok(ovo_vidovo::project_probe_report(w, h, pose))
        }
        "ovo_auth_verify_ed25519" => {
            let req_d = args.get("request").ok_or((-32602, "missing request".to_string()))?;
            let rcp_d = args.get("receipt").ok_or((-32602, "missing receipt".to_string()))?;
            let ts_d = args.get("trust_store").ok_or((-32602, "missing trust_store".to_string()))?;
            let now = args
                .get("now_iso")
                .and_then(Value::as_str)
                .map(str::to_string)
                .unwrap_or_else(utc_now_iso8601);
            let ts = ovo_engine::TrustStore::from_json(ts_d).map_err(|e| (-32602, e))?;
            let req = ovo_engine::AuthorizationRequest {
                action: req_d.get("action").and_then(Value::as_str).unwrap_or("").into(),
                target: req_d.get("target").and_then(Value::as_str).unwrap_or("").into(),
                amount_minor: req_d.get("amount_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
                currency: req_d.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
                expires_at: req_d.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
                payload_digest: req_d.get("payload_digest").and_then(Value::as_str).unwrap_or("").into(),
                nonce: req_d.get("nonce").and_then(Value::as_str).unwrap_or("").into(),
            };
            let rcp = ovo_engine::AuthorizationReceipt {
                receipt_id: rcp_d.get("receipt_id").and_then(Value::as_str).unwrap_or("").into(),
                intent_digest: rcp_d.get("intent_digest").and_then(Value::as_str).unwrap_or("").into(),
                issuer_role: rcp_d.get("issuer_role").and_then(Value::as_str).unwrap_or("").into(),
                issuer_verified: false,
                synthetic_test: rcp_d.get("synthetic_test").and_then(Value::as_bool).unwrap_or(false),
                self_signed: rcp_d.get("self_signed").and_then(Value::as_bool).unwrap_or(false),
                expires_at: rcp_d.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
                issuer_key_id: rcp_d.get("issuer_key_id").and_then(Value::as_str).unwrap_or("").into(),
                signature_hex: rcp_d.get("signature_hex").and_then(Value::as_str).unwrap_or("").into(),
            };
            let gate = crate::native::load_auth_gate(&layout);
            match gate.verify_write_with_trust_store(&req, &rcp, &ts, &now, true) {
                Ok(()) => Ok(json!({"status": "PASS", "verified_by": "ed25519_trust_store", "now_iso": now})),
                Err(reasons) => Ok(json!({"status": "FAIL", "reasons": reasons, "now_iso": now})),
            }
        }
        other => Err((-32601, format!("unknown tool: {other}"))),
    }
}

pub fn run_mcp_stdio() -> Result<u8, String> {
    let stdin = io::stdin();
    let mut stdout = io::stdout().lock();
    for line in stdin.lock().lines() {
        let line = line.map_err(|e| format!("stdin read: {e}"))?;
        if line.trim().is_empty() {
            continue;
        }
        let Ok(req) = serde_json::from_str::<Value>(&line) else {
            let err = json!({"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"parse error"}});
            writeln!(stdout, "{err}").map_err(|e| e.to_string())?;
            stdout.flush().map_err(|e| e.to_string())?;
            continue;
        };
        let id = req.get("id").cloned();
        let method = req.get("method").and_then(Value::as_str).unwrap_or("");
        let params = req.get("params").cloned().unwrap_or_else(|| json!({}));

        if id.is_none() || method.starts_with("notifications/") {
            continue;
        }
        let resp = match method {
            "initialize" => json!({
                "jsonrpc": "2.0",
                "id": id,
                "result": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "ovo-native", "version": VERSION}
                }
            }),
            "tools/list" => json!({
                "jsonrpc": "2.0",
                "id": id,
                "result": {"tools": tool_defs()}
            }),
            "tools/call" => {
                let name = params.get("name").and_then(Value::as_str).unwrap_or("");
                let args = params.get("arguments").cloned().unwrap_or_else(|| json!({}));
                match call_tool(name, &args) {
                    Ok(payload) => json!({
                        "jsonrpc": "2.0",
                        "id": id,
                        "result": {
                            "content": [{"type": "text", "text": serde_json::to_string(&payload).unwrap()}],
                            "structuredContent": payload
                        }
                    }),
                    Err((code, msg)) => json!({
                        "jsonrpc": "2.0",
                        "id": id,
                        "error": {"code": code, "message": msg}
                    }),
                }
            }
            _ => json!({
                "jsonrpc": "2.0",
                "id": id,
                "error": {"code": -32601, "message": format!("method not found: {method}")}
            }),
        };
        writeln!(stdout, "{resp}").map_err(|e| e.to_string())?;
        stdout.flush().map_err(|e| e.to_string())?;
    }
    Ok(0)
}
