"""Shared fail-soft product telemetry emitter factory (T2-2).

Replaces 100-210 line per-product telemetry boilerplate across Askovo,
Growovo, Folovo and Vidovo with one consistent factory bound to
``ovo_telemetry.client``.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, Optional

from . import client as _client


def make_product_emitter(product: str, *, version: str = "0.0.0",
                         env_prefix: str = "") -> Callable[..., bool]:
    """Return a fail-soft ``emit(event, *, status='ok', product_event='', details=None)`` function."""
    prefix = (env_prefix or product).upper().replace("-", "_")

    def emit(event: str, *, status: str = "ok", product_event: str = "",
             details: Optional[Dict[str, Any]] = None,
             task_id: str = "", surface: str = "") -> bool:
        if os.environ.get(f"{prefix}_TELEMETRY_OFF") == "1" or os.environ.get("OVO_TELEMETRY_OFF") == "1":
            return False
        payload = dict(details or {})
        if product_event:
            payload.setdefault("product_event", product_event)
        if task_id:
            payload.setdefault("task_id", task_id)
        try:
            emitter = getattr(_client, "emit_event", None) or getattr(_client, "record_event", None)
            if callable(emitter):
                emitter(
                    product=product,
                    version=version,
                    event=event,
                    status=status,
                    surface=surface or "cli",
                    details=payload,
                )
                return True
        except Exception:  # noqa: BLE001 - telemetry must never break product execution
            return False
        return False

    return emit
