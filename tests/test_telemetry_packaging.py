from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).resolve()

PROJECTS = {
    "askovo": "Askovo/pyproject.toml",
    "growovo": "Growovo/代码仓库/Growovo/pyproject.toml",
    "verovo": "Verovo/代码仓库/healthcheck/pyproject.toml",
    "folovo": "Folovo/pyproject.toml",
    "vidovo": "Vidovo/360-agent/pyproject.toml",
}


class PackagingTest(unittest.TestCase):
    def setUp(self):
        if not any((FAMILY / path).is_file() for path in PROJECTS.values()):
            self.skipTest("product repositories are not present")

    def test_every_product_declares_a_telemetry_extra(self):
        missing = []
        for product, relative in PROJECTS.items():
            path = FAMILY / relative
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            match = re.search(r"^telemetry\s*=\s*\[[^\]]*ovo-lab>=(\d+\.\d+\.\d+)",
                              text, re.MULTILINE)
            if not match or tuple(int(part) for part in match.group(1).split(".")) < (0, 17, 0):
                missing.append(product)
        self.assertEqual([], missing,
                         "these products lack telemetry = ['ovo-lab>=0.17.0']: %r" % missing)


if __name__ == "__main__":
    unittest.main()
