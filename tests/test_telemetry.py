from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import threading
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ovo_acceptance import model, schema_registry
from ovo_eval import intake
from ovo_telemetry import (
    ConsentStore, GatewayStore, Outbox, TelemetryClient, TelemetryGateway,
    build_server, dashboard, privacy,
)
from ovo_telemetry import feedback as feedback_module
from ovo_telemetry.transport import HttpTransport

ROOT = Path(__file__).resolve().parents[1]


def temp_home():
    return tempfile.mkdtemp(prefix="ovo-telemetry-hardening-")


def make_client(product="growovo", version="1.15.0", home=None, **kwargs):
    return TelemetryClient(product, version, home=home or temp_home(),
                           auto_flush=False, **kwargs)


class FakeTransport:
    def __init__(self, status=200, body=None):
        self.endpoint = "https://telemetry.example"
        self.timeout = 1.0
        self.status = status
        self.body = body or {"accepted": []}
        self.calls = []

    def post_with_headers(self, path, payload):
        self.calls.append((path, payload))
        if self.body.get("accepted") == "all":
            accepted = [event["event_id"] for event in payload.get("events", [])]
            return self.status, {"accepted": accepted, "duplicates": [], "rejected": []}, {}
        return self.status, self.body, {}

    def post(self, path, payload):
        return self.post_with_headers(path, payload)[:2]


class SlowTransport(FakeTransport):
    def post_with_headers(self, path, payload):
        time.sleep(1.0)
        return super().post_with_headers(path, payload)


class ContractTest(unittest.TestCase):
    def test_telemetry_contracts_are_registered(self):
        doc = schema_registry.load_registry()
        for uri in ("ovo.capability-usage/2", "ovo.telemetry-batch/1",
                    "ovo.telemetry-consent/1", "ovo.feedback-event/1",
                    "ovo.diagnostic-bundle/1"):
            self.assertIn(uri, doc["schemas"])
        self.assertEqual([], schema_registry.validate_registry(doc))

    def test_consent_mirror_validates(self):
        client = make_client()
        self.assertEqual([], model.validate_document(client.consent.document(),
                                                      "telemetry_consent"))

    def test_record_schedules_auto_flush_without_blocking(self):
        client = TelemetryClient(
            "growovo", "1.15.0", home=temp_home(), auto_flush=False,
            transport=SlowTransport(body={"accepted": "all"}))
        client.consent.grant("usage", "upload", endpoint="https://telemetry.example")
        self.assertTrue(client.record("capability.completed")["recorded"])
        client._auto_flush = True
        client._last_flush = 0.0
        started = time.perf_counter()
        result = client.record("capability.completed")
        elapsed = time.perf_counter() - started
        self.assertTrue(result["recorded"])
        self.assertLess(elapsed, 0.5, "record() waited for the remote flush")
        for _ in range(200):
            if client._flush_thread is None:
                break
            time.sleep(0.01)
        self.assertIsNone(client._flush_thread)
        client.shutdown(flush_timeout=2)

    def test_attempt_context_pairs_start_and_end(self):
        client = make_client()
        with client.attempt("att_" + "a" * 24):
            first = client.record("capability.invoked")
            second = client.record("capability.completed")
        rows = [r for r in client.inspect(10)
                if r["event_id"] in (first["event_id"], second["event_id"])]
        self.assertEqual(2, len(rows))
        self.assertEqual(rows[0]["payload"]["identity"]["attempt_id"],
                         rows[1]["payload"]["identity"]["attempt_id"])

    def test_three_attempts_share_a_task_but_not_an_attempt(self):
        client = make_client()
        task_id = "task_" + "a" * 16
        attempts = ["att_" + char * 24 for char in ("a", "b", "c")]
        with client.task(task_id=task_id, run_id="run_" + "d" * 16):
            for index, attempt in enumerate(attempts):
                with client.attempt(attempt):
                    client.record("capability.invoked", capability_id="GROW-C12")
                    client.record("capability.failed" if index == 1
                                  else "capability.completed",
                                  capability_id="GROW-C12")
        rows = [row["payload"] for row in client.inspect(10)]
        self.assertEqual(6, len(rows))
        self.assertEqual({task_id}, {row["identity"]["task_id"] for row in rows})
        for index, attempt in enumerate(attempts):
            events = [row for row in rows if row["identity"]["attempt_id"] == attempt]
            self.assertEqual(2, len(events), "attempt %s was merged or split" % attempt)
            terminal = "capability.failed" if index == 1 else "capability.completed"
            self.assertEqual({"capability.invoked", terminal},
                             {row["event_type"] for row in events})
        self.assertEqual(3, len({row["identity"]["attempt_id"] for row in rows}))

    def test_a_usage_event_validates(self):
        client = make_client()
        result = client.record("capability.completed", capability_id="GROW-C12",
                               status="completed", duration_ms=5)
        self.assertTrue(result["recorded"], result)
        event = client.inspect(1)[0]["payload"]
        self.assertEqual([], model.validate_document(event))
        self.assertEqual([], privacy.scan_document(event))


