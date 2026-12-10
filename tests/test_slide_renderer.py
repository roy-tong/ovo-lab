"""Unit tests for built-in zero-dependency HTML slide deck renderer (T1-2)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_content import slide_renderer  # noqa: E402


class SlideRendererTest(unittest.TestCase):
    def test_renders_self_contained_html_without_myvoice(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "deck.html"
            res = slide_renderer.render_html_deck(
                "季度复盘",
                [{"theme": "executive-editorial", "html": "<div>第 1 页</div>"}],
                out_path=out,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(out.is_file())
            html = out.read_text(encoding="utf-8")
            self.assertIn("data-deck-layout=\"builtin-editorial\"", html)
            self.assertIn("window.__deckLayout", html)
            self.assertEqual(slide_renderer.SCHEMA, res["rendered_manifest"]["schema"])
            self.assertEqual(1, res["rendered_manifest"]["slide_count"])

    def test_theme_tokens_overlay_from_declarative_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "design").mkdir()
            (home / "design" / "tokens.json").write_text(
                json.dumps({
                    "color": {
                        "themes": {
                            "executive-editorial": {
                                "bg": {"$value": "#112233"},
                                "accent": {"$value": "#445566"},
                            }
                        }
                    }
                }),
                encoding="utf-8",
            )
            colors = slide_renderer.load_theme_colors("executive-editorial", home)
            self.assertEqual("#112233", colors["bg"])
            self.assertEqual("#445566", colors["accent"])


if __name__ == "__main__":
    unittest.main()
