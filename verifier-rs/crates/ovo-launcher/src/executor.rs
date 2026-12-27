//! Typed Execution DAG & Authoritative Tool Registry (`executor.rs`).
//!
//! Architectural guarantees:
//! 1. **Zero keyword / substring dispatch & zero fake-PASS fallbacks**:
//!    Every executable `ActionNode` MUST match an exact canonical tool ID (or exact registered alias)
//!    in `TOOL_REGISTRY`. Free-text action names NEVER accidentally trigger unrelated kernels and
//!    NEVER silently return `PASS`. Unregistered actions fail closed as `UNSUPPORTED_ACTION` unless
//!    explicitly classified as `execution_kind: "host_step"` (`PENDING_HOST_ACTION`) or
//!    `"human_step"` (`PENDING_HUMAN_ACTION`) — none of which ever count as `PASS` or unblock
//!    downstream `depends_on` nodes.
//! 2. **Live Pre-Execution Policy & Retraction Recheck**:
//!    Before any node runs, reloads the active `ExperienceLibrary` and runs
//!    `DecisionSession::validate_committed_for_execution(&lib)` so strategies retracted, capacities
//!    lowered, or scopes paused after `commit` block execution BEFORE a single kernel runs.
//! 3. **Atomic Claim-Before-Execute Idempotency (Cross-Platform)**:
//!    Execution keys bind `(session_id, node definition, resolved_tool_id, canonical effective_input,
//!    upstream dependency receipt digests)` — independent of unrelated `plan_version` bumps!
//!    Unix uses SQLite `BEGIN IMMEDIATE` atomic claims; non-Unix (Windows) uses equivalent atomic
//!    `create_new` lockfiles + atomic receipt files. Concurrent peers coalesce onto the single winner
//!    (`0` duplicate executions) and crashed external writes quarantine as `UnknownNeedsReconcile`.
//! 4. **Real Deliverable Verification**:
//!    File-producing tools (`resovo.export_html/deck/pdf/docx/pptx`, `resovo.deliver_pack`,
//!    `adovo.export_proof`, `vidovo.export_nle/render_mp4`) write real bytes atomically and verify
//!    file existence, non-zero byte length, and SHA-256 digests on disk, plus any `expected_outputs`.
use crate::native::{load_auth_gate, load_library, save_auth_gate, session_observe_impl};
use crate::paths::OvoLayout;
use ovo_adovo::{
    adapt_multi_platform, check_content_and_quota, check_creative_dna_diversity, check_pdp_gate,
    diagnose_funnel_conversion, diagnose_parallel, evaluate_geo_holdout,
    execute_controlled_rebalance, plan_retention_winback, run_readonly_audit, DiagnosticInput,
};
use ovo_engine::{
    atomic_write, export_product_proof_bundle_dir, run_dag, utc_now_iso8601, ActionNode,
    AuthorizationReceipt, AuthorizationRequest, DagNode, DecisionSession, NodeOutcome,
    SessionState, TrustStore,
};
use ovo_resovo::{
    analyze_pricing_validation, build_seven_node_chain, check_url_whitelist, compile_pack,
    compute_research_economics, decompose_question, deliver_research_pack, evaluate_release_gate,
    export_deck_html, export_markdown_to_docx_bytes, export_markdown_to_html,
    export_markdown_to_pdf_bytes, export_slides_to_pptx_bytes, review_deck, review_html_deck,
};
use ovo_verovo::{
    audit_content_value, compute_full_cost_cpao, evaluate_route_bench, reconcile_charges,
    run_close_summary, verify_delivery_bundle_dir, verify_proof_bundle_path, ChargeRow,
};
use ovo_verify_core::{canonical_json, sha256_prefixed};
use ovo_vidovo::{
    build_cut_plan, export_nle_project, probe_mp4_file, transcode_reproject_mp4,
    verify_nle_readback, CameraKeyframe, CameraPose, CutSegment,
};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;
use std::sync::atomic::AtomicBool;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy)]
pub struct ToolSpec {
    pub id: &'static str,
    pub product: &'static str,
    pub aliases: &'static [&'static str],
    pub external_write: bool,
    pub required_inputs: &'static [&'static str],
    pub produces_files: bool,
    pub summary: &'static str,
}