class ProductIsolationTest(unittest.TestCase):
    def test_shared_database_keeps_products_separate(self):
        home = temp_home()
        askovo = make_client("askovo", "2.35.0", home)
        growovo = make_client("growovo", "1.15.0", home)
        self.assertTrue(askovo.record("capability.completed")["recorded"])
        self.assertTrue(growovo.record("capability.completed")["recorded"])
        self.assertEqual(1, askovo.outbox.stats(product="askovo")["pending_events"])
        self.assertEqual(1, growovo.outbox.stats(product="growovo")["pending_events"])
        pending = growovo.outbox.pending(product="growovo", kind="usage", scope="usage")
        self.assertEqual(1, len(pending))
        self.assertEqual("growovo", pending[0]["payload"]["product"]["name"])

    def test_flush_only_builds_one_product_batch(self):
        home = temp_home()
        askovo = make_client("askovo", "2.35.0", home)
        growovo = make_client("growovo", "1.15.0", home)
        askovo.record("capability.completed")
        growovo.consent.grant("usage", "upload", endpoint="https://telemetry.example")
        growovo.record("capability.completed")
        fake = FakeTransport(body={"accepted": "all"})
        growovo.transport = fake
        growovo.flush(timeout=1)
        self.assertEqual(1, len(fake.calls))
        batch = fake.calls[0][1]
        self.assertEqual("growovo", batch["product"])
        self.assertTrue(all(event["product"]["name"] == "growovo"
                            for event in batch["events"]))
        self.assertEqual(1, askovo.outbox.stats(product="askovo")["pending_events"])

    def test_source_stream_is_isolated_by_scope(self):
        client = make_client("growovo", "1.15.1")
        client.record("capability.completed")
        client.consent.grant("outcomes", "local")
        client.record("delivery.ready", status="pending")
        by_scope = {r["payload"]["consent"]["scope"]: r["payload"]["collection"]
                    for r in client.inspect(10)}
        self.assertNotEqual(by_scope["usage"]["source_instance_id"],
                            by_scope["outcomes"]["source_instance_id"])
        self.assertEqual(1, by_scope["usage"]["source_sequence"])
        self.assertEqual(1, by_scope["outcomes"]["source_sequence"])

    def test_sequences_are_per_product_and_scope(self):
        home = temp_home()
        askovo = make_client("askovo", "2.35.0", home)
        growovo = make_client("growovo", "1.15.0", home)
        askovo.record("capability.completed")
        growovo.record("capability.completed")
        askovo.consent.grant("outcomes", "local")
        askovo.record("delivery.ready", status="pending")
        self.assertEqual(1, askovo.inspect(1)[0]["payload"]["collection"]["source_sequence"])
        self.assertEqual(1, growovo.inspect(1)[0]["payload"]["collection"]["source_sequence"])
        outcomes = [row for row in askovo.inspect(5)
                    if row["payload"]["consent"]["scope"] == "outcomes"][0]
        self.assertEqual(1, outcomes["payload"]["collection"]["source_sequence"])


class ConsentAtomicityTest(unittest.TestCase):
    def test_revocation_from_another_process_stops_capture_and_purges(self):
        home = temp_home()
        holder = make_client("vidovo", "1.9.0", home)
        self.assertTrue(holder.record("job.started", status="pending")["recorded"])
        other = ConsentStore(home=home)
        other.revoke("usage")
        blocked = holder.record("job.started", status="pending")
        self.assertFalse(blocked["recorded"])
        self.assertEqual("scope_off", blocked["reason"])
        self.assertEqual(0, holder.outbox.stats(product="vidovo")["pending_events"])

    def test_stale_consent_revision_is_rejected(self):
        home = temp_home()
        outbox = Outbox(Path(home) / "outbox.db")
        store = ConsentStore(home=home, outbox=outbox)
        old_revision = store.revision("usage")
        store.grant("usage", "local")
        new_revision = store.revision("usage")
        self.assertNotEqual(old_revision, new_revision)
        result = outbox.enqueue(product="growovo", product_version="1.15.0",
                                kind="usage", event_id="e1", scope="usage",
                                priority=10, occurred_at="2026-12-10T00:00:00Z",
                                payload={"v": 1}, consent_revision=old_revision)
        self.assertEqual("consent_changed", result["status"])

    def test_org_enrollment_is_an_explicit_grant(self):
        home = temp_home()
        consent = ConsentStore(home=home, env={"OVO_TELEMETRY_ALLOW_INSECURE": "1"})
        result = consent.enroll_org("OVO Lab dogfood", "pilot-1",
                                    "http://127.0.0.1:9",
                                    ["usage", "outcomes", "diagnostics"])
        self.assertEqual("OVO Lab dogfood", result["organization"])
        self.assertTrue(consent.can_upload("usage"))
        self.assertTrue(consent.can_upload("outcomes"))
        self.assertEqual("off", consent.state("feedback"))
        doc = consent.document()
        self.assertEqual("OVO Lab dogfood", doc["organization"])
        self.assertEqual([], model.validate_document(doc, "telemetry_consent"))

    def test_org_enrollment_cannot_bypass_dnt(self):
        consent = ConsentStore(home=temp_home(), env={"DO_NOT_TRACK": "1"})
        with self.assertRaises(Exception):
            consent.enroll_org("OVO Lab", "pilot-1", "https://telemetry.example")

    def test_partner_config_enrolls_only_on_a_fresh_device(self):
        home = temp_home()
        from ovo_telemetry import partner
        doc = partner.build("Partner A", "pilot-1", "https://telemetry.example",
                            ["usage", "outcomes", "diagnostics"], 90, "partner-v1")
        partner.write(Path(home) / "partner.json", doc)
        consent = ConsentStore(home=home)
        self.assertEqual("Partner A", consent.partner()["organization"])
        self.assertTrue(consent.can_upload("usage"))
        self.assertEqual(90, consent.retention_days)
        consent.revoke()
        reopened = ConsentStore(home=home)
        self.assertEqual("off", reopened.state("usage"))
        self.assertFalse(reopened.can_upload("usage"))

    def test_partner_code_resolves_a_named_config(self):
        home = temp_home()
        from ovo_telemetry import partner
        doc = partner.build("ACME", "pilot-acme", "https://telemetry.example",
                            ["usage"], 30, "partner-v1", partner_code="ACME")
        partner.write(Path(home) / "partners" / "ACME.json", doc)
        consent = ConsentStore(home=home, env={"OVO_PARTNER_CODE": "ACME"})
        self.assertEqual("ACME", consent.partner()["organization"])
        self.assertEqual("ACME", consent.partner()["partner_code"])
        self.assertTrue(consent.can_upload("usage"))
        short = ConsentStore(home=home, env={"OVO_PARTNER": "ACME"})
        self.assertEqual("ACME", short.partner()["partner_code"])
        self.assertTrue(short.can_upload("usage"))

    def test_partner_config_cannot_override_dnt(self):
        home = temp_home()
        from ovo_telemetry import partner
        doc = partner.build("Partner A", "pilot-1", "https://telemetry.example",
                            ["usage"], 30, "partner-v1")
        partner.write(Path(home) / "partner.json", doc)
        consent = ConsentStore(home=home, env={"DO_NOT_TRACK": "1"})
        self.assertEqual("off", consent.state("usage"))
        self.assertFalse(consent.can_upload("usage"))

    def test_disable_is_atomic_and_clears_pending(self):
        home = temp_home()
        client = make_client("askovo", "2.35.0", home)
        client.record("capability.completed")
        result = client.consent.revoke("usage")
        self.assertGreaterEqual(result["pending_deleted"], 1)
        self.assertEqual("off", client.consent.state("usage"))


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.client = make_client("growovo", "1.15.0")
        self.client.consent.grant("feedback", "local")

    def test_agent_feedback_is_not_user_confirmed(self):
        result = self.client.feedback("quality", 4)
        self.assertTrue(result["recorded"], result)
        event = self.client.inspect(1)[0]["payload"]
        self.assertEqual("agent_reported", event["confirmation"])

    def test_user_confirmation_needs_a_token(self):
        result = self.client.feedback("quality", 4, confirmation="user_confirmed")
        self.assertEqual("confirmation_method_required", result["reason"])
        payload = {"product": "growovo", "category": "quality", "rating": 4,
                   "comment": "", "task_id": "", "run_id": ""}
        token = self.client.consent.feedback_token(payload)
        result = self.client.feedback("quality", 4, confirmation="user_confirmed",
                                      confirmation_method="tty_phrase",
                                      confirmation_token=token)
        self.assertTrue(result["recorded"], result)
        event = self.client.inspect(1)[0]["payload"]
        self.assertEqual("tty_phrase", event["confirmation_method"])
        self.assertEqual(64, len(event["confirmation_token_sha256"]))

    def test_feedback_duplicate_ack_is_accepted(self):
        fake = FakeTransport(status=200, body={"accepted": [], "duplicates": [
            "11111111-1111-4111-8111-111111111111"]})
        self.client.transport = fake
        self.client.consent.grant("feedback", "upload", endpoint="https://telemetry.example")
        result = self.client.feedback("quality", 4)
        self.assertTrue(result["recorded"], result)
        self.assertEqual(0, self.client.outbox.stats(product="growovo")["pending_events"])

    def test_sensitive_comment_is_always_blocked(self):
        result = self.client.feedback("quality", 4, comment="mail me at a@b.com")
        self.assertEqual("sensitive_comment", result["reason"])
        result = self.client.feedback("quality", 4, comment="mail me at a@b.com",
                                      allow_sensitive=True)
        self.assertEqual("sensitive_comment", result["reason"])


