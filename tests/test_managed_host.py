"""Unit tests for ovo_acceptance.managed_host (OVO-06)."""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from ovo_acceptance import adapters, managed_host as mh, verdicts
from ovo_acceptance.task_ledger import TaskLedger


class ManagedHostTest(unittest.TestCase):
    def test_create_schedule_and_due_evaluation(self):
        t0 = datetime(2026, 12, 15, 0, 0, 0, tzinfo=timezone.utc)
        sched = mh.create_schedule(
            "task-watch-01",
            "askovo",
            interval_seconds=300,
            authorization_id="auth-001",
            authorization_expires_at=t0 + timedelta(hours=2),
            max_retries=3,
            now=t0,
        )
        self.assertEqual("ovo.managed-schedule/1", sched["schema"])
        self.assertEqual("active", sched["status"])
        self.assertFalse(sched["paused"])

        ev = mh.evaluate_due(sched, now=t0)
        self.assertTrue(ev["due"])
        self.assertEqual("PASS", ev["verdict"])
        self.assertFalse(ev["escalation_required"])
        self.assertEqual("%s:%d" % ("task-watch-01", ev["tick_window"]), ev["idempotency_key"])

    def test_fail_closed_on_authorization_expired_and_revoked(self):
        t0 = datetime(2026, 12, 15, 0, 0, 0, tzinfo=timezone.utc)
        sched = mh.create_schedule(
            "task-auth-exp",
            "growovo",
            interval_seconds=60,
            authorization_id="auth-exp",
            authorization_expires_at=t0 + timedelta(minutes=10),
            now=t0,
        )
        called = []
        receipt = mh.dispatch_tick(
            sched,
            lambda ctx: called.append(ctx),
            now=t0 + timedelta(minutes=15),
        )
        self.assertEqual([], called)
        self.assertEqual("ovo.host-dispatch/1", receipt["schema"])
        self.assertEqual("EXPIRED", receipt["verdict"])
        self.assertTrue(receipt["escalation_required"])
        self.assertEqual("authorization_expired", receipt["blocked_reason_code"])
        self.assertTrue(sched["paused"])
        self.assertEqual("paused", sched["status"])

        # Revoked authorization fails closed immediately even before expiry
        sched2 = mh.create_schedule(
            "task-auth-rev",
            "growovo",
            interval_seconds=60,
            authorization_id="auth-rev",
            authorization_expires_at=t0 + timedelta(hours=5),
            now=t0,
        )
        receipt2 = mh.dispatch_tick(
            sched2,
            lambda ctx: called.append(ctx),
            now=t0 + timedelta(minutes=1),
            authorization_revoked=True,
        )
        self.assertEqual([], called)
        self.assertEqual("BLOCKED", receipt2["verdict"])
        self.assertTrue(receipt2["escalation_required"])
        self.assertEqual("authorization_revoked", receipt2["blocked_reason_code"])
        self.assertTrue(sched2["paused"])

    def test_idempotency_prevents_duplicate_side_effects_in_same_window(self):
        t0 = datetime(2026, 12, 15, 1, 0, 0, tzinfo=timezone.utc)
        sched = mh.create_schedule("task-idem-01", "verovo", interval_seconds=300, now=t0)
        executions = []

        def runner(ctx):
            executions.append(ctx["idempotency_key"])
            return {"processed": 5}

        first = mh.dispatch_tick(sched, runner, now=t0)
        self.assertEqual("succeeded", first["status"])
        self.assertEqual("PASS", first["verdict"])
        self.assertFalse(first["duplicate_prevented"])
        self.assertEqual(1, len(executions))

        # Re-dispatching within the same tick window skips without calling runner_fn
        dup = mh.dispatch_tick(sched, runner, now=t0 + timedelta(seconds=30))
        self.assertEqual("skipped_duplicate", dup["status"])
        self.assertTrue(dup["duplicate_prevented"])
        self.assertEqual(1, len(executions))

        # Next interval window executes cleanly
        second = mh.dispatch_tick(sched, runner, now=t0 + timedelta(seconds=300))
        self.assertEqual("succeeded", second["status"])
        self.assertEqual(2, len(executions))

    def test_interruption_checkpoint_and_exact_resume_without_duplicates(self):
        t0 = datetime(2026, 12, 15, 2, 0, 0, tzinfo=timezone.utc)
        sched = mh.create_schedule("task-resume-01", "folovo", interval_seconds=600, now=t0)
        processed_items = []

        def resumable_runner(ctx):
            cp = ctx["checkpoint"]
            start_idx = int(cp["state"]["cursor"]) if cp else 0
            for idx in range(start_idx, 4):
                processed_items.append(idx)
                ctx["save_checkpoint"]("batch-%d" % idx, {"cursor": idx + 1})
                if idx == 1 and cp is None:
                    raise InterruptedError("host preemption after item 1")
            return {"done": True, "count": len(processed_items)}

        # Tick 1 interrupts cleanly mid-run after items 0 and 1
        r1 = mh.dispatch_tick(sched, resumable_runner, now=t0)
        self.assertEqual("interrupted", r1["status"])
        self.assertEqual("UNPROVEN", r1["verdict"])
        self.assertIn(r1["verdict"], verdicts.CANONICAL)
        self.assertIsNotNone(r1["resume_checkpoint"])
        self.assertEqual(2, r1["resume_checkpoint"]["state"]["cursor"])
        self.assertEqual([0, 1], processed_items)

        # Tick 2 resumes exactly from cursor=2 without re-processing 0 or 1
        r2 = mh.dispatch_tick(sched, resumable_runner, now=t0 + timedelta(seconds=20))
        self.assertEqual("succeeded", r2["status"])
        self.assertEqual("PASS", r2["verdict"])
        self.assertTrue(r2["resumed_from_checkpoint"])
        self.assertIsNone(r2["resume_checkpoint"])
        self.assertEqual([0, 1, 2, 3], processed_items)

        # A third call in the same window is deduplicated
        r3 = mh.dispatch_tick(sched, resumable_runner, now=t0 + timedelta(seconds=40))
        self.assertEqual("skipped_duplicate", r3["status"])
        self.assertEqual([0, 1, 2, 3], processed_items)

    def test_retry_budget_pauses_and_escalates(self):
        t0 = datetime(2026, 12, 15, 3, 0, 0, tzinfo=timezone.utc)
        sched = mh.create_schedule(
            "task-retry-01", "vidovo", interval_seconds=60, max_retries=2, now=t0
        )

        def failing_runner(_ctx):
            raise RuntimeError("transient network error")

        f1 = mh.dispatch_tick(sched, failing_runner, now=t0)
        self.assertEqual("failed", f1["status"])
        self.assertEqual("FAIL", f1["verdict"])
        self.assertFalse(f1["escalation_required"])
        self.assertFalse(sched["paused"])

        f2 = mh.dispatch_tick(sched, failing_runner, now=t0 + timedelta(seconds=60))
        self.assertEqual("failed", f2["status"])
        self.assertTrue(f2["escalation_required"])
        self.assertEqual("max_retries_exceeded", f2["blocked_reason_code"])
        self.assertTrue(sched["paused"])

    def test_optional_task_ledger_integration_records_checkpoint_and_resume(self):
        t0 = datetime(2026, 12, 15, 4, 0, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory(prefix="managed-host-ledger-") as tmp:
            ledger = TaskLedger(tmp)
            contract = adapters.delegated_task_record(
                task_id="task-ledger-sync-01",
                product="askovo",
                goal_type="watch",
                goal_ref="monitor-competitors",
                workspace_id="ws-1",
                requested_artifacts=["brief.md"],
                authorization_ref="auth-ledger-1",
            )
            ledger.create_task(contract, actor="host")
            ledger.transition("task-ledger-sync-01", "ready", actor="host")

            sched = mh.create_schedule(
                "task-ledger-sync-01",
                "askovo",
                interval_seconds=300,
                authorization_id="auth-ledger-1",
                now=t0,
            )

            def step_runner(ctx):
                if ctx["checkpoint"] is None:
                    ctx["save_checkpoint"]("fetch", {"page": 1})
                    raise InterruptedError("budget slice reached")
                return {"page": 2, "complete": True}

            first = mh.dispatch_tick(sched, step_runner, now=t0, ledger=ledger)
            self.assertEqual("interrupted", first["status"])
            self.assertTrue(first["ledger_run_id"])
            state_mid = ledger.get_task("task-ledger-sync-01")
            self.assertEqual("paused", state_mid["status"])
            self.assertEqual(1, len(state_mid["checkpoints"]))

            second = mh.dispatch_tick(
                sched, step_runner, now=t0 + timedelta(seconds=10), ledger=ledger
            )
            self.assertEqual("succeeded", second["status"])
            self.assertEqual(first["ledger_run_id"], second["ledger_run_id"])
            state_end = ledger.get_task("task-ledger-sync-01")
            self.assertEqual("succeeded", state_end["runs"][-1]["status"])


if __name__ == "__main__":
    unittest.main()
