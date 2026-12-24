"""Family-level contract helper for `ovo.execution-usage/1` records.

Declares the canonical schema URI and lightweight structural validator so
Askovo, Growovo, Folovo, Vidovo, Resovo, Adovo, and Verovo share one contract definition
without cross-product imports.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

EXECUTION_USAGE_SCHEMA = "ovo.execution-usage/1"
KNOWN_PRODUCTS = frozenset({"askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo", "family"})


def validate_execution_usage(doc: Dict[str, Any]) -> List[str]:
    """Validate an `ovo.execution-usage/1` record without financializing estimates."""
    errors: List[str] = []
    if not isinstance(doc, dict):
        return ["record must be a JSON object"]
    if doc.get("schema") != EXECUTION_USAGE_SCHEMA:
        errors.append(f"schema must be {EXECUTION_USAGE_SCHEMA}")
    product = doc.get("product")
    if not isinstance(product, str) or not product.strip():
        errors.append("product must be a non-empty string")
    task_id = doc.get("task_id")
    if not isinstance(task_id, str) or not task_id.strip():
        errors.append("task_id must be a non-empty string")
    if doc.get("financialized") is True:
        errors.append("execution-usage records must not claim financialized=true without a verified vendor invoice")
    for numeric_field in ("input_tokens", "output_tokens", "retries", "duration_seconds", "human_minutes"):
        if numeric_field in doc and doc[numeric_field] is not None:
            val = doc[numeric_field]
            # NaN < 0 is False and Infinity is "non-negative"; neither is a
            # quantity that can be totaled, so both are rejected.
            if (isinstance(val, bool) or not isinstance(val, (int, float))
                    or not math.isfinite(val) or val < 0):
                errors.append(f"{numeric_field} must be a finite non-negative number")
    resources = doc.get("resources")
    if resources is not None:
        if not isinstance(resources, dict):
            errors.append("resources must be an object")
        else:
            for name, val in resources.items():
                if val is None:
                    continue
                if (isinstance(val, bool) or not isinstance(val, (int, float))
                        or not math.isfinite(val) or val < 0):
                    errors.append(f"resources.{name} must be a finite non-negative number")
    return errors


__all__ = ["EXECUTION_USAGE_SCHEMA", "KNOWN_PRODUCTS", "validate_execution_usage"]
