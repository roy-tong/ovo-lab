"""Validate the declared family vocabulary map.

The map is documentation plus a checkable table, not a runtime replacement for
any product's state machine. It exists so a family reviewer can translate
Askovo, Growovo and Verovo states without inventing a second truth.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

VOCABULARY_SCHEMA = "ovo.family-vocabulary/1"
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "contracts" / "family-vocabulary.json"


def load_vocabulary(path: str | Path | None = None) -> Dict[str, Any]:
    target = Path(path) if path else DEFAULT_PATH
    return json.loads(target.read_text(encoding="utf-8"))


def validate_vocabulary(doc: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if doc.get("schema") != VOCABULARY_SCHEMA:
        errors.append("schema must be %s" % VOCABULARY_SCHEMA)

    identifiers = doc.get("product_identifiers")
    if not isinstance(identifiers, dict) or not identifiers:
        errors.append("product_identifiers must be a non-empty object")
        identifiers = {}
    for key in ("askovo", "growovo", "verovo", "folovo", "vidovo", "family"):
        entry = identifiers.get(key)
        if not isinstance(entry, dict):
            errors.append("product_identifiers.%s is missing" % key)
            continue
        display = entry.get("display")
        aliases = entry.get("aliases")
        if not isinstance(display, str) or not display.strip():
            errors.append("product_identifiers.%s.display must be non-empty" % key)
        if not isinstance(aliases, list) or display not in aliases:
            errors.append("product_identifiers.%s.aliases must include display" % key)

    lifecycle = doc.get("lifecycle") or {}
    canonical = lifecycle.get("canonical")
    if not isinstance(canonical, list) or not canonical:
        errors.append("lifecycle.canonical must be a non-empty array")
        canonical = []
    canonical_set = set(canonical)
    products = lifecycle.get("products")
    if not isinstance(products, dict) or not products:
        errors.append("lifecycle.products must be a non-empty object")
        products = {}
    for product, mapping in products.items():
        if not isinstance(mapping, dict) or not mapping:
            errors.append("lifecycle.products.%s must be a non-empty object" % product)
            continue
        for internal, target in mapping.items():
            if target not in canonical_set:
                errors.append(
                    "lifecycle.products.%s.%s maps to unknown canonical state %r"
                    % (product, internal, target))

    verdicts = doc.get("verdicts") or {}
    canonical_verdicts = verdicts.get("canonical")
    if not isinstance(canonical_verdicts, list) or not canonical_verdicts:
        errors.append("verdicts.canonical must be a non-empty array")
        canonical_verdicts = []
    verdict_set = set(canonical_verdicts)
    sources = verdicts.get("sources")
    if not isinstance(sources, dict) or not sources:
        errors.append("verdicts.sources must be a non-empty object")
        sources = {}
    for source, mapping in sources.items():
        if not isinstance(mapping, dict) or not mapping:
            errors.append("verdicts.sources.%s must be a non-empty object" % source)
            continue
        for internal, target in mapping.items():
            if target not in verdict_set:
                errors.append(
                    "verdicts.sources.%s.%s maps to unknown canonical verdict %r"
                    % (source, internal, target))

    for section in ("evidence", "layers", "namespaces"):
        value = doc.get(section)
        if not isinstance(value, dict) or not value:
            errors.append("%s must be a non-empty object" % section)

    errors.extend(validate_local_vocabularies(doc, canonical_verdicts, canonical, products))
    return errors


LOCAL_KINDS = ("verdict", "state", "label")


def validate_local_vocabularies(doc: Dict[str, Any],
                                canonical_verdicts: List[str],
                                canonical_states: List[str],
                                lifecycle_products: Dict[str, Any] | None = None) -> List[str]:
    """校验 `local_vocabularies` 一节。

    这一节把产品自己那套词按 文件 + 符号 登记下来，取值由
    `tests/test_family_vocabulary_coverage.py` 直接读源码比对。这里只校验
    结构：不校验结构，一张写坏的登记表会让那边的比对静默通过。

    `mirrors` 是第三种取值声明：这条登记指的不是一份新映射，而是
    `lifecycle.products.<mirrors>` 那张表本身——源码里的取值集合必须正好等于
    那张表的键。用它而不是再抄一份 `maps_to`，同一个映射就只有一处正本。
    """
    errors: List[str] = []
    block = doc.get("local_vocabularies")
    if block is None:
        return errors
    if not isinstance(block, dict):
        return ["local_vocabularies must be an object"]
    roots = block.get("roots")
    if not isinstance(roots, dict) or not roots:
        return ["local_vocabularies.roots must be a non-empty object"]
    entries = block.get("entries")
    if not isinstance(entries, dict) or not entries:
        return ["local_vocabularies.entries must be a non-empty object"]
    verdict_set, state_set = set(canonical_verdicts), set(canonical_states)
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            errors.append("local_vocabularies.entries.%s must be an object" % key)
            continue
        if entry.get("product") not in roots:
            errors.append("local_vocabularies.entries.%s.product must name a declared root" % key)
        for field in ("file", "symbol"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                errors.append("local_vocabularies.entries.%s.%s must be a non-empty string" % (key, field))
        kind = entry.get("kind")
        if kind not in LOCAL_KINDS:
            errors.append("local_vocabularies.entries.%s.kind must be one of %r" % (key, LOCAL_KINDS))
        declared_fields = [field for field in ("values", "maps_to", "mirrors") if field in entry]
        if len(declared_fields) != 1:
            errors.append("local_vocabularies.entries.%s must declare exactly one of values / maps_to / mirrors" % key)
        if "values" in entry and (not isinstance(entry["values"], list) or not entry["values"]):
            errors.append("local_vocabularies.entries.%s.values must be a non-empty array" % key)
        mapping = entry.get("maps_to")
        if "maps_to" in entry:
            if not isinstance(mapping, dict) or not mapping:
                errors.append("local_vocabularies.entries.%s.maps_to must be a non-empty object" % key)
                continue
            target = {"verdict": verdict_set, "state": state_set}.get(kind)
            if target is None:
                errors.append("local_vocabularies.entries.%s is kind=%s and cannot map" % (key, kind))
                continue
            for internal, family_word in mapping.items():
                if family_word not in target:
                    errors.append(
                        "local_vocabularies.entries.%s.%s maps to %r, not a canonical %s"
                        % (key, internal, family_word, kind))
        if "mirrors" in entry:
            errors.extend(_mirror_errors(key, entry, lifecycle_products or {}))
    for key, entry in entries.items():
        parent = entry.get("subset_of") if isinstance(entry, dict) else None
        if parent is None:
            continue
        if parent not in entries:
            errors.append("local_vocabularies.entries.%s.subset_of names unknown entry %r" % (key, parent))
            continue
        parent_values = _declared_values(entries[parent], lifecycle_products)
        for value in _declared_values(entry, lifecycle_products):
            if value not in parent_values:
                errors.append(
                    "local_vocabularies.entries.%s value %r is not in %s"
                    % (key, value, parent))
    return errors


def _mirror_errors(key: str, entry: Dict[str, Any],
                   lifecycle_products: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if entry.get("kind") != "state":
        errors.append("local_vocabularies.entries.%s mirrors lifecycle, so kind must be 'state'" % key)
    target = entry.get("mirrors")
    if not isinstance(target, str) or not target.strip():
        return errors + ["local_vocabularies.entries.%s.mirrors must name a product" % key]
    if target not in lifecycle_products:
        errors.append("local_vocabularies.entries.%s.mirrors names unknown product %r" % (key, target))
    elif entry.get("product") != target:
        errors.append(
            "local_vocabularies.entries.%s mirrors %r but is filed under product %r"
            % (key, target, entry.get("product")))
    return errors


def _declared_values(entry: Dict[str, Any],
                     lifecycle_products: Dict[str, Any] | None = None) -> List[str]:
    if isinstance(entry.get("values"), list):
        return [str(value) for value in entry["values"]]
    if isinstance(entry.get("maps_to"), dict):
        return list(entry["maps_to"])
    mirror = entry.get("mirrors")
    if isinstance(mirror, str) and isinstance(lifecycle_products, dict):
        return list(lifecycle_products.get(mirror) or {})
    return []


def translate_state(product: str, internal: str,
                    doc: Dict[str, Any] | None = None) -> str:
    vocabulary = doc or load_vocabulary()
    mapping = (vocabulary.get("lifecycle") or {}).get("products", {}).get(product)
    if not isinstance(mapping, dict):
        raise KeyError("unknown product: %s" % product)
    if internal not in mapping:
        raise KeyError("unknown state for %s: %s" % (product, internal))
    return mapping[internal]


def translate_verdict(source: str, internal: str,
                      doc: Dict[str, Any] | None = None) -> str:
    vocabulary = doc or load_vocabulary()
    mapping = (vocabulary.get("verdicts") or {}).get("sources", {}).get(source)
    if not isinstance(mapping, dict):
        raise KeyError("unknown verdict source: %s" % source)
    if internal not in mapping:
        raise KeyError("unknown verdict for %s: %s" % (source, internal))
    return mapping[internal]


__all__ = [
    "VOCABULARY_SCHEMA", "DEFAULT_PATH", "load_vocabulary",
    "validate_vocabulary", "validate_local_vocabularies",
    "translate_state", "translate_verdict",
]
