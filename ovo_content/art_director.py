"""3-Stage Creative Director for Folovo Studio Decks.

Implements the explicit design-reasoning chain:
  Stage 1: Content Analysis  -> Aesthetic Style Archetype (风格定调)
  Stage 2: Style             -> Single Unified Palette & Same-Hue Tonal System (色调体系)
  Stage 3: Palette + Style   -> Per-Page Design Routes (逐页设计路线编排)
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import design_systems


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = str(hex_color or "").strip().lstrip("#")
    if len(h) != 6:
        return (20, 24, 29)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (20, 24, 29)


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def _mix_hex(c1: str, c2: str, weight_c1: float) -> str:
    w = max(0.0, min(1.0, float(weight_c1)))
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    return _rgb_to_hex((r1 * w + r2 * (1.0 - w), g1 * w + g2 * (1.0 - w), b1 * w + b2 * (1.0 - w)))


def _rel_luminance(hex_color: str) -> float:
    rgb = [c / 255.0 for c in _hex_to_rgb(hex_color)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(fg: str, bg: str) -> float:
    l1, l2 = _rel_luminance(fg), _rel_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


#: 6 distinct studio style archetypes (each dictates surface, border, typography & route cadence)
STYLE_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "quiet-luxury-editorial": {
        "name": "静奢机构编辑风 · Quiet Luxury Editorial",
        "surface_philosophy": "温润纸面＋同色系深色块切割（Color Band）＋极细 1px 规则线，摒弃套娃圆角卡片",
        "border_mode": "hairline",
        "radius": "4px",
        "preferred_palettes": (
            "pine-amber", "prussian-shinbashi", "celadon-laurel",
            "cream-espresso", "rose-slate", "executive-editorial",
        ),
        "default_palette": "pine-amber",
        "keywords": (
            "bp", "pitch", "vc", "投资", "融资", "年报", "述职", "董事会", "商业计划",
            "审计", "财务", "核验", "计费", "finops", "coss", "计量", "账单", "开源标准",
        ),
        "route_cadence": (
            "color_band_thesis", "frameless_stage", "big_stat_canvas",
            "editorial_table_split", "full_bleed_diagram", "editorial_columns",
        ),
    },
    "optical-hardware-atelier": {
        "name": "精密硬件与空间光学风 · Optical Hardware Atelier",
        "surface_philosophy": "专业暗房监视器底色＋无框发光矢量图＋精密坐标标尺线与角标，拒绝平庸 SaaS 卡片",
        "border_mode": "frameless-reticle",
        "radius": "6px",
        "preferred_palettes": (
            "cyber-mint", "seasalt-abyss", "obsidian-signal", "technical-precision",
        ),
        "default_palette": "cyber-mint",
        "keywords": (
            "360", "全景", "影像", "相机", "光学", "硬件", "头盔", "面捕", "动捕",
            "无人机", "具身", "机器人", "nle", "剪辑", "空间", "芯片", "hardware", "spatial", "video",
        ),
        "route_cadence": (
            "frameless_stage", "full_bleed_diagram", "color_band_thesis",
            "big_stat_canvas", "editorial_table_split", "editorial_columns",
        ),
    },
    "cinema-broadcast-data": {
        "name": "电影感暗场数据大屏风 · Cinema Broadcast Data",
        "surface_philosophy": "深邃暗场径向微光＋零外框悬浮多维图表＋金属渐变聚光数据条，强聚焦与背景降噪",
        "border_mode": "frameless-glow",
        "radius": "8px",
        "preferred_palettes": (
            "midnight-champagne", "cartier-obsidian", "acid-noir", "neo-opulence", "future-dusk",
        ),
        "default_palette": "midnight-champagne",
        "keywords": (
            "web3", "settlement", "结算", "可信", "agent", "yzi", "residency", "crypto",
            "汽车", "suv", "新能源", "销量", "交付", "发布会", "keynote", "大屏", "基础设施", "infra",
        ),
        "route_cadence": (
            "frameless_stage", "color_band_thesis", "big_stat_canvas",
            "editorial_table_split", "full_bleed_diagram", "editorial_columns",
        ),
    },
    "haute-couture-magazine": {
        "name": "高定画册与品牌时尚风 · Haute Couture Magazine",
        "surface_philosophy": "大幅非对称纯色切块＋高对比衬线主标题＋画廊留白张力，0px 锐角，禁用发光与圆角套娃",
        "border_mode": "split-bleed",
        "radius": "0px",
        "frameless_widgets": True,
        "preferred_palettes": (
            "maison-oxblood", "gallery-monolith", "cartier-obsidian", "hermes-caramel",
            "bordeaux-lv", "emerald-coral", "pomegranate-apricot", "crimson-fog", "titian-celadon",
        ),
        "default_palette": "emerald-coral",
        "keywords": (
            "奢华", "高端", "卡地亚", "爱马仕", "珠宝", "高定", "时尚", "美妆",
            "消费", "品牌", "零售", "活动", "女性", "luxury", "fashion", "brand", "consumer",
        ),
        "route_cadence": (
            "gallery_spread", "exhibition_grid", "color_band_thesis",
            "frameless_stage", "editorial_table_split", "full_bleed_diagram",
        ),
    },
    "architectural-monograph": {
        "name": "建筑静奢画册风 · Architectural Monograph",
        "surface_philosophy": "建筑级网格＋杂志级留白＋极细 1px 裁切线与角标＋0px 锐角＋无框交互演示器，彻底告别松针绿/暗房 AI 味",
        "border_mode": "crop-marks",
        "radius": "0px",
        "frameless_widgets": True,
        "preferred_palettes": (
            "gallery-monolith", "maison-oxblood", "mocha-lacquer", "cream-espresso", "terracotta-atelier",
        ),
        "default_palette": "gallery-monolith",
        "keywords": (
            "画册", "展陈", "美术馆", "monograph", "gallery", "architecture", "lookbook",
            "静奢", "建筑网格", "the row", "celine", "kinfolk", "cereal", "策展",
        ),
        "route_cadence": (
            "gallery_spread", "exhibition_grid", "color_band_thesis",
            "frameless_stage", "editorial_table_split", "full_bleed_diagram",
        ),
    },
    "avant-garde-exhibition": {
        "name": "先锋时装展陈风 · Avant-Garde Exhibition",
        "surface_philosophy": "解构式等宽编号索引 [01]＋非对称 34/66 杂志跨页＋1px 极黑裁切线＋纯平单色高反差，零圆角零渐变零光晕",
        "border_mode": "deconstructed-index",
        "radius": "0px",
        "frameless_widgets": True,
        "preferred_palettes": (
            "runway-monochrome", "klein-editorial", "maison-oxblood", "cartier-obsidian", "hermes-caramel",
        ),
        "default_palette": "runway-monochrome",
        "keywords": (
            "先锋", "时装", "runway", "avant-garde", "margiela", "acne", "loewe",
            "032c", "exhibition", "editorial spread", "解构", "先锋设计",
        ),
        "route_cadence": (
            "exhibition_grid", "gallery_spread", "frameless_stage",
            "color_band_thesis", "editorial_table_split", "full_bleed_diagram",
        ),
    },
    "swiss-precision-tech": {
        "name": "瑞士网格与开发者工程风 · Swiss Precision Tech",
        "surface_philosophy": "严格瑞士细格网＋极锐圆角＋等宽索引编号＋无装饰结构表，信息密度极高且零冗余",
        "border_mode": "swiss-rule",
        "radius": "2px",
        "preferred_palettes": (
            "butter-cobalt", "cloud-teal", "klein-editorial", "veronese-ink", "research-intelligence",
        ),
        "default_palette": "butter-cobalt",
        "keywords": (
            "研报", "白皮书", "智库", "sdk", "api", "protocol", "saas", "developer",
            "benchmark", "research", "survey", "评测", "研究", "技术白皮书",
        ),
        "route_cadence": (
            "editorial_table_split", "big_stat_canvas", "color_band_thesis",
            "full_bleed_diagram", "editorial_columns", "frameless_stage",
        ),
    },
    "botanical-atelier-story": {
        "name": "人文策展与静谧叙事风 · Botanical Atelier Story",
        "surface_philosophy": "温润自然纸色＋低饱和色块柔和过渡＋杂志分栏阅读流，兼具温度与格调",
        "border_mode": "editorial-soft",
        "radius": "6px",
        "preferred_palettes": (
            "matcha-coral", "mist-violet", "dusk-peach", "butter-mountain",
            "mocha-lacquer", "terracotta-atelier", "post-natural",
        ),
        "default_palette": "matcha-coral",
        "keywords": (
            "教育", "人文", "出版", "书籍", "课程", "艺术", "建筑", "美学",
            "文旅", "餐饮", "生活", "创作者", "小红书", "lifestyle", "editorial",
        ),
        "route_cadence": (
            "color_band_thesis", "editorial_columns", "big_stat_canvas",
            "full_bleed_diagram", "frameless_stage", "editorial_table_split",
        ),
    },
}

#: All 11 per-page architectural design routes
PAGE_ROUTES: Tuple[str, ...] = (
    "split_band_cover",
    "frameless_stage",
    "color_band_thesis",
    "big_stat_canvas",
    "editorial_table_split",
    "full_bleed_diagram",
    "editorial_columns",
    "keynote_motion",
    "gallery_spread",
    "exhibition_grid",
    "manifesto_closer",
)

#: Fashion / Architectural styles that default to zero-card, 1px hairline grammar
EDITORIAL_EXHIBITION_STYLES: Tuple[str, ...] = (
    "architectural-monograph",
    "avant-garde-exhibition",
    "haute-couture-magazine",
)


def _kw_in(kw: str, haystack: str) -> bool:
    if kw.isascii():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", haystack))
    return kw in haystack


def analyze_content_to_style(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Stage 1: Analyze deck content (metadata + actual slides) and select a Style Archetype."""
    explicit_style = str(spec.get("style") or "").strip().lower()
    slides = [s for s in (spec.get("slides") or []) if isinstance(s, dict)]

    # Build content corpus from both metadata and actual slide headlines/leads
    meta_text = " ".join([
        str(spec.get("title") or ""),
        str(spec.get("industry") or ""),
        str(spec.get("purpose") or ""),
        str(spec.get("audience") or ""),
        str(spec.get("brand") or ""),
    ]).lower()
    slide_text = " ".join(
        f"{s.get('title') or ''} {s.get('lead') or ''} {s.get('eyebrow') or ''}"
        for s in slides[:14]
    ).lower()

    # Count structural content signals
    table_count = sum(1 for s in slides if isinstance(s.get("table"), dict))
    cinema_visuals = sum(
        1 for s in slides
        if isinstance(s.get("visual") or s.get("left_visual"), dict)
        and str((s.get("visual") or s.get("left_visual")).get("kind") or "")
        in ("band_timeline", "cinematic_trend", "spotlight_bars", "spatial_projection", "protocol_sequence")
    )
    scores: Dict[str, float] = {}
    matched_terms: Dict[str, List[str]] = {}
    for sid, cfg in STYLE_ARCHETYPES.items():
        sc = 0.0
        hits: List[str] = []
        for kw in cfg["keywords"]:
            if _kw_in(kw, meta_text):
                sc += 3.0
                hits.append(kw)
            elif _kw_in(kw, slide_text):
                sc += 1.0
                hits.append(kw)
        if sid == "cinema-broadcast-data" and cinema_visuals >= 2:
            sc += 1.5
        if sid in ("quiet-luxury-editorial", "swiss-precision-tech") and table_count >= 2:
            sc += 1.0
        scores[sid] = sc
        matched_terms[sid] = hits[:6]

    if explicit_style in STYLE_ARCHETYPES:
        chosen = explicit_style
        reason = f"按指定风格「{STYLE_ARCHETYPES[chosen]['name']}」执行整套版式与色彩策略"
    else:
        best = max(scores.items(), key=lambda kv: kv[1])
        chosen = best[0] if best[1] > 0 else "quiet-luxury-editorial"
        terms_str = "、".join(matched_terms.get(chosen) or ["通用商业内容"])
        reason = f"内容信号（{terms_str}）最匹配「{STYLE_ARCHETYPES[chosen]['name']}」"

    cfg = STYLE_ARCHETYPES[chosen]
    return {
        "style": chosen,
        "name": cfg["name"],
        "surface_philosophy": cfg["surface_philosophy"],
        "border_mode": cfg["border_mode"],
        "radius": cfg["radius"],
        "frameless_widgets": bool(cfg.get("frameless_widgets", cfg["border_mode"] in ("crop-marks", "deconstructed-index", "split-bleed", "hairline", "swiss-rule"))),
        "signals": {
            "slide_count": len(slides),
            "table_slides": table_count,
            "data_visual_slides": cinema_visuals,
            "matched_terms": matched_terms.get(chosen) or [],
        },
        "rationale": reason,
    }


