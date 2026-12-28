//! Unified 3+1 CLI Grammar & Dialect Alias Normalizer (`ovo.family-cli-grammar/1`).
//!
//! Ensures `ovo <product> <group> <action>` and symlinked binaries (`adovo`, `resovo`,
//! `verovo`, `vidovo`, `mkt`, `askovo`, `folovo`, `verovo-ledger`, `uep`, `360agent`)
//! share the exact same 7-10 top-level domain groups and dialect aliases as the Python
//! CLIs, while keeping 100% of existing native flat subcommands working unchanged.

pub enum PreprocessOutcome {
    HandledHelp(String),
    Normalized(Vec<String>),
}

pub fn product_top_help(product: &str, prog: &str) -> String {
    match product {
        "adovo" => format!(
            "usage: {prog} <group> <action> [options]\n\n\
             Adovo — Full-Channel Commercial Growth Engine (Paid + Organic/Outbound + Creative + Net-Profit Ledger)\n\n\
             Core Domain Groups:\n  \
               audit       Pre-spend readiness (`readiness`), URL probe (`url`), PDP match (`match`) & bleed (`bleed`)\n  \
               creative    Sync Resovo pain spine (`angles`), copy/lander drafts (`draft`), DNA check (`check`)\n  \
               paid        Channel strategy (`strategy`), Hamilton pacing (`sandbox`), POAS `rebalance`\n  \
               organic     Audit-first `outreach`, social `post`/`reply`, account `quota`, `queue` & `crm`\n  \
               mandate     Capital & account ceilings, `verify` & Agent `inbox`\n  \
               ledger      3-tier reconciliation (`reconcile`), `geo-lift`, `fx` & `export-proof`\n\n\
             Guided Workflows & Console:\n  \
               pilot | serve | status | demo\n"
        ),
        "resovo" => format!(
            "usage: {prog} <group> <action> [options]\n\n\
             Resovo — Unified Empirical Research, Scientific Kernel & Knowledge/Deck Workbench\n\n\
             Core Domain Groups:\n  \
               audit       Zero-login evidence hygiene & pre-decision checkup (`readiness`)\n  \
               plan        Hamilton exact-integer 1-30 day study quota & power-floor sandbox\n  \
               market      Buyer research: `collect`, `watch`, 7-node `chain`, `validate`, `portfolio`, `handoff`\n  \
               science     Academic continuity: `discover`, `progress`, `memory`, `provenance`, `handoff`, `fact-pack`\n  \
               publish     Signal `signal`, editorial `polish`, long-form `article` & HTML `deck` review\n  \
               ledger      7-primitive store: `record`, `sync`, `diff`, `checkpoint`, `receipt`, `refs`\n  \
               gate        Graded L1-L4 release `check`, human `inbox`, Ed25519 `signoff` & `episode`\n\n\
             Workspace & Console:\n  \
               init | import | serve | status\n"
        ),
        "verovo" => format!(
            "usage: {prog} <group> <action> [options]\n\n\
             Verovo — AI Economic Verification, Buyer Ledger & Zero-Payola Directory\n\n\
             Core Domain Groups:\n  \
               check       30s local AI telemetry checkup (`scan`, `recount`, `drilldown`, `share`)\n  \
               ledger      Unified buyer billing ledger & period `close`, `reconcile`, `dispute`\n  \
               cpao        Verified outcome full-cost `eval`, `drivers`, `delivery` & `human-baseline`\n  \
               proof       Offline `ovo.proof/1` `verify`, `export` & reproducible packs\n  \
               bench       Zero-payola `route` (`route-bench`), `content` (`content-audit`) & `pool-settle`\n  \
               optimize    Evidence-backed cost/routing proposals & budget monitors\n\n\
             Console & Diagnostics:\n  \
               serve | demo | dev\n"
        ),
        "vidovo" => format!(
            "usage: {prog} <command> [subcommand] [options]\n\n\
             Vidovo — Spatial Cinematography & Intelligent Editing Track (UEP Internalized)\n\n\
             Creator Workflow Commands:\n  \
               inspect     Probe MP4/360 media codecs, projection & spatial metadata (`probe`)\n  \
               triage      Dirty-footage grading, cover frame extraction & audio cleanup\n  \
               highlight   Panoramic & planar highlight discovery\n  \
               edit        Cut planning (`plan-cut`), frame/MP4 spatial reprojection & segmented render\n  \
               project     Headless NLE project interop (`convert`/`export`, `validate`, `receipt`; internalizes `uep`)\n  \
               qc          Deterministic delivery QC & panoramic `seam-score`\n\n\
             Workbench & Diagnostics:\n  \
               serve | doctor | bench | mcp\n"
        ),
        _ => format!("usage: {prog} --help\n"),
    }
}

