"""Tests for deck hygiene rules, PPTX/HTML inspector, and track-aware HTML shell.

Grounded directly in real failure modes observed in executive PPTX revisions
and external Pre-NDA GTM HTML decks.
"""
from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from ovo_content import deck, deck_hygiene, deck_inspect, slide_renderer


def _make_minimal_pptx(path: Path, slides: list[dict]) -> None:
    """Create a minimal valid PPTX archive using only the standard library."""
    with zipfile.ZipFile(str(path), "w") as zf:
        pres_ids = []
        rel_items = []
        for idx, slide in enumerate(slides, start=1):
            rid = f"rId{idx}"
            pres_ids.append(f'<p:sldId id="{255 + idx}" r:id="{rid}"/>')
            rel_items.append(
                f'<Relationship Id="{rid}" '
                f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
                f'Target="slides/slide{idx}.xml"/>'
            )
            title = slide.get("title", "")
            body = slide.get("body", "")
            body_pt = int(slide.get("body_pt", 14) * 100)
            title_pt = int(slide.get("title_pt", 24) * 100)
            pic_xml = "<p:pic/>" if slide.get("has_pic") else ""
            xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
       xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
  <p:cSld><p:spTree>
    <p:sp>
      <p:nvSpPr><p:cNvPr id="2" name="Title"/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
      <p:txBody><a:p><a:r><a:rPr sz="{title_pt}"/><a:t>{title}</a:t></a:r></a:p></p:txBody>
    </p:sp>
    <p:sp>
      <p:nvSpPr><p:cNvPr id="3" name="Body"/><p:nvPr/></p:nvSpPr>
      <p:txBody><a:p><a:r><a:rPr sz="{body_pt}"/><a:t>{body}</a:t></a:r></a:p></p:txBody>
    </p:sp>
    {pic_xml}
  </p:spTree></p:cSld>
</p:sld>"""
            zf.writestr(f"ppt/slides/slide{idx}.xml", xml.encode("utf-8"))
        pres_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
                xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <p:sldIdLst>{"".join(pres_ids)}</p:sldIdLst>
  <p:sldSz cx="12192000" cy="6858000"/>
</p:presentation>"""
        rels_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  {"".join(rel_items)}
