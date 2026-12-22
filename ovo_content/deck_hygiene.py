"""Deck hygiene checks grounded in real executive & external GTM deck failures.

Covers six mechanical blind spots that standard geometry/typography checks miss:
1. Silent schema-alias typos (e.g. ``tier`` instead of ``mode``, ``body_size``
   instead of ``body_font_px``) that previously caused false ``PASS`` verdicts.
2. Trade-secret / Pre-NDA confidentiality red-line leaks (stripping base64
   image data URIs while still scanning HTML comments and body text).
3. Internal working-trace leaks (``MTG-01``, ``N58``, ``替代原稿`` meta-talk).
4. Defensive risk/gate page pile-up (multiple consecutive stop-loss/risk pages
   instead of one constructive risk + support closing slide).
5. Non-adjacent cross-page content repetition and executive multi-caliber clutter.
6. Long runs of text-only slides without imagery, charts, diagrams or tables.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

DOC_FIELD_ALIASES: Dict[str, str] = {
    "tier": "mode",
    "type_floor": "type_scale",
}

PAGE_FIELD_ALIASES: Dict[str, str] = {
    "body_size": "body_font_px",
    "min_body_fs": "min_font_px",
    "median_body_fs": "body_font_px",
    "title_size": "title_font_px",
    "title_fs": "title_font_px",
    "visible_chars": "text_chars",
}

RISK_PAGE_MARKERS = (
    "风险披露",
    "风控底线",
    "止损门",
    "不可触碰红线",
    "经营风控",
    "风险应对",
    "关键风险",
)

DEFENSIVE_PHRASES = (
    "硬止损门",
    "四线止损",
    "四线独立止损",
    "严禁开模",
    "刚性封顶",
    "跑不通就停",
    "不可触碰红线",
    "经营风控底线",
    "免责声明",
)

INTERNAL_TRACE_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"(?<![A-Za-z0-9])MTG-\d{1,3}(?![A-Za-z0-9])", "内部访谈编号"),
    (r"(?:编号|归位|索引|文档|正文|立项)\s*[`「“\"（(]?(?:N\d{2,3}|P\d{2})(?![A-Za-z0-9])", "内部资料索引编号"),
    (r"(?:^|[\s（(，,、])Q[1-9]\s*[-–—/]\s*(?:A|B|C|Q[1-9])", "内部审核议题编号"),
    (r"替代原稿|本页替代|替代高估|剔除牵强|根据上轮|上轮修改|原稿写着|待老板拍板", "修改过程自述"),
)

CALIBER_JARGON = ("CM2", "去税净收", "去税净收入")
DUAL_CALIBER_PAIRS: Tuple[Tuple[str, str, str], ...] = (
    ("全口径", "直接现金", "同时并列「直接现金」与「全口径」两套预算口径，高管汇报建议保留单一主口径"),
    ("现金回本", "全口径回本", "同时并列「现金回本」与「全口径回本」两套回本口径，建议合并为单一主口径"),
)

CONTENT_ROLES = ("argument", "evidence", "chart", "decision")
_DATA_URI_RE = re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\s]+")


def _text(value: Any, limit: int = 400) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _finding(code: str, severity: str, detail: str, page: Optional[int] = None,
             **extra: Any) -> Dict[str, Any]:
    seed = "%s|%s|%s" % (code, page if page is not None else "",
                         re.sub(r"\d+(?:\.\d+)?", "", detail))
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8]
    item: Dict[str, Any] = {
        "id": "%s@%s#%s" % (code, "p%s" % page if page is not None else "deck", digest),
        "code": code,
        "severity": severity,
        "detail": detail,
    }
    if page is not None:
        item["page"] = page
    item.update(extra)
    return item


def check_schema_aliases(doc: Dict[str, Any]) -> List[str]:
    """Reject common misnamed fields so checks are never silently skipped."""
    errors: List[str] = []
    for wrong, right in DOC_FIELD_ALIASES.items():
        if wrong in doc and right not in doc:
            errors.append(
                "document uses %r instead of %r (would silently bypass review checks)"
                % (wrong, right)
            )
    pages = doc.get("pages")
    if isinstance(pages, list):
        for idx, page in enumerate(pages):
            if not isinstance(page, dict):
                continue
            for wrong, right in PAGE_FIELD_ALIASES.items():
                if wrong in page and right not in page:
                    errors.append(
                        "pages[%d] uses %r instead of %r (would silently bypass review checks)"
                        % (idx, wrong, right)
                    )
    return errors


def load_redline_policy(path: str) -> List[str]:
    """Load confidentiality red-line terms from JSON or line-based text file."""
    target = Path(path).expanduser()
    raw = target.read_text(encoding="utf-8")
    terms: List[str] = []
    if target.suffix.lower() == ".json":
        data = json.loads(raw)
        if isinstance(data, list):
            terms.extend(str(item).strip() for item in data if str(item).strip())
        elif isinstance(data, dict):
            for key in ("banned", "terms", "redline", "keywords"):
                rows = data.get(key)
                if isinstance(rows, list):
                    terms.extend(str(item).strip() for item in rows if str(item).strip())
            cats = data.get("categories")
            if isinstance(cats, dict):
                for rows in cats.values():
                    if isinstance(rows, list):
                        terms.extend(str(item).strip() for item in rows if str(item).strip())
    else:
        for line in raw.splitlines():
            clean = line.strip()
            if clean and not clean.startswith("#"):
                terms.append(clean)
    return list(dict.fromkeys(terms))


def redline_audit(text: str, banned_terms: Sequence[str], *,
                  strip_data_uri: bool = True) -> List[Dict[str, str]]:
    """Scan raw deck text/HTML for banned trade-secret or disclosure terms.

    Base64 image payloads are stripped before scanning so embedded photos never
    create false positives, while HTML comments remain scanned to catch leaked
    internal labels.
    """
    cleaned = _DATA_URI_RE.sub("data:image/stripped", str(text or "")) if strip_data_uri else str(text or "")
    lower = cleaned.lower()
    hits: List[Dict[str, str]] = []
    seen = set()
    for term in banned_terms:
        kw = str(term or "").strip()
        if not kw:
            continue
        low = kw.lower()
        if low in seen:
            continue
        seen.add(low)
        pos = -1
        if re.fullmatch(r"[a-z0-9\-]+", low) and len(low) <= 4:
            match = re.search(r"(?<![a-z0-9])" + re.escape(low) + r"(?![a-z0-9])", lower)
            if match:
                pos = match.start()
        else:
            pos = lower.find(low)
        if pos != -1:
            snippet = cleaned[max(0, pos - 24):min(len(cleaned), pos + len(kw) + 36)].replace("\n", " ")
            hits.append({"keyword": kw, "snippet": snippet.strip()})
    return hits


def _page_body(page: Dict[str, Any]) -> str:
    parts = [
        str(page.get("title") or ""),
        str(page.get("claim") or ""),
        str(page.get("text") or ""),
    ]
    return "\n".join(part for part in parts if part.strip())


def review_redline_pages(pages: Iterable[Dict[str, Any]],
                         banned_terms: Sequence[str]) -> List[Dict[str, Any]]:
    if not banned_terms:
        return []
    findings: List[Dict[str, Any]] = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        hits = redline_audit(_page_body(page), banned_terms)
        if not hits:
            continue
        index = page.get("index")
        words = "、".join(hit["keyword"] for hit in hits[:6])
        findings.append(_finding(
            "redline_leak", "error",
            "第 %s 页命中 %d 项保密红线词：%s；对外发送前必须脱敏或删改"
            % (index, len(hits), words),
            index if isinstance(index, int) else None,
            hits=hits[:10],
        ))
    return findings


def review_internal_traces(pages: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        body = _page_body(page)
        if not body:
            continue
        index = page.get("index")
        matched: List[str] = []
        for pattern, label in INTERNAL_TRACE_PATTERNS:
            found = re.search(pattern, body)
            if found:
                matched.append("%s（%s）" % (found.group(0).strip(), label))
        if matched:
            findings.append(_finding(
                "internal_trace_leak", "error",
                "第 %s 页残留内部工作痕迹：%s；对外或上会前请改成正向业务表述"
                % (index, "、".join(matched[:4])),
                index if isinstance(index, int) else None,
                matches=matched[:6],
            ))
    return findings


def _is_risk_page(page: Dict[str, Any]) -> bool:
    title = _text(page.get("title"), 120)
    if not title:
        return False
    return any(marker in title for marker in RISK_PAGE_MARKERS)


def review_defensive_risks(pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    risk_pages = [page for page in pages if isinstance(page, dict) and _is_risk_page(page)]
    if len(risk_pages) > 1:
        indexes = [page.get("index") for page in risk_pages]
        findings.append(_finding(
            "risk_page_overuse", "error",
            "有 %d 页专门讲风险/止损/风控底线（第 %s 页），超过上限 1 页；"
            "合并成收尾 1 页写清「已有解法 + 需决策方支持」，不要为了免责连铺风险页"
            % (len(risk_pages), "、".join(str(i) for i in indexes)),
            pages=indexes,
        ))
    scattered_pages: List[int] = []
    for page in pages:
        if not isinstance(page, dict) or _is_risk_page(page) or page.get("boundary") is True:
            continue
        body = _page_body(page)
        if any(phrase in body for phrase in DEFENSIVE_PHRASES):
            idx = page.get("index")
            if isinstance(idx, int):
                scattered_pages.append(idx)
    limit = max(2, len(pages) // 6)
    if len(scattered_pages) > limit:
        findings.append(_finding(
            "defensive_tone_scattered", "warning",
            "正文有 %d 页（第 %s 页）反复出现防御性止损/红线措辞；"
            "正文应聚焦怎么做成，把风险和验证节点集中交代"
            % (len(scattered_pages), "、".join(str(i) for i in scattered_pages[:6])),
            pages=scattered_pages,
        ))
    return findings


def _bigrams(text: str) -> set:
    body = re.sub(r"[\s，。；、：！？（）()【】\[\]「」\"'·\-–—/|]", "", str(text or ""))
    if len(body) < 2:
        return set()
    return {body[i:i + 2] for i in range(len(body) - 1)}


def review_cross_page_repetition(pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Detect non-adjacent slides repeating the same claim or body content."""
    findings: List[Dict[str, Any]] = []
    content = [p for p in pages if isinstance(p, dict) and p.get("role") in CONTENT_ROLES]
    reported = set()
    for i, left in enumerate(content):
        left_idx = left.get("index")
        left_head = _text("%s %s" % (left.get("title") or "", left.get("claim") or ""), 240)
        left_body = _text(left.get("text") or "", 800)
        left_head_bg = _bigrams(left_head) if len(left_head) >= 18 else set()
        left_body_bg = _bigrams(left_body) if len(left_body) >= 40 else set()
        for right in content[i + 1:]:
            right_idx = right.get("index")
            if not isinstance(left_idx, int) or not isinstance(right_idx, int):
                continue
            # Adjacent slides are already checked by deck._review_duplicate_arguments.
            if abs(right_idx - left_idx) <= 1 or right_idx in reported:
                continue
            right_head = _text("%s %s" % (right.get("title") or "", right.get("claim") or ""), 240)
            right_body = _text(right.get("text") or "", 800)
            head_overlap = 0.0
            if left_head_bg and len(right_head) >= 18:
                rh = _bigrams(right_head)
                if rh:
                    head_overlap = len(left_head_bg & rh) / float(len(left_head_bg | rh))
            body_overlap = 0.0
            body_contain = 0.0
            if left_body_bg and len(right_body) >= 40:
                rb = _bigrams(right_body)
                if rb:
                    inter = len(left_body_bg & rb)
                    body_overlap = inter / float(len(left_body_bg | rb))
                    body_contain = inter / float(min(len(left_body_bg), len(rb)))
            if head_overlap >= 0.58 or body_overlap >= 0.48 or body_contain >= 0.72:
                ratio = max(head_overlap, body_overlap, body_contain)
                reported.add(right_idx)
                findings.append(_finding(
                    "cross_page_repetition", "warning",
                    "第 %d 页与第 %d 页跨页内容重合 %.0f%%；考虑合并或明确各自职责，避免重复讲同一件事"
                    % (right_idx, left_idx, ratio * 100),
                    right_idx, related_page=left_idx, overlap=round(ratio, 2),
                ))
    return findings


