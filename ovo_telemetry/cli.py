"""``ovo-telemetry`` command line: status, consent, local inspection, gateway.

The CLI is deliberately small. Product adapters own event semantics; this
command manages the device-local state and gives a user a way to see, export and
delete what is waiting before anything is uploaded.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import ids, privacy
from .client import TelemetryClient
from .consent import ConsentError, ConsentStore
from .constants import (
    DEFAULT_ENDPOINT,
    ENV_DNT,
    ENV_ENDPOINT,
    ENV_MODE,
    MAX_COMMENT_CHARS,
    PRODUCTS,
    SCOPES,
)
from .gateway import GatewayStore, TelemetryGateway, build_server
from .outbox import Outbox


def _home(args) -> Path:
    return Path(args.home or os.environ.get("OVO_TELEMETRY_HOME")
                or (Path.home() / ".ovo" / "telemetry")).expanduser()


def _print(payload: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return
    if isinstance(payload, dict):
        for key, value in payload.items():
            if isinstance(value, (dict, list)):
                print("%s: %s" % (key, json.dumps(value, ensure_ascii=False, sort_keys=True)))
            else:
                print("%s: %s" % (key, value))
    else:
        print(payload)


def _status(args) -> int:
    home = _home(args)
    consent = ConsentStore(home=home)
    outbox = Outbox(home / "outbox.db")
    doc = consent.document()
    payload = {
        "schema": "ovo.telemetry-status/1",
        "home": str(home),
        "installation_ref": doc["installation_ref"],
        "remote_enabled": consent.remote_enabled,
        "endpoint": consent.endpoint or None,
        "scopes": {name: consent.effective_state(name) for name in SCOPES},
        "organization": doc.get("organization"),
        "managed_grant": doc.get("managed_grant"),
        "partner_code": doc.get("partner_code"),
        "upload_scopes": consent.upload_scopes(),
        "outbox": outbox.stats(),
        "environment": {
            "OVO_TELEMETRY": str(os.environ.get(ENV_MODE) or ""),
            "DO_NOT_TRACK": str(os.environ.get(ENV_DNT) or ""),
        },
        "boundary": "默认只在本机记录 usage；未授权不上传，DO_NOT_TRACK 优先级最高。",
    }
    _print(payload, args.json)
    return 0


def _enable(args) -> int:
    home = _home(args)
    consent = ConsentStore(home=home)
    endpoint = args.endpoint or os.environ.get(ENV_ENDPOINT) or DEFAULT_ENDPOINT
    state = "local" if args.local else "upload"
    try:
        row = consent.grant(args.scope, state=state,
                            endpoint=None if args.local else endpoint)
    except ConsentError as error:
        _print({"ok": False, "error": str(error)}, args.json)
        return 2
    payload = {"ok": True, "scope": args.scope, "state": row["state"],
               "grant_ref": row["grant_ref"],
               "endpoint": None if args.local else consent.endpoint}
    _print(payload, args.json)
    return 0


def _disable(args) -> int:
    home = _home(args)
    consent = ConsentStore(home=home)
    outbox = Outbox(home / "outbox.db")
    try:
        consent.revoke(args.scope)
    except ConsentError as error:
        _print({"ok": False, "error": str(error)}, args.json)
        return 2
    _print({"ok": True, "scope": args.scope or "all",
            "remote_enabled": consent.remote_enabled}, args.json)
    return 0


def _onboard(args) -> int:
    from . import partner as partner_mod
    home = _home(args)
    consent = ConsentStore(home=home)
    endpoint = args.endpoint or os.environ.get(ENV_ENDPOINT) or DEFAULT_ENDPOINT
    if args.partner_config:
        config_path = Path(args.partner_config).expanduser()
    elif args.partner_code:
        config_path = home / "partners" / (args.partner_code + ".json")
    else:
        config_path = home / "partner.json"
    doc = None
    if args.partner_org:
        scopes = args.scopes or ["usage", "outcomes", "diagnostics"]
        doc = partner_mod.build(args.partner_org, args.partner_grant,
                                endpoint, scopes, args.retention_days,
                                args.terms_version, partner_code=args.partner_code or "")
        partner_mod.write(config_path, doc)
    elif config_path.is_file():
        doc = partner_mod.load(config_path)
    if doc is not None:
        if not args.json:
            _print({"partner": doc, "config": str(config_path),
                    "hint": "the written partner agreement enables these scopes on this device"},
                   False)
        if not args.yes:
            if not sys.stdin.isatty():
                _print({"ok": False, "error": "interactive_tty_required"}, args.json)
                return 2
            if input("Enroll this device under this partner agreement? [y/N] ").strip().lower() not in ("y", "yes"):
                _print({"ok": False, "error": "not_enrolled"}, args.json)
                return 2
        result = consent.enroll_partner(doc)
        _print({"ok": True, "partner": doc, "config": str(config_path),
                "enrolled": result}, args.json)
        return 0
    # No partner file: ordinary per-scope onboarding.
    if not sys.stdin.isatty():
        _print({"ok": False, "error": "interactive_tty_required",
                "hint": "use --partner-org/--partner-grant for a written partner agreement"}, args.json)
        return 2
    print("OVO telemetry sends only metadata: product, capability, status, duration, host and error codes.")
    print("It never sends prompts, source text, customer records, file paths or credentials.")
    selected = []
    for scope, explanation in (
            ("usage", "usage counts and execution status"),
            ("outcomes", "delivery and acceptance state"),
            ("diagnostics", "error codes and a redacted diagnostic summary")):
        if input("Share %s? [y/N] " % explanation).strip().lower() in ("y", "yes"):
            selected.append(scope)
    if not selected:
        _print({"ok": True, "enrolled": [], "state": "local_only"}, args.json)
        return 0
    for scope in selected:
        consent.grant(scope, "upload", endpoint=endpoint)
    _print({"ok": True, "enrolled": selected, "endpoint": endpoint}, args.json)
    return 0


def _enroll(args) -> int:
    home = _home(args)
    consent = ConsentStore(home=home)
    endpoint = args.endpoint or os.environ.get(ENV_ENDPOINT) or DEFAULT_ENDPOINT
    scopes = args.scope or ["usage", "outcomes", "diagnostics"]
    if not args.confirm:
        _print({"ok": False, "error": "confirmation_required",
                "organization": args.org, "grant_ref": args.grant,
                "scopes": scopes, "endpoint": endpoint,
                "hint": "re-run with --confirm after the organization has approved this grant"},
               args.json)
        return 2
    try:
        result = consent.enroll_org(args.org, args.grant, endpoint, scopes)
    except ConsentError as error:
        _print({"ok": False, "error": str(error)}, args.json)
        return 2
    _print({"ok": True, **result}, args.json)
    return 0


def _inspect(args) -> int:
    home = _home(args)
    outbox = Outbox(home / "outbox.db")
    rows = outbox.inspect(limit=args.limit, include_acked=args.include_acked,
                          include_dead=args.dead)
    _print({"schema": "ovo.telemetry-inspect/1", "count": len(rows),
            "events": rows}, args.json)
    return 0


def _export(args) -> int:
    home = _home(args)
    outbox = Outbox(home / "outbox.db")
    rows = outbox.inspect(limit=args.limit, include_acked=True)
    target = Path(args.out).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row["payload"], ensure_ascii=False,
                                    sort_keys=True) + "\n")
    _print({"ok": True, "out": str(target), "count": len(rows)}, args.json)
    return 0


def _purge(args) -> int:
    if not args.yes:
        _print({"ok": False, "error": "confirmation_required",
                "hint": "re-run with --yes to delete every locally stored event"}, args.json)
        return 2
    home = _home(args)
    outbox = Outbox(home / "outbox.db")
    count = outbox.purge(everything=True)
    _print({"ok": True, "purged": count}, args.json)
    return 0


def _client(args) -> TelemetryClient:
    return TelemetryClient(args.product, args.version, home=_home(args),
                           entrypoint=args.entrypoint or "cli",
                           transport_kind="local", auto_flush=False)


def _flush(args) -> int:
    client = _client(args)
    result = client.flush(timeout=args.timeout)
    result["status"] = client.status()["outbox"]
    _print(result, args.json)
    return 0 if not result.get("errors") else 1


def _feedback(args) -> int:
    comment = args.comment or ""
    if len(comment) > MAX_COMMENT_CHARS:
        _print({"ok": False, "error": "comment_too_long"}, args.json)
        return 2
    client = _client(args)
    confirmation = args.confirmation
    method = ""
    ticket = None
    if comment and not args.confirm:
        _print({"ok": False, "state": "preview",
                "comment": comment,
                "hint": "re-run with --confirm to submit this comment",
                "privacy": "评论是唯一允许上传的用户原文；请先确认没有敏感信息。"},
               args.json)
        return 2
    if confirmation == "independently_verified":
        _print({"ok": False, "error": "independent_verification_unavailable",
                "hint": "no independent verifier is wired in; use user_confirmed "
                        "or agent_reported"},
               args.json)
        return 3
    if confirmation == "user_confirmed":
        if not args.user_confirmed:
            _print({"ok": False, "error": "human_confirmation_required",
                    "hint": "user-confirmed feedback needs --user-confirmed on a real TTY"},
                   args.json)
            return 3
        if not sys.stdin.isatty():
            _print({"ok": False, "error": "interactive_tty_required",
                    "hint": "run this command in a terminal; agents cannot type the confirmation phrase"},
                   args.json)
            return 3
        phrase = "I confirm this feedback"
        print("Type exactly: %s" % phrase)
        typed = input("> ").strip()
        if typed != phrase:
            _print({"ok": False, "error": "confirmation_phrase_mismatch"}, args.json)
            return 3
        challenge = client.request_feedback_challenge(
            args.category, args.rating, comment=comment,
            task_id=args.task_id, run_id=args.run_id)
        if not challenge.get("ok"):
            _print({"ok": False, "error": "confirmation_challenge_required",
                    "detail": challenge.get("reason"),
                    "hint": "user-confirmed feedback needs a live Gateway; "
                            "offline runs can submit agent_reported feedback"},
                   args.json)
            return 3
        ticket = challenge
        method = "tty_phrase"
    result = client.feedback(
        args.category, args.rating, confirmation=confirmation,
        comment=comment, task_id=args.task_id, run_id=args.run_id,
        scenario_id=args.scenario_id, capability_id=args.capability_id,
        error_code=args.error_code, stage=args.stage,
        confirmation_method=method, allow_sensitive=args.allow_sensitive,
        confirmation_ticket=ticket)
    _print(result, args.json)
    if result.get("reason") == "sensitive_comment":
        return 3
    return 0 if result.get("recorded") else 3

def _report(args) -> int:
    client = _client(args)
    checks = []
    for item in args.check or []:
        if "=" not in item:
            _print({"ok": False, "error": "check must be name=status"}, args.json)
            return 2
        name, status = item.split("=", 1)
        checks.append({"name": privacy.sanitize_code(name, fallback="check"),
                       "status": status if status in ("pass", "fail", "unchecked",
                                                      "indeterminate") else "unchecked",
                       "detail_code": None})
    bundle = client.diagnostic_bundle(
        task_id=args.task_id, run_id=args.run_id, scenario_id=args.scenario_id,
        capability_id=args.capability_id, status=args.status,
        failed_stage=args.failed_stage, duration_ms=args.duration_ms,
        retry_count=args.retry_count, checks=checks or None)
    if args.offer:
        if not sys.stdin.isatty():
            _print({"bundle": bundle, "uploaded": False,
                    "error": "interactive_tty_required"}, args.json)
            return 2
        print("This diagnostic bundle excludes prompts, tool arguments, credentials, file paths and raw content.")
        print("content_sha256: %s" % bundle.get("content_sha256"))
        if input("Upload this redacted diagnostic bundle? [y/N] ").strip().lower() not in ("y", "yes"):
            _print({"bundle": bundle, "uploaded": False, "reason": "declined"}, args.json)
            return 0
        result = client.submit_diagnostic(bundle, confirm=True,
                                          preview_sha256=bundle["content_sha256"])
        _print(result, args.json)
        return 0 if result.get("acked") else 3
    if args.upload:
        if not args.confirm or not args.confirm_hash:
            _print({"bundle": bundle, "uploaded": False,
                    "content_sha256": bundle.get("content_sha256"),
                    "hint": "re-run with --upload --confirm --confirm-hash <content_sha256>"},
                   args.json)
            return 2
        result = client.submit_diagnostic(bundle, confirm=True,
                                          preview_sha256=args.confirm_hash)
        _print(result, args.json)
        return 0 if result.get("acked") else 3
    _print({"bundle": bundle, "uploaded": False,
            "content_sha256": bundle.get("content_sha256"),
            "hint": "review the bundle, then re-run with --upload --confirm --confirm-hash <hash>"},
           args.json)
    return 0

def _retention(args) -> int:
    outbox = Outbox(_home(args) / "outbox.db")
    result = outbox.retention_sweep(ack_days=args.ack_days, pending_days=args.pending_days)
    _print({"ok": True, **result}, args.json)
    return 0



def _gateway(args) -> int:
    store = GatewayStore(args.db)
    gateway = TelemetryGateway(store, project_keys=args.project_key or (),
                               admin_token=args.admin_token or "",
                               allow_anonymous=args.allow_anonymous)
    if args.retention_seconds and args.retention_seconds > 0:
        def _retention_loop():
            while True:
                time.sleep(args.retention_seconds)
                try:
                    store.purge_retention()
                except Exception:
                    pass
        threading.Thread(target=_retention_loop, daemon=True).start()
    try:
        server = build_server(gateway, host=args.host, port=args.port)
    except ValueError as error:
        _print({"ok": False, "error": str(error)}, args.json)
        return 2
    print("ovo telemetry gateway listening on http://%s:%d (db=%s)"
          % (args.host, server.server_address[1], args.db))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _dashboard(args) -> int:
    from . import dashboard
    store = GatewayStore(args.db)
    snapshot = store.dashboard_snapshot(days=args.days)
    out = dashboard.write(snapshot, Path(args.out).expanduser(), title=args.title)
    _print({"ok": True, "out": str(out), "days": args.days,
            "events": snapshot["totals"]["events"],
            "truncated": snapshot["truncated"],
            "boundary": "Provider-side observations only; not buyer acceptance "
                        "or economic value."}, args.json)
    return 0


def _eval_candidates(args) -> int:
    from ovo_eval import intake
    store = GatewayStore(args.db)
    candidates = store.eval_candidates(limit=args.limit)
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    existing = set()
    for path in out.glob("*.json"):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        existing.update(str(ref) for ref in doc.get("source_refs") or [])
    written = []
    for candidate in candidates:
        if candidate["source_ref"] in existing:
            continue
        doc = intake.create(
            created_by="ovo-telemetry",
            summary=candidate["summary"],
            consent_ref=candidate["consent_ref"],
            source_refs=[candidate["source_ref"]],
            authorization_refs=[],
            sensitivity="private",
            allowed_use="evaluation_only",
            external_writes=False,
            redaction_checklist={key: False for key in intake.CHECKLIST},
            products=[candidate["product"]],
        )
        written.append(str(intake.write(doc, out)))
    _print({"ok": True, "candidates": len(candidates), "written": len(written),
            "skipped": len(candidates) - len(written), "out": str(out),
            "boundary": "Intake only; not a benchmark case until redaction and "
                        "authorization review."}, args.json)
    return 0


def _doctor(args) -> int:
    home = _home(args)
    consent = ConsentStore(home=home)
    problems = []
    if str(os.environ.get(ENV_DNT, "")).strip().lower() in ("1", "true", "yes", "on"):
        problems.append("DO_NOT_TRACK is set; all scopes are off")
    if not (home / "consent.json").is_file():
        problems.append("consent.json is missing; defaults will be created")
    if not (home / "installation.key").is_file():
        problems.append("installation.key is missing; a new pseudonym will be created")
    _print({"home": str(home),
            "consent_readable": (home / "consent.json").is_file(),
            "outbox_readable": (home / "outbox.db").is_file(),
            "problems": problems,
            "scopes": {name: consent.effective_state(name) for name in SCOPES}},
           args.json)
    return 0 if not problems else 1


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--home", default=argparse.SUPPRESS,
                        help="device-local telemetry directory")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="emit JSON")
    parser = argparse.ArgumentParser(
        prog="ovo-telemetry",
        parents=[common],
        description="OVO telemetry consent, local outbox and ingestion gateway")
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status", parents=[common],
                            help="show consent and local queue state")
    status.set_defaults(func=_status)

    enable = sub.add_parser("enable", parents=[common],
                            help="grant a capture or upload scope")
    enable.add_argument("--scope", required=True, choices=SCOPES)
    enable.add_argument("--endpoint", help="HTTPS ingestion endpoint")
    enable.add_argument("--local", action="store_true",
                        help="capture locally without upload")
    enable.set_defaults(func=_enable)

    disable = sub.add_parser("disable", parents=[common],
                             help="revoke one scope or all upload")
    disable.add_argument("--scope", choices=SCOPES)
    disable.set_defaults(func=_disable)

    onboard = sub.add_parser("onboard", parents=[common],
                             help="interactive or partner agreement onboarding")
    onboard.add_argument("--partner-config")
    onboard.add_argument("--partner-code", "--partner", dest="partner_code")
    onboard.add_argument("--partner-org")
    onboard.add_argument("--partner-grant")
    onboard.add_argument("--endpoint")
    onboard.add_argument("--scope", dest="scopes", action="append",
                         choices=("usage", "outcomes", "diagnostics"))
    onboard.add_argument("--retention-days", type=int, default=30)
    onboard.add_argument("--terms-version", default="partner-v1")
    onboard.add_argument("--yes", action="store_true")
    onboard.set_defaults(func=_onboard)

    enroll = sub.add_parser("enroll", parents=[common],
                            help="organization-level consent for an internal team or signed pilot")
    enroll.add_argument("--org", required=True)
    enroll.add_argument("--grant", required=True,
                        help="organization's approval reference")
    enroll.add_argument("--endpoint", help="HTTPS ingestion endpoint")
    enroll.add_argument("--scope", action="append", choices=SCOPES)
    enroll.add_argument("--confirm", action="store_true")
    enroll.set_defaults(func=_enroll)

    inspect = sub.add_parser("inspect", parents=[common], help="read local events")
    inspect.add_argument("--limit", type=int, default=50)
    inspect.add_argument("--include-acked", action="store_true")
    inspect.add_argument("--dead", action="store_true")
    inspect.set_defaults(func=_inspect)

    export = sub.add_parser("export", parents=[common],
                            help="export local events as JSONL")
    export.add_argument("--out", required=True)
    export.add_argument("--limit", type=int, default=10000)
    export.set_defaults(func=_export)

    purge = sub.add_parser("purge", parents=[common], help="delete every local event")
    purge.add_argument("--yes", action="store_true")
    purge.set_defaults(func=_purge)

    for name, func, help_text in (
            ("flush", _flush, "upload pending events now"),
            ("feedback", _feedback, "submit user feedback"),
            ("report", _report, "build or upload a diagnostic bundle")):
        command = sub.add_parser(name, parents=[common], help=help_text)
        command.add_argument("--product", required=True, choices=PRODUCTS)
        command.add_argument("--version", default="0.0.0")
        command.add_argument("--entrypoint", default="cli")
        command.set_defaults(func=func)
        if name == "flush":
            command.add_argument("--timeout", type=float, default=1.0)
        if name == "feedback":
            command.add_argument("--category", required=True,
                                 choices=("bug", "quality", "usability", "capability_gap",
                                          "reliability", "performance", "trust", "other"))
            command.add_argument("--rating", required=True, type=int, choices=(1, 2, 3, 4, 5))
            command.add_argument("--confirmation", default="agent_reported",
                                 choices=("runtime_observed", "agent_reported",
                                          "user_confirmed", "independently_verified"))
            command.add_argument("--user-confirmed", action="store_true")
            command.add_argument("--allow-sensitive", action="store_true")
            command.add_argument("--comment", default="")
            command.add_argument("--confirm", action="store_true")
            command.add_argument("--task-id")
            command.add_argument("--run-id")
            command.add_argument("--scenario-id")
            command.add_argument("--capability-id")
            command.add_argument("--error-code")
            command.add_argument("--stage")
        if name == "report":
            command.add_argument("--task-id")
            command.add_argument("--run-id")
            command.add_argument("--scenario-id")
            command.add_argument("--capability-id")
            command.add_argument("--status", default="unknown")
            command.add_argument("--failed-stage")
            command.add_argument("--duration-ms", type=int)
            command.add_argument("--retry-count", type=int, default=0)
            command.add_argument("--check", action="append")
            command.add_argument("--upload", action="store_true")
            command.add_argument("--offer", action="store_true")
            command.add_argument("--confirm", action="store_true")
            command.add_argument("--confirm-hash", default="")

    retention = sub.add_parser("retention", parents=[common],
                               help="purge expired local events")
    retention.add_argument("--ack-days", type=int, default=14)
    retention.add_argument("--pending-days", type=int, default=14)
    retention.set_defaults(func=_retention)

    gateway = sub.add_parser("gateway", parents=[common],
                             help="run the ingestion gateway")
    gateway.add_argument("--db", required=True)
    gateway.add_argument("--host", default="127.0.0.1")
    gateway.add_argument("--port", type=int, default=8787)
    gateway.add_argument("--project-key", action="append")
    gateway.add_argument("--admin-token", default="")
    gateway.add_argument("--allow-anonymous", action="store_true")
    gateway.add_argument("--retention-seconds", type=int, default=3600)
    gateway.set_defaults(func=_gateway)

    dashboard = sub.add_parser("dashboard", parents=[common],
                               help="write a static Gateway dashboard")
    dashboard.add_argument("--db", required=True)
    dashboard.add_argument("--out", required=True)
    dashboard.add_argument("--days", type=int, default=30)
    dashboard.add_argument("--title", default="OVO Telemetry")
    dashboard.set_defaults(func=_dashboard)

    eval_candidates = sub.add_parser(
        "eval-candidates", parents=[common],
        help="extract eval intake candidates from the Gateway")
    eval_candidates.add_argument("--db", required=True)
    eval_candidates.add_argument("--out", required=True)
    eval_candidates.add_argument("--limit", type=int, default=50)
    eval_candidates.set_defaults(func=_eval_candidates)

    doctor = sub.add_parser("doctor", parents=[common],
                            help="check local telemetry state")
    doctor.set_defaults(func=_doctor)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "json"):
        args.json = False
    if not hasattr(args, "home"):
        args.home = None
    try:
        return int(args.func(args))
    except ConsentError as error:
        _print({"ok": False, "error": str(error)}, args.json)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
