"""Zero-dependency inline SVG icons, data charts and vector diagrams for OVO decks.

Every visual renders as clean, theme-tokenized, self-contained inline SVG that
passes ``ovo_content.html_safety`` sanitization and prints sharply to 16:9 PDF.
"""
from __future__ import annotations

import math
from html import escape
from typing import Any, Dict, List, Optional, Sequence

#: 32 crisp 24x24 stroke icons (Lucide-inspired geometric paths, zero external deps).
ICONS: Dict[str, str] = {
    "shield": '<path d="M12 2l7 4v6c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6l7-4z"/><path d="M9 12l2 2 4-4"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    "chart": '<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>',
    "bar_chart": '<path d="M3 20h18"/><rect x="5" y="11" width="3" height="7" rx="1"/><rect x="10.5" y="7" width="3" height="11" rx="1"/><rect x="16" y="4" width="3" height="14" rx="1"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 12 12 17 22 12"/><polyline points="2 17 12 22 22 17"/>',
    "zap": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8.5 12.5l2.5 2.5 4.5-5"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a13 13 0 0 1 0 18a13 13 0 0 1 0-18z"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>',
    "trend_up": '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><circle cx="17" cy="9" r="2.5"/><path d="M17 14c2.4 0 4.5 1.8 4.5 4.5"/>',
    "code": '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/><line x1="14" y1="4" x2="10" y2="20"/>',
    "camera": '<path d="M4 8h3l2-3h6l2 3h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z"/><circle cx="12" cy="14" r="3.5"/>',
    "sparkle": '<path d="M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2z"/>',
    "database": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "workflow": '<rect x="3" y="4" width="6" height="6" rx="1.5"/><rect x="15" y="4" width="6" height="6" rx="1.5"/><rect x="9" y="14" width="6" height="6" rx="1.5"/><path d="M9 7h6M6 10v2a2 2 0 0 0 2 2h1M18 10v2a2 2 0 0 1-2 2h-1"/>',
    "award": '<circle cx="12" cy="8" r="5"/><path d="M8.5 12.5L7 21l5-2.5L17 21l-1.5-8.5"/>',
    "compass": '<circle cx="12" cy="12" r="9"/><polygon points="16 8 13.8 13.8 8 16 10.2 10.2 16 8"/>',
    "scale": '<path d="M12 3v18M5 7h14"/><path d="M5 7l-2.5 6h5L5 7zM19 7l-2.5 6h5L19 7z"/><path d="M8 21h8"/>',
    "dollar": '<line x1="12" y1="2" x2="12" y2="22"/><path d="M17 6.5c0-2-2.2-3.5-5-3.5S7 4.5 7 6.5 9.2 10 12 10s5 1.5 5 3.5-2.2 3.5-5 3.5-5-1.5-5-3.5"/>',
    "server": '<rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><circle cx="7" cy="7" r="1"/><circle cx="7" cy="17" r="1"/>',
    "film": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M17 9h4M3 15h4M17 15h4"/>',
    "eye": '<path d="M2 12s3.8-6.5 10-6.5S22 12 22 12s-3.8 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "rocket": '<path d="M14 4c3 0 6 3 6 6-2 4-5 7-9 9l-6-6c2-4 5-7 9-9z"/><path d="M5 19l3-3"/><circle cx="14.5" cy="9.5" r="1.5"/>',
    "filter": '<polygon points="3 4 21 4 14 12.5 14 19 10 21 10 12.5 3 4"/>',
    "box": '<path d="M12 2l9 5v10l-9 5-9-5V7l9-5z"/><path d="M3 7l9 5 9-5M12 12v10"/>',
    "git_branch": '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M6 8.5v7M18 8.5c0 4-3 5.5-12 5.5"/>',
    "alert": '<path d="M12 3L2.5 19.5h19L12 3z"/><line x1="12" y1="9.5" x2="12" y2="14"/><circle cx="12" cy="17" r="0.8"/>',
    "file_check": '<path d="M6 2h8l5 5v13a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z"/><polyline points="14 2 14 7 19 7"/><path d="M9 14l2 2 4-4"/>',
    "arrow_right": '<line x1="4" y1="12" x2="20" y2="12"/><polyline points="14 6 20 12 14 18"/>',
}


def list_icons() -> List[str]:
    return sorted(ICONS.keys())


def render_icon(name: str, *, color: str = "currentColor", size: int = 20, stroke: float = 1.8) -> str:
    """Render one crisp inline SVG icon by name (defaults gracefully to ``sparkle``)."""
    key = str(name or "sparkle").strip().lower().replace("-", "_")
    body = ICONS.get(key) or ICONS["sparkle"]
    sz = max(12, min(64, int(size)))
    return (
        f'<svg viewBox="0 0 24 24" width="{sz}" height="{sz}" fill="none" '
        f'stroke="{escape(color, quote=True)}" stroke-width="{stroke:.1f}" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>'
    )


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


