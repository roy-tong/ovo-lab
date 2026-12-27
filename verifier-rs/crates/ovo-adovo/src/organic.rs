//! Adovo organic growth, outreach wave preflight, persisted `account-quotas.json` policy reader
//! (`publish` vs `collect` strictly separated), large-cycle feasibility & postmortem, funnel,
//! activation, agent-distribution readiness, and 2-pass DNC-safe retention/winback (absorbed from Growovo).
use ovo_engine::{utc_now_iso8601, ExperienceCard, ExperienceLibrary, RetrievalResult};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

/// Built-in core growth experiences unified under the canonical `adovo` product domain.
pub fn default_experience_library() -> ExperienceLibrary {
    let mut lib = ExperienceLibrary::new();
    let cards = vec![
        ExperienceCard {
            id: "invite-scarcity".into(),
            product: "adovo".into(),
            title: "邀请制稀缺".into(),
            mechanism: "capacity_gate".into(),
            principle: "在供给或人工服务能力受限初期，通过邀请码或分批放量控制接入节奏并保护早期用户体验质量。".into(),
            symptoms: vec![
                "客服一天只能接十个人".into(),
                "人手有限需要有序加入".into(),
                "早期服务容量不足".into(),
                "防止涌入挤爆人工支持".into(),
            ],
            tags: vec!["邀请制".into(), "稀缺".into(), "限额".into(), "分批放量".into()],
            audience: "早期种子用户 / 需高接触引导的产品".into(),
            failure_modes: vec!["人手充足后仍维持假稀缺导致获客流失".into(), "用户明确禁止邀请制".into()],
            counterexamples: vec!["自助式工具无人工瓶颈时限流会伤害自然增长".into()],
            prerequisites: vec!["明确服务容量上限".into()],
            observable_metric: "activation_rate_and_queue_wait".into(),
            stop_condition: "服务容量恢复充足或用户要求全面开放".into(),
            historical_runs: 0,
            retracted: false,
            source_ref: "adovo:organic:invite-scarcity".into(),
            version: 2,
        },
        ExperienceCard {
            id: "cohort-onboarding".into(),
            product: "adovo".into(),
            title: "分批引导与预约排期".into(),
            mechanism: "capacity_gate".into(),
            principle: "注册保持开放，只对人工辅导或高成本引导按批次预约排期，兼顾覆盖面与服务质量。".into(),
            symptoms: vec![
                "客服一天只能接十个人".into(),
                "有序加入".into(),
                "注册全部开放但人工有限".into(),
                "高接触引导排队".into(),
            ],
            tags: vec!["分批".into(), "引导".into(), "预约".into(), "排期".into(), "开放注册".into()],
            audience: "新用户有序接入 / 普通自助与高接触并存".into(),
            failure_modes: vec!["把预约排期变成隐形拒绝注册".into()],
            counterexamples: vec!["零成本自助产品不需要排期".into()],
            prerequisites: vec!["每日人工接待上限".into()],
            observable_metric: "onboarding_completion_rate".into(),
            stop_condition: "排队超过 7 天且激活率下降".into(),
            historical_runs: 0,
            retracted: false,
            source_ref: "adovo:organic:cohort-onboarding".into(),
            version: 2,
        },
        ExperienceCard {
            id: "open-registration".into(),
            product: "adovo".into(),
            title: "开放注册与自助引导".into(),
            mechanism: "friction_removal".into(),
            principle: "移除注册门槛，让用户立即进入自助体验，依靠清晰引导完成首次价值交付。".into(),
            symptoms: vec![
                "注册全部开放".into(),
                "人手已经补齐".into(),
                "不需要再限额".into(),
                "规模增长".into(),
            ],
            tags: vec!["开放注册".into(), "自助".into(), "降低门槛".into()],
            audience: "成熟产品 / 追求覆盖面与自助激活".into(),
            failure_modes: vec!["缺乏自助引导导致新用户迷失".into()],
            counterexamples: vec!["高合规或强人工交付场景需配合分批辅导".into()],
            prerequisites: vec!["自助核心路径可用".into()],
            observable_metric: "signup_to_first_value_rate".into(),
            stop_condition: "支持队列积压超阈值且激活率下滑".into(),
            historical_runs: 0,
            retracted: false,
            source_ref: "adovo:organic:open-registration".into(),
            version: 2,
        },
        ExperienceCard {
            id: "price-hike-harvest".into(),
            product: "adovo".into(),
            title: "竞品涨价迁移承接".into(),
            mechanism: "competitor_events".into(),
            principle: "当竞品大幅涨价或调整收费时，针对受损客群提供透明成本对比与低摩擦迁移路径。".into(),
            symptoms: vec!["隔壁涨价".into(), "月费翻倍".into(), "老买家找便宜替代品".into(), "竞品调价".into()],
            tags: vec!["涨价".into(), "迁移".into(), "替代品".into()],
            audience: "竞品价格敏感老客户".into(),
            failure_modes: vec!["纯打价格战忽略迁移成本".into()],
            counterexamples: vec!["非价格敏感的深度绑定客户".into()],
            prerequisites: vec!["可核实的迁移方案".into()],
            observable_metric: "qualified_migration_inquiries".into(),
            stop_condition: "竞品撤销调价或迁移线索无转化".into(),
            historical_runs: 0,
            retracted: false,
            source_ref: "adovo:organic:price-hike-harvest".into(),
            version: 2,
        },
        ExperienceCard {
            id: "sunset-pipeline".into(),
            product: "adovo".into(),
            title: "停服关停迁移管道".into(),
            mechanism: "competitor_events".into(),
            principle: "针对宣布停服或弃用的工具用户，提供一键导入与数据留存方案。".into(),
            symptoms: vec!["竞品关停".into(), "停服".into(), "停止维护".into(), "迁移窗口".into()],
            tags: vec!["关停".into(), "停服".into(), "迁移".into()],
            audience: "受停服影响的存量用户".into(),
            failure_modes: vec!["过度承诺未经验证的导入兼容性".into()],
            counterexamples: vec!["无对应功能的替代品".into()],
            prerequisites: vec!["验证过的导入格式清单".into()],
            observable_metric: "completed_imports".into(),
            stop_condition: "停服窗口结束".into(),
            historical_runs: 0,
            retracted: false,
            source_ref: "adovo:organic:sunset-pipeline".into(),
            version: 2,
        },
    ];
    for c in cards {
        lib.upsert(c);
    }
    lib
}

