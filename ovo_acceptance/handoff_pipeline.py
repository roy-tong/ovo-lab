"""Cross-product artifact handoff pipeline & integrity receipts (OVO-05).

Standardizes the two strategic cross-product chains via ``ovo.handoff-receipt/1``:

1. Research -> Content -> Growth -> Research:
   ``askovo_to_folovo`` -> ``folovo_to_growovo`` -> ``growovo_to_askovo``
2. Spatial Media <-> Content:
   ``folovo_to_vidovo`` <-> ``vidovo_to_folovo``

Products never import each other; every hop validates required fields, attaches
canonical SHA-256 provenance, and can be audited end-to-end with
``verify_chain(receipts)`` using ``ovo_acceptance.verdicts.aggregate()``.

Pure Python standard library only.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from . import media_binding, verdicts
from .storyboard import STORYBOARD_HANDOFF_SCHEMA

SCHEMA = "ovo.handoff-receipt/1"
SEVEN_NODES: Tuple[str, ...] = (
    "scene", "user", "pain", "need", "feature", "product", "business",
)
_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_PRIVATE_PLATFORMS = {"internal", "private", "local", "draft", "sandbox"}
_VALID_FORMATS = {"16:9", "9:16", "1:1"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _sha256_obj(value: Any) -> str:
    return "sha256:" + hashlib.sha256(_canonical_json(value)).hexdigest()


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and bool(_SHA256_RE.match(value))


def _require_mapping(obj: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(obj, Mapping):
        raise ValueError("%s must be a mapping" % label)
    return obj


def _receipt_core_hash(receipt: Mapping[str, Any]) -> str:
    core = {
        "schema": receipt.get("schema"),
        "handoff_id": receipt.get("handoff_id"),
        "source_product": receipt.get("source_product"),
        "target_product": receipt.get("target_product"),
        "source_schema": receipt.get("source_schema"),
        "created_at": receipt.get("created_at"),
        "source_sha256": receipt.get("source_sha256"),
        "packet_sha256": receipt.get("packet_sha256"),
        "parent_handoff_id": receipt.get("parent_handoff_id", ""),
        "parent_sha256": receipt.get("parent_sha256", ""),
    }
    return _sha256_obj(core)


def _build_receipt(
    *,
    source_product: str,
    target_product: str,
    source_schema: str,
    source_obj: Mapping[str, Any],
    packet: Dict[str, Any],
    checks: List[Dict[str, Any]],
    boundary: str,
    parent_receipt: Optional[Mapping[str, Any]] = None,
    handoff_id: str = "",
    now: Optional[str] = None,
) -> Dict[str, Any]:
    source_sha = _sha256_obj(source_obj)
    packet_sha = _sha256_obj(packet)
    ts = str(now or _now_iso())
    hid = str(handoff_id or "").strip() or (
        "ho-%s-%s-%s" % (source_product, target_product, packet_sha[7:19])
    )
    parent_id = ""
    parent_sha = ""
    if isinstance(parent_receipt, Mapping):
        parent_id = str(parent_receipt.get("handoff_id") or "")
        parent_sha = str(
            parent_receipt.get("receipt_sha256")
            or parent_receipt.get("packet_sha256")
            or ""
        )

    errors = sum(1 for c in checks if c.get("verdict") == "FAIL")
    unchecked = sum(1 for c in checks if c.get("verdict") in ("UNCHECKED", "INDETERMINATE"))
    warnings = sum(1 for c in checks if c.get("verdict") == "PASS_WITH_GAP")
    raw_verdict = verdicts.aggregate(errors=errors, unchecked=unchecked, warnings=warnings)

    receipt: Dict[str, Any] = {
        "schema": SCHEMA,
        "handoff_id": hid,
        "source_product": source_product,
        "target_product": target_product,
        "source_schema": source_schema,
        "created_at": ts,
        "source_sha256": source_sha,
        "packet_sha256": packet_sha,
        "parent_handoff_id": parent_id,
        "parent_sha256": parent_sha,
        "checks": checks,
        "verdict": verdicts.to_canonical(raw_verdict),
        "packet": packet,
        "boundary": boundary,
    }
    receipt["receipt_sha256"] = _receipt_core_hash(receipt)
    return receipt


def askovo_to_folovo(
    reasoning_or_context: Mapping[str, Any],
    *,
    parent_receipt: Optional[Mapping[str, Any]] = None,
    handoff_id: str = "",
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate Askovo ``askovo.research-context/1`` or 7-node reasoning for Folovo."""
    doc = _require_mapping(reasoning_or_context, "reasoning_or_context")
    source_schema = str(doc.get("schema") or "askovo_product_reasoning").strip()
    if source_schema not in ("askovo.research-context/1", "askovo_product_reasoning"):
        raise ValueError("expected askovo.research-context/1 or 7-node product-reasoning, got %r" % source_schema)

    primary_chain: Mapping[str, Any] = {}
    if isinstance(doc.get("chains"), list) and doc["chains"] and isinstance(doc["chains"][0], Mapping):
        primary_chain = doc["chains"][0]

    raw_nodes = (
        doc.get("nodes")
        or doc.get("seven_nodes")
        or doc.get("product_reasoning")
        or primary_chain.get("nodes")
    )
    if not isinstance(raw_nodes, Mapping):
        raw_nodes = {node: doc[node] for node in SEVEN_NODES if node in doc}
    missing_nodes = [n for n in SEVEN_NODES if n not in raw_nodes or not raw_nodes.get(n)]
    if missing_nodes:
        raise ValueError("Askovo reasoning missing required seven-node entries: %s" % ", ".join(missing_nodes))

    decision_question = str(
        doc.get("decision_question")
        or doc.get("question")
        or doc.get("topic")
        or primary_chain.get("title")
        or ""
    ).strip()
    if not decision_question:
        raise ValueError("Askovo handoff requires a non-empty decision_question or topic")

    raw_evidence = list(doc.get("evidence_refs") or [])
    if not raw_evidence:
        for node in SEVEN_NODES:
            node_val = raw_nodes.get(node)
            if isinstance(node_val, Mapping):
                raw_evidence.extend(node_val.get("evidence_ids") or [])
    evidence_refs = list(dict.fromkeys(str(ref).strip() for ref in raw_evidence if str(ref or "").strip()))
    checks = [
        {"id": "seven_nodes_complete", "verdict": "PASS", "detail": "all 7 nodes present"},
        {
            "id": "evidence_refs_present",
            "verdict": "PASS" if evidence_refs else "PASS_WITH_GAP",
            "detail": "%d evidence refs attached" % len(evidence_refs),
        },
    ]
    study_id = str(
        doc.get("study_id") or doc.get("context_id") or primary_chain.get("context_key") or "study-unknown"
    ).strip()
    packet = {
        "target_product": "folovo",
        "origin_product": "askovo",
        "study_id": study_id,
        "topic": decision_question,
        "seven_nodes": {node: raw_nodes[node] for node in SEVEN_NODES},
        "evidence_refs": evidence_refs,
        "boundary": str(doc.get("boundary") or "Research evidence only; editorial approval remains separate."),
    }
    return _build_receipt(
        source_product="askovo",
        target_product="folovo",
        source_schema=source_schema,
        source_obj=doc,
        packet=packet,
        checks=checks,
        boundary="Handoff transfers validated research reasoning to Folovo; not publication approval.",
        parent_receipt=parent_receipt,
        handoff_id=handoff_id,
        now=now,
    )


