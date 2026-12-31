#!/usr/bin/env python3
"""Live three-way differential gate: Python <-> Rust CLI <-> Node-executed WASM.

Every vector is executed on the current checkout by three implementations at
run time (recorded expected answers in vectors.jsonl are not trusted as a proxy
for Python here):

1. Python ``ovo_acceptance`` run via ``generate._vector`` in fresh temp dirs;
2. Rust ``ovo-verify`` binary run as a subprocess (plain and ``--json`` modes);
3. ``ovo-verify-wasm`` compiled to ``wasm32-unknown-unknown``, processed by
   ``wasm-bindgen --target nodejs`` and executed by real Node.js on the
   compiled ``.wasm`` file.

Usage:
    python3 scripts/three_way_conformance.py --wasm-bindgen /path/to/wasm-bindgen
    python3 scripts/three_way_conformance.py --rust-bin ... --wasm-node-pkg ...
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
CONF_DIR = ROOT / "verifier-rs" / "conformance"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(CONF_DIR))

import generate as gen  # noqa: E402
import generate_extended as gen_ext  # noqa: E402


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalise_root_text(text: str, root: Path) -> str:
    prefixes = {os.path.realpath(str(root)) + os.sep, str(root) + os.sep}
    for prefix in sorted(prefixes, key=len, reverse=True):
        text = text.replace(prefix, "")
    return gen._erase_parser_text_in_text(text)


def materialise(files: Dict[str, str], root: Path) -> None:
    for name, content in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))


def wasm_task_for(vec: Dict[str, Any]) -> Any:
    command = vec.get("command")
    args = vec.get("args") or []
    files = vec.get("files") or {}
    if command == "proof":
        target_arg = args[0] if args else "."
        if target_arg in (".", ""):
            mapped = dict(files)
        else:
            if target_arg in files:
                return None
            prefix = target_arg.rstrip("/") + "/"
            mapped = {key[len(prefix):]: value for key, value in files.items() if key.startswith(prefix)}
        if "bundle.json" not in mapped:
            return None
        return {"op": "proof", "payloadText": json.dumps({"files": mapped, "binary": {}}, ensure_ascii=False)}
    if command == "bundle":
        target_arg = args[0] if args else "bundle.json"
        rel = target_arg if target_arg.endswith(".json") else (
            "bundle.json" if target_arg in (".", "") else target_arg.rstrip("/") + "/bundle.json"
        )
        if rel in files:
            return {"op": "bundle", "bundleText": files[rel]}
        return None
    if command == "validate":
        target_arg = args[0]
        if target_arg not in files:
            return None
        return {
            "op": "validate",
            "docText": files[target_arg],
            "kind": gen._kind_of(args) or "",
            "fileName": target_arg,
        }
    return None


def run_rust_cli(rust_bin: str, command: str, args: List[str], files: Dict[str, str]):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        materialise(files, root)
        plain = subprocess.run(
            [rust_bin, command, *args], cwd=str(root), capture_output=True, text=True
        )
        json_run = subprocess.run(
            [rust_bin, command, *args, "--json"], cwd=str(root), capture_output=True, text=True
        )
        plain_out = normalise_root_text(plain.stdout, root)
        plain_err = normalise_root_text(plain.stderr, root)
        parsed_json = json.loads(json_run.stdout) if json_run.stdout.strip() else None
        if isinstance(parsed_json, dict):
            gen._erase_parser_text(parsed_json)
        return {
            "exit": plain.returncode,
            "json_exit": json_run.returncode,
            "stdout": plain_out,
            "stderr": plain_err,
            "result": parsed_json,
        }


def run_wasm_batch(node_bin: str, runner: Path, pkg_dir: Path, tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    outputs: List[Dict[str, Any]] = []
    chunk_size = 100
    for start in range(0, len(tasks), chunk_size):
        chunk = tasks[start:start + chunk_size]
        proc = subprocess.run(
            [node_bin, str(runner), "--pkg-dir", str(pkg_dir)],
            input=json.dumps(chunk), capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise SystemExit("Node WASM runner failed:\n%s" % (proc.stderr or proc.stdout))
        outputs.extend(json.loads(proc.stdout))
    return outputs


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-bin", default=str(ROOT / "verifier-rs" / "target" / "debug" / "ovo-verify"))
    parser.add_argument("--wasm-bindgen", default="wasm-bindgen")
    parser.add_argument("--wasm-node-pkg", default=None, help="prebuilt wasm-bindgen --target nodejs dir")
    parser.add_argument("--node", default="node")
    parser.add_argument("--skip-build", action="store_true")
    options = parser.parse_args(argv)

    cargo_dir = ROOT / "verifier-rs"
    rust_bin = Path(options.rust_bin)
    if not options.skip_build or not rust_bin.is_file():
        subprocess.run(["cargo", "build", "-p", "ovo-verify-cli"], cwd=str(cargo_dir), check=True)
        rust_bin = cargo_dir / "target" / "debug" / "ovo-verify"

    cleanup = None
    if options.wasm_node_pkg:
        pkg_dir = Path(options.wasm_node_pkg).resolve()
    else:
        cleanup = tempfile.TemporaryDirectory(prefix="ovo-three-way-")
        work = Path(cleanup.name)
        subprocess.run(
            ["cargo", "build", "--release", "-p", "ovo-verify-wasm", "--target", "wasm32-unknown-unknown"],
            cwd=str(cargo_dir), check=True,
        )
        wasm_path = cargo_dir / "target" / "wasm32-unknown-unknown" / "release" / "ovo_verify_wasm.wasm"
        pkg_dir = work / "node-pkg"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [options.wasm_bindgen, "--target", "nodejs", "--out-dir", str(pkg_dir), str(wasm_path)],
            check=True,
        )

    try:
        runner = ROOT / "scripts" / "wasm_node_runner.cjs"
        vectors = [
            json.loads(line) for line in (CONF_DIR / "vectors.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        wasm_tasks = [wasm_task_for(vec) for vec in vectors]
        valid_task_indices = [i for i, task in enumerate(wasm_tasks) if task is not None]
        wasm_out = run_wasm_batch(
            options.node, runner, pkg_dir, [wasm_tasks[i] for i in valid_task_indices]
        )
        wasm_by_index = dict(zip(valid_task_indices, wasm_out))

        failures: List[str] = []
        compared_three_way = 0
        cli_exit2_compared = 0
        for idx, vec in enumerate(vectors):
            name = vec["name"]
            command = vec["command"]
            args = vec["args"]
            files = vec.get("files") or {}
            py_vec = gen._vector(name, command, args, files)
            py_result = py_vec.get("result")
            py_stderr = py_vec.get("stderr")

            rust = run_rust_cli(str(rust_bin), command, args, files)
            if py_vec.get("exit") != rust["exit"] or rust["exit"] != rust["json_exit"]:
                failures.append(
                    "%s: exit mismatch python=%s rust=%s rust_json=%s"
                    % (name, py_vec.get("exit"), rust["exit"], rust["json_exit"])
                )
            if canonical(py_result) != canonical(rust["result"]):
                failures.append(
                    "%s JSON result differs\n  python: %s\n  rust:   %s"
                    % (name, canonical(py_result)[:800], canonical(rust["result"])[:800])
                )
            if py_vec.get("stdout") != rust["stdout"]:
                failures.append("%s plain stdout differs" % name)
            if (py_stderr or "") != rust["stderr"]:
                failures.append(
                    "%s stderr differs\n  python: %r\n  rust:   %r" % (name, py_stderr, rust["stderr"])
                )

            if idx not in wasm_by_index or py_result is None:
                cli_exit2_compared += 1
                continue
            node_res = wasm_by_index[idx]
            if "error" in node_res:
                failures.append("%s Node WASM threw: %s" % (name, node_res["error"]))
                continue
            wasm_result = json.loads(node_res["raw"]) if "raw" in node_res else node_res["result"]
            if isinstance(wasm_result, dict):
                gen._erase_parser_text(wasm_result)
            compared_three_way += 1
            if canonical(py_result) != canonical(wasm_result):
                failures.append(
                    "%s Python vs WASM differ\n  python: %s\n  wasm:   %s"
                    % (name, canonical(py_result)[:800], canonical(wasm_result)[:800])
                )

        extended_rows = gen_ext.cases()
        ext_tasks = [
            {"op": row["kind"], "inputText": json.dumps(row["input"], ensure_ascii=False)}
            for row in extended_rows
        ]
        ext_out = run_wasm_batch(options.node, runner, pkg_dir, ext_tasks)
        ext_compared = 0
        for row, node_res in zip(extended_rows, ext_out):
            if "error" in node_res:
                failures.append("extended %s WASM threw: %s" % (row["name"], node_res["error"]))
                continue
            ext_compared += 1
            ext_wasm_result = json.loads(node_res["raw"]) if "raw" in node_res else node_res["result"]
            if canonical(row["output"]) != canonical(ext_wasm_result):
                failures.append(
                    "extended %s Python vs WASM differ\n  python: %s\n  wasm:   %s"
                    % (row["name"], canonical(row["output"])[:500], canonical(ext_wasm_result)[:500])
                )

        summary = {
            "gate": "three-way-live-differential",
            "vectors_total": len(vectors),
            "three_way_json_compared": compared_three_way,
            "cli_exit2_pairs_compared": cli_exit2_compared,
            "extended_live_python_vs_wasm": ext_compared,
            "mismatches": len(failures),
            "status": "PASS" if not failures else "FAIL",
        }
        if failures:
            print("\n".join(failures[:25]), file=sys.stderr)
        print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
        return 0 if not failures else 1
    finally:
        if cleanup is not None:
            cleanup.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