def compute_tonal_ladder(theme_id: str) -> Dict[str, Any]:
    """Derive a complete same-hue tonal ladder from ONE unified palette (WCAG AA guaranteed)."""
    spec = design_systems.get_theme(theme_id)
    c = dict(spec["colors"])
    is_dark = spec["polarity"] == "dark"

    if is_dark:
        # Darkroom unified family: band_bg stays strictly in the palette's curated surface hue (never mixing complementary accent into bg)
        band_bg = _mix_hex(c["surface_2"], c["surface"], 0.75)
        if _contrast(c["ink"], band_bg) < 7.0:
            band_bg = _mix_hex(c["surface"], c["bg"], 0.65)
        band_ink = c["ink"]
        band_muted = c["muted"]
        band_accent = c["accent"]
        if _contrast(band_accent, band_bg) < 4.5:
            band_accent = c["accent_2"] if _contrast(c["accent_2"], band_bg) >= 4.5 else _mix_hex(c["accent"], "#FFFFFF", 0.62)
        if _contrast(band_accent, band_bg) < 4.5:
            band_accent = _mix_hex(c["accent"], "#FFFFFF", 0.45)
        band_line = _mix_hex(band_accent, c["line"], 0.42)
        wash_bg = _mix_hex(c["surface"], c["bg"], 0.50)
    else:
        # Light editorial unified family: band_bg is a deep rich slab of the SAME primary accent hue!
        # E.g. pine-amber (#365B4C) -> deep forest pine (#1E382E) with warm cream ink (#F6F2EA)!
        band_bg = _mix_hex(c["accent"], "#0B0F12", 0.68)
        band_ink = _mix_hex(c["bg"], "#FFFFFF", 0.55)
        if _contrast(band_ink, band_bg) < 7.5:
            band_bg = _mix_hex(c["accent"], "#080B0E", 0.52)
            band_ink = "#F7F4ED"
        band_muted = _mix_hex(band_ink, band_bg, 0.74)
        # Ensure accent on dark band pops cleanly (preserve palette's signature accent_2 hue, e.g. amber gold on pine green!)
        band_accent = c["accent_2"]
        if _contrast(band_accent, band_bg) < 4.8:
            cand = _mix_hex(c["accent_2"], "#FFF8E8", 0.68)
            band_accent = cand if _contrast(cand, band_bg) >= 4.8 else _mix_hex(c["accent_2"], "#FFFFFF", 0.48)
        if _contrast(band_accent, band_bg) < 4.5:
            band_accent = _mix_hex(c["accent"], "#FFFFFF", 0.42)
        if _contrast(band_accent, band_bg) < 4.5:
            band_accent = "#F0C975"
        band_line = _mix_hex(band_ink, band_bg, 0.22)
        wash_bg = _mix_hex(c["accent"], c["bg"], 0.06)

    return {
        "theme": spec["id"],
        "name": spec["name"],
        "polarity": spec["polarity"],
        "colors": c,
        "tonal": {
            "band_bg": band_bg,
            "band_ink": band_ink,
            "band_muted": band_muted,
            "band_accent": band_accent,
            "band_line": band_line,
            "wash_bg": wash_bg,
        },
        "chart_series": list(spec["chart_series"]),
        "typography": dict(spec["typography"]),
        "motif": spec["motif"],
    }


