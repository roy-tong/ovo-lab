"""Controlled growth experiment lifecycle & falsification metrics (G-04).

Pure stdlib evaluation module — zero product imports. Manages preregistered
``data/experiments/<exp_id>.json`` records (preserving both ``prereg_sha256``
and ``plan_sha256``, ``change_log``, ``observations``, tampering rejection,
and evidence-hash idempotency) plus §12.5 comparison freezing and seven-metric
falsification summaries.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


class ControlledExperimentError(ValueError):
    """Raised when preregistration, approval, or comparison invariants fail."""


EXPERIMENT_FIELDS = (
    "hypothesis", "segment", "mechanism", "control_or_baseline",
    "primary_metric", "guardrail", "window", "min_sample_declared",
    "analysis_limitations", "stop_conditions",
)
PLAN_FINGERPRINT_FIELDS = EXPERIMENT_FIELDS + (
    "decision_rule", "randomized", "assignment_ref", "owner",
)
PREREG_FIELDS = (
    "hypothesis", "metric", "metric_spec", "decision_rule", "window", "variant",
)
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")

COMPARISON_ARMS = (
    {"name": "manual_light_ops", "description": "人工轻运营（对照基线）"},
    {"name": "generic_agent", "description": "通用 Agent + 浏览器/第三方发布工具"},
    {"name": "growovo", "description": "Growovo（含全部人工审核）"},
)
FALSIFICATION_FIELDS = (
    "approved_actions", "meaningful_responses", "unique_qualified_prospects",
    "independently_observed_activations", "human_minutes",
    "total_execution_cost", "policy_incidents",
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _sha(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _day(value: Any) -> str:
    text = _text(value)
    return text[:10] if text else ""


def _norm(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _norm(v) for k, v in sorted(value.items())}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _bounds(window: Any) -> Optional[Tuple[str, str]]:
    if not window:
        return None
    if not isinstance(window, dict):
        raise ControlledExperimentError(
            "window 必须是 {'start': 'YYYY-MM-DD', 'end': 'YYYY-MM-DD'}")
    start, end = _day(window.get("start")), _day(window.get("end"))
    for value in (start, end):
        if value:
            try:
                date.fromisoformat(value)
            except ValueError as exc:
                raise ControlledExperimentError(
                    f"window 日期不合法：{value!r}（要 YYYY-MM-DD）") from exc
    return (start, end) if (start or end) else None


def _in_bounds(value: Any, bounds: Optional[Tuple[str, str]]) -> bool:
    if bounds is None:
        return True
    day = _day(value)
    if not day:
        return False
    start, end = bounds
    return (not start or day >= start) and (not end or day <= end)


def _belongs(campaign: str, run_id: Optional[str]) -> bool:
    if not run_id:
        return True
    campaign = _text(campaign)
    return campaign == "" or campaign == run_id or campaign.startswith(run_id + "-")


def _exp_path(data_dir: Path, exp_id: str) -> Path:
    return Path(data_dir) / "experiments" / f"{exp_id}.json"


def _save(data_dir: Path, exp: Dict[str, Any]) -> None:
    path = _exp_path(Path(data_dir), str(exp["exp_id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(exp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _prereg_hash(exp: Dict[str, Any]) -> str:
    payload = json.dumps({k: exp.get(k) for k in PREREG_FIELDS},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _check_prereg(exp: Dict[str, Any]) -> None:
    stored = exp.get("prereg_sha256")
    if stored and stored != _prereg_hash(exp):
        raise ControlledExperimentError(
            "预注册字段与启动时指纹不一致（hypothesis/metric/metric_spec/"
            "decision_rule/window/variant 被改动）——预注册纪律被破坏，拒绝继续。"
            "如确需变更，停止本实验并新建。")


def plan_sha256(exp: Dict[str, Any]) -> str:
    return _sha({key: _norm(exp.get(key)) for key in PLAN_FINGERPRINT_FIELDS})


def _check_plan(exp: Dict[str, Any]) -> None:
    stored = _text(exp.get("plan_sha256"))
    if not stored:
        raise ControlledExperimentError(
            "这个实验没有受控计划指纹（不是由 controlled_learning 设计的）："
            "不能用受控实验口径，请新建实验")
    if stored != plan_sha256(exp):
        raise ControlledExperimentError(
            "实验计划被改动过：批准/预注册字段与指纹不一致，拒绝继续。"
            "需要变更就停止本实验并新建（预注册纪律）")


def load_experiment(data_dir, exp_id: str) -> Dict[str, Any]:
    path = _exp_path(Path(data_dir), exp_id)
    if not path.is_file():
        raise ControlledExperimentError(f"experiment {exp_id!r} not found")
    return json.loads(path.read_text(encoding="utf-8"))


def list_experiments(data_dir) -> List[Dict[str, Any]]:
    directory = Path(data_dir) / "experiments"
    if not directory.is_dir():
        return []
    out: List[Dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(doc, dict):
            out.append(doc)
    return out


def _update_fields(data_dir: Path, exp_id: str, **fields) -> Dict[str, Any]:
    exp = load_experiment(data_dir, exp_id)
    exp.update(fields)
    exp.setdefault("change_log", []).append(
        {"ts": _now(), "action": "update", "fields": sorted(fields)})
    _save(data_dir, exp)
    return exp


def _stop_conditions(value: Any) -> List[str]:
    if isinstance(value, str):
        parts = [p.strip() for p in value.replace("；", ",").replace("、", ",").split(",")]
    elif isinstance(value, (list, tuple)):
        parts = [_text(v) for v in value]
    else:
        parts = []
    return [p for p in parts if p]


def design_experiment(data_dir, *, exp_id: str, hypothesis: str, segment: str,
                      mechanism: str, control_or_baseline: str,
                      primary_metric: str, guardrail: str, window,
                      min_sample_declared, analysis_limitations: str,
                      stop_conditions, decision_rule: str = "",
                      owner: str = "", randomized: bool = False,
                      assignment_ref: str = "", dry_run: bool = False) -> Dict[str, Any]:
    """建一个 GrowthExperiment（预注册）。dry_run=True 只校验，False 落盘。"""
    values = {
        "hypothesis": _text(hypothesis), "segment": _text(segment),
        "mechanism": _text(mechanism), "control_or_baseline": _text(control_or_baseline),
        "primary_metric": _text(primary_metric), "guardrail": _text(guardrail),
        "analysis_limitations": _text(analysis_limitations),
    }
    missing = [name for name, value in values.items() if not value]
    bounds = _bounds(window)
    if bounds is None:
        missing.append("window")
    stops = _stop_conditions(stop_conditions)
    if not stops:
        missing.append("stop_conditions")
    try:
        declared = int(min_sample_declared)
    except (TypeError, ValueError):
        declared = 0
    if declared < 1:
        missing.append("min_sample_declared")
    clean_id = _text(exp_id)
    if clean_id == "":
        missing.append("exp_id")
    if missing:
        raise ControlledExperimentError(
            "GrowthExperiment 缺少或为空：" + "、".join(missing)
            + "（PRD 要求预注册字段齐全后才能审批）")
    if bounds[1] < bounds[0]:
        raise ControlledExperimentError(f"window 结束日早于开始日：{bounds[1]} < {bounds[0]}")
    if randomized and not _text(assignment_ref):
        raise ControlledExperimentError(
            "声明随机分组必须给出 assignment_ref（分组记录在哪）："
            "没有分组记录就不能用实验因果口径")
    rule = _text(decision_rule) or (
        f"预注册：{values['primary_metric']} 在 {bounds[0]}~{bounds[1]} 内累计"
        f" ≥{declared} 条有效观察且 guardrail 未触发后，由人按该定义判定")
    preview: Dict[str, Any] = {
        **values, "exp_id": clean_id, "window": {"start": bounds[0], "end": bounds[1]},
        "min_sample_declared": declared, "stop_conditions": stops, "decision_rule": rule,
        "owner": _text(owner), "randomized": bool(randomized),
        "assignment_ref": _text(assignment_ref), "approval": None, "status": "planned",
    }
    preview["plan_sha256"] = plan_sha256(preview)
    if dry_run:
        preview["dry_run"] = True
        return preview
    if not _ID_RE.match(clean_id):
        raise ControlledExperimentError("exp_id 只允许小写字母/数字/连字符（2–41 字符）")
    root = Path(data_dir)
    if _exp_path(root, clean_id).exists():
        raise ControlledExperimentError(f"experiment {clean_id!r} already exists")
    exp: Dict[str, Any] = {
        "exp_id": clean_id, "hypothesis": values["hypothesis"],
        "metric": values["primary_metric"],
        "metric_spec": {"field": values["primary_metric"], "agg": "count"},
        "decision_rule": rule, "window": {"start": bounds[0], "end": bounds[1]},
        "variant": values["mechanism"], "owner": _text(owner), "campaign": "",
        "status": "planned", "observations": [], "conclusion": None, "created": _now(),
    }
    extras: Dict[str, Any] = {
        **values, "window": {"start": bounds[0], "end": bounds[1]},
        "min_sample_declared": declared, "stop_conditions": stops,
        "randomized": bool(randomized), "assignment_ref": _text(assignment_ref),
        "approval": None,
    }
    exp.update(extras)
    extras["plan_sha256"] = plan_sha256(exp)
    exp["plan_sha256"] = extras["plan_sha256"]
    exp.setdefault("change_log", []).append(
        {"ts": _now(), "action": "update", "fields": sorted(extras)})
    _save(root, exp)
    return exp


def approve_experiment(data_dir, exp_id: str, *, by: str, note: str = "",
                       dry_run: bool = False) -> Dict[str, Any]:
    """人审批准实验计划。批准绑定计划指纹；计划被改则批准自动失效。"""
    if not _text(by):
        raise ControlledExperimentError("批准实验必须署名（by）：机器不能替人背书")
    exp = load_experiment(data_dir, exp_id)
    if exp.get("status") != "planned":
        raise ControlledExperimentError(f"只有 planned 状态可以批准，当前 {exp.get('status')}")
    _check_plan(exp)
    approval = {
        "by": _text(by), "at": _now(), "note": _text(note),
        "plan_sha256": _text(exp.get("plan_sha256")), "scope": "growth_experiment",
    }
    if dry_run:
        return dict(approval, exp_id=exp_id, dry_run=True)
    return _update_fields(Path(data_dir), exp_id, approval=approval)


def start_experiment(data_dir, exp_id: str, *, dry_run: bool = False) -> Dict[str, Any]:
    """批准 + 计划未变才允许开跑；否则 REVIEW_REQUIRED。"""
    exp = load_experiment(data_dir, exp_id)
    if exp.get("status") != "planned":
        raise ControlledExperimentError(f"只有 planned 可以启动，当前 {exp.get('status')}")
    _check_plan(exp)
    approval = exp.get("approval") if isinstance(exp.get("approval"), dict) else {}
    if not _text(approval.get("by")):
        raise ControlledExperimentError("REVIEW_REQUIRED：实验还没有人审批准，不能开跑")
    if _text(approval.get("plan_sha256")) != _text(exp.get("plan_sha256")):
        raise ControlledExperimentError(
            "REVIEW_REQUIRED：批准绑定的计划与当前计划不一致，需要重新批准")
    if dry_run:
        return dict(exp, dry_run=True, would_start=True)
    exp["status"] = "running"
    exp["started_at"] = _now()
    exp["prereg_sha256"] = _prereg_hash(exp)
    exp.setdefault("change_log", []).append(
        {"ts": exp["started_at"], "action": "start",
         "note": f"预注册指纹 {exp['prereg_sha256'][:12]}…"})
    _save(Path(data_dir), exp)
    return exp


def _valid_observations(exp: Dict[str, Any]) -> List[Dict[str, Any]]:
    metric = _text(exp.get("primary_metric"))
    out: List[Dict[str, Any]] = []
    for obs in exp.get("observations") or []:
        if not isinstance(obs, dict):
            continue
        data = obs.get("data") if isinstance(obs.get("data"), dict) else {}
        value = data.get(metric)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out.append(obs)
    return out


def record_observation(data_dir, exp_id: str, *, note: str, value=None,
                       data: Optional[Dict[str, Any]] = None,
                       evidence_ref: str = "", evidence_hash: str = "",
                       approximated: bool = False) -> Dict[str, Any]:
    """记一条观察。同一 evidence（hash/ref）只记一次——重复提交是 no-op。"""
    exp = load_experiment(data_dir, exp_id)
    _check_plan(exp)
    payload = dict(data or {})
    if value is not None:
        payload[_text(exp.get("primary_metric"))] = value
    ref = _text(evidence_ref)
    digest = _text(evidence_hash) or (
        _sha({"ref": ref, "data": _norm(payload)}) if (ref or payload) else "")
    if digest:
        for obs in exp.get("observations") or []:
            if isinstance(obs, dict) and _text(obs.get("evidence_hash")) == digest:
                return {"recorded": False, "reason": "duplicate_evidence",
                        "evidence_hash": digest, "sample": len(_valid_observations(exp))}
    if exp.get("status") != "running":
        raise ControlledExperimentError(
            f"{exp.get('status')} 状态不接受新观察——观察只在 running 期有效")
    _check_prereg(exp)
    if not _text(note):
        raise ControlledExperimentError("note 不能为空")
    if not ref and not approximated:
        raise ControlledExperimentError("无 evidence_ref 的观察必须显式 approximated=true")
    observation: Dict[str, Any] = {
        "ts": _now(), "note": note, "data": payload,
        "evidence_ref": ref, "approximated": bool(approximated),
    }
    if digest:
        observation["evidence_hash"] = digest
    exp.setdefault("observations", []).append(observation)
    _save(Path(data_dir), exp)
    return {"recorded": True, "evidence_hash": digest,
            "sample": len(_valid_observations(exp)),
            "analysis": analyze_experiment(data_dir, exp_id)}


def stop_experiment(data_dir, exp_id: str, *, reason: str, by: str = "") -> Dict[str, Any]:
    if not _text(reason):
        raise ControlledExperimentError("停止实验必须写原因（reason）")
    if not _text(by):
        raise ControlledExperimentError("停止实验必须署名（by）")
    exp = load_experiment(data_dir, exp_id)
    clean_reason = _text(reason)
    if exp.get("status") != "stopped":
        exp.setdefault("change_log", []).append(
            {"ts": _now(), "action": "stop", "reason": clean_reason})
    exp["status"] = "stopped"
    exp["stopped_reason"] = clean_reason
    exp["stopped"] = {"reason": clean_reason, "by": _text(by), "at": _now()}
    exp.setdefault("change_log", []).append(
        {"ts": _now(), "action": "update", "fields": ["stopped"]})
    _save(Path(data_dir), exp)
    return exp


def analyze_experiment(data_dir, exp_id: str) -> Dict[str, Any]:
    """只读分析：给出口径与措辞，不自动下结论。"""
    exp = load_experiment(data_dir, exp_id)
    _check_plan(exp)
    sample = len(_valid_observations(exp))
    declared = int(exp.get("min_sample_declared") or 0)
    randomized = bool(exp.get("randomized")) and bool(_text(exp.get("assignment_ref")))
    if sample == 0:
        mode, can_conclude = "no_data", False
    elif sample < declared:
        mode, can_conclude = "exploration", False
    elif randomized:
        mode, can_conclude = "causal_allowed", True
    else:
        mode, can_conclude = "exploration", True
    can_claim_causality = mode == "causal_allowed"
    limitations = ([_text(exp.get("analysis_limitations"))]
                   if _text(exp.get("analysis_limitations")) else [])
    limitations.append("相关性与同期变化不是因果；结论由人判定")
    if not randomized:
        limitations.append("没有随机分组：只能做描述性前后对照")
    if sample == 0:
        wording = "无数据：还没有有效观察，这不是「无效」，是还没测"
    elif mode == "exploration" and sample < declared:
        wording = (f"探索性结论：{sample} 条有效观察，低于预声明门槛 {declared}；"
                   "只能提示方向，不能宣称策略胜出")
    elif mode == "exploration":
        wording = (f"描述性前后对照：{sample} 条有效观察达到数量门槛，但无随机分组；"
                   "不能宣称策略胜出")
    else:
        wording = (f"随机分组样本 {sample} 条达到预声明门槛 {declared}："
                   "可以使用实验因果口径；结论仍由人判定并署名")
    return {
        "exp_id": exp_id, "status": exp.get("status"), "sample": sample,
        "min_sample_declared": declared, "randomized": randomized,
        "assignment_ref": _text(exp.get("assignment_ref")),
        "analysis_mode": mode, "can_conclude": can_conclude,
        "can_claim_causality": can_claim_causality,
        "can_claim_winner": can_claim_causality,
        "wording": wording, "limitations": limitations,
        "next_action": ("先补有效观察" if sample == 0 else
                        ("由人判定" if can_conclude else f"继续采集到 {declared} 条再判定")),
        "plan_sha256_ok": True,
    }


def freeze_comparison(data_dir, exp_id: str, *, product: str, channels: Sequence[str],
                      quota: Dict[str, Any], window, cost_basis: str,
                      arms: Optional[Sequence[Dict[str, Any]]] = None,
                      dry_run: bool = False) -> Dict[str, Any]:
    """冻结「跟谁比、比什么、在什么条件下比」。冻结后同 hash 幂等。"""
    bounds = _bounds(window)
    missing = [name for name, ok in (
        ("product", bool(_text(product))), ("channels", bool(channels)),
        ("quota", bool(quota)), ("window", bounds is not None),
        ("cost_basis", bool(_text(cost_basis))),
    ) if not ok]
    if missing:
        raise ControlledExperimentError(
            "比较上下文缺项：" + "、".join(missing)
            + "（冻结同一产品定位/渠道配额/时间窗/成本口径才能比较）")
    chosen = list(arms or COMPARISON_ARMS)
    names = [_text(a.get("name")) for a in chosen if isinstance(a, dict)]
    if names != [a["name"] for a in COMPARISON_ARMS]:
        raise ControlledExperimentError(
            "三种替代必须齐全且顺序固定：" + "、".join(a["name"] for a in COMPARISON_ARMS))
    payload = {
        "product": _text(product), "channels": [str(c) for c in channels],
        "quota": _norm(quota), "window": {"start": bounds[0], "end": bounds[1]},
        "cost_basis": _text(cost_basis),
        "arms": [
            {"name": _text(a.get("name")),
             "description": _text(a.get("description")) or next(
                 (d["description"] for d in COMPARISON_ARMS if d["name"] == a.get("name")), "")}
            for a in chosen],
    }
    comparison = dict(
        payload, comparison_hash=_sha(payload), frozen_at=_now(),
        note="比较口径已冻结；冻结后不能靠换时间窗/换渠道把结果说成有效")
    exp = load_experiment(data_dir, exp_id)
    existing = exp.get("comparison") if isinstance(exp.get("comparison"), dict) else {}
    if existing and _text(existing.get("comparison_hash")) != comparison["comparison_hash"]:
        raise ControlledExperimentError(
            "该实验已经冻结过另一套比较上下文（hash "
            f"{_text(existing.get('comparison_hash'))[:20]}…）：要换就新建实验")
    if dry_run:
        return dict(comparison, dry_run=True)
    _update_fields(Path(data_dir), exp_id, comparison=comparison)
    return comparison


def _human_minutes(data_dir: Path, run_id: str,
                   bounds: Optional[Tuple[str, str]]) -> Optional[int]:
    path = data_dir / "grow" / f"{run_id}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    telemetry = data.get("telemetry") if isinstance(data.get("telemetry"), dict) else {}
    for bucket_name in ("weeks", "days"):
        entries = telemetry.get(bucket_name)
        if not isinstance(entries, dict):
            continue
        total, seen = 0, False
        for day, entry in entries.items():
            if not isinstance(entry, dict) or not _in_bounds(day, bounds):
                continue
            value = entry.get("human_minutes")
            if isinstance(value, int) and not isinstance(value, bool):
                seen = True
                total += value
        if seen:
            return total
    return None


def _count_committed_ledger(data_dir: Path, run_id: Optional[str],
                            bounds: Optional[Tuple[str, str]]) -> int:
    path = data_dir / "ledger.jsonl"
    if not path.is_file():
        return 0
    approved = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict) or _text(rec.get("result")) != "committed":
            continue
        if run_id and not _belongs(_text(rec.get("campaign")), run_id):
            continue
        if _in_bounds(rec.get("ts"), bounds):
            approved += 1
    return approved


def compute_falsification_metrics(
    *, approved_actions: Optional[int] = None,
    meaningful_responses: Optional[int] = None,
    unique_qualified_prospects: Optional[int] = None,
    independently_observed_activations: Optional[int] = None,
    human_minutes: Optional[int] = None,
    total_execution_cost: Optional[float] = None,
    policy_incidents: Optional[int] = None,
    run_id: str = "", window: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Assemble the seven §12.5 falsification metrics; missing values stay None."""
    metrics: Dict[str, Any] = {
        "approved_actions": approved_actions,
        "meaningful_responses": meaningful_responses,
        "unique_qualified_prospects": unique_qualified_prospects,
        "independently_observed_activations": independently_observed_activations,
        "human_minutes": human_minutes,
        "total_execution_cost": total_execution_cost,
        "policy_incidents": policy_incidents,
    }
    unknowns = [name for name in FALSIFICATION_FIELDS if metrics.get(name) is None]
    return dict(
        metrics, run=run_id or "", window=window or {}, unknowns=unknowns,
        note=("能归集的按可追溯来源记账；不能归集的保持 unknown。"
              "committed 只证明发出，不等于业务结果；不按粉丝数/发送数收费"))


