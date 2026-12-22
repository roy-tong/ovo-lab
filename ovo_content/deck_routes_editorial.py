"""Avant-garde fashion poster, broadsheet, lookbook bleed & colophon page routes.

Split from ``deck_routes.py`` to keep each route module well under 800 lines
with zero shared-state drift.
"""
from __future__ import annotations

from html import escape
from typing import Any, Callable, Dict, List, Optional, Sequence

from . import interactive_widgets, svg_visuals

EDITORIAL_ROUTES: tuple[str, ...] = (
    "poster_manifesto_cover",
    "editorial_asymmetry",
    "lookbook_bleed",
    "colophon_poster",
)

EDITORIAL_ROUTE_CSS = """
/* ═══════════════════════════════════════════════════════════════════════════
   2026 AVANT-GARDE FASHION POSTER / LOOKBOOK / SWISS BROADSHEET SYSTEM
   Zero corporate top bar, vertical rotated book spine, + registration crosshairs,
   tactile micro-paper grain, oversized ghost numerals, edge-to-edge bleed.
   ═══════════════════════════════════════════════════════════════════════════ */
.ds-poster-shell{position:relative;display:grid;grid-template-columns:56px 1fr;width:100%;height:100%;box-sizing:border-box;overflow:hidden;z-index:1}
.ds-poster-bg{position:absolute;inset:0;pointer-events:none;overflow:hidden;z-index:0}
.ds-poster-grain{position:absolute;inset:0;opacity:.038;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='g'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.82' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23g)'/%3E%3C/svg%3E");background-size:180px 180px}
.ds-slide[data-polarity="dark"] .ds-poster-grain{opacity:.055}
.ds-ghost-num{position:absolute;font:700 264px/.78 var(--font-display);letter-spacing:-.06em;color:var(--ink);opacity:.048;user-select:none;font-variant-numeric:tabular-nums}
.ds-slide[data-polarity="dark"] .ds-ghost-num{--ghost-op:.065;opacity:.065}
.ds-cross{position:absolute;width:15px;height:15px;pointer-events:none}
.ds-cross::before,.ds-cross::after{content:"";position:absolute;background:var(--line-strong)}
.ds-cross::before{left:7px;top:0;width:1px;height:15px}
.ds-cross::after{top:7px;left:0;height:1px;width:15px}
.ds-spine{position:relative;z-index:2;border-right:1px solid var(--line-strong);display:flex;flex-direction:column;align-items:center;justify-content:space-between;padding:22px 0;box-sizing:border-box;height:100%}
.ds-spine-top{display:flex;flex-direction:column;align-items:center;gap:14px}
.ds-spine-mark{width:8px;height:8px;background:var(--accent);flex:none}
.ds-spine-txt{writing-mode:vertical-rl;transform:rotate(180deg);font:700 11.5px/1 var(--font-mono);letter-spacing:.22em;text-transform:uppercase;color:var(--ink);white-space:nowrap}
.ds-spine-mid{writing-mode:vertical-rl;transform:rotate(180deg);font:500 11px/1 var(--font-mono);letter-spacing:.18em;text-transform:uppercase;color:var(--muted);white-space:nowrap}
.ds-spine-rule{width:1px;flex:1;min-height:24px;max-height:110px;background:var(--line);margin:10px 0}
.ds-spine-folio{writing-mode:vertical-rl;transform:rotate(180deg);font:700 12px/1 var(--font-mono);letter-spacing:.14em;color:var(--accent);white-space:nowrap}
.ds-poster-bar{position:relative;z-index:2;height:44px;padding:0 44px;border-bottom:1px solid var(--line-strong);display:flex;align-items:center;justify-content:space-between;font:600 12px/1 var(--font-mono);letter-spacing:.14em;text-transform:uppercase;color:var(--muted);flex:none;box-sizing:border-box}
.ds-poster-bar strong{color:var(--ink);font-weight:700}
.ds-poster-bar-accent{color:var(--accent);font-weight:700}
.ds-poster-foot{position:relative;z-index:2;height:38px;padding:0 44px;border-top:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;font:500 12px/1 var(--font-mono);letter-spacing:.08em;color:var(--muted);flex:none;box-sizing:border-box}
.ds-poster-foot strong{color:var(--ink)}
/* ROUTE 12: poster_manifesto_cover */
.ds-poster-body{position:relative;z-index:1;display:flex;flex-direction:column;height:100%;min-height:0}
.ds-poster-hero{flex:1;min-height:0;display:flex;flex-direction:column;justify-content:space-between;padding:46px 56px 34px 48px;box-sizing:border-box;position:relative;z-index:2}
.ds-poster-hero--split{display:grid;grid-template-columns:55fr 45fr;padding:0;gap:0}
.ds-poster-hero-left{padding:46px 44px 36px 48px;display:flex;flex-direction:column;justify-content:space-between;gap:22px;min-height:0;box-sizing:border-box}
.ds-poster-hero-right{border-left:1px solid var(--line-strong);display:flex;flex-direction:column;min-height:0;box-sizing:border-box}
.ds-poster-plate-hdr{height:38px;padding:0 26px;border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;font:600 11.5px/1 var(--font-mono);letter-spacing:.14em;text-transform:uppercase;color:var(--muted);flex:none}
.ds-poster-plate-stage{flex:1;min-height:0;padding:22px 28px;display:flex;align-items:center;justify-content:center}
.ds-poster-plate-stage svg{width:100%;max-height:100%;display:block}
.ds-poster-kicker{display:inline-flex;align-items:center;gap:12px;font:700 13.5px/1.1 var(--font-mono);letter-spacing:.16em;text-transform:uppercase;color:var(--accent);padding-left:14px;border-left:3px solid var(--accent)}
.ds-poster-h1{margin:0;font:700 76px/1.06 var(--font-display);letter-spacing:-.038em;color:var(--ink);max-width:14.5em}
.ds-poster-h1--split{font-size:60px;line-height:1.09;max-width:12.5em}
.ds-poster-h1 .ds-accent{color:var(--accent)}
.ds-poster-offset{display:grid;grid-template-columns:36fr 64fr;gap:40px;align-items:end;padding-top:22px;border-top:1px solid var(--line)}
.ds-poster-meta{display:flex;flex-direction:column;gap:6px;font:600 14px/1.4 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.ds-poster-meta strong{color:var(--ink);font-size:15px}
.ds-poster-lead{margin:0;font:400 20px/1.54 var(--font-sans);color:var(--muted);max-width:34em}
.ds-poster-kpis{position:relative;z-index:2;border-top:1.5px solid var(--line-strong);display:grid;padding:0 44px;flex:none}
.ds-poster-kpis--2{grid-template-columns:repeat(2,minmax(0,1fr))}
.ds-poster-kpis--3{grid-template-columns:repeat(3,minmax(0,1fr))}
.ds-poster-kpis--4{grid-template-columns:repeat(4,minmax(0,1fr))}
.ds-poster-kpi{padding:18px 24px 20px;border-right:1px solid var(--line);display:flex;flex-direction:column;gap:5px}
.ds-poster-kpi:first-child{padding-left:0}
.ds-poster-kpi:last-child{border-right:none;padding-right:0}
.ds-poster-kpi-top{display:flex;align-items:center;justify-content:space-between;font:600 13px/1.2 var(--font-mono);letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}
.ds-poster-kpi-idx{color:var(--accent);font-weight:700}
.ds-poster-kpi-val{font:700 38px/1.04 var(--font-display);letter-spacing:-.025em;color:var(--ink);font-variant-numeric:tabular-nums}
.ds-poster-kpi:first-child .ds-poster-kpi-val{color:var(--accent)}
.ds-poster-kpi-sub{font:400 16px/1.38 var(--font-sans);color:var(--muted)}
/* ROUTE 13: editorial_asymmetry (40/60 Thesis + Staggered Horizontal Swiss Broadsheet Ledger) */
.ds-asym-grid{position:relative;z-index:1;display:grid;grid-template-columns:39fr 61fr;height:100%;min-height:0;box-sizing:border-box}
.ds-asym-left{border-right:1px solid var(--line-strong);padding:44px 40px 26px 46px;display:flex;flex-direction:column;justify-content:space-between;gap:20px;min-height:0;box-sizing:border-box;position:relative}
.ds-asym-top{display:flex;flex-direction:column;gap:16px}
.ds-asym-folio{font:700 13px/1 var(--font-mono);letter-spacing:.16em;text-transform:uppercase;color:var(--accent);display:flex;align-items:center;gap:12px}
.ds-asym-folio::after{content:"";flex:1;height:1px;background:var(--line-strong)}
.ds-asym-h1{margin:0;font:700 46px/1.12 var(--font-display);letter-spacing:-.032em;color:var(--ink)}
.ds-asym-h1 .ds-accent{color:var(--accent)}
.ds-asym-lead{margin:0;font:400 19px/1.54 var(--font-sans);color:var(--muted)}
.ds-asym-bottom{display:flex;flex-direction:column;gap:14px;margin-top:auto}
.ds-asym-statement{padding:14px 0 4px 16px;border-left:2.5px solid var(--accent);border-top:1px solid var(--line);display:flex;flex-direction:column;gap:5px}
.ds-asym-statement-k{font:700 12.5px/1 var(--font-mono);letter-spacing:.14em;text-transform:uppercase;color:var(--accent)}
.ds-asym-statement-v{font:500 18px/1.46 var(--font-sans);color:var(--ink)}
.ds-asym-right{display:flex;flex-direction:column;height:100%;min-height:0;box-sizing:border-box}
.ds-asym-rows{flex:1;min-height:0;display:flex;flex-direction:column;padding:0 42px}
.ds-asym-row{flex:1;min-height:0;display:grid;grid-template-columns:52px 178px 1fr;gap:20px;align-items:center;border-bottom:1px solid var(--line);padding:12px 0;box-sizing:border-box}
.ds-asym-row--nometric{grid-template-columns:52px 1fr}
.ds-asym-row:last-child{border-bottom:none}
.ds-asym-row--stagger{padding-left:24px;position:relative}
.ds-asym-row--stagger::before{content:"";position:absolute;left:0;top:24%;bottom:24%;width:2px;background:var(--line-strong)}
.ds-asym-idx{font:700 15px/1 var(--font-mono);letter-spacing:.1em;color:var(--accent)}
.ds-asym-stat{display:flex;flex-direction:column;gap:4px}
.ds-asym-val{font:700 40px/1.02 var(--font-display);letter-spacing:-.025em;color:var(--ink);font-variant-numeric:tabular-nums}
.ds-asym-row:first-child .ds-asym-val{color:var(--accent)}
.ds-asym-kicker{font:600 13px/1.2 var(--font-mono);letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}
.ds-asym-copy{display:flex;flex-direction:column;gap:5px;min-width:0}
.ds-asym-title{margin:0;font:700 22px/1.24 var(--font-display);color:var(--ink)}
.ds-asym-desc{margin:0;font:400 18px/1.46 var(--font-sans);color:var(--muted)}
/* ROUTE 14: lookbook_bleed (True Edge-to-Edge Full-Bleed Fashion Lookbook Spread) */
.ds-lookbook-grid{position:relative;z-index:1;display:grid;grid-template-columns:37fr 63fr;height:100%;min-height:0;box-sizing:border-box}
.ds-lookbook-left{border-right:1px solid var(--line-strong);padding:44px 36px 26px 42px;display:flex;flex-direction:column;justify-content:space-between;gap:18px;min-height:0;box-sizing:border-box;position:relative}
.ds-lookbook-left .ds-spread-h1{font-size:38px;line-height:1.18}
.ds-lookbook-right{display:flex;flex-direction:column;height:100%;min-height:0;padding:0;box-sizing:border-box;position:relative}
.ds-lookbook-stage{flex:1;min-height:0;display:flex;flex-direction:column;justify-content:center;padding:24px 38px;box-sizing:border-box}
.ds-lookbook-stage--flush{padding:0}
.ds-lookbook-stage--flush .ovo-ba-stage,.ds-lookbook-stage--flush .ovo-scrub-stage{border:none!important}
.ds-lookbook-stage--img{padding:0}
.ds-lookbook-stage--img img{width:100%;height:100%;object-fit:cover;display:block}
.ds-lookbook-stage svg{width:100%;max-height:100%;display:block}
/* ROUTE 15: colophon_poster (Giant Manifesto + Asymmetric Right Edition Note + Print-Book Colophon Finale) */
.ds-colophon-body{position:relative;z-index:1;display:flex;flex-direction:column;height:100%;min-height:0}
.ds-colophon-top{flex:1.12;min-height:0;padding:52px 48px 36px 48px;display:grid;grid-template-columns:62fr 38fr;gap:42px;align-items:stretch;position:relative;z-index:2;box-sizing:border-box}
.ds-colophon-main{display:flex;flex-direction:column;justify-content:space-between;gap:18px}
.ds-colophon-h1{margin:0;font:700 64px/1.1 var(--font-display);letter-spacing:-.035em;color:var(--ink)}
.ds-colophon-h1 .ds-accent{color:var(--accent)}
.ds-colophon-side{border-left:1px solid var(--line-strong);padding:4px 0 4px 28px;display:flex;flex-direction:column;gap:16px;justify-content:space-between}
.ds-colophon-side-k{font:700 13.5px/1.1 var(--font-mono);letter-spacing:.14em;text-transform:uppercase;color:var(--accent)}
.ds-colophon-lead{margin:0;font:400 19.5px/1.56 var(--font-sans);color:var(--muted)}
.ds-colophon-side-meta{padding-top:12px;border-top:1px solid var(--line);font:600 14px/1.3 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;color:var(--ink)}
.ds-colophon-grid{position:relative;z-index:2;flex:0.82;min-height:0;border-top:1.5px solid var(--line-strong);display:grid;padding:0 48px;box-sizing:border-box}
.ds-colophon-grid--2{grid-template-columns:repeat(2,minmax(0,1fr))}
.ds-colophon-grid--3{grid-template-columns:repeat(3,minmax(0,1fr))}
.ds-colophon-grid--4{grid-template-columns:repeat(4,minmax(0,1fr))}
.ds-colophon-col{padding:26px 26px 22px;border-right:1px solid var(--line);display:flex;flex-direction:column;justify-content:flex-start;gap:10px;min-height:0;box-sizing:border-box}
.ds-colophon-col:first-child{padding-left:0}
.ds-colophon-col:last-child{border-right:none;padding-right:0}
.ds-colophon-col--boundary{border-top:2px solid var(--accent);margin-top:-1.5px}
.ds-colophon-k{font:700 13px/1.1 var(--font-mono);letter-spacing:.14em;text-transform:uppercase;color:var(--accent)}
.ds-colophon-t{margin:0;font:700 21px/1.28 var(--font-display);color:var(--ink)}
.ds-colophon-d{margin:0;font:400 18px/1.48 var(--font-sans);color:var(--muted)}
""".strip()


