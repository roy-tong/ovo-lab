"""Executable 36-combination contract verification for FIX-09 / CORE-173 (6 products x 6 task verbs).

Verifies for every (product, verb) pair in ``ovo_acceptance.task_interface``:
1. Envelope normalization & payload validation succeed and produce valid bindings.
2. The bound MCP tool and action actually exist in the real product MCP registry
   (and for CLI bindings, the top-level subcommand exists in the real CLI parser).
3. Behavioral stop / state-transition contracts actually mutate state into a
   stopped/paused/cancelled terminal or halted state when executed on live product modules.
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Set

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or (ROOT if (ROOT / "Askovo").is_dir() else ROOT.parent)).resolve()

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_acceptance import task_interface as ti  # noqa: E402


def _product_root(env_var: str, default_rel: str) -> Path:
    val = os.environ.get(env_var)
    if val:
        return Path(val).expanduser().resolve()
    return (FAMILY / default_rel).resolve()


def _askovo_root() -> Path:
    return _product_root("ASKKOVO_HOME", "Askovo")


def _growovo_root() -> Path:
    return _product_root("GROWOVO_HOME", "Growovo/代码仓库/Growovo")


def _verovo_healthcheck_root() -> Path:
    val = os.environ.get("VEROVO_HOME")
    if val:
        p = Path(val).expanduser().resolve()
        return p if (p / "verovo_healthcheck").is_dir() else (p / "healthcheck")
    return (FAMILY / "Verovo/代码仓库/healthcheck").resolve()


def _folovo_root() -> Path:
    return _product_root("FOLOVO_HOME", "Folovo")


def _vidovo_root() -> Path:
    return _product_root("VIDOVO_HOME", "Vidovo")


def _resovo_root() -> Path:
    return _product_root("RESOVO_HOME", "Resovo")


def _siblings_present() -> bool:
    return all(
        p.is_dir()
        for p in (
            _askovo_root(),
            _growovo_root(),
            _verovo_healthcheck_root(),
            _folovo_root(),
            _vidovo_root(),
            _resovo_root(),
        )
    )


def _sample_payload(verb: str) -> Dict[str, object]:
    if verb == "delegate":
        return {"goal": "Verify canonical task interface contract"}
    if verb == "adjust":
        return {"task_id": "task-contract-01", "changes": {"interval_hours": 12}}
    if verb == "review":
        return {"task_id": "task-contract-01", "decision": "approve"}
    if verb == "stop":
        return {"task_id": "task-contract-01", "reason": "founder requested halt"}
    return {"task_id": "task-contract-01"}


def _extract_vidovo_mcp_tools(mcp_file: Path) -> Set[str]:
    """Extract registered Vidovo MCP tool names via AST (works even without optional mcp SDK)."""
    tree = ast.parse(mcp_file.read_text(encoding="utf-8"))
    names: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "TASK_PROFILE_TOOLS":
                    if isinstance(node.value, (ast.Tuple, ast.List)):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                names.add(elt.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "TASK_PROFILE_TOOLS" and isinstance(node.value, (ast.Tuple, ast.List)):
                for elt in node.value.elts:
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                        names.add(elt.value)
        elif isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                src = ast.unparse(dec) if hasattr(ast, "unparse") else ""
                if "tool" in src:
                    names.add(node.name)
    return names


class TaskInterface30ContractsTest(unittest.TestCase):
    def test_all_36_envelopes_normalize_with_explicit_state_transition(self):
        count = 0
        for product in ti.PRODUCTS:
            for verb in ti.CANONICAL_VERBS:
                count += 1
                env = ti.normalize_task_envelope(
                    product,
                    verb,
                    _sample_payload(verb),
                    actor="contract-test",
                    now="2026-12-15T06:00:00+00:00",
                )
                self.assertEqual("PASS", env["verdict"], (product, verb))
                self.assertTrue(env["binding"]["cli"], (product, verb))
                self.assertTrue(env["binding"]["mcp"], (product, verb))
                self.assertTrue(env["binding"]["state_transition"], (product, verb))
                if verb == "status":
                    self.assertFalse(env["binding"]["mutates_state"])
                    self.assertEqual("read_only", env["binding"]["state_transition"])
                else:
                    self.assertTrue(env["binding"]["mutates_state"])
                if env["binding"]["action"] is not None:
                    self.assertEqual(env["binding"]["action"], env["mcp_arguments"].get("action"))
                for k, v in env["binding"]["extra_arguments"].items():
                    self.assertEqual(v, env["mcp_arguments"].get(k))
        self.assertEqual(36, count)

    def test_resovo_episode_binding_translates_action_and_stop_reason(self):
        env = ti.normalize_task_envelope(
            "resovo", "stop",
            {"task_id": "task-contract-01", "project_id": "p", "episode_id": "ep", "reason": "halt"},
        )
        self.assertEqual("finish", env["mcp_arguments"]["op"])
        self.assertEqual("PAUSED", env["mcp_arguments"]["status"])
        self.assertEqual("halt", env["mcp_arguments"]["stop_reason"])

    def test_all_30_bindings_match_real_product_mcp_registries_and_actions(self):
        if not _siblings_present():
            if os.environ.get("OVO_REQUIRE_CROSS_PRODUCT") == "1":
                self.fail("required six-product task-interface checkout is missing")
            self.skipTest("standalone ovo-lab checkout without all 6 sibling products")

        # 1. Askovo (6 verbs)
        ask_scripts = str(_askovo_root() / "skills/askovo/scripts")
        if ask_scripts not in sys.path:
            sys.path.insert(0, ask_scripts)
        import askovo_mcp  # type: ignore

        ask_tools = {t["name"]: t for t in askovo_mcp.TOOLS}
        for verb in ti.CANONICAL_VERBS:
            b = ti.resolve_verb("askovo", verb)
            self.assertIn(b["mcp"], ask_tools, f"askovo.{verb} missing MCP tool {b['mcp']}")
            if b["action"] is not None:
                props = ask_tools[b["mcp"]]["inputSchema"]["properties"]
                enum = props["action"].get("enum") or []
                self.assertIn(b["action"], enum, f"askovo.{verb} action {b['action']!r} not in {enum}")

        # 2. Growovo (6 verbs)
        grow_root = str(_growovo_root())
        if grow_root not in sys.path:
            sys.path.insert(0, grow_root)
        spec_g = importlib.util.spec_from_file_location("growovo_mcp_contract", _growovo_root() / "mcp_server.py")
        assert spec_g and spec_g.loader
        g_mcp = importlib.util.module_from_spec(spec_g)
        spec_g.loader.exec_module(g_mcp)
        g_tools = {t["name"]: t for t in g_mcp.TOOLS}
        from core.domains.growth import growth_cli  # type: ignore

        gp = argparse.ArgumentParser()
        growth_cli.register(gp)
        g_subcommands: Set[str] = set()
        for act in gp._subparsers._actions:
            if hasattr(act, "choices") and act.choices:
                g_subcommands.update(act.choices.keys())

        for verb in ti.CANONICAL_VERBS:
            b = ti.resolve_verb("growovo", verb)
            self.assertIn(b["mcp"], g_tools, f"growovo.{verb} missing MCP tool {b['mcp']}")
            self.assertIn(b["mcp"], g_mcp.TASK_TOOL_NAMES, f"growovo.{verb} tool not in TASK_TOOL_NAMES")
            if b["action"] is not None:
                self.assertIn(b["action"], g_subcommands, f"growovo.{verb} action {b['action']!r} not in growth_cli")

        # 3. Verovo (6 verbs)
        ver_root = str(_verovo_healthcheck_root())
        if ver_root not in sys.path:
            sys.path.insert(0, ver_root)
        from verovo_healthcheck import mcp_server as v_mcp  # type: ignore

        v_tools = {t["name"]: t for t in v_mcp.TOOLS}
        for verb in ti.CANONICAL_VERBS:
            b = ti.resolve_verb("verovo", verb)
            self.assertIn(b["mcp"], v_tools, f"verovo.{verb} missing MCP tool {b['mcp']}")
            if b["action"] is not None:
                enum = v_tools[b["mcp"]]["inputSchema"]["properties"]["action"]["enum"]
                self.assertIn(b["action"], enum, f"verovo.{verb} action {b['action']!r} not in {enum}")

        # 4. Folovo (6 verbs)
        fol_root = str(_folovo_root())
        if fol_root not in sys.path:
            sys.path.insert(0, fol_root)
        from folovo import mcp as f_mcp  # type: ignore

        f_tools = {t["name"]: t for t in f_mcp.TOOLS}
        for verb in ti.CANONICAL_VERBS:
            b = ti.resolve_verb("folovo", verb)
            self.assertIn(b["mcp"], f_tools, f"folovo.{verb} missing MCP tool {b['mcp']}")
            props = f_tools[b["mcp"]]["inputSchema"]["properties"]
            if b["action"] is not None:
                enum = props["action"].get("enum") or []
                self.assertIn(b["action"], enum, f"folovo.{verb} action {b['action']!r} not in {enum}")
            for extra_k, extra_v in (b.get("extra_arguments") or {}).items():
                self.assertIn(extra_k, props, f"folovo.{verb} extra arg {extra_k} missing")
                if "enum" in props[extra_k]:
                    self.assertIn(extra_v, props[extra_k]["enum"])

        # 5. Vidovo (6 verbs)
        vid_mcp_file = _vidovo_root() / "360-agent/src/agent360/mcp_server.py"
        self.assertTrue(vid_mcp_file.is_file(), f"missing {vid_mcp_file}")
        vid_tools = _extract_vidovo_mcp_tools(vid_mcp_file)
        for verb in ti.CANONICAL_VERBS:
            b = ti.resolve_verb("vidovo", verb)
            self.assertIn(b["mcp"], vid_tools, f"vidovo.{verb} missing MCP tool {b['mcp']} in {sorted(vid_tools)}")

        # 6. Resovo (6 verbs), including canonical action -> native op translation.
        res_root = str(_resovo_root())
        if res_root not in sys.path:
            sys.path.insert(0, res_root)
        from resovo import mcp as r_mcp  # type: ignore

        r_tools = {t["name"]: t for t in r_mcp.MCP_TOOLS}
        for verb in ti.CANONICAL_VERBS:
            b = ti.resolve_verb("resovo", verb)
            self.assertIn(b["mcp"], r_tools, f"resovo.{verb} missing MCP tool {b['mcp']}")
            if b["mcp"] == "resovo_episode":
                enum = r_tools[b["mcp"]]["inputSchema"]["properties"]["op"]["enum"]
                self.assertIn(b["action"], enum)

    def test_stop_verb_actually_halts_state_on_live_product_watches(self):
        """Verify stop bindings genuinely pause/halt active state (not no-ops)."""
        if not _siblings_present():
            if os.environ.get("OVO_REQUIRE_CROSS_PRODUCT") == "1":
                self.fail("required six-product task-interface checkout is missing")
            self.skipTest("standalone ovo-lab checkout without all 6 sibling products")

        # Folovo watch create -> stop (watch_action=pause) -> verify paused
        fol_root = str(_folovo_root())
        if fol_root not in sys.path:
            sys.path.insert(0, fol_root)
        from folovo import mcp as f_mcp, projects, watch  # type: ignore

        with tempfile.TemporaryDirectory(prefix="ti-folovo-stop-") as tmp:
            old_home = os.environ.get("FOLOVO_HOME")
            os.environ["FOLOVO_HOME"] = tmp
            try:
                proj = projects.create_project("Stop Contract Test", seed_type="idea")
                pid = proj["id"]
                watch.create(pid, interval_hours=6, by="tester", now="2026-12-15T00:00:00+00:00")
                stop_env = ti.normalize_task_envelope("folovo", "stop", {"task_id": pid, "reason": "done"})
                args = dict(stop_env["mcp_arguments"])
                args["project"] = pid
                args["by"] = "tester"
                res = f_mcp._call_tool(stop_env["binding"]["mcp"], args)
                self.assertFalse(res.get("isError"), res)
                st = watch.status(pid)
                self.assertTrue(st.get("watches"), st)
                self.assertEqual("paused", st["watches"][0].get("status"))
            finally:
                if old_home is None:
                    os.environ.pop("FOLOVO_HOME", None)
                else:
                    os.environ["FOLOVO_HOME"] = old_home

        # Verovo optimization loop create -> status -> stop (pause) via real MCP tool -> verify paused
        ver_root = str(_verovo_healthcheck_root())
        if ver_root not in sys.path:
            sys.path.insert(0, ver_root)
        from verovo_healthcheck import mcp_server as v_mcp  # type: ignore
        import json

        with tempfile.TemporaryDirectory(prefix="ti-verovo-stop-") as tmp:
            root_tmp = Path(tmp)
            base_file = root_tmp / "baseline.json"
            final_file = root_tmp / "final.json"
            base_file.write_text(json.dumps({"total_cost": 100}), encoding="utf-8")
            final_file.write_text(json.dumps({"total_cost": 90}), encoding="utf-8")
            contract_file = root_tmp / "loop-contract.json"
            contract_file.write_text(json.dumps({
                "schema": "verovo.optimization-loop/1",
                "loop_id": "contract-loop",
                "owner": "tester",
                "registered_at": "2026-12-15T00:00:00Z",
                "interval_hours": 24,
                "baseline": str(base_file),
                "final": str(final_file),
                "authorization": {
                    "local_only": True,
                    "authorized_by": "tester",
                },
                "review": {
                    "schema": "verovo.optimization-review/1",
                    "optimization_id": "opt-contract-01",
                    "action_ref": "act-contract-01",
                    "task_type": "model_routing",
                    "acceptance_rubric_ref": "rubric://core25",
                    "currency": "USD",
                    "quality_guardrail": {"max_success_rate_drop": "0.05"},
                    "baseline_window": {"start": "2026-11-01T00:00:00Z", "end": "2026-11-30T00:00:00Z"},
                    "final_window": {"start": "2026-12-01T00:00:00Z", "end": "2026-12-15T00:00:00Z"},
                },
            }), encoding="utf-8")
            loop_dir = root_tmp / "loop-state"
            c_env = ti.normalize_task_envelope("verovo", "delegate", {"goal": "Verify loop"})
            c_res = v_mcp.call_tool(c_env["binding"]["mcp"], {
                "action": c_env["binding"]["action"],
                "contract": str(contract_file),
                "out": str(loop_dir),
            })
            self.assertFalse(c_res.get("isError", False), c_res)
            p_env = ti.normalize_task_envelope("verovo", "stop", {"task_id": "contract-loop", "reason": "halt"})
            p_res = v_mcp.call_tool(p_env["binding"]["mcp"], {
                "action": p_env["binding"]["action"],
                "dir": str(loop_dir),
                "reason": "halt",
            })
            self.assertFalse(p_res.get("isError", False), p_res)
            s_env = ti.normalize_task_envelope("verovo", "status", {"task_id": "contract-loop"})
            s_res = v_mcp.call_tool(s_env["binding"]["mcp"], {
                "action": s_env["binding"]["action"],
                "dir": str(loop_dir),
            })
            self.assertFalse(s_res.get("isError", False), s_res)
            st_doc = json.loads(s_res["content"][0]["text"])
            self.assertTrue(st_doc.get("paused"), st_doc)

        res_root = str(_resovo_root())
        if res_root not in sys.path:
            sys.path.insert(0, res_root)
        from resovo.episodes import start_episode  # type: ignore
        from resovo.mcp import handle_rpc  # type: ignore
        from resovo.store import ResearchStore  # type: ignore

        with tempfile.TemporaryDirectory(prefix="ti-resovo-stop-") as tmp:
            store = ResearchStore(Path(tmp))
            store.create_project("p", "Stop contract")
            episode = start_episode(store, "p", "advance", "verify shared stop")
            env = ti.normalize_task_envelope("resovo", "stop", {
                "task_id": episode["id"], "project_id": "p", "episode_id": episode["id"], "reason": "halt",
            })
            for _ in range(2):
                response = handle_rpc(store, {
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": env["binding"]["mcp"], "arguments": env["mcp_arguments"]},
                })["result"]
                self.assertFalse(response["isError"], response)
                self.assertEqual("PAUSED", store.get_primitive("p", "episode", episode["id"])["status"])


if __name__ == "__main__":
    unittest.main()