def svg_horizontal_bars(
    groups: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 560,
) -> str:
    """Grouped horizontal comparison bars (FACE.AI GTM p05 style) for dense proof."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#1D4ED8")
    surface_2 = _c(colors, "surface_2", "#E6E4DD")
    bar_track = _c(colors, "line", "#D5D2C8")

    # Normalize either [{"title": ..., "bars": [...]}] or flat [{"label": ..., "value": ...}]
    norm_groups: List[Dict[str, Any]] = []
    if groups and isinstance(groups[0], dict) and "bars" in groups[0]:
        norm_groups = [g for g in groups if isinstance(g, dict)]
    elif groups:
        norm_groups = [{"title": "", "bars": [g for g in groups if isinstance(g, dict)]}]

    label_w = 112
    val_w = 136
    bar_max_w = max(140, width - label_w - val_w - 20)
    y = 14
    content_sig = "|".join(
        f"{g.get('title','')}:{','.join(str(b.get('label','')) + '=' + str(b.get('value','')) for b in (g.get('bars') or []) if isinstance(b, dict))}"
        for g in norm_groups
    )
    grad_id = f"hb_{abs(hash((accent, width, len(norm_groups), content_sig))) % 9999983}"
    elems: List[str] = [
        f'<defs><linearGradient id="{grad_id}" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0%" stop-color="{escape(accent)}" stop-opacity="0.72"/>'
        f'<stop offset="100%" stop-color="{escape(accent)}" stop-opacity="1"/>'
        f'</linearGradient></defs>'
    ]
    for g_idx, grp in enumerate(norm_groups):
        g_title = str(grp.get("title") or "").strip()
        if g_title:
            elems.append(
                f'<text x="0" y="{y + 15}" fill="{escape(ink)}" font-size="16" font-weight="700" '
                f'font-family="var(--font-sans,sans-serif)">{escape(g_title)}</text>'
            )
            y += 30
        bars = [b for b in (grp.get("bars") or []) if isinstance(b, dict)]
        max_v = max([_safe_float(b.get("value"), 0.0) for b in bars] or [1.0])
        if max_v <= 0:
            max_v = 1.0
        for b_idx, bar in enumerate(bars):
            lbl = str(bar.get("label") or "")[:18]
            val = _safe_float(bar.get("value"), 0.0)
            val_txt = str(bar.get("display") or bar.get("text") or f"{val:g}")
            highlight = bool(bar.get("highlight") or (b_idx == 0 and not any(x.get("highlight") for x in bars)))
            frac = max(0.06, min(1.0, val / max_v))
            bw = round(bar_max_w * frac, 1)
            fill = f"url(#{grad_id})" if highlight else (
                _series_color(colors, chart_series, b_idx + 1) if len(norm_groups) == 1
                else (muted if b_idx == 1 else bar_track)
            )
            lbl_col = accent if highlight else muted
            lbl_wt = "700" if highlight else "500"
            elems.append(
                f'<text x="0" y="{y + 17}" fill="{escape(lbl_col)}" font-size="14" font-weight="{lbl_wt}" '
                f'font-family="var(--font-sans,sans-serif)">{escape(lbl)}</text>'
            )
            elems.append(
                f'<rect x="{label_w}" y="{y + 4}" width="{bar_max_w}" height="18" rx="4" '
                f'fill="{escape(surface_2)}" opacity="0.65"/>'
            )
            elems.append(
                f'<rect class="ds-anim-bar" style="animation-delay:{b_idx * 0.08:.2f}s" '
                f'x="{label_w}" y="{y + 4}" width="{bw}" height="18" rx="4" fill="{escape(fill)}"/>'
            )
            elems.append(
                f'<text x="{label_w + bw + 10:.1f}" y="{y + 18}" fill="{escape(accent if highlight else ink)}" '
                f'font-size="14" font-weight="{lbl_wt}" font-family="var(--font-mono,monospace)">{escape(val_txt)}</text>'
            )
            y += 30
        if g_idx < len(norm_groups) - 1:
            y += 14
    total_h = max(120, y + 6)
    return (
        f'<svg viewBox="0 0 {width} {total_h}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Horizontal comparison bar chart">{"".join(elems)}</svg>'
    )


def svg_vertical_bars(
    items: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 580,
    height: int = 270,
    title: str = "",
) -> str:
    """Clean vertical column chart with value tags and hairline baseline."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    line = _c(colors, "line", "#D5D2C8")
    accent = _c(colors, "accent", "#1D4ED8")
    rows = [r for r in items if isinstance(r, dict)][:8]
    if not rows:
        return ""
    top_pad = 44 if title else 28
    bottom_pad = 44
    plot_h = height - top_pad - bottom_pad
    max_v = max([_safe_float(r.get("value"), 0.0) for r in rows] or [1.0]) or 1.0
    elems: List[str] = []
    if title:
        elems.append(
            f'<text x="8" y="22" fill="{escape(ink)}" font-size="16" font-weight="700" '
            f'font-family="var(--font-sans,sans-serif)">{escape(title)}</text>'
        )
    # Subtle horizontal reference lines
    for frac in (0.25, 0.5, 0.75, 1.0):
        gy = top_pad + plot_h * (1.0 - frac)
        elems.append(
            f'<line x1="8" y1="{gy:.1f}" x2="{width - 8}" y2="{gy:.1f}" '
            f'stroke="{escape(line)}" stroke-width="1" stroke-dasharray="3 4" opacity="0.7"/>'
        )
    base_y = top_pad + plot_h
    elems.append(f'<line x1="8" y1="{base_y}" x2="{width - 8}" y2="{base_y}" stroke="{escape(line)}" stroke-width="1.5"/>')

    slot_w = (width - 32) / float(len(rows))
    bar_w = min(68.0, slot_w * 0.54)
    for idx, row in enumerate(rows):
        val = _safe_float(row.get("value"), 0.0)
        bh = max(8.0, plot_h * min(1.0, val / max_v))
        cx = 16 + slot_w * (idx + 0.5)
        bx = cx - bar_w / 2.0
        by = base_y - bh
        hi = bool(row.get("highlight"))
        fill = accent if hi else _series_color(colors, chart_series, idx)
        disp = str(row.get("display") or f"{val:g}")
        lbl = str(row.get("label") or "")[:14]
        elems.append(
            f'<rect class="ds-anim-vbar" style="animation-delay:{idx * 0.08:.2f}s" '
            f'x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="5" '
            f'fill="{escape(fill)}" opacity="{1.0 if hi else 0.88}"/>'
        )
        elems.append(
            f'<text x="{cx:.1f}" y="{by - 8:.1f}" text-anchor="middle" fill="{escape(accent if hi else ink)}" '
            f'font-size="14" font-weight="700" font-family="var(--font-mono,monospace)">{escape(disp)}</text>'
        )
        elems.append(
            f'<text x="{cx:.1f}" y="{base_y + 24}" text-anchor="middle" fill="{escape(muted)}" '
            f'font-size="13" font-family="var(--font-sans,sans-serif)">{escape(lbl)}</text>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Vertical bar chart">{"".join(elems)}</svg>'
    )


