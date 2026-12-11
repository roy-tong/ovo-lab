"""Unit tests for the unified ``ovo.deck-plan/1`` contract and review projector."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_content import deck, deck_hygiene, deck_plan, slide_renderer  # noqa: E402


def _boxes_overlap(a: deck_plan.PageBox, b: deck_plan.PageBox) -> bool:
    w = min(a.x + a.width, b.x + b.width) - max(a.x, b.x)
    h = min(a.y + a.height, b.y + b.height) - max(a.y, b.y)
    return w > 0 and h > 0


class DeckPlanContractTest(unittest.TestCase):
    def test_dataclass_roundtrip_and_strict_roles(self):
        with self.assertRaises(ValueError):
            deck_plan.PageBox("bad", "x", "heading", 0, 0, 100, 40, 20, 28, "ink")
        with self.assertRaises(ValueError):
            deck_plan.DeckPage(1, "01", "invalid-role", "标题")
        with self.assertRaises(ValueError):
            deck_plan.DeckPage(1, "01", "cover", "标题", kind="unknown")

        box = deck_plan.PageBox("title", "核心判断", "title", 100, 100, 1400, 72, 48, 60, "ink", bold=True)
        page = deck_plan.DeckPage(
            index=1,
            label="01",
            role="cover",
            title="核心判断",
            claim="一个具体判断",
            notes="讲这一页",
            covers=["E01"],
            kind="boxes",
            boxes=[box, deck_plan.PageBox("folio", "01 / 01", "footer", 1310, 820, 190, 32, 20, 28, "accent")],
        )
        plan = deck_plan.DeckPlan(
            deck_id="demo-1",
            title="核心判断",
            subtitle="副标题",
            mode="brief",
            tier="professional",
            theme="executive-editorial",
            pages=[page],
            spine=[{"section": "开场", "takeaway": "判断", "pages": [1]}],
            anchors=[{"id": "E01", "text": "要点一", "must_cover": True}],
        )
        restored = deck_plan.DeckPlan.from_dict(plan.to_dict())
        self.assertEqual(deck_plan.SCHEMA, restored.schema)
        self.assertEqual(plan.to_dict(), restored.to_dict())

    def test_compile_all_five_components_valid_and_non_overlapping(self):
        samples = [
            ("brand.hero-statement", {
                "eyebrow": "FOLOVO / DECK",
                "statement": "实证驱动的内容生产把错误前置到发布前",
                "lede": "基于五条一手证据与独立复核。",
                "proof_points": [
                    {"value": "5", "label": "条证据"},
                    {"value": "3", "label": "个来源"},
                    {"value": "1200", "label": "字成稿"},
                ],
                "meta": ["公众号", "2026-12-11", "复核通过"],
                "source": "来源：Folovo 材料账本",
            }),
            ("workflow.animated-flow", {
                "eyebrow": "论证路径",
                "title": "按五步展开，每步都有来源",
                "lede": "没有材料的段落退回补料。",
                "steps": [
                    {"no": f"{i:02d}", "title": f"步骤 {i}", "desc": f"说明 {i}", "output": f"E0{i}"}
                    for i in range(1, 6)
                ],
                "output_label": "本节证据",
                "note_left": "大纲 O1 · 5 节",
                "note_right": "复核通过",
                "source": "来源：已确认大纲",
            }),
            ("product.business-bento", {
                "eyebrow": "交付方式",
                "title": "一份成稿支持四种输出",
                "lede": "同一事实底座按用途拆分。",
                "items": [
                    {"label": "成稿", "value": "1200 字", "desc": "已批准平台成稿。"},
                    {"label": "平台变体", "value": "2 个", "desc": "独立复核。"},
                    {"label": "证据附录", "value": "5 条", "desc": "保留来源与引语。"},
                    {"label": "演示稿", "value": "5 页", "desc": "HTML 与可编辑 PPTX。"},
                ],
                "source": "来源：导出清单",
            }),
            ("roadmap.milestone-story", {
                "eyebrow": "阅读顺序",
                "title": "按五个章节展开论证",
                "lede": "每节对应独立证据编号。",
                "milestones": [
                    {"phase": f"{i:02d}", "name": f"第 {i} 节", "desc": f"聚焦判断 {i}", "evidence": f"E0{i}"}
                    for i in range(1, 6)
                ],
                "focus": "证据边界统一收束在最后一页。",
                "source": "来源：大纲 O1",
            }),
            ("evidence.fact-grid", {
                "eyebrow": "关键事实",
                "title": "核心数据均来自一手来源",
                "lede": "已核对原始口径与发布时间。",
                "facts": [
                    {"id": f"E0{i}", "claim": f"已核验事实第 {i} 条，包含具体指标与边界说明。", "source": f"来源 {i}"}
                    for i in range(1, 5)
                ],
                "gap": "缺少真实迁移案例",
                "source": "来源：材料账本",
            }),
        ]
        colors = slide_renderer.load_theme_colors("executive-editorial")
        pages = []
        for idx, (comp, data) in enumerate(samples, 1):
            boxes = deck_plan.compile_component_boxes(comp, data, index=idx, total=len(samples))
            self.assertTrue(boxes)
            self.assertTrue(any(b.role == "footer" and b.key == "folio" for b in boxes))
            for b in boxes:
                self.assertIn(b.role, deck.BLOCK_ROLES)
                self.assertGreaterEqual(b.x, 0)
                self.assertGreaterEqual(b.y, 0)
                self.assertLessEqual(b.x + b.width, 1600)
                self.assertLessEqual(b.y + b.height, 900)
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    self.assertFalse(
                        _boxes_overlap(boxes[i], boxes[j]),
                        f"{comp}: {boxes[i].key} overlaps {boxes[j].key}",
                    )
            html_frag = deck_plan.render_page_boxes_html(boxes, colors)
            self.assertIn('data-block-id="folio"', html_frag)
            pages.append(deck_plan.DeckPage(
                index=idx,
                label=f"{idx:02d}",
                role="cover" if idx == 1 else ("evidence" if comp == "evidence.fact-grid" else "argument"),
                title=data.get("title") or data.get("statement") or comp,
                claim=data.get("lede") or "",
                notes="讲这一页",
                kind="component",
                component=comp,
                data=data,
                boxes=boxes,
            ))

        plan = deck_plan.DeckPlan(deck_id="comp-5", title="五组件验证", mode="brief", pages=pages)
        review_doc = deck_plan.to_review_document(plan)
        self.assertEqual([], deck.validate_document(review_doc))
        self.assertEqual([], deck_hygiene.check_schema_aliases(review_doc))
        result = deck.review(review_doc)
        self.assertNotEqual("INDETERMINATE", result["verdict"])
        error_codes = [f["code"] for f in result["findings"] if f["severity"] == "error"]
        self.assertNotIn("text_collision", error_codes)
        self.assertNotIn("chrome_overlap", error_codes)
        self.assertNotIn("block_outside_canvas", error_codes)
        self.assertNotIn("number_unexplained", error_codes)

    def test_to_review_document_applies_measurements_for_creative_pages(self):
        page = deck_plan.DeckPage(
            index=1,
            label="",
            role="argument",
            title="核心结论：定价与延迟",
            claim="价格与实测延迟构成核心差异",
            notes="讲这一页",
            theme="",
            kind="custom_html",
            component="Custom",
            html="<section><h1>定价与延迟</h1><p>正式版本延迟低于 2 秒，定价 99 美元/月，并发任务支持 3 个，实测结论明确。</p></section>",
            measurements={
                "label": "07",
                "theme": "light",
                "top": 0.1,
                "bottom": 0.85,
                "left": 0.06,
                "right": 0.94,
                "body_font_px": 20,
                "overflow": False,
                "footer_top": 0.91,
                "blocks": [
                    {"role": "text", "text": "正式版本延迟低于 2 秒", "font": 20,
                     "rect": {"x": 0.06, "y": 0.25, "w": 0.8, "h": 0.12}},
                ],
            },
        )
        plan = deck_plan.DeckPlan(
            deck_id="creative-1",
            title="创意测试",
            mode="creative",
            type_scale={"body": 18, "title": 36},
            pages=[page],
        )
        review_doc = deck_plan.to_review_document(plan)
        self.assertEqual([], deck.validate_document(review_doc))
        self.assertEqual([], deck_hygiene.check_schema_aliases(review_doc))
        p0 = review_doc["pages"][0]
        self.assertEqual("07", p0["label"])
        self.assertEqual("light", p0["theme"])
        self.assertEqual(20, p0["body_font_px"])
        self.assertEqual({"x": 0.06, "y": 0.1, "w": 0.88, "h": 0.75}, p0["geometry"])
        self.assertEqual(0.91, p0["footer_top"])
        result = deck.review(review_doc)
        self.assertIn(result["verdict"], ("PASS", "PASS_WITH_GAP"))


if __name__ == "__main__":
    unittest.main()
