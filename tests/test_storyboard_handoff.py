"""The Folovo → Vidovo storyboard handoff keeps facts, media and camera intent addressable."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "contracts" / "storyboard-handoff.schema.json"
EXAMPLE = ROOT / "examples" / "storyboard-handoff.json"


def _validate(instance, schema, path="$"):
    errors = []
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} not in {schema['enum']!r}")
    kind = schema.get("type")
    checks = {
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
    }
    if kind and not checks[kind](instance):
        errors.append(f"{path}: expected {kind}")
        return errors
    if kind == "string":
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append(f"{path}: does not match {schema['pattern']}")
    if kind == "number" or kind == "integer":
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append(f"{path}: below {schema['minimum']}")
        if "exclusiveMinimum" in schema and instance <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: not above {schema['exclusiveMinimum']}")
    if kind == "array":
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(instance):
                errors.extend(_validate(item, item_schema, f"{path}[{index}]"))
    if kind == "object":
        for key in schema.get("required") or []:
            if key not in instance:
                errors.append(f"{path}: missing {key}")
        properties = schema.get("properties") or {}
        for key, value in instance.items():
            if key in properties:
                errors.extend(_validate(value, properties[key], f"{path}.{key}"))
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected {key}")
    return errors


class StoryboardHandoffTest(unittest.TestCase):
    def test_registry_declares_the_contract(self):
        registry = json.loads((ROOT / "contracts" / "family-schemas.json").read_text(encoding="utf-8"))
        entry = registry["schemas"].get("ovo.storyboard-handoff/1")
        self.assertEqual({"owner": "family", "status": "schema",
                          "contract": "storyboard-handoff.schema.json"}, entry)

    def test_example_matches_the_schema(self):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.assertEqual("ovo.storyboard-handoff/1", schema["$id"])
        example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.assertEqual([], _validate(example, schema))

    def test_missing_source_citation_is_refused(self):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        example["shots"][0]["sources"] = []
        self.assertTrue(any("fewer than 1 items" in error for error in _validate(example, schema)))

    def test_unapproved_handoff_is_refused(self):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        del example["approval"]["actor"]
        self.assertTrue(any("missing actor" in error for error in _validate(example, schema)))


if __name__ == "__main__":
    unittest.main()
