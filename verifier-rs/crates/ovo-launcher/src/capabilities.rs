//! Honest capability & legacy-command coverage matrix (20 commands, 76 capabilities).
//! Never marks a capability `complete` when external environment/API/LLM/codec parity is missing.
use crate::compat::LEGACY_COMMANDS;
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::path::Path;

pub fn build_parity_report(inventory_path: &Path) -> Result<Value, String> {
    let raw = std::fs::read_to_string(inventory_path)
        .map_err(|e| format!("read {}: {e}", inventory_path.display()))?;
    let inv: Value = serde_json::from_str(&raw).map_err(|e| format!("parse inventory: {e}"))?;
    let caps = inv
        .get("capabilities")
        .and_then(Value::as_array)
        .ok_or("inventory.json missing capabilities array")?;

    let mut counts: BTreeMap<&str, usize> = BTreeMap::new();
    let mut rows: Vec<Value> = Vec::with_capacity(caps.len());

    for c in caps {
        let id = c.get("capability_id").and_then(Value::as_str).unwrap_or("");
        let product = c.get("product").and_then(Value::as_str).unwrap_or("");
        let name = c.get("name").and_then(Value::as_str).unwrap_or("");
        let (status, rust_surface, blocker) = classify_capability(id);
        *counts.entry(status).or_default() += 1;
        rows.push(json!({
            "capability_id": id,
            "product": product,
            "name": name,
            "status": status,
            "rust_surface": rust_surface,
            "remaining_gap": blocker,
        }));
    }

    let commands: Vec<Value> = LEGACY_COMMANDS
        .iter()
        .map(|cmd| {
            let (tier, note) = match *cmd {
                "askovo-mcp" | "growovo-mcp" | "verovo-mcp" | "folovo-mcp" | "resovo-mcp" | "adovo-mcp" => (
                    "dispatched_unified_mcp",
                    "Dispatches to pure-Rust 20-tool stdio MCP server (incl. full session open/check/commit/observe closed loop + catalog); per-product tool filtering & 6-host real handshake pending",
                ),
                "ovo-lab" | "ovo-content" | "ovo-eval" | "ovo-telemetry" => (
                    "dispatched_native_subset",
                    "Supports check-delivery / review-deck / parity / capabilities / version; full legacy flag matrix pending",
                ),
                "folovo" => (
                    "dispatched_native_subset",
                    "route, check-urls, export-html, export-deck, export-pdf, export-docx, export-pptx, review-deck",
                ),
                "vidovo" | "uep" | "360agent" => (
                    "dispatched_native_subset",
                    "plan-cut, project, reproject-frame, seam-score; 5.7K 60s hw codec & NLE project export pending",
                ),
                _ => (
                    "dispatched_native_subset",
                    "Core deterministic Rust kernel wired; full historical subcommand parity & live API adapters pending",
                ),
            };
            json!({"command": cmd, "status": tier, "note": note})
        })
        .collect();

    Ok(json!({
        "schema": "ovo.parity-report/1",
        "legacy_command_count": LEGACY_COMMANDS.len(),
        "capability_count": caps.len(),
        "capability_status_counts": counts,
        "legacy_commands": commands,
        "capabilities": rows,
        "external_gates_pending": [
            "Real host-LLM blind evaluations (70 paraphrase, 70 fact-flip, 40 contradiction, 50 new cards, 35 dynamic pivot, Core-35, 80 badcases)",
            "Vidovo 60s 5760x2880 -> 1920x1080 hardware VideoToolbox/GPU encode + Premiere/Resolve host readback",
            "Live platform API adapters (Meta/Google/TikTok/X/Shopify/Stripe/SMTP) with real authorized credentials",
            "5-platform bare-metal installer CI matrix (macOS arm64/x86_64, Linux x86_64/arm64, Windows x86_64)",
            "External HSM/KMS or org CA Ed25519 root key ceremony",
            "CJK TrueType font subsetting for native PDF visual rendering"
        ]
    }))
}

