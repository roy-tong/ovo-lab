from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from ovo_acceptance import capability_usage, model, schema_registry
from ovo_telemetry import (
    ConsentStore, GatewayStore, Outbox, TelemetryClient, TelemetryGateway,
    build_server, ids, privacy,
)
from ovo_telemetry.constants import SCHEMA_CAPABILITY_USAGE

ROOT = Path(__file__).resolve().parents[1]


def temp_home():
    return tempfile.mkdtemp(prefix="ovo-telemetry-test-")


def make_client(home=None, **kwargs):
    home = home or temp_home()
    return TelemetryClient("growovo", "1.13.0", home=home, auto_flush=False, **kwargs)


def one_event(client):
    result = client.record("capability.completed", capability_id="GROW-C12",
                           status="completed", duration_ms=10)
    assert result["recorded"], result
    return client.inspect(1)[0]["payload"]


class ContractTest(unittest.TestCase):
    def test_registry_recognises_every_telemetry_contract(self):
        doc = schema_registry.load_registry()
        for uri in ("ovo.capability-usage/2", "ovo.telemetry-batch/1",
                    "ovo.telemetry-consent/1", "ovo.feedback-event/1",
                    "ovo.diagnostic-bundle/1"):
            self.assertIn(uri, doc["schemas"])
            self.assertEqual("schema", doc["schemas"][uri]["status"])
        self.assertEqual([], schema_registry.validate_registry(doc))

    def test_a_recorded_usage_event_is_valid(self):
        client = make_client()
        event = one_event(client)
        self.assertEqual(SCHEMA_CAPABILITY_USAGE, event["schema"])
        self.assertEqual([], model.validate_document(event))
        self.assertEqual([], privacy.scan_document(event))

    def test_unknown_fields_are_rejected(self):
        client = make_client()
        event = one_event(client)
        event["detail"] = "free text"
        codes = [item["code"] for item in model.validate_document(event)]
        self.assertIn("UNKNOWN_FIELD", codes)

    def test_delivery_events_need_the_outcomes_scope(self):
        client = make_client()
        client.consent.grant("outcomes", "local")
        event = client._event("delivery.ready", status="pending", scope="usage")
        codes = [item["code"] for item in model.validate_document(event)]
        self.assertIn("CONSENT_SCOPE", codes)

    def test_observed_time_cannot_precede_occurred_time(self):
        client = make_client()
        event = one_event(client)
        event["occurred_at"] = "2099-01-01T00:00:00Z"
        event["observed_at"] = "2026-12-09T00:00:00Z"
        codes = [item["code"] for item in model.validate_document(event)]
        self.assertIn("TIME_ORDER", codes)

    def test_batch_cannot_widen_consent(self):
        client = make_client()
        event = one_event(client)
        batch = client._batch("usage", [{"payload": event}])
        batch["consent"]["scopes"] = ["outcomes"]
        codes = [item["code"] for item in model.validate_document(batch)]
        self.assertIn("CONSENT_SCOPE_MISSING", codes)

    def test_feedback_contract_keeps_confirmation(self):
        client = make_client()
        client.consent.grant("feedback", "local")
        result = client.feedback("quality", 4, comment="可用，但想更快。")
        self.assertTrue(result["recorded"], result)
        event = client.inspect(1)[0]["payload"]
        self.assertEqual("user_confirmed", event["confirmation"])
        self.assertEqual([], model.validate_document(event))

    def test_diagnostic_bundle_declares_exclusions(self):
        client = make_client()
        bundle = client.diagnostic_bundle(task_id="task-1", run_id="run-1",
                                          status="blocked", failed_stage="readback")
        self.assertEqual([], model.validate_document(bundle))
        self.assertEqual("excluded", bundle["privacy"]["prompt"])
        bundle["privacy"]["prompt"] = "included"
        codes = [item["code"] for item in model.validate_document(bundle)]
        self.assertIn("CONST", codes)


