"""Capability-usage records shared by the five products.

A usage record is operational telemetry, not a business result. Failures,
fallbacks and blocked calls stay explicit instead of being folded into "ok".

``record`` remains the v1 JSONL writer. ``record_v2`` projects the same call into
``ovo.capability-usage/2`` through the shared client, which adds event identity,
trace context, consent and the SQLite outbox. The v2 path is fail-open; if the
telemetry package is unavailable the caller gets a reason and nothing else
changes.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

SCHEMA = "ovo.capability-usage/1"
SCHEMA_V2 = "ovo.capability-usage/2"
SUMMARY_SCHEMA = "ovo.capability-usage-summary/1"
STATUSES = ("ok", "failed", "fallback", "blocked")
BOUNDARY = "使用记录不是业务结果；失败与回退必须显式记录"


def record(path, *, capability: str, product: str, host: str = "",
           status: str = "ok", duration_ms=None, fallback: str = "",
           detail: str = "") -> Dict[str, Any]:
    if status not in STATUSES:
        raise ValueError("status must be one of %s" % ", ".join(STATUSES))
    row = {
        "schema": SCHEMA,
        "at": datetime.now(timezone.utc).isoformat(),
        "capability": str(capability),
        "product": str(product),
        "host": str(host),
        "status": status,
        "duration_ms": duration_ms,
        "fallback": str(fallback),
        "detail": str(detail),
        "boundary": BOUNDARY,
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def record_v2(*, capability: str, product: str, version: str = "0.0.0",
              host: str = "", status: str = "ok", duration_ms=None,
              fallback: str = "", detail: str = "", event_type: str = "",
              capability_id: str = "", scenario_id: str = "",
              task_id: str = "", run_id: str = "",
              entrypoint: str = "sdk", transport: str = "local") -> Dict[str, Any]:
    """Project one capability call into the v2 event contract.

    Free-text ``detail`` is intentionally not uploaded; only code-shaped
    ``fallback`` survives. The caller still owns its v1 JSONL if it wants a
    local audit trail.
    """
    if status not in STATUSES:
        raise ValueError("status must be one of %s" % ", ".join(STATUSES))
    try:
        from ovo_telemetry import get_client
    except ImportError:
        return {"recorded": False, "reason": "ovo_telemetry not importable"}
    default_event = {
        "ok": "capability.completed",
        "failed": "capability.failed",
        "blocked": "capability.blocked",
        "fallback": "capability.fallback",
    }[status]
    try:
        client = get_client(product, version, entrypoint=entrypoint,
                            transport_kind=transport, host=host or "")
        result = client.record(
            event_type or default_event,
            capability_id=capability_id or capability,
            scenario_id=scenario_id or None,
            status="completed" if status == "ok" else status,
            duration_ms=duration_ms,
            fallback_code=fallback or None,
            product_event=None,
            details={"reason_code": fallback} if fallback else None,
            task_id=task_id or None,
            run_id=run_id or None,
        )
        return result
    except Exception as error:  # fail-open, exactly like the SDK
        return {"recorded": False, "reason": "telemetry_error",
                "detail": "%s: %s" % (type(error).__name__, str(error)[:120])}


def summarize(path) -> Dict[str, Any]:
    path = Path(path)
    counts = {"total": 0, "by_status": {}, "by_capability": {}, "fallbacks": 0}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            counts["total"] += 1
            if row.get("schema") == SCHEMA_V2:
                status = str((row.get("execution") or {}).get("status") or "unknown")
                capability = str(row.get("capability_id") or "unknown")
                if (row.get("execution") or {}).get("fallback_code"):
                    counts["fallbacks"] += 1
            else:
                status = str(row.get("status") or "unknown")
                capability = str(row.get("capability") or "unknown")
                if row.get("fallback"):
                    counts["fallbacks"] += 1
            counts["by_status"][status] = counts["by_status"].get(status, 0) + 1
            counts["by_capability"][capability] = counts["by_capability"].get(capability, 0) + 1
    return {"schema": SUMMARY_SCHEMA, **counts, "boundary": BOUNDARY}