def folovo_to_growovo(
    content_artifact: Mapping[str, Any],
    *,
    require_approval: Optional[bool] = None,
    require_signed_approval: Optional[bool] = None,
    risk_tier: str = "elevated",
    parent_receipt: Optional[Mapping[str, Any]] = None,
    handoff_id: str = "",
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate ``ovo.content-artifact/1`` and emit a Growovo ingestion packet.

    Security invariants (FIX-04):
    - ``require_approval=False`` CANNOT bypass approval for public platforms or
      elevated/high risk tiers.
    - Content SHA-256 matching only proves hash integrity, NOT cryptographic
      approver identity; ``approval_signature_verified`` is tracked separately.
    - Handoff packets never bypass Growovo's Action Gateway or account policy.
    """
    doc = _require_mapping(content_artifact, "content_artifact")
    if doc.get("schema") != "ovo.content-artifact/1":
        raise ValueError("expected schema 'ovo.content-artifact/1', got %r" % doc.get("schema"))

    artifact_id = str(doc.get("artifact_id") or "").strip()
    if not artifact_id:
        raise ValueError("content_artifact missing artifact_id")
    body = doc.get("content")
    if not isinstance(body, str) or not body.strip():
        raise ValueError("content_artifact requires non-empty content body")
    platform = str(doc.get("platform") or "").strip().lower()
    if not platform:
        raise ValueError("content_artifact requires platform")
    status = str(doc.get("status") or "").strip()
    if status != "draft_ready":
        raise ValueError("content_artifact status must be 'draft_ready' for Growovo handoff (got %r)" % status)

    provenance = _require_mapping(doc.get("provenance"), "content_artifact.provenance")
    for digest_key in ("source_digest", "platform_pack_digest"):
        if not _is_sha256(provenance.get(digest_key)):
            raise ValueError("provenance.%s must be sha256:<64 hex>" % digest_key)

    tier = str(risk_tier or "elevated").strip().lower()
    if tier not in ("low", "standard", "elevated", "high"):
        raise ValueError("unknown risk_tier %r (expected low/standard/elevated/high)" % risk_tier)

    actual_digest = _sha256_text(body)
    is_public_platform = platform not in _PRIVATE_PLATFORMS
    mandatory_approval = is_public_platform or tier in ("elevated", "high")
    if require_approval is False and mandatory_approval:
        raise ValueError(
            "cannot disable approval (require_approval=False) for public platform %r or risk_tier %r"
            % (platform, tier)
        )
    needs_approval = mandatory_approval or bool(require_approval)
    needs_signed = (
        bool(require_signed_approval)
        if require_signed_approval is not None
        else (tier == "high")
    )

    approval = doc.get("approval")
    if needs_approval:
        if not isinstance(approval, Mapping) or not str(approval.get("actor") or "").strip():
            raise ValueError("elevated/public content handoff requires approval.actor")
        if not str(approval.get("approved_at") or "").strip():
            raise ValueError("elevated/public content handoff requires approval.approved_at")
        approved_sha = approval.get("content_sha256")
        if not _is_sha256(approved_sha):
            raise ValueError("approval.content_sha256 must be sha256:<64 hex>")
        if approved_sha != actual_digest:
            raise ValueError("content digest mismatch: approval has %s, actual body is %s" % (approved_sha, actual_digest))
    elif isinstance(approval, Mapping) and approval.get("content_sha256"):
        if approval["content_sha256"] != actual_digest:
            raise ValueError("approval.content_sha256 does not match content body")

    has_actor = isinstance(approval, Mapping) and bool(str(approval.get("actor") or "").strip())
    hash_verified = bool(
        isinstance(approval, Mapping)
        and approval.get("content_sha256") == actual_digest
    )
    signature_verified = bool(
        isinstance(approval, Mapping)
        and (
            approval.get("hmac_verified") is True
            or approval.get("signature_verified") is True
        )
    )
    if needs_signed and not signature_verified:
        raise ValueError(
            "cryptographically verified approval signature (hmac_verified/signature_verified) is required for risk_tier=%r"
            % tier
        )

    checks = [
        {"id": "content_non_empty", "verdict": "PASS", "detail": "%d chars" % len(body)},
        {"id": "content_digest_verified", "verdict": "PASS", "detail": actual_digest},
        {
            "id": "approval_hash_integrity",
            "verdict": "PASS" if (has_actor and hash_verified) else "PASS_WITH_GAP",
            "detail": (
                "declared actor %s with matching content_sha256 (hash integrity only)" % approval["actor"]
                if (has_actor and hash_verified)
                else "private/low-risk draft without named approval"
            ),
        },
        {
            "id": "approval_signature_verified",
            "verdict": "PASS" if signature_verified else "PASS_WITH_GAP",
            "detail": (
                "cryptographic approval signature verified for %s" % approval["actor"]
                if (signature_verified and has_actor)
                else "no cryptographic signature proof; downstream Growovo gateway must enforce execution authorization"
            ),
        },
    ]
    packet = {
        "target_product": "growovo",
        "origin_product": "folovo",
        "artifact_id": artifact_id,
        "artifact_type": str(doc.get("artifact_type") or "social_post"),
        "platform": platform,
        "risk_tier": tier,
        "language": str(doc.get("language") or "zh"),
        "content": body,
        "content_sha256": actual_digest,
        "approval": dict(approval) if isinstance(approval, Mapping) else {},
        "approval_hash_verified": bool(has_actor and hash_verified),
        "approval_signature_verified": signature_verified,
        "execution_policy": {
            "must_execute_via_gateway": True,
            "gateway": "growovo.action_gateway",
            "handoff_is_not_execution": True,
            "can_bypass_gateway": False,
        },
        "provenance": dict(provenance),
    }
    return _build_receipt(
        source_product="folovo",
        target_product="growovo",
        source_schema="ovo.content-artifact/1",
        source_obj=doc,
        packet=packet,
        checks=checks,
        boundary="Handoff prepares approved content for Growovo; not external publication, gateway authorization, or campaign success.",
        parent_receipt=parent_receipt,
        handoff_id=handoff_id,
        now=now,
    )


def growovo_to_askovo(
    feedback_payload: Mapping[str, Any],
    *,
    parent_receipt: Optional[Mapping[str, Any]] = None,
    handoff_id: str = "",
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Convert Growovo real user feedback/outcomes into Askovo counter-evidence intake."""
    doc = _require_mapping(feedback_payload, "feedback_payload")
    campaign_id = str(
        doc.get("campaign_id") or doc.get("task_id") or doc.get("service_id") or doc.get("export_id") or "growovo-memory"
    ).strip() if (doc.get("schema") == "growovo.askovo-feedback/1") else str(
        doc.get("campaign_id") or doc.get("task_id") or ""
    ).strip()
    if not campaign_id:
        raise ValueError("feedback_payload requires campaign_id or task_id")

    raw_items = doc.get("signals") or doc.get("feedback_items") or doc.get("outcomes") or doc.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("feedback_payload requires a non-empty signals, feedback_items or outcomes list")

    intake_items: List[Dict[str, Any]] = []
    counter_count = 0
    for idx, entry in enumerate(raw_items, start=1):
        row = _require_mapping(entry, "feedback item %d" % idx)
        summary = str(row.get("summary") or row.get("text") or row.get("observation") or "").strip()
        if not summary:
            raise ValueError("feedback item %d requires summary/text/observation" % idx)
        sentiment = str(row.get("sentiment") or "neutral").strip().lower()
        kind = str(row.get("kind") or "").strip().lower() or (
            "counter_evidence" if sentiment in ("negative", "objection", "rejected") else "user_feedback"
        )
        if kind == "counter_evidence":
            counter_count += 1
        intake_items.append({
            "signal_id": str(row.get("signal_id") or row.get("id") or ("sig-%03d" % idx)),
            "kind": kind,
            "summary": summary,
            "source_ref": str(row.get("source_ref") or row.get("url") or ("campaign:%s" % campaign_id)),
            "observed_at": str(row.get("observed_at") or now or _now_iso()),
            "sentiment": sentiment,
        })

    channel = str(doc.get("channel") or doc.get("platform") or "unknown").strip()
    checks = [{"id": "feedback_items_valid", "verdict": "PASS", "detail": "%d signals ingested" % len(intake_items)}]
    packet = {
        "target_product": "askovo",
        "origin_product": "growovo",
        "campaign_id": campaign_id,
        "channel": channel,
        "signal_count": len(intake_items),
        "counter_evidence_count": counter_count,
        "intake_signals": intake_items,
        "boundary": "Observed market feedback only; does not establish causal product fit without Askovo audit.",
    }
    return _build_receipt(
        source_product="growovo",
        target_product="askovo",
        source_schema=str(doc.get("schema") or "growovo_feedback_batch"),
        source_obj=doc,
        packet=packet,
        checks=checks,
        boundary="Market signals queued for Askovo counter-evidence review; not validated research conclusions.",
        parent_receipt=parent_receipt,
        handoff_id=handoff_id,
        now=now,
    )


def folovo_to_vidovo(
    storyboard_handoff: Mapping[str, Any],
    *,
    parent_receipt: Optional[Mapping[str, Any]] = None,
    handoff_id: str = "",
    now: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate ``ovo.storyboard-handoff/1`` and emit a Vidovo ingestion packet."""
    doc = _require_mapping(storyboard_handoff, "storyboard_handoff")
    if doc.get("schema") != STORYBOARD_HANDOFF_SCHEMA:
        raise ValueError("expected schema %r, got %r" % (STORYBOARD_HANDOFF_SCHEMA, doc.get("schema")))

    sb_id = str(doc.get("handoff_id") or "").strip()
    if not sb_id:
        raise ValueError("storyboard_handoff missing handoff_id")
    source = _require_mapping(doc.get("source"), "storyboard_handoff.source")
    if source.get("product") != "folovo":
        raise ValueError("storyboard_handoff.source.product must be 'folovo'")
    src_sha = source.get("content_sha256")
    if not _is_sha256(src_sha):
        raise ValueError("storyboard_handoff.source.content_sha256 must be sha256:<64 hex>")

    approval = _require_mapping(doc.get("approval"), "storyboard_handoff.approval")
    if not str(approval.get("actor") or "").strip() or not str(approval.get("approved_at") or "").strip():
        raise ValueError("storyboard_handoff requires approval.actor and approval.approved_at")
    if approval.get("content_sha256") != src_sha:
        raise ValueError("storyboard approval.content_sha256 must match source.content_sha256")

    storyboard = _require_mapping(doc.get("storyboard"), "storyboard_handoff.storyboard")
    if not str(storyboard.get("title") or "").strip():
        raise ValueError("storyboard_handoff requires storyboard.title")
    if storyboard.get("format") not in _VALID_FORMATS:
        raise ValueError("storyboard.format must be one of 16:9, 9:16, 1:1")

    shots = doc.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("storyboard_handoff requires at least one shot")
    normalized_shots: List[Dict[str, Any]] = []
    for idx, shot in enumerate(shots, start=1):
        row = _require_mapping(shot, "shot %d" % idx)
        if not str(row.get("shot_id") or "").strip() or not str(row.get("description") or "").strip():
            raise ValueError("shot %d requires shot_id and description" % idx)
        if not isinstance(row.get("sources"), list) or not row["sources"]:
            raise ValueError("shot %d requires at least one source citation" % idx)
        normalized_shots.append(dict(row))

    boundary = str(doc.get("boundary") or "").strip()
    if not boundary:
        raise ValueError("storyboard_handoff requires non-empty boundary")

    checks = [
        {"id": "storyboard_schema_valid", "verdict": "PASS", "detail": "%d shots" % len(normalized_shots)},
        {"id": "storyboard_approval_digest_match", "verdict": "PASS", "detail": str(src_sha)},
    ]
    packet = {
        "target_product": "vidovo",
        "origin_product": "folovo",
        "storyboard_handoff_id": sb_id,
        "title": storyboard["title"],
        "format": storyboard["format"],
        "content_sha256": src_sha,
        "approval_actor": approval["actor"],
        "shots": normalized_shots,
        "boundary": boundary,
    }
    return _build_receipt(
        source_product="folovo",
        target_product="vidovo",
        source_schema=STORYBOARD_HANDOFF_SCHEMA,
        source_obj=doc,
        packet=packet,
        checks=checks,
        boundary="Storyboard handoff validated for Vidovo; rendering and NLE host verification remain separate.",
        parent_receipt=parent_receipt,
        handoff_id=handoff_id,
        now=now,
    )


def vidovo_to_folovo(
    media_result: Mapping[str, Any],
    *,
    parent_receipt: Optional[Mapping[str, Any]] = None,
    handoff_id: str = "",
    now: Optional[str] = None,
    base_dir: Optional[Union[str, Path]] = None,
    verify_files: Optional[bool] = None,
) -> Dict[str, Any]:
    """Validate Vidovo delivery output + SHA-256 digests and emit a Folovo media packet.

    When ``verify_files=True`` (or ``base_dir`` is supplied and ``verify_files`` is not
    explicitly ``False``), every deliverable file is read from disk and checked against
    its declared ``sha256`` digest. Missing files or hash mismatches fail closed.
    """
    doc = _require_mapping(media_result, "media_result")
    job_id = str(doc.get("job_id") or doc.get("task_id") or "").strip()
    if not job_id:
        raise ValueError("Vidovo media_result requires job_id or task_id")

    raw_assets = doc.get("deliverables") or doc.get("outputs") or doc.get("assets")
    if not isinstance(raw_assets, list) or not raw_assets:
        raise ValueError("Vidovo media_result requires a non-empty deliverables/outputs list")

    assets: List[Dict[str, Any]] = []
    asset_digests: Dict[str, str] = {}
    for idx, item in enumerate(raw_assets, start=1):
        row = _require_mapping(item, "media deliverable %d" % idx)
        ref = str(row.get("path") or row.get("ref") or row.get("src") or "").strip()
        if not ref:
            raise ValueError("media deliverable %d requires path or ref" % idx)
        digest = row.get("sha256")
        if not _is_sha256(digest):
            raise ValueError("media deliverable %d (%s) requires valid sha256:<64 hex>" % (idx, ref))
        asset_entry: Dict[str, Any] = {
            "asset_id": str(row.get("asset_id") or ("asset-%02d" % idx)).strip(),
            "ref": ref,
            "kind": str(row.get("kind") or "video").strip().lower(),
            "sha256": digest,
        }
        for opt in ("shot_id", "take_id", "revision", "mime"):
            if row.get(opt) is not None and str(row.get(opt)).strip():
                asset_entry[opt] = str(row[opt]).strip()
        assets.append(asset_entry)
        asset_digests[ref] = digest

    raw_host_verified = doc.get("host_verified", False)
    host_verified = raw_host_verified if isinstance(raw_host_verified, bool) else False
    delivery_status = str(doc.get("status") or "").strip().upper()
    project_complete = not delivery_status or delivery_status in ("DELIVERED", "COMPLETED", "COMPLETE")
    checks: List[Dict[str, Any]] = [
        {"id": "media_assets_hashed", "verdict": "PASS", "detail": "%d hashed assets" % len(assets)},
        {
            "id": "host_verification_status",
            "verdict": "PASS" if host_verified else "PASS_WITH_GAP",
            "detail": "NLE host verified" if host_verified else "render output only; NLE host not verified",
        },
    ]
    if not isinstance(raw_host_verified, bool):
        checks.append({
            "id": "host_verification_boolean",
            "verdict": "FAIL",
            "detail": "host_verified must be a JSON boolean",
        })
    if not project_complete:
        checks.append({
            "id": "media_project_complete",
            "verdict": "FAIL",
            "detail": "Vidovo media result status is %s; partial output is not a complete handoff" % delivery_status,
        })

    sb_handoff_id = str(doc.get("storyboard_handoff_id") or "").strip()
    if isinstance(parent_receipt, Mapping):
        parent_packet = parent_receipt.get("packet")
        if isinstance(parent_packet, Mapping):
            expected_sb_id = str(parent_packet.get("storyboard_handoff_id") or "").strip()
            if expected_sb_id and not sb_handoff_id:
                checks.append({
                    "id": "storyboard_handoff_id_match",
                    "verdict": "FAIL",
                    "detail": "media result omits required parent storyboard_handoff_id %r" % expected_sb_id,
                })
            elif expected_sb_id and sb_handoff_id != expected_sb_id:
                checks.append({
                    "id": "storyboard_handoff_id_match",
                    "verdict": "FAIL",
                    "detail": "media storyboard_handoff_id %r != parent %r" % (sb_handoff_id, expected_sb_id),
                })
            elif expected_sb_id and sb_handoff_id == expected_sb_id:
                checks.append({
                    "id": "storyboard_handoff_id_match",
                    "verdict": "PASS",
                    "detail": expected_sb_id,
                })
            parent_shots = {
                str(s.get("shot_id") or "").strip()
                for s in (parent_packet.get("shots") or [])
                if isinstance(s, Mapping) and str(s.get("shot_id") or "").strip()
            }
            if parent_shots:
                unknown_shots = sorted({
                    a["shot_id"] for a in assets if a.get("shot_id") and a["shot_id"] not in parent_shots
                })
                if unknown_shots:
                    checks.append({
                        "id": "media_shot_alignment",
                        "verdict": "FAIL",
                        "detail": "deliverables reference unknown storyboard shots: %s" % ", ".join(unknown_shots),
                    })

    should_verify_files = bool(verify_files) if verify_files is not None else (base_dir is not None)
    file_verification_mode = "declared_only"
    file_report: Optional[Dict[str, Any]] = None
    if should_verify_files:
        file_verification_mode = "file_verified"
        file_report = media_binding.verify_media_files(assets, base_dir=base_dir)
        by_id = {r["asset_id"]: r for r in file_report["results"]}
        for asset in assets:
            rec = by_id.get(asset["asset_id"])
            if rec:
                asset["digest_status"] = rec["status"]
                asset["digest_verified"] = bool(rec["verified"])
                if rec.get("size_bytes") is not None:
                    asset["size_bytes"] = rec["size_bytes"]
        if file_report["ok"]:
            checks.append({
                "id": "media_file_digest_verified",
                "verdict": "PASS",
                "detail": "%d/%d local files verified by SHA-256" % (file_report["verified_count"], file_report["total"]),
            })
        else:
            detail = "; ".join(e.get("detail") or e.get("code") or "file error" for e in file_report["errors"][:3])
            checks.append({
                "id": "media_file_digest_verified",
                "verdict": "FAIL",
                "detail": detail,
            })

    packet: Dict[str, Any] = {
        "target_product": "folovo",
        "origin_product": "vidovo",
        "job_id": job_id,
        "storyboard_handoff_id": sb_handoff_id,
        "assets": assets,
        "asset_digests": asset_digests,
        "host_verified": host_verified,
        "project_complete": project_complete,
        "materials_readable": (bool(file_report["ok"]) if file_report is not None else None),
        "digest_verification_mode": file_verification_mode,
        "files_verified": bool(file_report["ok"]) if file_report is not None else False,
    }
    if isinstance(doc.get("bindings"), list) and doc["bindings"]:
        binding_doc = media_binding.build_media_binding(
            binding_id="mb-%s" % job_id,
            project_id=str(doc.get("project_id") or job_id),
            storyboard_handoff_id=sb_handoff_id,
            assets=assets,
            bindings=doc["bindings"],
            now=now,
        )
        known_shots = None
        if isinstance(parent_receipt, Mapping) and isinstance(parent_receipt.get("packet"), Mapping):
            ps = [
                str(s.get("shot_id") or "").strip()
                for s in (parent_receipt["packet"].get("shots") or [])
                if isinstance(s, Mapping) and str(s.get("shot_id") or "").strip()
            ]
            if ps:
                known_shots = ps
        binding_check = media_binding.verify_media_bindings(
            binding_doc,
            base_dir=base_dir,
            verify_files=False,
            known_shots=known_shots,
        )
        packet["media_binding"] = binding_doc
        checks.append({
            "id": "media_bindings_valid",
            "verdict": "PASS" if binding_check["ok"] else "FAIL",
            "detail": (
                "%d bindings validated" % binding_check["binding_count"]
                if binding_check["ok"]
                else "; ".join(e.get("detail") or e.get("code") or "binding error" for e in binding_check["errors"][:3])
            ),
        })

    return _build_receipt(
        source_product="vidovo",
        target_product="folovo",
        source_schema=str(doc.get("schema") or "vidovo_media_result"),
        source_obj=doc,
        packet=packet,
        checks=checks,
        boundary="Vidovo media digests verified for Folovo embedding; editorial acceptance remains separate.",
        parent_receipt=parent_receipt,
        handoff_id=handoff_id,
        now=now,
    )


def verify_chain(receipts: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Verify chain continuity and SHA-256 provenance across handoff receipts."""
    items = list(receipts or ())
    if not items:
        raw = verdicts.aggregate(unchecked=1)
        return {
            "schema": SCHEMA,
            "ok": False,
            "verdict": verdicts.to_canonical(raw),
            "raw_verdict": raw,
            "length": 0,
            "products_traversed": [],
            "errors": [{"code": "EMPTY_CHAIN", "index": -1, "detail": "no handoff receipts provided"}],
            "warnings": [],
        }

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    unchecked = 0
    products: List[str] = []
    prev: Optional[Mapping[str, Any]] = None

    for idx, entry in enumerate(items):
        receipt = entry.get("receipt") if (isinstance(entry, Mapping) and "receipt" in entry and "schema" not in entry) else entry
        if not isinstance(receipt, Mapping):
            errors.append({"code": "INVALID_RECEIPT", "index": idx, "detail": "receipt must be a mapping"})
            continue
        if receipt.get("schema") != SCHEMA:
            errors.append({"code": "INVALID_SCHEMA", "index": idx, "detail": "schema must be %s" % SCHEMA})

        src = str(receipt.get("source_product") or "")
        dst = str(receipt.get("target_product") or "")
        if idx == 0 and src:
            products.append(src)
        if dst:
            products.append(dst)

        if not _is_sha256(receipt.get("source_sha256")):
            errors.append({"code": "BAD_SOURCE_SHA256", "index": idx, "detail": "invalid source_sha256"})
        if not _is_sha256(receipt.get("packet_sha256")):
            errors.append({"code": "BAD_PACKET_SHA256", "index": idx, "detail": "invalid packet_sha256"})
        elif "packet" in receipt:
            recomputed = _sha256_obj(receipt["packet"])
            if recomputed != receipt["packet_sha256"]:
                errors.append({"code": "PACKET_TAMPERED", "index": idx, "detail": "packet SHA-256 mismatch"})

        if receipt.get("receipt_sha256") != _receipt_core_hash(receipt):
            errors.append({"code": "RECEIPT_TAMPERED", "index": idx, "detail": "receipt_sha256 mismatch"})

        hop_verdict = receipt.get("verdict")
        if hop_verdict == "PASS_WITH_GAP":
            warnings.append({"code": "HOP_WITH_GAP", "index": idx, "detail": "hop %s->%s recorded PASS_WITH_GAP" % (src, dst)})
        elif hop_verdict in ("UNPROVEN", "UNCHECKED", "INDETERMINATE"):
            unchecked += 1
        elif hop_verdict in ("FAIL", "BLOCKED", "EXPIRED"):
            errors.append({"code": "HOP_FAILED", "index": idx, "detail": "hop %s->%s has verdict %s" % (src, dst, hop_verdict)})

        if prev is not None:
            if str(prev.get("target_product") or "") != src:
                errors.append({"code": "CHAIN_DISCONTINUITY", "index": idx, "detail": "previous target %r != current source %r" % (prev.get("target_product"), src)})
            parent_id = str(receipt.get("parent_handoff_id") or "")
            if parent_id and parent_id != str(prev.get("handoff_id") or ""):
                errors.append({"code": "PARENT_ID_MISMATCH", "index": idx, "detail": "parent_handoff_id mismatch"})
            parent_sha = str(receipt.get("parent_sha256") or "")
            if parent_sha and parent_sha not in (prev.get("receipt_sha256"), prev.get("packet_sha256")):
                errors.append({"code": "PARENT_SHA_MISMATCH", "index": idx, "detail": "parent_sha256 mismatch"})
        prev = receipt

    raw_verdict = verdicts.aggregate(errors=len(errors), unchecked=unchecked, warnings=len(warnings))
    return {
        "schema": SCHEMA,
        "ok": len(errors) == 0 and unchecked == 0,
        "verdict": verdicts.to_canonical(raw_verdict),
        "raw_verdict": raw_verdict,
        "length": len(items),
        "products_traversed": products,
        "errors": errors,
        "warnings": warnings,
    }


__all__ = [
    "SCHEMA", "SEVEN_NODES", "askovo_to_folovo", "folovo_to_growovo",
    "growovo_to_askovo", "folovo_to_vidovo", "vidovo_to_folovo", "verify_chain",
]
