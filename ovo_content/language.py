"""Business-language review for OVO reports and decks.

The rules come from My Taste's business-language and report/deck guidance:
write who does what, for which business result, and put the limitation in one
place. Technical artefact names and AI filler are flagged because they make a
business reader translate the sentence before they can judge it.

This is a mechanical review. It does not rewrite copy and it cannot prove that
a claim is true; it catches the phrases that most often hide a missing subject,
action or result.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

from ovo_acceptance.verdicts import aggregate

POLICY = "business-language/1"

#: Empty claims that usually survive because they sound professional.
AI_FILLER = (
    "赋能",
    "助力",
    "打造",
    "值得注意的是",
    "综上所述",
    "总而言之",
    "降本增效",
    "提质增效",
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
    "腾飞",
    "持续赋能",
    "不断提升",
)

#: English marketing filler. The same words can be legitimate in a quoted
#: technical source; the review only asks whether the sentence still says who
#: does what.
EN_AI_FILLER = (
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

EN_FILLER_PATTERNS = (
    r"\bplay(?:s|ed)? a (?:crucial|key|vital) role\b",
    r"\bit is worth noting that\b",
    r"\bin terms of\b",
    r"\bwith respect to\b",
    r"\bnot only\b[^.]{0,80}\bbut also\b",
    r"\bbased on\b[^.]{0,60}\bthrough\b[^.]{0,60}\bto achieve\b",
)

#: Translationese patterns. These are syntactic, not word bans: the same
#: words can be legitimate when they carry a real relation.
TRANSLATIONESE_PATTERNS = (
    r"基于[^。；\n]{1,40}(?:通过|利用)[^。；\n]{1,40}(?:实现|完成)",
    r"对于[^。；\n]{1,30}而言",
    r"在[^。；\n]{1,30}方面",
    r"围绕[^。；\n]{1,30}(?:进行|开展)",
    r"进行了[^。；\n]{1,30}(?:分析|优化|提升|建设|改造|管理|评估)",
    r"实现了[^。；\n]{1,30}的(?:提升|增长|优化|改善|闭环)",
    r"被(?:认为|广泛采用|称为)",
    r"旨在",
    r"从而",
    r"进而",
)

NOMINALIZATION_PATTERNS = (
    r"进行(?:了)?[^。；\n]{0,20}(?:分析|优化|提升|建设|改造|管理|评估)",
    r"实现(?:了)?[^。；\n]{0,20}(?:提升|增长|优化|改善|闭环)",
)

PASSIVE_PATTERNS = (
    r"得到了[^。；\n]{0,20}",
    r"受到了[^。；\n]{0,20}",
)

SLOGAN_PATTERNS = (
    r"重新定义",
    r"引领(?:未来|行业|时代)",
    r"新纪元",
    r"行业标杆",
    r"世界级",
    r"顶尖",
    r"首个",
    r"颠覆",
)

#: Internal artefact names and enum values. They belong in the method archive,
#: not in a business body.
ENGINE_TERMS = (
    "context_key",
    "needs-validation",
    "evidence.jsonl",
    "product-reasoning.json",
    "02-data/",
    "04-findings/",
    "05-audit/",
    "06-report/",
    "PASS_WITH_GAP",
    "UNPROVEN",
    "UNCHECKED",
)

#: Evidence levels are research shorthand. They are a warning, not a hard
#: error, because they can appear inside a cited user instruction that the
#: product must not silently rewrite.
EVIDENCE_CODES = ("E0", "E1", "E2", "E3", "E4+", "E4-", "E5")
_EVIDENCE_CODE_RE = re.compile(r"(?<![A-Za-z0-9])(?:E0|E1|E2|E3|E4\+|E4-|E5)(?![0-9])")

TOPIC_TITLES = (
    "背景",
    "现状",
    "问题",
    "分析",
    "方案",
    "结论",
    "总结",
    "下一步",
    "议程",
    "附录",
    "市场分析",
    "产品概述",
    "竞争分析",
    "用户分析",
    "需求分析",
    "商业模式",
)

_APPENDIX_RE = re.compile(r"^(#{1,3})\s*(附录|Appendix)", re.IGNORECASE)
_BOUNDARY_RE = re.compile(r"^(#{1,4})\s*(证据边界|边界与停止条件|边界声明|证据与推断边界|边界)\s*$")


def _text(value: Any, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _finding(code: str, severity: str, detail: str, line: Optional[int] = None,
             **extra: Any) -> Dict[str, Any]:
    item: Dict[str, Any] = {"code": code, "severity": severity, "detail": detail}
    if line is not None:
        item["line"] = line
    item.update(extra)
    return item


def _body(text: str) -> str:
    """Review the business body; appendices may keep method vocabulary."""
    lines = str(text or "").splitlines()
    end = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if _APPENDIX_RE.match(stripped) or _BOUNDARY_RE.match(stripped):
            end = index
            break
    return "\n".join(lines[:end])


def _pattern_hits(text: str, patterns: Iterable[str]) -> List[str]:
    hits: List[str] = []
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            value = match.group(0).strip()
            if value and value not in hits:
                hits.append(value)
    return hits


def _line_hits(text: str, patterns: Iterable[str]) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    for line_no, line in enumerate(str(text or "").splitlines(), start=1):
        for pattern in patterns:
            match = re.search(pattern, line)
            if match:
                hits.append({"line": line_no, "match": match.group(0).strip(), "text": line.strip()[:180]})
                break
    return hits


def audit_text(text: str, profile: str = "business") -> Dict[str, Any]:
    """Return language findings for a report; ``profile='technical'`` skips
    internal artefact names and keeps only the readability warnings."""
    raw = str(text or "")
    body = _body(raw)
    findings: List[Dict[str, Any]] = []

    if profile != "technical":
        for term in ENGINE_TERMS:
            if term in body:
                findings.append(_finding(
                    "engine_vocabulary", "error",
                    "正文出现内部术语「%s」；把它移到方法附录，正文只写业务对象、动作和结果" % term,
                    match=term))

    evidence_codes = sorted({match.group(0) for match in _EVIDENCE_CODE_RE.finditer(body)})
    if evidence_codes:
        findings.append(_finding(
            "evidence_code", "info",
            "正文出现证据等级 %s；业务读者不需要先理解研究编码，改成「已观察到 / 有线索 / 仍是假设」"
            % "、".join(evidence_codes[:6]), matches=evidence_codes))

    english_filler = [word for word in EN_AI_FILLER
                      if re.search(r"\b%s\b" % re.escape(word), body, re.IGNORECASE)]
    filler = [word for word in AI_FILLER if word in body] + english_filler
    if filler:
        findings.append(_finding(
            "ai_filler", "warning",
            "正文有 %d 个空泛词：%s；删掉后看句子是否还剩下谁做了什么"
            % (len(filler), "、".join(filler[:6])), matches=filler))

    translationese = _line_hits(body, TRANSLATIONESE_PATTERNS + EN_FILLER_PATTERNS)
    if translationese:
        findings.append(_finding(
            "translationese", "warning",
            "有 %d 处翻译腔；改成「谁做什么、结果是什么」的短句"
            % len(translationese), lines=translationese[:4]))

    nominalization = _line_hits(body, NOMINALIZATION_PATTERNS)
    if nominalization:
        findings.append(_finding(
            "nominalization", "warning",
            "有 %d 处把动作写成了名词；还原成具体动作"
            % len(nominalization), lines=nominalization[:4]))

    passive = _line_hits(body, PASSIVE_PATTERNS)
    if passive:
        findings.append(_finding(
            "passive_voice", "warning",
            "有 %d 处被动句；能确认主语时改成主动"
            % len(passive), lines=passive[:4]))

    slogans = _pattern_hits(body, SLOGAN_PATTERNS)
    if slogans:
        findings.append(_finding(
            "slogan", "warning",
            "有 %d 个口号式表达：%s；换成可核对的客户结果"
            % (len(slogans), "、".join(slogans[:6])), matches=slogans))

    errors = [item for item in findings if item["severity"] == "error"]
    warnings = [item for item in findings if item["severity"] == "warning"]
    notes = [item for item in findings if item["severity"] == "info"]
    return {
        "policy": POLICY,
        "profile": profile,
        "ok": not errors,
        "verdict": aggregate(errors=len(errors), warnings=len(warnings)),
        "findings": findings,
        "counts": {"error": len(errors), "warning": len(warnings), "info": len(notes)},
        "body_chars": len(re.sub(r"\s", "", body)),
    }


def review_pages(pages: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Check deck titles and claims for topic labels and empty language."""
    findings: List[Dict[str, Any]] = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        index = page.get("index")
        role = str(page.get("role") or "")
        title = _text(page.get("title"), 120)
        claim = _text(page.get("claim"), 200)
        joined = "\n".join(part for part in (title, claim) if part)
        if not joined:
            continue
        if title and role in {"argument", "evidence", "chart", "decision"} and (
                title in TOPIC_TITLES or len(re.sub(r"\s", "", title)) <= 4):
            findings.append(_finding(
                "title_is_topic", "warning",
                "标题「%s」是主题名，不是判断；把这一页的结论直接写进标题" % title, index))
        for term in ENGINE_TERMS:
            if term in joined:
                findings.append(_finding(
                    "page_engine_vocabulary", "error",
                    "第 %s 页出现内部术语「%s」；页面只写业务语言" % (index, term), index,
                    match=term))
                break
        for word in AI_FILLER:
            if word in joined:
                findings.append(_finding(
                    "page_ai_filler", "warning",
                    "第 %s 页出现空泛词「%s」；换成谁做什么、结果是什么" % (index, word), index,
                    match=word))
                break
        slogans = _pattern_hits(joined, SLOGAN_PATTERNS)
        if slogans:
            findings.append(_finding(
                "page_slogan", "warning",
                "第 %s 页有口号式表达「%s」；换成可核对的客户结果" % (index, slogans[0]), index,
                match=slogans[0]))
        body = _text(page.get("text"), 600)
        if not body:
            continue
        for term in ENGINE_TERMS:
            if term in body:
                findings.append(_finding(
                    "page_engine_vocabulary", "error",
                    "第 %s 页正文出现内部术语「%s」；页面只写业务对象、动作和结果" % (index, term),
                    index, match=term))
                break
        en_filler = [word for word in EN_AI_FILLER
                     if re.search(r"\b%s\b" % re.escape(word), body, re.IGNORECASE)]
        filler = [word for word in AI_FILLER if word in body] + en_filler
        if len(filler) >= 3:
            findings.append(_finding(
                "page_ai_filler", "warning",
                "第 %s 页正文有 %d 个空泛词：%s；删掉后看句子是否还剩下谁做了什么"
                % (index, len(filler), "、".join(filler[:6])), index, matches=filler[:8]))
        translationese = _line_hits(body, TRANSLATIONESE_PATTERNS + EN_FILLER_PATTERNS)
        if len(translationese) >= 3:
            findings.append(_finding(
                "page_translationese", "warning",
                "第 %s 页正文有 %d 处翻译腔；改成短句、主动语态"
                % (index, len(translationese)), index, lines=translationese[:4]))
    return findings


