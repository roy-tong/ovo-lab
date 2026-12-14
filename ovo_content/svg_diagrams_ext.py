"""Extended domain-native SVG diagrams: Gantt schedule, fan-out architecture & scorecard."""
from __future__ import annotations

from html import escape
from typing import Any, Dict, List


def _c(colors: Dict[str, str], key: str, fallback: str) -> str:
    val = str(colors.get(key) or "").strip()
    return val if val else fallback


def svg_gantt_schedule(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    width: int = 1040,
    height: int = 230,
) -> str:
    """Multi-track milestone Gantt schedule with phase columns and diamond gates."""
    surf = _c(colors, "surface", "#FFFFFF")
    surf2 = _c(colors, "surface_2", "#ECE7DC")
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#365B4C")
    accent2 = _c(colors, "accent_2", "#D9A441")
    line = _c(colors, "line", "#D5D2C8")

    phases = [str(p) for p in (spec.get("phases") or ["M1–M3", "M4–M6", "M7–M9", "M10–M12"])][:5]
    tracks = [t for t in (spec.get("tracks") or []) if isinstance(t, dict)][:4]
    if not tracks:
        tracks = [
            {"label": "开源标准占位", "start": 0.0, "end": 0.65, "tag": "1,000★ / 30+ PR", "highlight": True},
            {"label": "WASM 凭证与基线", "start": 0.25, "end": 0.80, "tag": "浏览器零安装验单"},
            {"label": "商业托管与主体", "start": 0.55, "end": 1.0, "tag": "新加坡 Topco / 试点"},
        ]

    left_w = 190
    plot_w = width - left_w - 28
    n_ph = max(2, len(phases))
    col_w = plot_w / n_ph
    elems: List[str] = [
        f'<rect x="6" y="6" width="{width - 12}" height="{height - 12}" rx="10" fill="{escape(surf)}" stroke="{escape(line)}"/>',
        f'<rect x="6" y="6" width="{width - 12}" height="38" rx="10" fill="{escape(surf2)}"/>',
        f'<rect x="6" y="32" width="{width - 12}" height="12" fill="{escape(surf2)}"/>',
        f'<text x="24" y="30" fill="{escape(muted)}" font-size="12.5" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">工作主线 / WORKSTREAM</text>',
    ]
    for i, ph in enumerate(phases):
        px = left_w + i * col_w
        elems.append(
            f'<line x1="{px:.1f}" y1="44" x2="{px:.1f}" y2="{height - 10}" stroke="{escape(line)}" stroke-width="1" stroke-dasharray="4 4"/>'
        )
        elems.append(
            f'<text x="{px + col_w / 2:.1f}" y="30" text-anchor="middle" fill="{escape(ink)}" '
            f'font-size="13" font-weight="700" font-family="var(--font-mono,monospace)">{escape(ph[:16])}</text>'
        )

    row_h = int((height - 62) / max(1, len(tracks)))
    for i, trk in enumerate(tracks):
        ry = 56 + i * row_h
        s = max(0.0, min(0.95, float(trk.get("start", 0.0))))
        e = max(s + 0.12, min(1.0, float(trk.get("end", 1.0))))
        hi = bool(trk.get("highlight"))
        col = accent if hi else accent2
        bx = left_w + s * plot_w
        bw = max(80.0, (e - s) * plot_w)
        elems.append(
            f'<text x="24" y="{ry + row_h * 0.56:.1f}" fill="{escape(ink)}" font-size="14" font-weight="700" '
            f'font-family="var(--font-sans,sans-serif)">{escape(str(trk.get("label") or "")[:14])}</text>'
        )
        elems.append(
            f'<rect class="ds-anim-bar" style="animation-delay:{i * 0.1:.2f}s" '
            f'x="{bx:.1f}" y="{ry + 6}" width="{bw:.1f}" height="{max(26, row_h - 14)}" rx="6" '
            f'fill="{escape(col)}" fill-opacity="{0.26 if hi else 0.18}" stroke="{escape(col)}" stroke-width="1.6"/>'
        )
        elems.append(
            f'<text x="{bx + 14:.1f}" y="{ry + row_h * 0.56:.1f}" fill="{escape(ink)}" '
            f'font-size="13" font-weight="700" font-family="var(--font-sans,sans-serif)">'
            f'{escape(str(trk.get("tag") or "")[:28])}</text>'
        )
        # Milestone diamond at bar end
        mx = bx + bw
        my = ry + 6 + max(26, row_h - 14) / 2.0
        elems.append(
            f'<polygon points="{mx:.1f},{my - 7:.1f} {mx + 7:.1f},{my:.1f} {mx:.1f},{my + 7:.1f} {mx - 7:.1f},{my:.1f}" '
            f'fill="{escape(col)}"/>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Milestone Gantt schedule">{"".join(elems)}</svg>'
    )


