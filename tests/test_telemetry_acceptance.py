from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

from ovo_telemetry import GatewayStore, TelemetryClient, TelemetryGateway

ROOT = Path(__file__).resolve().parents[1]


def home():
    return tempfile.mkdtemp(prefix="ovo-acceptance-")


class FakeTransport:
    endpoint = "https://telemetry.example"
    timeout = 1.0

    def __init__(self, status=200, body=None):
        self.status = status
        self.body = body or {"accepted": "all"}

    def post_with_headers(self, path, payload):
        self.last_payload = payload
        if self.body.get("accepted") == "all":
            return self.status, {"accepted": [e["event_id"] for e in payload.get("events", [])]}, {}
        return self.status, self.body, {}


class IsolationAcceptance(unittest.TestCase):
    def test_multi_001_two_products_never_share_a_batch(self):
        root = home()
        askovo = TelemetryClient("askovo", "2.35.0", home=root, auto_flush=False)
        growovo = TelemetryClient("growovo", "1.15.0", home=root, auto_flush=False)
        askovo.record("capability.completed")
        growovo.consent.grant("usage", "upload", endpoint="https://telemetry.example")
        growovo.record("capability.completed")
        fake = FakeTransport()
        growovo.transport = fake
        growovo.flush(timeout=1)
        self.assertEqual("growovo", fake.last_payload["product"])
        self.assertTrue(fake.last_payload["events"])
        self.assertTrue(all(e["product"]["name"] == "growovo"
                            for e in fake.last_payload["events"]))
        self.assertEqual(1, askovo.outbox.stats(product="askovo")["pending_events"])


class ConsentAcceptance(unittest.TestCase):
    def test_consent_001_and_002_revocation_stops_old_process(self):
        root = home()
        holder = TelemetryClient("vidovo", "1.9.0", home=root, auto_flush=False)
        holder.record("job.started", status="pending")
        other = TelemetryClient("vidovo", "1.9.0", home=root, auto_flush=False)
        other.consent.revoke("usage")
        self.assertEqual("scope_off", holder.record("job.started")["reason"])
        self.assertEqual(0, holder.outbox.stats(product="vidovo")["pending_events"])


class PrivacyAcceptance(unittest.TestCase):
    def test_privacy_001_sensitive_comment_needs_acknowledgement(self):
        client = TelemetryClient("growovo", "1.15.0", home=home(), auto_flush=False)
        client.consent.grant("feedback", "local")
        self.assertEqual("sensitive_comment",
                         client.feedback("quality", 4, comment="a@b.com")["reason"])

    def test_privacy_002_diagnostic_tamper_is_refused(self):
        client = TelemetryClient("vidovo", "1.9.0", home=home(), auto_flush=False)
        client.consent.grant("diagnostics", "upload", endpoint="https://telemetry.example")
        client.transport = FakeTransport()
        bundle = client.diagnostic_bundle(task_id="t", run_id="r")
        tampered = dict(bundle, checks=[{"name": "changed", "status": "pass",
                                         "detail_code": None}])
        self.assertEqual("bundle_modified",
                         client.submit_diagnostic(tampered, confirm=True,
                                                  preview_sha256=bundle["content_sha256"])["reason"])


class GatewayAcceptance(unittest.TestCase):
    def setUp(self):
        self.store = GatewayStore(Path(home()) / "gateway.db")

    def test_gateway_001_and_002_fail_closed(self):
        gateway = TelemetryGateway(self.store)
        self.assertEqual(503, gateway.dispatch("POST", "/v1/feedback", {}, b"{}")[0])
        self.assertEqual(503, gateway.dispatch("GET", "/v1/stats", {}, b"")[0])

    def test_gateway_rate_limit_is_durable(self):
        self.assertTrue(self.store.rate_hit("key", 2))
        self.assertTrue(self.store.rate_hit("key", 2))
        self.assertFalse(self.store.rate_hit("key", 2))


class TransportAcceptance(unittest.TestCase):
    def test_transport_001_env_cannot_downgrade(self):
        root = home()
        consent = __import__("ovo_telemetry").ConsentStore(
            home=root, env={"OVO_TELEMETRY_ALLOW_INSECURE": "1"})
        consent.grant("usage", "upload", endpoint="https://telemetry.example")
        downgraded = __import__("ovo_telemetry").ConsentStore(
            home=root, env={"OVO_TELEMETRY_ENDPOINT": "http://telemetry.example"})
        self.assertFalse(downgraded.can_upload("usage"))


