"""Declarative Style Archetypes, Page Routes & Editorial Border-Mode Registry.

Single source of truth imported by ``art_director.py``, ``deck_studio.py``, and ``deck_routes.py``.
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

#: 6 distinct studio style archetypes (each dictates surface, border, typography & route cadence)
STYLE_ARCHETYPES: Dict[str, Dict[str, Any]] = {
    "quiet-luxury-editorial": {
        "name": "静奢机构编辑风 · Quiet Luxury Editorial",
        "surface_philosophy": "温润纸面＋同色系深色块切割（Color Band）＋极细 1px 规则线，摒弃套娃圆角卡片",
        "border_mode": "hairline",
        "radius": "4px",
        "preferred_palettes": (
            "gallery-monolith", "bordeaux-lv", "prussian-shinbashi", "celadon-laurel",
            "hermes-caramel", "cream-espresso", "rose-slate", "pine-amber", "executive-editorial",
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
            "editorial_asymmetry", "lookbook_bleed", "gallery_spread",
            "frameless_stage", "editorial_table_split", "full_bleed_diagram",
        ),
    },
    "architectural-monograph": {
        "name": "建筑静奢画册风 · Architectural Monograph",
        "surface_philosophy": "竖排书脊＋巨幅海报主标题＋40/60 错位瑞士广幅栏（禁四等分旧 PPT）＋满幅出血跨页＋极细 1px 裁切准星与无框交互演示器",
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
            "editorial_asymmetry", "lookbook_bleed", "gallery_spread",
            "frameless_stage", "editorial_table_split", "full_bleed_diagram",
        ),
    },
    "avant-garde-exhibition": {
        "name": "先锋时装展陈风 · Avant-Garde Exhibition",
        "surface_philosophy": "左缘竖排书脊＋Margiela 式等宽编号索引 [01]＋错位瑞士广幅栏＋35/65 满幅出血画册跨页＋1px 极黑裁切线，零圆角零渐变零光晕",
        "border_mode": "deconstructed-index",
        "radius": "0px",
        "frameless_widgets": True,
        "preferred_palettes": (
            "runway-monochrome", "post-natural", "klein-editorial", "maison-oxblood", "cartier-obsidian", "hermes-caramel",
        ),
        "default_palette": "runway-monochrome",
        "keywords": (
            "先锋", "时装", "runway", "avant-garde", "margiela", "acne", "loewe",
            "032c", "exhibition", "editorial spread", "解构", "先锋设计",
        ),
        "route_cadence": (
            "editorial_asymmetry", "lookbook_bleed", "gallery_spread",
            "frameless_stage", "editorial_table_split", "full_bleed_diagram",
        ),
    },
    "brutalist-luxury-poster": {
        "name": "粗野静奢海报风 · Brutalist Luxury Poster",
        "surface_philosophy": "76px 巨幅边缘海报字脊＋左缘竖排书脊＋十字定位准星＋微纸纹肌理＋错位广幅栏与印刷版权页收官，彻底跳出企业 PPT 骨架",
        "border_mode": "poster-spine",
        "radius": "0px",
        "frameless_widgets": True,
        "preferred_palettes": (
            "runway-monochrome", "maison-oxblood", "gallery-monolith", "cartier-obsidian",
            "post-natural", "klein-editorial", "acid-noir", "hermes-caramel",
        ),
        "default_palette": "runway-monochrome",
        "keywords": (
            "poster", "brutalist", "海报", "粗野", "先锋海报", "时尚画册",
            "时装周", "杂志版式", "editorial poster", "monolith", "awwwards",
        ),
        "route_cadence": (
            "editorial_asymmetry", "lookbook_bleed", "monolith_stat_hero",
            "swiss_bento_editorial", "editorial_timeline_spine", "gallery_spread",
        ),
    },
    "japanese-zen-editorial": {
        "name": "日系留白策展风 · Japanese Zen Editorial",
        "surface_philosophy": "原研哉 / Casa BRUTUS 式縦組竖排大字＋印章坐标＋「间」负空间留白＋极细 1px 策展规则线，东亚静谧美学与高辨识度封面",
        "border_mode": "zen-ma",
        "radius": "0px",
        "frameless_widgets": True,
        "preferred_palettes": (
            "celadon-laurel", "gallery-monolith", "titian-celadon",
            "cream-espresso", "mocha-lacquer", "butter-mountain",
        ),
        "default_palette": "celadon-laurel",
        "keywords": (
            "日式", "日系", "禅意", "留白", "茶", "酒店", "旅宿", "原研哉",
            "无印", "策展特辑", "纵排", "竖排", "zen", "japanese", "wabi", "muji", "brutus",
        ),
        "route_cadence": (
            "editorial_index_toc", "editorial_asymmetry", "lookbook_bleed",
            "monolith_stat_hero", "editorial_timeline_spine", "gallery_spread",
        ),
    },
    "cinematic-campaign-lookbook": {
        "name": "电影感大片画册风 · Cinematic Campaign Lookbook",
        "surface_philosophy": "Acne Studios / Polestar / Rimowa 式满幅出血视觉叠字海报＋哑光暗调电影遮罩＋1px 镜框标尺＋雕塑单数字宣言与满幅画册跨页",
        "border_mode": "bleed-frame",
        "radius": "0px",
        "frameless_widgets": True,
        "preferred_palettes": (
            "cartier-obsidian", "maison-oxblood", "crimson-fog",
            "neo-opulence", "emerald-coral", "rose-slate", "hermes-caramel",
        ),
        "default_palette": "cartier-obsidian",
        "keywords": (
            "大片", "品牌大片", "时尚大片", "视觉发布", "campaign", "flagship",
            "新品大片", "polestar", "rimowa", "aesop", "editorial film", "brand film",
        ),
        "route_cadence": (
            "monolith_stat_hero", "lookbook_bleed", "swiss_bento_editorial",
            "editorial_timeline_spine", "editorial_asymmetry", "gallery_spread",
        ),
    },
    "swiss-modular-press": {
        "name": "瑞士模块化出版风 · Swiss Modular Press",
        "surface_philosophy": "Pentagram / FT Weekend / Vignelli 式 0px 互锁建筑网格 Bento＋独立杂志目录页＋雕塑单数字大看板＋MoMA 展墙时间轴",
        "border_mode": "modular-grid",
        "radius": "0px",
        "frameless_widgets": True,
        "preferred_palettes": (
            "prussian-shinbashi", "runway-monochrome", "post-natural",
            "veronese-ink", "bordeaux-lv", "butter-cobalt", "klein-editorial",
        ),
        "default_palette": "prussian-shinbashi",
        "keywords": (
            "数据新闻", "模块化", "瑞士出版", "目录", "展墙", "modular",
            "pentagram", "vignelli", "stripe press", "ft weekend", "monocle", "editorial data",
        ),
        "route_cadence": (
            "editorial_index_toc", "swiss_bento_editorial", "monolith_stat_hero",
            "editorial_timeline_spine", "lookbook_bleed", "editorial_asymmetry",
        ),
    },
    "swiss-precision-tech": {
        "name": "瑞士网格与开发者工程风 · Swiss Precision Tech",
        "surface_philosophy": "严格瑞士细格网＋极锐圆角＋等宽索引编号＋无装饰结构表，信息密度极高且零冗余",
        "border_mode": "swiss-rule",
        "radius": "2px",
        "preferred_palettes": (
            "butter-cobalt", "post-natural", "cloud-teal", "klein-editorial", "veronese-ink", "research-intelligence",
        ),
        "default_palette": "butter-cobalt",
        "keywords": (
            "研报", "白皮书", "智库", "sdk", "api", "protocol", "saas", "developer",
            "benchmark", "research", "survey", "评测", "研究", "技术白皮书", "碳中和", "学术", "论文", "esg",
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
            "matcha-coral", "titian-celadon", "cream-espresso", "mist-violet", "dusk-peach",
            "butter-mountain", "mocha-lacquer", "terracotta-atelier", "post-natural",
        ),
        "default_palette": "matcha-coral",
        "keywords": (
            "教育", "人文", "出版", "书籍", "课程", "艺术", "建筑", "美学",
            "文旅", "餐饮", "生活", "创作者", "小红书", "lifestyle", "editorial",
            "油画", "博物馆", "书店", "咖啡", "音乐", "文创", "设计系统",
        ),
        "route_cadence": (
            "color_band_thesis", "editorial_columns", "big_stat_canvas",
            "full_bleed_diagram", "frameless_stage", "editorial_table_split",
        ),
    },
}

#: All 21 per-page architectural design routes
PAGE_ROUTES: Tuple[str, ...] = (
    "split_band_cover",
    "poster_manifesto_cover",
    "zen_vertical_cover",
    "cinematic_photo_overlay",
    "editorial_index_toc",
    "monolith_stat_hero",
    "swiss_bento_editorial",
    "editorial_timeline_spine",
    "frameless_stage",
    "color_band_thesis",
    "big_stat_canvas",
    "editorial_table_split",
    "full_bleed_diagram",
    "editorial_columns",
    "keynote_motion",
    "gallery_spread",
    "exhibition_grid",
    "editorial_asymmetry",
    "lookbook_bleed",
    "manifesto_closer",
    "colophon_poster",
)

#: Fashion / Architectural / Avant-Garde / Zen / Campaign / Modular Press styles
EDITORIAL_EXHIBITION_STYLES: Tuple[str, ...] = (
    "architectural-monograph",
    "avant-garde-exhibition",
    "haute-couture-magazine",
    "brutalist-luxury-poster",
    "japanese-zen-editorial",
    "cinematic-campaign-lookbook",
    "swiss-modular-press",
)

#: Single-source-of-truth 0px architectural/editorial border modes (consumed by deck_studio & deck_routes)
EDITORIAL_BORDER_MODES: Tuple[str, ...] = tuple(
    dict.fromkeys(
        str(STYLE_ARCHETYPES[sid]["border_mode"])
        for sid in EDITORIAL_EXHIBITION_STYLES
        if sid in STYLE_ARCHETYPES and STYLE_ARCHETYPES[sid].get("border_mode")
    )
)