def review_visual_density(pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag long runs of text-only slides when visual presence is measured."""
    measured = [p for p in pages if isinstance(p, dict) and isinstance(p.get("has_visual"), bool)]
    if len(measured) < 5:
        return []
    findings: List[Dict[str, Any]] = []
    run: List[int] = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        role = str(page.get("role") or "")
        if role not in ("argument", "evidence", "decision"):
            run = []
            continue
        has_vis = bool(page.get("has_visual") or page.get("visual") or page.get("chart"))
        if has_vis:
            run = []
            continue
        idx = page.get("index")
        if isinstance(idx, int):
            run.append(idx)
            if len(run) == 3:
                findings.append(_finding(
                    "visual_drought", "warning",
                    "连续 3 页（第 %s 页）为纯文字排布，缺少实拍图、图表或结构示意图；"
                    "建议穿插数据图表或产品视觉提升信息密度"
                    % "、".join(str(i) for i in run),
                    idx, pages=list(run),
                ))
    return findings


def review_executive_clarity(pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Catch multi-caliber financial clutter and internal accounting jargon."""
    findings: List[Dict[str, Any]] = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        if page.get("role") not in CONTENT_ROLES:
            continue
        body = _page_body(page)
        if not body:
            continue
        index = page.get("index")
        jargon = [term for term in CALIBER_JARGON if term in body]
        if jargon:
            findings.append(_finding(
                "caliber_overload", "warning",
                "第 %s 页出现内部财务口径术语「%s」；面向决策者建议直白写「单台净赚/毛利率」"
                % (index, "、".join(jargon)),
                index if isinstance(index, int) else None,
                terms=jargon,
            ))
            continue
        for left, right, hint in DUAL_CALIBER_PAIRS:
            if left in body and right in body:
                findings.append(_finding(
                    "caliber_overload", "warning",
                    "第 %s 页%s" % (index, hint),
                    index if isinstance(index, int) else None,
                    pair=[left, right],
                ))
                break
    return findings


def review_card_trailing_void(pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Catch stretched cards whose lower half is dead blank space (the be9121d8 defect)."""
    findings: List[Dict[str, Any]] = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        if page.get("role") in ("cover", "section", "agenda"):
            continue
        raw = page.get("card_trailing_void")
        if raw is None:
            continue
        try:
            void = float(raw)
        except (TypeError, ValueError):
            continue
        index = page.get("index")
        if void >= 0.52:
            findings.append(_finding(
                "card_trailing_void", "error",
                "第 %s 页存在被拉高的半空卡片（底部留白占比 %.0f%% ≥ 52%%）；请取消强行撑满高度，或改用图表/图文双区结构"
                % (index, void * 100),
                index if isinstance(index, int) else None,
                trailing_void=round(void, 2),
            ))
        elif void >= 0.42:
            findings.append(_finding(
                "card_trailing_void", "warning",
                "第 %s 页卡片底部留白偏大（%.0f%% ≥ 42%%）；建议收紧卡片高度并补充指标或图形信息"
                % (index, void * 100),
                index if isinstance(index, int) else None,
                trailing_void=round(void, 2),
            ))
    return findings


def review_bottom_dead_zone(pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag interior pages with unbalanced empty lower stage (>24% dead bottom strip)."""
    findings: List[Dict[str, Any]] = []
    for page in pages:
        if not isinstance(page, dict) or page.get("role") in ("cover", "section", "agenda", "appendix"):
            continue
        geom = page.get("geometry")
        if not isinstance(geom, dict):
            continue
        try:
            bottom = float(geom["y"]) + float(geom["h"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0.1 < bottom < 0.72:
            index = page.get("index")
            findings.append(_finding(
                "bottom_dead_zone", "warning",
                "第 %s 页内容止于画布 %.0f%% 高度，底部存在大片不均衡空白；建议拉齐左右双区高度或补充结论条"
                % (index, bottom * 100),
                index if isinstance(index, int) else None,
                content_bottom=round(bottom, 2),
            ))
    return findings


def review_palette_cohesion(doc: Dict[str, Any], pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Enforce single unified palette family per deck (prevent jarring multi-theme/polarity jumps)."""
    findings: List[Dict[str, Any]] = []
    themes_used = [str(t).strip().lower() for t in (doc.get("themes_used") or []) if str(t).strip()]
    rhythm = str(doc.get("rhythm") or "unified").strip().lower()
    unique_themes = list(dict.fromkeys(themes_used))
    if len(unique_themes) >= 3:
        findings.append(_finding(
            "palette_drift", "error",
            "整份 Deck 混用了 %d 套色系（%s）；应锁定单一主色调体系，通过同色系明度层级与版式变化建立节奏"
            % (len(unique_themes), " / ".join(unique_themes[:4])),
            themes=unique_themes,
        ))
    elif len(unique_themes) == 2 and rhythm != "editorial-contrast":
        findings.append(_finding(
            "palette_drift", "warning",
            "整份 Deck 切换了 2 套不同色系（%s）；建议保持全篇单一统一色调，避免前后深浅割裂"
            % " / ".join(unique_themes),
            themes=unique_themes,
        ))
    return findings


def review_visual_variety(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flag repetitive generic SVG templates (>=3 uses or consecutive duplicates)."""
    findings: List[Dict[str, Any]] = []
    kinds = [str(k).strip().lower() for k in (doc.get("visual_kinds") or [])]
    if len(kinds) < 3:
        return findings
    counts: Dict[str, List[int]] = {}
    prev_k = ""
    for idx, k in enumerate(kinds, start=1):
        if not k or k in ("svg", "image"):
            prev_k = ""
            continue
        counts.setdefault(k, []).append(idx)
        if k == prev_k:
            findings.append(_finding(
                "visual_kind_overuse", "warning",
                "第 %d 页与第 %d 页连续重复使用同一图形模板「%s」；请按本页内容形态切换或定制 SVG"
                % (idx - 1, idx, k),
                idx, kind=k,
            ))
        prev_k = k
    for k, page_nums in counts.items():
        if len(page_nums) >= 3:
            findings.append(_finding(
                "visual_kind_overuse", "error",
                "整份 Deck 重复套用同一图形模板「%s」达 %d 次（第 %s 页）；请按每页业务心智模型选用或定制不同图形"
                % (k, len(page_nums), "、".join(str(p) for p in page_nums)),
                kind=k, pages=page_nums,
            ))
    return findings


def review_route_variety(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flag 3+ consecutive interior slides repeating the exact same page design route."""
    findings: List[Dict[str, Any]] = []
    raw_routes = doc.get("page_routes") or []
    routes = [
        str(r.get("route") if isinstance(r, dict) else r).strip().lower()
        for r in raw_routes
    ]
    if len(routes) < 4:
        return findings
    streak = 1
    for i in range(1, len(routes)):
        if routes[i] and routes[i] == routes[i - 1]:
            streak += 1
            if streak == 3:
                findings.append(_finding(
                    "route_monotony", "warning",
                    "第 %d–%d 页连续 3 页使用同一页面设计路线「%s」；请按配色明度阶梯切换色块分栏、无框大屏或瑞士列表"
                    % (i - 1, i + 1, routes[i]),
                    i + 1, route=routes[i],
                ))
        else:
            streak = 1
    return findings


def review_aesthetic_cliche(doc: Dict[str, Any], pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag legacy boxed-card overuse so Studio decks stay editorial and frameless."""
    findings: List[Dict[str, Any]] = []
    legacy = [int(p) for p in (doc.get("legacy_card_slides") or []) if isinstance(p, int)]
    total = len([p for p in pages if isinstance(p, dict)]) or len(doc.get("page_routes") or [])
    if total >= 3 and legacy and len(legacy) >= max(2, int(total * 0.5)):
        findings.append(_finding(
            "legacy_card_overuse", "warning",
            "有 %d/%d 页使用旧版圆角套娃卡片模式（legacy_cards，第 %s 页）；建议改用建筑级 1px 裁切网格（gallery_spread / exhibition_grid / frameless_stage）"
            % (len(legacy), total, "、".join(str(p) for p in legacy[:6])),
            pages=legacy,
        ))
    return findings


def review_hygiene(doc: Dict[str, Any], pages: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run all real-world deck hygiene checks for ``ovo.deck-review/1``."""
    findings: List[Dict[str, Any]] = []
    redline = doc.get("redline")
    if isinstance(redline, list) and redline:
        findings.extend(review_redline_pages(pages, redline))
    findings.extend(review_internal_traces(pages))
    findings.extend(review_defensive_risks(pages))
    findings.extend(review_cross_page_repetition(pages))
    findings.extend(review_visual_density(pages))
    findings.extend(review_card_trailing_void(pages))
    findings.extend(review_bottom_dead_zone(pages))
    findings.extend(review_palette_cohesion(doc, pages))
    findings.extend(review_visual_variety(doc))
    findings.extend(review_route_variety(doc))
    findings.extend(review_aesthetic_cliche(doc, pages))
    findings.extend(review_executive_clarity(pages))
    return findings
