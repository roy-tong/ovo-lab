"""Pure event hash-chain validation with zero file or lock I/O."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def event_digest(event: Dict[str, Any]) -> str:
    body = {key: value for key, value in event.items() if key != "hash"}
    return "sha256:" + hashlib.sha256(canonical_bytes(body)).hexdigest()


def verify_event_chain(events: List[Dict[str, Any]], state: Optional[Dict[str, Any]] = None,
                       genesis_hash: str = "sha256:" + "0" * 64) -> Dict[str, Any]:
    findings: List[str] = []
    seen_ids = set()
    previous = genesis_hash
    for index, event in enumerate(events):
        label = "event %d" % index
        if not isinstance(event, dict):
            findings.append(label + " must be an object")
            continue
        if event.get("schema") != "ovo.task-event/1":
            findings.append(label + " schema must be ovo.task-event/1")
        event_id = event.get("event_id") or event.get("id")
        if event_id:
            if event_id in seen_ids:
                findings.append(label + " duplicate event_id")
            seen_ids.add(event_id)
        if event.get("seq") != index + 1:
            findings.append(label + " seq must be consecutive from 1")
        if event.get("prev_hash") != previous:
            findings.append(label + " prev_hash does not match the previous event")
        expected = event_digest(event)
        if event.get("hash") != expected:
            findings.append(label + " hash does not match canonical event body")
        if isinstance(event.get("hash"), str) and re.match(r"^sha256:[0-9a-f]{64}$", event["hash"]):
            previous = event["hash"]
    if state is not None:
        expected_tail = events[-1].get("hash") if events and isinstance(events[-1], dict) else genesis_hash
        if state.get("last_event_hash") != expected_tail:
            findings.append("state last_event_hash does not match the ledger tail")
    return {"status": "PASS" if not findings else "FAIL", "findings": findings,
            "events": len(events), "tail_hash": previous}
