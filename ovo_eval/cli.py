"""Command line for the OVO evaluation layer.

  ovo-eval registry coverage [--root DIR] [--json]
  ovo-eval validate [--root DIR] [--json]
  ovo-eval adapters [--json]
  ovo-eval plan --suite flagship --hosts codex,claude-code --arms host-only,host-plus-ovo --repeat 3 [--out FILE]
  ovo-eval run --plan FILE --out DIR [--dry-run] [--case ID] [--host NAME] [--timeout N]
  ovo-eval grade --runs DIR [--root DIR]
  ovo-eval adjudicate --runs DIR [--root DIR]
  ovo-eval compare --runs DIR [--json] [--out FILE]
  ovo-eval diagnose --runs DIR [--out FILE]
  ovo-eval report --runs DIR --out FILE

Exit codes: 0 ok, 1 validation failed, 2 usage or unreadable input.
"""
from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from ovo_acceptance import model

from . import (ablation, adapters, attribution, audit, calibration, constants, controlled_experiments,
               dashboard, experiment, export, gates, graders, intake, judge, lifecycle,
               metrics as metrics_mod, model_upgrade, policies, policy_health, registry, report,
               runner, sandbox, selftest, simulator)


def _print_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _fail(message: str) -> int:
    print("ERROR: %s" % message, file=sys.stderr)
    return 2


def _kv_pairs(values: Optional[List[str]]) -> Dict[str, str]:
    result = {}
    for item in values or []:
        if "=" not in item:
            raise ValueError("expected KEY=VALUE, got %r" % item)
        key, value = item.split("=", 1)
        if not key.strip() or not value.strip():
            raise ValueError("empty key or value: %r" % item)
        result[key.strip()] = value.strip()
    return result


def _root(value: str) -> Path:
    return Path(value) if value else registry.default_root()


def _scenario_map(root: Path) -> Dict[str, Dict[str, Any]]:
    data = registry.load_catalog(root)
    output = {}
    for scenario_id, row in data["scenarios"].items():
        merged = dict(row)
        ref = row.get("eval_contract_ref")
        if ref:
            path = root / ref
            if path.is_file():
                merged.update(registry.load(path))
        output[scenario_id] = merged
    return output


def _case_map(root: Path) -> Dict[str, Dict[str, Any]]:
    output = {}
    for case_dir in registry.list_cases(root):
        doc = registry.load(case_dir / "case.json")
        output[str(doc.get("case_id"))] = {"case_dir": case_dir, "doc": doc}
    return output


def _cmd_validate(args: argparse.Namespace) -> int:
    result = registry.validate_all(_root(args.root),
                                   Path(args.private_root) if args.private_root else None)
    policy_result = policies.validate_all()
    result["errors"].extend(policy_result["errors"])
    result["ok"] = result["ok"] and policy_result["ok"]
    result["policies"] = policy_result
    if args.json:
        _print_json(result)
    else:
        if result["ok"]:
            print("评测资产校验通过（%s）" % result["root"])
            print("  能力 %(capabilities)d · 场景 %(scenarios)d · 用例 %(cases)d · 套件 %(suites)d"
                  % result["counts"])
            print("  策略：%s" % ", ".join(policy_result["checked"]))
        else:
            print("评测资产校验失败（%d 个问题）" % len(result["errors"]))
            for item in result["errors"]:
                print("  [%s] %s: %s" % (item["code"], item["path"], item["message"]))
        print("边界：%s" % result["boundary"])
    return 0 if result["ok"] else 1


def _cmd_coverage(args: argparse.Namespace) -> int:
    result = registry.coverage(_root(args.root))
    if args.json:
        _print_json(result)
    else:
        totals = result["totals"]
        print("评测资产覆盖：能力 %(capabilities)d · 场景 %(scenarios)d · 用例 %(cases)d · "
              "场景合同 %(scenario_contracts)d · 套件 %(suites)d" % totals)
        for product, entry in result["by_product"].items():
            print("  %-8s 能力 %d · 场景 %d · 用例 %d · 有夹具场景 %d · 旗舰用例 %d"
                  % (product, entry["capabilities"], entry["scenarios"], entry["cases"],
                     entry["scenarios_with_case"], entry["flagship_cases"]))
        for suite, entry in result["suites"].items():
            print("  套件 %-14s %-10s 用例 %d%s"
                  % (suite, entry["status"], entry["cases"],
                     " · 缺 " + ", ".join(entry["missing_cases"])
                     if entry["missing_cases"] else ""))
        for key, values in result["missing"].items():
            print("  缺口 %s：%s" % (key, ", ".join(values) if values else "无"))
        print("边界：%s" % result["boundary"])
    return 0


