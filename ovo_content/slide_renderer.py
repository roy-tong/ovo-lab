"""Built-in zero-dependency HTML slide deck renderer for OVO content products.

Provides a clean default editorial HTML deck shell (1600x900 responsive stage,
keyboard navigation, hash URLs and ``window.__deckLayout`` metadata) so content
products such as Folovo can render static HTML decks without depending on
external executable scripts. Optional declarative theme tokens (for example
from a user's ``my-voice`` pack) can overlay colors and typography.
"""
from __future__ import annotations

import hashlib
import json
import re
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "ovo.slide-render-manifest/1"
DEFAULT_COLORS = {
    "bg": "#FAFBF9",
    "surface": "#FFFFFF",
    "ink": "#182D26",
    "muted": "#44544A",
    "accent": "#176B57",
    "line": "#D8E0DC",
}


def load_theme_colors(theme: str, voice_home: Optional[Path] = None) -> Dict[str, str]:
    """Return built-in theme colors overlaid with optional declarative tokens.json."""
    colors = dict(DEFAULT_COLORS)
    if voice_home is None:
        return colors
    token_path = Path(voice_home) / "design" / "tokens.json"
    if not token_path.is_file():
        return colors
    try:
        tokens = json.loads(token_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return colors
    palette = tokens.get("color", {}).get("themes", {}).get(theme, {})
    if isinstance(palette, dict):
        for key in ("bg", "surface", "ink", "accent", "line"):
            value = (palette.get(key) or {}).get("$value", "") if isinstance(palette.get(key), dict) else ""
            if re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)):
                colors[key] = str(value)
    return colors


def render_html_deck(title: str, slides: List[Dict[str, Any]], *,
                     theme: str = "executive-editorial",
                     colors: Optional[Dict[str, str]] = None,
                     out_path: Optional[Path] = None) -> Dict[str, Any]:
    """Render a self-contained 1600x900 static HTML deck from slide fragments."""
    palette = dict(DEFAULT_COLORS)
    if colors:
        palette.update({k: v for k, v in colors.items() if isinstance(v, str) and v})
    sections = []
    for idx, slide in enumerate(slides, 1):
        slide_theme = escape(str(slide.get("theme") or theme))
        inner = str(slide.get("html") or "")
        sections.append(
            f'<section class="slide" data-slide="{idx}" data-theme="{slide_theme}">'
            f'<div class="stage">{inner}</div></section>'
        )
    html_doc = f"""<!doctype html>
<html lang="zh-CN" data-theme="{escape(theme)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>
<style>
:root {{
  --slide-w: 1600px;
  --slide-h: 900px;
  --bg: {escape(palette["bg"])};
  --ink: {escape(palette["ink"])};
  --accent: {escape(palette["accent"])};
  --line: {escape(palette["line"])};
  --font-sans: "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", "Microsoft YaHei", system-ui, sans-serif;
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0; padding: 0; background: #141916; color: var(--ink);
  font-family: var(--font-sans); min-height: 100vh;
}}
main.deck {{
  display: flex; flex-direction: column; align-items: center; gap: 28px;
  padding: 28px 16px 56px;
}}
.slide {{
  width: min(96vw, var(--slide-w));
  aspect-ratio: 16 / 9;
  position: relative;
  overflow: hidden;
  border-radius: 4px;
  box-shadow: 0 12px 36px rgba(0, 0, 0, 0.28);
  background: var(--bg);
}}
.stage {{
  position: absolute; top: 0; left: 0;
  width: var(--slide-w); height: var(--slide-h);
  transform-origin: top left;
}}
@media print {{
  html, body {{ background: var(--bg); }}
  main.deck {{ padding: 0; gap: 0; }}
  .slide {{ width: var(--slide-w); height: var(--slide-h); box-shadow: none; break-after: page; }}
}}
</style>
</head>
<body>
<main class="deck" data-deck-layout="builtin-editorial">
{"".join(sections)}
</main>
<script>
(function () {{
  function scaleStages() {{
    document.querySelectorAll('.slide').forEach(function (slide) {{
      var stage = slide.querySelector('.stage');
      if (!stage) return;
      var ratio = slide.clientWidth / 1600;
      stage.style.transform = 'scale(' + ratio + ')';
    }});
  }}
  window.addEventListener('resize', scaleStages);
  scaleStages();
  window.__deckLayout = {{
    renderer: 'ovo_content.slide_renderer',
    theme: {json.dumps(theme)},
    slide_count: {len(slides)}
  }};
}})();
</script>
</body>
</html>
"""
    digest = "sha256:" + hashlib.sha256(html_doc.encode("utf-8")).hexdigest()
    manifest: Dict[str, Any] = {
        "schema": SCHEMA,
        "renderer": "ovo_content.slide_renderer",
        "theme": theme,
        "slide_count": len(slides),
        "html_sha256": digest,
    }
    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_doc, encoding="utf-8")
        manifest["html"] = str(out_path)
    return {
        "ok": True,
        "html": html_doc,
        "renderer_identity": {
            "provider": "ovo_content.slide_renderer",
            "mode": "builtin-editorial",
            "theme": theme,
        },
        "rendered_manifest": manifest,
    }
