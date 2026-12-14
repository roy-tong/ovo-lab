"""Domain-native structural, protocol, and narrative SVG diagram generators.

Every generator adapts automatically to the deck's single unified color palette
tokens (light or dark polarity) so bespoke content diagrams harmonize cleanly
without repeating generic bar/box templates.
"""
from __future__ import annotations

import math
from html import escape
from typing import Any, Dict, List, Sequence


def _c(colors: Dict[str, str], key: str, fallback: str) -> str:
    val = str(colors.get(key) or "").strip()
    return val if val else fallback


def _is_dark_hex(hex_color: str) -> bool:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return False
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return False
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) < 130.0


def render_bespoke_svg(raw_svg: str, colors: Dict[str, str]) -> str:
    """Interpolate {{token}} placeholders in custom inline SVG with active palette."""
    out = str(raw_svg or "")
    if not out:
        return ""
    tokens = {
        "{{bg}}": _c(colors, "bg", "#F5F2EB"),
        "{{surface}}": _c(colors, "surface", "#FFFFFF"),
        "{{surface_2}}": _c(colors, "surface_2", "#ECE7DC"),
        "{{ink}}": _c(colors, "ink", "#14181D"),
        "{{muted}}": _c(colors, "muted", "#5A6572"),
        "{{accent}}": _c(colors, "accent", "#365B4C"),
        "{{accent_2}}": _c(colors, "accent_2", "#D9A441"),
        "{{line}}": _c(colors, "line", "#D5D2C8"),
    }
    for k, v in tokens.items():
        out = out.replace(k, escape(v))
    return out