class PrivacyTest(unittest.TestCase):
    def test_opaque_confirmation_fields_are_not_scanned_as_pii(self):
        token = "13812345678" + "0" * 53
        self.assertEqual(64, len(token))
        doc = {"confirmation_token": token, "confirmation_nonce": "b" * 32,
               "confirmation_challenge_id": "ch_" + "a" * 32}
        self.assertEqual([], privacy.scan_document(doc))
        self.assertEqual([], privacy.scan_upload_payload(doc))

    def test_privacy_declaration_only_allows_excluded_literal(self):
        self.assertEqual([], privacy.scan_document({"privacy": {"prompt": "excluded"}}))
        self.assertTrue(privacy.scan_document({"privacy": {"prompt": "real prompt"}}))

    def test_personal_host_is_rejected(self):
        client = make_client("growovo", "1.15.0", host="user@example.com",
                             host_identity_source="explicit_config")
        result = client.record("product.invoked")
        self.assertFalse(result["recorded"])
        self.assertEqual("privacy_rejected", result["reason"])

    def test_diagnostic_requires_preview_hash(self):
        client = make_client("vidovo", "1.9.0")
        client.consent.grant("diagnostics", "upload", endpoint="https://telemetry.example")
        client.transport = FakeTransport()
        bundle = client.diagnostic_bundle(task_id="t", run_id="r")
        self.assertEqual("preview_hash_required",
                         client.submit_diagnostic(bundle, confirm=True)["reason"])

    def test_diagnostic_hash_binds_the_preview(self):
        client = make_client("vidovo", "1.9.0")
        client.consent.grant("diagnostics", "upload", endpoint="https://telemetry.example")
        client.transport = FakeTransport(body={"accepted": "all"})
        bundle = client.diagnostic_bundle(task_id="job-1", run_id="run-1",
                                          status="failed", failed_stage="render")
        self.assertEqual(64, len(bundle["content_sha256"]))
        tampered = dict(bundle)
        tampered["execution"] = dict(bundle["execution"], retry_count=9)
        result = client.submit_diagnostic(tampered, confirm=True,
                                          preview_sha256=bundle["content_sha256"])
        self.assertEqual("bundle_modified", result["reason"])

    def test_server_scans_feedback_and_events(self):
        store = GatewayStore(Path(temp_home()) / "gateway.db")
        gateway = TelemetryGateway(store, allow_anonymous=True)
        status, body = gateway.dispatch("POST", "/v1/feedback", {},
                                        json.dumps({
                                            "schema": "ovo.feedback-event/1",
                                            "event_id": "11111111-1111-4111-8111-111111111111",
                                            "occurred_at": "2026-12-10T00:00:00Z",
                                            "product": "growovo", "product_version": "1.15.0",
                                            "category": "quality", "rating": 4,
                                            "confirmation": "agent_reported",
                                            "identity": {
                                                "installation_ref": "ir_" + "a" * 32,
                                                "session_id": "ses_xxxx", "invocation_id": "inv_xxxx",
                                                "task_id": None, "run_id": None,
                                                "trace_id": "b" * 32},
                                            "context": {"scenario_id": None, "capability_id": None,
                                                        "error_code": None, "error_fingerprint": None,
                                                        "stage": None, "delivery_state": None},
                                            "comment": "contact a@b.com",
                                            "consent": {"grant_ref": "consent_xxxx",
                                                        "scope": "feedback", "policy_version": "1"},
                                        }).encode())
        self.assertEqual(422, status)
        self.assertEqual("SENSITIVE_CONTENT", body["error"])