def svg_fanout_architecture(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    width: int = 620,
    height: int = 400,
) -> str:
    """Multi-input → Central Neutral Compiler/Core → Multi-output Bezier routing schematic."""
    surf = _c(colors, "surface", "#131920")
    surf2 = _c(colors, "surface_2", "#1A232D")
    ink = _c(colors, "ink", "#F3F5F7")
    muted = _c(colors, "muted", "#8A99A8")
    accent = _c(colors, "accent", "#2DD4BF")
    accent2 = _c(colors, "accent_2", "#E2B45C")
    line = _c(colors, "line", "#2A3642")

    inputs = [x for x in (spec.get("inputs") or []) if isinstance(x, dict)][:4]
    outputs = [x for x in (spec.get("outputs") or []) if isinstance(x, dict)][:4]
    center = spec.get("center") if isinstance(spec.get("center"), dict) else {}
    c_title = str(center.get("title") or "UEP CORE")
    c_sub = str(center.get("sub") or "确定性中间层")

    cx, cy = width / 2.0, height / 2.0
    cw, ch = 154, 108
    elems: List[str] = []

    def _draw_col(items: List[Dict[str, Any]], x: float, is_right: bool) -> None:
        if not items:
            return
        nw = 178
        nh = min(68, int((height - 56) / len(items)) - 12)
        gap = (height - 44 - len(items) * nh) / max(1, len(items) - 1) if len(items) > 1 else 0
        for idx, it in enumerate(items):
            ny = (height - nh) / 2.0 if len(items) == 1 else (22 + idx * (nh + gap))
            blocked = bool(it.get("blocked"))
            hi = bool(it.get("highlight"))
            col = accent2 if blocked else (accent if hi else line)
            # Bezier curve to center hub
            x_start = x if is_right else (x + nw)
            x_end = (cx + cw / 2.0) if is_right else (cx - cw / 2.0)
            y_mid = ny + nh / 2.0
            c1x = (x_start + x_end) / 2.0
            dash_attr = 'stroke-dasharray="5 4"' if blocked else ""
            elems.append(
                f'<path d="M {x_end:.1f} {cy:.1f} C {c1x:.1f} {cy:.1f}, {c1x:.1f} {y_mid:.1f}, {x_start:.1f} {y_mid:.1f}" '
                f'fill="none" stroke="{escape(accent2 if blocked else accent)}" stroke-width="{2.0 if (hi or blocked) else 1.4}" '
                f'{dash_attr} opacity="{0.9 if (hi or blocked) else 0.55}"/>'
            )
            elems.append(
                f'<rect x="{x:.0f}" y="{ny:.0f}" width="{nw}" height="{nh}" rx="9" '
                f'fill="{escape(surf)}" stroke="{escape(col)}" stroke-width="{1.8 if (hi or blocked) else 1.2}"/>'
            )
            elems.append(
                f'<text x="{x + 14:.0f}" y="{ny + nh * 0.44:.0f}" fill="{escape(accent2 if blocked else (accent if hi else ink))}" '
                f'font-size="13" font-weight="700" font-family="var(--font-sans,sans-serif)">'
                f'{escape(str(it.get("title") or "")[:16])}</text>'
            )
            elems.append(
                f'<text x="{x + 14:.0f}" y="{ny + nh * 0.78:.0f}" fill="{escape(muted)}" '
                f'font-size="11" font-family="var(--font-mono,monospace)">'
                f'{escape(str(it.get("status") or it.get("desc") or "")[:20])}</text>'
            )

    _draw_col(inputs, 14, is_right=False)
    _draw_col(outputs, width - 192, is_right=True)

    # Center neutral hub
    elems.append(
        f'<rect x="{cx - cw / 2:.0f}" y="{cy - ch / 2:.0f}" width="{cw}" height="{ch}" rx="14" '
        f'fill="{escape(surf2)}" stroke="{escape(accent)}" stroke-width="2.2"/>'
    )
    elems.append(
        f'<text x="{cx:.0f}" y="{cy - 4:.0f}" text-anchor="middle" fill="{escape(accent)}" '
        f'font-size="16" font-weight="700" font-family="var(--font-mono,monospace)">{escape(c_title[:14])}</text>'
    )
    elems.append(
        f'<text x="{cx:.0f}" y="{cy + 20:.0f}" text-anchor="middle" fill="{escape(ink)}" '
        f'font-size="12.5" font-weight="600" font-family="var(--font-sans,sans-serif)">{escape(c_sub[:14])}</text>'
    )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Neutral hub fan-out architecture">{"".join(elems)}</svg>'
    )


