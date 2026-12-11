"""Unit tests for the unified built-in measured HTML slide deck renderer."""
from __future__ import annotations

import html as html_lib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_content import slide_renderer  # noqa: E402


class SlideRendererTest(unittest.TestCase):
    def test_renders_unified_measured_html_without_mytaste(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "deck.html"
            res = slide_renderer.render_html_deck(
                "季度复盘",
                [
                    {"theme": "executive-editorial", "role": "cover", "title": "封面", "html": "<h1>第 1 页</h1>"},
                    {"theme": "executive-editorial", "role": "argument", "title": "结论", "html": "<p>第 2 页</p>"},
                ],
                out_path=out,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(out.is_file())
            html = out.read_text(encoding="utf-8")
            self.assertIn('data-deck-mode="builtin-editorial"', html)
            self.assertNotIn('data-deck-layout="builtin-editorial"', html)
            self.assertIn('data-index="1"', html)
            self.assertIn('data-index="2"', html)
            self.assertIn('data-page-label="01"', html)
            self.assertIn('data-role="cover"', html)
            self.assertIn("ArrowRight", html)
            self.assertIn("PageDown", html)
            self.assertIn("window.__deckLayout=layout", html)
            match = re.search(r'data-deck-layout="([^"]*)"', html)
            self.assertIsNotNone(match)
            parsed = json.loads(html_lib.unescape(match.group(1)))
            self.assertIsInstance(parsed, list)
            self.assertEqual("ovo_content.slide_renderer", res["renderer_identity"]["provider"])
            self.assertEqual("builtin-editorial", res["renderer_identity"]["mode"])
            self.assertEqual(slide_renderer.SCHEMA, res["rendered_manifest"]["schema"])
            self.assertEqual(2, res["rendered_manifest"]["slide_count"])
            self.assertEqual(str(out), res["rendered_manifest"]["html"])
            self.assertTrue(res["rendered_manifest"]["html_sha256"].startswith("sha256:"))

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
