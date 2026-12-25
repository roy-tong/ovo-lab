"""Offline unit tests for WO-09 host/gateway policy and WO-10 reference loop/bridge."""
from __future__ import annotations

import http.server
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from ovo_eval import host_policy, reference_loop as rl, responses_bridge as rb


def _tc_resp(tool_name: str, args: dict, call_id: str = "call_1"):
    return {
        "ok": True, "status": 200, "wall_ms": 5.0,
        "body": {"choices": [{"finish_reason": "tool_calls", "message": {
            "content": "", "tool_calls": [{"id": call_id, "type": "function",
                                            "function": {"name": tool_name, "arguments": json.dumps(args)}}],
        }}], "usage": {"prompt_tokens": 5, "completion_tokens": 3}},
    }


def _final_resp(text: str = "done"):
    return {"ok": True, "status": 200, "wall_ms": 3.0,
            "body": {"choices": [{"finish_reason": "stop", "message": {"content": text}}],
                     "usage": {"prompt_tokens": 4, "completion_tokens": 2}}}


class ReferenceLoopTests(unittest.TestCase):
    def test_loop_detection_nudges_then_stops_with_provenance(self):
        msgs_sent = []

        def chat_fn(payload, timeout):
            msgs_sent.append(payload["messages"])
            return _tc_resp("read_file", {"path": "a.txt"})

        res = rl.run_reference_loop(
            chat_fn=chat_fn,
            execute_tool=lambda n, a: {"content": "same-content"},
            initial_messages=[{"role": "user", "content": "do task"}],
            tools_schema=[], model="m1",
            max_rounds=15, loop_repeat_threshold=3, loop_stop_threshold=5,
            monotonic_fn=None,
        )
        self.assertEqual("reference_loop", res["producer_kind"])
        self.assertEqual("loop_stagnation_stopped", res["finish_reason"])
        self.assertFalse(res["completed"])
        self.assertGreaterEqual(res["stats"]["loop_nudges"], 1)
        self.assertTrue(any("转换策略" in str(m.get("content") or "") for m in msgs_sent[-1] if m.get("role") == "user"))

    def test_budget_60_and_80_checkpoints_deterministic_clock(self):
        fake_t = [0.0]

        def clock():
            return fake_t[0]

        def chat_fn(payload, timeout):
            fake_t[0] += 100.0  # 100s per model call; budget=400s -> 60% at 250s, 80% at 320s
            return _tc_resp("write_file", {"path": "deliverables/a.json", "content": "{}"})

        with tempfile.TemporaryDirectory() as td:
            res = rl.run_reference_loop(
                chat_fn=chat_fn,
                execute_tool=lambda n, a: {"ok": True},
                initial_messages=[{"role": "user", "content": "task"}],
                tools_schema=[], model="m1",
                max_rounds=20, max_requests=40, wall_budget_seconds=400.0,
                monotonic_fn=clock,
            )
        self.assertEqual("wall_budget_exhausted", res["finish_reason"])
        self.assertIn("wall_60", res["stats"]["budget_checkpoints_hit"])
        self.assertIn("wall_80", res["stats"]["budget_checkpoints_hit"])
        self.assertEqual(4, res["stats"]["rounds"])

    def test_request_cap_and_max_rounds_distinct(self):
        r_cap = rl.run_reference_loop(
            chat_fn=lambda p, t: _tc_resp("read_file", {"path": "x"}),
            execute_tool=lambda n, a: {"content": "v"},
            initial_messages=[{"role": "user", "content": "x"}], tools_schema=[], model="m",
            max_rounds=22, max_requests=3,
        )
        self.assertEqual("request_budget_exceeded", r_cap["finish_reason"])
        self.assertEqual(3, r_cap["stats"]["request_count"])

        r_rounds = rl.run_reference_loop(
            chat_fn=lambda p, t: _tc_resp("write_file", {"path": "x", "content": str(time.time())}),
            execute_tool=lambda n, a: {"ok": True},
            initial_messages=[{"role": "user", "content": "x"}], tools_schema=[], model="m",
            max_rounds=4, max_requests=40,
        )
        self.assertEqual("max_rounds_exceeded", r_rounds["finish_reason"])

    def test_temperature_omitted_default_explicit_kept_and_kimi_rule_clear_error(self):
        self.assertNotIn("temperature", rl.build_chat_payload(model="kimi-k3", messages=[], tools=[], temperature=None))
        self.assertEqual(1.0, rl.build_chat_payload(model="kimi-k3", messages=[], tools=[], temperature=1.0)["temperature"])
        self.assertEqual(0.2, rl.build_chat_payload(model="kimi-k3", messages=[], tools=[], temperature=0.2)["temperature"])

        self.assertFalse(host_policy.normalize_temperature_for_model("kimi-k3", None)["include"])
        self.assertTrue(host_policy.normalize_temperature_for_model("kimi-k3", 1.0)["include"])
        with self.assertRaises(ValueError) as ctx:
            host_policy.normalize_temperature_for_model("kimi-k3", 0.2)
        self.assertIn("temperature", str(ctx.exception))
        self.assertIn("kimi-k3", str(ctx.exception))

    def test_http_400_never_retried_503_bounded_backoff_timeout_and_parse_error(self):
        calls = {"n": 0}

        def c400(p, t):
            calls["n"] += 1
            return {"ok": False, "status": 400, "error": "E31001 upstream_error"}

        r400 = rl.run_reference_loop(
            chat_fn=c400, execute_tool=lambda n, a: {}, initial_messages=[{"role": "user", "content": "x"}],
            tools_schema=[], model="m", backoff_base_seconds=0, sleep_fn=lambda s: None,
        )
        self.assertEqual("llm_config_error", r400["finish_reason"])
        self.assertEqual(1, r400["stats"]["request_count"])
        self.assertEqual(0, r400["stats"]["retry_attempts"])

        seq503 = [{"ok": False, "status": 503, "error": "upstream_model_unavailable"}] * 3 + [_final_resp()]
        idx = [0]

        def c503(p, t):
            r = seq503[min(idx[0], len(seq503) - 1)]
            idx[0] += 1
            return r

        r503_ok = rl.run_reference_loop(
            chat_fn=c503, execute_tool=lambda n, a: {}, initial_messages=[{"role": "user", "content": "x"}],
            tools_schema=[], model="m", read_retry_max=3, backoff_base_seconds=0, sleep_fn=lambda s: None,
        )
        self.assertTrue(r503_ok["completed"])
        self.assertEqual(3, r503_ok["stats"]["retry_attempts"])

        always503 = rl.run_reference_loop(
            chat_fn=lambda p, t: {"ok": False, "status": 503, "error": "unavailable"},
            execute_tool=lambda n, a: {}, initial_messages=[{"role": "user", "content": "x"}],
            tools_schema=[], model="m", read_retry_max=2, backoff_base_seconds=0, sleep_fn=lambda s: None,
        )
        self.assertEqual("llm_capacity_exhausted", always503["finish_reason"])
        self.assertEqual(3, always503["stats"]["http_503_count"])

        r_timeout = rl.run_reference_loop(
            chat_fn=lambda p, t: {"ok": False, "status": None, "client_timeout": True, "error": "client_timeout"},
            execute_tool=lambda n, a: {}, initial_messages=[{"role": "user", "content": "x"}],
            tools_schema=[], model="m", read_retry_max=1, backoff_base_seconds=0, sleep_fn=lambda s: None,
        )
        self.assertEqual("llm_client_timeout", r_timeout["finish_reason"])
        self.assertGreaterEqual(r_timeout["stats"]["client_timeout_count"], 1)

        r_parse = rl.run_reference_loop(
            chat_fn=lambda p, t: {"ok": False, "status": 200, "parse_error": True, "error": "invalid_json"},
            execute_tool=lambda n, a: {}, initial_messages=[{"role": "user", "content": "x"}],
            tools_schema=[], model="m",
        )
        self.assertEqual("llm_parse_error", r_parse["finish_reason"])
        self.assertEqual(1, r_parse["stats"]["llm_parse_error_count"])

    def test_write_tool_not_retried_and_budget_classifier(self):
        tcalls = []

        def chat_seq(p, t):
            if len(tcalls) == 0:
                return _tc_resp("write_file", {"path": "x"})
            return _final_resp()

        res = rl.run_reference_loop(
            chat_fn=chat_seq,
            execute_tool=lambda n, a: (tcalls.append(1) or {"error": "remote timeout indeterminate"}),
            initial_messages=[{"role": "user", "content": "x"}], tools_schema=[], model="m",
        )
        self.assertTrue(res["completed"])
        self.assertEqual(1, len(tcalls), "write tool never auto-retried on error/timeout")

        cls = rl.classify_budget_failures([
            {"run_status": "TIMEOUT", "harness": "claude_code"},
            {"run_status": "COMPLETED", "direct_finish_reason": "max_rounds_exceeded", "cap": True, "harness": "reference_loop"},
            {"run_status": "COMPLETED", "finish_reason": "request_budget_exceeded", "proxy_budget_denied": True, "harness": "codex"},
            {"run_status": "COMPLETED", "finish_reason": "loop_stagnation_stopped", "loop_stagnation": True, "harness": "direct_tools"},
        ])
        self.assertEqual(4, cls["budget_related_total"])
        self.assertEqual(1, cls["by_harness"]["claude_code"]["wall_timeout"])
        self.assertEqual(1, cls["by_harness"]["reference_loop"]["round_cap"])
        self.assertEqual(1, cls["by_harness"]["codex"]["request_cap_or_429_40"])
        self.assertEqual(1, cls["by_harness"]["direct_tools"]["loop_phenomenon"])