def select_palette_for_style(
    style_info: Dict[str, Any],
    *,
    requested_theme: str = "",
) -> Dict[str, Any]:
    """Stage 2: Select ONE unified palette from the Style Archetype's curated family."""
    style_id = str(style_info.get("style") or "quiet-luxury-editorial")
    cfg = STYLE_ARCHETYPES.get(style_id, STYLE_ARCHETYPES["quiet-luxury-editorial"])
    req = str(requested_theme or "").strip().lower()
    req = design_systems.THEME_ALIASES.get(req, req)

    if req in design_systems.DESIGN_SYSTEMS:
        chosen = req
        in_family = chosen in cfg["preferred_palettes"]
        note = (
            f"在「{cfg['name']}」适配色池内锁定单一主色「{design_systems.get_theme(chosen)['name']}」"
            if in_family else
            f"按指定单一主色「{design_systems.get_theme(chosen)['name']}」构建同色系明度阶梯（适配「{cfg['name']}」）"
        )
    else:
        chosen = cfg["default_palette"]
        note = f"由「{cfg['name']}」自动锁定单一统一主色「{design_systems.get_theme(chosen)['name']}」，全篇一以贯之"

    ladder = compute_tonal_ladder(chosen)
    ladder["compatible_pool"] = list(cfg["preferred_palettes"])
    ladder["rationale"] = note
    return ladder