/// Authoritative typed executable tool registry for the 3+1 consolidated architecture.
/// Lookup is STRICT exact match on `id` or `aliases` (case-insensitive) — zero substring guessing!
pub const TOOL_REGISTRY: &[ToolSpec] = &[
    // ── Adovo (Paid PACE + Organic GTM + Marketing Copy) ──
    ToolSpec {
        id: "adovo.run_audit",
        product: "adovo",
        aliases: &["adovo:run_audit", "run_audit", "ad_audit"],
        external_write: false,
        required_inputs: &["currency", "campaigns"],
        produces_files: false,
        summary: "Read-only paid media signal/water audit across campaigns",
    },
    ToolSpec {
        id: "adovo.diagnose",
        product: "adovo",
        aliases: &["adovo:diagnose"],
        external_write: false,
        required_inputs: &["currency"],
        produces_files: false,
        summary: "Parallel paid-media risk diagnosis (read-only)",
    },
    ToolSpec {
        id: "adovo.pdp_gate",
        product: "adovo",
        aliases: &["adovo:pdp_gate", "pdp_gate"],
        external_write: false,
        required_inputs: &["pdp", "ad_claims"],
        produces_files: false,
        summary: "Independent store PDP stock, price drift, and promise alignment gate",
    },
    ToolSpec {
        id: "adovo.geo_holdout",
        product: "adovo",
        aliases: &["adovo:geo_holdout", "geo_holdout"],
        external_write: false,
        required_inputs: &["currency", "cells"],
        produces_files: false,
        summary: "Exact integer multi-currency geo-holdout incrementality analysis",
    },
    ToolSpec {
        id: "adovo.check_dna",
        product: "adovo",
        aliases: &["adovo:check_dna", "check_dna"],
        external_write: false,
        required_inputs: &["creatives"],
        produces_files: false,
        summary: "Creative DNA diversity check preventing ad homogenization",
    },
    ToolSpec {
        id: "adovo.adapt_copy",
        product: "adovo",
        aliases: &["adovo:adapt_copy", "adovo:adapt", "adapt_multi_platform"],
        external_write: false,
        required_inputs: &["draft"],
        produces_files: false,
        summary: "Multi-platform marketing copy adaptation",
    },
    ToolSpec {
        id: "adovo.winback",
        product: "adovo",
        aliases: &["adovo:winback", "plan_retention_winback"],
        external_write: false,
        required_inputs: &["contacts"],
        produces_files: false,
        summary: "Two-pass DNC-safe retention winback cohort planning",
    },
    ToolSpec {
        id: "adovo.funnel",
        product: "adovo",
        aliases: &["adovo:funnel", "diagnose_funnel_conversion"],
        external_write: false,
        required_inputs: &["steps"],
        produces_files: false,
        summary: "Funnel step drop-off conversion diagnosis",
    },
    ToolSpec {
        id: "adovo.check_content",
        product: "adovo",
        aliases: &["adovo:check_content", "check_content_and_quota"],
        external_write: false,
        required_inputs: &["channel", "text"],
        produces_files: false,
        summary: "Organic social content policy and daily quota gate",
    },
    ToolSpec {
        id: "adovo.rebalance",
        product: "adovo",
        aliases: &["adovo:rebalance", "rebalance", "mutate_campaign_budget"],
        external_write: true,
        required_inputs: &["payload"],
        produces_files: false,
        summary: "Controlled paid-media budget rebalance (requires Ed25519 TrustStore receipt)",
    },
    ToolSpec {
        id: "adovo.export_proof",
        product: "adovo",
        aliases: &["adovo:export_proof"],
        external_write: false,
        required_inputs: &["out_dir"],
        produces_files: true,
        summary: "Export verifiable ovo.proof/1 delivery directory for Adovo",
    },
    // ── Verovo (Billing, CPAO, Route Bench, Content Audit, Proof Verification) ──
    ToolSpec {
        id: "verovo.run_close",
        product: "verovo",
        aliases: &["verovo:run_close", "verovo:close", "run_close"],
        external_write: false,
        required_inputs: &["currency"],
        produces_files: false,
        summary: "Exact integer minor-unit billing close summary",
    },
    ToolSpec {
        id: "verovo.reconcile",
        product: "verovo",
        aliases: &["verovo:reconcile", "reconcile_charges"],
        external_write: false,
        required_inputs: &["charges"],
        produces_files: false,
        summary: "Multi-currency integer charge reconciliation",
    },
    ToolSpec {
        id: "verovo.cpao",
        product: "verovo",
        aliases: &["verovo:cpao"],
        external_write: false,
        required_inputs: &["media_spend", "execution_usage", "outcomes"],
        produces_files: false,
        summary: "Full-cost CPAO and >=70% software delivery margin audit",
    },
    ToolSpec {
        id: "verovo.route_bench",
        product: "verovo",
        aliases: &["verovo:route_bench", "route_bench"],
        external_write: false,
        required_inputs: &["currency", "routes"],
        produces_files: false,
        summary: "Zero-pay-to-play model/tool route benchmark",
    },
    ToolSpec {
        id: "verovo.content_audit",
        product: "verovo",
        aliases: &["verovo:content_audit", "content_audit"],
        external_write: false,
        required_inputs: &["events"],
        produces_files: false,
        summary: "Fraud-decoupled AI content causal value audit",
    },
    ToolSpec {
        id: "verovo.verify_proof",
        product: "verovo",
        aliases: &["verovo:verify_proof", "verify_proof"],
        external_write: false,
        required_inputs: &["path"],
        produces_files: false,
        summary: "Verify ovo.proof/1 bundle or delivery directory",
    },
    ToolSpec {
        id: "verovo.verify_delivery",
        product: "verovo",
        aliases: &["verovo:verify_delivery", "verify_delivery"],
        external_write: false,
        required_inputs: &["delivery_dir"],
        produces_files: false,
        summary: "Full 881-schema delivery directory gate",
    },
    // ── Resovo (Research Kernel + Buyer Research Spine + Publication/Deck Compiler) ──
    ToolSpec {
        id: "resovo.decompose",
        product: "resovo",
        aliases: &["resovo:decompose", "askovo:decompose", "decompose", "decompose_question"],
        external_write: false,
        required_inputs: &["question"],
        produces_files: false,
        summary: "Negation-aware empirical research question decomposition",
    },
    ToolSpec {
        id: "resovo.pricing_validation",
        product: "resovo",
        aliases: &["resovo:pricing_validation", "askovo:pricing_validation", "pricing_validation"],
        external_write: false,
        required_inputs: &["responses"],
        produces_files: false,
        summary: "Van Westendorp PSM pricing validation",
    },
    ToolSpec {
        id: "resovo.seven_node_chain",
        product: "resovo",
        aliases: &["resovo:seven_node_chain", "askovo:seven_node_chain", "seven_node_chain"],
        external_write: false,
        required_inputs: &["nodes", "known_evidence_ids"],
        produces_files: false,
        summary: "Canonical 7-node buyer research spine validation",
    },
    ToolSpec {
        id: "resovo.compile_pack",
        product: "resovo",
        aliases: &["resovo:compile_pack", "folovo:compile_pack", "compile_pack"],
        external_write: false,
        required_inputs: &["prompt"],
        produces_files: false,
        summary: "Compile evidence-backed editorial pack with URL whitelist audit",
    },
    ToolSpec {
        id: "resovo.check_urls",
        product: "resovo",
        aliases: &["resovo:check_urls", "folovo:check_urls", "check_urls"],
        external_write: false,
        required_inputs: &["allowed_domains"],
        produces_files: false,
        summary: "Verify source and draft-body URLs against allowed domains",
    },
    ToolSpec {
        id: "resovo.review_deck",
        product: "resovo",
        aliases: &["resovo:review_deck", "folovo:review_deck", "review_deck"],
        external_write: false,
        required_inputs: &["slides_or_html"],
        produces_files: false,
        summary: "Run ovo.deck-review/1 layout, collision, and metric-binding audit",
    },
    ToolSpec {
        id: "resovo.export_html",
        product: "resovo",
        aliases: &[
            "resovo:export_html",
            "resovo:export-html",
            "folovo:export_html",
            "folovo:export-html",
            "export_html",
            "export-html",
        ],
        external_write: false,
        required_inputs: &["out", "input_or_markdown"],
        produces_files: true,
        summary: "Compile markdown to XSS-safe HTML on disk and verify SHA-256 artifact",
    },
    ToolSpec {
        id: "resovo.export_deck",
        product: "resovo",
        aliases: &[
            "resovo:export_deck",
            "resovo:export-deck",
            "folovo:export_deck",
            "folovo:export-deck",
            "export_deck",
            "export-deck",
        ],
        external_write: false,
        required_inputs: &["out", "slides"],
        produces_files: true,
        summary: "Export 16:9 HTML slide deck to disk and verify SHA-256 artifact",
    },
    ToolSpec {
        id: "resovo.export_pdf",
        product: "resovo",
        aliases: &[
            "resovo:export_pdf",
            "resovo:export-pdf",
            "folovo:export_pdf",
            "folovo:export-pdf",
            "export_pdf",
            "export-pdf",
        ],
        external_write: false,
        required_inputs: &["out", "input_or_markdown"],
        produces_files: true,
        summary: "Export native PDF document to disk and verify SHA-256 artifact",
    },
    ToolSpec {
        id: "resovo.export_docx",
        product: "resovo",
        aliases: &[
            "resovo:export_docx",
            "resovo:export-docx",
            "folovo:export_docx",
            "folovo:export-docx",
            "export_docx",
            "export-docx",
        ],
        external_write: false,
        required_inputs: &["out", "input_or_markdown"],
        produces_files: true,
        summary: "Export native DOCX archive to disk and verify SHA-256 artifact",
    },
    ToolSpec {
        id: "resovo.export_pptx",
        product: "resovo",
        aliases: &[
            "resovo:export_pptx",
            "resovo:export-pptx",
            "folovo:export_pptx",
            "folovo:export-pptx",
            "export_pptx",
            "export-pptx",
        ],
        external_write: false,
        required_inputs: &["out", "slides"],
        produces_files: true,
        summary: "Export native PPTX archive to disk and verify SHA-256 artifact",
    },
    ToolSpec {
        id: "resovo.release_gate",
        product: "resovo",
        aliases: &["resovo:release_gate", "release_gate"],
        external_write: false,
        required_inputs: &["evidence"],
        produces_files: false,
        summary: "Evaluate L1-L4 Resovo scientific release gate (L4 requires Ed25519 receipt)",
    },
    ToolSpec {
        id: "resovo.deliver_pack",
        product: "resovo",
        aliases: &["resovo:deliver_pack", "deliver_pack"],
        external_write: false,
        required_inputs: &["claims"],
        produces_files: true,
        summary: "Build internal+external research delivery pack (writes verified files if out_dir set)",
    },
    ToolSpec {
        id: "resovo.economics",
        product: "resovo",
        aliases: &["resovo:economics", "economics"],
        external_write: false,
        required_inputs: &["runs"],
        produces_files: false,
        summary: "Compute research token/latency economics across runs",
    },
    // ── Vidovo (Independent Spatial Cinematography Track) ──
    ToolSpec {
        id: "vidovo.plan_cut",
        product: "vidovo",
        aliases: &["vidovo:plan_cut", "plan_cut"],
        external_write: false,
        required_inputs: &["segments"],
        produces_files: false,
        summary: "Build reject-filtered HFOV-bounded cut plan",
    },
    ToolSpec {
        id: "vidovo.export_nle",
        product: "vidovo",
        aliases: &["vidovo:export_nle", "export_nle"],
        external_write: false,
        required_inputs: &["segments"],
        produces_files: true,
        summary: "Export FCPXML/Premiere/CapCut NLE timeline with mandatory readback verification",
    },
    ToolSpec {
        id: "vidovo.verify_nle",
        product: "vidovo",
        aliases: &["vidovo:verify_nle", "verify_nle"],
        external_write: false,
        required_inputs: &["input_path"],
        produces_files: false,
        summary: "Read back exported NLE file and verify zero rejected clips leaked",
    },
    ToolSpec {
        id: "vidovo.probe_mp4",
        product: "vidovo",
        aliases: &["vidovo:probe_mp4", "probe_mp4"],
        external_write: false,
        required_inputs: &["input_path"],
        produces_files: false,
        summary: "Probe MP4 stream geometry and audio/video drift via AVFoundation",
    },
    ToolSpec {
        id: "vidovo.render_mp4",
        product: "vidovo",
        aliases: &["vidovo:render_mp4", "render_mp4"],
        external_write: false,
        required_inputs: &["input_path", "out_path"],
        produces_files: true,
        summary: "Hardware-accelerated 360 equirectangular reprojection and MP4 render",
    },
];

pub fn list_executable_tools(product: Option<&str>) -> Value {
    let filter = product
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(|p| {
            crate::paths::canonical_product_id(p)
                .map(str::to_string)
                .unwrap_or_else(|| p.to_ascii_lowercase())
        });
    let tools: Vec<Value> = TOOL_REGISTRY
        .iter()
        .filter(|t| filter.as_deref().map_or(true, |f| t.product == f))
        .map(|t| {
            json!({
                "id": t.id,
                "product": t.product,
                "aliases": t.aliases,
                "external_write": t.external_write,
                "required_inputs": t.required_inputs,
                "produces_files": t.produces_files,
                "summary": t.summary,
            })
        })
        .collect();
    json!({
        "count": tools.len(),
        "product_filter": filter,
        "tools": tools,
    })
}

/// Strictly resolve an `ActionNode` to a registered `ToolSpec` via exact match on `node.tool`
/// (if provided) or `node.action`. Zero substring or loose prefix guessing!
pub fn resolve_tool_spec(node: &ActionNode) -> Option<&'static ToolSpec> {
    let raw = node
        .tool
        .as_deref()
        .filter(|s| !s.trim().is_empty())
        .unwrap_or(&node.action);
    let key = raw.trim().to_ascii_lowercase();
    if key.is_empty() {
        return None;
    }
    TOOL_REGISTRY
        .iter()
        .find(|spec| spec.id == key || spec.aliases.iter().any(|a| *a == key))
}

fn is_external_write_action(node: &ActionNode, spec: Option<&ToolSpec>) -> bool {
    if let Some(s) = spec {
        return s.external_write;
    }
    let low = node
        .tool
        .as_deref()
        .unwrap_or(&node.action)
        .trim()
        .to_ascii_lowercase();
    for prefix in [
        "rebalance",
        "mutate_",
        "live_send",
        "live_publish",
        "dispatch_outbound",
        "execute_payment",
        "charge_",
        "write_platform",
    ] {
        if low.starts_with(prefix) {
            return true;
        }
    }
    false
}

