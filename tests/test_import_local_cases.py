"""Import local real-task cases as drafts, never as completed runs."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ovo_eval import owner_workflow
from scripts import import_local_cases


class ImportLocalCasesTest(unittest.TestCase):
    def _fixture(self, base: Path) -> tuple:
        artifact = base / "artifact.md"
        artifact.write_text("真实产物", encoding="utf-8")
        missing = base / "missing.md"
        registry = base / "cases.jsonl"
        rows = [
            {
                "case_id": "A-CASE-001",
                "product": "Askovo",
                "status": "delivered",
                "title": "真实任务",
                "goal": "用真实材料写一份可复核简报",
                "artifacts": [{"path": str(artifact), "kind": "report"}],
                "scene_case": {"acceptance": {"criteria": ["有来源", "可复核"]}},
            },
            {
                "case_id": "A-CASE-002",
                "product": "Askovo",
                "status": "delivered",
                "title": "缺产物",
                "goal": "没有现存产物",
                "artifacts": [{"path": str(missing), "kind": "report"}],
            },
            {
                "case_id": "X-CASE-003",
                "product": "Cross",
                "status": "delivered",
                "title": "跨产品",
                "goal": "不映射到单一产品臂",
                "artifacts": [{"path": str(artifact)}],
            },
        ]
        registry.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows),
                            encoding="utf-8")
        return registry, artifact

    def test_imports_only_drafts_with_existing_inputs(self):
        with tempfile.TemporaryDirectory(prefix="case-import-") as tmp:
            base = Path(tmp)
            registry, artifact = self._fixture(base)
            out = base / "owner"
            payload = import_local_cases.import_cases(
                registry=registry, out=out, family_root=base)
            document = json.loads(
                (out / "OW-A-CASE-001.json").read_text(encoding="utf-8"))
            self.assertEqual([], owner_workflow.validate(document))
            pointer_doc = json.loads(
                (out / "OW-A-CASE-002.json").read_text(encoding="utf-8"))
            pointer = json.loads(Path(
                pointer_doc["task"]["input_refs"][0]["path"]).read_text(encoding="utf-8"))
            self.assertEqual("A-CASE-002", pointer["case_id"])
            self.assertIn("不复制原始 prompt", pointer["note"])
            self.assertNotIn("sessions", json.dumps(pointer, ensure_ascii=False).lower())
        self.assertEqual(2, len(payload["imported"]))
        self.assertEqual(1, len(payload["skipped"]))
        self.assertEqual("draft", document["status"])
        self.assertEqual("askovo", document["product"])
        self.assertEqual("用真实材料写一份可复核简报", document["task"]["summary"])
        self.assertEqual("sha256:" + __import__("hashlib").sha256(
            "真实产物".encode("utf-8")).hexdigest(),
            document["task"]["input_refs"][0]["sha256"])
        self.assertEqual("NOT_RUN", document["arms"]["host_only"]["run_status"])
        self.assertEqual("pending", document["acceptance"]["status"])
        self.assertNotIn("raw_prompt", json.dumps(document, ensure_ascii=False).lower())

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory(prefix="case-import-dry-") as tmp:
            base = Path(tmp)
            registry, _ = self._fixture(base)
            out = base / "owner"
            payload = import_local_cases.import_cases(
                registry=registry, out=out, family_root=base, dry_run=True)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(2, len(payload["imported"]))
        self.assertFalse(out.exists())

    def test_rerun_does_not_overwrite_an_existing_draft(self):
        with tempfile.TemporaryDirectory(prefix="case-import-rerun-") as tmp:
            base = Path(tmp)
            registry, _ = self._fixture(base)
            out = base / "owner"
            import_local_cases.import_cases(registry=registry, out=out, family_root=base)
            payload = import_local_cases.import_cases(
                registry=registry, out=out, family_root=base)
        self.assertEqual(0, len(payload["imported"]))
        self.assertTrue(any(row["reason"] == "workflow already exists"
                            for row in payload["skipped"]))


if __name__ == "__main__":
    unittest.main()
