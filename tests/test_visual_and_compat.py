"""Tests for text-anchored visual planning and tri-format frontend compatibility."""
from __future__ import annotations

import unittest

from ovo_content import frontend_compat, visual_planner


class VisualPlannerTests(unittest.TestCase):
    def test_plans_format_specific_visual_slots_and_matches_local_assets(self):
        md = (
            "# 硬件产品化与成本结构\n\n"
            "## 双目硬件实拍与同步架构\n\n"
            "样机实拍 60fps 零丢帧，硬件同步抖动低于 0.06ms，光学基准桥锁紧稳固。\n\n"
            "## 首年预算与销量占比测算\n\n"
            "12 个月总预算 848.8 万元，首批先批 111 万元，游戏与影视占比分别为 60% 与 40%。\n"
        )
        plan = visual_planner.plan_visuals_for_document(
            md, target_format="wechat", title="硬件产品化与成本结构",
            visual_assets=["双目硬件实拍_frame01.png"],
        )
        self.assertEqual("wechat", plan["format"])
        self.assertEqual("2.35:1 (900×383px)", plan["format_spec"]["cover_ratio"])
        self.assertGreaterEqual(len(plan["slots"]), 3)
        by_heading = {s["anchor_heading"]: s for s in plan["slots"]}
        self.assertEqual("local_candidate", by_heading["双目硬件实拍与同步架构"]["status"])
        self.assertEqual("data_chart", by_heading["首年预算与销量占比测算"]["recommended_kind"])
        self.assertEqual("needs_sourcing", by_heading["首年预算与销量占比测算"]["status"])
        self.assertIn("数据图表", by_heading["首年预算与销量占比测算"]["sourcing_brief"])

    def test_flags_visual_pairing_gap_on_long_text_only_article(self):
        long_md = "# 长文\n\n## 第一节\n\n" + ("这是没有配图的纯文字分析段落，用来验证图文并茂检测是否生效。" * 35)
        plan = visual_planner.plan_visuals_for_document(long_md, target_format="wechat")
        self.assertTrue(plan["summary"]["visual_pairing_gap"])

        with_img = long_md + "\n\n![系统架构示意图](https://example.com/arch.png)\n"
        plan2 = visual_planner.plan_visuals_for_document(with_img, target_format="wechat")
        self.assertFalse(plan2["summary"]["visual_pairing_gap"])


class FrontendCompatTests(unittest.TestCase):
    def test_wechat_compat_catches_real_editor_pitfalls(self):
        broken_wechat = (
            '<style>.x{color:red}</style><h1>重复标题</h1>'
            '<div style="display:grid;color:var(--accent)">'
            '<a href="https://example.com/doc">外部链接</a>'
            '<table><tr><td>A</td></tr></table><img src="https://example.com/a.png"></div>'
        )
        res = frontend_compat.audit_wechat_html(broken_wechat)
        codes = {f["code"] for f in res["findings"]}
        self.assertEqual("FAIL", res["verdict"])
        self.assertIn("wechat_style_tag_stripped", codes)
        self.assertIn("wechat_css_var_unsupported", codes)
        self.assertIn("wechat_grid_unsupported", codes)
        self.assertIn("wechat_external_anchor", codes)
        self.assertIn("wechat_table_unwrapped", codes)
        self.assertIn("wechat_img_unconstrained", codes)

    def test_wechat_compat_warns_on_lists_quotes_smil_and_width_exemptions(self):
        fragment = (
            "<ul><li>一</li></ul><blockquote>引用</blockquote>"
            "<table><tr><td>A</td></tr></table><pre><code>x</code></pre>"
            '<svg viewBox="0 0 10 10"><animate attributeName="opacity" values="1;0" dur="1s"/></svg>'
        )
        res = frontend_compat.audit_wechat_html(fragment)
        codes = {f["code"] for f in res["findings"]}
        for code in (
            "wechat_list_marker_missing",
            "wechat_blockquote_double_bar",
            "wechat_table_ignore_width_missing",
            "wechat_code_ignore_width_missing",
            "wechat_smil_paused",
        ):
            self.assertIn(code, codes)
        self.assertEqual("PASS_WITH_GAP", res["verdict"])

    def test_wechat_compat_passes_renderer_output(self):
        good = (
            '<section><ul style="list-style-type:disc;padding-left:25px">'
            '<li style="display:list-item">一</li></ul>'
            '<section data-ignore-width="" style="overflow-x:auto">'
            '<table data-ignore-width=""><tr><td>1</td></tr></table></section>'
            '<pre data-ignore-width=""><code style="text-align:left">x</code></pre></section>'
        )
        self.assertEqual("PASS", frontend_compat.audit_wechat_html(good)["verdict"])

    def test_html_and_deck_compat_checks(self):
        good_article = (
            '<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<style>@media print{body{color:#111}}</style></head>'
            '<body><div class="ov-table-wrap"><table><tr><td>1</td></tr></table></div></body></html>'
        )
        self.assertEqual("PASS", frontend_compat.audit_article_html(good_article)["verdict"])

        bad_deck = "<div>no doctype or print css</div>"
        res = frontend_compat.audit_deck_html(bad_deck)
        codes = {f["code"] for f in res["findings"]}
        self.assertEqual("FAIL", res["verdict"])
        self.assertIn("deck_missing_print_css", codes)
        self.assertIn("deck_missing_slide_nodes", codes)


if __name__ == "__main__":
    unittest.main()
