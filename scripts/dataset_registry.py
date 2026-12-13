"""Registry updates that are safe to re-run.

The real-request builder owns the ``CASE-201`` cases it generates. It must not
replace the curated capability suite with whatever exists on the machine that
day; this helper only removes and re-adds builder-owned case ids.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, List


def update_capability_suite(path: Path, real_case_ids: Iterable[str]) -> List[str]:
    suites = json.loads(path.read_text(encoding="utf-8"))
    owned = sorted({str(case_id) for case_id in real_case_ids})
    for row in suites.get("suites") or []:
        if row.get("suite_id") != "capability":
            continue
        preserved = [case_id for case_id in row.get("case_ids") or []
                     if "CASE-201" not in case_id]
        row["case_ids"] = sorted(set(preserved) | set(owned))
        row["status"] = "ready"
        row["planned_case_count"] = len(row["case_ids"])
        row["purpose"] = (
            "真实用户需求、真实输入/问题与期望结果的能力评测，"
            "覆盖 %d 项能力；私有任务使用忠实摘要，公开问答使用原文。"
            % len(row["case_ids"]))
    suites["boundary"] = ("ready 表示资产已建并通过注册表校验，不表示已运行或通过。"
                          "真实业务结果仍需要独立宿主会话、用户接受与外部回执。")
    path.write_text(json.dumps(suites, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return owned


__all__ = ["update_capability_suite"]