#: Presentation delivery modes that govern motion choreography vs static reading
DELIVERY_MODES: Dict[str, Dict[str, Any]] = {
    "stage_keynote": {
        "name": "舞台 Keynote 自动动效模式",
        "principle": "演讲者手里只有一只翻页键：动效自动演进、画面零干扰、绝不把演示做成满屏滑块的仿真实验",
        "default_route": "keynote_motion",
        "prefer_widgets": ("frame_scrubber", "before_after_slider", "scenario_morph"),
        "avoid_widgets": ("param_simulator",),
        "defaults": {"autoplay": True, "minimal": True, "max_cards_with_motion": 0},
    },
    "executive_read": {
        "name": "机构精读与静态交付模式",
        "principle": "适合投资人传阅、董事会材料与 PDF 打印：以二维编辑版式与数据表格为主，不强行堆动效",
        "default_route": "color_band_thesis",
        "prefer_widgets": (),
        "avoid_widgets": ("param_simulator",),
        "defaults": {"autoplay": False, "minimal": True, "max_cards_with_motion": 3},
    },
    "qa_sandbox": {
        "name": "答疑试算沙盘模式（显式启用）",
        "principle": "仅当用户明确要求现场调参测算（如财务/定价/参数敏感性）时启用多滑块 param_simulator",
        "default_route": "big_stat_canvas",
        "prefer_widgets": ("param_simulator", "before_after_slider", "frame_scrubber"),
        "avoid_widgets": (),
        "defaults": {"autoplay": False, "minimal": False, "max_cards_with_motion": 2},
    },
}


