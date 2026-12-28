#!/usr/bin/env python3
"""Build one release manifest from the repository version sources.

The manifest is the single machine-readable surface for package name, version,
channel, CLI entry point, MCP surface size, skill identity, shared-runtime floor,
contract versions, host status and release evidence. README badges and website
copy are still human-edited, but a version claim now has one checked projection
instead of five hand-maintained lists.
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_module
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()
DEFAULT_OUT = FAMILY / "website" / "release-manifest.json"

PRODUCTS = {
    "askovo": {
        "repo": FAMILY / "Askovo",
        "version_source": FAMILY / "Askovo/VERSION",
        "pyproject": FAMILY / "Askovo/pyproject.toml",
        "mcp": FAMILY / "Askovo/skills/askovo/scripts/askovo_mcp.py",
        "skill": FAMILY / "Askovo/skills/askovo/SKILL.md",
    },
    "growovo": {
        "repo": FAMILY / "Growovo/代码仓库/Growovo",
        "version_source": FAMILY / "Growovo/代码仓库/Growovo/pyproject.toml",
        "pyproject": FAMILY / "Growovo/代码仓库/Growovo/pyproject.toml",
        "mcp": FAMILY / "Growovo/代码仓库/Growovo/mcp_server.py",
        "skill": FAMILY / "Growovo/代码仓库/Growovo/skills/growovo-gtm/SKILL.md",
    },
    "verovo": {
        "repo": FAMILY / "Verovo/代码仓库",
        "version_source": FAMILY / "Verovo/代码仓库/healthcheck/verovo_healthcheck/__init__.py",
        "pyproject": FAMILY / "Verovo/代码仓库/pyproject.toml",
        "mcp": FAMILY / "Verovo/代码仓库/healthcheck/verovo_healthcheck/mcp_server.py",
        "skill": FAMILY / "Verovo/代码仓库/skills/verovo/SKILL.md",
    },
    "folovo": {
        "repo": FAMILY / "Folovo",
        "version_source": FAMILY / "Folovo/pyproject.toml",
        "pyproject": FAMILY / "Folovo/pyproject.toml",
        "mcp": FAMILY / "Folovo/folovo/mcp.py",
        "skill": FAMILY / "Folovo/skills/folovo/SKILL.md",
    },
    "vidovo": {
        "repo": FAMILY / "Vidovo",
        "version_source": FAMILY / "Vidovo/360-agent/pyproject.toml",
        "pyproject": FAMILY / "Vidovo/360-agent/pyproject.toml",
        "mcp": FAMILY / "Vidovo/360-agent/src/agent360/mcp_server.py",
        "skill": FAMILY / "Vidovo/360-agent/src/agent360/resources/360-editing/SKILL.md",
    },
    "resovo": {
        "repo": FAMILY / "Resovo",
        "version_source": FAMILY / "Resovo/pyproject.toml",
        "pyproject": FAMILY / "Resovo/pyproject.toml",
        "mcp": FAMILY / "Resovo/resovo/mcp.py",
        "skill": FAMILY / "Resovo/skills/resovo/SKILL.md",
        # Resovo is distributed through GitHub Releases only; there is no PyPI
        # project yet, so release evidence points at the tagged release.
        "evidence": "github_release",
        "repository": "roy-tong/Resovo",
    },
    "adovo": {
        "repo": FAMILY / "Adovo",
        "version_source": FAMILY / "Adovo/VERSION",
        "pyproject": FAMILY / "Adovo/pyproject.toml",
        "mcp": FAMILY / "Adovo/adovo/mcp.py",
        "skill": FAMILY / "Adovo/skills/adovo/SKILL.md",
        "evidence": "github_release",
        "repository": "roy-tong/Adovo",
    },
}

CORE_CONTRACTS = (
    "ovo.task-result/1",
    "ovo.task-contract/1",
    "ovo.proof/1",
    "ovo.result-receipt/1",
    "ovo.delegated-task/1",
    "ovo.service-capability/1",
    "ovo.content-artifact/1",
    "ovo.storyboard-handoff/1",
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _version(config: Dict[str, Any]) -> str:
    path = Path(config["version_source"])
    text = _read(path)
    if path.name == "VERSION":
        return text.strip()
    if path.name == "pyproject.toml":
        match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
        return match.group(1) if match else "unknown"
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return match.group(1) if match else "unknown"


def _scripts(pyproject: Path) -> List[Dict[str, str]]:
    text = _read(pyproject)
    section = re.search(r"\[project\.scripts\](.*?)(?=\n\[|\Z)", text, re.S)
    if not section:
        return []
    rows = []
    for name, target in re.findall(r'^([A-Za-z0-9_.\-]+)\s*=\s*"([^"]+)"', section.group(1), re.M):
        rows.append({"name": name, "target": target})
    return rows


def _shared_version() -> str:
    text = _read(ROOT / "setup.py")
    match = re.search(r'version\s*=\s*"([^"]+)"', text)
    return match.group(1) if match else "unknown"


def _extract_mcp_tools(name: str, path: Path) -> List[Dict[str, str]]:
    """Extract real MCP tool names and descriptions via AST (avoids serverInfo false positives)."""
    import ast

    text = _read(path)
    if not text:
        return []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    tools: List[Dict[str, str]] = []
    seen = set()

    def _const_str(node: Any) -> str:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return _const_str(node.left) + _const_str(node.right)
        return ""

    # Pattern 1: dict literals with "name" + ("inputSchema" or "description") inside TOOLS / list
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            mapping = {}
            for k, v in zip(node.keys, node.values):
                ks = _const_str(k)
                if ks in ("name", "description", "inputSchema"):
                    mapping[ks] = v
            if "name" in mapping and ("inputSchema" in mapping or "description" in mapping):
                tname = _const_str(mapping["name"]).strip()
                if tname and tname not in seen and tname not in ("verovo-mcp", "mkt-server", "folovo-mcp", "askovo-mcp"):
                    seen.add(tname)
                    desc = _const_str(mapping.get("description")) if "description" in mapping else ""
                    tools.append({"name": tname, "description": desc[:160]})
    # Pattern 2: @mcp.tool() decorated functions (Vidovo FastMCP)
    if not tools:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    dec_src = ast.unparse(dec) if hasattr(ast, "unparse") else ""
                    if "mcp.tool" in dec_src:
                        tname = node.name
                        if tname not in seen:
                            seen.add(tname)
                            doc = (ast.get_docstring(node) or "").splitlines()
                            tools.append({"name": tname, "description": (doc[0] if doc else "")[:160]})
    return tools


def _mcp_surface(name: str, path: Path) -> Dict[str, Any]:
    text = _read(path)
    all_tools = _extract_mcp_tools(name, path)
    full_count = len(all_tools) if all_tools else max(
        text.count('"name": "'), text.count("@mcp.tool()"), text.count("@mcp.tool(")
    )
    default_profile = "full"
    default_tools = list(all_tools)
    default_count = full_count
    if name == "askovo":
        prof = _read(FAMILY / "Askovo/skills/askovo/scripts/mcp_profile.py")
        if 'DEFAULT_PROFILE = "task"' in prof:
            default_profile = "task"
            m = re.search(r"TASK_TOOL_NAMES\s*=\s*frozenset\(\{(.*?)\}\)", prof, re.S)
            if m:
                allowed = set(re.findall(r'"([^"]+)"', m.group(1)))
                default_count = len(allowed)
                default_tools = [t for t in all_tools if t["name"] in allowed]
    elif name == "growovo":
        if 'DEFAULT_MCP_PROFILE = "task"' in text:
            default_profile = "task"
            m = re.search(r"TASK_TOOL_NAMES\s*=\s*frozenset\(\{(.*?)\}\)", text, re.S)
            if m:
                allowed = set(re.findall(r'"([^"]+)"', m.group(1)))
                default_count = len(allowed)
                default_tools = [t for t in all_tools if t["name"] in allowed]
    elif name == "vidovo":
        if 'DEFAULT_MCP_PROFILE = "task"' in text:
            default_profile = "task"
            m = re.search(
                r"TASK_PROFILE_TOOLS(?:\s*:[^=]+)?\s*=\s*(?:frozenset\(\s*\{(.*?)\}\s*\)|\((.*?)\))",
                text,
                re.S,
            )
            if m:
                allowed = set(re.findall(r'"([^"]+)"', m.group(1) or m.group(2) or ""))
                default_count = len(allowed)
                default_tools = [t for t in all_tools if t["name"] in allowed]
    elif name == "adovo":
        if 'DEFAULT_MCP_PROFILE = "task"' in text:
            default_profile = "task"
            import ast as _ast
            for node in _ast.walk(_ast.parse(text)):
                if isinstance(node, _ast.Assign) and any(
                        isinstance(t, _ast.Name) and t.id == "TASK_TOOL_NAMES" for t in node.targets):
                    names = set(_ast.literal_eval(node.value))
                    default_count = len(names)
                    default_tools = [t for t in all_tools if t["name"] in names]
                    break
    return {
        "default_profile": default_profile,
        "default_tool_count": default_count,
        "full_tool_count": full_count,
        "mcp_tools": default_tools,
    }


def _mcp_tools(path: Path) -> int:
    extracted = _extract_mcp_tools("", path)
    if extracted:
        return len(extracted)
    text = _read(path)
    return max(text.count('"name": "'), text.count("@mcp.tool()"), text.count("@mcp.tool("))


def _skill_identity(path: Path, product_version: str = "") -> Dict[str, str]:
    data = path.read_bytes() if path.is_file() else b""
    try:
        relative = str(path.resolve().relative_to(FAMILY.resolve()))
    except ValueError:
        relative = path.name
    skill_ver = product_version or "unknown"
    if data:
        text = data.decode("utf-8", errors="replace")
        m = re.search(r"(?m)^version\s*:\s*([0-9]+\.[0-9]+\.[0-9]+)", text)
        if m:
            skill_ver = m.group(1)
    return {
        "path": relative,
        "version": skill_ver,
        "sha256": hashlib.sha256(data).hexdigest() if data else "missing",
    }


def _runtime_floor(pyproject: Path) -> str:
    text = _read(pyproject)
    match = re.search(r'ovo-lab>=([0-9]+\.[0-9]+\.[0-9]+)', text)
    return match.group(1) if match else ""


def _host_status() -> Dict[str, Any]:
    path = ROOT / "eval_policies" / "host-adapters.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"adapters": {}, "verified": False, "boundary": "host-adapters.json unreadable"}
    rows = {}
    for name, adapter in (document.get("adapters") or {}).items():
        status = str(adapter.get("status") or "")
        if not status:
            status = "smoke_tested" if adapter.get("verified") is True else "declared"
        rows[name] = {
            "status": status,
            "evidence": list(adapter.get("evidence") or []),
            "verified": status in ("smoke_tested", "workflow_verified",
                                   "release_verified"),
            "transports": adapter.get("transports") or {},
            "identity_strength": adapter.get("identity_strength") or "unknown",
        }
    return {
        "adapters": rows,
        "verified": all(row["verified"] for row in rows.values()) if rows else False,
        "boundary": document.get("boundary") or "adapter configuration is not execution evidence",
    }


PRODUCT_CONTRACTS = {
    "askovo": (
        "ovo.task-result/1", "ovo.task-contract/1", "ovo.proof/1",
        "ovo.result-receipt/1", "ovo.delegated-task/1", "ovo.service-capability/1",
    ),
    "growovo": (
        "ovo.task-result/1", "ovo.task-contract/1", "ovo.proof/1",
        "ovo.result-receipt/1", "ovo.delegated-task/1", "ovo.service-capability/1",
        "ovo.content-artifact/1",
    ),
    "verovo": (
        "ovo.task-result/1", "ovo.task-contract/1", "ovo.proof/1",
        "ovo.result-receipt/1", "ovo.delegated-task/1", "ovo.service-capability/1",
    ),
    "folovo": (
        "ovo.task-result/1", "ovo.task-contract/1", "ovo.proof/1",
        "ovo.result-receipt/1", "ovo.delegated-task/1", "ovo.service-capability/1",
        "ovo.content-artifact/1", "ovo.storyboard-handoff/1",
    ),
    "vidovo": (
        "ovo.task-result/1", "ovo.task-contract/1", "ovo.proof/1",
        "ovo.result-receipt/1", "ovo.delegated-task/1", "ovo.service-capability/1",
        "ovo.storyboard-handoff/1",
    ),
    "resovo": (
        "ovo.task-result/1", "ovo.task-contract/1", "ovo.proof/1",
        "ovo.capability-usage/1",
    ),
    "adovo": (
        "ovo.task-state/1", "ovo.task-result/1", "ovo.task-contract/1",
        "ovo.proof/1", "ovo.execution-usage/1", "ovo.capability-usage/1",
    ),
}


def _contract_versions(product: str = "") -> Dict[str, str]:
    try:
        document = json.loads((ROOT / "contracts" / "family-schemas.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    schemas = document.get("schemas") or {}
    selected = {}
    uris = PRODUCT_CONTRACTS.get(product, CORE_CONTRACTS)
    for uri in uris:
        entry = schemas.get(uri)
        if entry:
            selected[uri] = str(entry.get("status") or "registered")
    return selected


def build_manifest() -> Dict[str, Any]:
    versions_path = FAMILY / "website" / "versions.json"
    try:
        versions = json.loads(versions_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        versions = {"products": {}}
    products = {}
    shared_floor = str((versions.get("shared_runtime") or {}).get("stable") or "")
    for name, config in PRODUCTS.items():
        channel_row = (versions.get("products") or {}).get(name) or {}
        if "stable" in channel_row:
            channel = "stable"
        elif "preview" in channel_row:
            channel = "preview"
        else:
            channel = "unpublished"
        version = _version(config)
        mcp_info = _mcp_surface(name, Path(config["mcp"]))
        pkg_name = channel_row.get("package") or name
        if config.get("evidence") == "github_release":
            evidence_kind = "github_release"
            evidence_url = "https://github.com/%s/releases/tag/v%s" % (
                config.get("repository") or "roy-tong/%s" % name, version)
        else:
            evidence_kind = "pypi"
            evidence_url = "https://pypi.org/pypi/%s/%s/json" % (pkg_name, version)
        skill_info = _skill_identity(Path(config["skill"]), product_version=version)
        products[name] = {
            "version": version,
            "release_channel": channel,
            "package": pkg_name,
            "cli_entrypoint": channel_row.get("command") or "",
            "console_scripts": _scripts(Path(config["pyproject"])),
            "mcp_tool_count": mcp_info["default_tool_count"],
            "mcp_default_profile": mcp_info["default_profile"],
            "mcp_full_tool_count": mcp_info["full_tool_count"],
            "mcp_tools": mcp_info["mcp_tools"],
            "skill": skill_info,
            "skill_version": skill_info["version"],
            "runtime_min_version": _runtime_floor(Path(config["pyproject"])) or shared_floor,
            "contract_versions": _contract_versions(name),
            "supported_hosts": _host_status(),
            "capability_status": (
                "stable" if channel == "stable"
                else "preview" if channel == "preview"
                else "engineering_candidate"
            ),
            "release_evidence": [{
                "kind": evidence_kind,
                "version": version,
                "url": evidence_url,
                "verified": False,
                "note": "URL 是待核验入口；本地构建通过不等于 PyPI/线上已发布或可用。",
            }],
        }
    return {
        "schema_version": "1",
        "generated_at": "deterministic: run script after version changes",
        "shared_runtime": {
            "package": "ovo-lab",
            "source_version": _shared_version(),
        },
        "source_versions": "website/versions.json",
        "products": products,
        "boundary": (
            "每个产品的版本、渠道、包名、CLI、MCP 默认/全量工具数、Skill 哈希、共享层下限与合同版本"
            "来自源码和 versions.json；supported_hosts.adapters.status 是宿主级声明，"
            "能力级 not_supported 表示该能力不在场景 applicable_hosts 范围，不代表否定宿主；"
            "verified=false 表示未完成宿主验收；"
            "release_evidence.verified=false 表示未独立核验 PyPI/线上发布。"
        ),
    }


def render_versions_json(manifest: Dict[str, Any], existing_text: str) -> str:
    """Project source versions from the release manifest into website/versions.json."""
    document = json.loads(existing_text) if existing_text.strip() else {
        "schema": "ovo.release-channels/1", "updated_at": "", "products": {},
    }
    shared_ver = str((manifest.get("shared_runtime") or {}).get("source_version") or "")
    if shared_ver:
        shared_row = document.setdefault("shared_runtime", {})
        shared_row["stable"] = shared_ver
        shared_row["package"] = "ovo-lab"
        shared_row["command"] = "ovo-lab"
    products = document.setdefault("products", {})
    for name, info in manifest["products"].items():
        row = products.setdefault(name, {})
        channel = info["release_channel"]
        if channel in ("stable", "preview"):
            row[channel] = info["version"]
        row["package"] = info["package"]
        if info["cli_entrypoint"]:
            row["command"] = info["cli_entrypoint"]
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def render_agent_tools(text: str, shared_version: str) -> str:
    """Sync the agent directory's install command with the shared runtime version."""
    document = json.loads(text) if text.strip() else {}
    product = document.setdefault("products", {}).setdefault("ovo-lab", {})
    installation = product.setdefault("installation", {})
    command = "pip install ovo-lab==%s" % shared_version
    installation["stable"] = command
    installation["preview"] = command
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def render_readme_table(manifest: Dict[str, Any]) -> str:
    """Render the managed Markdown product matrix from the release manifest."""
    shared = manifest.get("shared_runtime") or {}
    shared_ver = str(shared.get("source_version") or "")
    lines = [
        "| Product | Version | Channel | CLI | MCP (default / full) | Shared Floor |",
        "| --- | --- | --- | --- | --- | --- |",
        "| `ovo-lab` | `%s` | shared runtime | `ovo-lab` | - | `L1 stdlib + L2 extras` |"
        % shared_ver,
    ]
    for name, info in manifest["products"].items():
        mcp_desc = "%d (%s) / %d" % (
            info["mcp_tool_count"], info["mcp_default_profile"], info["mcp_full_tool_count"])
        lines.append(
            "| `%s` | `%s` | %s | `%s` | %s | `ovo-lab>=%s` |"
            % (name, info["version"], info["release_channel"],
               info["cli_entrypoint"] or "-", mcp_desc,
               info["runtime_min_version"] or shared_ver))
    return "\n".join(lines)


