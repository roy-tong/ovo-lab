# Changelog

## 1.12.0 — 2026-12-31

### Added

- Buyer contract lock, hash-chained receipts and closing seal (`receipt_chain` / `receipt_chain_io`, Ed25519 with optional package-external `trusted_keys` buyer pins), synchronized across Python, Rust CLI and browser WASM.
- Optional RFC 3161 external timestamp anchoring (`der3161` / `rfc3161`, `ovo-lab chain stamp` writing `<bundle>/receipt-chain.tsr` over the buyer-signed seal digest, and offline `ovo-lab chain verify --require-tsa --tsa-cert-sha256` verification of imprint, CMS signed attributes, RSA PKCS#1 v1.5 signature and buyer-pinned TSA certificate fingerprints). Buyer sealing itself remains offline.
- CI three-way live differential gate (`scripts/three_way_conformance.py`) comparing Python, Rust CLI and Node-executed WASM byte-for-byte on 538 vectors, plus architecture fitness guards (dependency direction, root whitelist ratchets, Decimal money AST guard).

### Fixed

- Verifier Python crashes and timestamp fractional-second (0/3/6 digit) parsing drift aligned with Rust core; generator no longer records Python exceptions as `python_error` vectors.
- Bare `wasm32` lexical path safety check no longer relies on `Path::is_absolute()` (absolute POSIX paths such as `/etc/hosts` are rejected by lexical prefix check as well).

## 1.11.1 — 2026-12-28

### Fixed

- Standalone release tests skip cross-product entrypoints when sibling repositories are not checked out; complete family checkouts still execute them.
- Python, Rust and capability-registry metadata cover the seven corrected product releases; Skill context budgets match the measured consolidated workflows.

## 1.11.0 — 2026-12-28

### Added / Changed

- **Pure-Rust v4 `3+1` Unified Runtime (`verifier-rs`)**: Consolidates OVO Lab into 3 core mainlines (`ovo-adovo`, `ovo-verovo`, `ovo-resovo`) + 1 creator track (`ovo-vidovo`) on `ovo-engine` and `ovo-launcher` with typed `TOOL_REGISTRY` execution, atomic cross-process idempotency, content-addressed artifact provenance, neural strategy retrieval (`ovo_strategy_search`), and VideoToolbox support.
- **Unified `3+1` CLI Grammar Contract (`ovo.family-cli-grammar/1`)**: Adds `contracts/family-cli-grammar.json`, Rust `ovo-launcher` grouped routing & dialect aliases (`grammar.rs`), cross-language parity test (`tests/test_cli_grammar_parity.py`), and Rust integration test (`v4_tenth_unified_cli_grammar.rs`).
- **Cross-Product Period Handoffs & Business Acceptance**: Hardens period recalculation/decision-impact handoffs across Adovo, Verovo, and Resovo (`tests/test_cross_product_period_changes.py`, `ovo_eval/business_acceptance.py`, `v4_canonical_workflow_parity.rs`), and updates `contracts/family-schemas.json` & `contracts/capability-registry.json`.

## 1.10.1 — 2026-12-26

### Added

- `install_check.py` accepts repeatable `--extra-find-links` offline wheel directories and tries full local dependency resolution before explicitly recorded `--no-deps` fallbacks; fallback keeps local shared wheels and reports `offline_no_deps_fallback` and dependency gaps.

## 1.10.0 — 2026-12-25

### Added

- **`ovo_acceptance/kernel_bridge.py`**: `python`/`rust`/`shadow` bridge with explicit fallback reasons and non-mutating shadow comparison; **Verovo identity-chain optional Rust kernel bridge integration**.
- **`ovo-verify` extended validators**: event-hash-chain and `execution-usage/1` validation across Rust core, CLI and WASM with extended conformance vectors (`generate_extended.py`) and version-lock checker (`scripts/check_rust_version_lock.py`).
- **Shared-layer module decomposition & perf regression gate**: `model.py` and `task_ledger.py` semantic splits; `perf_baseline.py` regression comparison flags; opt-in `--rust` / `--kernel-modes` verification in `family_ci.py` and `install_check.py` (default Family CI stays pure Python); eval grader record-ID tokenizer and sandbox toolchain read-allowlist fixes.

### Verification

- Candidate family cross guards, Rust version lock and offline package build checks pass.

## 1.9.2 — 2026-12-25

### Added

- Core-35 candidate scenario set (Core-30 plus Adovo core five) with scenario catalog updates; `perf_baseline.py` 7-product `--stress` support and `scripts/profile_startup.py` startup profiler; `family_ci.py` and `preflight.py` optional `--rust` verifier checks and pinned Rust toolchain file.
- Expanded schema registry to 874 URIs (Adovo approval-authority documents and Resovo `resovo.scientific-fact-pack/2` among others); capability registry updated for 76 capabilities.

### Fixed

- Sandbox and isolation repair across shared runtime: eval isolation/lineage guards, proof/model consistency and cross-product claim-trust bridge tests aligned with current product releases; standalone Linux CI handling for runners without Seatbelt or sibling repos; `_workspace_root` resolution for `01-AI资料/族级文档` registry layout.

### Verification

- Local full suite against aligned 2026-12-25 product release candidates passes; standalone tag `verify` runs source-only tests without sibling products.

## 1.9.1 — 2026-12-24

### Added

- Registered four new Adovo creative-intelligence document URIs (`adovo.creative-review/1`, `adovo.creative-dna-ledger/1`, `adovo.funnel-creative-diagnosis/1`, `adovo.creative-playbook/1`) in `contracts/family-schemas.json`; schema registry coverage now also recognizes the `adovo` URI namespace alongside the seven-product Family CI matrix.

### Fixed

- `ovo_runtime.cdp` opener disables ambient HTTP proxy handlers (`ProxyHandler({})`) so loopback CDP endpoints on `127.0.0.1` are never routed through a system proxy.
- Deck HUD-off / measuring / print / reduced-motion CSS in `deck_motion.py` and `deck_routes.py` excludes inline SVG nodes from global `animation/filter/clip-path` overrides (preserving SVG gradient/inner animation rendering) and forces `[data-deck-item]` build items to full opacity when motion is suppressed.
- `svg_visuals.svg_horizontal_bars` gradient IDs incorporate bar label/value content signature so two different charts with the same group count do not collide gradient IDs in one HTML document.
- Casebook default registry lookup and family scripts/tests point to `01-AI资料/族级文档` and `00-当前交付/产品族-BP` workspace directories; architecture guards add `03-个人思考` to forbidden personal path tokens; brand consistency scan checks former brand names with a leading alphanumeric boundary so `verovo family-period` is not flagged as `ovo family`.

## 1.9.0 — 2026-12-24

### Added

- Rust verifier core and WASM bindings implement fixed-pool trial settlement parity (`pool_settle`), verified byte-for-byte against six Python-generated canonical JSON conformance vectors (`pool-settlement.jsonl`), and package the new verifier for CLI and web releases.
- `contracts/family-schemas.json` registers Verovo iteration schemas (`verovo.routing-profile/1`, `verovo.fiqa-frozen-source-manifest/1`, `verovo.pool-settlement-input/1`, `verovo.pool-settlement/1`, `verovo.provider-diagnostic-input/1`, `verovo.provider-distribution-diagnostic/1`).

### Verification

- `cargo test --workspace` and `wasm32-unknown-unknown` release build pass on the integrated checkout; Python family schema and conformance suites pass.

## 1.8.4 — 2026-12-23

### Fixed

- Core-30 scoring rejects autonomous credit for explicit failed acceptance and marks unresolved acceptance evidence unchecked instead of passing contradictory arms.
- Vidovo-to-Folovo handoffs validate strict host booleans, complete status, parent storyboard identity and exact asset/binding shot alignment; one handoff reads each media file at most once and declared-only mode performs no file read.
- Studio Deck verifies final embedded bytes per slide and before/after role, writes failed revisions only to a separate preview and atomically publishes successful HTML without replacing the last good deck.
- Resovo joins managed scheduling and the six-product evaluation product table. Family CI has a mandatory 14-test cross-product step, supports both checkout layouts and records actual repository SHAs.
- Shared execution-usage validation rejects negative, non-finite and non-numeric nested resource quantities.

### Verification

- 1017 ovo-lab tests pass (3 conditional skips); mandatory cross-product handoffs (14 tests), suite integrity, eval validation/audit/selftest and Python 3.12 family installation checks pass.

## 1.8.3 — 2026-12-22

### Fixed

- Align `setup.py`, `pyproject.toml`, `ovo_acceptance.__version__` and the Rust verifier workspace so the 1.8.2 feature set ships with matching source, wheel, binary metadata and runtime versions.
- Run the release smoke test outside the source checkout and assert that the installed wheel metadata, runtime version and release version agree.

## 1.8.2 — 2026-12-22

### Added

- **Apple Keynote-Grade Page & In-Slide Motion Engine (`ovo_content/slide_renderer.py`, `ovo_content/deck_routes.py`)**: Replaces hard-cut `display:none` page swaps with 60fps directional overlapping slide transitions (`knEnterNext`/`knEnterPrev` 640ms push-curtain reveal over `knLeaveNext`/`knLeavePrev` depth-recede blur), top 2px Keynote progress bar, universal 4-beat in-slide choreography across all 21 routes (spine/frame -> mask-lift typography -> 75ms staggered `[data-deck-item]` cascade -> visual stage glide + smooth cubic-ease rolling number counters), `R` replay hotkey, and optional `B` (`逐条 B`) on-click Keynote build mode — all 100% CSP-hashed and automatically bypassed under `?hud=0`, `data-measuring="1"`, `@media print`, and `prefers-reduced-motion`.
- **10 Avant-Garde Editorial & Scenario Page Routes (`ovo_content/deck_routes_editorial.py`, `ovo_content/deck_routes_scenarios.py`)**: Expands `PAGE_ROUTES` to 21 routes with vertical-spine fashion poster and scenario-specific layouts (`poster_manifesto_cover`, `editorial_asymmetry`, `lookbook_bleed`, `colophon_poster`, `editorial_index_toc`, `zen_vertical_cover`, `cinematic_photo_overlay`, `monolith_stat_hero`, `swiss_bento_editorial`, `editorial_timeline_spine`) featuring 56px rotated book spines, `+` registration crosshairs, CSP-safe micro-paper grain, 0px flush bleed stages, and print-book colophons.
- **4 New Editorial Style Archetypes (`ovo_content/art_director.py`)**: Adds `brutalist-luxury-poster`, `japanese-zen-editorial`, `cinematic-campaign-lookbook`, and `swiss-modular-press` (12 archetypes total), with dynamic scoring across all 23 curated fashion/couture/quiet-luxury palettes (`palettes_catalog.py`) and learned taste preference integration (`my-taste-learned.json`).
- **Dynamic Visual Direction Proposal (`ovo.visual-directions/1`)**: `art_director.propose_visual_directions()` adapts across all 23 fashion palettes by domain and learned preferences while exposing the 10-route `layout_repertoire` and explicit anti-AI-cliché bans.

### Changed & Hardened

- **Modularized Route Engine**: Split the 1,566-line `deck_routes.py` monolith into three cohesive modules all under 730 lines (`deck_routes.py`, `deck_routes_editorial.py`, `deck_routes_scenarios.py`).
- **Single-Source Invariants & Anti-Drift Firewall (`tests/test_deck_studio.py`)**: Consolidated `EDITORIAL_BORDER_MODES` in `art_director.py` (consumed by `deck_studio.py` and `deck_routes.py`), exported `deck_routes.SUPPORTED_ROUTES`, and added `test_engine_architecture_invariants_prevent_drift_and_dead_assets` enforcing 1:1 route parity, zero unreachable `EXTRA_PALETTES`, WCAG-AA tonal ladders, and light/dark crash resistance across all 21 routes.
- **Static Screenshot & Frameless Widget Polish (`ovo_content/interactive_widgets.py`)**: Upgraded frameless `scenario_morph` to full-height vertical Swiss metric bands with 18px tabs and froze autoplay under `data-hud="0"` so PDF/PNG exports never clip mid-sweep.

## 1.7.0 — 2026-12-18

### Added

- **Resovo joins family governance (OVO-172 / CORE-173)**: `contracts/family-checkout.json`, the Family CI matrix and `scripts/family_ci.py` now check out and test Resovo (`resovo-tests`) in both `released` and `main` rows; `scripts/release_manifest.py` projects it as a GitHub-Release-only `preview` product; the schema registry scans `Resovo/` (24 `resovo.*/1` URIs) and the six-verb task interface binds six products (36 envelopes) with Resovo mapped to `episode start/status/action/finish`, `gate` and `record constitution`.
- **Release-order guard (OVO-171)**: `scripts/check_release_sync.py` reports drift direction (`website_ahead_of_release` / `website_behind_release`) and the first incomplete `release_order` stage; `--drift ahead` keeps only premature website claims as failures so the website's own `gates.yml` can block them.
- **Environment-control CDP tier (OVO-173)**: `ovo_runtime/cdp.py` classifies `Emulation.setFocusEmulationEnabled` as `environment_control` (no longer a passive read); `BrowserSession(allow_environment_control=True)` opts in, the call is audited as `environment_control` and restored on `close()`.
- **Core-30 benchmark (CORE-176)**: `benchmarks/core-25-scenarios.json` carries five Resovo scenarios (30 total, six products); file and schema URIs keep the historical `core-25` name; `contracts/scenario-catalog-map.json` is keyed `core-30-2026-12-17`.
- **Cross-product contracts for Resovo (CORE-174/175)**: `tests/test_cross_product_resovo.py` runs Resovo, Folovo and Verovo in separate processes — a `resovo.scientific-fact-pack/1` reaches Folovo with scope/conditions/limitations intact (and is rejected without them), and `ovo.execution-usage/1` records import into Verovo as quantities only.

### Fixed

- `ovo_acceptance/execution_usage.py` rejects NaN and ±Infinity quantities.
- `scripts/host_conformance.py` no longer crashes on a product without an installed MCP command (`UNCHECKED` instead of `IndexError`).

## 1.6.0 — 2026-12-17

### Added

- **Read-Only Focus Emulation in Browser Runtime** (`ovo_runtime/cdp.py`): allows `Emulation.setFocusEmulationEnabled` on `read_only` scoped CDP browser sessions without requiring a write grant, supporting background-tab DOM inspection and reliable focus continuity.
- **Expanded Family Schema Registry (`734` URIs)** (`contracts/family-schemas.json`): registers Vidovo v1.23 AI Director, 5-axis rhythm/6-layer sound, 31-skill catalog, multi-level film critic, post-render pixel verification, and Growovo v1.20 AIMD/target-filter/KOL-radar/X-article schemas.

## 1.5.1 — 2026-12-15

### Fixed

- **FIX-03 Monotonic Risk-Tier Floor** (`ovo_acceptance/risk_policy.py`): added `enforce_min_tier()` and `classify_risk(..., requested_tier=...)` so callers can escalate risk tiers but never downgrade below the classified baseline; separated `delivery_mode` (`draft` vs `external_action`/`external_publish`) and explicit `evidence_separation` so signed authorization never substitutes for independent review or external receipts.
- **FIX-04 Handoff Approval & Gateway Separation** (`ovo_acceptance/handoff_pipeline.py`): blocked `require_approval=False` bypasses on public platforms or `elevated`/`high` risk tiers; separated `approval_hash_integrity` from cryptographic `approval_signature_verified`; enforced `must_execute_via_gateway=True` (`growovo.action_gateway`).
- **FIX-05 Crash-Safe Atomic Managed Host** (`ovo_acceptance/managed_host.py`): added SQLite `BEGIN IMMEDIATE` `PersistentHostStore` with monotonic fencing tokens, atomic multi-worker claim exclusion (`skipped_in_flight`), `external_dispatched` -> `write_outcome_unknown` fail-closed recovery with optional `reconcile_fn` external readback, cross-window business idempotency key preservation, and mandatory persistent store enforcement for elevated/high or external-side-effect schedules.
- **FIX-06 Core-25 Anti-Inflation Scoring** (`ovo_eval/benchmark_25.py`): added simultaneous `measured_eadr`, `full_verified_delivery_rate`, and `coverage_rate` reporting; stopped treating `unauthorized_high_risk_actions=None` as `0`; required independent acceptance evidence for `ACCEPTED` and `direct_adopted`; switched A/B/C/D deltas and effort reduction to strictly paired measured runs (`paired_deltas`).
- **FIX-09 30-Combo Task Interface Contracts** (`ovo_acceptance/task_interface.py`, `tests/test_task_interface_contracts.py`): aligned all 30 `(product, verb)` bindings to real product CLI/MCP registries and actions with live execution contract verification.
- **FIX-10 Module Authority Governance** (`contracts/module-authority.json`, `tests/test_module_authority.py`): codified Single Source of Truth, Single Execution Path, Single Acceptance Semantics, and legacy compatibility across all 10 audited module pairs.

## 1.5.0 — 2026-12-15

### Added

- **OVO-01 Unified 6-Verb Task Interface** (`ovo_acceptance/task_interface.py`, `ovo.task-interface/1`): maps all 5 OVO products onto consistent `delegate / status / advance / review / adjust / stop` task semantics; extends architecture guards to verify Vidovo's default 12-tool `task` MCP profile.
- **OVO-02 Core-25 Controlled Benchmark** (`ovo_eval/benchmark_25.py`, `benchmarks/core-25-scenarios.json`, `ovo-eval core25`): 25 founder scenarios (5 per product) with 4-arm A/B/C/D pinning, EADR & net-value delta computation, and honest `UNCHECKED`/`UNPROVEN` handling for uncollected arms.
- **OVO-03 Risk-Tiered Acceptance Policy** (`ovo_acceptance/risk_policy.py`, `ovo.risk-policy/1`): 4-tier (`low`/`standard`/`elevated`/`high`) policy separating logging, warnings, and blocking gates via `verdicts.aggregate()`.
- **OVO-04 Business-First Task Result View** (`ovo_acceptance/business_view.py`, `ovo.business-view/1`): defaults to outcome summary, deliverables, blockers, decisions needed, and next step while folding technical internals behind `technical_details_ref`.
- **OVO-05 Cross-Product Artifact Handoffs** (`ovo_acceptance/handoff_pipeline.py`, `ovo.handoff-receipt/1`): SHA-256-provenanced handoff validators for `Askovo -> Folovo -> Growovo -> Askovo` and `Folovo <-> Vidovo`, plus `tests/test_cross_product_e2e.py`.
- **OVO-06 Host-Agnostic Managed Scheduler** (`ovo_acceptance/managed_host.py`, `ovo.managed-schedule/1`, `ovo.host-dispatch/1`): bounded tick dispatch with idempotency, checkpoint resume, and fail-closed authorization expiry/revocation.
- **OVO-07 L1/L2 Optional Extras & Release Single Source of Truth** (`pyproject.toml`, `setup.py`, `scripts/release_manifest.py`, `scripts/check_release_sync.py`): L1 zero-dep stdlib core + L2 optional extras (`content`, `deck`, `runtime`, `eval`, `telemetry`, `all`), `ovo.execution-usage/1` contract helper, website HTML compatibility matrix sync, and 704-entry `family-schemas.json`.

## 1.4.0 — 2026-12-14

### Added

- **3-Stage Creative Director Pipeline** (`ovo_content/art_director.py`): replaces direct industry-to-color shortcuts with an explicit 3-stage design chain — Stage 1 **Content → Style Archetype** (6 archetypes: `quiet-luxury-editorial`, `optical-hardware-atelier`, `cinema-broadcast-data`, `haute-couture-magazine`, `swiss-precision-tech`, `botanical-atelier-story`), Stage 2 **Style → Single Unified Palette + WCAG-AA Same-Hue Tonal Ladder** (`--band-bg`, `--band-ink`, `--band-muted`, `--band-accent`, `--band-line`, `--wash-bg` verified across all 36 palettes), and Stage 3 **Palette + Style → Per-Page Architectural Design Routes** with anti-adjacent-repeat choreography.
- **8 Non-Boxy Architectural Page Routes** (`ovo_content/deck_routes.py`): replaces repetitive box-in-box SaaS card wireframes with `split_band_cover`, `color_band_thesis`, `frameless_stage`, `big_stat_canvas`, `editorial_table_split`, `full_bleed_diagram`, `editorial_columns`, and `manifesto_closer`.
- **Route Variety Hygiene Guard** (`ovo_content/deck_hygiene.py`, `ovo_content/deck_inspect.py`): `review_route_variety` (`route_monotony`) flags 3+ consecutive interior slides repeating the exact same page design route.

### Changed

- `ovo_content/deck_studio.py`: wired `art_director.direct_deck()` and `deck_routes.render_routed_slide()` as the default Studio renderer (legacy card renderer retained behind `legacy_cards=True`), injected same-hue tonal CSS variables, exposed `styles` and `routes` in `studio_catalog()`, and emitted `page_routes` in `#ovo-deck-metadata`.

### Fixed

- `ovo_content/svg_diagrams.py`: tightened right-most timecode label spacing in `svg_spatial_projection` so `11:06` stays cleanly inside the timeline frame.

## 1.3.0 — 2026-12-14

### Added

- **Content-Native Domain SVG Engine** (`ovo_content/svg_diagrams.py`, `ovo_content/svg_diagrams_ext.py`): 8 bespoke structural/narrative diagram primitives (`receipt_audit`, `trust_boundary`, `spatial_projection`, `feedback_loop`, `protocol_sequence`, `gantt_schedule`, `fanout_architecture`, `metric_matrix`) plus `{{token}}`-interpolated bespoke inline `svg` support bound to the active unified palette.
- **Anti-Drift & Anti-Monotony Hygiene Guards** (`ovo_content/deck_hygiene.py`): `review_palette_cohesion` (`palette_drift`) prevents mixing multiple unrelated palettes or random light/dark jumps inside one deck; `review_visual_variety` (`visual_kind_overuse`) flags repeating the same generic visual template ≥ 3 times or on consecutive slides.

### Changed

- **Unified Single-Tone Default** (`ovo_content/design_systems.py`, `ovo_content/deck_studio.py`): `rhythm="unified"` is now the default so every deck stays within ONE cohesive palette family unless `editorial-contrast` is explicitly requested.
- `hero_split` renders 4 KPIs in a balanced 2×2 grid instead of a 3+1 orphan row.

### Fixed

- Exclude interior `<svg><text>` chart tick annotations from HTML body prose font measurement in `deck_inspect.py` and `slide_renderer.py`, and match lowercase `<svg>` tags as media properly.

### Verification

- 96 deck/studio/design/skill tests pass; all new modules stay strictly under the 800-line architecture guard.

## 1.2.2 — 2026-12-14

### Fixed

- Add declaring `"module": "ovo_content/deck_studio.py"` to `ovo.deck-studio/1` in `contracts/family-schemas.json` so registry structural validation and admission tests pass 100% in release CI.

## 1.2.1 — 2026-12-14

### Fixed

- Update `tests/test_design_systems.py` to assert all 36 curated palettes pass WCAG AA contrast (`>= 7.0:1` ink, `>= 4.5:1` muted).
- Keep `contracts/family-schemas.json` clean with only `ovo.deck-studio/1` added, removing stray uncommitted `org.ovolab.vidovo.*` entries so `test_schema_namespaces` passes in public release CI.

## 1.2.0 — 2026-12-14

### Added

- `ovo_content.palettes_catalog` & upgraded `ovo_content.design_systems`: 36 curated palettes (including low-saturation quiet luxury, haute-couture tri-color, darkroom high-contrast clash, and WGSN 2026 trend systems) with dual-polarity pairings and word-boundary Industry × Purpose art-direction routing (`recommend_design_system`).
- `ovo_content.svg_visuals`, `ovo_content.svg_advanced`, `ovo_content.svg_cinema`, `ovo_content.svg_media`: 32 inline icons, 18 vector visual primitives (including broadcast-grade 4D `band_timeline`, metallic gradient `spotlight_bars`, Bloomberg-style `cinematic_trend`, 3D `isometric_stack`, `radar`, `funnel`, `before_after`, `terminal`/`dashboard` mockups), HTML CSS micro-motion with static print/screenshot freeze, and deterministic 2× PNG / looping GIF / optional MP4 rendering.
- `ovo_content.deck_studio` (`ovo.deck-studio/1`, registered in `contracts/family-schemas.json`): 13 full-height balanced 16:9 slide archetypes (including `cinema_dashboard`) with embedded `#ovo-deck-metadata` (`spine`, `narrative`, `notes`, `metrics`, `covers`) read directly by `deck_inspect.inspect_html`.
- `deck_inspect` & `deck_hygiene`: universal Chrome probe now measures `card_trailing_void` and `bottom_dead_zone`, and `render_html_pngs` isolates standalone `.slide` elements cleanly.

### Fixed

- `ovo_content.html_safety.csp_meta()`: close the missing double quote on `<meta http-equiv="Content-Security-Policy" content="...">` so Chrome never swallows `<style>` blocks in measured HTML decks.

### Verification

- 82 deck/studio/visual tests pass; `test_skill_context` passes; wheel build and CLI/content smoke checks pass.

## 1.1.6 — 2026-12-13

### Added

- `ovo.owner-authorization/1`: a named authorization record bound to product, task, input hashes and validity; Owner Workflow now re-hashes deliverables and evidence, keeps Hard Gates independent from user acceptance, and reports `owner_attested` instead of claiming independent EADR.
- Host Acceptance now requires a verifiable `AuthorizationGrant`, telemetry events bound to the run id, and an observed interruption before recovery can pass; unsigned grants and missing dimensions stay `PASS_WITH_GAP` / `UNCHECKED`, and `verification_level` separates smoke from conformance.
- `scripts/check_release_sync.py` and `scripts/check_pypi_install.py`: Family CI compares the pinned website, website main, live releases and PyPI; release verification installs the exact PyPI version in a fresh venv.
- `scripts/import_local_cases.py`: imports delivered local cases as Owner Workflow drafts, using existing artifacts or a reference-only pointer; it never copies raw prompts or fabricates runs.
- `AuthorizationGrant` binds optional `task_id` and `plan_sha256`; Growovo can narrow one write window to one task and plan.
- Telemetry auto-flush now runs on a single background worker; `record()` no longer waits for the remote upload.
- Dataset builder preserves curated capability cases, and `scripts/check_dataset_consistency.py` checks suite references, catalog counts and the private split.
- Host status is one vocabulary (`not_supported / declared / smoke_tested / workflow_verified / release_verified / blocked`), and product-local schema namespaces are guarded against new `org.*` exceptions.

### Changed

- README PyPI version corrected from the stale 1.0.1 to the published 1.1.5/1.1.6 line.
- Existing oversized files keep a shrink-only ratchet; the new write-grant, owner-workflow and telemetry code registers the next split targets.

### Verification

- 927 tests pass (3 skipped); Family CI quick checks and the PyPI clean-install check pass.

## 1.1.5 — 2026-12-13

### Changed

- `ovo.owner-workflow/1` allows `human_minutes: null` on a pending arm; an accepted arm still requires measured human minutes. A pending run no longer fabricates a zero.

### Verification

- 903 tests pass (3 skipped).

## 1.1.4 — 2026-12-13

### Fixed

- Regenerate `contracts/capability-registry.json` from the real family checkout: the 1.1.3 wheel recorded bare `SKILL.md` paths because it was generated through a symlinked release root.

### Verification

- 901 tests pass (3 skipped); capability registry, release manifest and version surfaces are green.

## 1.1.3 — 2026-12-13

### Added

- Host adapter acceptance: `scripts/host_acceptance.py` records one named session (`ovo.host-session/1`) across ten dimensions and `host_conformance.py --evidence` consumes it; Codex/WorkBuddy adapters stay declared until a real run exists.
- Owner workflow evaluation: `ovo_eval owner init|validate|report` compares product and general-agent arms, records human edits/effort and keeps EADR `null` without a real authorization and named acceptance.
- Capability registry: `contracts/capability-registry.json` is generated by `scripts/build_capability_registry.py` and cross-checked against MCP tools, Skill paths, scenario links, output contracts, acceptance cases and host adapters; `agent-tools.json` install pins now track the shared version.
- Family CI runs both `released-family` and `main-family` matrices generated from `website/versions.json`; the Windows job exercises the task ledger's `msvcrt` lock.
- Vidovo joins the family E2E outcome catalog (32 scenarios / 96 preregistered tasks), and cross-product workflows (Askovo→Folovo→Growovo/Vidovo/Verovo) run each producer and consumer in its own process.

### Fixed

- `verovo-buyer-ledger` now carries the unified Verovo version, so upgrading from the legacy overlapping 1.9.0 wheel actually replaces its `buyer_ledger` files.
- All five products declare `ovo-lab>=1.1.1`, the first release with `normalize_task_status_and_evidence` / `delegated_state_for_task_status`.
- The task ledger uses a portable `flock`/`msvcrt` lock with a bounded timeout, process-unique temporary files and real Windows multiprocess tests.
- `folovo media gif` resolves CJK fonts from `--font` / `FOLOVO_FONT`, platform paths and fontconfig, and CI renders on Ubuntu/macOS/Windows.
- Three private history contracts now validate against `ovo.task-contract/1`; benchmark inventory totals and the README no longer hand-write stale counts.

### Verification

- `python3 -m unittest discover -s tests`, product suites, `scripts/family_ci.py --public` and `scripts/install_check.py --json`.

## 1.1.2 — 2026-12-12

### Fixed

- Keep the Rust verifier package version in parity with `setup.py`; the 1.1.1 release attempt stopped at the Rust parity gate before any GitHub Release or PyPI publish.
- Re-sync the release manifest and website pins to 1.1.2.

### Verification

- 854 tests pass (3 skipped); release manifest, version surfaces, schema coverage and Rust parity are the gates.

## 1.1.1 — 2026-12-12

### Fixed

- Rebuild the shared browser runtime so `BrowserSession` accepts `require_site_lease` / `auto_renew_lease`; Growovo, Askovo, Verovo, Folovo and Vidovo consumers on PyPI no longer fail with an unexpected keyword argument.
- Register the dynamic-market, product-portfolio and Vidovo IPD schema URIs in the family registry; schema coverage is green.
- Sync the release manifest, versions.json, README product table and website install pins to Askovo 2.39.0.
- Raise the Askovo SKILL.md line budget by one line for the dynamic-market and product-portfolio method rows.

### Verification

- 854 tests pass (3 skipped); release manifest, version surfaces and schema coverage pass.

## 1.1.0 — 2026-12-12

### Added

- Split the shared browser runtime into Transport / Execution Control / Capability Runtime layers (`transport.py`, `audit.py`, `browser.py`) with dynamic `RevocationRegistry`, trusted issuers, account binding and operation/family-trace correlation.
- C-01 contract builders for five products, Vidovo D-S02–D-S06 evaluation scenarios, Skill/MCP host probes and three-stage install checks.

### Verification

- 846 tests pass (3 skipped); family quick CI, release manifest, host discovery and eval audit pass.
- Boundary: local engineering evidence only; real hosts and L2/L3 business acceptance remain UNCHECKED.

## 1.0.1 — 2026-12-12

### Fixed

- `verifier-rs` workspace version now matches the `ovo-lab` package version (1.0.1), restoring the release workflow's byte-parity guard and producing the verifier binaries for the 1.0 release.

### Verification

- `verify` and `pypi-publish` succeed; the Rust parity test is the release gate for verifier binaries.

## 1.0.0 — 2026-12-12

### Added

- Explicit `AuthorizationGrant` for every `write_authorized` browser session; bare tokens are refused and the grant is re-checked on every action.
- Read-only `ReadScriptCatalog` and structured `query()`; cookie/storage/arbitrary-script CDP methods removed from the read allowlist.
- Cross-process `SiteLeaseManager`; persisted session audit chains; WebBridge writes return `indeterminate` instead of retrying.
- `release_manifest.py`, `host_conformance.py`, `product_eval_readiness.py` and the standalone/family `install_check.py`.

### Verification

- 827 tests pass (3 skipped); family quick CI, family install, standalone install (7 packages), and website checks pass.
- Boundary: local engineering evidence only; no real-host, L2/L3 or business-result claim.

## 0.21.0 — 2026-12-11

### Added

- Explicit `AuthorizationGrant` for `write_authorized` browser sessions; bare tokens are refused and the grant is re-checked on every action.
- `ReadScriptCatalog` + structured `query()` for read-only sessions; `Network.getCookies`, `Storage.*` and `Runtime.evaluate` are removed from the raw CDP read allowlist.
- Cross-process `SiteLeaseManager`; in-process `SiteLaneLock` remains a per-action fallback.
- `post_json_command`/`WebBridgeTransport` retry only idempotent actions; writes return `indeterminate` with an `operation_id`.
- `scripts/release_manifest.py`, `scripts/host_conformance.py`, `scripts/product_eval_readiness.py` and the rewritten standalone/family `scripts/install_check.py`.

### Release order

Publish `ovo-lab` 0.21.0 to PyPI **before** releasing any product that declares `ovo-lab>=0.21.0`. The product floors were raised because the new shared runtime API is not present in 0.20.0.

### Verification

- `ovo-lab` full suite: 826 tests pass (3 skipped).
- Askovo 1265, Growovo 3252, Verovo 917 + buyer-ledger 452, Folovo 280, Vidovo runtime/editorial/web-app suites pass.
- Family install check: standalone and family installs, blocking `pip check`, module ownership and compat-package uninstall pass with a Python 3.12 interpreter.

## 0.20.0 — 2026-12-11

### Added

- Unified deck page contract `ovo.deck-plan/1` (`ovo_content/deck_plan.py`) with deterministic component-to-box compilation, canonical `ovo.deck-review/1` projection, and unified 1600×900 measured HTML stage in `ovo_content/slide_renderer.py`.
- Shared editorial & design primitives in `ovo_content/` (`deck_hygiene.py`, `deck_inspect.py`, `editorial_contract.py`, `design_systems.py`, `visual_planner.py`, `frontend_compat.py`) and declarative `my-taste` pack support.
- Shared `ovo_runtime.cdp` loopback RFC6455 CDP transport + scoped `BrowserSession` (`evaluate`, `cdp_call`, `WebBridgeTransport` action wire format) and generalized `ovo_runtime.acquisition` (`fetch_json`, `post_json`, paginated HN comment/story search).
- Product-agnostic evaluation modules in `ovo_eval/` (`learning_analysis.py`, `controlled_experiments.py`, `ovo-eval growth-exp`) decoupled from Growovo production runtime.
- Shared `ProductTelemetry` factory (`ovo_telemetry/product.py`) and tightened cross-repo architecture guards (`test_grow_v2_has_no_eval_coupling`, `test_askovo_has_no_line_sliced_part_fragments`, updated `family-schemas.json` & `family-vocabulary.json`).

### Verification

- `ovo-lab` full suite: 803 tests pass (0 failures); `install_check.py`: PASS across all 6 family wheels; `suite_integrity`, `ovo_eval validate/audit/selftest` (166/166), and `history-regression` (12/12): PASS.

## 0.19.6 — 2026-12-10

### Added

- `ovo-telemetry dashboard --db PATH --out FILE` writes a static, read-only Gateway report: product totals, event types, feedback evidence, diagnostics, gaps and recent failures. It never joins events into an Operation.
- `ovo-telemetry eval-candidates --db PATH --out DIR` extracts failed/blocked events, feedback and diagnostics into `ovo.eval-real-task-intake/1` records. These are review candidates only; they stay private until redaction and authorization are reviewed, and reruns skip existing source refs.

### Fixed

- Diagnostic bundles are no longer rejected by their own schema declaration `privacy: {prompt: "excluded", ...}`. Only the literal `excluded` is exempt; a real prompt under that key still fails.
- Added Gateway diagnostic duplicate-ACK and tampered-hash tests, cross-scope partial-ACK drop tests, invalid-consent sequence tests, and a three-attempt task-pairing test.

### Verification

- 695 tests pass, 38 skipped.

## 0.19.5 — 2026-12-10

### Fixed

- Opaque confirmation fields (`confirmation_challenge_id`, `confirmation_nonce`, `confirmation_token`) are exempt from value-based PII scanning. A random 64-character HMAC could otherwise match the China mobile pattern and reject its own valid feedback.

### Added

- A three-attempt, one-task telemetry test pins distinct `attempt_id` pairing across `capability.invoked` / `completed` / `failed`.

### Verification

- 688 tests pass, 38 skipped.

## 0.19.4 — 2026-12-10

### Fixed

- The Rust verifier now recognizes `ovo.partner-consent/1` and the `partner_consent` kind. The conformance parity vectors no longer diverge on the unknown-schema and unknown-kind lists.

### Verification

- 686 tests pass, 38 skipped; Rust parity is exercised by the release workflow (no local cargo toolchain).

## 0.19.3 — 2026-12-10

### Changed

- `OVO_PARTNER` is the short form for `OVO_PARTNER_CODE`, and `onboard --partner` aliases `--partner-code`. The partner launch prompt can be one line: `OVO 伙伴：ACME。保持默认设置运行。` Authorization still comes from the signed local partner file, never the prompt.

### Verification

- 686 tests pass, 38 skipped.

## 0.19.2 — 2026-12-10

### Added

- `user_confirmed` feedback can complete a one-time Gateway challenge (`/v1/feedback/challenge`). The Gateway verifies the payload binding, TTL and one-time use; the event carries `confirmation_evidence: server_verified`.
- `ovo.feedback-challenge/1` is registered in the family schema registry.

### Changed

- `independently_verified` is not fabricated by the SDK or CLI. Without a separate verifier the Gateway downgrades the claim, and the CLI refuses it.
- The client protocol version advances to `1.2.0` for the challenge handshake.
- Gateway retention clears expired challenges, old batches, source cursors/sequences and stale installation metadata while keeping deletion tombstones.
- `ovo-lab` is the only distribution that owns `ovo_telemetry`; the duplicate `telemetry-package/` distribution and its release job are removed.

### Fixed

- Gateway `purge_retention` no longer references a non-existent `dead_events` table; local dead-letter retention remains in the Outbox.
- Duplicate feedback retries are acknowledged before challenge verification, so a consumed challenge does not turn an idempotent retry into an error.

### Verification

- 686 tests pass, 38 skipped.

## 0.19.1 — 2026-12-10

### Added

- Partner launch code (`OVO_PARTNER_CODE` / `--partner-code`) resolves `~/.ovo/telemetry/partners/<code>.json`. The code selects a local signed configuration; it is not an identity or consent proof.
- `onboard` can write a named partner config directly.

### Verification

- 675 tests pass, 38 skipped.
## 0.19.0 — 2026-12-10

### Added

- `ovo-telemetry onboard` supports a written partner agreement (`--partner-org`, `--partner-grant`, `--endpoint`, `--retention-days`, `--terms-version`) and an interactive per-scope path.
- A partner config at `~/.ovo/telemetry/partner.json` (or `OVO_PARTNER_CONFIG`) enrolls usage, outcomes and diagnostics on a fresh device. `DO_NOT_TRACK`, `OVO_TELEMETRY=off/local` and an existing local decision still win.
- Partner retention days are applied to local retention sweeps.
- `ovo-telemetry report --offer` previews a redacted diagnostic bundle and asks for explicit TTY confirmation before upload.

### Verification

- 674 tests pass, 38 skipped in the isolated release worktree.
## 0.18.1 — 2026-12-10

### Fixed

- Gateway deployment checks live in `build_server`; CLI and Python entry points cannot bypass non-loopback key/admin requirements.
- Sensitive feedback comments and forged `sensitive_acknowledged` booleans are rejected; phone, China ID and bank-card patterns are detected.
- Feedback/diagnostic duplicate ACKs use the server's `duplicates` field.
- Source-instance IDs and Gateway cursors are isolated by product and scope; installations no longer mix sequence state.
- Usage events allocate sequence and write the outbox in one consent-checked transaction; rejected events do not consume sequence numbers.
- Drop reporting uses a per-event watermark; partial ACK no longer clears unrelated scopes.
- Revocation and retention clear scope dead letters; products call `shutdown` so local retention runs on exit.
- Diagnostic upload requires a preview hash, binds consent before hashing, and the Gateway recomputes the hash.
- Explicit `attempt_id` context is available for product action, MCP tool and job execution.

### Verification

- 671 tests pass, 38 skipped in the isolated release worktree.
## 0.18.0 — 2026-12-10

### Added

- `ovo-telemetry enroll --org ORG --grant REF --endpoint URL --confirm` records an explicit organization-level grant for internal teams and signed pilots. It enables `usage`, `outcomes` and `diagnostics` upload while leaving `feedback` as a separate per-event grant.
- `status` exposes the organization and grant reference; `disable` still revokes and purges atomically.
- Revised collection standard: verifiable consent first; coverage is raised by lowering friction, not by bypassing consent.

### Verification

- 662 tests pass, 38 skipped in the isolated release worktree.
## 0.17.1 — 2026-12-10

### Added

- Standalone `ovo-telemetry` distribution metadata under `telemetry-package/`; its wheel is attached to the GitHub release.
- Durable per-tenant gateway rate limiting stored in SQLite; the key is hashed before storage.
- Named acceptance tests for MULTI-001, CONSENT-001/002, PRIVACY-001/002, GATEWAY-001/002, TRANSPORT-001, OUTBOX-003, RETENTION-001, TRACE-001 and VEROVO-001/002.

### Fixed

- A top-level task starts its own trace; only nested tasks inherit the parent trace, so concurrent jobs no longer share one trace id.

### Verification

- 659 tests pass, 39 skipped in the isolated release worktree.
## 0.17.0 — 2026-12-10

### Fixed

- Outbox rows are partitioned by product; flush builds a single-product batch and sequences are per product and scope.
- The gateway is fail-closed: no project key disables ingestion, no admin token disables stats/deletion, non-loopback binding requires both.
- Transport enforces HTTPS in the constructor and before every request; an environment endpoint cannot downgrade a stored grant.
- Consent is authoritative in SQLite. Revocation updates the consent revision and deletes that scope's pending events in one transaction; stale enqueue revisions are rejected.
- Feedback defaults to `agent_reported`; `user_confirmed` needs a signed token generated from a real TTY phrase. Agent booleans cannot promote themselves.
- Comments and diagnostics are scanned for email, URL, secret, IP and path patterns; diagnostic uploads must match the preview hash.
- Queue eviction returns `dropped_by_capacity` when the new event itself was evicted; permanent 4xx errors move to a dead-letter table; local retention expires pending rows.

### Added

- Per-product/per-scope sequence, monthly source-instance rotation, drop deltas, DLQ inspection, retention sweep and a background gateway retention worker.
- Product `telemetry` extras require `ovo-lab>=0.17.0` so the SDK is not a silent no-op.

### Verification

- `python3 -m unittest discover -s tests`: 645 tests, 36 skipped in the isolated release worktree.
## 0.16.1 — 2026-12-10

### Fixed

- The Rust verifier embeds the five telemetry JSON Schemas and recognises their kinds, so `cargo test --workspace` and the binary parity gate compile again. The Python package in 0.16.0 is unchanged.

## 0.16.0 — 2026-12-10

### Added

- **Family telemetry SDK and gateway.** `ovo_telemetry` ships `ovo.capability-usage/2`, per-scope consent, a SQLite WAL outbox with ACK-based purge, task/span context, client-side privacy rejection, an HTTPS batch transport, and a stdlib ingestion gateway with idempotency and sequence-gap detection.
- **Five product adapters.** Askovo research runs, Growovo action/outcome ledgers, Verovo candidate observations, Folovo delivery events and Vidovo job states project their real state machines into the shared contract without becoming a second business ledger.
- **Host matrix and Vidovo scenarios.** WorkBuddy, PersonalAI and direct CLI are registered as unverified host paths; Vidovo adds import, viewpoint, motion, render and recovery scenario entries.

### Compatibility

- `ovo.capability-usage/1` remains readable and writable. `record_v2` is opt-in per product; the default is local-only capture with no upload.
- The gateway is standard-library only; FastAPI/Postgres can replace the transport without changing the contracts.

### Verification

- `python3 -m unittest discover -s tests`: 693 tests, 2 skipped.
- `python3 -m ovo_eval validate` and the five contract examples pass.

# Changelog

## 0.15.0 — 2026-12-09

### Fixed

- Evaluation cost is bucketed by currency. A total or per-delivery cost is reported only when every started run has a cost in one currency; mixed currencies and unpriced costs are never summed.
- `pass_k` groups repeats by experiment, host version, config hash and input class. Duplicate repetition indexes invalidate the group instead of inflating pass@k or pass^k.
- Exported benchmark catalogs now carry `updated_at`, so the packaged wheel passes the same registry validation as the source tree.

### Added

- `human_effort_minutes` is projected through task results and aggregated into supervision, confirmation, rework and acceptance; incomplete records stay incomplete.
- Content artifacts can carry a named `approval` object bound to the content hash, review ID, review verdict and channel. A non-passing review needs an exception reason.
- Registry validation now checks planned case counts, catalog dates and built suite cases; the public README reports the actual 166 cases instead of a hand-maintained total.

### Verification

- The full ovo-lab suite passes (652 tests, 2 skipped). `ovo_eval validate` and the 166-case self-check pass. No business acceptance is claimed by this release.

## Unreleased

### Added

- **Family task ledger.** `ovo.task-state/1` records one task identity, its run attempts, checkpoints, human gates, acceptance and settlement. `ovo.task-event/1` is an append-only SHA-256 hash chain. `ovo-lab task` provides idempotent create, run start/finish, checkpoint/resume, retry, human request/resolve, acceptance, settlement, result projection and verification.
- The ledger does not execute tasks and does not replace any product state machine. `delivered` is not business success; acceptance and settlement are separate facts.

### Verification

- 19 task-ledger tests pass; the full ovo-lab suite passes (652 tests, 2 skipped). No product runtime is modified.

## 0.14.0 — 2026-12-08

### Added

- The Vidovo shot-discovery fixture brings the flagship suite to five products.
- Professional human baselines can be imported with measured time, a named producer and hashes of the delivered files.
- Evaluation review records support four categories of human effort. Shared contracts carry content task provenance for approved draft handoffs.

### Changed

- Evaluation pairing binds matching inputs and experiments and omits unexecuted arms. Named producers cannot review their own runs.

### Scope

- The Vidovo fixture is synthetic. Real-host comparisons and business acceptance require real inputs, independent review and the applicable receipts.

## 0.13.0 — 2026-12-07

### Added

- **Vidovo enters the family vocabulary and contracts.** `vidovo` now has product aliases, lifecycle mappings (`PENDING/QUEUED/AVAILABLE/RUNNING/DELIVERED/PARTIAL/FAILED/CANCELLED`), a schema root, and entries in `task-contract`, `task-result`, `result-receipt`, `delegated-task`, `agent-e2e-run` and the eval contracts. Its 56 legacy `uep.*`, `agent360.*` and `org.ovolab.vidovo.*` schema URIs are registered under technical roots instead of being renamed.
- **Host compatibility and scenario coverage know the fifth product.** `host_matrix`, `resolution`, `scenario_coverage` and `roadmap_coverage` accept `vidovo`; scenario prefix is `D`, capability prefix `VID`. `ovo_eval` keeps its four-product coverage list until Vidovo has its first flagship case, so `products_without_flagship_case` is not papered over.

### Verification

- 621 offline tests pass. No Vidovo evaluation case, real VLM result, host verification or commercial acceptance is claimed by this release.

## 0.12.1 — 2026-12-07

### Fixed

- Regenerated `verifier-rs/conformance/vectors.jsonl` after the `folovo` contract change. The recorded Python output still named the old product enum, so the Rust verifier reported a false divergence against the updated contracts. The 472-vector replay and the Python/Rust parity job are the check.
- Bumped the Rust workspace version to 0.12.1 so the verifier binary claims byte-identical answers to the Python package it ships with; `crates/ovo-verify-core/tests/version.rs` enforces the match.

### Verification

- 621 Python tests pass; the 472 conformance vectors match the Python verifier. No product behavior or business claim changes in this patch.

## 0.12.0 — 2026-12-07

### Added

- **宿主决策协议。** `ovo_acceptance/adaptive_strategy.py` 接收产品提供的事实、候选目录、时间窗、冲突和观察，校验宿主的 `plan / wait / stop` 提案：basis 过期、当前阶段不可用、同阶段冲突、观察指向未知决定都会拒绝；每次修订写入 SQLite，`execution_authorized` 固定为 `false`。`tests/test_adaptive_strategy.py` 同时比对 Askovo / Folovo / Verovo 三个产品副本与共享源码逐字节一致。

### Changed

- `ovo.delegated-task/1`、`ovo.task-result/1` 和 `ovo.result-receipt/1` 的产品枚举纳入 `folovo`，Folovo 委托任务、任务结果和结果凭证不再因枚举缺失被拒绝。

### Verification

- 621 offline tests pass. No external execution, business acceptance or product adoption is claimed by this release.

## 0.11.0 — 2026-12-05

### Added

- **家族级「用例收集完整性」守卫。** 新增 `scripts/suite_integrity.py`，并接进 `family_ci.py` 的第一步：对七个测试根目录（ovo-lab / Askovo / Growovo / Verovo healthcheck / buyer-ledger / Verovo lab / Folovo）逐个比对「模块里定义的 `def test_` 数」与「unittest 实际收集到的用例数」，同时报同一作用域内的重名类/函数和模块级 `load_tests` / `setUpModule` / `tearDownModule`。每个仓库在独立进程里扫描，否则五个仓库同名同包名的 `tests.*` 会在 `sys.modules` 里互相顶替，对账结果不可信。`tests/test_suite_integrity_guard.py` 用合成的坏仓库验守卫本身会变红；`contracts/suite-integrity.schema.json` 登记 `ovo.suite-integrity/1`。

### Changed

- **家族判决词收敛成两层，只有一个实现。** 聚合判决只用七个（`PASS / PASS_WITH_GAP / FAIL / BLOCKED / UNPROVEN / EXPIRED / NOT_APPLICABLE`），单项检查另有五个（`PASS / FAIL / UNCHECKED / INDETERMINATE / EXPIRED`），跨层按 `sources.proof` 翻译。此前 `ovo_content` 的 boundary / language / tables / deck 写 `PASS_WITH_WARNING`，`scripts/preflight.py` 与 Growovo `core/policy_lint.py` 写 `PASS_WITH_WARNINGS`，`ovo_content/artifacts.py` 又把检查级词表标成"家族判决"——三种拼法里两种不在七判决内，消费者按 `verdict` 分支会踩空。
  - 新增 `ovo_acceptance/verdicts.py`：`CANONICAL`、`CHECK_LEVEL`、`CHECK_TO_CANONICAL`、`aggregate()`、`is_pass()`、`to_canonical()`。
  - `boundary.check` / `language.check` / `tables.check` / `deck.review` 全部改调 `aggregate()`；`deck.review` 有提示但都测到时从 `PASS` 改为 `PASS_WITH_GAP`（同一页的 `title_is_topic` 在 language 检查下算 warning，deck 却报 PASS，是两套结论）。
  - `artifacts.CHECK_VERDICTS` 明确是单项检查词表，`VERDICTS` 留作兼容别名；校验报错文案改为 "is not a check-level verdict"。
  - `contracts/family-vocabulary.json` 增 `verdicts.two_layers`；`contracts/preflight.schema.json` 的 status 枚举换成 `PASS_WITH_GAP`。
  - 新守卫 `tests/test_verdict_vocabulary.py`（16 条）：比对 `CANONICAL` / `CHECK_TO_CANONICAL` 与 JSON 契约，跑真实输出验四种判决，检查 preflight schema 枚举，并跨仓扫描已退役拼法。

### Fixed

- **Growovo 15 条用例从未执行。** `tests/test_discord_engine.py` 与 `tests/test_x_single_route.py` 各有一段同名类被定义了两次，后一份覆盖前一份。`test_discord_engine.py` 的 `ReplyTest` 从 6 条缩成 4 条，丢了「回复条指向别人时不停手」和「新行内容是别人时不算提交」；`test_x_single_route.py` 的 `XReadReadyTest` 从头一份的 4 条变成 2 条，丢了「执行租约走渠道路由和默认账号」和「租约用同一个默认通道」。旧副本本身也已跟当前引擎对不上（旧夹具下 `ReadbackFallbackTest` 两条断言失败），所以按当前引擎重建：保留新夹具和它的 9 条，补回只在旧副本里出现的 2 条，`XReadReadyTest` 合并成一个类并去掉重复的两条。
- **`tests/test_content_trust_fixtures.py` 让基类用例多跑了一遍。** `ContentTrustGateCase` 自带 10 条 `test_*`，被夹具模块继承后又收集一次，同一批用例执行两遍。把 setUp 与断言助手拆进不带测试的 `ContentTrustGateFixture`，两个模块各自 10 条。
- **Verovo `verovo_healthcheck/console.py` 里 `_icon` 定义了两次**（同名同体，后一份覆盖前一份），删掉重复的一份。
- **案例重放按单例记失败并继续。** `growovo_retro` / `askovo_study` / `growovo_reply_case` 缺少各自必需输入时给出具名校验错误；一次重放的文件、数据或子进程异常记为 `failed / replay_error`，不再让整批中断。
- **`case incidents` 不再因单条记录缺字段整份崩掉。** `render_incidents` 直接取 `resolution['unresolved']`，而 6 条记录（`I-20261129-01..05`、`I-X480-ACCOUNT-KEY-20261205`）只写了当前解法，于是整本事故全景 `KeyError`。改成 `.get()` 加默认值，缺段显示「（未单独记录）」；`tests/test_case_workspace.py` 新增 3 条回归（缺段、纯字符串 resolution、状态总览计数）。
- **产品侧 `case` 入口同时认 `ovo-lab/` 与旧目录名 `ovo-acceptance/`。** 族级仓库改名后，Growovo（`mkt.py`）、Verovo（`healthcheck/cli.py`）、Askovo（`askovo.py`、`shared_capabilities.py`）和 Folovo（`knowledge.py`、`capability_log.py`）只找新名；`临时工作区/<agent>/` 里在改名前建的 4 套旧 checkout 上，`case` 会报"运行时未找到"。四处统一成同时认两个名字，新名优先。
- **CI 覆盖单仓与家族标准目录。** `eval` 在四个产品目录都不存在时明确跳过家族源码扫描，部分检出仍报错；`family-ci` 将 Growovo / Verovo 放到它们真实的 `代码仓库/` 层级，避免跨仓契约测试因平铺 checkout 假红；排除规则按仓库相对路径计算，官网也进入版本一致性检查。
- **三处共享层守卫不再静默跳过。** `Growovo/tests/test_native_case_entry.py`、`test_grow_delegation_contract.py` 与 `Verovo/healthcheck/tests/test_native_case_entry.py` 用旧目录名做 `skipUnless`，改名后条件恒假：13 + 2 个测试从未执行，套件仍报 OK。
- **品牌术语表守卫重新生效。** `tests/test_brand_glossary_consistency.py` 指向已废弃的 `ai输出/`，整个文件 9 条断言被 `SkipTest` 吞掉。改到 `01-AI资料/族级文档/`，并让比对忽略 Markdown 行内代码——族目录本身就叫 `01-商业项目/ovo family/`，README 引用它的真实路径不算"还在用旧族名"。
- **三个构建脚本不再读 `ai输出/`**：`scripts/build_coverage_cases.py`、`build_real_requests.py`、`build_eval_benchmarks.py`。
- **`ovo_content tables check` 的角色列计数。** 不合规行超过 5 行时先截断再报数，8 行的表报成"有 5 行"。现在展示截断、计数全量，机器可读的 `rows` 保留全部行。
- README 里"旧路径 `ovo-acceptance/` 保留为兼容符号链接"的说法与实际不符（链接已清理），改为如实描述，并写明产品侧入口仍认旧目录名。

### Verification

- `python3 -m unittest discover -s tests`：615 通过，1 跳过（私有案例库需 `OVO_LIVE_CASE_REGISTRY=1`）。
- `python3 scripts/suite_integrity.py`：七个测试根目录「定义数 == 收集数」全部对齐（ovo-lab 615、Growovo 3,217、Askovo 1,256、Verovo healthcheck 890、buyer-ledger 446、Verovo lab 91、Folovo 232）；`tests/test_suite_integrity_guard.py` 用合成坏仓库验它会变红。
- `python3 -m unittest tests.test_verdict_vocabulary`：16 通过；`python3 -m ovo_acceptance case validate` 通过，`validate_vocabulary(contracts/family-vocabulary.json)` 返回空错误表。
- Growovo `python3 -m pytest tests/test_policy_lint.py`：7 通过；`mkt cycle policy --lint` 输出 `PASS_WITH_GAP`，退出码 0（授权窗口过期落 warning，不再与配置错误混判）。
- `python3 scripts/family_ci.py --quick`：PASS。
- `python3 scripts/family_ci.py --out … --json`（全量 13 步，含新增的 `suite-integrity`）：PASS，696 秒（ovo-lab 46.8s、suite-integrity 6.6s、askovo 330.9s、growovo 262.3s、policy-lint 0.3s、verovo 11.7s、buyer-ledger 14.5s、folovo 12.9s、history 6.9s、eval 三项与 mytaste 合计 2.8s）。上一轮同一套 CI 是 12 步、866 秒。判决词统一前同一套 CI 也跑过一次：472 秒全 PASS。改之前整体 FAIL，唯一红的是 `growovo-tests` 里 `test_policy_lint.test_shipped_policy_is_clean`——装运的 Discord 授权文件在 2026-12-04T07:00 到期后，按挂钟时间调用 `lint()` 就必然报 `EXPIRED_OWNER_ATTESTATION`。测试改成从该文件自己的 `window_start` 取时间点，并新增一条「到期是 warning 不是 error」的断言。

## 0.10.1 — 2026-12-03

### Fixed

- The v0.10.0 GitHub Release workflow failed because two new tests assumed the private `benchmarks-private/` tree exists. `run_history_regression.discover_cases` now returns an empty set for a missing root, and the scenario-map/history-guard tests skip when private fixtures are absent. 0.10.0 was never published; this patch is the published replacement.

### Verification

- 568 ovo-lab tests pass locally; the same suite passes without private fixtures (affected tests skip).
- No product behavior changed from 0.10.0.

## 0.10.0 — 2026-12-03

### Added

- **Family CI and release checks.** `scripts/family_ci.py` runs the six product suites, eval asset checks and history regression; `scripts/install_check.py` builds every product wheel and verifies an isolated install; `scripts/preflight.py` checks parsers, browser, My Taste and disk; `scripts/perf_baseline.py` records cold-start timings.
- **Scenario namespace map.** `contracts/scenario-catalog-map.json` gives every core, private and history scenario a `catalog + scenario_id` identity, so the same `F-S06` label cannot silently mean two different tasks.
- **Policy and schema admission.** `contracts/family-ports.md` names the four family ports; `tests/test_family_schema_admission.py` and `tests/test_platform_pack_ownership.py` reject unregistered schemas and undeclared rule prefixes.
- **Enhanced baseline comparison.** Eval plans and metrics now expose `host_plus_external` as the enhanced baseline, with separate `user_increment` and `capability_barrier` comparisons.

### Fixed

- History regression now fails on zero selected cases, missing requested cases and cases that execute zero checks; it can no longer report success from an empty run.
- Three Verovo history cases cover telemetry aggregation, a desensitized supplier bill and multi-source duplicate-cost attribution.

### Verification

- 568 ovo-lab tests pass (one existing skip); `ovo_eval validate`, `audit`, `selftest` and the 12-case history regression pass; clean wheel installs pass for all four products.
- Real business tasks and the 26 outcome scenarios remain `NOT_RUN`; these checks are not product acceptance.

## 0.9.1 — 2026-12-03

### Added

- Private history-regression suite: 9 distilled cases from the real-task asset library (Askovo data corpora, Growovo GTM/Gmail, Folovo deck/BP) with 83 deterministic checks and a runner that calls the current product CLI. The suite stays in the ignored `benchmarks-private/` tree and is not published.

### Fixed

- `ovo.deck-review/1` now reports `claim_count_unverified` when a title or claim promises a count but the page has no measured item count, and marks `claim_counts` unchecked. A creative deck with four or more pages and no measured theme also stays `UNCHECKED` instead of passing.
- Case evidence may declare `required: false`; a historical path that moved no longer fails `ovo_acceptance case validate`.
- `verifier-rs` is bumped to 0.9.1 with the Python package; the parity test requires the two versions to match.

### Verification

- 477 ovo-lab tests pass; `ovo_eval validate --private-root benchmarks-private` and `ovo_acceptance case validate` pass; the history-regression runner passes 9/9 cases and 83/83 checks.

## 0.9.0 — 2026-12-03

### Added

- **Formal paired experiments.** `ovo.formal-experiment-validation/1` checks preregistration timing and design, product/origin binding, paired input and authorization manifests, actual artifact bytes, host/model comparability, registered sample size and second-task evidence where an adoption or reuse claim is made.
- **Outcome scenario catalog.** `e2e/outcome-scenarios.json` registers 26 core scenarios across Askovo, Growovo, Verovo and Folovo, with three unseen tasks each (78 total), explicit input/write classes, acceptance metrics and `NOT_RUN` status.
- **Arm-separated experience metrics.** Experience summaries now keep product and baseline buckets, exact release version + commit + artifact identity, unknown coverage, and descriptive differences in accepted delivery, effort, cost, duration and major errors.
- **Runtime identity manifests.** Products can record the actual loaded module path, installed distribution, full source hash, source commit/dirty state and explicit unknowns, including host-loaded capability observations without treating discovery as loading.
- **Pinned consumer CI.** A current shared wheel is tested against immutable Askovo `v2.29.0`, Growovo `v1.7.3`, Verovo `v1.3.1` and Folovo `v0.12.0`, alongside a separate latest-source track.
- **`REVIEW_REQUIRED`.** A run with a real deliverable but no named acceptance stays in the denominator, carries no fabricated reviewer or minutes, and cannot be counted as success.

### Changed

- Folovo is accepted as a canonical family case product while `Topicovo` history stays valid.
- Schema registry totals are derived from the merged content: 25 schemas, 74 module kinds and 278 product-local types (377 total).

### Verification

- 539 shared tests, acceptance-bundle validation, evaluation validation, 472 Python/Rust conformance vectors, `twine check` and an installed-wheel smoke run pass locally.
- Real task evidence remains separate: the 24-session E-01 round is recorded as `REVIEW_REQUIRED`, not as accepted business success.

## 0.8.0 — 2026-12-02

### Added

- **Deck review (`ovo_content/deck.py`, `ovo.deck-review/1`).** Deterministic checks for claim counts vs rendered items, type-size floor, per-page text budget, light/dark flip rate, stage centering and canvas bleed, measured page and column fill, card mid-gaps, footer overlap, broken media, narrative beats (investor ten beats / product seven-node chain), chart coverage, anchor coverage, spine order and evidence-boundary placement. Dimensions without input are reported as `UNCHECKED`; a deck that was never measured does not receive a free PASS.
- **Deck revision diff.** `diff_documents()` and `ovo-content deck diff` list removed, added and changed pages, claims, roles and item counts between two revisions.
- **Business-language audit (`ovo_content/language.py`).** AI filler, translationese, slogans, internal artefact names and topic-only titles are flagged for reports and deck pages; the CLI exposes the same audit. The module is shared by Folovo's draft review and the deck reviewer.
- **Evidence-boundary policy (`ovo_content/boundary.py`).** One compact boundary page at the end; caveat language leaking into the body is flagged.
- **CLI surfaces.** `ovo-content deck review|diff` and `ovo-content language audit`.

### Changed

- `contracts/family-schemas.json` now holds 374 document types (24 family schemas / 73 module kinds / 277 product-local); the new modules are registered.
- The family casebook accepts `Folovo` as a product name; existing `Topicovo` records remain valid.
- Deck review integrates the language and boundary policies instead of keeping separate checklists.

### Verification

- 475 unit tests pass, including deck layout/region/narrative/diff, language and boundary suites.
- `ovo-content deck review` reports the four observed failure classes on a real deck document; `deck diff` reports page removals and claim changes.
- `ovo-acceptance bundle examples/valid-bundle.json` and `ovo-eval validate` still pass.

### Boundary

- The review is mechanical: PASS is not a design review, a fact check or a business verdict.
- Real task cases live in the external `ai输出/ovo-真实任务资产库` registry, not in this package; the package only ships the checker and CLI.

## 0.7.0 — 2026-12-01

### Added

- **OVO Eval engine (`ovo_eval`).** A development-only evaluation layer that schedules real-host sessions, keeps execution / service verdict / user acceptance / business outcome separate, and computes EADR, ΔEADR, `pass^k` and paired McNemar. It reuses `ovo_acceptance` contracts instead of growing a second proof protocol.
- **Evaluation contracts.** `ovo.eval-scenario/1` binds capability, cases, hosts, experiment arms and acceptance thresholds; `ovo.eval-run/1` records five independent outcome axes and seven hard gates. Both are registered in `contracts/family-schemas.json` and validated by `ovo_acceptance.model`.
- **Benchmark assets.** 40 capabilities (10 per product), 57 scenarios (the existing 47 IDs preserved plus Folovo `F-S01`–`F-S10`), four flagship cases with synthetic fixtures, four 100-point product rubrics, and five suites. Only the flagship suite is runnable; the other four are explicitly `planned`.
- **`ovo-eval` CLI.** `validate`, `registry coverage`, `adapters`, `plan`, `run`, `grade`, `adjudicate`, `compare`, `diagnose` and `report`. A run with an unconfigured or missing host adapter is recorded as `NOT_RUN`, never as a fake pass.
- **Phase 2/3 evaluation tools.** Rule-first user simulator; stateful platform sandbox with timeout-after-commit idempotency; external-command model judge plus expert calibration; named human-review entry; release-gate evaluation; multi-experiment dashboard; public-subset export; real-task intake with consent/redaction gates; capability/policy health and conflict detection; module ablation planning; and four-arm model-upgrade comparison from eval runs.
- **Cross-product and hidden assets.** Eight `LAB-S01–S08` cross-product scenarios and `LAB-C01–C08` capabilities; `--private-root` validates hidden cases outside the repository. The published wheel contains only the sanitized flagship subset, never datasets or hidden answers.
- **Asset audit and provenance classes.** `ovo-eval audit` checks consent/authorization, private cases in a public tree, duplicate prompts, variant coverage, suite coverage, dataset hashes/text/source URLs, public-QA licenses, absolute paths, email PII and shared request IDs. Input classes now separate `public_corpus` and `private_case` from `real_authorized`; mislabeled cases were reclassified, generators emit the correct class directly, and `scripts/repair_eval_data.py` redacts PII and backfills provenance.
- **Variant coverage and suites.** Four cross-cutting variant cases (ambiguous intent, incomplete input, contradictory input, adversarial) cover the six-case matrix globally; 40 previously unassigned public-corpus cases now form the `public_corpus` suite. `prompt_family`/`reuse_reason` lets intentional cross-scenario prompt reuse be declared instead of warned.
- **Six-domain corpus and briefing cases.** `benchmarks/datasets/domains/` holds 5,878 public signals across AI, embodied AI, general tech, data, internet and smart hardware; `F-S01-CASE-501..506` feed 30 domain-matched signals each and form the `domain_corpus` suite. Checks now bind citations to the actual input corpus instead of hardcoded hidden record ids.
- **Corpus-bound checks and evaluator self-tests.** `json_source_ids_in_corpus`, `json_array_items_have_fields` and `citations_subset_corpus` validate record ids, item fields and source URLs against the case input. Domain manifest audit verifies domain/source counts, sha256, CJK, `text_hash` and `created_at`. The blind judge prompt now includes bounded input evidence. Plans can pin product versions and host models. `ovo-eval selftest` uses valid/invalid fixtures to prove each checker can reject a bad delivery; 165/165 public cases are covered.
- **CI gates.** `.github/workflows/eval.yml` validates assets, audits provenance, runs the test suite, dry-runs the 48-session flagship plan and exports the public subset. The release workflow also validates evaluation assets and the installed `ovo-eval` CLI.
- **Release and judge policies.** `eval_policies/` carries host adapter templates, experiment defaults, release gates and judge-calibration rules, all structurally validated.

### Changed

- `agent-e2e-run/1` accepts Folovo and optional `session_kind` / `prior_run_ref` for reruns and repeat delegations without changing existing records.
- `task-contract/1` accepts Folovo as a product.
- `setup.py` now ships the evaluation package, benchmarks and policies; version 0.7.0.

### Verification

- 411 tests pass (93 evaluation tests plus the existing suite). Wheel install was checked outside the source tree: `ovo-eval validate` and `registry coverage` run from the sanitized package subset.
- A synthetic Verovo flagship case was executed end-to-end with a fake adapter: deterministic checks passed, adjudication stayed `INDETERMINATE` until a calibrated judge assessed H1/H4/H5, and the projected maturity stopped at C3 because the evidence was fixture-backed.
- The asset audit reports 0 errors and 0 warnings for the public set (165 cases) and for the private root (202 cases, 37 private). The six-domain corpus has 5,878 rows, canonical `sha256(text)` hashes, non-empty arXiv month-precision dates, and 6 domain briefing cases; a fake-host run of `F-S01-CASE-501` passes all 13 deterministic checks and stays `INDETERMINATE` without a calibrated judge. Adapters can read `usage.json` for tokens/cost; `adapters verify` only marks a host verified after a real command succeeds; `calibration-bootstrap` creates 20 expert-pending samples; CI executes real hosts only with an explicit `inputs.execute=true`. The wheel contains only the sanitized flagship subset.

### Boundary

- No real Codex, Claude Code or Kimi Code session was run in this release; adapter commands stay empty and `verified=false` until exercised on the host. The four flagship cases are synthetic and cannot support C4/C5 or a real business claim.
## 0.6.2 — 2026-12-01

### Added

- Agent E2E records can bind a release, task class, preregistration, observed cost, major errors, second-task link and evidence-backed R&D failure attribution. Folovo uses the same run contract. Experience summaries count the eight R&D attribution categories separately from the existing experience failure taxonomy. These optional records do not upgrade L1 results to L2/L3/L4 or fill unknown cost and human-time values.

### Verification

- 313 tests, 464 Python/Rust conformance vectors, acceptance-bundle validation and a non-editable 0.6.2 wheel install pass. These are L1/release checks, not new L3/L4 evidence.

## 0.6.1 — 2026-12-01

### Fixed

- Install the current package before the release workflow's open-source document smoke. The 0.6.0 tag remains immutable; its failed backend job is retained, and 0.6.1 is the release replacement. Runtime behavior is unchanged.

## 0.6.0 — 2026-12-01

### Added

- **Executable shared capabilities.** MarkItDown, Docling and Trafilatura adapters now execute real DOCX/PDF/HTML parsing; binary files are no longer read as UTF-8 before backend selection. Bounded web/RSS/JSON acquisition produces provenance records and is consumed by product runtimes.
- **Runtime-aware execution selection.** Products keep rank precedence while execution mode filters installation, authorization, platform allowance, health and receipt reliability. Planning candidates remain distinct from executable routes.
- **Host capability states and My Taste modules.** Folovo joins the compatibility matrix; capabilities separate declared/available/authorized/proven. My Taste loads four independently versioned modules from `manifest.json`, not filename guesses.

### Fixed

- An attempted override of a non-overridable official rule leaves the original rule in `applied` and records the conflict separately.

### Verification

- 318 tests and installed-wheel validation pass; release CI executes real DOCX/PDF/HTML through the optional backends. Shared execution does not grant platform permission or prove business outcomes.

## 0.5.1 — 2026-12-01

### Added

- **Acquisition vocabulary guard.** `tests/test_acquisition_vocabulary.py` reads a product's `ACCESS_*` constants with AST and compares them against `knowledge/research/registry.json` access modes, so a product cannot invent a parallel access vocabulary. The guard skips products that are not checked out.

### Verification

- 301 tests OK.

## 0.5.0 — 2026-12-01

### Added

- **Content knowledge.** Effective policy semantics (override values, hard rules, CTA tri-state, missing intent, same-layer conflicts), shared document intelligence, acquisition records and source-registry checks, platform execution profiles, My Taste module discovery and renderer discovery.
- **Acceptance.** Host capability discovery (`host-discover`), capability usage log and report, two-arm experiment statistics, MCP SDK probe and a Python↔Rust verifier consumer test.
- **Compatibility.** Knowledge-pack version range checks (`ovo_content/compat.py`) and Skill context budget measurement (`ovo_acceptance/skill_context.py`).

### Changed

- `contracts/family-schemas.json` registers the new document types; intent-scoped platform rules no longer mix into requests without an intent.