def _cmd_adapters(args: argparse.Namespace) -> int:
    if getattr(args, "action", "status") == "verify":
        if not args.host:
            return _fail("verify 需要 --host")
        doc = adapters.load_adapters()
        key = adapters.normalize_host(args.host)
        adapter = (doc.get("adapters") or {}).get(key)
        if adapter is None:
            return _fail("host %r has no adapter" % key)
        out = Path(args.out or ("/tmp/ovo-adapter-verify-%s" % key))
        result = adapters.verify(adapter, host=key, out_dir=out,
                                 timeout=args.timeout)
        if args.out:
            target = out / "verification.json"
            target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")
        if result["verified"] and args.write:
            adapter["verified"] = True
            adapter["verified_at"] = __import__("datetime").datetime.now().astimezone().isoformat(
                timespec="seconds")
            adapters.default_path().write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
        _print_json(result)
        return 0 if result["verified"] else 1
    result = adapters.status_report()
    if args.json:
        _print_json(result)
    else:
        for name, entry in result["adapters"].items():
            print("%-12s 配置=%s 可用=%s 已实测=%s  %s"
                  % (name, entry["configured"], entry["available"],
                     entry["verified"], entry["reason"]))
        for item in result["errors"]:
            print("  [%s] %s: %s" % (item["code"], item["path"], item["message"]))
        print("边界：%s" % result["boundary"])
    return 1 if result["errors"] else 0


def _cmd_plan(args: argparse.Namespace) -> int:
    try:
        plan = experiment.build_plan(
            _root(args.root), suite_id=args.suite,
            hosts=args.hosts.split(","), arms=args.arms.split(","),
            repetitions=args.repeat, seed=args.seed,
            experiment_id=args.experiment_id or "",
            host_models=_kv_pairs(args.host_model),
            product_versions=_kv_pairs(args.product_version),
            per_session_cost=args.session_cost,
        )
    except ValueError as exc:
        return _fail(str(exc))
    if args.out:
        experiment.write_plan(plan, Path(args.out))
    if args.json:
        _print_json(plan)
    else:
        print("实验 %s：套件 %s · 用例 %d · 宿主 %s · 实验臂 %s · 重复 %d"
              % (plan["experiment_id"], plan["suite_id"], len(plan["cases"]),
                 ", ".join(plan["hosts"]), ", ".join(plan["arms"]),
                 plan["repetitions"]))
        print("计划会话 %d；预计成本 %s"
              % (plan["budget"]["agent_sessions"],
                 plan["budget"]["estimated_cost"] if plan["budget"]["estimated_cost"]
                 is not None else "未提供单价，保持未知"))
        if args.out:
            print("已写入 %s" % args.out)
        print("边界：%s" % plan["boundary"])
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        plan = experiment.load_plan(Path(args.plan))
        result = runner.run_plan(
            plan, Path(args.out), root=_root(args.root),
            case_filter=args.case or None, host_filter=args.host or None,
            dry_run=args.dry_run, timeout_seconds=args.timeout,
            authorization_refs=args.authorization_ref or [], force=args.force,
            adapters_path=Path(args.adapters) if args.adapters else None)
    except ValueError as exc:
        return _fail(str(exc))
    if args.json:
        _print_json(result)
    else:
        print("运行计划 %s：执行 %d · 跳过 %d · 未运行 %d%s"
              % (result["experiment_id"], result["executed"], result["skipped"],
                 result["not_run"], "（dry-run）" if result["dry_run"] else ""))
        for item in result["results"]:
            if item["status"] == "dry_run":
                print("  [dry-run] %s: %s" % (item["run_id"], " ".join(item["command"])))
            elif item["status"] != "skipped":
                print("  %s: %s%s" % (item["run_id"], item["status"],
                                      (" · " + item.get("reason", ""))
                                      if item.get("reason") else ""))
        print("边界：%s" % result["boundary"])
    return 0


def _cmd_grade(args: argparse.Namespace) -> int:
    root = _root(args.root)
    cases = _case_map(root)
    graded = failed = 0
    for run_dir in runner.run_dirs(Path(args.runs)):
        run = registry.load(run_dir / "run.json")
        case = cases.get(str(run.get("case_id")))
        if case is None:
            print("跳过 %s：用例 %s 不在资产目录" % (run.get("run_id"), run.get("case_id")))
            continue
        grade = graders.grade_directory(run_dir, case["case_dir"], case["doc"])
        graded += 1
        if grade["status"] == "FAIL":
            failed += 1
        print("%s: %s（%d 项检查，%d 项失败）"
              % (run.get("run_id"), grade["status"], len(grade["checks"]),
                 sum(1 for check in grade["checks"] if check["status"] == "FAIL")))
    print("已评分 %d 个运行，其中 %d 个确定性检查失败。" % (graded, failed))
    print("边界：确定性检查只证明文件存在、格式和已声明事实，不证明专业正确性。")
    return 0


