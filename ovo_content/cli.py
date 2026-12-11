"""Command line for the shared content layer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

from . import (artifacts, boundary, deck, deck_hygiene, deck_inspect, design_systems,
               frontend_compat, language, platforms, policy, research, schema, tables,
               visual_planner, voice)
from .contracts import (CONTENT_ARTIFACT_SCHEMA, EFFECTIVE_CONTENT_POLICY_SCHEMA,
                        PLATFORM_PACK_SCHEMA, PLATFORM_RULE_SCHEMA, SCHEMA_FILES,
                        SOURCE_REGISTRY_SCHEMA, VOICE_PROFILE_SCHEMA)


def _print(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))


def _load_json(path: str) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _cmd_platforms(args: argparse.Namespace) -> int:
    pack = platforms.load_pack(args.pack)
    if args.action == "list":
        _print(platforms.stats(pack))
        return 0
    if args.action == "validate":
        errors = platforms.validate_pack(pack)
        _print({"ok": not errors, "errors": errors, "digest": platforms.pack_digest(pack)})
        return 0 if not errors else 1
    if args.action == "diff":
        _print(platforms.diff(pack))
        return 0
    if args.action == "show":
        if args.platform not in pack["platforms"]:
            print("unknown platform: %s" % args.platform, file=sys.stderr)
            return 2
        _print({"platform": args.platform,
                "rules": pack["platforms"][args.platform]["rules"],
                "sources": pack["platforms"][args.platform]["sources"]})
        return 0
    raise SystemExit(2)


def _cmd_pack(args: argparse.Namespace) -> int:
    pack = platforms.load_pack(args.pack)
    _print({"digest": platforms.pack_digest(pack), "stats": platforms.stats(pack)})
    return 0


def _is_review(value: Dict[str, Any]) -> bool:
    return (value.get("schema") == deck.SCHEMA and "findings" in value
            and "verdict" in value)


def _cmd_deck(args: argparse.Namespace) -> int:
    if args.action == "inspect":
        redline = deck_hygiene.load_redline_policy(args.redline) if getattr(args, "redline", "") else None
        payload = deck_inspect.inspect_deck(
            args.file,
            mode=getattr(args, "mode", "auto"),
            redline=redline,
            chrome=getattr(args, "chrome", ""),
        )
        result = payload["review"]
        if args.json:
            _print(payload)
        else:
            print("%s (%s) · %s · %d error / %d warning · %d pages"
                  % (Path(args.file).name, payload["kind"], result["verdict"],
                     result["counts"]["error"], result["counts"]["warning"],
                     result.get("checked", {}).get("pages", 0)))
            for item in result.get("findings") or []:
                page = "p%s " % item["page"] if item.get("page") else ""
                print("- %s[%s] %s%s" % (item["severity"], item["code"], page, item["detail"]))
        return 0 if result["ok"] else 1
    if args.action == "diff":
        if Path(args.old).suffix.lower() != ".json" or Path(args.new).suffix.lower() != ".json":
            result = deck_inspect.diff_decks(args.old, args.new, chrome=getattr(args, "chrome", ""))
            if args.json:
                _print(result)
            else:
                pc = result["pages"]["counts"]
                rc = result["review"]["counts"]
                print("pages %d → %d · added %d · removed %d · moved %d · changed %d"
                      % (pc["pages_before"], pc["pages_after"], pc["added"], pc["removed"],
                         pc.get("moved", 0), pc["changed"]))
                print("review %s → %s · resolved %d · new %d（error %d）"
                      % (result["review"]["verdict"]["before"], result["review"]["verdict"]["after"],
                         rc["resolved"], rc["new"], rc["new_errors"]))
            return 1 if result["review"]["regressions"] else 0
        old, new = _load_json(args.old), _load_json(args.new)
        if _is_review(old) and _is_review(new):
            result = deck.diff_reviews(old, new)
            if args.json:
                _print(result)
            else:
                counts = result["counts"]
                print("%s → %s · resolved %d · persisting %d · new %d（error %d）"
                      % (result["verdict"]["before"], result["verdict"]["after"],
                         counts["resolved"], counts["persisting"], counts["new"],
                         counts["new_errors"]))
                for row in result["regressions"]:
                    print("! new error p%s %s %s"
                          % (row.get("page"), row.get("code"), row.get("detail")))
                print(result["summary"])
            return 1 if result["regressions"] else 0
        result = deck.diff_documents(old, new)
        if args.json:
            _print(result)
        else:
            counts = result["counts"]
            print("pages %d → %d · added %d · removed %d · moved %d · changed %d"
                  % (counts["pages_before"], counts["pages_after"],
                     counts["added"], counts["removed"], counts.get("moved", 0),
                     counts["changed"]))
            for row in result["removed"]:
                print("- removed p%d %s" % (row["page"], row["title"]))
            for row in result["added"]:
                print("+ added p%d %s" % (row["page"], row["title"]))
            for row in result.get("moved") or []:
                print("→ moved p%d → p%d %s" % (row["from"], row["to"], row["title"]))
            for row in result["changed"]:
                print("~ p%d %s" % (row["page"], ", ".join(row["fields"])))
        return 0
    doc = _load_json(args.file)
    result = deck.review(doc)
    waivers_path = getattr(args, "waivers", "")
    if waivers_path:
        waivers = _load_json(waivers_path)
        if isinstance(waivers, dict):
            waivers = waivers.get("waivers") or []
        result["discharge"] = deck.discharge(result["findings"], waivers)
    if args.json:
        _print(result)
    else:
        print("%s · %d error / %d warning · %d pages"
              % (result["verdict"], result["counts"]["error"],
                 result["counts"]["warning"], result.get("checked", {}).get("pages", 0)))
        for item in result.get("findings") or []:
            page = ""
            if item.get("page"):
                page = "p%s " % item["page"]
                if item.get("page_label") and str(item["page_label"]) != str(item["page"]):
                    page = "p%s（页标 %s） " % (item["page"], item["page_label"])
            print("- %s[%s] %s%s" % (item["severity"], item["code"], page, item["detail"]))
        if result.get("discharge"):
            row = result["discharge"]
            print("waived %d · outstanding %d"
                  % (row["counts"]["waived"], row["counts"]["outstanding"]))
            for item in row["outstanding"]:
                print("! outstanding %s %s" % (item.get("id"), item.get("detail")))
        print(result["boundary"])
    if result.get("discharge") and not result["discharge"]["ok"]:
        return 1
    return 0 if result["ok"] else 1


def _cmd_boundary(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8")
    result = boundary.audit_text(text)
    if args.json:
        _print(result)
    else:
        print(boundary.summarize(result))
        for item in result.get("findings") or []:
            line = "L%s " % item["line"] if item.get("line") else ""
            print("- %s[%s] %s%s" % (item["severity"], item["code"], line, item["detail"]))
    return 0 if result["ok"] else 1


def _cmd_tables(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8")
    result = tables.review_markdown(text)
    if args.json:
        _print(result)
    else:
        print(tables.summarize(result))
        for item in result.get("findings") or []:
            print("- L%s [%s] %s" % (item.get("line"), item["code"], item["detail"]))
        print(result["boundary"])
    return 0 if result["ok"] else 1


def _cmd_language(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8")
    result = language.audit_text(text, profile=args.profile)
    if args.json:
        _print(result)
    else:
        print(language.summarize(result))
        for item in result.get("findings") or []:
            line = "L%s " % item["line"] if item.get("line") else ""
            print("- %s[%s] %s%s" % (item["severity"], item["code"], line, item["detail"]))
    return 0 if result["ok"] else 1


def _cmd_policy(args: argparse.Namespace) -> int:
    pack = platforms.load_pack(args.pack)
    request = _load_json(args.request)
    profile = _load_json(args.profile) if args.profile else None
    business = _load_json(args.business) if args.business else {}
    record = policy.compile_policy(request, pack, profile=profile, business=business)
    if args.validate:
        errors = schema.validate(record, EFFECTIVE_CONTENT_POLICY_SCHEMA)
        record = dict(record, validation={"ok": not errors, "errors": errors})
    _print(record)
    return 0


def _cmd_voice(args: argparse.Namespace) -> int:
    profile = voice.load_profile(args.file)
    errors = voice.validate_profile(profile)
    if errors:
        _print({"ok": False, "errors": errors})
        return 1
    _print({"ok": True, "profile": voice.describe(profile)})
    return 0


def _cmd_artifact(args: argparse.Namespace) -> int:
    doc = _load_json(args.file)
    errors = artifacts.validate_artifact(doc)
    _print({"ok": not errors, "errors": errors,
            "summary": artifacts.summary(doc) if not errors else None})
    return 0 if not errors else 1


def _cmd_research(args: argparse.Namespace) -> int:
    doc = research.load_registry(args.registry)
    if args.action == "validate":
        errors = research.validate_registry(doc)
        _print({"ok": not errors, "errors": errors, "digest": research.digest(doc)})
        return 0 if not errors else 1
    if args.action == "list":
        _print({"owner": doc.get("owner"), "count": len(doc["sources"]),
                "sources": [{"source_id": item["source_id"], "status": item["status"],
                             "product_refs": item["product_refs"]}
                            for item in doc["sources"]]})
        return 0
    if args.action == "coverage":
        _print({"product": args.product,
                "sources": [item["source_id"] for item in research.coverage(doc, args.product)]})
        return 0
    raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ovo-content")
    sub = parser.add_subparsers(dest="command", required=True)

    platforms_cmd = sub.add_parser("platforms")
    platforms_sub = platforms_cmd.add_subparsers(dest="action", required=True)
    for action in ("list", "validate", "diff"):
        item = platforms_sub.add_parser(action)
        item.add_argument("--pack", default=None)
    show = platforms_sub.add_parser("show")
    show.add_argument("platform")
    show.add_argument("--pack", default=None)

    pack_cmd = sub.add_parser("pack")
    pack_sub = pack_cmd.add_subparsers(dest="action", required=True)
    digest = pack_sub.add_parser("digest")
    digest.add_argument("--pack", default=None)

    deck_cmd = sub.add_parser("deck", help="按声明的主线、要点与版式规则审查一份 deck")
    deck_sub = deck_cmd.add_subparsers(dest="action", required=True)
    deck_review = deck_sub.add_parser("review")
    deck_review.add_argument("file", help="ovo.deck-review/1 JSON")
    deck_review.add_argument("--json", action="store_true")
    deck_review.add_argument("--waivers", default="",
                             help="逐条豁免：{\"waivers\": [{\"id\", \"reason\"}]}；未豁免的 error 仍拦截")
    deck_inspect_cmd = deck_sub.add_parser("inspect", help="直接审查 .html / .pptx / .json deck（含红线与卫生检查）")
    deck_inspect_cmd.add_argument("file", help=".html / .pptx / .json 文件路径")
    deck_inspect_cmd.add_argument("--mode", choices=("auto", "brief", "creative"), default="auto")
    deck_inspect_cmd.add_argument("--redline", default="", help="保密红线词表（JSON 或按行文本）")
    deck_inspect_cmd.add_argument("--chrome", default="", help="Chrome/Chromium 路径")
    deck_inspect_cmd.add_argument("--json", action="store_true")
    deck_diff = deck_sub.add_parser("diff", help="比较两版 deck：新增、删除、移动与回归")
    deck_diff.add_argument("old", help="旧版 .pptx / .html / .json")
    deck_diff.add_argument("new", help="新版 .pptx / .html / .json")
    deck_diff.add_argument("--chrome", default="", help="Chrome/Chromium 路径")
    deck_diff.add_argument("--json", action="store_true")

    boundary_cmd = sub.add_parser("boundary", help="检查报告的证据边界是否只出现在文末")
    boundary_sub = boundary_cmd.add_subparsers(dest="action", required=True)
    boundary_check = boundary_sub.add_parser("check")
    boundary_check.add_argument("file", help="Markdown 报告")
    boundary_check.add_argument("--json", action="store_true")

    tables_cmd = sub.add_parser("tables", help="检查组织清单是否声明角色与来源")
    tables_sub = tables_cmd.add_subparsers(dest="action", required=True)
    tables_check = tables_sub.add_parser("check")
    tables_check.add_argument("file", help="Markdown 报告")
    tables_check.add_argument("--json", action="store_true")

    language_cmd = sub.add_parser("language", help="检查报告和 deck 的业务语言")
    language_sub = language_cmd.add_subparsers(dest="action", required=True)
    language_check = language_sub.add_parser("check")
    language_check.add_argument("file", help="Markdown 报告")
    language_check.add_argument("--profile", choices=("business", "technical"), default="business")
    language_check.add_argument("--json", action="store_true")
    language_contract = language_sub.add_parser("contract")
    language_contract.add_argument("--kind", choices=("report", "deck", "plan"), default="report")

    policy_cmd = sub.add_parser("policy")
    policy_sub = policy_cmd.add_subparsers(dest="action", required=True)
    compile_cmd = policy_sub.add_parser("compile")
    compile_cmd.add_argument("--request", required=True)
    compile_cmd.add_argument("--profile", default=None)
    compile_cmd.add_argument("--business", default=None)
    compile_cmd.add_argument("--pack", default=None)
    compile_cmd.add_argument("--validate", action="store_true")

    voice_cmd = sub.add_parser("voice")
    voice_sub = voice_cmd.add_subparsers(dest="action", required=True)
    voice_validate = voice_sub.add_parser("validate")
    voice_validate.add_argument("file")

    artifact_cmd = sub.add_parser("artifact")
    artifact_sub = artifact_cmd.add_subparsers(dest="action", required=True)
    artifact_validate = artifact_sub.add_parser("validate")
    artifact_validate.add_argument("file")

    research_cmd = sub.add_parser("research")
    research_sub = research_cmd.add_subparsers(dest="action", required=True)
    for action in ("validate", "list"):
        item = research_sub.add_parser(action)
        item.add_argument("--registry", default=None)
    coverage_cmd = research_sub.add_parser("coverage")
    coverage_cmd.add_argument("product", choices=("askovo", "folovo", "growovo", "verovo"))
    coverage_cmd.add_argument("--registry", default=None)

    schema_cmd = sub.add_parser("schema")
    schema_sub = schema_cmd.add_subparsers(dest="action", required=True)
    schema_show = schema_sub.add_parser("show")
    schema_show.add_argument("uri", choices=sorted(SCHEMA_FILES))

    themes_cmd = sub.add_parser("themes", help="查看 12 套跨界美学配色与版式体系，或导出视觉画廊 HTML")
    themes_sub = themes_cmd.add_subparsers(dest="action", required=True)
    themes_list = themes_sub.add_parser("list")
    themes_list.add_argument("--json", action="store_true")
    themes_show = themes_sub.add_parser("showcase")
    themes_show.add_argument("--out", required=True, help="输出视觉画廊 HTML 路径")

    compat_cmd = sub.add_parser("compat", help="检查公众号 / HTML / Deck 前端渲染适配")
    compat_sub = compat_cmd.add_subparsers(dest="action", required=True)
    compat_check = compat_sub.add_parser("check")
    compat_check.add_argument("file", help="HTML 文件路径")
    compat_check.add_argument("--format", dest="fmt", choices=("wechat", "html", "deck"), default="html")
    compat_check.add_argument("--json", action="store_true")

    vis_cmd = sub.add_parser("visuals", help="按文本章节规划对应配图与视觉素材位")
    vis_sub = vis_cmd.add_subparsers(dest="action", required=True)
    vis_plan = vis_sub.add_parser("plan")
    vis_plan.add_argument("file", help="Markdown 文稿路径")
    vis_plan.add_argument("--format", dest="fmt", choices=("wechat", "html", "deck"), default="wechat")
    vis_plan.add_argument("--json", action="store_true")
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "platforms":
        return _cmd_platforms(args)
    if args.command == "pack":
        return _cmd_pack(args)
    if args.command == "deck":
        return _cmd_deck(args)
    if args.command == "boundary":
        return _cmd_boundary(args)
    if args.command == "tables":
        return _cmd_tables(args)
    if args.command == "language":
        if args.action == "contract":
            print(language.business_contract(args.kind))
            return 0
        return _cmd_language(args)
    if args.command == "policy":
        return _cmd_policy(args)
    if args.command == "voice":
        return _cmd_voice(args)
    if args.command == "artifact":
        return _cmd_artifact(args)
    if args.command == "research":
        return _cmd_research(args)
    if args.command == "schema":
        _print(schema.load_schema(args.uri))
        return 0
    if args.command == "themes":
        if args.action == "list":
            rows = design_systems.list_themes()
            if args.json:
                _print(rows)
            else:
                for row in rows:
                    print(f"{row['id']:<22} [{row['polarity']:<5}] {row['name']} | {row['art_style']} ({row['motif']})")
            return 0
        out = Path(args.out).expanduser().resolve()
        design_systems.render_showcase_html(out)
        print(str(out))
        return 0
    if args.command == "compat":
        res = frontend_compat.audit_html_file(args.file, args.fmt)
        if args.json:
            _print(res)
        else:
            print("%s (%s) · %d error / %d warning"
                  % (res["verdict"], res["format"], res["counts"]["error"], res["counts"]["warning"]))
            for item in res["findings"]:
                print("- %s[%s] %s" % (item["severity"], item["code"], item["detail"]))
        return 0 if res["ok"] else 1
    if args.command == "visuals":
        text = Path(args.file).read_text(encoding="utf-8")
        res = visual_planner.plan_visuals_for_document(text, target_format=args.fmt, title=Path(args.file).stem)
        if args.json:
            _print(res)
        else:
            s = res["summary"]
            print("format=%s · images=%d · tables=%d · planned=%d · needs_sourcing=%d"
                  % (res["format"], s["embedded_images"], s["table_sections"], s["planned_slots"], s["needs_sourcing"]))
            for slot in res["slots"]:
                print("- %s [%s] %s → %s" % (slot["slot_id"], slot["status"], slot["anchor_heading"], slot["sourcing_brief"]))
        return 0
    parser.error("unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
