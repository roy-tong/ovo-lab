from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from ovo_acceptance import task_ledger
from ovo_acceptance.task_ledger import TaskLedger


def contract(contract_id="task-demo-001", goal="验证统一任务账本"):
    return {
        "schema": "ovo.task-contract/1",
        "contract_id": contract_id,
        "version": "1.0",
        "created_at": "2026-12-09T00:00:00Z",
        "owner": "roy",
        "product": "growovo",
        "goal": goal,
        "inputs": [],
        "deliverables": [{
            "id": "d1",
            "description": "一份可检查的交付物",
            "acceptance_criteria": ["结论有证据引用"],
        }],
        "approved_by": "roy",
    }


def delegated(authorization="", task_id="delegated-001"):
    return {
        "schema": "ovo.delegated-task/1",
        "task_id": task_id,
        "product": "verovo",
        "business_owner": {"id": "owner-1", "authority": "CFO"},
        "delegator": {"type": "human", "client_id": "host-1"},
        "goal": {"type": "close-period", "definition_ref": "close-2026-11"},
        "scope": {"workspace_id": "ws-1", "account_refs": [], "period": "2026-11"},
        "budgets": {"max_external_actions": 0, "max_spend": 0, "currency": "USD"},
        "authorization_ref": authorization,
        "idempotency_key": "del-001",
        "requested_artifacts": ["close-report"],
        "acceptance": {"reviewer_ref": "owner-1", "criteria_ref": "close-criteria"},
    }


class TaskLedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ledger = TaskLedger(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_create_contract_starts_created_and_hash_chain_verifies(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        self.assertEqual("created", state["status"])
        self.assertEqual("task-demo-001", state["task_id"])
        self.assertEqual("growovo", state["product"])
        self.assertEqual("host", state["next_actor"])
        self.assertIn("ready", state["next_required_action"])
        events = self.ledger.events(state["task_id"])
        self.assertEqual(["task.created"], [event["type"] for event in events])
        self.assertEqual(1, events[0]["seq"])
        self.assertEqual(task_ledger.GENESIS_HASH, events[0]["prev_hash"])
        self.assertEqual(events[0]["hash"], state["last_event_hash"])
        self.assertTrue(self.ledger.verify(state["task_id"])["ok"])

    def test_idempotent_create_returns_same_task(self):
        first = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        second = self.ledger.create_task(contract(), workspace_id="ws-a",
                                         idempotency_key="key-1")
        self.assertEqual(first["task_id"], second["task_id"])
        self.assertEqual(1, len(list((self.root / "tasks").glob("*/state.json"))))
        again = self.ledger.create_task(contract(), workspace_id="other",
                                        idempotency_key="key-1")
        self.assertEqual(first["task_id"], again["task_id"])

    def test_same_idempotency_key_with_different_contract_conflicts(self):
        self.ledger.create_task(contract(), workspace_id="ws-a", idempotency_key="key-1")
        with self.assertRaises(task_ledger.TaskConflict):
            self.ledger.create_task(contract(goal="另一个目标"), workspace_id="ws-a",
                                    idempotency_key="key-1")

    def test_delegated_task_without_authorization_waits(self):
        state = self.ledger.create_task(delegated())
        self.assertEqual("awaiting_authorization", state["status"])
        self.assertEqual("AUTH_REQUIRED", state["blocked_reason_code"])
        self.assertEqual("user", state["next_actor"])
        with self.assertRaises(task_ledger.TaskTransitionError):
            self.ledger.start_run(state["task_id"])

    def test_delegated_task_with_authorization_starts_created(self):
        state = self.ledger.create_task(delegated(authorization="auth-123"))
        self.assertEqual("created", state["status"])
        self.assertEqual("auth-123", state["authorization_ref"])

    def test_invalid_transition_is_rejected(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        with self.assertRaises(task_ledger.TaskTransitionError):
            self.ledger.transition(state["task_id"], "delivered", actor="roy")

    def test_runs_are_separate_and_failures_are_not_overwritten(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        task_id = state["task_id"]
        self.ledger.transition(task_id, "ready", actor="roy")
        first = self.ledger.start_run(task_id)
        self.ledger.finish_run(first["run_id"], "failed", error="network timeout")
        state = self.ledger.get_task(task_id)
        self.assertEqual("failed", state["status"])
        self.assertEqual("failed", state["runs"][0]["status"])
        second = self.ledger.retry_task(task_id)
        self.assertEqual(2, second["attempt"])
        self.ledger.finish_run(second["run_id"], "succeeded")
        state = self.ledger.get_task(task_id)
        self.assertEqual(2, len(state["runs"]))
        self.assertEqual(["failed", "succeeded"],
                         [run["status"] for run in state["runs"]])
        self.assertEqual("running", state["status"])
        self.assertTrue(self.ledger.verify(task_id)["ok"])

    def test_run_idempotency_returns_same_run(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        first = self.ledger.start_run(state["task_id"], idempotency_key="run-key")
        second = self.ledger.start_run(state["task_id"], idempotency_key="run-key")
        self.assertEqual(first["run_id"], second["run_id"])
        self.assertEqual(1, len(self.ledger.get_task(state["task_id"])["runs"]))

    def test_checkpoint_and_resume_from_interrupted_run(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        task_id = state["task_id"]
        run = self.ledger.start_run(task_id)
        checkpoint = self.ledger.checkpoint(
            run["run_id"], "collect", data={"cursor": 3, "items": ["a", "b"]})
        self.assertIn("state_sha256", checkpoint)
        self.ledger.finish_run(run["run_id"], "interrupted")
        state = self.ledger.get_task(task_id)
        self.assertEqual("paused", state["status"])
        resumed = self.ledger.resume_run(run["run_id"])
        self.assertEqual(run["run_id"], resumed["run"]["run_id"])
        self.assertEqual(checkpoint["checkpoint_id"], resumed["checkpoint"]["checkpoint_id"])
        state = self.ledger.get_task(task_id)
        self.assertEqual("running", state["status"])
        self.assertEqual("running", state["runs"][0]["status"])
        self.assertTrue(any(event["type"] == "run.resumed"
                            for event in self.ledger.events(task_id)))
        self.assertTrue(self.ledger.verify(task_id)["ok"])

    def test_resume_without_checkpoint_is_rejected(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        run = self.ledger.start_run(state["task_id"])
        self.ledger.finish_run(run["run_id"], "interrupted")
        with self.assertRaises(task_ledger.TaskLedgerError):
            self.ledger.resume_run(run["run_id"])

    def test_human_gate_request_and_resolve(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        task_id = state["task_id"]
        run = self.ledger.start_run(task_id)
        self.ledger.request_human(task_id, "input", reason="缺少目标市场",
                                  required_action="补充目标市场")
        state = self.ledger.get_task(task_id)
        self.assertEqual("needs_input", state["status"])
        self.assertEqual("user", state["next_actor"])
        self.assertEqual("INPUT_REQUIRED", state["blocked_reason_code"])
        self.assertEqual("waiting_human", state["runs"][0]["status"])
        result = self.ledger.task_result(task_id)
        self.assertEqual("needs_decision", result["status"])
        self.assertTrue(result["user_decision_required"])
        with self.assertRaises(task_ledger.TaskTransitionError):
            self.ledger.start_run(task_id)
        self.ledger.resolve_human(task_id, decision="continue", actor="roy",
                                  note="补充完成")
        state = self.ledger.get_task(task_id)
        self.assertEqual("running", state["status"])
        self.assertEqual("running", state["runs"][0]["status"])
        self.assertTrue(any(event["type"] == "human.resolved"
                            for event in self.ledger.events(task_id)))

    def test_delivery_with_active_run_is_rejected(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        task_id = state["task_id"]
        self.ledger.start_run(task_id)
        with self.assertRaises(task_ledger.TaskTransitionError):
            self.ledger.transition(task_id, "delivered", actor="roy")

    def test_delivery_needs_acceptance_before_completed(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        task_id = state["task_id"]
        run = self.ledger.start_run(task_id)
        self.ledger.finish_run(run["run_id"], "succeeded")
        self.ledger.transition(task_id, "delivered", actor="roy")
        result = self.ledger.task_result(task_id)
        self.assertEqual("needs_decision", result["status"])
        self.assertTrue(any(item["code"] == "acceptance_pending"
                            for item in result["missing_conditions"]))
        self.ledger.record_acceptance(task_id, "accepted", decided_by="alice")
        result = self.ledger.task_result(task_id)
        self.assertEqual("completed", result["status"])
        self.assertFalse(result["user_decision_required"])
        self.ledger.record_settlement(task_id, amount=120, currency="USD",
                                      reference="inv-1")
        state = self.ledger.get_task(task_id)
        self.assertEqual("settled", state["settlement"]["status"])
        self.assertEqual("none", state["next_actor"])
        self.assertTrue(self.ledger.verify(task_id)["ok"])

    def test_rejected_delivery_returns_to_running(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        task_id = state["task_id"]
        run = self.ledger.start_run(task_id)
        self.ledger.finish_run(run["run_id"], "succeeded")
        self.ledger.transition(task_id, "delivered", actor="roy")
        self.ledger.record_acceptance(task_id, "rejected", decided_by="alice",
                                      notes="缺少证据")
        state = self.ledger.get_task(task_id)
        self.assertEqual("running", state["status"])
        self.assertEqual("rejected", state["acceptance"]["status"])
        self.assertTrue(self.ledger.verify(task_id)["ok"])

    def test_settlement_without_acceptance_is_rejected(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        task_id = state["task_id"]
        run = self.ledger.start_run(task_id)
        self.ledger.finish_run(run["run_id"], "succeeded")
        self.ledger.transition(task_id, "delivered", actor="roy")
        with self.assertRaises(task_ledger.TaskTransitionError):
            self.ledger.record_settlement(task_id, amount=10, currency="USD")

    def test_failed_and_cancelled_project_to_recovery_results(self):
        failed = self.ledger.create_task(contract("task-failed-001"), workspace_id="ws-a",
                                         idempotency_key="key-f")
        run = self.ledger.start_run(failed["task_id"])
        self.ledger.finish_run(run["run_id"], "failed", error="boom")
        result = self.ledger.task_result(failed["task_id"])
        self.assertEqual("unable_to_complete", result["status"])
        self.assertTrue(result["next_actions"])

        cancelled = self.ledger.create_task(contract("task-cancelled-001"),
                                            workspace_id="ws-a",
                                            idempotency_key="key-c")
        self.ledger.cancel_task(cancelled["task_id"], actor="roy", reason="scope changed")
        result = self.ledger.task_result(cancelled["task_id"])
        self.assertEqual("unable_to_complete", result["status"])
        self.assertTrue(result["next_actions"])

    def test_tampered_event_is_detected(self):
        state = self.ledger.create_task(contract(), workspace_id="ws-a",
                                        idempotency_key="key-1")
        path = self.root / "tasks" / state["task_id"] / "events.jsonl"
        row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        row["actor"] = "mallory"
        path.write_text(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n",
                        encoding="utf-8")
        result = self.ledger.verify(state["task_id"])
        self.assertFalse(result["ok"])
        self.assertTrue(result["errors"])

    def test_list_tasks_filters(self):
        self.ledger.create_task(contract("task-a-001"), workspace_id="ws-a",
                                idempotency_key="key-a")
        self.ledger.create_task(delegated(authorization="auth"), workspace_id="ws-b",
                                idempotency_key="key-b")
        rows = self.ledger.list_tasks(product="growovo")
        self.assertEqual(1, len(rows))
        self.assertEqual("task-a-001", rows[0]["task_id"])
        self.assertEqual(2, len(self.ledger.list_tasks()))

    def test_cli_create_status_result_and_verify(self):
        contract_path = self.root / "contract.json"
        contract_path.write_text(json.dumps(contract(), ensure_ascii=False, indent=2),
                                 encoding="utf-8")
        ledger_root = self.root / "ledger"
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = task_ledger.main([
                "--root", str(ledger_root), "create",
                "--contract", str(contract_path), "--workspace", "ws-cli",
                "--idempotency-key", "cli-key", "--json",
            ])
        self.assertEqual(0, code)
        created = json.loads(output.getvalue())
        task_id = created["task_id"]
        self.assertEqual("created", created["status"])

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = task_ledger.main(["--root", str(ledger_root), "result",
                                     task_id, "--json"])
        self.assertEqual(0, code)
        result = json.loads(output.getvalue())
        self.assertEqual("running", result["status"])
        self.assertEqual("ovo.task-result/1", result["schema"])

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = task_ledger.main(["--root", str(ledger_root), "verify",
                                     task_id, "--json"])
        self.assertEqual(0, code)
        self.assertTrue(json.loads(output.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
