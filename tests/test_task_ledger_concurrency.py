"""Cross-process locking for the family task ledger.

POSIX uses ``flock``; Windows must use ``msvcrt.locking`` instead of silently
running without a lock. These tests run real child processes so the lock, the
temporary-file names and the event hash chain are exercised together.
"""
from __future__ import annotations

import multiprocessing
import os
import tempfile
import threading
import unittest
from pathlib import Path

from ovo_acceptance import task_ledger
from ovo_acceptance.task_ledger import TaskLedger, TaskLedgerError


def _contract(contract_id: str) -> dict:
    return {
        "schema": "ovo.task-contract/1",
        "contract_id": contract_id,
        "version": "1.0",
        "created_at": "2026-12-13T00:00:00Z",
        "owner": "roy",
        "product": "growovo",
        "goal": "验证跨进程任务账本",
        "inputs": [],
        "deliverables": [{
            "id": "d1",
            "description": "一份可检查的交付物",
            "acceptance_criteria": ["结论有证据引用"],
        }],
        "approved_by": "roy",
    }


def _create_worker(root: str, index: int) -> None:
    ledger = TaskLedger(root)
    ledger.create_task(_contract("task-concurrent-%03d" % index),
                       workspace_id="ws-a", idempotency_key="key-%03d" % index)


def _append_worker(root: str, task_id: str, count: int) -> None:
    ledger = TaskLedger(root)
    for index in range(count):
        ledger.add_note(task_id, "worker %s note %d" % (os.getpid(), index),
                        actor="system")


def _hold_lock_worker(root: str, acquired, release) -> None:
    with task_ledger._file_lock(Path(root)):
        acquired.set()
        release.wait(10)


class TaskLedgerConcurrencyTest(unittest.TestCase):
    def test_concurrent_processes_create_distinct_tasks_without_corruption(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory(prefix="task-ledger-concurrent-") as tmp:
            root = Path(tmp)
            processes = [context.Process(target=_create_worker, args=(str(root), index))
                         for index in range(4)]
            for process in processes:
                process.start()
            for process in processes:
                process.join(120)
                self.assertEqual(0, process.exitcode, "worker failed")

            ledger = TaskLedger(root)
            tasks = ledger.list_tasks()
            self.assertEqual(4, len(tasks))
            for task in tasks:
                report = ledger.verify(task["task_id"])
                self.assertTrue(report["ok"], report["errors"])

    def test_concurrent_appends_to_one_task_keep_the_hash_chain_valid(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory(prefix="task-ledger-append-") as tmp:
            root = Path(tmp)
            ledger = TaskLedger(root)
            state = ledger.create_task(_contract("task-append-001"), workspace_id="ws-a",
                                       idempotency_key="key-append")
            per_worker = 5
            workers = 3
            processes = [context.Process(
                target=_append_worker,
                args=(str(root), state["task_id"], per_worker),
            ) for _ in range(workers)]
            for process in processes:
                process.start()
            for process in processes:
                process.join(120)
                self.assertEqual(0, process.exitcode, "worker failed")

            report = ledger.verify(state["task_id"])
            self.assertTrue(report["ok"], report["errors"])
            # one task.created event plus every note, no lost or duplicated rows
            self.assertEqual(1 + workers * per_worker, report["events"])

    def test_lock_wait_times_out_with_an_explicit_error(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory(prefix="task-ledger-lock-") as tmp:
            root = Path(tmp)
            acquired = context.Event()
            release = context.Event()
            holder = context.Process(target=_hold_lock_worker,
                                     args=(str(root), acquired, release))
            holder.start()
            self.assertTrue(acquired.wait(15))
            try:
                with self.assertRaises(TaskLedgerError):
                    with task_ledger._file_lock(root, timeout=0.1):
                        pass
            finally:
                release.set()
                holder.join(15)

    def test_atomic_write_uses_unique_temporary_names_and_cleans_up(self):
        with tempfile.TemporaryDirectory(prefix="task-ledger-atomic-") as tmp:
            root = Path(tmp)
            target = root / "state.json"
            errors = []

            def write(payload: str) -> None:
                try:
                    task_ledger._atomic_write(target, payload)
                except Exception as exc:  # pragma: no cover - failure detail
                    errors.append(exc)

            threads = [threading.Thread(target=write, args=("payload-%d" % index,))
                       for index in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(30)
            self.assertEqual([], errors)
            self.assertTrue(target.read_text(encoding="utf-8").startswith("payload-"))
            leftovers = [path.name for path in root.glob("*.tmp")]
            self.assertEqual([], leftovers)


if __name__ == "__main__":
    unittest.main()
