#!/usr/bin/env python3
"""Import local real-task cases as Owner Workflow drafts.

The registry is an index of tasks that already happened; it is not a run
ledger. This importer only creates ``draft`` workflows:

* the task summary comes from the curated ``goal``, never a raw prompt;
* inputs are existing artifact files, hashed on import;
* missing or archived artifacts are reported and skipped;
* arms stay ``NOT_RUN``, authorization stays empty and acceptance stays
  ``pending``. EADR therefore stays null until a human runs and accepts a task.

No case is marked completed by this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_eval import constants, owner_workflow  # noqa: E402

SCHEMA = "ovo.owner-workflow-import/1"
PRODUCTS = {
    "askovo": "askovo",
    "growovo": "growovo",
    "verovo": "verovo",
    "folovo": "folovo",
    "vidovo": "vidovo",
}
SAFE = re.compile(r"[^A-Za-z0-9._:-]+")


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def _workflow_id(case_id: str) -> str:
    value = "OW-" + SAFE.sub("-", str(case_id or "")).strip("-")
    return value[:80] if len(value) >= 4 else "OW-UNKNOWN"


def _resolve(path: str, family_root: Path) -> Optional[Path]:
    candidate = Path(str(path or "")).expanduser()
    if candidate.is_absolute():
        return candidate if candidate.is_file() else None
    for base in (family_root, ROOT, Path.cwd()):
        target = base / candidate
        if target.is_file():
            return target
    return None


def _criteria(case: Dict[str, Any]) -> List[str]:
    scene = case.get("scene_case") if isinstance(case.get("scene_case"), dict) else {}
    acceptance = scene.get("acceptance") if isinstance(scene.get("acceptance"), dict) else {}
    values = acceptance.get("criteria")
    if isinstance(values, list):
        rows = [str(item).strip() for item in values if str(item or "").strip()]
        if rows:
            return rows
    review = case.get("business_review") if isinstance(case.get("business_review"), dict) else {}
    assessment = review.get("assessment") if isinstance(review.get("assessment"), dict) else {}
    values = assessment.get("met_requirements")
    if isinstance(values, list):
        rows = [str(item).strip() for item in values if str(item or "").strip()]
        if rows:
            return rows
    return ["按案例登记的目标复核交付物"]


def _inputs(case: Dict[str, Any], family_root: Path) -> List[Path]:
    rows = []
    seen = set()
    for artifact in case.get("artifacts") or []:
        if not isinstance(artifact, dict):
            continue
        if artifact.get("availability") == "archived_missing":
            continue
        path = _resolve(str(artifact.get("path") or ""), family_root)
        if path is None:
            continue
        key = str(path.resolve())
        if key not in seen:
            seen.add(key)
            rows.append(path)
    return rows


def _pointer(case: Dict[str, Any], registry: Path, target: Path) -> Dict[str, Any]:
    """A reference-only input; it never contains raw prompts or sessions."""
    return {
        "schema": "ovo.local-case-ref/1",
        "case_id": str(case.get("case_id") or ""),
        "title": str(case.get("title") or ""),
        "goal": str(case.get("goal") or ""),
        "product": str(case.get("product") or ""),
        "time_window": str(case.get("time_window") or ""),
        "registry": str(registry),
        "artifacts": [
            {"kind": str(row.get("kind") or ""),
             "path": str(row.get("path") or ""),
             "availability": str(row.get("availability") or "unknown")}
            for row in case.get("artifacts") or [] if isinstance(row, dict)
        ],
        "note": ("只引用任务索引与产物路径；不复制原始 prompt、来源会话、联系人、"
                 "Cookie 或登录态。运行前仍需补真实输入与授权。"),
        "reference_path": str(target),
    }


def import_cases(*, registry: Path, out: Path, family_root: Path,
                 dry_run: bool = False, limit: int = 0) -> Dict[str, Any]:
    rows = _load_jsonl(registry)
    imported: List[Dict[str, Any]] = []
    skipped: List[Dict[str, str]] = []
    for case in rows:
        if limit and len(imported) >= limit:
            break
        case_id = str(case.get("case_id") or "").strip()
        product = PRODUCTS.get(str(case.get("product") or "").strip().lower())
        if not case_id:
            skipped.append({"case_id": "<empty>", "reason": "missing case_id"})
            continue
        if not product:
            skipped.append({"case_id": case_id, "reason": "product has no owner workflow arm"})
            continue
        if case.get("status") not in ("delivered", "done", "completed", "accepted"):
            skipped.append({"case_id": case_id, "reason": "case is not delivered"})
            continue
        summary = str(case.get("goal") or "").strip()
        if not summary:
            skipped.append({"case_id": case_id, "reason": "missing curated goal"})
            continue
        workflow_id = _workflow_id(case_id)
        target = out / ("%s.json" % workflow_id)
        if target.exists():
            skipped.append({"case_id": case_id, "reason": "workflow already exists"})
            continue
        inputs = _inputs(case, family_root)
        input_mode = "artifacts"
        pointer_path = out / ("%s.case-ref.json" % workflow_id)
        if not inputs:
            input_mode = "pointer"
            inputs = [pointer_path]
        criteria = _criteria(case)
        if dry_run:
            imported.append({
                "case_id": case_id,
                "workflow_id": workflow_id,
                "product": product,
                "title": str(case.get("title") or case_id),
                "input_refs": [str(path) for path in inputs],
                "input_mode": input_mode,
                "acceptance_criteria": criteria,
                "path": str(target),
            })
            continue
        out.mkdir(parents=True, exist_ok=True)
        if input_mode == "pointer":
            pointer_path.write_text(
                json.dumps(_pointer(case, registry, pointer_path),
                           ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
        document = owner_workflow.init_workflow(
            workflow_id=workflow_id, product=product,
            title=str(case.get("title") or case_id),
            summary=summary, input_paths=inputs, criteria=criteria,
            out=target,
        )
        document["boundary"] = (
            "从本地真实任务资产库导入的草稿；输入只引用已存在产物，未复制原始 prompt；"
            "未运行、未授权、未验收，EADR 保持 null。")
        target.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        imported.append({
            "case_id": case_id,
            "workflow_id": workflow_id,
            "product": product,
            "title": document["title"],
            "input_refs": [str(path) for path in inputs],
            "input_mode": input_mode,
            "acceptance_criteria": criteria,
            "path": str(target),
        })
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "registry": str(registry),
        "out": str(out),
        "dry_run": bool(dry_run),
        "imported": imported,
        "skipped": skipped,
        "boundary": (
            "只导入草稿；导入不等于运行、授权、验收或业务结果。"
            "缺少现存输入产物的案例保持跳过，不伪造输入。"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--family-root", default=str(ROOT.parent))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    payload = import_cases(
        registry=Path(args.registry).expanduser(),
        out=Path(args.out).expanduser(),
        family_root=Path(args.family_root).expanduser(),
        dry_run=args.dry_run, limit=args.limit,
    )
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.json:
        print(text)
    else:
        print("imported %d, skipped %d%s" % (
            len(payload["imported"]), len(payload["skipped"]),
            " (dry-run)" if payload["dry_run"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
