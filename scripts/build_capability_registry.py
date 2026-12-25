#!/usr/bin/env python3
"""Generate ``contracts/capability-registry.json`` from the family catalogs.

Sources, in order of authority: capability/scenario/suite catalogs, scenario
contracts, case task contracts, the release manifest and the host adapters.
Products keep their business logic; this table is the single metadata view
that MCP tool lists, Skill declarations, CLI entries, scenario coverage,
benchmark registration and the release matrix are checked against.

``--check`` fails when the checked-in table drifts; ``--write`` regenerates it.
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()
BENCHMARKS = ROOT / "benchmarks"
OUT = ROOT / "contracts" / "capability-registry.json"
SCHEMA = "ovo.capability-registry/1"
MATURITY_ORDER = ("C0", "C1", "C2", "C3", "C4", "C5")
STATUS_LEVEL = {
    "not_run": "C0",
    "synthetic_passed": "C2",
    "real_partial": "C3",
    "accepted_real": "C4",
    "accepted_external": "C5",
}
SHARED_PACKAGES = ("ovo_acceptance", "ovo_content", "ovo_eval", "ovo_runtime", "ovo_telemetry")
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "build",
             "dist", ".pytest_cache", "artifacts", "samples", ".agent-runtime"}
FAMILY_CONTRACTS = (
    "ovo.task-result/1", "ovo.task-contract/1", "ovo.proof/1",
    "ovo.result-receipt/1", "ovo.delegated-task/1", "ovo.service-capability/1",
)


def _load(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _scenario_contracts() -> Dict[str, Dict[str, Any]]:
    contracts: Dict[str, Dict[str, Any]] = {}
    for product in ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo", "family"):
        directory = BENCHMARKS / product / "scenarios"
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            document = _load(path)
            scenario_id = document.get("scenario_id")
            if scenario_id:
                contracts[str(scenario_id)] = document
    return contracts


def _case_inputs(case_id: str) -> List[str]:
    contract = BENCHMARKS / "cases" / case_id / "task-contract.json"
    if not contract.is_file():
        return []
    document = _load(contract)
    return sorted({str((item or {}).get("kind") or "") for item in document.get("inputs") or []
                   if (item or {}).get("kind")})


def _product_root(product: str) -> Optional[Path]:
    if product == "family":
        return None
    return {
        "askovo": FAMILY / "Askovo",
        "growovo": FAMILY / "Growovo/代码仓库/Growovo",
        "verovo": FAMILY / "Verovo/代码仓库",
        "folovo": FAMILY / "Folovo",
        "vidovo": FAMILY / "Vidovo",
        "resovo": FAMILY / "Resovo",
        "adovo": FAMILY / "Adovo",
    }.get(product)


@functools.lru_cache(maxsize=None)
def _dependencies(product: str) -> tuple:
    root = _product_root(product)
    if root is None:
        return ("ovo_acceptance",)
    text = []
    for path in root.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        relative = "/" + str(path)
        if "/tests/" in relative or "/test_" in relative:
            continue
        try:
            text.append(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    combined = "\n".join(text)
    return tuple(package for package in SHARED_PACKAGES if package in combined)


def _max_level(levels: List[str]) -> str:
    if not levels:
        return "C0"
    return max(levels, key=MATURITY_ORDER.index)


def build() -> Dict[str, Any]:
    capabilities_doc = _load(BENCHMARKS / "registry" / "capabilities.json")
    family_caps_doc = _load(BENCHMARKS / "registry" / "family-capabilities.json")
    scenarios_doc = _load(BENCHMARKS / "registry" / "scenarios.json")
    suites_doc = _load(BENCHMARKS / "registry" / "suites.json")
    manifest = _load(FAMILY / "website" / "release-manifest.json")
    adapters_doc = _load(ROOT / "eval_policies" / "host-adapters.json")

    scenarios = {row["scenario_id"]: row for row in scenarios_doc["scenarios"]}
    contracts = _scenario_contracts()
    suites = {row["suite_id"]: row for row in suites_doc["suites"]}
    capabilities = list(capabilities_doc["capabilities"]) + list(family_caps_doc["capabilities"])
    manifest_products = manifest.get("products") or {}
    adapter_names = list((adapters_doc.get("adapters") or {}))

    rows = []
    for capability in sorted(capabilities, key=lambda row: row["capability_id"]):
        capability_id = capability["capability_id"]
        product = capability["product"]
        scenario_ids = list(capability.get("scenario_ids") or [])
        case_ids = sorted({str(case_id)
                           for scenario_id in scenario_ids
                           for case_id in (scenarios.get(scenario_id) or {}).get("case_refs") or []})
        suite_ids = sorted(suite_id for suite_id, suite in suites.items()
                           if set(case_ids) & set(suite.get("case_ids") or []))
        scenario_contracts = [contracts[scenario_id] for scenario_id in scenario_ids
                              if scenario_id in contracts]
        writes = any(((contract.get("environment") or {}).get("external_writes")
                      == "authorized_write") for contract in scenario_contracts)
        receipts = any((((contract.get("evaluation") or {}).get("acceptance") or {})
                        .get("external_receipt_required")) for contract in scenario_contracts)
        minutes = [((contract.get("evaluation") or {}).get("acceptance") or {})
                   .get("max_human_minutes") for contract in scenario_contracts]
        minutes = [value for value in minutes if isinstance(value, (int, float))
                   and not isinstance(value, bool)]
        hosts = sorted({host for contract in scenario_contracts
                        for host in contract.get("applicable_hosts") or []})

        product_row = manifest_products.get(product) or {}
        if product == "family":
            entrypoints = {"cli": "ovo-lab", "mcp": [], "skill": ""}
            contracts_for_product = list(FAMILY_CONTRACTS)
        else:
            entrypoints = {
                "cli": product_row.get("cli_entrypoint") or "",
                "mcp": [tool.get("name") for tool in product_row.get("mcp_tools") or []],
                "skill": (product_row.get("skill") or {}).get("path") or "",
            }
            contracts_for_product = sorted(product_row.get("contract_versions") or {})

        compatibility = {}
        for name in adapter_names:
            adapter = (adapters_doc.get("adapters") or {}).get(name) or {}
            status = str(adapter.get("status") or "")
            if not status:
                status = "smoke_tested" if adapter.get("verified") is True else "declared"
            compatibility[name] = status if name in hosts else "not_supported"

        rows.append({
            "capability_id": capability_id,
            "product": product,
            "service": capability.get("service") or "",
            "name": capability.get("name") or "",
            "statement": capability.get("statement") or "",
            "scenario_ids": scenario_ids,
            "entrypoints": entrypoints,
            "required_inputs": sorted({kind for case_id in case_ids
                                       for kind in _case_inputs(case_id)}),
            "authorization": "authorized_write" if writes else
                             ("human_gate" if receipts else "read_only"),
            "output_contracts": contracts_for_product,
            "acceptance": {
                "suite_ids": suite_ids,
                "case_ids": case_ids,
                "max_human_minutes": min(minutes) if minutes else None,
                "external_receipt_required": bool(receipts),
            },
            "dependencies": _dependencies(product),
            "maturity": _max_level([STATUS_LEVEL.get(
                (scenarios.get(scenario_id) or {}).get("acceptance_status", "not_run"), "C0")
                for scenario_id in scenario_ids]),
            "host_compatibility": compatibility,
        })

    releases = {
        name: {
            "version": row.get("version") or "",
            "channel": row.get("release_channel") or "",
            "package": row.get("package") or name,
        }
        for name, row in manifest_products.items()
    }
    updated = str(scenarios_doc.get("updated_at") or "2026-12-13")
    return {
        "schema": SCHEMA,
        "version": updated,
        "updated_at": updated,
        "capabilities": rows,
        "releases": releases,
        "boundary": (
            "能力元数据从评测目录、场景合同、发布清单与宿主适配器生成；"
            "maturity 只是已有证据的投影，host_compatibility=declared 不代表宿主实测通过。"
            "产品业务逻辑仍以各产品仓库为准。"
        ),
    }


def render(document: Dict[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()
    document = build()
    text = render(document)
    path = Path(args.out).expanduser()
    if args.check:
        current = path.read_text(encoding="utf-8") if path.is_file() else ""
        if current != text:
            print("capability registry is stale: %s" % path)
            return 1
        print("capability registry is current: %s (%d capabilities)"
              % (path, len(document["capabilities"])))
        return 0
    if args.write or not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print("wrote %s (%d capabilities)" % (path, len(document["capabilities"])))
        return 0
    print("pass --check or --write", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
