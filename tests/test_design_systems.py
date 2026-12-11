"""Tests for the 12 curated cross-domain design systems and WCAG legibility."""
from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from ovo_content import design_systems, slide_renderer


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = _rel_luminance(fg), _rel_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


class DesignSystemsTests(unittest.TestCase):
    def test_twelve_themes_have_valid_palettes_and_wcag_aa_contrast(self):
        themes = design_systems.list_themes()
        self.assertEqual(12, len(themes))
        for item in themes:
            spec = design_systems.get_theme(item["id"])
            colors = spec["colors"]
            for key in ("bg", "surface", "surface_2", "ink", "muted", "accent", "accent_2", "line", "line_strong"):
                self.assertRegex(colors[key], r"^#[0-9a-fA-F]{6}$", f"{item['id']}.{key}")
            self.assertEqual(6, len(spec["chart_series"]))
            # Body ink must meet WCAG AA (>= 4.5:1) on both bg and surface.
            self.assertGreaterEqual(
                _contrast_ratio(colors["ink"], colors["bg"]), 7.0,
                f"{item['id']} ink/bg contrast too low",
            )
            self.assertGreaterEqual(
                _contrast_ratio(colors["ink"], colors["surface"]), 7.0,
                f"{item['id']} ink/surface contrast too low",
            )
            self.assertGreaterEqual(
                _contrast_ratio(colors["muted"], colors["bg"]), 4.5,
                f"{item['id']} muted/bg contrast below WCAG AA",
            )

    def test_slide_shells_and_showcase_include_motifs_and_layout_grammar(self):
        html = slide_renderer.render_measured_deck(
            "视觉升级演示", "", [{"title": "封面", "html": "<h1 class='ov-h1'>封面</h1>"}],
            {"width": 1600, "height": 900}, theme="mocha-lacquer",
        )
        self.assertIn('data-theme="mocha-lacquer"', html)
        self.assertIn('data-motif="editorial-frame"', html)
        self.assertIn(".ov-bento", html)
        self.assertIn("#6E182A", html)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "gallery.html"
            doc = design_systems.render_showcase_html(out)
            self.assertTrue(out.is_file())
            self.assertIn("cloud-teal", doc)
            self.assertIn("obsidian-signal", doc)
            self.assertIn("klein-editorial", doc)


if __name__ == "__main__":
    unittest.main()