def summarize(result: Dict[str, Any]) -> str:
    counts = result.get("counts") or {}
    text = "%s · %d error / %d warning" % (
        result.get("verdict", "UNKNOWN"),
        int(counts.get("error") or 0),
        int(counts.get("warning") or 0),
    )
    if counts.get("info"):
        text += " / %d note" % int(counts["info"])
    return text


def business_contract(kind: str = "report") -> str:
    """Short instruction block for host/model prompts and product skills."""
    if kind == "deck":
        return (
            "表达要求：标题写判断，不写「背景/分析/方案/总结」这类主题名；"
            "一页一个主张，用简单清晰的大白话写谁做什么、结果是什么，每页控制在 300–450 字内；"
            "面向决策者坚持单一主口径、严分实测真账与待验证目标、一件事只在一页讲透不重复；"
            "删掉「赋能/助力/打造/闭环/抓手/全链路/端到端/生态/护城河/无缝/一站式/强大/领先」等空话；"
            "不用「基于…通过…实现…」「对于…而言」「在…方面」「进行了…」「实现了…的提升」；"
            "少说风险、拒绝免责腔，风险只放收尾 1 页写清「已有解法 + 需支持事项」；优先穿插实拍图与图表。"
        )
    return (
        "表达要求：用简单清晰、有人味的业务大白话，先写业务主体和动作，再写业务结果；"
        "专业术语先说人话；面向决策者坚持单一主口径、内容不跨节重复；"
        "删掉「赋能/助力/打造/闭环/抓手/全链路/端到端/生态/护城河/无缝/一站式/强大/领先」等空话；"
        "不用「基于…通过…实现…」「对于…而言」「在…方面」「进行了…」「实现了…的提升」；"
        "标题写结论，不写主题；少说风险、不为免责连铺风险段，风险与限制集中收尾一处写清「已有解法 + 需支持」；"
        "内部编号、状态枚举和文件名留在附录。"
    )
