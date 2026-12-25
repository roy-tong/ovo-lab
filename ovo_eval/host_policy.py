"""Host and gateway launch/probe policy helpers (F-HAR-01..07 / WO-09).

Offline-deterministic config transforms and probe classifiers. Online probes are
never run implicitly; unverified adapters (command=[]) never count as verified.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

COLLABORATION_TOOL_NAMES = frozenset({
    "list_agent_models", "spawn_agent", "wait", "wait_agent", "send_message",
    "send_input", "close_agent", "resume_agent",
})
EXEC_TOOL_NAMES = frozenset({
    "exec_command", "shell", "shell_command", "exec", "run_command", "bash",
})
KIMI_K3_TEMPERATURE_RULE = {"mode": "omit_or_exact", "allowed_explicit": [1.0]}


def strip_tool_search_tools(anthropic_payload: Mapping[str, Any]) -> Tuple[Dict[str, Any], int]:
    """Remove tool_search / defer_loading entries for gateways returning E10004."""
    body = copy.deepcopy(dict(anthropic_payload or {}))
    tools = body.get("tools")
    removed = 0
    if isinstance(tools, list):
        kept = []
        for t in tools:
            if not isinstance(t, dict):
                kept.append(t)
                continue
            ttype = str(t.get("type") or "")
            tname = str(t.get("name") or "")
            if ttype.startswith("tool_search") or t.get("defer_loading") is True or tname == "ToolSearch":
                removed += 1
                continue
            t_clean = {k: v for k, v in t.items() if k != "defer_loading"}
            kept.append(t_clean)
        body["tools"] = kept
    return body, removed


def write_kimi_isolated_mcp_config(
    home_dir: Path,
    mcp_servers: Mapping[str, Any],
    *,
    allowed_isolated_root: Optional[Path] = None,
) -> Path:
    """Write <HOME>/.kimi-code/mcp.json inside an isolated HOME only (never real user HOME)."""
    h = Path(home_dir).expanduser().resolve()
    real_home = Path.home().resolve()
    if h == real_home or h == real_home / ".kimi-code" or real_home / ".kimi-code" in h.parents:
        raise PermissionError("refusing to write real user ~/.kimi-code/mcp.json; provide an isolated run HOME")
    if allowed_isolated_root is not None:
        root_r = Path(allowed_isolated_root).resolve()
        if h != root_r and root_r not in h.parents:
            raise PermissionError("isolated home %s escapes designated isolated root %s" % (h, root_r))
    target = h / ".kimi-code" / "mcp.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"mcpServers": dict(mcp_servers)}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def build_codex_config_args(
    *,
    model: str,
    bridge_base_url: Optional[str] = None,
    native_responses_supported: bool = False,
    env_key: str = "OPENAI_API_KEY",
    extra_overrides: Optional[Sequence[str]] = None,
) -> List[str]:
    """Codex 0.180+ argv overrides: always wire_api='responses' (native endpoint or bridge)."""
    base_url = bridge_base_url or ("http://127.0.0.1:0/v1" if native_responses_supported else "")
    if not base_url:
        raise ValueError("native_responses_supported=False requires bridge_base_url for Codex 0.180")
    catalog = [{
        "slug": model,
        "model": model,
        "tool_mode": "shell_command",
        "multi_agent_version": "disabled",
    }]
    overrides = [
        'model="%s"' % model,
        'model_provider="sbx_eval_gateway"',
        'model_providers.sbx_eval_gateway.name="SbxEvalGateway"',
        'model_providers.sbx_eval_gateway.base_url="%s"' % base_url,
        'model_providers.sbx_eval_gateway.wire_api="responses"',
        'model_providers.sbx_eval_gateway.env_key="%s"' % env_key,
        "model_catalog_json=" + json.dumps(catalog, separators=(",", ":")),
        "multi_agent=false",
        "tool_suggest=false",
        "incremental_tools=false",
    ]
    for item in extra_overrides or []:
        low = item.lower().replace(" ", "")
        if 'wire_api="chat"' in low or "wire_api='chat'" in low:
            raise ValueError("Codex 0.180 removed wire_api='chat'; only wire_api='responses' is allowed (native or bridge)")
        if item.startswith("model="):
            raise ValueError("model override must use explicit model= parameter, not extra_overrides (no silent model swap)")
        overrides.append(item)
    argv = []
    for item in overrides:
        argv += ["-c", item]
    return argv


def normalize_codex_tool_list(
    raw_tools: Sequence[Mapping[str, Any]],
    *,
    exclude_collaboration: bool = True,
    require_exec_tool: bool = True,
) -> List[Dict[str, Any]]:
    """Unify tools across additional_tools namespaces and drop collaboration-only noise."""
    flat: List[Mapping[str, Any]] = []

    def collect(seq):
        for t in seq or []:
            if not isinstance(t, dict):
                continue
            if t.get("type") == "additional_tools" or isinstance(t.get("additional_tools"), list):
                collect(t.get("additional_tools") or [])
            elif t.get("type") == "namespace" or isinstance(t.get("tools"), list) and not t.get("name"):
                collect(t.get("tools") or [])
            else:
                flat.append(t)

    collect(raw_tools)
    out: List[Dict[str, Any]] = []
    seen = set()
    for t in flat:
        fn = t.get("function") if isinstance(t.get("function"), dict) else t
        name = str(fn.get("name") or t.get("name") or "")
        ns = str(t.get("namespace") or fn.get("namespace") or "")
        if not name:
            continue
        if exclude_collaboration and (name in COLLABORATION_TOOL_NAMES or ns == "collaboration"):
            continue
        norm = {
            "type": "function" if t.get("type") in (None, "function", "custom") else t.get("type"),
            "function": {
                "name": name,
                "description": str(fn.get("description") or t.get("description") or ""),
                "parameters": fn.get("parameters") or t.get("input_schema") or t.get("parameters") or {"type": "object", "properties": {}},
            },
        }
        if name not in seen:
            seen.add(name)
            out.append(norm)
    if require_exec_tool:
        names = {t["function"]["name"] for t in out}
        if not names or not (names & EXEC_TOOL_NAMES):
            raise ValueError(
                "Codex tool set has no shell/exec tool (got %s); refusing collaboration-only or empty tool surface" % sorted(names)[:12]
            )
    return out


def classify_gateway_model_probes(probe_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Classify per-model probe outcomes (listing alone never makes a model eligible)."""
    by_model: Dict[str, Dict[str, Any]] = {}
    for row in probe_rows:
        m = str(row.get("model") or "").strip()
        if not m:
            continue
        rec = by_model.setdefault(m, {"text_ok": False, "tools_ok": False, "statuses": [], "errors": []})
        st = row.get("status")
        rec["statuses"].append(st)
        if row.get("error_code"):
            rec["errors"].append(str(row.get("error_code")))
        kind = str(row.get("kind") or "text")
        if row.get("ok") or st == 200:
            if kind == "tools":
                rec["tools_ok"] = True
            else:
                rec["text_ok"] = True

    per_model = {}
    eligible_tools: List[str] = []
    text_only: List[str] = []
    isolated: List[str] = []
    for m, rec in sorted(by_model.items()):
        has_503 = 503 in rec["statuses"]
        if has_503 and not rec["text_ok"] and not rec["tools_ok"]:
            status = "isolated_upstream_503"
            isolated.append(m)
            usable = False
        elif rec["tools_ok"]:
            status = "tool_usable"
            eligible_tools.append(m)
            usable = True
        elif rec["text_ok"]:
            status = "text_only_tools_rejected_400"
            text_only.append(m)
            usable = False
        else:
            status = "unprobed_or_non_ok"
            usable = False
        per_model[m] = {
            "status": status, "usable_for_tools": usable,
            "text_ok": rec["text_ok"], "tools_ok": rec["tools_ok"], "statuses": rec["statuses"],
        }
    return {
        "eligible_tool_models": sorted(eligible_tools),
        "text_only_models": sorted(text_only),
        "isolated_503_models": sorted(isolated),
        "per_model": per_model,
        "policy": {
            "http_400_action": "stop_combination_immediately_no_retry_no_model_swap",
            "http_503_action": "bounded_backoff_then_isolate",
            "listing_alone_never_eligible": True,
        },
    }