pub fn search_experiences(lib: &ExperienceLibrary, query: &str, limit: usize) -> RetrievalResult {
    lib.retrieve(query, limit)
}

pub fn search_experiences_with_context(
    lib: &ExperienceLibrary,
    query: &str,
    expanded_queries: &[String],
    exclusions: &[String],
    product_filter: Option<&str>,
    limit: usize,
) -> RetrievalResult {
    lib.retrieve_with_context(query, expanded_queries, exclusions, product_filter, limit)
}

#[derive(Debug, Clone)]
pub struct OutboundCandidate {
    pub id: String,
    pub text: String,
}

/// Pure preview-only preflight (`dry: true`, zero external actions).
pub fn preflight_wave(
    channel: &str,
    candidates: &[OutboundCandidate],
    already_done: &BTreeSet<String>,
    suppressed: &BTreeSet<String>,
    wave_target: usize,
    channel_paused: bool,
) -> Value {
    let mut ready = Vec::new();
    let mut skipped = Vec::new();
    let mut seen_batch = BTreeSet::new();
    let cap = if wave_target == 0 { candidates.len() } else { wave_target };

    for item in candidates {
        let reason = if channel_paused {
            Some("channel_paused")
        } else if !item.id.is_empty() && already_done.contains(&item.id) {
            Some("already_done")
        } else if !item.id.is_empty() && !seen_batch.insert(item.id.clone()) {
            Some("duplicate_in_batch")
        } else if !item.id.is_empty() && suppressed.contains(&item.id) {
            Some("suppressed_dnc")
        } else if item.text.trim().is_empty() {
            Some("text_empty")
        } else if ready.len() >= cap {
            Some("wave_target_met")
        } else {
            None
        };
        if let Some(r) = reason {
            skipped.push(json!({"id": item.id, "reason": r}));
        } else {
            ready.push(json!({"id": item.id, "channel": channel, "chars": item.text.chars().count()}));
        }
    }
    json!({
        "dry": true,
        "live_executed": false,
        "channel": channel,
        "ready_count": ready.len(),
        "skipped_count": skipped.len(),
        "ready": ready,
        "skipped": skipped,
    })
}