class HostPolicyTests(unittest.TestCase):
    def test_claude_tool_search_and_kimi_isolated_home(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "iso-home"
            c1 = host_policy.offline_host_policy_probe("claude_code", isolated_home=home)
            self.assertTrue(c1["offline_policy_ok"])
            self.assertFalse(c1["session_verified"])
            c2 = host_policy.offline_host_policy_probe("kimi_code", isolated_home=home, mcp_servers={"adovo": {"command": "adovo-mcp"}})
            self.assertTrue(c2["offline_policy_ok"])
            cfg = json.loads((home / ".kimi-code" / "mcp.json").read_text())
            self.assertIn("adovo", cfg["mcpServers"])
            with self.assertRaises(PermissionError):
                host_policy.write_kimi_isolated_mcp_config(Path.home(), {"x": {}})
            with self.assertRaises(PermissionError):
                host_policy.write_kimi_isolated_mcp_config(Path(td) / "other" / "iso-home", {"x": {}}, allowed_isolated_root=home)

    def test_codex_wire_api_fixed_catalog_and_additional_tools(self):
        with tempfile.TemporaryDirectory() as td:
            c3 = host_policy.offline_host_policy_probe("codex", isolated_home=Path(td) / "h")
            self.assertTrue(c3["offline_policy_ok"])
        with self.assertRaises(ValueError):
            host_policy.build_codex_config_args(model="m", bridge_base_url="http://127.0.0.1:1/v1",
                                                extra_overrides=['model_providers.x.wire_api="chat"'])
        tools = [
            {"type": "additional_tools", "additional_tools": [
                {"type": "function", "name": "exec_command", "parameters": {"type": "object"}},
                {"type": "function", "name": "wait"},
                {"type": "function", "name": "list_agent_models"},
            ]},
            {"type": "function", "name": "collab_tool", "namespace": "collaboration"},
        ]
        norm = host_policy.normalize_codex_tool_list(tools)
        self.assertEqual(["exec_command"], [t["function"]["name"] for t in norm])
        with self.assertRaises(ValueError):
            host_policy.normalize_codex_tool_list([{"type": "function", "name": "wait"}])

    def test_gateway_15_model_probe_classification(self):
        rows = []
        for m in ["gpt-5.6-sol", "gpt-5.6", "deepseek-v4", "deepseek-v4-flash", "glm-5.4", "minimax-m4", "kimi-k3", "qwen3-max", "model9", "model10"]:
            rows.append({"model": m, "kind": "tools", "status": 200, "ok": True})
        for m in ["gpt-5.5", "gpt-5.6-luna"]:
            rows.append({"model": m, "kind": "text", "status": 503, "error_code": "upstream_model_unavailable"})
            rows.append({"model": m, "kind": "tools", "status": 503, "error_code": "upstream_model_unavailable"})
        for m in ["gpt-6-astra", "gpt-6-sol", "gpt-6.1-sol"]:
            rows.append({"model": m, "kind": "text", "status": 200, "ok": True})
            rows.append({"model": m, "kind": "tools", "status": 400, "error_code": "E31001"})
        # One model only listed in /v1/models (never probed) -> not in eligible list.
        cls = host_policy.classify_gateway_model_probes(rows)
        self.assertEqual(10, len(cls["eligible_tool_models"]))
        self.assertEqual(["gpt-5.5", "gpt-5.6-luna"], cls["isolated_503_models"])
        self.assertEqual(["gpt-6-astra", "gpt-6-sol", "gpt-6.1-sol"], cls["text_only_models"])
        self.assertNotIn("gpt-5.5", cls["eligible_tool_models"])


class ResponsesBridgeTests(unittest.TestCase):
    def test_request_translation_preserves_call_ids_multiturn_and_additional_tools(self):
        body = {
            "model": "m", "instructions": "sys rule", "max_output_tokens": 512,
            "input": [
                {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "list files"}]},
                {"type": "function_call", "call_id": "call_abc", "name": "exec_command", "arguments": '{"command":"ls"}'},
                {"type": "function_call_output", "call_id": "call_abc", "output": "file1"},
                {"type": "additional_tools", "additional_tools": [
                    {"type": "function", "name": "exec_command", "parameters": {"type": "object", "properties": {"command": {"type": "string"}}}},
                    {"type": "function", "name": "wait"},
                ]},
            ],
            "tools": [{"type": "function", "name": "exec_command", "description": "run", "parameters": {"type": "object"}}],
        }
        chat = rb.responses_to_chat_request(body)
        roles = [m["role"] for m in chat["messages"]]
        self.assertEqual("system", roles[0])
        assistant_tc = [m for m in chat["messages"] if m["role"] == "assistant" and m.get("tool_calls")][0]
        self.assertEqual("call_abc", assistant_tc["tool_calls"][0]["id"])
        tool_msg = [m for m in chat["messages"] if m["role"] == "tool"][0]
        self.assertEqual("call_abc", tool_msg["tool_call_id"])
        self.assertEqual("file1", tool_msg["content"])
        names = [t["function"]["name"] for t in chat["tools"]]
        self.assertIn("exec_command", names)
        self.assertNotIn("wait", names)
        self.assertEqual(512, chat["max_tokens"])
        self.assertNotIn("temperature", chat)

    def test_nonstream_and_stream_translator_call_ids_end_error_cancel(self):
        chat_resp = {
            "id": "c1", "model": "m", "choices": [{"finish_reason": "tool_calls", "message": {
                "content": "", "tool_calls": [{"id": "call_xyz", "type": "function", "function": {"name": "exec_command", "arguments": '{"command":"pwd"}'}}],
            }}], "usage": {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19},
        }
        resp = rb.chat_to_responses_response(chat_resp)
        fc = [o for o in resp["output"] if o["type"] == "function_call"][0]
        self.assertEqual("call_xyz", fc["call_id"])
        self.assertEqual('{"command":"pwd"}', fc["arguments"])
        self.assertEqual(19, resp["usage"]["total_tokens"])
        self.assertEqual("completed", resp["status"])

        tr = rb.ResponsesStreamTranslator(model="m", response_id="resp_s1")
        evs = list(tr.start())
        chunks = [
            {"model": "m", "choices": [{"delta": {"content": "Hello "}}]},
            {"model": "m", "choices": [{"delta": {"content": "world"}}]},
            {"model": "m", "choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_s2", "type": "function", "function": {"name": "exec_command", "arguments": '{"comm'}}]}}]},
            {"model": "m", "choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'and":"ls"}'}}]}}]},
            {"model": "m", "choices": [{"delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 3, "completion_tokens": 5, "total_tokens": 8}},
        ]
        for ch in chunks:
            evs.extend(tr.feed_chunk(ch))
        evs.extend(tr.finish())
        types = [e["type"] for e in evs]
        self.assertEqual("response.created", types[0])
        self.assertEqual("response.completed", types[-1])
        self.assertEqual(1, types.count("response.completed"))
        done_args = [e["arguments"] for e in evs if e["type"] == "response.function_call_arguments.done"][0]
        self.assertEqual('{"command":"ls"}', done_args)
        comp = evs[-1]["response"]
        self.assertEqual(8, comp["usage"]["total_tokens"])
        fc_out = [o for o in comp["output"] if o["type"] == "function_call"][0]
        self.assertEqual("call_s2", fc_out["call_id"])
        self.assertEqual('{"command":"ls"}', fc_out["arguments"])

        # Error and cancel paths.
        tr_err = rb.ResponsesStreamTranslator(model="m")
        tr_err.start()
        e_evs = tr_err.feed_chunk({"error": {"code": "upstream_500", "message": "boom"}})
        self.assertEqual("response.failed", e_evs[-1]["type"])

        tr_c = rb.ResponsesStreamTranslator(model="m")
        tr_c.start()
        tr_c.cancel()
        c_evs = tr_c.finish()
        self.assertEqual("response.incomplete", c_evs[-1]["type"])
        self.assertEqual("cancelled", c_evs[-1]["response"]["incomplete_details"]["reason"])

    def test_loopback_http_bridge_end_to_end_stream_and_nonstream(self):
        def write_sse_chunk(w, obj):
            w.write(("data: " + json.dumps(obj) + "\n\n").encode("utf-8"))
            w.flush()

        class UpHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode())
                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    write_sse_chunk(self.wfile, {"model": "m", "choices": [{"delta": {"tool_calls": [
                        {"index": 0, "id": "call_http", "type": "function", "function": {"name": "exec_command", "arguments": '{"command":"echo hi"}'}}]}}]})
                    write_sse_chunk(self.wfile, {"model": "m", "choices": [{"delta": {}, "finish_reason": "tool_calls"}],
                                                  "usage": {"prompt_tokens": 4, "completion_tokens": 6, "total_tokens": 10}})
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                else:
                    out = json.dumps({"model": "m", "choices": [{"finish_reason": "stop", "message": {"content": "bridge ok"}}],
                                      "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), UpHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        bridge, url = rb.start_loopback_bridge(upstream_base_url=f"http://127.0.0.1:{srv.server_address[1]}/v1")
        try:
            # Non-stream
            req = urllib.request.Request(url + "/responses", data=json.dumps({"model": "m", "input": "hi"}).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual("responses-to-chat", r.headers.get(rb.BRIDGE_HEADER))
                doc = json.loads(r.read().decode())
                self.assertEqual("completed", doc["status"])
                self.assertEqual("bridge ok", doc["output"][0]["content"][0]["text"])

            # Stream
            req2 = urllib.request.Request(url + "/responses", data=json.dumps({
                "model": "m", "input": "run", "stream": True,
                "tools": [{"type": "function", "name": "exec_command", "parameters": {"type": "object"}}],
            }).encode(), headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req2, timeout=10) as r2:
                self.assertEqual("responses-to-chat", r2.headers.get(rb.BRIDGE_HEADER))
                text = r2.read().decode()
            datas = [json.loads(l[5:].strip()) for l in text.splitlines() if l.startswith("data:")]
            completed = [d for d in datas if d.get("type") == "response.completed"]
            self.assertEqual(1, len(completed))
            fcs = [o for o in completed[0]["response"]["output"] if o["type"] == "function_call"]
            self.assertEqual(1, len(fcs))
            self.assertEqual("call_http", fcs[0]["call_id"])
            self.assertEqual('{"command":"echo hi"}', fcs[0]["arguments"])
        finally:
            bridge.shutdown()
            bridge.server_close()
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
