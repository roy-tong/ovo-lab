"""Curated cross-domain aesthetic & design systems for OVO HTML and Deck output.

Moves beyond a single default palette to twelve art-directed systems spanning
2024–2026 fashion/luxury (Pantone Cloud Dancer & Mocha Mousse, WGSN
Transformative Teal, Cherry Lacquer & Future Dusk), industrial hardware
(Teenage Engineering / Leica Tech Spec), Swiss International graphic design,
editorial publishing, and cinema-grade keynotes.

Each theme declares:
- WCAG-checked color tokens (bg, surface, surface_2, ink, muted, accent,
  accent_2, line, line_strong, glow) + 6-color harmonized ``chart_series``;
- Typography pairing (display, sans, mono, display tracking);
- Graphic motif grammar (``swiss-rules``, ``tech-spec``, ``editorial-frame``,
  ``ambient-beam``, ``atelier-paper``, ``optical-axis``);
- Shared layout CSS (``.ov-*``) for 16:9 decks and responsive HTML reports.
"""
from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional

SANS_STACK = '"PingFang SC","Hiragino Sans GB","Noto Sans SC","Inter","Helvetica Neue",system-ui,sans-serif'
SERIF_STACK = '"Songti SC","Noto Serif SC","Source Han Serif SC","Georgia","Times New Roman",serif'
MONO_STACK = '"JetBrains Mono","SF Mono","Fira Code",ui-monospace,Menlo,Consolas,monospace'