/// Contextual X link & quota guard:
/// - Active `publish` blocks links in body unless explicitly enabled.
/// - `reply` permits links when the counterparty's message explicitly asks for a link/repo.
pub fn check_content_and_quota(
    channel: &str,
    action: &str,
    text: &str,
    their_text: &str,
    used_today: u64,
    daily_limit: Option<u64>,
) -> Value {
    let mut reasons: Vec<&str> = Vec::new();
    let has_link = text.contains("http://") || text.contains("https://");
    let ch = channel.trim().to_ascii_lowercase();
    let act = action.trim().to_ascii_lowercase();
    if text.trim().is_empty() {
        reasons.push("text_empty");
    }
    if ch == "x" && act == "publish" && has_link {
        reasons.push("x_link_in_body");
    }
    if act == "reply" && their_text.trim().is_empty() {
        reasons.push("reply_context_missing");
    }
    if let Some(limit) = daily_limit {
        if used_today >= limit {
            reasons.push("daily_quota_exhausted");
        }
    }
    let allowed = reasons.is_empty();
    json!({
        "allowed": allowed,
        "channel": ch,
        "action": act,
        "has_link": has_link,
        "reasons": reasons,
        "quota_remaining": daily_limit.map(|l| l.saturating_sub(used_today)),
    })
}

/// Audit machine-readable Agent distribution surfaces in a repo/site (`llms.txt`, `AGENTS.md`, MCP schema).
pub fn audit_agent_distribution(surfaces: &Value) -> Value {
    let required = ["llms_txt", "agents_md", "mcp_manifest", "cli_schema"];
    let mut present = Vec::new();
    let mut missing = Vec::new();
    for key in required {
        if surfaces.get(key).and_then(Value::as_bool).unwrap_or(false) {
            present.push(key);
        } else {
            missing.push(key);
        }
    }
    let score = (present.len() * 100) / required.len();
    json!({
        "status": if missing.is_empty() { "PASS" } else { "PASS_WITH_GAP" },
        "readiness_score": score,
        "present": present,
        "missing": missing,
    })
}

