"""Controlled subprocess bridge for Python/Rust/shadow deterministic kernels.

Results are envelopes with ``result``, timing fields and parity metadata. Callers
unwrap ``result`` for the domain value. No third-party packages are required.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

VALID_BACKENDS = ("python", "rust", "shadow")


class KernelBridgeError(RuntimeError):
    def __init__(self, message: str, code: str = "KERNEL_ERROR", detail: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.code = code
        self.detail = detail or {}


_CALLABLES: Dict[str, Callable[[Any], Any]] = {}


def register_kernel(name: str, python_fn: Callable[[Any], Any]) -> None:
    """Optional in-process/PyO3 registration hook sharing the same parity rules."""
    _CALLABLES[name] = python_fn


def backend_mode(override: Optional[str] = None) -> str:
    mode = str(override or os.environ.get("OVO_KERNEL_BACKEND", "python")).strip().lower()
    if mode not in VALID_BACKENDS:
        raise KernelBridgeError("OVO_KERNEL_BACKEND must be python, rust or shadow", "INVALID_BACKEND")
    return mode


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000.0, 3)


def _run_rust(binary: str, operation: str, payload: Any, timeout: float, extra_args: Optional[list] = None) -> Dict[str, Any]:
    started = time.perf_counter()
    argv = [str(binary), operation] + list(extra_args or [])
    try:
        done = subprocess.run(
            argv, input=canonical(payload), text=True, capture_output=True,
            timeout=timeout, check=False,
        )
    except FileNotFoundError as exc:
        return {"ok": False, "code": "BINARY_MISSING", "error": str(exc), "rust_ms": 0.0}
    except subprocess.TimeoutExpired as exc:
        return {"ok": False, "code": "TIMEOUT", "error": "kernel timed out", "rust_ms": _elapsed_ms(started),
                "timeout_seconds": timeout}
    except OSError as exc:
        return {"ok": False, "code": "SPAWN_ERROR", "error": str(exc), "rust_ms": _elapsed_ms(started)}
    rust_ms = _elapsed_ms(started)
    raw = (done.stdout or "").strip()
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = None
    if done.returncode != 0:
        code = "RUST_ERROR"
        message = (done.stderr or "").strip() or f"exit code {done.returncode}"
        if isinstance(parsed, dict):
            code = str(parsed.get("code") or parsed.get("error_code") or code)
            message = str(parsed.get("message") or parsed.get("error") or message)
        return {"ok": False, "code": code, "error": message, "rust_ms": rust_ms, "returncode": done.returncode,
                "raw": raw[:500]}
    return {"ok": True, "value": parsed, "rust_ms": rust_ms}


def _diff_summary(python_value: Any, rust_value: Any) -> Dict[str, Any]:
    p_text, r_text = canonical(python_value), canonical(rust_value)
    return {
        "equal": p_text == r_text,
        "python_sha256": __import__("hashlib").sha256(p_text.encode("utf-8")).hexdigest(),
        "rust_sha256": __import__("hashlib").sha256(r_text.encode("utf-8")).hexdigest(),
        "python_preview": p_text[:200],
        "rust_preview": r_text[:200],
    }


def call(operation: str, payload: Any, python_fn: Optional[Callable[[Any], Any]] = None, *,
         binary: Optional[str] = None, timeout: float = 30.0, backend: Optional[str] = None,
         strict_shadow: Optional[bool] = None, extra_args: Optional[list] = None,
         allow_fallback: bool = True) -> Dict[str, Any]:
    """Execute one deterministic operation under python, rust or shadow policy."""
    mode = backend_mode(backend)
    python_fn = python_fn or _CALLABLES.get(operation)
    binary = str(binary or os.environ.get("OVO_KERNEL_BINARY") or "")
    strict = (os.environ.get("OVO_KERNEL_STRICT_SHADOW") == "1") if strict_shadow is None else strict_shadow

    def run_python() -> Dict[str, Any]:
        if python_fn is None:
            raise KernelBridgeError("python implementation is not registered", "PYTHON_MISSING")
        started = time.perf_counter()
        value = python_fn(payload)
        return {"value": value, "python_ms": _elapsed_ms(started)}

    if mode == "python":
        py = run_python()
        return {"result": py["value"], "backend": "python", "python_ms": py["python_ms"],
                "rust_ms": None, "status": "OK", "match": None, "fallback_reason": None}

    rust = _run_rust(binary, operation, payload, timeout, extra_args) if binary else {
        "ok": False, "code": "BINARY_MISSING", "error": "Rust kernel binary is not configured", "rust_ms": None,
    }
    if not rust["ok"]:
        if not allow_fallback and (mode == "rust" or rust["code"] not in ("BINARY_MISSING",)):
            raise KernelBridgeError(rust.get("error", "Rust kernel failed"), rust["code"], rust)
        py = run_python()
        return {"result": py["value"], "backend": "python", "requested_backend": mode,
                "python_ms": py["python_ms"], "rust_ms": rust.get("rust_ms"),
                "status": "FALLBACK", "match": None, "fallback_reason": rust["code"],
                "error": rust.get("error")}

    if mode == "rust":
        return {"result": rust["value"], "backend": "rust", "python_ms": None, "rust_ms": rust["rust_ms"],
                "status": "OK", "match": None, "fallback_reason": None}

    py = run_python()
    diff = _diff_summary(py["value"], rust["value"])
    match = bool(diff["equal"])
    envelope = {
        "result": py["value"], "backend": "shadow", "python_ms": py["python_ms"], "rust_ms": rust["rust_ms"],
        "status": "OK" if match else "SHADOW_MISMATCH", "match": match, "diff": diff if not match else None,
        "fallback_reason": None,
    }
    if not match and strict:
        raise KernelBridgeError("Python and Rust kernel outputs differ", "SHADOW_MISMATCH", diff)
    return envelope
