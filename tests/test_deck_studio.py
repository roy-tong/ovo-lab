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
        self.assertIn('data-route="poster_manifesto_cover"', html)
        self.assertIn('data-route="editorial_asymmetry"', html)
        self.assertIn('data-route="lookbook_bleed"', html)
        self.assertIn('data-route="colophon_poster"', html)
        self.assertIn('class="ds-spine chrome-top"', html)
        self.assertIn('class="ds-cross"', html)
        self.assertIn('data-motif="crop-marks"', html)

        # Brutalist luxury poster style activates poster-spine border mode and 4 avant-garde routes
        brut = art_director.direct_deck({
            "title": "2026 先锋海报与时装周画册版式系统",
            "industry": "先锋海报设计",
            "slides": [
                {"title": "封面宣言"},
                {"title": "错位瑞士广幅栏", "cards": [{"title": "A", "desc": "1"}, {"title": "B", "desc": "2"}]},
                {"title": "满幅出血跨页", "visual": {"kind": "before_after_slider", "before": {"label": "旧"}, "after": {"label": "新"}}, "cards": [{"title": "C", "desc": "3"}]},
                {"title": "印刷版权页收官", "boundary": "需人工目检"},
            ],
        })
        self.assertEqual(brut["stage_1_style"]["style"], "brutalist-luxury-poster")
        self.assertEqual(brut["stage_1_style"]["border_mode"], "poster-spine")
        self.assertEqual(
            [r["route"] for r in brut["stage_3_page_routes"]],
            ["poster_manifesto_cover", "editorial_asymmetry", "lookbook_bleed", "colophon_poster"],
        )

    def test_six_expanded_scenario_routes_and_three_new_archetypes(self):
        # 1. Japanese Zen Editorial -> zen_vertical_cover + editorial_index_toc + monolith_stat_hero + editorial_timeline_spine
        zen = art_director.direct_deck({
            "title": "京都茶室与东方器物日系策展特辑",
            "industry": "日系留白策展与旅宿美学",
            "slides": [
                {"label": "01", "title": "静寂之器", "lead": "以负空间与器物材质构建当代东亚策展叙事。"},
                {"label": "02", "role": "agenda", "title": "特辑目录", "chapters": [
                    {"title": "空间与光", "desc": "自然采光与土墙比例", "page": "P.03"},
                    {"title": "器物工艺", "desc": "手工漆器与原木细节", "page": "P.04"},
                ]},
                {"label": "03", "role": "milestone", "title": "三年复访率创历年新高", "kpis": [
                    {"value": "86%", "label": "老客复访率", "sub": "2024–2026 年度实测"},
                    {"value": "4.92", "label": "空间体验评分", "sub": "满分 5.0"},
                ]},
                {"label": "04", "title": "四季策展时间线", "milestones": [
                    {"phase": "春 · Q1", "title": "茶器首展", "desc": "京都本馆开幕", "status": "done"},
                    {"phase": "夏 · Q2", "title": "竹编特辑", "desc": "跨界工作坊", "status": "active"},
                    {"phase": "秋 · Q3", "title": "漆艺年鉴", "desc": "实体画册发行", "status": "next"},
                ]},
                {"label": "05", "title": "版权页", "boundary": "实景拍摄为准。"},
            ],
        })
        self.assertEqual(zen["stage_1_style"]["style"], "japanese-zen-editorial")
        self.assertEqual(zen["stage_1_style"]["border_mode"], "zen-ma")
        self.assertEqual(
            [r["route"] for r in zen["stage_3_page_routes"]],
            ["zen_vertical_cover", "editorial_index_toc", "monolith_stat_hero", "editorial_timeline_spine", "colophon_poster"],
        )

        # 2. Cinematic Campaign Lookbook -> cinematic_photo_overlay + swiss_bento_editorial
        camp = art_director.direct_deck({
            "title": "旗舰新品视觉发布品牌大片 Lookbook",
            "industry": "品牌大片与旗舰发布",
            "slides": [
                {"label": "01", "title": "光影雕琢速度", "kpis": [{"value": "2.9s", "label": "零百加速"}, {"value": "760km", "label": "续航"}]},
                {"label": "02", "layout": "kpi_bento", "title": "五项工程突破", "cards": [
                    {"metric": "0.19", "title": "风阻系数", "desc": "量产新低"},
                    {"metric": "800V", "title": "高压平台", "desc": "10分钟补能"},
                    {"metric": "1200T", "title": "一体压铸", "desc": "刚度提升"},
                    {"metric": "14ms", "title": "底盘响应", "desc": "主动悬架"},
                    {"metric": "0dB", "title": "静音座舱", "desc": "双层隔音"},
                ]},
                {"label": "03", "title": "预定与边界", "boundary": "量产参数以交付配置单为准。"},
            ],
        })
        self.assertEqual(camp["stage_1_style"]["style"], "cinematic-campaign-lookbook")
        self.assertEqual(
            [r["route"] for r in camp["stage_3_page_routes"]],
            ["cinematic_photo_overlay", "swiss_bento_editorial", "colophon_poster"],
        )

        # 3. Swiss Modular Press renders all 6 new routes into measured HTML cleanly
        spec = {
            "title": "瑞士模块化出版与六大前沿场景版式实测",
            "brand": "PRESS ATELIER",
            "style": "swiss-modular-press",
            "slides": [
                {"label": "01", "route": "zen_vertical_cover", "title": "纵排策展封面", "lead": "日系纵排与留白。"},
                {"label": "02", "route": "editorial_index_toc", "title": "目录总览", "chapters": [
                    {"title": "一、商业背景", "desc": "市场格局", "page": "P.03"},
                    {"title": "二、核心数据", "desc": "实证指标", "page": "P.04"},
                ]},
                {"label": "03", "route": "cinematic_photo_overlay", "title": "满幅大片叠字", "lead": "电影级暗调叠字。"},
                {"label": "04", "route": "monolith_stat_hero", "title": "核心增长铁证", "kpis": [
                    {"value": "314★", "label": "开源星标", "sub": "14天增长"},
                    {"value": "17 PR", "label": "外部合并", "sub": "社区贡献"},
                ]},
                {"label": "05", "route": "swiss_bento_editorial", "title": "互锁模块化网格", "cards": [
                    {"metric": "A1", "title": "锚点模块", "desc": "主叙事"},
                    {"metric": "B1", "title": "模块一", "desc": "子能力一"},
                    {"metric": "B2", "title": "模块二", "desc": "子能力二"},
                    {"metric": "B3", "title": "模块三", "desc": "子能力三"},
                    {"metric": "B4", "title": "模块四", "desc": "子能力四"},
                ]},
                {"label": "06", "route": "editorial_timeline_spine", "title": "年度路线图", "milestones": [
                    {"phase": "Q1", "title": "基建", "desc": "核心内核", "status": "done"},
                    {"phase": "Q2", "title": "生态", "desc": "插件接入", "status": "active"},
                    {"phase": "Q3", "title": "商业化", "desc": "标杆交付", "status": "next"},
                ]},
            ],
        }
        res = deck_studio.render_studio_deck(spec)
        html = res["html"]
        for expected_route in (
            "zen_vertical_cover", "editorial_index_toc", "cinematic_photo_overlay",
            "monolith_stat_hero", "swiss_bento_editorial", "editorial_timeline_spine",
        ):
            self.assertIn(f'data-route="{expected_route}"', html)
        # Apple Keynote motion engine primitives present & CSP-safe
        for marker in (
            "@keyframes knEnterNext", "@keyframes knLeaveNext", "@keyframes dsMaskLift",
            "data-deck-progress", "data-deck-build-btn", "rollMetrics", "stepNav", "data-measuring",
        ):
            self.assertIn(marker, html)

    def test_engine_architecture_invariants_prevent_drift_and_dead_assets(self):
        # 1. Exact 1:1 route parity between art_director.PAGE_ROUTES and deck_routes.SUPPORTED_ROUTES
        self.assertEqual(set(art_director.PAGE_ROUTES), set(deck_routes.SUPPORTED_ROUTES))
        self.assertEqual(len(art_director.PAGE_ROUTES), len(set(art_director.PAGE_ROUTES)))

        # 2. Single-source border-mode invariant: every editorial archetype border_mode is registered
        for sid in art_director.EDITORIAL_EXHIBITION_STYLES:
            self.assertIn(sid, art_director.STYLE_ARCHETYPES)
            bm = art_director.STYLE_ARCHETYPES[sid]["border_mode"]
            self.assertIn(bm, art_director.EDITORIAL_BORDER_MODES)

        # 3. Zero unreachable palettes: every palette in DESIGN_SYSTEMS is referenced by at least one archetype
        referenced_palettes = set()
        for cfg in art_director.STYLE_ARCHETYPES.values():
            referenced_palettes.add(cfg["default_palette"])
            referenced_palettes.update(cfg["preferred_palettes"])
        all_palettes = set(design_systems.DESIGN_SYSTEMS.keys())
        # Legacy aliases or core themes (venture-narrative, product-minimalism, brand-keynote) may stay standalone;
        # every curated fashion/couture/quiet-luxury palette in EXTRA_PALETTES MUST be wired into at least one archetype!
        extra_palettes = set(design_systems.palettes_catalog.EXTRA_PALETTES.keys())
        missing_extra = extra_palettes - referenced_palettes
        self.assertEqual(set(), missing_extra, f"Unreachable palettes in EXTRA_PALETTES: {missing_extra}")
        self.assertGreaterEqual(len(all_palettes), 39)

        # 4. Every single one of all 21 routes renders cleanly on empty, minimal, and rich slide inputs (light & dark)
        for polarity, theme_id in (("light", "runway-monochrome"), ("dark", "maison-oxblood")):
            t = design_systems.get_theme(theme_id)
            for route in art_director.PAGE_ROUTES:
                for variant_slide in (
                    {"title": ""},
                    {"title": "最小输入测试", "lead": "单句副标题"},
                    {
                        "title": "完整输入测试", "lead": "副标题说明", "highlight": "完整",
                        "kpis": [{"value": "99%", "label": "指标一", "sub": "说明"}],
                        "cards": [{"kicker": "K1", "metric": "12", "title": "卡片一", "desc": "描述一"}],
                        "chapters": [{"title": "第一章", "desc": "说明", "page": "P.02"}],
                        "milestones": [{"phase": "Q1", "title": "阶段一", "desc": "交付", "status": "done"}],
                        "table": {"headers": ["A", "B"], "rows": [["1", "2"]]},
                        "callout": {"badge": "判断", "text": "核心结论"},
                        "boundary": "边界说明",
                    },
                ):
                    html_out = deck_routes.render_routed_slide(
                        route,
                        variant_slide,
                        brand="TEST",
                        label="01",
                        total=5,
                        source="src",
                        polarity=polarity,
                        colors=t["colors"],
                        chart_series=t["chart_series"],
                        media_fallback=lambda m: "",
                        style_id="brutalist-luxury-poster",
                        border_mode="poster-spine",
                        frameless=True,
                    )
                    self.assertIn(f'data-route="{route}"', html_out)
                    self.assertIn("ds-slide", html_out)

        # Aesthetic cliché guard flags heavy legacy_cards usage
        cliche = deck_hygiene.review_aesthetic_cliche(
            {"legacy_card_slides": [1, 2, 3], "page_routes": ["a", "b", "c", "d"]},
            [{"index": 1}, {"index": 2}, {"index": 3}, {"index": 4}],
        )
        self.assertTrue(any(f["code"] == "legacy_card_overuse" for f in cliche))

    def test_dynamic_fashion_palette_selection_and_learned_preferences(self):
        # Previously unreachable fashion/couture palettes now activate dynamically by content signal
        fo = art_director.direct_deck({
            "title": "家族办公室与私募基金募资 BP",
            "industry": "私募资本与老钱机构",
            "purpose": "investor_bp",
            "slides": [{"title": "募资策略"}],
        })
        self.assertEqual(fo["stage_2_palette"]["theme"], "bordeaux-lv")

        fintech = art_director.direct_deck({
            "title": "全球跨境支付金融科技战略 BP",
            "industry": "全球战略与金融科技",
            "slides": [{"title": "跨境清算"}],
        })
        self.assertEqual(fintech["stage_2_palette"]["theme"], "prussian-shinbashi")

        wellness = art_director.direct_deck({
            "title": "东方空间美学与健康医疗升级 BP",
            "industry": "健康医疗",
            "slides": [{"title": "空间体验"}],
        })
        self.assertEqual(wellness["stage_2_palette"]["theme"], "celadon-laurel")

        # Learned taste rejections override hardcoded default_palette
        learned = {
            "event_count": 2,
            "preferred_palettes": [{"value": "gallery-monolith", "count": 2}],
            "rejected_patterns": [{"kind": "palette", "value": "pine-amber", "count": 2}],
        }
        adapted = art_director.direct_deck(
            {"title": "年度商业计划 BP", "industry": "商业", "slides": [{"title": "概览"}]},
            preferences=learned,
        )
        self.assertNotEqual(adapted["stage_2_palette"]["theme"], "pine-amber")
        self.assertEqual(adapted["stage_2_palette"]["theme"], "gallery-monolith")

        # propose_visual_directions adapts across the 23-palette fashion catalog for domain context
        dtc_dirs = art_director.propose_visual_directions({"title": "出海美妆香氛独立站与卡地亚旗舰发布"})
        dtc_themes = {d["theme"] for d in dtc_dirs["directions"]}
        self.assertIn("pomegranate-apricot", dtc_themes)
        self.assertIn("cartier-obsidian", dtc_themes)
        self.assertIn("haute-couture", dtc_dirs["fashion_collections"])


if __name__ == "__main__":
    unittest.main()