/// Diagnose conversion funnel step drop-offs with exact counts.
pub fn diagnose_funnel_conversion(steps: &[Value]) -> Value {
    if steps.len() < 2 {
        return json!({"status": "UNPROVEN", "reason": "REQUIRES_AT_LEAST_2_STEPS"});
    }
    let mut transitions = Vec::new();
    let mut biggest_drop: Option<(f64, String)> = None;
    let mut integrity_errors = Vec::new();

    for win in steps.windows(2) {
        let from_name = win[0].get("step").and_then(Value::as_str).unwrap_or("?");
        let to_name = win[1].get("step").and_then(Value::as_str).unwrap_or("?");
        let from_n = win[0].get("count").and_then(Value::as_u64).unwrap_or(0);
        let to_n = win[1].get("count").and_then(Value::as_u64).unwrap_or(0);
        if to_n > from_n {
            integrity_errors.push(format!("{to_name} ({to_n}) exceeds {from_name} ({from_n})"));
        }
        let conv = if from_n > 0 { to_n as f64 / from_n as f64 } else { 0.0 };
        let drop = (1.0 - conv).max(0.0);
        let label = format!("{from_name}->{to_name}");
        if biggest_drop.as_ref().map_or(true, |(best, _)| drop > *best) {
            biggest_drop = Some((drop, label.clone()));
        }
        transitions.push(json!({
            "transition": label,
            "from_count": from_n,
            "to_count": to_n,
            "conversion_rate": (conv * 10000.0).round() / 10000.0,
            "drop_rate": (drop * 10000.0).round() / 10000.0,
        }));
    }
    json!({
        "status": if integrity_errors.is_empty() { "PASS" } else { "FAIL" },
        "integrity_errors": integrity_errors,
        "biggest_drop_transition": biggest_drop.map(|(_, l)| l),
        "transitions": transitions,
    })
}

fn percentile_u64(sorted: &[u64], pct: usize) -> u64 {
    if sorted.is_empty() {
        return 0;
    }
    let idx = ((sorted.len() - 1) * pct) / 100;
    sorted[idx]
}

/// Activation & Time-to-First-Value (TTFV) cohort analysis.
pub fn evaluate_activation_onboarding(events: &[Value]) -> Value {
    let mut total = 0usize;
    let mut activated = 0usize;
    let mut ttfv_mins: Vec<u64> = Vec::new();
    for e in events {
        total += 1;
        if e.get("activated").and_then(Value::as_bool).unwrap_or(false) {
            activated += 1;
            if let Some(m) = e.get("ttfv_minutes").and_then(Value::as_u64) {
                ttfv_mins.push(m);
            }
        }
    }
    if total == 0 {
        return json!({"status": "UNPROVEN", "reason": "NO_ONBOARDING_EVENTS"});
    }
    ttfv_mins.sort();
    let rate = activated as f64 / total as f64;
    json!({
        "status": "PASS",
        "cohort_size": total,
        "activated_count": activated,
        "activation_rate": (rate * 10000.0).round() / 10000.0,
        "ttfv_p50_minutes": percentile_u64(&ttfv_mins, 50),
        "ttfv_p95_minutes": percentile_u64(&ttfv_mins, 95),
    })
}

/// Retention & winback segmentation unconditionally blocking suppressed/DNC
/// contacts across ALL rows and strictly deduplicating contacts by canonical ID.
/// Invariant: `eligible_ids ∩ blocked_ids == ∅` and all `eligible_ids` are unique.
pub fn plan_retention_winback(contacts: &[Value], suppressed_ids: &[String]) -> Value {
    let mut effective_suppressed: BTreeSet<String> = suppressed_ids
        .iter()
        .map(|s| s.trim().to_lowercase())
        .filter(|s| !s.is_empty())
        .collect();
    for c in contacts {
        let id_low = c
            .get("id")
            .and_then(Value::as_str)
            .unwrap_or("")
            .trim()
            .to_lowercase();
        let dnc = c.get("do_not_contact").and_then(Value::as_bool).unwrap_or(false)
            || c.get("suppressed").and_then(Value::as_bool).unwrap_or(false)
            || c.get("opted_out").and_then(Value::as_bool).unwrap_or(false);
        if !id_low.is_empty() && dnc {
            effective_suppressed.insert(id_low);
        }
    }

    let mut seen_eligible: BTreeSet<String> = BTreeSet::new();
    let mut seen_blocked: BTreeSet<String> = BTreeSet::new();
    let mut eligible = Vec::new();
    let mut blocked = Vec::new();
    let mut duplicates_skipped: usize = 0;

    for c in contacts {
        let id = c.get("id").and_then(Value::as_str).unwrap_or("").trim();
        if id.is_empty() {
            blocked.push(json!({"id": "", "reason": "missing_id"}));
            continue;
        }
        let id_low = id.to_lowercase();
        if effective_suppressed.contains(&id_low) {
            if seen_blocked.insert(id_low) {
                blocked.push(json!({"id": id, "reason": "suppressed_or_dnc"}));
            } else {
                duplicates_skipped += 1;
            }
            continue;
        }
        if !seen_eligible.insert(id_low) {
            duplicates_skipped += 1;
            continue;
        }
        let days_idle = c.get("days_idle").and_then(Value::as_u64).unwrap_or(0);
        let tier = if days_idle >= 60 {
            "winback_deep"
        } else if days_idle >= 21 {
            "winback_warm"
        } else {
            "active_nurture"
        };
        eligible.push(json!({"id": id, "days_idle": days_idle, "segment": tier, "send_executed": false}));
    }
    json!({
        "eligible_count": eligible.len(),
        "blocked_count": blocked.len(),
        "duplicates_skipped": duplicates_skipped,
        "eligible": eligible,
        "blocked": blocked,
        "write_executed": false,
    })
}

