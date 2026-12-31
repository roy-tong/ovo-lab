#!/usr/bin/env python3
"""Record Python verifier semantics as conformance vectors.

The Rust port is only allowed to be wrong in ways this file would catch. It
runs the Python implementation over a base set of valid documents plus one
systematic mutation of each, and writes every (input, Python answer) pair to
`vectors.jsonl`. `cargo test` then replays the same inputs through the Rust
core and the Rust CLI and asserts the answer is identical:

  * `result`   — the `--json` document, byte-exact after parsing
  * `stdout`   — the human-readable output, byte-exact
  * `exit`     — the process exit code

Running with `--check` regenerates in memory and fails if the committed file
no longer matches, which is how a change to `model.py` or `proof.py` is
detected before it ships as a silent divergence.

    python3 conformance/generate.py            # rewrite vectors.jsonl
    python3 conformance/generate.py --check    # fail if it is stale
    python3 conformance/generate.py --coverage # list error codes hit/unhit
"""

from __future__ import annotations

import argparse
import base64
import copy
import io
import json
import os
import re
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
VECTORS = HERE / "vectors.jsonl"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from ovo_acceptance import model, proof, receipt_chain  # noqa: E402

# Per base document budgets. Enough to exercise every field the walker visits,
# small enough that the committed file stays reviewable.
DOC_BUDGET = 20
BUNDLE_BUDGET = 70
PROOF_BUDGET = 40


# --------------------------------------------------------------------------
# mutation engine
# --------------------------------------------------------------------------