def svg_donut_chart(
    slices: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    center_value: str = "",
    center_label: str = "",
    width: int = 520,
    height: int = 240,
) -> str:
    """Modern ring/donut chart with center KPI and aligned legend."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    surface_2 = _c(colors, "surface_2", "#E6E4DD")
    rows = [r for r in slices if isinstance(r, dict) and _safe_float(r.get("value"), 0.0) > 0][:6]
    if not rows:
        return ""
    total = sum(_safe_float(r.get("value"), 0.0) for r in rows) or 1.0
    cx, cy, r = 112.0, height / 2.0, 78.0
    circum = 2.0 * math.pi * r
    elems: List[str] = [
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{escape(surface_2)}" stroke-width="24"/>'
    ]
    offset = 0.0
    for idx, row in enumerate(rows):
        val = _safe_float(row.get("value"), 0.0)
        frac = val / total
        seg = max(2.0, circum * frac - 2.0)
        col = _series_color(colors, chart_series, idx)
        elems.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{escape(col)}" stroke-width="24" '
            f'stroke-dasharray="{seg:.2f} {circum:.2f}" stroke-dashoffset="{-offset:.2f}" '
            f'transform="rotate(-90 {cx} {cy})"/>'
        )
        offset += circum * frac
        ly = 42 + idx * 34
        pct = f"{round(frac * 100)}%"
        disp = str(row.get("display") or pct)
        lbl = str(row.get("label") or "")[:18]
        elems.append(f'<rect x="242" y="{ly - 11}" width="12" height="12" rx="3" fill="{escape(col)}"/>')
        elems.append(
            f'<text x="264" y="{ly}" fill="{escape(ink)}" font-size="15" font-weight="600" '
            f'font-family="var(--font-sans,sans-serif)">{escape(lbl)}</text>'
        )
        elems.append(
            f'<text x="{width - 12}" y="{ly}" text-anchor="end" fill="{escape(muted)}" font-size="14" '
            f'font-weight="700" font-family="var(--font-mono,monospace)">{escape(disp)}</text>'
        )
    if center_value:
        elems.append(
            f'<text x="{cx}" y="{cy + 4}" text-anchor="middle" fill="{escape(ink)}" font-size="24" '
            f'font-weight="700" font-family="var(--font-mono,monospace)">{escape(center_value)}</text>'
        )
    if center_label:
        elems.append(
            f'<text x="{cx}" y="{cy + 24}" text-anchor="middle" fill="{escape(muted)}" font-size="12" '
            f'font-family="var(--font-sans,sans-serif)">{escape(center_label)}</text>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Donut share chart">{"".join(elems)}</svg>'
    )


def svg_sparkline(
    points: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    width: int = 540,
    height: int = 190,
    title: str = "",
) -> str:
    """Trend area sparkline with start/end annotations and crisp data nodes."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#2DD4BF")
    line = _c(colors, "line", "#D5D2C8")
    rows = [r for r in points if isinstance(r, dict)]
    if len(rows) < 2:
        return ""
    vals = [_safe_float(r.get("value"), 0.0) for r in rows]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    pad_l, pad_r, pad_t, pad_b = 26.0, 26.0, 38.0 if title else 24.0, 36.0
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    coords = [
        (pad_l + pw * i / (len(rows) - 1), pad_t + ph * (1.0 - (v - lo) / span))
        for i, v in enumerate(vals)
    ]
    pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area_str = f"{coords[0][0]:.1f},{pad_t + ph:.1f} " + pts_str + f" {coords[-1][0]:.1f},{pad_t + ph:.1f}"
    elems: List[str] = []
    if title:
        elems.append(
            f'<text x="8" y="20" fill="{escape(ink)}" font-size="15" font-weight="700" '
            f'font-family="var(--font-sans,sans-serif)">{escape(title)}</text>'
        )
    elems.append(f'<line x1="{pad_l}" y1="{pad_t + ph}" x2="{width - pad_r}" y2="{pad_t + ph}" stroke="{escape(line)}" stroke-width="1"/>')
    elems.append(f'<polygon class="ds-anim-rise" points="{area_str}" fill="{escape(accent)}" opacity="0.14"/>')
    elems.append(f'<polyline class="ds-anim-draw" points="{pts_str}" fill="none" stroke="{escape(accent)}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
    for idx, (row, (x, y)) in enumerate(zip(rows, coords)):
        is_last = idx == len(rows) - 1
        r = 5.5 if is_last else 3.5
        elems.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{escape(accent)}"/>')
        lbl = str(row.get("label") or "")[:10]
        if lbl and (idx in (0, len(rows) - 1) or len(rows) <= 6):
            elems.append(
                f'<text x="{x:.1f}" y="{pad_t + ph + 20}" text-anchor="middle" fill="{escape(muted)}" '
                f'font-size="12" font-family="var(--font-mono,monospace)">{escape(lbl)}</text>'
            )
        disp = str(row.get("display") or (f"{vals[idx]:g}" if is_last else ""))
        if disp:
            elems.append(
                f'<text x="{x:.1f}" y="{y - 10:.1f}" text-anchor="middle" fill="{escape(accent if is_last else ink)}" '
                f'font-size="13" font-weight="700" font-family="var(--font-mono,monospace)">{escape(disp)}</text>'
            )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Trend sparkline chart">{"".join(elems)}</svg>'
    )


