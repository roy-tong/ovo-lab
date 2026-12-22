"""Scenario-specific avant-garde page routes (Magazine TOC, Zen Vertical, Cinematic Hero, Monolith Stat, Swiss Bento, Timeline Spine).

Split from ``deck_routes.py`` to keep each route module well under 800 lines.
"""
from __future__ import annotations

from html import escape
from typing import Any, Callable, Dict, List, Optional, Sequence

from . import interactive_widgets, svg_visuals

SCENARIO_ROUTES: tuple[str, ...] = (
    "editorial_index_toc",
    "zen_vertical_cover",
    "cinematic_photo_overlay",
    "monolith_stat_hero",
    "swiss_bento_editorial",
    "editorial_timeline_spine",
)

SCENARIO_ROUTE_CSS = """
/* ROUTE 16: editorial_index_toc (Monocle / Cereal / Kinfolk Magazine Table of Contents) */
.ds-toc-grid{position:relative;z-index:1;display:grid;grid-template-columns:34fr 66fr;height:100%;min-height:0;box-sizing:border-box}
.ds-toc-left{border-right:1px solid var(--line-strong);padding:46px 38px 26px 46px;display:flex;flex-direction:column;justify-content:space-between;gap:18px;min-height:0;box-sizing:border-box}
.ds-toc-h1{margin:0;font:700 50px/1.1 var(--font-display);letter-spacing:-.035em;color:var(--ink)}
.ds-toc-h1 .ds-accent{color:var(--accent)}
.ds-toc-right{display:flex;flex-direction:column;height:100%;min-height:0;box-sizing:border-box}
.ds-toc-rows{flex:1;min-height:0;display:flex;flex-direction:column;padding:0 44px}
.ds-toc-row{flex:1;min-height:0;display:flex;align-items:center;gap:22px;border-bottom:1px solid var(--line);padding:10px 0;box-sizing:border-box}
.ds-toc-row:last-child{border-bottom:none}
.ds-toc-num{font:700 16px/1 var(--font-mono);letter-spacing:.1em;color:var(--accent);width:44px;flex:none}
.ds-toc-main{display:flex;flex-direction:column;gap:4px;flex:0 1 auto;min-width:0}
.ds-toc-t{margin:0;font:700 22px/1.22 var(--font-display);color:var(--ink)}
.ds-toc-d{margin:0;font:400 18px/1.42 var(--font-sans);color:var(--muted)}
.ds-toc-leader{flex:1;min-width:24px;height:1px;border-bottom:1px dotted var(--line-strong);align-self:center;opacity:.65}
.ds-toc-page{font:700 15px/1 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--ink);white-space:nowrap;flex:none}
/* ROUTE 17: zen_vertical_cover (Kenya Hara / Casa BRUTUS Vertical CJK Axis & Ma Negative Space) */
.ds-zen-grid{position:relative;z-index:1;display:grid;grid-template-columns:52fr 48fr;height:100%;min-height:0;box-sizing:border-box}
.ds-zen-left{border-right:1px solid var(--line);padding:48px 46px 26px 50px;display:flex;flex-direction:column;justify-content:space-between;gap:24px;min-height:0;box-sizing:border-box}
.ds-zen-lead{margin:0;font:400 21px/1.64 var(--font-sans);color:var(--ink);max-width:28em}
.ds-zen-specs{display:flex;flex-direction:column;gap:0;border-top:1px solid var(--line-strong)}
.ds-zen-spec{display:grid;grid-template-columns:140px 1fr;gap:18px;align-items:baseline;padding:13px 0;border-bottom:1px solid var(--line)}
.ds-zen-spec-k{font:600 13.5px/1.2 var(--font-mono);letter-spacing:.1em;text-transform:uppercase;color:var(--accent)}
.ds-zen-spec-v{font:500 18px/1.45 var(--font-sans);color:var(--muted)}
.ds-zen-spec-v strong{color:var(--ink);font-weight:700}
.ds-zen-right{display:flex;flex-direction:column;height:100%;min-height:0;box-sizing:border-box}
.ds-zen-stage{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;gap:34px;padding:34px 44px;box-sizing:border-box}
.ds-zen-vcol{display:flex;flex-direction:row-reverse;align-items:flex-start;gap:26px;max-height:100%}
.ds-zen-vtitle{margin:0;writing-mode:vertical-rl;text-orientation:upright;font:700 54px/1.26 var(--font-display);letter-spacing:.1em;color:var(--ink);max-height:660px}
.ds-zen-vtitle .ds-accent{color:var(--accent)}
.ds-zen-vsub{writing-mode:vertical-rl;font:400 18.5px/1.6 var(--font-sans);letter-spacing:.12em;color:var(--muted);border-right:1px solid var(--line);padding-right:18px;max-height:560px}
.ds-zen-seal{display:inline-flex;align-items:center;justify-content:center;width:36px;height:36px;border:1.5px solid var(--accent);color:var(--accent);font:700 13px/1 var(--font-mono);letter-spacing:.06em;flex:none;margin-top:4px}
.ds-zen-plate{width:270px;height:520px;border:1px solid var(--line-strong);overflow:hidden;flex:none;display:flex;align-items:center;justify-content:center}
.ds-zen-plate img{width:100%;height:100%;object-fit:cover;display:block}
.ds-zen-plate svg{width:100%;height:100%;display:block}
/* ROUTE 18: cinematic_photo_overlay (Acne Studios / Polestar / Rimowa Full-Bleed Visual Hero) */
.ds-cine-wrap{position:relative;width:100%;height:100%;background:var(--band-bg);color:var(--band-ink);overflow:hidden;box-sizing:border-box}
.ds-cine-media{position:absolute;inset:0;z-index:0}
.ds-cine-media img{width:100%;height:100%;object-fit:cover;display:block}
.ds-cine-scrim{position:absolute;inset:0;background:linear-gradient(180deg,rgba(10,10,10,.52) 0%,rgba(10,10,10,.26) 38%,rgba(10,10,10,.86) 100%)}
.ds-cine-frame{position:relative;z-index:2;height:100%;padding:34px 54px 30px;display:flex;flex-direction:column;justify-content:space-between;box-sizing:border-box;gap:20px}
.ds-cine-top{display:flex;align-items:center;justify-content:space-between;padding-bottom:14px;border-bottom:1px solid rgba(255,255,255,.24);font:600 12.5px/1 var(--font-mono);letter-spacing:.15em;text-transform:uppercase;color:var(--band-muted);flex:none}
.ds-cine-top strong{color:var(--band-ink)}
.ds-cine-mid{flex:1;min-height:0;display:grid;grid-template-columns:46fr 54fr;gap:36px;align-items:start;padding-top:12px}
.ds-cine-kicker{display:inline-flex;align-items:center;gap:10px;padding-left:14px;border-left:3px solid var(--band-accent);font:700 14px/1.2 var(--font-mono);letter-spacing:.16em;text-transform:uppercase;color:var(--band-accent)}
.ds-cine-note{margin-top:14px;font:400 19px/1.55 var(--font-sans);color:var(--band-muted);max-width:26em}
.ds-cine-right-stamp{border-left:1px solid rgba(255,255,255,.26);padding-left:24px;display:flex;flex-direction:column;gap:8px;justify-self:end;max-width:460px}
.ds-cine-right-svg{width:100%;height:100%;max-height:360px;display:flex;align-items:center;justify-content:center}
.ds-cine-right-svg svg{width:100%;max-height:100%;display:block}
.ds-cine-bottom{display:grid;grid-template-columns:58fr 42fr;gap:42px;align-items:end;padding-top:22px;border-top:1px solid rgba(255,255,255,.28);flex:none}
.ds-cine-h1{margin:0;font:700 58px/1.1 var(--font-display);letter-spacing:-.035em;color:var(--band-ink)}
.ds-cine-h1 .ds-accent{color:var(--band-accent)}
.ds-cine-lead{margin:12px 0 0;font:400 19px/1.5 var(--font-sans);color:var(--band-muted);max-width:34em}
.ds-cine-specs{border-left:1px solid rgba(255,255,255,.24);padding-left:28px;display:grid;grid-template-columns:1fr 1fr;gap:18px 24px}
.ds-cine-spec-v{font:700 36px/1.05 var(--font-display);color:var(--band-accent);letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.ds-cine-spec-l{font:600 16px/1.3 var(--font-sans);color:var(--band-ink);margin-top:4px}
.ds-cine-spec-s{font:400 15px/1.35 var(--font-sans);color:var(--band-muted);margin-top:2px}
/* ROUTE 19: monolith_stat_hero (Financial Times Weekend / Pentagram Sculptural Single-Number Billboard) */
.ds-mono-body{position:relative;z-index:1;display:flex;flex-direction:column;height:100%;min-height:0}
.ds-mono-stage{flex:1.18;min-height:0;padding:42px 48px 30px;display:grid;grid-template-columns:56fr 44fr;gap:42px;align-items:stretch;box-sizing:border-box}
.ds-mono-left{display:flex;flex-direction:column;justify-content:space-between;gap:14px}
.ds-mono-num{font:700 138px/.96 var(--font-display);letter-spacing:-.048em;color:var(--accent);font-variant-numeric:tabular-nums}
.ds-mono-num--md{font-size:104px}
.ds-mono-num--sm{font-size:78px}
.ds-mono-h1{margin:0;font:700 36px/1.18 var(--font-display);letter-spacing:-.025em;color:var(--ink)}
.ds-mono-h1 .ds-accent{color:var(--accent)}
.ds-mono-right{border-left:1px solid var(--line-strong);padding:6px 0 6px 34px;display:flex;flex-direction:column;justify-content:space-between;gap:18px}
.ds-mono-scope-k{font:700 13.5px/1.1 var(--font-mono);letter-spacing:.14em;text-transform:uppercase;color:var(--accent)}
.ds-mono-lead{margin:0;font:400 20px/1.56 var(--font-sans);color:var(--muted)}
.ds-mono-verify{padding-top:14px;border-top:1px solid var(--line);font:500 18px/1.46 var(--font-sans);color:var(--ink)}
.ds-mono-strip{flex:0.82;min-height:0;border-top:1.5px solid var(--line-strong);display:grid;padding:0 48px;box-sizing:border-box}
.ds-mono-strip--2{grid-template-columns:repeat(2,minmax(0,1fr))}
.ds-mono-strip--3{grid-template-columns:repeat(3,minmax(0,1fr))}
.ds-mono-cell{padding:24px 26px 20px;border-right:1px solid var(--line);display:flex;flex-direction:column;gap:8px;justify-content:flex-start}
.ds-mono-cell:first-child{padding-left:0}
.ds-mono-cell:last-child{border-right:none;padding-right:0}
.ds-mono-cell-k{font:700 13px/1.1 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.ds-mono-cell-v{font:700 34px/1.05 var(--font-display);color:var(--ink);font-variant-numeric:tabular-nums}
.ds-mono-cell-d{margin:0;font:400 18px/1.44 var(--font-sans);color:var(--muted)}
/* ROUTE 20: swiss_bento_editorial (Dieter Rams / Braun / Vignelli 0px Interlocking Modular Grid) */
.ds-sb-body{position:relative;z-index:1;display:flex;flex-direction:column;height:100%;min-height:0}
.ds-sb-grid{flex:1;min-height:0;display:grid;grid-template-columns:42fr 58fr;box-sizing:border-box}
.ds-sb-anchor{border-right:1px solid var(--line-strong);padding:38px 38px 28px 44px;display:flex;flex-direction:column;justify-content:space-between;gap:20px;min-height:0;box-sizing:border-box}
.ds-sb-h1{margin:0;font:700 42px/1.14 var(--font-display);letter-spacing:-.03em;color:var(--ink)}
.ds-sb-h1 .ds-accent{color:var(--accent)}
.ds-sb-hero-mod{border-top:1.5px solid var(--accent);padding-top:18px;display:flex;flex-direction:column;gap:8px}
.ds-sb-hero-val{font:700 48px/1.02 var(--font-display);color:var(--accent);letter-spacing:-.03em;font-variant-numeric:tabular-nums}
.ds-sb-right{display:flex;flex-direction:column;height:100%;min-height:0}
.ds-sb-tier{flex:1;min-height:0;display:grid;box-sizing:border-box}
.ds-sb-tier--top{grid-template-columns:1.35fr 1fr;border-bottom:1px solid var(--line-strong)}
.ds-sb-tier--bot{grid-template-columns:1fr 1.35fr}
.ds-sb-tier--full{grid-template-columns:1fr}
.ds-sb-cell{padding:28px 32px 24px;border-right:1px solid var(--line);display:flex;flex-direction:column;justify-content:space-between;gap:12px;min-height:0;box-sizing:border-box}
.ds-sb-cell:last-child{border-right:none}
.ds-sb-cell-top{display:flex;align-items:baseline;justify-content:space-between;gap:10px}
.ds-sb-idx{font:700 14px/1 var(--font-mono);letter-spacing:.1em;color:var(--accent)}
.ds-sb-kicker{font:600 13px/1 var(--font-mono);letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}
.ds-sb-val{font:700 38px/1.04 var(--font-display);color:var(--ink);font-variant-numeric:tabular-nums}
.ds-sb-t{margin:0;font:700 21px/1.26 var(--font-display);color:var(--ink)}
.ds-sb-d{margin:0;font:400 18px/1.46 var(--font-sans);color:var(--muted)}
/* ROUTE 21: editorial_timeline_spine (MoMA Exhibition Wall / Swiss Transit Horizontal Timeline) */
.ds-tl-body{position:relative;z-index:1;display:flex;flex-direction:column;height:100%;min-height:0}
.ds-tl-head{padding:36px 48px 26px;display:grid;grid-template-columns:56fr 44fr;gap:38px;align-items:end;flex:none;box-sizing:border-box}
.ds-tl-h1{margin:0;font:700 44px/1.14 var(--font-display);letter-spacing:-.03em;color:var(--ink)}
.ds-tl-h1 .ds-accent{color:var(--accent)}
.ds-tl-head-r{border-left:1px solid var(--line-strong);padding-left:26px;display:flex;flex-direction:column;gap:10px}
.ds-tl-legend{font:600 13px/1 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--accent)}
.ds-tl-main{flex:1;min-height:0;padding:0 48px 20px;display:flex;flex-direction:column;justify-content:space-between;gap:16px;box-sizing:border-box}
.ds-tl-cols{flex:1;min-height:0;display:grid;border-top:1.5px solid var(--line-strong);position:relative}
.ds-tl-cols--3{grid-template-columns:repeat(3,minmax(0,1fr))}
.ds-tl-cols--4{grid-template-columns:repeat(4,minmax(0,1fr))}
.ds-tl-cols--5{grid-template-columns:repeat(5,minmax(0,1fr))}
.ds-tl-col{position:relative;padding:28px 24px 16px 0;border-right:1px solid var(--line);display:flex;flex-direction:column;gap:12px;box-sizing:border-box}
.ds-tl-col:not(:first-child){padding-left:24px}
.ds-tl-col:last-child{border-right:none;padding-right:0}
.ds-tl-col--stagger{padding-top:54px}
.ds-tl-node{position:absolute;top:-6px;left:0;width:11px;height:11px;background:var(--bg);border:1.5px solid var(--ink);box-sizing:border-box}
.ds-tl-col:not(:first-child) .ds-tl-node{left:24px}
.ds-tl-col.is-active .ds-tl-node{background:var(--accent);border-color:var(--accent)}
.ds-tl-phase{font:700 15px/1 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--accent)}
.ds-tl-t{margin:0;font:700 21px/1.26 var(--font-display);color:var(--ink)}
.ds-tl-d{margin:0;font:400 18px/1.46 var(--font-sans);color:var(--muted)}
.ds-tl-ev{margin-top:auto;padding-top:10px;border-top:1px solid var(--line);font:600 14px/1.3 var(--font-mono);color:var(--ink)}
""".strip()