fn map_grouped(product: &str, group: &str, sub: &str, tail: &[String]) -> Option<&'static str> {
    match (product, group, sub) {
        // Adovo 9-group -> Rust native subcommands
        ("adovo", "audit", "readiness" | "signals") => Some("run-audit"),
        ("adovo", "audit", "url") => Some("check-urls"),
        ("adovo", "audit", "match") => Some("pdp-gate"),
        ("adovo", "audit", "bleed") => Some("diagnose"),
        ("adovo", "creative", "angles") => Some("project-angles"),
        ("adovo", "creative", "check") => Some("check-dna"),
        ("adovo", "creative", "draft") => Some("adapt"),
        ("adovo", "creative", "lander-brief") => Some("landing-gate"),
        ("adovo", "paid", "strategy" | "playbook") => Some("strategy-search"),
        ("adovo", "paid", "rebalance" | "apply-rebalance") => Some("rebalance"),
        ("adovo", "organic", "outreach") => Some("preflight"),
        ("adovo", "organic", "post" | "reply") => Some("check-content"),
        ("adovo", "organic", "quota") => Some("quota-check"),
        ("adovo", "organic", "queue") => Some("cycle-check"),
        ("adovo", "organic", "crm") => Some("winback"),
        ("adovo", "mandate", "verify") => Some("python-mandate-status"),
        ("adovo", "ledger", "reconcile") => Some("python-reconcile"),
        ("adovo", "ledger", "profit-signals") => Some("python-profit-signals"),
        ("adovo", "ledger", "geo-lift" | "geo-holdout") => Some("geo-holdout"),
        ("adovo", "ledger", "fx" | "fx-consolidate") => Some("fx-consolidate"),
        ("adovo", "ledger", "export-proof") => Some("export-proof"),

        // Resovo 9-group -> Rust native subcommands
        ("resovo", "audit", "readiness" | "file") => Some("check-hygiene"),
        ("resovo", "plan", "sandbox") => Some("episode-budget"),
        ("resovo", "market", "init") => Some("study-init"),
        ("resovo", "market", "collect") => Some("add-source"),
        ("resovo", "market", "watch") => Some("intel-delta"),
        ("resovo", "market", "chain") => Some("chain"),
        ("resovo", "market", "validate") => Some("pricing"),
        ("resovo", "market", "handoff") => Some("deliver-formal"),
        ("resovo", "science", "progress") => Some("checkpoint-progress"),
        ("resovo", "science", "handoff") => Some("handoff"),
        ("resovo", "science", "fact-pack") => Some("fact-pack"),
        ("resovo", "publish", "signal") => Some("add-signal"),
        ("resovo", "publish", "polish") => Some("polish-parity"),
        ("resovo", "publish", "article") => Some("export-html"),
        ("resovo", "publish", "deck") => {
            if tail.iter().any(|a| a == "--out") {
                Some("export-deck")
            } else {
                Some("review-deck")
            }
        }
        ("resovo", "ledger", "record") => Some("upsert-claim"),
        ("resovo", "ledger", "sync") => Some("propagate"),
        ("resovo", "ledger", "impact") => Some("python-impact"),
        ("resovo", "ledger", "diff") => Some("diff-checkpoints"),
        ("resovo", "ledger", "checkpoint") => Some("save-checkpoint"),
        ("resovo", "ledger", "refs") => Some("check-urls"),
        ("resovo", "gate", "check") => Some("release-gate"),
        ("resovo", "gate", "approve") => Some("approve"),
        ("resovo", "gate", "episode") => Some("episode-budget"),

        // Verovo 8-group -> Rust native subcommands
        ("verovo", "check", "scan" | "recount") => Some("close-stream"),
        ("verovo", "ledger", "close") => {
            if tail.iter().any(|a| a == "--usage") {
                Some("close-join")
            } else {
                Some("run-close")
            }
        }
        ("verovo", "ledger", "reconcile") => Some("close"),
        ("verovo", "ledger", "recalculate-period") => Some("python-recalculate-period"),
        ("verovo", "cpao", "eval") => Some("cpao"),
        ("verovo", "cpao", "delivery") => Some("verify-delivery"),
        ("verovo", "proof", "verify") => Some("verify-proof"),
        ("verovo", "proof", "export") => Some("export-proof"),
        ("verovo", "bench", "route") => Some("route-bench"),
        ("verovo", "bench", "content") => Some("content-audit"),
        ("verovo", "bench", "pool-settle") => Some("pool-settle"),

        // Vidovo 7-group -> Rust native subcommands
        ("vidovo", "inspect", "media" | "probe") => Some("probe-mp4"),
        ("vidovo", "edit", "run" | "plan") => Some("plan-cut"),
        ("vidovo", "edit", "render") => Some("render-mp4"),
        ("vidovo", "project", "export" | "convert") => Some("export-nle"),
        ("vidovo", "project", "validate" | "verify") => Some("verify-nle"),
        ("vidovo", "qc", "seam-score") => Some("seam-score"),
        _ => None,
    }
}

