//! Native pure-Rust MCP stdio server (`ovo mcp`) — zero Python, ~2ms startup.
//! Exposes the full AI-Native Host closed loop (`ovo_session_open/check/commit/observe/execute`),
//! universal strategy retrieval (`ovo_strategy_search`, plus compat alias `ovo_growovo_search`),
//! full catalog inspection (`ovo_experience_catalog`), Ed25519 trust verification, and the
//! 3+1 consolidated domain kernels (`Adovo`, `Verovo`, `Resovo`, `Vidovo`).
use ovo_adovo::{diagnose_parallel, DiagnosticInput};
use ovo_engine::{check_delivery, utc_now_iso8601, GateOptions};
use ovo_resovo::{check_url_whitelist, decompose_question, route_multi_intent, ClaimNode, ResearchGraph};
use ovo_verovo::{currency_scale, reconcile_charges, ChargeRow};
use ovo_verify_core::VERSION;
use ovo_vidovo::{build_cut_plan, CutSegment};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, BufRead, Write};
use std::path::Path;

fn proposal_schema() -> Value {
    json!({
        "type": "object",
        "required": ["fact_digest", "nodes"],
        "properties": {
            "producer_id": {"type": "string"},
            "fact_digest": {"type": "string"},
            "choices": {"type": "array", "items": {"type": "string"}, "description": "Catalog strategy IDs chosen by Host AI."},
            "novel_proposals": {"type": "array", "items": {"type": "string"}, "description": "Out-of-catalog novel strategies proposed by Host AI."},
            "tradeoffs": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["choices", "rationale"],
                    "properties": {
                        "choices": {"type": "array", "items": {"type": "string"}},
                        "rationale": {"type": "string"}
                    }
                }
            },
            "nodes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": false,
                    "properties": {
                        "id": {"type": "string"},
                        "action": {"type": "string"},
                        "subject": {"type": "string"},
                        "resource": {"type": "string", "description": "Resource name matching resource_capacities key."},
                        "units": {"type": "integer", "minimum": 0, "description": "Capacity units consumed by this node."},
                        "time_window": {"type": "string", "description": "e.g. 'daily' or '09:00-11:00' or '2026-12-26 09:00-11:00'."},
                        "strategy_ids": {"type": "array", "items": {"type": "string"}},
                        "strategy_id": {"type": "string"},
                        "depends_on": {"type": "array", "items": {"type": "string"}},
                        "scope": {"type": "object", "additionalProperties": {"type": "string"}, "description": "Dynamic context scope bindings, e.g. {\"region\":\"shanghai\",\"segment\":\"enterprise\"}."},
                        "rationale": {"type": "string"},
                        "observe": {"type": "string"},
                        "stop_if": {"type": "string"},
                        "tool": {"type": "string", "description": "Exact registered executable tool ID from TOOL_REGISTRY (e.g. 'resovo.export_html', 'adovo.run_audit', 'verovo.run_close', 'vidovo.export_nle')."},
                        "execution_kind": {"type": "string", "enum": ["rust_tool", "host_step", "human_step", "unsupported"], "description": "Explicit node execution classification. Only 'rust_tool' bound to TOOL_REGISTRY can return PASS directly; 'host_step'/'human_step' return PENDING_* and block downstream nodes until verified."},
                        "inputs": {"type": "object", "description": "Optional node-bound input payload merged with runtime node_inputs[node.id]."},
                        "expected_outputs": {"type": "array", "items": {"type": "string"}, "description": "Optional list of disk deliverable paths that must be causally produced by this node and exist non-empty after execution."},
                        "acceptance_criteria": {
                            "type": "object",
                            "description": "Deterministic verification contract for host_step/human_step completions (required_files, min_bytes, must_contain, must_not_contain, required_json_keys).",
                            "properties": {
                                "required_files": {"type": "array", "items": {"type": "string"}},
                                "min_bytes": {"type": "integer", "minimum": 1},
                                "must_contain": {"type": "array", "items": {"type": "string"}},
                                "must_not_contain": {"type": "array", "items": {"type": "string"}},
                                "required_json_keys": {"type": "array", "items": {"type": "string"}}
                            }
                        }
                    }
                }
            },
            "mode": {"type": "string", "enum": ["patch", "replace"], "description": "Use 'patch' to incrementally revise invalidated/selected nodes while preserving unaffected committed nodes; defaults to 'patch' whenever invalidated_nodes is non-empty."},
            "remove_nodes": {"type": "array", "items": {"type": "string"}},
            "base_plan_version": {"type": "integer", "minimum": 0, "description": "Optional optimistic-concurrency guard matching the session's current plan_version."},
            "alternative": {"type": "string"},
            "revisit_when": {"type": "string"}
        }
    })
}

fn search_input_schema() -> Value {
    json!({
        "type": "object",
        "required": ["query"],
        "properties": {
            "query": {"type": "string"},
            "expanded_queries": {"type": "array", "items": {"type": "string"}, "description": "3-6 host-generated symptom/mechanism reformulations in Chinese/English."},
            "exclusions": {"type": "array", "items": {"type": "string"}, "description": "Explicit strategy IDs or tactics forbidden by the user. Merged with user query prohibitions by default."},
            "exclusion_mode": {"type": "string", "enum": ["merge", "override"], "description": "'merge' (default) preserves explicit user prohibitions in query AND adds `exclusions`; 'override' replaces inferred prohibitions with exact `exclusions`."},
            "product": {"type": "string", "description": "Canonical 3+1 domain filter: 'adovo' | 'verovo' | 'resovo' | 'vidovo' (legacy aliases 'growovo'|'askovo'|'folovo' also accepted)."},
            "facts": {"type": "object", "description": "Optional dynamic context facts (region, audience, stage, store, etc.) used to prefer matching strategy prerequisites."},
            "structured_intent": {
                "type": "object",
                "description": "Pure AI-Native structured intent bypassing all surface-text keyword heuristics.",
                "properties": {
                    "goals": {"type": "array", "items": {"type": "string"}},
                    "symptoms": {"type": "array", "items": {"type": "string"}},
                    "hard_exclusions": {"type": "array", "items": {"type": "string"}}
                }
            },
            "limit": {"type": "integer", "minimum": 1, "maximum": 50}
        }
    })
}

