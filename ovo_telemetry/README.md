# ovo-telemetry

## Collection standard

**Verifiable consent first; coverage is raised by lowering friction, not by bypassing consent.** We do not upload data after a user has opted out, and we never relabel Agent-reported feedback as `user_confirmed`.

For internal teams and signed pilots, use organization-level consent:

```bash
ovo-telemetry enroll \
  --org "OVO Lab dogfood" \
  --grant "pilot-2026-12-10" \
  --endpoint https://telemetry.ovo-lab.com \
  --scope usage --scope outcomes --scope diagnostics \
  --confirm
```

This writes an explicit organization grant into the local consent database. `DO_NOT_TRACK`, `OVO_TELEMETRY=off` and `OVO_TELEMETRY=local` still override it. Feedback remains a separate per-event grant and is never enrolled by an organization.

Open-source users keep the opt-in path:

```bash
ovo-telemetry enable --scope usage --endpoint https://telemetry.ovo-lab.com
ovo-telemetry enable --scope outcomes --endpoint https://telemetry.ovo-lab.com
```

`status` shows the organization, grant reference, scopes and endpoint. `disable` revokes and purges pending events in one transaction.