def svg_quadrant_matrix(
    x_label: str,
    y_label: str,
    points: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    width: int = 580,
    height: int = 400,
) -> str:
    """2x2 competitive positioning matrix with highlighted target zone."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#1D4ED8")
    line = _c(colors, "line", "#D5D2C8")
    surface = _c(colors, "surface", "#FFFFFF")
    pad_l, pad_r, pad_t, pad_b = 52, 24, 28, 48
    pw, ph = width - pad_l - pad_r, height - pad_t - pad_b
    mx, my = pad_l + pw / 2.0, pad_t + ph / 2.0
    elems = [
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" rx="6" fill="{escape(surface)}" stroke="{escape(line)}"/>',
        f'<rect x="{mx}" y="{pad_t}" width="{pw / 2.0}" height="{ph / 2.0}" fill="{escape(accent)}" opacity="0.08"/>',
        f'<line x1="{mx}" y1="{pad_t}" x2="{mx}" y2="{pad_t + ph}" stroke="{escape(line)}" stroke-dasharray="4 4"/>',
        f'<line x1="{pad_l}" y1="{my}" x2="{pad_l + pw}" y2="{my}" stroke="{escape(line)}" stroke-dasharray="4 4"/>',
        f'<text x="{pad_l + pw / 2.0}" y="{height - 14}" text-anchor="middle" fill="{escape(muted)}" font-size="13" font-weight="600" font-family="var(--font-sans,sans-serif)">{escape(x_label)} →</text>',
        f'<text x="18" y="{pad_t + ph / 2.0}" text-anchor="middle" fill="{escape(muted)}" font-size="13" font-weight="600" font-family="var(--font-sans,sans-serif)" transform="rotate(-90 18 {pad_t + ph / 2.0})">{escape(y_label)} →</text>',
    ]
    for pt in [p for p in points if isinstance(p, dict)][:10]:
        px = pad_l + pw * max(0.06, min(0.94, _safe_float(pt.get("x"), 0.5)))
        py = pad_t + ph * (1.0 - max(0.08, min(0.92, _safe_float(pt.get("y"), 0.5))))
        hi = bool(pt.get("highlight"))
        lbl = str(pt.get("label") or "")[:20]
        if hi:
            elems.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="16" fill="{escape(accent)}" opacity="0.18"/>')
            elems.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="8" fill="{escape(accent)}"/>')
        else:
            elems.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" fill="{escape(muted)}" opacity="0.72"/>')
        anchor = "end" if px > pad_l + pw * 0.72 else "start"
        dx = -14 if anchor == "end" else 14
        elems.append(
            f'<text x="{px + dx:.1f}" y="{py + 5:.1f}" text-anchor="{anchor}" '
            f'fill="{escape(accent if hi else ink)}" font-size="{15 if hi else 13}" '
            f'font-weight="{700 if hi else 500}" font-family="var(--font-sans,sans-serif)">{escape(lbl)}</text>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="2x2 positioning matrix">{"".join(elems)}</svg>'
    )


def svg_pipeline_flow(
    steps: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    width: int = 1440,
    feedback_label: str = "",
) -> str:
    """Horizontal connected architecture pipeline with highlighted active core & optional return loop."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#0E7C7B")
    accent_2 = _c(colors, "accent_2", "#B86B43")
    surface = _c(colors, "surface", "#FFFFFF")
    surface_2 = _c(colors, "surface_2", "#EDEAE2")
    line = _c(colors, "line", "#D3CFC5")
    bg = _c(colors, "bg", "#F5F2EB")
    rows = [s for s in steps if isinstance(s, dict)][:5]
    if not rows:
        return ""
    n = len(rows)
    gap = 42
    pad_x = 18
    box_w = (width - pad_x * 2 - gap * (n - 1)) / float(n)
    box_h = 112
    box_y = 14
    total_h = 204 if feedback_label else 142
    elems: List[str] = []
    # Highlight either explicit active step or the core engine step
    has_active = any(bool(r.get("highlight") or r.get("active")) for r in rows)
    for idx, row in enumerate(rows):
        bx = pad_x + idx * (box_w + gap)
        active = bool(row.get("highlight") or row.get("active")) or (not has_active and idx == min(1, n - 1))
        fill = ink if active else (surface if idx % 2 == 0 else surface_2)
        stroke = accent if active else line
        t_col = bg if active else ink
        s_col = accent if active else accent_2
        d_col = surface_2 if active else muted
        no = str(row.get("no") or f"{idx + 1:02d}")
        kicker = str(row.get("kicker") or row.get("tag") or "")
        head = f"{no} · {kicker}" if kicker else no
        title = str(row.get("title") or row.get("name") or "")[:24]
        desc = str(row.get("desc") or row.get("sub") or "")[:34]
        elems.append(
            f'<rect x="{bx:.1f}" y="{box_y}" width="{box_w:.1f}" height="{box_h}" rx="8" '
            f'fill="{escape(fill)}" stroke="{escape(stroke)}" stroke-width="{2 if active else 1.2}"/>'
        )
        elems.append(
            f'<text x="{bx + 20:.1f}" y="{box_y + 30}" fill="{escape(s_col)}" font-size="13" font-weight="700" '
            f'font-family="var(--font-mono,monospace)">{escape(head)}</text>'
        )
        elems.append(
            f'<text x="{bx + 20:.1f}" y="{box_y + 62}" fill="{escape(t_col)}" font-size="20" font-weight="700" '
            f'font-family="var(--font-sans,sans-serif)">{escape(title)}</text>'
        )
        if desc:
            elems.append(
                f'<text x="{bx + 20:.1f}" y="{box_y + 90}" fill="{escape(d_col)}" font-size="14" '
                f'font-family="var(--font-sans,sans-serif)">{escape(desc)}</text>'
            )
        if idx < n - 1:
            ax1 = bx + box_w + 6
            ax2 = bx + box_w + gap - 6
            ay = box_y + box_h / 2.0
            elems.append(f'<line x1="{ax1:.1f}" y1="{ay:.1f}" x2="{ax2 - 6:.1f}" y2="{ay:.1f}" stroke="{escape(accent)}" stroke-width="2"/>')
            elems.append(f'<polygon points="{ax2:.1f},{ay:.1f} {ax2 - 9:.1f},{ay - 5:.1f} {ax2 - 9:.1f},{ay + 5:.1f}" fill="{escape(accent)}"/>')
    if feedback_label and n >= 2:
        from_x = pad_x + (n - 1) * (box_w + gap) + box_w / 2.0
        to_x = pad_x + (1 if n >= 3 else 0) * (box_w + gap) + box_w / 2.0
        ry = box_y + box_h + 44
        elems.append(
            f'<path class="ds-anim-flow" d="M {from_x:.1f} {box_y + box_h + 2} V {ry} H {to_x:.1f} V {box_y + box_h + 10}" '
            f'fill="none" stroke="{escape(accent)}" stroke-width="1.6" stroke-dasharray="6 5"/>'
        )
        elems.append(
            f'<polygon points="{to_x:.1f},{box_y + box_h + 2} {to_x - 5:.1f},{box_y + box_h + 11} '
            f'{to_x + 5:.1f},{box_y + box_h + 11}" fill="{escape(accent)}"/>'
        )
        mid_x = (from_x + to_x) / 2.0
        pill_w = min(460, max(220, len(feedback_label) * 16 + 44))
        elems.append(
            f'<rect x="{mid_x - pill_w / 2:.1f}" y="{ry - 16}" width="{pill_w}" height="32" rx="16" '
            f'fill="{escape(surface)}" stroke="{escape(accent)}" stroke-width="1.2"/>'
        )
        elems.append(
            f'<text x="{mid_x:.1f}" y="{ry + 5}" text-anchor="middle" fill="{escape(accent)}" font-size="14" '
            f'font-weight="600" font-family="var(--font-sans,sans-serif)">{escape(feedback_label)}</text>'
        )
    return (
        f'<svg viewBox="0 0 {width} {total_h}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Architecture pipeline diagram">{"".join(elems)}</svg>'
    )