def svg_receipt_audit(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    width: int = 580,
    height: int = 410,
) -> str:
    """Invoice/receipt audit diff diagram with line-item mismatch & SHA-256 stamp."""
    bg = _c(colors, "bg", "#F5F2EB")
    surf = _c(colors, "surface", "#FFFFFF")
    surf2 = _c(colors, "surface_2", "#ECE7DC")
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#365B4C")
    accent2 = _c(colors, "accent_2", "#D9A441")
    line = _c(colors, "line", "#D5D2C8")

    title = str(spec.get("title") or "AI AGENT INVOICE AUDIT RECEIPT")
    subtitle = str(spec.get("subtitle") or "LOCAL WASM VERIFICATION · ZERO UPLOAD")
    rows = [r for r in (spec.get("rows") or []) if isinstance(r, dict)][:5]
    if not rows:
        rows = [
            {"item": "Prompt Input (120k tok)", "billed": "$1.80", "verified": "$1.80", "flag": "OK"},
            {"item": "Prompt Cache Hit (80%)", "billed": "$1.95", "verified": "$0.29", "flag": "DIFF"},
            {"item": "Historical Rate Window", "billed": "$0.75", "verified": "$0.75", "flag": "OK"},
        ]
    billed_total = str(spec.get("billed_total") or "$4.50")
    verified_total = str(spec.get("verified_total") or "$2.84")
    delta_label = str(spec.get("delta_label") or "实测多计 +$1.66 (36.9%)")
    stamp = str(spec.get("stamp") or "SHA-256 VERIFIED · 0 BYTES UPLOADED")

    elems: List[str] = [
        f'<rect x="14" y="10" width="{width - 28}" height="{height - 20}" rx="12" '
        f'fill="{escape(surf)}" stroke="{escape(line)}" stroke-width="1.5"/>',
        f'<rect x="14" y="10" width="{width - 28}" height="56" rx="12" fill="{escape(surf2)}"/>',
        f'<rect x="14" y="54" width="{width - 28}" height="12" fill="{escape(surf2)}"/>',
        f'<circle cx="38" cy="38" r="7" fill="{escape(accent)}"/>',
        f'<text x="54" y="34" fill="{escape(ink)}" font-size="14" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">{escape(title[:38])}</text>',
        f'<text x="54" y="52" fill="{escape(muted)}" font-size="11" '
        f'font-family="var(--font-mono,monospace)">{escape(subtitle[:48])}</text>',
        # Column headers
        f'<text x="34" y="90" fill="{escape(muted)}" font-size="11.5" font-weight="700" '
        f'font-family="var(--font-sans,sans-serif)">计费明细项</text>',
        f'<text x="328" y="90" text-anchor="end" fill="{escape(muted)}" font-size="11.5" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">卖方自报</text>',
        f'<text x="436" y="90" text-anchor="end" fill="{escape(accent)}" font-size="11.5" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">本地核验</text>',
        f'<text x="{width - 34}" y="90" text-anchor="end" fill="{escape(muted)}" font-size="11.5" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">判定</text>',
        f'<line x1="30" y1="100" x2="{width - 30}" y2="100" stroke="{escape(line)}" stroke-width="1"/>',
    ]

    row_y = 112
    row_step = min(48, int(185 / max(1, len(rows))))
    for idx, row in enumerate(rows):
        flag = str(row.get("flag") or "OK").upper()
        is_diff = flag not in ("OK", "PASS", "MATCH")
        if is_diff:
            elems.append(
                f'<rect x="26" y="{row_y - 4}" width="{width - 52}" height="{row_step - 6}" rx="6" '
                f'fill="{escape(accent2)}" fill-opacity="0.14" stroke="{escape(accent2)}" stroke-opacity="0.55"/>'
            )
        cy = row_y + (row_step - 6) * 0.56
        elems.append(
            f'<text x="36" y="{cy:.1f}" fill="{escape(ink)}" font-size="13" font-weight="{"700" if is_diff else "500"}" '
            f'font-family="var(--font-sans,sans-serif)">{escape(str(row.get("item") or "")[:24])}</text>'
        )
        elems.append(
            f'<text x="328" y="{cy:.1f}" text-anchor="end" fill="{escape(muted)}" font-size="13" '
            f'font-family="var(--font-mono,monospace)">{escape(str(row.get("billed") or ""))}</text>'
        )
        elems.append(
            f'<text x="436" y="{cy:.1f}" text-anchor="end" fill="{escape(accent if not is_diff else accent2)}" '
            f'font-size="13" font-weight="700" font-family="var(--font-mono,monospace)">'
            f'{escape(str(row.get("verified") or ""))}</text>'
        )
        badge_col = accent2 if is_diff else accent
        elems.append(
            f'<rect x="{width - 96}" y="{row_y + 4}" width="62" height="22" rx="4" '
            f'fill="{escape(badge_col)}" fill-opacity="0.18"/>'
        )
        elems.append(
            f'<text x="{width - 65}" y="{row_y + 19}" text-anchor="middle" fill="{escape(badge_col)}" '
            f'font-size="11" font-weight="700" font-family="var(--font-mono,monospace)">{escape(flag[:8])}</text>'
        )
        if idx < len(rows) - 1 and not is_diff:
            elems.append(
                f'<line x1="34" y1="{row_y + row_step - 4}" x2="{width - 34}" y2="{row_y + row_step - 4}" '
                f'stroke="{escape(line)}" stroke-width="0.8" stroke-dasharray="3 3" opacity="0.7"/>'
            )
        row_y += row_step

    # Summary totals band
    sum_y = height - 108
    elems.append(
        f'<line x1="28" y1="{sum_y}" x2="{width - 28}" y2="{sum_y}" '
        f'stroke="{escape(line)}" stroke-width="1.4" stroke-dasharray="6 4"/>'
    )
    elems.append(
        f'<text x="36" y="{sum_y + 30}" fill="{escape(muted)}" font-size="12" font-weight="600" '
        f'font-family="var(--font-sans,sans-serif)">账单合计对比</text>'
    )
    elems.append(
        f'<text x="328" y="{sum_y + 32}" text-anchor="end" fill="{escape(muted)}" font-size="18" font-weight="700" '
        f'font-family="var(--font-mono,monospace)" text-decoration="line-through">{escape(billed_total)}</text>'
    )
    elems.append(
        f'<text x="436" y="{sum_y + 32}" text-anchor="end" fill="{escape(accent)}" font-size="22" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">{escape(verified_total)}</text>'
    )
    # Delta pill + cryptographic stamp
    elems.append(
        f'<rect x="30" y="{sum_y + 48}" width="{width - 60}" height="38" rx="8" '
        f'fill="{escape(accent)}" fill-opacity="0.12" stroke="{escape(accent)}" stroke-opacity="0.45"/>'
    )
    elems.append(
        f'<text x="46" y="{sum_y + 72}" fill="{escape(accent2)}" font-size="13" font-weight="700" '
        f'font-family="var(--font-sans,sans-serif)">{escape(delta_label[:26])}</text>'
    )
    elems.append(
        f'<text x="{width - 44}" y="{sum_y + 71}" text-anchor="end" fill="{escape(accent)}" font-size="11.5" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">{escape(stamp[:34])}</text>'
    )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Invoice audit receipt">{"".join(elems)}</svg>'
    )