</Relationships>"""
        zf.writestr("ppt/presentation.xml", pres_xml.encode("utf-8"))
        zf.writestr("ppt/_rels/presentation.xml.rels", rels_xml.encode("utf-8"))


class DeckHygieneTests(unittest.TestCase):
    def test_schema_alias_prevents_silent_false_pass(self):
        doc = {
            "schema": deck.SCHEMA,
            "tier": "creative",
            "type_floor": {"body": 18, "title": 34},
            "canvas": {"width": 1600, "height": 900},
            "pages": [
                {"index": 1, "role": "cover", "title": "封面", "body_size": 12, "visible_chars": 80},
            ],
        }
        result = deck.review(doc)
        self.assertEqual("INDETERMINATE", result["verdict"])
        invalid = "\n".join(result.get("invalid") or [])
        self.assertIn("'mode'", invalid)
        self.assertIn("'type_scale'", invalid)
        self.assertIn("'body_font_px'", invalid)
        self.assertIn("'text_chars'", invalid)

    def test_redline_strips_base64_but_scans_comments_and_short_tokens(self):
        html = (
            '<!-- P01 L1 --><div><img src="data:image/png;base64,AAAABOMXIMEAL1BBB=="/>'
            '<p>公开产品介绍，BOM 不应出现。</p></div>'
        )
        hits = deck_hygiene.redline_audit(html, ["ximea", "bom", "l1", "l2"])
        keywords = {h["keyword"] for h in hits}
        self.assertIn("bom", keywords)
        self.assertIn("l1", keywords)
        self.assertNotIn("ximea", keywords)
        self.assertNotIn("l2", keywords)

    def test_internal_traces_and_risk_pileup_and_caliber_overload(self):
        doc = {
            "schema": deck.SCHEMA,
            "canvas": {"width": 1600, "height": 900},
            "pages": [
                {"index": 1, "role": "cover", "title": "产品立项总览", "claim": "三项决议", "text_chars": 80, "notes": "n"},
                {
                    "index": 2, "role": "argument", "title": "预算与单台盈利测算",
                    "claim": "全口径预算可控", "text_chars": 180, "notes": "n",
                    "text": "来源 MTG-02 访谈，本页替代原稿；现金 ¥400 万与直接现金并行，全口径 ¥848 万，单台 CM2 9.5 万。",
                },
                {"index": 3, "role": "argument", "title": "四线独立止损门", "claim": "每条线设止损", "text_chars": 150, "notes": "n"},
                {"index": 4, "role": "decision", "title": "关键风险披露与签批", "claim": "需要老板支持", "text_chars": 150, "notes": "n"},
            ],
        }
        result = deck.review(doc)
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("internal_trace_leak", codes)
        self.assertIn("risk_page_overuse", codes)
        self.assertIn("caliber_overload", codes)
        self.assertEqual("FAIL", result["verdict"])

    def test_non_adjacent_repetition_and_visual_drought(self):
        repeated = "首年先做轻量工位与直采主机落地，同步启动核心客户进棚试拍，三个月内交付首批样机并跑通标准工作流验证商业闭环与交付周期。"
        doc = {
            "schema": deck.SCHEMA,
            "canvas": {"width": 1600, "height": 900},
            "pages": [
                {"index": 1, "role": "cover", "title": "封面", "claim": "总览", "text_chars": 60, "has_visual": True, "notes": "n"},
                {"index": 2, "role": "argument", "title": "首批硬件交付与试拍节奏", "claim": "先做轻量工位与直采主机", "text": repeated, "text_chars": 180, "has_visual": False, "notes": "n"},
                {"index": 3, "role": "argument", "title": "目标客户分层与采购周期", "claim": "三大行业采购节奏不同", "text": "不同行业客户预算审批周期差异明显。", "text_chars": 180, "has_visual": False, "notes": "n"},
                {"index": 4, "role": "argument", "title": "首月执行计划与首批交付", "claim": "三个月内交付首批样机", "text": repeated, "text_chars": 180, "has_visual": False, "notes": "n"},
                {"index": 5, "role": "decision", "title": "下一步试点安排", "claim": "两周启动试点", "text": "先签保密协议再安排进棚测试。", "text_chars": 120, "has_visual": True, "notes": "n"},
            ],
        }
        result = deck.review(doc)
        codes = {item["code"] for item in result["findings"]}
        self.assertIn("cross_page_repetition", codes)
        self.assertIn("visual_drought", codes)


class PptxInspectAndShellTests(unittest.TestCase):
    def test_inspect_and_diff_pptx_without_external_deps(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_pptx = Path(tmp) / "v1.pptx"
            new_pptx = Path(tmp) / "v2.pptx"
            _make_minimal_pptx(old_pptx, [
                {"title": "产品技术汇报", "body": "总览介绍", "body_pt": 14, "has_pic": True},
                {"title": "硬件架构与实测", "body": "0.66ms 曝光，含 XIMEA 料号", "body_pt": 12, "has_pic": True},
            ])
            _make_minimal_pptx(new_pptx, [
                {"title": "产品技术汇报", "body": "总览介绍", "body_pt": 14, "has_pic": True},
                {"title": "章节一 硬件现状", "body": "", "body_pt": 22},
                {"title": "硬件架构与实测", "body": "0.66ms 曝光，标准工业光学模组", "body_pt": 12, "has_pic": True},
            ])
            info = deck_inspect.inspect_pptx(str(old_pptx), redline=["ximea"])
            self.assertEqual("pptx", info["kind"])
            self.assertEqual(2, info["slide_count"])
            codes = {f["code"] for f in info["review"]["findings"]}
            self.assertIn("redline_leak", codes)

            diff = deck_inspect.diff_decks(str(old_pptx), str(new_pptx))
            self.assertEqual(2, diff["pages"]["counts"]["pages_before"])
            self.assertEqual(3, diff["pages"]["counts"]["pages_after"])
            self.assertTrue(any(m["title"] == "硬件架构与实测" for m in diff["pages"]["moved"]))

    def test_measured_shell_supports_tracks_hud_and_query_slide(self):
        html = slide_renderer.render_measured_deck(
            "模块化商务 Deck",
            "",
            [
                {"title": "封面", "track": "common", "html": "<h1>封面</h1>"},
                {"title": "影视赛道", "track": "film", "html": "<h1>影视</h1>"},
                {"title": "大模型赛道", "track": "llm", "html": "<h1>模型</h1>"},
            ],
            {"width": 1600, "height": 900},
        )
        self.assertIn('data-track="film"', html)
        self.assertIn('data-track-btn="llm"', html)
        self.assertIn("deck-track-bar", html)
        self.assertIn('data-hud="0"', html)
        self.assertIn("params.get('slide')", html)
        self.assertIn("has_visual:hasVisual", html)


if __name__ == "__main__":
    unittest.main()
