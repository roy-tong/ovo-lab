"""Declarative, CSP-safe interactive presentation widgets for ``ovo.deck-studio/1``.

Provides three high-leverage audience manipulation widgets compiled into static
HTML/CSS plus a single trusted, zero-dependency local runtime script (no
``eval()``, no ``new Function()``, no CDN, 100% offline):

1. ``before_after_slider`` — Before/after image or SVG comparison with range
   slider, pointer drag, and keyboard accessibility.
2. ``param_simulator`` — Live parameter sandbox with scenario presets, safe
   recursive-descent arithmetic evaluator (SSR initial values in Python + live
   client updates in JS), and live metric/bar readouts.
3. ``frame_scrubber`` — Multi-angle / sequence frame scrubber (with play/pause,
   viewpoint presets, and horizontal drag) plus ``mode="panorama"`` 360° drag-pan.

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
    "param_simulator",
    "frame_scrubber",
)

_KIND_ALIASES: Dict[str, str] = {
    "before_after_slider": "before_after_slider",
    "before_after_compare": "before_after_slider",
    "compare_slider": "before_after_slider",
    "param_simulator": "param_simulator",
    "interactive_simulator": "param_simulator",
    "sandbox": "param_simulator",
    "frame_scrubber": "frame_scrubber",
    "sequence_scrubber": "frame_scrubber",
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
    b_label = str(before.get("label") or "Before")
    a_label = str(after.get("label") or "After")
    b_metric = str(before.get("metric") or "")
    a_metric = str(after.get("metric") or "")
    caption = str(spec.get("caption") or "")
    b_html = _render_layer_content(before, colors, chart_series, base_dir)
    a_html = _render_layer_content(after, colors, chart_series, base_dir)
    aria = escape(str(spec.get("aria_label") or f"{b_label} vs {a_label}"), quote=True)
    return (
        f'<div class="ovo-widget ovo-ba" data-ovo-widget="before_after_slider" style="--ovo-split:{split}%">'
        f'<div class="ovo-ba-stage">'
        f'<div class="ovo-ba-layer ovo-ba-layer--after">{a_html}'
        f'<span class="ovo-ba-badge ovo-ba-badge--after" data-role="label">{escape(a_label)}'
        + (f' · <strong>{escape(a_metric)}</strong>' if a_metric else "")
        + '</span></div>'
        f'<div class="ovo-ba-layer ovo-ba-layer--before">{b_html}'
        f'<span class="ovo-ba-badge ovo-ba-badge--before" data-role="label">{escape(b_label)}'
        + (f' · <strong>{escape(b_metric)}</strong>' if b_metric else "")
        + '</span></div>'
        f'<div class="ovo-ba-divider" aria-hidden="true"><span class="ovo-ba-knob" aria-hidden="true">⇄</span></div>'
        f'<input class="ovo-ba-range" type="range" min="5" max="95" value="{split}" aria-label="{aria}"/>'
        f'</div>'
        f'<div class="ovo-widget-bar ovo-widget-controls">'
        f'<span class="ovo-widget-hint" data-role="label">拖动对比：{escape(b_label)} ↔ {escape(a_label)}</span>'
        f'<span class="ovo-widget-readout" data-role="label" data-ovo-ba-pct="1">{split}%</span>'
        f'</div>'
        + (f'<div class="ovo-widget-cap" data-role="label">{escape(caption)}</div>' if caption else "")
        + '</div>'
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

    return (
        f'<div class="ovo-widget ovo-sim" data-ovo-widget="param_simulator" data-ovo-config="{cfg_attr}">'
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

    frames_meta: List[Dict[str, Any]] = []
    rendered_frames: List[str] = []
    init_idx = max(0, min(len(raw_frames) - 1, int(spec.get("initial_index", 0))))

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
            cls = "ovo-scrub-img ovo-scrub-img--pano" if mode == "panorama" else "ovo-scrub-img"
            body = f'<img class="{cls}" src="{escape(resolved, quote=True)}" alt="{escape(label, quote=True)}" draggable="false"/>'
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

    init_meta = frames_meta[init_idx]
    cfg = {
        "mode": mode,
        "initial_index": init_idx,
        "initial_yaw": float(spec.get("initial_yaw", 0.0)),
        "frames": frames_meta,
    }
    cfg_attr = escape(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")), quote=True)

    preset_html = ""
    raw_presets = [p for p in (spec.get("presets") or []) if isinstance(p, Mapping)]
    if raw_presets:
        chips = []
        for p in raw_presets[:5]:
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
        slider_html = (
            f'<input class="ovo-range" type="range" min="-180" max="180" step="1" value="{int(round(init_yaw))}" '
            f'data-ovo-pano-range="1" aria-label="360° 水平视角"/>'
        )
        readout = f"Yaw {int(round(init_yaw))}°"
        hint = "左右拖动观察 360° 视角"
        play_btn = ""
    else:
        max_idx = max(0, len(frames_meta) - 1)
        slider_html = (
            f'<input class="ovo-range" type="range" min="0" max="{max_idx}" step="1" value="{init_idx}" '
            f'data-ovo-scrub-range="1" aria-label="帧序与机位控制"/>'
        )
        angle_txt = f" · {init_meta['angle_deg']}°" if init_meta.get("angle_deg") is not None else ""
        readout = f"{init_idx + 1}/{len(frames_meta)} · {init_meta['label']}{angle_txt}"
        hint = "拖动画面或滑块切换视角/序列"
        play_btn = (
            '<button type="button" class="ovo-chip" data-ovo-play="1">播放</button>'
            if len(frames_meta) > 1 and spec.get("show_play", True)
            else ""
        )

    cap_txt = init_meta["caption"] or str(spec.get("caption") or "")
    metric_badge = (
        f'<span class="ovo-scrub-metric" data-ovo-scrub-metric="1">{escape(init_meta["metric"])}</span>'
        if init_meta.get("metric")
        else '<span class="ovo-scrub-metric" data-ovo-scrub-metric="1" hidden></span>'
    )
    return (
        f'<div class="ovo-widget ovo-scrub" data-ovo-widget="frame_scrubber" '
        f'data-ovo-mode="{escape(mode, quote=True)}" data-ovo-config="{cfg_attr}">'
        f'<div class="ovo-scrub-stage" data-ovo-drag-stage="1">'
        f'{"".join(rendered_frames)}'
        f'<span class="ovo-scrub-badge" data-ovo-scrub-label="1">{escape(readout)}</span>'
        f'{metric_badge}'
        f'</div>'
        f'<div class="ovo-scrub-bar ovo-widget-controls">'
        f'{play_btn}{slider_html}{preset_html}'
        f'</div>'
        f'<div class="ovo-widget-bar">'
        f'<span class="ovo-widget-hint" data-ovo-scrub-cap="1">{escape(cap_txt or hint)}</span>'
        f'</div>'
        f'</div>'
    )


def render_interactive_widget(
    spec: Mapping[str, Any],
    colors: Dict[str, str],
    chart_series: Sequence[str],
    *,
    base_dir: Optional[Path] = None,
) -> str:
    """Render any supported declarative interactive widget spec to static HTML."""
    kind = normalize_widget_kind(spec)
    if kind == "before_after_slider":
        return _render_before_after(spec, colors, chart_series, base_dir)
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
.ovo-chip{border:1px solid var(--line);background:var(--surface);color:var(--ink);font:600 15px/1.2 var(--font-mono);padding:6px 13px;border-radius:999px;cursor:pointer;transition:background .15s,border-color .15s,color .15s}
.ovo-chip:hover,.ovo-chip.is-active{background:var(--accent);border-color:var(--accent);color:var(--bg)}
/* Before / After Comparison Slider */
.ovo-ba-stage{position:relative;flex:1;min-height:320px;border-radius:var(--radius,6px);overflow:hidden;border:1px solid var(--line);background:var(--surface);user-select:none;touch-action:none}
.ovo-ba-layer{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;overflow:hidden}
.ovo-ba-layer--before{clip-path:inset(0 calc(100% - var(--ovo-split,50%)) 0 0);background:var(--surface-2,var(--surface))}
.ovo-ba-layer--before .ovo-ba-card{align-items:flex-start;text-align:left;padding:56px 52% 28px 28px}
.ovo-ba-layer--after .ovo-ba-card{align-items:flex-end;text-align:right;padding:56px 28px 28px 52%}
.ovo-ba-img{width:100%;height:100%;object-fit:cover;display:block;pointer-events:none}
.ovo-ba-svg{width:100%;height:100%;padding:14px;box-sizing:border-box;display:flex;align-items:center;justify-content:center}
.ovo-ba-svg svg{width:100%;height:100%;max-height:100%}
.ovo-ba-card{width:100%;height:100%;display:flex;flex-direction:column;justify-content:center;gap:10px;padding:28px;box-sizing:border-box}
.ovo-ba-card-lbl{font:700 18px/1.25 var(--font-mono);text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.ovo-ba-card-val{font:700 28px/1.18 var(--font-mono);color:var(--accent)}
.ovo-ba-card-cap{font:400 18px/1.45 var(--font-sans);color:var(--ink);max-width:26ch}
.ovo-ba-badge{position:absolute;top:12px;padding:6px 12px;border-radius:4px;background:rgba(12,15,18,.86);color:#f4f6f8;font:600 15px/1.2 var(--font-mono);pointer-events:none;z-index:3}
.ovo-ba-badge--before{left:12px}
.ovo-ba-badge--after{right:12px}
.ovo-ba-divider{position:absolute;top:0;bottom:0;left:var(--ovo-split,50%);width:2px;background:var(--accent);transform:translateX(-1px);pointer-events:none;z-index:4}
.ovo-ba-knob{position:absolute;bottom:14px;left:50%;transform:translateX(-50%);width:34px;height:34px;border-radius:50%;background:var(--accent);color:var(--bg);display:flex;align-items:center;justify-content:center;font:700 15px/1 sans-serif;box-shadow:0 2px 10px rgba(0,0,0,.35)}
.ovo-ba-range{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:ew-resize;z-index:5}
/* Parameter Simulator */
.ovo-sim{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius,6px);padding:20px 24px;gap:16px}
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
.ovo-sim-out{background:var(--surface-2,var(--bg));border:1px solid var(--line);border-radius:var(--radius,6px);padding:16px 18px;display:flex;flex-direction:column;justify-content:center;gap:8px}
.ovo-sim-out.is-hi{border-color:var(--accent);background:var(--accent-soft)}
.ovo-sim-out-lbl{font:600 18px/1.25 var(--font-sans);color:var(--muted)}
.ovo-sim-out-val{font:700 30px/1.1 var(--font-mono);color:var(--ink);letter-spacing:-.02em}
.ovo-sim-out.is-hi .ovo-sim-out-val{color:var(--accent)}
.ovo-sim-track{height:7px;border-radius:999px;background:var(--line);overflow:hidden;margin-top:4px}
.ovo-sim-fill{height:100%;background:var(--accent);border-radius:999px;transition:width .12s ease-out}
.ovo-sim-note{font:400 15px/1.35 var(--font-sans);color:var(--muted)}
/* Frame / Angle / Panorama Scrubber */
.ovo-scrub-stage{position:relative;flex:1;min-height:300px;border-radius:var(--radius,6px);overflow:hidden;border:1px solid var(--line);background:#0c0f12;cursor:grab;user-select:none;touch-action:none}
.ovo-scrub-stage:active{cursor:grabbing}
.ovo-scrub-frame{position:absolute;inset:0;display:none;align-items:center;justify-content:center;overflow:hidden}
.ovo-scrub-frame.is-active{display:flex}
.ovo-scrub-img{width:100%;height:100%;object-fit:contain;display:block;pointer-events:none}
.ovo-scrub-img--pano{width:220%;max-width:none;height:100%;object-fit:cover;transform:translateX(var(--ovo-pano-x,0%));transition:transform .04s linear}
.ovo-scrub-svg{width:100%;height:100%;padding:14px;box-sizing:border-box;display:flex;align-items:center;justify-content:center}
.ovo-scrub-svg svg{width:100%;height:100%}
.ovo-scrub-badge{position:absolute;left:12px;top:12px;padding:6px 12px;border-radius:4px;background:rgba(12,15,18,.86);color:#f4f6f8;font:600 15px/1.2 var(--font-mono);pointer-events:none;z-index:3}
.ovo-scrub-metric{position:absolute;right:12px;top:12px;padding:6px 12px;border-radius:4px;background:var(--accent);color:var(--bg);font:700 15px/1.2 var(--font-mono);pointer-events:none;z-index:3}
.ovo-scrub-bar{display:flex;align-items:center;gap:10px}
.ovo-scrub-presets{display:flex;gap:6px;flex:none}
@media print{.ovo-widget-controls,.ovo-ba-range{display:none!important}}
""".strip()