def svg_hub_spoke(
    hub: Dict[str, Any],
    spokes: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    chart_series: Sequence[str] = (),
    width: int = 820,
    height: int = 310,
) -> str:
    """Core engine box branching to 3-4 color-coded modules (FACE.AI GTM p04 style)."""
    ink = _c(colors, "ink", "#F3F5F7")
    muted = _c(colors, "muted", "#97A6B4")
    accent = _c(colors, "accent", "#2DD4BF")
    surface = _c(colors, "surface", "#131920")
    line = _c(colors, "line", "#2A3642")
    rows = [s for s in spokes if isinstance(s, dict)][:4]
    if not rows:
        return ""
    hx, hy, hw, hh = 16, 20, 310, height - 40
    elems = [
        f'<rect x="{hx}" y="{hy}" width="{hw}" height="{hh}" rx="10" fill="{escape(surface)}" stroke="{escape(accent)}" stroke-width="1.8"/>',
        f'<text x="{hx + 22}" y="{hy + 34}" fill="{escape(accent)}" font-size="15" font-weight="700" font-family="var(--font-mono,monospace)">{escape(str(hub.get("title") or "Core Engine"))}</text>',
    ]
    hub_items = [str(x) for x in (hub.get("items") or []) if str(x).strip()][:4]
    for i, item in enumerate(hub_items):
        iy = hy + 72 + i * 44
        elems.append(
            f'<text x="{hx + 22}" y="{iy}" fill="{escape(ink)}" font-size="15" font-weight="500" '
            f'font-family="var(--font-sans,sans-serif)">{escape(item[:30])}</text>'
        )
    sx = 410
    sw = width - sx - 16
    n = len(rows)
    gap = 16
    sh = (hh - gap * (n - 1)) / float(n)
    mid_x = hx + hw + 44
    hub_cy = hy + hh / 2.0
    elems.append(f'<line x1="{hx + hw}" y1="{hub_cy:.1f}" x2="{mid_x}" y2="{hub_cy:.1f}" stroke="{escape(accent)}" stroke-width="1.8"/>')
    top_y = hy + sh / 2.0
    bot_y = hy + hh - sh / 2.0
    elems.append(f'<line x1="{mid_x}" y1="{top_y:.1f}" x2="{mid_x}" y2="{bot_y:.1f}" stroke="{escape(accent)}" stroke-width="1.6"/>')
    for idx, sp in enumerate(rows):
        sy = hy + idx * (sh + gap)
        scy = sy + sh / 2.0
        col = _series_color(colors, chart_series, idx)
        elems.append(f'<line x1="{mid_x}" y1="{scy:.1f}" x2="{sx - 8}" y2="{scy:.1f}" stroke="{escape(col)}" stroke-width="1.6"/>')
        elems.append(f'<polygon points="{sx},{scy:.1f} {sx - 8},{scy - 4.5:.1f} {sx - 8},{scy + 4.5:.1f}" fill="{escape(col)}"/>')
        elems.append(
            f'<rect x="{sx}" y="{sy:.1f}" width="{sw}" height="{sh:.1f}" rx="8" '
            f'fill="{escape(surface)}" stroke="{escape(col)}" stroke-width="1.4"/>'
        )
        stitle = str(sp.get("title") or "")[:20]
        sdesc = str(sp.get("desc") or "")[:30]
        elems.append(
            f'<text x="{sx + 18}" y="{scy + (0 if sdesc else 5):.1f}" fill="{escape(col)}" font-size="16" '
            f'font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(stitle)}</text>'
        )
        if sdesc:
            elems.append(
                f'<text x="{sx + 18}" y="{scy + 21:.1f}" fill="{escape(muted)}" font-size="14" '
                f'font-family="var(--font-sans,sans-serif)">{escape(sdesc)}</text>'
            )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Hub and spoke architecture">{"".join(elems)}</svg>'
    )


