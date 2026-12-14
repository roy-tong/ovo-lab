"""Render inline SVG visuals to 2x PNG, looping animated GIF, or optional MP4.

Uses local Headless Chrome for exact CJK font/CSS-token fidelity (matching HTML
decks pixel-for-pixel), Pillow for adaptive-palette GIF synthesis, and optional
``ffmpeg`` for MP4 video encapsulation. Never fakes missing dependencies.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import deck_inspect, design_systems, svg_advanced, svg_visuals

_VIEWBOX_RE = re.compile(
    r'viewBox\s*=\s*["\']\s*([0-9.+-]+)\s+([0-9.+-]+)\s+([0-9.+-]+)\s+([0-9.+-]+)\s*["\']',
    re.I,
)


def parse_svg_size(svg_markup: str, default: Tuple[int, int] = (960, 540)) -> Tuple[int, int]:
    """Infer natural (width, height) from an SVG's viewBox attribute."""
    match = _VIEWBOX_RE.search(str(svg_markup or ""))
    if not match:
        return default
    try:
        vw = max(1.0, float(match.group(3)))
        vh = max(1.0, float(match.group(4)))
        return int(round(vw)), int(round(vh))
    except ValueError:
        return default


def _build_svg_harness(
    svg_markup: str,
    *,
    width: int,
    height: int,
    theme: str = "butter-cobalt",
    bg: str = "",
    padding: int = 16,
    freeze_motion: bool = True,
    scrub_sec: Optional[float] = None,
) -> str:
    spec = design_systems.get_theme(theme or "butter-cobalt")
    theme_css = design_systems.theme_css_bundle(spec["id"])
    bg_css = bg or spec["colors"]["surface"]
    freeze_css = (
        ".ds-anim-bar,.ds-anim-vbar,.ds-anim-rise,.ds-anim-draw,.ds-anim-pulse,.ds-anim-flow"
        "{animation:none!important;opacity:1!important;transform:none!important;stroke-dashoffset:0!important}"
        if freeze_motion else ""
    )
    scrub_js = ""
    if scrub_sec is not None:
        scrub_js = (
            "<script>(function(){"
            f"var t={float(scrub_sec):.4f};"
            "document.querySelectorAll('.ds-anim-bar,.ds-anim-vbar,.ds-anim-rise,.ds-anim-draw,.ds-anim-pulse,.ds-anim-flow').forEach(function(el){"
            "var base=parseFloat(getComputedStyle(el).animationDelay)||0;"
            "el.style.animationPlayState='paused';"
            "el.style.animationDelay=(base - t).toFixed(4)+'s';"
            "});})();</script>"
        )
    return (
        f'<!doctype html><html lang="zh-CN" data-theme="{spec["id"]}"><head><meta charset="utf-8">'
        f"<style>{theme_css}\n{svg_advanced.SVG_MOTION_CSS}\n{freeze_css}\n"
        f"*{{box-sizing:border-box;margin:0;padding:0}}"
        f"html,body{{width:{width}px;height:{height}px;overflow:hidden;background:{bg_css};"
        f"display:flex;align-items:center;justify-content:center;padding:{padding}px}}"
        f"svg{{width:100%;height:100%;max-width:100%;max-height:100%;display:block}}"
        f"</style></head><body>{svg_markup}{scrub_js}</body></html>"
    )


def _capture_harness_png(
    html_text: str,
    out_png: Path,
    *,
    width: int,
    height: int,
    scale: int = 2,
    transparent: bool = False,
    chrome: str = "",
    timeout: int = 45,
) -> None:
    browser = deck_inspect.find_chrome(chrome)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as handle:
        handle.write(html_text)
        tmp_html = Path(handle.name)
    try:
        cmd = [
            browser, "--headless=new", "--disable-gpu", "--no-sandbox",
            f"--window-size={int(width)},{int(height)}",
            f"--force-device-scale-factor={max(1, int(scale))}",
            "--hide-scrollbars",
        ]
        if transparent:
            cmd.append("--default-background-color=00000000")
        cmd.extend([f"--screenshot={out_png}", tmp_html.as_uri()])
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if done.returncode != 0 or not out_png.is_file():
            raise RuntimeError("SVG 栅格化失败：%s" % (done.stderr or done.stdout)[-400:])
    finally:
        tmp_html.unlink(missing_ok=True)


