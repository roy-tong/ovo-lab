#!/usr/bin/env python3
"""Generate deterministic Python reference vectors for ledger and execution-usage kernels."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from ovo_acceptance import execution_usage, ledger_events  # noqa: E402

TARGET = HERE / "extended-vectors.jsonl"


def make_events(count=4):
    events = []
    previous = ledger_events.verify_event_chain([])["tail_hash"]
    for index in range(count):
        row = {"schema": "ovo.task-event/1", "event_id": "ev-%d" % (index + 1), "seq": index + 1,
               "type": "task.created", "prev_hash": previous, "data": {"index": index}}
        row["hash"] = ledger_events.event_digest(row)
        previous = row["hash"]
        events.append(row)
    return events


def base_usage():
    return {
        "schema": "ovo.execution-usage/1", "product": "adovo", "task_id": "task-1",
        "input_tokens": 100, "output_tokens": 20, "retries": 0, "duration_seconds": 1.5,
        "human_minutes": 0, "financialized": False, "resources": {"cpu_seconds": 0.4},
    }


def cases():
    rows = []
    def add_ledger(name, events, state=None, genesis=None):
        payload = {"events": copy.deepcopy(events)}
        if state is not None: payload["state"] = copy.deepcopy(state)
        if genesis is not None: payload["genesis_hash"] = genesis
        result = ledger_events.verify_event_chain(payload["events"], payload.get("state"), payload.get("genesis_hash") or ("sha256:" + "0" * 64))
        rows.append({"kind": "ledger", "name": name, "input": payload, "output": result})

    base = make_events(5)
    add_ledger("valid-chain", base)
    add_ledger("valid-chain-with-state", base, {"last_event_hash": base[-1]["hash"]})
    add_ledger("empty-chain", [], {"last_event_hash": "sha256:" + "0" * 64})
    for i in range(20):
        events = copy.deepcopy(base)
        if i % 5 == 0:
            events[i % len(events)]["data"]["tampered"] = True
        elif i % 5 == 1:
            events[i % len(events)]["prev_hash"] = "sha256:" + "1" * 64
        elif i % 5 == 2:
            events[i % len(events)]["seq"] = i % 3
        elif i % 5 == 3:
            events[i % len(events)]["event_id"] = events[0]["event_id"]
        else:
            events[i % len(events)]["schema"] = "wrong/1"
        state = {"last_event_hash": "bad"} if i % 3 == 0 else None
        add_ledger(f"ledger-mutation-{i}", events, state)

    usage_base = base_usage()
    usage = [("valid", usage_base)]
    for field in ("schema", "product", "task_id"):
        d = copy.deepcopy(usage_base); d[field] = ""; usage.append((f"empty-{field}", d))
        d = copy.deepcopy(usage_base); del d[field]; usage.append((f"missing-{field}", d))
    for field in ("input_tokens", "output_tokens", "retries", "duration_seconds", "human_minutes"):
        for value in (-1, True, "bad", None):
            d = copy.deepcopy(usage_base); d[field] = value; usage.append((f"{field}-{value!r}", d))
    for value in (True, False):
        d = copy.deepcopy(usage_base); d["financialized"] = value; usage.append((f"financialized-{value}", d))
    for value in (-1, True, "x", None):
        d = copy.deepcopy(usage_base); d["resources"] = {"wall_seconds": value, "tokens": value}; usage.append((f"resource-{value!r}", d))
    d = copy.deepcopy(usage_base); d["resources"] = "bad"; usage.append(("resources-string", d))
    d = copy.deepcopy(usage_base); d["product"] = "   "; usage.append(("blank-product", d))
    while len(usage) < 40:
        d = copy.deepcopy(usage_base); d["product"] = "family"; d["retries"] = len(usage); usage.append((f"valid-extra-{len(usage)}", d))
    for name, doc in usage[:40]:
        result = {"status": "PASS" if not execution_usage.validate_execution_usage(doc) else "FAIL",
                  "errors": execution_usage.validate_execution_usage(doc)}
        rows.append({"kind": "usage", "name": name, "input": doc, "output": result})
    return rows


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    content = "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in cases()) + "\n"
    if args.check:
        actual = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if actual != content:
            print("extended-vectors.jsonl is stale", file=sys.stderr)
            return 1
        print(f"extended vectors match Python ({len(cases())} vectors)")
        return 0
    TARGET.write_text(content, encoding="utf-8")
    print(f"wrote {len(cases())} extended vectors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
