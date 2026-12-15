"""Unit tests for ovo_acceptance.business_view (OVO-04)."""
from __future__ import annotations

import unittest

from ovo_acceptance import business_view as bv
from ovo_content import language


def _sample_task_result() -> dict:
    return {
        "schema": "ovo.task-result/1",
        "task_id": "task-askovo-001",
        "product": "askovo",
        "status": "needs_decision",
        "completed": [
            "完成 12 位开发者访谈整理并形成定价建议",
            "输出竞品功能对照表",
        ],
        "observations": [
            "context_key=ctx-99 的 evidence.jsonl 显示 E2 证据支持免费开源策略，但 needs-validation 仍待确认",
        ],
        "evidence_refs": ["02-data/interviews.jsonl", "05-audit/report.json"],
        "run_ids": ["run_abc123"],
        "hashes": {"report": "sha256:" + "a" * 64},
        "raw_checks": [{"id": "c1", "verdict": "PASS_WITH_GAP"}],
        "missing_conditions": [
            {
                "code": "OWNER_CONFIRM",
                "detail": "尚未确认开源版本是否包含商业插件授权",
                "blocking": True,
            },
            {
                "code": "OPTIONAL_BENCH",
                "detail": "补充对比样本",
                "blocking": False,
            },
        ],
        "next_actions": [
            {
                "kind": "instruction",
                "description": "请确认开源许可范围并批准对外发布",
                "requires_user": True,
            },
            {
                "kind": "command",
                "description": "生成最终发布文档",
                "requires_user": False,
            },
        ],
        "user_decision_required": True,
        "human_effort_minutes": {
            "supervision": 2.0,
            "confirmation": 5.0,
            "rework": 0.0,
            "acceptance": 3.0,
        },
        "resume_ref": "study://askovo/pricing-2026/state.json",
    }


class BusinessViewTest(unittest.TestCase):
    def test_project_business_view_omits_technical_fields_by_default(self):
        view = bv.project_business_view(_sample_task_result(), risk_tier="standard")
        expected_keys = {
            "schema",
            "product",
            "status",
            "risk_tier",
            "outcome_summary",
            "deliverables",
            "blockers",
            "decisions_needed",
            "next_step",
            "human_effort_minutes",
            "technical_details_ref",
        }
        self.assertEqual(expected_keys, set(view.keys()))
        self.assertEqual("ovo.business-view/1", view["schema"])
        self.assertEqual("askovo", view["product"])
        self.assertEqual("needs_decision", view["status"])
        self.assertEqual("standard", view["risk_tier"])
        self.assertEqual(2, len(view["deliverables"]))
        self.assertEqual(["尚未确认开源版本是否包含商业插件授权"], view["blockers"])
        self.assertEqual(["请确认开源许可范围并批准对外发布"], view["decisions_needed"])
        self.assertEqual("请确认开源许可范围并批准对外发布", view["next_step"])
        self.assertEqual(10.0, view["human_effort_minutes"]["total"])
        self.assertEqual("study://askovo/pricing-2026/state.json", view["technical_details_ref"])

        # Technical internals omitted by default
        for hidden in ("evidence_refs", "run_ids", "hashes", "raw_checks", "technical_details"):
            self.assertNotIn(hidden, view)

    def test_project_business_view_with_include_technical(self):
        view = bv.project_business_view(
            _sample_task_result(),
            product="askovo",
            risk_tier="elevated",
            include_technical=True,
        )
        self.assertIn("technical_details", view)
        tech = view["technical_details"]
        self.assertEqual(["02-data/interviews.jsonl", "05-audit/report.json"], tech["evidence_refs"])
        self.assertEqual(["run_abc123"], tech["run_ids"])
        self.assertIn("hashes", tech)
        self.assertIn("raw_checks", tech)

    def test_project_business_view_sanitizes_jargon_and_filler(self):
        dirty = {
            "product": "folovo",
            "status": "completed",
            "outcome_summary": "我们赋能团队打造一站式闭环，context_key 与 evidence.jsonl 显示 E2 已完成",
            "deliverables": ["发布稿件（原状态 needs-validation）"],
            "next_step": "核对正文并安排发布",
        }
        view = bv.project_business_view(dirty, risk_tier="low")
        md = bv.render_business_markdown(view)

        for forbidden in ("context_key", "evidence.jsonl", "needs-validation", "E2", "赋能", "一站式", "闭环"):
            self.assertNotIn(forbidden, md)

        # Must pass the family business-language audit cleanly!
        audit = language.audit_text(md)
        self.assertTrue(audit["ok"], audit["findings"])
        self.assertEqual("PASS", audit["verdict"], audit["findings"])

    def test_render_business_markdown_structure_order(self):
        view = bv.project_business_view(_sample_task_result(), risk_tier="standard")
        md = bv.render_business_markdown(view)
        idx_title = md.index("# Askovo 需求研究")
        idx_deliverables = md.index("## 已交付成果")
        idx_blockers = md.index("## 需处理阻塞与待确认事项")
        idx_next = md.index("## 下一步行动")
        self.assertTrue(idx_title < idx_deliverables < idx_blockers < idx_next)

        audit = language.audit_text(md)
        self.assertEqual("PASS", audit["verdict"], audit["findings"])

    def test_invalid_inputs_raise_value_error(self):
        with self.assertRaises(ValueError):
            bv.project_business_view("not-a-dict")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            bv.project_business_view({}, risk_tier="extreme")


if __name__ == "__main__":
    unittest.main()