fn tool_defs() -> Value {
    let prop_schema = proposal_schema();
    let search_schema = search_input_schema();
    json!([
        {
            "name": "ovo_strategy_search",
            "description": "Primary AI-Native strategy retrieval across all 4 OVO domains (`adovo`, `verovo`, `resovo`, `vidovo`). Host AI MUST first understand the user's real goal/symptoms and pass 3-6 semantic `expanded_queries` plus authoritative `exclusions` (or `structured_intent`).",
            "inputSchema": search_schema.clone()
        },
        {
            "name": "ovo_growovo_search",
            "description": "[Backward-compatible alias of ovo_strategy_search] AI-Native strategy retrieval across OVO domains (`adovo`, `verovo`, `resovo`, `vidovo`).",
            "inputSchema": search_schema
        },
        {
            "name": "ovo_experience_catalog",
            "description": "Return the full active experience catalog (including principle, failure_modes, counterexamples, observable_metric, stop_condition) or fetch specific `card_ids` in full detail so the Host AI can inspect strategies without truncation.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "product": {"type": "string"},
                    "card_ids": {"type": "array", "items": {"type": "string"}, "description": "Optional specific strategy IDs to inspect in full detail."}
                }
            }
        },
        {
            "name": "ovo_experience_manage",
            "description": "Manage runtime experiences, inspect executable tools, and record closed-loop strategy outcomes: op='add' (structured card), 'ingest' (free-form note -> structured card), 'retract' (disable card ID), 'list_executable_tools' (return exact TOOL_REGISTRY IDs), 'record_outcome' (bind strategy execution to observed business result), or 'outcome_stats' (query closed-loop effectiveness).",
            "inputSchema": {
                "type": "object",
                "required": ["op"],
                "properties": {
                    "op": {"type": "string", "enum": ["add", "ingest", "retract", "list_executable_tools", "record_outcome", "outcome_stats"]},
                    "id": {"type": "string"},
                    "session_id": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["accepted", "rejected_inapplicable", "failed_execution", "metric_improved", "rolled_back"]},
                    "observed_metric": {"type": "string"},
                    "notes": {"type": "string"},
                    "product": {"type": "string"},
                    "title": {"type": "string"},
                    "principle": {"type": "string"},
                    "symptoms": {"type": "array", "items": {"type": "string"}},
                    "raw_note": {"type": "string"},
                    "source_ref": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_session_open",
            "description": "Step 1 of the AI-Native decision loop: open a persisted session with current facts, resource capacities, explicit prohibitions, and host-generated `expanded_queries` + `exclusions`.",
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
                    "exclusions": {"type": "array", "items": {"type": "string"}},
                    "scoped_exclusions": {
                        "type": "array",
                        "description": "Optional scope-bound strategy/action prohibitions, e.g. [{\"scope\":{\"region\":\"shanghai\"},\"strategy_id\":\"growovo:invite-scarcity\"}].",
                        "items": {
                            "type": "object",
                            "required": ["scope", "strategy_id"],
                            "properties": {
                                "scope": {"type": "object", "additionalProperties": {"type": "string"}},
                                "strategy_id": {"type": "string"}
                            }
                        }
                    },
                    "exclusion_mode": {"type": "string", "enum": ["merge", "override"]},
                    "reset": {"type": "boolean", "description": "Default false (resumes existing session_id preserving committed plan, capacities, and bans); set true to overwrite with a fresh session."}
                }
            }
        },
        {
            "name": "ovo_session_check",
            "description": "Step 2 of the AI-Native decision loop: validate a Host-AI plan proposal against hard constraints without mutating committed nodes. Unknown node fields are rejected fail-closed so capacity constraints are never silently ignored.",
            "inputSchema": {
                "type": "object",
                "required": ["session_id", "proposal"],
                "properties": {
                    "session_id": {"type": "string"},
                    "proposal": prop_schema.clone()
                }
            }
        },
        {
            "name": "ovo_session_commit",
            "description": "Step 3 of the AI-Native decision loop: check and commit a validated Host-AI plan proposal (same nested proposal schema as ovo_session_check). Each committed node binds `strategy_ids` (inheriting `choices` if omitted) and `depends_on` so future revocations propagate automatically.",
            "inputSchema": {
                "type": "object",
                "required": ["session_id", "proposal"],
                "properties": {
                    "session_id": {"type": "string"},
                    "proposal": prop_schema
                }
            }
        },
        {
            "name": "ovo_session_observe",
            "description": "Step 4 of the AI-Native decision loop: record updated facts, capacities, scoped pauses (`pause_scopes` / `resume_scopes`), or strategy/action prohibitions (`add_forbidden_actions` / `add_excluded_strategies`). Automatically invalidates violated/paused nodes AND their transitive `depends_on` descendants while preserving unaffected scopes and persisting manual invalidations across unrelated fact updates.",
            "inputSchema": {
                "type": "object",
                "required": ["session_id", "facts"],
                "properties": {
                    "session_id": {"type": "string"},
                    "facts": {"type": "object"},
                    "resource_capacities": {"type": "object"},
                    "add_forbidden_actions": {"type": "array", "items": {"type": "string"}},
                    "add_excluded_strategies": {"type": "array", "items": {"type": "string"}},
                    "remove_forbidden_actions": {"type": "array", "items": {"type": "string"}},
                    "remove_excluded_strategies": {"type": "array", "items": {"type": "string"}},
                    "add_scoped_exclusions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["scope", "strategy_id"],
                            "properties": {
                                "scope": {"type": "object", "additionalProperties": {"type": "string"}},
                                "strategy_id": {"type": "string"}
                            }
                        }
                    },
                    "pause_scopes": {"type": "array", "items": {"type": "object", "additionalProperties": {"type": "string"}}, "description": "Scopes to pause without disabling the strategy globally, e.g. [{\"region\":\"shanghai\"}]."},
                    "resume_scopes": {"type": "array", "items": {"type": "object", "additionalProperties": {"type": "string"}}},
                    "invalidated_nodes": {"type": "array", "items": {"type": "string"}},
                    "clear_invalidated_nodes": {"type": "array", "items": {"type": "string"}},
                    "note": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_session_execute",
            "description": "Step 5 of the AI-Native decision loop: execute a committed session's ActionNode DAG through the strict typed TOOL_REGISTRY (zero keyword guessing, zero fake-PASS fallbacks) with live pre-execution policy/retraction verification, atomic cross-process idempotency locking, Ed25519 write authorization, disk deliverable SHA-256 verification, and automatic closed-loop failure/stop_if feedback into ovo_session_observe. Pass list_tools=true to inspect all registered executable tools.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "session_id": {"type": "string"},
                    "list_tools": {"type": "boolean", "description": "When true, returns the authoritative TOOL_REGISTRY without executing a session."},
                    "product": {"type": "string", "description": "Optional domain filter when list_tools=true."},
                    "node_inputs": {"type": "object", "description": "Optional per-node input JSON payloads keyed by node.id."},
                    "step_completions": {"type": "object", "description": "Optional Host/Human task completion receipts keyed by node.id ({completed_by, summary, produced_files, structured_output}). Rust independently verifies disk files & acceptance_criteria before marking the step Committed and auto-resuming downstream DAG nodes."},
                    "auth_bundles": {"type": "object", "description": "Required Ed25519 {request, receipt} bundles keyed by node.id for any external/write-class action."},
                    "observed_metrics": {"type": "object", "description": "Optional post-execution telemetry triggers evaluated against node.stop_if."}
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
            "description": "Add a structured user experience card at runtime (persisted JSONL + SQLite, zero recompile).",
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
            "name": "ovo_experience_ingest",
            "description": "Zero-friction natural-language experience ingestion: pass a raw postmortem note, lesson, or conversational correction without remembering IDs or filling keyword tables. Preserves raw text, extracts multi-aspect neural vectors, and marks inferred structure advisory.",
            "inputSchema": {
                "type": "object",
                "required": ["raw_note"],
                "properties": {
                    "raw_note": {"type": "string"},
                    "product": {"type": "string"},
                    "source_ref": {"type": "string"}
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
        },
        {
            "name": "ovo_askovo_study_op",
            "description": "Persisted Askovo study workspace operations: init, add_signal, add_evidence (orthogonal E5 commercial qualification), save_chain (04-findings/product-reasoning.json), deliver_formal (blocks with evidence-gap.md when E1+ == 0), status, export_proof.",
            "inputSchema": {
                "type": "object",
                "required": ["op", "study_dir"],
                "properties": {
                    "op": {"type": "string", "enum": ["init", "add_signal", "add_evidence", "save_chain", "deliver_formal", "status", "export_proof"]},
                    "study_dir": {"type": "string"},
                    "study_id": {"type": "string"},
                    "question": {"type": "string"},
                    "mode": {"type": "string"},
                    "id": {"type": "string"},
                    "source_family": {"type": "string"},
                    "corpus_role": {"type": "string"},
                    "text": {"type": "string"},
                    "evidence_level": {"type": "string"},
                    "behavior_kind": {"type": "string"},
                    "measurement_integrity": {"type": "string"},
                    "quote": {"type": "string"},
                    "nodes": {"type": "array", "items": {"type": "object"}},
                    "kind": {"type": "string"},
                    "out_dir": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_folovo_project_op",
            "description": "Persisted Folovo editorial project state machine: start, add_evidence, mutate_context (folovo.host-context/2 patch|replace|remove with automatic stale-approval invalidation), approve (content-SHA256 bound), status, polish_parity, export_proof.",
            "inputSchema": {
                "type": "object",
                "required": ["op"],
                "properties": {
                    "op": {"type": "string", "enum": ["start", "add_evidence", "mutate_context", "approve", "status", "polish_parity", "export_proof"]},
                    "project_dir": {"type": "string"},
                    "project_id": {"type": "string"},
                    "intent": {"type": "string"},
                    "title": {"type": "string"},
                    "source_draft": {"type": "string"},
                    "polished_draft": {"type": "string"},
                    "id": {"type": "string"},
                    "url": {"type": "string"},
                    "origin_cluster": {"type": "string"},
                    "is_official": {"type": "boolean"},
                    "summary": {"type": "string"},
                    "context_op": {"type": "string", "enum": ["patch", "replace", "remove"]},
                    "section": {"type": "string"},
                    "content": {"type": "string"},
                    "reviewer": {"type": "string"},
                    "out_dir": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_growovo_policy_op",
            "description": "Growovo account-quota policy (separating publish vs collect, unknown stays UNKNOWN_UNSET), >=5-wave/>=100-action cycle_feasibility gate, cycle_postmortem, and 2-pass DNC winback.",
            "inputSchema": {
                "type": "object",
                "required": ["op"],
                "properties": {
                    "op": {"type": "string", "enum": ["quota_check", "cycle_feasibility", "cycle_postmortem", "winback", "export_proof"]},
                    "policy": {"type": "object"},
                    "platform": {"type": "string"},
                    "account": {"type": "string"},
                    "action": {"type": "string"},
                    "used_today": {"type": "integer"},
                    "requested": {"type": "integer"},
                    "cycle": {"type": "object"},
                    "contacts": {"type": "array", "items": {"type": "object"}},
                    "suppressed": {"type": "array", "items": {"type": "string"}},
                    "task_id": {"type": "string"},
                    "out_dir": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_verovo_cpao",
            "description": "Full-cost CPAO (Cost Per Accepted Outcome) & >=70% software-delivery gross margin verifier connecting adovo.media-spend/1 + ovo.execution-usage/1 to verified result receipts in exact integer minor units.",
            "inputSchema": {
                "type": "object",
                "required": ["media_spend", "execution_usage", "outcomes"],
                "properties": {
                    "media_spend": {"type": "object"},
                    "execution_usage": {"type": "object"},
                    "outcomes": {"type": "object"},
                    "export_proof_dir": {"type": "string"},
                    "task_id": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_verovo_verify_proof",
            "description": "Unified external Proof Bundle (`ovo.proof/1`) & delivery directory verification entrypoint hosted by Verovo.",
            "inputSchema": {
                "type": "object",
                "required": ["path"],
                "properties": {
                    "path": {"type": "string", "description": "Path to proof bundle directory or proof.json."},
                    "mode": {"type": "string", "enum": ["proof", "delivery"], "description": "'proof' (default) verifies ovo.proof/1 digests; 'delivery' runs full 881-schema directory gate."},
                    "required_files": {"type": "array", "items": {"type": "string"}},
                    "task_id": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_verovo_route_bench",
            "description": "Verovo zero-pay-to-play tool/model route benchmark (`route_bench`) and fraud-decoupled AI content value audit (`content_audit`).",
            "inputSchema": {
                "type": "object",
                "required": ["op"],
                "properties": {
                    "op": {"type": "string", "enum": ["route_bench", "content_audit"]},
                    "routes": {"type": "array", "items": {"type": "object"}},
                    "events": {"type": "array", "items": {"type": "object"}},
                    "currency": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_resovo_workspace_op",
            "description": "Unified Resovo workspace (Research Kernel + 7-node buyer study + editorial/Deck compiler): init, upsert_claim, episode_budget, save_checkpoint, release_gate, study_init, add_signal, add_evidence, save_chain, deliver_formal, study_status, editorial_start, editorial_approve, polish_parity, review_deck, export_proof.",
            "inputSchema": {
                "type": "object",
                "required": ["op"],
                "properties": {
                    "op": {"type": "string", "enum": ["init", "upsert_claim", "episode_budget", "save_checkpoint", "release_gate", "study_init", "add_signal", "add_evidence", "save_chain", "deliver_formal", "study_status", "editorial_start", "editorial_approve", "polish_parity", "review_deck", "export_proof"]},
                    "workspace_dir": {"type": "string"},
                    "project_id": {"type": "string"},
                    "title": {"type": "string"},
                    "claim_id": {"type": "string"},
                    "kind": {"type": "string"},
                    "statement": {"type": "string"},
                    "depends_on": {"type": "array", "items": {"type": "string"}},
                    "sign_current": {"type": "boolean"},
                    "episode_id": {"type": "string"},
                    "max_tokens": {"type": "integer"},
                    "max_ms": {"type": "integer"},
                    "used_tokens": {"type": "integer"},
                    "used_ms": {"type": "integer"},
                    "tag": {"type": "string"},
                    "target_level": {"type": "string"},
                    "evidence": {"type": "object"},
                    "deck": {"type": "object"},
                    "source_draft": {"type": "string"},
                    "polished_draft": {"type": "string"},
                    "reviewer": {"type": "string"},
                    "out_dir": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_adovo_ops",
            "description": "Unified Adovo omnichannel growth operations (Paid PACE + Organic GTM + Marketing Copy): run_audit, project_angles, pdp_gate, check_dna, geo_holdout, fx_consolidate, rebalance, quota_check, cycle_feasibility, cycle_postmortem, winback, adapt_copy, landing_compliance, retainer_plan, export_proof.",
            "inputSchema": {
                "type": "object",
                "required": ["op", "payload"],
                "properties": {
                    "op": {"type": "string", "enum": ["run_audit", "project_angles", "pdp_gate", "check_dna", "geo_holdout", "fx_consolidate", "rebalance", "quota_check", "cycle_feasibility", "cycle_postmortem", "winback", "adapt_copy", "landing_compliance", "retainer_plan", "export_proof"]},
                    "payload": {"type": "object"},
                    "trust_store": {"type": "object"},
                    "out_dir": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_vidovo_media_op",
            "description": "Vidovo native Apple AVFoundation/VideoToolbox hardware MP4 & NLE operations: probe_mp4, render_mp4, render_segmented (SHA-256 checkpoint resume), export_nle (fcpxml|premiere|capcut), verify_nle, export_proof.",
            "inputSchema": {
                "type": "object",
                "required": ["op"],
                "properties": {
                    "op": {"type": "string", "enum": ["probe_mp4", "render_mp4", "render_segmented", "export_nle", "verify_nle", "export_proof"]},
                    "input_path": {"type": "string"},
                    "out_path": {"type": "string"},
                    "out_dir": {"type": "string"},
                    "width": {"type": "integer"},
                    "height": {"type": "integer"},
                    "keyframes": {"type": "array", "items": {"type": "object"}},
                    "segments": {"type": "array", "items": {"type": "object"}},
                    "reject_ids": {"type": "array", "items": {"type": "string"}},
                    "format": {"type": "string"},
                    "project_name": {"type": "string"},
                    "resume": {"type": "boolean"},
                    "task_id": {"type": "string"}
                }
            }
        },
        {
            "name": "ovo_vidovo_probe_mp4",
            "description": "Probe MP4 resolution, frame rate, frame count, and audio-video duration drift via native AVFoundation.",
            "inputSchema": {
                "type": "object",
                "required": ["input_path"],
                "properties": {"input_path": {"type": "string"}}
            }
        },
        {
            "name": "ovo_vidovo_render_mp4",
            "description": "Hardware-decode 360 equirectangular MP4, reproject via Accelerate SIMD SO(3) SLERP trajectory, and VideoToolbox H.264 encode rectilinear MP4.",
            "inputSchema": {
                "type": "object",
                "required": ["input_path", "out_path"],
                "properties": {
                    "input_path": {"type": "string"},
                    "out_path": {"type": "string"},
                    "width": {"type": "integer"},
                    "height": {"type": "integer"},
                    "keyframes": {"type": "array", "items": {"type": "object"}}
                }
            }
        },
        {
            "name": "ovo_vidovo_export_nle",
            "description": "Export reject-filtered timeline to FCPXML 1.10 (Final Cut / DaVinci Resolve), Adobe Premiere XMEML, or CapCut draft_content.json with automatic readback verification.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "format": {"type": "string", "enum": ["fcpxml", "premiere", "capcut"]},
                    "project_name": {"type": "string"},
                    "input_path": {"type": "string"},
                    "out_path": {"type": "string"},
                    "segments": {"type": "array", "items": {"type": "object"}},
                    "reject_ids": {"type": "array", "items": {"type": "string"}}
                }
            }
        },
        {
            "name": "ovo_vidovo_verify_nle",
            "description": "Independently read back an exported FCPXML, Premiere XMEML, or CapCut project file and verify zero rejected clips leaked and all HFOV bounds hold.",
            "inputSchema": {
                "type": "object",
                "required": ["input_path"],
                "properties": {
                    "input_path": {"type": "string"},
                    "reject_ids": {"type": "array", "items": {"type": "string"}}
                }
            }
        }
    ])
}

fn tool_belongs_to_product(tool_name: &str, product: &str, full_profile: bool) -> bool {
    let canonical = crate::paths::canonical_product_id(product)
        .map(str::to_string)
        .unwrap_or_else(|| product.trim().to_ascii_lowercase());

    // Compact default `task` profile (<= 12 tools per product per the 3+1 consolidation spec):
    // 8 shared AI-Native decision loop tools + 2..4 canonical domain tools.
    // All legacy/extra tool names remain 100% callable via `tools/call` and visible in `--profile full`.
    if !full_profile {
        if matches!(
            tool_name,
            "ovo_strategy_search"
                | "ovo_experience_catalog"
                | "ovo_experience_manage"
                | "ovo_session_open"
                | "ovo_session_check"
                | "ovo_session_commit"
                | "ovo_session_observe"
                | "ovo_session_execute"
        ) {
            return true;
        }
        return match canonical.as_str() {
            "adovo" => matches!(
                tool_name,
                "ovo_adovo_ops" | "ovo_adovo_diagnose" | "ovo_verify_delivery"
            ),
            "verovo" => matches!(
                tool_name,
                "ovo_verovo_reconcile"
                    | "ovo_verovo_cpao"
                    | "ovo_verovo_verify_proof"
                    | "ovo_verovo_route_bench"
            ),
            "resovo" => matches!(
                tool_name,
                "ovo_resovo_workspace_op"
                    | "ovo_askovo_decompose"
                    | "ovo_folovo_route"
                    | "ovo_folovo_check_urls"
            ),
            "vidovo" => matches!(tool_name, "ovo_vidovo_plan_cut" | "ovo_vidovo_media_op"),
            other => tool_name.starts_with(&format!("ovo_{other}_")),
        };
    }

    if matches!(
        tool_name,
        "ovo_strategy_search"
            | "ovo_growovo_search"
            | "ovo_experience_catalog"
            | "ovo_experience_manage"
            | "ovo_experience_add"
            | "ovo_experience_ingest"
            | "ovo_experience_retract"
            | "ovo_experience_hybrid_search"
            | "ovo_session_open"
            | "ovo_session_check"
            | "ovo_session_commit"
            | "ovo_session_observe"
            | "ovo_session_execute"
            | "ovo_verify_delivery"
            | "ovo_auth_verify_ed25519"
    ) {
        return true;
    }
    match canonical.as_str() {
        "adovo" => tool_name.starts_with("ovo_adovo_") || tool_name.starts_with("ovo_growovo_"),
        "resovo" => {
            tool_name.starts_with("ovo_resovo_")
                || tool_name.starts_with("ovo_askovo_")
                || tool_name.starts_with("ovo_folovo_")
        }
        "verovo" => tool_name.starts_with("ovo_verovo_"),
        "vidovo" => tool_name.starts_with("ovo_vidovo_"),
        other => tool_name.starts_with(&format!("ovo_{other}_")),
    }
}

fn tool_defs_for_product(product: Option<&str>, full_profile: bool) -> Value {
    let all = tool_defs();
    let Some(prod) = product.filter(|s| !s.trim().is_empty()) else {
        return all;
    };
    let filtered: Vec<Value> = all
        .as_array()
        .cloned()
        .unwrap_or_default()
        .into_iter()
        .filter(|t| {
            t.get("name")
                .and_then(Value::as_str)
                .map_or(false, |n| tool_belongs_to_product(n, prod, full_profile))
        })
        .collect();
    Value::Array(filtered)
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

fn scope_list(args: &Value, key: &str) -> Vec<BTreeMap<String, String>> {
    args.get(key)
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(Value::as_object)
                .map(|m| {
                    m.iter()
                        .filter_map(|(k, v)| {
                            v.as_str().map(|s| {
                                (k.trim().to_ascii_lowercase(), s.trim().to_ascii_lowercase())
                            })
                        })
                        .filter(|(k, v)| !k.is_empty() && !v.is_empty())
                        .collect::<BTreeMap<String, String>>()
                })
                .filter(|m| !m.is_empty())
                .collect()
        })
        .unwrap_or_default()
}

fn scoped_exclusion_list(args: &Value, key: &str) -> Vec<(BTreeMap<String, String>, String)> {
    args.get(key)
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|item| {
                    let sc_obj = item.get("scope").and_then(Value::as_object)?;
                    let sc: BTreeMap<String, String> = sc_obj
                        .iter()
                        .filter_map(|(k, v)| {
                            v.as_str().map(|s| {
                                (k.trim().to_ascii_lowercase(), s.trim().to_ascii_lowercase())
                            })
                        })
                        .filter(|(k, v)| !k.is_empty() && !v.is_empty())
                        .collect();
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
        .unwrap_or_default()
}

fn validate_proposal_node_fields(proposal: &Value) -> Result<(), (i32, String)> {
    const ALLOWED_NODE_KEYS: &[&str] = &[
        "id",
        "action",
        "subject",
        "resource",
        "time_window",
        "units",
        "strategy_ids",
        "strategy_id",
        "depends_on",
        "scope",
        "rationale",
        "observe",
        "stop_if",
        "tool",
        "execution_kind",
        "inputs",
        "expected_outputs",
        "acceptance_criteria",
    ];
    if let Some(nodes) = proposal.get("nodes").and_then(Value::as_array) {
        for (i, n) in nodes.iter().enumerate() {
            let Some(obj) = n.as_object() else {
                return Err((-32602, format!("proposal.nodes[{i}] must be a JSON object")));
            };
            for (k, v) in obj {
                if !ALLOWED_NODE_KEYS.contains(&k.as_str()) {
                    return Err((
                        -32602,
                        format!(
                            "unknown field '{k}' on proposal.nodes[{i}]; allowed fields are {:?} (use 'resource' + 'units' for capacity constraints)",
                            ALLOWED_NODE_KEYS
                        ),
                    ));
                }
                if k == "units" && v.as_u64().is_none() {
                    return Err((
                        -32602,
                        format!(
                            "proposal.nodes[{i}].units must be a non-negative integer, got {v}"
                        ),
                    ));
                }
                if k == "scope" {
                    let Some(sm) = v.as_object() else {
                        return Err((-32602, format!("proposal.nodes[{i}].scope must be a string map object")));
                    };
                    if !sm.values().all(Value::is_string) {
                        return Err((-32602, format!("proposal.nodes[{i}].scope values must all be strings")));
                    }
                }
                if k == "tool" && !v.is_string() {
                    return Err((-32602, format!("proposal.nodes[{i}].tool must be a string")));
                }
                if k == "execution_kind" {
                    let valid = v.as_str().map_or(false, |s| {
                        matches!(
                            s.trim().to_ascii_lowercase().as_str(),
                            "rust_tool" | "host_step" | "human_step" | "unsupported"
                        )
                    });
                    if !valid {
                        return Err((
                            -32602,
                            format!("proposal.nodes[{i}].execution_kind must be one of rust_tool|host_step|human_step|unsupported, got {v}"),
                        ));
                    }
                }
                if k == "inputs" && !v.is_object() {
                    return Err((-32602, format!("proposal.nodes[{i}].inputs must be a JSON object")));
                }
                if k == "expected_outputs" {
                    let ok = v.as_array().map_or(false, |a| a.iter().all(Value::is_string));
                    if !ok {
                        return Err((-32602, format!("proposal.nodes[{i}].expected_outputs must be an array of strings")));
                    }
                }
                if k == "acceptance_criteria" && !v.is_object() {
                    return Err((-32602, format!("proposal.nodes[{i}].acceptance_criteria must be a JSON object")));
                }
            }
        }
    }
    Ok(())
}

fn call_tool(name: &str, args: &Value) -> Result<Value, (i32, String)> {
    let layout = crate::paths::OvoLayout::resolve();
    match name {
        "ovo_strategy_search" | "ovo_growovo_search" => {
            let query = args
                .get("query")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: query".to_string()))?;
            let limit = args.get("limit").and_then(Value::as_u64).unwrap_or(6) as usize;
            let expanded = str_array(args, "expanded_queries");
            let exclusions = str_array(args, "exclusions");
            // Default `merge` mode NEVER drops explicit user prohibitions from `query` just because
            // Host passed partial or empty `exclusions`; only explicit `exclusion_mode: "override"`
            // replaces inferred prohibitions.
            let host_override = args
                .get("exclusion_mode")
                .and_then(Value::as_str)
                .map_or(false, |m| m.eq_ignore_ascii_case("override"));
            let product = args.get("product").and_then(Value::as_str);
            let facts = args.get("facts");
            let lib = crate::native::load_library(&layout, None).map_err(|e| (-32603, e))?;
            if let Some(si) = args.get("structured_intent").and_then(Value::as_object) {
                let mut goals = str_array(&Value::Object(si.clone()), "goals");
                if goals.is_empty() {
                    goals.push(query.to_string());
                }
                let mut symptoms = str_array(&Value::Object(si.clone()), "symptoms");
                symptoms.extend(expanded);
                let mut hard_exclusions = str_array(&Value::Object(si.clone()), "hard_exclusions");
                for e in exclusions {
                    if !hard_exclusions.contains(&e) {
                        hard_exclusions.push(e);
                    }
                }
                let sq = ovo_engine::StructuredQuery {
                    goals,
                    symptoms,
                    context_facts: facts.cloned().unwrap_or(Value::Null),
                    hard_exclusions,
                };
                return Ok(lib.retrieve_structured(&sq, product, limit).to_json());
            }
            Ok(lib
                .retrieve_with_authoritative_context_and_facts(
                    query,
                    &expanded,
                    &exclusions,
                    host_override,
                    product,
                    facts,
                    limit,
                )
                .to_json())
        }
        "ovo_experience_catalog" => {
            let product = args.get("product").and_then(Value::as_str);
            let card_ids = str_array(args, "card_ids");
            let lib = crate::native::load_library(&layout, None).map_err(|e| (-32603, e))?;
            if !card_ids.is_empty() {
                let mut found = Vec::new();
                let mut missing = Vec::new();
                for cid in &card_ids {
                    if let Some(c) = lib.get(cid) {
                        if !c.retracted {
                            found.push(c.to_compact_json());
                        } else {
                            missing.push(cid.clone());
                        }
                    } else {
                        missing.push(cid.clone());
                    }
                }
                Ok(json!({"count": found.len(), "cards": found, "missing_ids": missing}))
            } else {
                let cards = lib.list_catalog_summary(product);
                Ok(json!({"count": cards.len(), "product_filter": product, "cards": cards}))
            }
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
            let facts = args.get("facts");
            let caps = caps_map(args, "resource_capacities");
            let forbid: BTreeSet<String> = str_array(args, "forbidden_actions").into_iter().collect();
            let scoped_excl = scoped_exclusion_list(args, "scoped_exclusions");
            let exclusions = str_array(args, "exclusions");
            let excl_override = args
                .get("exclusion_mode")
                .and_then(Value::as_str)
                .map_or(false, |m| m.eq_ignore_ascii_case("override"));
            let reset = args.get("reset").and_then(Value::as_bool).unwrap_or(false);
            crate::native::session_open_impl(
                &layout,
                sid,
                query,
                &expanded,
                facts,
                caps,
                forbid,
                scoped_excl,
                &exclusions,
                excl_override,
                reset,
                None,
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
            validate_proposal_node_fields(proposal)?;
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
            validate_proposal_node_fields(proposal)?;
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
            let mut add_forbid: BTreeSet<String> = str_array(args, "add_forbidden_actions").into_iter().collect();
            for s in str_array(args, "add_excluded_strategies") {
                add_forbid.insert(s);
            }
            let mut rem_forbid: BTreeSet<String> = str_array(args, "remove_forbidden_actions").into_iter().collect();
            for s in str_array(args, "remove_excluded_strategies") {
                rem_forbid.insert(s);
            }
            let scoped_excl = scoped_exclusion_list(args, "add_scoped_exclusions");
            let manual_inv = str_array(args, "invalidated_nodes");
            let clear_inv = str_array(args, "clear_invalidated_nodes");
            let pause_sc = scope_list(args, "pause_scopes");
            let resume_sc = scope_list(args, "resume_scopes");
            let note = args.get("note").and_then(Value::as_str).unwrap_or("");
            let lineage = crate::native::session_observe_impl(
                &layout,
                sid,
                facts,
                caps,
                add_forbid,
                rem_forbid,
                scoped_excl,
                manual_inv,
                pause_sc,
                resume_sc,
                clear_inv,
                note,
            )
            .map_err(|e| (-32603, e))?;
            Ok(json!({"ok": true, "session": lineage}))
        }
        "ovo_session_execute" => {
            if args.get("list_tools").and_then(Value::as_bool) == Some(true) {
                let prod = args.get("product").and_then(Value::as_str);
                return Ok(crate::executor::list_executable_tools(prod));
            }
            let sid = args
                .get("session_id")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: session_id".to_string()))?;
            let node_inputs = args.get("node_inputs").cloned().unwrap_or_else(|| json!({}));
            let step_completions = args.get("step_completions").cloned().unwrap_or_else(|| json!({}));
            let auth_bundles = args.get("auth_bundles").cloned().unwrap_or_else(|| json!({}));
            let observed_metrics = args.get("observed_metrics").cloned().unwrap_or_else(|| json!({}));
            crate::executor::execute_committed_session(
                &layout,
                sid,
                &node_inputs,
                &step_completions,
                &auth_bundles,
                &observed_metrics,
            )
            .map_err(|e| (-32603, e))
        }
        "ovo_experience_manage" => {
            let op = args
                .get("op")
                .and_then(Value::as_str)
                .ok_or((-32602, "missing required string parameter: op".to_string()))?;
            match op {
                "add" => call_tool("ovo_experience_add", args),
                "ingest" => call_tool("ovo_experience_ingest", args),
                "retract" => call_tool("ovo_experience_retract", args),
                "list_executable_tools" => {
                    let prod = args.get("product").and_then(Value::as_str);
                    Ok(crate::executor::list_executable_tools(prod))
                }
                "record_outcome" => {
                    let card_id = args
                        .get("id")
                        .and_then(Value::as_str)
                        .filter(|s| !s.trim().is_empty())
                        .ok_or((-32602, "record_outcome requires non-empty 'id'".to_string()))?;
                    let verdict = args
                        .get("verdict")
                        .and_then(Value::as_str)
                        .filter(|s| !s.trim().is_empty())
                        .ok_or((-32602, "record_outcome requires 'verdict'".to_string()))?;
                    let sid = args.get("session_id").and_then(Value::as_str).unwrap_or("manual");
                    let metric = args.get("observed_metric").and_then(Value::as_str).unwrap_or("");
                    let notes = args.get("notes").and_then(Value::as_str).unwrap_or("");
                    let now = utc_now_iso8601();
                    #[cfg(unix)]
                    {
                        let store = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db"))
                            .map_err(|e| (-32603, e))?;
                        store
                            .record_strategy_outcome(sid, card_id, verdict, metric, notes, &now)
                            .map_err(|e| (-32603, e))?;
                    }
                    crate::native::append_jsonl(
                        &layout.home.join("state").join("strategy-outcomes.jsonl"),
                        &json!({
                            "session_id": sid,
                            "card_id": card_id,
                            "verdict": verdict,
                            "observed_metric": metric,
                            "notes": notes,
                            "recorded_at": now,
                        }),
                    )
                    .map_err(|e| (-32603, e))?;
                    Ok(json!({"status": "RECORDED", "card_id": card_id, "verdict": verdict, "recorded_at": now}))
                }
                "outcome_stats" => {
                    let card_id = args.get("id").and_then(Value::as_str);
                    #[cfg(unix)]
                    {
                        let store = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db"))
                            .map_err(|e| (-32603, e))?;
                        return store.get_strategy_outcome_stats(card_id).map_err(|e| (-32603, e));
                    }
                    #[cfg(not(unix))]
                    {
                        let _ = card_id;
                        return Ok(json!({"count": 0, "stats": []}));
                    }
                }
                other => Err((-32602, format!("unknown ovo_experience_manage op: {other}"))),
            }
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
            crate::native::invalidate_library_cache();
            Ok(json!({"status": "ADDED", "id": id}))
        }
        "ovo_experience_ingest" => {
            let raw_note = args
                .get("raw_note")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: raw_note".to_string()))?;
            let prod = args.get("product").and_then(Value::as_str);
            let src = args.get("source_ref").and_then(Value::as_str);
            let (card, persisted) = ovo_engine::ingest_natural_language_experience(raw_note, prod, src)
                .map_err(|e| (-32602, e))?;
            crate::native::append_jsonl(&crate::native::user_overlay_path(&layout), &persisted)
                .map_err(|e| (-32603, e))?;
            #[cfg(unix)]
            {
                if let Ok(store) = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db")) {
                    let now = utc_now_iso8601();
                    let _ = store.upsert_experience_overlay(&card.id, &card.product, false, &persisted, &now);
                }
            }
            crate::native::invalidate_library_cache();
            Ok(json!({
                "status": "INGESTED",
                "id": card.id,
                "product": card.product,
                "card": persisted,
            }))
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
            crate::native::invalidate_library_cache();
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
            Ok(ovo_resovo::review_deck(deck))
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
        "ovo_askovo_study_op" => {
            let op = args.get("op").and_then(Value::as_str).unwrap_or("");
            let dir_s = args.get("study_dir").or_else(|| args.get("workspace_dir")).and_then(Value::as_str).ok_or((-32602, "missing study_dir".to_string()))?;
            let dir = Path::new(dir_s);
            match op {
                "init" | "study_init" => ovo_resovo::init_study_workspace(
                    dir,
                    args.get("study_id").and_then(Value::as_str).unwrap_or("study-01"),
                    args.get("question").and_then(Value::as_str).unwrap_or(""),
                    args.get("mode").and_then(Value::as_str).unwrap_or("discover"),
                ).map_err(|e| (-32603, e)),
                "add_signal" => ovo_resovo::add_study_signal(
                    dir,
                    args.get("id").and_then(Value::as_str).unwrap_or("sig-1"),
                    args.get("source_family").and_then(Value::as_str).unwrap_or("community"),
                    args.get("corpus_role").and_then(Value::as_str).unwrap_or("open_scene"),
                    args.get("text").and_then(Value::as_str).unwrap_or(""),
                ).map_err(|e| (-32603, e)),
                "add_evidence" => ovo_resovo::add_study_evidence(
                    dir,
                    args.get("id").and_then(Value::as_str).unwrap_or("ev-1"),
                    args.get("evidence_level").and_then(Value::as_str).unwrap_or("E2"),
                    args.get("behavior_kind").and_then(Value::as_str).unwrap_or("observed_behavior"),
                    args.get("measurement_integrity").and_then(Value::as_str).unwrap_or("confirmed_source"),
                    args.get("quote").and_then(Value::as_str).unwrap_or(""),
                ).map_err(|e| (-32603, e)),
                "save_chain" => ovo_resovo::save_workspace_chain(dir, args).map_err(|e| (-32603, e)),
                "deliver_formal" => ovo_resovo::deliver_workspace_formal(
                    dir,
                    args.get("kind").and_then(Value::as_str).unwrap_or("report"),
                ).map_err(|e| (-32603, e)),
                "status" | "study_status" => Ok(ovo_resovo::study_workspace_status(dir)),
                "export_proof" => {
                    let st = ovo_resovo::study_workspace_status(dir);
                    let out_d = args.get("out_dir").and_then(Value::as_str).ok_or((-32602, "missing out_dir".to_string()))?;
                    ovo_engine::export_product_proof_bundle_dir(
                        Path::new(out_d),
                        "resovo",
                        args.get("study_id").and_then(Value::as_str).unwrap_or("resovo-study"),
                        &st,
                        &[],
                    ).map_err(|e| (-32603, e))
                }
                other => Err((-32602, format!("unknown ovo_askovo_study_op: {other}"))),
            }
        }
        "ovo_folovo_project_op" => {
            let op = args.get("op").and_then(Value::as_str).unwrap_or("");
            if op == "polish_parity" {
                let src = args.get("source_draft").and_then(Value::as_str).unwrap_or("");
                let pol = args.get("polished_draft").and_then(Value::as_str).unwrap_or("");
                return Ok(ovo_resovo::check_polish_numeric_parity(src, pol));
            }
            let dir_s = args.get("project_dir").or_else(|| args.get("workspace_dir")).and_then(Value::as_str).ok_or((-32602, "missing project_dir".to_string()))?;
            let dir = Path::new(dir_s);
            match op {
                "start" | "editorial_start" => ovo_resovo::start_editorial_project(
                    dir,
                    args.get("project_id").and_then(Value::as_str).unwrap_or("resovo-editorial"),
                    args.get("intent").and_then(Value::as_str).unwrap_or("article"),
                    args.get("title").and_then(Value::as_str).unwrap_or("Resovo Draft"),
                    args.get("source_draft").and_then(Value::as_str).unwrap_or(""),
                ).map_err(|e| (-32603, e)),
                "add_evidence" => ovo_resovo::add_project_evidence(
                    dir,
                    args.get("id").and_then(Value::as_str).unwrap_or("ev-1"),
                    args.get("url").and_then(Value::as_str).unwrap_or(""),
                    args.get("origin_cluster").and_then(Value::as_str).unwrap_or(""),
                    args.get("is_official").and_then(Value::as_bool).unwrap_or(false),
                    args.get("summary").and_then(Value::as_str).unwrap_or(""),
                ).map_err(|e| (-32603, e)),
                "mutate_context" => ovo_resovo::mutate_project_context(
                    dir,
                    args.get("context_op").and_then(Value::as_str).unwrap_or("replace"),
                    args.get("section").and_then(Value::as_str).unwrap_or("draft"),
                    args.get("content").and_then(Value::as_str).unwrap_or(""),
                ).map_err(|e| (-32603, e)),
                "approve" | "editorial_approve" => ovo_resovo::approve_editorial_project(
                    dir,
                    args.get("reviewer").and_then(Value::as_str).unwrap_or(""),
                ).map_err(|e| (-32603, e)),
                "status" => ovo_resovo::editorial_project_status(dir).map_err(|e| (-32603, e)),
                "export_proof" => {
                    let st = ovo_resovo::editorial_project_status(dir).map_err(|e| (-32603, e))?;
                    let out_d = args.get("out_dir").and_then(Value::as_str).ok_or((-32602, "missing out_dir".to_string()))?;
                    ovo_engine::export_product_proof_bundle_dir(Path::new(out_d), "resovo", "resovo-editorial", &st, &[])
                        .map_err(|e| (-32603, e))
                }
                other => Err((-32602, format!("unknown ovo_folovo_project_op: {other}"))),
            }
        }
        "ovo_growovo_policy_op" => {
            let op = args.get("op").and_then(Value::as_str).unwrap_or("");
            match op {
                "quota_check" => Ok(ovo_adovo::evaluate_account_quota_policy(
                    &args["policy"],
                    args.get("platform").and_then(Value::as_str).unwrap_or("x"),
                    args.get("account").and_then(Value::as_str).unwrap_or(""),
                    args.get("action").and_then(Value::as_str).unwrap_or("publish"),
                    args.get("used_today").and_then(Value::as_u64).unwrap_or(0),
                    args.get("requested").and_then(Value::as_u64).unwrap_or(1),
                )),
                "cycle_feasibility" => Ok(ovo_adovo::evaluate_cycle_feasibility(&args["policy"], &args["cycle"])),
                "cycle_postmortem" => Ok(ovo_adovo::build_cycle_postmortem(&args["cycle"])),
                "winback" => {
                    let contacts = args.get("contacts").and_then(Value::as_array).cloned().unwrap_or_default();
                    let sup = str_array(args, "suppressed");
                    Ok(ovo_adovo::plan_retention_winback(&contacts, &sup))
                }
                "export_proof" => {
                    let out_d = args.get("out_dir").and_then(Value::as_str).ok_or((-32602, "missing out_dir".to_string()))?;
                    let tid = args.get("task_id").and_then(Value::as_str).unwrap_or("adovo-organic-cycle");
                    ovo_engine::export_product_proof_bundle_dir(Path::new(out_d), "adovo", tid, &args["cycle"], &[])
                        .map_err(|e| (-32603, e))
                }
                other => Err((-32602, format!("unknown ovo_growovo_policy_op: {other}"))),
            }
        }
        "ovo_verovo_cpao" => {
            let res = ovo_verovo::compute_full_cost_cpao(
                &args["media_spend"],
                &args["execution_usage"],
                &args["outcomes"],
            );
            if let Some(out_d) = args.get("export_proof_dir").and_then(Value::as_str) {
                let tid = args.get("task_id").and_then(Value::as_str).unwrap_or("verovo-cpao");
                let proof = ovo_engine::export_product_proof_bundle_dir(Path::new(out_d), "verovo", tid, &res, &[])
                    .map_err(|e| (-32603, e))?;
                return Ok(json!({"cpao": res, "proof": proof}));
            }
            Ok(res)
        }
        "ovo_verovo_verify_proof" => {
            let p = args
                .get("path")
                .and_then(Value::as_str)
                .filter(|s| !s.trim().is_empty())
                .ok_or((-32602, "missing required string parameter: path".to_string()))?;
            let mode = args.get("mode").and_then(Value::as_str).unwrap_or("proof");
            if mode == "delivery" {
                let req = str_array(args, "required_files");
                let tid = args.get("task_id").and_then(Value::as_str).unwrap_or("");
                let cdir = crate::native::default_contracts_dir();
                let cdir_opt = if cdir.as_os_str().is_empty() { None } else { Some(cdir.as_path()) };
                Ok(ovo_verovo::verify_delivery_bundle_dir(Path::new(p), &req, cdir_opt, tid, true))
            } else {
                Ok(ovo_verovo::verify_proof_bundle_path(Path::new(p)))
            }
        }
        "ovo_verovo_route_bench" => {
            let op = args.get("op").and_then(Value::as_str).unwrap_or("route_bench");
            match op {
                "route_bench" => {
                    let routes = args.get("routes").and_then(Value::as_array).cloned().unwrap_or_default();
                    let ccy = args.get("currency").and_then(Value::as_str).unwrap_or("");
                    Ok(ovo_verovo::evaluate_route_bench(&routes, ccy))
                }
                "content_audit" => {
                    let evs = args.get("events").and_then(Value::as_array).cloned().unwrap_or_default();
                    Ok(ovo_verovo::audit_content_value(&evs))
                }
                other => Err((-32602, format!("unknown ovo_verovo_route_bench op: {other}"))),
            }
        }
        "ovo_resovo_workspace_op" => {
            let op = args.get("op").and_then(Value::as_str).unwrap_or("");
            if op == "release_gate" {
                let lvl = args.get("target_level").and_then(Value::as_str).unwrap_or("L1");
                return Ok(ovo_resovo::evaluate_release_gate(&args["evidence"], lvl));
            }
            if op == "review_deck" {
                let deck = args.get("deck").ok_or((-32602, "missing deck object".to_string()))?;
                return Ok(ovo_resovo::review_deck(deck));
            }
            if op == "polish_parity" {
                let src = args.get("source_draft").and_then(Value::as_str).unwrap_or("");
                let pol = args.get("polished_draft").and_then(Value::as_str).unwrap_or("");
                return Ok(ovo_resovo::check_polish_numeric_parity(src, pol));
            }
            if matches!(op, "study_init" | "add_signal" | "add_evidence" | "save_chain" | "deliver_formal" | "study_status") {
                return call_tool("ovo_askovo_study_op", args);
            }
            if matches!(op, "editorial_start" | "editorial_approve") {
                return call_tool("ovo_folovo_project_op", args);
            }
            let dir_s = args.get("workspace_dir").and_then(Value::as_str).ok_or((-32602, "missing workspace_dir".to_string()))?;
            let dir = Path::new(dir_s);
            match op {
                "init" => ovo_resovo::init_research_workspace(
                    dir,
                    args.get("project_id").and_then(Value::as_str).unwrap_or("resovo-proj"),
                    args.get("title").and_then(Value::as_str).unwrap_or("Research Project"),
                ).map_err(|e| (-32603, e)),
                "upsert_claim" => ovo_resovo::upsert_research_claim(
                    dir,
                    args.get("claim_id").and_then(Value::as_str).unwrap_or("c1"),
                    args.get("kind").and_then(Value::as_str).unwrap_or("Theorem"),
                    args.get("statement").and_then(Value::as_str).unwrap_or(""),
                    &str_array(args, "depends_on"),
                    args.get("sign_current").and_then(Value::as_bool).unwrap_or(false),
                ).map_err(|e| (-32603, e)),
                "episode_budget" => ovo_resovo::enforce_episode_budget(
                    dir,
                    args.get("episode_id").and_then(Value::as_str).unwrap_or("ep-1"),
                    args.get("max_tokens").and_then(Value::as_u64).unwrap_or(100_000),
                    args.get("max_ms").and_then(Value::as_u64).unwrap_or(60_000),
                    args.get("used_tokens").and_then(Value::as_u64).unwrap_or(0),
                    args.get("used_ms").and_then(Value::as_u64).unwrap_or(0),
                ).map_err(|e| (-32603, e)),
                "save_checkpoint" => ovo_resovo::save_research_checkpoint(
                    dir,
                    args.get("tag").and_then(Value::as_str).unwrap_or("cp-1"),
                ).map_err(|e| (-32603, e)),
                "export_proof" => {
                    let raw = std::fs::read_to_string(dir.join("kernel-state.json")).unwrap_or_else(|_| "{}".into());
                    let doc: Value = serde_json::from_str(&raw).unwrap_or_else(|_| json!({}));
                    let out_d = args.get("out_dir").and_then(Value::as_str).ok_or((-32602, "missing out_dir".to_string()))?;
                    ovo_engine::export_product_proof_bundle_dir(Path::new(out_d), "resovo", "resovo-kernel", &doc, &[])
                        .map_err(|e| (-32603, e))
                }
                other => Err((-32602, format!("unknown ovo_resovo_workspace_op: {other}"))),
            }
        }
        "ovo_adovo_ops" => {
            let op = args.get("op").and_then(Value::as_str).unwrap_or("");
            let p = &args["payload"];
            match op {
                "run_audit" => Ok(ovo_adovo::run_readonly_audit(p)),
                "project_angles" => Ok(ovo_adovo::project_askovo_angles(p)),
                "pdp_gate" => {
                    let bps = p.get("max_price_drift_bps").and_then(Value::as_i64).unwrap_or(500) as i128;
                    Ok(ovo_adovo::check_pdp_gate(&p["pdp"], &p["ad_claims"], bps))
                }
                "check_dna" => {
                    let arr = p.get("creatives").and_then(Value::as_array).cloned().unwrap_or_default();
                    let thr = p.get("max_similarity").and_then(Value::as_f64).unwrap_or(0.65);
                    Ok(ovo_adovo::check_creative_dna_diversity(&arr, thr))
                }
                "geo_holdout" => {
                    let cells = p.get("cells").and_then(Value::as_array).cloned().unwrap_or_default();
                    let ccy = p.get("currency").and_then(Value::as_str).unwrap_or("");
                    Ok(ovo_adovo::evaluate_geo_holdout(&cells, ccy))
                }
                "fx_consolidate" => Ok(ovo_adovo::consolidate_fx_explicit(p)),
                "rebalance" => {
                    let ts_opt = args.get("trust_store").and_then(|v| ovo_engine::TrustStore::from_json(v).ok());
                    Ok(ovo_adovo::execute_controlled_rebalance(p, ts_opt.as_ref(), &utc_now_iso8601()))
                }
                "quota_check" => Ok(ovo_adovo::evaluate_account_quota_policy(
                    &p["policy"],
                    p.get("platform").and_then(Value::as_str).unwrap_or("x"),
                    p.get("account").and_then(Value::as_str).unwrap_or(""),
                    p.get("action").and_then(Value::as_str).unwrap_or("publish"),
                    p.get("used_today").and_then(Value::as_u64).unwrap_or(0),
                    p.get("requested").and_then(Value::as_u64).unwrap_or(1),
                )),
                "cycle_feasibility" => Ok(ovo_adovo::evaluate_cycle_feasibility(&p["policy"], &p["cycle"])),
                "cycle_postmortem" => Ok(ovo_adovo::build_cycle_postmortem(&p["cycle"])),
                "winback" => {
                    let contacts = p.get("contacts").and_then(Value::as_array).cloned().unwrap_or_default();
                    let sup = str_array(p, "suppressed");
                    Ok(ovo_adovo::plan_retention_winback(&contacts, &sup))
                }
                "adapt_copy" => {
                    let draft = p.get("draft").and_then(Value::as_str).unwrap_or("");
                    let plats = str_array(p, "platforms");
                    Ok(ovo_adovo::adapt_multi_platform(draft, &plats))
                }
                "landing_compliance" => {
                    let bps = p.get("max_price_drift_bps").and_then(Value::as_i64).unwrap_or(500) as i128;
                    let copy = p.get("copy_text").and_then(Value::as_str).unwrap_or("");
                    let allowed = str_array(p, "allowed_domains");
                    Ok(ovo_adovo::check_landing_page_compliance(&p["pdp"], &p["ad_claims"], copy, &allowed, bps))
                }
                "retainer_plan" => {
                    let backlog = p.get("backlog").and_then(Value::as_array).cloned().unwrap_or_default();
                    let slots = p.get("slots_per_week").and_then(Value::as_u64).unwrap_or(2) as usize;
                    let pubd = str_array(p, "already_published");
                    Ok(ovo_adovo::plan_content_retainer_cycle(&backlog, slots, &pubd))
                }
                "export_proof" => {
                    let tid = p.get("task_id").and_then(Value::as_str).unwrap_or("adovo-audit");
                    let checks = p.get("checks").and_then(Value::as_array).cloned().unwrap_or_default();
                    let audit_doc = p.get("audit").unwrap_or(p);
                    if let Some(out_d) = args.get("out_dir").and_then(Value::as_str) {
                        ovo_adovo::export_proof_bundle_dir(Path::new(out_d), tid, audit_doc, &checks)
                            .map_err(|e| (-32603, e))
                    } else {
                        Ok(ovo_adovo::export_proof_pack(tid, audit_doc, &checks))
                    }
                }
                other => Err((-32602, format!("unknown ovo_adovo_ops: {other}"))),
            }
        }
        "ovo_vidovo_media_op" => {
            let op = args.get("op").and_then(Value::as_str).unwrap_or("");
            match op {
                "probe_mp4" => {
                    let inp = args.get("input_path").and_then(Value::as_str).ok_or((-32602, "missing input_path".to_string()))?;
                    ovo_vidovo::probe_mp4_file(Path::new(inp)).map_err(|e| (-32603, e))
                }
                "render_mp4" => {
                    let inp = args.get("input_path").and_then(Value::as_str).ok_or((-32602, "missing input_path".to_string()))?;
                    let outp = args.get("out_path").and_then(Value::as_str).ok_or((-32602, "missing out_path".to_string()))?;
                    let w = args.get("width").and_then(Value::as_u64).unwrap_or(1920) as usize;
                    let h = args.get("height").and_then(Value::as_u64).unwrap_or(1080) as usize;
                    let kfs: Vec<ovo_vidovo::CameraKeyframe> = args
                        .get("keyframes")
                        .and_then(Value::as_array)
                        .map(|arr| {
                            arr.iter()
                                .map(|k| ovo_vidovo::CameraKeyframe {
                                    time_ms: k.get("time_ms").and_then(Value::as_u64).unwrap_or(0),
                                    pose: ovo_vidovo::CameraPose {
                                        yaw_deg: k.get("yaw_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                        pitch_deg: k.get("pitch_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                        roll_deg: k.get("roll_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                        hfov_deg: k.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
                                    },
                                })
                                .collect()
                        })
                        .unwrap_or_else(|| {
                            vec![ovo_vidovo::CameraKeyframe {
                                time_ms: 0,
                                pose: ovo_vidovo::CameraPose { yaw_deg: 0.0, pitch_deg: 0.0, roll_deg: 0.0, hfov_deg: 90.0 },
                            }]
                        });
                    ovo_vidovo::transcode_reproject_mp4(Path::new(inp), Path::new(outp), w, h, &kfs)
                        .map_err(|e| (-32603, e))
                }
                "render_segmented" => {
                    let inp = args.get("input_path").and_then(Value::as_str).ok_or((-32602, "missing input_path".to_string()))?;
                    let out_d = args.get("out_dir").and_then(Value::as_str).ok_or((-32602, "missing out_dir".to_string()))?;
                    let w = args.get("width").and_then(Value::as_u64).unwrap_or(1920) as usize;
                    let h = args.get("height").and_then(Value::as_u64).unwrap_or(1080) as usize;
                    let resume = args.get("resume").and_then(Value::as_bool).unwrap_or(true);
                    let segs: Vec<CutSegment> = args
                        .get("segments")
                        .and_then(Value::as_array)
                        .map(|arr| {
                            arr.iter()
                                .enumerate()
                                .map(|(i, s)| CutSegment {
                                    id: s.get("id").and_then(Value::as_str).unwrap_or(&format!("s{i}")).into(),
                                    start_ms: s.get("start_ms").and_then(Value::as_u64).unwrap_or(0),
                                    end_ms: s.get("end_ms").and_then(Value::as_u64).unwrap_or(1000),
                                    hfov_deg: s.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
                                })
                                .collect()
                        })
                        .unwrap_or_default();
                    ovo_vidovo::render_segmented_with_resume(Path::new(inp), Path::new(out_d), w, h, &segs, &[], resume)
                        .map_err(|e| (-32603, e))
                }
                "export_nle" => {
                    let fmt = args.get("format").and_then(Value::as_str).unwrap_or("fcpxml");
                    let pname = args.get("project_name").and_then(Value::as_str).unwrap_or("VidovoCut");
                    let src = args.get("input_path").and_then(Value::as_str).unwrap_or("/media/src360.mp4");
                    let segs: Vec<CutSegment> = args
                        .get("segments")
                        .and_then(Value::as_array)
                        .map(|arr| {
                            arr.iter()
                                .enumerate()
                                .map(|(i, s)| CutSegment {
                                    id: s.get("id").and_then(Value::as_str).unwrap_or(&format!("s{i}")).into(),
                                    start_ms: s.get("start_ms").and_then(Value::as_u64).unwrap_or(0),
                                    end_ms: s.get("end_ms").and_then(Value::as_u64).unwrap_or(1000),
                                    hfov_deg: s.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
                                })
                                .collect()
                        })
                        .unwrap_or_default();
                    let rejects: BTreeSet<String> = str_array(args, "reject_ids").into_iter().collect();
                    let (body, meta) = ovo_vidovo::export_nle_project(fmt, pname, src, 30, 1920, 1080, &segs, &rejects)
                        .map_err(|e| (-32603, e))?;
                    let rb = ovo_vidovo::verify_nle_readback(&body, &rejects);
                    if let Some(outp) = args.get("out_path").and_then(Value::as_str) {
                        std::fs::write(outp, body.as_bytes()).map_err(|e| (-32603, e.to_string()))?;
                    }
                    Ok(json!({"meta": meta, "readback": rb}))
                }
                "verify_nle" => {
                    let inp = args.get("input_path").and_then(Value::as_str).ok_or((-32602, "missing input_path".to_string()))?;
                    let body = std::fs::read_to_string(inp).map_err(|e| (-32603, e.to_string()))?;
                    let rejects: BTreeSet<String> = str_array(args, "reject_ids").into_iter().collect();
                    Ok(ovo_vidovo::verify_nle_readback(&body, &rejects))
                }
                "export_proof" => {
                    let out_d = args.get("out_dir").and_then(Value::as_str).ok_or((-32602, "missing out_dir".to_string()))?;
                    let tid = args.get("task_id").and_then(Value::as_str).unwrap_or("vidovo-render");
                    ovo_engine::export_product_proof_bundle_dir(Path::new(out_d), "vidovo", tid, args, &[])
                        .map_err(|e| (-32603, e))
                }
                other => Err((-32602, format!("unknown ovo_vidovo_media_op: {other}"))),
            }
        }
        "ovo_vidovo_probe_mp4" => {
            let mut fwd = args.clone();
            if let Some(m) = fwd.as_object_mut() { m.insert("op".into(), json!("probe_mp4")); }
            call_tool("ovo_vidovo_media_op", &fwd)
        }
        "ovo_vidovo_render_mp4" => {
            let mut fwd = args.clone();
            if let Some(m) = fwd.as_object_mut() { m.insert("op".into(), json!("render_mp4")); }
            call_tool("ovo_vidovo_media_op", &fwd)
        }
        "ovo_vidovo_export_nle" => {
            let mut fwd = args.clone();
            if let Some(m) = fwd.as_object_mut() { m.insert("op".into(), json!("export_nle")); }
            call_tool("ovo_vidovo_media_op", &fwd)
        }
        "ovo_vidovo_verify_nle" => {
            let mut fwd = args.clone();
            if let Some(m) = fwd.as_object_mut() { m.insert("op".into(), json!("verify_nle")); }
            call_tool("ovo_vidovo_media_op", &fwd)
        }
        other => Err((-32601, format!("unknown tool: {other}"))),
    }
}

#[allow(dead_code)]
pub fn run_mcp_stdio() -> Result<u8, String> {
    run_mcp_stdio_for_product(None)
}

pub fn run_mcp_stdio_for_product(product: Option<&str>) -> Result<u8, String> {
    run_mcp_stdio_for_product_with_profile(product, false)
}

pub fn run_mcp_stdio_for_product_with_profile(
    product: Option<&str>,
    full_profile: bool,
) -> Result<u8, String> {
    let canonical_scope = product
        .filter(|s| !s.trim().is_empty())
        .map(|p| {
            crate::paths::canonical_product_id(p)
                .map(str::to_string)
                .unwrap_or_else(|| p.trim().to_ascii_lowercase())
        });
    let server_name = match canonical_scope.as_deref() {
        Some(p) => format!("{p}-mcp"),
        None => "ovo-native".to_string(),
    };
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
                    "serverInfo": {
                        "name": server_name,
                        "version": VERSION,
                        "product_scope": canonical_scope,
                        "profile": if full_profile || canonical_scope.is_none() { "full" } else { "task" }
                    }
                }
            }),
            "tools/list" => json!({
                "jsonrpc": "2.0",
                "id": id,
                "result": {"tools": tool_defs_for_product(canonical_scope.as_deref(), full_profile)}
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
