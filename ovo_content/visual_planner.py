"""Text-anchored visual planning and media-pairing check for OVO content outputs.

Ensures articles (WeChat / HTML) and decks are designed *with* matching visuals
(real product photos, sample frames, data charts, architecture diagrams,
comparison visuals) rather than shipping walls of prose.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
_APPENDIX_RE = re.compile(r"^#{1,3}\s*(附录|参考来源|参考链接|Appendix|References)", re.IGNORECASE)
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", re.M)

FORMAT_MEDIA_SPECS: Dict[str, Dict[str, Any]] = {
    "wechat": {
        "cover_ratio": "2.35:1 (900×383px)",
        "inline_ratio": "16:9 或 4:3（宽 ≤1080px，手机屏可读）",
        "min_chart_font_px": 16,
        "notes": "公众号前端不支持外链与 CSS Grid；每 500–800 字建议配 1 张贴合正文论点的图或精简 3–4 列表格，配图必须带简洁图注。",
    },
    "html": {
        "cover_ratio": "16:9 (1600×900px)",
        "inline_ratio": "16:9 或 3:2（响应式自适应，支持高清图与图注）",
        "min_chart_font_px": 14,
        "notes": "独立 HTML 报告/博客使用 <figure>+<figcaption> 承载配图，本地图导出时内联或打包防止断链，宽表加横向滚动容器。",
    },
    "deck": {
        "cover_ratio": "16:9 (1600×900px)",
        "inline_ratio": "16:9 满幅或 4:3 分栏画框（与文字组合提升单页信息密度）",
        "min_chart_font_px": 16,
        "notes": "避免连续 3 页纯文字；每张图/表必须写清主体、承担论点与来源（subject/carries/source）。",
    },
}

_KIND_RULES = (
    ("data_chart", re.compile(r"\d+(?:\.\d+)?%|增长|同比|环比|成本|预算|毛利|销量|收入|测算|财务|回本|占比|BOM", re.I)),
    ("architecture_diagram", re.compile(r"架构|流程|管线|步骤|工作流|同步|系统|链路|阶段|节奏|甘特|里程碑", re.I)),
    ("comparison_visual", re.compile(r"对比|竞品|选型|分层|矩阵|差异|优劣|版本|路线", re.I)),
    ("product_photo", re.compile(r"硬件|设备|样机|实拍|头盔|相机|界面|产品|形态|演示|帧|镜头|原型", re.I)),
)

_KIND_LABELS = {
    "data_chart": "数据图表（柱状/折线/结构图）",
    "architecture_diagram": "架构/流程图",
    "comparison_visual": "对比矩阵/结构示意图",
    "product_photo": "真实产品实拍图/样例帧",
    "editorial_illustration": "场景配图/概念示意图",
}


def _split_sections(markdown: str) -> List[Dict[str, str]]:
    sections: List[Dict[str, str]] = []
    heading = ""
    lines: List[str] = []
    for line in str(markdown or "").splitlines():
        if _APPENDIX_RE.match(line.strip()):
            break
        match = _HEADING_RE.match(line.strip())
        if match:
            if heading or lines:
                sections.append({"heading": heading, "body": "\n".join(lines).strip()})
            heading = match.group(2).strip()
            lines = []
        else:
            lines.append(line)
    if heading or lines:
        sections.append({"heading": heading, "body": "\n".join(lines).strip()})
    return sections


def _infer_kind(heading: str, body: str) -> str:
    combined = f"{heading}\n{body[:400]}"
    for kind, pattern in _KIND_RULES:
        if pattern.search(combined):
            return kind
    return "editorial_illustration"


def _first_claim(body: str) -> str:
    clean = _IMAGE_RE.sub("", body)
    clean = re.sub(r"\[E\d+\]", "", clean)
    for line in clean.splitlines():
        stripped = line.strip().lstrip(">*-0123456789.、 ")
        if len(stripped) >= 12 and not stripped.startswith("|"):
            return stripped[:100]
    return clean.strip()[:100]


def _match_local_asset(heading: str, body: str, assets: Sequence[Any]) -> Optional[str]:
    if not assets:
        return None
    haystack = (heading + " " + body[:300]).lower()
    ascii_tokens = set(re.findall(r"[a-z0-9]{3,}", haystack))
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,}", haystack)
    cjk_bigrams = {run[i:i + 2] for run in cjk_runs for i in range(len(run) - 1)}
    tokens = ascii_tokens | cjk_bigrams
    best: Optional[str] = None
    best_score = 0
    for asset in assets:
        raw = str(asset.get("path") or asset.get("caption") or asset) if isinstance(asset, dict) else str(asset)
        low = raw.lower()
        score = sum(1 for tok in tokens if tok in low)
        if score > best_score:
            best_score = score
            best = raw
    return best if best_score >= 2 else None


def plan_visuals_for_document(
    markdown: str,
    *,
    target_format: str = "wechat",
    title: str = "",
    visual_assets: Optional[Sequence[Any]] = None,
) -> Dict[str, Any]:
    """Build a section-by-section visual pairing plan and check media coverage."""
    fmt = target_format if target_format in FORMAT_MEDIA_SPECS else "html"
    spec = FORMAT_MEDIA_SPECS[fmt]
    assets = list(visual_assets or [])
    sections = _split_sections(markdown)
    all_images = _IMAGE_RE.findall(markdown or "")
    has_any_table = bool(_TABLE_SEP_RE.search(markdown or ""))
    body_chars = len(re.sub(r"\s+", "", str(markdown or "")))

    slots: List[Dict[str, Any]] = []
    # Cover / hero visual slot.
    cover_local = _match_local_asset(title or "", markdown[:240], assets)
    slots.append({
        "slot_id": "V0",
        "position": "cover",
        "anchor_heading": title or "封面 / 头图",
        "carries": f"建立「{title or '本文主题'}」的第一眼产品/场景认知",
        "recommended_kind": _infer_kind(title or "", markdown[:240]),
        "recommended_ratio": spec["cover_ratio"],
        "matched_local_asset": cover_local,
        "sourcing_brief": f"寻找或拍摄与「{title or '主题'}」直接对应的真实主视觉图（{spec['cover_ratio']}，无水印、主体清晰）",
        "status": "embedded" if all_images else ("local_candidate" if cover_local else "needs_sourcing"),
    })

    embedded_sections = 0
    table_sections = 0
    slot_idx = 1
    for sec in sections:
        heading = sec["heading"]
        body = sec["body"]
        if not heading or not body.strip():
            continue
        sec_imgs = _IMAGE_RE.findall(body)
        sec_has_table = bool(_TABLE_SEP_RE.search(body))
        if sec_imgs:
            embedded_sections += 1
        if sec_has_table:
            table_sections += 1
        kind = _infer_kind(heading, body)
        carries = _first_claim(body) or heading
        local = _match_local_asset(heading, body, assets)
        if sec_imgs:
            status = "embedded"
        elif sec_has_table and kind in ("data_chart", "comparison_visual"):
            status = "table_present"
        elif local:
            status = "local_candidate"
        else:
            status = "needs_sourcing"
        slots.append({
            "slot_id": f"V{slot_idx}",
            "position": "inline",
            "anchor_heading": heading,
            "carries": carries,
            "recommended_kind": kind,
            "recommended_kind_label": _KIND_LABELS.get(kind, kind),
            "recommended_ratio": spec["inline_ratio"],
            "matched_local_asset": local,
            "embedded_images": [{"alt": alt, "src": src} for alt, src in sec_imgs],
            "sourcing_brief": f"为小节「{heading}」配一张{_KIND_LABELS.get(kind, kind)}，直接说明「{carries[:60]}」（比例 {spec['inline_ratio']}，配图注与来源）",
            "status": status,
        })
        slot_idx += 1

    needs_sourcing = [s for s in slots if s["status"] == "needs_sourcing"]
    # Require at least one visual or table on substantial multi-section content (>= 800 chars).
    visual_pairing_gap = body_chars >= 800 and not all_images and not has_any_table
    return {
        "format": fmt,
        "format_spec": spec,
        "summary": {
            "body_chars": body_chars,
            "embedded_images": len(all_images),
            "embedded_sections": embedded_sections,
            "table_sections": table_sections,
            "planned_slots": len(slots),
            "needs_sourcing": len(needs_sourcing),
            "visual_pairing_gap": visual_pairing_gap,
        },
        "slots": slots,
    }