/// Long-term managed growth cycle feasibility gate (`>=5` waves OR `>=100` external actions).
pub fn check_managed_growth_cycle(
    waves: usize,
    planned_actions: usize,
    feasibility_status: &str,
    owner_approved: bool,
) -> Value {
    let large_cycle = waves >= 5 || planned_actions >= 100;
    let feas = feasibility_status.trim().to_ascii_uppercase();
    let mut blocks = Vec::new();
    if large_cycle && feas == "INFEASIBLE" {
        blocks.push("FEASIBILITY_INFEASIBLE_CANNOT_SIGN");
    }
    if large_cycle && feas != "FEASIBLE" && feas != "INFEASIBLE" {
        blocks.push("MISSING_CYCLE_FEASIBILITY_CHECK");
    }
    if large_cycle && !owner_approved {
        blocks.push("MISSING_OWNER_APPROVAL_FOR_LARGE_CYCLE");
    }
    let ok = blocks.is_empty();
    json!({
        "status": if ok { "PASS" } else { "FAIL" },
        "large_cycle": large_cycle,
        "waves": waves,
        "planned_actions": planned_actions,
        "feasibility_status": feas,
        "blocks": blocks,
    })
}

/// Evaluate persisted platform account quota policy without sharing `publish` and `collect` pools.
/// Never treats X `@elliwoodtong` Premium 500/day publish limit as an API/collect limit;
/// leaves unconfigured tiers and quotas as `"UNKNOWN_UNSET"`.
pub fn evaluate_account_quota_policy(
    policy_doc: &Value,
    platform: &str,
    account: &str,
    action_semantic: &str,
    used_today: u64,
    requested: u64,
) -> Value {
    let plat = platform.trim().to_ascii_lowercase();
    let acct = account.trim();
    let act = action_semantic.trim().to_ascii_lowercase();
    if !matches!(act.as_str(), "publish" | "collect" | "reply" | "dm") {
        return json!({
            "status": "FAIL",
            "allowed": false,
            "reason": format!("unsupported action_semantic '{action_semantic}'"),
        });
    }
    let pool_key = if act == "collect" { "collect_daily_limit" } else { "publish_daily_limit" };

    let accounts = policy_doc
        .get("accounts")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();

    let matched = accounts.iter().find(|entry| {
        let ep = entry.get("platform").and_then(Value::as_str).unwrap_or("");
        let ea = entry.get("account").or_else(|| entry.get("handle")).and_then(Value::as_str).unwrap_or("");
        ep.eq_ignore_ascii_case(&plat) && ea.eq_ignore_ascii_case(acct)
    });

    let Some(entry) = matched else {
        return json!({
            "status": "UNPROVEN",
            "allowed": false,
            "platform": plat,
            "account": acct,
            "action_semantic": act,
            "tier": "unknown",
            "quota_status": "UNKNOWN_ACCOUNT",
            "daily_limit": Value::Null,
        });
    };

    let tier = entry.get("tier").and_then(Value::as_str).unwrap_or("unknown");
    let paused = entry.get("paused").and_then(Value::as_bool).unwrap_or(false);
    if paused {
        return json!({
            "status": "BLOCKED",
            "allowed": false,
            "platform": plat,
            "account": acct,
            "action_semantic": act,
            "tier": tier,
            "quota_status": "ACCOUNT_PAUSED",
            "daily_limit": entry.get(pool_key).cloned().unwrap_or(Value::Null),
        });
    }

    let limit_opt = entry.get(pool_key).and_then(Value::as_u64);
    let Some(limit) = limit_opt else {
        return json!({
            "status": "UNPROVEN",
            "allowed": false,
            "platform": plat,
            "account": acct,
            "action_semantic": act,
            "tier": tier,
            "quota_status": "UNKNOWN_UNSET",
            "daily_limit": Value::Null,
            "note": "publish and collect never share limits; unknown quota remains unset",
        });
    };

    let fits = used_today.saturating_add(requested) <= limit;
    json!({
        "status": if fits { "PASS" } else { "BLOCKED" },
        "allowed": fits,
        "platform": plat,
        "account": acct,
        "action_semantic": act,
        "tier": tier,
        "quota_status": if fits { "WITHIN_QUOTA" } else { "QUOTA_EXCEEDED" },
        "daily_limit": limit,
        "used_today": used_today,
        "requested": requested,
        "remaining_after": if fits { Some(limit - used_today - requested) } else { None },
    })
}

