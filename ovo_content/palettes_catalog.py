"""Extended curated luxury, fashion editorial, architectural monograph & cinema palettes.

Adds 23 art-directed palettes (7 quiet-luxury low-saturation pairs, 6 haute-
couture heritage tri-color systems, 7 high-contrast dark PPT clash / WGSN
systems, and 3 anti-AI-slop fashion/architectural exhibition systems:
``gallery-monolith``, ``runway-monochrome``, ``maison-oxblood``) to bring
OVO / Folovo to 39 curated design systems spanning every presentation mood.
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

SANS = '"PingFang SC","Hiragino Sans GB","Noto Sans SC","Inter","Helvetica Neue",system-ui,sans-serif'
SERIF = '"Songti SC","Noto Serif SC","Source Han Serif SC","Georgia","Times New Roman",serif'
MONO = '"JetBrains Mono","SF Mono","Fira Code",ui-monospace,Menlo,Consolas,monospace'


def _light(
    name: str, collection: str, domain: str, inspiration: str, art_style: str, motif: str,
    *, bg: str, surface: str, surface_2: str, ink: str, muted: str,
    accent: str, accent_2: str, line: str, line_strong: str, glow: str,
    series: list[str], serif: bool = False, radius: str = "8px",
) -> Dict[str, Any]:
    return {
        "name": name, "collection": collection, "domain": domain, "inspiration": inspiration,
        "polarity": "light", "art_style": art_style, "motif": motif,
        "colors": {
            "bg": bg, "surface": surface, "surface_2": surface_2,
            "ink": ink, "muted": muted, "accent": accent, "accent_2": accent_2,
            "line": line, "line_strong": line_strong, "glow": glow,
        },
        "chart_series": series,
        "typography": {"display": SERIF if serif else SANS, "sans": SANS, "mono": MONO,
                       "tracking": "-0.01em" if serif else "-0.016em"},
        "radius": radius,
    }


def _dark(
    name: str, collection: str, domain: str, inspiration: str, art_style: str, motif: str,
    *, bg: str, surface: str, surface_2: str, ink: str, muted: str,
    accent: str, accent_2: str, line: str, line_strong: str, glow: str,
    series: list[str], serif: bool = False, radius: str = "8px",
) -> Dict[str, Any]:
    return {
        "name": name, "collection": collection, "domain": domain, "inspiration": inspiration,
        "polarity": "dark", "art_style": art_style, "motif": motif,
        "colors": {
            "bg": bg, "surface": surface, "surface_2": surface_2,
            "ink": ink, "muted": muted, "accent": accent, "accent_2": accent_2,
            "line": line, "line_strong": line_strong, "glow": glow,
        },
        "chart_series": series,
        "typography": {"display": SERIF if serif else SANS, "sans": SANS, "mono": MONO,
                       "tracking": "-0.012em" if serif else "-0.018em"},
        "radius": radius,
    }


#: 20 extended luxury, quiet-editorial & high-contrast cinema palettes.
EXTRA_PALETTES: Dict[str, Dict[str, Any]] = {
    # ── Collection A: 静奢低饱和色系（7 组） ──
    "celadon-laurel": _light(
        "青瓷月桂 · Celadon Laurel", "quiet-luxury", "健康医疗 · 空间美学 · 消费升级",
        "青瓷绿 #3FA796 × 月桂米 #E8D9B5；温润清雅与轻盈安心的低饱和质感",
        "东方静谧画册（Celadon Calm）", "optical-axis",
        bg="#F5F0E3", surface="#FCFBF7", surface_2="#E8D9B5", ink="#162A27", muted="#4E6662",
        accent="#2F8E7F", accent_2="#B58E4B", line="#D9CEB2", line_strong="#3FA796",
        glow="rgba(63,167,150,0.16)",
        series=["#3FA796", "#C49A52", "#2C6B62", "#7AA69E", "#D4B67B", "#4C5E61"], serif=True,
    ),
    "dusk-peach": _light(
        "暮山晚桃 · Dusk Peach", "quiet-luxury", "生活方式 · 社交消费 · 品牌企划",
        "暮山蓝 #4A5F8C × 晚桃粉 #E8B4A2；沉静深远与温柔甜润的平衡撞色",
        "柔和社论（Soft Editorial）", "editorial-frame",
        bg="#F7F3F0", surface="#FFFFFF", surface_2="#EFE3DD", ink="#1E273B", muted="#58637A",
        accent="#4A5F8C", accent_2="#D18873", line="#DDD3CE", line_strong="#4A5F8C",
        glow="rgba(74,95,140,0.14)",
        series=["#4A5F8C", "#E8B4A2", "#6E82AD", "#C47A67", "#95A4C4", "#5C6373"],
    ),
    "pomegranate-apricot": _light(
        "石榴奶杏 · Pomegranate Apricot", "quiet-luxury", "高端消费 · 时尚零售 · 品牌故事",
        "石榴红 #B5485D × 奶杏白 #F3E2D1；温暖浓郁而不失克制优雅",
        "暖调画册（Atelier Warmth）", "atelier-paper",
        bg="#F3E2D1", surface="#FBF5EE", surface_2="#E8D0B9", ink="#2B161A", muted="#6B4D52",
        accent="#B5485D", accent_2="#7D5A47", line="#DCC3AE", line_strong="#B5485D",
        glow="rgba(181,72,93,0.14)",
        series=["#B5485D", "#8C5E49", "#D47A8A", "#5E3A3E", "#C99A7A", "#6E6566"], serif=True,
    ),
    "pine-amber": _light(
        "松针琥珀 · Pine Amber", "quiet-luxury", "战略汇报 · 财富管理 · 高端制造 · 商业 BP",
        "松针绿 #365B4C × 琥珀金 #D9A441；自然沉静配微闪琥珀，顶级静奢高级感",
        "静奢机构风（Quiet Prestige）", "editorial-frame",
        bg="#F4F2EB", surface="#FCFBF7", surface_2="#E6E4DA", ink="#192922", muted="#4C5E56",
        accent="#365B4C", accent_2="#C48F2D", line="#D3D2C7", line_strong="#365B4C",
        glow="rgba(217,164,65,0.18)",
        series=["#365B4C", "#D9A441", "#587D6E", "#A67B28", "#2B4239", "#7C8A83"], serif=True, radius="6px",
    ),
    "mist-violet": _light(
        "雾霭燕麦 · Mist Violet", "quiet-luxury", "创意科技 · 设计系统 · 音乐文创",
        "雾霭紫 #8877C7 × 燕麦白 #F0E7DB；温柔神秘的高级滤镜质感",
        "梦幻画廊（Ethereal Gallery）", "optical-axis",
        bg="#F0E7DB", surface="#FAF7F2", surface_2="#E4D9CB", ink="#221D33", muted="#5D5570",
        accent="#6F5CB8", accent_2="#B5836B", line="#D8CCBE", line_strong="#8877C7",
        glow="rgba(136,119,199,0.16)",
        series=["#8877C7", "#B8846B", "#5B4A9E", "#A698DB", "#7D6F8A", "#4F5D75"],
    ),
    "rose-slate": _dark(
        "豆沙墨青 · Rose Slate", "quiet-luxury", "高管汇报 · 美学消费 · 文化品牌",
        "豆沙粉 #C88697 × 墨青灰 #31424D；深邃沉稳配细腻柔粉，低调高级",
        "暗调静奢（Velvet Slate）", "ambient-beam",
        bg="#1F2B33", surface="#293842", surface_2="#31424D", ink="#F5F2F0", muted="#B0BEC7",
        accent="#D998A9", accent_2="#E2C08D", line="#3F5361", line_strong="#C88697",
        glow="rgba(200,134,151,0.22)",
        series=["#C88697", "#E2C08D", "#7FA6B8", "#E5B4C0", "#8D9CA6", "#5E7B8C"], serif=True,
    ),
    "butter-mountain": _light(
        "酪黄远山 · Butter Mountain", "quiet-luxury", "新锐产品 · 教育内容 · 户外生活方式",
        "酪黄 #E7C86A × 远山青 #5D7E7A；明亮希望与沉静安稳的自然平衡",
        "明亮森系（Sunlit Mineral）", "atelier-paper",
        bg="#F7F5EC", surface="#FFFFFF", surface_2="#EBE7D5", ink="#1E2D2B", muted="#526764",
        accent="#4A6E6A", accent_2="#C49E2F", line="#DCD8C6", line_strong="#5D7E7A",
        glow="rgba(231,200,106,0.22)",
        series=["#5D7E7A", "#E7C86A", "#3B5956", "#C99A3B", "#85A39E", "#64748B"],
    ),
    # ── Collection B: 高定奢华三色系（6 组） ──
    "cartier-obsidian": _dark(
        "卡地亚曜石 · Cartier Obsidian", "haute-couture", "顶级发布 · 奢品提案 · 旗舰视觉",
        "卡地亚红 #A42423 × 曜石黑 #020100 × 奶霜白 #FFF2DF；戏剧张力与高定权威感",
        "高定暗场（Maison Noir）", "editorial-frame",
        bg="#0A0908", surface="#161413", surface_2="#221E1C", ink="#FFF2DF", muted="#C5B6A2",
        accent="#D63B3A", accent_2="#E8C77B", line="#332B27", line_strong="#A42423",
        glow="rgba(164,36,35,0.28)",
        series=["#D63B3A", "#E8C77B", "#FFF2DF", "#A42423", "#B58D63", "#7A6F68"], serif=True, radius="4px",
    ),
    "hermes-caramel": _light(
        "爱马仕焦糖 · Hermes Caramel", "haute-couture", "消费科技 · 品牌增长 · 奢华生活",
        "爱马仕橙 #FF8A00 × 焦糖棕 #6E3F1E × 乳白 #F3F3F3；明快工艺奢华感",
        "工艺画册（Craft Couture）", "swiss-rules",
        bg="#F3F3F3", surface="#FFFFFF", surface_2="#EAE4DC", ink="#26170D", muted="#6E523D",
        accent="#E87A00", accent_2="#6E3F1E", line="#DDD5CC", line_strong="#6E3F1E",
        glow="rgba(255,138,0,0.16)",
        series=["#FF8A00", "#6E3F1E", "#1F2937", "#D99B52", "#9A5B2C", "#6B7280"], radius="4px",
    ),
    "prussian-shinbashi": _light(
        "普鲁士新桥 · Prussian Shinbashi", "haute-couture", "金融科技 · 全球战略 · 专业智库",
        "普鲁士蓝 #003153 × 新桥色 #59B9C6 × 象牙白 #FFFBF0；古典皇家蓝配清澈青瓷",
        "海派典雅（Prussian Ivory）", "editorial-frame",
        bg="#FFFBF0", surface="#FFFFFF", surface_2="#EDF1F2", ink="#00243D", muted="#466073",
        accent="#003153", accent_2="#359AA8", line="#D2DCE0", line_strong="#003153",
        glow="rgba(89,185,198,0.18)",
        series=["#003153", "#59B9C6", "#2563EB", "#B8863B", "#3B6B8C", "#64748B"], serif=True, radius="6px",
    ),
    "titian-celadon": _light(
        "提香鸭卵青 · Titian Celadon", "haute-couture", "文化艺术 · 建筑设计 · 品牌叙事",
        "提香红 #B05B24 × 豆沙 #461D1B × 鸭卵青 #E4EEE6；文艺复兴油画级色彩张力",
        "油画策展（Gallery Titian）", "atelier-paper",
        bg="#E4EEE6", surface="#F7FAF7", surface_2="#D5E3D8", ink="#2E1615", muted="#5C4442",
        accent="#B05B24", accent_2="#461D1B", line="#C3D4C7", line_strong="#B05B24",
        glow="rgba(176,91,36,0.14)",
        series=["#B05B24", "#461D1B", "#3A6B5C", "#D48B4B", "#7A453B", "#5B7568"], serif=True,
    ),
    "veronese-ink": _light(
        "委罗内塞玄青 · Veronese Ink", "haute-couture", "新能源 · 碳中和 · 工业与学术报告",
        "保罗委罗内塞绿 #1B5523 × 玄青 #3B3C50 × 苣食白 #E2E1E6；古典深绿配玄青冷静感",
        "古典理性（Botanical Slate）", "swiss-rules",
        bg="#ECEBF0", surface="#FAF9FC", surface_2="#E2E1E6", ink="#222330", muted="#525468",
        accent="#1B5523", accent_2="#3B3C50", line="#CFCED6", line_strong="#1B5523",
        glow="rgba(27,85,35,0.14)",
        series=["#1B5523", "#3B3C50", "#4A8B52", "#7C7E99", "#B8863B", "#64748B"], radius="4px",
    ),
    "bordeaux-lv": _light(
        "波尔多复古 · Bordeaux Heritage", "haute-couture", "奢侈品 · 基金募资 · 家族办公室",
        "波尔多红 #4A010A × 路易威登棕 #592F23 × 米汤娇 #FCF5E2；沉厚老钱经典配色",
        "老钱画册（Old Money Heritage）", "editorial-frame",
        bg="#FCF5E2", surface="#FFFDF7", surface_2="#F2E6CC", ink="#2B0B0E", muted="#6B473D",
        accent="#6E0D1B", accent_2="#592F23", line="#E3D4B5", line_strong="#4A010A",
        glow="rgba(74,1,10,0.12)",
        series=["#6E0D1B", "#592F23", "#B88A44", "#993440", "#7D5645", "#5C5852"], serif=True, radius="4px",
    ),
    # ── Collection C: 高反差电影感暗场 PPT 撞色系（7 组） ──
    "midnight-champagne": _dark(
        "午夜香槟金 · Midnight Champagne", "cinema-clash", "年报 · 述职 · 商业提案 · 汽车与硬科技数据",
        "午夜蓝 #182A46 × 香槟金 #E8C77B × 莓红参考线；深蓝暗底配金属香槟金，电影级数据叙事",
        "电影级暗场数据（Cinema Broadcast）", "ambient-beam",
        bg="#0D1526", surface="#14223B", surface_2="#1C2E4F", ink="#F5F7FA", muted="#9EB0CC",
        accent="#E8C77B", accent_2="#C84B7A", line="#283C61", line_strong="#E8C77B",
        glow="rgba(232,199,123,0.18)",
        series=["#E8C77B", "#C84B7A", "#60A5FA", "#34D399", "#F59E0B", "#94A3B8"], radius="6px",
    ),
    "emerald-coral": _dark(
        "墨绿珊瑚 · Emerald Coral", "cinema-clash", "品牌企划 · 活动发布 · 女性向与消费品牌",
        "深墨绿 #163A36 × 珊瑚粉 #F28C8F；复古丝绒绿底配明艳珊瑚粉高反差撞色",
        "丝绒撞色（Velvet Clash）", "ambient-beam",
        bg="#112D2A", surface="#163A36", surface_2="#1F4C47", ink="#F7F5F2", muted="#A5C2BE",
        accent="#F28C8F", accent_2="#E8C77B", line="#2A5E58", line_strong="#F28C8F",
        glow="rgba(242,140,143,0.20)",
        series=["#F28C8F", "#E8C77B", "#5EEAD4", "#FCA5A5", "#93C5FD", "#94A3B8"], radius="8px",
    ),
    "crimson-fog": _dark(
        "石榴雾灰 · Crimson Fog", "cinema-clash", "营销方案 · 发布会 · 创意策略",
        "石榴红 #8F2D3A × 雾灰 #E8E4DF；深酒红剧场底配高级雾灰卡片与冷金高光",
        "剧场撞色（Crimson Stage）", "editorial-frame",
        bg="#260D12", surface="#38141B", surface_2="#4D1C26", ink="#F5F2EE", muted="#D6C7C4",
        accent="#F0A3AE", accent_2="#E8E4DF", line="#632934", line_strong="#E8E4DF",
        glow="rgba(240,163,174,0.20)",
        series=["#F0A3AE", "#E8E4DF", "#E8C77B", "#FB7185", "#93C5FD", "#CBD5E1"], radius="6px",
    ),
    "seasalt-abyss": _dark(
        "海盐深墨 · Seasalt Abyss", "cinema-clash", "科技产品 · 数据汇报 · SaaS 架构",
        "海盐蓝 #77B7C5 × 深墨蓝 #1B2A33；冷静克制的海盐青在深墨蓝底上极清晰",
        "精密数据暗场（Oceanic Telemetry）", "tech-spec",
        bg="#121E26", surface="#1B2A33", surface_2="#243742", ink="#F0F6F8", muted="#9BB5C0",
        accent="#77B7C5", accent_2="#F0B86E", line="#2E4552", line_strong="#77B7C5",
        glow="rgba(119,183,197,0.20)",
        series=["#77B7C5", "#F0B86E", "#60A5FA", "#34D399", "#F472B6", "#94A3B8"], radius="6px",
    ),
    "cream-espresso": _light(
        "奶油咖啡 · Cream Espresso", "cinema-clash", "教育人文 · 出版内容 · 生活方式",
        "奶油白 #F8E8C8 × 咖啡棕 #4A2C24；温润书页感配浓缩咖啡深棕高对比排版",
        "人文书卷（Editorial Espresso）", "atelier-paper",
        bg="#F8E8C8", surface="#FFF9ED", surface_2="#EDD8B2", ink="#2E1A15", muted="#6E4E45",
        accent="#4A2C24", accent_2="#B86B2B", line="#DEC59C", line_strong="#4A2C24",
        glow="rgba(74,44,36,0.12)",
        series=["#4A2C24", "#B86B2B", "#365B4C", "#8C4A3A", "#C99A4E", "#6E6560"], serif=True, radius="6px",
    ),
    "neo-opulence": _dark(
        "新奢暮光 · Neo Opulence", "cinema-clash", "WGSN 2026 · 奢品电商 · Awwwards 作品集",
        "WGSN Future Dusk #302340 × Cherry Lacquer #8C1D35 × 液态金 #D4AF37",
        "新奢暗场（Neo Opulence）", "ambient-beam",
        bg="#191224", surface="#241A33", surface_2="#302340", ink="#F5F4F0", muted="#B5ACC7",
        accent="#D4AF37", accent_2="#D94A6B", line="#403157", line_strong="#D4AF37",
        glow="rgba(212,175,55,0.20)",
        series=["#D4AF37", "#D94A6B", "#A78BFA", "#38BDF8", "#34D399", "#94A3B8"], serif=True, radius="6px",
    ),
    "post-natural": _light(
        "变革青洋红 · Post-Natural Tech", "cinema-clash", "WGSN 2026 · 科技奢品 · 先锋设计机构",
        "WGSN Transformative Teal #0F4C5C × Electric Fuchsia #C83363 × 矿物白",
        "未来自然主义（Post-Natural）", "swiss-rules",
        bg="#F3F6F6", surface="#FFFFFF", surface_2="#E2E9E9", ink="#1A2628", muted="#4E6166",
        accent="#0F4C5C", accent_2="#C83363", line="#CBD7D9", line_strong="#0F4C5C",
        glow="rgba(200,51,99,0.14)",
        series=["#0F4C5C", "#C83363", "#2A8C96", "#E06D91", "#D99B26", "#5A6B70"], radius="4px",
    ),
    # ── Collection D: 时尚建筑与先锋展陈色系（3 组，彻底跳出大众 AI 味，0px 锐角） ──
    "gallery-monolith": _light(
        "石膏画廊 · Gallery Monolith", "fashion-architecture", "高定商业 BP · 创始人战略 · 建筑与策展画册",
        "The Row × Céline × 安藤忠雄 × Kinfolk；原生暖石膏纸面、炭墨字脊与单一美术馆朱砂印记",
        "建筑静奢画册（Architectural Monograph）", "crop-marks",
        bg="#F2EFEA", surface="#FAF8F4", surface_2="#E7E2D9", ink="#121211", muted="#524E49",
        accent="#A3261A", accent_2="#7A5C3E", line="#D4CEC4", line_strong="#121211",
        glow="rgba(163,38,26,0.06)",
        series=["#121211", "#A3261A", "#7A5C3E", "#3D5459", "#66615B", "#B58D63"], serif=True, radius="0px",
    ),
    "runway-monochrome": _light(
        "先锋展陈 · Runway Monochrome", "fashion-architecture", "先锋科技发布 · 创意策略 · 品牌重塑与时装展陈",
        "Maison Margiela × Acne Studios × 032c；展厅骨白、极黑裁切线与单一国际克莱因钴高反差",
        "先锋时装展陈（Avant-Garde Lookbook）", "crop-marks",
        bg="#F7F6F3", surface="#FFFFFF", surface_2="#ECEAE4", ink="#0B0B0B", muted="#4D4D49",
        accent="#0A34B5", accent_2="#B5243A", line="#CECDC7", line_strong="#0B0B0B",
        glow="rgba(10,52,181,0.06)",
        series=["#0B0B0B", "#0A34B5", "#B5243A", "#4A5A54", "#6A6A66", "#2E4058"], serif=False, radius="0px",
    ),
    "maison-oxblood": _dark(
        "高定烟熏漆 · Maison Oxblood", "fashion-architecture", "旗舰发布 · 高端消费与资本 · 哑光暗场画廊",
        "Bottega Veneta × Saint Laurent × Dries Van Noten；烟熏胡桃黑哑光纸底配氧化暗红与古铜，零霓虹光斑",
        "高定哑光画廊（Maison Matte Atelier）", "editorial-frame",
        bg="#13100F", surface="#1C1816", surface_2="#26201D", ink="#F3EDE3", muted="#B7ADA0",
        accent="#D66872", accent_2="#C9A472", line="#362E2A", line_strong="#D66872",
        glow="rgba(214,104,114,0.04)",
        series=["#D66872", "#C9A472", "#F3EDE3", "#7FA39A", "#968C7F", "#B86B43"], serif=True, radius="0px",
    ),
}

EXTRA_PAIRINGS: Dict[str, Tuple[str, str]] = {
    "celadon-laurel": ("emerald-coral", "celadon-laurel"),
    "dusk-peach": ("midnight-champagne", "dusk-peach"),
    "pomegranate-apricot": ("crimson-fog", "pomegranate-apricot"),
    "pine-amber": ("emerald-coral", "pine-amber"),
    "mist-violet": ("neo-opulence", "mist-violet"),
    "rose-slate": ("rose-slate", "pomegranate-apricot"),
    "butter-mountain": ("seasalt-abyss", "butter-mountain"),
    "cartier-obsidian": ("cartier-obsidian", "bordeaux-lv"),
    "hermes-caramel": ("cartier-obsidian", "hermes-caramel"),
    "prussian-shinbashi": ("midnight-champagne", "prussian-shinbashi"),
    "titian-celadon": ("cartier-obsidian", "titian-celadon"),
    "veronese-ink": ("emerald-coral", "veronese-ink"),
    "bordeaux-lv": ("cartier-obsidian", "bordeaux-lv"),
    "midnight-champagne": ("midnight-champagne", "prussian-shinbashi"),
    "emerald-coral": ("emerald-coral", "celadon-laurel"),
    "crimson-fog": ("crimson-fog", "pomegranate-apricot"),
    "seasalt-abyss": ("seasalt-abyss", "post-natural"),
    "cream-espresso": ("cartier-obsidian", "cream-espresso"),
    "neo-opulence": ("neo-opulence", "mist-violet"),
    "post-natural": ("seasalt-abyss", "post-natural"),
    "gallery-monolith": ("maison-oxblood", "gallery-monolith"),
    "runway-monochrome": ("maison-oxblood", "runway-monochrome"),
    "maison-oxblood": ("maison-oxblood", "gallery-monolith"),
}

EXTRA_ALIASES: Dict[str, str] = {
    "celadon": "celadon-laurel",
    "pine": "pine-amber",
    "amber": "pine-amber",
    "cartier": "cartier-obsidian",
    "hermes": "hermes-caramel",
    "prussian": "prussian-shinbashi",
    "titian": "titian-celadon",
    "veronese": "veronese-ink",
    "bordeaux": "bordeaux-lv",
    "midnight": "midnight-champagne",
    "champagne": "midnight-champagne",
    "cinema": "midnight-champagne",
    "emerald": "emerald-coral",
    "crimson": "crimson-fog",
    "seasalt": "seasalt-abyss",
    "espresso": "cream-espresso",
    "opulence": "neo-opulence",
    "fuchsia": "post-natural",
    "monolith": "gallery-monolith",
    "gallery": "gallery-monolith",
    "runway": "runway-monochrome",
    "monochrome": "runway-monochrome",
    "maison": "maison-oxblood",
    "oxblood": "maison-oxblood",
}
