"""Architectural Page-Route Renderers for Folovo Studio 3-Stage Art Director.

Replaces repetitive boxed SaaS card wireframes with 8 genuinely distinct
editorial/broadcast/atelier page design routes driven by ONE unified color family
and its same-hue tonal ladder (--band-bg, --band-ink, --wash-bg, --accent).
"""
from __future__ import annotations

from html import escape
from typing import Any, Callable, Dict, List, Optional, Sequence

from . import art_director, deck_routes_editorial, deck_routes_scenarios, interactive_widgets, svg_visuals

#: Canonical registry of all routes explicitly implemented by render_routed_slide()
SUPPORTED_ROUTES: tuple[str, ...] = (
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

ROUTE_CSS = """
.ds-slide[data-route]{padding:0}
.ds-slide[data-route] .ds-pad{padding:36px 64px 26px;height:100%;box-sizing:border-box;display:flex;flex-direction:column;gap:14px}
/* Full-bleed asymmetric split-band layout (42/58 or 37/63) */
.ds-band-shell{display:grid;height:100%;width:100%;box-sizing:border-box}
.ds-band-shell--cover{grid-template-columns:45fr 55fr}
.ds-band-shell--thesis{grid-template-columns:38fr 62fr}
.ds-band-shell--closer{grid-template-columns:42fr 58fr}
.ds-band-left{background:var(--band-bg);color:var(--band-ink);padding:40px 46px 26px 54px;display:flex;flex-direction:column;gap:14px;box-sizing:border-box;position:relative;overflow:hidden}
.ds-band-shell--thesis .ds-band-left{padding-bottom:64px}
.ds-band-left::after{content:"";position:absolute;top:0;right:0;bottom:0;width:3px;background:var(--band-accent);opacity:.65}
.ds-band-right{background:var(--bg);color:var(--ink);padding:34px 56px 26px 46px;display:flex;flex-direction:column;gap:14px;box-sizing:border-box;min-height:0}
.ds-band-eyebrow{font:700 12.5px/1.2 var(--font-mono);letter-spacing:.11em;text-transform:uppercase;color:var(--band-accent);display:flex;align-items:center;gap:8px}
.ds-band-h1{margin:0;font:700 44px/1.16 var(--font-display);letter-spacing:var(--tracking-display);color:var(--band-ink)}
.ds-band-h1--sm{font-size:35px;line-height:1.2}
.ds-band-h1 .ds-accent{color:var(--band-accent)}
.ds-band-lead{margin:0;font:400 18.5px/1.48 var(--font-sans);color:var(--band-muted)}
.ds-band-kpis{display:grid;grid-template-columns:1fr 1fr;gap:16px 24px;margin-top:auto;padding-top:18px;border-top:1px solid var(--band-line)}
.ds-band-kpi{display:flex;flex-direction:column;gap:3px;padding-top:8px;border-top:2px solid var(--band-accent)}
.ds-band-kpi-val{font:700 34px/1.08 var(--font-mono);color:var(--band-accent);letter-spacing:-.02em}
.ds-band-kpi-lbl{font:600 16px/1.3 var(--font-sans);color:var(--band-ink)}
.ds-band-kpi-sub{font:400 14.5px/1.35 var(--font-sans);color:var(--band-muted)}
.ds-band-list{display:flex;flex-direction:column;gap:0;margin-top:2px;flex:1;justify-content:center}
.ds-band-item{padding:11px 0;border-top:1px solid var(--band-line);display:flex;flex-direction:column;gap:4px}
.ds-band-item:first-child{border-top:none;padding-top:2px}
.ds-band-item-k{font:700 12px/1.2 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;color:var(--band-accent)}
.ds-band-item-t{margin:0;font:700 19.5px/1.26 var(--font-sans);color:var(--band-ink)}
.ds-band-item-d{margin:0;font:400 18px/1.42 var(--font-sans);color:var(--band-muted)}
.ds-band-note{margin-top:auto;padding:11px 15px;border-left:3px solid var(--band-accent);background:rgba(255,255,255,.06);font:500 18px/1.4 var(--font-sans);color:var(--band-ink)}
.ds-band-foot{margin-top:auto;padding-top:10px;border-top:1px solid var(--band-line);font:500 12.5px/1.2 var(--font-mono);color:var(--band-muted)}

/* Frameless stage (zero outer card boxes around SVG + hairline spotlight column) */
.ds-frameless-grid{display:grid;grid-template-columns:1.62fr 1fr;gap:0;flex:1;min-height:0;align-items:stretch}
.ds-stage-canvas{display:flex;flex-direction:column;justify-content:center;padding-right:28px;min-height:0}
.ds-stage-canvas svg{width:100%;max-height:100%;display:block}
.ds-stage-wash{background:var(--wash-bg);border-radius:var(--style-radius,4px);padding:18px 22px;display:flex;flex-direction:column;justify-content:center;min-height:0}
.ds-stage-wash svg{width:100%;max-height:100%;display:block}
.ds-spotlight-col{border-left:1px solid var(--line);padding-left:28px;display:flex;flex-direction:column;justify-content:space-between;gap:14px;min-height:0}
.ds-spot-item{display:flex;flex-direction:column;gap:6px;padding-bottom:14px;border-bottom:1px solid var(--line)}
.ds-spot-item:last-of-type{border-bottom:none;padding-bottom:0}
.ds-spot-num{font:700 44px/1.04 var(--font-mono);color:var(--accent);letter-spacing:-.025em}
.ds-spot-title{margin:0;font:700 20px/1.28 var(--font-sans);color:var(--ink)}
.ds-spot-desc{margin:0;font:400 17.5px/1.46 var(--font-sans);color:var(--muted)}

/* Hairline borderless rail & editorial columns */
.ds-rail-split{display:grid;grid-template-columns:1.34fr 1fr;gap:32px;flex:1;min-height:0;align-items:stretch}
.ds-rail-col{display:flex;flex-direction:column;justify-content:space-between;gap:10px;min-height:0}
.ds-rail-row{padding:14px 0;border-top:1px solid var(--line);display:flex;flex-direction:column;gap:5px}
.ds-rail-row:first-child{border-top:2px solid var(--accent);padding-top:12px}
.ds-rail-kicker{display:flex;align-items:center;gap:8px;font:700 13px/1.2 var(--font-mono);letter-spacing:.06em;color:var(--accent);text-transform:uppercase}
.ds-rail-title{margin:0;font:700 20px/1.28 var(--font-sans);color:var(--ink)}
.ds-rail-desc{margin:0;font:400 18px/1.45 var(--font-sans);color:var(--muted)}

/* Swiss horizontal-rule editorial table (no outer box!) */
.ds-swiss-table{width:100%;height:100%;border-collapse:collapse;font:400 18px/1.42 var(--font-sans)}
.ds-swiss-table th{text-align:left;padding:12px 14px;border-top:2px solid var(--ink);border-bottom:1.5px solid var(--line-strong);font:700 15.5px/1.28 var(--font-sans);color:var(--ink);background:transparent}
.ds-swiss-table td{padding:12px 14px;border-bottom:1px solid var(--line);color:var(--muted);vertical-align:middle}
.ds-swiss-table td:first-child{color:var(--ink);font-weight:600}
.ds-swiss-table .is-hi{background:var(--accent-soft);color:var(--accent);font-weight:700}
.ds-swiss-table th.is-hi{background:var(--accent-soft);color:var(--accent);border-top-color:var(--accent)}
.ds-table-split{display:grid;grid-template-columns:1.34fr 1fr;gap:0;flex:1;min-height:0;align-items:stretch}
.ds-table-left{padding-right:26px;display:flex;flex-direction:column;min-height:0}
.ds-table-right{border-left:1px solid var(--line);padding-left:26px;display:flex;flex-direction:column;justify-content:space-between;gap:14px;min-height:0}
.ds-table-right .ds-stage-canvas{padding-right:0;flex:1}

/* Full-bleed diagram + borderless 3-col hairline takeaway strip */
.ds-diagram-hero{flex:1.15;min-height:0;display:flex;align-items:center;justify-content:center;background:var(--wash-bg);border-radius:var(--style-radius,4px);padding:12px 18px}
.ds-diagram-hero svg{width:100%;max-height:100%;display:block}
.ds-strip-cols{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:0;border-top:1.5px solid var(--line-strong);padding-top:14px;flex:none}
.ds-strip-col{padding:0 20px;border-right:1px solid var(--line);display:flex;flex-direction:column;gap:5px}
.ds-strip-col:first-child{padding-left:0}
.ds-strip-col:last-child{border-right:none;padding-right:0}

/* Borderless editorial columns (pure argument/pillar slides) */
.ds-ed-cols{display:grid;gap:0;border-top:2px solid var(--ink);padding-top:18px;flex:1;min-height:0;align-items:start}
.ds-ed-cols--3{grid-template-columns:repeat(3,minmax(0,1fr))}
.ds-ed-cols--4{grid-template-columns:repeat(4,minmax(0,1fr))}
.ds-ed-col{padding:4px 22px;border-right:1px solid var(--line);height:100%;display:flex;flex-direction:column;gap:10px}
.ds-ed-col:first-child{padding-left:0}
.ds-ed-col:last-child{border-right:none;padding-right:0}
.ds-ed-num{font:700 34px/1 var(--font-mono);color:var(--accent);letter-spacing:-.02em}

/* Sleek inline accent bar callout (not a bulky rounded box) */
.ds-takeaway-line{display:flex;align-items:center;gap:12px;padding:11px 16px;border-left:3.5px solid var(--accent);background:var(--accent-soft);font:500 17.5px/1.38 var(--font-sans);color:var(--ink);flex:none}
.ds-takeaway-tag{font:700 13px/1 var(--font-mono);letter-spacing:.06em;color:var(--accent);white-space:nowrap;text-transform:uppercase}
/* Keynote Motion Stage (34% minimal narrative / 66% full-height cinema canvas) */
.ds-keynote-grid{display:grid;grid-template-columns:34fr 66fr;gap:42px;flex:1;min-height:0;align-items:center}
.ds-keynote-copy{display:flex;flex-direction:column;justify-content:center;gap:20px;min-height:0}
.ds-keynote-kicker{font:700 14px/1.2 var(--font-mono);letter-spacing:.14em;text-transform:uppercase;color:var(--accent)}
.ds-keynote-h1{margin:0;font:700 46px/1.15 var(--font-display);letter-spacing:-.03em;color:var(--ink)}
.ds-keynote-h1 .ds-accent{color:var(--accent)}
.ds-keynote-lead{margin:0;font:400 20px/1.6 var(--font-sans);color:var(--muted)}
.ds-keynote-stat{display:flex;flex-direction:column;gap:6px;padding:16px 0 0;border-top:1px solid var(--line)}
.ds-keynote-stat-val{font:700 44px/1.02 var(--font-mono);color:var(--accent);letter-spacing:-.03em}
.ds-keynote-stat-lbl{font:500 18px/1.38 var(--font-sans);color:var(--muted)}
.ds-keynote-stage{height:100%;max-height:660px;display:flex;flex-direction:column;justify-content:center;min-height:0}
/* Apple Keynote 4-Beat Choreographed In-Slide Builds (All 21 Routes; 100% bypassed in ?hud=0 / print / measuring) */
@keyframes dsRiseIn{0%{opacity:0;transform:translate3d(0,22px,0)}100%{opacity:1;transform:translate3d(0,0,0)}}
@keyframes dsMaskLift{0%{opacity:0;transform:translate3d(0,28px,0);clip-path:inset(0 0 100% 0)}100%{opacity:1;transform:translate3d(0,0,0);clip-path:inset(0 0 0 0)}}
@keyframes dsSpineIn{0%{opacity:0;transform:translate3d(-16px,0,0)}100%{opacity:1;transform:translate3d(0,0,0)}}
@keyframes dsStageGlide{0%{opacity:0;transform:translate3d(0,20px,0) scale(.972)}100%{opacity:1;transform:translate3d(0,0,0) scale(1)}}
@keyframes dsItemCascade{0%{opacity:0;transform:translate3d(0,22px,0) scale(.985)}100%{opacity:1;transform:translate3d(0,0,0) scale(1)}}
@keyframes dsStatPop{0%{opacity:0;transform:translate3d(0,26px,0) scale(.93)}100%{opacity:1;transform:translate3d(0,0,0) scale(1)}}
@keyframes dsGhostFloat{0%{opacity:0;transform:translate3d(0,14px,0) scale(1.04)}100%{opacity:var(--ghost-op,.048);transform:translate3d(0,0,0) scale(1)}}
@keyframes dsRuleSweep{0%{transform:scaleX(0)}100%{transform:scaleX(1)}}
/* Beat 1: Frame, Spine & Architectural Rules (0–140ms) */
.slide[data-active="true"] .ds-spine{animation:dsSpineIn .52s cubic-bezier(.16,1,.3,1) .04s both}
.slide[data-active="true"] .ds-poster-bar,.slide[data-active="true"] .ds-cine-top{animation:dsRiseIn .46s cubic-bezier(.16,1,.3,1) .05s both}
.slide[data-active="true"] .ds-ghost-num{animation:dsGhostFloat .95s cubic-bezier(.16,1,.3,1) .12s both}
/* Beat 2: Kicker, Mask-Lift Display Title & Editorial Lead (90–260ms) */
.slide[data-active="true"] :is(.ds-keynote-kicker,.ds-spread-folio,.ds-poster-kicker,.ds-asym-folio,.ds-cine-kicker,.ds-band-eyebrow,.ds-mono-scope-k,.ds-colophon-side-k){animation:dsRiseIn .52s cubic-bezier(.16,1,.3,1) .09s both}
.slide[data-active="true"] :is(.ds-h1,.ds-keynote-h1,.ds-spread-h1,.ds-poster-h1,.ds-asym-h1,.ds-colophon-h1,.ds-toc-h1,.ds-cine-h1,.ds-mono-h1,.ds-sb-h1,.ds-tl-h1,.ds-band-h1){animation:dsMaskLift .68s cubic-bezier(.16,1,.3,1) .13s both}
.slide[data-active="true"] .ds-zen-vtitle{animation:dsRiseIn .76s cubic-bezier(.16,1,.3,1) .14s both}
.slide[data-active="true"] .ds-mono-num{animation:dsStatPop .74s cubic-bezier(.16,1,.3,1) .15s both}
.slide[data-active="true"] :is(.ds-lead,.ds-keynote-lead,.ds-spread-lead,.ds-poster-lead,.ds-asym-lead,.ds-colophon-lead,.ds-zen-lead,.ds-cine-lead,.ds-mono-lead,.ds-band-lead){animation:dsRiseIn .62s cubic-bezier(.16,1,.3,1) .21s both}
/* Beat 3: Staggered 75ms Cascade on Every [data-deck-item="1"] + Keynote Step-Click Build Mode */
.slide[data-active="true"] [data-deck-item="1"]{animation:dsItemCascade .6s cubic-bezier(.16,1,.3,1) calc(.24s + var(--kn-i,0) * .075s) both}
html[data-build-mode="step"] .slide[data-active="true"] [data-deck-item="1"]{animation:none;opacity:0;transform:translate3d(0,22px,0) scale(.985);transition:opacity .5s cubic-bezier(.16,1,.3,1),transform .54s cubic-bezier(.16,1,.3,1)}
html[data-build-mode="step"] .slide[data-active="true"] [data-deck-item="1"][data-kn-built="1"]{opacity:1;transform:translate3d(0,0,0) scale(1)}
/* Beat 4: Visual / SVG / Interactive Stages & Callout Statements (200–320ms) */
.slide[data-active="true"] :is(.ds-keynote-stage,.ds-spread-stage,.ds-lookbook-stage,.ds-stage-canvas,.ds-stage-wash,.ds-diagram-hero,.ds-poster-plate-stage,.ds-cine-right-svg,.ds-zen-plate,.ds-swiss-table){animation:dsStageGlide .72s cubic-bezier(.16,1,.3,1) .20s both}
.slide[data-active="true"] :is(.ds-takeaway-line,.ds-asym-statement,.ds-mono-verify,.ds-band-note,.ds-keynote-stat){animation:dsRiseIn .62s cubic-bezier(.16,1,.3,1) .30s both}
html[data-hud="0"] .slide *:not(svg):not(svg *),html[data-measuring="1"] .slide *:not(svg):not(svg *){animation:none!important;transition:none!important;transform:none!important;clip-path:none!important}
html[data-hud="0"] .slide [data-deck-item="1"],html[data-measuring="1"] .slide [data-deck-item="1"]{opacity:1!important}
@media print,(prefers-reduced-motion:reduce){.slide *:not(svg):not(svg *){animation:none!important;transition:none!important;transform:none!important;clip-path:none!important}.slide [data-deck-item="1"]{opacity:1!important}}
/* Fashion / Architectural / Avant-Garde / Zen / Modular Press Grammar (0px hairline, matte dark, zero pills/cards) */
.ds-slide:is([data-border-mode="crop-marks"],[data-border-mode="deconstructed-index"],[data-border-mode="split-bleed"],[data-border-mode="poster-spine"],[data-border-mode="zen-ma"],[data-border-mode="bleed-frame"],[data-border-mode="modular-grid"]){background:var(--bg)!important}
.ds-slide:is([data-border-mode="crop-marks"],[data-border-mode="deconstructed-index"],[data-border-mode="split-bleed"],[data-border-mode="poster-spine"],[data-border-mode="zen-ma"],[data-border-mode="bleed-frame"],[data-border-mode="modular-grid"]) .ds-pad{padding:42px 72px 28px;gap:16px}
.ds-slide:is([data-border-mode="crop-marks"],[data-border-mode="deconstructed-index"],[data-border-mode="split-bleed"],[data-border-mode="poster-spine"],[data-border-mode="zen-ma"],[data-border-mode="bleed-frame"],[data-border-mode="modular-grid"]) .ds-dot{width:6px;height:6px;border-radius:0}
.ds-slide:is([data-border-mode="crop-marks"],[data-border-mode="deconstructed-index"],[data-border-mode="split-bleed"],[data-border-mode="poster-spine"],[data-border-mode="zen-ma"],[data-border-mode="bleed-frame"],[data-border-mode="modular-grid"]) .ds-tag{padding:4px 10px;border-radius:0;border:1px solid var(--line-strong);background:transparent;color:var(--ink);font:600 12px/1.1 var(--font-mono);letter-spacing:.1em;text-transform:uppercase}
.ds-slide:is([data-border-mode="crop-marks"],[data-border-mode="deconstructed-index"],[data-border-mode="split-bleed"],[data-border-mode="poster-spine"],[data-border-mode="zen-ma"],[data-border-mode="bleed-frame"],[data-border-mode="modular-grid"]) :is(.ds-stage-wash,.ds-diagram-hero){border-radius:0;background:transparent;border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:16px 0}
.ds-slide:is([data-border-mode="crop-marks"],[data-border-mode="deconstructed-index"],[data-border-mode="split-bleed"],[data-border-mode="poster-spine"],[data-border-mode="zen-ma"],[data-border-mode="bleed-frame"],[data-border-mode="modular-grid"]) .ds-takeaway-line{background:transparent;border-left:2px solid var(--accent);border-top:1px solid var(--line);padding:10px 0 6px 14px}
.ds-slide:is([data-border-mode="crop-marks"],[data-border-mode="deconstructed-index"],[data-border-mode="split-bleed"],[data-border-mode="poster-spine"],[data-border-mode="zen-ma"],[data-border-mode="bleed-frame"],[data-border-mode="modular-grid"]) .ds-band-left::after{width:1px;opacity:1}
/* ROUTE 10: Gallery Spread (36/64 Editorial Magazine Spread + 1px Crop-Line Stage) */
.ds-spread{display:grid;grid-template-columns:36fr 64fr;gap:48px;flex:1;min-height:0;align-items:stretch}
.ds-spread-left{display:flex;flex-direction:column;justify-content:space-between;gap:18px;padding-right:10px;min-height:0}
.ds-spread-head{display:flex;flex-direction:column;gap:14px}
.ds-spread-folio{font:600 13px/1 var(--font-mono);letter-spacing:.16em;text-transform:uppercase;color:var(--accent);display:flex;align-items:center;gap:10px}
.ds-spread-folio::after{content:"";flex:1;height:1px;background:var(--line)}
.ds-spread-h1{margin:0;font:700 42px/1.16 var(--font-display);letter-spacing:var(--tracking-display);color:var(--ink)}
.ds-spread-h1 .ds-accent{color:var(--accent)}
.ds-spread-lead{margin:0;font:400 18.5px/1.55 var(--font-sans);color:var(--muted)}
.ds-spread-notes{display:flex;flex-direction:column;gap:0;margin-top:auto}
.ds-spread-note{padding:11px 0;border-top:1px solid var(--line);display:flex;flex-direction:column;gap:4px}
.ds-spread-note:first-child{border-top:1.5px solid var(--line-strong)}
.ds-spread-note-k{font:600 12px/1.2 var(--font-mono);letter-spacing:.1em;text-transform:uppercase;color:var(--accent)}
.ds-spread-note-t{margin:0;font:700 18.5px/1.28 var(--font-sans);color:var(--ink)}
.ds-spread-note-d{margin:0;font:400 17.5px/1.44 var(--font-sans);color:var(--muted)}
.ds-spread-stage{position:relative;display:flex;flex-direction:column;justify-content:center;padding:18px 22px;border-left:1px solid var(--line);min-height:0;box-sizing:border-box}
.ds-spread-stage::before,.ds-spread-stage::after{content:"";position:absolute;width:12px;height:12px;pointer-events:none}
.ds-spread-stage::before{top:0;right:0;border-top:1px solid var(--line-strong);border-right:1px solid var(--line-strong)}
.ds-spread-stage::after{bottom:0;right:0;border-bottom:1px solid var(--line-strong);border-right:1px solid var(--line-strong)}
.ds-spread-stage svg{width:100%;max-height:100%;display:block}
.ds-spread-plate{margin-top:10px;padding-top:8px;border-top:1px solid var(--line);display:flex;justify-content:space-between;font:500 12.5px/1.2 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted);flex:none}
/* ROUTE 11: Exhibition Grid (Architectural 1px Hairline Wall, Zero Cards, Numbered Spec Index) */
.ds-exh-grid{display:grid;gap:0;border-top:1.5px solid var(--line-strong);border-bottom:1px solid var(--line);flex:0 1 auto;margin:auto 0;min-height:0;align-items:stretch}
.ds-exh-grid--2{grid-template-columns:repeat(2,minmax(0,1fr))}
.ds-exh-grid--3{grid-template-columns:repeat(3,minmax(0,1fr))}
.ds-exh-grid--4{grid-template-columns:repeat(4,minmax(0,1fr))}
.ds-exh-cell{padding:32px 26px 28px;border-right:1px solid var(--line);display:flex;flex-direction:column;justify-content:flex-start;gap:20px;min-height:0;box-sizing:border-box}
.ds-exh-cell:first-child{padding-left:0}
.ds-exh-cell:last-child{border-right:none;padding-right:0}
.ds-exh-top{display:flex;align-items:baseline;justify-content:space-between;gap:10px;padding-bottom:10px;border-bottom:1px solid var(--line)}
.ds-exh-idx{font:700 13px/1 var(--font-mono);letter-spacing:.12em;color:var(--accent)}
.ds-exh-kicker{font:600 12.5px/1.2 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.ds-exh-val{font:700 44px/1.04 var(--font-display);color:var(--ink);letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.ds-exh-val--accent{color:var(--accent)}
.ds-exh-title{margin:0;font:700 21px/1.3 var(--font-display);color:var(--ink)}
.ds-exh-desc{margin:0;font:400 18px/1.5 var(--font-sans);color:var(--muted)}
.ds-exh-foot{margin-top:14px;padding-top:10px;border-top:1px solid var(--line);font:500 13px/1.3 var(--font-mono);color:var(--muted)}
""".strip() + "\n" + deck_routes_editorial.EDITORIAL_ROUTE_CSS + "\n" + deck_routes_scenarios.SCENARIO_ROUTE_CSS


def _highlight_html(text: str, accent_phrase: str = "") -> str:
    raw = str(text or "")
    if accent_phrase and accent_phrase in raw:
        before, _, after = raw.partition(accent_phrase)
        return f'{escape(before)}<span class="ds-accent">{escape(accent_phrase)}</span>{escape(after)}'
    return escape(raw)


def _render_swiss_table(table: Dict[str, Any]) -> str:
    headers = [str(h) for h in (table.get("headers") or [])]
    rows = [r for r in (table.get("rows") or []) if isinstance(r, (list, tuple))]
    hi_col = table.get("highlight_col")
    hi_idx = int(hi_col) if isinstance(hi_col, int) else -1
    if not headers and not rows:
        return ""
    th = "".join(
        f'<th class="{"is-hi" if i == hi_idx else ""}">{escape(h)}</th>'
        for i, h in enumerate(headers)
    )
    trs = []
    for row in rows:
        tds = "".join(
            f'<td class="{"is-hi" if i == hi_idx else ""}">{escape(str(cell))}</td>'
            for i, cell in enumerate(row)
        )
        trs.append(f"<tr>{tds}</tr>")
    return f'<table class="ds-swiss-table"><thead><tr>{th}</tr></thead><tbody>{"".join(trs)}</tbody></table>'


def _render_takeaway(callout: Any) -> str:
    if not callout:
        return ""
    if isinstance(callout, dict):
        badge = str(callout.get("badge") or callout.get("label") or "核心判断")
        text = str(callout.get("text") or callout.get("body") or "")
    else:
        badge, text = "核心判断", str(callout)
    if not text.strip():
        return ""
    return (
        f'<div class="ds-takeaway-line"><span class="ds-takeaway-tag">{escape(badge)}</span>'
        f'<span>{escape(text)}</span></div>'
    )


def _render_svg_frameless(
    visual: Optional[Dict[str, Any]],
    colors: Dict[str, str],
    chart_series: Sequence[str],
    *,
    media_fallback: Callable[[Dict[str, Any]], str],
) -> str:
    if not isinstance(visual, dict) or not visual:
        return ""
    if interactive_widgets.is_interactive_visual(visual):
        return media_fallback(visual)
    if visual.get("src") or visual.get("image"):
        return media_fallback(visual)
    return svg_visuals.render_visual_spec(visual, colors, chart_series)


def _head_bar(brand: str, eyebrow: str, tag: str) -> str:
    left = f'<div class="ds-brand"><span class="ds-dot"></span>{escape(brand)}'
    if eyebrow:
        left += f' <span class="ds-eyebrow">· {escape(eyebrow)}</span>'
    left += "</div>"
    right = f'<span class="ds-tag">{escape(tag)}</span>' if tag else ""
    return f'<header class="ds-head chrome-top">{left}{right}</header>'


def _foot_bar(source: str, label: str, total: int) -> str:
    return (
        f'<footer class="ds-foot chrome-bottom">'
        f'<span>{escape(source)}</span>'
        f'<span class="ds-folio">{escape(label)} / {total:02d}</span>'
        f'</footer>'
    )


def _title_hdr(title: str, lead: str = "", highlight: str = "") -> str:
    lead_html = f'<p class="ds-lead">{escape(lead)}</p>' if lead else ""
    return (
        f'<div class="ds-title-wrap">'
        f'<h1 class="ds-h1" data-role="title">{_highlight_html(title, highlight)}</h1>'
        f'{lead_html}</div>'
    )


def _poster_spine(brand: str, tag: str, label: str, total: int) -> str:
    mid = escape(tag or "MONOGRAPH")
    return (
        f'<aside class="ds-spine chrome-top" aria-hidden="true">'
        f'<div class="ds-spine-top"><span class="ds-spine-mark"></span><span class="ds-spine-txt">{escape(brand)}</span></div>'
        f'<span class="ds-spine-rule"></span>'
        f'<span class="ds-spine-mid">{mid}</span>'
        f'<span class="ds-spine-rule"></span>'
        f'<span class="ds-spine-folio">{escape(label)} / {total:02d}</span>'
        f'</aside>'
    )


def _poster_bg(ghost: str = "", *, ghost_pos: str = "right:34px;top:46px", crosses: Sequence[str] = ()) -> str:
    cross_html = "".join(f'<span class="ds-cross" style="{pos}"></span>' for pos in crosses)
    ghost_html = f'<span class="ds-ghost-num" style="{ghost_pos}">{escape(ghost)}</span>' if ghost else ""
    return f'<div class="ds-poster-bg grid-bg" aria-hidden="true"><div class="ds-poster-grain"></div>{ghost_html}{cross_html}</div>'


def render_routed_slide(
    route: str,
    slide: Dict[str, Any],
    *,
    brand: str,
    label: str,
    total: int,
    source: str,
    polarity: str,
    colors: Dict[str, str],
    chart_series: Sequence[str],
    media_fallback: Callable[[Dict[str, Any]], str],
    style_id: str = "",
    border_mode: str = "",
    frameless: bool = False,
) -> str:
    """Render one full 16:9 slide HTML using the chosen architectural page route."""
    slide_attrs = (
        f' data-polarity="{escape(polarity)}" data-route="{escape(route)}"'
        + (f' data-style="{escape(style_id)}"' if style_id else "")
        + (f' data-border-mode="{escape(border_mode)}"' if border_mode else "")
        + (' data-frameless="1"' if frameless else "")
    )
    eyebrow = str(slide.get("eyebrow") or f"{label}")
    tag = str(slide.get("tag") or "")
    title = str(slide.get("title") or "")
    lead = str(slide.get("lead") or slide.get("subtitle") or "")
    hi = str(slide.get("highlight") or "")
    cards = [c for c in (slide.get("cards") or []) if isinstance(c, dict)]
    kpis = [k for k in (slide.get("kpis") or []) if isinstance(k, dict)]
    visual = slide.get("visual") if isinstance(slide.get("visual"), dict) else (
        slide.get("interactive") if isinstance(slide.get("interactive"), dict) else (
            slide.get("left_visual") if isinstance(slide.get("left_visual"), dict) else None
        )
    )
    right_visual = slide.get("right_visual") if isinstance(slide.get("right_visual"), dict) else None
    table = slide.get("table") if isinstance(slide.get("table"), dict) else None
    callout = slide.get("callout")

    helpers = {
        "highlight_html": _highlight_html,
        "render_takeaway": _render_takeaway,
        "render_svg_frameless": _render_svg_frameless,
        "poster_spine": _poster_spine,
        "poster_bg": _poster_bg,
    }
    if route in deck_routes_editorial.EDITORIAL_ROUTES:
        out = deck_routes_editorial.render_editorial_route(
            route, slide, slide_attrs=slide_attrs, brand=brand, eyebrow=eyebrow, tag=tag,
            title=title, lead=lead, hi=hi, label=label, total=total, source=source,
            cards=cards, kpis=kpis, visual=visual, callout=callout, colors=colors,
            chart_series=chart_series, media_fallback=media_fallback, helpers=helpers,
        )
        if out is not None:
            return out
    if route in deck_routes_scenarios.SCENARIO_ROUTES:
        out = deck_routes_scenarios.render_scenario_route(
            route, slide, slide_attrs=slide_attrs, brand=brand, eyebrow=eyebrow, tag=tag,
            title=title, lead=lead, hi=hi, label=label, total=total, source=source,
            cards=cards, kpis=kpis, visual=visual, callout=callout, colors=colors,
            chart_series=chart_series, media_fallback=media_fallback, helpers=helpers,
        )
        if out is not None:
            return out

    # ── ROUTE 1: split_band_cover ────────────────────────────────────────
    if route == "split_band_cover":
        kpi_html = ""
        if kpis:
            items = []
            for k in kpis[:4]:
                items.append(
                    f'<div class="ds-band-kpi" data-deck-item="1">'
                    f'<div class="ds-band-kpi-val" data-role="metric">{escape(str(k.get("value") or ""))}</div>'
                    f'<div class="ds-band-kpi-lbl">{escape(str(k.get("label") or ""))}</div>'
                    + (f'<div class="ds-band-kpi-sub">{escape(str(k.get("sub") or ""))}</div>' if k.get("sub") else "")
                    + "</div>"
                )
            kpi_html = f'<div class="ds-band-kpis" data-deck-items="1">{"".join(items)}</div>'
        vis_svg = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
        top_r = f'<div style="display:flex;justify-content:flex-end;align-items:center;padding-bottom:8px;border-bottom:1px solid var(--line)" class="chrome-top"><span class="ds-tag">{escape(tag or brand)}</span></div>'
        left = (
            f'<div class="ds-band-left">'
            f'<div class="ds-band-eyebrow"><span class="ds-dot" style="background:var(--band-accent)"></span>{escape(brand)} · {escape(eyebrow)}</div>'
            f'<h1 class="ds-band-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-band-lead">{escape(lead)}</p>' if lead else "")
            + kpi_html
            + f'<footer class="ds-band-foot chrome-bottom">{escape(source)}</footer>'
            f'</div>'
        )
        right = (
            f'<div class="ds-band-right">{top_r}'
            f'<div class="ds-stage-canvas" style="flex:1;padding-right:0">{vis_svg}</div>'
            f'<footer class="ds-foot chrome-bottom" style="justify-content:flex-end"><span class="ds-folio">{escape(label)} / {total:02d}</span></footer>'
            f'</div>'
        )
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-band-shell ds-band-shell--cover">{left}{right}</div></div>'
        )

    # ── ROUTE 2: color_band_thesis (38% solid tonal left rail + 62% unboxed diagram) ──
    if route == "color_band_thesis":
        band_items = []
        for idx, c in enumerate(cards[:3], start=1):
            kicker = str(c.get("kicker") or f"{idx:02d}")
            band_items.append(
                f'<div class="ds-band-item" data-deck-item="1">'
                f'<div class="ds-band-item-k">{escape(kicker)}</div>'
                f'<h3 class="ds-band-item-t">{escape(str(c.get("title") or ""))}</h3>'
                f'<p class="ds-band-item-d">{escape(str(c.get("desc") or c.get("text") or ""))}</p>'
                f'</div>'
            )
        note_html = ""
        if callout:
            c_txt = str(callout.get("text") or callout.get("body") or "") if isinstance(callout, dict) else str(callout)
            if c_txt:
                note_html = f'<div class="ds-band-note">{escape(c_txt)}</div>'
        vis_svg = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
        top_r = (
            f'<div style="display:flex;justify-content:space-between;align-items:center;padding-bottom:10px;border-bottom:1px solid var(--line)" class="chrome-top">'
            f'<span class="ds-eyebrow">{escape(eyebrow)}</span>'
            + (f'<span class="ds-tag">{escape(tag)}</span>' if tag else "")
            + "</div>"
        )
        left = (
            f'<div class="ds-band-left">'
            f'<div class="ds-band-eyebrow"><span class="ds-dot" style="background:var(--band-accent)"></span>{escape(brand)}</div>'
            f'<h1 class="ds-band-h1 ds-band-h1--sm" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-band-lead">{escape(lead)}</p>' if lead else "")
            + f'<div class="ds-band-list" data-deck-items="1">{"".join(band_items)}</div>'
            + note_html
            + f'</div>'
        )
        right = (
            f'<div class="ds-band-right">{top_r}'
            f'<div class="ds-stage-canvas" style="flex:1;padding-right:0">{vis_svg}</div>'
            f'{_foot_bar(source, label, total)}'
            f'</div>'
        )
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-band-shell ds-band-shell--thesis">{left}{right}</div></div>'
        )

    # ── ROUTE 3: manifesto_closer (42% signature tonal left + right verification matrix/gauge) ──
    if route == "manifesto_closer":
        boundary_txt = str(slide.get("boundary") or "")
        if not boundary_txt and isinstance(callout, dict):
            boundary_txt = str(callout.get("text") or "")
        left = (
            f'<div class="ds-band-left">'
            f'<div class="ds-band-eyebrow"><span class="ds-dot" style="background:var(--band-accent)"></span>{escape(brand)} · {escape(eyebrow)}</div>'
            f'<h1 class="ds-band-h1 ds-band-h1--sm" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-band-lead">{escape(lead)}</p>' if lead else "")
            + (f'<div class="ds-band-note" style="margin-top:auto"><strong>证据边界：</strong>{escape(boundary_txt)}</div>' if boundary_txt else "")
            + f'<footer class="ds-band-foot chrome-bottom">{escape(source)}</footer>'
            f'</div>'
        )
        right_parts: List[str] = []
        if table:
            right_parts.append(f'<div style="flex:none">{_render_swiss_table(table)}</div>')
        if visual:
            vis_svg = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
            right_parts.append(f'<div class="ds-stage-canvas" style="flex:1;padding-right:0">{vis_svg}</div>')
        elif cards:
            rows = []
            for idx, c in enumerate(cards[:3], start=1):
                rows.append(
                    f'<div class="ds-rail-row" data-deck-item="1">'
                    f'<div class="ds-rail-kicker">{escape(str(c.get("kicker") or f"0{idx}"))}</div>'
                    f'<h3 class="ds-rail-title">{escape(str(c.get("title") or ""))}</h3>'
                    f'<p class="ds-rail-desc">{escape(str(c.get("desc") or ""))}</p></div>'
                )
            right_parts.append(f'<div class="ds-rail-col" data-deck-items="1">{"".join(rows)}</div>')
        top_r = f'<div style="display:flex;justify-content:flex-end;align-items:center;padding-bottom:8px;border-bottom:1px solid var(--line)" class="chrome-top"><span class="ds-tag">{escape(tag or "证据边界与止损")}</span></div>'
        right = (
            f'<div class="ds-band-right">{top_r}'
            f'<div style="flex:1;min-height:0;display:flex;flex-direction:column;gap:14px;justify-content:space-between">{"".join(right_parts)}</div>'
            f'<footer class="ds-foot chrome-bottom" style="justify-content:flex-end"><span class="ds-folio">{escape(label)} / {total:02d}</span></footer>'
            f'</div>'
        )
        return (
            f'<div class="ds-slide"{slide_attrs}>'
            f'<div class="ds-band-shell ds-band-shell--closer">{left}{right}</div></div>'
        )

    # ── ROUTE 4: frameless_stage (zero boxed cards, vertical hairline spotlight column) ──
    if route == "frameless_stage":
        left_svg = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
        if right_visual:
            right_svg = _render_svg_frameless(right_visual, colors, chart_series, media_fallback=media_fallback)
            right_html = f'<div class="ds-spotlight-col"><div class="ds-stage-canvas" style="padding-right:0;flex:1">{right_svg}</div></div>'
        else:
            spots = []
            for idx, c in enumerate(cards[:3], start=1):
                m_val = str(c.get("metric") or c.get("value") or "")
                spots.append(
                    f'<div class="ds-spot-item" data-deck-item="1">'
                    f'<div class="ds-rail-kicker">{escape(str(c.get("kicker") or f"0{idx}"))}</div>'
                    + (f'<div class="ds-spot-num" data-role="metric">{escape(m_val)}</div>' if m_val else "")
                    + f'<h3 class="ds-spot-title">{escape(str(c.get("title") or ""))}</h3>'
                    f'<p class="ds-spot-desc">{escape(str(c.get("desc") or c.get("text") or ""))}</p>'
                    f'</div>'
                )
            right_html = (
                f'<div class="ds-spotlight-col" data-deck-items="1">'
                f'<div style="display:flex;flex-direction:column;gap:14px;flex:1;justify-content:center">{"".join(spots)}</div>'
                + _render_takeaway(callout)
                + '</div>'
            )
        body = (
            _title_hdr(title, lead, hi)
            + f'<div class="ds-main"><div class="ds-frameless-grid"><div class="ds-stage-canvas">{left_svg}</div>{right_html}</div></div>'
        )

    # ── ROUTE 5: editorial_table_split (Swiss horizontal-rule table + unboxed right SVG) ──
    elif route == "editorial_table_split":
        tbl_html = _render_swiss_table(table or {})
        vis_svg = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
        body = (
            _title_hdr(title, lead, hi)
            + f'<div class="ds-main"><div class="ds-table-split">'
            f'<div class="ds-table-left">{tbl_html}</div>'
            f'<div class="ds-table-right"><div class="ds-stage-canvas">{vis_svg}</div>{_render_takeaway(callout)}</div>'
            f'</div></div>'
        )

    # ── ROUTE 6: full_bleed_diagram (wide unboxed graphic + bottom 3-col hairline rail) ──
    elif route == "full_bleed_diagram":
        vis_svg = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
        if not vis_svg and slide.get("milestones"):
            vis_svg = svg_visuals.svg_roadmap_timeline(slide["milestones"], colors)
        cols = []
        for idx, c in enumerate(cards[:3], start=1):
            cols.append(
                f'<div class="ds-strip-col" data-deck-item="1">'
                f'<div class="ds-rail-kicker">{escape(str(c.get("kicker") or f"0{idx}"))}</div>'
                f'<h3 class="ds-rail-title" style="font-size:19.5px">{escape(str(c.get("title") or ""))}</h3>'
                f'<p class="ds-rail-desc" style="font-size:18px">{escape(str(c.get("desc") or c.get("text") or ""))}</p>'
                f'</div>'
            )
        body = (
            _title_hdr(title, lead, hi)
            + f'<div class="ds-main">'
            f'<div class="ds-diagram-hero">{vis_svg}</div>'
            + (f'<div class="ds-strip-cols" data-deck-items="1">{"".join(cols)}</div>' if cols else "")
            + _render_takeaway(callout)
            + '</div>'
        )

    # ── ROUTE 7: editorial_columns (borderless Swiss magazine columns) ──
    elif route == "editorial_columns":
        n_cols = 4 if len(cards) >= 4 else 3
        cols = []
        for idx, c in enumerate(cards[:n_cols], start=1):
            cols.append(
                f'<div class="ds-ed-col" data-deck-item="1">'
                f'<div class="ds-ed-num">{idx:02d}</div>'
                f'<div class="ds-rail-kicker">{escape(str(c.get("kicker") or ""))}</div>'
                f'<h3 class="ds-rail-title">{escape(str(c.get("title") or ""))}</h3>'
                f'<p class="ds-rail-desc">{escape(str(c.get("desc") or c.get("text") or ""))}</p>'
                f'</div>'
            )
        body = (
            _title_hdr(title, lead, hi)
            + f'<div class="ds-main"><div class="ds-ed-cols ds-ed-cols--{n_cols}" data-deck-items="1">{"".join(cols)}</div>'
            + _render_takeaway(callout)
            + '</div>'
        )

    # ── ROUTE 9: keynote_motion (Apple/Linear-style 34/66 minimal cinema stage) ──
    elif route == "keynote_motion":
        vis_html = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
        stat_html = ""
        if kpis:
            k0 = kpis[0]
            stat_html = (
                f'<div class="ds-keynote-stat">'
                f'<div class="ds-keynote-stat-val" data-role="metric">{escape(str(k0.get("value") or ""))}</div>'
                f'<div class="ds-keynote-stat-lbl">{escape(str(k0.get("label") or ""))}'
                + (f' · {escape(str(k0.get("sub") or ""))}' if k0.get("sub") else "")
                + '</div></div>'
            )
        elif callout:
            stat_html = _render_takeaway(callout)
        kicker_txt = str(slide.get("kicker") or tag or f"CHAPTER {label}")
        body = (
            f'<div class="ds-main"><div class="ds-keynote-grid">'
            f'<div class="ds-keynote-copy">'
            f'<div class="ds-keynote-kicker" data-role="label">{escape(kicker_txt)}</div>'
            f'<h1 class="ds-keynote-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-keynote-lead">{escape(lead)}</p>' if lead else "")
            + f'{stat_html}</div>'
            f'<div class="ds-keynote-stage">{vis_html}</div>'
            f'</div></div>'
        )

    # ── ROUTE 10: gallery_spread (Fashion/Architectural 36/64 Magazine Spread + 1px Crop Stage) ──
    elif route == "gallery_spread":
        vis_html = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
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
        folio_txt = str(slide.get("kicker") or f"PLATE {label}")
        is_inter = interactive_widgets.is_interactive_visual(visual)
        plate_caption = str(
            slide.get("plate_caption")
            or ("" if is_inter else (visual.get("caption") if isinstance(visual, dict) else ""))
            or f"FIG. {label} · {tag or brand}"
        )
        if border_mode in art_director.EDITORIAL_BORDER_MODES:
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
                f'<header class="ds-poster-bar chrome-top" style="padding:0 38px"><span><span class="ds-poster-bar-accent">PLATE {escape(label)}</span></span><span>{escape(plate_caption)}</span></header>'
                f'<div class="ds-lookbook-stage">{vis_html}</div>'
                f'<footer class="ds-poster-foot chrome-bottom" style="padding:0 38px"><span>GALLERY EDITION · {escape(brand)}</span><span><strong>{escape(label)}</strong> / {total:02d}</span></footer>'
                f'</div></div></div></div>'
            )
        body = (
            f'<div class="ds-main"><div class="ds-spread">'
            f'<div class="ds-spread-left">'
            f'<div class="ds-spread-head">'
            f'<div class="ds-spread-folio" data-role="label">{escape(folio_txt)}</div>'
            f'<h1 class="ds-spread-h1" data-role="title">{_highlight_html(title, hi)}</h1>'
            + (f'<p class="ds-spread-lead">{escape(lead)}</p>' if lead else "")
            + '</div>'
            + (f'<div class="ds-spread-notes" data-deck-items="1">{"".join(notes_html)}</div>' if notes_html else _render_takeaway(callout))
            + '</div>'
            f'<div class="ds-spread-stage"><div style="flex:1;min-height:0;display:flex;flex-direction:column;justify-content:center">{vis_html}</div>'
            f'<div class="ds-spread-plate"><span>{escape(plate_caption)}</span><span>{escape(label)} / {total:02d}</span></div></div>'
            f'</div></div>'
        )

    # ── ROUTE 11: exhibition_grid (Architectural 1px Hairline Wall, Zero Cards, Numbered Spec Index) ──
    elif route == "exhibition_grid":
        items = cards if cards else [
            {"kicker": str(k.get("sub") or ""), "metric": str(k.get("value") or ""), "title": str(k.get("label") or ""), "desc": str(k.get("desc") or "")}
            for k in kpis
        ]
        n_cols = min(4, max(2, len(items)))
        cells: List[str] = []
        for idx, item in enumerate(items[:n_cols], start=1):
            m_val = str(item.get("metric") or item.get("value") or "")
            k_txt = str(item.get("kicker") or f"SPEC {idx:02d}")
            foot_txt = str(item.get("foot") or item.get("source") or "")
            val_cls = "ds-exh-val ds-exh-val--accent" if (idx == 1 or item.get("highlight")) else "ds-exh-val"
            cells.append(
                f'<div class="ds-exh-cell" data-deck-item="1">'
                f'<div class="ds-exh-top"><span class="ds-exh-idx">[{idx:02d}]</span><span class="ds-exh-kicker">{escape(k_txt)}</span></div>'
                f'<div style="display:flex;flex-direction:column;gap:10px">'
                + (f'<div class="{val_cls}" data-role="metric">{escape(m_val)}</div>' if m_val else "")
                + f'<h3 class="ds-exh-title">{escape(str(item.get("title") or ""))}</h3>'
                f'<p class="ds-exh-desc">{escape(str(item.get("desc") or item.get("text") or ""))}</p>'
                f'</div>'
                + (f'<div class="ds-exh-foot">{escape(foot_txt)}</div>' if foot_txt else "")
                + '</div>'
            )
        body = (
            _title_hdr(title, lead, hi)
            + f'<div class="ds-main"><div class="ds-exh-grid ds-exh-grid--{n_cols}" data-deck-items="1">{"".join(cells)}</div>'
            + _render_takeaway(callout)
            + '</div>'
        )

    # ── ROUTE 8 (default): big_stat_canvas (soft tonal wash stage + hairline editorial rail) ──
    else:
        vis_svg = _render_svg_frameless(visual, colors, chart_series, media_fallback=media_fallback)
        rows = []
        for idx, c in enumerate(cards[:3], start=1):
            ico = svg_visuals.render_icon(str(c.get("icon") or "layers"), size=18)
            rows.append(
                f'<div class="ds-rail-row" data-deck-item="1">'
                f'<div class="ds-rail-kicker">{ico}<span>{escape(str(c.get("kicker") or f"0{idx}"))}</span></div>'
                f'<h3 class="ds-rail-title">{escape(str(c.get("title") or ""))}</h3>'
                f'<p class="ds-rail-desc">{escape(str(c.get("desc") or c.get("text") or ""))}</p>'
                f'</div>'
            )
        body = (
            _title_hdr(title, lead, hi)
            + f'<div class="ds-main"><div class="ds-rail-split">'
            f'<div class="ds-stage-wash">{vis_svg}</div>'
            f'<div class="ds-rail-col" data-deck-items="1"><div>{"".join(rows)}</div>{_render_takeaway(callout)}</div>'
            f'</div></div>'
        )

    return (
        f'<div class="ds-slide"{slide_attrs}>'
        f'<div class="ds-pad">{_head_bar(brand, eyebrow, tag)}{body}{_foot_bar(source, label, total)}</div></div>'
    )