def falsification_metrics(data_dir, *, run_id: Optional[str] = None, window=None,
                          outcome_reader: Optional[Callable[..., Dict[str, Any]]] = None) -> Dict[str, Any]:
    """§12.5 的七项结果指标。取不到的保持 None（unknown），不写 0。"""
    root = Path(data_dir)
    bounds = _bounds(window)
    supplied = (outcome_reader(root, run_id=run_id, window=window, bounds=bounds) or {}) \
        if outcome_reader is not None else {}
    approved = (supplied["approved_actions"] if "approved_actions" in supplied
                else _count_committed_ledger(root, run_id, bounds))
    human = (supplied["human_minutes"] if "human_minutes" in supplied
             else (_human_minutes(root, run_id, bounds) if run_id else None))
    return compute_falsification_metrics(
        approved_actions=approved,
        meaningful_responses=supplied.get("meaningful_responses"),
        unique_qualified_prospects=supplied.get("unique_qualified_prospects"),
        independently_observed_activations=supplied.get("independently_observed_activations"),
        human_minutes=human,
        total_execution_cost=supplied.get("total_execution_cost"),
        policy_incidents=supplied.get("policy_incidents"),
        run_id=run_id or "", window=window or {})


def render_falsification(metrics: Dict[str, Any]) -> str:
    labels = {
        "approved_actions": "已批准并确认的动作",
        "meaningful_responses": "目标人群实质回应",
        "unique_qualified_prospects": "独立合格对象（有回应或产品事件）",
        "independently_observed_activations": "独立观察到的激活",
        "human_minutes": "人工分钟",
        "total_execution_cost": "执行总成本",
        "policy_incidents": "政策事件",
    }
    lines = ["# 可证伪实验的七项结果（缺项保持 unknown）", ""]
    for name in FALSIFICATION_FIELDS:
        value = metrics.get(name)
        lines.append(f"- {labels[name]}："
                     + ("取不到（unknown）" if value is None else f"{value:,}"))
    lines += ["", "边界：能归集的按来源记账；没来源的不写 0；"
                  "不按粉丝数、发送数或未经确认的潜客数收费。", ""]
    return "\n".join(lines)


