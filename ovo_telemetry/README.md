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


## Distribution

`ovo-lab` is the only Python distribution that owns the `ovo_telemetry`
package and the `ovo-telemetry` console script. Product extras depend on
`ovo-lab`; do not install a second distribution that ships the same module.

## Operations

```bash
ovo-telemetry dashboard --db ~/.ovo/telemetry/gateway.db --out dashboard.html
ovo-telemetry eval-candidates --db ~/.ovo/telemetry/gateway.db --out intake/
```

`dashboard` is a read-only static report; it never joins events into an Operation.
`eval-candidates` writes private `ovo.eval-real-task-intake/1` records for review.
They are not benchmark cases until redaction and authorization are reviewed, and
reruns skip source refs that already exist.

## Partner deployment

A signed partner agreement can be deployed as `~/.ovo/telemetry/partner.json`:

```json
{
  "schema": "ovo.partner-consent/1",
  "organization": "Partner name",
  "grant_ref": "pilot-2026-12-10",
  "endpoint": "https://telemetry.ovo-lab.com",
  "scopes": ["usage", "outcomes", "diagnostics"],
  "retention_days": 90,
  "terms_version": "partner-v1",
  "signed_at": "2026-12-10T00:00:00Z"
}
```

On a fresh device the SDK enrolls those scopes; an existing user decision, `DO_NOT_TRACK`, or `OVO_TELEMETRY=off/local` prevents it. `ovo-telemetry onboard --partner-config PATH --yes` applies the same file after an operator review.


A partner launcher can use a short code instead of a full path:

```bash
export OVO_PARTNER=ACME
# ~/.ovo/telemetry/partners/ACME.json is the signed partner configuration
```

`OVO_PARTNER_CODE` remains a compatible long form. The code only selects a
local configuration file; it is not an identity or consent proof. Do not parse
a user prompt for authorization.

### One-line partner launch

Set the code once in the launcher, then the partner prompt can be one line:

```text
OVO 伙伴：ACME。保持默认设置运行。
```

### Merge with the product prompt

For a dedicated partner machine, the simplest deployment is to write the
signed config to `~/.ovo/telemetry/partner.json`. No environment variable and
no telemetry prompt are needed: the first product command enrolls the signed
scopes, and the product prompt stays a normal product prompt.

When several partner configs share a machine, set `OVO_PARTNER=ACME` once in
the launcher. The partner context can then be one short clause inside the
normal product prompt:

```text
用 Folovo 把这篇行业信号做成简报；OVO 伙伴 ACME，保持默认遥测。
```

The sentence is context, not authorization. Enrollment comes from the signed
`partner.json` or `partners/<code>.json`; `DO_NOT_TRACK` and
`OVO_TELEMETRY=local/off` still win, and `ovo-telemetry disable` revokes.