def svg_trust_boundary(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    width: int = 660,
    height: int = 400,
) -> str:
    """Zero-upload enclave boundary schematic: raw assets stay local, only signed hash exits."""
    surf = _c(colors, "surface", "#FFFFFF")
    surf2 = _c(colors, "surface_2", "#ECE7DC")
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#365B4C")
    accent2 = _c(colors, "accent_2", "#D9A441")
    line = _c(colors, "line", "#D5D2C8")

    local_title = str(spec.get("local_title") or "CLIENT LOCAL ENCLAVE · 原始数据永不离境")
    ext_title = str(spec.get("external_title") or "EXTERNAL AUDITOR / GATE")
    local_nodes = [n for n in (spec.get("local_nodes") or []) if isinstance(n, dict)][:3]
    if not local_nodes:
        local_nodes = [
            {"tag": "RAW LOGS", "title": "原始 Prompt 与计费明细", "desc": "停留在本地磁盘 / 浏览器内存"},
            {"tag": "WASM CORE", "title": "Rust + WASM 离线校验核", "desc": "472 组字节一致确定性向量"},
            {"tag": "VERDICT", "title": "七态聚合判决引擎", "desc": "缺证即报「未证实」，零猜测"},
        ]
    receipt_title = str(spec.get("receipt_title") or "SIGNED PROOF RECEIPT")
    receipt_meta = str(spec.get("receipt_meta") or "SHA-256 · 2 KB · ZERO PII")
    ext_nodes = [n for n in (spec.get("external_nodes") or []) if isinstance(n, dict)][:2]
    if not ext_nodes:
        ext_nodes = [
            {"title": "财务 / 买方审计复核", "desc": "只验签名与口径，不碰原始日志"},
            {"title": "自动结算 / 上游集成", "desc": "PASS 放行 · FAIL / 缺证阻断"},
        ]

    wall_x = 342
    elems: List[str] = [
        # Left local enclave box
        f'<rect x="14" y="18" width="{wall_x - 24}" height="{height - 36}" rx="14" '
        f'fill="{escape(accent)}" fill-opacity="0.07" stroke="{escape(accent)}" stroke-width="2" stroke-dasharray="8 5"/>',
        f'<rect x="28" y="8" width="276" height="24" rx="5" fill="{escape(accent)}"/>',
        f'<text x="166" y="24" text-anchor="middle" fill="{escape(_c(colors, "bg", "#FFFFFF"))}" '
        f'font-size="11" font-weight="700" font-family="var(--font-mono,monospace)">{escape(local_title[:34])}</text>',
    ]

    # Local nodes stacked cleanly inside enclave
    ny = 56
    n_step = int((height - 96) / max(1, len(local_nodes)))
    for i, node in enumerate(local_nodes):
        hi = i == 1
        elems.append(
            f'<rect x="30" y="{ny}" width="{wall_x - 56}" height="{n_step - 16}" rx="10" '
            f'fill="{escape(surf)}" stroke="{escape(accent if hi else line)}" stroke-width="{1.8 if hi else 1.2}"/>'
        )
        elems.append(
            f'<text x="46" y="{ny + 22}" fill="{escape(accent if hi else accent2)}" font-size="11" font-weight="700" '
            f'font-family="var(--font-mono,monospace)">{escape(str(node.get("tag") or f"STEP 0{i+1}"))}</text>'
        )
        elems.append(
            f'<text x="46" y="{ny + 44}" fill="{escape(ink)}" font-size="14.5" font-weight="700" '
            f'font-family="var(--font-sans,sans-serif)">{escape(str(node.get("title") or "")[:22])}</text>'
        )
        elems.append(
            f'<text x="46" y="{ny + 65}" fill="{escape(muted)}" font-size="12" '
            f'font-family="var(--font-sans,sans-serif)">{escape(str(node.get("desc") or "")[:28])}</text>'
        )
        if i < len(local_nodes) - 1:
            ax = 30 + (wall_x - 56) / 2
            elems.append(
                f'<line x1="{ax:.0f}" y1="{ny + n_step - 16}" x2="{ax:.0f}" y2="{ny + n_step}" '
                f'stroke="{escape(accent)}" stroke-width="1.6"/>'
            )
        ny += n_step

    # Firewall barrier label
    mid_y = height / 2.0
    elems.append(
        f'<line x1="{wall_x + 14}" y1="36" x2="{wall_x + 14}" y2="{height - 36}" '
        f'stroke="{escape(accent2)}" stroke-width="2" stroke-dasharray="4 4"/>'
    )
    elems.append(
        f'<rect x="{wall_x - 42}" y="{mid_y - 26:.0f}" width="112" height="52" rx="8" '
        f'fill="{escape(surf2)}" stroke="{escape(accent2)}" stroke-width="1.8"/>'
    )
    elems.append(
        f'<text x="{wall_x + 14}" y="{mid_y - 5:.0f}" text-anchor="middle" fill="{escape(accent2)}" '
        f'font-size="10.5" font-weight="700" font-family="var(--font-mono,monospace)">{escape(receipt_title[:16])}</text>'
    )
    elems.append(
        f'<text x="{wall_x + 14}" y="{mid_y + 14:.0f}" text-anchor="middle" fill="{escape(ink)}" '
        f'font-size="10.5" font-weight="600" font-family="var(--font-mono,monospace)">{escape(receipt_meta[:18])}</text>'
    )
    # Arrow crossing boundary
    elems.append(
        f'<line x1="{wall_x + 70}" y1="{mid_y:.0f}" x2="{wall_x + 92}" y2="{mid_y:.0f}" '
        f'stroke="{escape(accent2)}" stroke-width="2.2"/>'
    )
    elems.append(
        f'<polygon points="{wall_x + 98},{mid_y:.0f} {wall_x + 89},{mid_y - 5:.0f} {wall_x + 89},{mid_y + 5:.0f}" '
        f'fill="{escape(accent2)}"/>'
    )

    # Right external zone
    rx = wall_x + 102
    rw = width - rx - 14
    elems.append(
        f'<rect x="{rx}" y="38" width="{rw}" height="{height - 76}" rx="12" '
        f'fill="{escape(surf2)}" fill-opacity="0.55" stroke="{escape(line)}" stroke-width="1.2"/>'
    )
    elems.append(
        f'<text x="{rx + rw / 2:.0f}" y="62" text-anchor="middle" fill="{escape(muted)}" '
        f'font-size="11" font-weight="700" font-family="var(--font-mono,monospace)">{escape(ext_title[:24])}</text>'
    )
    ey = 84
    e_step = int((height - 140) / max(1, len(ext_nodes)))
    for node in ext_nodes:
        elems.append(
            f'<rect x="{rx + 12}" y="{ey}" width="{rw - 24}" height="{e_step - 16}" rx="9" '
            f'fill="{escape(surf)}" stroke="{escape(line)}" stroke-width="1.2"/>'
        )
        elems.append(
            f'<text x="{rx + 24}" y="{ey + 32}" fill="{escape(ink)}" font-size="13.5" font-weight="700" '
            f'font-family="var(--font-sans,sans-serif)">{escape(str(node.get("title") or "")[:16])}</text>'
        )
        elems.append(
            f'<text x="{rx + 24}" y="{ey + 56}" fill="{escape(muted)}" font-size="11.5" '
            f'font-family="var(--font-sans,sans-serif)">{escape(str(node.get("desc") or "")[:20])}</text>'
        )
        ey += e_step

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Zero-upload trust boundary diagram">{"".join(elems)}</svg>'
    )


