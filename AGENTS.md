# ovo-lab contributor instructions

This repository is the shared acceptance layer for OVO Lab. It is not a product UI and does not own any product's business vocabulary.

## Read first

- `README.md` for the external entry, install path and command split.
- `contracts/` for the JSON Schemas. `contracts/family-schemas.json` is the registry of every schema URI used in this repository and the product repositories.
- `ovo_acceptance/` for validation, bundles, proof, publish, cases and adapters.
- `ovo_content/` for platform rules, content artifacts and deck review.
- `ovo_eval/` for the development-time evaluation engine. It does not run in any product's production path.

## Rules

- A new schema URI must be registered in `contracts/family-schemas.json`; `tests/test_schema_registry_coverage.py` compares the registry with the source.
- Keep the five verdicts separate: `PASS`, `FAIL`, `UNCHECKED`, `INDETERMINATE`, `EXPIRED`. Never turn "not checked" into "passed" or "cannot determine" into "failed".
- `validate` accepts one record. `bundle` accepts a bundle file or a directory. `proof` accepts only a Proof Bundle directory with the six-part layout. Do not route bundle files through `validate`.
- `publish` must not copy raw inputs. Only `synthetic` or explicitly authorized `public-redacted` bundles may be published.
- Product semantics stay in the product repositories. This repository only fixes the shared shape.
- Do not commit credentials, cookies, private DMs, raw customer bills or unredacted personal data.
- Telemetry consent: verifiable consent first; coverage is raised by lowering friction, not by bypassing it. `ovo-telemetry enroll --org ORG --grant REF --confirm` is the explicit organization path for internal teams and signed pilots; `DO_NOT_TRACK` and `OVO_TELEMETRY=local/off` still win. Never relabel `agent_reported` as `user_confirmed`. `server_verified` means a one-time Gateway challenge completed, not that a human typed the phrase; only a separate verifier may produce `independent`. `ovo-lab` is the sole distribution that owns the `ovo_telemetry` package.

## Runtime authorization and release surface (2026-12-11)