def svg_roadmap_timeline(
    milestones: Sequence[Dict[str, Any]],
    colors: Dict[str, str],
    *,
    width: int = 1440,
) -> str:
    """Horizontal connected milestone rail with status badges."""
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#1D4ED8")
    accent_2 = _c(colors, "accent_2", "#D97706")
    surface = _c(colors, "surface", "#FFFFFF")
    line = _c(colors, "line", "#D5D2C8")
    rows = [m for m in milestones if isinstance(m, dict)][:5]
    if not rows:
        return ""
    n = len(rows)
    height = 146
    rail_y = 54
    pad_x = 120
    step_x = (width - pad_x * 2) / float(max(1, n - 1)) if n > 1 else 0
    elems = [
        f'<line x1="{pad_x}" y1="{rail_y}" x2="{width - pad_x}" y2="{rail_y}" stroke="{escape(line)}" stroke-width="3"/>'
    ]
    for idx, row in enumerate(rows):
        cx = pad_x + idx * step_x if n > 1 else width / 2.0
        status = str(row.get("status") or ("done" if idx == 0 else ("active" if idx == 1 else "next"))).lower()
        phase = str(row.get("phase") or f"M{idx + 1}")
        title = str(row.get("title") or row.get("name") or "")[:22]
        sub = str(row.get("sub") or row.get("target") or "")[:24]
        col = accent if status in ("done", "active") else accent_2
        if idx > 0 and status in ("done", "active"):
            px = pad_x + (idx - 1) * step_x
            elems.append(f'<line x1="{px:.1f}" y1="{rail_y}" x2="{cx:.1f}" y2="{rail_y}" stroke="{escape(accent)}" stroke-width="3.5"/>')
        if status == "active":
            elems.append(f'<circle class="ds-anim-pulse" cx="{cx:.1f}" cy="{rail_y}" r="18" fill="{escape(accent)}" opacity="0.18"/>')
        elems.append(
            f'<circle cx="{cx:.1f}" cy="{rail_y}" r="10" fill="{escape(col if status != "next" else surface)}" '
            f'stroke="{escape(col)}" stroke-width="3"/>'
        )
        elems.append(
            f'<text x="{cx:.1f}" y="{rail_y - 24}" text-anchor="middle" fill="{escape(col)}" font-size="14" '
            f'font-weight="700" font-family="var(--font-mono,monospace)">{escape(phase)}</text>'
        )
        elems.append(
            f'<text x="{cx:.1f}" y="{rail_y + 36}" text-anchor="middle" fill="{escape(ink)}" font-size="17" '
            f'font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(title)}</text>'
        )
        if sub:
            elems.append(
                f'<text x="{cx:.1f}" y="{rail_y + 60}" text-anchor="middle" fill="{escape(muted)}" font-size="13" '
                f'font-family="var(--font-sans,sans-serif)">{escape(sub)}</text>'
            )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Roadmap timeline">{"".join(elems)}</svg>'
    )


