"""Validate content artifacts and summarize check verdicts.

An artifact records what was produced and what checks ran. It never certifies
itself: ``draft_ready`` is a review state, and ``delivery_state`` belongs to the
calling product.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List

from ovo_acceptance.verdicts import CHECK_LEVEL

from . import schema
from .contracts import CONTENT_ARTIFACT_SCHEMA

#: 单项检查的结论，不是家族汇总判决。名字按层分开：以前叫 VERDICTS，报错文案
#: 还写「is not a family verdict」，于是它和七判决表互相冒充。
CHECK_VERDICTS = CHECK_LEVEL

#: 旧名保留，避免外部按属名导入时直接断掉。
VERDICTS = CHECK_VERDICTS


class ArtifactError(ValueError):
    pass


def validate_artifact(doc: Any) -> List[str]:
    if not isinstance(doc, dict):
        return ["artifact must be an object"]
    errors = ["%s: %s" % (item.get("path"), item.get("message"))
              for item in schema.validate(doc, CONTENT_ARTIFACT_SCHEMA)]
    if errors:
        return errors
    seen = set()
    for index, check in enumerate(doc.get("checks") or []):
        check_id = check.get("id")
        if check_id in seen:
            errors.append("checks[%d].id %r is duplicated" % (index, check_id))
        seen.add(check_id)
        if check.get("verdict") not in CHECK_VERDICTS:
            errors.append("checks[%d].verdict %r is not a check-level verdict "
                          "(one of %s)" % (index, check.get("verdict"),
                                           ", ".join(CHECK_VERDICTS)))
    if doc.get("status") == "draft_ready" and doc.get("delivery_state") == "published":
        errors.append("draft_ready must not claim delivery_state=published")
    approval = doc.get("approval")
    if approval:
        content_hash = "sha256:" + hashlib.sha256(
            str(doc.get("content") or "").encode("utf-8")).hexdigest()
        if approval.get("content_sha256") != content_hash:
            errors.append("approval.content_sha256 does not match the artifact content")
        verdict = approval.get("review_verdict")
        if verdict == "FAIL":
            errors.append("a failed review cannot be recorded as approval")
        elif verdict not in ("PASS", "PASS_WITH_GAP") \
                and not str(approval.get("exception_reason") or "").strip():
            errors.append("a non-passing review needs an explicit exception reason")
    return errors


def require_artifact(doc: Any) -> Dict[str, Any]:
    errors = validate_artifact(doc)
    if errors:
        raise ArtifactError("invalid content artifact: %s" % errors)
    return doc


def artifact_digest(doc: Dict[str, Any]) -> str:
    canonical = json.dumps(doc, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def summary(doc: Dict[str, Any]) -> Dict[str, Any]:
    counts = {verdict: 0 for verdict in CHECK_VERDICTS}
    for check in doc.get("checks") or []:
        counts[check["verdict"]] = counts.get(check["verdict"], 0) + 1
    worst = "PASS"
    for verdict in ("FAIL", "INDETERMINATE", "UNCHECKED", "EXPIRED"):
        if counts.get(verdict):
            worst = verdict
            break
    return {"artifact_id": doc["artifact_id"], "status": doc["status"],
            "delivery_state": doc["delivery_state"], "checks": counts,
            "worst_verdict": worst, "digest": artifact_digest(doc)}