def render_scenario_route(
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

    # ── ROUTE 16: editorial_index_toc (Monocle / Cereal Magazine Table of Contents) ──
    if route == "editorial_index_toc":
        chapters = [c for c in (slide.get("chapters") or cards) if isinstance(c, dict)]
        if not chapters and kpis:
            chapters = [
                {"title": str(k.get("label") or ""), "desc": str(k.get("sub") or ""), "page": str(k.get("value") or f"P.{i:02d}")}
                for i, k in enumerate(kpis, start=1)
            ]
        rows_html: List[str] = []
        for idx, ch in enumerate(chapters[:6], start=1):
            p_ref = str(ch.get("page") or ch.get("kicker") or ch.get("foot") or f"P.{idx + 1:02d}")
            t_txt = str(ch.get("title") or ch.get("name") or "")
            d_txt = str(ch.get("desc") or ch.get("scope") or ch.get("text") or "")
            rows_html.append(
                f'<div class="ds-toc-row" data-deck-item="1">'
                f'<span class="ds-toc-num">{idx:02d}</span>'
                f'<div class="ds-toc-main"><h3 class="ds-toc-t">{escape(t_txt)}</h3>'
                + (f'<p class="ds-toc-d">{escape(d_txt)}</p>' if d_txt else "")
                + f'</div><span class="ds-toc-leader"></span><span class="ds-toc-page">{escape(p_ref)}</span></div>'
            )
        folio_txt = str(slide.get("kicker") or f"CONTENTS // {label}")
        stmt_txt = str(callout.get("text") if isinstance(callout, dict) else (callout or f"全篇共 {len(rows_html)} 个核心章节，按论证主线递进展开。"))
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg("TOC", ghost_pos="left:68px;bottom:118px", crosses=("left:calc(56px + (100% - 56px) * 0.34 - 7px);top:37px", "left:calc(56px + (100% - 56px) * 0.34 - 7px);bottom:31px"))}'
            f'{_poster_spine(brand, tag or "CONTENTS", label, total)}'
            f'<div class="ds-toc-grid">'
            f'<div class="ds-toc-left">'
            f'<div class="ds-asym-top">'
            f'<div class="ds-asym-folio" data-role="label">{escape(folio_txt)}</div>'
            f'<h1 class="ds-toc-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-asym-lead">{escape(lead)}</p>' if lead else "")
            + '</div>'
            f'<div class="ds-asym-bottom">'
            f'<div class="ds-asym-statement"><span class="ds-asym-statement-k">INDEX OVERVIEW</span><span class="ds-asym-statement-v">{escape(stmt_txt)}</span></div>'
            f'<footer class="ds-foot chrome-bottom" style="padding-top:10px"><span>{escape(source)}</span></footer>'
            f'</div></div>'
            f'<div class="ds-toc-right">'
            f'<header class="ds-poster-bar chrome-top" style="padding:0 44px"><span><span class="ds-poster-bar-accent">DIRECTORY</span> // {len(rows_html):02d} CHAPTERS</span><span>{escape(brand)}</span></header>'
            f'<div class="ds-toc-rows" data-deck-items="1">{"".join(rows_html)}</div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 44px"><span>EDITORIAL TABLE OF CONTENTS</span><span><strong>{escape(label)}</strong> / {total:02d}</span></footer>'
            f'</div></div></div></div>'
        )

    # ── ROUTE 17: zen_vertical_cover (Kenya Hara / Casa BRUTUS Vertical CJK Axis & Ma Space) ──
    if route == "zen_vertical_cover":
        vis_html = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback) if visual else ""
        spec_rows: List[str] = []
        if kpis:
            for k in kpis[:3]:
                spec_rows.append(
                    f'<div class="ds-zen-spec" data-deck-item="1">'
                    f'<span class="ds-zen-spec-k">{escape(str(k.get("label") or ""))}</span>'
                    f'<span class="ds-zen-spec-v"><strong>{escape(str(k.get("value") or ""))}</strong>'
                    + (f' · {escape(str(k.get("sub") or ""))}' if k.get("sub") else "")
                    + '</span></div>'
                )
        elif cards:
            for idx, c in enumerate(cards[:3], start=1):
                spec_rows.append(
                    f'<div class="ds-zen-spec" data-deck-item="1">'
                    f'<span class="ds-zen-spec-k">{escape(str(c.get("kicker") or f"0{idx}"))}</span>'
                    f'<span class="ds-zen-spec-v"><strong>{escape(str(c.get("title") or ""))}</strong>'
                    + (f' — {escape(str(c.get("desc") or ""))}' if c.get("desc") else "")
                    + '</span></div>'
                )
        else:
            spec_rows.append(
                f'<div class="ds-zen-spec"><span class="ds-zen-spec-k">EDITION</span>'
                f'<span class="ds-zen-spec-v"><strong>{escape(brand)}</strong> · {escape(tag or eyebrow)}</span></div>'
            )
        folio_txt = str(slide.get("kicker") or f"CHAPTER {label} // {tag or eyebrow}")
        v_sub = str(slide.get("vertical_sub") or tag or f"{brand} · 策展特辑")
        seal_txt = str(slide.get("seal") or label)
        plate_html = f'<div class="ds-zen-plate">{vis_html}</div>' if vis_html else ""
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg(label, ghost_pos="left:72px;top:170px", crosses=("left:calc(56px + (100% - 56px) * 0.52 - 7px);top:37px", "left:calc(56px + (100% - 56px) * 0.52 - 7px);bottom:31px"))}'
            f'{_poster_spine(brand, tag or "CURATORIAL", label, total)}'
            f'<div class="ds-zen-grid">'
            f'<div class="ds-zen-left">'
            f'<div style="display:flex;flex-direction:column;gap:22px">'
            f'<div class="ds-poster-kicker" data-role="label">{escape(folio_txt)}</div>'
            + (f'<p class="ds-zen-lead">{escape(lead)}</p>' if lead else f'<p class="ds-zen-lead">{escape(source)}</p>')
            + '</div>'
            f'<div style="display:flex;flex-direction:column;gap:14px;margin-top:auto">'
            f'<div class="ds-zen-specs" data-deck-items="1">{"".join(spec_rows)}</div>'
            f'<footer class="ds-foot chrome-bottom" style="padding-top:10px"><span>{escape(source)}</span></footer>'
            f'</div></div>'
            f'<div class="ds-zen-right">'
            f'<header class="ds-poster-bar chrome-top" style="padding:0 42px"><span><span class="ds-poster-bar-accent">縦組</span> · VERTICAL CURATORIAL</span><span>FOLIO {escape(label)}</span></header>'
            f'<div class="ds-zen-stage">{plate_html}'
            f'<div class="ds-zen-vcol">'
            f'<span class="ds-zen-seal" aria-hidden="true">{escape(seal_txt)}</span>'
            f'<h1 class="ds-zen-vtitle" data-role="title">{_highlight_html(title, hi)}</h1>'
            f'<div class="ds-zen-vsub">{escape(v_sub)}</div>'
            f'</div></div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 42px"><span>MA · NEGATIVE SPACE EDITION</span><span><strong>{escape(label)}</strong> / {total:02d}</span></footer>'
            f'</div></div></div></div>'
        )

    # ── ROUTE 18: cinematic_photo_overlay (Acne Studios / Polestar Full-Bleed Visual Hero) ──
    if route == "cinematic_photo_overlay":
        is_img = isinstance(visual, dict) and bool(visual.get("src") or visual.get("image")) and not interactive_widgets.is_interactive_visual(visual)
        vis_html = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback) if visual else ""
        bg_media = ""
        mid_right = ""
        if is_img:
            bg_media = f'<div class="ds-cine-media grid-bg" aria-hidden="true">{vis_html}<div class="ds-cine-scrim"></div></div>'
            mid_right = (
                f'<div class="ds-cine-right-stamp">'
                f'<span class="ds-cine-kicker">EDITION SPEC // {escape(tag or eyebrow)}</span>'
                f'<p class="ds-cine-note" style="margin-top:4px">{escape(str(callout.get("text") if isinstance(callout, dict) else (callout or source)))}</p>'
                f'</div>'
            )
        elif vis_html:
            mid_right = f'<div class="ds-cine-right-svg">{vis_html}</div>'
        else:
            mid_right = (
                f'<div class="ds-cine-right-stamp">'
                f'<span class="ds-cine-kicker">CAMPAIGN MANIFESTO</span>'
                f'<p class="ds-cine-note" style="margin-top:4px">{escape(str(callout.get("text") if isinstance(callout, dict) else (callout or source)))}</p>'
                f'</div>'
            )
        spec_cells: List[str] = []
        if kpis:
            for k in kpis[:2]:
                spec_cells.append(
                    f'<div data-deck-item="1"><div class="ds-cine-spec-v" data-role="metric">{escape(str(k.get("value") or ""))}</div>'
                    f'<div class="ds-cine-spec-l">{escape(str(k.get("label") or ""))}</div>'
                    + (f'<div class="ds-cine-spec-s">{escape(str(k.get("sub") or ""))}</div>' if k.get("sub") else "")
                    + '</div>'
                )
        elif cards:
            for c in cards[:2]:
                m_val = str(c.get("metric") or c.get("kicker") or "")
                spec_cells.append(
                    f'<div data-deck-item="1">'
                    + (f'<div class="ds-cine-spec-v" data-role="metric">{escape(m_val)}</div>' if m_val else "")
                    + f'<div class="ds-cine-spec-l">{escape(str(c.get("title") or ""))}</div>'
                    f'<div class="ds-cine-spec-s">{escape(str(c.get("desc") or ""))}</div></div>'
                )
        else:
            spec_cells.append(f'<div><div class="ds-cine-spec-l">{escape(brand)}</div><div class="ds-cine-spec-s">{escape(source)}</div></div>')
        kicker_txt = str(slide.get("kicker") or f"CAMPAIGN // {eyebrow}")
        mid_note = str(slide.get("campaign_note") or ("" if not lead else ""))
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-cine-wrap">'
            f'{bg_media}'
            f'{_poster_bg(label, ghost_pos="right:48px;top:56px", crosses=("left:46px;top:64px", "right:46px;top:64px"))}'
            f'<div class="ds-cine-frame">'
            f'<header class="ds-cine-top chrome-top"><span><strong>[{escape(label)}] {escape(brand)}</strong> // {escape(tag or eyebrow)}</span><span>FULL-BLEED CAMPAIGN · {escape(label)} / {total:02d}</span></header>'
            f'<div class="ds-cine-mid">'
            f'<div><div class="ds-cine-kicker" data-role="label">{escape(kicker_txt)}</div>'
            + (f'<p class="ds-cine-note">{escape(mid_note)}</p>' if mid_note else "")
            + f'</div>{mid_right}</div>'
            f'<div class="ds-cine-bottom">'
            f'<div><h1 class="ds-cine-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-cine-lead">{escape(lead)}</p>' if lead else "")
            + f'</div><div class="ds-cine-specs" data-deck-items="1">{"".join(spec_cells)}</div>'
            f'</div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:10px 0 0;height:auto;border-top-color:rgba(255,255,255,.2);color:var(--band-muted)"><span>{escape(source)}</span><span style="color:var(--band-ink)">FOLIO {escape(label)} / {total:02d}</span></footer>'
            f'</div></div></div>'
        )

    # ── ROUTE 19: monolith_stat_hero (Financial Times Weekend / Pentagram Single-Number Billboard) ──
    if route == "monolith_stat_hero":
        hero_kpi = kpis[0] if kpis else (
            {"value": str(cards[0].get("metric") or cards[0].get("value") or label), "label": str(cards[0].get("title") or title), "sub": str(cards[0].get("desc") or "")}
            if cards else {"value": label, "label": title, "sub": ""}
        )
        hero_val = str(hero_kpi.get("value") or "")
        num_cls = "ds-mono-num" if len(hero_val) <= 6 else ("ds-mono-num ds-mono-num--md" if len(hero_val) <= 10 else "ds-mono-num ds-mono-num--sm")
        scope_lbl = str(hero_kpi.get("label") or tag or "KEY METRIC")
        support_items = cards[:3] if (cards and kpis) else (
            [{"kicker": str(k.get("sub") or f"REF {i:02d}"), "metric": str(k.get("value") or ""), "title": str(k.get("label") or ""), "desc": str(k.get("desc") or k.get("sub") or "")} for i, k in enumerate(kpis[1:4], start=1)]
            if len(kpis) > 1 else cards[1:4]
        )
        cells_html: List[str] = []
        for idx, it in enumerate(support_items[:3], start=1):
            k_lbl = str(it.get("kicker") or f"BENCHMARK {idx:02d}")
            m_val = str(it.get("metric") or it.get("value") or "")
            t_txt = str(it.get("title") or "")
            d_txt = str(it.get("desc") or it.get("text") or "")
            cells_html.append(
                f'<div class="ds-mono-cell" data-deck-item="1">'
                f'<span class="ds-mono-cell-k">{escape(k_lbl)}</span>'
                + (f'<div class="ds-mono-cell-v" data-role="metric">{escape(m_val)}</div>' if m_val else f'<div class="ds-mono-cell-v">{escape(t_txt)}</div>')
                + (f'<p class="ds-mono-cell-d"><strong>{escape(t_txt)}</strong> · {escape(d_txt)}</p>' if (m_val and t_txt and d_txt) else f'<p class="ds-mono-cell-d">{escape(d_txt or t_txt)}</p>')
                + '</div>'
            )
        if len(cells_html) < 2:
            cells_html.append(
                f'<div class="ds-mono-cell"><span class="ds-mono-cell-k">VERIFICATION</span>'
                f'<div class="ds-mono-cell-v">{escape(brand)}</div><p class="ds-mono-cell-d">{escape(source)}</p></div>'
            )
        n_s = min(3, max(2, len(cells_html)))
        verify_txt = str(callout.get("text") if isinstance(callout, dict) else (callout or hero_kpi.get("sub") or source))
        kicker_txt = str(slide.get("kicker") or f"MONOLITH // {scope_lbl}")
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg(label, ghost_pos="right:38px;top:60px", crosses=("left:49px;top:37px", "left:calc(56px + (100% - 56px) * 0.56 - 7px);top:37px"))}'
            f'{_poster_spine(brand, tag or "PROOF STAT", label, total)}'
            f'<div class="ds-mono-body">'
            f'<header class="ds-poster-bar chrome-top" style="padding:0 48px"><span><span class="ds-poster-bar-accent">[{escape(label)}]</span> &nbsp;PROOF MONOLITH</span><span><strong>{escape(tag or brand)}</strong></span></header>'
            f'<div class="ds-mono-stage">'
            f'<div class="ds-mono-left">'
            f'<div class="ds-poster-kicker" data-role="label">{escape(kicker_txt)}</div>'
            f'<div class="{num_cls}" data-role="metric">{escape(hero_val)}</div>'
            f'<h1 class="ds-mono-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            f'</div>'
            f'<div class="ds-mono-right">'
            f'<div style="display:flex;flex-direction:column;gap:14px"><span class="ds-mono-scope-k">METRIC SCOPE // {escape(scope_lbl)}</span>'
            + (f'<p class="ds-mono-lead">{escape(lead)}</p>' if lead else "")
            + f'</div><div class="ds-mono-verify">{escape(verify_txt)}</div>'
            f'</div></div>'
            f'<div class="ds-mono-strip ds-mono-strip--{n_s}" data-deck-items="1">{"".join(cells_html[:3])}</div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 48px"><span>{escape(source)}</span><span><strong>{escape(label)}</strong> / {total:02d}</span></footer>'
            f'</div></div></div>'
        )

    # ── ROUTE 20: swiss_bento_editorial (Dieter Rams / Vignelli 0px Interlocking Modular Grid) ──
    if route == "swiss_bento_editorial":
        hero_c = slide.get("hero_card") if isinstance(slide.get("hero_card"), dict) else None
        pool = list(cards) if cards else [
            {"kicker": str(k.get("sub") or f"M{i:02d}"), "metric": str(k.get("value") or ""), "title": str(k.get("label") or ""), "desc": str(k.get("desc") or "")}
            for i, k in enumerate(kpis, start=1)
        ]
        if hero_c is None and len(pool) >= 4:
            hero_c = pool[0]
            sec_items = pool[1:5]
        else:
            sec_items = pool[:4]
        vis_html = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback) if visual else ""
        anchor_lower = ""
        if vis_html:
            anchor_lower = f'<div style="flex:1;min-height:0;display:flex;align-items:center;border-top:1px solid var(--line);padding-top:16px">{vis_html}</div>'
        elif hero_c:
            hm = str(hero_c.get("metric") or hero_c.get("value") or "")
            anchor_lower = (
                f'<div class="ds-sb-hero-mod" data-deck-item="1">'
                f'<span class="ds-sb-kicker">{escape(str(hero_c.get("kicker") or "ANCHOR MODULE"))}</span>'
                + (f'<div class="ds-sb-hero-val" data-role="metric">{escape(hm)}</div>' if hm else "")
                + f'<h3 class="ds-sb-t">{escape(str(hero_c.get("title") or ""))}</h3>'
                f'<p class="ds-sb-d">{escape(str(hero_c.get("desc") or hero_c.get("text") or ""))}</p></div>'
            )
        elif callout:
            anchor_lower = _render_takeaway(callout)

        def _sb_cell(item: Dict[str, Any], idx_num: int) -> str:
            m_val = str(item.get("metric") or item.get("value") or "")
            k_lbl = str(item.get("kicker") or f"MOD {idx_num:02d}")
            return (
                f'<div class="ds-sb-cell" data-deck-item="1">'
                f'<div class="ds-sb-cell-top"><span class="ds-sb-idx">[{idx_num:02d}]</span><span class="ds-sb-kicker">{escape(k_lbl)}</span></div>'
                f'<div style="display:flex;flex-direction:column;gap:6px">'
                + (f'<div class="ds-sb-val" data-role="metric">{escape(m_val)}</div>' if m_val else "")
                + f'<h3 class="ds-sb-t">{escape(str(item.get("title") or ""))}</h3>'
                f'<p class="ds-sb-d">{escape(str(item.get("desc") or item.get("text") or ""))}</p>'
                f'</div></div>'
            )

        top_cells = [_sb_cell(it, i) for i, it in enumerate(sec_items[:2], start=1)]
        bot_items = sec_items[2:4]
        bot_cells = [_sb_cell(it, i) for i, it in enumerate(bot_items, start=3)]
        bot_cls = "ds-sb-tier ds-sb-tier--bot" if len(bot_cells) >= 2 else "ds-sb-tier ds-sb-tier--full"
        if not bot_cells:
            bot_cells = [
                f'<div class="ds-sb-cell"><div class="ds-sb-cell-top"><span class="ds-sb-idx">[03]</span><span class="ds-sb-kicker">SUMMARY</span></div>'
                f'<p class="ds-sb-d">{escape(str(callout.get("text") if isinstance(callout, dict) else (callout or source)))}</p></div>'
            ]
        folio_txt = str(slide.get("kicker") or f"MODULAR GRID // {label}")
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg(label, ghost_pos="left:66px;bottom:86px", crosses=("left:calc(56px + (100% - 56px) * 0.42 - 7px);top:37px", "left:calc(56px + (100% - 56px) * 0.42 - 7px);top:calc(44px + (100% - 82px) * 0.5 - 7px)"))}'
            f'{_poster_spine(brand, tag or "MODULAR", label, total)}'
            f'<div class="ds-sb-body">'
            f'<header class="ds-poster-bar chrome-top" style="padding:0 44px"><span><span class="ds-poster-bar-accent">[{escape(label)}]</span> &nbsp;SWISS MODULAR BENTO</span><span><strong>{escape(brand)}</strong> · {escape(tag or "SPECIMEN")}</span></header>'
            f'<div class="ds-sb-grid" data-deck-items="1">'
            f'<div class="ds-sb-anchor">'
            f'<div style="display:flex;flex-direction:column;gap:14px">'
            f'<div class="ds-asym-folio" data-role="label">{escape(folio_txt)}</div>'
            f'<h1 class="ds-sb-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-asym-lead">{escape(lead)}</p>' if lead else "")
            + f'</div>{anchor_lower}</div>'
            f'<div class="ds-sb-right">'
            f'<div class="ds-sb-tier ds-sb-tier--top">{"".join(top_cells)}</div>'
            f'<div class="{bot_cls}">{"".join(bot_cells)}</div>'
            f'</div></div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 44px"><span>{escape(source)}</span><span><strong>{escape(label)}</strong> / {total:02d}</span></footer>'
            f'</div></div></div>'
        )

    # ── ROUTE 21: editorial_timeline_spine (MoMA Exhibition Wall / Swiss Transit Horizontal Timeline) ──
    if route == "editorial_timeline_spine":
        ms = [m for m in (slide.get("milestones") or []) if isinstance(m, dict)]
        phases = ms if ms else cards
        n_p = min(5, max(3, len(phases)))
        cols_html: List[str] = []
        for idx, ph in enumerate(phases[:5], start=1):
            st = str(ph.get("status") or "").strip().lower()
            is_act = st in ("active", "done", "current") or (not st and idx == 1)
            stagger = " ds-tl-col--stagger" if idx % 2 == 0 else ""
            act_cls = " is-active" if is_act else ""
            p_lbl = str(ph.get("phase") or ph.get("kicker") or f"PHASE {idx:02d}")
            t_txt = str(ph.get("name") or ph.get("title") or "")
            d_txt = str(ph.get("desc") or ph.get("text") or "")
            ev_txt = str(ph.get("evidence") or ph.get("foot") or ph.get("metric") or "")
            cols_html.append(
                f'<div class="ds-tl-col{stagger}{act_cls}" data-deck-item="1">'
                f'<span class="ds-tl-node" aria-hidden="true"></span>'
                f'<span class="ds-tl-phase">{escape(p_lbl)}</span>'
                f'<h3 class="ds-tl-t">{escape(t_txt)}</h3>'
                + (f'<p class="ds-tl-d">{escape(d_txt)}</p>' if d_txt else "")
                + (f'<div class="ds-tl-ev">{escape(ev_txt)}</div>' if ev_txt else "")
                + '</div>'
            )
        folio_txt = str(slide.get("kicker") or f"CHRONOLOGY // {label}")
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-poster-shell">'
            f'{_poster_bg(label, ghost_pos="right:42px;top:48px", crosses=("left:49px;top:37px", "right:41px;top:37px"))}'
            f'{_poster_spine(brand, tag or "TIMELINE", label, total)}'
            f'<div class="ds-tl-body">'
            f'<header class="ds-poster-bar chrome-top" style="padding:0 48px"><span><span class="ds-poster-bar-accent">[{escape(label)}]</span> &nbsp;EXHIBITION TIMELINE SPINE</span><span><strong>{escape(brand)}</strong> · {escape(tag or "ROADMAP")}</span></header>'
            f'<div class="ds-tl-head">'
            f'<div style="display:flex;flex-direction:column;gap:12px">'
            f'<div class="ds-poster-kicker" data-role="label">{escape(folio_txt)}</div>'
            f'<h1 class="ds-tl-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            f'</div>'
            f'<div class="ds-tl-head-r">'
            f'<span class="ds-tl-legend">■ ACTIVE / VERIFIED &nbsp;&nbsp; □ NEXT MILESTONE</span>'
            + (f'<p class="ds-asym-lead">{escape(lead)}</p>' if lead else "")
            + '</div></div>'
            f'<div class="ds-tl-main">'
            f'<div class="ds-tl-cols ds-tl-cols--{n_p}" data-deck-items="1">{"".join(cols_html)}</div>'
            + _render_takeaway(callout)
            + '</div>'
            f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 48px"><span>{escape(source)}</span><span><strong>{escape(label)}</strong> / {total:02d}</span></footer>'
            f'</div></div></div>'
        )

    return None