def render_svg_to_png(
    svg_markup: str,
    out_png: Any,
    *,
    width: int = 0,
    height: int = 0,
    theme: str = "butter-cobalt",
    bg: str = "",
    scale: int = 2,
    padding: int = 12,
    chrome: str = "",
) -> Dict[str, Any]:
    """Rasterize an inline SVG into a crisp 2x Retina PNG via Headless Chrome."""
    raw_svg = str(svg_markup or "").strip()
    if "<svg" not in raw_svg.lower():
        raise ValueError("svg_markup 必须包含有效的 <svg> 元素")
    vb_w, vb_h = parse_svg_size(raw_svg)
    w = int(width) if int(width or 0) > 0 else min(1440, max(480, vb_w))
    h = int(height) if int(height or 0) > 0 else max(180, int(round(w * vb_h / float(max(1, vb_w)))))
    target = Path(out_png).expanduser().resolve()
    transparent = bg.strip().lower() == "transparent"
    harness = _build_svg_harness(
        raw_svg, width=w, height=h, theme=theme,
        bg="transparent" if transparent else bg, padding=padding, freeze_motion=True,
    )
    _capture_harness_png(harness, target, width=w, height=h, scale=scale, transparent=transparent, chrome=chrome)
    data = target.read_bytes()
    return {
        "ok": True,
        "format": "png",
        "path": str(target),
        "width": w * max(1, int(scale)),
        "height": h * max(1, int(scale)),
        "logical_size": [w, h],
        "scale": max(1, int(scale)),
        "bytes": len(data),
        "sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
    }


def _render_frame_sequence(
    svg_markup: str,
    frame_dir: Path,
    *,
    width: int,
    height: int,
    theme: str,
    bg: str,
    frames: int,
    duration_sec: float,
    scale: int,
    chrome: str,
) -> List[Path]:
    frame_dir.mkdir(parents=True, exist_ok=True)
    count = max(4, min(60, int(frames)))
    written: List[Path] = []
    for idx in range(count):
        t_sec = duration_sec * idx / float(max(1, count - 1))
        harness = _build_svg_harness(
            svg_markup, width=width, height=height, theme=theme, bg=bg,
            padding=14, freeze_motion=False, scrub_sec=t_sec,
        )
        frame_path = frame_dir / f"frame_{idx:03d}.png"
        _capture_harness_png(harness, frame_path, width=width, height=height, scale=scale, chrome=chrome)
        written.append(frame_path)
    return written


def render_svg_to_gif(
    svg_markup: str,
    out_gif: Any,
    *,
    width: int = 800,
    height: int = 0,
    theme: str = "butter-cobalt",
    bg: str = "",
    frames: int = 12,
    duration_sec: float = 1.25,
    fps: int = 10,
    hold_last_ms: int = 1200,
    chrome: str = "",
) -> Dict[str, Any]:
    """Render an animated SVG into a smooth, looping GIF (for PPTX, WeChat & X)."""
    try:
        from PIL import Image
    except ImportError as exc:
        raise ValueError("生成 SVG 动图 GIF 需要安装 Pillow（pip install 'folovo[gif]' 或使用 .venv）") from exc
    raw_svg = str(svg_markup or "").strip()
    if "<svg" not in raw_svg.lower():
        raise ValueError("svg_markup 必须包含有效的 <svg> 元素")
    vb_w, vb_h = parse_svg_size(raw_svg)
    w = max(320, int(width or 800))
    h = int(height) if int(height or 0) > 0 else max(180, int(round(w * vb_h / float(max(1, vb_w)))))
    target = Path(out_gif).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ovo_svg_gif_") as tmp:
        pngs = _render_frame_sequence(
            raw_svg, Path(tmp), width=w, height=h, theme=theme, bg=bg,
            frames=frames, duration_sec=duration_sec, scale=1, chrome=chrome,
        )
        imgs = [Image.open(p).convert("RGB").quantize(colors=256) for p in pngs]
        frame_ms = max(40, int(round(1000.0 / max(1, int(fps)))))
        durations = [frame_ms] * (len(imgs) - 1) + [max(frame_ms, int(hold_last_ms))]
        imgs[0].save(
            target, format="GIF", save_all=True, append_images=imgs[1:],
            duration=durations, loop=0, optimize=True,
        )
    data = target.read_bytes()
    return {
        "ok": True,
        "format": "gif",
        "path": str(target),
        "width": w,
        "height": h,
        "frames": len(imgs),
        "fps": int(fps),
        "bytes": len(data),
        "sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
    }


