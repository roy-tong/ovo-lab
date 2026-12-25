"""Minimal reference tool-calling loop with loop detection and budget checkpoints (WO-09/10).

Reported separately from native hosts (producer_kind='reference_loop'). Pure
policy logic with injected chat_fn/execute_tool so tests run fully offline.
Never auto-retries write/tool calls; LLM retries limited to 503/transport timeout.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

SCHEMA_REFERENCE_LOOP_RESULT = "ovo.eval-reference-loop-result/1"
PRODUCER_KIND = "reference_loop"

READ_ONLY_TOOLS = frozenset({"read_file", "grep", "search", "list_dir", "read_text"})

LOOP_NUDGE_TEXT = (
    "检测到相同只读工具、等价参数和相同结果已连续重复 3 次且工作区无状态进展。"
    "请立即转换策略：更换参数或换用其他工具，或直接核对并写出要求的交付文件；不要继续空转查询。"
)
BUDGET_60_TEXT = (
    "【预算检查点 60%】已消耗约 60% 执行预算：请立即核对任务必交件清单，优先把核心交付文件完整落盘到指定路径。"
)
BUDGET_80_TEXT = (
    "【预算检查点 80%】已消耗约 80% 执行预算：只补关键缺口并核验已写文件；"
    "若无法全部完成，请保留已完成部分并如实写出阻断原因，绝不生成虚假的通过文件。"
)


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def build_chat_payload(
    *,
    model: str,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
    temperature: Optional[float] = None,
    max_tokens: int = 4096,
) -> Dict[str, Any]:
    """Build request payload; omit temperature by default (explicit values kept verbatim)."""
    body: Dict[str, Any] = {
        "model": model,
        "messages": list(messages),
        "max_tokens": int(max_tokens),
    }
    if tools:
        body["tools"] = list(tools)
        body["tool_choice"] = "auto"
    if temperature is not None:
        body["temperature"] = temperature
    return body


def make_http_chat_fn(base_url: str, *, extra_headers: Optional[Mapping[str, str]] = None, max_tokens: int = 4096):
    """Create a single-attempt HTTP chat callable (retries owned solely by loop policy)."""
    url = base_url.rstrip("/") + ("" if base_url.rstrip("/").endswith("/chat/completions") else "/chat/completions")
    headers = {"Content-Type": "application/json"}
    headers.update(extra_headers or {})

    def chat_fn(payload: Mapping[str, Any], timeout_seconds: float) -> Dict[str, Any]:
        body = dict(payload)
        if int(max_tokens) > 0:
            body.setdefault("max_tokens", int(max_tokens))
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers)
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                try:
                    parsed = json.loads(raw)
                except ValueError as exc:
                    return {"ok": False, "status": resp.status, "parse_error": True, "error": "invalid_json_response", "wall_ms": (time.monotonic() - t0) * 1000.0}
                return {"ok": True, "status": resp.status, "body": parsed, "wall_ms": (time.monotonic() - t0) * 1000.0}
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")[:2000]
            return {"ok": False, "status": int(e.code), "error": err_body, "wall_ms": (time.monotonic() - t0) * 1000.0}
        except (socket.timeout, TimeoutError) as e:
            return {"ok": False, "status": None, "client_timeout": True, "error": f"client_timeout: {e}", "wall_ms": (time.monotonic() - t0) * 1000.0}
        except OSError as e:
            return {"ok": False, "status": None, "transport_error": True, "error": str(e), "wall_ms": (time.monotonic() - t0) * 1000.0}

    return chat_fn


def _is_retryable_llm(r: Mapping[str, Any]) -> Optional[str]:
    if r.get("client_timeout") or r.get("transport_error"):
        return "transport_or_client_timeout"
    status = r.get("status")
    if status == 503:
        return "upstream_503"
    if status == 429:
        return "rate_limited_429"
    return None


def run_reference_loop(
    *,
    chat_fn: Callable[[Mapping[str, Any], float], Mapping[str, Any]],
    execute_tool: Callable[[str, Mapping[str, Any]], Mapping[str, Any]],
    initial_messages: Sequence[Mapping[str, Any]],
    tools_schema: Sequence[Mapping[str, Any]],
    model: str,
    max_rounds: int = 22,
    max_requests: int = 40,
    wall_budget_seconds: float = 360.0,
    request_timeout_seconds: float = 180.0,
    loop_repeat_threshold: int = 3,
    loop_stop_threshold: int = 7,
    temperature: Optional[float] = None,
    read_retry_max: int = 2,
    backoff_base_seconds: float = 0.5,
    sleep_fn: Callable[[float], None] = time.sleep,
    deliverables_dir: Optional[Path] = None,
    workspace_state_fn: Optional[Callable[[], Any]] = None,
    cleanup_fn: Optional[Callable[[], Any]] = None,
    concurrency: int = 1,
    config_load_ms: float = 0.0,
    monotonic_fn: Optional[Callable[[], float]] = None,
    trace_sink: Optional[Callable[[Mapping[str, Any]], None]] = None,
) -> Dict[str, Any]:
    clock = monotonic_fn or time.monotonic
    t0_mono = clock()
    t0_wall = time.time()

    def emit(ev: Mapping[str, Any]) -> None:
        if trace_sink is not None:
            trace_sink(dict(ev))

    messages: List[Dict[str, Any]] = [dict(m) for m in initial_messages]
    stats: Dict[str, Any] = {
        "rounds": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "read_tool_calls": 0,
        "malformed_tool_args": 0,
        "llm_errors": 0,
        "http_400_count": 0,
        "http_503_count": 0,
        "http_429_count": 0,
        "client_timeout_count": 0,
        "transport_error_count": 0,
        "llm_parse_error_count": 0,
        "request_count": 0,
        "retry_attempts": 0,
        "loop_nudges": 0,
        "loop_stagnant_streak_max": 0,
        "budget_checkpoints_hit": [],
    }
    model_wait_ms = 0.0
    tool_exec_ms = 0.0
    first_tool_success_ms: Optional[float] = None
    first_deliverable_ms: Optional[float] = None
    last_progress_ms: Optional[float] = None
    last_state_digest: Optional[str] = None
    prev_sig: Optional[str] = None
    stagnant_streak = 0
    final_text = ""
    finish_reason = "completed"
    finish_detail = ""
    proxy_budget_denied = 0

    def rel_ms() -> float:
        return round((clock() - t0_mono) * 1000.0, 2)

    def workspace_digest() -> Optional[str]:
        nonlocal last_state_digest
        try:
            if workspace_state_fn is not None:
                snap = workspace_state_fn()
                digest = hashlib.sha256(canonical_json(snap).encode("utf-8")).hexdigest()
            elif deliverables_dir is not None and Path(deliverables_dir).is_dir():
                rows = []
                for p in sorted(Path(deliverables_dir).rglob("*")):
                    if p.is_file():
                        rows.append((str(p.relative_to(deliverables_dir)), p.stat().st_size, p.stat().st_mtime_ns))
                digest = hashlib.sha256(canonical_json(rows).encode("utf-8")).hexdigest()
            else:
                return None
            if digest != last_state_digest:
                last_state_digest = digest
                return digest
        except Exception:
            return None
        return last_state_digest

    prev_state = workspace_digest()

    for rnd in range(int(max_rounds)):
        elapsed = clock() - t0_mono
        frac = elapsed / max(float(wall_budget_seconds), 0.001)
        if frac >= 0.6 and "wall_60" not in stats["budget_checkpoints_hit"]:
            stats["budget_checkpoints_hit"].append("wall_60")
            messages.append({"role": "user", "content": BUDGET_60_TEXT})
            emit({"type": "policy_reminder", "kind": "budget_60", "round": rnd})
        if frac >= 0.8 and "wall_80" not in stats["budget_checkpoints_hit"]:
            stats["budget_checkpoints_hit"].append("wall_80")
            messages.append({"role": "user", "content": BUDGET_80_TEXT})
            emit({"type": "policy_reminder", "kind": "budget_80", "round": rnd})
        if elapsed >= float(wall_budget_seconds):
            finish_reason = "wall_budget_exhausted"
            finish_detail = f"wall budget {wall_budget_seconds}s exhausted before round {rnd + 1}"
            break

        stats["rounds"] = rnd + 1
        payload = build_chat_payload(model=model, messages=messages, tools=tools_schema, temperature=temperature)

        attempt = 0
        r: Dict[str, Any] = {}
        while True:
            if stats["request_count"] >= int(max_requests):
                finish_reason = "request_budget_exceeded"
                finish_detail = f"client request cap {max_requests} reached"
                r = {"ok": False, "cap_hit": True}
                break
            stats["request_count"] += 1
            if clock() - t0_mono >= float(wall_budget_seconds):
                finish_reason = "wall_budget_exhausted"
                finish_detail = f"wall budget {wall_budget_seconds}s exhausted during model wait"
                r = {"ok": False, "cap_hit": True}
                break
            r = dict(chat_fn(payload, float(request_timeout_seconds)))
            model_wait_ms += float(r.get("wall_ms") or 0.0)
            if r.get("ok"):
                break
            status = r.get("status")
            if status == 400:
                stats["http_400_count"] += 1
                break
            if status == 503:
                stats["http_503_count"] += 1
            if status == 429:
                stats["http_429_count"] += 1
            if r.get("client_timeout") or r.get("status") in (408, 504) or "timeout" in str(r.get("error") or "").lower():
                if r.get("client_timeout") or r.get("status") is None:
                    stats["client_timeout_count"] += 1
            elif r.get("transport_error"):
                stats["transport_error_count"] += 1
            retry_kind = _is_retryable_llm(r)
            # Only inference requests retry (never write/tool side effects); 400 never retried.
            if retry_kind is None or attempt >= int(read_retry_max):
                break
            attempt += 1
            stats["retry_attempts"] += 1
            backoff = float(backoff_base_seconds) * (2 ** (attempt - 1))
            emit({"type": "llm_retry", "round": rnd, "attempt": attempt, "kind": retry_kind, "status": status})
            sleep_fn(backoff)

        if finish_reason in ("request_budget_exceeded", "wall_budget_exhausted") and r.get("cap_hit"):
            finish_detail = finish_detail or f"budget exhausted (wall={wall_budget_seconds}s, requests={max_requests})"
            break

        if not r.get("ok"):
            stats["llm_errors"] += 1
            status = r.get("status")
            emit({"type": "llm_error", "round": rnd, "status": status, "error": str(r.get("error") or "")[:1000]})
            if r.get("parse_error"):
                stats["llm_parse_error_count"] += 1
                finish_reason = "llm_parse_error"
                finish_detail = str(r.get("error") or "response JSON parse failed")
            elif status == 400:
                finish_reason = "llm_config_error"
                finish_detail = f"HTTP 400 config/parameter rejection (no retry, no silent model swap): {str(r.get('error') or '')[:300]}"
            elif r.get("client_timeout") or r.get("status") in (408, 504) and not r.get("transport_error"):
                finish_reason = "llm_client_timeout"
                finish_detail = str(r.get("error") or "client timeout after bounded retries")
            elif status == 503:
                finish_reason = "llm_capacity_exhausted"
                finish_detail = f"HTTP 503 upstream unavailable after {attempt} bounded retries"
            else:
                finish_reason = "llm_error"
                finish_detail = f"HTTP {status}: {str(r.get('error') or '')[:200]}"
            break

        body = r.get("body")
        if not isinstance(body, dict) or not isinstance(body.get("choices"), list) or not body["choices"]:
            stats["llm_parse_error_count"] += 1
            stats["llm_errors"] += 1
            finish_reason = "llm_parse_error"
            finish_detail = "chat response missing choices array"
            break

        choice = body["choices"][0] if isinstance(body["choices"][0], dict) else {}
        msg = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        tcs_raw = msg.get("tool_calls") or []
        am: Dict[str, Any] = {"role": "assistant", "content": msg.get("content") or ""}
        if tcs_raw:
            am["tool_calls"] = []
            for i, tc in enumerate(tcs_raw):
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") or {}
                am["tool_calls"].append({
                    "id": tc.get("id") or f"call_{rnd}_{i}", "type": "function",
                    "function": {"name": str(fn.get("name") or ""), "arguments": fn.get("arguments") if isinstance(fn.get("arguments"), str) else canonical_json(fn.get("arguments") or {})},
                })
        messages.append(am)
        emit({"type": "assistant", "round": rnd, "usage": usage, "tool_calls": am.get("tool_calls"), "content": str(am["content"])[:1500]})

        if not am.get("tool_calls"):
            final_text = str(am.get("content") or "")
            finish_reason = "completed"
            finish_detail = "model finished with final response"
            break

        made_progress_in_turn = False
        for tc in am["tool_calls"]:
            stats["tool_calls"] += 1
            fn = tc.get("function") or {}
            name = str(fn.get("name") or "")
            raw_args = fn.get("arguments") or "{}"
            parse_bad = False
            try:
                fargs = json.loads(raw_args)
                if not isinstance(fargs, dict):
                    fargs = {"value": fargs}
            except ValueError:
                stats["malformed_tool_args"] += 1
                stats["tool_errors"] += 1
                parse_bad = True
                res = {"error": "arguments is not valid JSON object"}
                fargs = {}

            t_tool0 = clock()
            if parse_bad:
                pass
            else:
                try:
                    res = dict(execute_tool(name, fargs))
                except Exception as exc:
                    res = {"error": f"{type(exc).__name__}: {exc}"}
                    stats["tool_errors"] += 1
            tool_exec_ms += (clock() - t_tool0) * 1000.0

            is_err = bool(res.get("error")) or bool(res.get("isError")) or (isinstance(res.get("exit_code"), int) and res.get("exit_code") != 0)
            if is_err:
                stats["tool_errors"] += 1
            elif first_tool_success_ms is None:
                first_tool_success_ms = rel_ms()

            res_text = canonical_json(res)
            messages.append({"role": "tool", "tool_call_id": tc.get("id"), "content": res_text[:28000]})
            emit({"type": "tool", "round": rnd, "name": name, "args": fargs, "is_error": is_err,
                  "result_sha256": hashlib.sha256(res_text.encode("utf-8")).hexdigest()[:16], "preview": res_text[:1500]})

            # State progress tracking via workspace digest (external side effects included).
            cur_state = workspace_digest()
            if cur_state != prev_state:
                made_progress_in_turn = True
                prev_state = cur_state
                last_progress_ms = rel_ms()
            if deliverables_dir is not None and first_deliverable_ms is None and Path(deliverables_dir).is_dir():
                if any(p.is_file() for p in Path(deliverables_dir).rglob("*")):
                    first_deliverable_ms = rel_ms()

            if name in READ_ONLY_TOOLS or name.startswith("read_") or name.startswith("list_"):
                stats["read_tool_calls"] += 1
                sig = canonical_json({"name": name, "args": fargs, "result": hashlib.sha256(res_text.encode()).hexdigest()[:16]})
            else:
                # Non-read-only call: track args signature but require workspace state progress for stagnation.
                sig = canonical_json({"name": name, "args": fargs, "result": hashlib.sha256(res_text.encode()).hexdigest()[:16]})

            if sig == prev_sig and not made_progress_in_turn:
                stagnant_streak += 1
            else:
                stagnant_streak = 0
            prev_sig = sig
            stats["loop_stagnant_streak_max"] = max(stats["loop_stagnant_streak_max"], stagnant_streak)

        # stagnant_streak counts consecutive identical repeats AFTER the first occurrence.
        # First repeat (2nd occurrence) -> 1, second repeat (3rd occurrence) -> 2 -> nudge strategy switch.
        if stagnant_streak >= int(loop_stop_threshold):
            finish_reason = "loop_stagnation_stopped"
            finish_detail = f"repeated identical tool/result signatures {stagnant_streak + 1} times with no workspace progress"
            break
        nudge_point = max(0, int(loop_repeat_threshold) - 1)
        if stagnant_streak == nudge_point or (stagnant_streak > nudge_point and stagnant_streak % max(1, int(loop_repeat_threshold)) == 0):
            stats["loop_nudges"] += 1
            messages.append({"role": "user", "content": LOOP_NUDGE_TEXT})
            emit({"type": "policy_reminder", "kind": "loop_strategy_switch", "round": rnd, "repeat_streak": stagnant_streak})

    else:
        finish_reason = "max_rounds_exceeded"
        finish_detail = f"reached max_rounds={max_rounds} without final model completion"

    t_clean0 = clock()
    if cleanup_fn is not None:
        try:
            cleanup_fn()
        except Exception:
            pass
    cleanup_ms = round((clock() - t_clean0) * 1000.0, 2)
    wall_mono = round(clock() - t0_mono, 4)
    wall_clock = round(time.time() - t0_wall, 4)
    drift = round(wall_clock - wall_mono, 4)

    return {
        "schema": SCHEMA_REFERENCE_LOOP_RESULT,
        "producer_kind": PRODUCER_KIND,
        "model": model,
        "temperature_explicit": temperature is not None,
        "temperature_sent": temperature,
        "finish_reason": finish_reason,
        "finish_detail": finish_detail,
        "completed": finish_reason == "completed",
        "stats": stats,
        "timings": {
            "config_load_ms": round(float(config_load_ms), 2),
            "model_wait_ms": round(model_wait_ms, 2),
            "tool_exec_ms": round(tool_exec_ms, 2),
            "first_tool_success_ms": first_tool_success_ms,
            "first_deliverable_ms": first_deliverable_ms,
            "last_progress_ms": last_progress_ms,
            "end_ms": rel_ms(),
            "cleanup_ms": cleanup_ms,
            "wall_seconds_monotonic": wall_mono,
            "wall_seconds_clock": wall_clock,
            "clock_drift_seconds": drift,
            "sleep_or_suspend_suspected": drift > max(5.0, 0.25 * max(wall_mono, 0.01)),
            "concurrency": int(concurrency),
            "loadavg": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
        },
        "budgets": {
            "max_rounds": int(max_rounds),
            "max_requests": int(max_requests),
            "wall_budget_seconds": float(wall_budget_seconds),
            "loop_repeat_threshold": int(loop_repeat_threshold),
            "proxy_budget_denied": proxy_budget_denied,
        },
        "final_text": final_text,
        "messages": messages,
    }


def classify_budget_failures(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Split timeout vs round-cap vs request-cap vs loop phenomena by harness (never equate to proven root cause)."""
    by_harness: Dict[str, Dict[str, int]] = {}
    total = 0
    for r in rows:
        is_timeout = r.get("run_status") == "TIMEOUT" or bool(r.get("timed_out"))
        finish = str(r.get("finish_reason") or r.get("direct_finish_reason") or "")
        cap = bool(r.get("cap") or r.get("request_cap") or finish in ("max_rounds_exceeded", "request_budget_exceeded"))
        proxy_denied = bool(r.get("proxy_budget_denied") or finish == "request_budget_exceeded")
        if not (is_timeout or cap or proxy_denied or r.get("loop_stagnation") or finish == "loop_stagnation_stopped"):
            continue
        total += 1
        h = str(r.get("harness") or r.get("host") or "unknown")
        bucket = by_harness.setdefault(h, {"wall_timeout": 0, "round_cap": 0, "request_cap_or_429_40": 0, "loop_phenomenon": 0, "other_budget": 0})
        if proxy_denied or finish == "request_budget_exceeded":
            bucket["request_cap_or_429_40"] += 1
        elif finish == "loop_stagnation_stopped" or r.get("loop_stagnation"):
            bucket["loop_phenomenon"] += 1
        elif is_timeout:
            bucket["wall_timeout"] += 1
        elif finish == "max_rounds_exceeded" or r.get("cap"):
            bucket["round_cap"] += 1
        else:
            bucket["other_budget"] += 1
    return {
        "budget_related_total": total,
        "by_harness": by_harness,
        "note": "超时/触顶/请求上限是现象分类；只有重复工具签名且工作区无进展（loop_stagnation）才判为空转证据，不能由到达上限直接推出空转根因。",
    }
