//! Honest 3+1 consolidated capability & legacy-command coverage matrix:
//! - Consolidates and deduplicates all 76 historical capabilities under the 4 canonical products:
//!   `adovo` (paid + organic + marketing copy), `verovo` (billing + CPAO + route-bench/content-audit + Proof Bundle),
//!   `resovo` (Research Kernel + buyer research spine + editorial/HTML/Office Deck compiler), and `vidovo` (spatial cinematography).
//! - Preserves all 20 legacy command entrypoints with explicit 3+1 forwarding metadata.
use crate::compat::LEGACY_COMMANDS;
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::path::Path;

pub const CANONICAL_PRODUCTS: &[&str] = &["adovo", "verovo", "resovo", "vidovo"];

const EMBEDDED_INVENTORY: &str = include_str!("../../../../contracts/capability-inventory.json");

pub fn build_parity_report_default() -> Result<Value, String> {
    build_parity_report_from_str(EMBEDDED_INVENTORY)
}

pub fn build_parity_report(inventory_path: &Path) -> Result<Value, String> {
    let raw = std::fs::read_to_string(inventory_path)
        .map_err(|e| format!("read {}: {e}", inventory_path.display()))?;
    build_parity_report_from_str(&raw)
}

pub fn build_parity_report_from_str(raw: &str) -> Result<Value, String> {
    let inv: Value = serde_json::from_str(raw).map_err(|e| format!("parse inventory: {e}"))?;
    let caps = inv
        .get("capabilities")
        .and_then(Value::as_array)
        .ok_or("inventory.json missing capabilities array")?;

    let mut counts: BTreeMap<&str, usize> = BTreeMap::new();
    let mut rows: Vec<Value> = Vec::with_capacity(caps.len());
    let mut dedup_map: BTreeMap<String, (String, String, &'static str, &'static str, Vec<String>)> =
        BTreeMap::new();

    for c in caps {
        let id = c.get("capability_id").and_then(Value::as_str).unwrap_or("");
        let legacy_product = c.get("product").and_then(Value::as_str).unwrap_or("");
        let name = c.get("name").and_then(Value::as_str).unwrap_or("");
        let (canonical_product, canonical_id, canonical_name, status, rust_surface, blocker) =
            classify_and_deduplicate_capability(id, name);
        *counts.entry(status).or_default() += 1;
        rows.push(json!({
            "capability_id": id,
            "legacy_product": legacy_product,
            "product": canonical_product,
            "canonical_product": canonical_product,
            "canonical_capability_id": canonical_id,
            "name": name,
            "status": status,
            "rust_surface": rust_surface,
            "remaining_gap": blocker,
        }));

        let entry = dedup_map.entry(canonical_id.to_string()).or_insert_with(|| {
            (
                canonical_product.to_string(),
                canonical_name.to_string(),
                status,
                rust_surface,
                Vec::new(),
            )
        });
        entry.4.push(id.to_string());
    }

    let mut dedup_by_product: BTreeMap<String, usize> = BTreeMap::new();
    let mut dedup_rows: Vec<Value> = Vec::with_capacity(dedup_map.len());
    for (cid, (prod, cname, status, surface, merged_from)) in dedup_map {
        *dedup_by_product.entry(prod.clone()).or_default() += 1;
        dedup_rows.push(json!({
            "canonical_capability_id": cid,
            "product": prod,
            "name": cname,
            "status": status,
            "rust_surface": surface,
            "merged_legacy_ids": merged_from,
        }));
    }

    let commands: Vec<Value> = LEGACY_COMMANDS
        .iter()
        .map(|cmd| {
            let (target_product, tier, note) = match *cmd {
                "adovo-mcp" | "growovo-mcp" => (
                    "adovo",
                    "rust_native_product_mcp",
                    "Forwards to canonical adovo-mcp pure-Rust stdio server (ovo_strategy_search + decision DAG + paid PACE + organic quota/DNC + marketing copy)",
                ),
                "resovo-mcp" | "askovo-mcp" | "folovo-mcp" => (
                    "resovo",
                    "rust_native_product_mcp",
                    "Forwards to canonical resovo-mcp pure-Rust stdio server (ovo_strategy_search + Research Kernel DAG + 7-node buyer research + editorial/HTML/Office Deck compiler)",
                ),
                "verovo-mcp" => (
                    "verovo",
                    "rust_native_product_mcp",
                    "Canonical verovo-mcp pure-Rust stdio server (exact i128 close + CPAO + route-bench + content-audit + unified Proof Bundle verifier)",
                ),
                "ovo-lab" | "ovo-content" | "ovo-eval" | "ovo-telemetry" => (
                    "verovo",
                    "rust_native_dispatched",
                    "Forwards check-delivery to verovo/ovo-engine, review-deck to resovo, and parity/capabilities to ovo-launcher",
                ),
                "folovo" | "askovo" | "resovo" => (
                    "resovo",
                    "rust_native_dispatched",
                    "Unified Resovo engine: Research Kernel + 7-node buyer study workspace + editorial project + HTML/PDF/DOCX/PPTX/Deck compiler & reviewer",
                ),
                "mkt" | "adovo" => (
                    "adovo",
                    "rust_native_dispatched",
                    "Unified Adovo engine: paid PACE diagnostics/audit/PDP/DNA/Geo-Holdout/FX/rebalance/console + organic search/quota/DNC/feasibility/postmortem + marketing copy compliance",
                ),
                "verovo" | "verovo-ledger" => (
                    "verovo",
                    "rust_native_dispatched",
                    "Unified Verovo engine: close, run-close, close-csv, close-stream, close-join, cpao, pool-settle, route-bench, content-audit, verify-proof, verify-delivery",
                ),
                "vidovo" | "uep" | "360agent" => (
                    "vidovo",
                    "rust_native_dispatched",
                    "Independent Vidovo creator engine (with internal uep): vidovo mcp, VideoToolbox MP4 probe/render/segmented-resume, FCPXML/Premiere/CapCut export & readback",
                ),
                _ => ("verovo", "rust_native_dispatched", "Pure-Rust native entrypoint"),
            };
            json!({
                "command": cmd,
                "forwards_to": target_product,
                "status": tier,
                "note": note,
            })
        })
        .collect();

    Ok(json!({
        "schema": "ovo.parity-report/1",
        "architecture": "3+1",
        "canonical_products": CANONICAL_PRODUCTS,
        "legacy_command_count": LEGACY_COMMANDS.len(),
        "capability_count": caps.len(),
        "deduplicated_capability_count": dedup_rows.len(),
        "deduplicated_by_product": dedup_by_product,
        "capability_status_counts": counts,
        "legacy_commands": commands,
        "deduplicated_capabilities": dedup_rows,
        "capabilities": rows,
        "external_gates_pending": [
            "Live third-party platform API credentials (Meta/Google/TikTok/X/Shopify/Stripe/SMTP) & customer L3 billing period",
            "6 external desktop/CLI Host apps (Claude Code, Cursor, Codex, Kimi Code, Antigravity, Claude Desktop) live GUI handshake matrix",
            "5-platform clean bare-metal CI runners (macOS x86_64, Linux x86_64/arm64, Windows x86_64; macOS arm64 verified locally)",
            "External HSM/KMS or org CA Ed25519 root key ceremony & Adobe Premiere/DaVinci Resolve GUI host import",
            "CJK TrueType font subsetting for visual PDF glyph embedding"
        ]
    }))
}