def sync_readme_block(readme_path: Path, manifest: Dict[str, Any], *, check: bool = False) -> bool:
    """Sync or check managed release blocks in a README file."""
    if not readme_path.is_file():
        return True
    original = readme_path.read_text(encoding="utf-8")
    updated = original
    pattern = re.compile(
        r"(<!--OVO:RELEASE-MANIFEST-->)(.*?)(<!--/OVO:RELEASE-MANIFEST-->)", re.S)
    if pattern.search(updated):
        table = "\n" + render_readme_table(manifest) + "\n"
        updated = pattern.sub(lambda m: m.group(1) + table + m.group(3), updated, count=1)
    shared_ver = str((manifest.get("shared_runtime") or {}).get("source_version") or "")
    if shared_ver:
        ver_pattern = re.compile(
            r"(<!--OVO:ovo-lab-version-->)(.*?)(<!--/OVO:ovo-lab-version-->)", re.S)
        if ver_pattern.search(updated):
            updated = ver_pattern.sub(lambda m: m.group(1) + shared_ver + m.group(3), updated)
    if updated == original:
        return True
    if check:
        return False
    readme_path.write_text(updated, encoding="utf-8")
    return True


def render_compat_matrix_html(manifest: Dict[str, Any], *, lang: str = "zh") -> str:
    """Render the managed HTML family version & compatibility matrix."""
    shared_ver = html_module.escape(
        str((manifest.get("shared_runtime") or {}).get("source_version") or ""))
    if lang == "en":
        headers = ("Component", "Version", "Channel", "CLI", "MCP (default / full)", "Shared Runtime Floor")
        shared_channel = "shared runtime"
        shared_floor = "L1 stdlib core + L2 extras"
    else:
        headers = ("组件", "版本", "渠道", "CLI", "MCP（默认 / 全量）", "共享层下限")
        shared_channel = "共享运行时"
        shared_floor = "L1 零依赖核心 + L2 可选扩展"
    rows = [
        (
            "<code>ovo-lab</code>",
            "<code>%s</code>" % shared_ver,
            shared_channel,
            "<code>ovo-lab</code>",
            "-",
            "<code>%s</code>" % html_module.escape(shared_floor),
        ),
    ]
    for name, info in manifest["products"].items():
        mcp_desc = "%d (%s) / %d" % (
            info["mcp_tool_count"], info["mcp_default_profile"], info["mcp_full_tool_count"])
        floor = info["runtime_min_version"] or shared_ver
        rows.append((
            "<code>%s</code>" % html_module.escape(name),
            "<code>%s</code>" % html_module.escape(str(info["version"])),
            html_module.escape(str(info["release_channel"])),
            "<code>%s</code>" % html_module.escape(str(info["cli_entrypoint"] or "-")),
            html_module.escape(mcp_desc),
            "<code>ovo-lab&gt;=%s</code>" % html_module.escape(str(floor)),
        ))
    thead = "".join("<th>%s</th>" % h for h in headers)
    tbody = "".join("<tr>" + "".join("<td>%s</td>" % c for c in row) + "</tr>" for row in rows)
    return (
        '<div class="table-wrap"><table class="compat-matrix">'
        "<thead><tr>%s</tr></thead><tbody>%s</tbody>"
        "</table></div>" % (thead, tbody)
    )


