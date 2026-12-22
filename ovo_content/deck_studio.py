"""Studio-grade aesthetic deck composer for Folovo and OVO content products.

Replaces bare text-box decks with 12 anti-void, multimodal slide archetypes
(hero split, hero bento, table+chart, architecture+cards, table+KPIs, dual
showcase, KPI bento, icon pillars, 2x2 matrix, roadmap track, split media,
closing CTA), paired with 16 curated 2026 design systems, dual-polarity rhythm
choreography, inline SVG icons, and vector data/architecture diagrams.
"""
from __future__ import annotations

import base64
import json
import mimetypes
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from . import art_director, deck_routes, design_systems, interactive_widgets, slide_renderer, svg_advanced, svg_visuals

SCHEMA = "ovo.deck-studio/1"

LAYOUTS: tuple[str, ...] = (
    "hero_split",
    "hero_bento",
    "split_media",
    "table_chart",
    "arch_cards",
    "table_kpis",
    "kpi_bento",
    "dual_showcase",
    "icon_pillars",
    "matrix_2x2",
    "roadmap_track",
    "cinema_dashboard",
    "closing_cta",
)

STUDIO_CSS = """
.deck-stage[data-deck-mode="studio"] .slide{padding:0}
.ds-slide{position:relative;width:100%;height:100%;padding:38px 64px 28px;box-sizing:border-box;display:flex;flex-direction:column;gap:16px;background:var(--bg);color:var(--ink);font-family:var(--font-sans);font-variant-numeric:tabular-nums;overflow:hidden;z-index:1}
.ds-slide[data-polarity="dark"]{background:radial-gradient(860px 500px at 86% 14%,var(--glow),transparent 64%),var(--bg)}
.ds-head{display:flex;align-items:center;justify-content:space-between;padding-bottom:10px;border-bottom:1px solid var(--line);flex:none}
.ds-brand{display:inline-flex;align-items:center;gap:10px;font:700 13px/1 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--ink)}
.ds-dot{width:8px;height:8px;border-radius:50%;background:var(--accent);flex:none}
.ds-eyebrow{font:600 13px/1 var(--font-mono);letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
.ds-tag{padding:5px 12px;border-radius:999px;font:600 13px/1 var(--font-sans);background:var(--accent-soft);color:var(--accent)}
.ds-title-wrap{flex:none;display:flex;flex-direction:column;gap:6px}
.ds-h1{margin:0;font:700 36px/1.2 var(--font-display);letter-spacing:var(--tracking-display);color:var(--ink)}
.ds-h1--hero{font-size:48px;line-height:1.15}
.ds-accent{color:var(--accent)}
.ds-lead{margin:0;font:400 18.5px/1.46 var(--font-sans);color:var(--muted);max-width:68em}
.ds-main{flex:1;min-height:0;display:flex;flex-direction:column;justify-content:flex-start;gap:16px;padding-top:6px}
.ds-main--center{justify-content:center;padding-top:0}
.ds-bento-hero svg{max-height:220px;width:100%}
.ds-card--compact{padding:14px 18px;gap:6px}
.ds-grid-2{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}
.ds-grid-3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px;align-items:stretch}
.ds-grid-4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;align-items:stretch}
.ds-split-55{display:grid;grid-template-columns:1.22fr 1fr;gap:24px;flex:1;min-height:0;align-items:stretch}
.ds-split-45{display:grid;grid-template-columns:1fr 1.22fr;gap:24px;flex:1;min-height:0;align-items:stretch}
.ds-split-58{display:grid;grid-template-columns:1.36fr 1fr;gap:22px;flex:1;min-height:0;align-items:stretch}
.ds-split-62{display:grid;grid-template-columns:1.62fr 1fr;gap:22px;flex:1;min-height:0;align-items:stretch}
.ds-side-stack{display:flex;flex-direction:column;gap:14px;height:100%;min-height:0}
.ds-side-stack>.ds-card{flex:1;justify-content:center}
.ds-side-stack>.ds-panel{flex:1}
.ds-side-stack>.ds-callout{flex:none}
.ds-bento{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;align-items:stretch}
.ds-bento-hero{grid-column:span 2}
.ds-card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:18px 20px;display:flex;flex-direction:column;gap:9px;box-sizing:border-box}
.ds-card--top{border-top:3px solid var(--accent)}
.ds-card--top2{border-top:3px solid var(--accent-2)}
.ds-card--left{border-left:4px solid var(--accent)}
.ds-card--left2{border-left:4px solid var(--accent-2)}
.ds-card--tint{background:var(--surface-2)}
.ds-card-head{display:flex;align-items:center;gap:12px}
.ds-icon{width:36px;height:36px;border-radius:8px;background:var(--accent-soft);color:var(--accent);display:inline-flex;align-items:center;justify-content:center;flex:none}
.ds-icon--2{background:color-mix(in srgb,var(--accent-2) 14%,transparent);color:var(--accent-2)}
.ds-kicker{font:700 13px/1.2 var(--font-mono);letter-spacing:.06em;text-transform:uppercase;color:var(--accent)}
.ds-kicker--2{color:var(--accent-2)}
.ds-card-title{margin:0;font:700 20px/1.3 var(--font-sans);color:var(--ink)}
.ds-text{margin:0;font:400 18px/1.46 var(--font-sans);color:var(--muted)}
.ds-text strong{color:var(--ink);font-weight:700}
.ds-kpi-val{font:700 34px/1.08 var(--font-mono);letter-spacing:-0.02em;color:var(--ink)}
.ds-kpi-val--accent{color:var(--accent)}
.ds-kpi-lbl{font:600 16px/1.3 var(--font-sans);color:var(--ink)}
.ds-kpi-sub{font:400 14.5px/1.38 var(--font-sans);color:var(--muted)}
.ds-card-foot{padding-top:8px;border-top:1px solid var(--line);font:600 14px/1.3 var(--font-mono);color:var(--accent)}
.ds-ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}
.ds-ul li{position:relative;padding-left:18px;font:400 18px/1.44 var(--font-sans);color:var(--muted)}
.ds-ul li::before{content:"";position:absolute;left:0;top:10px;width:6px;height:6px;border-radius:50%;background:var(--accent)}
.ds-ul li strong{color:var(--ink)}
.ds-table-wrap{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);overflow:hidden;height:100%;display:flex;flex-direction:column}
.ds-table{width:100%;height:100%;border-collapse:collapse;font:400 18px/1.4 var(--font-sans)}
.ds-table th{text-align:left;padding:12px 16px;background:var(--surface-2);color:var(--ink);font:700 16px/1.3 var(--font-sans);border-bottom:1.5px solid var(--line)}
.ds-table td{padding:11px 16px;color:var(--muted);border-bottom:1px solid var(--line);vertical-align:middle}
.ds-table tr:last-child td{border-bottom:none}
.ds-table td strong,.ds-table td:first-child{color:var(--ink);font-weight:600}
.ds-table .is-hi{background:var(--accent-soft);color:var(--accent);font-weight:700}
.ds-table th.is-hi{background:var(--accent-soft);color:var(--accent)}
.ds-panel{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:16px 20px;box-sizing:border-box;height:100%;display:flex;flex-direction:column;justify-content:center;min-height:0}
.ds-panel svg{width:100%;max-height:100%;display:block}
.ds-panel--cinema{background:color-mix(in srgb,var(--surface) 76%,transparent);border-color:color-mix(in srgb,var(--line) 70%,transparent);padding:12px 14px}
.ds-media{position:relative;background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);overflow:hidden;display:flex;align-items:center;justify-content:center;min-height:220px}
.ds-media img{display:block;width:100%;height:100%;object-fit:cover;max-height:460px}
.ds-media--contain{background:#0D1117;padding:10px}
.ds-media--contain img{object-fit:contain;max-height:440px}
.ds-media--dual{height:276px}
.ds-media--dual img{height:276px;object-fit:cover}
.ds-media-cap{position:absolute;left:14px;bottom:12px;padding:6px 12px;border-radius:4px;background:rgba(10,14,18,.82);color:#F3F5F7;font:600 13.5px/1.2 var(--font-mono);backdrop-filter:blur(6px)}
.ds-callout{display:flex;align-items:center;gap:14px;padding:13px 18px;border-radius:var(--radius);background:var(--accent-soft);border-left:4px solid var(--accent);font:500 18px/1.4 var(--font-sans);color:var(--ink)}
.ds-pill{padding:5px 12px;border-radius:4px;background:var(--accent);color:var(--bg);font:700 14px/1.1 var(--font-mono);white-space:nowrap;flex:none}
.ds-kpi-strip{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.ds-kpi-mini{background:var(--surface);border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:var(--radius);padding:12px 16px;display:flex;flex-direction:column;gap:4px}
.ds-boundary{padding:14px 18px;border-radius:var(--radius);background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--accent-2);font:400 16px/1.48 var(--font-sans);color:var(--muted)}
.ds-boundary strong{color:var(--ink)}
.ds-foot{margin-top:auto;padding-top:9px;border-top:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;font:500 13px/1.2 var(--font-mono);color:var(--muted);flex:none}
.ds-folio{font-weight:700;color:var(--ink)}
""".strip()


