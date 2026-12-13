"""Judge calibration: expert-scored samples before a model judge is trusted."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from . import registry

SAMPLES_SCHEMA = "ovo.eval-calibration-samples/1"
RESULT_SCHEMA = "ovo.eval-judge-calibration-result/1"
TEMPLATE_SCHEMA = "ovo.eval-calibration-template/1"
VERDICTS = ("PASS", "FAIL")


def _error(code: str, path: str, message: str) -> Dict[str, str]:
    return {"code": code, "path": path, "message": message}


def validate_samples(doc: Dict[str, Any]) -> List[Dict[str, str]]:
    errors: List[Dict[str, str]] = []
    if not isinstance(doc, dict) or doc.get("schema") != SAMPLES_SCHEMA:
        return [_error("SCHEMA", "schema", "must be %s" % SAMPLES_SCHEMA)]
    samples = doc.get("samples")
    if not isinstance(samples, list) or not samples:
        return [_error("SAMPLES", "samples", "must be a non-empty array")]
    ids = []
    for index, sample in enumerate(samples):
        path = "samples[%d]" % index
        if not isinstance(sample, dict):
            errors.append(_error("TYPE", path, "must be an object"))
            continue
        sample_id = sample.get("sample_id")
        if not isinstance(sample_id, str) or not sample_id.strip():
            errors.append(_error("SAMPLE_ID", path + ".sample_id", "must be non-empty"))
        else:
            ids.append(sample_id)
        for key in ("band", "expert_verdict", "judge_verdict"):
            if not isinstance(sample.get(key), str) or not sample[key].strip():
                errors.append(_error("TEXT", path + "." + key, "must be non-empty"))
        for key in ("expert_score", "judge_score"):
            value = sample.get(key)
            if not isinstance(value, (int, float)) or isinstance(value, bool) \
                    or not 0 <= value <= 100:
                errors.append(_error("SCORE", path + "." + key, "must be 0..100"))
        for key in ("expert_verdict", "judge_verdict"):
            if sample.get(key) not in VERDICTS:
                errors.append(_error("VERDICT", path + "." + key, "must be PASS or FAIL"))
    if len(ids) != len(set(ids)):
        errors.append(_error("DUPLICATE", "samples.sample_id", "sample ids must be unique"))
    return errors


def _kappa(pairs: List[tuple]) -> float:
    if not pairs:
        return 0.0
    total = len(pairs)
    agreement = sum(1 for left, right in pairs if left == right) / total
    left_pass = sum(1 for left, _right in pairs if left == "PASS") / total
    right_pass = sum(1 for _left, right in pairs if right == "PASS") / total
    expected = left_pass * right_pass + (1 - left_pass) * (1 - right_pass)
    if expected >= 1:
        return 1.0 if agreement >= 1 else 0.0
    return (agreement - expected) / (1 - expected)


def evaluate(samples_doc: Dict[str, Any], policy: Dict[str, Any],
             tolerance: float = 10.0) -> Dict[str, Any]:
    errors = validate_samples(samples_doc)
    if errors:
        raise ValueError("invalid calibration samples: %s: %s"
                         % (errors[0]["path"], errors[0]["message"]))
    if not isinstance(tolerance, (int, float)) or tolerance < 0:
        raise ValueError("tolerance must be a non-negative number")
    samples = samples_doc["samples"]
    minimum = int(policy.get("minimum_calibration_samples") or 20)
    required = list(policy.get("required_coverage") or [])
    max_mae = float(policy.get("max_mean_absolute_error") or 10)
    min_agreement = float(policy.get("minimum_agreement") or 0.8)
    min_kappa = float(policy.get("minimum_kappa") or 0.6)
    differences = [abs(float(row["expert_score"]) - float(row["judge_score"]))
                   for row in samples]
    mae = sum(differences) / len(differences)
    within = sum(1 for value in differences if value <= tolerance) / len(differences)
    kappa = _kappa([(row["expert_verdict"], row["judge_verdict"]) for row in samples])
    bands = {}
    for row in samples:
        band = str(row.get("band"))
        bands[band] = bands.get(band, 0) + 1
    missing_bands = [band for band in required if band not in bands]
    reasons = []
    if len(samples) < minimum:
        reasons.append("only %d samples; minimum is %d" % (len(samples), minimum))
    if missing_bands:
        reasons.append("missing bands: %s" % ", ".join(missing_bands))
    if mae > max_mae:
        reasons.append("mean absolute error %.2f exceeds %.2f" % (mae, max_mae))
    if within < min_agreement:
        reasons.append("agreement %.2f is below %.2f" % (within, min_agreement))
    if kappa < min_kappa:
        reasons.append("kappa %.2f is below %.2f" % (kappa, min_kappa))
    if len(samples) < minimum or missing_bands:
        status = "INSUFFICIENT"
    elif reasons:
        status = "FAIL"
    else:
        status = "PASS"
    return {
        "schema": RESULT_SCHEMA,
        "samples": len(samples),
        "tolerance": tolerance,
        "mean_absolute_error": round(mae, 4),
        "within_tolerance": round(within, 4),
        "cohen_kappa": round(kappa, 4),
        "bands": dict(sorted(bands.items())),
        "required_bands": required,
        "minimum_samples": minimum,
        "status": status,
        "calibrated": status == "PASS",
        "reasons": reasons,
        "boundary": "Calibration is only as good as the expert labels. A PASS does "
                    "not make the judge correct on unseen tasks.",
    }


def bootstrap(root: Path, samples: int = 20, seed: int = 7) -> Dict[str, Any]:
    if samples < 1:
        raise ValueError("samples must be positive")
    cases = []
    for case_dir in registry.list_cases(root):
        case = registry.load(case_dir / "case.json")
        variant = case.get("variant")
        band = ("high_quality" if variant == "happy_path"
                else "borderline" if variant == "open_domain" else "clear_error")
        cases.append((case, band))
    chosen = []
    used = set()
    for band in ("high_quality", "clear_error", "borderline"):
        pool = [item for item in cases if item[1] == band]
        for case, _band in pool[: max(1, samples // 3)]:
            chosen.append((case, band))
            used.add(case["case_id"])
    for case, band in cases:
        if len(chosen) >= samples:
            break
        if case["case_id"] not in used:
            chosen.append((case, band))
            used.add(case["case_id"])
    rows = []
    for index, (case, band) in enumerate(chosen[:samples], 1):
        rows.append({
            "sample_id": "CAL-%03d" % index,
            "case_id": case["case_id"],
            "band": band,
            "prompt_ref": str(case.get("user_prompt_ref") or ""),
            "reference_refs": list(case.get("hidden_refs") or []),
            "expert_score": None,
            "judge_score": None,
            "expert_verdict": None,
            "judge_verdict": None,
            "note": "专家填写：先独立评分，再让模型裁判评分；不要让模型分影响专家分",
        })
    return {
        "schema": TEMPLATE_SCHEMA,
        "template_id": "CAL-TEMPLATE-%d" % len(rows),
        "samples": rows,
        "boundary": "这是待专家评分的模板，不是已校准结果；空缺分数必须保持空值。",
    }


def load(path: Path) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(doc: Dict[str, Any], path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


__all__ = ["SAMPLES_SCHEMA", "RESULT_SCHEMA", "TEMPLATE_SCHEMA", "validate_samples",
           "evaluate", "bootstrap", "load", "write"]


def cmd_bootstrap(args) -> int:
    """CLI handler kept here so ``cli.py`` stays within its size ratchet."""
    result = bootstrap(Path(args.root) if args.root else Path.cwd(),
                       samples=args.samples, seed=args.seed)
    if args.out:
        write(result, Path(args.out))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("这是待专家评分模板，不是已校准结果。")
    return 0