def sync_compat_matrix(page_path: Path, manifest: Dict[str, Any], *,
                       lang: str = "zh", check: bool = False) -> bool:
    """Sync or check <!--OVO:COMPAT-MATRIX--> in website/ovo-lab pages."""
    if not page_path.is_file():
        return True
    original = page_path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"(<!--OVO:COMPAT-MATRIX-->)(.*?)(<!--/OVO:COMPAT-MATRIX-->)", re.S)
    if not pattern.search(original):
        return True
    rendered = render_compat_matrix_html(manifest, lang=lang)
    updated = pattern.sub(lambda m: m.group(1) + rendered + m.group(3), original, count=1)
    if updated == original:
        return True
    if check:
        return False
    page_path.write_text(updated, encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sync", action="store_true",
                        help="Generate manifest, sync versions.json, README table and website blocks")
    parser.add_argument("--check-all", action="store_true",
                        help="Verify manifest, versions.json, README table and website blocks have zero drift")
    args = parser.parse_args()
    payload = build_manifest()
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path = Path(args.out).expanduser()
    versions_path = FAMILY / "website" / "versions.json"
    readme_path = ROOT / "README.md"
    agent_tools_paths = [ROOT / "agent-tools.json",
                         FAMILY / "website" / "agent-tools.json"]
    compat_pages = [
        (FAMILY / "website" / "ovo-lab" / "index.html", "zh"),
        (FAMILY / "website" / "ovo-lab" / "en.html", "en"),
    ]
    sync_script = FAMILY / "website" / "assets" / "sync_versions.py"
    shared_version = str((payload.get("shared_runtime") or {}).get("source_version") or "")

    if args.check_all:
        stale = []
        current = path.read_text(encoding="utf-8") if path.is_file() else ""
        if current != text:
            stale.append(str(path))
        if versions_path.is_file():
            existing_v = versions_path.read_text(encoding="utf-8")
            if render_versions_json(payload, existing_v) != existing_v:
                stale.append(str(versions_path))
        for agent_tools_path in agent_tools_paths:
            if not agent_tools_path.is_file():
                continue
            existing_a = agent_tools_path.read_text(encoding="utf-8")
            if render_agent_tools(existing_a, shared_version) != existing_a:
                stale.append(str(agent_tools_path))
        if not sync_readme_block(readme_path, payload, check=True):
            stale.append(str(readme_path))
        for page_path, lang in compat_pages:
            if not sync_compat_matrix(page_path, payload, lang=lang, check=True):
                stale.append(str(page_path))
        if sync_script.is_file():
            res = subprocess.run([sys.executable, str(sync_script), "--check"],
                                 cwd=FAMILY / "website", text=True, capture_output=True)
            if res.returncode != 0:
                stale.append("website/sync_versions: " + (res.stdout + res.stderr).strip())
        if stale:
            print("release surfaces out of sync:\n  " + "\n  ".join(stale))
            return 1
        print("all release surfaces are synchronized (%d products)" % len(payload["products"]))
        return 0

    if args.check:
        current = path.read_text(encoding="utf-8") if path.is_file() else ""
        if current != text:
            print("release manifest is stale: %s" % path)
            return 1
        print("release manifest is current: %s" % path)
        return 0

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if args.sync:
        if versions_path.is_file():
            existing_v = versions_path.read_text(encoding="utf-8")
            updated_v = render_versions_json(payload, existing_v)
            if updated_v != existing_v:
                versions_path.write_text(updated_v, encoding="utf-8")
        for agent_tools_path in agent_tools_paths:
            if not agent_tools_path.is_file():
                continue
            existing_a = agent_tools_path.read_text(encoding="utf-8")
            updated_a = render_agent_tools(existing_a, shared_version)
            if updated_a != existing_a:
                agent_tools_path.write_text(updated_a, encoding="utf-8")
        sync_readme_block(readme_path, payload, check=False)
        for page_path, lang in compat_pages:
            sync_compat_matrix(page_path, payload, lang=lang, check=False)
        if sync_script.is_file():
            res = subprocess.run([sys.executable, str(sync_script)],
                                 cwd=FAMILY / "website", text=True, capture_output=True)
            if res.returncode != 0:
                print(res.stdout + res.stderr, file=sys.stderr)
                return res.returncode
        print("synchronized release manifest, versions.json, README table and website (%d products)"
              % len(payload["products"]))
        return 0
    print("wrote %s (%d products)" % (path, len(payload["products"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