def infer_delivery_mode(spec: Dict[str, Any]) -> str:
    """Infer presentation delivery mode (stage_keynote / executive_read / qa_sandbox)."""
    explicit = str(spec.get("delivery_mode") or "").strip().lower()
    if explicit in DELIVERY_MODES:
        return explicit
    purpose = " ".join([
        str(spec.get("purpose") or ""),
        str(spec.get("audience") or ""),
        str(spec.get("title") or ""),
    ]).lower()
    slides = [s for s in (spec.get("slides") or []) if isinstance(s, dict)]
    has_motion = any(
        isinstance(s.get("interactive"), dict)
        or str(s.get("layout") or "").strip().lower() == "keynote_motion"
        for s in slides
    )
    if any(k in purpose for k in ("sandbox", "calculator", "试算", "沙盘", "测算器", "仿真")):
        return "qa_sandbox"
    if has_motion or any(k in purpose for k in ("keynote", "launch", "stage", "demo", "发布会", "演讲", "舞台", "路演")):
        return "stage_keynote"
    return "executive_read"


def _classify_slide_route(
    slide: Dict[str, Any],
    index: int,
    total: int,
    style_id: str,
    prev_route: str,
    route_counts: Dict[str, int],
) -> Tuple[str, str]:
    """Pick the strongest visual design route for one slide without adjacent repetition."""
    explicit = str(slide.get("route") or "").strip().lower()
    if explicit in PAGE_ROUTES:
        return explicit, "采用页面显式指定的设计路线"

    layout = str(slide.get("layout") or "").strip().lower()
    role = str(slide.get("role") or "").strip().lower()
    vis = slide.get("visual") or slide.get("interactive") or slide.get("left_visual")
    v_kind = str(vis.get("kind") or vis.get("type") or "").strip().lower() if isinstance(vis, dict) else ""
    has_interactive = isinstance(slide.get("interactive"), dict) or v_kind in (
        "before_after_slider", "before_after_compare", "compare_slider", "auto_wipe",
        "scenario_morph", "metric_morph", "keynote_scenarios",
        "frame_scrubber", "sequence_scrubber", "cinema_reel", "panorama_viewer", "angle_scrubber",
    )
    has_table = isinstance(slide.get("table"), dict)
    has_cards = bool(slide.get("cards"))
    has_kpis = bool(slide.get("kpis"))

    # 0. Explicit keynote_motion or clean interactive motion slide without card clutter
    if layout == "keynote_motion" or (has_interactive and not has_cards and not has_table):
        return "keynote_motion", "舞台 Keynote 极简双区：左 34% 核心判断＋右 66% 自动动效主舞台，单键翻页免去细碎操作"

    # 1. Cover slide -> split_band_cover
    if index == 1 or role == "cover" or layout in ("hero_split", "hero_bento"):
        return "split_band_cover", "封面采用非对称色块/暗房双区开篇，2×2 指标配无框主题图"

    # 2. Final / closing / boundary slide -> manifesto_closer
    if index == total or layout == "closing_cta" or role == "decision":
        return "manifesto_closer", "收官页采用同色系深色签名栏＋边界核验矩阵收束全篇"

    # 3. Wide landscape visuals (Gantt, before_after, pipeline, roadmap) -> full_bleed_diagram
    if layout in ("arch_cards", "roadmap_track") or v_kind in ("gantt_schedule", "before_after", "pipeline", "roadmap"):
        return "full_bleed_diagram", "横向流程/甘特/前后对比采用满幅无框画布＋底部极细三分栏结论"

    # 4. Data table + visual -> editorial_table_split
    if has_table or layout in ("table_chart", "table_kpis"):
        return "editorial_table_split", "数据对照页采用瑞士水平规则表＋无外框图形侧栏"

    # 5. Broadcast / cinema multi-dimensional visual -> frameless_stage
    if layout == "cinema_dashboard" or v_kind in ("band_timeline", "cinematic_trend", "spotlight_bars"):
        return "frameless_stage", "多维数据大屏采用零外框悬浮画布＋单细线大号数字聚光列"

    # 6. Pure cards / pillars without visual -> exhibition_grid (for fashion/arch) or editorial_columns
    if not vis and (has_cards or has_kpis):
        if style_id in EDITORIAL_EXHIBITION_STYLES:
            return "exhibition_grid", "采用建筑级 1px 裁切网格展墙＋等宽编号索引，零圆角卡片与杂志级负空间"
        return "editorial_columns", "多要点论证采用无边框瑞士杂志纵线分栏＋大号序号索引"

    # 7. Visual + cards/bullets -> fashion/arch styles prioritize gallery_spread; others alternate cleanly
    if style_id in EDITORIAL_EXHIBITION_STYLES:
        ed_candidates = ("gallery_spread", "color_band_thesis", "frameless_stage")
        for cand in ed_candidates:
            if cand != prev_route:
                return cand, (
                    "采用非对称 35/65 杂志画册跨页：左侧大尺度论点与负空间＋右侧 1px 裁切无框舞台"
                    if cand == "gallery_spread" else (
                        "采用同色系实色左栏承载核心判断＋右侧大画幅无框业务图"
                        if cand == "color_band_thesis"
                        else "采用零外框数据展陈画布＋极细 1px 聚光指标列"
                    )
                )
        chosen = min(ed_candidates, key=lambda r: route_counts.get(r, 0))
        return chosen, "按高定画册节奏均衡切换跨页、色块与无框展陈"

    #    - Deep structural/protocol/receipt/flywheel diagrams shine with color_band_thesis (solid left thesis rail + unboxed diagram)
    #    - Analytical quadrant/radar/metric_matrix/funnel shine with big_stat_canvas (hairline text column + soft tonal wash stage)
    prefer_band = v_kind in ("receipt_audit", "trust_boundary", "protocol_sequence", "feedback_loop", "spatial_projection", "isometric_stack")
    candidates = ("color_band_thesis", "big_stat_canvas") if prefer_band else ("big_stat_canvas", "color_band_thesis")

    # Avoid adjacent repetition AND balance total usage across the deck
    for cand in candidates:
        if cand != prev_route:
            return cand, (
                "采用同色系实色左栏承载核心判断＋右侧大画幅无框业务图"
                if cand == "color_band_thesis"
                else "采用无框极细线要点列＋同色系微光浅底承托专业图形"
            )
    chosen = min(candidates, key=lambda r: route_counts.get(r, 0))
    return chosen, "按全篇节奏均衡分配页面设计路线"