/// Mandatory feasibility check before `jobs-approve` on large scheduled cycles
/// (`>= 5` waves or `>= 100` planned external actions).
pub fn evaluate_cycle_feasibility(policy_doc: &Value, cycle_doc: &Value) -> Value {
    let waves = cycle_doc.get("waves").and_then(Value::as_u64).unwrap_or(1);
    let days = cycle_doc.get("duration_days").and_then(Value::as_u64).unwrap_or(1).max(1);
    let allocations = cycle_doc
        .get("channel_allocations")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();

    let mut total_planned: u64 = 0;
    let mut blockers: Vec<Value> = Vec::new();
    let mut per_channel: Vec<Value> = Vec::new();

    for alloc in &allocations {
        let plat = alloc.get("platform").and_then(Value::as_str).unwrap_or("");
        let acct = alloc.get("account").and_then(Value::as_str).unwrap_or("");
        let act = alloc.get("action").and_then(Value::as_str).unwrap_or("publish");
        let planned = alloc.get("planned_actions").and_then(Value::as_u64).unwrap_or(0);
        total_planned = total_planned.saturating_add(planned);

        let daily_needed = (planned + days - 1) / days;
        let q = evaluate_account_quota_policy(policy_doc, plat, acct, act, 0, daily_needed);
        if q["allowed"] != true {
            blockers.push(json!({
                "platform": plat,
                "account": acct,
                "planned_actions": planned,
                "daily_needed": daily_needed,
                "quota_check": q,
            }));
        }
        per_channel.push(json!({
            "platform": plat,
            "account": acct,
            "planned_actions": planned,
            "daily_needed": daily_needed,
            "feasible": q["allowed"] == true,
        }));
    }

    let is_large_cycle = waves >= 5 || total_planned >= 100;
    let feasible = blockers.is_empty() && !allocations.is_empty();
    let status = if feasible { "FEASIBLE" } else { "INFEASIBLE" };

    json!({
        "schema": "growovo.cycle-feasibility/1",
        "evaluated_at": utc_now_iso8601(),
        "waves": waves,
        "duration_days": days,
        "total_planned_actions": total_planned,
        "large_cycle_gate_triggered": is_large_cycle,
        "feasibility_status": status,
        "approve_allowed": feasible,
        "per_channel": per_channel,
        "blockers": blockers,
    })
}

