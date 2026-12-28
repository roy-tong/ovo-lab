"""Load and structurally validate the family document-type registry.

`contracts/family-schemas.json` lists every schema URI the family knows about,
with who owns it and whether it is a real JSON Schema, a module-declared kind,
or a product-local document type. The registry is a table, not a validator: it
does not decide whether a document is valid, only whether its `schema` string
is one the family has agreed to recognise.

Two halves keep it honest, and they live in different places on purpose:

* this module checks the table against itself and against `contracts/`
  (a `schema` entry whose `$id` does not match the contract file it names is a
  broken table, and a table nobody validates goes stale silently);
* `tests/test_schema_registry_coverage.py` checks the table against the three
  products' source code, because deciding that needs the sibling checkouts and
  a product must stay installable without them.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

REGISTRY_SCHEMA = "ovo.family-schemas/1"
_PKG_CONTRACTS = Path(__file__).resolve().parent / "contracts"
_REPO_CONTRACTS = Path(__file__).resolve().parent.parent / "contracts"
DEFAULT_PATH = (
    _PKG_CONTRACTS / "family-schemas.json"
    if (_PKG_CONTRACTS / "family-schemas.json").is_file()
    else _REPO_CONTRACTS / "family-schemas.json"
)
STATUSES = ("schema", "module", "product-local")
FAMILY_OWNER = "family"


def load_registry(path: str | Path | None = None) -> Dict[str, Any]:
    target = Path(path) if path else DEFAULT_PATH
    return json.loads(target.read_text(encoding="utf-8"))


def validate_registry(doc: Dict[str, Any],
                      contracts_dir: str | Path | None = None) -> List[str]:
    errors: List[str] = []
    if doc.get("schema") != REGISTRY_SCHEMA:
        errors.append("schema must be %s" % REGISTRY_SCHEMA)

    roots = doc.get("roots")
    if not isinstance(roots, dict) or not roots:
        errors.append("roots must be a non-empty object")
        roots = {}

    statuses = doc.get("statuses")
    if not isinstance(statuses, dict):
        errors.append("statuses must be an object")
        statuses = {}
    for status in STATUSES:
        if not isinstance(statuses.get(status), str) or not statuses[status].strip():
            errors.append("statuses.%s must be a non-empty description" % status)

    schemas = doc.get("schemas")
    if not isinstance(schemas, dict) or not schemas:
        errors.append("schemas must be a non-empty object")
        schemas = {}

    counts = doc.get("counts")
    actual = {status: 0 for status in STATUSES}
    directory = Path(contracts_dir) if contracts_dir else DEFAULT_PATH.parent

    for uri, entry in schemas.items():
        if not isinstance(entry, dict):
            errors.append("schemas.%s must be an object" % uri)
            continue
        owner, status = entry.get("owner"), entry.get("status")
        if owner not in roots:
            errors.append("schemas.%s.owner %r is not a declared root" % (uri, owner))
        consumers = entry.get("consumers", [])
        if not isinstance(consumers, list) or any(consumer not in roots for consumer in consumers):
            errors.append("schemas.%s.consumers must name declared roots" % uri)
        if status not in STATUSES:
            errors.append("schemas.%s.status must be one of %r" % (uri, STATUSES))
            continue
        actual[status] += 1
        # 命名空间纪律：ovo. 只属于共同层，产品文档必须挂在自己的前缀下。
        # 少了这一条，任何一个产品都能自称家族标准，而读者看不出来。
        if owner == FAMILY_OWNER and not uri.startswith("ovo."):
            errors.append("schemas.%s is owned by the family layer but not in the ovo. namespace" % uri)
        if owner != FAMILY_OWNER and not uri.startswith("%s." % owner):
            errors.append("schemas.%s must start with %r to match its owner" % (uri, "%s." % owner))
        if status == "schema":
            errors.extend(_contract_errors(uri, entry, directory))
        elif status == "module":
            module = entry.get("module")
            if not uri.startswith("ovo."):
                errors.append("schemas.%s is module-declared and must be in the ovo. namespace" % uri)
            if not isinstance(module, str) or not module.strip():
                errors.append("schemas.%s.module must name the declaring module" % uri)
            elif not (Path(__file__).resolve().parent.parent / module).is_file():
                errors.append("schemas.%s.module %r does not exist" % (uri, module))
        else:
            for field in ("contract", "module"):
                if field in entry:
                    errors.append("schemas.%s is product-local and must not declare %s" % (uri, field))

    for status, expected in (counts or {}).items():
        if status in actual and expected != actual[status]:
            errors.append("counts.%s says %r, the table holds %d" % (status, expected, actual[status]))
    for status in STATUSES:
        if isinstance(counts, dict) and status not in counts:
            errors.append("counts.%s is missing" % status)
    return errors


def _contract_errors(uri: str, entry: Dict[str, Any], directory: Path) -> List[str]:
    errors: List[str] = []
    contract = entry.get("contract")
    if not isinstance(contract, str) or not contract.strip():
        errors.append("schemas.%s.contract must name a file in contracts/" % uri)
        return errors
    if "module" in entry:
        errors.append("schemas.%s declares both contract and module" % uri)
    path = directory / contract
    if not path.is_file():
        errors.append("schemas.%s.contract %r does not exist" % (uri, contract))
        return errors
    try:
        declared = json.loads(path.read_text(encoding="utf-8")).get("$id")
    except (OSError, ValueError) as error:  # pragma: no cover - 坏 JSON 由 schema 测试报
        errors.append("schemas.%s.contract %r is unreadable: %s" % (uri, contract, error))
        return errors
    if declared != uri:
        errors.append("schemas.%s.contract %r declares $id %r" % (uri, contract, declared))
    return errors


def family_contract_uris(doc: Dict[str, Any] | None = None) -> List[str]:
    """The URIs backed by a real JSON Schema file, sorted."""
    registry = doc or load_registry()
    return sorted(uri for uri, entry in (registry.get("schemas") or {}).items()
                  if isinstance(entry, dict) and entry.get("status") == "schema")


__all__ = [
    "REGISTRY_SCHEMA", "DEFAULT_PATH", "STATUSES", "FAMILY_OWNER",
    "load_registry", "validate_registry", "family_contract_uris",
]
