#!/usr/bin/env python3
"""Run the family-level regression across repositories.

The per-product suites catch local regressions. This script catches the
cross-repository failures: shared contract drift, a missing install entry,
history-regression breakage, or one product moving ahead of the others.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT if (ROOT / "Askovo").is_dir() else ROOT.parent
ASKKOVO = Path(os.environ.get("ASKKOVO_HOME") or (FAMILY / "Askovo"))
GROWOVO = Path(os.environ.get("GROWOVO_HOME") or (FAMILY / "Growovo/代码仓库/Growovo"))
VEROVO = Path(os.environ.get("VEROVO_HOME") or (FAMILY / "Verovo/代码仓库/healthcheck"))
FOLOVO = Path(os.environ.get("FOLOVO_HOME") or (FAMILY / "Folovo"))
VIDOVO = Path(os.environ.get("VIDOVO_HOME") or (FAMILY / "Vidovo"))
RESOVO = Path(os.environ.get("RESOVO_HOME") or (FAMILY / "Resovo"))
ADOVO = Path(os.environ.get("ADOVO_HOME") or (FAMILY / "Adovo"))


def _first_existing(candidates, *, fallback: Path):
    for path in candidates:
        if path:
            candidate = Path(path).expanduser()
            if candidate.is_dir():
                return candidate
    for path in candidates:
        if path:
            return Path(path).expanduser()
    return fallback


MYVOICE = _first_existing(
    [
        os.environ.get("MYVOICE_HOME"),
        FAMILY / "agent-tool-center/skills/my-voice",
        Path.home() / ".agents/skills/my-voice",
    ],
    fallback=FAMILY / "agent-tool-center/skills/my-voice",
)
MYTASTE = _first_existing(
    [
        os.environ.get("MYTASTE_HOME"),
        FAMILY / "agent-tool-center/skills/my-taste",
        Path.home() / ".agents/skills/my-taste",
    ],
    fallback=FAMILY / "agent-tool-center/skills/my-taste",
)


def _vidovo_python() -> str:
    venv_py = VIDOVO / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return str(venv_py)
    return sys.executable



def _python39_for_vectors():
    for cand in ("/usr/bin/python3", "python3.9"):
        exe = cand if os.path.isfile(cand) else shutil.which(cand)
        if not exe:
            continue
        try:
            out = subprocess.run(
                [exe, "-c", "import sys; print(tuple(sys.version_info[:2]))"],
                text=True, capture_output=True, timeout=10,
            )
            if out.returncode == 0 and out.stdout.strip() == "(3, 9)":
                return [exe]
        except OSError:
            continue
    return [sys.executable]


def run_step(name, argv, cwd, timeout=900, env=None):
    merged = dict(os.environ)
    merged.update(env or {})
    started = time.perf_counter()
    try:
        done = subprocess.run(argv, cwd=str(cwd), text=True, capture_output=True,
                              timeout=timeout, env=merged)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or b""
        err = exc.stderr or b""
        if isinstance(out, bytes):
            out = out.decode("utf-8", errors="replace")
        if isinstance(err, bytes):
            err = err.decode("utf-8", errors="replace")
        return {
            "step": name,
            "status": "FAIL",
            "returncode": -1,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            "tail": (out + err + ("\n[TIMEOUT after %ss]" % timeout)).strip()[-1200:],
        }
    return {
        "step": name,
        "status": "PASS" if done.returncode == 0 else "FAIL",
        "returncode": done.returncode,
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "tail": ((done.stdout or "") + (done.stderr or "")).strip()[-1200:],
    }


def product_steps(quick=False):
    vpy = _vidovo_python()
    vidovo_py_path = os.pathsep.join([
        str(ROOT),
        str(VIDOVO / "360-agent" / "src"),
        str(VIDOVO / "uep" / "src"),
    ])
    steps = [
        ("askovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], ASKKOVO, None),
        ("growovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], GROWOVO, None),
        ("growovo-policy-lint", [sys.executable, "mkt.py", "cycle", "policy", "--lint", "--json"],
         GROWOVO, None),
        ("verovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], VEROVO, None),
        ("verovo-buyer-ledger", [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
         VEROVO.parent / "buyer-ledger", {"PYTHONPATH": "."}),
        ("folovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], FOLOVO, None),
        ("vidovo-uep-tests", [vpy, "-m", "pytest", "-q", "tests"], VIDOVO / "uep",
         {"PYTHONPATH": vidovo_py_path}),
        ("vidovo-runtime-tests", [vpy, "-m", "pytest", "-q",
                                  "tests/test_runtime.py", "tests/test_task_result_contract.py",
                                  "tests/test_jobs.py", "tests/test_storyboard_handoff.py",
                                  "tests/test_review_pipeline.py", "tests/test_discovery_review.py",
                                  "tests/test_v3_evidence_cinematography.py",
                                  "tests/test_cli.py"], VIDOVO / "360-agent",
         {"PYTHONPATH": vidovo_py_path}),
        ("resovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], RESOVO, None),
        ("adovo-tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"], ADOVO, None),
        ("myvoice-tests", [sys.executable, "-m", "pytest", "-q", "tests"],
         MYVOICE, None),
        ("mytaste-tests", [sys.executable, "-m", "pytest", "-q", "registry/tests"],
         MYTASTE, {"PYTHONPATH": str(MYTASTE / "registry")}),
    ]
    if quick:
        return steps[:1]
    return steps


REQUIRED_STEPS = frozenset({
    "cross-product-handoffs",
    "askovo-tests", "growovo-tests", "growovo-policy-lint", "verovo-tests",
    "verovo-buyer-ledger", "folovo-tests", "vidovo-uep-tests", "vidovo-runtime-tests",
    "resovo-tests", "adovo-tests", "myvoice-tests", "mytaste-tests",
})


def _checkout_revisions():
    paths = {
        "ovo-lab": ROOT, "askovo": ASKKOVO, "growovo": GROWOVO,
        "verovo": VEROVO.parent, "folovo": FOLOVO, "vidovo": VIDOVO, "resovo": RESOVO, "adovo": ADOVO,
    }
    revisions = {}
    for name, path in paths.items():
        done = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            text=True, capture_output=True, timeout=20,
        )
        revisions[name] = {
            "path": str(path),
            "sha": done.stdout.strip() if done.returncode == 0 else None,
        }
    return revisions


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true",
                        help="only ovo-lab assets and history regression")
    parser.add_argument("--public", action="store_true",
                        help="skip private history cases (missing required products still FAIL)")
    parser.add_argument("--install", action="store_true", help="run the clean-install check")
    parser.add_argument("--rust", action="store_true", help="run verifier-rs cargo test and conformance freshness check")
    parser.add_argument("--out", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    steps = []
    steps.append(run_step("ovo-lab-tests",
                          [sys.executable, "-m", "unittest", "discover", "-s", "tests"], ROOT))
    steps.append(run_step(
        "cross-product-handoffs",
        [sys.executable, "-m", "unittest",
         "tests.test_cross_product_resovo", "tests.test_cross_product_workflows",
         "tests.test_cross_product_e2e", "tests.test_task_interface_contracts"],
        ROOT,
        env={"OVO_FAMILY_ROOT": str(FAMILY), "OVO_REQUIRE_CROSS_PRODUCT": "1"},
    ))
    steps.append(run_step("suite-integrity",
                          [sys.executable, "scripts/suite_integrity.py", "--only",
                           "ovo-lab" if args.quick else ""], ROOT))
    steps.append(run_step("eval-validate", [sys.executable, "-m", "ovo_eval", "validate"], ROOT))
    steps.append(run_step("eval-audit", [sys.executable, "-m", "ovo_eval", "audit"], ROOT))
    steps.append(run_step("eval-selftest", [sys.executable, "-m", "ovo_eval", "selftest"], ROOT))
    if not args.quick:
        for name, argv, cwd, env in product_steps():
            if not cwd.is_dir():
                optional = name in ("mytaste-tests", "myvoice-tests") and \
                    os.environ.get("OVO_ALLOW_MISSING_MYTASTE") == "1"
                steps.append({
                    "step": name,
                    "status": "SKIPPED" if optional else "FAIL",
                    "detail": "repository not present: %s" % cwd,
                })
                continue
            steps.append(run_step(name, argv, cwd, env=env))
    if not args.public:
        if (ROOT / "benchmarks-private/cases").is_dir():
            with tempfile.TemporaryDirectory(prefix="family-ci-history-") as tmp:
                steps.append(run_step("history-regression",
                                      [sys.executable, "scripts/run_history_regression.py",
                                       "--out", tmp], ROOT, timeout=1200))
        else:
            steps.append({
                "step": "history-regression",
                "status": "SKIPPED",
                "detail": "private benchmark cases directory not present in this checkout",
            })
    if args.install:
        install_argv = [sys.executable, "scripts/install_check.py", "--json", "--strict-deps"]
        if args.rust:
            install_argv.append("--kernel-modes")
        steps.append(run_step("install-check", install_argv, ROOT, timeout=1800))
    if args.rust:
        cargo = shutil.which("cargo") or str(Path.home() / ".cargo/bin/cargo")
        if Path(cargo).is_file() or shutil.which("cargo"):
            rust_env = {"PATH": str(Path.home() / ".cargo/bin") + os.pathsep + os.environ.get("PATH", "")}
            steps.append(run_step("verifier-rs-tests",
                                  [cargo, "test", "--workspace"],
                                  ROOT / "verifier-rs", timeout=600, env=rust_env))
            steps.append(run_step("verifier-rs-conformance",
                                  _python39_for_vectors() + ["verifier-rs/conformance/generate.py", "--check"],
                                  ROOT, timeout=120, env=rust_env))
            steps.append(run_step("verifier-extended-conformance",
                                  _python39_for_vectors() + ["verifier-rs/conformance/generate_extended.py", "--check"],
                                  ROOT, timeout=120, env=rust_env))
            steps.append(run_step("rust-version-lock",
                                  [sys.executable, "scripts/check_rust_version_lock.py", "--verovo-code-root", str(VEROVO.parent), "--json"],
                                  ROOT, timeout=60, env=rust_env))
            vk = FAMILY / "Verovo/代码仓库/kernel-rs"
            if vk.is_dir():
                steps.append(run_step("verovo-kernel-conformance",
                                      _python39_for_vectors() + ["conformance/generate.py", "--check"],
                                      vk, timeout=120, env=rust_env))
                steps.append(run_step("verovo-kernel-tests", [cargo, "test", "--workspace"], vk, timeout=1200, env=rust_env))
                steps.append(run_step("verovo-kernel-build", [cargo, "build", "--release"], vk, timeout=1200, env=rust_env))
        else:
            steps.append({
                "step": "verifier-rs-tests",
                "status": "FAIL",
                "detail": "cargo not installed; install rustup stable + wasm32-unknown-unknown",
            })
    payload = {
        "schema": "ovo.family-ci/1",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": {"quick": args.quick, "public": args.public, "install": args.install},
        "checkouts": _checkout_revisions(),
        "status": "PASS" if all(row["status"] in ("PASS", "SKIPPED") for row in steps) else "FAIL",
        "steps": steps,
        "boundary": "家族 CI 只证明这些本地/公开检查通过；不替代真实任务、外部回执或人工验收。缺失的必需产品或测试记为 FAIL，不再以 SKIPPED 冒充通过。",
    }
    if args.out:
        path = Path(args.out).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("家族 CI：%s" % payload["status"])
        for row in steps:
            print("- %-24s %-8s %8.1f ms" % (row["step"], row["status"],
                                             row.get("duration_ms", 0)))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
