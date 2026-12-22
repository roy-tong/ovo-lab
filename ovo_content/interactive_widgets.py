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
) -> str:
    src = str(side.get("src") or side.get("image") or "").strip()
    if src:
        resolved = _inline_image(src, base_dir)
        alt = escape(str(side.get("alt") or side.get("label") or "comparison view"), quote=True)
        return f'<img class="ovo-ba-img" src="{escape(resolved, quote=True)}" alt="{alt}" draggable="false"/>'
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
    b_html = _render_layer_content(before, colors, chart_series, base_dir)
    a_html = _render_layer_content(after, colors, chart_series, base_dir)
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


INTERACTIVE_CSS = """
.ovo-widget{width:100%;height:100%;flex:1;min-height:360px;display:flex;flex-direction:column;gap:12px;box-sizing:border-box;color:var(--ink);font-family:var(--font-sans)}
.ovo-widget-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;font:500 18px/1.35 var(--font-sans);color:var(--muted)}
.ovo-widget-hint{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ovo-widget-readout{font:700 18px/1.2 var(--font-mono);color:var(--accent);flex:none}
.ovo-widget-cap{font:400 18px/1.4 var(--font-sans);color:var(--muted)}
.ovo-range{width:100%;accent-color:var(--accent);cursor:pointer;margin:0}
.ovo-chip{border:1px solid var(--line);background:color-mix(in srgb,var(--surface) 88%,transparent);color:var(--ink);font:600 15px/1.2 var(--font-mono);padding:7px 14px;border-radius:999px;cursor:pointer;transition:background .18s,border-color .18s,color .18s,transform .18s}
.ovo-chip:hover,.ovo-chip.is-active{background:var(--accent);border-color:var(--accent);color:var(--bg);transform:translateY(-1px)}
/* Before / After Auto-Sweep Luminous Wipe */
.ovo-ba-stage{position:relative;flex:1;min-height:360px;border-radius:12px;overflow:hidden;border:1px solid var(--line);background:var(--surface);box-shadow:0 24px 64px rgba(0,0,0,.32);user-select:none;touch-action:none}
.ovo-ba-layer{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;overflow:hidden}
.ovo-ba-layer--before{clip-path:inset(0 calc(100% - var(--ovo-split,50%)) 0 0);background:var(--surface-2,var(--surface))}
.ovo-ba-layer--before .ovo-ba-card{align-items:flex-start;text-align:left;padding:64px 52% 28px 34px}
.ovo-ba-layer--after .ovo-ba-card{align-items:flex-end;text-align:right;padding:64px 34px 28px 52%}
.ovo-ba-img{width:100%;height:100%;object-fit:cover;display:block;pointer-events:none}
.ovo-ba-svg{width:100%;height:100%;padding:14px;box-sizing:border-box;display:flex;align-items:center;justify-content:center}
.ovo-ba-svg svg{width:100%;height:100%;max-height:100%}
.ovo-ba-card{width:100%;height:100%;display:flex;flex-direction:column;justify-content:center;gap:12px;padding:30px;box-sizing:border-box}
.ovo-ba-card-lbl{font:700 18px/1.25 var(--font-mono);text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.ovo-ba-card-val{font:700 32px/1.15 var(--font-mono);color:var(--accent)}
.ovo-ba-card-cap{font:400 18px/1.45 var(--font-sans);color:var(--ink);max-width:26ch}
.ovo-ba-badge{position:absolute;top:16px;padding:7px 14px;border-radius:8px;background:rgba(10,14,18,.84);border:1px solid rgba(255,255,255,.16);color:#f5f7fa;font:600 15px/1.2 var(--font-mono);backdrop-filter:blur(8px);pointer-events:none;z-index:3}
.ovo-ba-badge--before{left:16px}
.ovo-ba-badge--after{right:16px}
.ovo-ba-divider{position:absolute;top:0;bottom:0;left:var(--ovo-split,50%);width:2px;background:var(--accent);transform:translateX(-1px);pointer-events:none;z-index:4;box-shadow:0 0 18px var(--accent),0 0 36px color-mix(in srgb,var(--accent) 55%,transparent)}
.ovo-ba-beam{position:absolute;inset:0 -18px;background:linear-gradient(90deg,transparent,color-mix(in srgb,var(--accent) 26%,transparent),transparent)}
.ovo-ba-knob{position:absolute;bottom:16px;left:50%;transform:translateX(-50%);width:36px;height:36px;border-radius:50%;background:var(--accent);color:var(--bg);display:flex;align-items:center;justify-content:center;font:700 16px/1 sans-serif;box-shadow:0 4px 18px rgba(0,0,0,.45)}
.ovo-ba-range{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:ew-resize;z-index:5}
/* Keynote Scenario Morph (Zero Sliders, Eased Rolling Numbers) */
.ovo-morph{background:linear-gradient(155deg,color-mix(in srgb,var(--surface) 94%,var(--accent) 6%),var(--surface));border:1px solid var(--line);border-radius:14px;padding:24px 28px;gap:18px;box-shadow:0 24px 64px rgba(0,0,0,.28);justify-content:space-between}
.ovo-morph-tabs{display:flex;gap:10px;flex-wrap:wrap}
.ovo-morph-tab{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--line);background:transparent;color:var(--muted);padding:9px 16px;border-radius:999px;font:600 16px/1.2 var(--font-sans);cursor:pointer;transition:all .24s cubic-bezier(.22,1,.36,1)}
.ovo-morph-tab-idx{font:700 13px/1 var(--font-mono);opacity:.7}
.ovo-morph-tab.is-active{background:var(--accent);border-color:var(--accent);color:var(--bg);box-shadow:0 6px 20px color-mix(in srgb,var(--accent) 35%,transparent)}
.ovo-morph-banner{display:flex;flex-direction:column;gap:6px;padding:12px 0 8px;border-bottom:1px solid var(--line)}
.ovo-morph-kicker{font:700 13px/1.2 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--accent)}
.ovo-morph-headline{font:700 28px/1.22 var(--font-display);color:var(--ink)}
.ovo-morph-summary{font:400 18px/1.45 var(--font-sans);color:var(--muted)}
.ovo-morph-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;flex:1;align-content:stretch}
.ovo-morph-card{background:color-mix(in srgb,var(--bg) 72%,var(--surface));border:1px solid var(--line);border-radius:12px;padding:18px 20px;display:flex;flex-direction:column;justify-content:center;gap:10px;transition:border-color .3s,transform .3s,box-shadow .3s}
.ovo-morph-card.is-hi{border-color:var(--accent);background:linear-gradient(135deg,var(--accent-soft),color-mix(in srgb,var(--bg) 78%,var(--surface)));box-shadow:0 10px 30px color-mix(in srgb,var(--accent) 14%,transparent)}
.ovo-morph-card-top{display:flex;align-items:center;justify-content:space-between;gap:8px}
.ovo-morph-lbl{font:600 18px/1.25 var(--font-sans);color:var(--muted)}
.ovo-morph-delta{font:700 14px/1 var(--font-mono);color:var(--accent)}
.ovo-morph-val{font:700 40px/1.05 var(--font-mono);color:var(--ink);letter-spacing:-.03em;font-variant-numeric:tabular-nums}
.ovo-morph-card.is-hi .ovo-morph-val{color:var(--accent)}
.ovo-morph-track{height:8px;border-radius:999px;background:var(--line);overflow:hidden}
.ovo-morph-fill{height:100%;border-radius:999px;background:linear-gradient(90deg,var(--accent),color-mix(in srgb,var(--accent) 65%,#ffffff));transition:width .65s cubic-bezier(.22,1,.36,1)}
/* Parameter Simulator */
.ovo-sim{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:20px 24px;gap:16px}
.ovo-sim-head{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;padding-bottom:12px;border-bottom:1px solid var(--line)}
.ovo-sim-title{font:700 21px/1.25 var(--font-sans);color:var(--ink)}
.ovo-sim-sub{font:400 18px/1.38 var(--font-sans);color:var(--muted);margin-top:4px}
.ovo-sim-presets{display:flex;flex-wrap:wrap;gap:8px;justify-content:flex-end}
.ovo-sim-body{display:grid;grid-template-columns:1fr 1.15fr;gap:20px;flex:1;min-height:0;align-items:stretch}
.ovo-sim-controls{display:flex;flex-direction:column;justify-content:space-evenly;gap:14px;padding-right:18px;border-right:1px solid var(--line)}
.ovo-sim-ctrl{display:flex;flex-direction:column;gap:8px}
.ovo-sim-ctrl-top{display:flex;align-items:center;justify-content:space-between;font:600 18px/1.3 var(--font-sans);color:var(--ink)}
.ovo-sim-ctrl-val{font:700 18px/1.2 var(--font-mono);color:var(--accent)}
.ovo-sim-outputs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-content:stretch}
.ovo-sim-out{background:var(--surface-2,var(--bg));border:1px solid var(--line);border-radius:10px;padding:16px 18px;display:flex;flex-direction:column;justify-content:center;gap:8px}
.ovo-sim-out.is-hi{border-color:var(--accent);background:var(--accent-soft)}
.ovo-sim-out-lbl{font:600 18px/1.25 var(--font-sans);color:var(--muted)}
.ovo-sim-out-val{font:700 30px/1.1 var(--font-mono);color:var(--ink);letter-spacing:-.02em}
.ovo-sim-out.is-hi .ovo-sim-out-val{color:var(--accent)}
.ovo-sim-track{height:7px;border-radius:999px;background:var(--line);overflow:hidden;margin-top:4px}
.ovo-sim-fill{height:100%;background:var(--accent);border-radius:999px;transition:width .25s ease-out}
.ovo-sim-note{font:400 15px/1.35 var(--font-sans);color:var(--muted)}
/* Cinema Reel & 60fps Spherical 360° Panorama */
.ovo-scrub-stage{position:relative;flex:1;min-height:360px;border-radius:12px;overflow:hidden;border:1px solid var(--line);background:#090d11;box-shadow:0 24px 64px rgba(0,0,0,.35);cursor:grab;user-select:none;touch-action:none}
.ovo-scrub-stage:active{cursor:grabbing}
.ovo-scrub-frame{position:absolute;inset:0;display:none;align-items:center;justify-content:center;overflow:hidden}
.ovo-scrub-frame.is-active{display:flex}
.ovo-scrub-img,.ovo-pano-canvas{width:100%;height:100%;object-fit:cover;display:block;pointer-events:none}
.ovo-pano-canvas{position:absolute;inset:0;opacity:0;transition:opacity .25s ease}
.ovo-pano-canvas.is-ready{opacity:1}
.ovo-scrub-svg{width:100%;height:100%;padding:14px;box-sizing:border-box;display:flex;align-items:center;justify-content:center}
.ovo-scrub-svg svg{width:100%;height:100%}
.ovo-scrub-badge{position:absolute;left:16px;top:16px;padding:7px 14px;border-radius:8px;background:rgba(9,13,17,.82);border:1px solid rgba(255,255,255,.16);color:#f5f7fa;font:600 15px/1.2 var(--font-mono);backdrop-filter:blur(8px);pointer-events:none;z-index:3}
.ovo-scrub-metric{position:absolute;right:16px;top:16px;padding:7px 14px;border-radius:8px;background:var(--accent);color:var(--bg);font:700 15px/1.2 var(--font-mono);pointer-events:none;z-index:3;box-shadow:0 4px 16px rgba(0,0,0,.3)}
.ovo-scrub-progress{position:absolute;left:0;right:0;bottom:0;height:4px;background:rgba(255,255,255,.12);z-index:4;pointer-events:none}
.ovo-scrub-progress-fill{height:100%;width:0%;background:var(--accent);transition:width .08s linear;box-shadow:0 0 12px var(--accent)}
.ovo-scrub-bar{display:flex;align-items:center;gap:10px}
.ovo-scrub-bar--sleek{justify-content:flex-end}
.ovo-scrub-presets{display:flex;gap:8px;flex:none}
/* Frameless Architectural / Fashion-Editorial Widget Mode (Zero Nested Rounded Cards, Zero Glow, Zero Blur) */
[data-frameless="1"] .ovo-chip,.ovo-widget[data-ovo-frameless="1"] .ovo-chip{border-radius:0;background:transparent;border:1px solid var(--line);font:600 13.5px/1.15 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;padding:6px 12px}
[data-frameless="1"] .ovo-chip:hover,[data-frameless="1"] .ovo-chip.is-active,.ovo-widget[data-ovo-frameless="1"] .ovo-chip:hover,.ovo-widget[data-ovo-frameless="1"] .ovo-chip.is-active{background:var(--ink);border-color:var(--ink);color:var(--bg);transform:none}
[data-frameless="1"] .ovo-ba-stage,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-stage{border-radius:0;box-shadow:none;border:1px solid var(--line-strong);background:transparent}
[data-frameless="1"] .ovo-ba-layer--before,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-layer--before{background:var(--surface-2,var(--surface))}
[data-frameless="1"] .ovo-ba-badge,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-badge{border-radius:0;backdrop-filter:none;background:var(--ink);color:var(--bg);border:none;font:600 13px/1.15 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;padding:5px 10px}
[data-frameless="1"] .ovo-ba-divider,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-divider{width:1px;box-shadow:none;background:var(--accent)}
[data-frameless="1"] .ovo-ba-beam,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-beam{display:none}
[data-frameless="1"] .ovo-ba-knob,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-knob{width:28px;height:28px;border-radius:0;box-shadow:none;background:var(--ink);color:var(--bg);border:1px solid var(--accent);font:600 13px/1 var(--font-mono)}
[data-frameless="1"] .ovo-morph,.ovo-widget[data-ovo-frameless="1"].ovo-morph{background:transparent;border:none;border-top:1.5px solid var(--line-strong);border-radius:0;padding:18px 0 0;box-shadow:none;gap:20px}
[data-frameless="1"] .ovo-morph-tabs,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-tabs{gap:0;border-bottom:1px solid var(--line)}
[data-frameless="1"] .ovo-morph-tab,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-tab{border:none;border-bottom:2px solid transparent;border-radius:0;padding:10px 18px 12px 0;margin-right:18px;background:transparent;color:var(--muted);font:600 18px/1.25 var(--font-sans);letter-spacing:.01em;text-transform:none}
[data-frameless="1"] .ovo-morph-tab.is-active,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-tab.is-active{background:transparent;color:var(--ink);border-bottom-color:var(--accent);box-shadow:none}
[data-frameless="1"] .ovo-morph-grid,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-grid{display:flex;flex-direction:column;gap:0;flex:1}
[data-frameless="1"] .ovo-morph-card,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-card{flex:1;background:transparent;border:none;border-top:1px solid var(--line);border-radius:0;padding:18px 0;box-shadow:none;justify-content:center;gap:12px}
[data-frameless="1"] .ovo-morph-card:first-child,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-card:first-child{border-top:none}
[data-frameless="1"] .ovo-morph-card.is-hi,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-card.is-hi{background:transparent;border-top:2px solid var(--accent);box-shadow:none}
[data-frameless="1"] .ovo-morph-val,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-val{font:700 54px/1.02 var(--font-display);letter-spacing:-.03em}
[data-frameless="1"] .ovo-morph-track,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-track{height:2px;border-radius:0;background:var(--line)}
[data-frameless="1"] .ovo-morph-fill,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-fill{border-radius:0;background:var(--accent)}
[data-frameless="1"] .ovo-sim,.ovo-widget[data-ovo-frameless="1"].ovo-sim{background:transparent;border:none;border-top:1.5px solid var(--line-strong);border-bottom:1px solid var(--line);border-radius:0;padding:16px 0;box-shadow:none}
[data-frameless="1"] .ovo-sim-outputs,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-outputs{gap:0 24px}
[data-frameless="1"] .ovo-sim-out,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-out{background:transparent;border:none;border-top:1px solid var(--line);border-radius:0;padding:18px 0 12px;justify-content:flex-start}
[data-frameless="1"] .ovo-sim-out.is-hi,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-out.is-hi{background:transparent;border-top:2px solid var(--accent)}
[data-frameless="1"] .ovo-sim-track,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-track{height:2px;border-radius:0;background:var(--line)}
[data-frameless="1"] .ovo-sim-fill,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-fill{border-radius:0;background:var(--accent)}
[data-frameless="1"] .ovo-scrub-stage,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-stage{border-radius:0;box-shadow:none;border:1px solid var(--line-strong)}
[data-frameless="1"] .ovo-scrub-badge,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-badge,[data-frameless="1"] .ovo-scrub-metric,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-metric{border-radius:0;backdrop-filter:none;box-shadow:none;padding:5px 10px;font-size:13px;letter-spacing:.08em}
[data-frameless="1"] .ovo-scrub-progress,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-progress{height:2px}
[data-frameless="1"] .ovo-scrub-progress-fill,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-progress-fill{box-shadow:none}
@media (prefers-reduced-motion:reduce){.ovo-morph-fill,.ovo-sim-fill,.ovo-scrub-progress-fill{transition:none!important}}
@media print{.ovo-widget-controls,.ovo-ba-range,.ovo-scrub-progress{display:none!important}}
""".strip()