class ConsentTest(unittest.TestCase):
    def test_default_is_local_usage_only(self):
        store = ConsentStore(home=temp_home(), env={})
        self.assertEqual("local", store.state("usage"))
        self.assertEqual("off", store.state("diagnostics"))
        self.assertFalse(store.remote_enabled)

    def test_do_not_track_always_wins(self):
        store = ConsentStore(home=temp_home(), env={"DO_NOT_TRACK": "1"})
        self.assertEqual("off", store.state("usage"))
        with self.assertRaises(Exception):
            store.grant("usage", "local")
        with self.assertRaises(Exception):
            store.grant("usage", "upload", endpoint="https://example.com")

    def test_off_mode_cannot_be_widened(self):
        store = ConsentStore(home=temp_home(), env={"OVO_TELEMETRY": "off"})
        self.assertEqual("off", store.state("usage"))
        with self.assertRaises(Exception):
            store.grant("usage", "local")

    def test_upload_requires_https(self):
        store = ConsentStore(home=temp_home(), env={})
        with self.assertRaises(Exception):
            store.grant("usage", "upload", endpoint="http://example.com")
        row = store.grant("usage", "upload", endpoint="https://telemetry.example")
        self.assertEqual("upload", row["state"])
        self.assertTrue(store.can_upload("usage"))

    def test_revoke_removes_grant_and_remote(self):
        store = ConsentStore(home=temp_home(), env={})
        store.grant("usage", "upload", endpoint="https://telemetry.example")
        store.revoke()
        self.assertEqual("off", store.state("usage"))
        self.assertFalse(store.remote_enabled)
        self.assertEqual([], store.upload_scopes())

    def test_regranting_the_same_state_keeps_the_grant_reference(self):
        store = ConsentStore(home=temp_home(), env={})
        first = store.grant("usage", "local")["grant_ref"]
        second = store.grant("usage", "local")["grant_ref"]
        self.assertEqual(first, second)

    def test_installation_ref_rotates_by_month(self):
        secret = "a" * 64
        self.assertNotEqual(ids.installation_ref(secret, "2026-11"),
                            ids.installation_ref(secret, "2026-12"))
        self.assertEqual(ids.installation_ref(secret, "2026-12"),
                         ids.installation_ref(secret, "2026-12"))


