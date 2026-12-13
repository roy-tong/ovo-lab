#!/usr/bin/env python3
"""Generate the two family checkout matrices from the release channels.

``released-family`` pins every product at its last published tag;
``main-family`` pins every product at ``main``. Family CI runs both so a
release tag that still passes cannot hide a broken current-main combination
(and the reverse).

Product versions come from ``website/versions.json``, which
``release_manifest.py`` already syncs. Repository names, paths and the pinned
non-product repositories live in ``contracts/family-checkout.json``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT")
                or os.environ.get("GITHUB_WORKSPACE")
                or ROOT.parent).absolute()
CONFIG = ROOT / "contracts" / "family-checkout.json"
VERSIONS = FAMILY / "website" / "versions.json"
FAMILIES = ("released", "main")
SCHEMA = "ovo.family-checkout/1"


class MatrixError(ValueError):
    """The release channels cannot produce a complete checkout matrix."""


def _load(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MatrixError("cannot read %s: %s" % (path, exc)) from exc
    if not isinstance(payload, dict):
        raise MatrixError("%s must contain one JSON object" % path)
    return payload


def released_ref(channels: Dict[str, Any], product: str, prefix: str) -> str:
    row = (channels.get("products") or {}).get(product) or {}
    version = row.get("stable") or row.get("preview")
    if not version:
        raise MatrixError("product %s has no stable or preview release channel" % product)
    return "%s%s" % (prefix, version)


def build_matrix(config: Dict[str, Any], channels: Dict[str, Any]) -> Dict[str, List[Dict[str, str]]]:
    products = config.get("products") or {}
    repositories = config.get("repositories") or {}
    if not products:
        raise MatrixError("family-checkout.json declares no products")
    rows: List[Dict[str, str]] = []
    for family in FAMILIES:
        row: Dict[str, str] = {"family": family}
        for product, info in products.items():
            repository = str(info.get("repository") or "")
            path = str(info.get("path") or "")
            if not repository or not path:
                raise MatrixError("product %s needs repository and path" % product)
            row[product] = (released_ref(channels, product, str(info.get("tag_prefix") or "v"))
                            if family == "released" else "main")
        for name, info in repositories.items():
            ref = str(info.get("ref") or "")
            if not ref:
                raise MatrixError("repository %s needs a pinned ref" % name)
            row[name] = ref
        rows.append(row)
    return {"include": rows}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(CONFIG))
    parser.add_argument("--versions", default=str(VERSIONS))
    parser.add_argument("--github-output", action="store_true",
                        help="Write the matrix to $GITHUB_OUTPUT instead of stdout")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        matrix = build_matrix(_load(Path(args.config)), _load(Path(args.versions)))
    except MatrixError as exc:
        print("family matrix: %s" % exc, file=sys.stderr)
        return 2
    text = json.dumps(matrix, ensure_ascii=False, separators=(",", ":"))
    if args.github_output:
        output = os.environ.get("GITHUB_OUTPUT")
        if not output:
            print("GITHUB_OUTPUT is not set", file=sys.stderr)
            return 2
        with open(output, "a", encoding="utf-8") as handle:
            handle.write("matrix=%s\n" % text)
        return 0
    print(json.dumps(matrix, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
