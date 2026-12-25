"""Capability registry: one machine-readable record per product capability.

The registry is generated from the evaluation catalogs, scenario contracts,
release manifest and host adapters. Products keep their business logic; this
table only fixes the metadata every surface (MCP tool list, Skill declaration,
CLI help, scenario coverage, benchmark registration, release matrix) must
agree on.

The module loads and cross-checks the table. Generation lives in
``scripts/build_capability_registry.py`` so the shared acceptance layer keeps
no dependency on the evaluation engine.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "ovo.capability-registry/1"
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "contracts" / "capability-registry.json"
PRODUCTS = ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo", "family")
CAPABILITY_RE = re.compile(r"^((ASK|GRO|VER|FOL|VID|RES|ADV)-C[0-9]{2}|LAB-C[0-9]{2})$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MATURITY = ("C0", "C1", "C2", "C3", "C4", "C5")
AUTHORIZATION = ("read_only", "authorized_write", "human_gate")
HOST_STATES = ("not_supported", "declared", "smoke_tested",
               "workflow_verified", "release_verified", "blocked")
HOST_EVIDENCE_STATES = ("smoke_tested", "workflow_verified", "release_verified")


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def load(path: Optional[Any] = None) -> Dict[str, Any]:
    target = Path(path) if path else DEFAULT_PATH
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError("capability registry not found: %s" % target) from exc
    except json.JSONDecodeError as exc:
        raise ValueError("%s is not valid JSON: %s" % (target, exc)) from exc
    if not isinstance(document, dict):
        raise ValueError("%s must contain one JSON object" % target)
    return document


def validate(document: Dict[str, Any], *, schemas: Dict[str, Any],
             scenarios: Dict[str, Dict[str, Any]],
             capabilities: Dict[str, Dict[str, Any]],
             suites: Dict[str, Dict[str, Any]],
             manifest: Dict[str, Any],
             adapters: Dict[str, Any],
             case_ids: set) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if document.get("schema") != SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % SCHEMA)]
    for key in ("version", "updated_at"):
        if not isinstance(document.get(key), str) or not DATE_RE.match(document[key]):
            errors.append(_error("DATE", key, "must be an ISO date"))
    rows = document.get("capabilities")
    if not isinstance(rows, list) or not rows:
        return [_error("CAPABILITIES", "capabilities", "must be a non-empty array")]

    seen = set()
    products_in_manifest = (manifest.get("products") or {})
    adapter_names = set((adapters.get("adapters") or {}))
    for index, row in enumerate(rows):
        path = "capabilities[%d]" % index
        if not isinstance(row, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        capability_id = str(row.get("capability_id") or "")
        if not CAPABILITY_RE.match(capability_id):
            errors.append(_error("CAPABILITY_ID", path + ".capability_id", "invalid id"))
        if capability_id in seen:
            errors.append(_error("DUPLICATE_ID", path + ".capability_id",
                                 "%s is registered twice" % capability_id))
        seen.add(capability_id)
        product = str(row.get("product") or "")
        if product not in PRODUCTS:
            errors.append(_error("PRODUCT", path + ".product", "unknown product"))
            continue
        catalog_row = capabilities.get(capability_id)
        if catalog_row is None:
            errors.append(_error("UNKNOWN_CAPABILITY", path + ".capability_id",
                                 "not present in the capability catalog"))
        elif catalog_row.get("product") != product:
            errors.append(_error("PRODUCT", path + ".product",
                                 "catalog belongs to %s" % catalog_row.get("product")))
        for key in ("service", "name", "statement"):
            if not isinstance(row.get(key), str) or not row[key].strip():
                errors.append(_error("TEXT", path + "." + key, "must be non-empty"))

        scenario_ids = row.get("scenario_ids")
        if not isinstance(scenario_ids, list) or not scenario_ids:
            errors.append(_error("SCENARIOS", path + ".scenario_ids",
                                 "must be a non-empty array"))
            scenario_ids = []
        for scenario_id in scenario_ids:
            scenario = scenarios.get(str(scenario_id))
            if scenario is None:
                errors.append(_error("UNKNOWN_SCENARIO", path + ".scenario_ids",
                                     "%r is not registered" % scenario_id))
                continue
            if capability_id not in (scenario.get("capability_ids") or []):
                errors.append(_error("SCENARIO_LINK", path + ".scenario_ids",
                                     "%s does not list %s" % (scenario_id, capability_id)))
            if scenario.get("product") != product:
                errors.append(_error("SCENARIO_PRODUCT", path + ".scenario_ids",
                                     "%s belongs to %s" % (scenario_id, scenario.get("product"))))

        entrypoints = row.get("entrypoints")
        if not isinstance(entrypoints, dict):
            errors.append(_error("ENTRYPOINTS", path + ".entrypoints", "must be an object"))
        else:
            manifest_product = products_in_manifest.get(product) or {}
            cli = entrypoints.get("cli")
            mcp = entrypoints.get("mcp")
            skill = entrypoints.get("skill")
            if not isinstance(cli, str):
                errors.append(_error("ENTRYPOINTS", path + ".entrypoints.cli", "must be a string"))
            elif product != "family" and manifest_product.get("cli_entrypoint") \
                    and cli != manifest_product["cli_entrypoint"]:
                errors.append(_error("CLI_DRIFT", path + ".entrypoints.cli",
                                     "does not match the release manifest"))
            if not isinstance(mcp, list) or not all(isinstance(item, str) for item in mcp):
                errors.append(_error("ENTRYPOINTS", path + ".entrypoints.mcp", "must be strings"))
            else:
                known = {tool.get("name") for tool in manifest_product.get("mcp_tools") or []}
                for tool in mcp:
                    if known and tool not in known:
                        errors.append(_error("MCP_DRIFT", path + ".entrypoints.mcp",
                                             "%r is not in the release manifest" % tool))
            if not isinstance(skill, str):
                errors.append(_error("ENTRYPOINTS", path + ".entrypoints.skill", "must be a string"))
            elif product != "family" and manifest_product.get("skill") \
                    and skill != (manifest_product["skill"] or {}).get("path"):
                errors.append(_error("SKILL_DRIFT", path + ".entrypoints.skill",
                                     "does not match the release manifest"))

        inputs = row.get("required_inputs")
        if not isinstance(inputs, list) or not all(isinstance(item, str) for item in inputs):
            errors.append(_error("INPUTS", path + ".required_inputs", "must be strings"))
        if row.get("authorization") not in AUTHORIZATION:
            errors.append(_error("AUTHORIZATION", path + ".authorization", "unknown value"))
        contracts = row.get("output_contracts")
        if not isinstance(contracts, list) or not all(isinstance(item, str) for item in contracts):
            errors.append(_error("CONTRACTS", path + ".output_contracts", "must be strings"))
        else:
            for uri in contracts:
                if uri not in schemas.get("schemas", {}):
                    errors.append(_error("UNKNOWN_CONTRACT", path + ".output_contracts",
                                         "%r is not registered" % uri))

        acceptance = row.get("acceptance")
        if not isinstance(acceptance, dict):
            errors.append(_error("ACCEPTANCE", path + ".acceptance", "must be an object"))
        else:
            for suite_id in acceptance.get("suite_ids") or []:
                if suite_id not in suites:
                    errors.append(_error("UNKNOWN_SUITE", path + ".acceptance.suite_ids",
                                         "%r is not registered" % suite_id))
            for case_id in acceptance.get("case_ids") or []:
                if case_id not in case_ids:
                    errors.append(_error("UNKNOWN_CASE", path + ".acceptance.case_ids",
                                         "%r is not a built case" % case_id))
            minutes = acceptance.get("max_human_minutes")
            if minutes is not None and (not isinstance(minutes, (int, float))
                                        or isinstance(minutes, bool) or minutes < 0):
                errors.append(_error("MINUTES", path + ".acceptance.max_human_minutes",
                                     "must be null or nonnegative"))
            if not isinstance(acceptance.get("external_receipt_required"), bool):
                errors.append(_error("RECEIPT", path + ".acceptance.external_receipt_required",
                                     "must be a boolean"))

        dependencies = row.get("dependencies")
        if not isinstance(dependencies, list) or not all(
                isinstance(item, str) for item in dependencies):
            errors.append(_error("DEPENDENCIES", path + ".dependencies", "must be strings"))
        if row.get("maturity") not in MATURITY:
            errors.append(_error("MATURITY", path + ".maturity", "unknown maturity"))

        compatibility = row.get("host_compatibility")
        if not isinstance(compatibility, dict):
            errors.append(_error("HOSTS", path + ".host_compatibility", "must be an object"))
        else:
            for name, state in compatibility.items():
                if name not in adapter_names:
                    errors.append(_error("UNKNOWN_HOST", path + ".host_compatibility",
                                         "%r has no adapter" % name))
                if state not in HOST_STATES:
                    errors.append(_error("HOST_STATE", path + ".host_compatibility." + name,
                                         "unknown state"))
                    continue
                adapter = ((adapters.get("adapters") or {}).get(name) or {})
                declared = str(adapter.get("status") or "")
                if not declared:
                    declared = ("smoke_tested" if adapter.get("verified") is True
                                else "declared")
                if state not in ("not_supported", declared):
                    errors.append(_error("HOST_STATE_MISMATCH",
                                         path + ".host_compatibility." + name,
                                         "registry says %s, adapter says %s"
                                         % (state, declared)))
                if state in HOST_EVIDENCE_STATES and not adapter.get("evidence"):
                    errors.append(_error("HOST_EVIDENCE",
                                         path + ".host_compatibility." + name,
                                         "%s needs adapter evidence" % state))

    releases = document.get("releases")
    if not isinstance(releases, dict):
        errors.append(_error("RELEASES", "releases", "must be an object"))
    else:
        for product, row in releases.items():
            manifest_product = products_in_manifest.get(product)
            if manifest_product is None:
                errors.append(_error("UNKNOWN_RELEASE", "releases." + product,
                                     "product is not in the release manifest"))
                continue
            if row.get("version") != manifest_product.get("version"):
                errors.append(_error("RELEASE_VERSION", "releases." + product,
                                     "version does not match the release manifest"))
            if row.get("channel") != manifest_product.get("release_channel"):
                errors.append(_error("RELEASE_CHANNEL", "releases." + product,
                                     "channel does not match the release manifest"))
            if row.get("package") != manifest_product.get("package"):
                errors.append(_error("RELEASE_PACKAGE", "releases." + product,
                                     "package does not match the release manifest"))
    if not isinstance(document.get("boundary"), str) or not document["boundary"].strip():
        errors.append(_error("BOUNDARY", "boundary", "must be non-empty"))
    return errors


def summary(document: Dict[str, Any]) -> Dict[str, Any]:
    by_product: Dict[str, int] = {}
    by_maturity: Dict[str, int] = {}
    for row in document.get("capabilities") or []:
        by_product[row.get("product", "unknown")] = by_product.get(row.get("product", "unknown"), 0) + 1
        by_maturity[row.get("maturity", "C0")] = by_maturity.get(row.get("maturity", "C0"), 0) + 1
    return {
        "schema": "ovo.capability-registry-summary/1",
        "capabilities": len(document.get("capabilities") or []),
        "by_product": by_product,
        "by_maturity": by_maturity,
        "releases": document.get("releases") or {},
        "boundary": document.get("boundary", ""),
    }


__all__ = ["SCHEMA", "DEFAULT_PATH", "PRODUCTS", "MATURITY", "AUTHORIZATION",
           "HOST_STATES", "load", "validate", "summary"]