fn classify_capability(id: &str) -> (&'static str, &'static str, &'static str) {
    match id {
        // Family shared layer
        "LAB-C01" | "LAB-C02" | "LAB-C03" => (
            "rust_native_verified",
            "ovo-verify-core + ovo-verify-wasm + ovo verify",
            "",
        ),
        "LAB-C04" => (
            "rust_kernel_partial",
            "ovo-engine::delivery_gate (portable embedded 881 registry + recursive JSON Schema + stub guard) + ovo-folovo::deck_review",
            "Per-type semantic validators for 831 non-schema entries pending",
        ),
        "LAB-C05" => (
            "rust_native_verified",
            "ovo-engine::sqlite_store + WalLog + ArtifactStore",
            "Historical workspace migration tests pending",
        ),
        "LAB-C06" => (
            "rust_native_verified",
            "ovo-engine::auth (Ed25519 TrustStore + real UTC clock + persisted revocations/nonces/idempotency)",
            "External KMS/HSM key ceremony pending",
        ),
        "LAB-C07" => (
            "rust_kernel_partial",
            "ovo-engine::strategy (host-expanded retrieval + general negation + interval overlap + auto-invalidation) + experimental vector",
            "Learned dense embedding weights & real host blind eval pending",
        ),
        "LAB-C08" => (
            "rust_kernel_partial",
            "ovo-launcher::capabilities + ovo eval parity",
            "6-host x 7-MCP live handshake matrix pending",
        ),
        // Askovo
        "ASK-C01" | "ASK-C02" | "ASK-C03" | "ASK-C04" | "ASK-C05" | "ASK-C06" => (
            "rust_kernel_partial",
            "ovo-askovo (decompose + citation closure + 7-node chain)",
            "Full legacy CLI surface & live web/platform collectors pending",
        ),
        // Growovo
        "GRO-C01" | "GRO-C02" | "GRO-C03" | "GRO-C04" | "GRO-C05" => (
            "rust_kernel_partial",
            "ovo-growovo (183 cards + negation retrieval + preflight)",
            "Live channel adapters & owner-attested CDP execution pending",
        ),
        // Verovo
        "VER-C01" | "VER-C02" | "VER-C03" | "VER-C04" => (
            "rust_native_verified",
            "ovo-verovo (exact i128 minor units + streaming NDJSON close)",
            "",
        ),
        "VER-C05" | "VER-C06" | "VER-C07" | "VER-C08" | "VER-C09" | "VER-C10" => (
            "rust_kernel_partial",
            "ovo-verovo + ovo-verify-core::ledger/pool_settle",
            "Live billing API imports & full historical CLI flags pending",
        ),
        // Folovo
        "FOL-C01" | "FOL-C02" | "FOL-C03" => (
            "rust_native_verified",
            "ovo-folovo (multi-intent route + URL whitelist + HTML/deck)",
            "",
        ),
        "FOL-C04" | "FOL-C05" | "FOL-C06" => (
            "rust_kernel_partial",
            "ovo-folovo::deck_review + export_office (PDF/DOCX/PPTX)",
            "Browser-measured bounding boxes & CJK TTF subsetting for PDF pending",
        ),
        // Vidovo
        "VID-C01" | "VID-C02" => (
            "rust_kernel_partial",
            "ovo-vidovo (TimeBase + cut plan + spherical reproject + SLERP + PPM)",
            "5.7K 60s hardware decode/encode & audio-video sync pending",
        ),
        "VID-C03" | "VID-C04" | "VID-C05" | "VID-C06" => (
            "pending_external",
            "ovo-vidovo",
            "Requires native GPU/VideoToolbox codec pipeline, VLM provider, & Premiere/Resolve host readback",
        ),
        // Resovo
        "RES-C01" | "RES-C02" | "RES-C03" | "RES-C04" => (
            "rust_kernel_partial",
            "ovo-resovo (STALE_UPSTREAM DAG + checkpoint diff)",
            "Full experiment sandbox runner & legacy subcommands pending",
        ),
        // Adovo
        "ADV-C01" | "ADV-C02" | "ADV-C03" | "ADV-C05" | "ADV-C08" | "ADV-C09" => (
            "rust_kernel_partial",
            "ovo-adovo (parallel diagnostics + streaming audit + O(1) refund)",
            "Live platform API connectors & customer billing period L3 pending",
        ),
        "ADV-C12" => (
            "rust_kernel_partial",
            "ovo-adovo + ovo-engine::auth (Ed25519 TrustStore)",
            "Live ad-platform write gateway & external KMS root pending",
        ),
        _ => (
            "pending_port",
            "unmapped_in_v4_native",
            "Full product subcommand & domain logic port pending",
        ),
    }
}
