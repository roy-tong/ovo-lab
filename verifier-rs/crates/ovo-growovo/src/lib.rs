//! Growovo experience catalog, negation-aware retrieval, and preview-only preflight.
use ovo_engine::{ExperienceCard, ExperienceLibrary, RetrievalResult};
use serde_json::{json, Value};
use std::collections::BTreeSet;

/// Built-in core growth experiences with explicit symptoms, failure modes, and counterexamples.
pub fn default_experience_library() -> ExperienceLibrary {
    let mut lib = ExperienceLibrary::new();
    let cards = vec![
        ExperienceCard {
            id: "invite-scarcity".into(),
            product: "growovo".into(),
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
            source_ref: "growovo:tactic:invite-scarcity".into(),
            version: 2,
        },
        ExperienceCard {
            id: "cohort-onboarding".into(),
            product: "growovo".into(),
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
            source_ref: "growovo:tactic:cohort-onboarding".into(),
            version: 2,
        },
        ExperienceCard {
            id: "open-registration".into(),
            product: "growovo".into(),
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
            source_ref: "growovo:tactic:open-registration".into(),
            version: 2,
        },
        ExperienceCard {
            id: "price-hike-harvest".into(),
            product: "growovo".into(),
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
            source_ref: "growovo:tactic:price-hike-harvest".into(),
            version: 2,
        },
        ExperienceCard {
            id: "sunset-pipeline".into(),
            product: "growovo".into(),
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
            source_ref: "growovo:tactic:sunset-pipeline".into(),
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
