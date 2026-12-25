"""Local Responses API <-> Chat Completions protocol bridge (F-HAR-02 / F-HAR-04).

Pure translation + stateful SSE translator + optional loopback HTTP bridge server
for Codex hosts when gateway lacks /v1/responses. Native and bridged paths are
explicitly distinguished (bridge sets X-OVO-Bridge header).
"""
from __future__ import annotations

import http.client
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from .host_policy import COLLABORATION_TOOL_NAMES, EXEC_TOOL_NAMES, normalize_codex_tool_list

BRIDGE_HEADER = "X-OVO-Bridge"


def _text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                t = part.get("text")
                if isinstance(t, str):
                    parts.append(t)
        return "".join(parts)
    return ""


def _convert_tool_item(tool: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(tool, dict):
        return None
    if tool.get("type") == "function":
        if isinstance(tool.get("function"), dict):
            return dict(tool)
        return {
            "type": "function",
            "function": {
                "name": str(tool.get("name") or ""),
                "description": str(tool.get("description") or ""),
                "parameters": tool.get("parameters") or tool.get("input_schema") or {"type": "object", "properties": {}},
            },
        }
    return None


def responses_to_chat_request(
    body: Mapping[str, Any],
    *,
    exclude_collaboration: bool = True,
    require_exec_tool: bool = False,
) -> Dict[str, Any]:
    """Convert OpenAI Responses request to Chat Completions request preserving call IDs."""
    messages: List[Dict[str, Any]] = []
    instructions = body.get("instructions")
    if isinstance(instructions, str) and instructions.strip():
        messages.append({"role": "system", "content": instructions})

    inp = body.get("input")
    extra_tool_defs: List[Dict[str, Any]] = []
    if isinstance(inp, str):
        messages.append({"role": "user", "content": inp})
    elif isinstance(inp, list):
        pending_tool_calls: List[Dict[str, Any]] = []
        for item in inp:
            if not isinstance(item, dict):
                continue
            itype = item.get("type")
            if itype == "additional_tools" or isinstance(item.get("additional_tools"), list):
                extra_tool_defs.extend(item.get("additional_tools") or [])
                continue
            if itype == "function_call" or (item.get("call_id") and item.get("name")):
                call_id = str(item.get("call_id") or item.get("id") or "")
                args = item.get("arguments")
                if not isinstance(args, str):
                    args = json.dumps(args or {}, ensure_ascii=False)
                pending_tool_calls.append({
                    "id": call_id, "type": "function",
                    "function": {"name": str(item.get("name") or ""), "arguments": args},
                })
                continue
            if itype == "function_call_output" or ("call_id" in item and "output" in item):
                if pending_tool_calls:
                    messages.append({"role": "assistant", "content": "", "tool_calls": pending_tool_calls})
                    pending_tool_calls = []
                out = item.get("output")
                messages.append({
                    "role": "tool",
                    "tool_call_id": str(item.get("call_id") or ""),
                    "content": out if isinstance(out, str) else json.dumps(out, ensure_ascii=False),
                })
                continue
            if pending_tool_calls:
                messages.append({"role": "assistant", "content": "", "tool_calls": pending_tool_calls})
                pending_tool_calls = []
            role = str(item.get("role") or ("assistant" if itype == "message" and item.get("role") == "assistant" else "user"))
            if item.get("role") in ("system", "developer"):
                role = "system" if item.get("role") == "system" else "system"
            content = _text_from_content(item.get("content"))
            messages.append({"role": role if role in ("system", "user", "assistant") else "user", "content": content})
        if pending_tool_calls:
            messages.append({"role": "assistant", "content": "", "tool_calls": pending_tool_calls})

    tools: List[Dict[str, Any]] = []
    raw_tools = list(body.get("tools") or []) + extra_tool_defs
    for t in raw_tools:
        if isinstance(t, dict) and (t.get("type") == "additional_tools" or isinstance(t.get("additional_tools"), list)):
            conv_list = normalize_codex_tool_list([t], exclude_collaboration=exclude_collaboration, require_exec_tool=False)
            tools.extend(conv_list)
            continue
        if isinstance(t, dict):
            name = str(t.get("name") or (t.get("function") or {}).get("name") or "")
            ns = str(t.get("namespace") or "")
            if exclude_collaboration and (name in COLLABORATION_TOOL_NAMES or ns == "collaboration"):
                continue
            ct = _convert_tool_item(t)
            if ct and ct["function"].get("name"):
                tools.append(ct)
    # Deduplicate tool names preserving first order.
    dedup: List[Dict[str, Any]] = []
    seen = set()
    for t in tools:
        n = t["function"]["name"]
        if n not in seen:
            seen.add(n)
            dedup.append(t)
    if require_exec_tool:
        normalize_codex_tool_list(dedup, exclude_collaboration=exclude_collaboration, require_exec_tool=True)

    out: Dict[str, Any] = {"model": str(body.get("model") or ""), "messages": messages}
    if dedup:
        out["tools"] = dedup
        out["tool_choice"] = body.get("tool_choice") if body.get("tool_choice") in ("auto", "none", "required") else "auto"
    if body.get("max_output_tokens") is not None:
        out["max_tokens"] = int(body["max_output_tokens"])
    if body.get("temperature") is not None:
        out["temperature"] = body["temperature"]
    if body.get("stream") is not None:
        out["stream"] = bool(body["stream"])
        if out["stream"]:
            out["stream_options"] = {"include_usage": True}
    return out


def _usage_out(usage: Optional[Mapping[str, Any]]) -> Dict[str, int]:
    u = dict(usage or {})
    tin = int(u.get("prompt_tokens") or u.get("input_tokens") or 0)
    tout = int(u.get("completion_tokens") or u.get("output_tokens") or 0)
    tot = int(u.get("total_tokens") or (tin + tout))
    return {"input_tokens": tin, "output_tokens": tout, "total_tokens": tot}


def chat_to_responses_response(chat_resp: Mapping[str, Any], *, response_id: str = "") -> Dict[str, Any]:
    rid = response_id or ("resp_%s" % str(int(time.time() * 1000)))
    if chat_resp.get("error"):
        return {
            "id": rid, "object": "response", "created_at": int(time.time()), "status": "failed",
            "model": str(chat_resp.get("model") or ""), "output": [],
            "error": chat_resp.get("error"), "usage": _usage_out(chat_resp.get("usage")),
        }
    choices = chat_resp.get("choices") or []
    msg = (choices[0].get("message") or {}) if choices and isinstance(choices[0], dict) else {}
    finish = (choices[0].get("finish_reason") if choices and isinstance(choices[0], dict) else "") or "stop"
    output: List[Dict[str, Any]] = []
    text = msg.get("content") or ""
    if text:
        output.append({
            "type": "message", "id": "msg_%s" % rid[-8:], "status": "completed", "role": "assistant",
            "content": [{"type": "output_text", "text": str(text), "annotations": []}],
        })
    for tc in msg.get("tool_calls") or []:
        fn = (tc or {}).get("function") or {}
        args = fn.get("arguments")
        if not isinstance(args, str):
            args = json.dumps(args or {}, ensure_ascii=False)
        output.append({
            "type": "function_call", "id": "fc_%s" % str(tc.get("id") or "")[-8:],
            "call_id": str(tc.get("id") or ""), "name": str(fn.get("name") or ""), "arguments": args,
            "status": "completed",
        })
    status = "incomplete" if finish == "length" else "completed"
    out = {
        "id": rid, "object": "response", "created_at": int(time.time()), "status": status,
        "model": str(chat_resp.get("model") or ""), "output": output,
        "error": None, "usage": _usage_out(chat_resp.get("usage")),
    }
    if status == "incomplete":
        out["incomplete_details"] = {"reason": "max_output_tokens"}
    return out


class ResponsesStreamTranslator:
    """Convert Chat Completions SSE chunks into ordered Responses SSE events."""

    def __init__(self, *, model: str = "", response_id: str = "") -> None:
        self.response_id = response_id or ("resp_%d" % int(time.time() * 1000))
        self.model = model
        self.text = ""
        self.text_open = False
        self.tool_calls: Dict[int, Dict[str, str]] = {}
        self.usage: Dict[str, int] = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        self.finished = False
        self.cancelled = False
        self.failed_error: Optional[Any] = None
        self.seq = 0

    def _ev(self, etype: str, payload: Mapping[str, Any]) -> Dict[str, Any]:
        self.seq += 1
        d = dict(payload)
        d["type"] = etype
        d["sequence_number"] = self.seq
        return d

    def start(self) -> List[Dict[str, Any]]:
        return [
            self._ev("response.created", {"response": {
                "id": self.response_id, "object": "response", "created_at": int(time.time()),
                "status": "in_progress", "model": self.model, "output": [],
            }}),
        ]

    def cancel(self) -> None:
        self.cancelled = True

    def feed_chunk(self, chunk: Mapping[str, Any]) -> List[Dict[str, Any]]:
        if self.finished or self.cancelled:
            return []
        if chunk.get("error"):
            self.failed_error = chunk.get("error")
            return self.finish(force_failed=True)
        if chunk.get("model") and not self.model:
            self.model = str(chunk["model"])
        if isinstance(chunk.get("usage"), dict) and chunk["usage"]:
            self.usage = _usage_out(chunk["usage"])
        choices = chunk.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            return []
        choice = choices[0]
        delta = choice.get("delta") or {}
        events: List[Dict[str, Any]] = []

        content = delta.get("content")
        if isinstance(content, str) and content:
            if not self.text_open:
                self.text_open = True
                idx = self._next_output_index()
                events.append(self._ev("response.output_item.added", {
                    "output_index": idx,
                    "item": {"type": "message", "id": "msg_%s" % self.response_id[-6:], "status": "in_progress",
                             "role": "assistant", "content": []},
                }))
            self.text += content
            events.append(self._ev("response.output_text.delta", {
                "item_id": "msg_%s" % self.response_id[-6:], "output_index": self._text_index(),
                "content_index": 0, "delta": content,
            }))

        for tc in delta.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            idx = int(tc.get("index") if tc.get("index") is not None else len(self.tool_calls))
            if idx not in self.tool_calls:
                cid = str(tc.get("id") or "call_%d_%d" % (int(time.time() * 1000), idx))
                self.tool_calls[idx] = {"call_id": cid, "id": "fc_" + cid[-8:], "name": "", "arguments": ""}
                events.append(self._ev("response.output_item.added", {
                    "output_index": self._tool_output_index(idx),
                    "item": {"type": "function_call", "id": self.tool_calls[idx]["id"], "call_id": cid,
                             "name": "", "arguments": "", "status": "in_progress"},
                }))
            entry = self.tool_calls[idx]
            if tc.get("id"):
                old_cid = entry["call_id"]
                entry["call_id"] = str(tc["id"])
                entry["id"] = "fc_" + entry["call_id"][-8:]
            fn = tc.get("function") or {}
            if fn.get("name"):
                entry["name"] += str(fn["name"])
            if fn.get("arguments"):
                frag = str(fn["arguments"])
                entry["arguments"] += frag
                events.append(self._ev("response.function_call_arguments.delta", {
                    "item_id": entry["id"], "output_index": self._tool_output_index(idx),
                    "call_id": entry["call_id"], "delta": frag,
                }))
        return events

    def _next_output_index(self) -> int:
        return 0

    def _text_index(self) -> int:
        return 0

    def _tool_output_index(self, idx: int) -> int:
        return (1 if self.text or self.text_open else 0) + idx

    def finish(self, *, force_failed: bool = False, finish_reason: str = "stop") -> List[Dict[str, Any]]:
        if self.finished:
            return []
        self.finished = True
        events: List[Dict[str, Any]] = []
        if force_failed or self.failed_error is not None:
            err = self.failed_error or {"code": "bridge_error", "message": "upstream failed before completion"}
            events.append(self._ev("response.failed", {
                "response": {"id": self.response_id, "object": "response", "created_at": int(time.time()),
                             "status": "failed", "model": self.model, "output": [], "error": err, "usage": self.usage},
            }))
            return events
        if self.cancelled:
            events.append(self._ev("response.incomplete", {
                "response": {"id": self.response_id, "object": "response", "created_at": int(time.time()),
                             "status": "incomplete", "incomplete_details": {"reason": "cancelled"},
                             "model": self.model, "output": self._collect_output(), "error": None, "usage": self.usage},
            }))
            return events

        # Close text item if opened.
        if self.text_open:
            mid = "msg_%s" % self.response_id[-6:]
            events.append(self._ev("response.output_text.done", {
                "item_id": mid, "output_index": 0, "content_index": 0, "text": self.text,
            }))
            events.append(self._ev("response.content_part.done", {
                "item_id": mid, "output_index": 0, "content_index": 0,
                "part": {"type": "output_text", "text": self.text, "annotations": []},
            }))
            events.append(self._ev("response.output_item.done", {
                "output_index": 0,
                "item": {"type": "message", "id": mid, "status": "completed", "role": "assistant",
                         "content": [{"type": "output_text", "text": self.text, "annotations": []}]},
            }))

        for idx in sorted(self.tool_calls):
            e = self.tool_calls[idx]
            oi = self._tool_output_index(idx)
            events.append(self._ev("response.function_call_arguments.done", {
                "item_id": e["id"], "output_index": oi, "call_id": e["call_id"], "arguments": e["arguments"],
            }))
            events.append(self._ev("response.output_item.done", {
                "output_index": oi,
                "item": {"type": "function_call", "id": e["id"], "call_id": e["call_id"], "name": e["name"],
                         "arguments": e["arguments"], "status": "completed"},
            }))

        status = "incomplete" if finish_reason == "length" else "completed"
        resp_obj: Dict[str, Any] = {
            "id": self.response_id, "object": "response", "created_at": int(time.time()),
            "status": status, "model": self.model, "output": self._collect_output(),
            "error": None, "usage": self.usage,
        }
        if status == "incomplete":
            resp_obj["incomplete_details"] = {"reason": "max_output_tokens"}
        events.append(self._ev("response.completed" if status == "completed" else "response.incomplete", {"response": resp_obj}))
        return events

    def _collect_output(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if self.text_open or self.text:
            out.append({"type": "message", "id": "msg_%s" % self.response_id[-6:], "status": "completed" if self.finished and not self.cancelled else "in_progress",
                        "role": "assistant", "content": [{"type": "output_text", "text": self.text, "annotations": []}]})
        for idx in sorted(self.tool_calls):
            e = self.tool_calls[idx]
            out.append({"type": "function_call", "id": e["id"], "call_id": e["call_id"], "name": e["name"],
                        "arguments": e["arguments"], "status": "completed" if self.finished and not self.cancelled else "in_progress"})
        return out


def start_loopback_bridge(
    *,
    upstream_base_url: str,
    upstream_token: str = "",
    model_alias_map: Optional[Mapping[str, str]] = None,
) -> Tuple[ThreadingHTTPServer, str]:
    """Start a local /v1/responses -> upstream Chat Completions HTTP bridge on 127.0.0.1."""
    from urllib.parse import urlsplit as _split

    parsed = _split(upstream_base_url)

    class BridgeHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length)
            try:
                req = json.loads(raw.decode("utf-8"))
            except ValueError:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b'{"error":"invalid json"}')
                return
            model = str(req.get("model") or "")
            if model_alias_map and model in model_alias_map:
                model = model_alias_map[model]
                req["model"] = model
            chat_body = responses_to_chat_request(req, require_exec_tool=False)
            is_stream = bool(chat_body.get("stream"))
            up_path = (parsed.path.rstrip("/") or "/v1") + "/chat/completions"
            conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
            conn = conn_cls(parsed.hostname, parsed.port, timeout=120)
            headers = {"Content-Type": "application/json", "Connection": "close"}
            if upstream_token:
                headers["Authorization"] = "Bearer " + upstream_token
            cancelled = False
            try:
                conn.request("POST", up_path, body=json.dumps(chat_body).encode("utf-8"), headers=headers)
                resp = conn.getresponse()
                if not is_stream:
                    data = resp.read()
                    if resp.status != 200:
                        try:
                            err_doc = json.loads(data.decode("utf-8"))
                        except ValueError:
                            err_doc = {"message": data.decode("utf-8", errors="replace")[:1000]}
                        out = json.dumps({"error": err_doc}).encode("utf-8")
                        self.send_response(resp.status if resp.status >= 400 else 500)
                        self.send_header("Content-Type", "application/json")
                        self.send_header(BRIDGE_HEADER, "responses-to-chat")
                        self.send_header("Content-Length", str(len(out)))
                        self.end_headers()
                        self.wfile.write(out)
                        return
                    try:
                        chat_doc = json.loads(data.decode("utf-8"))
                    except ValueError:
                        chat_doc = {"error": "upstream non-JSON response"}
                    out_doc = chat_to_responses_response(chat_doc)
                    out = json.dumps(out_doc, ensure_ascii=False).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header(BRIDGE_HEADER, "responses-to-chat")
                    self.send_header("Content-Length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)
                    return

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.send_header(BRIDGE_HEADER, "responses-to-chat")
                self.end_headers()

                tr = ResponsesStreamTranslator(model=model)
                for ev in tr.start():
                    self.wfile.write(("event: %s\ndata: %s\n\n" % (ev["type"], json.dumps(ev, ensure_ascii=False))).encode("utf-8"))
                    self.wfile.flush()
                buf = b""
                finish_reason = "stop"
                while True:
                    chunk_bytes = resp.read(4096)
                    if not chunk_bytes:
                        break
                    buf += chunk_bytes
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        s = line.decode("utf-8", errors="replace").strip()
                        if not s.startswith("data:"):
                            continue
                        payload_s = s[5:].strip()
                        if payload_s == "[DONE]":
                            for ev in tr.finish(finish_reason=finish_reason):
                                self.wfile.write(("event: %s\ndata: %s\n\n" % (ev["type"], json.dumps(ev, ensure_ascii=False))).encode("utf-8"))
                            self.wfile.flush()
                            return
                        try:
                            ch = json.loads(payload_s)
                        except ValueError:
                            continue
                        fr = ((ch.get("choices") or [{}])[0] or {}).get("finish_reason")
                        if fr:
                            finish_reason = str(fr)
                        for ev in tr.feed_chunk(ch):
                            self.wfile.write(("event: %s\ndata: %s\n\n" % (ev["type"], json.dumps(ev, ensure_ascii=False))).encode("utf-8"))
                            self.wfile.flush()
                for ev in tr.finish(finish_reason=finish_reason):
                    self.wfile.write(("event: %s\ndata: %s\n\n" % (ev["type"], json.dumps(ev, ensure_ascii=False))).encode("utf-8"))
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                cancelled = True
            finally:
                conn.close()
        # keep cancellation state visible on handler instance
        cancelled = False

    server = ThreadingHTTPServer(("127.0.0.1", 0), BridgeHandler)
    server.daemon_threads = True
    th = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    th.start()
    url = "http://127.0.0.1:%d/v1" % int(server.server_address[1])
    return server, url