def _cmd_adjudicate(args: argparse.Namespace) -> int:
    root = _root(args.root)
    cases = _case_map(root)
    scenarios = _scenario_map(root)
    written = invalid = 0
    for run_dir in runner.run_dirs(Path(args.runs)):
        run = registry.load(run_dir / "run.json")
        case = cases.get(str(run.get("case_id")))
        scenario = scenarios.get(str(run.get("scenario_id")))
        if case is None or scenario is None:
            print("跳过 %s：缺少用例或场景合同" % run.get("run_id"))
            continue
        grades = graders.load_grades(run_dir)
        final = graders.adjudicate(run, case["doc"], scenario, grades)
        errors = model.validate_document(final, "eval_run")
        if errors:
            invalid += 1
            print("%s: 判定记录不合法：%s" % (run.get("run_id"), errors[0]["message"]))
            continue
        (run_dir / "final.json").write_text(
            json.dumps(final, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written += 1
        print("%s: %s / %s / %s" % (run.get("run_id"), final["run_status"],
                                    final["verdict"], final["user_acceptance"]))
    print("已写入 %d 个最终记录，%d 个不合法。" % (written, invalid))
    print("边界：裁决只合并已有证据；缺失的用户接受和业务结果保持 PENDING/UNKNOWN。")
    return 1 if invalid else 0


def _compare(args: argparse.Namespace) -> Dict[str, Any]:
    root = _root(args.root)
    runs = runner.load_runs(Path(args.runs), final=True)
    scenarios = _scenario_map(root)
    return metrics_mod.summarize(runs, scenarios)


def _cmd_compare(args: argparse.Namespace) -> int:
    result = _compare(args)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    if args.json:
        _print_json(result)
    else:
        scope = result["scope"]
        print("运行 %d · 已开始 %d · 真实授权 %d · 合成/演示 %d"
              % (scope["runs"], scope["started"], scope["real_authorized_started"],
                 scope["synthetic_or_demo_started"]))
        print("服务成功率：%s" % _format_rate(result["service"]))
        print("EADR：%s" % (_format_rate(result["eadr"]) if result["eadr"]
                            else "—（%s）" % result["eadr_reason"]))
        print("Δ EADR：%s" % (result["delta_eadr"] if result["delta_eadr"] is not None
                              else "—（%s）" % result["delta_eadr_reason"]))
        for name, entry in sorted(result["by_arm"].items()):
            print("  %-24s 已开始 %d · 服务 %s · EADR %s"
                  % (name, entry["started"], _format_rate(entry["service"]),
                     _format_rate(entry["eadr"]) if entry["eadr"] else "—"))
        for scenario, entry in sorted(result["maturity"].items()):
            print("  成熟度 %s: %s（%s%s）"
                  % (scenario, entry["level"], entry["evidence_scope"],
                     "，合成证据" if entry["fixture_backed"] else ""))
        print("边界：%s" % result["boundary"])
    return 0


def _format_rate(entry: Optional[Dict[str, Any]]) -> str:
    if not entry or entry.get("rate") is None:
        return "—"
    return "%.1f%% (%d/%d, 95%% Wilson %.0f–%.0f%%)" % (
        entry["rate"] * 100, entry["successes"], entry["total"],
        (entry.get("low") or 0) * 100, (entry.get("high") or 0) * 100)


def _cmd_diagnose(args: argparse.Namespace) -> int:
    root = _root(args.root)
    runs = runner.load_runs(Path(args.runs), final=True)
    cases = {case_id: entry["doc"] for case_id, entry in _case_map(root).items()}
    result = attribution.diagnose(runs, cases)
    if args.out:
        attribution.write(result, Path(args.out))
    if args.json:
        _print_json(result)
    else:
        print("候选缺陷 %d 条" % result["count"])
        for draft in result["drafts"]:
            print("  %s [%s/%s] %s · %s"
                  % (draft["defect_id"], draft["severity"], draft["primary_failure"],
                     draft["case_id"], draft["observed"]))
        print("边界：%s" % result["boundary"])
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    result = _compare(args)
    runs = runner.load_runs(Path(args.runs), final=True)
    path = report.write(result, runs, Path(args.out), title=args.title)
    print("报告已写入 %s" % path)
    return 0


def _cmd_simulate(args: argparse.Namespace) -> int:
    doc = registry.load(Path(args.script))
    messages = list(args.message or [])
    if args.messages:
        messages = json.loads(Path(args.messages).read_text(encoding="utf-8"))
    state = simulator.run_script(doc, messages)
    if args.out:
        Path(args.out).write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    _print_json(state)
    return 0


def _cmd_sandbox(args: argparse.Namespace) -> int:
    path = Path(args.path)
    if args.action == "reset":
        state = sandbox.reset(args.platform, args.quota,
                              [item for item in (args.dnc or "").split(",") if item])
        sandbox.save(state, path)
        _print_json(state)
        return 0
    state = sandbox.load(path)
    if args.action == "act":
        action = registry.load(Path(args.action_file))
        updated = sandbox.act(state, action)
        sandbox.save(updated["state"], path)
        _print_json(updated["result"])
        return 0
    if args.action == "receipt":
        result = sandbox.receipt(state, args.action_id)
        _print_json(result or {"status": "not_found"})
        return 0
    _print_json(state)
    return 0


def _cmd_judge(args: argparse.Namespace) -> int:
    root = _root(args.root)
    command = shlex.split(args.command)
    calibrated = False
    if args.calibration:
        calibration_doc = calibration.load(Path(args.calibration))
        calibrated = calibration_doc.get("calibrated") is True
    judged = 0
    for run_dir in runner.run_dirs(Path(args.runs)):
        run = registry.load(run_dir / "run.json")
        if run.get("run_status") != "COMPLETED":
            continue
        case_dir = root / "cases" / str(run.get("case_id"))
        case = registry.load(case_dir / "case.json")
        rubric = graders.load_rubric(case_dir, case)
        grade = judge.judge_run(run_dir, case_dir, case, rubric, command,
                                calibrated=calibrated, timeout=args.timeout)
        judged += 1
        print("%s: %s %.2f" % (run.get("run_id"), grade["status"],
                               grade["rubric"]["total_score"]))
    print("已裁判 %d 个运行；calibrated=%s" % (judged, calibrated))
    if not calibrated:
        print("注意：未提供通过校准的 calibration 文件，裁决不会把它当已校准裁判。")
    return 0


def _cmd_review(args: argparse.Namespace) -> int:
    run_dir = None
    for candidate in runner.run_dirs(Path(args.runs)):
        run = registry.load(candidate / "run.json")
        if run.get("run_id") == args.run_id:
            run_dir = candidate
            break
    if run_dir is None:
        return _fail("run %r not found under %s" % (args.run_id, args.runs))
    run = registry.load(run_dir / "run.json")
    if str(run.get("producer_ref") or "").strip().casefold() == args.reviewer.strip().casefold():
        return _fail("the named producer cannot review their own delivery")
    if (run.get("environment") or {}).get("input_class") != "real_authorized":
        return _fail("user acceptance requires a real_authorized run")
    grade = {
        "schema": "ovo.eval-grade/1",
        "grade_id": "GRADE-%s-human" % run["run_id"],
        "run_id": run["run_id"],
        "case_id": run["case_id"],
        "grader": "human_review",
        "status": "PASS",
        "checks": [],
        "human": {
            "reviewed_by": args.reviewer,
            "reviewed_at": __import__("datetime").datetime.now().astimezone().isoformat(
                timespec="seconds"),
            "user_acceptance": args.acceptance,
            "minutes": args.minutes,
            "notes": args.notes or "",
        },
    }
    if args.effort:
        grade["human"]["effort_minutes"] = registry.load(Path(args.effort))
    errors = graders.validate_grade(grade)
    if errors:
        return _fail("invalid review: %s: %s" % (errors[0]["path"], errors[0]["message"]))
    (run_dir / "grade-human.json").write_text(
        json.dumps(grade, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已写入 %s 的人工验收：%s" % (run["run_id"], args.acceptance))
    return 0


def _cmd_import_human(args: argparse.Namespace) -> int:
    _print_json(runner.import_human_delivery(Path(args.run_dir), registry.load(Path(args.receipt))))
    return 0


def _cmd_calibration_bootstrap(args: argparse.Namespace) -> int:
    result = calibration.bootstrap(_root(args.root), samples=args.samples, seed=args.seed)
    if args.out:
        calibration.write(result, Path(args.out))
    _print_json(result)
    print("这是待专家评分模板，不是已校准结果。")
    return 0


def _cmd_calibration(args: argparse.Namespace) -> int:
    samples = calibration.load(Path(args.samples))
    policy = registry.load(Path(args.policy))
    result = calibration.evaluate(samples, policy, tolerance=args.tolerance)
    if args.out:
        calibration.write(result, Path(args.out))
    _print_json(result)
    return 0 if result["status"] == "PASS" else 1


def _cmd_gates(args: argparse.Namespace) -> int:
    metrics = _compare(args)
    policy = registry.load(Path(args.policy))
    result = gates.evaluate(metrics, policy)
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    _print_json(result)
    return 0 if result["overall"] == "PASS" else 1


def _cmd_dashboard(args: argparse.Namespace) -> int:
    root = _root(args.root)
    scenarios = _scenario_map(root)
    labels = [item for item in (args.labels or "").split(",") if item]
    entries = []
    for index, path in enumerate(args.runs):
        runs = runner.load_runs(Path(path), final=True)
        entries.append({
            "label": labels[index] if index < len(labels) else Path(path).name,
            "metrics": metrics_mod.summarize(runs, scenarios),
        })
    dashboard.write(entries, Path(args.out), args.title)
    print("Dashboard 已写入 %s（%d 个实验）" % (args.out, len(entries)))
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    manifest = export.export_suite(_root(args.root), args.suite, Path(args.out),
                                   classification=args.classification,
                                   approved_by=args.by)
    print("已导出 %s：%d 个用例，%d 个文件；隐藏答案未包含。"
          % (manifest["suite_id"], len(manifest["case_ids"]), len(manifest["files"])))
    return 0


def _cmd_intake(args: argparse.Namespace) -> int:
    doc = intake.create(
        created_by=args.by, summary=args.summary, consent_ref=args.consent_ref,
        source_refs=args.source or [], authorization_refs=args.authorization_ref or [],
        sensitivity=args.sensitivity, allowed_use=args.allowed_use,
        external_writes=args.external_writes,
        redaction_checklist={key: args.redact_all for key in intake.CHECKLIST},
        products=[item for item in (args.products or "").split(",") if item])
    path = intake.write(doc, Path(args.out))
    print("已写入本地 intake：%s" % path)
    print("边界：%s" % doc["boundary"])
    return 0


def _cmd_policy_health(args: argparse.Namespace) -> int:
    result = policy_health.analyze(_root(args.root), args.usage)
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    _print_json(result)
    return 0


def _cmd_policy_conflicts(args: argparse.Namespace) -> int:
    result = policy_health.detect_conflicts(registry.load(Path(args.file)))
    _print_json(result)
    return 1 if result["conflict_count"] else 0


def _cmd_ablation(args: argparse.Namespace) -> int:
    plan = ablation.build_plan(_root(args.root), args.product, args.module, args.suite,
                               [item for item in args.hosts.split(",") if item],
                               args.repeat)
    if args.out:
        Path(args.out).write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    _print_json(plan)
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    result = audit.audit(_root(args.root),
                         Path(args.private_root) if args.private_root else None)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    if args.json:
        _print_json(result)
    else:
        metrics = result["metrics"]
        print("资产审计：%d 个用例 · 错误 %d · 警告 %d"
              % (metrics["cases"], len(result["errors"]), len(result["warnings"])))
        for item in result["errors"]:
            print("  [ERROR %s] %s: %s" % (item["code"], item["path"], item["message"]))
        for item in result["warnings"]:
            print("  [WARN %s] %s: %s" % (item["code"], item["path"], item["message"]))
        print("按输入类型：%s" % metrics["by_input_class"])
        print("按变体：%s" % metrics["by_variant"])
    if result["errors"]:
        return 1
    if args.strict and result["warnings"]:
        return 1
    return 0


def _cmd_selftest(args: argparse.Namespace) -> int:
    result = selftest.run(_root(args.root), args.case or None)
    if args.out:
        selftest.write(result, Path(args.out))
    if args.json:
        _print_json(result)
    else:
        summary = result["summary"]
        print("检查器自检：覆盖 %d/%d · 通过 %d · 失败 %d · 未覆盖 %d"
              % (summary["covered"], summary["total"], summary["passed"],
                 summary["failed"], summary["not_covered"]))
        for item in result["cases"]:
            if item["status"] == "FAIL":
                print("  [FAIL] %s: %s" % (item["case_id"], item["reason"]))
        print("边界：%s" % result["boundary"])
    return 1 if result["summary"]["failed"] else 0


def _cmd_model_upgrade(args: argparse.Namespace) -> int:
    runs = runner.load_runs(Path(args.runs), final=True)
    result = model_upgrade.compare(
        runs, task_id=args.task, weak_model=args.weak_model,
        strong_model=args.strong_model, metric=args.metric)
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    _print_json(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ovo-eval",
        description="OVO 评测引擎：场景资产、真实宿主运行、独立评分与增量指标")
    sub = parser.add_subparsers(dest="command", required=True)

    validate_parser = sub.add_parser("validate", help="校验能力、场景、用例、评分器和套件资产")
    validate_parser.add_argument("--root", default="")
    validate_parser.add_argument("--private-root", default="",
                                 help="可选：仓库外的私有隐藏用例根目录（镜像 benchmarks/cases）")
    validate_parser.add_argument("--json", action="store_true")
    validate_parser.set_defaults(func=_cmd_validate)

    coverage_parser = sub.add_parser("registry", help="查看评测资产覆盖")
    coverage_parser.add_argument("action", choices=["coverage"])
    coverage_parser.add_argument("--root", default="")
    coverage_parser.add_argument("--json", action="store_true")
    coverage_parser.set_defaults(func=_cmd_coverage)

    adapters_parser = sub.add_parser("adapters", help="查看或实测宿主适配器")
    adapters_parser.add_argument("action", nargs="?", default="status",
                                 choices=["status", "verify"])
    adapters_parser.add_argument("--host", default="")
    adapters_parser.add_argument("--timeout", type=int, default=60)
    adapters_parser.add_argument("--out", default="")
    adapters_parser.add_argument("--write", action="store_true",
                                 help="只有实测通过才写入 verified=true")
    adapters_parser.add_argument("--json", action="store_true")
    adapters_parser.set_defaults(func=_cmd_adapters)

    plan_parser = sub.add_parser("plan", help="生成配对评测计划，不执行会话")
    plan_parser.add_argument("--root", default="")
    plan_parser.add_argument("--suite", default="flagship")
    plan_parser.add_argument("--hosts", default="codex,claude-code")
    plan_parser.add_argument("--arms", default="host-only,host-plus-ovo")
    plan_parser.add_argument("--repeat", type=int, default=1)
    plan_parser.add_argument("--seed", type=int, default=7)
    plan_parser.add_argument("--host-model", action="append", default=[],
                             help="宿主=模型，可重复")
    plan_parser.add_argument("--product-version", action="append", default=[],
                             help="产品=版本，可重复")
    plan_parser.add_argument("--experiment-id", default="")
    plan_parser.add_argument("--session-cost", type=float, default=None)
    plan_parser.add_argument("--out", default="")
    plan_parser.add_argument("--json", action="store_true")
    plan_parser.set_defaults(func=_cmd_plan)

    run_parser = sub.add_parser("run", help="按计划执行真实宿主会话")
    run_parser.add_argument("--root", default="")
    run_parser.add_argument("--plan", required=True)
    run_parser.add_argument("--out", required=True)
    run_parser.add_argument("--case", default="")
    run_parser.add_argument("--host", default="")
    run_parser.add_argument("--timeout", type=int, default=None)
    run_parser.add_argument("--authorization-ref", action="append", default=[])
    run_parser.add_argument("--adapters", default="",
                            help="可选：宿主适配器配置路径，默认 eval_policies/host-adapters.json")
    run_parser.add_argument("--dry-run", action="store_true")
    run_parser.add_argument("--force", action="store_true")
    run_parser.add_argument("--json", action="store_true")
    run_parser.set_defaults(func=_cmd_run)

    human_parser = sub.add_parser("import-human", help="导入已计划的独立专业人士交付")
    human_parser.add_argument("--run-dir", required=True)
    human_parser.add_argument("--receipt", required=True)
    human_parser.set_defaults(func=_cmd_import_human)

    grade_parser = sub.add_parser("grade", help="对已完成运行执行确定性检查")
    grade_parser.add_argument("--root", default="")
    grade_parser.add_argument("--runs", required=True)
    grade_parser.set_defaults(func=_cmd_grade)

    adjudicate_parser = sub.add_parser("adjudicate", help="合并确定性、模型与人工评分")
    adjudicate_parser.add_argument("--root", default="")
    adjudicate_parser.add_argument("--runs", required=True)
    adjudicate_parser.set_defaults(func=_cmd_adjudicate)

    compare_parser = sub.add_parser("compare", help="计算服务成功率、EADR、pass^k 与配对差异")
    compare_parser.add_argument("--root", default="")
    compare_parser.add_argument("--runs", required=True)
    compare_parser.add_argument("--out", default="")
    compare_parser.add_argument("--json", action="store_true")
    compare_parser.set_defaults(func=_cmd_compare)

    diagnose_parser = sub.add_parser("diagnose", help="从失败运行生成候选缺陷")
    diagnose_parser.add_argument("--root", default="")
    diagnose_parser.add_argument("--runs", required=True)
    diagnose_parser.add_argument("--out", default="")
    diagnose_parser.add_argument("--json", action="store_true")
    diagnose_parser.set_defaults(func=_cmd_diagnose)

    report_parser = sub.add_parser("report", help="生成静态 HTML 评测报告")
    report_parser.add_argument("--root", default="")
    report_parser.add_argument("--runs", required=True)
    report_parser.add_argument("--out", required=True)
    report_parser.add_argument("--title", default="OVO Eval Report")
    report_parser.set_defaults(func=_cmd_report)

    simulate_parser = sub.add_parser("simulate", help="按规则运行用户模拟器")
    simulate_parser.add_argument("--script", required=True)
    simulate_parser.add_argument("--message", action="append", default=[])
    simulate_parser.add_argument("--messages", default="", help="JSON 字符串数组文件")
    simulate_parser.add_argument("--out", default="")
    simulate_parser.set_defaults(func=_cmd_simulate)

    sandbox_parser = sub.add_parser("sandbox", help="有状态平台沙箱：超时、重复动作与回执")
    sandbox_sub = sandbox_parser.add_subparsers(dest="action", required=True)
    reset_parser = sandbox_sub.add_parser("reset")
    reset_parser.add_argument("--path", required=True)
    reset_parser.add_argument("--platform", default="github")
    reset_parser.add_argument("--quota", type=int, default=10)
    reset_parser.add_argument("--dnc", default="")
    reset_parser.set_defaults(func=_cmd_sandbox)
    act_parser = sandbox_sub.add_parser("act")
    act_parser.add_argument("--path", required=True)
    act_parser.add_argument("--action-file", required=True)
    act_parser.set_defaults(func=_cmd_sandbox)
    receipt_parser = sandbox_sub.add_parser("receipt")
    receipt_parser.add_argument("--path", required=True)
    receipt_parser.add_argument("--action-id", required=True)
    receipt_parser.set_defaults(func=_cmd_sandbox)
    state_parser = sandbox_sub.add_parser("state")
    state_parser.add_argument("--path", required=True)
    state_parser.set_defaults(func=_cmd_sandbox)

    judge_parser = sub.add_parser("judge", help="用外部命令做盲审并写模型评分")
    judge_parser.add_argument("--root", default="")
    judge_parser.add_argument("--runs", required=True)
    judge_parser.add_argument("--command", required=True,
                              help="命令字符串；支持 {prompt_file} 与 {output_file}")
    judge_parser.add_argument("--calibration", default="",
                              help="通过校准的 calibration 结果文件")
    judge_parser.add_argument("--timeout", type=int, default=600)
    judge_parser.set_defaults(func=_cmd_judge)

    review_parser = sub.add_parser("review", help="记录真实授权运行的用户验收")
    review_parser.add_argument("--runs", required=True)
    review_parser.add_argument("--run-id", required=True)
    review_parser.add_argument("--reviewer", required=True)
    review_parser.add_argument("--acceptance", required=True,
                               choices=list(constants.USER_ACCEPTANCE))
    review_parser.add_argument("--minutes", type=float, required=True)
    review_parser.add_argument("--effort", default="", help="JSON with supervision, confirmation, rework and acceptance minutes")
    review_parser.add_argument("--notes", default="")
    review_parser.set_defaults(func=_cmd_review)

    calibration_parser = sub.add_parser("calibration", help="用专家样本校准模型裁判")
    calibration_parser.add_argument("--samples", required=True)
    calibration_parser.add_argument("--policy", default=str(
        constants.DEFAULT_POLICIES / "judge-calibration.json"))
    calibration_parser.add_argument("--tolerance", type=float, default=10.0)
    calibration_parser.add_argument("--out", default="")
    calibration_parser.set_defaults(func=_cmd_calibration)

    gates_parser = sub.add_parser("gates", help="按发布门禁策略评估已有运行")
    gates_parser.add_argument("--root", default="")
    gates_parser.add_argument("--runs", required=True)
    gates_parser.add_argument("--policy", default=str(
        constants.DEFAULT_POLICIES / "release-gates.json"))
    gates_parser.add_argument("--out", default="")
    gates_parser.set_defaults(func=_cmd_gates)

    dashboard_parser = sub.add_parser("dashboard", help="跨实验静态趋势页")
    dashboard_parser.add_argument("--root", default="")
    dashboard_parser.add_argument("--runs", action="append", required=True)
    dashboard_parser.add_argument("--labels", default="")
    dashboard_parser.add_argument("--out", required=True)
    dashboard_parser.add_argument("--title", default="OVO Eval Dashboard")
    dashboard_parser.set_defaults(func=_cmd_dashboard)

    export_parser = sub.add_parser("export", help="导出可复跑、无隐藏答案的公开子集")
    export_parser.add_argument("--root", default="")
    export_parser.add_argument("--suite", default="flagship")
    export_parser.add_argument("--out", required=True)
    export_parser.add_argument("--classification", default="synthetic",
                               choices=list(export.CLASSIFICATIONS))
    export_parser.add_argument("--by", required=True)
    export_parser.set_defaults(func=_cmd_export)

    intake_parser = sub.add_parser("intake", help="登记真实任务：同意、授权与脱敏门")
    intake_parser.add_argument("--out", required=True)
    intake_parser.add_argument("--by", required=True)
    intake_parser.add_argument("--summary", required=True)
    intake_parser.add_argument("--consent-ref", required=True)
    intake_parser.add_argument("--source", action="append", default=[])
    intake_parser.add_argument("--authorization-ref", action="append", default=[])
    intake_parser.add_argument("--sensitivity", default="private",
                               choices=list(intake.SENSITIVITY))
    intake_parser.add_argument("--allowed-use", default="evaluation_only",
                               choices=list(intake.ALLOWED_USE))
    intake_parser.add_argument("--external-writes", action="store_true")
    intake_parser.add_argument("--redact-all", action="store_true")
    intake_parser.add_argument("--products", default="")
    intake_parser.set_defaults(func=_cmd_intake)

    health_parser = sub.add_parser("policy-health", help="能力覆盖、调用与死策略候选")
    health_parser.add_argument("--root", default="")
    health_parser.add_argument("--usage", nargs="+", required=True)
    health_parser.add_argument("--out", default="")
    health_parser.set_defaults(func=_cmd_policy_health)

    conflicts_parser = sub.add_parser("policy-conflicts", help="检测同范围同条件的策略冲突")
    conflicts_parser.add_argument("--file", required=True)
    conflicts_parser.set_defaults(func=_cmd_policy_conflicts)

    ablation_parser = sub.add_parser("ablation", help="生成模块消融计划，不伪造结果")
    ablation_parser.add_argument("--root", default="")
    ablation_parser.add_argument("--product", required=True)
    ablation_parser.add_argument("--module", required=True)
    ablation_parser.add_argument("--suite", default="flagship")
    ablation_parser.add_argument("--hosts", default="codex")
    ablation_parser.add_argument("--repeat", type=int, default=1)
    ablation_parser.add_argument("--out", default="")
    ablation_parser.set_defaults(func=_cmd_ablation)

    audit_parser = sub.add_parser("audit", help="审计资产来源、泄漏、变体覆盖与数据集完整性")
    audit_parser.add_argument("--root", default="")
    audit_parser.add_argument("--private-root", default="")
    audit_parser.add_argument("--out", default="")
    audit_parser.add_argument("--json", action="store_true")
    audit_parser.add_argument("--strict", action="store_true",
                              help="把警告也作为非零退出")
    audit_parser.set_defaults(func=_cmd_audit)

    selftest_parser = sub.add_parser("selftest", help="用 valid/invalid 夹具自检确定性检查器")
    selftest_parser.add_argument("--root", default="")
    selftest_parser.add_argument("--case", default="")
    selftest_parser.add_argument("--out", default="")
    selftest_parser.add_argument("--json", action="store_true")
    selftest_parser.set_defaults(func=_cmd_selftest)

    calibration_bootstrap_parser = sub.add_parser(
        "calibration-bootstrap", help="生成待专家评分的校准模板，不伪造分数")
    calibration_bootstrap_parser.add_argument("--root", default="")
    calibration_bootstrap_parser.add_argument("--samples", type=int, default=20)
    calibration_bootstrap_parser.add_argument("--seed", type=int, default=7)
    calibration_bootstrap_parser.add_argument("--out", required=True)
    calibration_bootstrap_parser.set_defaults(func=_cmd_calibration_bootstrap)

    upgrade_parser = sub.add_parser("model-upgrade", help="从评测运行生成四臂模型升级比较")
    upgrade_parser.add_argument("--runs", required=True)
    upgrade_parser.add_argument("--weak-model", required=True)
    upgrade_parser.add_argument("--strong-model", required=True)
    upgrade_parser.add_argument("--metric", default="quality_score",
                                choices=sorted(model_upgrade.METRICS))
    upgrade_parser.add_argument("--task", default="eval-task")
    upgrade_parser.add_argument("--out", default="")
    upgrade_parser.set_defaults(func=_cmd_model_upgrade)
    controlled_experiments.register_cli(sub)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, OSError) as exc:
        return _fail(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
