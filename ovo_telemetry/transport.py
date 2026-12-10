"""HTTPS transport with an explicit acknowledgement contract.

A 2xx response is not an acknowledgement by itself: the gateway must return the
accepted event ids. HTTP failures are returned, never raised, so the caller can
release the batch back to the outbox with backoff.
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

from .constants import SDK_VERSION


class HttpTransport:
    def __init__(self, endpoint: str, *, project_key: str = "",
                 timeout: float = 1.0, opener=None):
        self.endpoint = str(endpoint or "").rstrip("/")
        self.project_key = project_key or ""
        self.timeout = timeout
        self._opener = opener

    def _open(self, request):
        if self._opener is not None:
            return self._opener(request, timeout=self.timeout)
        return urllib.request.urlopen(request, timeout=self.timeout,
                                      context=ssl.create_default_context())

    def post(self, path: str, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        if not self.endpoint:
            return 0, {"error": "endpoint_not_configured"}
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint + path, data=body, method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": "ovo-telemetry/%s" % SDK_VERSION,
                "Accept": "application/json",
            })
        if self.project_key:
            request.add_header("Authorization", "Bearer " + self.project_key)
        try:
            with self._open(request) as response:
                raw = response.read(1024 * 1024)
                status = int(getattr(response, "status", 200) or 200)
        except urllib.error.HTTPError as error:
            raw = error.read(1024 * 256) if hasattr(error, "read") else b""
            status = int(error.code or 0)
        except (urllib.error.URLError, OSError, ValueError) as error:
            return 0, {"error": "transport_error", "detail": str(error)[:200]}
        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            parsed = {"error": "invalid_json_response"}
        if not isinstance(parsed, dict):
            parsed = {"error": "invalid_response"}
        return status, parsed

    def delete(self, path: str) -> Tuple[int, Dict[str, Any]]:
        if not self.endpoint:
            return 0, {"error": "endpoint_not_configured"}
        request = urllib.request.Request(self.endpoint + path, method="DELETE",
                                         headers={"Accept": "application/json"})
        if self.project_key:
            request.add_header("Authorization", "Bearer " + self.project_key)
        try:
            with self._open(request) as response:
                raw = response.read(1024 * 256)
                status = int(getattr(response, "status", 200) or 200)
        except urllib.error.HTTPError as error:
            raw = error.read(1024 * 256) if hasattr(error, "read") else b""
            status = int(error.code or 0)
        except (urllib.error.URLError, OSError, ValueError) as error:
            return 0, {"error": "transport_error", "detail": str(error)[:200]}
        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            parsed = {}
        return status, parsed if isinstance(parsed, dict) else {}
