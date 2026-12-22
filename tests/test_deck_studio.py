"""Tests for curated 16-palette design systems, SVG visuals, Deck Studio & trailing-void gate."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ovo_content import art_director, deck, deck_hygiene, deck_routes, deck_studio, design_systems, html_safety, svg_advanced, svg_media, svg_visuals


class DeckStudioTest(unittest.TestCase):
    def test_csp_meta_has_properly_closed_content_attribute(self):
        meta = html_safety.csp_meta()
        self.assertTrue(meta.endswith('">'), f"unclosed CSP meta tag would swallow <style>: {meta}")
        self.assertEqual(meta.count('"'), 4)
    def test_36_design_systems_and_industry_art_director(self):
        themes = design_systems.list_themes()
        self.assertGreaterEqual(len(themes), 36)
        ids = {t["id"] for t in themes}
        for required in (
            "cyber-mint", "matcha-coral", "butter-cobalt", "acid-noir", "cloud-teal",
            "pine-amber", "celadon-laurel", "cartier-obsidian", "hermes-caramel",
            "prussian-shinbashi", "midnight-champagne", "emerald-coral", "seasalt-abyss",
            "neo-opulence", "post-natural",
        ):
            self.assertIn(required, ids)
            pair = design_systems.paired_themes(required)
            self.assertIn(pair["hero"], ids)
            self.assertIn(pair["content"], ids)

        hw = design_systems.recommend_design_system(industry="空间影像与精密硬件", purpose="gtm_sales")
        self.assertEqual(hw["theme"], "cyber-mint")
        self.assertEqual(hw["rhythm"], "unified")
        self.assertEqual(hw["hero_theme"], "cyber-mint")
        self.assertEqual(hw["content_theme"], "cyber-mint")

        ai_infra = design_systems.recommend_design_system(industry="开源 AI Agent 基础设施", purpose="investor_bp")
        self.assertEqual(ai_infra["theme"], "acid-noir")

        auto = design_systems.recommend_design_system(industry="新能源 SUV 车型销量复盘", purpose="board_review")
        self.assertEqual(auto["theme"], "midnight-champagne")

        board = design_systems.recommend_design_system(industry="年度述职与商业 BP", purpose="board_review")
        self.assertEqual(board["theme"], "pine-amber")

        keynote = design_systems.recommend_design_system(industry="大模型新品", purpose="product_launch")
        self.assertEqual(keynote["rhythm"], "darkroom-keynote")

    def test_svg_icons_and_charts_render_cleanly(self):
        icons = svg_visuals.list_icons()
        self.assertGreaterEqual(len(icons), 30)
        for name in ("shield", "cpu", "chart", "layers", "rocket", "unknown-fallback"):
            svg = svg_visuals.render_icon(name, size=20)
            self.assertIn("<svg", svg)
            self.assertIn("</svg>", svg)

        colors = design_systems.get_theme("butter-cobalt")["colors"]
        series = design_systems.get_theme("butter-cobalt")["chart_series"]
        specs = [
            {"kind": "horizontal_bars", "groups": [{"title": "延迟", "bars": [
                {"label": "Verovo", "value": 11, "display": "11ms", "highlight": True},
                {"label": "Cloud", "value": 85, "display": "85ms"},
            ]}]},
            {"kind": "vertical_bars", "items": [
                {"label": "Q1", "value": 120, "display": "120"},
                {"label": "Q2", "value": 314, "display": "314★", "highlight": True},
            ]},
            {"kind": "donut", "center_value": "848万", "center_label": "12月预算", "slices": [
                {"label": "研发", "value": 448}, {"label": "物料", "value": 400},
            ]},
            {"kind": "sparkline", "points": [
                {"label": "W1", "value": 80}, {"label": "W2", "value": 190}, {"label": "W3", "value": 314, "display": "314★"},
            ]},
            {"kind": "quadrant", "x_label": "开源生态", "y_label": "核验精度", "points": [
                {"label": "Verovo", "x": 0.88, "y": 0.90, "highlight": True},
                {"label": "监控面板", "x": 0.45, "y": 0.35},
            ]},
            {"kind": "pipeline", "feedback_label": "偏差回灌校验", "steps": [
                {"no": "01", "title": "日志接入", "desc": "OTel"},
                {"no": "02", "title": "Rust 校验", "desc": "472 向量", "active": True},
                {"no": "03", "title": "证据包", "desc": "离线复核"},
            ]},
            {"kind": "hub_spoke", "hub": {"title": "核心引擎", "items": ["01 采集", "02 标定"]}, "spokes": [
                {"title": "影视", "desc": "片场动捕"}, {"title": "具身", "desc": "跨本体映射"},
            ]},
            {"kind": "roadmap", "milestones": [
                {"phase": "M1", "title": "开源破圈", "status": "done"},
                {"phase": "M2", "title": "生态集成", "status": "active"},
                {"phase": "M3", "title": "企业标准", "status": "next"},
            ]},
            {"kind": "isometric_stack", "layers": [
                {"badge": "L3", "title": "交付协议", "desc": "Proof Bundle", "highlight": True},
                {"badge": "L2", "title": "确定性核", "desc": "Rust + WASM"},
                {"badge": "L1", "title": "多源账单", "desc": "OpenTelemetry"},
            ]},
            {"kind": "terminal", "title": "verovo audit — local", "lines": [
                "$ verovo verify ledger.jsonl --offline",
                "✓ 472 WASM vectors matched (0 bytes uploaded)",
            ], "footer": "VERDICT: PASS · 0.00% drift"},
            {"kind": "dashboard", "title": "OVO Control Plane", "kpis": [
                {"label": "Stars", "value": "314★"}, {"label": "PRs", "value": "17"},
            ], "rows": [{"name": "claude-hud", "metric": "27.9k★", "status": "PASS"}]},
            {"kind": "funnel", "stages": [
                {"label": "曝光", "value": 10000, "display": "10k"},
                {"label": "试用", "value": 1200, "display": "1.2k"},
                {"label": "采纳", "value": 314, "display": "314★"},
            ]},
            {"kind": "radar", "axes": ["精度", "隐私", "速度", "中立", "开源"], "series": [
                {"name": "Verovo", "values": [98, 100, 95, 100, 100], "highlight": True},
                {"name": "SaaS", "values": [70, 35, 75, 45, 30]},
            ]},
            {"kind": "before_after", "delta": "零上传 · 误差归零",
             "before": {"title": "云端黑盒估算", "items": ["日志出内网", "缓存倍率常错算"]},
             "after": {"title": "本地确定性重算", "items": ["472 向量离线验", "证据绑定交付"]}},
            {"kind": "band_timeline", "title": "家庭 SUV 指导价", "cutoff_label": "2024.12", "y_min": 20, "y_max": 60, "y_unit": "万",
             "series": [{"id": "a", "label": "理想"}, {"id": "b", "label": "问界"}],
             "x_ticks": [{"pos": 0.0, "label": "2022.06"}, {"pos": 0.72, "label": "2024.04", "highlight": True}, {"pos": 1.0, "label": "2024.12", "cutoff": True}],
             "bands": [
                 {"label": "问界 M9", "detail": "46.98-56.98万", "series": "b", "x0": 0.65, "x1": 1.0, "y0": 47, "y1": 57, "callout": True},
                 {"label": "理想 L6", "detail": "24.98-27.98万", "series": "a", "x0": 0.73, "x1": 1.0, "y0": 25, "y1": 28, "highlight": True},
             ]},
            {"kind": "spotlight_bars", "title": "理想 L6 · 月度批发量", "max_value": 32000,
             "primary": [{"label": "2024.06 · 上市第 3 月", "value": 23864, "display": "23,864 辆"},
                         {"label": "2024.12 · 峰值月", "value": 27769, "display": "27,769 辆", "highlight": True}],
             "ref_title": "同期问界参考 · 2024.12",
             "reference": [{"label": "问界 M5", "value": 1800, "display": "1,800 辆"}, {"label": "问界 M7", "value": 13447, "display": "13,447 辆"}],
             "ticks": ["0", "1万", "2万", "3万"],
             "summary": {"label": "2024.12 全品牌当月交付", "value": "58,513 辆"}},
            {"kind": "cinematic_trend", "title": "开源增长动能", "x_labels": ["W1", "W2", "W3", "W4"],
             "peak_title": "14天峰值", "peak_delta": "+241%",
             "series": [{"name": "Verovo", "values": [92, 168, 246, 314], "peak_label": "314★"}]},
            {"kind": "receipt_audit", "title": "AGENT INVOICE DIFF", "billed_total": "$4.50", "verified_total": "$2.84"},
            {"kind": "trust_boundary", "local_title": "LOCAL ENCLAVE", "receipt_title": "SHA-256 RECEIPT"},
            {"kind": "spatial_projection", "title": "360 SPHERE TO NLE"},
            {"kind": "feedback_loop", "center_title": "复利飞轮", "dead_end": {"title": "73 推文 → 0★", "pivot": "转向审计 →"}},
            {"kind": "protocol_sequence", "actors": ["Buyer", "Agent", "WASM", "Escrow"]},
            {"kind": "gantt_schedule", "phases": ["M1–M3", "M4–M6", "M7–M12"]},
            {"kind": "fanout_architecture", "center": {"title": "UEP", "sub": "编译核心"},
             "inputs": [{"title": "Insta360 .insv"}], "outputs": [{"title": "CapCut 9.9", "highlight": True}, {"title": "剪映 11.9", "blocked": True}]},
            {"kind": "metric_matrix", "title": "工程实测", "items": [{"value": "488 仓", "label": "0 封号"}, {"value": "6,000+", "label": "单测"}]},
            {"kind": "svg", "svg": '<svg viewBox="0 0 320 180"><rect width="320" height="180" fill="{{surface}}"/><text x="20" y="90" fill="{{accent}}">Bespoke</text></svg>'},
        ]
        for spec in specs:
            out = svg_visuals.render_visual_spec(spec, colors, series)
            self.assertIn("<svg", out, f"failed for {spec['kind']}")
            self.assertIn("viewBox=", out)
            if spec["kind"] == "svg":
                self.assertIn(colors["accent"], out)
                self.assertNotIn("{{accent}}", out)
            w, h = svg_media.parse_svg_size(out)
            self.assertGreater(w, 100)
            self.assertGreater(h, 80)
        self.assertIn("@media print", svg_advanced.SVG_MOTION_CSS)

    def test_palette_cohesion_and_visual_variety_guards(self):
        drift = deck_hygiene.review_palette_cohesion(
            {"rhythm": "unified", "themes_used": ["midnight-champagne", "pine-amber", "seasalt-abyss"]}, []
        )
        self.assertTrue(any(f["code"] == "palette_drift" and f["severity"] == "error" for f in drift))

        ok_unified = deck_hygiene.review_palette_cohesion(
            {"rhythm": "unified", "themes_used": ["pine-amber", "pine-amber", "pine-amber"]}, []
        )
        self.assertEqual([], ok_unified)

        overuse = deck_hygiene.review_visual_variety(
            {"visual_kinds": ["spotlight_bars", "spotlight_bars", "radar", "spotlight_bars"]}
        )
        self.assertTrue(any(f["code"] == "visual_kind_overuse" and f["severity"] == "error" for f in overuse))
        self.assertTrue(any(f["code"] == "visual_kind_overuse" and f["severity"] == "warning" for f in overuse))

        bespoke_ok = deck_hygiene.review_visual_variety(
            {"visual_kinds": ["receipt_audit", "trust_boundary", "svg", "svg", "gantt_schedule"]}
        )
        self.assertEqual([], bespoke_ok)

    def test_all_12_studio_layouts_compile_to_measured_html(self):
        slides = [
            {"layout": "hero_split", "title": "智能充足，核验稀缺", "highlight": "核验稀缺",
             "kpis": [{"value": "314★", "label": "GitHub Stars"}, {"value": "17 PR", "label": "上游合并"}],
             "visual": {"kind": "sparkline", "points": [{"label": "D1", "value": 100}, {"label": "D14", "value": 314}]}},
            {"layout": "hero_bento", "title": "执行摘要", "kpis": [
                {"value": "472", "label": "校验向量"}, {"value": "0", "label": "数据外传"},
            ]},
            {"layout": "split_media", "title": "实测铁证", "bullets": ["本地零上传：全部账单在客户机核算"],
             "visual": {"kind": "vertical_bars", "items": [{"label": "A", "value": 10}, {"label": "B", "value": 25}]}},
            {"layout": "table_chart", "title": "竞品参数对照",
             "table": {"headers": ["指标", "本品", "竞品"], "highlight_col": 1, "rows": [["精度", "0.07", "0.40"]]},
             "visual": {"kind": "horizontal_bars", "groups": [{"title": "误差", "bars": [
                 {"label": "本品", "value": 0.07, "highlight": True}, {"label": "竞品", "value": 0.40}]}]}},
            {"layout": "arch_cards", "title": "三层架构",
             "visual": {"kind": "pipeline", "steps": [{"title": "输入"}, {"title": "校验", "active": True}, {"title": "交付"}]},
             "cards": [{"icon": "cpu", "title": "零上传", "desc": "本地运行"}, {"icon": "shield", "title": "可重算", "desc": "确定性"}]},
            {"layout": "table_kpis", "title": "单台账本",
             "table": {"headers": ["模式", "净赚"], "highlight_col": 1, "rows": [["买断", "9.5万"]]},
             "kpis": [{"value": "380万", "label": "保守贡献"}, {"value": "780万", "label": "基准贡献"}]},
            {"layout": "kpi_bento", "title": "增长飞轮",
             "hero_card": {"kicker": "核心指标", "metric": "4,010", "title": "14天克隆", "desc": "真实开发者拉取"},
             "visual": {"kind": "sparkline", "points": [{"label": "W1", "value": 1200}, {"label": "W2", "value": 4010}]},
             "cards": [{"icon": "git_branch", "title": "17 PR", "desc": "上游合并"}]},
            {"layout": "dual_showcase", "title": "双形态对比",
             "media": [{"kind": "donut", "slices": [{"label": "A", "value": 60}, {"label": "B", "value": 40}]},
                       {"kind": "vertical_bars", "items": [{"label": "X", "value": 5}, {"label": "Y", "value": 9}]}],
             "table": {"headers": ["维度", "形态A", "形态B"], "rows": [["部署", "片场", "桌面"]]}},
            {"layout": "icon_pillars", "title": "三项核心能力",
             "cards": [{"icon": "shield", "title": "能力一", "desc": "说明一"},
                       {"icon": "zap", "title": "能力二", "desc": "说明二"},
                       {"icon": "target", "title": "能力三", "desc": "说明三"}]},
            {"layout": "matrix_2x2", "title": "竞争格局",
             "visual": {"kind": "quadrant", "x_label": "开放度", "y_label": "精度", "points": [
                 {"label": "我们", "x": 0.9, "y": 0.9, "highlight": True}]},
             "cards": [{"icon": "award", "title": "中立定位", "desc": "站在买方"}]},
            {"layout": "roadmap_track", "title": "12个月路线图",
             "milestones": [{"phase": "Q1", "title": "种子", "status": "done"}, {"phase": "Q2", "title": "扩张", "status": "active"}],
             "cards": [{"icon": "rocket", "title": "Q1交付", "desc": "核心引擎"}]},
            {"layout": "closing_cta", "title": "下一步合作",
             "cards": [{"icon": "check", "title": "14天试点", "desc": "带真实账单跑通"}],
             "boundary": "当前聚焦开源生态传播，商业收入未作为本阶段指标。"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out_html = Path(tmp) / "studio.html"
            res = deck_studio.render_studio_deck(
                {"title": "Verovo 开源基础设施 BP", "industry": "AI Agent Infra", "purpose": "investor_bp", "slides": slides},
                out_path=out_html,
            )
            self.assertEqual(res["slides"], 12)
            self.assertTrue(out_html.is_file())
            html = out_html.read_text(encoding="utf-8")
            self.assertIn('data-deck-mode="studio"', html)
            self.assertIn("data-deck-layout", html)
            self.assertIn("data-route=", html)
            dd = res["design_direction"]
            self.assertIn("stage_1_style", dd)
            self.assertIn("stage_2_palette", dd)
            self.assertIn("stage_3_page_routes", dd)
            self.assertEqual(len(dd["stage_3_page_routes"]), 12)
            self.assertEqual(dd["theme"], dd["stage_2_palette"]["theme"])
            self.assertIn(dd["theme"], dd["stage_2_palette"]["compatible_pool"])

    def test_three_stage_art_director_pipeline_and_all_36_tonal_ladders(self):
        # Stage 1 -> Stage 2 -> Stage 3 across distinct domains
        fin = art_director.direct_deck({
            "title": "Verovo AI 支出审计与财务核验 BP",
            "industry": "AI 财务审计与开源基础设施",
            "purpose": "investor_bp",
            "slides": [
                {"layout": "hero_split", "title": "收据即事实"},
                {"layout": "split_media", "title": "账单审计流程", "visual": {"kind": "receipt_audit"}},
                {"layout": "table_chart", "title": "行业对照表", "table": {"headers": ["A", "B"], "rows": [["1", "2"]]}},
                {"layout": "closing_cta", "title": "14天试点"},
            ],
        })
        self.assertEqual(fin["stage_1_style"]["style"], "quiet-luxury-editorial")
        self.assertEqual(fin["stage_2_palette"]["theme"], "pine-amber")
        routes = [r["route"] for r in fin["stage_3_page_routes"]]
        self.assertEqual(routes[0], "split_band_cover")
        self.assertEqual(routes[-1], "manifesto_closer")

        hw = art_director.direct_deck({
            "title": "Vidovo 360 空间影像与精密硬件引擎",
            "industry": "空间影像与 360 全景硬件",
            "purpose": "product_launch",
            "slides": [{"layout": "hero_split", "title": "全景转导演级镜头"}, {"layout": "closing_cta", "title": "联系"}],
        })
        self.assertEqual(hw["stage_1_style"]["style"], "optical-hardware-atelier")
        self.assertEqual(hw["stage_2_palette"]["theme"], "cyber-mint")

        # Every single one of the 36 palettes must yield a WCAG-AA-verified same-hue tonal ladder
        for t in design_systems.list_themes():
            ladder = art_director.compute_tonal_ladder(t["id"])
            tonal = ladder["tonal"]
            self.assertGreaterEqual(art_director._contrast(tonal["band_ink"], tonal["band_bg"]), 7.0, t["id"])
            self.assertGreaterEqual(art_director._contrast(tonal["band_accent"], tonal["band_bg"]), 4.5, t["id"])

    def test_route_monotony_hygiene_gate(self):
        doc = {
            "pages": [
                {"index": 1, "role": "cover"},
                {"index": 2, "role": "argument"},
                {"index": 3, "role": "argument"},
                {"index": 4, "role": "argument"},
                {"index": 5, "role": "argument"},
            ],
            "page_routes": [
                {"page": 1, "route": "split_band_cover"},
                {"page": 2, "route": "frameless_stage"},
                {"page": 3, "route": "frameless_stage"},
                {"page": 4, "route": "frameless_stage"},
                {"page": 5, "route": "editorial_columns"},
            ],
        }
        findings = deck_hygiene.review_route_variety(doc)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["code"], "route_monotony")
        self.assertEqual(findings[0]["page"], 4)

    def test_card_trailing_void_hygiene_gate(self):
        doc = {
            "schema": deck.SCHEMA,
            "mode": "creative",
            "title": "Void Test",
            "canvas": {"width": 1600, "height": 900},
            "pages": [
                {"index": 1, "role": "cover", "title": "封面标题很清晰", "text_chars": 80, "card_trailing_void": 0.70},
                {"index": 2, "role": "argument", "title": "拉高的半空卡片页", "claim": "拉高的半空卡片页",
                 "text_chars": 120, "body_font_px": 19, "title_font_px": 36, "card_trailing_void": 0.58},
                {"index": 3, "role": "argument", "title": "轻微偏空卡片页", "claim": "轻微偏空卡片页",
                 "text_chars": 120, "body_font_px": 19, "title_font_px": 36, "card_trailing_void": 0.45},
            ],
        }
        findings = deck_hygiene.review_card_trailing_void(doc["pages"])
        by_page = {f["page"]: f["severity"] for f in findings}
        self.assertNotIn(1, by_page)  # cover exempt
        self.assertEqual(by_page.get(2), "error")
        self.assertEqual(by_page.get(3), "warning")

    def test_fashion_architectural_directions_routes_and_frameless_mode(self):
        proposal = art_director.propose_visual_directions({"title": "高定商业画册"})
        self.assertEqual(proposal["schema"], "ovo.visual-directions/1")
        self.assertEqual(len(proposal["directions"]), 3)
        dir_themes = {d["theme"] for d in proposal["directions"]}
        self.assertEqual(dir_themes, {"gallery-monolith", "runway-monochrome", "maison-oxblood"})
        self.assertTrue(all(d["frameless"] for d in proposal["directions"]))

        spec = {
            "title": "建筑静奢展陈实测",
            "brand": "ATELIER",
            "style": "architectural-monograph",
            "theme": "gallery-monolith",
            "slides": [
                {
                    "label": "01",
                    "title": "建筑级网格与杂志级留白",
                    "lead": "彻底告别松针绿与霓虹暗房的大众 AI 味。",
                    "kpis": [
                        {"value": "0px", "label": "锐角裁切", "sub": "禁用圆角套娃"},
                        {"value": "1px", "label": "建筑网格线", "sub": "四角裁切标尺"},
                    ],
                },
                {
                    "label": "02",
                    "title": "三项高定版式准则",
                    "cards": [
                        {"kicker": "GRID", "metric": "36/64", "title": "非对称跨页", "desc": "左论点右舞台"},
                        {"kicker": "LINE", "metric": "1px", "title": "裁切线秩序", "desc": "零填充卡片"},
                        {"kicker": "TYPE", "metric": "4.2×", "title": "字号尺差", "desc": "衬线与等宽对比"},
                    ],
                },
                {
                    "label": "03",
                    "title": "无框交互演示：前后效率对比",
                    "lead": "无圆角框、无霓虹阴影，直接融入 1px 建筑版面。",
                    "interactive": {
                        "kind": "before_after_slider",
                        "before": {"label": "传统 AI 卡片", "metric": "62% 空洞", "caption": "圆角套娃与胶囊标签"},
                        "after": {"label": "高定建筑画册", "metric": "0 卡片", "caption": "1px 裁切线与无框舞台"},
                    },
                    "cards": [
                        {"kicker": "[01]", "title": "无外框投影", "desc": "取消厚重阴影与毛玻璃"},
                    ],
                },
                {
                    "label": "04",
                    "title": "收官与边界",
                    "boundary": "机械审计外，仍需人眼目检真实渲染图。",
                },
            ],
        }
        res = deck_studio.render_studio_deck(spec)
        html = res["html"]
        self.assertEqual(res["design_direction"]["style"], "architectural-monograph")
        self.assertEqual(res["design_direction"]["theme"], "gallery-monolith")
        self.assertTrue(res["design_direction"]["frameless"])
        self.assertIn('data-border-mode="crop-marks"', html)
        self.assertIn('data-frameless="1"', html)
        self.assertIn('data-route="exhibition_grid"', html)
        self.assertIn('data-route="gallery_spread"', html)
        self.assertIn('data-motif="crop-marks"', html)

        # Aesthetic cliché guard flags heavy legacy_cards usage
        cliche = deck_hygiene.review_aesthetic_cliche(
            {"legacy_card_slides": [1, 2, 3], "page_routes": ["a", "b", "c", "d"]},
            [{"index": 1}, {"index": 2}, {"index": 3}, {"index": 4}],
        )
        self.assertTrue(any(f["code"] == "legacy_card_overuse" for f in cliche))


if __name__ == "__main__":
    unittest.main()
