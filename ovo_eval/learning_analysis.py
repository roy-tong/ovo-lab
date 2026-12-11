"""Growth learning analysis & statistical/review gating (extracted from Growovo).

Pure stdlib evaluation module — zero product imports. Takes plain-dict metric
rows and content index snapshots, computes grouped engagement medians, detects
viral spikes / zero-interaction review triggers, and produces honest
non-causal / exploration / causal-allowed assessments.
"""
from __future__ import annotations

import statistics
from typing import Any, Dict, Iterable, List, Optional, Sequence

#: Minimum effective sample size per bucket before suggesting exploration tweaks.
MIN_SUGGEST_SAMPLE = 3
#: Single-post viral spike ratio: peak >= median * SPIKE_RATIO triggers review.
SPIKE_RATIO = 5.0


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _index_key(target: Any) -> str:
    return str(target or "").removeprefix("tweet:").strip()


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _median(values: List[float]) -> Optional[float]:
    clean = [v for v in values if v is not None]
    return round(statistics.median(clean), 3) if clean else None


def _latest_rows(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keep one latest valid snapshot per target/url; failures never overwrite."""
    latest: Dict[str, Dict[str, Any]] = {}
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        key = _index_key(row.get("target") or row.get("url"))
        views = row.get("views")
        if not key or not _is_int(views) or views < 0:
            continue
        stamp = str(row.get("observed_on") or row.get("read_at") or "")
        previous = latest.get(key)
        if previous is None or stamp >= str(
            previous.get("observed_on") or previous.get("read_at") or ""
        ):
            latest[key] = row
    return list(latest.values())


def _bucket(rows: List[Dict[str, Any]], key_fn) -> Dict[str, Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        key = key_fn(row) or "unknown"
        groups.setdefault(str(key), []).append(row)
    out: Dict[str, Dict[str, Any]] = {}
    for key, items in groups.items():
        views = [int(r["views"]) for r in items if _is_int(r.get("views"))]
        replies = [int(r["replies"]) for r in items if _is_int(r.get("replies"))]
        likes = [int(r["likes"]) for r in items if _is_int(r.get("likes"))]
        rates = [
            int(r["replies"]) / int(r["views"])
            for r in items
            if _is_int(r.get("replies"))
            and _is_int(r.get("views"))
            and int(r["views"]) > 0
        ]
        out[key] = {
            "n": len(items),
            "rate_n": len(rates),
            "views_median": _median(views),
            "likes_median": _median(likes),
            "replies_median": _median(replies),
            "reply_rate_median": _median(rates),
        }
    return out


def review_triggers(
    rows: Sequence[Dict[str, Any]],
    *,
    min_sample: int = MIN_SUGGEST_SAMPLE,
    spike_ratio: float = SPIKE_RATIO,
) -> List[str]:
    """爆量/零互动触发复审：这两种情况下的平均值会骗人。"""
    clean = [r for r in (rows or []) if isinstance(r, dict)]
    views = [
        int(r["views"])
        for r in clean
        if _is_int(r.get("views")) and r["views"] >= 0
    ]
    replies = [int(r["replies"]) for r in clean if _is_int(r.get("replies"))]
    reasons: List[str] = []
    if len(clean) >= min_sample and len(views) >= min_sample:
        median = statistics.median(views)
        peak = max(views)
        if median > 0 and peak >= spike_ratio * median:
            reasons.append(
                f"爆量：单条查看 {peak} 是同期中位 {median} 的 "
                f"{peak / median:.1f} 倍，先复审再调参（均值会被这一条带偏）"
            )
    if (
        len(clean) >= min_sample
        and len(replies) == len(clean)
        and all(value == 0 for value in replies)
    ):
        reasons.append(
            "零互动：样本内所有回复为 0，先复审内容与目标人群，别靠调权重硬救"
        )
    return reasons


def assess(
    *,
    sample: int,
    rows: Optional[Sequence[Dict[str, Any]]] = None,
    changes: Optional[Sequence[Dict[str, Any]]] = None,
    declared_min: Optional[int] = None,
    randomized: bool = False,
    feedback: Optional[Sequence[Dict[str, Any]]] = None,
    review_required: Optional[bool] = None,
    review_reasons: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """给一份学习结果定口径：能不能优化、能不能宣称、要不要先复审。

    3 个有效样本只是「开始有方向」，不是胜出证据；样本/来源全无时不允许
    自动优化；随机分组且样本达到预声明门槛才允许实验因果口径。
    """
    sample = int(sample or 0)
    _ = list(changes or [])
    reasons = list(review_reasons or [])
    if review_required is None:
        reasons = reasons or review_triggers(rows or [])
    else:
        reasons = reasons if review_required else []
    strong_negative = any(
        _text(f.get("sentiment")) == "negative"
        and _text(f.get("strength")) == "strong"
        for f in (feedback or [])
        if isinstance(f, dict)
    )

    if sample <= 0:
        mode, can_optimize = "no_data", False
        next_action = (
            "没有样本也没有来源：先采集帖子指标或业务事件；"
            "不自动优化，也不写「效果为 0」"
        )
    elif sample < MIN_SUGGEST_SAMPLE:
        mode, can_optimize = "insufficient", False
        next_action = (
            f"有效样本 {sample} 条 < {MIN_SUGGEST_SAMPLE}：继续采集，不自动优化"
        )
    elif declared_min and sample < int(declared_min):
        mode, can_optimize = "exploration", True
        next_action = (
            f"样本 {sample} < 预声明 {declared_min}：只做探索性调整，"
            "不宣称策略胜出"
        )
    elif randomized:
        mode, can_optimize = "causal_allowed", True
        next_action = "随机分组样本达到门槛：可以用实验因果口径，但结论仍由人判定"
    else:
        mode, can_optimize = "exploration", True
        next_action = "无随机分组：只能做描述性前后对照，不宣称策略胜出"

    if reasons:
        can_optimize = False
        next_action = "先复审：" + "；".join(reasons)
    if strong_negative:
        can_optimize = False
        next_action = (
            "收到强反面反馈：先建议停止该策略，由人决定；"
            "不自动解除 DNC，也不加额度"
        )
    can_claim_causality = (
        mode == "causal_allowed" and not reasons and not strong_negative
    )
    can_claim_winner = can_claim_causality
    if sample <= 0:
        wording = "无数据：还没有有效样本，不能得出结论"
    elif mode == "insufficient":
        wording = (
            f"样本不足：{sample} 条有效样本，连探索都算不上；"
            "不能宣称任何策略胜出"
        )
    elif mode == "exploration":
        wording = (
            f"探索性结论：{sample} 条有效样本；只能提示方向，不能宣称策略胜出"
            "（相关性不是因果）"
        )
    else:
        wording = (
            f"随机分组样本 {sample} 条达到预声明门槛：可以使用实验因果口径；"
            "结论仍由人判定"
        )
    must_not: List[str] = []
    if strong_negative:
        must_not = ["解除 DNC/抑制名单", "提高发布额度", "自动扩大渠道或换账号"]
    return {
        "analysis_mode": mode,
        "sample": sample,
        "declared_min": int(declared_min) if declared_min else None,
        "randomized": bool(randomized),
        "can_optimize": bool(can_optimize),
        "can_claim_winner": bool(can_claim_winner),
        "can_claim_causality": bool(can_claim_causality),
        "review_required": bool(reasons),
        "review_reasons": reasons,
        "suggest_stop": bool(strong_negative),
        "must_not": must_not,
        "auto_changes": [],
        "limitations": [
            "公开指标与同期变化是相关，不是因果",
            "样本门槛不是统计功效保证；结论由人判定并署名",
        ],
        "next_action": next_action,
        "wording": wording,
    }


def analyze_buckets(
    rows: Sequence[Dict[str, Any]],
    content_index: Optional[Dict[str, Any]] = None,
    *,
    business: Optional[Dict[str, Any]] = None,
    run_id: str = "",
    min_sample: int = MIN_SUGGEST_SAMPLE,
) -> Dict[str, Any]:
    """按公式/时间窗/受众分组；样本不足只给建议不调参。"""
    business_block = (
        dict(business)
        if isinstance(business, dict)
        else {
            "source": "unavailable",
            "paid": None,
            "note": "三层账本读不到：不猜业务数",
        }
    )
    metrics = _latest_rows(rows)
    index = {
        _index_key(k): v
        for k, v in (content_index or {}).items()
        if isinstance(v, dict)
    }
    enriched: List[Dict[str, Any]] = []
    for row in metrics:
        key = _index_key(row.get("target") or row.get("url"))
        meta = index.get(key) or {}
        enriched.append(
            dict(
                row,
                formula=meta.get("formula") or "unknown",
                window=meta.get("window") or "default",
                audience=meta.get("audience") or "unknown",
                author_tier=meta.get("author_tier") or "unknown",
                koc=bool(meta.get("koc")),
            )
        )
    if not enriched:
        result: Dict[str, Any] = {
            "sample": 0,
            "buckets": {},
            "changes": [],
            "recommendation": "还没有帖子指标：先 mkt grow metrics 采集",
            "business": business_block,
        }
        if run_id:
            result["run_id"] = str(run_id)
        return result

    by_formula = _bucket(enriched, lambda r: r.get("formula"))
    by_window = _bucket(enriched, lambda r: r.get("window"))
    by_tier = _bucket(enriched, lambda r: r.get("author_tier"))
    usable = {
        k: v
        for k, v in by_formula.items()
        if k != "unknown"
        and v["rate_n"] >= min_sample
        and v.get("reply_rate_median") is not None
    }
    changes: List[Dict[str, Any]] = []
    recommendation = "继续采集：有效样本不足，先不要改公式配比"
    if usable:
        best_key, best = max(
            usable.items(), key=lambda kv: kv[1]["reply_rate_median"] or 0
        )
        worst_key, _worst = min(
            usable.items(), key=lambda kv: kv[1]["reply_rate_median"] or 0
        )
        overall = _median(
            [
                r["reply_rate_median"]
                for r in usable.values()
                if r["reply_rate_median"] is not None
            ]
        )
        if (
            (best["reply_rate_median"] or 0) > (overall or 0) * 1.2
            and best["reply_rate_median"]
        ):
            changes.append(
                {
                    "param": "content.mix_weights",
                    "from": "current",
                    "to": {"boost": best_key, "reduce": worst_key},
                    "rollback": "恢复原配比",
                    "detail": (
                        f"{best_key} 的回复率中位数 {best['reply_rate_median']:.1%}"
                        f"（n={best['n']}）高于整体 {overall:.1%}；"
                        f"{worst_key} 较低；建议下次配比倾斜，观察 1 周"
                    ),
                }
            )
            recommendation = (
                f"把 {best_key} 权重上调 10 个百分点，{worst_key} 下调，观察一周"
            )

    koc_usable = {
        k: v
        for k, v in by_tier.items()
        if k == "koc"
        and v["rate_n"] >= min_sample
        and v.get("reply_rate_median") is not None
    }
    other = {
        k: v
        for k, v in by_tier.items()
        if k not in ("koc", "unknown")
        and v["rate_n"] >= min_sample
        and v.get("reply_rate_median") is not None
    }
    if koc_usable and other:
        koc_rate = koc_usable["koc"]["reply_rate_median"] or 0
        other_rate = max((v["reply_rate_median"] or 0) for v in other.values())
        if koc_rate > other_rate * 1.2:
            changes.append(
                {
                    "param": "target.koc_share",
                    "from": "current",
                    "to": {
                        "koc_share": 0.7,
                        "reason": f"KOC 回复率 {koc_rate:.1%} vs 其他 {other_rate:.1%}",
                    },
                    "rollback": "恢复 KOC 占比目标 50%",
                    "detail": (
                        f"KOC 组回复率中位数 {koc_rate:.1%}（n={koc_usable['koc']['n']}）"
                        "高于非 KOC 组；次日把 KOC 触达目标提到 70%"
                    ),
                }
            )
            recommendation = (
                (recommendation + "；" if recommendation else "")
                + "KOC 组反馈更好，次日优先 KOC"
            )

    review_reasons = review_triggers(enriched, min_sample=min_sample)
    if review_reasons:
        changes = []
        recommendation = "先复审：" + "；".join(review_reasons)

    payload: Dict[str, Any] = {
        "sample": len(enriched),
        "buckets": {
            "formula": by_formula,
            "window": by_window,
            "author_tier": by_tier,
        },
        "changes": changes,
        "recommendation": recommendation,
        "min_sample": min_sample,
        "analysis_mode": "non_causal",
        "exploration_only": True,
        "review_required": bool(review_reasons),
        "review_reasons": review_reasons,
        "limitations": [
            "公开指标与同期变化是相关，不是因果；不宣称策略胜出",
            "样本门槛不是统计功效保证；结论由人判断",
        ],
        "business": business_block,
    }
    if run_id:
        payload["run_id"] = str(run_id)
    return payload


def render_learning(payload: Dict[str, Any]) -> str:
    lines = ["# 内容学习（样本驱动，非因果）", ""]
    lines.append(
        f"样本：{payload.get('sample', 0)} 条帖子｜"
        f"最小分组样本 {payload.get('min_sample', MIN_SUGGEST_SAMPLE)}"
    )
    lines.append("")
    buckets = (payload.get("buckets") or {}).get("formula") or {}
    if buckets:
        lines += [
            "| 公式 | 样本 | 查看中位 | 回复中位 | 回复率中位 |",
            "|---|---|---|---|---|",
        ]
        for key, row in sorted(buckets.items(), key=lambda kv: -kv[1]["n"]):
            lines.append(
                f"| {key} | {row['n']} | {row.get('views_median')} | "
                f"{row.get('replies_median')} | "
                f"{row.get('reply_rate_median')} |"
            )
        lines.append("")
    lines.append(f"建议：{payload.get('recommendation', '')}")
    for change in payload.get("changes") or []:
        lines.append(f"- {change.get('detail')}")
    if payload.get("review_required"):
        lines.append("复审：" + "；".join(payload.get("review_reasons") or []))
    lines.append(
        f"口径：{payload.get('analysis_mode', 'non_causal')}"
        "（相关不等于因果，不宣称策略胜出）"
    )
    lines += [
        "",
        "边界：公开指标是相关不是因果；样本 <3 的分组只展示不调参。",
        "",
    ]
    return "\n".join(lines)