/// Build `growovo.cycle-postmortem/1` separating wave execution receipts from verified business outcomes.
pub fn build_cycle_postmortem(cycle_doc: &Value) -> Value {
    let cycle_id = cycle_doc.get("cycle_id").and_then(Value::as_str).unwrap_or("cycle-unknown");
    let wave_receipts = cycle_doc
        .get("wave_receipts")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();

    let mut sent_ok: u64 = 0;
    let mut failed_total: u64 = 0;
    let mut failure_taxonomy: BTreeMap<String, u64> = BTreeMap::new();
    let mut distinct_targets: BTreeSet<String> = BTreeSet::new();

    for w in &wave_receipts {
        sent_ok += w.get("succeeded").and_then(Value::as_u64).unwrap_or(0);
        if let Some(targets) = w.get("targets").and_then(Value::as_array) {
            for t in targets.iter().filter_map(Value::as_str) {
                distinct_targets.insert(t.to_string());
            }
        }
        if let Some(fails) = w.get("failures").and_then(Value::as_array) {
            for f in fails {
                failed_total += 1;
                let cat = f.get("category").and_then(Value::as_str).unwrap_or("unclassified");
                *failure_taxonomy.entry(cat.to_string()).or_default() += 1;
            }
        }
    }

    let biz = &cycle_doc["business_outcomes"];
    let qualified_replies = biz.get("qualified_replies").and_then(Value::as_u64);
    let meetings_attended = biz.get("meetings_attended").and_then(Value::as_u64);

    json!({
        "schema": "growovo.cycle-postmortem/1",
        "cycle_id": cycle_id,
        "generated_at": utc_now_iso8601(),
        "waves_completed": wave_receipts.len(),
        "execution_layer": {
            "actions_succeeded": sent_ok,
            "actions_failed": failed_total,
            "distinct_targets_contacted": distinct_targets.len(),
            "failure_taxonomy": failure_taxonomy,
        },
        "business_outcome_layer": {
            "qualified_replies": qualified_replies,
            "meetings_attended": meetings_attended,
            "execution_equals_business_success": false,
        },
        "open_items": cycle_doc.get("open_items").cloned().unwrap_or_else(|| json!([])),
        "next_cycle_optimizations": cycle_doc.get("optimizations").cloned().unwrap_or_else(|| json!([])),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn adovo_organic_capabilities_cover_agent_dist_funnel_activation_winback_and_cycle() {
        let lib = default_experience_library();
        assert!(lib.active_cards().all(|c| c.product == "adovo"));

        let dist = audit_agent_distribution(&json!({"llms_txt": true, "agents_md": true, "mcp_manifest": false, "cli_schema": true}));
        assert_eq!(dist["readiness_score"], 75);

        let fun = diagnose_funnel_conversion(&[
            json!({"step": "visit", "count": 1000}),
            json!({"step": "signup", "count": 200}),
            json!({"step": "pay", "count": 40}),
        ]);
        assert_eq!(fun["status"], "PASS");
        assert_eq!(fun["biggest_drop_transition"], "visit->signup");

        let act = evaluate_activation_onboarding(&[
            json!({"activated": true, "ttfv_minutes": 10}),
            json!({"activated": true, "ttfv_minutes": 50}),
            json!({"activated": false}),
        ]);
        assert_eq!(act["activated_count"], 2);

        let wb = plan_retention_winback(
            &[json!({"id": "c1", "days_idle": 30}), json!({"id": "c2", "days_idle": 90})],
            &["c2".into()],
        );
        assert_eq!(wb["eligible_count"], 1);
        assert_eq!(wb["blocked_count"], 1);

        let cyc = check_managed_growth_cycle(6, 120, "INFEASIBLE", true);
        assert_eq!(cyc["status"], "FAIL");
    }
}
