#!/usr/bin/env python3
"""Prove that an external user can install the published shared runtime.

This is deliberately separate from ``tests/`` and the source-tree smoke test:
``pip install -e .`` proves the checkout, not the PyPI distribution. The check
creates a fresh virtual environment, installs the exact version from PyPI and
imports every shared package. It fails if the wheel is missing, the CLI is not
exposed or the installed distribution version disagrees with the requested one.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

PACKAGES = ("ovo_acceptance", "ovo_content", "ovo_eval", "ovo_runtime", "ovo_telemetry")


def _import_state(python: str, module: str) -> dict:
    code = (
        "import importlib, json; "
        "m = importlib.import_module(%r); "
        "print(json.dumps({'ok': True, 'version': getattr(m, '__version__', '')}))"
        % module
    )
    done = subprocess.run([python, "-c", code], text=True, capture_output=True,
                          timeout=120)
    if done.returncode != 0:
        return {"ok": False, "version": "", "stderr": done.stderr.strip()[-400:]}
    try:
        payload = json.loads(done.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "version": "", "stderr": "import probe returned non-JSON"}
    return {"ok": True, "version": str(payload.get("version") or "")}


def _distribution_version(python: str, package: str) -> str:
    code = (
        "import importlib.metadata as m, json; "
        "print(json.dumps({'version': m.version(%r)}))" % package
    )
    done = subprocess.run([python, "-c", code], text=True, capture_output=True,
                          timeout=120)
    if done.returncode != 0:
        return ""
    try:
        return str(json.loads(done.stdout).get("version") or "")
    except json.JSONDecodeError:
        return ""


def verify(package: str, version: str, *, timeout: float = 900) -> dict:
    with tempfile.TemporaryDirectory(prefix="ovo-pypi-install-") as tmp:
        venv = Path(tmp) / "venv"
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True,
                       capture_output=True, text=True, timeout=120)
        python = str(venv / "bin" / "python")
        if not Path(python).exists():
            python = str(venv / "Scripts" / "python.exe")
        target = "%s==%s" % (package, version)
        install = subprocess.run(
            [python, "-m", "pip", "install", "--disable-pip-version-check", target],
            text=True, capture_output=True, timeout=timeout,
        )
        if install.returncode != 0:
            return {"status": "FAIL", "stage": "pip-install", "target": target,
                    "stderr": install.stderr.strip()[-1200:]}
        check = subprocess.run([python, "-m", "pip", "check"], text=True,
                               capture_output=True, timeout=120)
        installed = _distribution_version(python, package)
        imports = {module: _import_state(python, module) for module in PACKAGES}
        cli_path = venv / "bin" / "ovo-lab"
        cli = subprocess.run([str(cli_path), "--help"], text=True,
                             capture_output=True, timeout=120)
        failures = []
        if check.returncode != 0:
            failures.append("pip check: %s" % check.stdout.strip())
        if installed != version:
            failures.append("installed distribution version %r != %r"
                            % (installed, version))
        missing = [module for module, state in imports.items() if not state["ok"]]
        if missing:
            failures.append("missing imports: %s" % ", ".join(missing))
        if cli.returncode != 0:
            failures.append("ovo-lab --help failed: %s" % cli.stderr.strip()[-400:])
        return {
            "status": "PASS" if not failures else "FAIL",
            "target": target,
            "distribution_version": installed,
            "imports": {module: state["version"] or "imported"
                        for module, state in imports.items()},
            "cli_help": cli.stdout.strip()[:300],
            "failures": failures,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", default="ovo-lab")
    parser.add_argument("--version", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    payload = verify(args.package, args.version)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    print(text if args.json else "%s %s: %s" % (
        args.package, args.version, payload["status"]))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