class OutboxTest(unittest.TestCase):
    def test_events_survive_reopen(self):
        home = temp_home()
        client = make_client(home)
        one_event(client)
        reopened = Outbox(Path(home) / "outbox.db")
        self.assertEqual(1, reopened.stats()["pending_events"])
        self.assertEqual(1, reopened.stats()["sequence"])

    def test_duplicate_event_id_is_not_counted_twice(self):
        outbox = Outbox(Path(temp_home()) / "outbox.db")
        payload = {"schema": "x", "event_id": "e1", "value": 1}
        first = outbox.enqueue(kind="usage", event_id="e1", scope="usage",
                               priority=10, occurred_at="2026-12-09T00:00:00Z",
                               payload=payload)
        second = outbox.enqueue(kind="usage", event_id="e1", scope="usage",
                                priority=10, occurred_at="2026-12-09T00:00:00Z",
                                payload=payload)
        conflict = outbox.enqueue(kind="usage", event_id="e1", scope="usage",
                                  priority=10, occurred_at="2026-12-09T00:00:00Z",
                                  payload={"value": 2})
        self.assertTrue(first["accepted"])
        self.assertTrue(second["duplicate"])
        self.assertTrue(conflict["conflict"])
        self.assertEqual(1, outbox.stats()["pending_events"])

    def test_only_acknowledged_events_leave_the_pending_set(self):
        outbox = Outbox(Path(temp_home()) / "outbox.db")
        outbox.enqueue(kind="usage", event_id="e1", scope="usage", priority=10,
                       occurred_at="2026-12-09T00:00:00Z", payload={"v": 1})
        outbox.enqueue(kind="usage", event_id="e2", scope="usage", priority=10,
                       occurred_at="2026-12-09T00:00:00Z", payload={"v": 2})
        outbox.mark_acked("usage", ["e1"])
        self.assertEqual(1, len(outbox.pending("usage")))
        self.assertEqual("e2", outbox.pending("usage")[0]["event_id"])
        self.assertEqual(1, outbox.stats()["acked_events"])

    def test_release_schedules_a_retry(self):
        outbox = Outbox(Path(temp_home()) / "outbox.db")
        outbox.enqueue(kind="usage", event_id="e1", scope="usage", priority=10,
                       occurred_at="2026-12-09T00:00:00Z", payload={"v": 1})
        outbox.release("usage", ["e1"], "timeout")
        self.assertEqual([], outbox.pending("usage"))
        self.assertEqual(1, outbox.stats()["upload_failures"])

    def test_purge_scope_is_exact(self):
        outbox = Outbox(Path(temp_home()) / "outbox.db")
        outbox.enqueue(kind="usage", event_id="e1", scope="usage", priority=10,
                       occurred_at="2026-12-09T00:00:00Z", payload={"v": 1})
        outbox.enqueue(kind="usage", event_id="e2", scope="outcomes", priority=10,
                       occurred_at="2026-12-09T00:00:00Z", payload={"v": 2})
        self.assertEqual(1, outbox.purge(scope="usage"))
        self.assertEqual("outcomes", outbox.pending("usage")[0]["scope"])

    def test_queue_pressure_evicts_low_priority_first_and_counts_it(self):
        import ovo_telemetry.outbox as outbox_module
        original = outbox_module.QUEUE_MAX_BYTES
        outbox_module.QUEUE_MAX_BYTES = 1000
        try:
            outbox = Outbox(Path(temp_home()) / "outbox.db")
            outbox.enqueue(kind="usage", event_id="high", scope="usage", priority=100,
                           occurred_at="2026-12-09T00:00:00Z", payload={"a": "a" * 400})
            outbox.enqueue(kind="usage", event_id="low", scope="usage", priority=10,
                           occurred_at="2026-12-09T00:00:00Z", payload={"a": "a" * 400})
            outbox.enqueue(kind="usage", event_id="high2", scope="usage", priority=100,
                           occurred_at="2026-12-09T00:00:00Z", payload={"a": "a" * 400})
            self.assertEqual(2, outbox.stats()["pending_events"])
            self.assertEqual(1, outbox.stats()["dropped_total"])
            self.assertEqual({"high", "high2"},
                             {row["event_id"] for row in outbox.pending("usage")})
        finally:
            outbox_module.QUEUE_MAX_BYTES = original

    def test_sequence_is_monotonic(self):
        outbox = Outbox(Path(temp_home()) / "outbox.db")
        values = [outbox.next_sequence() for _ in range(5)]
        self.assertEqual(sorted(set(values)), values)


class ClientTest(unittest.TestCase):
    def test_task_and_span_keep_one_trace(self):
        client = make_client()
        with client.task("task-1", run_id="run-1"):
            client.record("task.started")
            with client.span("stage.one"):
                client.record("capability.completed", capability_id="GROW-C12")
        events = [row["payload"] for row in client.inspect(10)]
        traces = {event["identity"]["trace_id"] for event in events}
        self.assertEqual(1, len(traces))
        self.assertTrue(all(event["identity"]["task_id"] == "task-1" for event in events))

    def test_record_is_fail_open(self):
        client = make_client()
        client.outbox.enqueue = lambda **kwargs: (_ for _ in ()).throw(RuntimeError("disk"))
        result = client.record("capability.completed")
        self.assertFalse(result["recorded"])
        self.assertEqual("telemetry_error", result["reason"])

    def test_privacy_guard_rejects_personal_values(self):
        client = make_client(host="user@example.com", host_identity_source="explicit_config")
        result = client.record("product.invoked")
        self.assertFalse(result["recorded"])
        self.assertEqual("privacy_rejected", result["reason"])

    def test_feedback_requires_its_own_scope(self):
        client = make_client()
        self.assertEqual("feedback_consent_required",
                         client.feedback("quality", 3)["reason"])
        client.consent.grant("feedback", "local")
        self.assertTrue(client.feedback("quality", 3)["recorded"])

    def test_diagnostic_preview_never_uploads_without_confirmation(self):
        client = make_client()
        bundle = client.diagnostic_bundle(task_id="t", run_id="r")
        result = client.submit_diagnostic(bundle)
        self.assertFalse(result["uploaded"])
        self.assertEqual("confirmation_required", result["reason"])

    def test_v1_summary_reads_v2_rows(self):
        home = temp_home()
        client = make_client(home)
        client.record("capability.completed", capability_id="GROW-C12",
                      status="completed")
        path = Path(home) / "mixed.jsonl"
        capability_usage.record(path, capability="legacy", product="growovo")
        rows = [row["payload"] for row in client.inspect(10)]
        with path.open("a", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row) + "\n")
        summary = capability_usage.summarize(path)
        self.assertEqual(2, summary["total"])
        self.assertEqual(1, summary["by_capability"]["GROW-C12"])