def svg_spatial_projection(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    width: int = 620,
    height: int = 410,
) -> str:
    """360° equirectangular sphere → 4-DOF camera frustum → 16:9 NLE multi-track timeline."""
    surf = _c(colors, "surface", "#131920")
    surf2 = _c(colors, "surface_2", "#1A232D")
    ink = _c(colors, "ink", "#F3F5F7")
    muted = _c(colors, "muted", "#8A99A8")
    accent = _c(colors, "accent", "#2DD4BF")
    accent2 = _c(colors, "accent_2", "#E2B45C")
    line = _c(colors, "line", "#2A3642")

    title = str(spec.get("title") or "360° SPHERE → 4-DOF FRUSTUM → NLE TIMELINE")
    dof_label = str(spec.get("dof_label") or "Yaw · Pitch · Roll · FOV")
    metric_badge = str(spec.get("metric_badge") or "5.7K → 11.02s · SSIM 0.99912")
    tracks = [str(t) for t in (spec.get("tracks") or ["V1 · 16:9 Reframe Clip", "KF · 4-DOF Camera Spline", "A1 · 48kHz Spatial Sync (0.996)"])][:3]

    cx, cy, r = 136, 152, 86
    elems: List[str] = [
        f'<defs><radialGradient id="sp_glow" cx="50%" cy="50%" r="55%">'
        f'<stop offset="0%" stop-color="{escape(accent)}" stop-opacity="0.22"/>'
        f'<stop offset="100%" stop-color="{escape(accent)}" stop-opacity="0"/>'
        f'</radialGradient></defs>',
        f'<text x="16" y="26" fill="{escape(ink)}" font-size="13.5" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">{escape(title[:46])}</text>',
        f'<rect x="{width - 216}" y="8" width="202" height="24" rx="5" '
        f'fill="{escape(accent)}" fill-opacity="0.16" stroke="{escape(accent)}" stroke-opacity="0.45"/>',
        f'<text x="{width - 115}" y="24" text-anchor="middle" fill="{escape(accent)}" '
        f'font-size="11" font-weight="700" font-family="var(--font-mono,monospace)">{escape(metric_badge[:28])}</text>',
        # 360 Wireframe sphere
        f'<circle cx="{cx}" cy="{cy}" r="{r + 18}" fill="url(#sp_glow)"/>',
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{escape(surf2)}" fill-opacity="0.55" stroke="{escape(line)}" stroke-width="1.5"/>',
        f'<ellipse cx="{cx}" cy="{cy}" rx="{r}" ry="28" fill="none" stroke="{escape(line)}" stroke-width="1" stroke-dasharray="4 4"/>',
        f'<ellipse cx="{cx}" cy="{cy}" rx="34" ry="{r}" fill="none" stroke="{escape(line)}" stroke-width="1" stroke-dasharray="4 4"/>',
        f'<ellipse cx="{cx}" cy="{cy}" rx="64" ry="{r}" fill="none" stroke="{escape(line)}" stroke-width="0.9" opacity="0.6"/>',
        # Spherical camera trajectory spline across sphere
        f'<path class="ds-anim-line" d="M {cx - 56} {cy + 24} C {cx - 18} {cy - 44}, {cx + 22} {cy + 14}, {cx + 58} {cy - 22}" '
        f'fill="none" stroke="{escape(accent2)}" stroke-width="2.6" stroke-linecap="round"/>',
        f'<circle cx="{cx - 56}" cy="{cy + 24}" r="4.5" fill="{escape(accent2)}"/>',
        f'<circle cx="{cx + 58}" cy="{cy - 22}" r="5.5" fill="{escape(accent)}" stroke="{escape(ink)}" stroke-width="1.5"/>',
        # Camera frustum projection cone from sphere node to 16:9 viewport
        f'<polygon points="{cx + 58},{cy - 22} 336,78 336,216" fill="{escape(accent)}" fill-opacity="0.12" '
        f'stroke="{escape(accent)}" stroke-width="1.2" stroke-dasharray="5 3"/>',
        f'<text x="{cx}" y="{cy + r + 22}" text-anchor="middle" fill="{escape(muted)}" font-size="11.5" '
        f'font-family="var(--font-mono,monospace)">360° RAW (.insv / .osv)</text>',
        f'<text x="274" y="240" text-anchor="middle" fill="{escape(accent2)}" font-size="11" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">{escape(dof_label[:26])}</text>',
        # 16:9 Rectilinear Output Viewport
        f'<rect x="336" y="78" width="262" height="138" rx="10" fill="{escape(surf)}" stroke="{escape(accent)}" stroke-width="2"/>',
        # Rule-of-thirds composition guides inside viewport
        f'<line x1="423" y1="78" x2="423" y2="216" stroke="{escape(line)}" stroke-width="0.8" opacity="0.6"/>',
        f'<line x1="511" y1="78" x2="511" y2="216" stroke="{escape(line)}" stroke-width="0.8" opacity="0.6"/>',
        f'<line x1="336" y1="124" x2="598" y2="124" stroke="{escape(line)}" stroke-width="0.8" opacity="0.6"/>',
        f'<line x1="336" y1="170" x2="598" y2="170" stroke="{escape(line)}" stroke-width="0.8" opacity="0.6"/>',
        # Subject focus reticle
        f'<rect x="444" y="108" width="54" height="54" rx="4" fill="none" stroke="{escape(accent2)}" stroke-width="1.8"/>',
        f'<text x="467" y="198" text-anchor="middle" fill="{escape(ink)}" font-size="12" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">16:9 RECTILINEAR · LOCKED SUBJECT</text>',
        # Bottom NLE Multi-Track Timeline Box
        f'<rect x="16" y="264" width="{width - 32}" height="134" rx="10" fill="{escape(surf)}" stroke="{escape(line)}" stroke-width="1.3"/>',
        f'<text x="30" y="285" fill="{escape(accent)}" font-size="11" font-weight="700" '
        f'font-family="var(--font-mono,monospace)">UEP NLE TIMELINE</text>',
        # Timecode ticks
        f'<line x1="30" y1="294" x2="{width - 30}" y2="294" stroke="{escape(line)}" stroke-width="1"/>',
    ]
    for ti, tc in enumerate(("00:00", "02:45", "05:30", "08:15", "11:06")):
        tx = 228 + ti * 81
        elems.append(f'<text x="{tx}" y="285" fill="{escape(muted)}" font-size="10.5" font-family="var(--font-mono,monospace)">{tc}</text>')

    bar_colors = (accent, accent2, accent)
    bar_spans = ((228, 344), (250, 290), (228, 354))
    for i, trk in enumerate(tracks):
        ty = 306 + i * 28
        bx, bw = bar_spans[i % 3]
        col = bar_colors[i % 3]
        elems.append(
            f'<text x="30" y="{ty + 14}" fill="{escape(ink)}" font-size="11" font-weight="600" '
            f'font-family="var(--font-mono,monospace)">{escape(trk[:20])}</text>'
        )
        elems.append(
            f'<rect x="{bx}" y="{ty + 1}" width="{bw}" height="18" rx="4" '
            f'fill="{escape(col)}" fill-opacity="0.22" stroke="{escape(col)}" stroke-width="1.2"/>'
        )
        if i == 1:
            # Keyframe diamonds along KF track
            for kx in (bx + 26, bx + 102, bx + 186, bx + 264):
                elems.append(
                    f'<polygon points="{kx},{ty + 4} {kx + 6},{ty + 10} {kx},{ty + 16} {kx - 6},{ty + 10}" '
                    f'fill="{escape(accent2)}"/>'
                )
    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="360 spatial projection and NLE timeline">{"".join(elems)}</svg>'
    )


