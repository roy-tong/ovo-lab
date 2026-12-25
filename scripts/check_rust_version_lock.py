#!/usr/bin/env python3
"""Check Python <-> Rust crate version lock for family Rust kernels."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT if (ROOT / "Askovo").is_dir() else ROOT.parent


def cargo_version(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    for section in ("[workspace.package]", "[package]"):
        idx = text.find(section)
        if idx == -1:
            continue
        chunk = text[idx + len(section):]
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', chunk.split("\n[", 1)[0])
        if m:
            return m.group(1)
    raise ValueError("version not found in %s" % path)


def pyproject_version(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    if not m:
        raise ValueError("static version not found in %s" % path)
    return m.group(1)


def package_init_version(init_path: Path) -> str:
    m = re.search(r'(?m)^__version__\s*=\s*["\']([^"\']+)["\']', init_path.read_text(encoding="utf-8"))
    if not m:
        raise ValueError("__version__ not found in %s" % init_path)
    return m.group(1)


def check_pairs(pairs) -> list:
    errors = []
    for label, py_ver, cargo_ver in pairs:
        if py_ver != cargo_ver:
            errors.append({"crate": label, "python_version": py_ver, "cargo_version": cargo_ver})
    return errors


def collect_errors(verifier_root: Path, verovo_code_root: Path) -> list:
    py_init = verovo_code_root / "healthcheck" / "verovo_healthcheck" / "__init__.py"
    pairs = [
        ("ovo-verifier", pyproject_version(verifier_root / "pyproject.toml"),
         cargo_version(verifier_root / "verifier-rs" / "Cargo.toml")),
    ]
    if (verovo_code_root / "kernel-rs" / "Cargo.toml").is_file() and py_init.is_file():
        pairs.append(("verovo-kernel", package_init_version(py_init),
                      cargo_version(verovo_code_root / "kernel-rs" / "Cargo.toml")))
    return check_pairs(pairs)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verifier-root", default=str(ROOT))
    parser.add_argument("--verovo-code-root", default=str(FAMILY / "Verovo" / "代码仓库"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    errors = collect_errors(Path(args.verifier_root), Path(args.verovo_code_root))
    payload = {"status": "PASS" if not errors else "FAIL", "mismatches": errors}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False))
    elif errors:
        for e in errors:
            print("version drift %s: python=%s cargo=%s" % (e["crate"], e["python_version"], e["cargo_version"]), file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
