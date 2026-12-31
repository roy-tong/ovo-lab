# Divergences from the Python verifier

The Rust implementation (`ovo-verify-core`, native `ovo-verify` CLI and browser
`ovo-verify-wasm`) is measured against `ovo_acceptance` on every commit, not
assumed to match. `conformance/vectors.jsonl` holds 538 inputs with Python's
recorded answers (including CLI stdout, stderr and exit code); `cargo test`
replays all of them through the core and the binary, and
`scripts/three_way_conformance.py` executes Python, the Rust binary and the real
`.wasm` module in Node.js side by side on every vector.

**Python crashes are no longer accepted as vectors.** `generate.py` raises
`SystemExit` on any unexpected Python exception, and both `conformance.rs` and
`cli_conformance.rs` fail if a `python_error` key appears in `vectors.jsonl`.

## Resolved divergences (kept for audit history)

### Former §1: unknown acceptance verdict crashed Python (`AttributeError`)

Python `_deliverable_status` used to call `escalation.get("decision")` when
`escalation` was `None` for a verdict outside `PASS / NOT_APPLICABLE / FAIL /
UNPROVEN`. Python now maps `None` to a blocked decision (`escalation is None` ->
`blocked`), matching Rust's `_ => blocked` branch. The four formerly crashing
vectors now record normal Python `BLOCKED` results and match Rust byte for byte.

### Former §1b: unhashable `evidence_refs` entries crashed Python (`TypeError`)

`validate_acceptance_record` used `len(refs) != len(set(refs))`. Duplicate
detection now compares values in a list scan (matching `py_eq` / Rust
`has_duplicates`), so nested list entries report schema `TYPE` and
`UNKNOWN_EVIDENCE` findings instead of raising `TypeError`.

### Former §1c: `AcceptanceError` mis-recorded as Python crash in `generate.py`

`validate-not-json` and `bundle-missing-file` were recorded with `python_error`
because `generate.py` called private `_cmd_*` helpers without `cli.main`'s
`AcceptanceError` / `OSError` wrapper. Both Python `main` and Rust `main` already
printed `ERROR: ...` to stderr and exited 2. `generate.py` now applies that exact
`main` wrapper and records `stderr`, which `cli_conformance.rs` compares.

### Former §3: timestamp fraction parsing differed across Python versions

`datetime.fromisoformat` accepted 3 or 6 fraction digits on Python 3.9/3.10 and
any count on 3.11+, which made `TIME_ORDER` checks depend on the host interpreter
version. `_parse_instant` now explicitly gates fraction digit length to 0, 3 or 6
on every Python version — identical to `datetime.rs` `parse_instant`. Verified
identical outputs on Python 3.9.6, 3.12.16 and 3.13.18.

## Remaining intentional non-protocol differences

### 1. JSON syntax-error wording inside messages

Malformed JSON produces `INVALID_JSON` (or `INVALID_TRACE` for trace lines). Both
implementations emit the same `code`, `path`, order and packager wording; only the
JSON parser's own sentence differs (CPython `json` vs `serde_json`).

`normalise.rs`, `generate.py` and `scripts/three_way_conformance.py` replace only
the parser half of such messages with `<parse-error>` and compare every byte of
packager wording, finding order, codes and paths. Exit-2 stderr `ERROR:` lines
follow the same rule.

### 2. Paths in `INVALID_JSON` findings: absolute on disk, relative in memory

`proof.py` and Rust `FsSource` report `str(path)` for a file that cannot be read,
which is absolute on a real filesystem. In-memory verification (`MemSource`,
browser WASM `verify_proof_json`) names paths relative to the bundle root.
`generate.py` and the three-way gate strip the temporary bundle root prefix from
on-disk runs; the `receipt-chain` extension findings use fixed relative paths and
fixed messages and never embed absolute filesystem paths.

### 3. Trace `read_text` OS error text

For unreadable `trace.jsonl`, Python surfaces `[Errno 2] ...` from `read_text`;
Rust reproduces that packager text verbatim. The three-way gate compares this text
without `<parse-error>` replacement (`_ours(message)` rule in `normalise.rs`).

## Buyer contract lock and receipt-chain boundary

`ovo_acceptance/receipt_chain.py` and `verifier-rs/.../proof_chain.rs` verify:

1. Buyer Ed25519 signature over `artifacts/contract-lock.json` bound to the
   canonical SHA-256 of `contract.json`.
2. Chain binding (`lock_sha256`), consecutive `seq` and `prev_hash` linkage from
   the lock digest, per-receipt `receipt_hash` integrity.
3. Presence and byte-exact `sha256` of every receipt `payload_path` file inside
   the bundle (via `_safe_path` / `BundleSource::resolve` containment checks).
4. Agreement with `evidence_ledger` `source_hash` when `source_ref` matches.
5. Buyer closing `seal`: same public key as the contract lock, valid Ed25519
   signature, `receipt_count` and `head_hash` commitments — so dropping failed
   task receipts or appending receipts after closing breaks verification.

**Trust anchor boundary:** without external key pinning (`trusted_keys=None`),
verification proves internal self-consistency of signatures and hashes. A
vendor who replaces both lock and chain with its own key passes self-consistency.
Buyers therefore pin their own public key out of band via
`validate_proof_bundle(dir, trusted_keys=[BUYER_PUBKEY])`,
`python3 -m ovo_acceptance chain verify DIR --trusted-key HEX`, or verify the
bundle's `lock_sha256` against the buyer-retained `contract-lock.json` before
sealing (`chain seal` performs that check automatically when
`--expect-lock-sha256` is given). Offline verification never reads the wall clock
and makes no RFC 3161 timestamp authority claim.