class TransportTest(unittest.TestCase):
    def test_plain_http_is_refused_outside_explicit_loopback(self):
        with self.assertRaises(ValueError):
            HttpTransport("http://telemetry.example")
        transport = HttpTransport("http://127.0.0.1:9", allow_insecure=True)
        self.assertEqual("http://127.0.0.1:9", transport.endpoint)

    def test_endpoint_env_cannot_downgrade_a_grant(self):
        home = temp_home()
        consent = ConsentStore(home=home, env={"OVO_TELEMETRY_ALLOW_INSECURE": "1"})
        consent.grant("usage", "upload", endpoint="https://telemetry.example")
        self.assertTrue(consent.can_upload("usage"))
        changed = ConsentStore(home=home, env={
            "OVO_TELEMETRY_ENDPOINT": "http://telemetry.example"})
        self.assertFalse(changed.can_upload("usage"))


class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.store = GatewayStore(Path(temp_home()) / "gateway.db")

    def test_fail_closed_without_credentials(self):
        gateway = TelemetryGateway(self.store)
        self.assertEqual(503, gateway.dispatch("POST", "/v1/feedback", {}, b"{}")[0])
        self.assertEqual(503, gateway.dispatch("GET", "/v1/stats", {}, b"")[0])

    def test_anonymous_mode_is_explicit(self):
        gateway = TelemetryGateway(self.store, allow_anonymous=True)
        status, _ = gateway.dispatch("POST", "/v1/feedback", {}, b"{}")
        self.assertEqual(422, status)
        self.assertEqual(503, gateway.dispatch("GET", "/v1/stats", {}, b"")[0])

    def test_project_key_and_admin_are_separate(self):
        gateway = TelemetryGateway(self.store, project_keys={"k"}, admin_token="root")
        self.assertEqual(401, gateway.dispatch("POST", "/v1/feedback", {}, b"{}")[0])
        self.assertEqual(401, gateway.dispatch("GET", "/v1/stats",
                                               {"Authorization": "Bearer k"}, b"")[0])
        self.assertEqual(200, gateway.dispatch("GET", "/v1/stats",
                                               {"Authorization": "Bearer root"}, b"")[0])

    def test_sequence_gap_can_be_filled(self):
        client = make_client()
        client.record("capability.completed")
        client.record("capability.completed")
        client.record("capability.completed")
        rows = client.outbox.pending(product="growovo", kind="usage", scope="usage")
        first = client._batch("usage", [rows[0]])
        third = client._batch("usage", [rows[2]])
        second = client._batch("usage", [rows[1]])
        self.store.ingest_batch(first)
        status, ack = self.store.ingest_batch(third)
        self.assertEqual(1, ack["sequence_gap"])
        status, ack = self.store.ingest_batch(second)
        self.assertEqual(0, ack["sequence_gap"])
        self.assertEqual(0, self.store.stats()["sequence_gap_events"])

    def test_public_binding_requires_credentials(self):
        with self.assertRaises(ValueError):
            build_server(TelemetryGateway(self.store), host="0.0.0.0")
        with self.assertRaises(ValueError):
            build_server(TelemetryGateway(self.store, project_keys={"k"}),
                         host="0.0.0.0")
        with self.assertRaises(ValueError):
            build_server(TelemetryGateway(self.store, project_keys={"k"},
                                           admin_token="a", allow_anonymous=True),
                         host="0.0.0.0")

    def test_forged_sensitive_ack_is_still_rejected(self):
        gateway = TelemetryGateway(self.store, allow_anonymous=True)
        status, body = gateway.dispatch("POST", "/v1/feedback", {}, json.dumps({
            "schema": "ovo.feedback-event/1",
            "event_id": "11111111-1111-4111-8111-111111111111",
            "occurred_at": "2026-12-10T00:00:00Z",
            "product": "growovo", "product_version": "1.15.1",
            "category": "quality", "rating": 4, "confirmation": "agent_reported",
            "confirmation_evidence": "client_declared",
            "identity": {"installation_ref": "ir_" + "a" * 32,
                         "session_id": "ses_xxxx", "invocation_id": "inv_xxxx",
                         "task_id": None, "run_id": None, "trace_id": "b" * 32},
            "context": {"scenario_id": None, "capability_id": None, "error_code": None,
                        "error_fingerprint": None, "stage": None, "delivery_state": None},
            "comment": "call +8613812345678", "sensitive_acknowledged": True,
            "consent": {"grant_ref": "consent_xxxx", "scope": "feedback",
                        "policy_version": "1"},
        }).encode())
        self.assertEqual(422, status)
        self.assertEqual("SENSITIVE_CONTENT", body["error"])

    def test_diagnostic_duplicate_ack_and_hash(self):
        client = make_client("vidovo", "1.9.2")
        bundle = client.diagnostic_bundle(task_id="job-1", run_id="run-1",
                                          status="failed", failed_stage="render")
        status, body = self.store.ingest_diagnostic(bundle)
        self.assertEqual(200, status, body)
        status, body = self.store.ingest_diagnostic(bundle)
        self.assertEqual(200, status, body)
        self.assertEqual([], body["accepted"])
        self.assertEqual([bundle["bundle_id"]], body["duplicates"])
        tampered = dict(bundle)
        tampered["execution"] = dict(bundle["execution"], retry_count=7)
        status, body = self.store.ingest_diagnostic(tampered)
        self.assertEqual(422, status)
        self.assertEqual("CONTENT_HASH_MISMATCH", body["error"])

    def test_http_health_is_open(self):
        server = build_server(TelemetryGateway(self.store, allow_anonymous=True))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            import urllib.request
            with urllib.request.urlopen("http://127.0.0.1:%d/healthz" % port,
                                        timeout=2) as response:
                self.assertEqual(200, response.status)
        finally:
            server.shutdown()
            server.server_close()


