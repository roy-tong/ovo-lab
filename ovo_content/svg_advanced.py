"""Advanced procedural SVG visuals & restrained presentation motion for OVO decks.

Adds five high-density visual primitives on top of ``svg_visuals``:
1. ``svg_isometric_stack`` — 3D isometric layered architecture diagram
2. ``svg_mockup_frame`` — crisp vector Terminal / SaaS Dashboard mockup
3. ``svg_funnel_chart`` — tapered conversion/filtering funnel with rate pills
4. ``svg_radar_chart`` — multi-axis competitive radar/spider comparison
5. ``svg_before_after`` — visual contrast diagram with center delta badge

Also provides ``SVG_MOTION_CSS``: tasteful entrance & pulse animations for HTML
presentation that freeze cleanly at final state under ``@media print`` and
``prefers-reduced-motion``, and support deterministic time scrubbing for GIF/MP4.
"""
from __future__ import annotations

import math
from html import escape
from typing import Any, Dict, List, Sequence

SVG_MOTION_CSS = """
@keyframes dsGrowX{from{transform:scaleX(0);opacity:.35}to{transform:scaleX(1);opacity:1}}
@keyframes dsGrowY{from{transform:scaleY(0);opacity:.35}to{transform:scaleY(1);opacity:1}}
@keyframes dsFadeUp{from{transform:translateY(10px);opacity:0}to{transform:translateY(0);opacity:1}}
@keyframes dsDraw{from{stroke-dashoffset:1200}to{stroke-dashoffset:0}}
@keyframes dsPulse{0%,100%{opacity:.22;transform:scale(1)}50%{opacity:.52;transform:scale(1.08)}}
@keyframes dsFlowDash{from{stroke-dashoffset:44}to{stroke-dashoffset:0}}
.ds-anim-bar{transform-box:fill-box;transform-origin:left center;animation:dsGrowX .68s cubic-bezier(.22,1,.36,1) both}
.ds-anim-vbar{transform-box:fill-box;transform-origin:center bottom;animation:dsGrowY .68s cubic-bezier(.22,1,.36,1) both}
.ds-anim-rise{animation:dsFadeUp .55s cubic-bezier(.22,1,.36,1) both}
.ds-anim-draw{stroke-dasharray:1200;animation:dsDraw 1.05s cubic-bezier(.22,1,.36,1) both}
.ds-anim-pulse{transform-box:fill-box;transform-origin:center;animation:dsPulse 2.4s ease-in-out infinite}
.ds-anim-flow{animation:dsFlowDash 1.6s linear infinite}
html[data-hud="0"] .ds-anim-bar,html[data-hud="0"] .ds-anim-vbar,html[data-hud="0"] .ds-anim-rise,html[data-hud="0"] .ds-anim-draw,html[data-hud="0"] .ds-anim-pulse,html[data-hud="0"] .ds-anim-flow{
  animation:none!important;opacity:1!important;transform:none!important;stroke-dashoffset:0!important
}
@media print,(prefers-reduced-motion:reduce){
  .ds-anim-bar,.ds-anim-vbar,.ds-anim-rise,.ds-anim-draw,.ds-anim-pulse,.ds-anim-flow{
    animation:none!important;opacity:1!important;transform:none!important;stroke-dashoffset:0!important
  }
}
""".strip()


def _c(colors: Dict[str, str], key: str, fallback: str) -> str:
    return str(colors.get(key) or fallback)


