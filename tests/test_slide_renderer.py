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


class SlideHtmlSafetyTest(unittest.TestCase):
    def test_untrusted_fragment_drops_scripts_handlers_frames_and_external_urls(self):
        from ovo_content import html_safety

        clean, removed = html_safety.sanitize_html(
            '<h1 onclick="steal()">Title</h1><script>alert(1)</script>'
            '<iframe src="https://evil.example"></iframe>'
            '<a href="javascript:alert(1)">x</a>'
            '<img src="https://evil.example/a.png">'
            '<p style="background:url(https://evil.example/b.png)">ok</p>')
        self.assertIn("<h1>Title</h1>", clean)
        self.assertIn("ok", clean)
        self.assertNotIn("<script", clean)
        self.assertNotIn("onclick", clean)
        self.assertNotIn("<iframe", clean)
        self.assertNotIn("javascript:", clean)
        self.assertNotIn("https://evil.example", clean)
        self.assertTrue(removed)

    def test_void_and_self_closing_dropped_tags_do_not_swallow_following_content(self):
        from ovo_content import html_safety

        clean, removed = html_safety.sanitize_html(
            '<meta charset="utf-8"><link rel="stylesheet" href="x.css">'
            '<input type="text" value="x"><iframe src="https://evil.example" />'
            '<script><div /></script><p>Kept paragraph</p>')
        self.assertIn("<p>Kept paragraph</p>", clean)
        self.assertNotIn("</div>", clean)
        self.assertNotIn("<input", clean)
        self.assertNotIn("<iframe", clean)
        self.assertNotIn("<meta", clean)
        self.assertTrue(removed)

    def test_obfuscated_url_and_css_payloads_are_neutralized(self):
        from ovo_content import html_safety

        clean, removed = html_safety.sanitize_html(
            '<a href="java\tscript:alert(1)">t</a>'
            '<a href="DATA:text/plain;base64,SGk=">d</a>'
            '<a href="data:image/svg+xml;base64,PHN2Zz4=">s</a>'
            '<p style="width:expr\\65ssion(alert(1));background:url(data:text/html,x)">safe</p>')
        self.assertNotIn("javascript", clean.lower())
        self.assertNotIn("data:text/plain", clean.lower())
        self.assertNotIn("data:image/svg", clean.lower())
        self.assertNotIn("expression(", clean.lower())
        self.assertNotIn("data:text/html", clean.lower())
        self.assertIn("safe", clean)
        self.assertTrue(removed)

    def test_renderer_sanitizes_custom_slide_html_and_sets_csp(self):
        html = slide_renderer.render_html_deck(
            "safe", [{"title": "x", "html": '<h2>ok</h2><script>alert(1)</script>'}])
        self.assertIn("<h2>ok</h2>", html["html"])
        self.assertNotIn("<script>alert(1)</script>", html["html"])
        self.assertIn("Content-Security-Policy", html["html"])
        self.assertEqual("sanitized", html["rendered_manifest"]["html_safety"]["mode"])

    def test_trusted_mode_is_explicit(self):
        html = slide_renderer.render_html_deck(
            "trusted", [{"title": "x", "html": '<h2>ok</h2><script>keep()</script>'}],
            trusted_html=True)
        self.assertIn("<script>keep()</script>", html["html"])
        self.assertEqual("trusted", html["rendered_manifest"]["html_safety"]["mode"])

    def test_css_style_breakout_credential_url_and_strict_csp_hash(self):
        from ovo_content import html_safety

        clean_url_html, removed_cred = html_safety.sanitize_html(
            '<a href="https://user:pass@evil.example/a">x</a>',
            allow_external=True,
        )
        self.assertNotIn("user:pass", clean_url_html)
        self.assertIn("href:credential-url", removed_cred)

        res = slide_renderer.render_html_deck(
            "safe-css",
            [{"title": "x", "html": "<h2>ok</h2><script>alert(1)</script>"}],
            css="body{color:#fff}</style><script>alert(2)</script>@import url('https://evil.example/a.css');",
            source="folovo-deck",
            source_version="1.0.0",
        )
        doc = res["html"]
        self.assertNotIn("</style><script>alert(2)</script>", doc)
        self.assertNotIn("@import", doc)
        self.assertNotIn("script-src 'unsafe-inline'", doc)
        self.assertIn("script-src 'sha256-", doc)
        safety = res["rendered_manifest"]["html_safety"]
        self.assertEqual("folovo-deck", safety["source"])
        self.assertEqual("1.0.0", safety["source_version"])
        self.assertTrue(safety["input_sha256"].startswith("sha256:"))
        self.assertTrue(safety["csp_script_hash"].startswith("'sha256-"))
        self.assertTrue(safety["sanitized_removed"])
        self.assertTrue(safety["css_removed"])


if __name__ == "__main__":
    unittest.main()