DESIGN_SYSTEMS: Dict[str, Dict[str, Any]] = {
    "cloud-teal": {
        "name": "云舞青瓷 · Cloud Teal",
        "domain": "2026 年度趋势 · AI × 人文科技",
        "inspiration": "Pantone 2026 Cloud Dancer × WGSN Transformative Teal；极简静谧与科技再生感",
        "polarity": "light",
        "art_style": "有机极简主义（Bio-Minimalism）",
        "motif": "optical-axis",
        "colors": {
            "bg": "#F0EEE9",
            "surface": "#FAF9F5",
            "surface_2": "#E5E2D9",
            "ink": "#152326",
            "muted": "#4C5E61",
            "accent": "#1F5F63",
            "accent_2": "#B86B43",
            "line": "#D3D6D0",
            "line_strong": "#1F5F63",
            "glow": "rgba(31, 95, 99, 0.14)",
        },
        "chart_series": ["#1F5F63", "#B86B43", "#3B8686", "#6B7C82", "#D49B6A", "#234047"],
        "typography": {"display": SANS_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.015em"},
        "radius": "6px",
    },
    "mocha-lacquer": {
        "name": "摩卡漆红 · Mocha Lacquer",
        "domain": "时尚奢华 · 消费品牌 · 社论画册",
        "inspiration": "Pantone 2025 Mocha Mousse × WGSN Cherry Lacquer；静奢质感与深红戏剧张力",
        "polarity": "light",
        "art_style": "静奢社论画册（Quiet Luxury Editorial）",
        "motif": "editorial-frame",
        "colors": {
            "bg": "#F6F1EA",
            "surface": "#FFFDF9",
            "surface_2": "#EAE0D3",
            "ink": "#231815",
            "muted": "#665249",
            "accent": "#6E182A",
            "accent_2": "#A47864",
            "line": "#DDD1C3",
            "line_strong": "#6E182A",
            "glow": "rgba(110, 24, 42, 0.10)",
        },
        "chart_series": ["#6E182A", "#A47864", "#3E2A25", "#C79A7E", "#8B4650", "#5C534E"],
        "typography": {"display": SERIF_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.008em"},
        "radius": "4px",
    },
    "obsidian-signal": {
        "name": "曜石信号橙 · Obsidian Signal",
        "domain": "精密硬件 · 机器人 · 工业设计",
        "inspiration": "Teenage Engineering × Leica 工程美学；碳纤维黑底与国际信号橙功能标尺",
        "polarity": "dark",
        "art_style": "工程说明书风格（Industrial Tech-Spec）",
        "motif": "tech-spec",
        "colors": {
            "bg": "#0C0D0F",
            "surface": "#15171B",
            "surface_2": "#1E2128",
            "ink": "#F2F2EF",
            "muted": "#9CA3AF",
            "accent": "#FF4D1A",
            "accent_2": "#5EEAD4",
            "line": "#2A2E37",
            "line_strong": "#FF4D1A",
            "glow": "rgba(255, 77, 26, 0.20)",
        },
        "chart_series": ["#FF4D1A", "#5EEAD4", "#E5E7EB", "#F59E0B", "#60A5FA", "#9CA3AF"],
        "typography": {"display": SANS_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.02em"},
        "radius": "3px",
    },
    "future-dusk": {
        "name": "未来暮紫 · Future Dusk",
        "domain": "前沿 AI · 开发者工具 · 大模型",
        "inspiration": "WGSN 2025 Future Dusk × Linear 精密暗场；暮夜紫蓝与冰青微光",
        "polarity": "dark",
        "art_style": "精密深色界面（Ambient Precision）",
        "motif": "ambient-beam",
        "colors": {
            "bg": "#0E101C",
            "surface": "#16192C",
            "surface_2": "#20243E",
            "ink": "#EEF0FA",
            "muted": "#9BA3C2",
            "accent": "#8A7CFF",
            "accent_2": "#38BDF8",
            "line": "#282D4A",
            "line_strong": "#8A7CFF",
            "glow": "rgba(138, 124, 255, 0.24)",
        },
        "chart_series": ["#8A7CFF", "#38BDF8", "#34D399", "#F472B6", "#FBBF24", "#94A3B8"],
        "typography": {"display": SANS_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.018em"},
        "radius": "10px",
    },
    "terracotta-atelier": {
        "name": "赤陶画室 · Terracotta Atelier",
        "domain": "思想评论 · 人文科技 · 建筑空间",
        "inspiration": "Anthropic × Kinfolk 暖纸陶土；温和赤陶橙与亚麻纸肌理",
        "polarity": "light",
        "art_style": "人文思想画册（Warm Essayistic）",
        "motif": "atelier-paper",
        "colors": {
            "bg": "#F5EFE6",
            "surface": "#FCF9F4",
            "surface_2": "#EAE0D0",
            "ink": "#1E1B18",
            "muted": "#5E564D",
            "accent": "#C4552D",
            "accent_2": "#3F6255",
            "line": "#DCD1C0",
            "line_strong": "#C4552D",
            "glow": "rgba(196, 85, 45, 0.12)",
        },
        "chart_series": ["#C4552D", "#3F6255", "#D99B52", "#524942", "#8E6E53", "#647A70"],
        "typography": {"display": SERIF_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.008em"},
        "radius": "8px",
    },
    "klein-editorial": {
        "name": "克莱因瑞士 · Klein Swiss",
        "domain": "先锋设计 · 创意策略 · 现代媒体",
        "inspiration": "瑞士国际主义网格 × Yves Klein 国际克莱因蓝；纯白画纸与粗黑标尺高反差",
        "polarity": "light",
        "art_style": "瑞士国际网格（Swiss International）",
        "motif": "swiss-rules",
        "colors": {
            "bg": "#F7F7F5",
            "surface": "#FFFFFF",
            "surface_2": "#ECECE8",
            "ink": "#0F1115",
            "muted": "#4B5260",
            "accent": "#0035C9",
            "accent_2": "#D9264B",
            "line": "#D2D4D9",
            "line_strong": "#0F1115",
            "glow": "rgba(0, 53, 201, 0.12)",
        },
        "chart_series": ["#0035C9", "#D9264B", "#0F1115", "#0EA5A4", "#F59E0B", "#64748B"],
        "typography": {"display": SANS_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.02em"},
        "radius": "0px",
    },
    "executive-editorial": {
        "name": "高管纸媒 · Executive Editorial",
        "domain": "董事汇报 · 深度评论 · 商业专栏",
        "inspiration": "Monocle × Financial Times 纸媒克制美学；暖象牙纸、深松墨与琥珀铜",
        "polarity": "light",
        "art_style": "纸媒社论风（Boardroom Editorial）",
        "motif": "editorial-frame",
        "colors": {
            "bg": "#F6F2E9",
            "surface": "#FBF8F1",
            "surface_2": "#EAE2D3",
            "ink": "#17211C",
            "muted": "#4D5C53",
            "accent": "#1E4D3B",
            "accent_2": "#B86B2B",
            "line": "#D7CFC0",
            "line_strong": "#17211C",
            "glow": "rgba(30, 77, 59, 0.10)",
        },
        "chart_series": ["#1E4D3B", "#B86B2B", "#3A6B5C", "#64748B", "#C88D55", "#273A32"],
        "typography": {"display": SERIF_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.01em"},
        "radius": "6px",
    },
    "venture-narrative": {
        "name": "投决蓝金 · Venture Narrative",
        "domain": "融资 BP · 商业立项 · 战略合作",
        "inspiration": "顶级机构年报 × Stripe；瓷白纸面、深海军墨与克制鎏金铜",
        "polarity": "light",
        "art_style": "机构叙事风（Institutional Pitch）",
        "motif": "swiss-rules",
        "colors": {
            "bg": "#F4F6FA",
            "surface": "#FFFFFF",
            "surface_2": "#E7ECF5",
            "ink": "#101B2D",
            "muted": "#4C5A70",
            "accent": "#1D4ED8",
            "accent_2": "#B7791F",
            "line": "#D4DCE8",
            "line_strong": "#101B2D",
            "glow": "rgba(29, 78, 216, 0.12)",
        },
        "chart_series": ["#1D4ED8", "#B7791F", "#0F766E", "#475569", "#6366F1", "#DC2626"],
        "typography": {"display": SANS_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.016em"},
        "radius": "8px",
    },
    "product-minimalism": {
        "name": "工业极简 · Product Minimalism",
        "domain": "软硬产品 · 体验设计 · 官网发布",
        "inspiration": "Dieter Rams × Apple 工业设计；阳极铝白、石墨墨与精密钴蓝",
        "polarity": "light",
        "art_style": "工业极简画框（Hardware Minimalism）",
        "motif": "optical-axis",
        "colors": {
            "bg": "#F5F5F7",
            "surface": "#FFFFFF",
            "surface_2": "#E8E8ED",
            "ink": "#141518",
            "muted": "#5C5F66",
            "accent": "#0066CC",
            "accent_2": "#D9480F",
            "line": "#D8DAE0",
            "line_strong": "#141518",
            "glow": "rgba(0, 102, 204, 0.12)",
        },
        "chart_series": ["#0066CC", "#D9480F", "#141518", "#0D9488", "#6366F1", "#6E6E73"],
        "typography": {"display": SANS_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.02em"},
        "radius": "12px",
    },
    "technical-precision": {
        "name": "光学暗场 · Technical Precision",
        "domain": "技术架构 · 精密光学 · 系统工程",
        "inspiration": "Zeiss 光学实验室 × 精密仪器仪表；深海暗场、激光青与琥珀信号",
        "polarity": "dark",
        "art_style": "光学标尺暗场（Optical Lab）",
        "motif": "tech-spec",
        "colors": {
            "bg": "#0A0F14",
            "surface": "#111A22",
            "surface_2": "#192632",
            "ink": "#EDF4F7",
            "muted": "#8FA6B5",
            "accent": "#2DD4BF",
            "accent_2": "#F59E0B",
            "line": "#223442",
            "line_strong": "#2DD4BF",
            "glow": "rgba(45, 212, 191, 0.20)",
        },
        "chart_series": ["#2DD4BF", "#F59E0B", "#38BDF8", "#A78BFA", "#FB7185", "#94A3B8"],
        "typography": {"display": SANS_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.015em"},
        "radius": "4px",
    },
    "research-intelligence": {
        "name": "研报智库 · Research Intelligence",
        "domain": "行业研究 · 数据报告 · 政策分析",
        "inspiration": "The Economist × Our World in Data；新闻纸米白、智库朱砂红与深藏青",
        "polarity": "light",
        "art_style": "智库宽版报（Data Broadsheet）",
        "motif": "editorial-frame",
        "colors": {
            "bg": "#F7F6F2",
            "surface": "#FFFFFF",
            "surface_2": "#EAE8E0",
            "ink": "#181C24",
            "muted": "#525866",
            "accent": "#B91C1C",
            "accent_2": "#1E3A5F",
            "line": "#D6D3C9",
            "line_strong": "#B91C1C",
            "glow": "rgba(185, 28, 28, 0.10)",
        },
        "chart_series": ["#B91C1C", "#1E3A5F", "#0F766E", "#D97706", "#64748B", "#7C3AED"],
        "typography": {"display": SERIF_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.01em"},
        "radius": "3px",
    },
    "brand-keynote": {
        "name": "剧场发布 · Brand Keynote",
        "domain": "新品发布 · 品牌故事 · 视觉主舞台",
        "inspiration": "顶级发布会剧场 × 电影胶片暗调；极夜黑与铂金香槟单光源",
        "polarity": "dark",
        "art_style": "电影剧场舞台（Cinema Keynote）",
        "motif": "ambient-beam",
        "colors": {
            "bg": "#0B0B0D",
            "surface": "#151519",
            "surface_2": "#202026",
            "ink": "#F5F3EE",
            "muted": "#9E9B94",
            "accent": "#E2B778",
            "accent_2": "#7DD3FC",
            "line": "#2B2B33",
            "line_strong": "#E2B778",
            "glow": "rgba(226, 183, 120, 0.22)",
        },
        "chart_series": ["#E2B778", "#7DD3FC", "#F4F2EC", "#FB7185", "#34D399", "#94A3B8"],
        "typography": {"display": SERIF_STACK, "sans": SANS_STACK, "mono": MONO_STACK, "tracking": "-0.014em"},
        "radius": "8px",
    },
}

DEFAULT_THEME = "cloud-teal"


def list_themes() -> List[Dict[str, Any]]:
    """Return summary catalog of all curated aesthetic design systems."""
    return [
        {
            "id": key,
            "name": spec["name"],
            "domain": spec["domain"],
            "polarity": spec["polarity"],
            "art_style": spec["art_style"],
            "motif": spec["motif"],
            "inspiration": spec["inspiration"],
            "colors": dict(spec["colors"]),
            "chart_series": list(spec["chart_series"]),
        }
        for key, spec in DESIGN_SYSTEMS.items()
    ]


def get_theme(theme: str = DEFAULT_THEME, voice_home: Optional[Path] = None) -> Dict[str, Any]:
    """Resolve one design system with optional declarative tokens.json overlay."""
    key = str(theme or DEFAULT_THEME).strip().lower()
    if key not in DESIGN_SYSTEMS:
        key = DEFAULT_THEME
    base = DESIGN_SYSTEMS[key]
    colors = dict(base["colors"])
    if voice_home is not None:
        token_path = Path(voice_home) / "design" / "tokens.json"
        if token_path.is_file():
            try:
                tokens = json.loads(token_path.read_text(encoding="utf-8"))
                palette = tokens.get("color", {}).get("themes", {}).get(key, {})
                if isinstance(palette, dict):
                    for field in ("bg", "surface", "surface_2", "ink", "muted", "accent", "accent_2", "line"):
                        raw = (palette.get(field) or {}).get("$value", "") if isinstance(palette.get(field), dict) else ""
                        if re.fullmatch(r"#[0-9a-fA-F]{6}", str(raw)):
                            colors[field] = str(raw)
            except (OSError, ValueError):
                pass
    return {
        "id": key,
        "name": base["name"],
        "domain": base["domain"],
        "inspiration": base["inspiration"],
        "polarity": base["polarity"],
        "art_style": base["art_style"],
        "motif": base["motif"],
        "colors": colors,
        "chart_series": list(base["chart_series"]),
        "typography": dict(base["typography"]),
        "radius": base["radius"],
    }


def _vars_block(spec: Dict[str, Any]) -> str:
    c = spec["colors"]
    t = spec["typography"]
    return (
        f"--bg:{c['bg']};--surface:{c['surface']};--surface-2:{c['surface_2']};"
        f"--ink:{c['ink']};--muted:{c['muted']};--accent:{c['accent']};"
        f"--accent-2:{c['accent_2']};--line:{c['line']};--line-strong:{c['line_strong']};"
        f"--glow:{c['glow']};--radius:{spec['radius']};"
        f"--accent-soft:color-mix(in srgb,{c['accent']} 12%,transparent);"
        f"--font-display:{t['display']};--font-sans:{t['sans']};--font-mono:{t['mono']};"
        f"--tracking-display:{t['tracking']};"
    )


def theme_css_bundle(primary_theme: str = DEFAULT_THEME, voice_home: Optional[Path] = None) -> str:
    """Emit CSS custom properties for all 12 themes + motif & layout grammar classes."""
    primary = get_theme(primary_theme, voice_home)
    blocks = [f":root{{{_vars_block(primary)}}}"]
    for key in DESIGN_SYSTEMS:
        spec = get_theme(key, voice_home)
        blocks.append(f'[data-theme="{key}"]{{{_vars_block(spec)}}}')
    # Graphic motif accents + reusable deck layout primitives (.ov-*)
    blocks.append("""
.slide::before,.slide::after{pointer-events:none;z-index:0}
.slide[data-motif="ambient-beam"]::before{content:"";position:absolute;inset:0;background:radial-gradient(640px 420px at 88% 12%,var(--glow),transparent 70%)}
.slide[data-motif="tech-spec"]::before{content:"";position:absolute;inset:24px;border:1px solid color-mix(in srgb,var(--line) 70%,transparent);background:linear-gradient(90deg,var(--accent) 0 12px,transparent 12px) 0 0/100% 1px no-repeat,linear-gradient(0deg,var(--accent) 0 12px,transparent 12px) 0 0/1px 100% no-repeat}
.slide[data-motif="swiss-rules"]::before{content:"";position:absolute;left:72px;right:72px;top:38px;height:3px;background:var(--line-strong)}
.slide[data-motif="editorial-frame"]::before{content:"";position:absolute;left:72px;right:72px;top:36px;height:4px;border-top:2px solid var(--line-strong);border-bottom:1px solid var(--line)}
.slide[data-motif="optical-axis"]::before{content:"";position:absolute;left:72px;right:72px;top:40px;height:1px;background:linear-gradient(90deg,var(--accent) 0 120px,var(--line) 120px 100%)}
.slide[data-motif="atelier-paper"]::before{content:"";position:absolute;left:0;top:0;bottom:0;width:8px;background:var(--accent)}
.ov-eyebrow{font:600 13px/1.2 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--accent);margin:0 0 12px}
.ov-h1{font:700 44px/1.12 var(--font-display);letter-spacing:var(--tracking-display);color:var(--ink);margin:0 0 16px;text-wrap:balance}
.ov-lead{font:400 20px/1.55 var(--font-sans);color:var(--muted);margin:0 0 24px;max-width:46em}
.ov-split{display:grid;grid-template-columns:minmax(0,0.42fr) minmax(0,0.58fr);gap:40px;align-items:start}
.ov-bento{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}
.ov-card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:22px 24px;box-sizing:border-box}
.ov-card--hero{grid-column:span 2;border-color:var(--accent);background:color-mix(in srgb,var(--surface) 92%,var(--accent))}
.ov-kpi{font:700 46px/1.05 var(--font-mono);font-variant-numeric:tabular-nums;color:var(--accent);letter-spacing:-0.02em}
.ov-kpi-label{font:600 15px/1.35 var(--font-sans);color:var(--ink);margin-top:8px}
.ov-kpi-scope{font:400 13px/1.4 var(--font-mono);color:var(--muted);margin-top:4px}
.ov-table{width:100%;border-collapse:collapse;font:400 18px/1.45 var(--font-sans);font-variant-numeric:tabular-nums}
.ov-table th{text-align:left;padding:12px 14px;border-bottom:2px solid var(--line-strong);color:var(--muted);font:600 14px/1.3 var(--font-mono);letter-spacing:.04em}
.ov-table td{padding:12px 14px;border-bottom:1px solid var(--line);color:var(--ink)}
.ov-frame{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:12px;overflow:hidden}
.ov-frame img{display:block;width:100%;height:auto;border-radius:calc(var(--radius) * 0.5)}
.ov-frame figcaption{margin-top:10px;font:400 14px/1.4 var(--font-mono);color:var(--muted)}
.ov-closing{display:grid;grid-template-columns:1fr 1fr;gap:24px}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
""".strip())
    return "\n".join(blocks)


def article_css(theme: str = DEFAULT_THEME, voice_home: Optional[Path] = None) -> str:
    """Publication-grade responsive stylesheet for standalone HTML reports & blogs."""
    spec = get_theme(theme, voice_home)
    c = spec["colors"]
    t = spec["typography"]
    motif = spec["motif"]
    accent_bar = (
        f"border-top:4px solid {c['accent']};" if motif in ("swiss-rules", "tech-spec", "optical-axis")
        else f"border-top:2px solid {c['line_strong']};box-shadow:inset 0 6px 0 -4px {c['line']};"
    )
    return f"""
:root{{{_vars_block(spec)}}}
*{{box-sizing:border-box}}
html{{scroll-behavior:smooth}}
body{{margin:0;background:var(--bg);color:var(--ink);font:400 18px/1.82 var(--font-sans);-webkit-font-smoothing:antialiased}}
.ov-shell{{max-width:1160px;margin:0 auto;padding:clamp(24px,4vw,56px) clamp(18px,4vw,40px) 84px}}
.ov-masthead{{{accent_bar}padding:28px 0 32px;margin-bottom:36px;border-bottom:1px solid var(--line)}}
.ov-eyebrow{{display:inline-flex;align-items:center;gap:10px;font:600 12px/1.2 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--accent);margin-bottom:14px}}
.ov-eyebrow::before{{content:"";width:18px;height:2px;background:var(--accent)}}
.ov-masthead h1{{margin:0;font:700 clamp(30px,4.4vw,48px)/1.18 var(--font-display);letter-spacing:var(--tracking-display);text-wrap:balance;color:var(--ink)}}
.ov-meta{{margin-top:16px;display:flex;flex-wrap:wrap;gap:10px 18px;font:400 13px/1.4 var(--font-mono);color:var(--muted)}}
.ov-layout{{display:grid;grid-template-columns:minmax(0,1fr);gap:44px;align-items:start}}
@media(min-width:960px){{.ov-layout--with-toc{{grid-template-columns:230px minmax(0,1fr)}}}}
.ov-toc{{position:sticky;top:28px;padding:18px 20px;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius)}}
.ov-toc-title{{font:600 12px/1.2 var(--font-mono);letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:0 0 12px}}
.ov-toc a{{display:block;padding:6px 0 6px 12px;border-left:2px solid transparent;color:var(--muted);text-decoration:none;font:400 14px/1.45 var(--font-sans);transition:color .15s,border-color .15s}}
.ov-toc a:hover{{color:var(--accent);border-left-color:var(--accent)}}
article{{max-width:44em;overflow-wrap:anywhere}}
article h1{{display:none}}
article h2{{margin:2.4em 0 .75em;padding-top:.9em;border-top:1px solid var(--line);font:700 clamp(22px,2.6vw,30px)/1.28 var(--font-display);letter-spacing:var(--tracking-display);color:var(--ink);text-wrap:balance}}
article section:first-child h2{{margin-top:0;padding-top:0;border-top:none}}
article h3{{margin:1.7em 0 .55em;font:700 20px/1.38 var(--font-sans);color:var(--accent)}}
article p{{margin:0 0 1.2em}}
article a{{color:var(--accent);text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:3px}}
article a:hover{{color:var(--accent-2)}}
article strong{{color:var(--ink);font-weight:700}}
article ul,article ol{{margin:0 0 1.3em;padding-left:1.35em}}
article li{{margin-bottom:.45em}}
article blockquote{{margin:1.6em 0;padding:18px 22px;background:var(--surface);border-left:3px solid var(--accent);border-radius:0 var(--radius) var(--radius) 0;color:var(--muted)}}
article blockquote p:last-child{{margin-bottom:0}}
article code{{font:400 .86em/1.4 var(--font-mono);background:var(--surface-2);color:var(--ink);padding:2px 6px;border-radius:4px}}
article pre{{margin:1.5em 0;padding:18px 20px;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);overflow:auto;font:400 14px/1.6 var(--font-mono)}}
article pre code{{background:transparent;padding:0}}
article img{{max-width:100%;height:auto;border-radius:var(--radius);border:1px solid var(--line)}}
article table{{width:100%;margin:1.6em 0;border-collapse:collapse;font-size:15px;line-height:1.55;font-variant-numeric:tabular-nums;background:var(--surface);border:1px solid var(--line);display:block;overflow-x:auto}}
article th{{text-align:left;padding:11px 14px;background:var(--surface-2);border-bottom:2px solid var(--line-strong);color:var(--ink);font:600 13px/1.3 var(--font-mono);letter-spacing:.03em;white-space:nowrap}}
article td{{padding:11px 14px;border-bottom:1px solid var(--line);vertical-align:top}}
article tr:last-child td{{border-bottom:none}}
.sources{{margin-top:3.2em;padding:24px 26px;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius)}}
.sources h2{{margin:0 0 14px;padding:0;border:none;font:600 14px/1.3 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;color:var(--accent)}}
.source-item{{font:400 14px/1.65 var(--font-sans);color:var(--muted);margin:0 0 8px}}
.ov-theme-bar{{position:fixed;right:18px;bottom:16px;display:flex;align-items:center;gap:8px;padding:7px 12px;border-radius:999px;background:var(--surface);border:1px solid var(--line);box-shadow:0 8px 24px rgba(0,0,0,.12);font:500 12px/1 var(--font-mono);color:var(--muted);z-index:30}}
.ov-theme-bar select{{border:0;background:transparent;color:var(--ink);font:600 12px/1.2 var(--font-mono);cursor:pointer;outline:none}}
@media(max-width:640px){{body{{font-size:16px}}.ov-toc{{position:static}}.ov-theme-bar{{display:none}}}}
@media print{{body{{background:#fff;color:#111;font-size:12pt}}.ov-layout--with-toc{{grid-template-columns:1fr}}.ov-toc,.ov-theme-bar{{display:none!important}}}}
""".strip()


def render_showcase_html(out_path: Optional[Path] = None) -> str:
    """Generate an interactive visual gallery showcasing all 12 curated design systems."""
    cards: List[str] = []
    for spec in list_themes():
        c = spec["colors"]
        swatches = "".join(
            f'<span class="sw" style="background:{hex_v}" title="{label}: {hex_v}"></span>'
            for label, hex_v in (
                ("背景", c["bg"]), ("表面", c["surface"]), ("主字", c["ink"]),
                ("主强调", c["accent"]), ("辅强调", c["accent_2"]),
            )
        )
        chart_bars = "".join(
            f'<span class="bar" style="height:{h}%;background:{col}"></span>'
            for h, col in zip((82, 64, 94, 48, 72, 56), spec["chart_series"])
        )
        cards.append(f"""
<article class="card" data-theme="{escape(spec['id'])}" data-motif="{escape(spec['motif'])}"
  style="background:{c['bg']};color:{c['ink']};border-color:{c['line']};border-radius:{DESIGN_SYSTEMS[spec['id']]['radius']}">
  <div class="card-top">
    <span class="tag" style="color:{c['accent']}">{escape(spec['id'])} · {escape(spec['polarity'].upper())}</span>
    <span class="motif" style="color:{c['muted']}">{escape(spec['motif'])}</span>
  </div>
  <h2 style="font-family:{DESIGN_SYSTEMS[spec['id']]['typography']['display']}">{escape(spec['name'])}</h2>
  <p class="domain" style="color:{c['accent']}">{escape(spec['domain'])} · {escape(spec['art_style'])}</p>
  <p class="insp" style="color:{c['muted']}">{escape(spec['inspiration'])}</p>
  <div class="mini-slide" style="background:{c['surface']};border-color:{c['line']}">
    <div class="mini-kpi">
      <div class="num" style="color:{c['accent']}">¥848.8万</div>
      <div class="lbl" style="color:{c['muted']}">12个月总预算 · 首批 ¥111万</div>
    </div>
    <div class="mini-bars">{chart_bars}</div>
  </div>
  <div class="swatches">{swatches}</div>
</article>""")
    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Folovo / OVO Design Systems — 12 套跨界美学配色与版式体系</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#111317;color:#f3f4f6;font:400 15px/1.6 {SANS_STACK};padding:40px clamp(18px,4vw,56px)}}
header{{max-width:1360px;margin:0 auto 36px;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:16px;border-bottom:1px solid #262932;padding-bottom:24px}}
header h1{{margin:0;font:700 clamp(26px,3.6vw,40px)/1.15 {SANS_STACK};letter-spacing:-0.02em}}
header p{{margin:8px 0 0;color:#9ca3af;max-width:52em}}
.grid{{max-width:1360px;margin:0 auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(380px,1fr));gap:22px}}
.card{{position:relative;border:1px solid;padding:24px;display:flex;flex-direction:column;gap:10px;overflow:hidden}}
.card-top{{display:flex;justify-content:space-between;font:600 11px/1.2 {MONO_STACK};letter-spacing:.08em;text-transform:uppercase}}
.card h2{{margin:4px 0 0;font-size:24px;line-height:1.2}}
.domain{{margin:0;font-size:13px;font-weight:600}}
.insp{{margin:0;font-size:13px;line-height:1.5;min-height:38px}}
.mini-slide{{margin-top:6px;padding:14px 16px;border:1px solid;border-radius:6px;display:flex;justify-content:space-between;align-items:flex-end;gap:16px}}
.mini-kpi .num{{font:700 24px/1.1 {MONO_STACK};font-variant-numeric:tabular-nums}}
.mini-kpi .lbl{{font:400 11px/1.4 {MONO_STACK};margin-top:4px}}
.mini-bars{{display:flex;align-items:flex-end;gap:5px;height:44px}}
.mini-bars .bar{{width:10px;border-radius:2px 2px 0 0;display:block}}
.swatches{{display:flex;gap:8px;margin-top:6px}}
.sw{{width:28px;height:18px;border-radius:4px;border:1px solid rgba(128,128,128,.35);display:inline-block}}
</style></head><body>
<header><div>
<h1>Folovo 视觉美学与配色体系 · 12 套跨界设计系统</h1>
<p>融合 2024–2026 时尚/奢华流行色（Cloud Dancer、Transformative Teal、Mocha Mousse、Cherry Lacquer、Future Dusk）、工业硬件 Tech-Spec、瑞士国际网格与人文画册排版，统一驱动 HTML 报告与 16:9 演示 Deck。</p>
</div></header>
<main class="grid">{"".join(cards)}</main>
</body></html>"""
    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(doc, encoding="utf-8")
    return doc
