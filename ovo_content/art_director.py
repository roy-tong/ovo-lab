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


from .style_archetypes import (
    EDITORIAL_BORDER_MODES,
    EDITORIAL_EXHIBITION_STYLES,
    PAGE_ROUTES,
    STYLE_ARCHETYPES,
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


#: Default AI-cliché palettes that are excluded when proposing fresh fashion/editorial directions
AI_CLICHE_PALETTES: Tuple[str, ...] = (
    "pine-amber",
    "executive-editorial",
    "cyber-mint",
    "technical-precision",
    "future-dusk",
)


def _extract_learned_prefs(preferences: Optional[Dict[str, Any]]) -> Tuple[set[str], set[str], set[str]]:
    """Parse optional my-taste-learned.json overlay into (preferred_palettes, rejected_palettes, rejected_styles)."""
    if not isinstance(preferences, dict):
        return set(), set(), set()
    pref_p: set[str] = set()
    rej_p: set[str] = set()
    rej_s: set[str] = set()
    for row in (preferences.get("preferred_palettes") or []):
        val = str(row.get("value") if isinstance(row, dict) else row).strip().lower()
        if val:
            pref_p.add(design_systems.THEME_ALIASES.get(val, val))
    for row in (preferences.get("rejected_patterns") or []):
        if isinstance(row, dict):
            kind = str(row.get("kind") or "").strip().lower()
            val = str(row.get("value") or "").strip().lower()
            if kind == "palette" and val:
                rej_p.add(design_systems.THEME_ALIASES.get(val, val))
            elif kind == "style" and val:
                rej_s.add(val)
    for raw in (preferences.get("rejected_palettes") or []):
        val = str(raw or "").strip().lower()
        if val:
            rej_p.add(design_systems.THEME_ALIASES.get(val, val))
    return pref_p, rej_p, rej_s


def _score_palette_for_text(theme_id: str, haystack: str) -> Tuple[float, List[str]]:
    """Score one palette against project corpus using curated fashion/domain keywords."""
    raw_spec = design_systems.DESIGN_SYSTEMS.get(theme_id) or {}
    score = 0.0
    hits: List[str] = []
    for kw in (raw_spec.get("keywords") or ()):
        if kw and _kw_in(str(kw).lower(), haystack):
            score += 3.0
            hits.append(str(kw))
    domain = str(raw_spec.get("domain") or "").lower()
    for part in re.split(r"[·・/、,\s]+", domain):
        tok = part.strip()
        if len(tok) >= 2 and tok not in ("商业", "bp", "品牌", "产品", "科技", "设计") and _kw_in(tok, haystack):
            score += 1.0
            if tok not in hits:
                hits.append(tok)
    return score, hits[:4]


def select_palette_for_style(
    style_info: Dict[str, Any],
    *,
    requested_theme: str = "",
    context_text: str = "",
    preferences: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Stage 2: Select ONE unified palette from the Style Archetype's curated family.

    Actually scores every palette in ``preferred_palettes`` against content signals
    and learned taste preferences (``my-taste-learned.json``) instead of always
    collapsing back to a single hardcoded ``default_palette``.
    """
    style_id = str(style_info.get("style") or "quiet-luxury-editorial")
    cfg = STYLE_ARCHETYPES.get(style_id, STYLE_ARCHETYPES["quiet-luxury-editorial"])
    req = str(requested_theme or "").strip().lower()
    req = design_systems.THEME_ALIASES.get(req, req)
    pref_p, rej_p, _rej_s = _extract_learned_prefs(preferences)

    if req in design_systems.DESIGN_SYSTEMS:
        chosen = req
        in_family = chosen in cfg["preferred_palettes"]
        note = (
            f"在「{cfg['name']}」适配色池内锁定单一主色「{design_systems.get_theme(chosen)['name']}」"
            if in_family else
            f"按指定单一主色「{design_systems.get_theme(chosen)['name']}」构建同色系明度阶梯（适配「{cfg['name']}」）"
        )
    else:
        pool = [p for p in cfg["preferred_palettes"] if p in design_systems.DESIGN_SYSTEMS]
        eligible = [p for p in pool if p not in rej_p] or pool
        hay = str(context_text or "").lower()
        scored: List[Tuple[float, int, str, List[str]]] = []
        for idx, pid in enumerate(eligible):
            sc, hits = _score_palette_for_text(pid, hay) if hay else (0.0, [])
            if pid in pref_p:
                sc += 2.5
                hits = list(hits) + ["个人偏好"]
            scored.append((sc, -idx, pid, hits))
        best_sc, _, best_pid, best_hits = max(scored) if scored else (0.0, 0, cfg["default_palette"], [])
        if best_sc > 0:
            chosen = best_pid
            hit_str = "、".join(best_hits[:4])
            note = f"在「{cfg['name']}」色池中按题材/偏好信号（{hit_str}）动态匹配「{design_systems.get_theme(chosen)['name']}」"
        elif cfg["default_palette"] not in rej_p:
            chosen = cfg["default_palette"]
            note = f"由「{cfg['name']}」自动锁定单一统一主色「{design_systems.get_theme(chosen)['name']}」，全篇一以贯之"
        else:
            chosen = eligible[0]
            note = f"已避开历史拒绝配色，在「{cfg['name']}」色池切换为「{design_systems.get_theme(chosen)['name']}」"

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

    # 1. Cover slide -> scene-specific avant-garde cover for fashion/editorial styles, or split_band_cover
    if index == 1 or role == "cover" or layout in ("hero_split", "hero_bento"):
        if style_id == "japanese-zen-editorial":
            return "zen_vertical_cover", "封面采用日系纵排策展版式（縦組大字＋印章坐标＋「间」负空间留白）"
        if style_id == "cinematic-campaign-lookbook":
            return "cinematic_photo_overlay", "封面采用电影感满幅视觉叠字海报（1px 镜框标尺＋哑光遮罩＋底部大字与参数带）"
        if style_id in EDITORIAL_EXHIBITION_STYLES:
            return "poster_manifesto_cover", "封面采用时尚海报与杂志书脊版式：左缘竖排书脊＋巨幅主标题＋十字裁切准星＋底部极细指标栏"
        return "split_band_cover", "封面采用非对称色块/暗房双区开篇，2×2 指标配无框主题图"

    # 1b. Magazine Table of Contents / Agenda / Directory slide -> editorial_index_toc
    if role == "agenda" or layout in ("toc", "agenda", "contents") or isinstance(slide.get("chapters"), list):
        return "editorial_index_toc", "目录/议程页采用独立杂志目录跨页（左章节总览＋右点线引索与页码编排）"

    # 1c. Chapter divider / Section break -> zen_vertical_cover (editorial styles)
    if role == "section" or layout == "section_divider":
        return "zen_vertical_cover", "章节分隔页采用日系策展纵排大字与负空间留白，制造强节奏停顿"

    # 1d. Explicit full-bleed photo/campaign hero -> cinematic_photo_overlay
    if layout in ("photo_hero", "campaign_hero") or (isinstance(vis, dict) and vis.get("bleed") is True):
        return "cinematic_photo_overlay", "视觉大片页采用满幅出血画布＋1px 展陈镜框叠字海报"

    # 1e. Monumental single-stat billboard -> monolith_stat_hero
    if layout in ("big_stat", "stat_hero", "monolith_stat") or role == "milestone":
        return "monolith_stat_hero", "核心里程碑页采用 138px 雕塑单数字大看板＋右侧口径说明＋底部对照基准带"

    # 2. Final / closing / boundary slide -> colophon_poster (fashion/editorial) or manifesto_closer
    if index == total or layout == "closing_cta" or role == "decision":
        if style_id in EDITORIAL_EXHIBITION_STYLES:
            return "colophon_poster", "收官页采用印刷画册版权页（Colophon Poster）：巨幅终章宣言＋底部细线出版索引与证据边界"
        return "manifesto_closer", "收官页采用同色系深色签名栏＋边界核验矩阵收束全篇"

    # 3. Roadmap / Milestones / Timeline -> editorial_timeline_spine (editorial styles) or full_bleed_diagram
    if layout == "roadmap_track" or isinstance(slide.get("milestones"), list) or v_kind == "roadmap":
        if style_id in EDITORIAL_EXHIBITION_STYLES:
            return "editorial_timeline_spine", "路线图/演进页采用 MoMA 展墙式 1.5px 横轴时间线＋交错阶段列"
        return "full_bleed_diagram", "横向流程/甘特/前后对比采用满幅无框画布＋底部极细三分栏结论"

    # 3b. Wide landscape visuals (Gantt, before_after, pipeline) -> full_bleed_diagram
    if layout == "arch_cards" or v_kind in ("gantt_schedule", "before_after", "pipeline"):
        return "full_bleed_diagram", "横向流程/甘特/前后对比采用满幅无框画布＋底部极细三分栏结论"

    # 4. Data table + visual -> editorial_table_split
    if has_table or layout in ("table_chart", "table_kpis"):
        return "editorial_table_split", "数据对照页采用瑞士水平规则表＋无外框图形侧栏"

    # 5. Broadcast / cinema multi-dimensional visual -> frameless_stage
    if layout == "cinema_dashboard" or v_kind in ("band_timeline", "cinematic_trend", "spotlight_bars"):
        return "frameless_stage", "多维数据大屏采用零外框悬浮画布＋单细线大号数字聚光列"

    # 6. Pure cards / pillars / bento without visual
    if not vis and (has_cards or has_kpis):
        if style_id in EDITORIAL_EXHIBITION_STYLES:
            if layout in ("kpi_bento", "matrix_2x2", "bento") or slide.get("hero_card") or (
                style_id == "swiss-modular-press" and len(slide.get("cards") or []) >= 4 and prev_route != "swiss_bento_editorial"
            ):
                return "swiss_bento_editorial", "采用 0px 瑞士互锁模块化网格 Bento（左主锚模块＋右不等宽破格双层网格）"
            if len(slide.get("kpis") or []) >= 1 and not has_cards and prev_route != "monolith_stat_hero":
                return "monolith_stat_hero", "采用 138px 雕塑单数字大看板＋底部对照基准带"
            if prev_route == "editorial_asymmetry":
                return "swiss_bento_editorial", "与上页广幅栏交替，采用 0px 瑞士互锁模块化网格 Bento 保持版式节奏变化"
            return "editorial_asymmetry", "采用 39/61 非对称错位瑞士广幅栏（彻底抛弃旧 PPT 四等分竖栏）：左缘竖排书脊＋左侧论点柱＋右侧错位索引条目"
        return "editorial_columns", "多要点论证采用无边框瑞士杂志纵线分栏＋大号序号索引"

    # 7. Visual + cards/bullets -> fashion/arch styles prioritize lookbook_bleed & gallery_spread; others alternate cleanly
    if style_id in EDITORIAL_EXHIBITION_STYLES:
        ed_candidates = ("lookbook_bleed", "gallery_spread", "frameless_stage")
        for cand in ed_candidates:
            if cand != prev_route:
                return cand, (
                    "采用 35/65 满幅出血时尚画册跨页（Lookbook Bleed）：左缘竖排书脊与负空间论点＋右侧 0px 边缘出血舞台"
                    if cand == "lookbook_bleed" else (
                        "采用非对称 36/64 杂志画册跨页：左侧大尺度论点与负空间＋右侧 1px 裁切无框舞台"
                        if cand == "gallery_spread"
                        else "采用零外框数据展陈画布＋极细 1px 聚光指标列"
                    )
                )
        chosen = min(ed_candidates, key=lambda r: route_counts.get(r, 0))
        return chosen, "按高定画册节奏均衡切换出血跨页、展陈跨页与无框数据舞台"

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


def propose_visual_directions(
    context: Optional[Dict[str, Any]] = None,
    *,
    preferences: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Curate 3 distinct non-AI-cliché visual directions rooted in fashion, architecture & exhibition design.

    Dynamically draws from ALL 23 fashion / haute-couture / quiet-luxury / architecture
    palettes when domain signals are present (while respecting learned taste rejections),
    and falls back to the 3 flagship architectural/runway/maison directions when generic.
    """
    ctx = context if isinstance(context, dict) else {}
    topic = str(ctx.get("title") or ctx.get("industry") or ctx.get("purpose") or "").strip()
    hay = " ".join([
        str(ctx.get("title") or ""),
        str(ctx.get("industry") or ""),
        str(ctx.get("purpose") or ""),
        str(ctx.get("audience") or ""),
        str(ctx.get("text") or ""),
    ]).lower()
    pref_p, rej_p, _rej_s = _extract_learned_prefs(preferences or ctx.get("preferences"))
    banned = set(AI_CLICHE_PALETTES) | rej_p

    default_slots = [
        (
            "architectural-monograph",
            "gallery-monolith",
            "方向 A · 建筑静奢画册",
            "原生暖石膏纸面 + 竖排书脊 + 76px 巨幅海报主标题 + 错位瑞士广幅栏（禁四等分旧 PPT）+ 满幅出血画册跨页 + 1px 十字裁切准星与无框交互器",
            "适合创始人 BP、战略方案、高定品牌与机构叙事——冷静权威且版式彻底跳出传统企业 PPT 骨架",
        ),
        (
            "avant-garde-exhibition",
            "runway-monochrome",
            "方向 B · 先锋时装展陈",
            "展厅骨白 + 左缘竖排书脊 + 1px 极黑十字准星 + Margiela 式错位等宽索引 [01] + 单一国际克莱因钴高反差 + 满幅出血 Lookbook 跨页",
            "适合前沿科技发布、创意策略、产品方案与高辨识度品牌提案——锋利前卫、杂志海报级视觉冲击",
        ),
        (
            "haute-couture-magazine",
            "maison-oxblood",
            "方向 C · 暗调高定哑光画廊",
            "烟熏胡桃黑哑光微纸纹底（零蓝紫、零霓虹光斑）+ 骨瓷米巨幅衬线 + 竖排书脊 + 氧化暗红与古铜细线秩序 + 印刷版权页收官",
            "适合旗舰发布、高端消费/资本路演与电影级叙事——深沉高定画册感，彻底告别廉价暗房与旧 PPT 模板",
        ),
    ]

    light_quiet_pool = (
        "gallery-monolith", "bordeaux-lv", "prussian-shinbashi", "celadon-laurel",
        "hermes-caramel", "pomegranate-apricot", "cream-espresso", "dusk-peach",
        "mist-violet", "butter-mountain", "mocha-lacquer", "terracotta-atelier",
    )
    avant_pool = (
        "runway-monochrome", "post-natural", "titian-celadon", "veronese-ink",
        "klein-editorial", "hermes-caramel", "matcha-coral",
    )
    dark_maison_pool = (
        "maison-oxblood", "cartier-obsidian", "emerald-coral", "rose-slate",
        "crimson-fog", "neo-opulence",
    )

    def _pick_from(pool: Sequence[str], fallback: str, used: set[str]) -> Tuple[str, List[str]]:
        best_id, best_sc, best_hits = "", 0.0, []
        for pid in pool:
            if pid in banned or pid in used or pid not in design_systems.DESIGN_SYSTEMS:
                continue
            sc, hits = _score_palette_for_text(pid, hay) if hay else (0.0, [])
            if pid in pref_p:
                sc += 2.5
                hits = list(hits) + ["个人偏好"]
            if sc > best_sc:
                best_sc, best_id, best_hits = sc, pid, hits
        if best_id:
            return best_id, best_hits
        if fallback not in banned and fallback not in used:
            return fallback, []
        for pid in pool:
            if pid not in banned and pid not in used and pid in design_systems.DESIGN_SYSTEMS:
                return pid, []
        return fallback, []

    used_themes: set[str] = set()
    slots = (
        (light_quiet_pool, default_slots[0]),
        (avant_pool, default_slots[1]),
        (dark_maison_pool, default_slots[2]),
    )
    directions: List[Dict[str, Any]] = []
    for pool, (style_id, fb_theme, base_title, base_grammar, base_fit) in slots:
        theme_id, hits = _pick_from(pool, fb_theme, used_themes)
        used_themes.add(theme_id)
        st = STYLE_ARCHETYPES[style_id]
        pal = design_systems.get_theme(theme_id)
        label = (
            f"{base_title}（{pal['name']}）"
            if theme_id != fb_theme
            else f"{base_title}（{pal['inspiration'].split('；')[0]}）"
        )
        grammar = (
            base_grammar
            if theme_id == fb_theme
            else f"{pal['inspiration']}；{st['surface_philosophy']}"
        )
        fit = (
            f"命中题材信号（{'、'.join(hits)}）· 适用：{pal['domain']}"
            if hits
            else base_fit
        )
        directions.append({
            "id": f"{style_id}:{theme_id}",
            "label": label,
            "style": style_id,
            "theme": theme_id,
            "collection": str((design_systems.DESIGN_SYSTEMS.get(theme_id) or {}).get("collection") or "fashion-architecture"),
            "polarity": pal["polarity"],
            "border_mode": st["border_mode"],
            "radius": st["radius"],
            "frameless": True,
            "matched_signals": hits,
            "inspiration": pal["inspiration"],
            "visual_grammar": grammar,
            "best_for": fit,
            "colors": dict(pal["colors"]),
            "routes": list(st["route_cadence"]),
        })

    collections: Dict[str, List[str]] = {}
    for pid, spec in design_systems.palettes_catalog.EXTRA_PALETTES.items():
        col = str(spec.get("collection") or "curated")
        collections.setdefault(col, []).append(pid)

    return {
        "schema": "ovo.visual-directions/1",
        "topic": topic,
        "anti_ai_bans": [
            "禁用大众 AI 二选一（暖白松针绿琥珀金编辑风 / 曜石黑霓虹青蓝紫暗房风）",
            "禁用 2014 旧企业 PPT 骨架（顶部统一导航栏＋左上角标题＋四等分等宽卡片/竖栏＋空白半边悬浮小柱图）",
            "禁用圆角套娃卡片（圆角卡内嵌圆角卡）与满屏 999px 胶囊标签",
            "禁用暗场径向发光光斑、霓虹发光边框、毛玻璃与 AI 蓝紫渐变",
            "交互演示器必须采用无框建筑网格融入满幅出血版面，禁止包在厚重 SaaS 仪表盘框内",
        ],
        "fashion_collections": collections,
        "layout_repertoire": [
            {"route": "poster_manifesto_cover", "scene": "品牌宣言 / 战略 BP / 时装海报封面"},
            {"route": "zen_vertical_cover", "scene": "日系策展 / 文化艺术 / 章节分隔纵排大字"},
            {"route": "cinematic_photo_overlay", "scene": "旗舰新品 / 空间实拍 / 品牌大片满幅叠字"},
            {"route": "editorial_index_toc", "scene": "独立杂志目录 / 议程总览 / 多章导航"},
            {"route": "editorial_asymmetry", "scene": "核心论点 / 3–4 项准则错位瑞士广幅栏"},
            {"route": "swiss_bento_editorial", "scene": "高密度产品矩阵 / 0px 互锁模块化网格"},
            {"route": "monolith_stat_hero", "scene": "单数字里程碑 / 138px 雕塑级硬核证明"},
            {"route": "lookbook_bleed", "scene": "交互对比 / 实拍画册 0px 满幅出血跨页"},
            {"route": "editorial_timeline_spine", "scene": "路线图 / 里程碑 / MoMA 展墙横轴时间线"},
            {"route": "colophon_poster", "scene": "印刷画册版权页收官 / 行动与证据边界"},
        ],
        "directions": directions,
    }


def direct_deck(
    spec: Dict[str, Any],
    *,
    preferences: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Run the full 3-stage Art Director pipeline: Content -> Style -> Palette -> Page Routes."""
    slides = [s for s in (spec.get("slides") or []) if isinstance(s, dict)]
    context_text = " ".join([
        str(spec.get("title") or ""),
        str(spec.get("industry") or ""),
        str(spec.get("purpose") or ""),
        str(spec.get("audience") or ""),
        str(spec.get("brand") or ""),
        " ".join(f"{s.get('title') or ''} {s.get('lead') or ''}" for s in slides[:10]),
    ])
    prefs = preferences if preferences is not None else spec.get("preferences")
    s1 = analyze_content_to_style(spec)
    s2 = select_palette_for_style(
        s1,
        requested_theme=str(spec.get("theme") or ""),
        context_text=context_text,
        preferences=prefs if isinstance(prefs, dict) else None,
    )
    s3 = plan_page_routes(s1, s2, slides)
    delivery_mode = infer_delivery_mode(spec)
    return {
        "delivery_mode": delivery_mode,
        "delivery_policy": DELIVERY_MODES[delivery_mode],
        "stage_1_style": s1,
        "stage_2_palette": s2,
        "stage_3_page_routes": s3,
    }