def render_visual_spec(visual: Dict[str, Any], colors: Dict[str, str],
                       chart_series: Sequence[str] = ()) -> str:
    """Dispatch declarative visual block specs to inline SVG charts/diagrams."""
    if not isinstance(visual, dict):
        return ""
    kind = str(visual.get("kind") or visual.get("type") or "").strip().lower()
    if kind in ("horizontal_bars", "comparison_bars", "hbar"):
        return svg_horizontal_bars(visual.get("groups") or visual.get("bars") or [], colors, chart_series=chart_series)
    if kind in ("vertical_bars", "bar_chart", "vbar"):
        return svg_vertical_bars(visual.get("items") or [], colors, chart_series=chart_series, title=str(visual.get("title") or ""))
    if kind in ("donut", "ring", "pie"):
        return svg_donut_chart(
            visual.get("slices") or visual.get("items") or [], colors, chart_series=chart_series,
            center_value=str(visual.get("center_value") or ""), center_label=str(visual.get("center_label") or ""),
        )
    if kind in ("sparkline", "trend", "line"):
        return svg_sparkline(visual.get("points") or [], colors, title=str(visual.get("title") or ""))
    if kind in ("quadrant", "matrix", "2x2"):
        return svg_quadrant_matrix(
            str(visual.get("x_label") or visual.get("x_axis") or "能力覆盖"),
            str(visual.get("y_label") or visual.get("y_axis") or "精度与可靠性"),
            visual.get("points") or [], colors,
        )
    if kind in ("pipeline", "flow", "architecture"):
        return svg_pipeline_flow(
            visual.get("steps") or [], colors, feedback_label=str(visual.get("feedback_label") or ""),
        )
    if kind in ("hub_spoke", "engine_modules", "hub"):
        return svg_hub_spoke(visual.get("hub") or {}, visual.get("spokes") or [], colors, chart_series=chart_series)
    if kind in ("roadmap", "timeline"):
        return svg_roadmap_timeline(visual.get("milestones") or [], colors)
    if kind in ("isometric_stack", "iso_stack", "isometric", "layers_3d"):
        from . import svg_advanced
        return svg_advanced.svg_isometric_stack(visual.get("layers") or [], colors, chart_series=chart_series)
    if kind in ("mockup", "terminal", "dashboard", "ui_frame"):
        from . import svg_advanced
        payload = dict(visual)
        if kind in ("terminal", "dashboard") and not payload.get("mode"):
            payload["mode"] = kind
        return svg_advanced.svg_mockup_frame(payload, colors, chart_series=chart_series)
    if kind in ("funnel", "conversion"):
        from . import svg_advanced
        return svg_advanced.svg_funnel_chart(visual.get("stages") or visual.get("items") or [], colors, chart_series=chart_series)
    if kind in ("radar", "spider"):
        from . import svg_advanced
        return svg_advanced.svg_radar_chart(visual.get("axes") or [], visual.get("series") or [], colors, chart_series=chart_series)
    if kind in ("before_after", "contrast", "compare_flow"):
        from . import svg_advanced
        before = visual.get("before") or (
            {"title": visual.get("before_title") or "", "items": visual.get("before_points") or []}
            if visual.get("before_title") or visual.get("before_points") else {}
        )
        after = visual.get("after") or (
            {"title": visual.get("after_title") or "", "items": visual.get("after_points") or []}
            if visual.get("after_title") or visual.get("after_points") else {}
        )
        return svg_advanced.svg_before_after(before, after, colors, delta=str(visual.get("delta") or ""))
    if kind in ("band_timeline", "price_timeline", "range_timeline"):
        from . import svg_cinema
        return svg_cinema.svg_band_timeline(visual, colors, chart_series=chart_series)
    if kind in ("spotlight_bars", "cinema_bars"):
        from . import svg_cinema
        return svg_cinema.svg_spotlight_bars(visual, colors, chart_series=chart_series)
    if kind in ("cinematic_trend", "multi_trend"):
        from . import svg_cinema
        return svg_cinema.svg_cinematic_trend(visual, colors, chart_series=chart_series)
    if kind in ("receipt_audit", "invoice_diff", "billing_receipt"):
        from . import svg_diagrams
        return svg_diagrams.svg_receipt_audit(visual, colors)
    if kind in ("trust_boundary", "enclave", "zero_upload"):
        from . import svg_diagrams
        return svg_diagrams.svg_trust_boundary(visual, colors)
    if kind in ("spatial_projection", "sphere_frustum", "nle_timeline"):
        from . import svg_diagrams
        return svg_diagrams.svg_spatial_projection(visual, colors)
    if kind in ("feedback_loop", "flywheel", "pivot_loop"):
        from . import svg_diagrams
        return svg_diagrams.svg_feedback_loop(visual, colors)
    if kind in ("protocol_sequence", "sequence", "settlement_gate"):
        from . import svg_diagrams
        return svg_diagrams.svg_protocol_sequence(visual, colors)
    if kind in ("gantt_schedule", "gantt", "milestone_gantt"):
        from . import svg_diagrams
        return svg_diagrams.svg_gantt_schedule(visual, colors)
    if kind in ("fanout_architecture", "fanout", "neutral_hub"):
        from . import svg_diagrams
        return svg_diagrams.svg_fanout_architecture(visual, colors)
    if kind in ("metric_matrix", "scorecard", "kpi_matrix"):
        from . import svg_diagrams
        return svg_diagrams.svg_metric_matrix(visual, colors)
    if kind == "svg" and str(visual.get("svg") or "").strip():
        from . import svg_diagrams
        return svg_diagrams.render_bespoke_svg(str(visual["svg"]), colors)
    return ""