fn verify_disk_artifact(path: &Path) -> Result<Value, String> {
    let bytes = fs::read(path).map_err(|e| {
        format!(
            "MISSING_DELIVERABLE: expected output file '{}' could not be read: {e}",
            path.display()
        )
    })?;
    if bytes.is_empty() {
        return Err(format!(
            "MISSING_DELIVERABLE: output file '{}' is 0 bytes",
            path.display()
        ));
    }
    Ok(json!({
        "path": path.display().to_string(),
        "bytes": bytes.len(),
        "sha256": sha256_prefixed(&bytes),
    }))
}

fn read_markdown_input(input: &Value) -> Result<String, String> {
    if let Some(p) = input
        .get("input")
        .or_else(|| input.get("input_path"))
        .and_then(Value::as_str)
        .filter(|s| !s.trim().is_empty())
    {
        return fs::read_to_string(p)
            .map_err(|e| format!("MISSING_REQUIRED_INPUT: failed to read markdown file '{p}': {e}"));
    }
    if let Some(md) = input
        .get("markdown")
        .or_else(|| input.get("content"))
        .or_else(|| input.get("draft"))
        .and_then(Value::as_str)
        .filter(|s| !s.trim().is_empty())
    {
        return Ok(md.to_string());
    }
    Err("MISSING_REQUIRED_INPUT: provide non-empty 'input' markdown path or 'markdown' string".into())
}