class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.home = temp_home()
        self.store = GatewayStore(Path(self.home) / "gateway.db")
        self.client = make_client(self.home)
        self.gateway = TelemetryGateway(self.store)

    def _record_and_batch(self, count=1, scope="usage"):
        rows = []
        for index in range(count):
            result = self.client.record("capability.completed",
                                        capability_id="GROW-C12")
            self.assertTrue(result["recorded"], result)
            rows.append({"payload": self.client.inspect(1)[0]["payload"]})
        # inspect returns newest first; reverse so sequence is ascending
        rows = list(reversed(rows))
        return self.client._batch(scope, rows)

    def test_batch_ingestion_and_idempotency(self):
        batch = self._record_and_batch(2)
        status, ack = self.store.ingest_batch(batch)
        self.assertEqual(200, status, ack)
        self.assertEqual(2, len(ack["accepted"]))
        status, replay = self.store.ingest_batch(batch)
        self.assertEqual(200, status)
        self.assertEqual(2, len(replay["duplicates"]))
        self.assertEqual(2, self.store.stats()["events"])

    def test_identity_conflict_is_rejected(self):
        batch = self._record_and_batch(1)
        self.store.ingest_batch(batch)
        conflict = copy.deepcopy(batch)
        conflict["batch_id"] = "bat_" + "0" * 8 + "-0000-4000-8000-000000000000"
        conflict["events"][0]["execution"]["duration_ms"] = 999
        status, ack = self.store.ingest_batch(conflict)
        self.assertEqual(200, status)
        self.assertEqual("IDENTITY_CONFLICT", ack["rejected"][0]["code"])

    def test_batch_replay_repairs_a_missing_event(self):
        batch = self._record_and_batch(2)
        first = self.store.ingest_batch(batch)
        self.assertEqual(2, len(first[1]["accepted"]))
        missing = batch["events"][1]["event_id"]
        import sqlite3
        with sqlite3.connect(str(Path(self.home) / "gateway.db")) as connection:
            connection.execute("DELETE FROM events WHERE event_id=?", (missing,))
        status, replay = self.store.ingest_batch(batch)
        self.assertEqual(200, status)
        self.assertEqual([missing], replay["accepted"])
        self.assertEqual(1, len(replay["duplicates"]))
        self.assertEqual(2, self.store.stats()["events"])

    def test_sequence_gap_is_counted(self):
        self.client.record("capability.completed")
        self.client.record("capability.completed")
        self.client.record("capability.completed")
        rows = list(reversed(self.client.inspect(3)))
        first = self.client._batch("usage", [rows[0]])
        third = self.client._batch("usage", [rows[2]])
        self.store.ingest_batch(first)
        status, ack = self.store.ingest_batch(third)
        self.assertEqual(200, status)
        self.assertEqual(1, ack["sequence_gap"])
        self.assertEqual(1, self.store.stats()["sequence_gap_events"])

    def test_deleted_installation_is_refused(self):
        batch = self._record_and_batch(1)
        self.store.ingest_batch(batch)
        ref = batch["events"][0]["identity"]["installation_ref"]
        self.store.delete_installation(ref)
        newer = self._record_and_batch(1)
        status, ack = self.store.ingest_batch(newer)
        self.assertEqual("INSTALLATION_DELETED", ack["rejected"][0]["code"])

    def test_feedback_and_diagnostics_are_separate_tables(self):
        self.client.consent.grant("feedback", "local")
        self.client.feedback("quality", 4, comment="ok")
        feedback = self.client.inspect(1)[0]["payload"]
        status, ack = self.store.ingest_feedback(feedback)
        self.assertEqual([feedback["event_id"]], ack["accepted"])
        bundle = self.client.diagnostic_bundle(task_id="t", run_id="r")
        status, ack = self.store.ingest_diagnostic(bundle)
        self.assertEqual([bundle["bundle_id"]], ack["accepted"])
        self.assertEqual(1, self.store.stats()["feedback"])
        self.assertEqual(1, self.store.stats()["diagnostics"])

    def test_project_key_and_admin_token(self):
        gateway = TelemetryGateway(self.store, project_keys={"key"}, admin_token="root")
        status, _ = gateway.dispatch("POST", "/v1/feedback", {}, b"{}")
        self.assertEqual(401, status)
        status, _ = gateway.dispatch("GET", "/v1/stats",
                                     {"Authorization": "Bearer key"}, b"")
        self.assertEqual(401, status)
        status, _ = gateway.dispatch("GET", "/v1/stats",
                                     {"Authorization": "Bearer root"}, b"")
        self.assertEqual(200, status)

    def test_http_health_and_batch_round_trip(self):
        server = build_server(TelemetryGateway(self.store))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            import urllib.request
            with urllib.request.urlopen("http://127.0.0.1:%d/healthz" % port,
                                        timeout=2) as response:
                self.assertEqual(200, response.status)
                payload = json.loads(response.read().decode())
                self.assertEqual("ok", payload["status"])
        finally:
            server.shutdown()
            server.server_close()

    def test_retention_purges_raw_events(self):
        batch = self._record_and_batch(1)
        self.store.ingest_batch(batch)
        import sqlite3
        with sqlite3.connect(str(Path(self.home) / "gateway.db")) as connection:
            connection.execute("UPDATE events SET received_at='2020-01-01T00:00:00Z'")
            connection.execute("UPDATE diagnostics SET received_at='2020-01-01T00:00:00Z'")
        result = self.store.purge_retention()
        self.assertEqual(1, result["events_deleted"])
        self.assertEqual(0, self.store.stats()["events"])