class OutboxAcceptance(unittest.TestCase):
    def test_outbox_003_permanent_error_goes_to_dlq(self):
        client = TelemetryClient("growovo", "1.15.0", home=home(), auto_flush=False)
        client.consent.grant("usage", "upload", endpoint="https://telemetry.example")
        client.record("capability.completed")
        client.transport = FakeTransport(status=422, body={"error": "bad"})
        client.flush(timeout=1)
        self.assertEqual(1, client.outbox.stats(product="growovo")["dead_events"])

    def test_retention_001_expired_pending_moves_to_dead(self):
        client = TelemetryClient("growovo", "1.15.0", home=home(), auto_flush=False)
        client.record("capability.completed")
        connection = client.outbox._connect()
        with connection:
            connection.execute("UPDATE events SET created_at=0 WHERE product='growovo'")
        self.assertEqual(1, client.outbox.retention_sweep()["pending_expired"])


class TraceAcceptance(unittest.TestCase):
    def test_trace_001_parallel_tasks_get_distinct_traces(self):
        client = TelemetryClient("growovo", "1.15.0", home=home(), auto_flush=False)
        traces = []

        def work(name):
            with client.task(name):
                result = client.record("capability.completed")
            row = [r for r in client.inspect(20) if r["event_id"] == result["event_id"]][0]
            traces.append(row["payload"]["identity"]["trace_id"])

        threads = [threading.Thread(target=work, args=("task-%d" % i,)) for i in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(2, len(set(traces)))


class VerovoAcceptance(unittest.TestCase):
    def test_verovo_001_attempt_identity_and_cost_stay_explicit(self):
        try:
            from pathlib import Path as _Path
            import sys
            family = _Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent)
            verovo = family / "Verovo" / "代码仓库" / "healthcheck"
            if not verovo.is_dir():
                self.skipTest("Verovo checkout not present")
            sys.path.insert(0, str(verovo))
            from verovo_healthcheck import ovo_telemetry_adapter as adapter
        except Exception:
            self.skipTest("Verovo adapter not importable")
        event = {
            "schema": "ovo.capability-usage/2",
            "event_id": "11111111-1111-4111-8111-111111111111",
            "event_type": "capability.completed",
            "occurred_at": "2026-12-10T00:00:00Z",
            "observed_at": "2026-12-10T00:00:01Z",
            "product": {"name": "growovo", "version": "1.15.0"},
            "capability_id": "GROW-C12", "scenario_id": "G-S07",
            "identity": {"installation_ref": "ir_" + "a" * 32, "session_id": "ses_xxxx",
                         "invocation_id": "inv_xxxx", "task_id": "t1", "run_id": "r1",
                         "trace_id": "b" * 32, "span_id": "c" * 16, "parent_span_id": None},
            "runtime": {"entrypoint": "mcp", "transport": "stdio", "host": "codex",
                        "host_version": "unknown", "host_identity_source": "mcp_client_info",
                        "host_identity_strength": "declared", "os": "macOS", "architecture": "arm64"},
            "execution": {"status": "completed", "duration_ms": 12, "retry_count": 1,
                          "fallback_code": None, "error_code": None,
                          "error_fingerprint": None, "product_status": "committed"},
            "collection": {"source_instance_id": "si_" + "d" * 32, "source_sequence": 1,
                           "sequence_epoch": "2026-12", "dropped_since_last_report": 0},
            "consent": {"grant_ref": "consent_xxxx", "scope": "usage", "policy_version": "1"},
        }
        observed = adapter.from_capability_usage(event)
        self.assertTrue(observed["external_ids"]["attempt_id"].startswith("attempt_"))
        self.assertIsNone(observed["cost"])
        self.assertTrue(observed["unknown_cost"])
        self.assertEqual(12, observed["duration_ms"])
        self.assertEqual(1, observed["retry_count"])


class HostAcceptance(unittest.TestCase):
    def test_host_001_and_002_require_explicit_host_run(self):
        if os.environ.get("OVO_HOST_TEST") != "1":
            self.skipTest("real WorkBuddy/PersonalAI hosts are not available in this environment")


if __name__ == "__main__":
    unittest.main()