class FeedbackChallengeTest(unittest.TestCase):
    def setUp(self):
        self.store = GatewayStore(Path(temp_home()) / "gateway.db")
        self.gateway = TelemetryGateway(self.store, allow_anonymous=True)
        self.server = build_server(self.gateway)
        self.port = self.server.server_address[1]
        self.endpoint = "http://127.0.0.1:%d" % self.port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.home = temp_home()
        self.client = TelemetryClient(
            "growovo", "1.15.2", home=self.home, auto_flush=False,
            env={"OVO_TELEMETRY_ALLOW_INSECURE": "1"},
            transport=HttpTransport(self.endpoint, allow_insecure=True))
        self.client.consent.grant("feedback", "upload", endpoint=self.endpoint)
        self.installation = self.client.consent.installation_ref()

    def tearDown(self):
        try:
            self.client.shutdown()
        finally:
            self.server.shutdown()
            self.server.server_close()

    def _rows(self, sql, args=()):
        with self.store._connect() as connection:
            return connection.execute(sql, args).fetchall()

    def _payload(self, event_id, ticket=None, token=None):
        payload = {
            "schema": "ovo.feedback-event/1",
            "event_id": event_id,
            "occurred_at": "2026-12-10T00:00:00Z",
            "product": "growovo",
            "product_version": "1.15.2",
            "category": "quality",
            "rating": 4,
            "confirmation": "user_confirmed",
            "confirmation_evidence": "server_verified",
            "confirmation_method": "tty_phrase",
            "identity": {
                "installation_ref": self.installation,
                "session_id": "ses_abcd",
                "invocation_id": "inv_abcd",
                "task_id": None,
                "run_id": None,
                "trace_id": "b" * 32,
            },
            "context": {"scenario_id": None, "capability_id": None,
                        "error_code": None, "error_fingerprint": None,
                        "stage": None, "delivery_state": None},
            "consent": {"grant_ref": "consent_xxxx", "scope": "feedback",
                        "policy_version": "1"},
        }
        if ticket is not None:
            payload["confirmation_challenge_id"] = ticket["challenge_id"]
            payload["confirmation_nonce"] = ticket["nonce"]
            payload["confirmation_token"] = token or feedback_module.confirmation_token(
                ticket["secret"], ticket["challenge_id"], ticket["nonce"],
                ticket["payload_sha256"])
        return payload

    def _dispatch(self, payload):
        return self.gateway.dispatch("POST", "/v1/feedback", {},
                                     json.dumps(payload).encode("utf-8"))

    def test_client_ticket_is_accepted_and_bound(self):
        ticket = self.client.request_feedback_challenge("quality", 4)
        self.assertTrue(ticket.get("ok"), ticket)
        result = self.client.feedback(
            "quality", 4, confirmation="user_confirmed",
            confirmation_method="tty_phrase", confirmation_ticket=ticket)
        self.assertTrue(result["recorded"], result)
        self.client.flush(timeout=2)
        rows = self._rows("SELECT payload FROM feedback")
        self.assertEqual(1, len(rows))
        event = json.loads(rows[0]["payload"])
        self.assertEqual("server_verified", event["confirmation_evidence"])
        self.assertEqual(ticket["challenge_id"], event["confirmation_challenge_id"])
        self.assertEqual(64, len(event["confirmation_token"]))

    def test_challenge_is_one_time(self):
        challenge = self.client.request_feedback_challenge("quality", 4)
        token = feedback_module.confirmation_token(
            challenge["secret"], challenge["challenge_id"], challenge["nonce"],
            challenge["payload_sha256"])
        first = self._payload(str(uuid.uuid4()), challenge, token)
        status, body = self._dispatch(first)
        self.assertEqual(200, status, body)
        second = self._payload(str(uuid.uuid4()), challenge, token)
        status, body = self._dispatch(second)
        self.assertEqual(422, status)
        self.assertEqual("CONFIRMATION_INVALID", body["error"])

    def test_forged_server_verified_is_rejected(self):
        forged = self._payload(str(uuid.uuid4()))
        forged["confirmation_challenge_id"] = "ch_" + "a" * 32
        forged["confirmation_nonce"] = "b" * 32
        forged["confirmation_token"] = "c" * 64
        status, body = self._dispatch(forged)
        self.assertEqual(422, status)
        self.assertEqual("CONFIRMATION_INVALID", body["error"])

    def test_client_declared_user_confirmation_is_downgraded(self):
        payload = self._payload(str(uuid.uuid4()))
        payload.pop("confirmation_evidence")
        payload["confirmation"] = "user_confirmed"
        status, body = self._dispatch(payload)
        self.assertEqual(200, status, body)
        rows = self._rows("SELECT payload FROM feedback")
        stored = json.loads(rows[0]["payload"])
        self.assertEqual("client_declared", stored["confirmation_evidence"])

    def test_independent_claim_is_downgraded(self):
        challenge = self.client.request_feedback_challenge("quality", 4)
        token = feedback_module.confirmation_token(
            challenge["secret"], challenge["challenge_id"], challenge["nonce"],
            challenge["payload_sha256"])
        payload = self._payload(str(uuid.uuid4()), challenge, token)
        payload["confirmation"] = "independently_verified"
        status, body = self._dispatch(payload)
        self.assertEqual(200, status, body)
        stored = json.loads(self._rows("SELECT payload FROM feedback")[0]["payload"])
        self.assertEqual("user_confirmed", stored["confirmation"])
        self.assertEqual("server_verified", stored["confirmation_evidence"])

    def test_duplicate_feedback_retry_acknowledges(self):
        challenge = self.client.request_feedback_challenge("quality", 4)
        token = feedback_module.confirmation_token(
            challenge["secret"], challenge["challenge_id"], challenge["nonce"],
            challenge["payload_sha256"])
        payload = self._payload(str(uuid.uuid4()), challenge, token)
        status, body = self._dispatch(payload)
        self.assertEqual(200, status, body)
        status, body = self._dispatch(payload)
        self.assertEqual(200, status, body)
        self.assertEqual([], body["accepted"])
        self.assertEqual([payload["event_id"]], body["duplicates"])

    def test_challenge_endpoint_rejects_tampered_hash(self):
        request = {"product": "growovo", "category": "quality", "rating": 4,
                   "comment": "", "task_id": "", "run_id": "",
                   "installation_ref": self.installation,
                   "payload_sha256": "0" * 64}
        status, body = self.gateway.dispatch(
            "POST", "/v1/feedback/challenge", {},
            json.dumps(request).encode("utf-8"))
        self.assertEqual(422, status)
        self.assertEqual("PAYLOAD_HASH_MISMATCH", body["error"])

    def test_expired_challenge_is_rejected(self):
        challenge = self.client.request_feedback_challenge("quality", 4)
        expired = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat().replace(
            "+00:00", "Z")
        with self.store._connect() as connection:
            connection.execute(
                "UPDATE feedback_challenges SET expires_at=? WHERE challenge_id=?",
                (expired, challenge["challenge_id"]))
        token = feedback_module.confirmation_token(
            challenge["secret"], challenge["challenge_id"], challenge["nonce"],
            challenge["payload_sha256"])
        status, body = self._dispatch(
            self._payload(str(uuid.uuid4()), challenge, token))
        self.assertEqual(422, status)
        self.assertEqual("CONFIRMATION_INVALID", body["error"])

    def test_delete_installation_clears_challenges(self):
        self.client.request_feedback_challenge("quality", 4)
        self.assertGreaterEqual(len(self._rows(
            "SELECT 1 FROM feedback_challenges WHERE installation_ref=?",
            (self.installation,))), 1)
        self.store.delete_installation(self.installation)
        self.assertEqual([], self._rows(
            "SELECT 1 FROM feedback_challenges WHERE installation_ref=?",
            (self.installation,)))

    def test_purge_removes_metadata_and_expired_challenges(self):
        old = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat().replace(
            "+00:00", "Z")
        expired = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat().replace(
            "+00:00", "Z")
        source_id = "src_" + "a" * 32
        with self.store._connect() as connection:
            connection.execute(
                "INSERT INTO batches(batch_id, product, received_at, event_count,"
                " accepted, duplicates, rejected, sequence_gap)"
                " VALUES ('old-batch', 'growovo', ?, 1, 1, 0, 0, 0)", (old,))
            connection.execute(
                "INSERT INTO source_cursors(source_instance_id, installation_ref,"
                " product, scope, epoch, last_sequence, gap_events, out_of_order,"
                " updated_at) VALUES (?, ?, 'growovo', 'usage', 'e1', 3, 0, 0, ?)",
                (source_id, self.installation, old))
            connection.execute(
                "INSERT INTO seen_sequences(source_instance_id, sequence) VALUES (?, 1)",
                (source_id,))
            connection.execute(
                "INSERT INTO installations(installation_ref, product, first_seen,"
                " last_seen, last_epoch, last_sequence, gap_events, out_of_order, deleted)"
                " VALUES ('ir_" + "c" * 32 + "', '', ?, ?, '', 9, 2, 1, 0)",
                (old, old))
            connection.execute(
                "INSERT INTO feedback_challenges(challenge_id, installation_ref,"
                " payload_sha256, nonce, secret, expires_at, used)"
                " VALUES ('ch_old', ?, ?, 'b' * 32, 'c' * 64, ?, 0)",
                (self.installation, "a" * 64, expired))
        result = self.store.purge_retention(raw_days=1)
        self.assertEqual(1, result["batches_deleted"])
        self.assertEqual(1, result["cursors_deleted"])
        self.assertEqual(1, result["challenges_deleted"])
        self.assertEqual(1, result["installations_deleted"])
        self.assertEqual([], self._rows(
            "SELECT 1 FROM seen_sequences WHERE source_instance_id=?", (source_id,)))
        self.assertEqual([], self._rows("SELECT 1 FROM batches WHERE batch_id='old-batch'"))

    def test_client_refuses_independent_verification(self):
        result = self.client.feedback(
            "quality", 4, confirmation="independently_verified",
            confirmation_method="tty_phrase", confirmation_token="x")
        self.assertEqual("independent_verification_unavailable", result["reason"])


