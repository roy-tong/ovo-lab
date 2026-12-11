"""共享能力接线率：区间不是点估计，样本不足要说「还不能下结论」。"""
from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ovo_acceptance import capability_report, capability_usage


def _write(path: Path, rows) -> None:
    for row in rows:
        capability_usage.record(path, capability=row["capability"],
                                product=row.get("product", "folovo"),
                                status=row.get("status", "ok"),
                                fallback=row.get("fallback", ""))


class CapabilityReportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "capabilities.jsonl"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_small_sample_gets_a_wide_band_and_a_warning(self) -> None:
        _write(self.path, [{"capability": "deck"}] * 4 + [{"capability": "deck", "status": "failed"}])
        body = capability_report.report([self.path])
        entry = body["capabilities"][0]
        band = entry["band"]
        self.assertTrue(band["available"])
        self.assertEqual(band["successes"], 4)
        self.assertEqual(band["total"], 5)
        self.assertFalse(band["sample_sufficient"])
        self.assertLess(band["low"], 0.7)
        self.assertGreater(band["high"], 0.9)
        self.assertIn("样本 5", band["wording"])

    def test_enough_sample_still_reads_as_descriptive(self) -> None:
        _write(self.path, [{"capability": "search"}] * 40 + [{"capability": "search", "status": "fallback"}] * 10)
        band = capability_report.report([self.path])["capabilities"][0]["band"]
        self.assertTrue(band["sample_sufficient"])
        self.assertEqual(band["total"], 50)
        self.assertLess(band["high"] - band["low"], 0.3)
        self.assertIn("描述", band["wording"])

    def test_fallbacks_are_listed_with_reasons(self) -> None:
        _write(self.path, [
            {"capability": "creative_direction", "status": "fallback",
             "fallback": "找到 My Taste，但没有 creative_direction 模块"},
            {"capability": "creative_direction", "status": "fallback",
             "fallback": "找到 My Taste，但没有 creative_direction 模块"},
        ])
        entry = capability_report.report([self.path])["capabilities"][0]
        self.assertEqual(len(entry["fallbacks"]), 1)
        self.assertIn("creative_direction", entry["fallbacks"][0]["reason"])

    def test_no_records_is_reported_as_not_measured(self) -> None:
        body = capability_report.report([self.path])
        self.assertTrue(body["not_measured"])
        self.assertEqual(body["capabilities"], [])
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            capability_report.main([str(self.path)])
        self.assertIn("还没测", buffer.getvalue())

    def test_two_arm_is_explicitly_not_computed(self) -> None:
        _write(self.path, [{"capability": "deck"}])
        body = capability_report.report([self.path])
        self.assertIn("two_arm", body["two_arm_unavailable"])
        self.assertIn("随机分组", body["two_arm_unavailable"])

    def test_directory_reads_every_jsonl(self) -> None:
        other = Path(self.tmp.name) / "growovo.jsonl"
        _write(self.path, [{"capability": "platform_knowledge_pack", "product": "folovo"}])
        _write(other, [{"capability": "platform_knowledge_pack", "product": "growovo",
                        "status": "fallback", "fallback": "包读不了"}])
        body = capability_report.report([Path(self.tmp.name)])
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["by_product"], {"folovo": 1, "growovo": 1})
        entry = body["capabilities"][0]
        self.assertEqual(entry["band"]["successes"], 1)

    def test_cli_json_is_machine_readable(self) -> None:
        _write(self.path, [{"capability": "deck"}])
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = capability_report.main([str(self.path), "--json"])
        self.assertEqual(code, 0)
        body = json.loads(buffer.getvalue())
        self.assertEqual(body["schema"], capability_report.SCHEMA)
        self.assertEqual(body["total"], 1)


if __name__ == "__main__":
    unittest.main()
