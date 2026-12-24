"""Read-only C-01 adapters over existing proof bundles and product boundaries.

These adapters do not run a product and do not upgrade a proof into a business
outcome. They turn an existing, already-validated Proof Bundle into an
``ovo.result-receipt/1`` projection, and publish a static
``ovo.service-capability/1`` descriptor for each product. A receipt created
here is ``verification_state=observed`` and ``causality=not_claimed``: it says
"this bundle was validated", not "the business succeeded".
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

from . import model, proof
from .c01_verify import (
    atomic_write_bytes as _atomic_write_bytes,
    delegated_state_for_task_status,
    normalize_task_status_and_evidence,
    resolve_evidence_hashes,
    safe_relative_target as _safe_relative_target,
    verify_product_c01_bundle,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def receipt_from_proof_bundle(path: str | Path, *, reviewed_by: str = "",
                              observed_at: str = "") -> Dict[str, Any]:
    root = Path(path)
    proof_doc = model.load_json(root / "proof.json")
    contract = model.load_json(root / "contract.json")
    result = proof.validate_proof_bundle(root)
    if result.get("errors"):
        raise ValueError("proof bundle is invalid: %s" % "; ".join(
            "%s:%s" % (item.get("code"), item.get("path"))
            for item in result["errors"][:5]))

    generated_at = str(proof_doc.get("generated_at") or "") or _now()
    product = str(proof_doc.get("product") or "family")
    if product not in ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo", "family"):
        product = "family"
    source_hash = "sha256:" + hashlib.sha256(
        (root / "proof.json").read_bytes()).hexdigest()
    contract_id = str(contract.get("contract_id") or "unknown")
    proof_id = str(proof_doc.get("proof_id") or "unknown")
    receipt = {
        "schema": "ovo.result-receipt/1",
        "receipt_id": "rr-%s" % proof_id,
        "origin_product": product,
        "origin_version": str(
            (proof_doc.get("environment") or {}).get("product_version") or "unknown"),
        "task_id": contract_id,
        "run_id": proof_id,
        "subject_id": str(contract.get("owner") or contract_id),
        "event_type": "proof_bundle_validated",
        "occurred_at": generated_at,
        "observed_at": observed_at or generated_at,
        "source_ref": "proof.json",
        "source_hash": source_hash,
        "assertion": "Proof bundle %s validated with status %s." % (
            proof_id, result.get("status")),
        "qualification": {
            "proof_status": result.get("status"),
            "acceptance_verdict": result.get("acceptance_verdict"),
            "counts_by_status": result.get("counts_by_status"),
        },
        "verification_state": "observed",
        "human_review": ({"reviewed_by": reviewed_by} if reviewed_by else {}),
        "scope": {"workspace_id": "proof-bundle", "product": product},
        "causality": "not_claimed",
        "notes": "Read-only projection; a validated bundle is not a business outcome.",
    }
    errors = model.validate_document(receipt)
    if errors:
        raise ValueError("receipt is invalid: %s" % "; ".join(
            "%s:%s" % (item.get("code"), item.get("path")) for item in errors))
    return receipt


CAPABILITIES: Dict[str, Dict[str, Any]] = {
    "askovo": {
        "schema": "ovo.service-capability/1",
        "service": "askovo.research",
        "use_case": "Run one product-decision research task and produce a Decision Brief and Proof Bundle.",
        "supported_inputs": ["product decision question", "authorized research materials",
                             "study workspace"],
        "outputs": ["Decision Brief", "seven-node product reasoning", "Proof Bundle"],
        "side_effect_level": "read_external",
        "requires_human_approval": ["live collection authorization", "semantic review",
                                    "final product/business decision"],
        "can_resume": True,
        "refusal_examples": [
            "No authorized source: report a research gap; never switch to a commercial provider.",
            "No quotable evidence: keep the claim unverified.",
        ],
        "maturity": "offline_verified",
        "notes": "Static product-boundary descriptor; not a live capability probe.",
    },
    "growovo": {
        "schema": "ovo.service-capability/1",
        "service": "growovo.growth-operator",
        "use_case": "Run one authorized campaign batch, execute approved actions, read back receipts and surface reply follow-ups.",
        "supported_inputs": ["goal contract", "authorized account reference", "approved queue"],
        "outputs": ["operations ledger", "readback receipts", "daily result card"],
        "side_effect_level": "write_external",
        "requires_human_approval": ["arm run", "policy change", "DNC change", "payment"],
        "can_resume": True,
        "refusal_examples": [
            "Unauthorized account: refuse before dispatch.",
            "Unknown external result: stop, reconcile, never auto-retry.",
        ],
        "maturity": "offline_verified",
        "notes": "Static product-boundary descriptor; not a live capability probe.",
    },
    "verovo": {
        "schema": "ovo.service-capability/1",
        "service": "verovo.buyer-verification",
        "use_case": "Review one AI supplier billing period and keep charges, delivery and evidence coverage separate.",
        "supported_inputs": ["local invoice/usage exports", "buyer criteria",
                             "period rule mapping"],
        "outputs": ["close report", "spend-action list", "Proof Bundle"],
        "side_effect_level": "none",
        "requires_human_approval": ["rule mapping", "signoff", "delivery acceptance",
                                    "buyer decision"],
        "can_resume": True,
        "refusal_examples": [
            "Missing evidence: return UNPROVABLE; never fill the gap.",
            "Partial or lossy window: abstain instead of claiming a result.",
        ],
        "maturity": "offline_verified",
        "notes": "Static product-boundary descriptor; not a live capability probe.",
    },
    "folovo": {
        "schema": "ovo.service-capability/1",
        "service": "folovo.content-production",
        "use_case": "Turn an approved task and source packet into a reviewed article, brief or document.",
        "supported_inputs": ["project brief", "evidence ledger", "platform profile"],
        "outputs": ["compiled document", "review record", "optional HTML/PPTX deck"],
        "side_effect_level": "none",
        "requires_human_approval": ["task card", "final draft approval",
                                    "platform variant approval"],
        "can_resume": True,
        "refusal_examples": [
            "Evidence below the gate: stop at research; do not draft from memory.",
            "Missing approval: return the review state; never export as approved.",
        ],
        "maturity": "synthetic_verified",
        "notes": "Early-preview descriptor; local document output is not publication or content-quality acceptance.",
    },
    "vidovo": {
        "schema": "ovo.service-capability/1",
        "service": "vidovo.spatial-editing",
        "use_case": "Turn 360 footage into a planned edit, MP4 deliverables and an optional UEP/NLE project.",
        "supported_inputs": ["DJI OSV or Insta360 INSV footage", "edit intent",
                             "optional shot plan"],
        "outputs": ["MP4 clips or highlight reel", "UEP project", "review artifacts"],
        "side_effect_level": "none",
        "requires_human_approval": ["editorial selection", "NLE host verification",
                                    "delivery acceptance"],
        "can_resume": True,
        "refusal_examples": [
            "Missing codec or backend: report the blocker; do not fake a render.",
            "Synthetic fixture only: do not claim real-quality acceptance.",
        ],
        "maturity": "synthetic_verified",
        "notes": "Engineering-candidate descriptor; rendering is not editorial or NLE acceptance.",
    },
    "resovo": {
        "schema": "ovo.service-capability/1",
        "service": "resovo.research-continuity",
        "use_case": "Continue one real research project across sessions: novelty challenge, progress, receipts and graded gates.",
        "supported_inputs": ["research workspace or paper repository", "episode goal and budget",
                             "literature references"],
        "outputs": ["typed research graph and checkpoints", "execution receipts",
                    "gate report", "scientific fact pack"],
        "side_effect_level": "none",
        "requires_human_approval": ["human-signed judgments", "primary-source verification",
                                    "any claim of peer review"],
        "can_resume": True,
        "refusal_examples": [
            "No episode contract in agent mode: refuse before executing.",
            "A gate pass is never presented as peer review or scientific truth.",
        ],
        "maturity": "offline_verified",
        "notes": "Local research graph writes only; a gate pass is not peer review or scientific truth.",
    },
    "adovo": {
        "schema": "ovo.service-capability/1",
        "service": "adovo.paid-acquisition-verification",
        "use_case": "Audit paid acquisition waste, gate storefront message-match, stage PAUSED experiments and reconcile net-cash POAS/NC-CAC across CN and global channels.",
        "supported_inputs": ["Ad platform exports or live read receipts", "storefront orders and settlements",
                             "Askovo product-reasoning.json", "capital mandate and budget caps"],
        "outputs": ["signal and waste audit", "PAUSED staging receipts", "3-tier attribution ledger",
                    "ovo.execution-usage/1 and adovo.media-spend/1", "Adovo Proof Bundle"],
        "side_effect_level": "write_external",
        "requires_human_approval": ["human-only CLI Mandate signing with short-lived token",
                                    "stage activation above budget caps", "any live campaign budget increase"],
        "can_resume": True,
        "refusal_examples": [
            "MCP self-signing or unsigned mandate: refuse and return the CLI sign-off command.",
            "SKU out of stock or stop-loss breach: pause staged/active ad sets and emit adovo.guard-pause/1.",
            "Local proof bundle never self-certifies external client L3 acceptance.",
        ],
        "maturity": "offline_verified",
        "notes": "Core distribution is stdlib-only; live API writes are limited to configured channels with signed mandates. External client L3 validation is still pending.",
    },
}


def capability_descriptor(
    product: str,
    *,
    overrides: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    key = str(product or "").strip().lower()
    if key not in CAPABILITIES:
        raise ValueError("unknown product: %s" % product)
    descriptor = dict(CAPABILITIES[key])
    if overrides:
        for k, v in overrides.items():
            if k != "schema":
                descriptor[k] = v
    errors = model.validate_document(descriptor)
    if errors:
        raise ValueError("capability is invalid: %s" % "; ".join(
            "%s:%s" % (item.get("code"), item.get("path")) for item in errors))
    return descriptor


def delegated_task_record(
    *,
    task_id: str,
    product: str,
    goal_type: str,
    goal_ref: str,
    workspace_id: str,
    requested_artifacts: Sequence[str],
    business_owner_id: str = "owner-unassigned",
    business_owner_authority: str = "workspace_owner",
    delegator_type: str = "host",
    delegator_client_id: str = "cli",
    account_refs: Sequence[str] = (),
    period: str = "ad-hoc",
    max_external_actions: int = 0,
    max_spend: float = 0.0,
    currency: str = "USD",
    authorization_ref: str = "",
    idempotency_key: str = "",
    reviewer_ref: str = "owner-review",
    criteria_ref: str = "default-acceptance",
    state: Optional[str] = None,
    notes: str = "",
) -> Dict[str, Any]:
    """Build and schema-validate an ``ovo.delegated-task/1`` projection."""
    prod = str(product or "").strip().lower()
    if prod not in ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo", "family"):
        raise ValueError("unknown product for delegated task: %s" % product)
    auth = str(authorization_ref or "").strip()
    effective_state = state or ("ready" if auth else "awaiting_authorization")
    if not auth and effective_state not in ("draft", "awaiting_authorization", "cancelled", "failed"):
        effective_state = "awaiting_authorization"
    artifacts = [str(item).strip() for item in requested_artifacts if str(item or "").strip()]
    if not artifacts:
        artifacts = ["task-result"]
    idem = str(idempotency_key or "").strip()
    if not idem:
        basis = f"{prod}:{workspace_id}:{goal_type}:{goal_ref}:{task_id}"
        idem = "idem-" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]
    doc: Dict[str, Any] = {
        "schema": "ovo.delegated-task/1",
        "task_id": str(task_id or "").strip() or "task-unknown",
        "product": prod,
        "business_owner": {
            "id": str(business_owner_id or "owner-unassigned"),
            "authority": str(business_owner_authority or "workspace_owner"),
        },
        "delegator": {
            "type": str(delegator_type or "host"),
            "client_id": str(delegator_client_id or "cli"),
        },
        "goal": {
            "type": str(goal_type or "task"),
            "definition_ref": str(goal_ref or "unspecified"),
        },
        "scope": {
            "workspace_id": str(workspace_id or "default"),
            "account_refs": [str(a).strip() for a in account_refs if str(a or "").strip()],
            "period": str(period or "ad-hoc"),
        },
        "budgets": {
            "max_external_actions": max(0, int(max_external_actions)),
            "max_spend": max(0.0, float(max_spend)),
            "currency": str(currency or "USD").upper(),
        },
        "authorization_ref": auth,
        "idempotency_key": idem,
        "requested_artifacts": artifacts,
        "acceptance": {
            "reviewer_ref": str(reviewer_ref or "owner-review"),
            "criteria_ref": str(criteria_ref or "default-acceptance"),
        },
        "state": effective_state,
    }
    if notes:
        doc["notes"] = str(notes)
    errors = model.validate_document(doc)
    if errors:
        raise ValueError("delegated task is invalid: %s" % "; ".join(
            "%s:%s" % (item.get("code"), item.get("path")) for item in errors))
    return doc


def receipt_from_task_result(
    task_result: Mapping[str, Any],
    *,
    origin_version: str = "unknown",
    run_id: str = "",
    subject_id: str = "",
    source_ref: str = "task-result.json",
    artifact_ref: str = "",
    artifact_path: Optional[str | Path] = None,
    artifact_sha256: str = "",
    evidence_root: Optional[str | Path] = None,
    evidence_sha256: Optional[Mapping[str, str]] = None,
    event_type: str = "task_result_observed",
    occurred_at: str = "",
    observed_at: str = "",
    reviewed_by: str = "",
    workspace_id: str = "workspace",
) -> Dict[str, Any]:
    """Project an ``ovo.task-result/1`` document into an ``ovo.result-receipt/1``.

    Explicitly separates ``task_result_sha256``, ``artifact_sha256`` and
    ``evidence_sha256`` so ``source_hash`` always binds the exact object named
    by ``source_ref`` rather than conflating task JSON with a business file.
    """
    tr = dict(task_result)
    tr_errors = model.validate_document(tr)
    if tr_errors:
        raise ValueError("task_result is invalid: %s" % "; ".join(
            "%s:%s" % (item.get("code"), item.get("path")) for item in tr_errors))
    canonical = json.dumps(tr, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    task_result_sha256 = "sha256:" + hashlib.sha256(canonical).hexdigest()

    resolved_artifact_sha = str(artifact_sha256 or "").strip()
    resolved_artifact_ref = str(artifact_ref or "").strip()
    if artifact_path is not None:
        ap = Path(artifact_path)
        if not ap.is_file():
            raise ValueError("artifact_path does not exist: %s" % artifact_path)
        resolved_artifact_sha = "sha256:" + hashlib.sha256(ap.read_bytes()).hexdigest()
        if not resolved_artifact_ref:
            resolved_artifact_ref = str(ap)

    resolved_evidence_hashes: Dict[str, str] = {}
    if evidence_sha256:
        for k, v in evidence_sha256.items():
            if str(k or "").strip() and str(v or "").strip():
                resolved_evidence_hashes[str(k).strip()] = str(v).strip()
    if evidence_root is not None:
        computed, missing = resolve_evidence_hashes(tr.get("evidence_refs") or (), base_dir=evidence_root)
        if missing:
            raise ValueError("missing evidence files under %s: %s" % (evidence_root, ", ".join(missing)))
        resolved_evidence_hashes.update(computed)

    now_ts = occurred_at or _now()
    task_id = str(tr["task_id"])
    product = str(tr["product"])
    effective_run = str(run_id or f"run-{task_result_sha256[7:19]}")
    qualification: Dict[str, Any] = {
        "task_status": tr["status"],
        "completed_count": len(tr.get("completed") or []),
        "evidence_count": len(tr.get("evidence_refs") or []),
        "missing_condition_count": len(tr.get("missing_conditions") or []),
        "user_decision_required": bool(tr.get("user_decision_required")),
        "task_result_sha256": task_result_sha256,
        "source_hash_target": "task_result",
    }
    if resolved_artifact_sha:
        qualification["artifact_sha256"] = resolved_artifact_sha
    if resolved_artifact_ref:
        qualification["artifact_ref"] = resolved_artifact_ref
    if resolved_evidence_hashes:
        qualification["evidence_sha256"] = resolved_evidence_hashes

    receipt: Dict[str, Any] = {
        "schema": "ovo.result-receipt/1",
        "receipt_id": f"rr-{product}-{task_result_sha256[7:19]}",
        "origin_product": product,
        "origin_version": str(origin_version or "unknown"),
        "task_id": task_id,
        "run_id": effective_run,
        "subject_id": str(subject_id or task_id),
        "event_type": str(event_type or "task_result_observed"),
        "occurred_at": now_ts,
        "observed_at": observed_at or now_ts,
        "source_ref": str(source_ref or "task-result.json"),
        "source_hash": task_result_sha256,
        "assertion": f"{product} task {task_id} projected with status {tr['status']}.",
        "qualification": qualification,
        "verification_state": "observed",
        "human_review": ({"reviewed_by": reviewed_by} if reviewed_by else {}),
        "scope": {"workspace_id": str(workspace_id or "workspace"), "product": product},
        "causality": "not_claimed",
        "notes": "Read-only projection from task-result; observed status is not business outcome acceptance.",
    }
    errors = model.validate_document(receipt)
    if errors:
        raise ValueError("receipt is invalid: %s" % "; ".join(
            "%s:%s" % (item.get("code"), item.get("path")) for item in errors))
    return receipt


def export_artifact_proof_bundle(
    out_dir: str | Path,
    *,
    product: str,
    product_version: str,
    contract_id: str,
    goal: str,
    owner: str,
    artifact_rel: str,
    artifact_bytes: bytes,
    artifact_id: str = "primary-artifact",
    classification: str = "synthetic",
    action_name: str = "render_artifact",
    tool_name: str = "",
    limitation: str = "Local artifact proof only; external or business acceptance remains separate.",
    overwrite: bool = False,
) -> Path:
    """Write a schema-valid ``ovo.proof/1`` bundle for one product artifact."""
    prod = str(product or "").strip().lower()
    if prod not in ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo", "family"):
        raise ValueError("unknown product: %s" % product)
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    now = _now()
    rel, artifact_path = _safe_relative_target(root, artifact_rel or "artifacts/output.txt")
    _atomic_write_bytes(artifact_path, artifact_bytes, overwrite=overwrite)
    artifact_hash = "sha256:" + hashlib.sha256(artifact_bytes).hexdigest()

    contract_doc = {
        "schema": "ovo.task-contract/1",
        "contract_id": contract_id,
        "version": "1",
        "created_at": now,
        "owner": owner,
        "product": prod,
        "goal": goal,
        "inputs": [{"ref": rel, "kind": "artifact"}],
        "deliverables": [
            {
                "id": "d1",
                "description": goal,
                "acceptance_criteria": ["Artifact exists and matches recorded SHA-256 digest"],
                "out_of_scope": ["External publication or business outcome acceptance"],
            }
        ],
        "approved_by": owner,
    }
    step = {
        "step_id": "s1",
        "action": action_name,
        "started_at": now,
        "ended_at": now,
        "status": "ok",
        "tool": tool_name or f"{prod}.contracts",
        "output_ref": rel,
    }
    trace_id = f"trace-{contract_id}"
    bundle_doc = {
        "schema": "ovo.acceptance-bundle/1",
        "task_contract": contract_doc,
        "execution_trace": {
            "schema": "ovo.execution-trace/1",
            "trace_id": trace_id,
            "contract_id": contract_id,
            "started_at": now,
            "finished_at": now,
            "actor": tool_name or f"{prod} cli",
            "steps": [step],
        },
        "evidence_ledger": {
            "schema": "ovo.evidence-ledger/1",
            "ledger_id": f"ledger-{contract_id}",
            "contract_id": contract_id,
            "entries": [
                {
                    "evidence_id": "e1",
                    "kind": "source_document",
                    "source_ref": rel,
                    "source_hash": artifact_hash,
                    "observed_at": now,
                    "collected_by": owner,
                    "trust": "observed",
                    "notes": "Artifact hashed locally on export.",
                }
            ],
        },
        "acceptances": [
            {
                "schema": "ovo.acceptance-record/1",
                "acceptance_id": f"acc-{contract_id}",
                "contract_id": contract_id,
                "trace_id": trace_id,
                "deliverable_id": "d1",
                "criterion": "Artifact exists and matches recorded SHA-256 digest",
                "verdict": "PASS",
                "evidence_refs": ["e1"],
                "checked_by": owner,
                "checked_at": now,
                "notes": "Local hash check only; not business acceptance.",
            }
        ],
        "escalations": [],
    }
    bundle_bytes = json.dumps(bundle_doc, ensure_ascii=False, indent=2).encode("utf-8")
    _atomic_write_bytes(root / "bundle.json", bundle_bytes, overwrite=overwrite)
    _atomic_write_bytes(root / "contract.json", json.dumps(contract_doc, ensure_ascii=False, indent=2).encode("utf-8"), overwrite=overwrite)
    _atomic_write_bytes(root / "trace.jsonl", (json.dumps(step, ensure_ascii=False) + "\n").encode("utf-8"), overwrite=overwrite)
    replay_dir = root / "replay"
    replay_dir.mkdir(exist_ok=True)
    bundle_hash = "sha256:" + hashlib.sha256(bundle_bytes).hexdigest()
    _atomic_write_bytes(
        replay_dir / "manifest.json",
        json.dumps(
            {
                "schema": proof.REPLAY_SCHEMA,
                "contract_id": contract_id,
                "status": "AVAILABLE",
                "commands": [
                    {
                        "name": "validate",
                        "argv": ["python3", "-m", "ovo_acceptance", "bundle", "bundle.json"],
                    }
                ],
                "inputs": [{"ref": "bundle.json", "sha256": bundle_hash}],
                "missing": [],
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8"),
        overwrite=overwrite,
    )
    _atomic_write_bytes(
        root / "proof.json",
        json.dumps(
            {
                "schema": proof.PROOF_SCHEMA,
                "proof_id": f"proof-{contract_id}",
                "contract_id": contract_id,
                "product": prod,
                "generated_at": now,
                "environment": {"product_version": str(product_version), "runtime": "Python"},
                "artifacts": [
                    {
                        "artifact_id": artifact_id,
                        "path": rel,
                        "sha256": artifact_hash,
                        "classification": classification,
                    }
                ],
                "replay": {
                    "manifest": "replay/manifest.json",
                    "status": "AVAILABLE",
                    "missing": [],
                },
                "limitations": [limitation],
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8"),
        overwrite=overwrite,
    )
    _atomic_write_bytes(
        root / "checks.json",
        json.dumps(
            {
                "schema": proof.CHECKS_SCHEMA,
                "contract_id": contract_id,
                "checks": [
                    {
                        "check_id": "c-artifact-exists",
                        "level": "P1",
                        "status": "PASS",
                        "claim": f"{prod} artifact exists and matches its recorded SHA-256 digest.",
                        "checker": {
                            "name": f"{prod}.contracts",
                            "version": str(product_version),
                            "independence": proof.EXECUTOR_OBSERVED,
                        },
                        "evidence_refs": ["e1"],
                        "scope": "artifact",
                        "reason": "",
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8"),
        overwrite=overwrite,
    )
    return root


__all__ = [
    "CAPABILITIES",
    "capability_descriptor",
    "delegated_state_for_task_status",
    "delegated_task_record",
    "export_artifact_proof_bundle",
    "normalize_task_status_and_evidence",
    "receipt_from_proof_bundle",
    "receipt_from_task_result",
    "resolve_evidence_hashes",
    "verify_product_c01_bundle",
]
