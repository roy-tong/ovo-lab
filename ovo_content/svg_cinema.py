"""Cinema & broadcast-grade multi-dimensional SVG data visualizations.

Brings editorial/Bloomberg/broadcast data-story craftsmanship to OVO & Folovo:
1. ``svg_band_timeline`` — 4-dimensional Time × Range × Brand × Product matrix
   with focus-vs-context translucent glass layers, glowing hero highlight,
   dashed milestone cursors and bright cutoff hairline.
2. ``svg_spotlight_bars`` — Metallic linear-gradient horizontal spotlight bars
   with oversized peak KPI numerals, muted competitor reference block, scale
   ticks, and bottom anchored summary pill.
3. ``svg_cinematic_trend`` — Multi-series dark-editorial trend curves with
   vertical gradient area fade, glow filter, peak pulse node, floating
   annotation card, and bottom HUD strip.
"""
from __future__ import annotations

import hashlib
from html import escape
from typing import Any, Dict, List, Sequence, Tuple


def _uid(seed: str) -> str:
    return "cm" + hashlib.sha1(seed.encode("utf-8", errors="ignore")).hexdigest()[:6]


def _c(colors: Dict[str, str], key: str, fallback: str) -> str:
    return str(colors.get(key) or fallback)


def _sf(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _series_map(series_defs: Sequence[Any], colors: Dict[str, str], chart_series: Sequence[str]) -> Dict[str, Tuple[str, str]]:
    out: Dict[str, Tuple[str, str]] = {}
    palette = list(chart_series) if chart_series else [_c(colors, "accent", "#E8C77B"), _c(colors, "accent_2", "#C84B7A")]
    for idx, item in enumerate(series_defs or []):
        if isinstance(item, dict):
            key = str(item.get("id") or item.get("name") or f"s{idx}")
            label = str(item.get("label") or item.get("name") or key)
            col = str(item.get("color") or palette[idx % len(palette)])
            out[key] = (label, col)
            out[label] = (label, col)
        elif isinstance(item, str):
            col = palette[idx % len(palette)]
            out[item] = (item, col)
    return out


def svg_band_timeline(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 920,
    height: int = 600,
) -> str:
    """4D Time × Range × Brand × Model matrix with focus-vs-context depth."""
    ink = _c(colors, "ink", "#F5F7FA")
    muted = _c(colors, "muted", "#9EB0CC")
    accent = _c(colors, "accent", "#E8C77B")
    accent_2 = _c(colors, "accent_2", "#C84B7A")
    bg = _c(colors, "bg", "#0D1526")
    line = _c(colors, "line", "#283C61")
    uid = _uid(str(spec.get("title") or "band"))

    title = str(spec.get("title") or "")
    cutoff_label = str(spec.get("cutoff_label") or spec.get("right_label") or "")
    y_min = _sf(spec.get("y_min"), 20.0)
    y_max = _sf(spec.get("y_max"), 60.0)
    if y_max <= y_min:
        y_max = y_min + 40.0
    y_step = _sf(spec.get("y_step"), (y_max - y_min) / 4.0) or 10.0
    y_unit = str(spec.get("y_unit") or "")

    x_ticks = [t for t in (spec.get("x_ticks") or []) if isinstance(t, dict)]
    bands = [b for b in (spec.get("bands") or []) if isinstance(b, dict)]
    s_defs = spec.get("series") or []
    s_map = _series_map(s_defs, colors, chart_series)

    # Layout bounds
    pad_l, pad_r, pad_t, pad_b = 72.0, 34.0, 66.0, 56.0
    pw = width - pad_l - pad_r
    ph = height - pad_t - pad_b

    def x_px(pos: float) -> float:
        return pad_l + pw * max(0.0, min(1.0, pos))

    def y_px(val: float) -> float:
        frac = (val - y_min) / float(y_max - y_min)
        return pad_t + ph * (1.0 - max(0.0, min(1.0, frac)))

    defs = (
        f'<defs>'
        f'<radialGradient id="{uid}_bg" cx="62%" cy="32%" r="72%">'
        f'<stop offset="0%" stop-color="{escape(accent)}" stop-opacity="0.09"/>'
        f'<stop offset="100%" stop-color="{escape(bg)}" stop-opacity="0"/>'
        f'</radialGradient>'
        f'<linearGradient id="{uid}_hi" x1="0%" y1="0%" x2="100%" y2="0%">'
        f'<stop offset="0%" stop-color="{escape(accent)}" stop-opacity="0.34"/>'
        f'<stop offset="100%" stop-color="{escape(accent)}" stop-opacity="0.16"/>'
        f'</linearGradient>'
        f'<filter id="{uid}_glow" x="-18%" y="-28%" width="136%" height="156%">'
        f'<feGaussianBlur stdDeviation="4.5" result="b"/>'
        f'<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>'
        f'</filter>'
        f'</defs>'
    )
    elems: List[str] = [
        defs,
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="10" fill="url(#{uid}_bg)"/>',
    ]

    # Top title + inline brand legend + cutoff label
    lx = pad_l
    if title:
        elems.append(
            f'<text x="{lx}" y="34" fill="{escape(ink)}" font-size="18" font-weight="700" '
            f'font-family="var(--font-sans,sans-serif)">{escape(title)}</text>'
        )
        lx += len(title) * 18 + 26
    seen_leg = set()
    for item in (s_defs or []):
        if isinstance(item, dict):
            key = str(item.get("id") or item.get("name") or "")
            lbl, col = s_map.get(key, (key, accent))
        else:
            lbl, col = s_map.get(str(item), (str(item), accent))
        if lbl in seen_leg:
            continue
        seen_leg.add(lbl)
        elems.append(f'<rect x="{lx:.1f}" y="22" width="11" height="11" rx="2" fill="{escape(col)}" opacity="0.88"/>')
        elems.append(
            f'<text x="{lx + 17:.1f}" y="32" fill="{escape(muted)}" font-size="14" font-weight="600" '
            f'font-family="var(--font-sans,sans-serif)">{escape(lbl)}</text>'
        )
        lx += len(lbl) * 15 + 34
    if cutoff_label:
        elems.append(
            f'<text x="{pad_l + pw:.1f}" y="34" text-anchor="end" fill="{escape(ink)}" font-size="17" '
            f'font-weight="700" font-family="var(--font-mono,monospace)">{escape(cutoff_label)}</text>'
        )

    # Horizontal Y gridlines
    val = y_min
    guard = 0
    while val <= y_max + 1e-6 and guard < 12:
        gy = y_px(val)
        is_base = abs(val - y_min) < 1e-6
        elems.append(
            f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l + pw}" y2="{gy:.1f}" '
            f'stroke="{escape(line)}" stroke-width="{1.1 if is_base else 0.7}" opacity="{0.65 if is_base else 0.36}"/>'
        )
        lbl_v = f"{int(val) if abs(val - round(val)) < 1e-6 else val:g}{y_unit}"
        elems.append(
            f'<text x="{pad_l - 12}" y="{gy + 5:.1f}" text-anchor="end" fill="{escape(muted)}" '
            f'font-size="14" font-family="var(--font-mono,monospace)">{escape(lbl_v)}</text>'
        )
        val += y_step
        guard += 1

    # Vertical X gridlines & milestone cursors
    for tk in x_ticks:
        pos = _sf(tk.get("pos"), 0.0)
        gx = x_px(pos)
        hi = bool(tk.get("highlight"))
        cutoff = bool(tk.get("cutoff"))
        if cutoff:
            elems.append(
                f'<line x1="{gx:.1f}" y1="{pad_t - 10}" x2="{gx:.1f}" y2="{pad_t + ph}" '
                f'stroke="{escape(ink)}" stroke-width="1.6" opacity="0.88"/>'
            )
            elems.append(f'<circle cx="{gx:.1f}" cy="{pad_t - 10}" r="4" fill="{escape(ink)}" filter="url(#{uid}_glow)"/>')
        elif hi:
            elems.append(
                f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" y2="{pad_t + ph}" '
                f'stroke="{escape(accent)}" stroke-width="1.2" stroke-dasharray="5 5" opacity="0.72"/>'
            )
        else:
            elems.append(
                f'<line x1="{gx:.1f}" y1="{pad_t}" x2="{gx:.1f}" y2="{pad_t + ph}" '
                f'stroke="{escape(line)}" stroke-width="0.7" opacity="0.30"/>'
            )
        t_lbl = str(tk.get("label") or "")
        elems.append(
            f'<text x="{gx:.1f}" y="{pad_t + ph + 28}" text-anchor="middle" '
            f'fill="{escape(accent if hi else (ink if cutoff else muted))}" font-size="{14 if (hi or cutoff) else 13}" '
            f'font-weight="{700 if (hi or cutoff) else 500}" font-family="var(--font-mono,monospace)">{escape(t_lbl)}</text>'
        )

    # Render context bands first, then hero highlighted bands on top for crisp layering
    ordered = [b for b in bands if not b.get("highlight")] + [b for b in bands if b.get("highlight")]
    for idx, b in enumerate(ordered):
        bx1 = x_px(_sf(b.get("x0"), 0.0))
        bx2 = x_px(_sf(b.get("x1"), 1.0))
        by_top = y_px(_sf(b.get("y1"), y_max))
        by_bot = y_px(_sf(b.get("y0"), y_min))
        bw = max(14.0, bx2 - bx1)
        bh = max(10.0, by_bot - by_top)
        hi = bool(b.get("highlight"))
        s_key = str(b.get("series") or "")
        col = str(b.get("color") or s_map.get(s_key, ("", accent if hi else accent_2))[1])
        label = str(b.get("label") or "")
        detail = str(b.get("detail") or b.get("price_text") or "")
        full_txt = f"{label}  {detail}".strip()

        if hi:
            elems.append(
                f'<g class="ds-anim-rise" style="animation-delay:0.18s">'
                f'<rect x="{bx1:.1f}" y="{by_top:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="4" '
                f'fill="url(#{uid}_hi)" stroke="{escape(col)}" stroke-width="2.2" filter="url(#{uid}_glow)"/>'
                f'<text x="{bx1 + bw / 2:.1f}" y="{by_top + bh / 2 + 6:.1f}" text-anchor="middle" '
                f'fill="{escape(ink)}" font-size="16" font-weight="700" '
                f'font-family="var(--font-sans,sans-serif)">{escape(full_txt)}</text>'
                f'</g>'
            )
        else:
            fill_op = _sf(b.get("opacity"), 0.14)
            stroke_op = 0.52 if b.get("callout") else 0.34
            elems.append(
                f'<rect x="{bx1:.1f}" y="{by_top:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" '
                f'fill="{escape(col)}" fill-opacity="{fill_op:.2f}" stroke="{escape(col)}" '
                f'stroke-opacity="{stroke_op:.2f}" stroke-width="1"/>'
            )
            if full_txt:
                tx = bx1 + 12.0
                ty = by_top + min(bh / 2.0 + 5.0, 24.0) if bh >= 24 else by_top - 6.0
                txt_col = col if b.get("callout") else muted
                txt_op = "0.95" if b.get("callout") else "0.78"
                elems.append(
                    f'<text x="{tx:.1f}" y="{ty:.1f}" fill="{escape(txt_col)}" opacity="{txt_op}" '
                    f'font-size="{14 if b.get("callout") else 13}" font-weight="{700 if b.get("callout") else 500}" '
                    f'font-family="var(--font-sans,sans-serif)">{escape(full_txt)}</text>'
                )

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Multi-dimensional band timeline">{"".join(elems)}</svg>'
    )


