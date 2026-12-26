from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ovo_eval.schema_audit import audit_deliverable_schemas

ROOT = Path(__file__).resolve().parents[1]


class SchemaAuditTest(unittest.TestCase):
    def test_unregistered_schema_is_rejected_and_omitted_schema_is_allowed(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "deliverables").mkdir()
            (ws / "deliverables/a.json").write_text(json.dumps({"schema": "ovo.answer/1"}), encoding="utf-8")
            self.assertFalse(audit_deliverable_schemas(ws, ROOT)["ok"])
            (ws / "deliverables/a.json").write_text(json.dumps({"answer": 1}), encoding="utf-8")
            self.assertTrue(audit_deliverable_schemas(ws, ROOT)["ok"])


if __name__ == "__main__":
    unittest.main()