def normalize_temperature_for_model(model: str, requested: Optional[float], *, gateway_rule: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    rule = dict(gateway_rule or {})
    if model == "kimi-k3" and not rule:
        rule = KIMI_K3_TEMPERATURE_RULE
    if not rule:
        return {"include": requested is not None, "value": requested, "adjustment": None}
    if rule.get("mode") == "omit_or_exact":
        if requested is None:
            return {"include": False, "value": None, "adjustment": "omitted_default_temperature"}
        allowed = rule.get("allowed_explicit") or [1.0]
        if any(float(requested) == float(v) for v in allowed):
            return {"include": True, "value": float(requested), "adjustment": None}
        raise ValueError(
            "field temperature=%s incompatible with model %s on this gateway (allowed: omit default or %s; gateway returns opaque E31001 for other values)"
            % (requested, model, allowed)
        )
    return {"include": requested is not None, "value": requested, "adjustment": None}


def offline_host_policy_probe(host: str, *, isolated_home: Path, mcp_servers: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Offline synthetic regression probes per host config rules (never marks session verified)."""
    host = str(host)
    checks: List[Dict[str, Any]] = []
    if host == "claude_code":
        body = {
            "model": "synthetic", "max_tokens": 16, "messages": [{"role": "user", "content": "hi"}],
            "tools": [
                {"type": "tool_search_20250305", "name": "tool_search"},
                {"name": "Read", "defer_loading": True, "input_schema": {"type": "object"}},
                {"name": "mcp__product__status", "input_schema": {"type": "object"}},
            ],
        }
        clean, removed = strip_tool_search_tools(body)
        ok = removed == 2 and all(not str(t.get("type") or "").startswith("tool_search") for t in clean["tools"]) and all("defer_loading" not in t for t in clean["tools"])
        checks.append({"check": "claude_tool_search_disabled_and_stripped", "ok": ok, "removed": removed,
                       "env": {"ENABLE_TOOL_SEARCH": "false"}})
    elif host == "kimi_code":
        p = write_kimi_isolated_mcp_config(isolated_home, mcp_servers or {"adovo": {"command": "adovo-mcp", "args": []}},
                                           allowed_isolated_root=isolated_home)
        doc = json.loads(p.read_text(encoding="utf-8"))
        servers = list((doc.get("mcpServers") or {}).keys())
        ok = bool(servers) and p.parent.name == ".kimi-code" and str(p).startswith(str(Path(isolated_home).resolve()))
        checks.append({"check": "kimi_user_level_mcp_in_isolated_home", "ok": ok, "config_path": str(p), "servers": servers})
    elif host == "codex":
        a1 = build_codex_config_args(model="model-one", bridge_base_url="http://127.0.0.1:9999/v1")
        a2 = build_codex_config_args(model="model-two", bridge_base_url="http://127.0.0.1:9999/v1")
        def tool_template(argv):
            raw = [x[len("model_catalog_json="):] for i, x in enumerate(argv) if x.startswith("model_catalog_json=")][0]
            return [{k: v for k, v in row.items() if k not in ("slug", "model")} for row in json.loads(raw)]
        cat1 = tool_template(a1)
        cat2 = tool_template(a2)
        has_wire_chat = any('wire_api="chat"' in x for x in a1)
        only_collab_rejected = False
        try:
            normalize_codex_tool_list([{"type": "function", "name": "wait"}, {"type": "function", "name": "list_agent_models"}])
        except ValueError:
            only_collab_rejected = True
        ok = not has_wire_chat and cat1 == cat2 and only_collab_rejected
        checks.append({"check": "codex_responses_bridge_fixed_catalog_and_exec_tools", "ok": ok, "native_vs_bridged": "bridged"})
    elif host == "direct_tools":
        from .reference_loop import build_chat_payload, PRODUCER_KIND

        b = build_chat_payload(model="kimi-k3", messages=[], tools=[], temperature=None)
        ok = "temperature" not in b and PRODUCER_KIND == "reference_loop"
        checks.append({"check": "reference_loop_omits_default_temperature_and_reported_separately", "ok": ok})
    else:
        ok = False
        checks.append({"check": "host_policy_known", "ok": False, "detail": "unknown host for offline policy probe"})
    return {"host": host, "offline_policy_ok": all(c.get("ok") for c in checks), "checks": checks, "session_verified": False}