def svg_spotlight_bars(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 540,
    height: int = 600,
) -> str:
    """Broadcast metallic-gradient spotlight bar panel with reference group & summary pill."""
    ink = _c(colors, "ink", "#F5F7FA")
    muted = _c(colors, "muted", "#9EB0CC")
    accent = _c(colors, "accent", "#E8C77B")
    accent_2 = _c(colors, "accent_2", "#C84B7A")
    surface_2 = _c(colors, "surface_2", "#1C2E4F")
    line = _c(colors, "line", "#283C61")
    uid = _uid(str(spec.get("title") or "spot"))

    title = str(spec.get("title") or "")
    primary = [b for b in (spec.get("primary") or spec.get("bars") or []) if isinstance(b, dict)][:3]
    ref_title = str(spec.get("ref_title") or "")
    refs = [b for b in (spec.get("reference") or spec.get("refs") or []) if isinstance(b, dict)][:4]
    ticks = list(spec.get("ticks") or [])
    summary = spec.get("summary") if isinstance(spec.get("summary"), dict) else None

    all_vals = [_sf(b.get("value"), 0.0) for b in primary + refs]
    max_v = _sf(spec.get("max_value"), max(all_vals or [1.0]) * 1.12) or 1.0

    defs = (
        f'<defs>'
        f'<linearGradient id="{uid}_p_hi" x1="0%" y1="0%" x2="100%" y2="0%">'
        f'<stop offset="0%" stop-color="{escape(accent)}" stop-opacity="0.72"/>'
        f'<stop offset="100%" stop-color="{escape(accent)}" stop-opacity="1"/>'
        f'</linearGradient>'
        f'<linearGradient id="{uid}_p_sub" x1="0%" y1="0%" x2="100%" y2="0%">'
        f'<stop offset="0%" stop-color="{escape(accent)}" stop-opacity="0.42"/>'
        f'<stop offset="100%" stop-color="{escape(accent)}" stop-opacity="0.65"/>'
        f'</linearGradient>'
        f'<linearGradient id="{uid}_ref" x1="0%" y1="0%" x2="100%" y2="0%">'
        f'<stop offset="0%" stop-color="{escape(accent_2)}" stop-opacity="0.70"/>'
        f'<stop offset="100%" stop-color="{escape(accent_2)}" stop-opacity="0.96"/>'
        f'</linearGradient>'
        f'<filter id="{uid}_glow" x="-10%" y="-25%" width="120%" height="150%">'
        f'<feGaussianBlur stdDeviation="4" result="b"/>'
        f'<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>'
        f'</filter>'
        f'</defs>'
    )
    elems: List[str] = [defs]
    pad_x = 24.0
    bar_w = width - pad_x * 2
    y = 38.0
    if title:
        elems.append(
            f'<text x="{pad_x}" y="{y}" fill="{escape(ink)}" font-size="21" font-weight="700" '
            f'font-family="var(--font-sans,sans-serif)">{escape(title)}</text>'
        )
        y += 42.0

    for idx, b in enumerate(primary):
        hi = bool(b.get("highlight") or (idx == len(primary) - 1 and not any(x.get("highlight") for x in primary)))
        lbl = str(b.get("label") or "")
        disp = str(b.get("display") or f"{_sf(b.get('value')):,.0f}")
        frac = max(0.05, min(1.0, _sf(b.get("value"), 0.0) / max_v))
        bw = bar_w * frac
        bh = 40.0 if hi else 30.0
        elems.append(
            f'<text x="{pad_x}" y="{y + 18}" fill="{escape(ink if hi else muted)}" font-size="{15 if hi else 14}" '
            f'font-weight="{700 if hi else 500}" font-family="var(--font-sans,sans-serif)">{escape(lbl)}</text>'
        )
        elems.append(
            f'<text x="{pad_x + bar_w}" y="{y + 18}" text-anchor="end" fill="{escape(ink)}" '
            f'font-size="{30 if hi else 21}" font-weight="700" font-family="var(--font-mono,monospace)">{escape(disp)}</text>'
        )
        by = y + 30.0
        elems.append(f'<rect x="{pad_x}" y="{by}" width="{bar_w}" height="{bh}" rx="3" fill="{escape(surface_2)}" opacity="0.72"/>')
        filt = f' filter="url(#{uid}_glow)"' if hi else ""
        fill = f"url(#{uid}_p_hi)" if hi else f"url(#{uid}_p_sub)"
        elems.append(
            f'<rect class="ds-anim-bar" style="animation-delay:{idx * 0.14:.2f}s" '
            f'x="{pad_x}" y="{by}" width="{bw:.1f}" height="{bh}" rx="3" fill="{fill}"{filt}/>'
        )
        y = by + bh + (34.0 if hi else 28.0)

    if refs:
        elems.append(f'<line x1="{pad_x}" y1="{y - 8}" x2="{pad_x + bar_w}" y2="{y - 8}" stroke="{escape(line)}" stroke-width="1" opacity="0.6"/>')
        y += 16.0
        if ref_title:
            elems.append(
                f'<text x="{pad_x}" y="{y}" fill="{escape(muted)}" font-size="13.5" font-weight="600" '
                f'font-family="var(--font-sans,sans-serif)">{escape(ref_title)}</text>'
            )
            y += 26.0
        for idx, b in enumerate(refs):
            lbl = str(b.get("label") or "")
            disp = str(b.get("display") or f"{_sf(b.get('value')):,.0f}")
            frac = max(0.03, min(1.0, _sf(b.get("value"), 0.0) / max_v))
            bw = bar_w * frac
            elems.append(
                f'<text x="{pad_x}" y="{y + 12}" fill="{escape(muted)}" font-size="14" '
                f'font-family="var(--font-sans,sans-serif)">{escape(lbl)}</text>'
            )
            by = y + 20.0
            elems.append(f'<rect x="{pad_x}" y="{by}" width="{bar_w}" height="22" rx="3" fill="{escape(surface_2)}" opacity="0.65"/>')
            elems.append(
                f'<rect class="ds-anim-bar" style="animation-delay:{0.25 + idx * 0.1:.2f}s" '
                f'x="{pad_x}" y="{by}" width="{bw:.1f}" height="22" rx="3" fill="url(#{uid}_ref)"/>'
            )
            elems.append(
                f'<text x="{pad_x + bw + 10:.1f}" y="{by + 16}" fill="{escape(ink)}" font-size="15" '
                f'font-weight="700" font-family="var(--font-mono,monospace)">{escape(disp)}</text>'
            )
            y = by + 38.0

    # Axis scale ticks
    if ticks:
        ty = min(height - 96.0, max(y + 6.0, height - 118.0))
        elems.append(f'<line x1="{pad_x}" y1="{ty - 14}" x2="{pad_x + bar_w}" y2="{ty - 14}" stroke="{escape(line)}" stroke-width="0.9" opacity="0.6"/>')
        for idx, tk in enumerate(ticks):
            tx = pad_x + bar_w * (idx / float(max(1, len(ticks) - 1)))
            anc = "start" if idx == 0 else ("end" if idx == len(ticks) - 1 else "middle")
            elems.append(
                f'<text x="{tx:.1f}" y="{ty + 4}" text-anchor="{anc}" fill="{escape(muted)}" '
                f'font-size="12.5" font-family="var(--font-mono,monospace)">{escape(str(tk))}</text>'
            )

    if summary:
        sy = height - 68.0
        s_lbl = str(summary.get("label") or "")
        s_val = str(summary.get("value") or "")
        elems.append(
            f'<rect x="{pad_x}" y="{sy}" width="{bar_w}" height="48" rx="8" '
            f'fill="{escape(surface_2)}" fill-opacity="0.88" stroke="{escape(accent)}" stroke-opacity="0.55" stroke-width="1.2"/>'
        )
        elems.append(
            f'<text x="{pad_x + 16}" y="{sy + 30}" fill="{escape(accent)}" font-size="14" font-weight="600" '
            f'font-family="var(--font-sans,sans-serif)">{escape(s_lbl)}</text>'
        )
        elems.append(
            f'<text x="{pad_x + bar_w - 16}" y="{sy + 31}" text-anchor="end" fill="{escape(ink)}" '
            f'font-size="19" font-weight="700" font-family="var(--font-mono,monospace)">{escape(s_val)}</text>'
        )

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Spotlight gradient bars">{"".join(elems)}</svg>'
    )


