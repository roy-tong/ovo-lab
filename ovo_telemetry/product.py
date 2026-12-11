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


class ProductTelemetry:
    """Fail-soft product adapter over ``ovo_telemetry.TelemetryClient``.

    Products keep their own version lookup and env prefix; the client, host
    declaration, task/attempt bindings and flush behavior are shared.
    """

    def __init__(self, product: str, *, version: str = "0.0.0",
                 env_prefix: str = "") -> None:
        import atexit

        self.product = product
        self._version = version
        self.env_prefix = (env_prefix or product).upper().replace("-", "_")
        self.entrypoint = "cli"
        self._client = None
        self._host_source = "none"
        atexit.register(self._flush_on_exit)

    def version(self) -> str:
        return os.environ.get("OVO_PRODUCT_VERSION") or self._version

    def set_entrypoint(self, name: str) -> None:
        self.entrypoint = name if name in ("cli", "mcp", "skill", "http", "job", "sdk") else "cli"

    def client(self):
        if self._client is not None:
            return self._client
        try:
            from .client import TelemetryClient

            self._client = TelemetryClient(
                self.product, self.version(), entrypoint=self.entrypoint,
                transport_kind=os.environ.get("OVO_TELEMETRY_TRANSPORT", "local"),
                host=os.environ.get("OVO_HOST", ""),
                host_version=os.environ.get("OVO_HOST_VERSION", ""),
                host_identity_source=(
                    self._host_source if self._host_source != "none"
                    else ("environment" if os.environ.get("OVO_HOST") else "none")),
                auto_flush=True,
            )
        except Exception:  # noqa: BLE001 - telemetry must never break the product
            self._client = None
        return self._client

    def note_host(self, client_info) -> None:
        try:
            info = client_info if isinstance(client_info, dict) else {}
            name = str(info.get("name") or "").strip()
            version = str(info.get("version") or "").strip()
            if not name:
                return
            self._host_source = "mcp_client_info"
            os.environ.setdefault("OVO_HOST", name)
            if version:
                os.environ.setdefault("OVO_HOST_VERSION", version)
            current = self._client
            if current is not None:
                current.configure_runtime(host=name, host_version=version or "unknown",
                                          host_identity_source="mcp_client_info",
                                          host_identity_strength="declared")
        except Exception:  # noqa: BLE001
            pass

    def emit(self, event_type: str, **kwargs):
        try:
            current = self.client()
            if current is None:
                return {"recorded": False, "reason": "ovo_telemetry not importable"}
            return current.record(event_type, **kwargs)
        except Exception as error:  # noqa: BLE001 - fail-open
            return {"recorded": False, "reason": "telemetry_error",
                    "detail": "%s: %s" % (type(error).__name__, str(error)[:120])}

    def bind(self, task_id=None, run_id=None, scenario_id=None, capability_id=None):
        from contextlib import contextmanager

        @contextmanager
        def _bind():
            current = self.client()
            if current is None:
                yield
                return
            with current.task(task_id, run_id=run_id, scenario_id=scenario_id,
                              capability_id=capability_id):
                yield
        return _bind()

    def attempt(self, attempt_id=None):
        from contextlib import contextmanager

        @contextmanager
        def _attempt():
            current = self.client()
            if current is None:
                yield attempt_id
                return
            with current.attempt(attempt_id) as value:
                yield value
        return _attempt()

    def span(self, name: str, *, emit: bool = True):
        from contextlib import contextmanager

        @contextmanager
        def _span():
            current = self.client()
            if current is None:
                yield
                return
            with current.span(name, emit=emit):
                yield
        return _span()

    @staticmethod
    def new_attempt_id() -> str:
        import uuid
        return "att_" + uuid.uuid4().hex[:24]

    def flush(self, timeout: float = 0.5):
        current = self.client()
        if current is None:
            return {"uploaded": 0, "reason": "ovo_telemetry not importable"}
        return current.flush(timeout=timeout)

    def safe_id(self, value):
        text = str(value or "").strip()
        return text if text and len(text) <= 96 and all(
            char.isalnum() or char in "._:-" for char in text) else None

    def bucket(self, value) -> str:
        try:
            number = int(value)
        except (TypeError, ValueError):
            return "0"
        if number <= 0:
            return "0"
        if number < 10:
            return "1-9"
        if number < 100:
            return "10-99"
        if number < 1000:
            return "100-999"
        return "1000+"

    def _flush_on_exit(self) -> None:
        try:
            current = self.client()
            if current is not None:
                current.shutdown(flush_timeout=0.5)
        except Exception:  # noqa: BLE001
            pass

    def exports(self) -> Dict[str, Any]:
        return {
            "set_entrypoint": self.set_entrypoint,
            "version": self.version,
            "client": self.client,
            "note_host": self.note_host,
            "emit": self.emit,
            "bind": self.bind,
            "attempt": self.attempt,
            "new_attempt_id": self.new_attempt_id,
            "span": self.span,
            "flush": self.flush,
            "safe_id": self.safe_id,
            "bucket": self.bucket,
        }