def svg_metric_matrix(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    width: int = 580,
    height: int = 400,
) -> str:
    """Honest heterogeneous-unit scorecard matrix (never forces mixed units on fake bars)."""
    surf = _c(colors, "surface", "#131920")
    surf2 = _c(colors, "surface_2", "#1A232D")
    ink = _c(colors, "ink", "#F3F5F7")
    muted = _c(colors, "muted", "#8A99A8")
    accent = _c(colors, "accent", "#2DD4BF")
    accent2 = _c(colors, "accent_2", "#E2B45C")
    line = _c(colors, "line", "#2A3642")

    title = str(spec.get("title") or "VERIFIED ENGINEERING SCORECARD")
    items = [x for x in (spec.get("items") or []) if isinstance(x, dict)][:4]
    footer = str(spec.get("footer") or "")

    elems: List[str] = [
        f'<text x="14" y="28" fill="{escape(ink)}" font-size="15" font-weight="700" '
        f'font-family="var(--font-sans,sans-serif)">{escape(title[:34])}</text>',
    ]
    cw = (width - 42) / 2.0
    ch = 136 if footer else 160
    for idx, it in enumerate(items):
        col_i = idx % 2
        row_i = idx // 2
        x = 14 + col_i * (cw + 14)
        y = 46 + row_i * (ch + 14)
        hi = bool(it.get("highlight") or idx == 0)
        bar_col = accent if hi else accent2
        elems.append(
            f'<rect x="{x:.0f}" y="{y:.0f}" width="{cw:.0f}" height="{ch}" rx="11" '
            f'fill="{escape(surf)}" stroke="{escape(bar_col if hi else line)}" stroke-width="{1.8 if hi else 1.2}"/>'
        )
        elems.append(
            f'<rect x="{x:.0f}" y="{y:.0f}" width="5" height="{ch}" rx="2.5" fill="{escape(bar_col)}"/>'
        )
        elems.append(
            f'<text x="{x + 20:.0f}" y="{y + 28:.0f}" fill="{escape(muted)}" font-size="11.5" font-weight="700" '
            f'font-family="var(--font-mono,monospace)">{escape(str(it.get("kicker") or "")[:20])}</text>'
        )
        elems.append(
            f'<text x="{x + 20:.0f}" y="{y + 72:.0f}" fill="{escape(accent if hi else ink)}" font-size="30" font-weight="700" '
            f'font-family="var(--font-mono,monospace)">{escape(str(it.get("value") or "")[:14])}</text>'
        )
        elems.append(
            f'<text x="{x + 20:.0f}" y="{y + 100:.0f}" fill="{escape(ink)}" font-size="13.5" font-weight="600" '
            f'font-family="var(--font-sans,sans-serif)">{escape(str(it.get("label") or "")[:18])}</text>'
        )
        if it.get("sub"):
            elems.append(
                f'<text x="{x + 20:.0f}" y="{y + 122:.0f}" fill="{escape(muted)}" font-size="11.5" '
                f'font-family="var(--font-sans,sans-serif)">{escape(str(it.get("sub") or "")[:24])}</text>'
            )

    if footer:
        fy = height - 52
        elems.append(
            f'<rect x="14" y="{fy}" width="{width - 28}" height="40" rx="8" '
            f'fill="{escape(surf2)}" stroke="{escape(line)}"/>'
        )
        elems.append(
            f'<text x="{width / 2:.0f}" y="{fy + 25}" text-anchor="middle" fill="{escape(accent)}" '
            f'font-size="13" font-weight="700" font-family="var(--font-mono,monospace)">{escape(footer[:48])}</text>'
        )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Verified engineering scorecard matrix">{"".join(elems)}</svg>'
    )
