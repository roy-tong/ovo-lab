"""The blind-review engine lives in ovo-lab and starts at not_run."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ovo_eval import blind_review


class BlindReviewSurfaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.candidate = self.root / "candidate.md"
        self.candidate.write_text("candidate with private origin", encoding="utf-8")
        self.blinded = self.root / "blinded.md"
        self.blinded.write_text("blinded candidate", encoding="utf-8")
        self.run = self.root / "run"

    def tearDown(self):
        self.tmp.cleanup()

    def test_prepare_and_report_share_one_core(self):
        prepared = blind_review.prepare(
            [{"path": str(self.candidate), "review_path": str(self.blinded)}],
            str(self.run), visual_required=False,
        )
        self.assertEqual("not_run", prepared["result"])
        reported = blind_review.report(self.run)
        self.assertEqual(prepared["run_id"], reported["run_id"])
        self.assertEqual("not_run", reported["result"])

    def test_separate_blinded_rendition_is_required(self):
        with self.assertRaisesRegex(ValueError, "separate"):
            blind_review.prepare(
                [{"path": str(self.candidate), "review_path": str(self.candidate)}],
                str(self.run), visual_required=False,
            )


if __name__ == "__main__":
    unittest.main()