def render_editorial_route(
    route: str,
    slide: Dict[str, Any],
    *,
    slide_attrs: str,
    brand: str,
    eyebrow: str,
    tag: str,
    title: str,
    lead: str,
    hi: str,
    label: str,
    total: int,
    source: str,
    cards: List[Dict[str, Any]],
    kpis: List[Dict[str, Any]],
    visual: Optional[Dict[str, Any]],
    callout: Any,
    colors: Dict[str, str],
    chart_series: Sequence[str],
    media_fallback: Callable[[Dict[str, Any]], str],
    helpers: Dict[str, Callable[..., Any]],
) -> Optional[str]:
    _highlight_html = helpers["highlight_html"]
    _render_takeaway = helpers["render_takeaway"]
    _render_svg_frameless = helpers["render_svg_frameless"]
    _poster_spine = helpers["poster_spine"]
    _poster_bg = helpers["poster_bg"]

    # ── ROUTE 12: poster_manifesto_cover (Fashion Magazine / Exhibition Poster Cover) ──
    if route == "poster_manifesto_cover":
        has_vis = bool(visual)
        vis_html = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback) if has_vis else ""
        kicker_txt = str(slide.get("kicker") or eyebrow or f"ISSUE {label}")
        top_bar = (
            f'<header class="ds-poster-bar chrome-top">'
            f'<span><span class="ds-poster-bar-accent">[{escape(label)}]</span> &nbsp;{escape(brand)} · {escape(eyebrow)}</span>'
            f'<span><strong>{escape(tag or "EDITION 2026")}</strong> &nbsp;//&nbsp; {escape(label)} OF {total:02d}</span>'
            f'</header>'
        )
        if has_vis and vis_html:
            plate_title = str(slide.get("plate_caption") or (visual.get("caption") if isinstance(visual, dict) else "") or f"PLATE {label} // {tag or brand}")
            hero_html = (
                f'<div class="ds-poster-hero ds-poster-hero--split">'
                f'<div class="ds-poster-hero-left">'
                f'<div style="display:flex;flex-direction:column;gap:20px">'
                f'<div class="ds-poster-kicker" data-role="label">{escape(kicker_txt)}</div>'
                f'<h1 class="ds-poster-h1 ds-poster-h1--split" data-role="title">{_highlight_html(title, hi)}</h1>'
                f'</div>'
                + (f'<p class="ds-poster-lead" style="border-top:1px solid var(--line);padding-top:18px">{escape(lead)}</p>' if lead else "")
                + '</div>'
                f'<div class="ds-poster-hero-right">'
                f'<div class="ds-poster-plate-hdr chrome-top"><span>FIG. {escape(label)}</span><span>{escape(plate_title)}</span></div>'
                f'<div class="ds-poster-plate-stage">{vis_html}</div>'
                f'</div>'
                f'</div>'
            )
            crosses = ("left:49px;top:37px", "left:calc(56px + (100% - 56px) * 0.55 - 7px);top:37px")
            ghost_pos = "left:76px;bottom:140px"
        else:
            hero_html = (
                f'<div class="ds-poster-hero">'
                f'<div style="display:flex;flex-direction:column;gap:22px">'
                f'<div class="ds-poster-kicker" data-role="label">{escape(kicker_txt)}</div>'
                f'<h1 class="ds-poster-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
                f'</div>'
                f'<div class="ds-poster-offset">'
                f'<div class="ds-poster-meta"><strong>{escape(brand)}</strong><span>{escape(tag or "EDITORIAL MONOGRAPH")}</span></div>'
                + (f'<p class="ds-poster-lead">{escape(lead)}</p>' if lead else f'<p class="ds-poster-lead">{escape(source)}</p>')
                + '</div>'
                f'</div>'
            )
            crosses = ("left:49px;top:37px", "right:37px;top:37px")
            ghost_pos = "right:44px;top:64px"

        kpi_strip = ""
        if kpis:
            n_k = min(4, max(2, len(kpis)))
            cells = []
            for idx, k in enumerate(kpis[:4], start=1):
                cells.append(
                    f'<div class="ds-poster-kpi" data-deck-item="1">'
                    f'<div class="ds-poster-kpi-top"><span>{escape(str(k.get("label") or ""))}</span><span class="ds-poster-kpi-idx">[{idx:02d}]</span></div>'
                    f'<div class="ds-poster-kpi-val" data-role="metric">{escape(str(k.get("value") or ""))}</div>'
                    + (f'<div class="ds-poster-kpi-sub">{escape(str(k.get("sub") or ""))}</div>' if k.get("sub") else "")
                    + '</div>'
                )
            kpi_strip = f'<div class="ds-poster-kpis ds-poster-kpis--{n_k}" data-deck-items="1">{"".join(cells)}</div>'

        foot_bar = (
            f'<footer class="ds-poster-foot chrome-bottom">'
            f'<span>{escape(source)}</span>'
            f'<span><strong>FOLIO {escape(label)}</strong> / {total:02d}</span>'
            f'</footer>'
        )
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg(label, ghost_pos=ghost_pos, crosses=crosses)}'
            f'{_poster_spine(brand, tag or eyebrow, label, total)}'
            f'<div class="ds-poster-body">{top_bar}{hero_html}{kpi_strip}{foot_bar}</div>'
            f'</div></div>'
        )

    # ── ROUTE 13: editorial_asymmetry (40/60 Thesis + Staggered Horizontal Swiss Broadsheet) ──
    if route == "editorial_asymmetry":
        items = cards if cards else [
            {"kicker": str(k.get("sub") or ""), "metric": str(k.get("value") or ""), "title": str(k.get("label") or ""), "desc": str(k.get("desc") or "")}
            for k in kpis
        ]
        has_any_metric = any(str(it.get("metric") or it.get("value") or "").strip() for it in items[:4])
        row_htmls: List[str] = []
        for idx, it in enumerate(items[:4], start=1):
            m_val = str(it.get("metric") or it.get("value") or "").strip()
            k_txt = str(it.get("kicker") or f"SPEC {idx:02d}").strip()
            t_txt = str(it.get("title") or "").strip()
            d_txt = str(it.get("desc") or it.get("text") or "").strip()
            stagger = " ds-asym-row--stagger" if idx % 2 == 0 else ""
            if has_any_metric:
                row_htmls.append(
                    f'<div class="ds-asym-row{stagger}" data-deck-item="1">'
                    f'<span class="ds-asym-idx">[{idx:02d}]</span>'
                    f'<div class="ds-asym-stat">'
                    + (f'<div class="ds-asym-val" data-role="metric">{escape(m_val)}</div>' if m_val else f'<div class="ds-asym-val">—</div>')
                    + f'<span class="ds-asym-kicker">{escape(k_txt)}</span></div>'
                    f'<div class="ds-asym-copy"><h3 class="ds-asym-title">{escape(t_txt)}</h3>'
                    + (f'<p class="ds-asym-desc">{escape(d_txt)}</p>' if d_txt else "")
                    + '</div></div>'
                )
            else:
                row_htmls.append(
                    f'<div class="ds-asym-row ds-asym-row--nometric{stagger}" data-deck-item="1">'
                    f'<span class="ds-asym-idx">[{idx:02d}]</span>'
                    f'<div class="ds-asym-copy"><span class="ds-asym-kicker">{escape(k_txt)}</span>'
                    f'<h3 class="ds-asym-title">{escape(t_txt)}</h3>'
                    + (f'<p class="ds-asym-desc">{escape(d_txt)}</p>' if d_txt else "")
                    + '</div></div>'
                )
        stmt_badge = "CORE THESIS"
        stmt_text = ""
        if isinstance(callout, dict):
            stmt_badge = str(callout.get("badge") or callout.get("label") or "CORE THESIS")
            stmt_text = str(callout.get("text") or callout.get("body") or "")
        elif isinstance(callout, str) and callout.strip():
            stmt_text = callout.strip()
        elif cards and kpis:
            k0 = kpis[0]
            stmt_badge = str(k0.get("label") or "KEY METRIC")
            stmt_text = f'{k0.get("value") or ""} · {k0.get("sub") or ""}'.strip(" ·")
        statement_html = (
            f'<div class="ds-asym-statement">'
            f'<span class="ds-asym-statement-k">{escape(stmt_badge)}</span>'
            f'<span class="ds-asym-statement-v">{escape(stmt_text)}</span>'
            f'</div>'
        ) if stmt_text else ""
        folio_txt = str(slide.get("kicker") or f"SECTION {label} // {tag or eyebrow}")
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg(label, ghost_pos="left:68px;bottom:108px", crosses=("left:calc(56px + (100% - 56px) * 0.39 - 7px);top:37px", "left:calc(56px + (100% - 56px) * 0.39 - 7px);bottom:31px"))}'
            f'{_poster_spine(brand, tag or eyebrow, label, total)}'
            f'<div class="ds-asym-grid">'
            f'<div class="ds-asym-left">'
            f'<div class="ds-asym-top">'
            f'<div class="ds-asym-folio" data-role="label">{escape(folio_txt)}</div>'
            f'<h1 class="ds-asym-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-asym-lead">{escape(lead)}</p>' if lead else "")
            + '</div>'
            f'<div class="ds-asym-bottom">{statement_html}'
            f'<footer class="ds-foot chrome-bottom" style="padding-top:10px"><span>{escape(source)}</span></footer>'
            f'</div></div>'
            f'<div class="ds-asym-right">'
            f'<header class="ds-poster-bar chrome-top" style="padding:0 42px"><span><span class="ds-poster-bar-accent">INDEX</span> // {len(row_htmls):02d} ENTRIES</span><span>{escape(brand)} SPECIMEN</span></header>'
            f'<div class="ds-asym-rows" data-deck-items="1">{"".join(row_htmls)}</div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 42px"><span>ASYMMETRIC BROADSHEET</span><span><strong>{escape(label)}</strong> / {total:02d}</span></footer>'
            f'</div></div></div></div>'
        )

    # ── ROUTE 14: lookbook_bleed (True Edge-to-Edge Full-Bleed Fashion Lookbook Spread) ──
    if route == "lookbook_bleed":
        vis_html = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
        is_pure_img = isinstance(visual, dict) and bool(visual.get("src") or visual.get("image")) and not interactive_widgets.is_interactive_visual(visual)
        notes_html: List[str] = []
        if cards:
            for idx, c in enumerate(cards[:3], start=1):
                m_val = str(c.get("metric") or c.get("value") or "")
                k_lbl = str(c.get("kicker") or f"[{idx:02d}]")
                notes_html.append(
                    f'<div class="ds-spread-note" data-deck-item="1">'
                    f'<div class="ds-spread-note-k">{escape(k_lbl)}'
                    + (f' · <span data-role="metric">{escape(m_val)}</span>' if m_val else "")
                    + '</div>'
                    f'<h3 class="ds-spread-note-t">{escape(str(c.get("title") or ""))}</h3>'
                    f'<p class="ds-spread-note-d">{escape(str(c.get("desc") or c.get("text") or ""))}</p>'
                    f'</div>'
                )
        elif kpis:
            for idx, k in enumerate(kpis[:2], start=1):
                notes_html.append(
                    f'<div class="ds-spread-note" data-deck-item="1">'
                    f'<div class="ds-spread-note-k">[{idx:02d}] {escape(str(k.get("label") or ""))}</div>'
                    f'<div class="ds-exh-val ds-exh-val--accent" data-role="metric">{escape(str(k.get("value") or ""))}</div>'
                    + (f'<p class="ds-spread-note-d">{escape(str(k.get("sub") or ""))}</p>' if k.get("sub") else "")
                    + '</div>'
                )
        folio_txt = str(slide.get("kicker") or f"PLATE {label} // {tag or eyebrow}")
        is_inter = interactive_widgets.is_interactive_visual(visual)
        wkind = interactive_widgets.normalize_widget_kind(visual) if is_inter else ""
        plate_caption = str(
            slide.get("plate_caption")
            or ("" if is_inter else (visual.get("caption") if isinstance(visual, dict) else ""))
            or f"LOOKBOOK PLATE · {tag or brand}"
        )
        if is_pure_img:
            stage_cls = "ds-lookbook-stage ds-lookbook-stage--img"
        elif wkind in ("before_after_slider", "frame_scrubber"):
            stage_cls = "ds-lookbook-stage ds-lookbook-stage--flush"
        else:
            stage_cls = "ds-lookbook-stage"
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg(label, ghost_pos="left:66px;bottom:140px", crosses=("left:calc(56px + (100% - 56px) * 0.37 - 7px);top:37px", "left:calc(56px + (100% - 56px) * 0.37 - 7px);bottom:31px"))}'
            f'{_poster_spine(brand, tag or eyebrow, label, total)}'
            f'<div class="ds-lookbook-grid">'
            f'<div class="ds-lookbook-left">'
            f'<div class="ds-spread-head">'
            f'<div class="ds-spread-folio" data-role="label">{escape(folio_txt)}</div>'
            f'<h1 class="ds-spread-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-spread-lead">{escape(lead)}</p>' if lead else "")
            + '</div>'
            f'<div style="display:flex;flex-direction:column;gap:12px;margin-top:auto">'
            + (f'<div class="ds-spread-notes" data-deck-items="1">{"".join(notes_html)}</div>' if notes_html else _render_takeaway(callout))
            + f'<footer class="ds-foot chrome-bottom" style="padding-top:10px"><span>{escape(source)}</span></footer>'
            f'</div></div>'
            f'<div class="ds-lookbook-right">'
            f'<header class="ds-poster-bar chrome-top" style="padding:0 34px"><span><span class="ds-poster-bar-accent">FIG. {escape(label)}</span></span><span>{escape(plate_caption)}</span></header>'
            f'<div class="{stage_cls}">{vis_html}</div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 34px"><span>FULL-BLEED EDITION · {escape(brand)}</span><span><strong>{escape(label)}</strong> / {total:02d}</span></footer>'
            f'</div></div></div></div>'
        )

    # ── ROUTE 15: colophon_poster (Giant Manifesto + Print-Book Colophon Finale) ──
    if route == "colophon_poster":
        boundary = str(slide.get("boundary") or "").strip()
        cols: List[str] = []
        src_items = cards[:3] if cards else [
            {"kicker": f"[{i:02d}]", "title": str(k.get("label") or ""), "metric": str(k.get("value") or ""), "desc": str(k.get("sub") or "")}
            for i, k in enumerate(kpis[:3], start=1)
        ]
        for idx, it in enumerate(src_items, start=1):
            k_lbl = str(it.get("kicker") or f"NEXT {idx:02d}")
            m_val = str(it.get("metric") or it.get("value") or "")
            cols.append(
                f'<div class="ds-colophon-col" data-deck-item="1">'
                f'<div class="ds-colophon-k">{escape(k_lbl)}'
                + (f' · <span data-role="metric">{escape(m_val)}</span>' if m_val else "")
                + '</div>'
                f'<h3 class="ds-colophon-t">{escape(str(it.get("title") or ""))}</h3>'
                f'<p class="ds-colophon-d">{escape(str(it.get("desc") or it.get("text") or ""))}</p>'
                f'</div>'
            )
        if not cols:
            cols.append(
                f'<div class="ds-colophon-col" data-deck-item="1">'
                f'<div class="ds-colophon-k">EDITION // {escape(brand)}</div>'
                f'<h3 class="ds-colophon-t">{escape(tag or eyebrow or "FINAL EDITION")}</h3>'
                f'<p class="ds-colophon-d">{escape(source)}</p>'
                f'</div>'
            )
        if boundary:
            cols.append(
                f'<div class="ds-colophon-col ds-colophon-col--boundary" data-deck-item="1">'
                f'<div class="ds-colophon-k">BOUNDARY // 证据边界</div>'
                f'<h3 class="ds-colophon-t">核验与人工目检</h3>'
                f'<p class="ds-colophon-d">{escape(boundary)}</p>'
                f'</div>'
            )
        elif callout:
            c_txt = str(callout.get("text") if isinstance(callout, dict) else callout)
            c_lbl = str(callout.get("badge") if isinstance(callout, dict) else "NEXT STEP")
            cols.append(
                f'<div class="ds-colophon-col ds-colophon-col--boundary" data-deck-item="1">'
                f'<div class="ds-colophon-k">{escape(c_lbl)}</div>'
                f'<p class="ds-colophon-d" style="color:var(--ink);font-weight:500">{escape(c_txt)}</p>'
                f'</div>'
            )
        n_c = min(4, max(2, len(cols)))
        kicker_txt = str(slide.get("kicker") or f"COLOPHON // {label}")
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg("END", ghost_pos="right:42px;top:68px", crosses=("left:49px;top:37px", "right:41px;top:37px"))}'
            f'{_poster_spine(brand, "COLOPHON", label, total)}'
            f'<div class="ds-colophon-body">'
            f'<header class="ds-poster-bar chrome-top" style="padding:0 48px"><span><span class="ds-poster-bar-accent">[END]</span> &nbsp;{escape(kicker_txt)}</span><span><strong>{escape(brand)}</strong> · {escape(tag or "FINALE")}</span></header>'
            f'<div class="ds-colophon-top">'
            f'<div class="ds-colophon-main">'
            f'<div class="ds-poster-kicker" data-role="label">{escape(kicker_txt)}</div>'
            f'<h1 class="ds-colophon-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            f'</div>'
            f'<div class="ds-colophon-side">'
            f'<div class="ds-colophon-side-k">EDITION NOTE // {escape(tag or "FINALE")}</div>'
            + (f'<p class="ds-colophon-lead">{escape(lead)}</p>' if lead else f'<p class="ds-colophon-lead">{escape(source)}</p>')
            + f'<div class="ds-colophon-side-meta">{escape(brand)} · FOLIO {escape(label)} / {total:02d}</div>'
            f'</div>'
            f'</div>'
            f'<div class="ds-colophon-grid ds-colophon-grid--{n_c}" data-deck-items="1">{"".join(cols[:4])}</div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 48px"><span>{escape(source)}</span><span>EDITION <strong>{escape(label)}</strong> / {total:02d}</span></footer>'
            f'</div></div></div>'
        )

    return None