def svg_feedback_loop(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    width: int = 600,
    height: int = 390,
) -> str:
    """True circular growth/delivery flywheel with optional crossed-out pivot dead-end."""
    surf = _c(colors, "surface", "#FFFFFF")
    surf2 = _c(colors, "surface_2", "#ECE7DC")
    ink = _c(colors, "ink", "#14181D")
    muted = _c(colors, "muted", "#5A6572")
    accent = _c(colors, "accent", "#365B4C")
    accent2 = _c(colors, "accent_2", "#D9A441")
    line = _c(colors, "line", "#D5D2C8")

    center_title = str(spec.get("center_title") or "复利飞轮")
    center_sub = str(spec.get("center_sub") or "交付即案例")
    nodes = [n for n in (spec.get("nodes") or []) if isinstance(n, dict)][:4]
    if len(nodes) < 4:
        nodes = [
            {"step": "01", "title": "公开工具审计", "metric": "110+ 工具"},
            {"step": "02", "title": "提交修复 PR", "metric": "488 仓 0 封号"},
            {"step": "03", "title": "主干审核合并", "metric": "17 个合并 PR"},
            {"step": "04", "title": "自然社区传播", "metric": "314★ / 4,010 克隆"},
        ]
    dead_end = spec.get("dead_end") if isinstance(spec.get("dead_end"), dict) else None

    if dead_end:
        width = max(width, 690)
        cx = 456.0
        rx, ry = 138, 122
        bw, bh = 152, 66
    else:
        cx = width / 2.0
        rx, ry = 148, 122
        bw, bh = 166, 66
    cy = height / 2.0
    elems: List[str] = [
        # Orbit dashed ring
        f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="{rx}" ry="{ry}" fill="none" '
        f'stroke="{escape(accent)}" stroke-width="2" stroke-dasharray="7 5" opacity="0.55"/>',
        # Center hub
        f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="56" fill="{escape(accent)}" fill-opacity="0.14" '
        f'stroke="{escape(accent)}" stroke-width="2"/>',
        f'<text x="{cx:.0f}" y="{cy - 4:.0f}" text-anchor="middle" fill="{escape(ink)}" '
        f'font-size="16" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(center_title[:10])}</text>',
        f'<text x="{cx:.0f}" y="{cy + 18:.0f}" text-anchor="middle" fill="{escape(accent)}" '
        f'font-size="12.5" font-weight="700" font-family="var(--font-mono,monospace)">{escape(center_sub[:14])}</text>',
    ]

    # 4 directional arrow chevrons at 45° diagonals
    for deg in (-45, 45, 135, 225):
        rad = math.radians(deg)
        ax = cx + rx * math.cos(rad)
        ay = cy + ry * math.sin(rad)
        tx = -rx * math.sin(rad)
        ty = ry * math.cos(rad)
        ang = math.degrees(math.atan2(ty, tx))
        elems.append(
            f'<polygon points="7,0 -5,-5 -5,5" fill="{escape(accent)}" '
            f'transform="translate({ax:.1f} {ay:.1f}) rotate({ang:.1f})"/>'
        )

    positions = [
        (cx, cy - ry),       # Top
        (cx + rx, cy),       # Right
        (cx, cy + ry),       # Bottom
        (cx - rx, cy),       # Left
    ]
    for idx, (nx, ny) in enumerate(positions):
        nd = nodes[idx]
        hi = idx == 2
        elems.append(
            f'<rect x="{nx - bw / 2:.0f}" y="{ny - bh / 2:.0f}" width="{bw}" height="{bh}" rx="10" '
            f'fill="{escape(surf)}" stroke="{escape(accent2 if hi else accent)}" stroke-width="{2 if hi else 1.4}"/>'
        )
        elems.append(
            f'<text x="{nx:.0f}" y="{ny - 10:.0f}" text-anchor="middle" fill="{escape(accent2 if hi else muted)}" '
            f'font-size="11" font-weight="700" font-family="var(--font-mono,monospace)">{escape(str(nd.get("step") or f"0{idx+1}"))} · {escape(str(nd.get("metric") or "")[:14])}</text>'
        )
        elems.append(
            f'<text x="{nx:.0f}" y="{ny + 14:.0f}" text-anchor="middle" fill="{escape(ink)}" '
            f'font-size="13.5" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(str(nd.get("title") or "")[:12])}</text>'
        )

    if dead_end:
        dx, dy = 14, cy - 58
        elems.append(
            f'<rect x="{dx}" y="{dy:.0f}" width="144" height="116" rx="10" '
            f'fill="{escape(surf2)}" stroke="{escape(line)}" stroke-width="1.3" stroke-dasharray="5 4"/>'
        )
        elems.append(
            f'<text x="{dx + 72}" y="{dy + 28:.0f}" text-anchor="middle" fill="{escape(muted)}" '
            f'font-size="11" font-weight="700" font-family="var(--font-mono,monospace)">{escape(str(dead_end.get("tag") or "DISCARDED"))}</text>'
        )
        elems.append(
            f'<text x="{dx + 72}" y="{dy + 58:.0f}" text-anchor="middle" fill="{escape(muted)}" '
            f'font-size="13.5" font-weight="700" text-decoration="line-through" font-family="var(--font-sans,sans-serif)">{escape(str(dead_end.get("title") or "73 推文 → 0★")[:14])}</text>'
        )
        elems.append(
            f'<text x="{dx + 72}" y="{dy + 86:.0f}" text-anchor="middle" fill="{escape(accent2)}" '
            f'font-size="11.5" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(str(dead_end.get("pivot") or "48h 止损转向 →")[:14])}</text>'
        )
        arrow_x2 = cx - rx - bw / 2 - 10
        elems.append(
            f'<line x1="{dx + 144}" y1="{cy:.0f}" x2="{arrow_x2:.0f}" y2="{cy:.0f}" '
            f'stroke="{escape(accent2)}" stroke-width="2" stroke-dasharray="4 3"/>'
        )
        elems.append(
            f'<polygon points="{arrow_x2 + 6:.0f},{cy:.0f} {arrow_x2 - 3:.0f},{cy - 5:.0f} {arrow_x2 - 3:.0f},{cy + 5:.0f}" fill="{escape(accent2)}"/>'
        )

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Growth feedback flywheel">{"".join(elems)}</svg>'
    )


