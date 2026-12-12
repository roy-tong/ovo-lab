"""Shared fail-soft product telemetry emitter factory (T2-2).

Replaces 100-210 line per-product telemetry boilerplate across Askovo,
Growovo, Folovo and Vidovo with one consistent factory bound to
``ovo_telemetry.client``.
"""
from __future__ import annotations

import os
import queue
import threading
from typing import Any, Callable, Dict, Optional

from . import client as _client


class AsyncEventSink:
    """Non-blocking, fail-soft background dispatcher for telemetry sinks.

    Network failures, slow endpoints or exceptions raised inside ``callback``
    never block or propagate into the user's business execution path.
    """

    def __init__(self, callback: Callable[[Dict[str, Any]], None], *, maxsize: int = 1024) -> None:
        self._callback = callback
        self._queue: queue.Queue = queue.Queue(maxsize=max(1, int(maxsize)))
        self.dropped: int = 0
        self.errors: int = 0
        self._closed = False
        self._thread = threading.Thread(
            target=self._run,
            name="ovo-telemetry-sink",
            daemon=True,
        )
        self._thread.start()

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                self._queue.task_done()
                break
            try:
                self._callback(item)
            except Exception:  # noqa: BLE001 - sink failure must never break execution
                self.errors += 1
            finally:
                self._queue.task_done()

    def submit(self, event: Dict[str, Any]) -> bool:
        if self._closed:
            return False
        try:
            self._queue.put_nowait(dict(event))
            return True
        except queue.Full:
            self.dropped += 1
            return False

    def drain(self, timeout: float = 0.5) -> None:
        deadline = threading.Event()

        def _wait() -> None:
            self._queue.join()
            deadline.set()

        waiter = threading.Thread(target=_wait, daemon=True)
        waiter.start()
        deadline.wait(timeout=max(0.0, float(timeout)))

    def close(self, timeout: float = 0.5) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if self._thread.is_alive():
            self._thread.join(timeout=max(0.0, float(timeout)))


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
                 env_prefix: str = "",
                 event_sink: Optional[Callable[[Dict[str, Any]], None]] = None) -> None:
        import atexit

        self.product = product
        self._version = version
        self.env_prefix = (env_prefix or product).upper().replace("-", "_")
        self.entrypoint = "cli"
        self._client = None
        self._host_source = "none"
        self._async_sink: Optional[AsyncEventSink] = (
            AsyncEventSink(event_sink) if event_sink is not None else None
        )
        atexit.register(self._flush_on_exit)

    def set_event_sink(self, event_sink: Optional[Callable[[Dict[str, Any]], None]]) -> None:
        if self._async_sink is not None:
            self._async_sink.close(timeout=0.1)
            self._async_sink = None
        if event_sink is not None:
            self._async_sink = AsyncEventSink(event_sink)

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
                result = {"recorded": False, "reason": "ovo_telemetry not importable"}
            else:
                result = current.record(event_type, **kwargs)
            if self._async_sink is not None:
                self._async_sink.submit({
                    "product": self.product,
                    "version": self.version(),
                    "event_type": event_type,
                    "result": result,
                    **{k: v for k, v in kwargs.items() if k in ("status", "capability_id", "task_id", "run_id", "duration_ms", "details")},
                })
            return result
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
        if self._async_sink is not None:
            self._async_sink.drain(timeout=timeout)
        try:
            current = self.client()
            if current is None:
                return {"uploaded": 0, "reason": "ovo_telemetry not importable"}
            return current.flush(timeout=timeout)
        except Exception as error:  # noqa: BLE001 - fail-open
            return {"uploaded": 0, "reason": "telemetry_error",
                    "detail": "%s: %s" % (type(error).__name__, str(error)[:120])}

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
            if self._async_sink is not None:
                self._async_sink.close(timeout=0.5)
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