fn read_out_path(input: &Value) -> Result<String, String> {
    input
        .get("out")
        .or_else(|| input.get("out_path"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .ok_or_else(|| "MISSING_REQUIRED_INPUT: provide non-empty 'out' or 'out_path' file path".to_string())
}

fn parse_slides(input: &Value) -> Result<Vec<(String, Vec<String>)>, String> {
    let arr = input
        .get("slides")
        .and_then(Value::as_array)
        .filter(|a| !a.is_empty())
        .ok_or_else(|| "MISSING_REQUIRED_INPUT: provide non-empty 'slides' array".to_string())?;
    Ok(arr
        .iter()
        .map(|s| {
            let h = s.get("heading").and_then(Value::as_str).unwrap_or("").to_string();
            let b = s
                .get("bullets")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
                .unwrap_or_default();
            (h, b)
        })
        .collect())
}

fn str_vec_from(input: &Value, key: &str) -> Vec<String> {
    input
        .get(key)
        .and_then(Value::as_array)
        .map(|a| a.iter().filter_map(Value::as_str).map(str::to_string).collect())
        .unwrap_or_default()
}

fn merge_node_inputs(node: &ActionNode, runtime_input: &Value) -> Value {
    match (&node.inputs, runtime_input) {
        (Some(Value::Object(base)), Value::Object(ov)) => {
            let mut merged = base.clone();
            for (k, v) in ov {
                merged.insert(k.clone(), v.clone());
            }
            Value::Object(merged)
        }
        (Some(base), Value::Null) => base.clone(),
        (Some(base), Value::Object(ov)) if ov.is_empty() => base.clone(),
        (_, ov) => ov.clone(),
    }
}

fn execute_registered_tool(
    spec: &ToolSpec,
    node: &ActionNode,
    input: &Value,
    trust_store: Option<&TrustStore>,
) -> Result<(Value, Vec<Value>), String> {
    let mut artifacts: Vec<Value> = Vec::new();
    let out = match spec.id {
        // ── Adovo ──
        "adovo.run_audit" => {
            let ccy = input.get("currency").and_then(Value::as_str).unwrap_or("").trim();
            let has_camps = input
                .get("campaigns")
                .and_then(Value::as_array)
                .map_or(false, |a| !a.is_empty());
            if ccy.is_empty() || !has_camps {
                return Err("MISSING_REQUIRED_INPUT: adovo.run_audit requires non-empty 'currency' and 'campaigns'".into());
            }
            let res = run_readonly_audit(input);
            if res["status"] == "FAIL" {
                return Err(format!("adovo.run_audit failed: {res}"));
            }
            json!({"product": "adovo", "tool": spec.id, "kernel": "run_readonly_audit", "output": res})
        }
        "adovo.diagnose" => {
            let ccy = input.get("currency").and_then(Value::as_str).unwrap_or("").trim();
            if ccy.is_empty() {
                return Err("MISSING_REQUIRED_INPUT: adovo.diagnose requires non-empty 'currency'".into());
            }
            let scale = ovo_verovo::currency_scale(ccy);
            let inp = DiagnosticInput {
                currency: ccy.into(),
                scale,
                spend_minor: input.get("spend_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
                budget_cap_minor: input.get("budget_cap_minor").and_then(Value::as_i64).unwrap_or(50000) as i128,
                stop_loss_minor: input.get("stop_loss_minor").and_then(Value::as_i64).unwrap_or(15000) as i128,
                verified_conversions: input.get("verified_conversions").and_then(Value::as_u64).unwrap_or(0),
                platform_conversions: input.get("platform_conversions").and_then(Value::as_u64).unwrap_or(0),
                creative_fatigued: input.get("creative_fatigued").and_then(Value::as_bool).unwrap_or(false),
                refund_rate: input.get("refund_rate").and_then(Value::as_f64).unwrap_or(0.0),
                out_of_stock: input.get("out_of_stock").and_then(Value::as_bool).unwrap_or(false),
                persist: false,
            };
            json!({"product": "adovo", "tool": spec.id, "kernel": "diagnose_parallel", "output": diagnose_parallel(&inp)})
        }
        "adovo.pdp_gate" => {
            let Some(pdp) = input.get("pdp").filter(|v| v.is_object()) else {
                return Err("MISSING_REQUIRED_INPUT: adovo.pdp_gate requires object 'pdp'".into());
            };
            let Some(claims) = input.get("ad_claims").filter(|v| v.is_object()) else {
                return Err("MISSING_REQUIRED_INPUT: adovo.pdp_gate requires object 'ad_claims'".into());
            };
            let bps = input.get("max_price_drift_bps").and_then(Value::as_i64).unwrap_or(500) as i128;
            let res = check_pdp_gate(pdp, claims, bps);
            if res["status"] != "PASS" {
                return Err(format!("adovo.pdp_gate blocked: {res}"));
            }
            json!({"product": "adovo", "tool": spec.id, "kernel": "check_pdp_gate", "output": res})
        }
        "adovo.geo_holdout" => {
            let cells = input
                .get("cells")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: adovo.geo_holdout requires non-empty 'cells'".to_string())?;
            let ccy = input.get("currency").and_then(Value::as_str).unwrap_or("").trim();
            if ccy.is_empty() {
                return Err("MISSING_REQUIRED_INPUT: adovo.geo_holdout requires non-empty 'currency'".into());
            }
            let res = evaluate_geo_holdout(cells, ccy);
            if res["verdict"] != "PASS" {
                return Err(format!("adovo.geo_holdout failed: {res}"));
            }
            json!({"product": "adovo", "tool": spec.id, "kernel": "evaluate_geo_holdout", "output": res})
        }
        "adovo.check_dna" => {
            let arr = input
                .get("creatives")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: adovo.check_dna requires non-empty 'creatives'".to_string())?;
            let thr = input.get("max_similarity").and_then(Value::as_f64).unwrap_or(0.65);
            let res = check_creative_dna_diversity(arr, thr);
            json!({"product": "adovo", "tool": spec.id, "kernel": "check_creative_dna_diversity", "output": res})
        }
        "adovo.adapt_copy" => {
            let draft = input
                .get("draft")
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: adovo.adapt_copy requires non-empty 'draft'".to_string())?;
            let plats = {
                let v = str_vec_from(input, "platforms");
                if v.is_empty() {
                    vec!["x".to_string(), "wechat".to_string()]
                } else {
                    v
                }
            };
            json!({"product": "adovo", "tool": spec.id, "kernel": "adapt_multi_platform", "output": adapt_multi_platform(draft, &plats)})
        }
        "adovo.winback" => {
            let contacts = input
                .get("contacts")
                .and_then(Value::as_array)
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: adovo.winback requires 'contacts' array".to_string())?;
            let sup = str_vec_from(input, "suppressed");
            json!({"product": "adovo", "tool": spec.id, "kernel": "plan_retention_winback", "output": plan_retention_winback(contacts, &sup)})
        }
        "adovo.funnel" => {
            let steps = input
                .get("steps")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: adovo.funnel requires non-empty 'steps'".to_string())?;
            json!({"product": "adovo", "tool": spec.id, "kernel": "diagnose_funnel_conversion", "output": diagnose_funnel_conversion(steps)})
        }
        "adovo.check_content" => {
            let text = input.get("text").and_then(Value::as_str).unwrap_or("");
            let channel = input.get("channel").and_then(Value::as_str).unwrap_or("").trim();
            if channel.is_empty() || text.trim().is_empty() {
                return Err("MISSING_REQUIRED_INPUT: adovo.check_content requires non-empty 'channel' and 'text'".into());
            }
            let res = check_content_and_quota(
                channel,
                input.get("action").and_then(Value::as_str).unwrap_or("publish"),
                text,
                input.get("their_text").and_then(Value::as_str).unwrap_or(""),
                input.get("used_today").and_then(Value::as_u64).unwrap_or(0),
                input.get("daily_limit").and_then(Value::as_u64),
            );
            if res["allowed"] != true {
                return Err(format!("adovo.check_content blocked: {res}"));
            }
            json!({"product": "adovo", "tool": spec.id, "kernel": "check_content_and_quota", "output": res})
        }
        "adovo.rebalance" => {
            let payload = input.get("payload").unwrap_or(input);
            let now = utc_now_iso8601();
            let res = execute_controlled_rebalance(payload, trust_store, &now);
            if res["status"] != "PASS" && res["status"] != "APPROVED" {
                return Err(format!("adovo.rebalance blocked: {res}"));
            }
            json!({"product": "adovo", "tool": spec.id, "kernel": "execute_controlled_rebalance", "output": res})
        }
        "adovo.export_proof" => {
            let out_dir = input
                .get("out_dir")
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: adovo.export_proof requires non-empty 'out_dir'".to_string())?;
            let tid = input.get("task_id").and_then(Value::as_str).unwrap_or(&node.id);
            let res = export_product_proof_bundle_dir(Path::new(out_dir), "adovo", tid, input, &[])?;
            let proof_json = Path::new(out_dir).join("proof.json");
            artifacts.push(verify_disk_artifact(&proof_json)?);
            json!({"product": "adovo", "tool": spec.id, "kernel": "export_product_proof_bundle_dir", "output": res})
        }

        // ── Verovo ──
        "verovo.run_close" => {
            let ccy = input.get("currency").and_then(Value::as_str).unwrap_or("").trim();
            if ccy.is_empty() && input.get("rows").and_then(Value::as_array).map_or(true, |a| a.is_empty()) {
                return Err("MISSING_REQUIRED_INPUT: verovo.run_close requires 'currency' or non-empty 'rows'".into());
            }
            let res = run_close_summary(input);
            if res["status"] == "FAIL" {
                return Err(format!("verovo.run_close failed: {res}"));
            }
            json!({"product": "verovo", "tool": spec.id, "kernel": "run_close_summary", "output": res})
        }
        "verovo.reconcile" => {
            let raw = input
                .get("charges")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: verovo.reconcile requires non-empty 'charges'".to_string())?;
            let rows: Vec<ChargeRow> = raw
                .iter()
                .enumerate()
                .map(|(i, r)| {
                    let ccy = r.get("currency").and_then(Value::as_str).unwrap_or("").to_string();
                    let scale = ovo_verovo::currency_scale(&ccy);
                    ChargeRow {
                        id: r.get("id").and_then(Value::as_str).unwrap_or(&format!("r{i}")).into(),
                        amount_minor: r.get("amount_minor").and_then(Value::as_i64).map(|v| v as i128),
                        currency: ccy,
                        scale,
                        description: r.get("description").and_then(Value::as_str).unwrap_or("").into(),
                        provider_error: r.get("provider_error").and_then(Value::as_bool),
                        legitimate_retry: r.get("legitimate_retry").and_then(Value::as_bool),
                    }
                })
                .collect();
            let res = reconcile_charges(&rows, &[]);
            if res["status"] == "FAIL" {
                return Err(format!("verovo.reconcile failed: {res}"));
            }
            json!({"product": "verovo", "tool": spec.id, "kernel": "reconcile_charges", "output": res})
        }
        "verovo.cpao" => {
            let Some(ms) = input.get("media_spend").filter(|v| v.is_object()) else {
                return Err("MISSING_REQUIRED_INPUT: verovo.cpao requires object 'media_spend'".into());
            };
            let Some(eu) = input.get("execution_usage").filter(|v| v.is_object()) else {
                return Err("MISSING_REQUIRED_INPUT: verovo.cpao requires object 'execution_usage'".into());
            };
            let Some(oc) = input.get("outcomes").filter(|v| v.is_object()) else {
                return Err("MISSING_REQUIRED_INPUT: verovo.cpao requires object 'outcomes'".into());
            };
            let res = compute_full_cost_cpao(ms, eu, oc);
            if res["status"] == "FAIL" {
                return Err(format!("verovo.cpao failed: {res}"));
            }
            json!({"product": "verovo", "tool": spec.id, "kernel": "compute_full_cost_cpao", "output": res})
        }
        "verovo.route_bench" => {
            let routes = input
                .get("routes")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: verovo.route_bench requires non-empty 'routes'".to_string())?;
            let ccy = input.get("currency").and_then(Value::as_str).unwrap_or("").trim();
            if ccy.is_empty() {
                return Err("MISSING_REQUIRED_INPUT: verovo.route_bench requires non-empty 'currency'".into());
            }
            let res = evaluate_route_bench(routes, ccy);
            if res["status"] == "FAIL" {
                return Err(format!("verovo.route_bench failed: {res}"));
            }
            json!({"product": "verovo", "tool": spec.id, "kernel": "evaluate_route_bench", "output": res})
        }
        "verovo.content_audit" => {
            let events = input
                .get("events")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: verovo.content_audit requires non-empty 'events'".to_string())?;
            let res = audit_content_value(events);
            json!({"product": "verovo", "tool": spec.id, "kernel": "audit_content_value", "output": res})
        }
        "verovo.verify_proof" => {
            let p = input
                .get("path")
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: verovo.verify_proof requires non-empty 'path'".to_string())?;
            let res = verify_proof_bundle_path(Path::new(p));
            if res["status"] != "PASS" {
                return Err(format!("verovo.verify_proof failed: {res}"));
            }
            json!({"product": "verovo", "tool": spec.id, "kernel": "verify_proof_bundle_path", "output": res})
        }
        "verovo.verify_delivery" => {
            let p = input
                .get("delivery_dir")
                .or_else(|| input.get("path"))
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: verovo.verify_delivery requires non-empty 'delivery_dir'".to_string())?;
            let req_files = str_vec_from(input, "required_files");
            let tid = input.get("task_id").and_then(Value::as_str).unwrap_or("");
            let contracts = crate::native::default_contracts_dir();
            let res = verify_delivery_bundle_dir(Path::new(p), &req_files, Some(&contracts), tid, true);
            if res["verdict"] != "PASS" {
                return Err(format!("verovo.verify_delivery failed: {res}"));
            }
            json!({"product": "verovo", "tool": spec.id, "kernel": "verify_delivery_bundle_dir", "output": res})
        }

        // ── Resovo ──
        "resovo.decompose" => {
            let q = input
                .get("question")
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: resovo.decompose requires non-empty 'question'".to_string())?;
            json!({"product": "resovo", "tool": spec.id, "kernel": "decompose_question", "output": decompose_question(q)})
        }
        "resovo.pricing_validation" => {
            let rows = input
                .get("responses")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: resovo.pricing_validation requires non-empty 'responses'".to_string())?;
            let res = analyze_pricing_validation(rows);
            if res["status"] == "FAIL" {
                return Err(format!("resovo.pricing_validation failed: {res}"));
            }
            json!({"product": "resovo", "tool": spec.id, "kernel": "analyze_pricing_validation", "output": res})
        }
        "resovo.seven_node_chain" => {
            let known = str_vec_from(input, "known_evidence_ids");
            let raw_nodes = input
                .get("nodes")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: resovo.seven_node_chain requires non-empty 'nodes'".to_string())?;
            let nodes: Vec<(String, String, Vec<String>)> = raw_nodes
                .iter()
                .map(|n| {
                    (
                        n.get("node").and_then(Value::as_str).unwrap_or("").to_string(),
                        n.get("statement").and_then(Value::as_str).unwrap_or("").to_string(),
                        str_vec_from(n, "evidence_refs"),
                    )
                })
                .collect();
            let res = build_seven_node_chain(&nodes, &known);
            if res["status"] != "PASS" {
                return Err(format!("resovo.seven_node_chain failed: {res}"));
            }
            json!({"product": "resovo", "tool": spec.id, "kernel": "build_seven_node_chain", "output": res})
        }
        "resovo.compile_pack" => {
            let prompt = input.get("prompt").and_then(Value::as_str).unwrap_or("").trim();
            let draft = input
                .get("draft")
                .or_else(|| input.get("draft_text"))
                .and_then(Value::as_str)
                .unwrap_or("");
            if prompt.is_empty() && draft.trim().is_empty() {
                return Err("MISSING_REQUIRED_INPUT: resovo.compile_pack requires non-empty 'prompt' or 'draft'".into());
            }
            let urls = str_vec_from(input, "source_urls");
            let allowed = str_vec_from(input, "allowed_domains");
            let res = compile_pack(prompt, draft, &urls, &allowed);
            if res["status"] == "FAIL" {
                return Err(format!("resovo.compile_pack failed: {res}"));
            }
            json!({"product": "resovo", "tool": spec.id, "kernel": "compile_pack", "output": res})
        }
        "resovo.check_urls" => {
            let sources = str_vec_from(input, "source_urls");
            let draft = input.get("draft_text").or_else(|| input.get("draft")).and_then(Value::as_str).unwrap_or("");
            let allowed = str_vec_from(input, "allowed_domains");
            if allowed.is_empty() {
                return Err("MISSING_REQUIRED_INPUT: resovo.check_urls requires non-empty 'allowed_domains'".into());
            }
            let res = check_url_whitelist(&sources, draft, &allowed);
            if res["status"] != "PASS" {
                return Err(format!("resovo.check_urls failed: {res}"));
            }
            json!({"product": "resovo", "tool": spec.id, "kernel": "check_url_whitelist", "output": res})
        }
        "resovo.review_deck" => {
            let res = if let Some(html) = input.get("html").and_then(Value::as_str) {
                review_html_deck(html)
            } else if let Some(p) = input.get("input").and_then(Value::as_str) {
                let raw = fs::read_to_string(p)
                    .map_err(|e| format!("MISSING_REQUIRED_INPUT: read deck '{p}': {e}"))?;
                if p.ends_with(".html") || raw.trim_start().starts_with('<') {
                    review_html_deck(&raw)
                } else {
                    let doc: Value = serde_json::from_str(&raw).map_err(|e| format!("invalid deck JSON: {e}"))?;
                    review_deck(&doc)
                }
            } else if input.get("slides").and_then(Value::as_array).is_some() {
                review_deck(input)
            } else {
                return Err("MISSING_REQUIRED_INPUT: resovo.review_deck requires 'slides', 'html', or 'input' path".into());
            };
            if res["verdict"] == "FAIL" {
                return Err(format!("resovo.review_deck failed: {res}"));
            }
            json!({"product": "resovo", "tool": spec.id, "kernel": "review_deck", "output": res})
        }
        "resovo.export_html" => {
            let md = read_markdown_input(input)?;
            let out_p = read_out_path(input)?;
            let title = input.get("title").and_then(Value::as_str).unwrap_or("OVO Export");
            let allowed = str_vec_from(input, "allowed_domains");
            let res = export_markdown_to_html(title, &md, &allowed);
            if res["status"] != "PASS" {
                return Err(format!("resovo.export_html failed: {res}"));
            }
            let html = res["html"].as_str().unwrap_or("");
            atomic_write(Path::new(&out_p), html.as_bytes())?;
            let art = verify_disk_artifact(Path::new(&out_p))?;
            artifacts.push(art.clone());
            json!({
                "product": "resovo",
                "tool": spec.id,
                "kernel": "export_markdown_to_html",
                "out": out_p,
                "artifact": art,
                "status": "PASS",
            })
        }
        "resovo.export_deck" => {
            let slides = parse_slides(input)?;
            let out_p = read_out_path(input)?;
            let title = input.get("title").and_then(Value::as_str).unwrap_or("OVO Deck");
            let allowed = str_vec_from(input, "allowed_domains");
            let res = export_deck_html(title, &slides, &allowed);
            if res["status"] != "PASS" {
                return Err(format!("resovo.export_deck failed: {res}"));
            }
            let html = res["html"].as_str().unwrap_or("");
            atomic_write(Path::new(&out_p), html.as_bytes())?;
            let art = verify_disk_artifact(Path::new(&out_p))?;
            artifacts.push(art.clone());
            json!({
                "product": "resovo",
                "tool": spec.id,
                "kernel": "export_deck_html",
                "out": out_p,
                "slides_count": slides.len(),
                "artifact": art,
                "status": "PASS",
            })
        }
        "resovo.export_pdf" => {
            let md = read_markdown_input(input)?;
            let out_p = read_out_path(input)?;
            let title = input.get("title").and_then(Value::as_str).unwrap_or("OVO Report");
            let allowed = str_vec_from(input, "allowed_domains");
            let (bytes, meta) = export_markdown_to_pdf_bytes(title, &md, &allowed)
                .map_err(|e| format!("resovo.export_pdf failed: {e}"))?;
            atomic_write(Path::new(&out_p), &bytes)?;
            let art = verify_disk_artifact(Path::new(&out_p))?;
            artifacts.push(art.clone());
            json!({
                "product": "resovo",
                "tool": spec.id,
                "kernel": "export_markdown_to_pdf_bytes",
                "out": out_p,
                "meta": meta,
                "artifact": art,
                "status": "PASS",
            })
        }
        "resovo.export_docx" => {
            let md = read_markdown_input(input)?;
            let out_p = read_out_path(input)?;
            let title = input.get("title").and_then(Value::as_str).unwrap_or("OVO Document");
            let allowed = str_vec_from(input, "allowed_domains");
            let (bytes, meta) = export_markdown_to_docx_bytes(title, &md, &allowed)
                .map_err(|e| format!("resovo.export_docx failed: {e}"))?;
            atomic_write(Path::new(&out_p), &bytes)?;
            let art = verify_disk_artifact(Path::new(&out_p))?;
            artifacts.push(art.clone());
            json!({
                "product": "resovo",
                "tool": spec.id,
                "kernel": "export_markdown_to_docx_bytes",
                "out": out_p,
                "meta": meta,
                "artifact": art,
                "status": "PASS",
            })
        }
        "resovo.export_pptx" => {
            let slides = parse_slides(input)?;
            let out_p = read_out_path(input)?;
            let title = input.get("title").and_then(Value::as_str).unwrap_or("OVO Deck");
            let allowed = str_vec_from(input, "allowed_domains");
            let (bytes, meta) = export_slides_to_pptx_bytes(title, &slides, &allowed)
                .map_err(|e| format!("resovo.export_pptx failed: {e}"))?;
            atomic_write(Path::new(&out_p), &bytes)?;
            let art = verify_disk_artifact(Path::new(&out_p))?;
            artifacts.push(art.clone());
            json!({
                "product": "resovo",
                "tool": spec.id,
                "kernel": "export_slides_to_pptx_bytes",
                "out": out_p,
                "meta": meta,
                "artifact": art,
                "status": "PASS",
            })
        }
        "resovo.release_gate" => {
            let Some(ev) = input.get("evidence").filter(|v| v.is_object()) else {
                return Err("MISSING_REQUIRED_INPUT: resovo.release_gate requires object 'evidence'".into());
            };
            let lvl = input.get("target_level").and_then(Value::as_str).unwrap_or("L1");
            let res = evaluate_release_gate(ev, lvl);
            if res["verdict"] != "PASS" {
                return Err(format!("resovo.release_gate blocked: {res}"));
            }
            json!({"product": "resovo", "tool": spec.id, "kernel": "evaluate_release_gate", "output": res})
        }
        "resovo.deliver_pack" => {
            let claims = input
                .get("claims")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: resovo.deliver_pack requires non-empty 'claims'".to_string())?;
            let audience = input.get("audience").and_then(Value::as_str).unwrap_or("both");
            let out_dir = input.get("out_dir").and_then(Value::as_str).map(Path::new);
            let title = input.get("title").and_then(Value::as_str).unwrap_or(&node.subject);
            let res = deliver_research_pack(&node.id, title, claims, audience, out_dir)?;
            if let Some(files) = res.get("files_written").and_then(Value::as_array) {
                for f in files.iter().filter_map(Value::as_str) {
                    artifacts.push(verify_disk_artifact(Path::new(f))?);
                }
            }
            json!({"product": "resovo", "tool": spec.id, "kernel": "deliver_research_pack", "output": res})
        }
        "resovo.economics" => {
            let runs = input
                .get("runs")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: resovo.economics requires non-empty 'runs'".to_string())?;
            json!({"product": "resovo", "tool": spec.id, "kernel": "compute_research_economics", "output": compute_research_economics(runs)})
        }

        // ── Vidovo ──
        "vidovo.plan_cut" => {
            let raw_segs = input
                .get("segments")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: vidovo.plan_cut requires non-empty 'segments'".to_string())?;
            let segs = parse_cut_segments(raw_segs);
            let rejects: BTreeSet<String> = str_vec_from(input, "reject_ids").into_iter().collect();
            json!({"product": "vidovo", "tool": spec.id, "kernel": "build_cut_plan", "output": build_cut_plan(&segs, &rejects)})
        }
        "vidovo.export_nle" => {
            let raw_segs = input
                .get("segments")
                .and_then(Value::as_array)
                .filter(|a| !a.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: vidovo.export_nle requires non-empty 'segments'".to_string())?;
            let segs = parse_cut_segments(raw_segs);
            let rejects: BTreeSet<String> = str_vec_from(input, "reject_ids").into_iter().collect();
            let fmt = input.get("format").and_then(Value::as_str).unwrap_or("fcpxml");
            let src = input.get("media_src").or_else(|| input.get("input_path")).and_then(Value::as_str).unwrap_or("/media/src360.mp4");
            let (body, meta) = export_nle_project(fmt, &node.id, src, 30, 1920, 1080, &segs, &rejects)?;
            let rb = verify_nle_readback(&body, &rejects);
            if rb["status"] != "PASS" {
                return Err(format!("vidovo.export_nle readback failed: {rb}"));
            }
            if let Some(out_p) = input.get("out").or_else(|| input.get("out_path")).and_then(Value::as_str).filter(|s| !s.trim().is_empty()) {
                atomic_write(Path::new(out_p), body.as_bytes())?;
                artifacts.push(verify_disk_artifact(Path::new(out_p))?);
            }
            json!({"product": "vidovo", "tool": spec.id, "kernel": "export_nle_project", "meta": meta, "readback": rb})
        }
        "vidovo.verify_nle" => {
            let inp = input
                .get("input_path")
                .or_else(|| input.get("input"))
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: vidovo.verify_nle requires non-empty 'input_path'".to_string())?;
            let body = fs::read_to_string(inp).map_err(|e| format!("read NLE '{inp}': {e}"))?;
            let rejects: BTreeSet<String> = str_vec_from(input, "reject_ids").into_iter().collect();
            let rb = verify_nle_readback(&body, &rejects);
            if rb["status"] != "PASS" {
                return Err(format!("vidovo.verify_nle failed: {rb}"));
            }
            json!({"product": "vidovo", "tool": spec.id, "kernel": "verify_nle_readback", "output": rb})
        }
        "vidovo.probe_mp4" => {
            let inp = input
                .get("input_path")
                .or_else(|| input.get("input"))
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: vidovo.probe_mp4 requires non-empty 'input_path'".to_string())?;
            let res = probe_mp4_file(Path::new(inp))?;
            json!({"product": "vidovo", "tool": spec.id, "kernel": "probe_mp4_file", "output": res})
        }
        "vidovo.render_mp4" => {
            let inp = input
                .get("input_path")
                .or_else(|| input.get("input"))
                .and_then(Value::as_str)
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .ok_or_else(|| "MISSING_REQUIRED_INPUT: vidovo.render_mp4 requires non-empty 'input_path'".to_string())?;
            let out_p = read_out_path(input)?;
            let w = input.get("width").and_then(Value::as_u64).unwrap_or(1920) as usize;
            let h = input.get("height").and_then(Value::as_u64).unwrap_or(1080) as usize;
            let kfs: Vec<CameraKeyframe> = input
                .get("keyframes")
                .and_then(Value::as_array)
                .map(|arr| {
                    arr.iter()
                        .map(|k| CameraKeyframe {
                            time_ms: k.get("time_ms").and_then(Value::as_u64).unwrap_or(0),
                            pose: CameraPose {
                                yaw_deg: k.get("yaw_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                pitch_deg: k.get("pitch_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                roll_deg: k.get("roll_deg").and_then(Value::as_f64).unwrap_or(0.0),
                                hfov_deg: k.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
                            },
                        })
                        .collect()
                })
                .unwrap_or_else(|| {
                    vec![CameraKeyframe {
                        time_ms: 0,
                        pose: CameraPose { yaw_deg: 0.0, pitch_deg: 0.0, roll_deg: 0.0, hfov_deg: 90.0 },
                    }]
                });
            let res = transcode_reproject_mp4(Path::new(inp), Path::new(&out_p), w, h, &kfs)?;
            artifacts.push(verify_disk_artifact(Path::new(&out_p))?);
            json!({"product": "vidovo", "tool": spec.id, "kernel": "transcode_reproject_mp4", "output": res})
        }
        other => {
            return Err(format!("UNSUPPORTED_ACTION: registered tool '{other}' has no handler"));
        }
    };

    // Independently verify every caller-declared `expected_outputs` deliverable on disk!
    for exp_path in &node.expected_outputs {
        let art = verify_disk_artifact(Path::new(exp_path))?;
        if !artifacts.iter().any(|a| a["path"] == art["path"]) {
            artifacts.push(art);
        }
    }

    Ok((out, artifacts))
}

fn parse_cut_segments(raw_segs: &[Value]) -> Vec<CutSegment> {
    raw_segs
        .iter()
        .enumerate()
        .map(|(i, s)| CutSegment {
            id: s.get("id").and_then(Value::as_str).unwrap_or(&format!("s{i}")).into(),
            start_ms: s.get("start_ms").and_then(Value::as_u64).unwrap_or(0),
            end_ms: s.get("end_ms").and_then(Value::as_u64).unwrap_or(1000),
            hfov_deg: s.get("hfov_deg").and_then(Value::as_f64).unwrap_or(90.0),
        })
        .collect()
}

/// Cross-platform atomic file-based idempotency lock/receipt backend (used on Windows / non-Unix
/// AND unit-tested on Unix so both platforms share identical concurrency semantics!).
#[allow(dead_code)]
pub mod fs_idempotency {
    use ovo_engine::atomic_write;
    use serde_json::{json, Value};
    use std::fs::{self, OpenOptions};
    use std::io::Write;
    use std::path::{Path, PathBuf};

    #[derive(Debug, Clone)]
    pub enum FsClaim {
        Acquired,
        AlreadyCommitted(Value),
        InFlightByPeer(Value),
        BlockedReconcile(Value),
    }

    fn key_stem(action_key: &str) -> String {
        action_key
            .strip_prefix("sha256:")
            .unwrap_or(action_key)
            .chars()
            .filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_')
            .take(64)
            .collect()
    }

    fn paths(base_dir: &Path, action_key: &str) -> (PathBuf, PathBuf, PathBuf) {
        let dir = base_dir.join("state").join("idempotency");
        let stem = key_stem(action_key);
        (
            dir.join(format!("{stem}.lock")),
            dir.join(format!("{stem}.committed.json")),
            dir.join(format!("{stem}.reconcile.json")),
        )
    }

    pub fn claim(
        base_dir: &Path,
        action_key: &str,
        owner_info: &Value,
    ) -> Result<FsClaim, String> {
        let dir = base_dir.join("state").join("idempotency");
        fs::create_dir_all(&dir).map_err(|e| format!("mkdir {}: {e}", dir.display()))?;
        let (lock_p, committed_p, reconcile_p) = paths(base_dir, action_key);

        if committed_p.is_file() {
            let v: Value = fs::read_to_string(&committed_p)
                .ok()
                .and_then(|s| serde_json::from_str(&s).ok())
                .unwrap_or(Value::Null);
            return Ok(FsClaim::AlreadyCommitted(v));
        }
        if reconcile_p.is_file() {
            let v: Value = fs::read_to_string(&reconcile_p)
                .ok()
                .and_then(|s| serde_json::from_str(&s).ok())
                .unwrap_or(Value::Null);
            return Ok(FsClaim::BlockedReconcile(v));
        }

        // Atomic O_CREAT | O_EXCL (`create_new(true)`) guarantees AT MOST ONE concurrent winner on Windows & Unix!
        match OpenOptions::new().write(true).create_new(true).open(&lock_p) {
            Ok(mut f) => {
                let _ = f.write_all(serde_json::to_string(owner_info).unwrap_or_default().as_bytes());
                // Re-check committed file after lock acquisition to close the commit->remove_lock window.
                if committed_p.is_file() {
                    let _ = fs::remove_file(&lock_p);
                    let v: Value = fs::read_to_string(&committed_p)
                        .ok()
                        .and_then(|s| serde_json::from_str(&s).ok())
                        .unwrap_or(Value::Null);
                    return Ok(FsClaim::AlreadyCommitted(v));
                }
                Ok(FsClaim::Acquired)
            }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {
                if committed_p.is_file() {
                    let v: Value = fs::read_to_string(&committed_p)
                        .ok()
                        .and_then(|s| serde_json::from_str(&s).ok())
                        .unwrap_or(Value::Null);
                    return Ok(FsClaim::AlreadyCommitted(v));
                }
                let peer: Value = fs::read_to_string(&lock_p)
                    .ok()
                    .and_then(|s| serde_json::from_str(&s).ok())
                    .unwrap_or_else(|| json!({"in_flight": true}));
                Ok(FsClaim::InFlightByPeer(peer))
            }
            Err(e) => Err(format!("idempotency lock {}: {e}", lock_p.display())),
        }
    }

    pub fn commit(base_dir: &Path, action_key: &str, receipt: &Value) -> Result<(), String> {
        let (lock_p, committed_p, _) = paths(base_dir, action_key);
        atomic_write(&committed_p, serde_json::to_string(receipt).unwrap().as_bytes())?;
        let _ = fs::remove_file(&lock_p);
        Ok(())
    }

    pub fn release_failure(
        base_dir: &Path,
        action_key: &str,
        is_external_write: bool,
        err_msg: &str,
        now: &str,
    ) -> Result<(), String> {
        let (lock_p, _, reconcile_p) = paths(base_dir, action_key);
        if is_external_write {
            let body = json!({"error": err_msg, "failed_at": now, "external_write": true});
            atomic_write(&reconcile_p, serde_json::to_string(&body).unwrap().as_bytes())?;
        }
        let _ = fs::remove_file(&lock_p);
        Ok(())
    }
}

fn compute_node_action_key(
    session_id: &str,
    node: &ActionNode,
    resolved_tool_id: &str,
    effective_input: &Value,
    upstream_digests: &BTreeMap<String, String>,
) -> String {
    // Deliberately excludes global `session.plan_version` so patching an unrelated node `B`
    // NEVER invalidates already-committed node `A`, while changing `A`'s inputs, node definition,
    // or upstream dependency receipt digests ALWAYS produces a new execution key!
    let key_doc = json!({
        "session_id": session_id,
        "node_id": node.id,
        "tool": resolved_tool_id,
        "action": node.action,
        "subject": node.subject,
        "resource": node.resource,
        "time_window": node.time_window,
        "units": node.units,
        "scope": node.scope,
        "strategy_ids": node.strategy_ids,
        "depends_on": node.depends_on,
        "expected_outputs": node.expected_outputs,
        "input_digest": sha256_prefixed(canonical_json(effective_input).as_bytes()),
        "upstream_receipt_digests": upstream_digests,
    });
    sha256_prefixed(canonical_json(&key_doc).as_bytes())
}

/// Execute a committed `DecisionSession` through the bounded DAG scheduler:
/// - Re-verifies active strategy library, capacities, scopes, and prohibitions BEFORE running any node;
/// - Enforces strict `TOOL_REGISTRY` binding (zero keyword guessing, zero fake-PASS fallbacks);
/// - Atomically claims idempotency keys BEFORE execution so concurrent processes NEVER double-run;
/// - Enforces Ed25519 TrustStore receipts on external writes;
/// - Verifies disk deliverables and automatically feeds failures / `stop_if` breaches back to `observe`.
pub fn execute_committed_session(
    layout: &OvoLayout,
    session_id: &str,
    node_inputs: &Value,
    auth_bundles: &Value,
    observed_metrics: &Value,
) -> Result<Value, String> {
    #[cfg(unix)]
    let saved = {
        let store = ovo_engine::SqliteStore::open(&layout.home.join("ovo-state.db"))?;
        match store.get_session_json(session_id)? {
            Some(v) => v,
            None => return Err(format!("session not found in SQLite store: {session_id}")),
        }
    };
    #[cfg(not(unix))]
    let saved = {
        let p = crate::native::session_path(layout, session_id);
        let raw = fs::read_to_string(&p).map_err(|e| format!("read session {session_id}: {e}"))?;
        serde_json::from_str::<Value>(&raw).map_err(|e| e.to_string())?
    };

    let session = DecisionSession::from_persisted_json(&saved)?;
    if session.state != SessionState::Committed || session.committed_plan_nodes.is_empty() {
        return Err(format!(
            "session '{}' must be in Committed state with non-empty nodes before execution (current state: {:?}, nodes: {})",
            session_id,
            session.state,
            session.committed_plan_nodes.len()
        ));
    }

    // 1. LIVE PRE-EXECUTION POLICY, RETRACTION, CAPACITY, & SCOPE GATE!
    // Catches strategies retracted via `ovo_experience_retract` between commit and execute
    // even when `ovo_session_observe` was NOT called in between!
    let live_lib = load_library(layout, None)?;
    let policy_violations = session.validate_committed_for_execution(&live_lib);
    if !policy_violations.is_empty() {
        let bad_nodes: Vec<String> = policy_violations
            .iter()
            .flat_map(|f| f.nodes.iter().cloned())
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect();
        let violation_json: Vec<Value> = policy_violations
            .iter()
            .map(|f| json!({"code": f.code, "nodes": f.nodes, "message": f.message}))
            .collect();
        let obs_facts = json!({
            "blocked_before_execution": true,
            "plan_version": session.plan_version,
            "policy_violations": violation_json,
        });
        let updated_lineage = session_observe_impl(
            layout,
            session_id,
            &obs_facts,
            BTreeMap::new(),
            BTreeSet::new(),
            BTreeSet::new(),
            vec![],
            bad_nodes.clone(),
            vec![],
            vec![],
            vec![],
            "pre-execution policy/retraction gate blocked stale committed plan",
        )?;
        return Ok(json!({
            "ok": false,
            "blocked_before_execution": true,
            "session_id": session_id,
            "executed_plan_version": session.plan_version,
            "needs_replan": true,
            "policy_violations": violation_json,
            "breached_or_failed_nodes": bad_nodes,
            "dag_outcomes": [],
            "session": updated_lineage,
        }));
    }

    let default_ts_path = layout.home.join("trust-store.json");
    let trust_store_opt: Option<TrustStore> = if default_ts_path.is_file() {
        fs::read_to_string(&default_ts_path)
            .ok()
            .and_then(|s| serde_json::from_str::<Value>(&s).ok())
            .and_then(|v| TrustStore::from_json(&v).ok())
    } else {
        None
    };

    let plan_ver = session.plan_version;
    let sid_owned = session.session_id.clone();
    let shared_receipt_digests: Arc<Mutex<BTreeMap<String, String>>> =
        Arc::new(Mutex::new(BTreeMap::new()));
    let mut dag_nodes: Vec<DagNode> = Vec::with_capacity(session.committed_plan_nodes.len());

    for node in &session.committed_plan_nodes {
        let n_clone = node.clone();
        let runtime_in = node_inputs.get(&node.id).cloned().unwrap_or_else(|| json!({}));
        let effective_in = merge_node_inputs(&n_clone, &runtime_in);
        let n_auth = auth_bundles.get(&node.id).cloned();
        let ts_clone = trust_store_opt.clone();
        let sub_layout = layout.clone();
        let layout_home = layout.home.clone();
        let sid_c = sid_owned.clone();
        let digests_ref = Arc::clone(&shared_receipt_digests);

        dag_nodes.push(DagNode {
            id: node.id.clone(),
            depends_on: node.depends_on.clone(),
            condition_met: true,
            run: Box::new(move || {
                // 2. STRICT EXECUTION CLASSIFICATION & TOOL REGISTRY LOOKUP (ZERO KEYWORD GUESSING!)
                let exec_kind = n_clone
                    .execution_kind
                    .as_deref()
                    .unwrap_or("rust_tool");
                match exec_kind {
                    "host_step" => {
                        return Err(format!(
                            "PENDING_HOST_ACTION: node '{}' ('{}') is delegated to Host AI and has no verified completion receipt yet",
                            n_clone.id, n_clone.action
                        ));
                    }
                    "human_step" => {
                        return Err(format!(
                            "PENDING_HUMAN_ACTION: node '{}' ('{}') requires explicit human execution and signoff",
                            n_clone.id, n_clone.action
                        ));
                    }
                    "unsupported" => {
                        return Err(format!(
                            "UNSUPPORTED_ACTION: node '{}' ('{}') is marked unsupported and cannot be executed",
                            n_clone.id, n_clone.action
                        ));
                    }
                    "rust_tool" => {}
                    other => {
                        return Err(format!(
                            "UNSUPPORTED_ACTION: node '{}' has unknown execution_kind '{}' (expected rust_tool|host_step|human_step|unsupported)",
                            n_clone.id, other
                        ));
                    }
                }

                let spec_opt = resolve_tool_spec(&n_clone);
                let is_ext_write = is_external_write_action(&n_clone, spec_opt);

                // External writes MUST fail closed on missing Ed25519 TrustStore BEFORE anything else!
                if is_ext_write {
                    let Some(ts) = ts_clone.as_ref() else {
                        return Err(format!(
                            "UNAUTHORIZED_EXTERNAL_WRITE: node '{}' ('{}') requires $OVO_HOME/trust-store.json Ed25519 trust root",
                            n_clone.id, n_clone.action
                        ));
                    };
                    let Some(bundle) = n_auth.as_ref() else {
                        return Err(format!(
                            "UNAUTHORIZED_EXTERNAL_WRITE: node '{}' ('{}') missing auth_bundles['{}'] Ed25519 receipt",
                            n_clone.id, n_clone.action, n_clone.id
                        ));
                    };
                    let req_d = &bundle["request"];
                    let rcp_d = &bundle["receipt"];
                    let req = AuthorizationRequest {
                        action: req_d.get("action").and_then(Value::as_str).unwrap_or(&n_clone.action).into(),
                        target: req_d.get("target").and_then(Value::as_str).unwrap_or(&n_clone.subject).into(),
                        amount_minor: req_d.get("amount_minor").and_then(Value::as_i64).unwrap_or(0) as i128,
                        currency: req_d.get("currency").and_then(Value::as_str).unwrap_or("USD").into(),
                        expires_at: req_d.get("expires_at").and_then(Value::as_str).unwrap_or("").into(),
                        payload_digest: req_d.get("payload_digest").and_then(Value::as_str).unwrap_or("").into(),
                        nonce: req_d.get("nonce").and_then(Value::as_str).unwrap_or("").into(),
                    };
                    let rcp = AuthorizationReceipt {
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
                    let now = utc_now_iso8601();
                    let mut gate = load_auth_gate(&sub_layout);
                    if let Err(reasons) = gate.verify_write_with_trust_store(&req, &rcp, ts, &now, true) {
                        return Err(format!(
                            "UNAUTHORIZED_EXTERNAL_WRITE on '{}': {}",
                            n_clone.id,
                            reasons.join("; ")
                        ));
                    }
                    if !req.nonce.is_empty() {
                        gate.consume_nonce(&req.nonce);
                        save_auth_gate(&sub_layout, &gate)?;
                    }
                }

                let Some(spec) = spec_opt else {
                    return Err(format!(
                        "UNSUPPORTED_ACTION: node '{}' action '{}' (tool={:?}) does not match any registered tool in TOOL_REGISTRY; bind 'tool' to an exact registered tool ID or set execution_kind='host_step'|'human_step'",
                        n_clone.id, n_clone.action, n_clone.tool
                    ));
                };

                // Collect verified upstream receipt digests for deterministic dependency-aware idempotency!
                let upstream_digests: BTreeMap<String, String> = {
                    let guard = digests_ref.lock().unwrap();
                    n_clone
                        .depends_on
                        .iter()
                        .filter_map(|dep| guard.get(dep).map(|d| (dep.clone(), d.clone())))
                        .collect()
                };

                let action_key = compute_node_action_key(
                    &sid_c,
                    &n_clone,
                    spec.id,
                    &effective_in,
                    &upstream_digests,
                );
                let owner_info = json!({
                    "owner_pid": std::process::id(),
                    "session_id": sid_c,
                    "node_id": n_clone.id,
                    "tool": spec.id,
                    "started_at": utc_now_iso8601(),
                });

                // 3. ATOMIC CLAIM-BEFORE-EXECUTE IDEMPOTENCY LOCK!
                #[cfg(unix)]
                let db = ovo_engine::SqliteStore::open(&layout_home.join("ovo-state.db"))?;

                let wait_deadline = Instant::now() + Duration::from_secs(6);
                loop {
                    let now = utc_now_iso8601();
                    #[cfg(unix)]
                    let claim_res = db.claim_idempotency_execution(
                        &action_key,
                        &n_clone.id,
                        &owner_info,
                        is_ext_write,
                        &now,
                    )?;
                    #[cfg(not(unix))]
                    let claim_res = fs_idempotency::claim(&layout_home, &action_key, &owner_info)?;

                    #[cfg(unix)]
                    match claim_res {
                        ovo_engine::IdempotencyClaim::Acquired => break,
                        ovo_engine::IdempotencyClaim::AlreadyCommitted(prev_receipt) => {
                            let r_dig = sha256_prefixed(canonical_json(&prev_receipt).as_bytes());
                            digests_ref.lock().unwrap().insert(n_clone.id.clone(), r_dig);
                            return Ok(json!({
                                "status": "SKIPPED_IDEMPOTENT",
                                "already_executed": true,
                                "action_key": action_key,
                                "node_id": n_clone.id,
                                "tool": spec.id,
                                "cached_receipt": prev_receipt,
                            }));
                        }
                        ovo_engine::IdempotencyClaim::BlockedReconcile(rec) => {
                            return Err(format!(
                                "BLOCKED_RECONCILE_REQUIRED: node '{}' ({}) has uncertain external receipt ({}); blind retry forbidden",
                                n_clone.id, action_key, rec
                            ));
                        }
                        ovo_engine::IdempotencyClaim::InFlightByPeer(_) => {
                            if Instant::now() >= wait_deadline {
                                return Err(format!(
                                    "BLOCKED_RECONCILE_REQUIRED: node '{}' ({}) remained InFlight in another process past timeout; duplicate run refused",
                                    n_clone.id, action_key
                                ));
                            }
                            std::thread::sleep(Duration::from_millis(12));
                        }
                    }

                    #[cfg(not(unix))]
                    match claim_res {
                        fs_idempotency::FsClaim::Acquired => break,
                        fs_idempotency::FsClaim::AlreadyCommitted(prev_receipt) => {
                            let r_dig = sha256_prefixed(canonical_json(&prev_receipt).as_bytes());
                            digests_ref.lock().unwrap().insert(n_clone.id.clone(), r_dig);
                            return Ok(json!({
                                "status": "SKIPPED_IDEMPOTENT",
                                "already_executed": true,
                                "action_key": action_key,
                                "node_id": n_clone.id,
                                "tool": spec.id,
                                "cached_receipt": prev_receipt,
                            }));
                        }
                        fs_idempotency::FsClaim::BlockedReconcile(rec) => {
                            return Err(format!(
                                "BLOCKED_RECONCILE_REQUIRED: node '{}' ({}) has uncertain external receipt ({}); blind retry forbidden",
                                n_clone.id, action_key, rec
                            ));
                        }
                        fs_idempotency::FsClaim::InFlightByPeer(_) => {
                            if Instant::now() >= wait_deadline {
                                return Err(format!(
                                    "BLOCKED_RECONCILE_REQUIRED: node '{}' ({}) remained InFlight in another process past timeout; duplicate run refused",
                                    n_clone.id, action_key
                                ));
                            }
                            std::thread::sleep(Duration::from_millis(12));
                        }
                    }
                }

                // 4. EXECUTE REGISTERED DOMAIN TOOL & VERIFY DELIVERABLES!
                let exec_result = execute_registered_tool(spec, &n_clone, &effective_in, ts_clone.as_ref());
                let (out, artifacts) = match exec_result {
                    Ok(pair) => pair,
                    Err(err_msg) => {
                        let fail_now = utc_now_iso8601();
                        #[cfg(unix)]
                        let _ = db.release_idempotency_failure(
                            &action_key,
                            &n_clone.id,
                            is_ext_write,
                            &err_msg,
                            &fail_now,
                        );
                        #[cfg(not(unix))]
                        let _ = fs_idempotency::release_failure(
                            &layout_home,
                            &action_key,
                            is_ext_write,
                            &err_msg,
                            &fail_now,
                        );
                        return Err(err_msg);
                    }
                };

                let now = utc_now_iso8601();
                let receipt = json!({
                    "action_key": action_key,
                    "session_id": sid_c,
                    "plan_version": plan_ver,
                    "node_id": n_clone.id,
                    "tool": spec.id,
                    "executed_at": now,
                    "artifacts": artifacts,
                    "result": out,
                });
                let r_dig = sha256_prefixed(canonical_json(&receipt).as_bytes());
                digests_ref.lock().unwrap().insert(n_clone.id.clone(), r_dig);

                #[cfg(unix)]
                {
                    db.transaction(|tx| {
                        tx.record_idempotency(&action_key, &n_clone.id, "Committed", &receipt, &now)?;
                        for sid_card in &n_clone.strategy_ids {
                            tx.insert_decision(
                                &sid_c,
                                "executed_node",
                                Some(sid_card),
                                "Committed",
                                &receipt,
                                &now,
                            )?;
                        }
                        Ok(())
                    })?;
                }
                #[cfg(not(unix))]
                {
                    fs_idempotency::commit(&layout_home, &action_key, &receipt)?;
                }
                Ok(receipt)
            }),
        });
    }

    let outcomes: Vec<NodeOutcome> = run_dag(dag_nodes, 4, Arc::new(AtomicBool::new(false)));

    // 5. CLOSED-LOOP OUTCOME EVALUATION: detect failed/unsupported nodes OR `stop_if` breaches!
    let mut breached_nodes: Vec<String> = Vec::new();
    let mut pending_external_nodes: Vec<String> = Vec::new();
    for o in &outcomes {
        if o.status == "PENDING_HOST_ACTION" || o.status == "PENDING_HUMAN_ACTION" {
            pending_external_nodes.push(o.id.clone());
        } else if o.status != "PASS" {
            breached_nodes.push(o.id.clone());
        }
    }
    for node in &session.committed_plan_nodes {
        let stop_key = node.stop_if.trim();
        if !stop_key.is_empty() {
            let triggered = observed_metrics
                .get(stop_key)
                .and_then(Value::as_bool)
                .unwrap_or(false)
                || observed_metrics
                    .get(&node.id)
                    .and_then(|m| m.get("stop_triggered"))
                    .and_then(Value::as_bool)
                    .unwrap_or(false);
            if triggered && !breached_nodes.contains(&node.id) {
                breached_nodes.push(node.id.clone());
            }
        }
    }

    let (needs_replan, updated_lineage) = if !breached_nodes.is_empty() {
        let obs_facts = json!({
            "execution_plan_version": plan_ver,
            "breached_or_failed_nodes": breached_nodes,
            "observed_metrics": observed_metrics,
        });
        let lin = session_observe_impl(
            layout,
            session_id,
            &obs_facts,
            BTreeMap::new(),
            BTreeSet::new(),
            BTreeSet::new(),
            vec![],
            breached_nodes.clone(),
            vec![],
            vec![],
            vec![],
            "automatic execution DAG feedback triggered dynamic invalidation",
        )?;
        (true, lin)
    } else {
        (false, session.lineage_json())
    };

    let all_ok = outcomes.iter().all(|o| o.status == "PASS") && !needs_replan;
    Ok(json!({
        "ok": all_ok,
        "session_id": session_id,
        "executed_plan_version": plan_ver,
        "needs_replan": needs_replan,
        "pending_external_nodes": pending_external_nodes,
        "breached_or_failed_nodes": breached_nodes,
        "dag_outcomes": outcomes.iter().map(NodeOutcome::to_json).collect::<Vec<_>>(),
        "session": updated_lineage,
    }))
}

#[cfg(test)]
mod tests {
    use super::fs_idempotency::{self, FsClaim};
    use serde_json::json;
    use std::sync::{Arc, Barrier};

    #[test]
    fn cross_platform_fs_idempotency_allows_exactly_one_concurrent_winner() {
        let dir = std::env::temp_dir().join(format!(
            "ovo_fs_idem_test_{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let barrier = Arc::new(Barrier::new(8));
        let mut handles = Vec::new();
        for tid in 0..8 {
            let d = dir.clone();
            let b = Arc::clone(&barrier);
            handles.push(std::thread::spawn(move || {
                b.wait();
                matches!(
                    fs_idempotency::claim(&d, "sha256:concurrent-win-test", &json!({"tid": tid}))
                        .unwrap(),
                    FsClaim::Acquired
                )
            }));
        }
        let winners = handles
            .into_iter()
            .map(|h| h.join().unwrap())
            .filter(|won| *won)
            .count();
        assert_eq!(winners, 1, "exactly one thread must acquire atomic lockfile");

        fs_idempotency::commit(
            &dir,
            "sha256:concurrent-win-test",
            &json!({"status": "Committed", "val": 42}),
        )
        .unwrap();
        match fs_idempotency::claim(&dir, "sha256:concurrent-win-test", &json!({"tid": 99})).unwrap() {
            FsClaim::AlreadyCommitted(v) => assert_eq!(v["val"], 42),
            other => panic!("expected AlreadyCommitted, got {other:?}"),
        }
        let _ = std::fs::remove_dir_all(&dir);
    }
}
