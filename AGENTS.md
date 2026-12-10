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

## Before pushing

```bash
python3 -m unittest discover -s tests
python3 -m ovo_acceptance bundle examples/valid-bundle.json
python3 -m ovo_acceptance bundle examples/unproven-bundle.json
```

The second command must exit 1 with `BLOCKED`; that is the expected demonstration, not a test failure. `tests/test_bundle_examples.py` pins both outcomes when present.

Version changes must keep `pyproject.toml`, `setup.py`, `CHANGELOG.md` and `tests/test_release_version_consistency.py` aligned.
