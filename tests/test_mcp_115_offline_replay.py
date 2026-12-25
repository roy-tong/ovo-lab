"""Offline 115-tool MCP contract replay as a repeatable unit test (F-MCP-01/02/03)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
REPLAY = (FAMILY / "01-AI资料" / "族级文档" / "测试与验收" /
          "sandbox-matrix-20261224" / "repair-20261225" / "replay_mcp_115.py")


class Mcp115OfflineReplayTest(unittest.TestCase):
    def test_115_tools_zero_violations_offline(self):
        if not REPLAY.is_file() or not (FAMILY / "Adovo" / "adovo").is_dir():
            self.skipTest("family checkout with products not present")
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "replay.json"
            proc = subprocess.run(
                [sys.executable, str(REPLAY), "--out", str(out)],
                capture_output=True, text=True, timeout=300,
            )
            self.assertEqual(0, proc.returncode, proc.stdout[-2000:] + proc.stderr[-2000:])
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(115, report["total_tools_probed"])
            self.assertEqual(0, report["missing_responses"])
            self.assertEqual(0, report["violation_count"])
            self.assertEqual(115, len(report["items"]))


if __name__ == "__main__":
    unittest.main()