def _cmd_growth_exp(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir)
    if args.action == "list":
        exps = list_experiments(data_dir)
        if args.json:
            print(json.dumps(exps, ensure_ascii=False, indent=2))
        elif not exps:
            print("没有受控实验。")
        else:
            for exp in exps:
                approval = exp.get("approval") or {}
                tag = f"已批准 {approval.get('by')}" if approval.get("by") else "未批准"
                print(f"  {exp.get('exp_id')}｜{exp.get('status')}"
                      f"｜声明样本 {exp.get('min_sample_declared')}｜{tag}")
        return 0
    if args.action == "analyze":
        result = analyze_experiment(data_dir, args.id)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"# 实验 {result['exp_id']}（{result['status']}）")
            print(f"- 口径：{result['analysis_mode']}｜有效样本 "
                  f"{result['sample']}/{result['min_sample_declared']}｜"
                  f"随机分组 {'是' if result['randomized'] else '否'}")
            print(f"- 结论：{result['wording']}")
            print(f"- 下一步：{result['next_action']}")
        return 0
    window = {"start": args.start, "end": args.end} if (args.start or args.end) else None
    metrics = falsification_metrics(data_dir, run_id=args.run or None, window=window)
    print(json.dumps(metrics, ensure_ascii=False, indent=2) if args.json
          else render_falsification(metrics))
    return 0


def register_cli(subparsers) -> None:
    """Register ``ovo-eval growth-exp {list,analyze,falsification}``."""
    parser = subparsers.add_parser(
        "growth-exp", help="受控增长实验台账：列表、只读分析与可证伪七项指标")
    sub = parser.add_subparsers(dest="action", required=True)
    list_p = sub.add_parser("list", help="列出受控实验")
    list_p.add_argument("--data-dir", required=True)
    list_p.add_argument("--json", action="store_true")
    list_p.set_defaults(func=_cmd_growth_exp)
    analyze_p = sub.add_parser("analyze", help="只读分析单个受控实验")
    analyze_p.add_argument("--data-dir", required=True)
    analyze_p.add_argument("--id", required=True)
    analyze_p.add_argument("--json", action="store_true")
    analyze_p.set_defaults(func=_cmd_growth_exp)
    fals_p = sub.add_parser("falsification", help="输出可证伪实验七项指标")
    fals_p.add_argument("--data-dir", required=True)
    fals_p.add_argument("--run", default="")
    fals_p.add_argument("--start", default="")
    fals_p.add_argument("--end", default="")
    fals_p.add_argument("--json", action="store_true")
    fals_p.set_defaults(func=_cmd_growth_exp)
