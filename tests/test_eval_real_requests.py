from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ovo_eval import graders

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
REQUESTS = BENCH / "datasets" / "real-requests" / "requests.jsonl"
CASES = BENCH / "cases"
CAPABILITIES = {row["capability_id"]: row["product"] for row in json.loads(
    (BENCH / "registry" / "capabilities.json").read_text(encoding="utf-8"))["capabilities"]
    if row["product"] in {"askovo", "growovo", "verovo", "folovo"}}


def _load_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


class RealRequestDatasetTest(unittest.TestCase):
    def setUp(self):
        self.requests = _load_jsonl(REQUESTS)
        self.by_capability = {}
        for row in self.requests:
            self.by_capability.setdefault((row["product"], row["capability"]), []).append(row)

    def test_every_request_has_need_input_and_expected_result(self):
        self.assertGreaterEqual(len(self.requests), 40)
        for row in self.requests:
            for key in ("user_need", "user_input", "expected_result",
                        "acceptance", "constraints", "source_ref"):
                self.assertTrue(str(row.get(key) or "").strip(),
                                "%s missing %s" % (row.get("request_id"), key))
            self.assertIn(row["source_type"],
                          {"private_case", "private_intent", "stackoverflow", "ask_hn"})

    def test_each_capability_in_the_four_product_corpus_has_a_real_request(self):
        for capability_id, product in CAPABILITIES.items():
            self.assertTrue(self.by_capability.get((product, capability_id)),
                            "missing request for %s" % capability_id)

    def test_capability_cases_are_backed_by_requests(self):
        request_ids = {row["request_id"] for row in self.requests}
        for path in CASES.glob("*-CASE-201/case.json"):
            doc = json.loads(path.read_text(encoding="utf-8"))
            request = json.loads((path.parent / "inputs" / "request.json").read_text(
                encoding="utf-8"))
            self.assertIn(request["request_id"], request_ids)
            self.assertEqual(doc["product"], request["product"])
            self.assertEqual(doc["scenario_id"][:4], doc["case_id"][:4])
            self.assertTrue((path.parent / "reference" / "expected.json").is_file())

    def test_private_prompt_does_not_leak_delivered_result(self):
        for path in CASES.glob("*-CASE-201"):
            expected = json.loads((path / "reference" / "expected.json").read_text(
                encoding="utf-8"))
            prompt = (path / "user_prompt.md").read_text(encoding="utf-8")
            delivered = expected.get("delivered_result") or ""
            if len(delivered) > 80:
                self.assertNotIn(delivered[:80], prompt,
                                 "%s leaks the delivered result" % path.name)

    def test_public_answer_is_hidden(self):
        for path in CASES.glob("*-CASE-201"):
            expected = json.loads((path / "reference" / "expected.json").read_text(
                encoding="utf-8"))
            if expected.get("source_type") not in ("stackoverflow", "ask_hn"):
                continue
            answer = expected.get("reference_answer") or ""
            prompt = (path / "user_prompt.md").read_text(encoding="utf-8")
            if len(answer) > 120:
                self.assertNotIn(answer[:120], prompt,
                                 "%s leaks the public answer" % path.name)


class TextCheckTest(unittest.TestCase):
    def test_text_max_chars(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            (workspace / "a.md").write_text("x" * 10, encoding="utf-8")
            check = {"check_id": "max", "type": "text_max_chars",
                     "path": "a.md", "maximum": 10}
            self.assertEqual("PASS", graders.run_check(check, workspace)["status"])
            check["maximum"] = 9
            self.assertEqual("FAIL", graders.run_check(check, workspace)["status"])


if __name__ == "__main__":
    unittest.main()