def svg_cinematic_trend(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 920,
    height: int = 560,
) -> str:
    """Bloomberg/FT-style glowing multi-curve trend chart with floating peak callout."""
    ink = _c(colors, "ink", "#F5F7FA")
    muted = _c(colors, "muted", "#9EB0CC")
    accent = _c(colors, "accent", "#2DD4BF")
    accent_2 = _c(colors, "accent_2", "#F472B6")
    surface = _c(colors, "surface", "#131B2E")
    line = _c(colors, "line", "#283C61")
    uid = _uid(str(spec.get("title") or "ctrend"))

    series_rows = [s for s in (spec.get("series") or []) if isinstance(s, dict)][:3]
    x_labels = [str(x) for x in (spec.get("x_labels") or [])]
    if not series_rows:
        return ""
    all_v = [_sf(v) for s in series_rows for v in (s.get("values") or [])]
    lo = _sf(spec.get("y_min"), min(all_v or [0.0]) * 0.85)
    hi = _sf(spec.get("y_max"), max(all_v or [1.0]) * 1.12)
    span = (hi - lo) or 1.0
    pad_l, pad_r, pad_t, pad_b = 64.0, 36.0, 68.0, 60.0
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b

    defs = (
        f'<defs>'
        f'<linearGradient id="{uid}_area" x1="0%" y1="0%" x2="0%" y2="100%">'
        f'<stop offset="0%" stop-color="{escape(accent)}" stop-opacity="0.30"/>'
        f'<stop offset="100%" stop-color="{escape(accent)}" stop-opacity="0"/>'
        f'</linearGradient>'
        f'<filter id="{uid}_glow" x="-20%" y="-20%" width="140%" height="140%">'
        f'<feGaussianBlur stdDeviation="4" result="b"/>'
        f'<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>'
        f'</filter>'
        f'</defs>'
    )
    elems: List[str] = [defs]
    title = str(spec.get("title") or "")
    if title:
        elems.append(f'<text x="{pad_l}" y="34" fill="{escape(ink)}" font-size="18" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(title)}</text>')
    # Gridlines
    for i in range(5):
        gy = pad_t + ph * i / 4.0
        gv = hi - span * i / 4.0
        elems.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{pad_l + pw}" y2="{gy:.1f}" stroke="{escape(line)}" stroke-width="0.8" stroke-dasharray="3 5" opacity="0.5"/>')
        elems.append(f'<text x="{pad_l - 10}" y="{gy + 4:.1f}" text-anchor="end" fill="{escape(muted)}" font-size="13" font-family="var(--font-mono,monospace)">{gv:,.0f}</text>')

    palette = list(chart_series) if chart_series else [accent, accent_2, "#60A5FA"]
    peak_coord: Tuple[float, float, str] = (pad_l + pw, pad_t, "")
    for s_idx, s in enumerate(series_rows):
        vals = [_sf(v) for v in (s.get("values") or [])]
        if len(vals) < 2:
            continue
        col = str(s.get("color") or palette[s_idx % len(palette)])
        coords = [(pad_l + pw * i / float(len(vals) - 1), pad_t + ph * (1.0 - (v - lo) / span)) for i, v in enumerate(vals)]
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
        if s_idx == 0:
            area = f"{coords[0][0]:.1f},{pad_t + ph:.1f} {pts} {coords[-1][0]:.1f},{pad_t + ph:.1f}"
            elems.append(f'<polygon class="ds-anim-rise" points="{area}" fill="url(#{uid}_area)"/>')
            elems.append(f'<polyline class="ds-anim-draw" points="{pts}" fill="none" stroke="{escape(col)}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" filter="url(#{uid}_glow)"/>')
            peak_coord = (coords[-1][0], coords[-1][1], str(s.get("peak_label") or f"{vals[-1]:,.0f}"))
            elems.append(f'<circle class="ds-anim-pulse" cx="{peak_coord[0]:.1f}" cy="{peak_coord[1]:.1f}" r="14" fill="{escape(col)}" opacity="0.28"/>')
            elems.append(f'<circle cx="{peak_coord[0]:.1f}" cy="{peak_coord[1]:.1f}" r="5.5" fill="{escape(col)}"/>')
        else:
            elems.append(f'<polyline class="ds-anim-draw" points="{pts}" fill="none" stroke="{escape(col)}" stroke-width="2.0" stroke-dasharray="6 4" opacity="0.82"/>')

    # Floating annotation callout box near peak
    callout_badge = str(spec.get("peak_title") or "PEAK")
    callout_delta = str(spec.get("peak_delta") or "")
    bx = max(pad_l + 20, peak_coord[0] - 210)
    by = max(pad_t + 4, peak_coord[1] - 74)
    elems.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="194" height="62" rx="8" fill="{escape(surface)}" fill-opacity="0.92" stroke="{escape(accent)}" stroke-opacity="0.55"/>')
    elems.append(f'<text x="{bx + 14:.1f}" y="{by + 22:.1f}" fill="{escape(muted)}" font-size="11.5" font-weight="700" font-family="var(--font-mono,monospace)">{escape(callout_badge)}</text>')
    elems.append(f'<text x="{bx + 14:.1f}" y="{by + 48:.1f}" fill="{escape(ink)}" font-size="20" font-weight="700" font-family="var(--font-mono,monospace)">{escape(peak_coord[2])}</text>')
    if callout_delta:
        elems.append(f'<text x="{bx + 180:.1f}" y="{by + 47:.1f}" text-anchor="end" fill="{escape(accent)}" font-size="13.5" font-weight="700" font-family="var(--font-mono,monospace)">{escape(callout_delta)}</text>')

    for idx, xl in enumerate(x_labels):
        xx = pad_l + pw * idx / float(max(1, len(x_labels) - 1))
        elems.append(f'<text x="{xx:.1f}" y="{pad_t + ph + 30}" text-anchor="middle" fill="{escape(muted)}" font-size="13" font-family="var(--font-mono,monospace)">{escape(xl)}</text>')

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Cinematic multi-series trend">{"".join(elems)}</svg>'
    )