def svg_protocol_sequence(
    spec: Dict[str, Any],
    colors: Dict[str, str],
    *,
    width: int = 620,
    height: int = 390,
) -> str:
    """Protocol / escrow settlement sequence diagram with PASS release & FAIL halt gate."""
    surf = _c(colors, "surface", "#131920")
    surf2 = _c(colors, "surface_2", "#1A232D")
    ink = _c(colors, "ink", "#F3F5F7")
    muted = _c(colors, "muted", "#8A99A8")
    accent = _c(colors, "accent", "#E8C77B")
    accent2 = _c(colors, "accent_2", "#B83B5E")
    line = _c(colors, "line", "#2A3642")

    actors = [str(a) for a in (spec.get("actors") or ["Buyer", "Agent", "Verovo WASM", "Settlement"])][:4]
    steps = [s for s in (spec.get("steps") or []) if isinstance(s, dict)][:5]
    if not steps:
        steps = [
            {"from": 0, "to": 1, "label": "01 · 授权预算与任务契约"},
            {"from": 1, "to": 2, "label": "02 · 提交账单 + 交付产物"},
            {"from": 2, "to": 2, "label": "03 · 本地 472 向量离线重验"},
            {"from": 2, "to": 3, "label": "04 · PASS → 解锁 x402 / 放款", "highlight": True},
            {"from": 2, "to": 0, "label": "05 · FAIL / 缺证 → 自动阻断退款", "halt": True},
        ]

    n = max(2, len(actors))
    xs = [76 + i * ((width - 152) / (n - 1)) for i in range(n)]
    elems: List[str] = []
    for i, act in enumerate(actors):
        ax = xs[i]
        is_gate = i == 2
        elems.append(
            f'<rect x="{ax - 62:.0f}" y="14" width="124" height="36" rx="8" '
            f'fill="{escape(surf if not is_gate else accent)}" fill-opacity="{"0.18" if is_gate else "1"}" '
            f'stroke="{escape(accent if is_gate else line)}" stroke-width="{1.8 if is_gate else 1.2}"/>'
        )
        elems.append(
            f'<text x="{ax:.0f}" y="37" text-anchor="middle" fill="{escape(accent if is_gate else ink)}" '
            f'font-size="12.5" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(act[:14])}</text>'
        )
        elems.append(
            f'<line x1="{ax:.0f}" y1="50" x2="{ax:.0f}" y2="{height - 18}" '
            f'stroke="{escape(line)}" stroke-width="1.2" stroke-dasharray="4 4"/>'
        )

    sy = 84
    s_step = int((height - 116) / max(1, len(steps)))
    for st in steps:
        f_i = max(0, min(n - 1, int(st.get("from", 0))))
        t_i = max(0, min(n - 1, int(st.get("to", 1))))
        lbl = str(st.get("label") or "")
        hi = bool(st.get("highlight"))
        halt = bool(st.get("halt"))
        col = accent if hi else (accent2 if halt else muted)
        x1, x2 = xs[f_i], xs[t_i]
        if f_i == t_i:
            # Self-verification pill box
            elems.append(
                f'<rect x="{x1 - 112:.0f}" y="{sy - 14}" width="224" height="32" rx="7" '
                f'fill="{escape(surf2)}" stroke="{escape(accent)}" stroke-width="1.5"/>'
            )
            elems.append(
                f'<text x="{x1:.0f}" y="{sy + 6}" text-anchor="middle" fill="{escape(ink)}" '
                f'font-size="12" font-weight="700" font-family="var(--font-sans,sans-serif)">{escape(lbl[:24])}</text>'
            )
        else:
            direction = 1 if x2 > x1 else -1
            dash_attr = 'stroke-dasharray="5 4"' if halt else ""
            elems.append(
                f'<line x1="{x1:.0f}" y1="{sy + 8}" x2="{x2 - direction * 8:.0f}" y2="{sy + 8}" '
                f'stroke="{escape(col)}" stroke-width="{2.4 if (hi or halt) else 1.6}" {dash_attr}/>'
            )
            elems.append(
                f'<polygon points="{x2:.0f},{sy + 8} {x2 - direction * 9:.0f},{sy + 3} {x2 - direction * 9:.0f},{sy + 13}" '
                f'fill="{escape(col)}"/>'
            )
            mx = (x1 + x2) / 2.0
            elems.append(
                f'<rect x="{mx - 110:.0f}" y="{sy - 16}" width="220" height="20" rx="4" fill="{escape(surf)}"/>'
            )
            elems.append(
                f'<text x="{mx:.0f}" y="{sy - 2}" text-anchor="middle" fill="{escape(ink if (hi or halt) else muted)}" '
                f'font-size="12" font-weight="{"700" if (hi or halt) else "600"}" '
                f'font-family="var(--font-sans,sans-serif)">{escape(lbl[:26])}</text>'
            )
        sy += s_step

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" preserveAspectRatio="xMidYMid meet" '
        f'role="img" aria-label="Protocol sequence diagram">{"".join(elems)}</svg>'
    )



from .svg_diagrams_ext import (  # noqa: E402,F401
    svg_fanout_architecture,
    svg_gantt_schedule,
    svg_metric_matrix,
)