def locations(value, prefix=(), depth=0):
    """Every addressable position inside a document, breadth first."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield prefix + (key,)
            if depth < 3:
                yield from locations(item, prefix + (key,), depth + 1)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield prefix + (index,)
            if depth < 3:
                yield from locations(item, prefix + (index,), depth + 1)


REPLACEMENTS = (None, "", "x", 0, 1.0, [], {})
_DELETE = object()

# Values that stay type-correct but are wrong in a way only a second field can
# contradict: ordering, windows and hash-before-bytes rules all need these
# because an empty string fails the format guard first and hides the rule.
TIMESTAMP_EARLY = "1999-01-01T00:00:00+00:00"
TIMESTAMP_LATE = "9999-12-31T23:59:59+00:00"
ZERO_HASH = "sha256:" + "0" * 64
UNKNOWN_KEY = "__unknown_field__"


def _rewrite(document, address, replacement=_DELETE):
    clone = copy.deepcopy(document)
    cursor = clone
    for step in address[:-1]:
        cursor = cursor[step]
    last = address[-1]
    if replacement is _DELETE:
        del cursor[last]
    else:
        cursor[last] = copy.deepcopy(replacement)
    return clone


def mutations(document, budget):
    """A deterministic, address-ordered sample of single-point breakages."""
    addresses = list(locations(document))
    if not addresses:
        return []
    produced = []
    # Every address gets its most damaging mutation first; the remaining
    # replacement kinds fill the budget round-robin so the sample stays spread
    # across the whole document instead of exhausting its first fields.
    for address in addresses:
        produced.append(("delete:" + _label(address), _rewrite(document, address)))
    for replacement in REPLACEMENTS:
        for address in addresses:
            produced.append((_label(address) + "=" + json.dumps(replacement, ensure_ascii=False),
                             _rewrite(document, address, replacement)))
    for address in addresses:
        if not isinstance(_read(document, address), str):
            continue
        for replacement in (TIMESTAMP_EARLY, TIMESTAMP_LATE, ZERO_HASH):
            produced.append((_label(address) + "=" + replacement.replace(":", ""),
                             _rewrite(document, address, replacement)))
    for address in addresses:
        if isinstance(_read(document, address), dict):
            produced.append(("unknown-key:" + _label(address),
                             _rewrite(document, address + (UNKNOWN_KEY,), 1)))
    if len(produced) <= budget:
        return produced
    stride = len(produced) / float(budget)
    return [produced[int(index * stride)] for index in range(budget)]


def _read(document, address):
    cursor = document
    for step in address:
        cursor = cursor[step]
    return cursor


def _label(address):
    text = ""
    for step in address:
        if isinstance(step, int):
            text += "[%d]" % step
        elif text:
            text += "." + step
        else:
            text = step
    return text


# --------------------------------------------------------------------------
# running the Python CLI in isolation
# --------------------------------------------------------------------------

def _run_python(command, args, files, root):
    """Run the Python CLI with `root` as cwd and relative arguments.

    Returns `(exit_code, stdout, stderr, error)`. `AcceptanceError` and `OSError`
    follow `ovo_acceptance.cli.main` (`ERROR: ...` on stderr, exit code 2).
    Any other Python exception is recorded in `error` and fails conformance.
    """
    import ovo_acceptance.cli as cli

    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    previous = os.getcwd()
    buffer = io.StringIO()
    err_buffer = io.StringIO()
    exit_code = 0
    error = None
    os.chdir(root)
    try:
        with redirect_stdout(buffer), redirect_stderr(err_buffer):
            try:
                if command == "validate":
                    parsed = argparse.Namespace(
                        file=args[0],
                        kind=_kind_of(args),
                        json="--json" in args,
                    )
                    exit_code = cli._cmd_validate(parsed)
                elif command == "bundle":
                    parsed = argparse.Namespace(
                        path=args[0],
                        json="--json" in args,
                    )
                    exit_code = cli._cmd_bundle(parsed)
                elif command == "proof":
                    parsed = argparse.Namespace(
                        path=args[0],
                        json="--json" in args,
                    )
                    exit_code = cli._cmd_proof(parsed)
                else:
                    raise SystemExit("unknown command %r" % command)
            except model.AcceptanceError as exc:
                err_buffer.write("ERROR: %s\n" % exc)
                exit_code = 2
            except OSError as exc:
                err_buffer.write("ERROR: %s\n" % exc)
                exit_code = 2
            except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
                error = "%s: %s" % (type(exc).__name__, exc)
    finally:
        os.chdir(previous)
    return exit_code, buffer.getvalue(), err_buffer.getvalue(), error


def _kind_of(args):
    for index, value in enumerate(args):
        if value == "--kind":
            return args[index + 1]
        if value.startswith("--kind="):
            return value.split("=", 1)[1]
    return None


def _vector(name, command, args, files):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        exit_plain, stdout_plain, stderr_plain, error = _run_python(command, args, files, root)
        if error:
            raise SystemExit("Python verifier crashed on vector %s: %s" % (name, error))
        exit_json, stdout_json, stderr_json, error = _run_python(command, args + ["--json"], {}, root)
    if error:
        raise SystemExit("%s: JSON mode crashed after plain mode succeeded: %s"
                         % (name, error))
    if exit_plain != exit_json:
        raise SystemExit("%s: exit code differs between output modes" % name)
    # Python runs the verification against the real filesystem, so any finding
    # that echoes a file it could not read carries the temporary directory.
    # The Rust core runs the same verification against an in-memory file map,
    # where such a path is relative to the bundle root; strip the root here so
    # both sides name the same file.
    #
    # Two prefixes, longest first: `_safe_path` resolves through symlinks, so on
    # macOS a finding names `/private/var/...` while `mkdtemp` returned
    # `/var/...`. Stripping only the shorter one leaves a stray `/private` glued
    # to the relative path.
    prefixes = {os.path.realpath(str(root)) + os.sep, str(root) + os.sep}
    for prefix in sorted(prefixes, key=len, reverse=True):
        stdout_plain = stdout_plain.replace(prefix, "")
        stdout_json = stdout_json.replace(prefix, "")
        stderr_plain = stderr_plain.replace(prefix, "")
        stderr_json = stderr_json.replace(prefix, "")
    result = None
    if stdout_json.strip():
        result = json.loads(stdout_json)
        _erase_parser_text(result)
    stdout_plain = _erase_parser_text_in_text(stdout_plain)
    stderr_plain = _erase_parser_text_in_text(stderr_plain)
    record = {
        "name": name,
        "command": command,
        "args": list(args),
        "files": files,
        "exit": exit_plain,
        "result": result,
        "stdout": stdout_plain,
    }
    if stderr_plain or stderr_json:
        record["stderr"] = stderr_plain
        record["stderr_json"] = stderr_json
    return record


# The wording of a JSON syntax error belongs to the parser, not to the
# protocol: CPython says "Expecting value: line 1 column 1 (char 0)" where
# serde says "expected value at line 1 column 1". Both implementations
# normalise the parser's half of the message to this placeholder, so the vector
# still pins the code, path, order and the packager's own wording.
PARSE_PLACEHOLDER = "<parse-error>"
_PARSER_CODES = ("INVALID_JSON", "INVALID_TRACE")


def _ours(message):
    """Whether a trace message is the packager's rather than the parser's.

    `proof.py` reports `str(exc)` for every trace failure, so the message there
    is the operating system's error, our own "line N is not an object", or the
    JSON parser's exception. Only the last one is replaced.
    """
    return message.startswith("[Errno ") or re.fullmatch(r"line \d+ is not an object", message)


def _replaced(code, message):
    if code not in _PARSER_CODES:
        return None
    if "is not valid JSON: " in message:
        head, _ = message.split("is not valid JSON: ", 1)
        return head + "is not valid JSON: " + PARSE_PLACEHOLDER
    if code == "INVALID_TRACE" and not _ours(message):
        return PARSE_PLACEHOLDER
    return None


def _erase_parser_text(value):
    if isinstance(value, dict):
        replacement = _replaced(str(value.get("code") or ""), str(value.get("message") or ""))
        if replacement is not None:
            value["message"] = replacement
        for item in value.values():
            _erase_parser_text(item)
    elif isinstance(value, list):
        for item in value:
            _erase_parser_text(item)


def _erase_parser_text_in_text(text):
    """Apply the same rule to the printed findings in `stdout`."""
    out = []
    for line in text.split("\n"):
        if "is not valid JSON: " in line:
            head, _ = line.split("is not valid JSON: ", 1)
            line = head + "is not valid JSON: " + PARSE_PLACEHOLDER
        marker = "[INVALID_TRACE] trace.jsonl: "
        if marker in line:
            head, message = line.split(marker, 1)
            if not _ours(message):
                line = head + marker + PARSE_PLACEHOLDER
        out.append(line)
    return "\n".join(out)


# --------------------------------------------------------------------------
# base fixtures
# --------------------------------------------------------------------------

def base_documents():
    """Every example document in the repo, addressed by its detected kind."""
    for path in sorted((ROOT / "examples").glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        kind = model.detect_kind(document)
        if kind:
            yield path.name, kind, document


def base_bundle():
    from test_acceptance import _valid_bundle
    return _valid_bundle()


def base_proof_bundle():
    """The happy-path proof bundle from tests/test_proof.py, as a file map."""
    from test_acceptance import CONTRACT_ID, T, _valid_bundle

    bundle = _valid_bundle()
    artifact = "decision brief\n"
    digest = "sha256:" + __import__("hashlib").sha256(
        artifact.encode("utf-8")).hexdigest()
    replay = {
        "schema": proof.REPLAY_SCHEMA,
        "contract_id": CONTRACT_ID,
        "status": "AVAILABLE",
        "commands": [{"name": "validate",
                      "argv": ["python3", "-m", "ovo_acceptance", "bundle", "bundle.json"]}],
        "inputs": [{"ref": "bundle.json", "sha256": "sha256:" + "b" * 64}],
        "missing": [],
    }
    checks = {
        "schema": proof.CHECKS_SCHEMA,
        "contract_id": CONTRACT_ID,
        "checks": [_check("c1", "P1", "PASS")],
    }
    manifest = {
        "schema": proof.PROOF_SCHEMA,
        "proof_id": "proof-001",
        "contract_id": CONTRACT_ID,
        "product": "askovo",
        "generated_at": T,
        "environment": {
            "product_version": "2.20.3",
            "runtime": "Python 3.9",
            "platform": "test",
        },
        "artifacts": [{
            "artifact_id": "brief",
            "path": "artifacts/brief.md",
            "sha256": digest,
            "classification": "synthetic",
        }],
        "replay": {
            "manifest": "replay/manifest.json",
            "status": "AVAILABLE",
            "missing": [],
        },
        "limitations": ["synthetic example"],
    }
    return {
        "bundle.json": _dump(bundle),
        "contract.json": _dump(bundle["task_contract"]),
        "trace.jsonl": "".join(json.dumps(step) + "\n"
                               for step in bundle["execution_trace"]["steps"]),
        "checks.json": _dump(checks),
        "proof.json": _dump(manifest),
        "replay/manifest.json": _dump(replay),
        "artifacts/brief.md": artifact,
    }


def _check(check_id, level, status):
    independence = {
        "P0": proof.EXECUTOR_OBSERVED,
        "P1": proof.EXECUTOR_OBSERVED,
        "P2": proof.INDEPENDENT_STATE,
        "P3": proof.INDEPENDENT_VALIDATOR,
        "P4": proof.EXTERNAL_OBSERVATION,
    }[level]
    return {
        "check_id": check_id,
        "level": level,
        "status": status,
        "claim": "one bounded claim",
        "checker": {"name": "test-checker", "version": "1",
                    "independence": independence},
        "evidence_refs": ["e1"] if status in ("PASS", "FAIL") else [],
        "scope": "this fixture only",
        "reason": "not available" if status not in ("PASS", "FAIL") else "",
        "valid_until": None,
    }


def _dump(value):
    # Compact on purpose: the vectors are replayed by parsing, never by text,
    # and this file is 636 documents long.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"


# --------------------------------------------------------------------------
# the vector set
# --------------------------------------------------------------------------

def build_vectors():
    vectors = []

    for filename, kind, document in base_documents():
        name = "doc-%s-valid" % kind.replace("_", "-")
        vectors.append(_vector(name, "validate",
                              [filename, "--kind", kind],
                              {filename: _dump(document)}))
        for index, (label, mutated) in enumerate(mutations(document, DOC_BUDGET)):
            if not isinstance(mutated, dict):
                continue
            case = "doc-%s-%02d-%s" % (kind.replace("_", "-"), index,
                                       _slug(label))
            vectors.append(_vector(case, "validate",
                                   [filename, "--kind", kind],
                                   {filename: _dump(mutated)}))

    task_state_file = "valid-task-state.json"
    task_state = json.loads((ROOT / "examples" / task_state_file).read_text(encoding="utf-8"))
    task_state["runs"].append(dict(task_state["runs"][0]))
    vectors.append(_vector("doc-task-state-duplicate-run-and-attempt", "validate",
                          [task_state_file], {task_state_file: _dump(task_state)}))

    bundle = base_bundle()
    files = {"bundle.json": _dump(bundle)}
    vectors.append(_vector("bundle-valid", "bundle", ["bundle.json"], files))
    vectors.append(_vector("bundle-valid-dir", "bundle", ["."], files))
    for index, (label, mutated) in enumerate(mutations(bundle, BUNDLE_BUDGET)):
        if not isinstance(mutated, dict):
            continue
        case = "bundle-%02d-%s" % (index, _slug(label))
        vectors.append(_vector(case, "bundle", ["bundle.json"],
                               {"bundle.json": _dump(mutated)}))

    base = base_proof_bundle()
    vectors.append(_vector("proof-valid", "proof", ["."], base))
    bundle_document = json.loads(base["bundle.json"])
    for index, (label, mutated) in enumerate(mutations(bundle_document, PROOF_BUDGET)):
        if not isinstance(mutated, dict):
            continue
        case = "proof-bundle-%02d-%s" % (index, _slug(label))
        files = dict(base)
        files["bundle.json"] = _dump(mutated)
        vectors.append(_vector(case, "proof", ["."], files))

    proof_document = json.loads(base["proof.json"])
    for index, (label, mutated) in enumerate(mutations(proof_document, PROOF_BUDGET)):
        if not isinstance(mutated, dict):
            continue
        case = "proof-manifest-%02d-%s" % (index, _slug(label))
        files = dict(base)
        files["proof.json"] = _dump(mutated)
        vectors.append(_vector(case, "proof", ["."], files))

    checks_document = json.loads(base["checks.json"])
    for index, (label, mutated) in enumerate(mutations(checks_document, PROOF_BUDGET)):
        if not isinstance(mutated, dict):
            continue
        case = "proof-checks-%02d-%s" % (index, _slug(label))
        files = dict(base)
        files["checks.json"] = _dump(mutated)
        vectors.append(_vector(case, "proof", ["."], files))

    replay_document = json.loads(base["replay/manifest.json"])
    for index, (label, mutated) in enumerate(mutations(replay_document, PROOF_BUDGET)):
        if not isinstance(mutated, dict):
            continue
        case = "proof-replay-%02d-%s" % (index, _slug(label))
        files = dict(base)
        files["replay/manifest.json"] = _dump(mutated)
        vectors.append(_vector(case, "proof", ["."], files))

    for name, files in file_mutations("proof", "proof", ["."], base):
        vectors.append(_vector(name, "proof", ["."], files))

    # The five check states are the heart of the product, and random mutation
    # only ever reaches one of them: flipping the single check's status is what
    # separates BLOCKED (UNCHECKED), FAIL, INDETERMINATE and EXPIRED.
    for status in proof.STATUSES:
        files = dict(base)
        checks_document = json.loads(base["checks.json"])
        checks_document["checks"][0]["status"] = status
        # Anything short of PASS has to say why, or REASON_REQUIRED fails the
        # contract before the status is ever considered.
        if status != "PASS":
            checks_document["checks"][0]["reason"] = "the artifact was not accepted"
        files["checks.json"] = _dump(checks_document)
        vectors.append(_vector("proof-check-" + status.lower(), "proof", ["."], files))

    for name, command, args, files in targeted_vectors():
        vectors.append(_vector(name, command, args, files))

    for name, chain_files in _chain_vector_cases():
        vectors.append(_vector(name, "proof", ["."], chain_files))

    return vectors



_CHAIN_BUYER_SEED = "11" * 32
_CHAIN_ATTACKER_SEED = "22" * 32


def _strip_artifacts_for_path(files, rel):
    out = dict(files)
    doc = json.loads(out["proof.json"])
    doc["artifacts"] = [a for a in doc.get("artifacts") or [] if not (isinstance(a, dict) and a.get("path") == rel)]
    out["proof.json"] = _dump(doc)
    return out


def _chain_base_sealed():
    base = base_proof_bundle()
    raw_a = "order_id,amount,currency\nO-1,1999,USD\n"
    raw_b = "order_id,amount,currency\nO-2,4500,USD\n"
    base["inputs/bill-a.csv"] = raw_a
    base["inputs/bill-b.csv"] = raw_b

    bundle_doc = json.loads(base["bundle.json"])
    template_entry = copy.deepcopy(bundle_doc["evidence_ledger"]["entries"][0])
    for ev_id, rel, raw in (
        ("ev-bill-a", "inputs/bill-a.csv", raw_a),
        ("ev-bill-b", "inputs/bill-b.csv", raw_b),
    ):
        entry = copy.deepcopy(template_entry)
        entry["evidence_id"] = ev_id
        entry["source_ref"] = rel
        entry["source_hash"] = receipt_chain.sha256_digest(raw.encode("utf-8"))
        bundle_doc["evidence_ledger"]["entries"].append(entry)
    base["bundle.json"] = _dump(bundle_doc)

    contract = json.loads(base["contract.json"])
    lock = receipt_chain.create_contract_lock(
        contract, seed_hex=_CHAIN_BUYER_SEED, locked_by="buyer-cfo",
        locked_at="2026-12-20T00:00:00Z",
        terms={"budget_cap_minor": 100000, "baseline": "pre-campaign-28d"},
    )
    chain = receipt_chain.new_receipt_chain(lock)
    chain = receipt_chain.append_receipt(
        chain, kind="source_bill", ref_id="bill-a", payload_path="inputs/bill-a.csv",
        payload_bytes=raw_a.encode("utf-8"), recorded_at="2026-12-21T00:00:00Z", outcome="PASS",
    )
    chain = receipt_chain.append_receipt(
        chain, kind="task_outcome", ref_id="task-failed-2", payload_path="inputs/bill-b.csv",
        payload_bytes=raw_b.encode("utf-8"), recorded_at="2026-12-22T00:00:00Z", outcome="FAIL",
    )
    unsealed = copy.deepcopy(chain)
    chain = receipt_chain.seal_chain(chain, seed_hex=_CHAIN_BUYER_SEED)
    return base, lock, chain, unsealed


def _chain_vector_cases():
    base, lock, chain, unsealed = _chain_base_sealed()
    files = receipt_chain.attach_to_files(base, lock=lock, chain=chain)
    rows = [("chain-valid-sealed", files)]

    only_lock = _strip_artifacts_for_path(files, receipt_chain.CHAIN_REL)
    del only_lock[receipt_chain.CHAIN_REL]
    rows.append(("chain-lock-only-missing-chain", only_lock))

    only_chain = _strip_artifacts_for_path(files, receipt_chain.LOCK_REL)
    del only_chain[receipt_chain.LOCK_REL]
    rows.append(("chain-chain-only-missing-lock", only_chain))

    rows.append(("chain-unsealed-missing-seal", receipt_chain.attach_to_files(base, lock=lock, chain=unsealed)))

    c = copy.deepcopy(chain)
    c["receipts"] = c["receipts"][1:]
    rows.append(("chain-drop-first-receipt", receipt_chain.attach_to_files(base, lock=lock, chain=c)))

    c = copy.deepcopy(chain)
    c["receipts"] = c["receipts"][:1]
    rows.append(("chain-drop-tail-receipt", receipt_chain.attach_to_files(base, lock=lock, chain=c)))

    c = copy.deepcopy(chain)
    c["receipts"][1]["outcome"] = "PASS"
    rows.append(("chain-tamper-fail-to-pass", receipt_chain.attach_to_files(base, lock=lock, chain=c)))

    c = copy.deepcopy(chain)
    c["receipts"][0]["outcome"] = "FAIL"
    body0 = {k: v for k, v in c["receipts"][0].items() if k != "receipt_hash"}
    c["receipts"][0]["receipt_hash"] = receipt_chain.canonical_sha256(body0)
    rows.append(("chain-rehash-head-not-relink-tail", receipt_chain.attach_to_files(base, lock=lock, chain=c)))

    c = copy.deepcopy(chain)
    c["receipts"][0]["outcome"] = "FAIL"
    for idx in range(len(c["receipts"])):
        row = c["receipts"][idx]
        row["prev_hash"] = c["lock_sha256"] if idx == 0 else c["receipts"][idx - 1]["receipt_hash"]
        body = {k: v for k, v in row.items() if k != "receipt_hash"}
        row["receipt_hash"] = receipt_chain.canonical_sha256(body)
    rows.append(("chain-relink-whole-chain-keep-old-seal", receipt_chain.attach_to_files(base, lock=lock, chain=c)))

    # Attacker rebuilds the whole chain with own key and own seal, buyer lock unchanged.
    c_att = receipt_chain.new_receipt_chain(lock)
    c_att = receipt_chain.append_receipt(
        c_att, kind="task_outcome", ref_id="task-failed-2", payload_path="inputs/bill-b.csv",
        payload_bytes=base["inputs/bill-b.csv"].encode("utf-8"),
        recorded_at="2026-12-22T00:00:00Z", outcome="PASS",
    )
    c_att = receipt_chain.seal_chain(c_att, seed_hex=_CHAIN_ATTACKER_SEED)
    rows.append(("chain-attacker-chain-and-seal-against-buyer-lock", receipt_chain.attach_to_files(base, lock=lock, chain=c_att)))

    # Attacker substitutes BOTH lock and chain with own key (self-consistent without external pin).
    contract = json.loads(base["contract.json"])
    lock_att = receipt_chain.create_contract_lock(
        contract, seed_hex=_CHAIN_ATTACKER_SEED, locked_by="buyer-cfo",
        locked_at="2026-12-20T00:00:00Z", terms={"budget_cap_minor": 999999999},
    )
    c_att2 = receipt_chain.new_receipt_chain(lock_att)
    c_att2 = receipt_chain.append_receipt(
        c_att2, kind="task_outcome", ref_id="task-1", payload_path="inputs/bill-a.csv",
        payload_bytes=base["inputs/bill-a.csv"].encode("utf-8"),
        recorded_at="2026-12-21T00:00:00Z", outcome="PASS",
    )
    c_att2 = receipt_chain.seal_chain(c_att2, seed_hex=_CHAIN_ATTACKER_SEED)
    rows.append(("chain-self-consistent-attacker-key-default-unpinned", receipt_chain.attach_to_files(base, lock=lock_att, chain=c_att2)))

    # Tamper raw bill bytes while refreshing all manifest digests (only hash-chain payload check catches).
    tampered = dict(base)
    tampered["inputs/bill-a.csv"] = "order_id,amount,currency\nO-1,100,USD\n"
    rows.append(("chain-tamper-bill-bytes-refresh-manifest", receipt_chain.attach_to_files(tampered, lock=lock, chain=chain)))

    # Tamper raw bill bytes without refreshing manifest (base digest check + chain both catch).
    tampered2 = dict(files)
    tampered2["inputs/bill-a.csv"] = "order_id,amount,currency\nO-1,100,USD\n"
    rows.append(("chain-tamper-bill-bytes-stale-manifest", tampered2))

    # Delete raw bill file and remove its artifact entry (only receipt payload presence check catches).
    missing_payload = _strip_artifacts_for_path(files, "inputs/bill-a.csv")
    del missing_payload["inputs/bill-a.csv"]
    rows.append(("chain-missing-bill-file", missing_payload))

    # Replace contract.json and bundle.task_contract together (baseline/budget口径 swap after lock).
    swapped = dict(files)
    new_contract = json.loads(swapped["contract.json"])
    new_contract["goal"] = "vendor re-estimated baseline goal"
    swapped["contract.json"] = _dump(new_contract)
    new_bundle = json.loads(swapped["bundle.json"])
    new_bundle["task_contract"] = new_contract
    swapped["bundle.json"] = _dump(new_bundle)
    rows.append(("chain-contract-goal-swapped-after-lock", swapped))

    # Unlisted lock and chain in proof.artifacts.
    unlisted = _strip_artifacts_for_path(files, receipt_chain.LOCK_REL)
    unlisted = _strip_artifacts_for_path(unlisted, receipt_chain.CHAIN_REL)
    rows.append(("chain-files-not-listed-in-artifacts", unlisted))

    # Unsafe payload_path signed and sealed by the real buyer key.
    c = copy.deepcopy(unsealed)
    c = receipt_chain.append_receipt(
        c, kind="source_bill", ref_id="escape", payload_path="../outside.csv",
        payload_bytes=b"x", recorded_at="2026-12-23T00:00:00Z",
    )
    c = receipt_chain.seal_chain(c, seed_hex=_CHAIN_BUYER_SEED)
    rows.append(("chain-unsafe-payload-path", receipt_chain.attach_to_files(base, lock=lock, chain=c)))

    # Empty chain with buyer-signed seal over empty head (must fail RECEIPT_CHAIN_EMPTY).
    from ovo_acceptance import ed25519
    c = new_empty = receipt_chain.new_receipt_chain(lock)
    seal_body = {
        "kind": "chain-seal-v1",
        "lock_sha256": c["lock_sha256"],
        "receipt_count": 0,
        "head_hash": "",
        "signer_public_key": ed25519.public_key_hex(_CHAIN_BUYER_SEED),
    }
    seal_body["signature"] = ed25519.sign_hex(_CHAIN_BUYER_SEED, receipt_chain.canonical_bytes(seal_body))
    c["seal"] = seal_body
    rows.append(("chain-empty-chain-signed-seal", receipt_chain.attach_to_files(base, lock=lock, chain=c)))

    # Seal receipt_count signed wrong (valid buyer signature over wrong count).
    c = receipt_chain.new_receipt_chain(lock)
    for r in chain["receipts"]:
        c = receipt_chain.append_receipt(
            c, kind=r["kind"], ref_id=r["ref_id"], payload_path=r["payload_path"],
            payload_sha256=r["payload_sha256"], recorded_at=r["recorded_at"], outcome=r["outcome"],
        )
    bad_seal = {
        "kind": "chain-seal-v1",
        "lock_sha256": c["lock_sha256"],
        "receipt_count": 99,
        "head_hash": c["receipts"][-1]["receipt_hash"],
        "signer_public_key": ed25519.public_key_hex(_CHAIN_BUYER_SEED),
    }
    bad_seal["signature"] = ed25519.sign_hex(_CHAIN_BUYER_SEED, receipt_chain.canonical_bytes(bad_seal))
    c["seal"] = bad_seal
    rows.append(("chain-seal-wrong-count-valid-sig", receipt_chain.attach_to_files(base, lock=lock, chain=c)))

    # Non-canonical S in lock signature (malleability).
    c = copy.deepcopy(lock)
    sig_bytes = bytearray.fromhex(c["signature"])
    # Add curve order L (little endian) to S
    order_l = (1 << 252) + 27742317777372353535851937790883648493
    s_val = int.from_bytes(bytes(sig_bytes[32:]), "little")
    if s_val + order_l < (1 << 256):
        sig_bytes[32:] = (s_val + order_l).to_bytes(32, "little")
        c["signature"] = bytes(sig_bytes).hex()
        rows.append(("chain-lock-noncanonical-S", receipt_chain.attach_to_files(base, lock=c, chain=chain)))

    # Small-order public key in lock (identity point 01 00...00).
    c = copy.deepcopy(lock)
    c["signer_public_key"] = "01" + "00" * 31
    rows.append(("chain-lock-small-order-pubkey", receipt_chain.attach_to_files(base, lock=c, chain=chain)))

    # Seal by different buyer key (lock signer != seal signer).
    c2 = receipt_chain.seal_chain(unsealed, seed_hex=_CHAIN_ATTACKER_SEED)
    rows.append(("chain-seal-signed-by-other-key", receipt_chain.attach_to_files(base, lock=lock, chain=c2)))

    # Invalid JSON inside chain file while manifest digest refreshed.
    bad_json = dict(files)
    bad_json[receipt_chain.CHAIN_REL] = "{not-json\n"
    rows.append(("chain-invalid-chain-json-refreshed-manifest", receipt_chain.refresh_artifact_digests(bad_json)))

    return rows


def _slug(label):
    text = "".join(character if character.isalnum() or character in "-." else "_"
                   for character in label)
    return text[:60]


def file_mutations(prefix, command, args, files, budget=60):
    """Break the bundle as a directory: missing, malformed, tampered, reordered.

    Single-field mutations cannot reach these rules. A hash-mismatch needs the
    bytes to change while the record stays intact; a missing-file rule needs
    the file to be absent; a trace-order rule needs the trace to disagree with
    the bundle. Each is a real failure mode of a hand-assembled proof bundle.
    """
    produced = []
    for name in sorted(files):
        absent = dict(files)
        del absent[name]
        produced.append(("absent:" + _slug(name), absent))

        malformed = dict(files)
        malformed[name] = '{"schema": "truncated"\n'
        produced.append(("malformed:" + _slug(name), malformed))

        empty = dict(files)
        empty[name] = ""
        produced.append(("empty:" + _slug(name), empty))

    if "artifacts/brief.md" in files:
        tampered = dict(files)
        tampered["artifacts/brief.md"] = "tampered after the fact\n"
        produced.append(("artifact-bytes-changed", tampered))

    if "trace.jsonl" in files:
        lines = [line for line in files["trace.jsonl"].splitlines() if line.strip()]
        if len(lines) > 1:
            reversed_trace = dict(files)
            reversed_trace["trace.jsonl"] = "\n".join(reversed(lines)) + "\n"
            produced.append(("trace-reordered", reversed_trace))
        short = dict(files)
        short["trace.jsonl"] = lines[0] + "\n"
        produced.append(("trace-truncated", short))
        not_object = dict(files)
        not_object["trace.jsonl"] = "[1, 2, 3]\n"
        produced.append(("trace-not-an-object", not_object))

    if len(produced) <= budget:
        return [(_case(prefix, label), files)
                for label, files in produced]
    stride = len(produced) / float(budget)
    return [(_case(prefix, produced[int(index * stride)][0]),
             produced[int(index * stride)][1]) for index in range(budget)]


def _case(prefix, label):
    return "%s-file-%s" % (prefix, label)


# --------------------------------------------------------------------------
# targeted vectors
# --------------------------------------------------------------------------
#
# The mutation families above reach single-field rules. The rules that need two
# fields to disagree — or a specific *valid* value in one field so the second
# rule is not short-circuited by a format error — are written out here, one per
# rule, because those are exactly the rules a port gets subtly wrong.

def targeted_vectors():
    from test_acceptance import _unproven_bundle, _valid_bundle

    out = []

    def bundle_case(name, mutate, base=None):
        bundle = base() if base else _valid_bundle()
        mutate(bundle)
        out.append((name, "bundle", ["bundle.json"], {"bundle.json": _dump(bundle)}))

    def record(bundle):
        return bundle["acceptances"][0]

    bundle_case("bundle-unproven-escalated", lambda bundle: None,
                base=lambda: _unproven_bundle())
    bundle_case("bundle-unproven-no-action",
                lambda bundle: bundle["escalations"][0].update({"next_action": ""}),
                base=lambda: _unproven_bundle())
    bundle_case("bundle-duplicate-evidence",
                lambda bundle: bundle["evidence_ledger"]["entries"].append(
                    copy.deepcopy(bundle["evidence_ledger"]["entries"][0])))
    bundle_case("bundle-duplicate-acceptance",
                lambda bundle: bundle["acceptances"].append(
                    copy.deepcopy(bundle["acceptances"][0])))
    bundle_case("bundle-duplicate-ref",
                lambda bundle: record(bundle).update({"evidence_refs": ["e1", "e1"]}))
    bundle_case("bundle-unknown-evidence",
                lambda bundle: record(bundle).update({"evidence_refs": ["e404"]}))
    bundle_case("bundle-unknown-deliverable",
                lambda bundle: record(bundle).update({"deliverable_id": "d404"}))
    bundle_case("bundle-criterion-mismatch",
                lambda bundle: record(bundle).update({"criterion": "另一个判据"}))
    bundle_case("bundle-trace-mismatch",
                lambda bundle: record(bundle).update({"trace_id": "trace-other"}))
    bundle_case("bundle-fail-needs-note",
                lambda bundle: record(bundle).update({"verdict": "FAIL", "notes": ""}))
    bundle_case("bundle-na-needs-reason",
                lambda bundle: record(bundle).update(
                    {"verdict": "NOT_APPLICABLE", "evidence_refs": [], "notes": ""}))
    bundle_case("bundle-pass-without-evidence",
                lambda bundle: record(bundle).update({"evidence_refs": []}))
    bundle_case("bundle-unknown-verdict",
                lambda bundle: record(bundle).update({"verdict": "MADE_UP"}))
    bundle_case("bundle-unknown-field",
                lambda bundle: bundle.update({"unknown_section": 1}))
    bundle_case("bundle-step-dangling-link",
                lambda bundle: bundle["execution_trace"]["steps"][0].update(
                    {"retry_of": "s404"}))
    bundle_case("bundle-step-link-order",
                lambda bundle: bundle["execution_trace"]["steps"].append({
                    "step_id": "s2", "action": "record",
                    "started_at": "2026-11-22T10:02:00+08:00",
                    "ended_at": "2026-11-22T10:03:00+08:00",
                    "status": "ok", "retry_of": "s2"}))
    bundle_case("bundle-step-time-order",
                lambda bundle: bundle["execution_trace"]["steps"][0].update(
                    {"ended_at": "2026-11-22T09:00:00+08:00"}))
    # CPython 3.9 reads exactly three or six fractional digits; anything else is
    # not an instant, so the ordering rule must stay silent rather than fire.
    bundle_case("bundle-time-fraction-three-digits",
                lambda bundle: bundle["execution_trace"].update(
                    {"started_at": "2026-11-22T10:00:00.500+08:00",
                     "finished_at": "2026-11-22T09:00:00.500+08:00"}))
    bundle_case("bundle-time-fraction-one-digit",
                lambda bundle: bundle["execution_trace"].update(
                    {"started_at": "2026-11-22T10:00:00.5+08:00",
                     "finished_at": "2026-11-22T09:00:00.5+08:00"}))
    bundle_case("bundle-observation-no-context",
                lambda bundle: bundle["evidence_ledger"]["entries"].append(
                    _observation_entry(missing_context=True)))
    bundle_case("bundle-observation-single-case-repeat",
                lambda bundle: bundle["evidence_ledger"]["entries"].append(
                    _observation_entry(repeat_count=3, generalization="single_case")))
    bundle_case("bundle-observation-multi-context",
                lambda bundle: bundle["evidence_ledger"]["entries"].append(
                    _observation_entry(generalization="multi_context", repeat_count=1)))
    bundle_case("bundle-observation-trust",
                lambda bundle: bundle["evidence_ledger"]["entries"].append(
                    _observation_entry(trust="reported")))
    bundle_case("bundle-step-vendor-id",
                lambda bundle: bundle["execution_trace"]["steps"][0].update(
                    {"vendor": "acme"}))
    bundle_case("bundle-step-action-mismatch",
                lambda bundle: bundle["execution_trace"]["steps"].append({
                    "step_id": "s2", "action": "publish",
                    "started_at": "2026-11-22T10:02:00+08:00",
                    "ended_at": "2026-11-22T10:03:00+08:00",
                    "status": "ok", "retry_of": "s1"}))

    experiment = json.loads((ROOT / "examples" / "valid-experiment-contract.json")
                            .read_text(encoding="utf-8"))

    def experiment_case(name, mutate):
        document = copy.deepcopy(experiment)
        mutate(document)
        out.append((name, "validate", ["doc.json", "--kind", "experiment"],
                    {"doc.json": _dump(document)}))

    experiment_case("experiment-valid", lambda document: None)
    experiment_case("experiment-design-fingerprint",
                    lambda document: document["design"].update({"population": "另一个总体"}))
    experiment_case("experiment-minimum-sample",
                    lambda document: document["design"]["arms"][0].update(
                        {"planned_sample_size": 0}))
    experiment_case("experiment-unknown-arm",
                    lambda document: document["design"]["arms"].append(
                        {"arm_id": "control", "role": "control",
                         "description": "重复的对照组", "planned_sample_size": 10}))
    experiment_case("experiment-unknown-field",
                    lambda document: document.update({"not_in_the_contract": 1}))

    agent = json.loads((ROOT / "examples" / "agent-e2e-refusal.json")
                       .read_text(encoding="utf-8"))

    def agent_case(name, mutate):
        document = copy.deepcopy(agent)
        mutate(document)
        out.append((name, "validate", ["doc.json", "--kind", "agent_e2e"],
                    {"doc.json": _dump(document)}))

    agent_case("agent-e2e-valid", lambda document: None)

    def review_required(document):
        document.update({
            "outcome": "REVIEW_REQUIRED",
            "input_class": "real_authorized",
            "notes": "Delivery exists; named human acceptance is still pending.",
            "evidence": dict(document["evidence"],
                             deliverable_refs=["examples/brief.md"]),
            "human_review": dict(document["human_review"], accepted=False,
                                 reviewed_by=None, reviewed_at=None),
        })
        document["human_review"].pop("minutes")

    agent_case("agent-e2e-review-required", review_required)
    def review_without_deliverable(document):
        review_required(document)
        document["evidence"]["deliverable_refs"] = []

    agent_case("agent-e2e-review-required-without-deliverable", review_without_deliverable)
    def review_with_acceptance(document):
        review_required(document)
        document["human_review"]["accepted"] = True

    agent_case("agent-e2e-review-required-accepted", review_with_acceptance)
    def review_with_numeric_reviewer(document):
        review_required(document)
        document["human_review"]["reviewed_by"] = 0

    agent_case("agent-e2e-review-required-numeric-reviewer", review_with_numeric_reviewer)
    agent_case("agent-e2e-refusal-needs-minutes",
               lambda document: document["human_review"].pop("minutes"))
    agent_case("agent-e2e-incorrect-without-defect",
               lambda document: document.update({"outcome": "INCORRECT_DELIVERY",
                                                 "defect_ids": []}))
    def takeover_without_minutes(document):
        document["outcome"] = "HUMAN_TAKEOVER"
        document["human_review"]["minutes"] = 0

    agent_case("agent-e2e-takeover-needs-time", takeover_without_minutes)
    agent_case("agent-e2e-refusal-needs-reason",
               lambda document: document.update({"outcome": "JUSTIFIED_REFUSAL",
                                                 "notes": ""}))
    agent_case("agent-e2e-time-order",
               lambda document: document.update({"finished_at": "2026-11-22T09:00:00+08:00"}))
    agent_case("agent-e2e-real-success-synthetic",
               lambda document: document.update({"outcome": "REAL_SUCCESS"}))
    agent_case("agent-e2e-real-success-with-defects",
               lambda document: document.update({
                   "outcome": "REAL_SUCCESS",
                   "input_class": "real_authorized",
                   "external_result_observed": True,
                   "defect_ids": ["def-001"],
                   "evidence": dict(document["evidence"],
                                    deliverable_refs=["examples/brief.md"]),
                   "human_review": dict(document["human_review"], accepted=True),
               }))
    agent_case("agent-e2e-real-success-growovo",
               lambda document: document.update({
                   "product": "growovo",
                   "outcome": "REAL_SUCCESS",
                   "input_class": "real_authorized",
                   "external_result_observed": False,
                   "evidence": dict(document["evidence"],
                                    deliverable_refs=["examples/brief.md"]),
                   "human_review": dict(document["human_review"], accepted=True),
               }))
    agent_case("agent-e2e-real-success-null-review",
               lambda document: document.update({
                   "outcome": "REAL_SUCCESS",
                   "input_class": "real_authorized",
                   "evidence": dict(document["evidence"],
                                    deliverable_refs=["examples/brief.md"]),
                   "human_review": dict(document["human_review"], accepted=True,
                                        reviewed_by=None, reviewed_at=None),
               }))
    def real_success_without_acceptance(document):
        document.update({
            "outcome": "REAL_SUCCESS",
            "input_class": "real_authorized",
            "evidence": dict(document["evidence"],
                             deliverable_refs=["examples/brief.md"]),
        })
        document["human_review"].pop("accepted")

    agent_case("agent-e2e-real-success-without-acceptance", real_success_without_acceptance)
    agent_case("agent-e2e-reuse-needs-second-task",
               lambda document: document.update({"reuse_or_adoption_claim": True}))

    def document_case(name, kind, example, mutate):
        document = json.loads((ROOT / "examples" / example).read_text(encoding="utf-8"))
        mutate(document)
        out.append((name, "validate", ["doc.json", "--kind", kind],
                    {"doc.json": _dump(document)}))

    # Rules the mutation families cannot reach. Each needs two fields to
    # disagree, or a specific *valid* value in one field so the rule under test
    # is not pre-empted by a format error on another. A few of these produce two
    # findings at once — that is the Python behaviour, and the vector records it.
    document_case("receipt-business-outcome-needs-review", "result_receipt",
                  "valid-result-receipt.json",
                  lambda document: document.update(
                      {"verification_state": "verified_business_outcome",
                       "human_review": dict(document["human_review"],
                                            accepted=False)}))
    document_case("receipt-empty-review-object", "result_receipt",
                  "valid-result-receipt.json",
                  lambda document: document.update(
                      {"verification_state": "verified_business_outcome",
                       "human_review": {}}))
    document_case("delegated-task-authorization-state-conflict", "delegated_task",
                  "valid-delegated-task.json",
                  lambda document: document.update(
                      {"authorization_ref": "", "state": "ready"}))
    document_case("delegated-task-awaiting-authorization", "delegated_task",
                  "valid-delegated-task.json",
                  lambda document: document.update(
                      {"authorization_ref": "", "state": "awaiting_authorization"}))
    document_case("service-capability-maturity-without-evidence",
                  "service_capability", "valid-service-capability.json",
                  lambda document: document.update(
                      {"maturity": "production_proven", "evidence_refs": []}))
    document_case("task-result-decision-flag-conflict", "task_result",
                  "valid-task-result.json",
                  lambda document: document.update(
                      {"status": "waiting_external", "user_decision_required": True}))
    document_case("task-result-needs-decision", "task_result",
                  "valid-task-result.json",
                  lambda document: document.update(
                      {"status": "needs_decision", "user_decision_required": True}))
    document_case("task-result-completed-with-blocker", "task_result",
                  "valid-task-result.json",
                  lambda document: document.update({"status": "completed"}))
    document_case("task-result-partial-without-result", "task_result",
                  "valid-task-result.json",
                  lambda document: document.update(
                      {"status": "partial_result", "completed": [],
                       "evidence_refs": []}))
    document_case("task-result-unable-without-recovery", "task_result",
                  "valid-task-result.json",
                  lambda document: document.update(
                      {"status": "unable_to_complete", "next_actions": []}))

    def only_control_arm(document):
        document["design"]["arms"] = [document["design"]["arms"][0]]

    def single_arm_with_two(document):
        document["design"]["experiment_type"] = "single_arm"

    def unauthorized_external(document):
        document.update({"external_actions": True, "authorization_refs": []})

    def observation_without_value(document):
        document["observations"][0].update(
            {"value_number": None, "value_text": ""})

    def excluded_without_reason(document):
        document["observations"][0].update(
            {"eligible": False, "exclusion_reason": ""})

    def observation_before_registration(document):
        document["observations"][0].update(
            {"observed_at": "2026-11-01T00:00:00Z"})

    def decisive_without_evaluator(document):
        document["outcome"].update({"evaluated_by": "", "evaluated_at": ""})

    def unevaluated_with_causality(document):
        document["outcome"].update(
            {"status": "not_evaluated", "causality": "descriptive_association"})

    def causal_without_design(document):
        document["outcome"].update(
            {"status": "refutes_hypothesis", "causality": "causal_supported"})

    experiment_case("experiment-control-required", only_control_arm)
    experiment_case("experiment-single-arm-conflict", single_arm_with_two)
    experiment_case("experiment-external-action-unauthorized", unauthorized_external)
    experiment_case("experiment-observation-value-required", observation_without_value)
    experiment_case("experiment-exclusion-reason-required", excluded_without_reason)
    experiment_case("experiment-observation-before-registration",
                    observation_before_registration)
    experiment_case("experiment-outcome-review-required", decisive_without_evaluator)
    experiment_case("experiment-outcome-causality-conflict", unevaluated_with_causality)
    experiment_case("experiment-causal-design-insufficient", causal_without_design)

    # An unproven acceptance needs trigger unproven_evidence or
    # conflicting_evidence; failed_criterion is the wrong one for it.
    bundle_case("bundle-escalation-trigger",
                lambda bundle: bundle["escalations"][0].update(
                    {"trigger": "failed_criterion"}),
                base=lambda: _unproven_bundle())
    bundle_case("bundle-observation-generalization",
                lambda bundle: bundle["evidence_ledger"]["entries"].append(
                    _observation_entry(generalization="universal")))

    out.append(("validate-unknown-kind", "validate", ["doc.json", "--kind", "not_a_kind"],
                {"doc.json": _dump(experiment)}))
    out.append(("validate-undetectable", "validate", ["doc.json"],
                {"doc.json": _dump({"schema": "ovo.nothing/1"})}))
    out.append(("validate-not-json", "validate", ["doc.json"], {"doc.json": "{oops"}))
    out.append(("bundle-missing-file", "bundle", ["bundle.json"], {}))
    out.append(("proof-not-a-directory", "proof", ["bundle.json"],
                {"bundle.json": _dump(_valid_bundle())}))

    base = base_proof_bundle()

    def proof_case(name, mutate):
        files = dict(base)
        mutate(files)
        out.append((name, "proof", ["."], files))

    def edit(files, name, change):
        document = json.loads(files[name])
        change(document)
        files[name] = _dump(document)

    proof_case("proof-contract-projection-mismatch",
               lambda files: edit(files, "contract.json",
                                  lambda document: document.update({"extra": True})))
    proof_case("proof-replay-not-available",
               lambda files: (edit(files, "proof.json",
                                   lambda document: document["replay"].update(
                                       {"status": "UNAVAILABLE"})),
                              edit(files, "replay/manifest.json",
                                   lambda document: document.update(
                                       {"status": "UNAVAILABLE", "commands": []}))))
    proof_case("proof-replay-gap-required",
               lambda files: edit(files, "replay/manifest.json",
                                  lambda document: document.update(
                                      {"status": "UNAVAILABLE", "commands": [],
                                       "missing": []})))
    proof_case("proof-replay-input-missing",
               lambda files: (edit(files, "proof.json",
                                   lambda document: document["replay"].update(
                                       {"missing": ["artifact-x"]})),
                              edit(files, "replay/manifest.json",
                                   lambda document: document.update(
                                       {"missing": ["artifact-x"]}))))
    proof_case("proof-replay-gap-mismatch",
               lambda files: edit(files, "proof.json",
                                  lambda document: document["replay"].update(
                                      {"missing": ["artifact-x"]})))
    proof_case("proof-check-reason-required",
               lambda files: edit(files, "checks.json",
                                  lambda document: document["checks"][0].update(
                                      {"status": "UNCHECKED", "evidence_refs": [],
                                       "reason": ""})))
    proof_case("proof-check-independence",
               lambda files: edit(files, "checks.json",
                                  lambda document: document["checks"][0].update(
                                      {"level": "P3"})))
    proof_case("proof-check-duplicate-id",
               lambda files: edit(files, "checks.json",
                                  lambda document: document["checks"].append(
                                      copy.deepcopy(document["checks"][0]))))
    proof_case("proof-check-fail-without-evidence",
               lambda files: edit(files, "checks.json",
                                  lambda document: document["checks"][0].update(
                                      {"status": "FAIL", "evidence_refs": []})))
    proof_case("proof-artifact-unsafe-path",
               lambda files: edit(files, "proof.json",
                                  lambda document: document["artifacts"][0].update(
                                      {"path": "../escape.md"})))
    proof_case("proof-artifact-absolute-path",
               lambda files: edit(files, "proof.json",
                                  lambda document: document["artifacts"][0].update(
                                      {"path": "/etc/hosts"})))
    proof_case("proof-artifact-hash-format",
               lambda files: edit(files, "proof.json",
                                  lambda document: document["artifacts"][0].update(
                                      {"sha256": "sha256:NOTHEX"})))

    return out


def _observation_entry(missing_context=False, repeat_count=1,
                       generalization="single_case", trust="observed"):
    entry = {
        "evidence_id": "e3",
        "kind": "observation",
        "source_ref": "store/obs-003.json",
        "source_hash": "sha256:" + "a" * 64,
        "observed_at": "2026-11-22T10:00:00+08:00",
        "collected_by": "roy",
        "trust": trust,
        "generalization": generalization,
        "repeat_count": repeat_count,
    }
    if not missing_context:
        entry["context"] = {
            "product_version": "2.20.3",
            "account_permission": "admin",
            "platform": "web",
            "region": "CN",
        }
    return entry



# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------

def _serialise(vectors):
    lines = []
    for vector in vectors:
        lines.append(json.dumps(vector, ensure_ascii=False, sort_keys=True))
    return "\n".join(lines) + "\n"


def _codes(vectors):
    seen = set()
    for vector in vectors:
        for error in _all_errors(vector.get("result")):
            seen.add(error.get("code"))
    return seen


def _all_errors(value):
    if isinstance(value, dict):
        if isinstance(value.get("code"), str) and "path" in value:
            yield value
        for item in value.values():
            yield from _all_errors(item)
    elif isinstance(value, list):
        for item in value:
            yield from _all_errors(item)


def _source_codes():
    """Error codes the Python verifier can emit, read from its syntax tree.

    A code is a string passed as the first argument of `_error()`, or a string
    bound to a variable named `code` and passed on. Everything else in these
    modules that happens to be ALL CAPS — verdicts, statuses, outcomes — is a
    value being compared, not a code being raised.
    """
    import ast

    codes = set()
    for module in (model, proof):
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        aliases = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "code":
                        for inner in ast.walk(node.value):
                            if isinstance(inner, ast.Constant) \
                                    and isinstance(inner.value, str):
                                aliases.add(inner.value)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            name = getattr(function, "id", None) or getattr(function, "attr", None)
            if name != "_error" or not node.args:
                continue
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                codes.add(first.value)
            elif isinstance(first, ast.BinOp) and isinstance(first.left, ast.Constant):
                codes.add(str(first.left.value) + "...")
            elif isinstance(first, ast.Name):
                codes.update(aliases)
    return codes



def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="fail instead of writing when vectors.jsonl is stale")
    parser.add_argument("--coverage", action="store_true",
                        help="report which error codes the vectors exercise")
    options = parser.parse_args(argv)

    vectors = build_vectors()
    text = _serialise(vectors)

    if options.check:
        current = VECTORS.read_text(encoding="utf-8") if VECTORS.exists() else ""
        if current != text:
            print("vectors.jsonl is stale: run python3 conformance/generate.py",
                  file=sys.stderr)
            return 1
        print("vectors.jsonl matches the Python verifier (%d vectors)" % len(vectors))
        return 0

    if options.coverage:
        hit = _codes(vectors)
        source = _source_codes()
        print("vectors: %d" % len(vectors))
        print("codes hit: %d / %d" % (len(hit & source), len(source)))
        missing = sorted(source - hit)
        if missing:
            print("not exercised:")
            for code in missing:
                print("  " + code)
        unexpected = sorted(hit - source)
        if unexpected:
            print("codes with no literal _error() call (composed or raised "
                  "elsewhere):")
            for code in unexpected:
                print("  " + code)
        return 0

    VECTORS.write_text(text, encoding="utf-8")
    print("wrote %s (%d vectors, %d bytes)"
          % (VECTORS.relative_to(ROOT), len(vectors), len(text.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
