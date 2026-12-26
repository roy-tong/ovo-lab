from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ovo_eval import graders


class RecordIdGraderPunctuationTest(unittest.TestCase):
    def _run(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "corpus.jsonl").write_text(
                "\n".join(json.dumps({"record_id": rid}) for rid in ("hn:41132985", "hn:41132986", "hn:41132987", "cjk:github:101138315")) + "\n",
                encoding="utf-8",
            )
            (ws / "answer.md").write_text(text, encoding="utf-8")
            check = {"check_id": "ids", "type": "text_record_ids_in_corpus",
                     "path": "answer.md", "corpus_path": "corpus.jsonl", "min_ids": 1}
            return graders.run_check(check, ws)

    def test_markdown_wrappers_are_not_part_of_ids(self):
        result = self._run("结论引用 `hn:41132985`、**hn:41132986**：——（hn:41132987）以及 `cjk:github:101138315`。")
        self.assertEqual("PASS", result["status"], result)

    def test_cjk_brackets_fullwidth_colons_and_punctuation_boundaries(self):
        for text in (
            "引用 hn:41132985】以及【hn:41132986】",
            "引用 hn:41132985：说明，另见 hn:41132986。",
            '"hn:41132985" 《hn:41132986》 hn:41132987',
        ):
            result = self._run(text)
            self.assertEqual("PASS", result["status"], result)
        fabricated = self._run("引用 hn:41132985x、hn:41132985/abc 或 hn:99999999")
        self.assertEqual("FAIL", fabricated["status"], fabricated)

    def test_fabricated_id_is_still_caught(self):
        result = self._run("引用 `hn:41132985` 以及不存在的 hn:99999999。")
        self.assertEqual("FAIL", result["status"], result)
        self.assertIn("hn:99999999", result["detail"])


if __name__ == "__main__":
    unittest.main()