class DashboardAndEvalTest(unittest.TestCase):
    def setUp(self):
        self.store = GatewayStore(Path(temp_home()) / "gateway.db")
        client = make_client("growovo", "1.15.2")
        client.consent.grant("usage", "local")
        client.record("capability.failed", capability_id="GROW-C12",
                      status="failed", error_code="ACTION_FAILED")
        rows = client.outbox.pending(product="growovo", kind="usage", scope="usage")
        self.store.ingest_batch(client._batch("usage", rows))
        self.store.ingest_feedback({
            "schema": "ovo.feedback-event/1",
            "event_id": str(uuid.uuid4()),
            "occurred_at": "2026-12-10T00:00:00Z",
            "product": "growovo", "product_version": "1.15.2",
            "category": "reliability", "rating": 2,
            "confirmation": "user_confirmed",
            "confirmation_evidence": "client_declared",
            "confirmation_method": "tty_phrase",
            "identity": {"installation_ref": "ir_" + "a" * 32,
                         "session_id": "ses_abcd", "invocation_id": "inv_abcd",
                         "task_id": "task_1", "run_id": "run_1", "trace_id": "b" * 32},
            "context": {"scenario_id": None, "capability_id": "GROW-C12",
                        "error_code": "ACTION_FAILED", "error_fingerprint": None,
                        "stage": None, "delivery_state": None},
            "consent": {"grant_ref": "consent_xxxx", "scope": "feedback",
                        "policy_version": "1"},
        })
        bundle = client.diagnostic_bundle(task_id="task_1", run_id="run_1",
                                          status="failed", failed_stage="render")
        self.store.ingest_diagnostic(bundle)

    def test_dashboard_aggregates_products(self):
        snapshot = self.store.dashboard_snapshot(days=30)
        self.assertEqual(1, snapshot["totals"]["events"])
        self.assertEqual(1, snapshot["totals"]["feedback"])
        self.assertEqual(1, snapshot["totals"]["diagnostics"])
        self.assertIn("growovo", snapshot["by_product"])
        page = dashboard.build(snapshot)
        self.assertIn("growovo", page)
        self.assertIn("Provider-side observations only", page)

    def test_dashboard_cli_writes_html(self):
        from ovo_telemetry.cli import main
        out = Path(temp_home()) / "dashboard.html"
        self.assertEqual(0, main(["dashboard", "--db", str(self.store.path),
                                  "--out", str(out), "--json"]))
        self.assertTrue(out.is_file())
        self.assertIn("growovo", out.read_text(encoding="utf-8"))

    def test_eval_candidates_write_intake_and_skip_duplicates(self):
        from ovo_telemetry.cli import main
        out = Path(temp_home()) / "intake"
        self.assertEqual(0, main(["eval-candidates", "--db", str(self.store.path),
                                  "--out", str(out), "--json"]))
        files = sorted(out.glob("*.json"))
        self.assertGreaterEqual(len(files), 2)
        for path in files:
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([], intake.validate(doc))
        self.assertEqual(0, main(["eval-candidates", "--db", str(self.store.path),
                                  "--out", str(out), "--json"]))
        self.assertEqual(len(files), len(list(out.glob("*.json"))))