INTERACTIVE_JS = """
(function(){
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
        var op=take().v,r=parseMul();
        v=op==='+'?v+r:v-r;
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
      var range=el.querySelector('.ovo-ba-range');
      var pctEl=el.querySelector('[data-ovo-ba-pct]');
      function setSplit(v){
        var cl=Math.max(5,Math.min(95,Math.round(Number(v)||50)));
        el.style.setProperty('--ovo-split',cl+'%');
        if(range){range.value=String(cl);}
        if(pctEl){pctEl.textContent=cl+'%';}
      }
      if(range){range.addEventListener('input',function(){setSplit(range.value);});}
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,ready:true,setSplit:setSplit});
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
      var cur=scfg.initial_index||0,yaw=scfg.initial_yaw||0,timer=null;
      function setFrame(next){
        if(!frames.length){return;}
        cur=((next%frames.length)+frames.length)%frames.length;
        frames.forEach(function(f,i){f.classList.toggle('is-active',i===cur);});
        var sr=el.querySelector('[data-ovo-scrub-range]');
        if(sr){sr.value=String(cur);}
        var m=(scfg.frames||[])[cur]||{};
        var ang=m.angle_deg!==null&&m.angle_deg!==undefined?' · '+m.angle_deg+'°':'';
        if(lbl){lbl.textContent=(cur+1)+'/'+frames.length+' · '+(m.label||'')+ang;}
        if(cap&&m.caption){cap.textContent=m.caption;}
        if(met){
          if(m.metric){met.textContent=m.metric;met.hidden=false;}
          else{met.hidden=true;}
        }
      }
      function setYaw(nextYaw){
        yaw=Math.max(-180,Math.min(180,Math.round(Number(nextYaw)||0)));
        var shift=-(yaw/180)*27;
        el.style.setProperty('--ovo-pano-x',shift.toFixed(2)+'%');
        var pr=el.querySelector('[data-ovo-pano-range]');
        if(pr){pr.value=String(yaw);}
        if(lbl){lbl.textContent='Yaw '+yaw+'°';}
      }
      var sr=el.querySelector('[data-ovo-scrub-range]');
      if(sr){sr.addEventListener('input',function(){setFrame(parseInt(sr.value,10)||0);});}
      var pr=el.querySelector('[data-ovo-pano-range]');
      if(pr){pr.addEventListener('input',function(){setYaw(pr.value);});}
      el.querySelectorAll('[data-ovo-jump]').forEach(function(btn){
        btn.addEventListener('click',function(){setFrame(parseInt(btn.getAttribute('data-ovo-jump')||'0',10));});
      });
      el.querySelectorAll('[data-ovo-yaw]').forEach(function(btn){
        btn.addEventListener('click',function(){setYaw(parseFloat(btn.getAttribute('data-ovo-yaw')||'0'));});
      });
      var playBtn=el.querySelector('[data-ovo-play]');
      if(playBtn){
        playBtn.addEventListener('click',function(){
          if(timer){clearInterval(timer);timer=null;playBtn.textContent='播放';playBtn.classList.remove('is-active');}
          else{timer=setInterval(function(){setFrame(cur+1);},650);playBtn.textContent='暂停';playBtn.classList.add('is-active');}
        });
      }
      if(stage){
        var dragging=false,startX=0,startVal=0;
        stage.addEventListener('pointerdown',function(ev){
          dragging=true;startX=ev.clientX;startVal=mode==='panorama'?yaw:cur;
          if(stage.setPointerCapture){try{stage.setPointerCapture(ev.pointerId);}catch(e){}}
        });
        stage.addEventListener('pointermove',function(ev){
          if(!dragging){return;}
          var dx=ev.clientX-startX;
          if(mode==='panorama'){setYaw(startVal-(dx*0.45));}
          else if(frames.length>1){setFrame(startVal+Math.round(dx/36));}
        });
        stage.addEventListener('pointerup',function(){dragging=false;});
        stage.addEventListener('pointercancel',function(){dragging=false;});
      }
      if(mode==='panorama'){setYaw(yaw);}else{setFrame(cur);}
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,mode:mode,ready:true,setFrame:setFrame,setYaw:setYaw});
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