INTERACTIVE_JS = """
(function(){
  var reducedMotion=document.documentElement.getAttribute('data-hud')==='0'||!!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  function isSlideActive(el){
    var sl=el.closest&&el.closest('.slide');
    return !sl||sl.getAttribute('data-active')==='true';
  }
  function tokenize(expr){
    var out=[],i=0,s=String(expr||'');
    while(i<s.length){
      var ch=s[i];
      if(/\\s/.test(ch)){i++;continue;}
      if(/[0-9.]/.test(ch)){
        var j=i;while(j<s.length&&/[0-9.]/.test(s[j])){j++;}
        out.push({t:'N',v:parseFloat(s.slice(i,j))});i=j;continue;
      }
      if(/[A-Za-z_]/.test(ch)){
        var k=i;while(k<s.length&&/[A-Za-z0-9_]/.test(s[k])){k++;}
        out.push({t:'I',v:s.slice(i,k)});i=k;continue;
      }
      if('+-*/^(),'.indexOf(ch)>=0){out.push({t:'O',v:ch});i++;continue;}
      return [];
    }
    return out;
  }
  function evalExpr(expr,env){
    var toks=tokenize(expr),pos=0;
    function peek(){return pos<toks.length?toks[pos]:null;}
    function take(){return toks[pos++];}
    function parseAdd(){
      var v=parseMul();
      while(peek()&&peek().t==='O'&&(peek().v==='+'||peek().v==='-')){
        var op=take().v,r=parseMul();v=op==='+'?v+r:v-r;
      }
      return v;
    }
    function parseMul(){
      var v=parsePow();
      while(peek()&&peek().t==='O'&&(peek().v==='*'||peek().v==='/')){
        var op=take().v,r=parsePow();
        v=op==='*'?v*r:(Math.abs(r)>1e-12?v/r:0);
      }
      return v;
    }
    function parsePow(){
      var b=parseUnary();
      if(peek()&&peek().t==='O'&&peek().v==='^'){take();return Math.pow(b,parsePow());}
      return b;
    }
    function parseUnary(){
      if(peek()&&peek().t==='O'&&peek().v==='-'){take();return -parseUnary();}
      if(peek()&&peek().t==='O'&&peek().v==='+'){take();return parseUnary();}
      return parsePrimary();
    }
    function parsePrimary(){
      var tk=peek();if(!tk){return 0;}
      if(tk.t==='N'){take();return tk.v;}
      if(tk.t==='I'){
        var name=take().v;
        if(peek()&&peek().t==='O'&&peek().v==='('){
          take();var args=[];
          if(!(peek()&&peek().v===')')){
            args.push(parseAdd());
            while(peek()&&peek().v===','){take();args.push(parseAdd());}
          }
          if(peek()&&peek().v===')'){take();}
          if(name==='abs'){return Math.abs(args[0]||0);}
          if(name==='min'){return Math.min.apply(null,args);}
          if(name==='max'){return Math.max.apply(null,args);}
          if(name==='round'){
            var p=Math.pow(10,args.length>1?Math.round(args[1]):0);
            return Math.round((args[0]||0)*p)/p;
          }
          return 0;
        }
        return Object.prototype.hasOwnProperty.call(env,name)?Number(env[name]):0;
      }
      if(tk.t==='O'&&tk.v==='('){take();var v=parseAdd();if(peek()&&peek().v===')'){take();}return v;}
      return 0;
    }
    var res=parseAdd();
    return isFinite(res)?res:0;
  }
  function fmtNum(val,prefix,unit,decimals){
    var d=Math.max(0,Math.min(4,Number(decimals)||0));
    var n=isFinite(val)?val:0;
    var s=d===0?Math.round(n).toLocaleString('en-US'):n.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
    return (prefix||'')+s+(unit||'');
  }
  var registry=[];
  document.querySelectorAll('[data-ovo-widget]').forEach(function(el,idx){
    var kind=el.getAttribute('data-ovo-widget');
    if(kind==='before_after_slider'){
      var bcfg={};
      try{bcfg=JSON.parse(el.getAttribute('data-ovo-config')||'{}');}catch(e){bcfg={};}
      var range=el.querySelector('.ovo-ba-range');
      var pctEl=el.querySelector('[data-ovo-ba-pct]');
      var manual=false,rafId=0,startTs=0;
      function setSplit(v){
        var cl=Math.max(5,Math.min(95,Number(v)||50));
        el.style.setProperty('--ovo-split',cl.toFixed(1)+'%');
        if(range){range.value=String(Math.round(cl));}
        if(pctEl){pctEl.textContent=Math.round(cl)+'%';}
      }
      if(range){
        range.addEventListener('pointerdown',function(){manual=true;});
        range.addEventListener('input',function(){manual=true;setSplit(range.value);});
      }
      function sweepStep(ts){
        if(!manual&&!reducedMotion&&bcfg.autoplay!==false){
          if(isSlideActive(el)){
            if(!startTs){startTs=ts;}
            var dur=Math.max(1800,Number(bcfg.duration_ms)||3600);
            var phase=((ts-startTs)%dur)/dur;
            var wave=0.5-0.5*Math.cos(phase*Math.PI*2);
            setSplit(14+wave*72);
          }else{startTs=0;}
          rafId=requestAnimationFrame(sweepStep);
        }
      }
      if(!reducedMotion&&bcfg.autoplay!==false){rafId=requestAnimationFrame(sweepStep);}
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,ready:true,setSplit:setSplit});
    }else if(kind==='scenario_morph'){
      var mcfg={};
      try{mcfg=JSON.parse(el.getAttribute('data-ovo-config')||'{}');}catch(e){mcfg={};}
      var scs=mcfg.scenarios||[];
      var curIdx=mcfg.initial_index||0,curVals=[],animRaf=0,autoTimer=null,userLocked=false;
      if(scs[curIdx]){(scs[curIdx].metrics||[]).forEach(function(m,i){curVals[i]=Number(m.value)||0;});}
      function applyScenario(nextIdx,animate){
        if(!scs.length){return;}
        curIdx=((nextIdx%scs.length)+scs.length)%scs.length;
        var sc=scs[curIdx];
        el.querySelectorAll('[data-ovo-morph-tab]').forEach(function(t){
          t.classList.toggle('is-active',parseInt(t.getAttribute('data-ovo-morph-tab')||'0',10)===curIdx);
        });
        var kEl=el.querySelector('[data-ovo-morph-kicker]');if(kEl){kEl.textContent=sc.kicker||'';}
        var hEl=el.querySelector('[data-ovo-morph-head]');if(hEl){hEl.textContent=sc.headline||'';}
        var sEl=el.querySelector('[data-ovo-morph-sum]');if(sEl){sEl.textContent=sc.summary||'';}
        var ms=sc.metrics||[];
        var fromVals=ms.map(function(m,i){return curVals[i]!==undefined?curVals[i]:(Number(m.value)||0);});
        var toVals=ms.map(function(m){return Number(m.value)||0;});
        ms.forEach(function(m,i){
          var lEl=el.querySelector('[data-ovo-morph-lbl="'+i+'"]');if(lEl){lEl.textContent=m.label||'';}
          var dEl=el.querySelector('[data-ovo-morph-delta="'+i+'"]');if(dEl){dEl.textContent=m.delta||'';}
          var bEl=el.querySelector('[data-ovo-morph-bar="'+i+'"]');
          if(bEl&&m.bar_max>0){bEl.style.width=Math.max(4,Math.min(100,(toVals[i]/m.bar_max)*100)).toFixed(1)+'%';}
        });
        if(animRaf){cancelAnimationFrame(animRaf);}
        if(!animate||reducedMotion){
          ms.forEach(function(m,i){
            curVals[i]=toVals[i];
            var vEl=el.querySelector('[data-ovo-morph-val="'+i+'"]');
            if(vEl){vEl.textContent=fmtNum(toVals[i],m.prefix,m.unit,m.decimals);}
          });
          return;
        }
        var t0=performance.now(),dur=620;
        function tick(now){
          var u=Math.min(1,(now-t0)/dur);
          var ease=1-Math.pow(1-u,3);
          ms.forEach(function(m,i){
            var v=fromVals[i]+(toVals[i]-fromVals[i])*ease;
            curVals[i]=v;
            var vEl=el.querySelector('[data-ovo-morph-val="'+i+'"]');
            if(vEl){vEl.textContent=fmtNum(v,m.prefix,m.unit,m.decimals);}
          });
          if(u<1){animRaf=requestAnimationFrame(tick);}
        }
        animRaf=requestAnimationFrame(tick);
      }
      el.querySelectorAll('[data-ovo-morph-tab]').forEach(function(btn){
        btn.addEventListener('click',function(){
          userLocked=true;
          if(autoTimer){clearInterval(autoTimer);autoTimer=null;}
          applyScenario(parseInt(btn.getAttribute('data-ovo-morph-tab')||'0',10),true);
        });
      });
      if(!reducedMotion&&mcfg.autoplay!==false&&scs.length>1){
        autoTimer=setInterval(function(){
          if(!userLocked&&isSlideActive(el)){applyScenario(curIdx+1,true);}
        },Math.max(2200,Number(mcfg.interval_ms)||3800));
      }
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,ready:true,setScenario:function(i){applyScenario(i,true);}});
    }else if(kind==='param_simulator'){
      var cfg={};
      try{cfg=JSON.parse(el.getAttribute('data-ovo-config')||'{}');}catch(e){cfg={};}
      var env={};
      (cfg.controls||[]).forEach(function(c){env[c.id]=Number(c.value)||0;});
      function recalc(){
        (cfg.controls||[]).forEach(function(c){
          var valEl=el.querySelector('[data-ovo-ctrl-val="'+c.id+'"]');
          var inp=el.querySelector('[data-ovo-ctrl="'+c.id+'"]');
          if(inp){inp.value=String(env[c.id]);}
          if(valEl){valEl.textContent=fmtNum(env[c.id],c.prefix,c.unit,c.decimals);}
        });
        (cfg.outputs||[]).forEach(function(o){
          var v=evalExpr(o.expr,env);
          env[o.id]=v;
          var outEl=el.querySelector('[data-ovo-out-val="'+o.id+'"]');
          if(outEl){outEl.textContent=fmtNum(v,o.prefix,o.unit,o.decimals);}
          var barEl=el.querySelector('[data-ovo-out-bar="'+o.id+'"]');
          if(barEl&&o.bar_max>0){barEl.style.width=Math.max(0,Math.min(100,(v/o.bar_max)*100)).toFixed(1)+'%';}
        });
      }
      el.querySelectorAll('[data-ovo-ctrl]').forEach(function(inp){
        inp.addEventListener('input',function(){
          env[inp.getAttribute('data-ovo-ctrl')]=parseFloat(inp.value)||0;
          el.querySelectorAll('[data-ovo-preset]').forEach(function(b){b.classList.remove('is-active');});
          recalc();
        });
      });
      el.querySelectorAll('[data-ovo-preset]').forEach(function(btn){
        btn.addEventListener('click',function(){
          var p=(cfg.presets||[])[parseInt(btn.getAttribute('data-ovo-preset')||'0',10)];
          if(!p||!p.values){return;}
          Object.keys(p.values).forEach(function(k){env[k]=Number(p.values[k]);});
          el.querySelectorAll('[data-ovo-preset]').forEach(function(b){b.classList.toggle('is-active',b===btn);});
          recalc();
        });
      });
      recalc();
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,ready:true,getValues:function(){return Object.assign({},env);}});
    }else if(kind==='frame_scrubber'){
      var scfg={};
      try{scfg=JSON.parse(el.getAttribute('data-ovo-config')||'{}');}catch(e){scfg={};}
      var mode=scfg.mode||'sequence';
      var frames=[].slice.call(el.querySelectorAll('[data-ovo-frame]'));
      var stage=el.querySelector('[data-ovo-drag-stage]');
      var lbl=el.querySelector('[data-ovo-scrub-label]');
      var cap=el.querySelector('[data-ovo-scrub-cap]');
      var met=el.querySelector('[data-ovo-scrub-metric]');
      var prog=el.querySelector('[data-ovo-scrub-prog]');
      var cur=scfg.initial_index||0,yaw=Number(scfg.initial_yaw)||0;
      var playing=!reducedMotion&&scfg.autoplay!==false,dir=1,lastTick=0,dragging=false;
      /* 60fps Canvas spherical equirectangular reprojection for panorama mode */
      var panoCanvas=el.querySelector('.ovo-pano-canvas');
      var panoCtx=panoCanvas&&panoCanvas.getContext?panoCanvas.getContext('2d'):null;
      var panoBuf=null,panoSw=0,panoSh=0,panoMap=null;
      if(mode==='panorama'&&panoCanvas&&panoCtx){
        var pSrc=panoCanvas.getAttribute('data-ovo-pano-src')||'';
        if(pSrc){
          var pImg=new Image();
          pImg.onload=function(){
            var off=document.createElement('canvas');
            off.width=panoSw=pImg.width;off.height=panoSh=pImg.height;
            var oc=off.getContext('2d');oc.drawImage(pImg,0,0);
            try{panoBuf=new Uint32Array(oc.getImageData(0,0,panoSw,panoSh).data.buffer);}catch(e){panoBuf=null;}
            if(panoBuf){
              var w=panoCanvas.width,h=panoCanvas.height;
              panoMap=new Int32Array(w*h);
              var halfFov=(Number(scfg.hfov_deg)||86)*Math.PI/360;
              var f=(w/2)/Math.tan(halfFov);
              for(var x=0;x<w;x++){
                var a=(x+0.5-w/2)/f;
                var lon=Math.floor((0.5+Math.atan(a)/(2*Math.PI))*panoSw);
                if(lon<0){lon=0;}if(lon>=panoSw){lon=panoSw-1;}
                var len=Math.hypot(a,1)*f;
                for(var y=0;y<h;y++){
                  var lat=Math.floor((0.5+Math.atan((y+0.5-h/2)/len)/Math.PI)*panoSh);
                  if(lat<0){lat=0;}if(lat>=panoSh){lat=panoSh-1;}
                  panoMap[y*w+x]=lat*panoSw+lon;
                }
              }
              panoCanvas.classList.add('is-ready');
              renderPano(yaw);
            }
          };
          pImg.src=pSrc;
        }
      }
      function renderPano(yDeg){
        yaw=((Number(yDeg)||0)%360+360)%360;
        if(lbl){lbl.textContent='360° · '+Math.round(yaw)+'°';}
        if(prog){prog.style.width=((yaw/360)*100).toFixed(1)+'%';}
        var pr=el.querySelector('[data-ovo-pano-range]');if(pr){pr.value=String(Math.round(yaw));}
        if(!panoBuf||!panoMap||!panoCtx){return;}
        var w=panoCanvas.width,h=panoCanvas.height;
        var dest=panoCtx.createImageData(w,h),out=new Uint32Array(dest.data.buffer);
        var shift=Math.round(panoSw*yaw/360)%panoSw;
        for(var i=0;i<out.length;i++){
          var a=panoMap[i];
          var col=a%panoSw;
          out[i]=panoBuf[a+shift-(col+shift>=panoSw?panoSw:0)];
        }
        panoCtx.putImageData(dest,0,0);
      }
      function setFrame(next){
        if(!frames.length){return;}
        cur=((next%frames.length)+frames.length)%frames.length;
        frames.forEach(function(f,i){f.classList.toggle('is-active',i===cur);});
        var sr=el.querySelector('[data-ovo-scrub-range]');if(sr){sr.value=String(cur);}
        if(prog){prog.style.width=(frames.length>1?(cur/(frames.length-1))*100:100).toFixed(1)+'%';}
        var m=(scfg.frames||[])[cur]||{};
        var ang=m.angle_deg!==null&&m.angle_deg!==undefined?' · '+m.angle_deg+'°':'';
        if(lbl){lbl.textContent=(m.label||((cur+1)+'/'+frames.length))+ang;}
        if(cap&&m.caption){cap.textContent=m.caption;}
        if(met){
          if(m.metric){met.textContent=m.metric;met.hidden=false;}
          else{met.hidden=true;}
        }
      }
      var sr=el.querySelector('[data-ovo-scrub-range]');
      if(sr){sr.addEventListener('input',function(){playing=false;setFrame(parseInt(sr.value,10)||0);});}
      var pr=el.querySelector('[data-ovo-pano-range]');
      if(pr){pr.addEventListener('input',function(){playing=false;renderPano(pr.value);});}
      el.querySelectorAll('[data-ovo-jump]').forEach(function(btn){
        btn.addEventListener('click',function(){playing=false;setFrame(parseInt(btn.getAttribute('data-ovo-jump')||'0',10));});
      });
      el.querySelectorAll('[data-ovo-yaw]').forEach(function(btn){
        btn.addEventListener('click',function(){playing=false;renderPano(parseFloat(btn.getAttribute('data-ovo-yaw')||'0'));});
      });
      var playBtn=el.querySelector('[data-ovo-play]');
      if(playBtn){
        playBtn.addEventListener('click',function(){
          playing=!playing;
          playBtn.textContent=playing?'暂停':'播放';
          playBtn.classList.toggle('is-active',playing);
        });
      }
      if(stage){
        var startX=0,startVal=0,moved=false;
        stage.addEventListener('pointerdown',function(ev){
          dragging=true;moved=false;startX=ev.clientX;startVal=mode==='panorama'?yaw:cur;
          if(stage.setPointerCapture){try{stage.setPointerCapture(ev.pointerId);}catch(e){}}
        });
        stage.addEventListener('pointermove',function(ev){
          if(!dragging){return;}
          var dx=ev.clientX-startX;
          if(Math.abs(dx)>6){moved=true;playing=false;}
          if(mode==='panorama'){renderPano(startVal-(dx*0.32));}
          else if(frames.length>1){setFrame(startVal+Math.round(dx/28));}
        });
        stage.addEventListener('pointerup',function(){
          if(dragging&&!moved){playing=!playing;}
          dragging=false;
        });
        stage.addEventListener('pointercancel',function(){dragging=false;});
      }
      var stepMs=Math.max(40,Math.round(1000/(Number(scfg.fps)||12)));
      var dps=Number(scfg.pano_speed_dps)||26;
      var pauseUntil=0;
      function autoLoop(ts){
        if(playing&&!dragging&&isSlideActive(el)){
          if(mode==='panorama'){
            if(lastTick&&panoBuf){renderPano(yaw+((ts-lastTick)/1000)*dps);}
            lastTick=ts;
          }else if(frames.length>1){
            if(ts>=pauseUntil&&ts-lastTick>=stepMs){
              lastTick=ts;
              var nxt=cur+dir;
              if(scfg.ping_pong!==false){
                if(nxt>=frames.length-1){setFrame(frames.length-1);dir=-1;pauseUntil=ts+1100;}
                else if(nxt<=0){setFrame(0);dir=1;pauseUntil=ts+900;}
                else{setFrame(nxt);}
              }else{setFrame(nxt);}
            }
          }
        }else{lastTick=ts;}
        requestAnimationFrame(autoLoop);
      }
      if(mode==='panorama'){renderPano(yaw);}else{setFrame(cur);}
      if(!reducedMotion){requestAnimationFrame(autoLoop);}
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,mode:mode,ready:true,setFrame:setFrame,setYaw:renderPano});
    }
  });
  window.__ovoInteractive=registry;
})();
""".strip()


__all__ = [
    "INTERACTIVE_CSS",
    "INTERACTIVE_JS",
    "INTERACTIVE_KINDS",
    "evaluate_formula",
    "is_interactive_visual",
    "normalize_widget_kind",
    "render_interactive_widget",
]
