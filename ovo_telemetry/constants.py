"""Closed vocabulary and limits for the OVO telemetry layer."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

SDK_VERSION = "1.2.0"
POLICY_VERSION = "1"

SCHEMA_CAPABILITY_USAGE = "ovo.capability-usage/2"
SCHEMA_TELEMETRY_BATCH = "ovo.telemetry-batch/1"
SCHEMA_TELEMETRY_CONSENT = "ovo.telemetry-consent/1"
SCHEMA_FEEDBACK_EVENT = "ovo.feedback-event/1"
SCHEMA_DIAGNOSTIC_BUNDLE = "ovo.diagnostic-bundle/1"
SCHEMA_PARTNER_CONSENT = "ovo.partner-consent/1"

PRODUCTS = ("askovo", "growovo", "verovo", "folovo", "vidovo")
SCOPES = ("usage", "diagnostics", "outcomes", "feedback")
SCOPE_SEQUENCE = {name: index for index, name in enumerate(SCOPES)}

EVENT_TYPES = (
    "product.invoked",
    "capability.invoked",
    "capability.completed",
    "capability.failed",
    "capability.blocked",
    "capability.fallback",
    "task.started",
    "task.blocked",
    "task.delivered",
    "task.failed",
    "step.started",
    "step.completed",
    "step.failed",
    "delivery.ready",
    "delivery.accepted",
    "delivery.rejected",
    "job.submitted",
    "job.started",
    "job.interrupted",
    "job.recovered",
    "job.delivered",
    "job.failed",
)

#: Terminal business events survive queue pressure; step diagnostics go first.
PRIORITY: Dict[str, int] = {
    "delivery.accepted": 100,
    "delivery.rejected": 100,
    "delivery.ready": 95,
    "task.delivered": 90,
    "task.failed": 90,
    "capability.failed": 85,
    "capability.blocked": 85,
    "job.delivered": 90,
    "job.failed": 85,
    "job.interrupted": 80,
    "job.recovered": 75,
    "task.blocked": 80,
    "task.started": 60,
    "job.submitted": 60,
    "job.started": 55,
    "capability.completed": 50,
    "capability.invoked": 45,
    "capability.fallback": 55,
    "product.invoked": 40,
    "step.failed": 35,
    "step.completed": 25,
    "step.started": 20,
}

FEEDBACK_CATEGORIES = (
    "bug",
    "quality",
    "usability",
    "capability_gap",
    "reliability",
    "performance",
    "trust",
    "other",
)

CONFIRMATIONS = (
    "runtime_observed",
    "agent_reported",
    "user_confirmed",
    "independently_verified",
)

EXECUTION_STATUSES = (
    "ok",
    "completed",
    "failed",
    "blocked",
    "fallback",
    "indeterminate",
    "pending",
    "cancelled",
    "unknown",
)

ENTRYPOINTS = ("cli", "mcp", "skill", "http", "job", "sdk", "unknown")
TRANSPORTS = ("stdio", "streamable_http", "http", "local", "browser", "unknown")

BATCH_MAX_EVENTS = 50
BATCH_MAX_BYTES = 64 * 1024
UPLOAD_TIMEOUT_SECONDS = 1.0
CLI_FLUSH_TIMEOUT_SECONDS = 0.5
QUEUE_MAX_BYTES = 10 * 1024 * 1024
QUEUE_MAX_BYTES_PER_PRODUCT = 2 * 1024 * 1024
RETENTION_DAYS = 14
GATEWAY_RAW_RETENTION_DAYS = 30
GATEWAY_FEEDBACK_RETENTION_DAYS = 365
GATEWAY_MAX_BODY_BYTES = 1024 * 1024
MAX_COMMENT_CHARS = 4000

DEFAULT_HOME = Path.home() / ".ovo" / "telemetry"
DEFAULT_ENDPOINT = "https://telemetry.ovo-lab.com"

ENV_HOME = "OVO_TELEMETRY_HOME"
ENV_ENDPOINT = "OVO_TELEMETRY_ENDPOINT"
ENV_MODE = "OVO_TELEMETRY"
ENV_DNT = "DO_NOT_TRACK"
ENV_PROJECT_KEY = "OVO_TELEMETRY_PROJECT_KEY"
ENV_HOST = "OVO_HOST"
ENV_HOST_VERSION = "OVO_HOST_VERSION"

#: ``details`` values are closed by the schema; these names are kept here so
#: product adapters and privacy tests share one list.
DETAIL_KEYS = (
    "mode", "phase", "stage_id", "platform_type", "channel", "action_type",
    "artifact_type", "artifact_format", "grain", "research_type", "intent",
    "project_type", "input_format", "runtime_version", "authorization_scope",
    "gate_code", "reason_code", "rejection_category", "evidence_grade",
    "qualification", "experiment_status", "guardrail_status", "alert_type",
    "alert_severity", "resolution_status", "matching_method", "record_count",
    "record_count_bucket", "source_count", "evidence_count", "finding_count",
    "page_count", "topic_count", "action_count", "repaired_count",
    "duration_bucket",
)

DETAIL_INTEGER_KEYS = frozenset({
    "record_count", "source_count", "evidence_count", "finding_count",
    "page_count", "topic_count", "action_count", "repaired_count",
})

#: Codes whose contract pattern starts with a lowercase letter.
DETAIL_LOWERCASE_KEYS = frozenset({
    "mode", "phase", "platform_type", "channel", "action_type", "artifact_type",
    "artifact_format", "grain", "research_type", "intent", "project_type",
    "input_format", "authorization_scope", "rejection_category", "alert_type",
    "experiment_status", "guardrail_status", "resolution_status",
    "matching_method",
})

DETAIL_ENUMS: Dict[str, Tuple[str, ...]] = {
    "qualification": ("L1", "L2", "L3", "unknown"),
    "alert_severity": ("info", "warning", "critical"),
    "record_count_bucket": ("0", "1-9", "10-99", "100-999", "1000+"),
    "duration_bucket": ("<1s", "1-10s", "10-60s", "1-10m", "10-60m", ">60m"),
}
