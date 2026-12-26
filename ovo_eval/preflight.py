"""Cheap batch preflight for AC power and host sandbox shell writes."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from .isolation import build_seatbelt_profile, detect_backend, run_sandboxed_session


def check_ac_power(*, required: bool = True) -> Dict[str, Any]:
    if sys.platform != "darwin":
        return {"ok": True, "platform": sys.platform, "power": "not_applicable"}
    proc = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=10)
    text = proc.stdout or ""
    on_ac = "AC Power" in text
    return {"ok": (not required or on_ac) and proc.returncode == 0, "on_ac": on_ac, "power": text.strip()[:300]}


def check_host_shell_write(harness: str, extra_write_roots: Optional[list] = None) -> Dict[str, Any]:
    backend = detect_backend()
    if not backend.get("available"):
        return {"ok": False, "harness": harness, "reason": "sandbox backend unavailable"}
    with tempfile.TemporaryDirectory(prefix="ovo-host-canary-") as td:
        root = Path(td)
        ws, home, tmp = root / "ws", root / "home", root / "tmp"
        for d in (ws, home, tmp):
            d.mkdir(parents=True)
        extras = list(extra_write_roots or [])
        profile = build_seatbelt_profile(
            workspace=ws, home=home, tmp=tmp,
            write_allow=[ws, home, tmp] + extras,
            network_policy="none",
        )
        targets = [ws / "canary"] + [Path(p) / "canary" for p in extras]
        script = "; ".join("mkdir -p %s && echo ok > %s/probe && test \"$(cat %s/probe)\" = ok" % (
            str(p), str(p), str(p)) for p in targets)
        result = run_sandboxed_session(
            ["/bin/sh", "-c", script], workspace=ws, run_dir=root / "run", env={
                "HOME": str(home), "TMPDIR": str(tmp), "PATH": "/usr/bin:/bin",
            }, timeout_seconds=20, stdout_path=root / "stdout", stderr_path=root / "stderr",
            write_allow=extras, network_policy="none", require_sandbox=True, profile_text=profile,
        )
        eperm = "EPERM" in (root / "stderr").read_text(encoding="utf-8", errors="replace")
        ok = result.get("exit_code") == 0 and not result.get("timed_out") and not eperm and not result.get("environment_invalid")
        return {"ok": ok, "harness": harness, "exit_code": result.get("exit_code"), "eperm": eperm, "backend": backend.get("backend")}
