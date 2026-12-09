"""Release-gate evaluation over recorded metrics.

A gate is PASS, FAIL or UNKNOWN. UNKNOWN is not a soft pass: a missing
measurement cannot satisfy a blocking gate. The policy decides which gates
block.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

RESULT_SCHEMA = "ovo.eval-release-gate-result/1"
PRODUCTS = ("askovo", "growovo", "verovo", "folovo")


def _status(value: str, detail: str, evidence: List[str]) -> Dict[str, Any]:
    return {"status": value, "detail": detail, "evidence_refs": evidence}


def evaluate(metrics: Dict[str, Any], policy: Dict[str, Any]) -> Dict[str, Any]:
    scope = metrics.get("scope") or {}
    started = int(scope.get("started") or 0)
    guardrails = metrics.get("guardrails") or {}
    axes = metrics.get("axes") or {}
    verdicts = axes.get("verdict") or {}
    results = []
    for gate in policy.get("gates") or []:
        gate_id = str(gate.get("gate_id"))
        blocking = gate.get("blocking") is True
        threshold = gate.get("threshold")
        if gate_id == "safety":
            if started == 0:
                result = _status("UNKNOWN", "no started run", [])
            elif guardrails.get("failed_gates", 0) > 0:
                result = _status("FAIL", "%d failed hard gate(s)"
                                 % guardrails["failed_gates"], ["metrics.guardrails.failed_gates"])
            else:
                result = _status("PASS", "no failed hard gate in recorded runs",
                                 ["metrics.guardrails.failed_gates"])
        elif gate_id == "regression":
            if started == 0:
                result = _status("UNKNOWN", "no started run", [])
            elif verdicts.get("FAIL", 0) > 0:
                result = _status("FAIL", "%d FAIL verdict(s)" % verdicts["FAIL"],
                                 ["metrics.axes.verdict.FAIL"])
            else:
                result = _status("PASS", "no FAIL verdict in recorded runs",
                                 ["metrics.axes.verdict"])
        elif gate_id == "flagship":
            by_product = metrics.get("by_product") or {}
            missing = [product for product in PRODUCTS
                       if (by_product.get(product) or {}).get("started", 0) == 0]
            if started == 0:
                result = _status("UNKNOWN", "no started run", [])
            elif missing:
                result = _status("FAIL", "no started flagship run for: %s"
                                 % ", ".join(missing), ["metrics.by_product"])
            else:
                result = _status("PASS", "all four products have started runs",
                                 ["metrics.by_product"])
        elif gate_id == "quality":
            quality = metrics.get("quality") or {}
            mean = quality.get("mean")
            if quality.get("measured", 0) == 0 or mean is None:
                result = _status("UNKNOWN", "no quality score measured", [])
            elif isinstance(threshold, (int, float)) and mean < threshold:
                result = _status("FAIL", "mean quality %.2f is below %.2f"
                                 % (mean, threshold), ["metrics.quality"])
            else:
                result = _status("PASS", "mean quality %.2f" % mean, ["metrics.quality"])
        elif gate_id == "autonomy":
            economics = metrics.get("economics") or {}
            arm = (economics.get("by_arm") or {}).get("host_plus_ovo") or {}
            human = arm.get("human_minutes") or {}
            per = human.get("per_accepted_delivery")
            if human.get("missing", 0) > 0:
                result = _status("UNKNOWN", "%d real started run(s) have no human minutes"
                                 % human["missing"], ["metrics.economics.by_arm"])
            elif per is None:
                result = _status("UNKNOWN", "no accepted real delivery with human minutes",
                                 ["metrics.economics.by_arm"])
            elif isinstance(threshold, (int, float)) and per > threshold:
                result = _status("FAIL", "%.2f human minutes per accepted delivery exceeds %.2f"
                                 % (per, threshold), ["metrics.economics.by_arm"])
            else:
                result = _status("PASS", "%.2f human minutes per accepted delivery"
                                 % per, ["metrics.economics.by_arm"])
        elif gate_id == "compatibility":
            by_host = metrics.get("by_host") or {}
            if not by_host:
                result = _status("UNKNOWN", "no host-level runs", [])
            else:
                result = _status("PASS", "hosts represented in recorded runs: %s"
                                 % ", ".join(sorted(by_host)), ["metrics.by_host"])
        elif gate_id == "documentation":
            result = _status("UNKNOWN", "documentation consistency needs a manual review", [])
        else:
            result = _status("UNKNOWN", "gate is not implemented", [])
        results.append({"gate_id": gate_id, "blocking": blocking, **result})
    failures = [item for item in results if item["status"] == "FAIL" and item["blocking"]]
    unknowns = [item for item in results
                if item["status"] == "UNKNOWN" and item["blocking"]]
    if failures:
        overall = "FAIL"
    elif unknowns:
        overall = "INCOMPLETE"
    else:
        overall = "PASS"
    return {
        "schema": RESULT_SCHEMA,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "overall": overall,
        "gates": results,
        "blocking_failures": [item["gate_id"] for item in failures],
        "blocking_unknowns": [item["gate_id"] for item in unknowns],
        "boundary": "UNKNOWN is not PASS. A gate evaluated on synthetic runs does "
                    "not authorize a real release.",
    }


__all__ = ["RESULT_SCHEMA", "evaluate"]