def plan_page_routes(
    style_info: Dict[str, Any],
    palette_info: Dict[str, Any],
    slides: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Stage 3: Assign a tailored, non-monotonous design route to every slide."""
    style_id = str(style_info.get("style") or "quiet-luxury-editorial")
    total = len(slides)
    plan: List[Dict[str, Any]] = []
    prev_route = ""
    counts: Dict[str, int] = {}
    for idx, slide in enumerate(slides, start=1):
        route, reason = _classify_slide_route(slide, idx, total, style_id, prev_route, counts)
        counts[route] = counts.get(route, 0) + 1
        prev_route = route
        plan.append({
            "page": idx,
            "route": route,
            "polarity": palette_info["polarity"],
            "uses_color_band": route in ("split_band_cover", "color_band_thesis", "manifesto_closer"),
            "reason": reason,
        })
    return plan


def propose_visual_directions(context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Curate 3 distinct non-AI-cliché visual directions rooted in fashion, architecture & exhibition design.

    Explicitly avoids the overused AI binary ("ivory + pine green + amber" vs
    "obsidian + neon cyan/blue-purple darkroom") and enforces 0px architectural
    grids, 1px crop marks, magazine negative space, frameless interactive widgets,
    and restrained reveal transitions.
    """
    ctx = context if isinstance(context, dict) else {}
    topic = str(ctx.get("title") or ctx.get("industry") or ctx.get("purpose") or "").strip()
    curated = (
        (
            "architectural-monograph",
            "gallery-monolith",
            "方向 A · 建筑静奢画册（The Row / Céline / 安藤忠雄 / Kinfolk）",
            "原生暖石膏纸面 + 炭墨衬线字脊 + 单一美术馆朱砂印记；0px 锐角 + 1px 四角裁切线 + 杂志级大留白 + 无框交互演示器",
            "适合创始人 BP、战略方案、高定品牌与机构叙事——冷静权威但绝非大众松针绿模板",
        ),
        (
            "avant-garde-exhibition",
            "runway-monochrome",
            "方向 B · 先锋时装展陈（Maison Margiela / Acne Studios / 032c）",
            "展厅骨白 + 纯黑 1px 建筑网格 + Margiela 式等宽编号索引 [01] + 单一国际克莱因钴高反差；非对称 35/65 杂志跨页",
            "适合前沿科技发布、创意策略、产品方案与高辨识度品牌提案——锋利克制、一眼区别于 SaaS 模板",
        ),
        (
            "haute-couture-magazine",
            "maison-oxblood",
            "方向 C · 暗调高定哑光画廊（Bottega Veneta / Saint Laurent / Dries Van Noten）",
            "烟熏胡桃黑哑光纸底（零蓝紫、零霓虹光斑）+ 骨瓷米衬线 + 氧化暗红与古铜双线秩序；丝滑翻页揭幕与无框数据展陈",
            "适合旗舰发布、高端消费/资本路演与电影级叙事——深沉戏剧感却彻底摒弃廉价赛博暗房味",
        ),
    )
    directions: List[Dict[str, Any]] = []
    for style_id, theme_id, label, visual_grammar, fit in curated:
        st = STYLE_ARCHETYPES[style_id]
        pal = design_systems.get_theme(theme_id)
        directions.append({
            "id": f"{style_id}:{theme_id}",
            "label": label,
            "style": style_id,
            "theme": theme_id,
            "polarity": pal["polarity"],
            "border_mode": st["border_mode"],
            "radius": st["radius"],
            "frameless": True,
            "inspiration": pal["inspiration"],
            "visual_grammar": visual_grammar,
            "best_for": fit,
            "colors": dict(pal["colors"]),
            "routes": list(st["route_cadence"]),
        })
    return {
        "schema": "ovo.visual-directions/1",
        "topic": topic,
        "anti_ai_bans": [
            "禁用大众 AI 二选一（暖白松针绿琥珀金编辑风 / 曜石黑霓虹青蓝紫暗房风）",
            "禁用圆角套娃卡片（圆角卡内嵌圆角卡）与满屏 999px 胶囊标签",
            "禁用暗场径向发光光斑、霓虹发光边框、毛玻璃与 AI 蓝紫渐变",
            "交互演示器必须采用无框建筑网格融入版面，禁止包在厚重 SaaS 仪表盘框内",
        ],
        "directions": directions,
    }


def direct_deck(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Run the full 3-stage Art Director pipeline: Content -> Style -> Palette -> Page Routes."""
    slides = [s for s in (spec.get("slides") or []) if isinstance(s, dict)]
    s1 = analyze_content_to_style(spec)
    s2 = select_palette_for_style(s1, requested_theme=str(spec.get("theme") or ""))
    s3 = plan_page_routes(s1, s2, slides)
    delivery_mode = infer_delivery_mode(spec)
    return {
        "delivery_mode": delivery_mode,
        "delivery_policy": DELIVERY_MODES[delivery_mode],
        "stage_1_style": s1,
        "stage_2_palette": s2,
        "stage_3_page_routes": s3,
    }