def _series_color(colors: Dict[str, str], series: Sequence[str], idx: int) -> str:
    if series:
        return str(series[idx % len(series)])
    return _c(colors, "accent" if idx % 2 == 0 else "accent_2", "#1D4ED8")


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def svg_isometric_stack(
    layers: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 860,
    height: int = 410,
) -> str:
    """Isometric 3D architectural stack with shaded facets and right-side callouts."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#1D4ED8")
    surface = _c(colors, "surface", "#FFFFFF")
    surface_2 = _c(colors, "surface_2", "#E8E5DC")
    line = _c(colors, "line", "#CFD3DA")
    rows = [r for r in layers if isinstance(r, dict)][:5]
    if not rows:
        return ""
    n = len(rows)
    cx = 230.0
    dx, dy = 148.0, 44.0
    thick = 22.0
    step_y = min(74.0, (height - 120.0) / float(max(1, n - 1))) if n > 1 else 0.0
    top_y = 66.0 if n >= 4 else 92.0
    elems: List[str] = []
    # Draw bottom-to-top so upper slabs overlap lower slabs naturally in 3D space.
    for idx in range(n - 1, -1, -1):
        row = rows[idx]
        y0 = top_y + idx * step_y
        hi = bool(row.get("highlight") or (idx == 0 and not any(r.get("highlight") for r in rows)))
        col = accent if hi else _series_color(colors, chart_series, idx)
        top_fill = col if hi else surface
        left_fill = col if hi else surface_2
        right_fill = col if hi else line
        top_op = "0.92" if hi else "1"
        left_op = "0.72" if hi else "0.95"
        right_op = "0.52" if hi else "0.85"
        delay = f"{(n - 1 - idx) * 0.1:.2f}s"

        # Diamond vertices: N, E, S, W
        nx, ny = cx, y0 - dy
        ex, ey = cx + dx, y0
        sx, sy = cx, y0 + dy
        wx, wy = cx - dx, y0
        elems.append(f'<g class="ds-anim-rise" style="animation-delay:{delay}">')
        # Left extruded face (W -> S -> S+t -> W+t)
        elems.append(
            f'<polygon points="{wx:.1f},{wy:.1f} {sx:.1f},{sy:.1f} {sx:.1f},{sy + thick:.1f} {wx:.1f},{wy + thick:.1f}" '
            f'fill="{escape(left_fill)}" opacity="{left_op}" stroke="{escape(col)}" stroke-width="1.2"/>'
        )
        # Right extruded face (S -> E -> E+t -> S+t)
        elems.append(
            f'<polygon points="{sx:.1f},{sy:.1f} {ex:.1f},{ey:.1f} {ex:.1f},{ey + thick:.1f} {sx:.1f},{sy + thick:.1f}" '
            f'fill="{escape(right_fill)}" opacity="{right_op}" stroke="{escape(col)}" stroke-width="1.2"/>'
        )
        # Top diamond face
        elems.append(
            f'<polygon points="{nx:.1f},{ny:.1f} {ex:.1f},{ey:.1f} {sx:.1f},{sy:.1f} {wx:.1f},{wy:.1f}" '
            f'fill="{escape(top_fill)}" opacity="{top_op}" stroke="{escape(col)}" stroke-width="{2.0 if hi else 1.4}"/>'
        )
        # Center badge inside diamond
        code = str(row.get("badge") or f"L{n - idx}")[:12]
        code_col = _c(colors, "bg", "#FFFFFF") if hi else col
        elems.append(
            f'<text x="{cx:.1f}" y="{y0 + 5:.1f}" text-anchor="middle" fill="{escape(code_col)}" '
            f'font-size="14" font-weight="700" font-family="var(--font-mono,monospace)">{escape(code)}</text>'
        )
        # Leader line to right-side label card
        lx1, lx2 = ex + 14.0, 444.0
        elems.append(
            f'<line x1="{lx1:.1f}" y1="{ey + 4:.1f}" x2="{lx2:.1f}" y2="{ey + 4:.1f}" '
            f'stroke="{escape(col)}" stroke-width="1.5" stroke-dasharray="4 3"/>'
        )
        elems.append(f'<circle cx="{lx2:.1f}" cy="{ey + 4:.1f}" r="4.5" fill="{escape(col)}"/>')
        ltitle = str(row.get("title") or row.get("name") or "")[:24]
        ldesc = str(row.get("desc") or "")[:34]
        elems.append(
            f'<text x="{lx2 + 14:.1f}" y="{ey + (1 if ldesc else 9):.1f}" fill="{escape(accent if hi else ink)}" '
            f'font-size="17" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(ltitle)}</text>'
        )
        if ldesc:
            elems.append(
                f'<text x="{lx2 + 14:.1f}" y="{ey + 22:.1f}" fill="{escape(muted)}" '
                f'font-size="13.5" font-family="var(--font-sans,sans-serif)">{escape(ldesc)}</text>'
            )
        elems.append("</g>")
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Isometric architecture stack">{"".join(elems)}</svg>'
    )


def svg_mockup_frame(
    mockup: Dict[str, Any],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 720,
    height: int = 390,
) -> str:
    """Vector macOS Terminal or SaaS Dashboard UI frame for crisp product proof."""
    mode = str(mockup.get("mode") or "terminal").strip().lower()
    accent = _c(colors, "accent", "#2DD4BF")
    accent_2 = _c(colors, "accent_2", "#E2B45C")
    title = str(mockup.get("title") or ("terminal — local verify" if mode == "terminal" else "dashboard"))[:46]
    # Terminal always renders in crisp darkroom obsidian for contrast & authenticity.
    bg = "#0E1218" if mode == "terminal" else _c(colors, "surface", "#FFFFFF")
    chrome = "#171D26" if mode == "terminal" else _c(colors, "surface_2", "#ECEAE3")
    border = "#283241" if mode == "terminal" else _c(colors, "line", "#D5D2C8")
    ink = "#EDF2F7" if mode == "terminal" else _c(colors, "ink", "#14181D")
    muted = "#8FA0B5" if mode == "terminal" else _c(colors, "muted", "#5A6572")

    elems = [
        f'<rect x="4" y="4" width="{width - 8}" height="{height - 8}" rx="12" fill="{escape(bg)}" stroke="{escape(border)}" stroke-width="1.5"/>',
        f'<path d="M 4 16 Q 4 4 16 4 H {width - 16} Q {width - 4} 4 {width - 4} 16 V 42 H 4 Z" fill="{escape(chrome)}"/>',
        f'<line x1="4" y1="42" x2="{width - 4}" y2="42" stroke="{escape(border)}" stroke-width="1"/>',
        '<circle cx="26" cy="23" r="5.5" fill="#EF4444"/><circle cx="44" cy="23" r="5.5" fill="#F59E0B"/><circle cx="62" cy="23" r="5.5" fill="#22C55E"/>',
        f'<text x="{width / 2:.1f}" y="27" text-anchor="middle" fill="{escape(muted)}" font-size="13" font-weight="600" font-family="var(--font-mono,monospace)">{escape(title)}</text>',
    ]

    if mode == "dashboard":
        kpis = [k for k in (mockup.get("kpis") or []) if isinstance(k, dict)][:3]
        y = 58
        if kpis:
            kw = (width - 64 - 16 * (len(kpis) - 1)) / float(len(kpis))
            for idx, k in enumerate(kpis):
                kx = 32 + idx * (kw + 16)
                kcol = _series_color(colors, chart_series, idx)
                elems.append(
                    f'<g class="ds-anim-rise" style="animation-delay:{idx * 0.08:.2f}s">'
                    f'<rect x="{kx:.1f}" y="{y}" width="{kw:.1f}" height="82" rx="8" fill="{escape(chrome)}" stroke="{escape(border)}"/>'
                    f'<rect x="{kx:.1f}" y="{y}" width="4" height="82" rx="2" fill="{escape(kcol)}"/>'
                    f'<text x="{kx + 16:.1f}" y="{y + 26}" fill="{escape(muted)}" font-size="12" font-weight="600" font-family="var(--font-sans,sans-serif)">{escape(str(k.get("label") or "")[:16])}</text>'
                    f'<text x="{kx + 16:.1f}" y="{y + 60}" fill="{escape(kcol)}" font-size="24" font-weight="700" font-family="var(--font-mono,monospace)">{escape(str(k.get("value") or "")[:14])}</text>'
                    f'</g>'
                )
            y += 102
        rows = [r for r in (mockup.get("rows") or []) if isinstance(r, dict)][:5]
        for idx, r in enumerate(rows):
            ry = y + idx * 42
            status = str(r.get("status") or "PASS").upper()[:10]
            scol = "#16A34A" if status in ("PASS", "OK", "DONE", "VERIFIED") else (accent_2 if status in ("WARN", "GAP", "PARTIAL") else "#DC2626")
            elems.append(
                f'<g class="ds-anim-rise" style="animation-delay:{0.2 + idx * 0.07:.2f}s">'
                f'<rect x="32" y="{ry}" width="{width - 64}" height="34" rx="6" fill="{escape(chrome)}" opacity="0.65"/>'
                f'<text x="46" y="{ry + 22}" fill="{escape(ink)}" font-size="14" font-weight="600" font-family="var(--font-sans,sans-serif)">{escape(str(r.get("name") or "")[:28])}</text>'
                f'<text x="{width - 148}" y="{ry + 22}" text-anchor="end" fill="{escape(muted)}" font-size="13" font-family="var(--font-mono,monospace)">{escape(str(r.get("metric") or "")[:18])}</text>'
                f'<rect x="{width - 130}" y="{ry + 6}" width="84" height="22" rx="11" fill="{scol}" opacity="0.18"/>'
                f'<text x="{width - 88}" y="{ry + 21}" text-anchor="middle" fill="{scol}" font-size="11.5" font-weight="700" font-family="var(--font-mono,monospace)">{escape(status)}</text>'
                f'</g>'
            )
    else:
        lines = list(mockup.get("lines") or [])[:9]
        y = 74
        for idx, raw in enumerate(lines):
            if isinstance(raw, dict):
                txt = str(raw.get("text") or "")
                kind = str(raw.get("kind") or "info").lower()
            else:
                txt = str(raw or "")
                kind = "cmd" if txt.startswith("$") else ("ok" if any(k in txt for k in ("PASS", "OK", "✓")) else ("warn" if "WARN" in txt or "GAP" in txt else "info"))
            col = accent if kind in ("cmd", "ok") else (accent_2 if kind == "warn" else ("#FB7185" if kind == "error" else ink))
            wt = "700" if kind in ("cmd", "ok") else "400"
            elems.append(
                f'<text class="ds-anim-rise" style="animation-delay:{idx * 0.07:.2f}s" '
                f'x="28" y="{y}" fill="{escape(col)}" font-size="14.5" font-weight="{wt}" '
                f'font-family="var(--font-mono,monospace)">{escape(txt[:68])}</text>'
            )
            y += 31
        badge = str(mockup.get("footer") or mockup.get("summary") or "").strip()
        if badge:
            elems.append(f'<rect x="24" y="{height - 46}" width="{width - 48}" height="30" rx="6" fill="{escape(accent)}" opacity="0.14"/>')
            elems.append(
                f'<text x="38" y="{height - 26}" fill="{escape(accent)}" font-size="13.5" font-weight="700" '
                f'font-family="var(--font-mono,monospace)">{escape(badge[:68])}</text>'
            )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Product UI mockup">{"".join(elems)}</svg>'
    )


def svg_funnel_chart(
    stages: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 620,
    height: int = 320,
) -> str:
    """Tapered conversion funnel with right-side step-to-step rate annotations."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    bg = _c(colors, "bg", "#FFFFFF")
    rows = [s for s in stages if isinstance(s, dict)][:5]
    if not rows:
        return ""
    n = len(rows)
    max_v = max([_safe_float(r.get("value"), 0.0) for r in rows] or [1.0]) or 1.0
    cx = 228.0
    max_w = 380.0
    min_w = 130.0
    row_h = (height - 28.0 - 10.0 * (n - 1)) / float(n)
    elems: List[str] = []
    prev_val = None
    for idx, row in enumerate(rows):
        val = _safe_float(row.get("value"), 0.0)
        frac = max(0.22, min(1.0, val / max_v))
        next_val = _safe_float(rows[idx + 1].get("value"), val * 0.72) if idx + 1 < n else val * 0.78
        next_frac = max(0.18, min(frac, next_val / max_v))
        top_w = min_w + (max_w - min_w) * frac
        bot_w = min_w + (max_w - min_w) * next_frac
        y1 = 14.0 + idx * (row_h + 10.0)
        y2 = y1 + row_h
        col = _series_color(colors, chart_series, idx)
        pts = f"{cx - top_w/2:.1f},{y1:.1f} {cx + top_w/2:.1f},{y1:.1f} {cx + bot_w/2:.1f},{y2:.1f} {cx - bot_w/2:.1f},{y2:.1f}"
        lbl = str(row.get("label") or "")[:18]
        disp = str(row.get("display") or f"{val:g}")
        elems.append(f'<g class="ds-anim-rise" style="animation-delay:{idx * 0.09:.2f}s">')
        elems.append(f'<polygon points="{pts}" fill="{escape(col)}" opacity="{0.95 - idx * 0.06:.2f}"/>')
        elems.append(
            f'<text x="{cx:.1f}" y="{(y1 + y2)/2 + 5:.1f}" text-anchor="middle" fill="{escape(bg)}" '
            f'font-size="15" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(lbl)} · {escape(disp)}</text>'
        )
        note = str(row.get("rate") or "").strip()
        if not note and prev_val and prev_val > 0:
            note = f"转化 {round(val / prev_val * 100)}%"
        if note:
            rx = cx + top_w / 2.0 + 18.0
            elems.append(f'<line x1="{cx + top_w/2 + 4:.1f}" y1="{(y1 + y2)/2:.1f}" x2="{rx + 6:.1f}" y2="{(y1 + y2)/2:.1f}" stroke="{escape(col)}" stroke-width="1.4"/>')
            elems.append(
                f'<text x="{rx + 12:.1f}" y="{(y1 + y2)/2 + 5:.1f}" fill="{escape(ink)}" '
                f'font-size="14" font-weight="700" font-family="var(--font-mono,monospace)">{escape(note[:16])}</text>'
            )
        elif idx == 0:
            elems.append(
                f'<text x="{cx + top_w/2 + 18:.1f}" y="{(y1 + y2)/2 + 5:.1f}" fill="{escape(muted)}" '
                f'font-size="13" font-family="var(--font-mono,monospace)">基准 100%</text>'
            )
        elems.append("</g>")
        prev_val = val
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Conversion funnel chart">{"".join(elems)}</svg>'
    )


