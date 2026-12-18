"""Business-reader-first projection of OVO task results (OVO-04).

Converts ``ovo.task-result/1`` or product task dictionaries into a clean
``ovo.business-view/1`` payload that puts outcome, deliverables, blockers,
decisions needed and next step first, while keeping technical hashes, run IDs
and raw check payloads behind ``technical_details_ref`` by default.

Pure Python standard library only.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .risk_policy import RISK_TIERS

SCHEMA = "ovo.business-view/1"

_PRODUCT_LABELS: Dict[str, str] = {
    "askovo": "Askovo 需求研究",
    "growovo": "Growovo 增长执行",
    "verovo": "Verovo 成本核验",
    "folovo": "Folovo 内容生产",
    "vidovo": "Vidovo 空间剪辑",
    "resovo": "Resovo 科研接续",
    "family": "OVO 任务",
}

_STATUS_LABELS: Dict[str, str] = {
    "running": "执行中",
    "waiting_external": "等待外部回执",
    "needs_decision": "待你确认",
    "needs_input": "待补充输入",
    "needs_review": "待审核验收",
    "partial_result": "阶段成果已出",
    "partial": "阶段成果已出",
    "completed": "已完成交付",
    "delivered": "已完成交付",
    "unable_to_complete": "当前受阻",
    "failed": "执行失败",
    "paused": "已暂停",
    "cancelled": "已取消",
}

_RISK_LABELS: Dict[str, str] = {
    "low": "低风险（可直接交付）",
    "standard": "标准风险（需范围确认与证据检查）",
    "elevated": "高关注风险（需签署授权与外部回执）",
    "high": "高风险（需独立复核与人工签核）",
}

_ENGINE_REPLACEMENTS: Tuple[Tuple[str, str], ...] = (
    ("context_key", "上下文编号"),
    ("needs-validation", "待核实"),
    ("evidence.jsonl", "证据记录"),
    ("product-reasoning.json", "产品推演记录"),
    ("02-data/", "数据目录"),
    ("04-findings/", "研究结论目录"),
    ("05-audit/", "核查目录"),
    ("06-report/", "报告目录"),
    ("PASS_WITH_GAP", "基本通过（有小缺口）"),
    ("UNPROVEN", "尚待核实"),
    ("UNCHECKED", "尚未检查"),
)

_EVIDENCE_CODE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:E0|E1|E2|E3|E4\+|E4-|E5)(?![0-9])"
)

_BANNED_FILLER_ZH: Tuple[str, ...] = (
    "持续赋能",
    "不断提升",
    "赋能",
    "助力",
    "打造",
    "闭环",
    "抓手",
    "全链路",
    "端到端",
    "生态化",
    "护城河",
    "全方位",
    "一站式",
    "无缝",
    "强大",
    "领先",
    "颠覆",
    "革命性",
    "重新定义",
    "引领行业",
    "行业标杆",
    "值得注意的是",
    "综上所述",
    "总而言之",
    "降本增效",
    "提质增效",
)

_BANNED_FILLER_EN: Tuple[str, ...] = (
    "empower",
    "leverage",
    "seamless",
    "robust",
    "cutting-edge",
    "best-in-class",
    "world-class",
    "revolutionize",
    "reimagine",
    "supercharge",
    "game-changer",
    "future-proof",
    "next-generation",
    "closed loop",
    "end-to-end",
    "synergy",
    "unlock",
)

_TECHNICAL_KEYS: Tuple[str, ...] = (
    "evidence_refs",
    "run_ids",
    "hashes",
    "raw_checks",
    "checks",
    "task_id",
    "resume_ref",
    "source_hash",
    "contract_sha256",
)


def _sanitize_text(value: Any) -> str:
    """Clean engine vocabulary and banned filler from business-facing copy."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not text:
        return ""
    for term, replacement in _ENGINE_REPLACEMENTS:
        if term in text:
            text = text.replace(term, replacement)
    text = _EVIDENCE_CODE_RE.sub("已核查线索", text)
    for phrase in _BANNED_FILLER_ZH:
        if phrase in text:
            text = text.replace(phrase, "")
    for word in _BANNED_FILLER_EN:
        text = re.sub(r"\b%s\b" % re.escape(word), "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text).strip(" ，、,;；")
    return text


def _clean_list(items: Iterable[Any]) -> List[str]:
    result: List[str] = []
    for raw in items:
        cleaned = _sanitize_text(raw)
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def _normalize_effort(raw: Any) -> Dict[str, float]:
    keys = ("supervision", "confirmation", "rework", "acceptance")
    if isinstance(raw, Mapping):
        effort = {k: max(0.0, float(raw.get(k) or 0.0)) for k in keys}
    elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = max(0.0, float(raw))
        effort = {"supervision": val, "confirmation": 0.0, "rework": 0.0, "acceptance": 0.0}
    else:
        effort = {k: 0.0 for k in keys}
    effort["total"] = round(sum(effort[k] for k in keys), 2)
    return effort


def _extract_deliverables(task_result: Mapping[str, Any]) -> List[str]:
    raw = task_result.get("deliverables")
    if isinstance(raw, list) and raw:
        items = []
        for entry in raw:
            if isinstance(entry, Mapping):
                items.append(entry.get("title") or entry.get("description") or entry.get("path") or "")
            else:
                items.append(entry)
        return _clean_list(items)
    completed = task_result.get("completed")
    if isinstance(completed, list) and completed:
        return _clean_list(completed)
    artifacts = task_result.get("artifact_refs") or task_result.get("artifacts")
    if isinstance(artifacts, list) and artifacts:
        return _clean_list(artifacts)
    return []


def _extract_blockers(task_result: Mapping[str, Any]) -> List[str]:
    direct = task_result.get("blockers")
    if isinstance(direct, list) and direct:
        return _clean_list(direct)
    missing = task_result.get("missing_conditions")
    if isinstance(missing, list):
        blockers: List[str] = []
        for row in missing:
            if not isinstance(row, Mapping):
                cleaned = _sanitize_text(row)
                if cleaned:
                    blockers.append(cleaned)
                continue
            detail = _sanitize_text(row.get("detail") or row.get("message") or row.get("code"))
            if not detail:
                continue
            if row.get("blocking", True):
                blockers.append(detail)
        return _clean_list(blockers)
    return []


def _extract_decisions(task_result: Mapping[str, Any]) -> List[str]:
    direct = task_result.get("decisions_needed")
    if isinstance(direct, list) and direct:
        return _clean_list(direct)
    decisions: List[str] = []
    next_actions = task_result.get("next_actions")
    if isinstance(next_actions, list):
        for action in next_actions:
            if isinstance(action, Mapping) and action.get("requires_user"):
                desc = _sanitize_text(action.get("description") or action.get("command"))
                if desc:
                    decisions.append(desc)
    if not decisions and bool(task_result.get("user_decision_required")):
        decisions.append("请确认当前结果并决定是否继续推进")
    return _clean_list(decisions)


def _extract_next_step(
    task_result: Mapping[str, Any],
    decisions: List[str],
    blockers: List[str],
    status: str,
) -> str:
    for key in ("next_step", "next_required_action"):
        candidate = _sanitize_text(task_result.get(key))
        if candidate:
            return candidate
    next_actions = task_result.get("next_actions")
    if isinstance(next_actions, list):
        for action in next_actions:
            if isinstance(action, Mapping):
                desc = _sanitize_text(action.get("description"))
                if desc:
                    return desc
            else:
                desc = _sanitize_text(action)
                if desc:
                    return desc
    if decisions:
        return decisions[0]
    if blockers:
        return "先解决阻塞项：%s" % blockers[0]
    if status in ("completed", "delivered"):
        return "核对交付物并归档，无需额外操作"
    return "按当前进度继续推进下一步"


def _build_outcome_summary(
    task_result: Mapping[str, Any],
    product: str,
    status: str,
    deliverables: List[str],
    blockers: List[str],
) -> str:
    for key in ("outcome_summary", "summary"):
        explicit = _sanitize_text(task_result.get(key))
        if explicit:
            return explicit
    observations = _clean_list(task_result.get("observations") or [])
    if observations:
        return "；".join(observations[:2])
    prod_label = _PRODUCT_LABELS.get(product, product)
    status_label = _STATUS_LABELS.get(status, status)
    if deliverables and not blockers:
        return "%s%s，已产出 %d 项成果：%s。" % (
            prod_label, status_label, len(deliverables), "、".join(deliverables[:2]),
        )
    if blockers:
        return "%s%s，当前有 %d 项阻塞待处理。" % (prod_label, status_label, len(blockers))
    return "%s当前处于「%s」状态。" % (prod_label, status_label)


def project_business_view(
    task_result: Mapping[str, Any],
    *,
    product: str = "",
    risk_tier: str = "standard",
    include_technical: bool = False,
) -> Dict[str, Any]:
    """Project an ``ovo.task-result/1`` or product task dict into ``ovo.business-view/1``."""
    if not isinstance(task_result, Mapping):
        raise ValueError("task_result must be a mapping")
    tier = str(risk_tier or "standard").strip().lower()
    if tier not in RISK_TIERS:
        raise ValueError(
            "unknown risk_tier: %r (expected one of %s)"
            % (risk_tier, ", ".join(RISK_TIERS))
        )
    resolved_product = str(product or task_result.get("product") or "family").strip().lower()
    status = str(task_result.get("status") or "running").strip().lower()

    deliverables = _extract_deliverables(task_result)
    blockers = _extract_blockers(task_result)
    decisions_needed = _extract_decisions(task_result)
    next_step = _extract_next_step(task_result, decisions_needed, blockers, status)
    outcome_summary = _build_outcome_summary(
        task_result, resolved_product, status, deliverables, blockers,
    )
    effort = _normalize_effort(task_result.get("human_effort_minutes"))

    task_id = str(task_result.get("task_id") or "").strip()
    resume_ref = str(task_result.get("resume_ref") or "").strip()
    tech_ref = resume_ref or (f"task:{resolved_product}:{task_id}" if task_id else f"task:{resolved_product}:unnamed")

    view: Dict[str, Any] = {
        "schema": SCHEMA,
        "product": resolved_product,
        "status": status,
        "risk_tier": tier,
        "outcome_summary": outcome_summary,
        "deliverables": deliverables,
        "blockers": blockers,
        "decisions_needed": decisions_needed,
        "next_step": next_step,
        "human_effort_minutes": effort,
        "technical_details_ref": tech_ref,
    }

    if include_technical:
        technical: Dict[str, Any] = {}
        for key in _TECHNICAL_KEYS:
            if key in task_result:
                technical[key] = task_result[key]
        if "missing_conditions" in task_result:
            technical["raw_missing_conditions"] = task_result["missing_conditions"]
        view["technical_details"] = technical

    return view


def render_business_markdown(view: Mapping[str, Any]) -> str:
    """Render an ``ovo.business-view/1`` object into crisp business-first markdown.

    Order: outcome -> deliverables -> blockers & decisions -> next step.
    Avoids engine jargon and banned filler so business readers can act directly.
    """
    if not isinstance(view, Mapping):
        raise ValueError("view must be a mapping")
    product = str(view.get("product") or "family").strip().lower()
    status = str(view.get("status") or "running").strip().lower()
    risk_tier = str(view.get("risk_tier") or "standard").strip().lower()

    prod_label = _PRODUCT_LABELS.get(product, product)
    status_label = _STATUS_LABELS.get(status, status)
    risk_label = _RISK_LABELS.get(risk_tier, risk_tier)

    outcome = _sanitize_text(view.get("outcome_summary")) or ("%s当前%s。" % (prod_label, status_label))
    deliverables = _clean_list(view.get("deliverables") or [])
    blockers = _clean_list(view.get("blockers") or [])
    decisions = _clean_list(view.get("decisions_needed") or [])
    next_step = _sanitize_text(view.get("next_step")) or "按当前进度继续推进"
    effort = _normalize_effort(view.get("human_effort_minutes"))

    lines: List[str] = [
        "# %s：%s" % (prod_label, status_label),
        "",
        outcome,
        "",
        "- 风险等级：%s" % risk_label,
        "- 预计人工耗时：%.1f 分钟（确认 %.1f / 复核 %.1f / 返工 %.1f / 监督 %.1f）"
        % (
            effort["total"],
            effort["confirmation"],
            effort["acceptance"],
            effort["rework"],
            effort["supervision"],
        ),
        "",
        "## 已交付成果",
        "",
    ]

    if deliverables:
        for item in deliverables:
            lines.append("- %s" % item)
    else:
        lines.append("- 暂无可交付成果，任务仍在推进中。")

    if blockers or decisions:
        lines.extend(["", "## 需处理阻塞与待确认事项", ""])
        for item in blockers:
            lines.append("- 阻塞：%s" % item)
        for item in decisions:
            lines.append("- 待确认：%s" % item)

    lines.extend([
        "",
        "## 下一步行动",
        "",
        "- %s" % next_step,
        "",
    ])
    return "\n".join(lines)


__all__ = [
    "SCHEMA",
    "project_business_view",
    "render_business_markdown",
]
