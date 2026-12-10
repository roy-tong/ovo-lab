"""OVO Telemetry: shared event contract, local outbox, consent and gateway.

The package is standard-library only and fail-open by design: telemetry can be
lost, but it can never fail or block the professional task it observes. The
business state machine remains the source of truth; this layer only projects
its transitions into ``ovo.capability-usage/2`` events.

Public entry points::

    from ovo_telemetry import get_client

    telemetry = get_client("growovo", "1.13.0")
    with telemetry.task(task_id=task_id, scenario_id="G-S07"):
        telemetry.record("capability.completed", capability_id="GROW-C12")

The default is local-only capture. Upload requires an explicit per-scope grant
(``ovo-telemetry enable --scope usage``) and an HTTPS endpoint. ``DO_NOT_TRACK``
always wins over every other setting.
"""
from __future__ import annotations

from .client import TelemetryClient, get_client, reset_client
from .constants import (
    BATCH_MAX_BYTES,
    BATCH_MAX_EVENTS,
    POLICY_VERSION,
    PRODUCTS,
    SCOPES,
    SDK_VERSION,
    SCHEMA_CAPABILITY_USAGE,
    SCHEMA_DIAGNOSTIC_BUNDLE,
    SCHEMA_FEEDBACK_EVENT,
    SCHEMA_TELEMETRY_BATCH,
    SCHEMA_TELEMETRY_CONSENT,
)
from .consent import ConsentStore
from .gateway import GatewayStore, TelemetryGateway, build_server, make_handler, run_gateway
from .outbox import Outbox

__all__ = [
    "BATCH_MAX_BYTES",
    "BATCH_MAX_EVENTS",
    "ConsentStore",
    "GatewayStore",
    "Outbox",
    "POLICY_VERSION",
    "PRODUCTS",
    "SCOPES",
    "SCHEMA_CAPABILITY_USAGE",
    "SCHEMA_DIAGNOSTIC_BUNDLE",
    "SCHEMA_FEEDBACK_EVENT",
    "SCHEMA_TELEMETRY_BATCH",
    "SCHEMA_TELEMETRY_CONSENT",
    "SDK_VERSION",
    "TelemetryClient",
    "TelemetryGateway",
    "build_server",
    "get_client",
    "make_handler",
    "reset_client",
    "run_gateway",
]
