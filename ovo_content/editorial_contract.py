"""Canonical editorial and executive communication contract for OVO products.

Encodes the business-communication principles distilled from real executive
board reviews and external GTM deck revisions:
- Constructive risk posture by default: focus on how to succeed, never pile up
  defensive disclaimers or multi-page stop-loss gates; place risks once at the
  end as "solved by team" + "needs decision-maker support".
- Plain, concise business language: state who does what and the business result
  first, translate technical jargon into plain language, keep scannable length.
- Single primary caliber for decision-makers and honest separation between
  verified actuals and unverified targets.
- One home per topic (no cross-section repetition) and multimodal visual proof.
- Explicit disclosure boundaries (internal / board / external_pre_nda / public)
  with deterministic red-line leak enforcement.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ovo_acceptance.verdicts import aggregate

from . import boundary, deck_hygiene, language, visual_planner

POLICY = "editorial-contract/1"
RISK_POSTURES = ("constructive", "balanced", "audit")
VERBOSITIES = ("executive_concise", "standard", "deep")
DISCLOSURE_LEVELS = ("internal", "board", "external_pre_nda", "public")

_EXEC_AUDIENCE_RE = re.compile(
    r"老板|高管|董事|决策|投资|客户|商务|创始人|CEO|CTO|VP|board|investor|executive|client|customer",
    re.IGNORECASE,
)
_EXTERNAL_AUDIENCE_RE = re.compile(
    r"客户|外部|商务|GTM|合作方|买方|client|customer|prospect|partner",
    re.IGNORECASE,
)
_BOARD_AUDIENCE_RE = re.compile(
    r"老板|高管|董事|立项|投资|投决|board|investor|executive",
    re.IGNORECASE,
)
_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
_APPENDIX_RE = re.compile(r"^#{1,3}\s*(附录|参考来源|Appendix|References)", re.IGNORECASE)


def _normalize_choice(value: Any, allowed: Tuple[str, ...], default: str) -> str:
    raw = str(value or "").strip().lower()
    return raw if raw in allowed else default


def resolve_profile(
    constraints: Optional[Dict[str, Any]] = None,
    *,
    audience: str = "",
    intent: str = "",
    kind: str = "report",
) -> Dict[str, Any]:
    """Resolve effective editorial settings from project constraints and audience."""
    cons = constraints if isinstance(constraints, dict) else {}
    aud = str(audience or "")
    intent_key = str(intent or "").strip().lower()

    default_risk = "constructive"
    risk_posture = _normalize_choice(cons.get("risk_posture"), RISK_POSTURES, default_risk)

    is_exec = (
        kind == "deck"
        or intent_key in ("deck", "proposal", "report")
        or bool(_EXEC_AUDIENCE_RE.search(aud))
    )
    default_verbosity = "executive_concise" if is_exec else "standard"
    verbosity = _normalize_choice(cons.get("verbosity"), VERBOSITIES, default_verbosity)

    if _EXTERNAL_AUDIENCE_RE.search(aud):
        default_disclosure = "external_pre_nda"
    elif _BOARD_AUDIENCE_RE.search(aud) or intent_key in ("deck", "proposal"):
        default_disclosure = "board"
    else:
        default_disclosure = "internal"
    disclosure_level = _normalize_choice(cons.get("disclosure_level"), DISCLOSURE_LEVELS, default_disclosure)

    raw_redline = cons.get("redline") or []
    redline = [str(item).strip() for item in raw_redline if str(item).strip()] if isinstance(raw_redline, list) else []
    raw_visuals = cons.get("visual_assets") or []
    visual_assets = [item for item in raw_visuals if item] if isinstance(raw_visuals, list) else []
    return {
        "policy": POLICY,
        "kind": kind,
        "risk_posture": risk_posture,
        "verbosity": verbosity,
        "disclosure_level": disclosure_level,
        "redline": redline,
        "visual_assets": visual_assets,
    }


def compile_directives(
    kind: str = "report",
    *,
    constraints: Optional[Dict[str, Any]] = None,
    audience: str = "",
    intent: str = "",
    stage: str = "draft",
) -> Dict[str, Any]:
    """Compile structured editorial directives and a concise prompt instruction block."""
    profile = resolve_profile(constraints, audience=audience, intent=intent, kind=kind)
    risk = profile["risk_posture"]
    verbosity = profile["verbosity"]
    disclosure = profile["disclosure_level"]
    redline = profile["redline"]
    visuals = profile["visual_assets"]

    lines: List[str] = [
        "核心表达规范：用简单清晰、有人味的业务大白话写清楚「谁做什么、带来什么业务结果」；"
        "专业术语先用一句话翻译人话；标题直接写判断，不写「背景/分析/方案/总结」这类主题词。",
        "去 AI 腔与空话：禁用赋能、助力、打造、闭环、抓手、全链路、端到端、生态、护城河、无缝、一站式、强大、领先；"
        "不用「基于…通过…实现…」「对于…而言」「在…方面」「进行了…」「实现了…的提升」。",
        "内容零重复（单点讲透）：每个主题（计划与预算、产品路线、买方画像等）只在一个主节/主页面讲透，其他位置一句带过，不重复铺表或复读；"
        "与当前决策无关的过程细节（如候选人面试进度、改稿自述、内部编号）不上正文。",
        "口径与诚实边界：面向决策者坚持单一主口径（如总预算+首批启动、售价→单台净赚→单一回本口径），去掉 CM2/去税净收等多口径并列干扰；"
        "严分「已实测/已实采真账」与「待验证/待 RFQ 工程目标」，不给不成熟市场拍虚高 TAM。",
    ]

    if risk == "constructive":
        lines.append(
            "少说风险、聚焦把事做成：不要为了免责在正文反复插「硬止损门/严禁/刚性封顶/跑不通就停」等防御腔，"
            "不要连铺多页风险与风控底线；风险与限制只收束在结尾一处（最多 1 页），写清「① 团队已有明确解法的挑战 ② 尚无现成解法、需决策方支持的事项」。"
        )
    elif risk == "balanced":
        lines.append("风险节制：正文聚焦推进方案与依据，风险和反方观点集中放在结尾一节，不逐节重复。")
    else:
        lines.append("审计模式：可按维度展开风险、反方与边界，但仍需写清每项证据来源与验证状态。")

    if verbosity == "executive_concise":
        lines.append(
            "高管极简视角：短句直白、5 秒扫完重点；每节只落 1 个核心判断，段落控制在 3–4 句以内；"
            "若用于 deck，每页严格控制在 300–450 字内，拒绝把整篇文档硬塞上页面。"
        )

    if disclosure == "external_pre_nda":
        lines.append(
            "对外黑盒保密（Pre-NDA）：只展示可盲测结果、业务价值、标准接口与试点流程；"
            "严禁暴露核心硬件料号、BOM 成本、毛利、供应商、内部工程缺陷、未公开自研路线与未授权客户实名。"
        )
    elif disclosure in ("board", "public"):
        lines.append("对外/上会洁净：清除所有内部访谈编号（如 MTG-xx）、资料索引号、审核议题号与改稿过程自述。")

    if redline:
        sample = "、".join(redline[:12])
        suffix = f" 等共 {len(redline)} 项" if len(redline) > 12 else ""
        lines.append(f"保密红线禁词（0 容忍泄露）：{sample}{suffix}。")

    if kind == "deck" or stage in ("outline", "draft", "platform_adapt"):
        visual_hint = (
            "图文并茂与对应配图：设计文本时必须按章节同步规划对应配图（真实产品照片、实拍样例帧、数据图表、架构流程图或对比图），"
            "每张图必须直接服务该节论点并写清图注与来源，禁止纯文字长墙；公众号配 2.35:1 封面与 16:9/4:3 正文图，"
            "HTML 用 <figure> 图注与响应式宽表，Deck 避免连续 3 页纯文字。"
        )
        if visuals:
            visual_hint += f" 当前已登记 {len(visuals)} 项可用视觉/实拍素材，请在对应章节优先嵌入呈现。"
        lines.append(visual_hint)

    if stage == "platform_adapt":
        lines.append(
            "前端场景适配：公众号正文不放外链跳转（外链转为脚标+文末纯文本 URL）、不用宽于 4 列的复杂表格、段落适配手机屏短读，"
            "内联 SVG 必须保留 viewBox 并设 width=\"100%\" 与 max-width:100%;height:auto 严防右侧溢出，"
            "封面图仅保留 1 句自解释极简金句（删掉眉标、副标、署名与孤立数字）；"
            "公域文章坚持口语简洁、短句直给、问 A 答 A、零陌生内部品牌词、反差保留「却/反倒」转折词；"
            "HTML 保持语义标题、图注与打印友好；Deck 控制单页 300–450 字并兼顾图文混排。"
        )

    if stage == "outline" and risk == "constructive":
        lines.append("大纲结构要求：围绕「核心判断 → 实证与方案 → 落地计划与预期结果 → 结尾一节（风险解法与需支持事项）」组织，不单开多个风险/止损章节。")

    return {
        "profile": profile,
        "rules": {
            "risk_pages_max": 1 if risk != "audit" else 3,
            "risk_structure": "solved_by_team_plus_needs_support" if risk == "constructive" else "standard",
            "single_caliber_metrics": True,
            "one_home_per_topic": True,
            "plain_language_first": True,
            "target_slide_chars": [120, 420] if verbosity == "executive_concise" else [120, 480],
            "max_consecutive_text_only_slides": 2,
            "disclosure_level": disclosure,
            "redline_count": len(redline),
        },
        "prompt_block": "\n".join(lines),
    }


def _split_sections(markdown: str) -> List[Dict[str, str]]:
    sections: List[Dict[str, str]] = []
    current_heading = ""
    current_lines: List[str] = []
    for line in str(markdown or "").splitlines():
        if _APPENDIX_RE.match(line.strip()):
            break
        match = _HEADING_RE.match(line.strip())
        if match:
            if current_heading or current_lines:
                sections.append({"heading": current_heading, "body": "\n".join(current_lines).strip()})
            current_heading = match.group(2).strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_heading or current_lines:
        sections.append({"heading": current_heading, "body": "\n".join(current_lines).strip()})
    return sections


def _bigrams(text: str) -> set:
    cleaned = re.sub(r"[\s，。；、：！？（）()【】\[\]「」\"'·\-–—/|#>*`]", "", str(text or ""))
    if len(cleaned) < 2:
        return set()
    return {cleaned[i:i + 2] for i in range(len(cleaned) - 1)}


def audit_markdown_hygiene(
    markdown: str,
    *,
    constraints: Optional[Dict[str, Any]] = None,
    audience: str = "",
    intent: str = "",
    kind: str = "report",
) -> Dict[str, Any]:
    """Audit a Markdown draft against the user's editorial and executive standards."""
    profile = resolve_profile(constraints, audience=audience, intent=intent, kind=kind)
    risk = profile["risk_posture"]
    verbosity = profile["verbosity"]
    disclosure = profile["disclosure_level"]
    redline = profile["redline"]

    findings: List[Dict[str, Any]] = []
    lang_result = language.audit_text(markdown)
    findings.extend(lang_result.get("findings") or [])
    bound_result = boundary.audit_text(markdown)
    findings.extend(bound_result.get("findings") or [])

    if redline:
        hits = deck_hygiene.redline_audit(markdown, redline)
        if hits:
            findings.append({
                "code": "redline_leak",
                "severity": "error",
                "detail": "草稿命中 %d 项保密红线词：%s；对外前必须脱敏删除"
                % (len(hits), "、".join(h["keyword"] for h in hits[:6])),
                "hits": hits[:10],
            })

    if disclosure != "internal":
        trace_matches: List[str] = []
        for pattern, label in deck_hygiene.INTERNAL_TRACE_PATTERNS:
            found = re.search(pattern, markdown)
            if found:
                trace_matches.append("%s（%s）" % (found.group(0).strip(), label))
        if trace_matches:
            findings.append({
                "code": "internal_trace_leak",
                "severity": "error",
                "detail": "正文残留内部工作痕迹：%s；对外或上会前请改写成正向业务表述"
                % "、".join(trace_matches[:4]),
                "matches": trace_matches[:6],
            })

    sections = _split_sections(markdown)
    risk_headings = [
        sec["heading"] for sec in sections
        if sec["heading"] and any(m in sec["heading"] for m in deck_hygiene.RISK_PAGE_MARKERS)
    ]
    if risk == "constructive" and len(risk_headings) > 1:
        findings.append({
            "code": "risk_section_overuse",
            "severity": "error",
            "detail": "有 %d 个章节专门讲风险/止损/风控（%s）；合并为结尾 1 节写清「已有解法 + 需决策方支持」，不要为了免责连铺风险"
            % (len(risk_headings), "、".join(risk_headings[:4])),
            "sections": risk_headings,
        })

    if risk == "constructive":
        body_defensive = [
            sec["heading"] or "正文" for sec in sections
            if not any(m in sec["heading"] for m in deck_hygiene.RISK_PAGE_MARKERS)
            and any(phrase in sec["body"] for phrase in deck_hygiene.DEFENSIVE_PHRASES)
        ]
        if len(body_defensive) >= 2:
            findings.append({
                "code": "defensive_tone_scattered",
                "severity": "warning",
                "detail": "正文有 %d 处章节反复出现防御性止损/红线措辞（%s）；聚焦把事做成，把风险集中收尾"
                % (len(body_defensive), "、".join(body_defensive[:4])),
            })

    # Cross-section repetition check across distinct ## sections (full or subset repeat).
    titled = [sec for sec in sections if sec["heading"] and len(sec["body"]) >= 40]
    repeated_pairs: List[str] = []
    for idx, left in enumerate(titled):
        lbg = _bigrams(left["body"])
        if not lbg:
            continue
        for right in titled[idx + 1:]:
            rbg = _bigrams(right["body"])
            if not rbg:
                continue
            inter = len(lbg & rbg)
            jaccard = inter / float(len(lbg | rbg))
            containment = inter / float(min(len(lbg), len(rbg)))
            if jaccard >= 0.48 or containment >= 0.72:
                score = max(jaccard, containment)
                repeated_pairs.append("%s ↔ %s (%.0f%%)" % (left["heading"], right["heading"], score * 100))
                break
    if repeated_pairs:
        findings.append({
            "code": "cross_section_repetition",
            "severity": "warning",
            "detail": "存在跨章节内容重复：%s；同一主题只在一处讲透，其余位置一句带过"
            % "；".join(repeated_pairs[:3]),
        })

    # Executive caliber & brevity checks.
    jargon = [term for term in deck_hygiene.CALIBER_JARGON if term in markdown]
    if jargon:
        findings.append({
            "code": "caliber_overload",
            "severity": "warning",
            "detail": "正文出现内部财务术语「%s」；面向决策者建议简化为「单台净赚/毛利率」单一主口径"
            % "、".join(jargon),
        })
    else:
        for left, right, hint in deck_hygiene.DUAL_CALIBER_PAIRS:
            if left in markdown and right in markdown:
                findings.append({"code": "caliber_overload", "severity": "warning", "detail": hint})
                break

    if verbosity == "executive_concise":
        long_paras = [
            len(re.sub(r"\s+", "", para))
            for para in re.split(r"\n{2,}", markdown)
            if para.strip() and not para.lstrip().startswith(("#", "|", ">", "-", "*"))
            and len(re.sub(r"\s+", "", para)) > 260
        ]
        if len(long_paras) >= 2:
            findings.append({
                "code": "executive_verbosity",
                "severity": "warning",
                "detail": "有 %d 段正文超过 260 字（最长 %d 字）；高管视角请拆成短句或结论+要点，方便 5 秒扫完"
                % (len(long_paras), max(long_paras)),
            })

    target_fmt = "deck" if kind == "deck" else ("wechat" if kind == "wechat" else "html")
    visual_plan = visual_planner.plan_visuals_for_document(
        markdown, target_format=target_fmt, visual_assets=profile.get("visual_assets") or [],
    )
    if visual_plan["summary"]["visual_pairing_gap"]:
        findings.append({
            "code": "visual_pairing_missing",
            "severity": "warning",
            "detail": "正文 %d 字未配任何图片或数据表格；建议按 visual_plan 为关键章节配齐对应图示实现图文并茂"
            % visual_plan["summary"]["body_chars"],
            "needs_sourcing": visual_plan["summary"]["needs_sourcing"],
        })

    errors = [item for item in findings if item.get("severity") == "error"]
    warnings = [item for item in findings if item.get("severity") == "warning"]
    return {
        "policy": POLICY,
        "profile": profile,
        "ok": not errors,
        "verdict": aggregate(errors=len(errors), warnings=len(warnings)),
        "findings": findings,
        "counts": {"error": len(errors), "warning": len(warnings)},
        "visual_plan": visual_plan,
    }