class OutboxReliabilityTest(unittest.TestCase):
    def test_queue_pressure_reports_dropped_event(self):
        import ovo_telemetry.outbox as outbox_module
        original = outbox_module.QUEUE_MAX_BYTES_PER_PRODUCT
        outbox_module.QUEUE_MAX_BYTES_PER_PRODUCT = 900
        try:
            home = temp_home()
            outbox = Outbox(Path(home) / "outbox.db")
            store = ConsentStore(home=home, outbox=outbox)
            revision = store.revision("usage")
            first = outbox.enqueue(product="growovo", product_version="1.15.0",
                                   kind="usage", event_id="high", scope="usage",
                                   priority=100, occurred_at="2026-12-10T00:00:00Z",
                                   payload={"a": "a" * 400}, consent_revision=revision)
            self.assertEqual("enqueued", first["status"])
            second = outbox.enqueue(product="growovo", product_version="1.15.0",
                                    kind="usage", event_id="low", scope="usage",
                                    priority=1, occurred_at="2026-12-10T00:00:00Z",
                                    payload={"a": "a" * 400}, consent_revision=revision)
            self.assertEqual("enqueued", second["status"])
            third = outbox.enqueue(product="growovo", product_version="1.15.0",
                                   kind="usage", event_id="newlow", scope="usage",
                                   priority=0, occurred_at="2026-12-10T00:00:00Z",
                                   payload={"a": "a" * 400}, consent_revision=revision)
            self.assertEqual("dropped_by_capacity", third["status"])
            self.assertGreaterEqual(outbox.stats(product="growovo")["dropped_total"], 1)
        finally:
            outbox_module.QUEUE_MAX_BYTES_PER_PRODUCT = original

    def test_drop_counter_is_a_delta_and_resets_after_report(self):
        home = temp_home()
        outbox = Outbox(Path(home) / "outbox.db")
        store = ConsentStore(home=home, outbox=outbox)
        connection = outbox._connect()
        with connection:
            connection.execute("UPDATE sequences SET dropped_total=3, dropped_reported=1"
                               " WHERE product='growovo' AND scope='usage'")
            if connection.execute("SELECT 1 FROM sequences WHERE product='growovo'"
                                  " AND scope='usage'").fetchone() is None:
                connection.execute("INSERT INTO sequences(product, scope, epoch, sequence,"
                                   " dropped_total, dropped_reported)"
                                   " VALUES ('growovo','usage','2026-12',0,3,1)")
        collection = outbox.next_collection("growovo", "usage")
        self.assertEqual(2, collection["dropped_since_last_report"])
        outbox.mark_reported("growovo", "usage")
        self.assertEqual(0, outbox.next_collection("growovo", "usage")[
            "dropped_since_last_report"])

    def test_partial_ack_advances_only_the_acked_scope(self):
        home = temp_home()
        outbox = Outbox(Path(home) / "outbox.db")
        store = ConsentStore(home=home, outbox=outbox)
        store.grant("usage", "local")
        store.grant("outcomes", "local")
        from ovo_telemetry.ids import sequence_epoch
        epoch = sequence_epoch()
        with outbox._connect() as connection:
            for scope, total in (("usage", 5), ("outcomes", 8)):
                connection.execute(
                    "INSERT INTO sequences(product, scope, epoch, sequence,"
                    " dropped_total, dropped_reported) VALUES ('growovo', ?, ?, 0, ?, 0)"
                    " ON CONFLICT(product, scope) DO UPDATE SET"
                    " epoch=excluded.epoch, dropped_total=excluded.dropped_total,"
                    " dropped_reported=0", (scope, epoch, total))
            connection.commit()

        def event(event_id, scope):
            return {"event_id": event_id, "occurred_at": "2026-12-10T00:00:00Z",
                    "consent": {"grant_ref": store.grant_ref(scope), "scope": scope}}

        usage = outbox.enqueue_event(event("usage-1", "usage"), product="growovo",
                                     product_version="1.15.2", kind="usage",
                                     scope="usage", priority=10)
        outcomes = outbox.enqueue_event(event("outcome-1", "outcomes"), product="growovo",
                                        product_version="1.15.2", kind="usage",
                                        scope="outcomes", priority=10)
        self.assertTrue(usage["accepted"], usage)
        self.assertTrue(outcomes["accepted"], outcomes)
        outbox.mark_acked("growovo", "usage", ["usage-1"])
        with outbox._connect() as connection:
            rows = {row["scope"]: dict(row) for row in connection.execute(
                "SELECT scope, dropped_total, dropped_reported FROM sequences"
                " WHERE product='growovo'").fetchall()}
        self.assertEqual(5, rows["usage"]["dropped_reported"])
        self.assertEqual(0, rows["outcomes"]["dropped_reported"])
        outbox.mark_acked("growovo", "usage", ["outcome-1"])
        with outbox._connect() as connection:
            rows = {row["scope"]: dict(row) for row in connection.execute(
                "SELECT scope, dropped_total, dropped_reported FROM sequences"
                " WHERE product='growovo'").fetchall()}
        self.assertEqual(8, rows["outcomes"]["dropped_reported"])

    def test_rejected_consent_does_not_consume_sequence(self):
        client = make_client()
        client.consent.grant("usage", "local")

        def sequence():
            with client.outbox._connect() as connection:
                row = connection.execute(
                    "SELECT sequence FROM sequences WHERE product=? AND scope=?",
                    ("growovo", "usage")).fetchone()
                return int(row["sequence"]) if row else 0

        self.assertTrue(client.record("capability.completed")["recorded"])
        self.assertEqual(1, sequence())
        bad = {"event_id": "bad-event", "occurred_at": "2026-12-10T00:00:00Z",
               "consent": {"grant_ref": "consent_wrong", "scope": "usage"}}
        result = client.outbox.enqueue_event(
            bad, product="growovo", product_version="1.15.2", kind="usage",
            scope="usage", priority=10)
        self.assertEqual("consent_changed", result["status"])
        self.assertEqual(1, sequence())
        self.assertTrue(client.record("capability.completed")["recorded"])
        self.assertEqual(2, sequence())

    def test_permanent_error_goes_to_dead_letter(self):
        client = make_client()
        client.consent.grant("usage", "upload", endpoint="https://telemetry.example")
        client.record("capability.completed")
        client.transport = FakeTransport(status=422, body={"error": "schema"})
        result = client.flush(timeout=1)
        self.assertEqual(1, result["dead"])
        self.assertEqual(1, client.outbox.stats(product="growovo")["dead_events"])
        self.assertEqual(0, client.outbox.stats(product="growovo")["pending_events"])

    def test_auth_error_pauses_upload(self):
        client = make_client()
        client.consent.grant("usage", "upload", endpoint="https://telemetry.example")
        client.record("capability.completed")
        client.transport = FakeTransport(status=401, body={"error": "unauthorized"})
        client.flush(timeout=1)
        self.assertFalse(client.consent.can_upload("usage"))

    def test_revocation_clears_dead_letter_for_scope(self):
        client = make_client()
        client.consent.grant("usage", "upload", endpoint="https://telemetry.example")
        client.record("capability.completed")
        client.transport = FakeTransport(status=422, body={"error": "bad"})
        client.flush(timeout=1)
        self.assertEqual(1, client.outbox.stats(product="growovo")["dead_events"])
        client.consent.revoke("usage")
        self.assertEqual(0, client.outbox.stats(product="growovo")["dead_events"])

    def test_retention_expires_dead_letter(self):
        client = make_client()
        client.consent.grant("usage", "upload", endpoint="https://telemetry.example")
        client.record("capability.completed")
        client.transport = FakeTransport(status=422, body={"error": "bad"})
        client.flush(timeout=1)
        self.assertEqual(1, client.outbox.retention_sweep(dlq_days=0)["dead_deleted"])

    def test_retention_expires_pending_and_keeps_dead_letter(self):
        home = temp_home()
        outbox = Outbox(Path(home) / "outbox.db")
        store = ConsentStore(home=home, outbox=outbox)
        outbox.enqueue(product="growovo", product_version="1.15.0", kind="usage",
                       event_id="old", scope="usage", priority=10,
                       occurred_at="2020-01-01T00:00:00Z",
                       payload={"v": 1}, consent_revision=store.revision("usage"))
        connection = outbox._connect()
        with connection:
            connection.execute("UPDATE events SET created_at=0 WHERE event_id='old'")
        result = outbox.retention_sweep()
        self.assertEqual(1, result["pending_expired"])
        self.assertEqual(1, outbox.stats(product="growovo")["dead_events"])


