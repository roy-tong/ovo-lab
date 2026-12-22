"""Unit tests for declarative interactive presentation widgets & studio integration."""
from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from ovo_acceptance import media_binding as mb
from ovo_content import deck_studio, interactive_widgets, slide_renderer


class InteractiveWidgetsTest(unittest.TestCase):
    def test_formula_evaluator_deterministic_and_rejects_unsafe_tokens(self):
        env = {"spend": 10000.0, "cpm": 25.0, "ctr": 0.02, "cvr": 0.05, "margin": 0.65, "aov": 120.0}
        # impressions = spend / cpm * 1000 = 400,000; clicks = 8,000; orders = 400; rev = 48,000; gp = 31,200; poas = 3.12
        orders = interactive_widgets.evaluate_formula("round((spend / cpm) * 1000 * ctr * cvr)", env)
        self.assertEqual(400.0, orders)
        env["orders"] = orders
        poas = interactive_widgets.evaluate_formula("(orders * aov * margin) / spend", env)
        self.assertAlmostEqual(3.12, poas, places=4)
        self.assertEqual(5.0, interactive_widgets.evaluate_formula("max(2, min(5, abs(-8)))", {}))
        # Division by zero fails soft to 0
        self.assertEqual(0.0, interactive_widgets.evaluate_formula("10 / 0", {}))

        # Unsafe syntax or unknown functions / variables fail closed
        with self.assertRaises(ValueError):
            interactive_widgets.evaluate_formula("__import__('os')", {})
        with self.assertRaises(ValueError):
            interactive_widgets.evaluate_formula("alert(1)", {})
        with self.assertRaises(ValueError):
            interactive_widgets.evaluate_formula("unknown_var + 1", {"spend": 1.0})

    def test_render_studio_deck_with_all_three_interactive_widgets_and_media_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img_a = root / "before.png"
            img_b = root / "after.png"
            # Minimal 1x1 PNG header bytes for inline data URI + real SHA-256 binding test
            png_bytes = (
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
                b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00\x00\x02\x00\x01"
                b"\xe2!\xbc3\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            img_a.write_bytes(png_bytes)
            img_b.write_bytes(png_bytes + b"")
            sha_a, _ = mb.compute_file_sha256(img_a)
            sha_b, _ = mb.compute_file_sha256(img_b)

            binding_doc = mb.build_media_binding(
                binding_id="mb-interactive-01",
                project_id="proj-interactive",
                storyboard_handoff_id="sb-demo-01",
                assets=[
                    {"asset_id": "A-before", "ref": "before.png", "kind": "image", "shot_id": "S01", "sha256": sha_a},
                    {"asset_id": "A-after", "ref": "after.png", "kind": "image", "shot_id": "S02", "sha256": sha_b},
                ],
                bindings=[
                    {"asset_id": "A-before", "target_kind": "slide", "target_id": "02", "claim_ids": ["C01"]},
                    {"asset_id": "A-after", "target_kind": "slide", "target_id": "02", "claim_ids": ["C01"]},
                ],
            )

            spec = {
                "title": "交互式研究表达演示",
                "brand": "FOLOVO",
                "industry": "AI & Spatial Media",
                "media_binding": binding_doc,
                "slides": [
                    {
                        "label": "01",
                        "title": "同一份验证知识，按受众生成可操作演示",
                        "lead": "观众可以直接拖动对照、调整参数与切换机位，所有资产离线内嵌。",
                        "notes": "开场强调：先证明事实，再让观众现场操作对象。",
                        "kpis": [
                            {"value": "0", "label": "外部网络依赖", "sub": "CSP connect-src none"},
                            {"value": "3", "label": "声明式交互组件", "sub": "对照 / 沙盘 / 序列帧"},
                        ],
                    },
                    {
                        "label": "02",
                        "title": "前后对照：平台虚高归因 vs 实测净毛利",
                        "lead": "拖动中轴对比优化前后的追踪与投放结构。",
                        "notes": "演示拖动滑块与键盘左右键控制。",
                        "interactive": {
                            "kind": "before_after_slider",
                            "initial_split": 45,
                            "before": {"label": "优化前", "src": "before.png", "metric": "POAS 0.8x"},
                            "after": {"label": "核验后", "src": "after.png", "metric": "POAS 2.4x"},
                            "caption": "离线内嵌对照图",
                        },
                        "cards": [
                            {"kicker": "01", "title": "止血归因水分", "desc": "拦截重复回传与断链事件。"},
                            {"kicker": "02", "title": "锁定真实净毛利", "desc": "以独立站实收订单与 COGS 对账。"},
                        ],
                    },
                    {
                        "label": "03",
                        "title": "参数交互沙盘：独立站 POAS 与 NC-CAC 实时测算",
                        "lead": "调整月投放预算、毛利率与获客成本，现场观察净毛利变化。",
                        "notes": "可点击预设场景快速切换。",
                        "interactive": {
                            "kind": "param_simulator",
                            "title": "Adovo 投放效率沙盘",
                            "subtitle": "所有公式编译期校验，零 eval 离线计算",
                            "controls": [
                                {"id": "spend", "label": "月广告支出", "min": 10000, "max": 200000, "step": 5000, "value": 50000, "prefix": "$"},
                                {"id": "cac", "label": "新客 CAC", "min": 20, "max": 120, "step": 5, "value": 50, "prefix": "$"},
                                {"id": "aov", "label": "首单客单价", "min": 60, "max": 300, "step": 10, "value": 150, "prefix": "$"},
                                {"id": "gm", "label": "产品毛利率", "min": 0.3, "max": 0.85, "step": 0.05, "value": 0.65, "decimals": 2},
                            ],
                            "outputs": [
                                {"id": "orders", "label": "预计新客订单", "expr": "round(spend / cac)", "decimals": 0, "bar_max": 4000},
                                {"id": "gross_profit", "label": "首单毛利总额", "expr": "orders * aov * gm", "prefix": "$", "decimals": 0, "bar_max": 200000},
                                {"id": "poas", "label": "首单 POAS", "expr": "gross_profit / spend", "unit": "x", "decimals": 2, "highlight": True, "bar_max": 4},
                                {"id": "net_contrib", "label": "扣除广告净贡献", "expr": "gross_profit - spend", "prefix": "$", "decimals": 0, "highlight": True},
                            ],
                            "presets": [
                                {"label": "止血基线", "values": {"spend": 50000, "cac": 50, "aov": 150, "gm": 0.65}},
                                {"label": "高客单放量", "values": {"spend": 120000, "cac": 45, "aov": 210, "gm": 0.70}},
                            ],
                        },
                        "cards": [
                            {"kicker": "公式透明", "title": "净贡献 = 订单 × 客单价 × 毛利率 - 广告费", "desc": "听众可直接验证口径。"},
                        ],
                    },
                    {
                        "label": "04",
                        "title": "机位与序列观察器：多角度验证空间遮挡",
                        "lead": "左右拖动画面或切换预设机位，检查不同角度的构图一致性。",
                        "notes": "支持鼠标拖动、滑块与播放循环。",
                        "interactive": {
                            "kind": "frame_scrubber",
                            "mode": "sequence",
                            "frames": [
                                {"label": "0° 正面机位", "angle_deg": 0, "src": "before.png", "metric": "MAE 2.78", "caption": "正面透视对齐"},
                                {"label": "180° 背面机位", "angle_deg": 180, "src": "after.png", "metric": "0 px 误差", "caption": "橙色柱体左右边缘精确一致"},
                            ],
                            "presets": [
                                {"label": "0° 机位", "index": 0},
                                {"label": "180° 机位", "index": 1},
                            ],
                        },
                        "cards": [
                            {"kicker": "几何核验", "title": "0 px 边缘偏差", "desc": "UEP 重投影与参考相机像素级重合。"},
                        ],
                    },
                ],
            }

            out_html = root / "interactive-demo.html"
            res = deck_studio.render_studio_deck(spec, out_path=out_html, base_dir=root)
            self.assertTrue(out_html.is_file())
            self.assertTrue(res["interactive"]["enabled"])
            self.assertEqual(3, res["interactive"]["widget_count"])
            self.assertTrue(res["media_binding"]["ok"], res["media_binding"])
            self.assertEqual("PASS", res["media_binding"]["verdict"])

            html = res["html"]
            # Zero external network URLs in rendered HTML & strict CSP connect-src 'none'
            self.assertIn("connect-src 'none'", html)
            self.assertIn("data:image/png;base64,", html)
            self.assertIn('data-ovo-widget="before_after_slider"', html)
            self.assertIn('data-ovo-widget="param_simulator"', html)
            self.assertIn('data-ovo-widget="frame_scrubber"', html)
            self.assertIn("data-deck-notes-btn", html)
            self.assertIn("data-deck-fs-btn", html)
            # SSR pre-computed simulator values present in static HTML
            self.assertIn("1.95x", html)
            self.assertIn("$97,500", html)

    def test_studio_catalog_exposes_interactive_widgets(self):
        cat = deck_studio.studio_catalog()
        self.assertEqual(
            ["before_after_slider", "scenario_morph", "param_simulator", "frame_scrubber"],
            cat["interactive_widgets"],
        )

    def test_keynote_motion_route_and_scenario_morph(self):
        spec = {
            "title": "Keynote 自动动效实测",
            "brand": "FOLOVO",
            "slides": [
                {
                    "label": "01",
                    "layout": "keynote_motion",
                    "title": "自动演进场景",
                    "lead": "零滑块自动计数与进度条动画。",
                    "kpis": [{"value": "2.65x", "label": "规模化 POAS", "sub": "测试口径"}],
                    "interactive": {
                        "kind": "scenario_morph",
                        "autoplay": True,
                        "scenarios": [
                            {
                                "label": "基线",
                                "headline": "基线阶段",
                                "metrics": [{"label": "POAS", "value": 1.2, "unit": "x", "decimals": 2, "bar_max": 3.0}],
                            },
                            {
                                "label": "放量",
                                "headline": "放量阶段",
                                "metrics": [{"label": "POAS", "value": 2.65, "unit": "x", "decimals": 2, "bar_max": 3.0}],
                            },
                        ],
                    },
                }
            ],
        }
        res = deck_studio.render_studio_deck(spec)
        self.assertTrue(res["interactive"]["enabled"])
        self.assertIn('data-route="keynote_motion"', res["html"])
        self.assertIn('data-ovo-widget="scenario_morph"', res["html"])
        self.assertIn("1.20x", res["html"])
        self.assertIn("data-deck-nav-pills", res["html"])

    def test_sanitized_slide_renderer_hashes_extra_script_in_csp(self):
        html_doc, safety = slide_renderer.render_measured_deck_with_report(
            "CSP Check",
            "",
            [{"label": "01", "title": "S1", "html": "<div>hello</div>", "notes": "note-1"}],
            {"width": 1600, "height": 900},
            trusted_html=False,
            extra_script="window.__extraChecked=true;",
        )
        self.assertEqual("sanitized", safety["mode"])
        self.assertIn(safety["csp_script_hash"], html_doc)
        self.assertNotIn("'unsafe-inline'\">", html_doc)
        self.assertIn('data-notes="note-1"', html_doc)


if __name__ == "__main__":
    unittest.main()
