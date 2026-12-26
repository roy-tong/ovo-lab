"""MCP 2025-11-25 error contract helper shared by OVO Lab MCP servers.

Separates protocol-level argument errors (-32602 with minimal_example) from
domain/precondition failures (isError: true in tool result payload), while
always allowing legal empty objects ``{}`` when no fields are required.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from . import error_semantics

INVALID_PARAMS = -32602
METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603
MCP_SPEC_VERSION = "2025-11-25"


def validate_tool_args(
    tool_name: str,
    arguments: Any,
    *,
    required: Iterable[str] = (),
    allowed: Optional[Iterable[str]] = None,
    minimal_example: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Return a JSON-RPC -32602 error object when args violate schema, else None.

    A legal ``{}`` passes whenever ``required`` is empty.
    """
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return make_invalid_params_error(
            tool_name=tool_name,
            message=f"{tool_name}: arguments must be a JSON object",
            missing=list(required),
            minimal_example=minimal_example or {},
        )
    req = [str(k) for k in required]
    missing = [k for k in req if k not in arguments or arguments[k] is None or arguments[k] == ""]
    if missing:
        return make_invalid_params_error(
            tool_name=tool_name,
            message=f"{tool_name}: missing required parameter(s): {', '.join(missing)}",
            missing=missing,
            minimal_example=minimal_example or {k: f"<{k}>" for k in req},
        )
    if allowed is not None:
        allowed_set = {str(k) for k in allowed} | set(req)
        unknown = sorted(str(k) for k in arguments if str(k) not in allowed_set)
        if unknown:
            return make_invalid_params_error(
                tool_name=tool_name,
                message=f"{tool_name}: unknown parameter(s): {', '.join(unknown)}",
                missing=[],
                minimal_example=minimal_example or {},
                extra={"unknown_parameters": unknown},
            )
    return None


def make_invalid_params_error(
    *,
    tool_name: str,
    message: str,
    missing: Optional[List[str]] = None,
    minimal_example: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "tool": tool_name,
        "reason_code": "INVALID_INPUT",
        "missing": list(missing or []),
        "minimal_example": minimal_example if minimal_example is not None else {},
        "mcp_spec": MCP_SPEC_VERSION,
        "next_action": "Fix arguments using minimal_example and retry.",
    }
    if extra:
        data.update(extra)
    return {"code": INVALID_PARAMS, "message": message, "data": data}


def make_domain_error_result(
    *,
    code: str,
    message: str,
    missing: Optional[Iterable[str]] = None,
    next_action: str = "",
    example: str = "",
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build an MCP tool execution error with ``isError: true`` (not -32602)."""
    safe_code = code if code in error_semantics.CODES else "CONTRACT_ERROR"
    err = error_semantics.SemanticError(
        safe_code,
        message,
        missing=missing,
        next_action=next_action,
        example=example,
        extra=extra,
    )
    payload = err.payload
    return {
        "isError": True,
        "content": [{"type": "text", "text": f"{safe_code}: {message}"}],
        "structuredContent": payload,
    }
