#!/usr/bin/env python3
"""Check that the family release matrix and PyPI install path tell the same truth.

Two independent checks:

* the pinned website checkout used by ``released-family`` must carry the same
  release channels as website ``main`` and as the latest product tag/release;
* every product's declared ``ovo-lab`` floor must be installable, i.e. not
  higher than the version actually published on PyPI.

A tag is not a GitHub Release and a manifest entry is not a published package;
the output records which source each answer came from. Network failures are
reported as ``UNKNOWN`` and fail the gate rather than silently passing.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "ovo.release-sync-check/1"
CHANNELS = ("stable", "preview")
PRERELEASE_MARKERS = ("-", "rc", "alpha", "beta", "dev")


class SyncError(ValueError):
    """The release sources cannot be read or disagree."""


def _load(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SyncError("cannot read %s: %s" % (path, exc)) from exc
    if not isinstance(payload, dict):
        raise SyncError("%s must contain one JSON object" % path)
    return payload


def parse_version(value: str) -> Optional[Tuple[int, ...]]:
    text = str(value or "").strip().lstrip("vV")
    if not text or any(marker in text.lower() for marker in PRERELEASE_MARKERS):
        return None
    parts = text.split(".")
    if not parts or not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def latest_version(values: Iterable[str]) -> Optional[str]:
    rows = [(parse_version(value), str(value).lstrip("vV"))
            for value in values if parse_version(value)]
    if not rows:
        return None
    return max(rows, key=lambda row: row[0])[1]


def channel_version(versions: Dict[str, Any], product: str) -> Optional[str]:
    row = (versions.get("products") or {}).get(product) or {}
    for channel in CHANNELS:
        if row.get(channel):
            return str(row[channel])
    return None


def _run(argv: List[str], *, env: Optional[Dict[str, str]] = None) -> str:
    done = subprocess.run(argv, text=True, capture_output=True, env=env)
    if done.returncode != 0:
        raise SyncError("%s failed: %s" % (" ".join(argv), done.stderr.strip()[:300]))
    return done.stdout


def git_tags(repository: str, *, cwd: Path) -> List[str]:
    """Return tag names from ``git ls-remote``. The ref name is the evidence."""
    url = repository if "://" in repository or repository.startswith("git@") \
        else "https://github.com/%s.git" % repository
    last: Optional[Exception] = None
    output = ""
    for attempt in range(3):
        try:
            output = _run(["git", "ls-remote", "--tags", "--refs", url],
                          env=dict(os.environ))
            break
        except SyncError as exc:
            last = exc
            if attempt < 2:
                time.sleep(2)
    else:
        raise last or SyncError("git ls-remote failed")
    tags = []
    for line in output.splitlines():
        _, _, ref = line.partition("\t")
        if ref.startswith("refs/tags/"):
            tags.append(ref[len("refs/tags/"):])
    return tags


def github_releases(repository: str, *, token: str = "", timeout: float = 20.0) -> List[str]:
    url = "https://api.github.com/repos/%s/releases?per_page=100" % repository
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "ovo-release-sync",
        **({"Authorization": "Bearer %s" % token} if token else {}),
    })
    payload = None
    last: Optional[Exception] = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            if attempt < 2:
                time.sleep(2)
    if payload is None:
        raise SyncError("GitHub release lookup failed for %s: %s" % (repository, last))
    if not isinstance(payload, list):
        raise SyncError("GitHub release lookup for %s returned a non-list" % repository)
    return [str(row.get("tag_name") or "") for row in payload
            if isinstance(row, dict) and not row.get("draft") and not row.get("prerelease")]


def _pypi_versions(package: str, timeout: float = 20.0) -> Dict[str, Any]:
    url = "https://pypi.org/pypi/%s/json" % package
    request = urllib.request.Request(url, headers={"User-Agent": "ovo-release-sync"})
    payload = None
    last: Optional[Exception] = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            if attempt < 2:
                time.sleep(2)
    if payload is None:
        raise SyncError("PyPI lookup failed for %s: %s" % (package, last))
    if not isinstance(payload, dict):
        raise SyncError("PyPI lookup for %s returned a non-object" % package)
    return payload


def _local_shared_version(setup_path: Optional[Path]) -> Optional[str]:
    if setup_path is None or not setup_path.is_file():
        return None
    raw = setup_path.read_text(encoding="utf-8")
    match = re.search(r'version\s*=\s*"([^"]+)"', raw)
    return match.group(1).strip() if match else None


def _runtime_floor(product: str, root: Optional[Path]) -> Optional[str]:
    if root is None:
        return None
    path = root / "pyproject.toml"
    if not path.is_file():
        alt = root / "360-agent" / "pyproject.toml"
        if alt.is_file():
            path = alt
        else:
            return None
    raw = path.read_text(encoding="utf-8")
    try:
        import tomllib
    except ImportError:  # Python < 3.11: the floor is still readable as text
        match = re.search(r"ovo-lab\s*>=\s*([0-9][0-9A-Za-z.\-]*)", raw)
        return match.group(1) if match else None
    document = tomllib.loads(raw)
    project = document.get("project") or {}
    for dependency in project.get("dependencies") or []:
        text = str(dependency)
        if text.startswith("ovo-lab"):
            _, _, version = text.partition(">=")
            return version.strip() or None
    return None


def check(
    *,
    website: Path,
    config: Path,
    manifest: Optional[Path] = None,
    website_main: Optional[Path] = None,
    products_root: Optional[Path] = None,
    local_setup: Optional[Path] = None,
    tag_source: str = "git",
    github_token: str = "",
    timeout: float = 20.0,
) -> Dict[str, Any]:
    versions = _load(website / "versions.json")
    checkout = _load(config)
    products = checkout.get("products") or {}
    result: Dict[str, Any] = {
        "schema": SCHEMA,
        "website": str(website),
        "config": str(config),
        "tag_source": tag_source,
        "products": {},
        "runtime_floor": {},
        "problems": [],
        "boundary": (
            "版本同步检查读取固定 Website、website main、产品 tag/Release 与 PyPI；"
            "tag 存在不等于 GitHub Release 已发布，manifest 存在不等于包已上传。"
        ),
    }
    main_versions = _load(website_main / "versions.json") if website_main else None
    for product, info in products.items():
        repository = str(info.get("repository") or "")
        prefix = str(info.get("tag_prefix") or "v")
        expected = channel_version(versions, product)
        main_expected = channel_version(main_versions, product) if main_versions else None
        row: Dict[str, Any] = {"pinned": expected, "website_main": main_expected}
        if not expected:
            result["problems"].append("%s has no stable/preview channel" % product)
            result["products"][product] = row
            continue
        if main_expected and main_expected != expected:
            result["problems"].append(
                "%s pinned website has %s, website main has %s"
                % (product, expected, main_expected))
        try:
            tags = (github_releases(repository, token=github_token, timeout=timeout)
                    if tag_source == "github" else git_tags(repository, cwd=ROOT))
            published = latest_version(
                tag[len(prefix):] if prefix and tag.startswith(prefix) else tag
                for tag in tags)
        except SyncError as exc:
            published = None
            row["error"] = str(exc)
            result["problems"].append("%s: %s" % (product, exc))
        row["latest_tag"] = published
        if not published and "error" not in row:
            result["problems"].append("%s has no readable stable release tag" % product)
        if published and parse_version(published) != parse_version(expected):
            result["problems"].append(
                "%s pinned website has %s, latest tag is %s"
                % (product, expected, published))
        result["products"][product] = row

    manifest_path = manifest or (website / "release-manifest.json")
    shared_version = None
    if manifest_path.is_file():
        manifest_doc = _load(manifest_path)
        shared_version = str((((manifest_doc.get("shared_runtime") or {})
                               .get("source_version")) or ""))
    try:
        pypi = _pypi_versions("ovo-lab", timeout=timeout)
        released = str((pypi.get("info") or {}).get("version") or "")
        result["runtime_floor"]["pypi_latest"] = released
    except SyncError as exc:
        released = ""
        result["runtime_floor"]["error"] = str(exc)
        result["problems"].append("PyPI ovo-lab: %s" % exc)
    if shared_version and released and parse_version(shared_version) != parse_version(released):
        result["problems"].append(
            "website manifest records shared runtime %s, PyPI latest is %s"
            % (shared_version, released))
    result["runtime_floor"]["manifest"] = shared_version

    resolved_setup = local_setup
    if resolved_setup is None and products_root is not None:
        candidate = products_root / "ovo-lab" / "setup.py"
        if candidate.is_file():
            resolved_setup = candidate
    local_shared = _local_shared_version(resolved_setup)
    if local_shared:
        result["runtime_floor"]["local_source"] = local_shared
        if shared_version and parse_version(local_shared) != parse_version(shared_version):
            result["problems"].append(
                "local ovo-lab/setup.py has %s, website manifest records %s"
                % (local_shared, shared_version))

    if products_root:
        for product, info in products.items():
            relative = str(info.get("path") or "")
            floor = _runtime_floor(product, products_root / relative)
            if not floor:
                continue
            result["runtime_floor"][product] = floor
            if released and parse_version(floor) and parse_version(released) \
                    and parse_version(floor) > parse_version(released):
                result["problems"].append(
                    "%s requires ovo-lab>=%s, but PyPI only has %s"
                    % (product, floor, released))
            if local_shared and parse_version(floor) and parse_version(local_shared) \
                    and parse_version(floor) > parse_version(local_shared):
                result["problems"].append(
                    "%s requires ovo-lab>=%s, but local ovo-lab/setup.py is %s"
                    % (product, floor, local_shared))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--website", default="website",
                        help="Pinned website checkout used by Family CI")
    parser.add_argument("--website-main", default="",
                        help="Optional website main checkout for pin drift")
    parser.add_argument("--config", default=str(ROOT / "contracts" / "family-checkout.json"))
    parser.add_argument("--manifest", default="")
    parser.add_argument("--products-root", default="",
                        help="Optional family root with product checkouts for runtime floors")
    parser.add_argument("--local-setup", default=str(ROOT / "setup.py"),
                        help="Local ovo-lab/setup.py to verify against manifest shared_runtime")
    parser.add_argument("--tag-source", choices=("git", "github"), default="git")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        payload = check(
            website=Path(args.website), config=Path(args.config),
            manifest=Path(args.manifest) if args.manifest else None,
            website_main=Path(args.website_main) if args.website_main else None,
            products_root=Path(args.products_root) if args.products_root else None,
            local_setup=Path(args.local_setup) if args.local_setup else None,
            tag_source=args.tag_source,
            github_token=os.environ.get("GITHUB_TOKEN", ""),
        )
    except SyncError as exc:
        print("release sync: %s" % exc, file=sys.stderr)
        return 2
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.json:
        print(text)
    else:
        for product, row in payload["products"].items():
            print("%-8s pinned=%s latest=%s" % (
                product, row.get("pinned"), row.get("latest_tag") or "UNKNOWN"))
        print("PyPI ovo-lab: %s" % (payload["runtime_floor"].get("pypi_latest") or "UNKNOWN"))
    for problem in payload["problems"]:
        print("DRIFT: %s" % problem, file=sys.stderr)
    return 0 if not payload["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