fn map_top_dialect_alias(product: &str, head: &str) -> Option<&'static str> {
    match (product, head) {
        // Python -> Rust dialect parity on Adovo
        ("adovo", "audit" | "checkup") => Some("run-audit"),
        ("adovo", "check-match") => Some("pdp-gate"),
        ("adovo", "geo-lift") => Some("geo-holdout"),
        ("adovo", "multi-market") => Some("fx-consolidate"),
        ("adovo", "probe-url") => Some("check-urls"),
        ("adovo", "reconcile") => Some("python-reconcile"),
        ("adovo", "apply-impact") => Some("python-apply-impact"),

        // Python -> Rust dialect parity on Resovo
        ("resovo", "audit") => Some("check-hygiene"),
        ("resovo", "plan" | "study-plan") => Some("episode-budget"),
        ("resovo", "gate") => Some("release-gate"),
        ("resovo", "references") => Some("check-urls"),
        ("resovo", "impact") => Some("python-impact"),

        // Python -> Rust dialect parity on Verovo
        ("verovo", "verify") => Some("verify-proof"),
        ("verovo", "delivery") => Some("verify-delivery"),
        ("verovo", "recalculate-period") => Some("python-recalculate-period"),

        // Python -> Rust dialect parity on Vidovo
        ("vidovo", "probe") => Some("probe-mp4"),
        _ => None,
    }
}

fn is_pure_group(product: &str, head: &str) -> bool {
    matches!(
        (product, head),
        ("adovo", "creative" | "paid" | "organic" | "mandate" | "ledger")
            | ("resovo", "market" | "science" | "publish" | "ledger")
            | ("verovo", "check" | "ledger" | "cpao" | "proof" | "bench" | "optimize" | "dev")
            | ("vidovo", "inspect" | "triage" | "highlight" | "edit" | "qc" | "bench")
    )
}

pub fn preprocess_product_args(product: &str, prog: &str, args: &[String]) -> PreprocessOutcome {
    let Some(head) = args.first().map(String::as_str) else {
        return PreprocessOutcome::Normalized(Vec::new());
    };
    if matches!(head, "--help" | "-h" | "help") {
        return PreprocessOutcome::HandledHelp(product_top_help(product, prog));
    }
    let tail = &args[1..];
    if is_pure_group(product, head) && (tail.is_empty() || matches!(tail[0].as_str(), "--help" | "-h" | "help")) {
        return PreprocessOutcome::HandledHelp(product_top_help(product, prog));
    }
    if let Some(sub) = tail.first().map(String::as_str) {
        if !sub.starts_with('-') {
            if let Some(target) = map_grouped(product, head, sub, &tail[1..]) {
                let mut out = Vec::with_capacity(tail.len());
                out.push(target.to_string());
                out.extend_from_slice(&tail[1..]);
                return PreprocessOutcome::Normalized(out);
            }
        }
    }
    if let Some(target) = map_top_dialect_alias(product, head) {
        let mut out = Vec::with_capacity(args.len());
        out.push(target.to_string());
        out.extend_from_slice(tail);
        return PreprocessOutcome::Normalized(out);
    }
    PreprocessOutcome::Normalized(args.to_vec())
}