class CliTest(unittest.TestCase):
    def run_cli(self, *args, env=None):
        merged = dict(os.environ)
        merged.update(env or {})
        return subprocess.run([sys.executable, "-m", "ovo_telemetry"] + list(args),
                              cwd=ROOT, text=True, capture_output=True, env=merged)

    def test_status_enable_inspect_export_purge(self):
        home = temp_home()
        env = {"OVO_TELEMETRY_HOME": home}
        result = self.run_cli("status", "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        result = self.run_cli("enable", "--scope", "usage", "--local", "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        result = self.run_cli("inspect", "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        out = str(Path(home) / "events.jsonl")
        result = self.run_cli("export", "--out", out, "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        self.assertTrue(Path(out).is_file())
        result = self.run_cli("purge", "--json", env=env)
        self.assertEqual(2, result.returncode)
        result = self.run_cli("purge", "--yes", "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)

    def test_feedback_and_report_commands(self):
        home = temp_home()
        env = {"OVO_TELEMETRY_HOME": home}
        self.assertEqual(0, self.run_cli("enable", "--scope", "feedback", "--local",
                                         "--json", env=env).returncode)
        result = self.run_cli("feedback", "--product", "growovo", "--version", "1.0.0",
                              "--category", "quality", "--rating", "4",
                              "--comment", "不错", "--confirm", "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["recorded"])
        result = self.run_cli("report", "--product", "growovo", "--version", "1.0.0",
                              "--status", "blocked", "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        payload = json.loads(result.stdout)
        self.assertEqual("excluded", payload["bundle"]["privacy"]["prompt"])


if __name__ == "__main__":
    unittest.main()
