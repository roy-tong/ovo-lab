//! Native pure-Rust MCP stdio server (`ovo mcp`) — zero Python, ~2ms startup.
use ovo_adovo::{diagnose_parallel, DiagnosticInput};
use ovo_askovo::decompose_question;
use ovo_engine::{check_delivery, GateOptions};
use ovo_folovo::{check_url_whitelist, route_multi_intent};
use ovo_growovo::search_experiences;
use ovo_resovo::{ClaimNode, ResearchGraph};
use ovo_verovo::{reconcile_charges, ChargeRow};
use ovo_verify_core::VERSION;
use ovo_vidovo::{build_cut_plan, CutSegment};
use serde_json::{json, Value};
use std::collections::BTreeSet;
use std::io::{self, BufRead, Write};
use std::path::Path;

fn tool_defs() -> Value {
    json!([
        {
            "name": "ovo_growovo_search",
            "description": "Negation-aware experience retrieval separating positive candidates, counterexamples, and excluded user constraints.",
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
            "name": "ovo_folovo_route",
            "description": "Multi-intent content routing extracting all requested deliverables and negated scopes.",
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
            "description": "Decompose composite research questions into parallel hypotheses and methods.",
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
            "description": "Exact integer minor-unit multi-currency charge reconciliation.",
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
            "description": "Run the pure-Rust independent delivery gate against a directory (881 schemas).",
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
        }
    ])
}

fn call_tool(name: &str, args: &Value) -> Result<Value, (i32, String)> {
    match name {
        "ovo_growovo_search" => {
            let query = args
                .get("query")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: query".to_string()))?;
            let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(6) as usize;
            let lib = crate::native::load_library(&crate::paths::OvoLayout::resolve(), None)
                .map_err(|e| (-32603, e))?;
            Ok(search_experiences(&lib, query, limit).to_json())
        }
        "ovo_folovo_route" => {
            let text = args
                .get("text")
                .and_then(Value::as_str)
                .ok_or((-32602, "missing required string parameter: text".to_string()))?;
            Ok(route_multi_intent(text))
        }
        "ovo_folovo_check_urls" => {
            let sources: Vec<String> = args
                .get("source_urls")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            let draft = args.get("draft_text").and_then(Value::as_str).unwrap_or("");
            let allowed: Vec<String> = args
                .get("allowed_domains")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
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
                        .map(|(idx, r)| ChargeRow {
                            id: r.get("id").and_then(Value::as_str).unwrap_or(&format!("r{idx}")).into(),
                            amount_minor: r.get("amount_minor").and_then(Value::as_i64).map(|v| v as i128),
                            currency: r.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
                            scale: r.get("scale").and_then(Value::as_u64).unwrap_or(2) as u8,
                            description: r.get("description").and_then(Value::as_str).unwrap_or("").into(),
                            provider_error: r.get("provider_error").and_then(Value::as_bool),
                            legitimate_retry: r.get("legitimate_retry").and_then(Value::as_bool),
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
            let rejects: BTreeSet<String> = args
                .get("reject_ids")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            Ok(build_cut_plan(&segs, &rejects))
        }
        "ovo_experience_add" => {
            let id = args.get("id").and_then(Value::as_str).filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: id".to_string()))?;
            let layout = crate::paths::OvoLayout::resolve();
            crate::native::append_jsonl(&crate::native::user_overlay_path(&layout), args)
                .map_err(|e| (-32603, e))?;
            Ok(json!({"status": "ADDED", "id": id}))
        }
        "ovo_experience_retract" => {
            let id = args.get("id").and_then(Value::as_str).filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: id".to_string()))?;
            let layout = crate::paths::OvoLayout::resolve();
            crate::native::append_jsonl(&crate::native::user_overlay_path(&layout), &json!({"op": "retract", "id": id}))
                .map_err(|e| (-32603, e))?;
            Ok(json!({"status": "RETRACTED", "id": id}))
        }
        "ovo_resovo_propagate" => {
            let changed = args.get("changed_node").and_then(Value::as_str)
                .ok_or((-32602, "missing required string parameter: changed_node".to_string()))?;
            let mut g = ResearchGraph::default();
            if let Some(nodes) = args.get("nodes").and_then(Value::as_array) {
                for n in nodes {
                    g.add_node(ClaimNode {
                        id: n.get("id").and_then(Value::as_str).unwrap_or("").into(),
                        status: n.get("status").and_then(Value::as_str).unwrap_or("VERIFIED").into(),
                        depends_on: n.get("depends_on").and_then(Value::as_array)
                            .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                            .unwrap_or_default(),
                        signed_version: n.get("signed_version").and_then(Value::as_u64).map(|v| v as u32),
                        version: n.get("version").and_then(Value::as_u64).unwrap_or(1) as u32,
                    });
                }
            }
            Ok(g.propagate_change(changed))
        }
        "ovo_verify_delivery" => {
            let dir = args.get("delivery_dir").and_then(Value::as_str)
                .ok_or((-32602, "missing required string parameter: delivery_dir".to_string()))?;
            let contracts_dir = crate::native::default_contracts_dir();
            let req_files = args.get("required_files").and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            let opts = GateOptions {
                required_files: req_files,
                contracts_dir,
                expected_task_id: args.get("task_id").and_then(Value::as_str).unwrap_or("").into(),
                expected_action_id: args.get("action_id").and_then(Value::as_str).unwrap_or("").into(),
                live_mode: true,
                now_iso: String::new(),
            };
            Ok(check_delivery(Path::new(dir), &opts))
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

        // Notifications require no response.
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
