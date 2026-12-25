"""Run-scoped loopback gateway proxy (F-EVAL-01): credentials stay in proxy memory only."""
from __future__ import annotations

import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Mapping, Optional, Sequence
from urllib.parse import urlsplit

SCHEMA_PROXY_STATS = "ovo.eval-run-proxy-stats/1"


class RunScopedProxy:
    """Per-run loopback gateway proxy holding upstream credentials in memory only.

    Enforces endpoint/model/temperature/request/concurrency/cost policy and logs
    only sanitized metadata (method, path, model, status, usage, timings).
    """

    def __init__(
        self,
        *,
        upstream_base: str,
        upstream_token: str = "",
        run_id: str = "",
        allowed_paths: Sequence[str] = ("/v1/",),
        allowed_models: Optional[Sequence[str]] = None,
        max_requests: int = 40,
        max_concurrency: int = 4,
        cost_rates: Optional[Mapping[str, float]] = None,
        cost_budget: Optional[float] = None,
        temperature_rules: Optional[Mapping[str, Mapping[str, Any]]] = None,
        extra_secrets: Sequence[str] = (),
    ):
        self.upstream_base = str(upstream_base).rstrip("/")
        self.upstream_token = str(upstream_token or "")
        self.run_id = str(run_id or "")
        self.allowed_paths = tuple(str(p) for p in allowed_paths) or ("/v1/",)
        self.allowed_models = set(allowed_models) if allowed_models is not None else None
        self.max_requests = int(max_requests)
        self.sem = threading.BoundedSemaphore(max(1, int(max_concurrency)))
        self.cost_rates = dict(cost_rates or {})
        self.cost_budget = cost_budget
        self.temperature_rules = {str(k): dict(v) for k, v in (temperature_rules or {}).items()}
        self.extra_secrets = list(extra_secrets)

        self.lock = threading.Lock()
        self.request_count = 0
        self.denied_count = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.cost_total = 0.0
        self.cost_collected = bool(self.cost_rates)
        self.budget_exceeded = False
        self.temperature_omitted = 0
        self.models_seen: List[str] = []
        self.logs: List[Dict[str, Any]] = []
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def port(self) -> int:
        assert self._server is not None
        return int(self._server.server_address[1])

    @property
    def url(self) -> str:
        return "http://127.0.0.1:%d" % self.port

    def start(self) -> "RunScopedProxy":
        proxy = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_GET(self):
                proxy._handle(self)

            def do_POST(self):
                proxy._handle(self)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        return self

    def __enter__(self) -> "RunScopedProxy":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def _deny(self, handler: BaseHTTPRequestHandler, status: int, reason: str) -> None:
        with self.lock:
            self.denied_count += 1
        body = json.dumps({"error": reason, "proxy_enforced": True, "field": reason}).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    def _handle(self, handler: BaseHTTPRequestHandler) -> None:
        t0 = time.monotonic()
        raw_target = handler.path or ""
        if raw_target.startswith(("http://", "https://")):
            pr_url = urlsplit(raw_target)
            path = pr_url.path + (("?" + pr_url.query) if pr_url.query else "")
        else:
            path = raw_target
        clean_path = path.split("?", 1)[0]
        if not any(clean_path.startswith(p) for p in self.allowed_paths):
            self._deny(handler, 403, "endpoint_not_allowed")
            return
        if not self.sem.acquire(blocking=False):
            self._deny(handler, 429, "concurrency_limit")
            return
        try:
            length = int(handler.headers.get("Content-Length") or 0)
            raw = handler.rfile.read(length) if length > 0 else b""
            model_name = ""
            body_obj: Any = None
            temp_note = ""
            if raw:
                try:
                    body_obj = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    body_obj = None
            if isinstance(body_obj, dict):
                model_name = str(body_obj.get("model") or "")
                if self.allowed_models is not None and model_name and model_name not in self.allowed_models:
                    self._deny(handler, 403, "model_not_allowed")
                    return
                trule = self.temperature_rules.get(model_name)
                if trule and "temperature" in body_obj:
                    val = body_obj.get("temperature")
                    allowed_vals = trule.get("allowed_values")
                    if allowed_vals is not None and val in allowed_vals:
                        pass
                    elif trule.get("omit_default"):
                        body_obj.pop("temperature", None)
                        raw = json.dumps(body_obj).encode("utf-8")
                        with self.lock:
                            self.temperature_omitted += 1
                        temp_note = "temperature_omitted_by_policy"
                    else:
                        self._deny(handler, 400, "temperature_incompatible_for_model")
                        return

            with self.lock:
                if self.request_count >= self.max_requests:
                    self.budget_exceeded = True
                    over = "request_budget_exceeded"
                else:
                    over = ""
            if over:
                self._deny(handler, 429, over)
                return
            if self.cost_budget is not None and self.cost_collected:
                with self.lock:
                    if self.cost_total >= self.cost_budget:
                        self.budget_exceeded = True
                        c_over = "cost_budget_exceeded"
                    else:
                        c_over = ""
                if c_over:
                    self._deny(handler, 429, c_over)
                    return

            with self.lock:
                self.request_count += 1
                seq = self.request_count
                if model_name and model_name not in self.models_seen:
                    self.models_seen.append(model_name)

            headers = {}
            for k, v in handler.headers.items():
                if k.lower() in ("connection", "host", "content-length", "authorization", "x-api-key", "proxy-authorization", "keep-alive"):
                    continue
                headers[k] = v
            if self.upstream_token:
                headers["Authorization"] = "Bearer " + self.upstream_token
            if raw:
                headers["Content-Length"] = str(len(raw))
            headers["Connection"] = "close"

            u_base = self.upstream_base if self.upstream_base.startswith("http") else "http://" + self.upstream_base
            parsed = urlsplit(u_base)
            conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
            target_path = (parsed.path.rstrip("/") or "") + "/" + path.lstrip("/") if not path.startswith(parsed.path.rstrip("/") + "/") else path
            conn = conn_cls(parsed.hostname, parsed.port, timeout=120)
            try:
                conn.request(handler.command, target_path or path, body=raw if raw else None, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
                status = int(resp.status)
            except OSError as exc:
                status, data = 502, json.dumps({"error": "upstream_transport_error", "message": str(exc)}).encode()
            finally:
                conn.close()

            tin = tout = 0
            try:
                rj = json.loads(data.decode("utf-8"))
                usage = rj.get("usage") or {}
                tin = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
                tout = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
            except (ValueError, UnicodeDecodeError):
                pass
            with self.lock:
                self.tokens_in += tin
                self.tokens_out += tout
                if self.cost_collected:
                    self.cost_total += (tin * self.cost_rates.get("input_per_1m", 0.0) + tout * self.cost_rates.get("output_per_1m", 0.0)) / 1e6

            handler.send_response(status)
            ctype = resp.getheader("Content-Type") if status != 502 else "application/json"
            handler.send_header("Content-Type", ctype or "application/json")
            handler.send_header("Content-Length", str(len(data)))
            handler.send_header("Connection", "close")
            handler.end_headers()
            try:
                handler.wfile.write(data)
            except OSError:
                pass
            with self.lock:
                self.logs.append({
                    "seq": seq, "method": handler.command, "path": path.split("?", 1)[0],
                    "model": model_name, "status": status,
                    "tokens_in": tin, "tokens_out": tout,
                    "duration_ms": round((time.monotonic() - t0) * 1000.0, 2),
                    "policy_note": temp_note,
                })
        finally:
            self.sem.release()

    def stats(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "schema": SCHEMA_PROXY_STATS,
                "run_id": self.run_id,
                "request_count": self.request_count,
                "denied_count": self.denied_count,
                "tokens_in": self.tokens_in,
                "tokens_out": self.tokens_out,
                "cost": round(self.cost_total, 8) if self.cost_collected else None,
                "cost_collected": self.cost_collected,
                "budget_exceeded": self.budget_exceeded,
                "temperature_omitted": self.temperature_omitted,
                "models_seen": list(self.models_seen),
                "logs": list(self.logs),
            }