fn classify_and_deduplicate_capability<'a>(
    id: &'a str,
    fallback_name: &'a str,
) -> (&'static str, &'a str, &'a str, &'static str, &'static str, &'static str) {
    match id {
        // Deduplicated cross-product & growth overlaps -> canonical 4 products:
        "ADV-C08" | "GRO-C01" | "LAB-C01" => (
            "adovo",
            "ADOVO-STRAT-01",
            "全渠道增长策略组合与溯源",
            "rust_native_verified",
            "ovo-adovo + ovo-engine (360-card 4-domain strategy search + session DAG + Askovo pain projection)",
            "",
        ),
        "GRO-C10" | "FOL-C10" => (
            "adovo",
            "ADOVO-CYCLE-01",
            "持续增长与内容托管周期治理",
            "rust_native_verified",
            "ovo-adovo::organic + marketing_copy (cycle-feasibility + cycle-postmortem + retainer cadence planner)",
            "",
        ),
        "FOL-C07" | "LAB-C04" => (
            "adovo",
            "ADOVO-COPY-01",
            "多平台营销文案与落地页合规适配",
            "rust_native_verified",
            "ovo-adovo::marketing_copy (11-channel copy adaptation + URL whitelist + landing-page compliance gate)",
            "",
        ),
        "ADV-C11" => (
            "verovo",
            "VEROVO-PROOF-01",
            "统一对外 Proof Bundle 导出与离线核验",
            "rust_native_verified",
            "ovo-verovo::verify_proof_bundle_path + ovo-engine::proof_export + ovo-verify-wasm",
            "",
        ),
        "VER-C03" | "LAB-C03" => (
            "verovo",
            "VEROVO-CPAO-01",
            "全成本 CPAO 与三层净毛利归因核算",
            "rust_native_verified",
            "ovo-verovo::compute_full_cost_cpao (adovo.media-spend/1 + ovo.execution-usage/1 + >=70% margin floor)",
            "",
        ),
        "VER-C04" | "LAB-C05" => (
            "verovo",
            "VEROVO-BENCH-01",
            "零买榜费工具/模型路由优选与 AI 成本优化",
            "rust_native_verified",
            "ovo-verovo::evaluate_route_bench (exact i128 CPAO & verified acceptance ranking)",
            "",
        ),
        "VER-C05" => (
            "verovo",
            "VEROVO-CONTENT-01",
            "AI 内容因果价值与反作弊解耦审计",
            "rust_native_verified",
            "ovo-verovo::audit_content_value (Availability -> Causal Influence -> Verified Outcome)",
            "",
        ),
        "ASK-C10" | "FOL-C01" => (
            "resovo",
            "RESOVO-INTEL-01",
            "多源行业信号采集与持续情报简报",
            "rust_native_verified",
            "ovo-resovo::market (build_intel_delta + source-family triangulation)",
            "",
        ),
        "FOL-C04" | "LAB-C02" => (
            "resovo",
            "RESOVO-PUB-04",
            "实证研究到深度长文与公众号编译",
            "rust_native_verified",
            "ovo-resovo::publish (tiered evidence floor + host-context/2 revision gate + HTML export)",
            "",
        ),
        "FOL-C05" | "LAB-C07" => (
            "resovo",
            "RESOVO-PUB-05",
            "个人风格与 Taste/Voice 版本一致性写作",
            "rust_native_verified",
            "ovo-resovo::publish (check_draft_hygiene + direct-polish numeric parity)",
            "",
        ),
        "LAB-C06" | "LAB-C08" => (
            "resovo",
            "RESOVO-HOST-01",
            "宿主 AI 自主策略发现与四域能力编排",
            "rust_native_verified",
            "ovo-engine + ovo-launcher (ovo_strategy_search + ovo_session_execute 3+1 DAG)",
            "",
        ),

        // Remaining Adovo capabilities (Paid PACE + Organic GTM)
        "ADV-C01" | "ADV-C02" | "ADV-C03" | "ADV-C04" | "ADV-C05" | "ADV-C06" | "ADV-C07" | "ADV-C09" | "ADV-C10" => (
            "adovo",
            id,
            fallback_name,
            "rust_native_verified",
            "ovo-adovo (PACE parallel diagnostics + multi-currency audit + PDP/DNA gates + Geo-Holdout + explicit FX + console)",
            "",
        ),
        "ADV-C12" => (
            "adovo",
            id,
            fallback_name,
            "rust_local_complete_external_api_gated",
            "ovo-adovo::execute_controlled_rebalance + ovo-engine::auth (Ed25519 TrustStore + PDP stock/ROAS gate)",
            "Live Meta/Google/TikTok ad-platform write API mutation & customer L3 billing period",
        ),
        "GRO-C05" | "GRO-C06" | "GRO-C07" | "GRO-C08" | "GRO-C09" => (
            "adovo",
            id,
            fallback_name,
            "rust_native_verified",
            "ovo-adovo::organic (account-quotas policy + 2-pass DNC winback + funnel/activation/agent-dist)",
            "",
        ),
        "GRO-C02" | "GRO-C03" | "GRO-C04" => (
            "adovo",
            id,
            fallback_name,
            "rust_local_complete_external_api_gated",
            "ovo-adovo::organic (preflight wave dedupe + X link/quota guard + Ed25519 write gate)",
            "Live X/Reddit/Discord/SMTP outbound send & owner-attested CDP browser window require live credentials",
        ),

        // Remaining Verovo capabilities
        "VER-C01" | "VER-C02" | "VER-C06" | "VER-C07" | "VER-C08" | "VER-C09" | "VER-C10" => (
            "verovo",
            id,
            fallback_name,
            "rust_native_verified",
            "ovo-verovo (exact i128 multi-currency streaming close & 410k row-by-row join + pool-settle + Proof Bundle verifier)",
            "",
        ),

        // Remaining Resovo capabilities (Research Kernel + Askovo spine + Folovo Deck/Office)
        "RES-C01" | "RES-C02" | "RES-C03" | "RES-C04" | "RES-C05" | "RES-C06" | "RES-C07" | "RES-C08" | "RES-C09" | "RES-C10" => (
            "resovo",
            id,
            fallback_name,
            "rust_native_verified",
            "ovo-resovo (persisted Research Kernel + STALE_UPSTREAM signoff-clearing DAG + episode budget + L1-L4 Ed25519 release-gate)",
            "",
        ),
        "ASK-C01" | "ASK-C02" | "ASK-C05" | "ASK-C07" | "ASK-C08" | "ASK-C09" => (
            "resovo",
            id,
            fallback_name,
            "rust_native_verified",
            "ovo-resovo::market (persisted study workspace + orthogonal E5 qualification + E1+ evidence-gap halt + 7-node spine + PSM/MVP/churn)",
            "",
        ),
        "ASK-C03" | "ASK-C04" | "ASK-C06" => (
            "resovo",
            id,
            fallback_name,
            "rust_local_complete_external_api_gated",
            "ovo-resovo::market (deterministic triangulation & boundary audit complete)",
            "Live external web/platform collection & live participant interviews require authorized external sessions",
        ),
        "FOL-C02" | "FOL-C03" | "FOL-C06" | "FOL-C08" | "FOL-C09" => (
            "resovo",
            id,
            fallback_name,
            "rust_native_verified",
            "ovo-resovo::publish + deck_review + export_office (editorial project + polish parity + HTML/PDF/DOCX/PPTX + ovo.deck-review/1)",
            "",
        ),

        // Vidovo independent creator track
        "VID-C02" | "VID-C03" | "VID-C04" | "VID-C05" | "VID-C06" => (
            "vidovo",
            id,
            fallback_name,
            "rust_native_verified",
            "ovo-vidovo (AVFoundation/VideoToolbox hardware MP4 probe & SIMD SLERP 360->1080p transcode + segmented resume + FCPXML/Premiere/CapCut)",
            "",
        ),
        "VID-C01" => (
            "vidovo",
            id,
            fallback_name,
            "rust_local_complete_external_api_gated",
            "ovo-vidovo (deterministic cut planner, seam scorer, & camera trajectory projection)",
            "External VLM visual scene-understanding provider & dual-human Gold Set external gate",
        ),
        _ => (
            "verovo",
            id,
            fallback_name,
            "pending_port",
            "unmapped_in_v4_native",
            "Unmapped capability ID",
        ),
    }
}