def svg_radar_chart(
    axes: Sequence[str],
    series: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 590,
    height: int = 340,
) -> str:
    """Multi-axis competitive radar chart with concentric rings and legend."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    line = _c(colors, "line", "#D3D6D0")
    ax_list = [str(a)[:14] for a in axes if str(a).strip()][:7]
    ser_list = [s for s in series if isinstance(s, dict)][:3]
    if len(ax_list) < 3 or not ser_list:
        return ""
    n = len(ax_list)
    cx, cy, radius = 196.0, height / 2.0 + 4.0, 102.0
    elems: List[str] = []

    def pt(axis_idx: int, frac: float) -> tuple[float, float]:
        ang = -math.pi / 2.0 + 2.0 * math.pi * axis_idx / float(n)
        return cx + radius * frac * math.cos(ang), cy + radius * frac * math.sin(ang)

    for ring in (0.33, 0.66, 1.0):
        pts = " ".join(f"{pt(i, ring)[0]:.1f},{pt(i, ring)[1]:.1f}" for i in range(n))
        elems.append(f'<polygon points="{pts}" fill="none" stroke="{escape(line)}" stroke-width="1" stroke-dasharray="{"" if ring == 1.0 else "3 3"}"/>')
    for i, label in enumerate(ax_list):
        px, py = pt(i, 1.0)
        lx, ly = pt(i, 1.22)
        elems.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{px:.1f}" y2="{py:.1f}" stroke="{escape(line)}" stroke-width="1"/>')
        anchor = "middle" if abs(lx - cx) < 18 else ("start" if lx > cx else "end")
        elems.append(
            f'<text x="{lx:.1f}" y="{ly + 4:.1f}" text-anchor="{anchor}" fill="{escape(ink)}" '
            f'font-size="13.5" font-weight="600" font-family="var(--font-sans,sans-serif)">{escape(label)}</text>'
        )
    for s_idx, row in enumerate(ser_list):
        vals = [_safe_float(v, 0.5) for v in (row.get("values") or [])]
        if len(vals) < n:
            vals.extend([0.5] * (n - len(vals)))
        max_v = 100.0 if max(vals) > 1.0 else 1.0
        col = _series_color(colors, chart_series, s_idx)
        hi = bool(row.get("highlight") or s_idx == 0)
        poly = " ".join(f"{pt(i, max(0.1, min(1.0, vals[i] / max_v)))[0]:.1f},{pt(i, max(0.1, min(1.0, vals[i] / max_v)))[1]:.1f}" for i in range(n))
        elems.append(f'<polygon class="ds-anim-rise" points="{poly}" fill="{escape(col)}" fill-opacity="{0.22 if hi else 0.08}" stroke="{escape(col)}" stroke-width="{2.6 if hi else 1.6}"/>')
        ly = 90 + s_idx * 36
        elems.append(f'<rect x="424" y="{ly - 11}" width="14" height="14" rx="3" fill="{escape(col)}"/>')
        elems.append(
            f'<text x="446" y="{ly + 1}" fill="{escape(ink if hi else muted)}" font-size="15" font-weight="{700 if hi else 500}" '
            f'font-family="var(--font-sans,sans-serif)">{escape(str(row.get("name") or f"方案 {s_idx + 1}")[:16])}</text>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Competitive radar chart">{"".join(elems)}</svg>'
    )


def svg_before_after(
    before: Dict[str, Any],
    after: Dict[str, Any],
    colors: Dict[str, str],
    *,
    delta: str = "",
    width: int = 1280,
    height: int = 230,
) -> str:
    """Visual Before -> After transformation banner with center metric delta badge."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#1D4ED8")
    surface = _c(colors, "surface", "#FFFFFF")
    surface_2 = _c(colors, "surface_2", "#ECE9E1")
    line = _c(colors, "line", "#D5D2C8")
    bg = _c(colors, "bg", "#FFFFFF")

    box_w = 520
    elems = [
        f'<rect x="12" y="16" width="{box_w}" height="{height - 32}" rx="10" fill="{escape(surface_2)}" stroke="{escape(line)}" stroke-width="1.4" stroke-dasharray="6 4"/>',
        f'<text x="36" y="48" fill="{escape(muted)}" font-size="13" font-weight="700" font-family="var(--font-mono,monospace)">{escape(str(before.get("kicker") or "BEFORE · 传统做法")[:28])}</text>',
        f'<text x="36" y="82" fill="{escape(ink)}" font-size="21" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(str(before.get("title") or "")[:26])}</text>',
    ]
    for i, item in enumerate([str(x) for x in (before.get("items") or [])][:3]):
        elems.append(f'<text x="36" y="{118 + i * 32}" fill="{escape(muted)}" font-size="15.5" font-family="var(--font-sans,sans-serif)">• {escape(item[:34])}</text>')

    # Center arrow + delta pill
    cx, cy = width / 2.0, height / 2.0
    elems.append(f'<line x1="{12 + box_w + 16}" y1="{cy}" x2="{width - 12 - box_w - 22}" y2="{cy}" stroke="{escape(accent)}" stroke-width="3"/>')
    elems.append(f'<polygon points="{width - 12 - box_w - 10},{cy} {width - 12 - box_w - 24},{cy - 8} {width - 12 - box_w - 24},{cy + 8}" fill="{escape(accent)}"/>')
    if delta:
        pw = min(190, max(110, len(delta) * 14 + 28))
        elems.append(f'<rect x="{cx - pw / 2:.1f}" y="{cy - 44}" width="{pw}" height="32" rx="16" fill="{escape(accent)}"/>')
        elems.append(f'<text x="{cx:.1f}" y="{cy - 23}" text-anchor="middle" fill="{escape(bg)}" font-size="14" font-weight="700" font-family="var(--font-mono,monospace)">{escape(delta[:18])}</text>')

    rx = width - 12 - box_w
    elems.extend([
        f'<rect class="ds-anim-rise" x="{rx}" y="16" width="{box_w}" height="{height - 32}" rx="10" fill="{escape(surface)}" stroke="{escape(accent)}" stroke-width="2.2"/>',
        f'<text x="{rx + 24}" y="48" fill="{escape(accent)}" font-size="13" font-weight="700" font-family="var(--font-mono,monospace)">{escape(str(after.get("kicker") or "AFTER · 新方案")[:28])}</text>',
        f'<text x="{rx + 24}" y="82" fill="{escape(ink)}" font-size="21" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(str(after.get("title") or "")[:26])}</text>',
    ])
    for i, item in enumerate([str(x) for x in (after.get("items") or [])][:3]):
        elems.append(f'<text x="{rx + 24}" y="{118 + i * 32}" fill="{escape(ink)}" font-size="15.5" font-weight="500" font-family="var(--font-sans,sans-serif)">✓ {escape(item[:34])}</text>')

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Before and after comparison">{"".join(elems)}</svg>'
    )
