"""Tests for canonical editorial & executive communication contract."""
from __future__ import annotations

import unittest

from ovo_content import editorial_contract


class EditorialContractTests(unittest.TestCase):
    def test_defaults_to_constructive_and_infers_executive_and_external_modes(self):
        board = editorial_contract.resolve_profile(audience="董事会与老板", intent="deck", kind="deck")
        self.assertEqual("constructive", board["risk_posture"])
        self.assertEqual("executive_concise", board["verbosity"])
        self.assertEqual("board", board["disclosure_level"])

        gtm = editorial_contract.resolve_profile(audience="影视与大模型外部客户", intent="deck", kind="deck")
        self.assertEqual("constructive", gtm["risk_posture"])
        self.assertEqual("executive_concise", gtm["verbosity"])
        self.assertEqual("external_pre_nda", gtm["disclosure_level"])

    def test_compiled_directives_encode_user_principles(self):
        compiled = editorial_contract.compile_directives(
            "deck",
            constraints={"redline": ["XIMEA", "BOM"], "visual_assets": ["real_frame.png"]},
            audience="外部商务客户",
            stage="outline",
        )
        prompt = compiled["prompt_block"]
        self.assertIn("少说风险", prompt)
        self.assertIn("已有明确解法", prompt)
        self.assertIn("单一主口径", prompt)
        self.assertIn("内容零重复", prompt)
        self.assertIn("Pre-NDA", prompt)
        self.assertIn("XIMEA", prompt)
        self.assertIn("1 项可用视觉/实拍素材", prompt)
        self.assertEqual(1, compiled["rules"]["risk_pages_max"])
        self.assertTrue(compiled["rules"]["single_caliber_metrics"])

    def test_audit_catches_risk_pileup_redline_repetition_and_jargon(self):
        repeated = "首年聚焦便携主机与桌面工位落地，三个月内交付首批样机并完成核心客户进棚试拍验收，验证真实交付效率。"
        draft = (
            "# 立项汇报\n\n"
            "## 执行计划\n\n"
            f"{repeated} 来源 MTG-02，采用 XIMEA 模组，单台 CM2 9.5 万，同时列直接现金与全口径两套预算。\n\n"
            "## 补充落地节奏\n\n"
            f"{repeated}\n\n"
            "## 四线独立止损门\n\n跑不通就停，严禁开模。\n\n"
            "## 关键风险披露\n\n列出全部免责风险。\n"
        )
        res = editorial_contract.audit_markdown_hygiene(
            draft,
            constraints={"redline": ["ximea"], "disclosure_level": "board", "risk_posture": "constructive"},
            audience="老板",
        )
        codes = {item["code"] for item in res["findings"]}
        self.assertEqual("FAIL", res["verdict"])
        self.assertIn("redline_leak", codes)
        self.assertIn("internal_trace_leak", codes)
        self.assertIn("risk_section_overuse", codes)
        self.assertIn("cross_section_repetition", codes)
        self.assertIn("caliber_overload", codes)

    def test_clean_constructive_executive_draft_passes(self):
        draft = (
            "# 先做桌面数采版，首年签下首批付费客户\n\n"
            "## 核心判断\n\n"
            "团队先把现有录制方案稳定落地，面向影视和游戏棚直接交付可用设备，12 个月总预算 848.8 万元，首批先批 111 万元。\n\n"
            "## 风险解法与需支持事项\n\n"
            "散热与成本波动团队已有明确方案；当前需要管理层协助加快关键硬件人才招聘与头部客户高层对接。\n"
        )
        res = editorial_contract.audit_markdown_hygiene(
            draft,
            constraints={"disclosure_level": "board", "risk_posture": "constructive", "verbosity": "executive_concise"},
            audience="老板",
        )
        self.assertTrue(res["ok"], res["findings"])
        self.assertEqual("PASS", res["verdict"])


if __name__ == "__main__":
    unittest.main()
