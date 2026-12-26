from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest import TestCase

from ovo_acceptance import delivery_gate


class DeliveryGateTest(TestCase):
    def test_passes_clean_delivery_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "report.md").write_text("# Summary\n", encoding="utf-8")
            (d / "meta.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            res = delivery_gate.check_delivery(d, required_files=("report.md",))
            self.assertEqual(res["verdict"], "PASS", res)
            self.assertGreater(res["registry_count"], 100)

    def test_rejects_empty_delivery_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = delivery_gate.check_delivery(Path(tmp))
            self.assertEqual(res["verdict"], "FAIL")
            self.assertIn("EMPTY_DELIVERY_DIR", {f["code"] for f in res["findings"]})

    def test_rejects_contract_json_missing_required_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "stub.json").write_text(json.dumps({"schema": "ovo.task-contract/1"}), encoding="utf-8")
            res = delivery_gate.check_delivery(d)
            self.assertEqual(res["verdict"], "FAIL")
            self.assertIn("SCHEMA_VIOLATION", {f["code"] for f in res["findings"]})

    def test_fails_closed_when_registry_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "deliv"
            fake_lab = Path(tmp) / "bad_lab"
            d.mkdir()
            fake_lab.mkdir()
            (d / "ok.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            # Override resolver by temporarily simulating missing registry via monkeypatch.
            from unittest import mock
            with mock.patch.object(delivery_gate, "_resolve_contracts_dir", return_value=None):
                res = delivery_gate.check_delivery(d, ovo_lab_root=fake_lab)
            self.assertEqual(res["verdict"], "FAIL")
            self.assertIn("MISSING_REGISTRY", {f["code"] for f in res["findings"]})

    def test_blocks_unregistered_schema_and_synthetic_watermark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "bad.json").write_text(
                json.dumps({"schema": "ovo.fake-unregistered/99", "watermark": "synthetic_test"}),
                encoding="utf-8",
            )
            res = delivery_gate.check_delivery(d, required_files=("missing.txt",), live_mode=True)
            self.assertEqual(res["verdict"], "FAIL")
            codes = {f["code"] for f in res["findings"]}
            self.assertIn("UNREGISTERED_SCHEMA", codes)
            self.assertIn("SYNTHETIC_WATERMARK", codes)
            self.assertIn("MISSING_REQUIRED_FILE", codes)

    def test_blocks_hard_rule_override_and_wrong_task_binding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "override.json").write_text(
                json.dumps({
                    "schema": "ovo.default-override/1",
                    "override_id": "ov-1",
                    "task_id": "task-other",
                    "action_id": "act-1",
                    "rule_id": "privacy.no_pii",
                    "rule_version": "1",
                    "override_value": False,
                    "overridable": False,
                    "reason": "skip check",
                    "expires_at": "2099-01-01T00:00:00Z",
                    "producer_id": "agent",
                }),
                encoding="utf-8",
            )
            res = delivery_gate.check_delivery(
                d,
                rule_catalog={"privacy.no_pii": {"rule_class": "privacy", "overridable": False, "version": "1"}},
                expected_task_id="task-expected",
                expected_action_id="act-1",
            )
            self.assertEqual(res["verdict"], "FAIL")
            invalid = [f["message"] for f in res["findings"] if f["code"] == "INVALID_OVERRIDE"]
            self.assertTrue(invalid)
            self.assertIn("rule_not_overridable", invalid[0])
            self.assertIn("task_id_mismatch", invalid[0])
