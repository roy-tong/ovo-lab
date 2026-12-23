"""Declarative, CSP-safe Keynote motion & interactive widgets for ``ovo.deck-studio/1``.

Designed for real stage presentations: automatic, cinema-grade motion driven by
slide entry and single-click navigation (no fiddly multi-slider lab UI on stage),
while keeping 100% offline single-file delivery, zero external CDN/network calls,
zero ``eval()``/``new Function()``, and pre-rendered static fallbacks for PDF/print.

Supported declarative kinds:
1. ``before_after_slider`` — Auto-sweeping luminous wipe comparing Before vs After
   (images, SVG, or metric cards) with optional Q&A drag override.
2. ``scenario_morph`` — Executive Keynote scenario showcase with smooth eased
   number count-up/morph, spring progress bars, auto-advance or 1-click pill switch
   (zero fiddly range sliders on stage).
3. ``param_simulator`` — Deterministic formula sandbox (supports ``style="keynote"``
   to hide sliders behind clean scenario pills, or classic interactive sliders).
4. ``frame_scrubber`` — Smooth auto-gliding sequence reel (e.g. 21-frame camera
   dolly/truck reveal) OR ``mode="panorama"`` true 60fps Canvas spherical
   equirectangular perspective camera pan (zero WebGL/Three.js required).

Pure Python standard library only (Python 3.9+ compatible).
"""
from __future__ import annotations

import base64
import json
import math
import mimetypes
import re
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import svg_visuals

INTERACTIVE_KINDS: Tuple[str, ...] = (
    "before_after_slider",
    "scenario_morph",
    "param_simulator",
    "frame_scrubber",
)

_KIND_ALIASES: Dict[str, str] = {
    "before_after_slider": "before_after_slider",
    "before_after_compare": "before_after_slider",
    "compare_slider": "before_after_slider",
    "auto_wipe": "before_after_slider",
    "scenario_morph": "scenario_morph",
    "metric_morph": "scenario_morph",
    "keynote_scenarios": "scenario_morph",
    "param_simulator": "param_simulator",
    "interactive_simulator": "param_simulator",
    "sandbox": "param_simulator",
    "frame_scrubber": "frame_scrubber",
    "sequence_scrubber": "frame_scrubber",
    "cinema_reel": "frame_scrubber",
    "panorama_viewer": "frame_scrubber",
    "angle_scrubber": "frame_scrubber",
}

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_TOKEN_RE = re.compile(
    r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|([+\-*/^(),]))"
)
_ALLOWED_FUNCS = {"min", "max", "abs", "round"}


def normalize_widget_kind(spec: Any) -> str:
    if not isinstance(spec, Mapping):
        return ""
    raw = str(spec.get("kind") or spec.get("type") or "").strip().lower()
    return _KIND_ALIASES.get(raw, "")


def is_interactive_visual(spec: Any) -> bool:
    return bool(normalize_widget_kind(spec))


def _inline_image(src: str, base_dir: Optional[Path] = None) -> str:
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