def render_svg_to_mp4(
    svg_markup: str,
    out_mp4: Any,
    *,
    width: int = 1280,
    height: int = 0,
    theme: str = "butter-cobalt",
    bg: str = "",
    frames: int = 24,
    duration_sec: float = 1.6,
    fps: int = 15,
    chrome: str = "",
) -> Dict[str, Any]:
    """Render an animated SVG into an H.264 MP4 clip (requires optional ``ffmpeg``)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise FileNotFoundError("导出 MP4 需要可选依赖 ffmpeg；macOS 可运行 `brew install ffmpeg` 后重试。")
    raw_svg = str(svg_markup or "").strip()
    if "<svg" not in raw_svg.lower():
        raise ValueError("svg_markup 必须包含有效的 <svg> 元素")
    vb_w, vb_h = parse_svg_size(raw_svg)
    w = (max(320, int(width or 1280)) // 2) * 2
    h_raw = int(height) if int(height or 0) > 0 else max(180, int(round(w * vb_h / float(max(1, vb_w)))))
    h = (h_raw // 2) * 2
    target = Path(out_mp4).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ovo_svg_mp4_") as tmp:
        _render_frame_sequence(
            raw_svg, Path(tmp), width=w, height=h, theme=theme, bg=bg,
            frames=frames, duration_sec=duration_sec, scale=1, chrome=chrome,
        )
        cmd = [
            ffmpeg, "-y", "-framerate", str(max(1, int(fps))),
            "-i", str(Path(tmp) / "frame_%03d.png"),
            "-vf", "tpad=stop_mode=clone:stop_duration=1.2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(target),
        ]
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if done.returncode != 0 or not target.is_file():
            raise RuntimeError("ffmpeg 封装 MP4 失败：%s" % (done.stderr or done.stdout)[-400:])
    data = target.read_bytes()
    return {
        "ok": True,
        "format": "mp4",
        "path": str(target),
        "width": w,
        "height": h,
        "frames": int(frames),
        "fps": int(fps),
        "bytes": len(data),
        "sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
    }


def render_visual_spec_to_asset(
    visual: Dict[str, Any],
    out_path: Any,
    *,
    fmt: str = "png",
    theme: str = "butter-cobalt",
    width: int = 0,
    height: int = 0,
    bg: str = "",
    chrome: str = "",
) -> Dict[str, Any]:
    """Compile a declarative visual spec into SVG and render to PNG / GIF / MP4."""
    spec = design_systems.get_theme(theme or "butter-cobalt")
    svg = svg_visuals.render_visual_spec(visual, spec["colors"], spec["chart_series"])
    if not svg:
        raise ValueError("无法从 visual spec 生成有效 SVG（请检查 kind 与数据字段）")
    kind = str(fmt or "png").strip().lower()
    if kind == "png":
        return render_svg_to_png(svg, out_path, width=width, height=height, theme=spec["id"], bg=bg, chrome=chrome)
    if kind == "gif":
        return render_svg_to_gif(svg, out_path, width=width or 800, height=height, theme=spec["id"], bg=bg, chrome=chrome)
    if kind == "mp4":
        return render_svg_to_mp4(svg, out_path, width=width or 1280, height=height, theme=spec["id"], bg=bg, chrome=chrome)
    raise ValueError(f"不支持的输出格式：{fmt}（支持 png / gif / mp4）")
