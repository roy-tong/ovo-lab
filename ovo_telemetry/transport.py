"""HTTPS-only transport with an explicit acknowledgement contract.

The scheme is checked in the constructor and again before every request. A
closed environment cannot downgrade a granted HTTPS endpoint to HTTP by
changing ``OVO_TELEMETRY_ENDPOINT``; only an explicit loopback test flag allows
plain HTTP to ``127.0.0.1``/``localhost``.
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

from .constants import SDK_VERSION


def _loopback(endpoint: str) -> bool:
    return endpoint.startswith("http://127.0.0.1") or endpoint.startswith("http://localhost")


class HttpTransport:
    def __init__(self, endpoint: str, *, project_key: str = "",
                 timeout: float = 1.0, opener=None, allow_insecure: bool = False):
        self.endpoint = str(endpoint or "").rstrip("/")
        self.project_key = project_key or ""
        self.timeout = timeout
        self.allow_insecure = bool(allow_insecure)
        self._opener = opener
        self._validate()

    def _validate(self) -> None:
        if not self.endpoint:
            return
        if self.endpoint.startswith("https://"):
            return
        if self.allow_insecure and _loopback(self.endpoint):
            return
        raise ValueError("telemetry upload requires an https:// endpoint")

    def _open(self, request):
        if self._opener is not None:
            return self._opener(request, timeout=self.timeout)
        return urllib.request.urlopen(request, timeout=self.timeout,
                                      context=ssl.create_default_context())

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]]) -> Tuple[int, Dict[str, Any], Dict[str, str]]:
        self._validate()
        if not self.endpoint:
            return 0, {"error": "endpoint_not_configured"}, {}
        body = None
        headers = {
            "Accept": "application/json",
            "User-Agent": "ovo-telemetry/%s" % SDK_VERSION,
        }
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.endpoint + path, data=body,
                                         method=method, headers=headers)
        if self.project_key:
            request.add_header("Authorization", "Bearer " + self.project_key)
        try:
            with self._open(request) as response:
                raw = response.read(1024 * 1024)
                status = int(getattr(response, "status", 200) or 200)
                response_headers = {key.lower(): value for key, value in response.headers.items()}
        except urllib.error.HTTPError as error:
            raw = error.read(1024 * 256) if hasattr(error, "read") else b""
            status = int(error.code or 0)
            response_headers = {key.lower(): value for key, value in error.headers.items()} \
                if getattr(error, "headers", None) else {}
        except (urllib.error.URLError, OSError, ValueError) as error:
            return 0, {"error": "transport_error", "detail": str(error)[:200]}, {}
        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            parsed = {"error": "invalid_json_response"}
        if not isinstance(parsed, dict):
            parsed = {"error": "invalid_response"}
        return status, parsed, response_headers

    def post(self, path: str, payload: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        status, body, _headers = self._request("POST", path, payload)
        return status, body

    def post_with_headers(self, path: str, payload: Dict[str, Any]):
        return self._request("POST", path, payload)

    def delete(self, path: str) -> Tuple[int, Dict[str, Any]]:
        status, body, _headers = self._request("DELETE", path, None)
        return status, body