def _tokenize_expr(expr: str) -> List[Tuple[str, str]]:
    text = str(expr or "").strip()
    if not text:
        raise ValueError("formula expression must not be empty")
    tokens: List[Tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        match = _TOKEN_RE.match(text, pos)
        if not match:
            raise ValueError(f"unsupported token in formula near {text[pos:pos + 16]!r}")
        num, ident, op = match.groups()
        if num is not None:
            tokens.append(("NUM", num))
        elif ident is not None:
            tokens.append(("IDENT", ident))
        else:
            tokens.append(("OP", op))
        pos = match.end()
    return tokens


def evaluate_formula(expr: str, env: Mapping[str, float]) -> float:
    """Safely evaluate a deterministic arithmetic formula (no eval/exec)."""
    tokens = _tokenize_expr(expr)
    state = {"idx": 0}

    def peek() -> Optional[Tuple[str, str]]:
        return tokens[state["idx"]] if state["idx"] < len(tokens) else None

    def consume(expected: Optional[str] = None) -> Tuple[str, str]:
        tok = peek()
        if tok is None:
            raise ValueError("unexpected end of formula")
        if expected is not None and tok[1] != expected:
            raise ValueError(f"expected {expected!r}, got {tok[1]!r}")
        state["idx"] += 1
        return tok

    def parse_add() -> float:
        val = parse_mul()
        while True:
            tok = peek()
            if tok and tok[0] == "OP" and tok[1] in ("+", "-"):
                consume()
                rhs = parse_mul()
                val = val + rhs if tok[1] == "+" else val - rhs
            else:
                break
        return val

    def parse_mul() -> float:
        val = parse_pow()
        while True:
            tok = peek()
            if tok and tok[0] == "OP" and tok[1] in ("*", "/"):
                consume()
                rhs = parse_pow()
                if tok[1] == "*":
                    val *= rhs
                else:
                    val = (val / rhs) if abs(rhs) > 1e-12 else 0.0
            else:
                break
        return val

    def parse_pow() -> float:
        base = parse_unary()
        tok = peek()
        if tok and tok[0] == "OP" and tok[1] == "^":
            consume()
            exp = parse_pow()
            try:
                return float(math.pow(base, exp))
            except (OverflowError, ValueError):
                return 0.0
        return base

    def parse_unary() -> float:
        tok = peek()
        if tok and tok[0] == "OP" and tok[1] == "-":
            consume()
            return -parse_unary()
        if tok and tok[0] == "OP" and tok[1] == "+":
            consume()
            return parse_unary()
        return parse_primary()

    def parse_primary() -> float:
        tok = peek()
        if tok is None:
            raise ValueError("unexpected end of formula")
        if tok[0] == "NUM":
            consume()
            return float(tok[1])
        if tok[0] == "IDENT":
            name = consume()[1]
            nxt = peek()
            if nxt and nxt[0] == "OP" and nxt[1] == "(":
                if name not in _ALLOWED_FUNCS:
                    raise ValueError(f"unsupported function {name!r} in formula")
                consume("(")
                args: List[float] = []
                if not (peek() and peek()[1] == ")"):
                    args.append(parse_add())
                    while peek() and peek()[1] == ",":
                        consume(",")
                        args.append(parse_add())
                consume(")")
                if name == "abs":
                    if len(args) != 1:
                        raise ValueError("abs() requires 1 argument")
                    return abs(args[0])
                if name == "round":
                    if len(args) == 1:
                        return float(round(args[0]))
                    if len(args) == 2:
                        return float(round(args[0], int(args[1])))
                    raise ValueError("round() requires 1 or 2 arguments")
                if not args:
                    raise ValueError(f"{name}() requires at least 1 argument")
                return min(args) if name == "min" else max(args)
            if name not in env:
                raise ValueError(f"unknown variable {name!r} in formula")
            return float(env[name])
        if tok[0] == "OP" and tok[1] == "(":
            consume("(")
            val = parse_add()
            consume(")")
            return val
        raise ValueError(f"unexpected token {tok[1]!r}")

    result = parse_add()
    if peek() is not None:
        raise ValueError(f"unexpected trailing token {peek()[1]!r}")
    return float(result)


def _format_num(value: float, *, prefix: str = "", unit: str = "", decimals: int = 1) -> str:
    dec = max(0, min(4, int(decimals)))
    if not math.isfinite(value):
        value = 0.0
    if dec == 0:
        num = f"{int(round(value)):,}"
    else:
        num = f"{value:,.{dec}f}"
    return f"{prefix}{num}{unit}"


def _render_layer_content(
    side: Mapping[str, Any],
    colors: Dict[str, str],
    chart_series: Sequence[str],
    base_dir: Optional[Path],
    role: str = "",
) -> str:
    src = str(side.get("src") or side.get("image") or "").strip()
    if src:
        resolved = _inline_image(src, base_dir)
        alt = escape(str(side.get("alt") or side.get("label") or "comparison view"), quote=True)
        role_attr = f' data-ovo-media-role="{escape(role, quote=True)}"' if role else ""
        asset_id = str(side.get("asset_id") or "").strip()
        asset_attr = f' data-ovo-asset-id="{escape(asset_id, quote=True)}"' if asset_id else ""
        return f'<img class="ovo-ba-img" src="{escape(resolved, quote=True)}" alt="{alt}"{role_attr}{asset_attr} draggable="false"/>'
    if isinstance(side.get("visual"), Mapping):
        svg = svg_visuals.render_visual_spec(dict(side["visual"]), colors, chart_series)
        if svg:
            return f'<div class="ovo-ba-svg">{svg}</div>'
    if isinstance(side.get("svg"), str) and side["svg"].strip().startswith("<svg"):
        return f'<div class="ovo-ba-svg">{side["svg"].strip()}</div>'
    metric = str(side.get("metric") or "")
    label = str(side.get("label") or "")
    caption = str(side.get("caption") or "")
    return (
        f'<div class="ovo-ba-card">'
        f'<div class="ovo-ba-card-lbl" data-role="label">{escape(label)}</div>'
        + (f'<div class="ovo-ba-card-val">{escape(metric)}</div>' if metric else "")
        + (f'<div class="ovo-ba-card-cap">{escape(caption)}</div>' if caption else "")
        + "</div>"
    )


def _render_before_after(
    spec: Mapping[str, Any],
    colors: Dict[str, str],
    chart_series: Sequence[str],
    base_dir: Optional[Path],
) -> str:
    before = spec.get("before") if isinstance(spec.get("before"), Mapping) else {}
    after = spec.get("after") if isinstance(spec.get("after"), Mapping) else {}
    split = max(5, min(95, int(spec.get("initial_split", 50))))
    autoplay = bool(spec.get("autoplay", True))
    minimal = bool(spec.get("minimal", True))
    b_label = str(before.get("label") or "Before")
    a_label = str(after.get("label") or "After")
    b_metric = str(before.get("metric") or "")
    a_metric = str(after.get("metric") or "")
    caption = str(spec.get("caption") or "")
    b_html = _render_layer_content(before, colors, chart_series, base_dir, "before")
    a_html = _render_layer_content(after, colors, chart_series, base_dir, "after")
    aria = escape(str(spec.get("aria_label") or f"{b_label} vs {a_label}"), quote=True)
    cfg = {
        "initial_split": split,
        "autoplay": autoplay,
        "loop": bool(spec.get("loop", True)),
        "duration_ms": int(spec.get("duration_ms", 3600)),
    }
    cfg_attr = escape(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")), quote=True)
    bar_html = ""
    if not minimal:
        bar_html = (
            f'<div class="ovo-widget-bar ovo-widget-controls">'
            f'<span class="ovo-widget-hint" data-role="label">{escape(b_label)} ↔ {escape(a_label)}</span>'
            f'<span class="ovo-widget-readout" data-role="label" data-ovo-ba-pct="1">{split}%</span>'
            f'</div>'
        )
    fr = ' data-ovo-frameless="1"' if spec.get("frameless") else ""
    return (
        f'<div class="ovo-widget ovo-ba" data-ovo-widget="before_after_slider"{fr} '
        f'data-ovo-config="{cfg_attr}" style="--ovo-split:{split}%">'
        f'<div class="ovo-ba-stage">'
        f'<div class="ovo-ba-layer ovo-ba-layer--after">{a_html}'
        f'<span class="ovo-ba-badge ovo-ba-badge--after" data-role="label">{escape(a_label)}'
        + (f' · <strong>{escape(a_metric)}</strong>' if a_metric else "")
        + '</span></div>'
        f'<div class="ovo-ba-layer ovo-ba-layer--before">{b_html}'
        f'<span class="ovo-ba-badge ovo-ba-badge--before" data-role="label">{escape(b_label)}'
        + (f' · <strong>{escape(b_metric)}</strong>' if b_metric else "")
        + '</span></div>'
        f'<div class="ovo-ba-divider" aria-hidden="true"><span class="ovo-ba-beam"></span><span class="ovo-ba-knob" aria-hidden="true">⇄</span></div>'
        f'<input class="ovo-ba-range" type="range" min="5" max="95" value="{split}" aria-label="{aria}"/>'
        f'</div>'
        f'{bar_html}'
        + (f'<div class="ovo-widget-cap" data-role="label">{escape(caption)}</div>' if caption else "")
        + '</div>'
    )


def _render_scenario_morph(spec: Mapping[str, Any]) -> str:
    """Render an automatic, zero-slider Keynote scenario morph showcase."""
    raw_scenarios = [s for s in (spec.get("scenarios") or []) if isinstance(s, Mapping)]
    if not raw_scenarios:
        raise ValueError("scenario_morph requires at least one scenario")

    scenarios: List[Dict[str, Any]] = []
    for idx, sc in enumerate(raw_scenarios[:4]):
        metrics_out: List[Dict[str, Any]] = []
        for m in (sc.get("metrics") or [])[:4]:
            if not isinstance(m, Mapping):
                continue
            val = float(m.get("value", 0))
            dec = int(m.get("decimals", 0 if abs(val) >= 100 else 2))
            prefix = str(m.get("prefix") or "")
            unit = str(m.get("unit") or "")
            bar_max = float(m["bar_max"]) if m.get("bar_max") is not None else None
            metrics_out.append({
                "id": str(m.get("id") or f"m{len(metrics_out) + 1}"),
                "label": str(m.get("label") or ""),
                "value": val,
                "prefix": prefix,
                "unit": unit,
                "decimals": dec,
                "highlight": bool(m.get("highlight", False)),
                "bar_max": bar_max,
                "delta": str(m.get("delta") or ""),
                "formatted": _format_num(val, prefix=prefix, unit=unit, decimals=dec),
            })
        scenarios.append({
            "index": idx,
            "label": str(sc.get("label") or f"场景 {idx + 1}"),
            "kicker": str(sc.get("kicker") or f"STAGE 0{idx + 1}"),
            "headline": str(sc.get("headline") or ""),
            "summary": str(sc.get("summary") or ""),
            "metrics": metrics_out,
        })

    init_idx = max(0, min(len(scenarios) - 1, int(spec.get("initial_index", 0))))
    init_sc = scenarios[init_idx]
    cfg = {
        "initial_index": init_idx,
        "autoplay": bool(spec.get("autoplay", True)),
        "interval_ms": int(spec.get("interval_ms", 3800)),
        "scenarios": scenarios,
    }
    cfg_attr = escape(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")), quote=True)

    pills = []
    for idx, sc in enumerate(scenarios):
        act = " is-active" if idx == init_idx else ""
        pills.append(
            f'<button type="button" class="ovo-morph-tab{act}" data-ovo-morph-tab="{idx}">'
            f'<span class="ovo-morph-tab-idx">0{idx + 1}</span><span>{escape(sc["label"])}</span>'
            f'</button>'
        )

    cards = []
    for m_idx, m in enumerate(init_sc["metrics"]):
        hi = " is-hi" if m["highlight"] else ""
        bar_html = ""
        if m["bar_max"] and m["bar_max"] > 0:
            pct = max(4.0, min(100.0, (m["value"] / m["bar_max"]) * 100.0))
            bar_html = (
                f'<div class="ovo-morph-track"><div class="ovo-morph-fill" '
                f'data-ovo-morph-bar="{m_idx}" style="width:{pct:.1f}%"></div></div>'
            )
        delta_html = (
            f'<span class="ovo-morph-delta" data-ovo-morph-delta="{m_idx}">{escape(m["delta"])}</span>'
            if m["delta"] else f'<span class="ovo-morph-delta" data-ovo-morph-delta="{m_idx}"></span>'
        )
        cards.append(
            f'<div class="ovo-morph-card{hi}">'
            f'<div class="ovo-morph-card-top"><span class="ovo-morph-lbl" data-role="label" data-ovo-morph-lbl="{m_idx}">{escape(m["label"])}</span>{delta_html}</div>'
            f'<div class="ovo-morph-val" data-role="metric" data-ovo-morph-val="{m_idx}">{escape(m["formatted"])}</div>'
            f'{bar_html}'
            f'</div>'
        )

    fr = ' data-ovo-frameless="1"' if spec.get("frameless") else ""
    return (
        f'<div class="ovo-widget ovo-morph" data-ovo-widget="scenario_morph"{fr} data-ovo-config="{cfg_attr}">'
        f'<div class="ovo-morph-tabs ovo-widget-controls">{"".join(pills)}</div>'
        f'<div class="ovo-morph-banner">'
        f'<div class="ovo-morph-kicker" data-role="label" data-ovo-morph-kicker="1">{escape(init_sc["kicker"])}</div>'
        f'<div class="ovo-morph-headline" data-ovo-morph-head="1">{escape(init_sc["headline"])}</div>'
        f'<div class="ovo-morph-summary" data-ovo-morph-sum="1">{escape(init_sc["summary"])}</div>'
        f'</div>'
        f'<div class="ovo-morph-grid">{"".join(cards)}</div>'
        f'</div>'
    )


def _render_param_simulator(spec: Mapping[str, Any]) -> str:
    raw_controls = [c for c in (spec.get("controls") or []) if isinstance(c, Mapping)]
    raw_outputs = [o for o in (spec.get("outputs") or []) if isinstance(o, Mapping)]
    if not raw_controls or not raw_outputs:
        raise ValueError("param_simulator requires non-empty controls and outputs")

    controls: List[Dict[str, Any]] = []
    env: Dict[str, float] = {}
    for idx, c in enumerate(raw_controls[:6], start=1):
        cid = str(c.get("id") or f"p{idx}").strip()
        if not _IDENT_RE.match(cid):
            raise ValueError(f"invalid control id {cid!r}")
        cmin = float(c.get("min", 0))
        cmax = float(c.get("max", 100))
        if cmax <= cmin:
            raise ValueError(f"control {cid!r} requires max > min")
        step = float(c.get("step", 1))
        val = float(c.get("value", (cmin + cmax) / 2.0))
        val = max(cmin, min(cmax, val))
        decimals = int(c.get("decimals", 0 if step >= 1 else 2))
        entry = {
            "id": cid,
            "label": str(c.get("label") or cid),
            "min": cmin,
            "max": cmax,
            "step": step,
            "value": val,
            "unit": str(c.get("unit") or ""),
            "prefix": str(c.get("prefix") or ""),
            "decimals": decimals,
        }
        controls.append(entry)
        env[cid] = val

    outputs: List[Dict[str, Any]] = []
    for idx, o in enumerate(raw_outputs[:6], start=1):
        oid = str(o.get("id") or f"out{idx}").strip()
        if not _IDENT_RE.match(oid):
            raise ValueError(f"invalid output id {oid!r}")
        expr = str(o.get("expr") or "").strip()
        computed = evaluate_formula(expr, env)
        env[oid] = computed
        decimals = int(o.get("decimals", 1))
        bar_max = float(o["bar_max"]) if o.get("bar_max") is not None else None
        outputs.append({
            "id": oid,
            "label": str(o.get("label") or oid),
            "expr": expr,
            "unit": str(o.get("unit") or ""),
            "prefix": str(o.get("prefix") or ""),
            "decimals": decimals,
            "highlight": bool(o.get("highlight", False)),
            "bar_max": bar_max,
            "note": str(o.get("note") or ""),
            "initial": computed,
        })

    presets: List[Dict[str, Any]] = []
    for p in (spec.get("presets") or [])[:4]:
        if isinstance(p, Mapping) and p.get("label") and isinstance(p.get("values"), Mapping):
            clean_vals = {
                str(k): float(v) for k, v in p["values"].items() if str(k) in {c["id"] for c in controls}
            }
            if clean_vals:
                presets.append({"label": str(p["label"]), "values": clean_vals})

    cfg = {"controls": controls, "outputs": outputs, "presets": presets}
    cfg_attr = escape(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")), quote=True)

    title = str(spec.get("title") or "参数交互沙盘")
    subtitle = str(spec.get("subtitle") or "")
    preset_html = ""
    if presets:
        btns = [
            f'<button type="button" class="ovo-chip" data-ovo-preset="{idx}">{escape(p["label"])}</button>'
            for idx, p in enumerate(presets)
        ]
        preset_html = f'<div class="ovo-sim-presets ovo-widget-controls">{"".join(btns)}</div>'

    ctrl_rows = []
    for c in controls:
        formatted = _format_num(c["value"], prefix=c["prefix"], unit=c["unit"], decimals=c["decimals"])
        ctrl_rows.append(
            f'<label class="ovo-sim-ctrl">'
            f'<div class="ovo-sim-ctrl-top"><span>{escape(c["label"])}</span>'
            f'<strong class="ovo-sim-ctrl-val" data-ovo-ctrl-val="{escape(c["id"], quote=True)}">{escape(formatted)}</strong></div>'
            f'<input class="ovo-range" type="range" data-ovo-ctrl="{escape(c["id"], quote=True)}" '
            f'min="{c["min"]}" max="{c["max"]}" step="{c["step"]}" value="{c["value"]}"/>'
            f'</label>'
        )

    out_cards = []
    for o in outputs:
        formatted = _format_num(o["initial"], prefix=o["prefix"], unit=o["unit"], decimals=o["decimals"])
        hi_cls = " is-hi" if o["highlight"] else ""
        bar_html = ""
        if o["bar_max"] and o["bar_max"] > 0:
            pct = max(0.0, min(100.0, (o["initial"] / o["bar_max"]) * 100.0))
            bar_html = (
                f'<div class="ovo-sim-track"><div class="ovo-sim-fill" '
                f'data-ovo-out-bar="{escape(o["id"], quote=True)}" style="width:{pct:.1f}%"></div></div>'
            )
        note_html = f'<div class="ovo-sim-note">{escape(o["note"])}</div>' if o["note"] else ""
        out_cards.append(
            f'<div class="ovo-sim-out{hi_cls}">'
            f'<div class="ovo-sim-out-lbl" data-role="label">{escape(o["label"])}</div>'
            f'<div class="ovo-sim-out-val" data-role="metric" data-ovo-out-val="{escape(o["id"], quote=True)}">{escape(formatted)}</div>'
            f'{bar_html}{note_html}'
            f'</div>'
        )

    fr = ' data-ovo-frameless="1"' if spec.get("frameless") else ""
    return (
        f'<div class="ovo-widget ovo-sim" data-ovo-widget="param_simulator"{fr} data-ovo-config="{cfg_attr}">'
        f'<div class="ovo-sim-head"><div><div class="ovo-sim-title">{escape(title)}</div>'
        + (f'<div class="ovo-sim-sub">{escape(subtitle)}</div>' if subtitle else "")
        + f'</div>{preset_html}</div>'
        f'<div class="ovo-sim-body">'
        f'<div class="ovo-sim-controls ovo-widget-controls">{"".join(ctrl_rows)}</div>'
        f'<div class="ovo-sim-outputs">{"".join(out_cards)}</div>'
        f'</div>'
        f'</div>'
    )


def _render_frame_scrubber(
    spec: Mapping[str, Any],
    colors: Dict[str, str],
    chart_series: Sequence[str],
    base_dir: Optional[Path],
) -> str:
    raw_kind = str(spec.get("kind") or spec.get("type") or "").strip().lower()
    mode = str(spec.get("mode") or ("panorama" if raw_kind == "panorama_viewer" else "sequence")).strip().lower()
    if mode not in ("sequence", "panorama"):
        mode = "sequence"

    raw_frames = [f for f in (spec.get("frames") or []) if isinstance(f, Mapping)]
    if mode == "panorama" and not raw_frames and (spec.get("src") or spec.get("image")):
        raw_frames = [{"src": spec.get("src") or spec.get("image"), "label": str(spec.get("label") or "360° 全景")}]
    if not raw_frames:
        raise ValueError("frame_scrubber requires at least one frame or panorama src")

    autoplay = bool(spec.get("autoplay", True))
    minimal = bool(spec.get("minimal", True))
    frames_meta: List[Dict[str, Any]] = []
    rendered_frames: List[str] = []
    init_idx = max(0, min(len(raw_frames) - 1, int(spec.get("initial_index", 0))))
    pano_data_uri = ""
    poster_data_uri = ""

    if mode == "panorama":
        pano_src = str(spec.get("src") or spec.get("image") or raw_frames[0].get("src") or raw_frames[0].get("image") or "").strip()
        pano_data_uri = _inline_image(pano_src, base_dir)
        poster_src = str(spec.get("poster") or "").strip()
        poster_data_uri = _inline_image(poster_src, base_dir) if poster_src else pano_data_uri
        label = str(spec.get("label") or raw_frames[0].get("label") or "360° 球面全景")
        frames_meta.append({
            "index": 0,
            "label": label,
            "caption": str(spec.get("caption") or raw_frames[0].get("caption") or ""),
            "metric": str(spec.get("metric") or raw_frames[0].get("metric") or ""),
            "angle_deg": float(spec.get("initial_yaw", 0.0)),
        })
        rendered_frames.append(
            f'<div class="ovo-scrub-frame is-active" data-ovo-frame="0">'
            f'<img class="ovo-scrub-img ovo-pano-fallback" src="{escape(poster_data_uri, quote=True)}" alt="{escape(label, quote=True)}" draggable="false"/>'
            f'<canvas class="ovo-pano-canvas" width="960" height="540" data-ovo-pano-src="{escape(pano_data_uri, quote=True)}" aria-label="{escape(label, quote=True)}"></canvas>'
            f'</div>'
        )
    else:
        for idx, frame in enumerate(raw_frames):
            label = str(frame.get("label") or f"Frame {idx + 1:02d}")
            caption = str(frame.get("caption") or "")
            metric = str(frame.get("metric") or "")
            angle = frame.get("angle_deg")
            shot_id = str(frame.get("shot_id") or "")
            asset_id = str(frame.get("asset_id") or "")
            src = str(frame.get("src") or frame.get("image") or "").strip()
            if src:
                resolved = _inline_image(src, base_dir)
                body = f'<img class="ovo-scrub-img" src="{escape(resolved, quote=True)}" alt="{escape(label, quote=True)}" draggable="false"/>'
            elif isinstance(frame.get("visual"), Mapping):
                svg = svg_visuals.render_visual_spec(dict(frame["visual"]), colors, chart_series)
                body = f'<div class="ovo-scrub-svg">{svg}</div>'
            elif isinstance(frame.get("svg"), str) and frame["svg"].strip().startswith("<svg"):
                body = f'<div class="ovo-scrub-svg">{frame["svg"].strip()}</div>'
            else:
                body = f'<div class="ovo-ba-card"><div class="ovo-ba-card-lbl">{escape(label)}</div><div class="ovo-ba-card-cap">{escape(caption)}</div></div>'
            active = " is-active" if idx == init_idx else ""
            rendered_frames.append(f'<div class="ovo-scrub-frame{active}" data-ovo-frame="{idx}">{body}</div>')
            frames_meta.append({
                "index": idx,
                "label": label,
                "caption": caption,
                "metric": metric,
                "angle_deg": angle,
                "shot_id": shot_id,
                "asset_id": asset_id,
            })

    init_meta = frames_meta[init_idx] if init_idx < len(frames_meta) else frames_meta[0]
    cfg = {
        "mode": mode,
        "initial_index": init_idx,
        "initial_yaw": float(spec.get("initial_yaw", 0.0)),
        "hfov_deg": float(spec.get("hfov_deg", 86.0)),
        "autoplay": autoplay,
        "ping_pong": bool(spec.get("ping_pong", True)),
        "fps": float(spec.get("fps", 12.0)),
        "pano_speed_dps": float(spec.get("pano_speed_dps", 26.0)),
        "frames": frames_meta,
    }
    cfg_attr = escape(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")), quote=True)

    preset_html = ""
    raw_presets = [p for p in (spec.get("presets") or []) if isinstance(p, Mapping)]
    if raw_presets:
        chips = []
        for p in raw_presets[:4]:
            lbl = str(p.get("label") or "")
            if not lbl:
                continue
            if mode == "panorama" and p.get("yaw_deg") is not None:
                chips.append(
                    f'<button type="button" class="ovo-chip" data-ovo-yaw="{float(p["yaw_deg"])}">{escape(lbl)}</button>'
                )
            elif p.get("index") is not None:
                idx_val = max(0, min(len(frames_meta) - 1, int(p["index"])))
                chips.append(
                    f'<button type="button" class="ovo-chip" data-ovo-jump="{idx_val}">{escape(lbl)}</button>'
                )
        if chips:
            preset_html = f'<div class="ovo-scrub-presets">{"".join(chips)}</div>'

    if mode == "panorama":
        init_yaw = float(spec.get("initial_yaw", 0.0))
        readout = f"360° · {int(round(init_yaw))}°"
        hint = "自动巡航中 · 可直接拖动观察"
    else:
        angle_txt = f" · {init_meta['angle_deg']}°" if init_meta.get("angle_deg") is not None else ""
        readout = f"{init_meta['label']}{angle_txt}"
        hint = "自动运镜演进 · 点击画面暂停/继续"

    controls_html = ""
    if not minimal:
        if mode == "panorama":
            slider_html = (
                f'<input class="ovo-range" type="range" min="0" max="360" step="1" value="{int(round(float(spec.get("initial_yaw", 0.0)))) % 360}" '
                f'data-ovo-pano-range="1" aria-label="360° 水平视角"/>'
            )
            play_btn = '<button type="button" class="ovo-chip" data-ovo-play="1">暂停</button>'
        else:
            max_idx = max(0, len(frames_meta) - 1)
            slider_html = (
                f'<input class="ovo-range" type="range" min="0" max="{max_idx}" step="1" value="{init_idx}" '
                f'data-ovo-scrub-range="1" aria-label="帧序与机位控制"/>'
            )
            play_btn = (
                '<button type="button" class="ovo-chip" data-ovo-play="1">暂停</button>'
                if len(frames_meta) > 1 and spec.get("show_play", True)
                else ""
            )
        controls_html = f'<div class="ovo-scrub-bar ovo-widget-controls">{play_btn}{slider_html}{preset_html}</div>'
    elif preset_html:
        controls_html = f'<div class="ovo-scrub-bar ovo-scrub-bar--sleek ovo-widget-controls">{preset_html}</div>'

    cap_txt = init_meta["caption"] or str(spec.get("caption") or "")
    metric_badge = (
        f'<span class="ovo-scrub-metric" data-role="label" data-ovo-scrub-metric="1">{escape(init_meta["metric"])}</span>'
        if init_meta.get("metric")
        else '<span class="ovo-scrub-metric" data-role="label" data-ovo-scrub-metric="1" hidden></span>'
    )
    cap_bar = (
        f'<div class="ovo-widget-bar"><span class="ovo-widget-hint" data-role="label" data-ovo-scrub-cap="1">{escape(cap_txt)}</span></div>'
        if cap_txt else ""
    )
    fr = ' data-ovo-frameless="1"' if spec.get("frameless") else ""
    return (
        f'<div class="ovo-widget ovo-scrub" data-ovo-widget="frame_scrubber"{fr} '
        f'data-ovo-mode="{escape(mode, quote=True)}" data-ovo-config="{cfg_attr}">'
        f'<div class="ovo-scrub-stage" data-ovo-drag-stage="1" title="{escape(hint, quote=True)}">'
        f'{"".join(rendered_frames)}'
        f'<span class="ovo-scrub-badge" data-role="label" data-ovo-scrub-label="1">{escape(readout)}</span>'
        f'{metric_badge}'
        f'<div class="ovo-scrub-progress" aria-hidden="true"><div class="ovo-scrub-progress-fill" data-ovo-scrub-prog="1"></div></div>'
        f'</div>'
        f'{controls_html}{cap_bar}'
        f'</div>'
    )


def render_interactive_widget(
    spec: Mapping[str, Any],
    colors: Dict[str, str],
    chart_series: Sequence[str],
    *,
    base_dir: Optional[Path] = None,
) -> str:
    """Render any supported declarative motion/interactive widget spec to static HTML."""
    kind = normalize_widget_kind(spec)
    if kind == "before_after_slider":
        return _render_before_after(spec, colors, chart_series, base_dir)
    if kind == "scenario_morph":
        return _render_scenario_morph(spec)
    if kind == "param_simulator":
        return _render_param_simulator(spec)
    if kind == "frame_scrubber":
        return _render_frame_scrubber(spec, colors, chart_series, base_dir)
    return ""


from .interactive_widgets_assets import INTERACTIVE_CSS, INTERACTIVE_JS



__all__ = [
    "INTERACTIVE_CSS",
    "INTERACTIVE_JS",
    "INTERACTIVE_KINDS",
    "evaluate_formula",
    "is_interactive_visual",
    "normalize_widget_kind",
    "render_interactive_widget",
]