def _inline_image_src(src: str, base_dir: Optional[Path] = None) -> str:
    raw = str(src or "").strip()
    if not raw or raw.startswith(("data:", "http://", "https://")):
        return raw
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute() and base_dir is not None:
        candidate = (base_dir / raw).resolve()
    if candidate.is_file():
        mime = mimetypes.guess_type(str(candidate))[0] or "image/png"
        b64 = base64.b64encode(candidate.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{b64}"
    return raw


def _rich_text(text: str, highlight: str = "") -> str:
    body = escape(str(text or ""))
    hi = str(highlight or "").strip()
    if hi and escape(hi) in body:
        body = body.replace(escape(hi), f'<span class="ds-accent">{escape(hi)}</span>', 1)
    return body


def _chrome_head(brand: str, eyebrow: str, tag: str) -> str:
    left = f'<div class="ds-brand"><span class="ds-dot"></span><span>{escape(brand)}</span>'
    if eyebrow:
        left += f'<span class="ds-eyebrow">· {escape(eyebrow)}</span>'
    left += "</div>"
    right = f'<div class="ds-tag">{escape(tag)}</div>' if tag else ""
    return f'<div class="ds-head chrome-top">{left}{right}</div>'


def _chrome_foot(source: str, label: str, total: int) -> str:
    folio = f"{label} / {total:02d}" if str(label).isdigit() else str(label)
    return (
        f'<div class="ds-foot chrome-bottom">'
        f'<span>{escape(source)}</span>'
        f'<span class="ds-folio" data-auto-num="1">{escape(folio)}</span>'
        f'</div>'
    )


def _title_block(title: str, lead: str = "", *, hero: bool = False, highlight: str = "") -> str:
    cls = "ds-h1 ds-h1--hero" if hero else "ds-h1"
    out = f'<div class="ds-title-wrap"><h1 class="{cls}" data-role="title">{_rich_text(title, highlight)}</h1>'
    if lead:
        out += f'<p class="ds-lead">{escape(lead)}</p>'
    return out + "</div>"


def _render_bullets(items: Sequence[str]) -> str:
    rows = []
    for raw in items:
        txt = str(raw or "").strip()
        if not txt:
            continue
        if "：" in txt[:22]:
            head, _, rest = txt.partition("：")
            rows.append(f"<li><strong>{escape(head)}：</strong>{escape(rest)}</li>")
        elif ":" in txt[:22] and not txt.startswith("http"):
            head, _, rest = txt.partition(":")
            rows.append(f"<li><strong>{escape(head)}:</strong>{escape(rest)}</li>")
        else:
            rows.append(f"<li>{escape(txt)}</li>")
    return f'<ul class="ds-ul">{"".join(rows)}</ul>' if rows else ""


def _render_callout(callout: Any) -> str:
    if not callout:
        return ""
    if isinstance(callout, str):
        return f'<div class="ds-callout"><span>{escape(callout)}</span></div>'
    if isinstance(callout, dict):
        pill = str(callout.get("badge") or callout.get("label") or "").strip()
        text = str(callout.get("text") or "").strip()
        pill_html = f'<span class="ds-pill">{escape(pill)}</span>' if pill else ""
        return f'<div class="ds-callout">{pill_html}<span>{escape(text)}</span></div>'
    return ""


def _render_table(table: Dict[str, Any]) -> str:
    headers = [str(h) for h in (table.get("headers") or [])]
    rows = table.get("rows") or []
    hi_col = table.get("highlight_col")
    if not headers and not rows:
        return ""
    head_html = ""
    if headers:
        ths = []
        for idx, h in enumerate(headers):
            cls = ' class="is-hi"' if hi_col is not None and idx == int(hi_col) else ""
            ths.append(f"<th{cls}>{escape(h)}</th>")
        head_html = f"<thead><tr>{''.join(ths)}</tr></thead>"
    body_rows = []
    for r in rows:
        if not isinstance(r, (list, tuple)):
            continue
        tds = []
        for idx, cell in enumerate(r):
            cls = ' class="is-hi"' if hi_col is not None and idx == int(hi_col) else ""
            tds.append(f"<td{cls}>{escape(str(cell))}</td>")
        body_rows.append(f"<tr>{''.join(tds)}</tr>")
    return f'<div class="ds-table-wrap"><table class="ds-table">{head_html}<tbody>{"".join(body_rows)}</tbody></table></div>'


def _render_media_box(
    media: Dict[str, Any],
    colors: Dict[str, str],
    chart_series: Sequence[str],
    *,
    base_dir: Optional[Path] = None,
    extra_cls: str = "",
) -> str:
    if not isinstance(media, dict):
        return ""
    if interactive_widgets.is_interactive_visual(media):
        return interactive_widgets.render_interactive_widget(media, colors, chart_series, base_dir=base_dir)
    cap = str(media.get("caption") or "").strip()
    cap_html = f'<div class="ds-media-cap">{escape(cap)}</div>' if cap else ""
    src = str(media.get("src") or media.get("image") or "").strip()
    if src:
        resolved = _inline_image_src(src, base_dir)
        fit = " ds-media--contain" if str(media.get("fit") or "").lower() == "contain" else ""
        alt = escape(str(media.get("alt") or cap or "visual"), quote=True)
        return f'<div class="ds-media{fit} {extra_cls}"><img src="{escape(resolved, quote=True)}" alt="{alt}"/>{cap_html}</div>'
    svg_html = svg_visuals.render_visual_spec(media, colors, chart_series)
    if svg_html:
        return f'<div class="ds-panel {extra_cls}">{svg_html}{cap_html}</div>'
    return ""


def _render_card(
    card: Dict[str, Any],
    idx: int,
    *,
    accent_style: str = "top",
    item_attr: bool = True,
) -> str:
    alt = bool(card.get("accent_alt") or card.get("gold"))
    cls_mod = ""
    if accent_style == "top":
        cls_mod = " ds-card--top2" if alt else " ds-card--top"
    elif accent_style == "left":
        cls_mod = " ds-card--left2" if alt else " ds-card--left"
    icon_name = str(card.get("icon") or "").strip()
    kicker = str(card.get("kicker") or card.get("tag") or "").strip()
    title = str(card.get("title") or card.get("label") or "").strip()
    metric = str(card.get("metric") or card.get("value") or "").strip()
    desc = str(card.get("desc") or card.get("text") or "").strip()
    bullets = card.get("bullets") or []
    foot = str(card.get("foot") or card.get("source") or "").strip()
    parts: List[str] = []
    if icon_name:
        ic_cls = "ds-icon ds-icon--2" if alt else "ds-icon"
        icon_svg = svg_visuals.render_icon(icon_name, size=20)
        head_txt = ""
        if kicker:
            head_txt += f'<div class="ds-kicker{" ds-kicker--2" if alt else ""}">{escape(kicker)}</div>'
        if title:
            head_txt += f'<h3 class="ds-card-title">{escape(title)}</h3>'
        parts.append(f'<div class="ds-card-head"><div class="{ic_cls}">{icon_svg}</div><div>{head_txt}</div></div>')
    else:
        if kicker:
            parts.append(f'<div class="ds-kicker{" ds-kicker--2" if alt else ""}">{escape(kicker)}</div>')
        if title:
            parts.append(f'<h3 class="ds-card-title">{escape(title)}</h3>')
    if metric:
        parts.append(f'<div class="ds-kpi-val ds-kpi-val--accent" data-role="metric">{escape(metric)}</div>')
    if desc:
        parts.append(f'<p class="ds-text">{escape(desc)}</p>')
    if bullets:
        parts.append(_render_bullets(bullets))
    if foot:
        parts.append(f'<div class="ds-card-foot">{escape(foot)}</div>')
    mark = ' data-deck-item="1"' if item_attr else ""
    return f'<div class="ds-card{cls_mod}"{mark}>{"".join(parts)}</div>'


def _render_kpi_cards(kpis: Sequence[Dict[str, Any]], *, cols: int = 3, accent: str = "left") -> str:
    rows = [k for k in kpis if isinstance(k, dict)][:4]
    if not rows:
        return ""
    cls = f"ds-grid-{min(4, max(2, cols))}" if len(rows) > 1 else ""
    cards = []
    for idx, k in enumerate(rows):
        alt = idx == len(rows) - 1 and len(rows) >= 3
        c_cls = ("ds-card--left2" if alt else "ds-card--left") if accent == "left" else ("ds-card--top2" if alt else "ds-card--top")
        val = str(k.get("value") or "")
        lbl = str(k.get("label") or "")
        sub = str(k.get("sub") or k.get("scope") or "")
        cards.append(
            f'<div class="ds-card {c_cls}" data-deck-item="1">'
            f'<div class="ds-kpi-val ds-kpi-val--accent" data-role="metric">{escape(val)}</div>'
            f'<div class="ds-kpi-lbl">{escape(lbl)}</div>'
            + (f'<div class="ds-kpi-sub">{escape(sub)}</div>' if sub else "")
            + "</div>"
        )
    return f'<div class="{cls}" data-deck-items="1">{"".join(cards)}</div>'


def _build_slide_body(
    slide: Dict[str, Any],
    colors: Dict[str, str],
    chart_series: Sequence[str],
    *,
    base_dir: Optional[Path] = None,
) -> str:
    layout = str(slide.get("layout") or "icon_pillars").strip().lower()
    title = str(slide.get("title") or "")
    lead = str(slide.get("lead") or slide.get("subtitle") or "")
    hi = str(slide.get("highlight") or "")
    cards = [c for c in (slide.get("cards") or []) if isinstance(c, dict)]
    kpis = [k for k in (slide.get("kpis") or []) if isinstance(k, dict)]
    visual = slide.get("visual") if isinstance(slide.get("visual"), dict) else None
    table = slide.get("table") if isinstance(slide.get("table"), dict) else None
    callout = slide.get("callout")

    if layout == "hero_split":
        kpi_cols = 2 if len(kpis) == 4 else min(3, max(2, len(kpis)))
        left = (
            '<div style="display:flex;flex-direction:column;gap:20px">'
            + _title_block(title, lead, hero=True, highlight=hi)
            + _render_kpi_cards(kpis, cols=kpi_cols, accent="left")
            + "</div>"
        )
        right = _render_media_box(visual or {}, colors, chart_series, base_dir=base_dir)
        return f'<div class="ds-main ds-main--center"><div class="ds-split-55">{left}{right}</div></div>'

    if layout == "hero_bento":
        meta_lines = [str(m) for m in (slide.get("meta") or []) if str(m).strip()]
        meta_html = (
            '<div style="padding-top:14px;border-top:1px solid var(--line);display:flex;flex-direction:column;gap:4px">'
            + "".join(f'<div class="ds-kpi-sub">{escape(m)}</div>' for m in meta_lines)
            + "</div>"
        ) if meta_lines else ""
        left = (
            '<div style="display:flex;flex-direction:column;gap:18px">'
            + _title_block(title, lead, hero=True, highlight=hi)
            + meta_html
            + "</div>"
        )
        right = _render_kpi_cards(kpis[:4], cols=2, accent="top")
        return f'<div class="ds-main ds-main--center"><div class="ds-split-55">{left}{right}</div></div>'

    if layout == "split_media":
        media_html = _render_media_box(visual or {}, colors, chart_series, base_dir=base_dir)
        side_parts: List[str] = []
        if cards:
            side_parts.extend(_render_card(c, i, accent_style="left") for i, c in enumerate(cards[:3]))
        if slide.get("bullets"):
            side_parts.append(f'<div class="ds-card ds-card--top">{_render_bullets(slide["bullets"])}</div>')
        if table:
            side_parts.append(_render_table(table))
        if callout:
            side_parts.append(_render_callout(callout))
        side_html = f'<div class="ds-side-stack">{"".join(side_parts)}</div>'
        pair = f"{side_html}{media_html}" if slide.get("reverse") else f"{media_html}{side_html}"
        split_cls = "ds-split-45" if slide.get("reverse") else "ds-split-55"
        return _title_block(title, lead, highlight=hi) + f'<div class="ds-main"><div class="{split_cls}">{pair}</div></div>'

    if layout == "table_chart":
        left = _render_table(table or {})
        right_parts = []
        if visual:
            right_parts.append(_render_media_box(visual, colors, chart_series, base_dir=base_dir))
        if callout:
            right_parts.append(_render_callout(callout))
        right = f'<div class="ds-side-stack">{"".join(right_parts)}</div>'
        return _title_block(title, lead, highlight=hi) + f'<div class="ds-main"><div class="ds-split-58">{left}{right}</div></div>'

    if layout == "cinema_dashboard":
        left_v = visual or (slide.get("left_visual") if isinstance(slide.get("left_visual"), dict) else {})
        right_v = slide.get("right_visual") if isinstance(slide.get("right_visual"), dict) else None
        left_box = _render_media_box(left_v, colors, chart_series, base_dir=base_dir, extra_cls="ds-panel--cinema")
        if right_v:
            right_box = _render_media_box(right_v, colors, chart_series, base_dir=base_dir, extra_cls="ds-panel--cinema")
        else:
            r_parts = [_render_card(c, i, accent_style="left") for i, c in enumerate(cards[:3])]
            if callout:
                r_parts.append(_render_callout(callout))
            right_box = f'<div class="ds-side-stack">{"".join(r_parts)}</div>'
        head_blk = _title_block(title, lead, highlight=hi) if title else ""
        return head_blk + f'<div class="ds-main"><div class="ds-split-62">{left_box}{right_box}</div></div>'

    if layout == "arch_cards":
        parts = []
        if visual:
            parts.append(_render_media_box(visual, colors, chart_series, base_dir=base_dir))
        if cards:
            grid_cls = f"ds-grid-{min(4, max(2, len(cards)))}"
            parts.append(
                f'<div class="{grid_cls}" data-deck-items="1">'
                + "".join(_render_card(c, i, accent_style="top") for i, c in enumerate(cards[:4]))
                + "</div>"
            )
        if callout:
            parts.append(_render_callout(callout))
        return _title_block(title, lead, highlight=hi) + f'<div class="ds-main">{"".join(parts)}</div>'

    if layout == "table_kpis":
        parts = []
        if table:
            parts.append(_render_table(table))
        if kpis:
            parts.append(_render_kpi_cards(kpis[:3], cols=min(3, len(kpis)), accent="left"))
        if callout:
            parts.append(_render_callout(callout))
        return _title_block(title, lead, highlight=hi) + f'<div class="ds-main">{"".join(parts)}</div>'

    if layout == "dual_showcase":
        media_list = [m for m in (slide.get("media") or []) if isinstance(m, dict)][:2]
        top = '<div class="ds-grid-2">' + "".join(
            _render_media_box(m, colors, chart_series, base_dir=base_dir, extra_cls="ds-media--dual")
            for m in media_list
        ) + "</div>"
        bottom = _render_table(table or {}) if table else _render_callout(callout)
        return _title_block(title, lead, highlight=hi) + f'<div class="ds-main">{top}{bottom}</div>'

    if layout == "kpi_bento":
        hero_cell = slide.get("hero_card") if isinstance(slide.get("hero_card"), dict) else (cards[0] if cards else None)
        rest_cards = cards[1:] if (cards and hero_cell is cards[0]) else cards
        hero_html = ""
        use_split = bool(hero_cell) and len(rest_cards) in (2, 3)
        if hero_cell:
            chart_html = svg_visuals.render_visual_spec(visual or {}, colors, chart_series) if visual else ""
            span_cls = "" if use_split else " ds-bento-hero"
            hero_html = (
                f'<div class="ds-card ds-card--left{span_cls}" data-deck-item="1">'
                f'<div class="ds-kicker">{escape(str(hero_cell.get("kicker") or ""))}</div>'
                f'<div style="display:flex;align-items:baseline;gap:14px;flex-wrap:wrap">'
                f'<span class="ds-kpi-val ds-kpi-val--accent" data-role="metric">{escape(str(hero_cell.get("metric") or hero_cell.get("value") or ""))}</span>'
                f'<span class="ds-card-title">{escape(str(hero_cell.get("title") or ""))}</span></div>'
                + (f'<p class="ds-text">{escape(str(hero_cell.get("desc") or ""))}</p>' if hero_cell.get("desc") else "")
                + chart_html
                + "</div>"
            )
        if use_split:
            right_stack = '<div style="display:flex;flex-direction:column;gap:12px" data-deck-items="1">' + "".join(
                _render_card(c, idx, accent_style="left") for idx, c in enumerate(rest_cards, start=1)
            ) + "</div>"
            grid_block = f'<div class="ds-split-55" style="align-items:stretch">{hero_html}{right_stack}</div>'
        else:
            cells = ([hero_html] if hero_html else []) + [_render_card(c, idx, accent_style="top") for idx, c in enumerate(rest_cards[:4], start=1)]
            grid_block = f'<div class="ds-bento" data-deck-items="1">{"".join(cells)}</div>'
        parts = [grid_block]
        if callout:
            parts.append(_render_callout(callout))
        return _title_block(title, lead, highlight=hi) + f'<div class="ds-main">{"".join(parts)}</div>'

    if layout == "matrix_2x2":
        left = _render_media_box(visual or {}, colors, chart_series, base_dir=base_dir)
        right_parts = [_render_card(c, i, accent_style="left") for i, c in enumerate(cards[:3])]
        if callout:
            right_parts.append(_render_callout(callout))
        right = f'<div class="ds-side-stack">{"".join(right_parts)}</div>'
        return _title_block(title, lead, highlight=hi) + f'<div class="ds-main"><div class="ds-split-55">{left}{right}</div></div>'

    if layout == "roadmap_track":
        parts = []
        if visual:
            parts.append(_render_media_box(visual, colors, chart_series, base_dir=base_dir))
        elif slide.get("milestones"):
            parts.append(f'<div class="ds-panel">{svg_visuals.svg_roadmap_timeline(slide["milestones"], colors)}</div>')
        if cards:
            grid_cls = f"ds-grid-{min(4, max(2, len(cards)))}"
            parts.append(
                f'<div class="{grid_cls}" data-deck-items="1">'
                + "".join(_render_card(c, i, accent_style="top") for i, c in enumerate(cards[:4]))
                + "</div>"
            )
        if callout:
            parts.append(_render_callout(callout))
        return _title_block(title, lead, highlight=hi) + f'<div class="ds-main">{"".join(parts)}</div>'

    if layout == "closing_cta":
        parts = [_title_block(title, lead, hero=True, highlight=hi)]
        if cards:
            grid_cls = f"ds-grid-{min(3, max(2, len(cards)))}"
            parts.append(
                f'<div class="{grid_cls}" data-deck-items="1">'
                + "".join(_render_card(c, i, accent_style="left") for i, c in enumerate(cards[:3]))
                + "</div>"
            )
        boundary_txt = str(slide.get("boundary") or "").strip()
        if boundary_txt:
            parts.append(f'<div class="ds-boundary"><strong>证据与边界说明：</strong>{escape(boundary_txt)}</div>')
        return f'<div class="ds-main ds-main--center">{"".join(parts)}</div>'

    # Default: icon_pillars (with optional KPI strip + compact cards + bottom callout)
    parts = []
    if kpis:
        strip = "".join(
            f'<div class="ds-kpi-mini"><div class="ds-kicker">{escape(str(k.get("label") or ""))}</div>'
            f'<div class="ds-kpi-val ds-kpi-val--accent" style="font-size:26px" data-role="metric">{escape(str(k.get("value") or ""))}</div>'
            f'<div class="ds-kpi-sub">{escape(str(k.get("sub") or ""))}</div></div>'
            for k in kpis[:3]
        )
        parts.append(f'<div class="ds-kpi-strip">{strip}</div>')
    if cards:
        grid_cls = f"ds-grid-{min(4, max(2, len(cards)))}"
        parts.append(
            f'<div class="{grid_cls}" data-deck-items="1">'
            + "".join(_render_card(c, i, accent_style="top") for i, c in enumerate(cards[:4]))
            + "</div>"
        )
    if callout:
        parts.append(_render_callout(callout))
    return _title_block(title, lead, highlight=hi) + f'<div class="ds-main">{"".join(parts)}</div>'


def render_component_studio_html(
    component: str,
    data: Dict[str, Any],
    *,
    theme: str = "cyber-mint",
    brand: str = "FOLOVO",
    index: int = 1,
    total: int = 1,
) -> str:
    """Upgrade any of the 5 standard My Taste components into rich Studio HTML."""
    payload = data if isinstance(data, dict) else {}
    comp = str(component or "").strip()
    spec = design_systems.get_theme(theme)
    colors = spec["colors"]
    series = spec["chart_series"]
    slide: Dict[str, Any] = {
        "eyebrow": str(payload.get("eyebrow") or comp),
        "title": str(payload.get("title") or payload.get("statement") or ""),
        "lead": str(payload.get("lede") or payload.get("subtitle") or ""),
        "source": str(payload.get("source") or ""),
        "tag": str(payload.get("tag") or ""),
    }
    if comp == "brand.hero-statement":
        slide["layout"] = "hero_bento"
        slide["kpis"] = [
            {"value": str(p.get("value") or ""), "label": str(p.get("label") or ""), "sub": str(p.get("sub") or "")}
            for p in (payload.get("proof_points") or []) if isinstance(p, dict)
        ]
        slide["meta"] = list(payload.get("meta") or [])
    elif comp == "workflow.animated-flow":
        slide["layout"] = "arch_cards"
        steps = [s for s in (payload.get("steps") or []) if isinstance(s, dict)]
        slide["visual"] = {"kind": "pipeline", "steps": steps[:5]}
        slide["cards"] = [
            {"icon": ("workflow", "cpu", "shield", "check")[i % 4], "kicker": str(s.get("no") or f"{i + 1:02d}"),
             "title": str(s.get("title") or s.get("name") or ""), "desc": str(s.get("desc") or s.get("detail") or ""),
             "foot": str(s.get("output") or "")}
            for i, s in enumerate(steps[:4])
        ]
    elif comp == "product.business-bento":
        slide["layout"] = "kpi_bento"
        items = [x for x in (payload.get("items") or []) if isinstance(x, dict)]
        slide["cards"] = [
            {"icon": ("target", "chart", "layers", "zap", "shield", "globe")[i % 6],
             "kicker": str(it.get("label") or f"项 {i + 1}"), "metric": str(it.get("value") or ""),
             "title": str(it.get("title") or ""), "desc": str(it.get("desc") or it.get("text") or "")}
            for i, it in enumerate(items[:5])
        ]
    elif comp == "roadmap.milestone-story":
        slide["layout"] = "roadmap_track"
        ms = [m for m in (payload.get("milestones") or []) if isinstance(m, dict)]
        slide["milestones"] = ms[:5]
        slide["cards"] = [
            {"icon": ("clock", "rocket", "target", "award")[i % 4], "kicker": str(m.get("phase") or f"P{i + 1}"),
             "title": str(m.get("name") or m.get("title") or ""), "desc": str(m.get("desc") or ""),
             "foot": str(m.get("evidence") or "")}
            for i, m in enumerate(ms[:4])
        ]
        if payload.get("focus"):
            slide["callout"] = {"badge": "当前重点", "text": str(payload["focus"])}
    else:
        slide["layout"] = "icon_pillars"
        facts = [f for f in (payload.get("facts") or []) if isinstance(f, dict)]
        slide["cards"] = [
            {"icon": ("file_check", "chart", "shield", "globe")[i % 4],
             "kicker": str(f.get("id") or f"F{i + 1:02d}"),
             "title": str(f.get("source") or "关键实证"),
             "desc": str(f.get("claim") or f.get("text") or "")}
            for i, f in enumerate(facts[:4])
        ]
        if payload.get("gap"):
            slide["callout"] = {"badge": "边界与缺口", "text": str(payload["gap"])}

    body = _build_slide_body(slide, colors, series)
    return (
        f'<div class="ds-slide" data-polarity="{escape(spec["polarity"])}">'
        f'{_chrome_head(brand, slide["eyebrow"], slide["tag"])}'
        f'{body}'
        f'{_chrome_foot(slide["source"], f"{index:02d}", total)}'
        f'</div>'
    )


def render_studio_deck(
    spec: Dict[str, Any],
    *,
    out_path: Optional[Path] = None,
    base_dir: Optional[Path] = None,
    extra_css: str = "",
) -> Dict[str, Any]:
    """Compile a declarative ``ovo.deck-studio/1`` deck spec into measured 16:9 HTML."""
    if not isinstance(spec, dict):
        raise ValueError("studio deck spec must be a JSON object")
    raw_slides = [s for s in (spec.get("slides") or []) if isinstance(s, dict)]
    if not raw_slides:
        raise ValueError("studio deck spec requires at least one slide")

    title = str(spec.get("title") or "Folovo Studio Deck")
    brand = str(spec.get("brand") or title.split("·")[0].strip()[:24] or "FOLOVO")
    # 3-Stage Creative Director: Content -> Style -> Unified Palette -> Per-Page Routes
    direction = art_director.direct_deck(spec)
    s1_style = direction["stage_1_style"]
    s2_palette = direction["stage_2_palette"]
    s3_routes = direction["stage_3_page_routes"]
    master_theme = s2_palette["theme"]
    rhythm = str(spec.get("rhythm") or "unified").strip().lower()
    pair = design_systems.paired_themes(master_theme)
    hero_theme = pair["hero"] if rhythm == "editorial-contrast" else master_theme
    content_theme = pair["content"] if rhythm == "editorial-contrast" else master_theme
    total = len(raw_slides)
    footer_default = str(spec.get("footer") or f"{brand} · {title[:40]}")
    tonal = s2_palette["tonal"]
    tonal_css = (
        f":root{{--band-bg:{tonal['band_bg']};--band-ink:{tonal['band_ink']};"
        f"--band-muted:{tonal['band_muted']};--band-accent:{tonal['band_accent']};"
        f"--band-line:{tonal['band_line']};--wash-bg:{tonal['wash_bg']};"
        f"--style-radius:{s1_style['radius']};}}"
    )

    rendered_slides: List[Dict[str, Any]] = []
    themes_used: List[str] = []
    visual_kinds: List[str] = []
    route_names: List[str] = []
    interactive_used: List[Dict[str, Any]] = []
    legacy_card_slides: List[int] = []
    palette_collection = str((design_systems.DESIGN_SYSTEMS.get(master_theme) or {}).get("collection") or "")
    frameless_mode = bool(
        spec.get("frameless")
        if spec.get("frameless") is not None
        else (
            s1_style.get("frameless_widgets")
            or palette_collection in ("haute-couture", "fashion-architecture", "quiet-luxury")
            or s1_style.get("border_mode") in (*art_director.EDITORIAL_BORDER_MODES, "hairline", "swiss-rule")
        )
    )
    style_id = str(s1_style.get("style") or "")
    border_mode = str(s1_style.get("border_mode") or "")
    if palette_collection in ("haute-couture", "fashion-architecture") and border_mode not in art_director.EDITORIAL_BORDER_MODES:
        border_mode = "poster-spine"
    for idx, slide in enumerate(raw_slides, start=1):
        layout = str(slide.get("layout") or ("hero_bento" if idx == 1 else "icon_pillars")).strip().lower()
        explicit_theme = str(slide.get("theme") or "").strip().lower()
        if explicit_theme == "dark":
            s_theme = pair["hero"]
        elif explicit_theme == "light":
            s_theme = pair["content"]
        elif explicit_theme in design_systems.DESIGN_SYSTEMS:
            s_theme = explicit_theme
        elif idx == 1 or layout in ("hero_split", "hero_bento", "closing_cta"):
            s_theme = hero_theme
        else:
            s_theme = content_theme
        themes_used.append(s_theme)
        vis_obj = slide.get("visual") or slide.get("interactive") or slide.get("left_visual")
        vk = str(vis_obj.get("kind") or vis_obj.get("type") or "").strip().lower() if isinstance(vis_obj, dict) else ""
        if not vk and slide.get("milestones"):
            vk = "roadmap"
        visual_kinds.append(vk)
        norm_ik = interactive_widgets.normalize_widget_kind(vis_obj)
        if norm_ik:
            interactive_used.append({"slide": idx, "label": str(slide.get("label") or f"{idx:02d}"), "kind": norm_ik})

        t_spec = design_systems.get_theme(s_theme)
        label = str(slide.get("label") or f"{idx:02d}")
        source = str(slide.get("source") or footer_default)
        route_entry = s3_routes[idx - 1] if idx - 1 < len(s3_routes) else {"route": "big_stat_canvas"}
        page_route = str(route_entry["route"])
        if layout == "keynote_motion" or (norm_ik and not slide.get("cards") and style_id not in art_director.EDITORIAL_EXHIBITION_STYLES):
            page_route = "keynote_motion"
        elif norm_ik:
            interactive_routes = (
                ("lookbook_bleed", "gallery_spread", "frameless_stage")
                if style_id in art_director.EDITORIAL_EXHIBITION_STYLES
                else ("frameless_stage", "big_stat_canvas", "full_bleed_diagram")
            )
            if page_route not in interactive_routes or (route_names and route_names[-1] == page_route):
                page_route = interactive_routes[(len(interactive_used) - 1) % len(interactive_routes)]
                if route_names and route_names[-1] == page_route:
                    page_route = interactive_routes[len(interactive_used) % len(interactive_routes)]
        route_names.append(page_route)
        if slide.get("legacy_cards"):
            legacy_card_slides.append(idx)
            eyebrow = str(slide.get("eyebrow") or f"{idx:02d}")
            tag = str(slide.get("tag") or "")
            body = _build_slide_body(slide, t_spec["colors"], t_spec["chart_series"], base_dir=base_dir)
            slide_html = (
                f'<div class="ds-slide" data-polarity="{escape(t_spec["polarity"])}">'
                f'{_chrome_head(brand, eyebrow, tag)}{body}{_chrome_foot(source, label, total)}</div>'
            )
        else:
            slide_html = deck_routes.render_routed_slide(
                page_route,
                slide,
                brand=brand,
                label=label,
                total=total,
                source=source,
                polarity=t_spec["polarity"],
                colors=t_spec["colors"],
                chart_series=t_spec["chart_series"],
                media_fallback=lambda m, c=t_spec["colors"], s=t_spec["chart_series"]: _render_media_box(m, c, s, base_dir=base_dir),
                style_id=style_id,
                border_mode=border_mode,
                frameless=frameless_mode,
            )
        role = str(slide.get("role") or ("cover" if idx == 1 else ("decision" if layout == "closing_cta" else "argument")))
        rendered_slides.append({
            "label": label,
            "title": str(slide.get("title") or f"Slide {idx}"),
            "role": role,
            "theme": s_theme,
            "motif": str(slide.get("motif") or t_spec["motif"]),
            "track": str(slide.get("track") or ""),
            "notes": str(slide.get("notes") or ""),
            "html": slide_html,
        })

    css_all = (
        STUDIO_CSS + "\n" + deck_routes.ROUTE_CSS + "\n" + tonal_css + "\n"
        + svg_advanced.SVG_MOTION_CSS
        + ("\n" + interactive_widgets.INTERACTIVE_CSS if interactive_used else "")
        + ("\n" + extra_css if extra_css else "")
    )
    extra_js = interactive_widgets.INTERACTIVE_JS if interactive_used else ""
    html_doc, safety = slide_renderer.render_measured_deck_with_report(
        title,
        css_all,
        rendered_slides,
        {"width": 1600, "height": 900},
        theme=master_theme,
        deck_mode="studio",
        trusted_html=True,
        source="ovo_content.deck_studio",
        source_version="1.1.0",
        extra_script=extra_js,
    )
    media_binding_report: Optional[Dict[str, Any]] = None
    if isinstance(spec.get("media_binding"), dict):
        try:
            from ovo_acceptance import media_binding as mb_mod
            media_binding_report = mb_mod.verify_media_bindings(
                spec["media_binding"],
                base_dir=base_dir,
                verify_files=bool(base_dir is not None),
                known_slides=[s["label"] for s in rendered_slides],
            )
        except Exception as exc:
            media_binding_report = {"ok": False, "verdict": "FAIL", "errors": [{"code": "BINDING_CHECK_ERROR", "detail": str(exc)}]}
    meta_pages = []
    for slide in raw_slides:
        layout_norm = str(slide.get("layout") or "").strip().lower()
        mp = {k: slide[k] for k in ("notes", "metrics", "covers", "claim", "role") if slide.get(k) is not None}
        vis_obj = slide.get("visual") or slide.get("interactive") or slide.get("left_visual")
        wkind = interactive_widgets.normalize_widget_kind(vis_obj)
        if wkind == "scenario_morph":
            sim_metrics = list(mp.get("metrics") or [])
            scs = [s for s in (vis_obj.get("scenarios") or []) if isinstance(s, dict)]
            if scs:
                init_i = max(0, min(len(scs) - 1, int(vis_obj.get("initial_index", 0))))
                init_sc = scs[init_i]
                for m_item in (init_sc.get("metrics") or []):
                    if isinstance(m_item, dict) and m_item.get("label"):
                        val = float(m_item.get("value", 0))
                        dec = int(m_item.get("decimals", 0 if abs(val) >= 100 else 2))
                        formatted = interactive_widgets._format_num(
                            val,
                            prefix=str(m_item.get("prefix") or ""),
                            unit=str(m_item.get("unit") or ""),
                            decimals=dec,
                        )
                        sim_metrics.append({
                            "value": formatted,
                            "label": str(m_item["label"]),
                            "scope": str(init_sc.get("label") or "演示场景"),
                            "source": str(slide.get("source") or "Folovo Keynote 场景演进"),
                        })
            if sim_metrics:
                mp["metrics"] = sim_metrics
        elif wkind == "param_simulator":
            sim_metrics = list(mp.get("metrics") or [])
            sim_env: Dict[str, float] = {}
            for ctrl in (vis_obj.get("controls") or []):
                if isinstance(ctrl, dict) and ctrl.get("id"):
                    cmin = float(ctrl.get("min", 0))
                    cmax = float(ctrl.get("max", 100))
                    val = max(cmin, min(cmax, float(ctrl.get("value", (cmin + cmax) / 2.0))))
                    sim_env[str(ctrl["id"]).strip()] = val
            for out_item in (vis_obj.get("outputs") or []):
                if isinstance(out_item, dict) and out_item.get("label") and out_item.get("expr"):
                    oid = str(out_item.get("id") or "").strip()
                    computed = interactive_widgets.evaluate_formula(str(out_item["expr"]), sim_env)
                    if oid:
                        sim_env[oid] = computed
                    formatted = interactive_widgets._format_num(
                        computed,
                        prefix=str(out_item.get("prefix") or ""),
                        unit=str(out_item.get("unit") or ""),
                        decimals=int(out_item.get("decimals", 1)),
                    )
                    sim_metrics.append({
                        "value": formatted,
                        "label": str(out_item["label"]),
                        "scope": "参数交互沙盘模拟公式：" + str(out_item.get("expr") or ""),
                        "source": "Folovo 参数交互沙盘实时计算",
                    })
            if sim_metrics:
                mp["metrics"] = sim_metrics
        if layout_norm == "keynote_motion" and isinstance(slide.get("kpis"), list) and slide["kpis"]:
            k0 = slide["kpis"][0]
            if isinstance(k0, dict) and k0.get("value") and k0.get("label"):
                k_metrics = list(mp.get("metrics") or [])
                k_metrics.append({
                    "value": str(k0["value"]),
                    "label": str(k0["label"]),
                    "scope": str(k0.get("sub") or k0.get("scope") or slide.get("kicker") or "演示页主指标"),
                    "source": str(slide.get("source") or footer_default),
                })
                mp["metrics"] = k_metrics
        meta_pages.append(mp)
    meta_payload: Dict[str, Any] = {
        "pages": meta_pages,
        "rhythm": rhythm,
        "style": style_id,
        "border_mode": border_mode,
        "frameless": frameless_mode,
        "legacy_card_slides": legacy_card_slides,
        "themes_used": themes_used,
        "visual_kinds": visual_kinds,
        "page_routes": route_names,
        "interactive_widgets": interactive_used,
    }
    if media_binding_report is not None:
        meta_payload["media_binding_verification"] = media_binding_report
    if spec.get("spine"):
        meta_payload["spine"] = spec["spine"]
    if spec.get("narrative"):
        meta_payload["narrative"] = spec["narrative"]
    meta_json = json.dumps(meta_payload, ensure_ascii=False).replace("</", "<\\/")
    meta_tag = f'<script type="application/json" id="ovo-deck-metadata">{meta_json}</script>'
    html_doc = html_doc.replace("</body>", meta_tag + "\n</body>", 1) if "</body>" in html_doc else (html_doc + meta_tag)
    if out_path is not None:
        target = Path(out_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_doc, encoding="utf-8")
    result: Dict[str, Any] = {
        "schema": SCHEMA,
        "title": title,
        "slides": total,
        "design_direction": {
            "delivery_mode": direction.get("delivery_mode", "executive_read"),
            "delivery_policy": direction.get("delivery_policy") or {},
            "stage_1_style": s1_style,
            "stage_2_palette": {
                "theme": master_theme,
                "name": s2_palette["name"],
                "polarity": s2_palette["polarity"],
                "tonal": tonal,
                "compatible_pool": s2_palette["compatible_pool"],
                "rationale": s2_palette["rationale"],
            },
            "stage_3_page_routes": s3_routes,
            "theme": master_theme,
            "style": s1_style["style"],
            "border_mode": border_mode,
            "frameless": frameless_mode,
            "hero_theme": hero_theme,
            "content_theme": content_theme,
            "rhythm": rhythm,
            "rationale": f"{s1_style['rationale']} → {s2_palette['rationale']}",
        },
        "interactive": {
            "enabled": bool(interactive_used),
            "widget_count": len(interactive_used),
            "widgets": interactive_used,
            "offline_self_contained": True,
        },
        "html": html_doc,
        "out_path": str(Path(out_path).resolve()) if out_path else "",
        "safety": safety,
    }
    if media_binding_report is not None:
        result["media_binding"] = media_binding_report
    return result


def studio_catalog() -> Dict[str, Any]:
    """Return full machine-readable catalog of styles, palettes, page routes, icons and visuals."""
    return {
        "schema": SCHEMA,
        "styles": [
            {"id": k, "name": v["name"], "surface_philosophy": v["surface_philosophy"],
             "default_palette": v["default_palette"], "preferred_palettes": list(v["preferred_palettes"])}
            for k, v in art_director.STYLE_ARCHETYPES.items()
        ],
        "routes": list(art_director.PAGE_ROUTES),
        "themes": design_systems.list_themes(),
        "layouts": list(LAYOUTS),
        "visuals": [
            "horizontal_bars", "vertical_bars", "donut", "sparkline", "quadrant",
            "pipeline", "hub_spoke", "roadmap", "isometric_stack", "mockup",
            "terminal", "dashboard", "funnel", "radar", "before_after",
            "band_timeline", "spotlight_bars", "cinematic_trend",
            "receipt_audit", "trust_boundary", "spatial_projection", "feedback_loop",
            "protocol_sequence", "gantt_schedule", "fanout_architecture", "metric_matrix",
            "svg",
        ],
        "interactive_widgets": list(interactive_widgets.INTERACTIVE_KINDS),
        "delivery_modes": art_director.DELIVERY_MODES,
        "presentation_policy": {
            "core_thesis": "单一已验证知识源按受众生成多种可验证表达；舞台演示追求炫酷自动化动效与单键推进，不做满屏滑块的仿真实验。",
            "escalation_ladder": [
                "1. 二维清晰编辑版式优先（无须动效就能讲清时绝不强行加交互）",
                "2. 舞台 Keynote 默认用 layout='keynote_motion' + 自动演进动效（frame_scrubber 自动推轨 / mode='panorama' 60fps 真球面巡航 / before_after_slider 自动激光扫幕 / scenario_morph 自动滚动计数）",
                "3. 多滑块 param_simulator 仅在显式答疑试算（delivery_mode='qa_sandbox'）时启用",
            ],
            "anti_patterns": [
                "舞台页堆砌 >=3 个滑块（仿真实验反模式）",
                "动效画布同页塞入多张 BP 卡片挤压视觉舞台",
                "依赖外部 CDN 或由宿主自由拼接 <script>",
            ],
        },
        "icons": svg_visuals.list_icons(),
        "rhythms": ["unified", "darkroom-keynote", "gallery-light", "editorial-contrast"],
    }