- `write_authorized` sessions require an explicit `AuthorizationGrant`; a bare non-empty token is refused. The grant binds product, site, task, plan hash, actions, targets, script hashes, validity and optional HMAC. It is re-checked on every write, not only at session creation. Growovo write windows pass `task_id` and a deterministic `plan_sha256`; a task-bound grant refuses a different task or plan.
- Read-only sessions may execute only scripts pinned in a `ReadScriptCatalog`; use `query()` for structured reads. `Network.getCookies`, `Storage.*`, `Runtime.evaluate` and arbitrary script injection are never exposed through `cdp_call`. CDP calls fall into four tiers (`ovo_runtime/cdp.py`): `safe_read`, `environment_control` (`Emulation.setFocusEmulationEnabled` changes what the page perceives and is not a passive read), `sensitive_read` (never exposed) and `mutation`. Environment control needs `BrowserSession(allow_environment_control=True)` or an explicit `allowed_cdp_methods` entry under `write_authorized`; it is audited as `environment_control` and switched off again on `close()`.
- Write transport failures are not retried. `post_json_command` returns `indeterminate` with an `operation_id`; read the external state before retrying. Only `IDEMPOTENT_ACTIONS` retry.
- `SiteLeaseManager` provides cross-process job-level site leases; the in-process `SiteLaneLock` remains a per-action fallback.
- `scripts/release_manifest.py` builds `website/release-manifest.json`; `tests/test_release_manifest.py` checks it is current. `scripts/host_conformance.py` separates local discovery from real host sessions; `scripts/host_acceptance.py` records one named session (`ovo.host-session/1`, ten dimensions) and `host_conformance.py --evidence` consumes it. Authorization only passes with a verifiable `AuthorizationGrant`, telemetry only with an event bound to the run id, and recovery only after an observed interruption; otherwise the dimension stays `UNCHECKED` or `PASS_WITH_GAP`. `verification_level` is `smoke` unless every dimension is `PASS`. `scripts/family_matrix.py` generates the `released-family` and `main-family` checkout matrices from `website/versions.json` plus `contracts/family-checkout.json`; both must pass, for seven products (Resovo joined in v1.6.0+, and Adovo in v2.0.1, as GitHub-Release-only `preview` products). `scripts/check_release_sync.py` fails when the pinned website, website main, latest release tags or PyPI `ovo-lab` disagree; it reports the drift direction (`website_ahead_of_release` vs `website_behind_release`) and the first incomplete `release_order` stage, and `--drift ahead` keeps only premature website claims as failures (the website's own `gates.yml` runs it so the site cannot claim an unreleased version). `scripts/check_pypi_install.py` installs the exact PyPI version in a clean venv. `scripts/install_check.py` runs standalone and family installs with blocking `pip check` and module-ownership checks, including `verovo-buyer-ledger` version equality.
- `contracts/capability-registry.json` is generated by `scripts/build_capability_registry.py --check`; `ovo_acceptance/capability_registry.py` cross-checks MCP tool names, Skill paths, scenario links, output contracts, acceptance cases, maturity and host compatibility. Host states are one vocabulary: `not_supported / declared / smoke_tested / workflow_verified / release_verified / blocked`; a capability may not claim a state above its adapter, and non-`declared` states need evidence. `python3 -m ovo_eval owner ...` evaluates real owner workflows (private under `benchmarks-private/owner-workflow/`) in product and baseline arms. It resolves an `ovo.owner-authorization/1` record, re-hashes inputs, deliverables and evidence, keeps Hard Gates independent from user acceptance, and reports `owner_attested`, never independently verified EADR. `tests/test_cross_product_workflows.py` runs each producer and consumer product in its own process — family contracts are the only channel. Family CI additionally runs the mandatory `cross-product-handoffs` step over the Resovo, workflow, six-product E2E and 36-envelope contract suites with `OVO_REQUIRE_CROSS_PRODUCT=1`; a missing checkout fails instead of skipping. Its JSON payload records every product checkout path and actual Git SHA. The tests accept both a sibling-of-`ovo-lab` family layout and the CI layout where all products are children of the `ovo-lab` checkout root.

- The six-verb task interface binds six products (36 envelopes, `tests/test_task_interface_contracts.py`); Resovo's bindings map to `resovo episode start/status/action/finish`, `resovo gate` and `resovo record constitution`. Resovo episode calls translate canonical `action` to native `op`, and stop maps the reason to `stop_reason` and pauses idempotently. `tests/test_cross_product_resovo.py` runs Resovo, Folovo and Verovo in separate processes: the `resovo.scientific-fact-pack/1` must reach Folovo with scope/conditions/limitations intact and be rejected without them; `ovo.execution-usage/1` records from Resovo must import into Verovo as quantities only (`financialized: false`, acceptance `pending`, CPAO undefined).
- Vidovo-to-Folovo media handoffs require a real JSON boolean for `host_verified`, a complete (non-`PARTIAL`) media result and the parent storyboard ID when a parent receipt is supplied. A binding's `shot_id` must match its asset's shot as well as the known storyboard set. File verification is explicit: one handoff reads each file at most once and reuses that result for binding validation; `verify_files=False` performs no file read and remains `declared_only`.
- `benchmarks/core-25-scenarios.json` now carries Core-30 (six products x five scenarios; file and schema URIs keep the historical `core-25` name). Core-30 is still a target set: no arm has been run on real footage or real research, so every real run stays `UNCHECKED`/`UNPROVEN`. Scoring gives no autonomous credit for an explicit `acceptance_record.verdict=FAIL` or unresolved/missing acceptance evidence: explicit failure is `FAIL`, unresolved evidence is `UNCHECKED`/`UNPROVEN`, and self-reported success never substitutes for independent acceptance.

## Before pushing

```bash
python3 -m unittest discover -s tests
python3 -m ovo_acceptance bundle examples/valid-bundle.json
python3 -m ovo_acceptance bundle examples/unproven-bundle.json
```

The second command must exit 1 with `BLOCKED`; that is the expected demonstration, not a test failure. `tests/test_bundle_examples.py` pins both outcomes when present.

Version changes must keep `pyproject.toml`, `setup.py`, `CHANGELOG.md` and `tests/test_release_version_consistency.py` aligned.