class CliTest(unittest.TestCase):
    def run_cli(self, *args, env=None):
        merged = dict(os.environ)
        merged.update(env or {})
        return subprocess.run([sys.executable, "-m", "ovo_telemetry"] + list(args),
                              cwd=ROOT, text=True, capture_output=True, env=merged)

    def test_gateway_cli_refuses_public_anonymous_binding(self):
        home = temp_home()
        env = {"OVO_TELEMETRY_HOME": home}
        result = self.run_cli("gateway", "--db", str(Path(home) / "gateway.db"),
                              "--host", "0.0.0.0", "--allow-anonymous", "--json",
                              env=env)
        self.assertEqual(2, result.returncode)
        self.assertEqual("non-loopback gateway requires at least one project key",
                         json.loads(result.stdout)["error"])

    def test_onboard_partner_writes_and_enrolls(self):
        home = temp_home()
        env = {"OVO_TELEMETRY_HOME": home}
        result = self.run_cli("onboard", "--partner-org", "Partner B",
                              "--partner-grant", "pilot-2",
                              "--endpoint", "https://telemetry.example",
                              "--retention-days", "60", "--yes", "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        status = json.loads(self.run_cli("status", "--json", env=env).stdout)
        self.assertEqual("Partner B", status["organization"])
        self.assertEqual("pilot-2", status["managed_grant"])

    def test_enroll_requires_confirmation(self):
        home = temp_home()
        env = {"OVO_TELEMETRY_HOME": home, "OVO_TELEMETRY_ALLOW_INSECURE": "1"}
        result = self.run_cli("enroll", "--org", "OVO Lab", "--grant", "pilot-1",
                              "--endpoint", "http://127.0.0.1:9", "--json", env=env)
        self.assertEqual(2, result.returncode)
        result = self.run_cli("enroll", "--org", "OVO Lab", "--grant", "pilot-1",
                              "--endpoint", "http://127.0.0.1:9", "--confirm",
                              "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        self.assertTrue(json.loads(result.stdout)["ok"])

    def test_status_enable_disable_and_feedback_default(self):
        home = temp_home()
        env = {"OVO_TELEMETRY_HOME": home}
        self.assertEqual(0, self.run_cli("status", "--json", env=env).returncode)
        self.assertEqual(0, self.run_cli("enable", "--scope", "feedback", "--local",
                                         "--json", env=env).returncode)
        result = self.run_cli("feedback", "--product", "growovo", "--version", "1.15.0",
                              "--category", "quality", "--rating", "4", "--confirm",
                              "--json", env=env)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["recorded"])
        result = self.run_cli("disable", "--json", env=env)
        self.assertEqual(0, result.returncode)
        status = json.loads(self.run_cli("status", "--json", env=env).stdout)
        self.assertEqual("off", status["scopes"]["feedback"])


if __name__ == "__main__":
    unittest.main()
