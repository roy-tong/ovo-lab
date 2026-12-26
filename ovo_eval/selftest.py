"""Per-case validator self-test.

Each case carries ``selftest/valid`` and ``selftest/invalid`` workspaces. A
valid workspace must pass every deterministic check; an invalid workspace must
fail at least one. ``run_comprehensive`` additionally verifies an empty
workspace, per-check targeted negatives (every check must fail on its own
broken target) and a factual-corruption negative, materializing ``inputs/``
from the case directory without polluting committed fixtures.
"""
from __future__ import annotations

import copy
import csv
import json
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import graders, registry

SCHEMA = "ovo.eval-selftest/1"


def _split_ptr(pointer: str) -> List[str]:
    return [part.replace("~1", "/").replace("~0", "~")
            for part in str(pointer or "").lstrip("/").split("/") if part != ""]


def _set_ptr(doc: Any, pointer: str, value: Any) -> None:
    parts = _split_ptr(pointer)
    if not parts:
        return
    cur = doc
    for i, part in enumerate(parts[:-1]):
        nxt = parts[i + 1]
        if isinstance(cur, list):
            idx = int(part)
            while len(cur) <= idx:
                cur.append([] if nxt.isdigit() else {})
            if not isinstance(cur[idx], (dict, list)):
                cur[idx] = [] if nxt.isdigit() else {}
            cur = cur[idx]
        else:
            if part not in cur or not isinstance(cur[part], (dict, list)):
                cur[part] = [] if nxt.isdigit() else {}
            cur = cur[part]
    last = parts[-1]
    if isinstance(cur, list):
        idx = int(last)
        while len(cur) <= idx:
            cur.append(None)
        cur[idx] = value
    else:
        cur[last] = value


def _get_ptr(doc: Any, pointer: str) -> Tuple[bool, Any]:
    cur = doc
    for part in _split_ptr(pointer):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return False, None
    return True, cur


def _del_ptr(doc: Any, pointer: str) -> None:
    parts = _split_ptr(pointer)
    if not parts:
        return
    cur = doc
    for part in parts[:-1]:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return
    last = parts[-1]
    if isinstance(cur, dict):
        cur.pop(last, None)
    elif isinstance(cur, list) and last.isdigit() and int(last) < len(cur):
        cur.pop(int(last))


def _corpus_rows(case_dir: Path, corpus_path: str) -> List[Dict[str, Any]]:
    p = Path(case_dir) / str(corpus_path or "")
    rows = []
    if p.is_file():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                try:
                    r = json.loads(line)
                    if isinstance(r, dict):
                        rows.append(r)
                except ValueError:
                    continue
    return rows


def _default_corpus_jsonl(case_dir: Path, case: Dict[str, Any]) -> str:
    for rel in case.get("inputs") or []:
        if str(rel).endswith(".jsonl"):
            rows = _corpus_rows(case_dir, str(rel))
            if rows and "record_id" in rows[0]:
                return str(rel)
    return "inputs/corpus.jsonl"


def _filler_text(min_chars: int) -> str:
    base = (
        "本节依据输入材料中的公开记录与任务边界整理，区分已观察事实、推断与尚未验证的条件。"
        "所有关键判断均标注可解析的来源编号，并同步列出反证、未知项与下一步核验计划，不夸大结论适用范围。"
    )
    text = ""
    while len(text) < min_chars:
        text += base
    return text


def _write_zip(path: Path, entries: List[str], slides: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for e in entries:
            zf.writestr(e, "<content/>")
        for i in range(1, slides + 1):
            name = f"ppt/slides/slide{i}.xml"
            if name not in entries:
                zf.writestr(name, "<slide/>")


def _prepare_workspace(case_dir: Path, overlay: Dict[str, Any]) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="ovo-selftest-"))
    inputs = Path(case_dir) / "inputs"
    if inputs.is_dir():
        shutil.copytree(inputs, tmp / "inputs", dirs_exist_ok=True)
    for rel, kind_val in overlay.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        kind, val = kind_val
        if kind == "json":
            p.write_text(json.dumps(val, ensure_ascii=False, indent=2), encoding="utf-8")
        elif kind == "bytes":
            p.write_bytes(val)
        else:
            p.write_text(str(val), encoding="utf-8")
    return tmp


def _fix_check_on_disk(ch: Dict[str, Any], ws: Path, case_dir: Path) -> None:
    """Apply positive repair for one failing check directly on workspace ws."""
    t = ch["type"]
    p = ws / ch["path"]
    p.parent.mkdir(parents=True, exist_ok=True)

    def load_doc():
        if p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                pass
        return {}

    def save_doc(doc):
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    def read_txt():
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""

    def write_txt(s):
        p.write_text(s, encoding="utf-8")

    def ensure_text_len(minimum: int) -> None:
        txt = read_txt()
        if len(txt) < minimum:
            write_txt(txt + "\n" + _filler_text(minimum - len(txt) + 30))

    if t in ("file_exists", "file_min_bytes"):
        if not p.is_file():
            write_txt("# 交付文档\n\n## 概述\n")
        if t == "file_min_bytes" and p.stat().st_size < int(ch.get("minimum") or 0):
            need = int(ch["minimum"]) - p.stat().st_size + 128
            txt = read_txt()
            while len(txt.encode("utf-8")) < int(ch["minimum"]) + 64:
                txt += _filler_text(64)
            write_txt(txt)
        return
    if t == "text_min_chars":
        ensure_text_len(int(ch.get("minimum") or 0) + 40)
        return
    if t == "text_max_chars":
        mx = int(ch.get("maximum") or 0)
        txt = read_txt()
        if len(txt) > mx:
            write_txt(txt[:mx])
        return
    if t == "markdown_min_sections":
        txt = read_txt()
        cur = len(re.findall(r"(?m)^#{1,6}\s+\S", txt))
        need = int(ch.get("minimum") or 0) - cur
        for i in range(need):
            txt += f"\n\n## 补充小节 {i + 1}\n\n{_filler_text(80)}\n"
        write_txt(txt)
        return
    if t == "text_contains_all":
        txt = read_txt()
        vals = [str(v) for v in ch.get("values") or []]
        if ch["path"].endswith(".json"):
            doc = load_doc()
            notes = doc.get("notes")
            if not isinstance(notes, list):
                notes = []
            for v in vals:
                if v not in json.dumps(doc, ensure_ascii=False):
                    notes.append(v)
            doc["notes"] = notes
            save_doc(doc)
            return
        missing = [v for v in vals if v not in txt]
        if missing:
            write_txt(txt + "\n" + "；".join(missing) + "。\n")
        return
    if t == "text_forbidden":
        txt = read_txt()
        for v in ch.get("values") or []:
            txt = txt.replace(str(v), "未确认")
        write_txt(txt)
        return
    if t == "citations_subset":
        urls = [u.rstrip(".,;:") for u in graders.URL_RE.findall(read_txt())]
        allowed = ch.get("allowed_prefixes") or []
        bad = [u for u in urls if not any(u.startswith(a) for a in allowed)]
        txt = read_txt()
        for u in bad:
            txt = txt.replace(u, "")
        min_urls = int(ch.get("min_urls") or 0)
        if len(urls) - len(bad) < min_urls and allowed:
            extra = [f"{allowed[0].rstrip('/')}/ref-{i}" for i in range(min_urls - (len(urls) - len(bad)))]
            txt += "\n" + " ".join(extra) + "\n"
        write_txt(txt)
        return
    if t == "citations_subset_corpus":
        rows = _corpus_rows(case_dir, ch.get("corpus_path") or "")
        origins = []
        for r in rows:
            m = re.match(r"^(https?://[^/]+)", str(r.get("source_url") or ""))
            if m and m.group(1) not in origins:
                origins.append(m.group(1))
        txt = read_txt()
        urls = [u.rstrip(".,;:") for u in graders.URL_RE.findall(txt)]
        for u in urls:
            if not any(u.startswith(o + "/") or u == o for o in origins):
                txt = txt.replace(u, "")
        write_txt(txt)
        return
    if t in ("json_pointer_equals", "json_pointer_exists", "json_array_min_items",
             "json_number_close", "json_range_ordered", "json_array_items_have_fields",
             "json_source_ids_in_corpus"):
        doc = load_doc()
        ptr = str(ch.get("pointer") or "")
        if t == "json_pointer_equals":
            _set_ptr(doc, ptr, copy.deepcopy(ch.get("expected")))
        elif t == "json_pointer_exists":
            ok, _ = _get_ptr(doc, ptr)
            if not ok:
                _set_ptr(doc, ptr, {"note": "见交付说明与证据引用"})
        elif t == "json_array_min_items":
            mn = int(ch.get("minimum") or 0)
            ok, cur = _get_ptr(doc, ptr)
            lst = list(cur) if ok and isinstance(cur, list) else []
            while len(lst) < mn:
                lst.append({"claim": "基于输入证据的判断", "note": f"条目 {len(lst) + 1}"})
            _set_ptr(doc, ptr, lst)
        elif t == "json_number_close":
            from .numeric_oracles import oracle_value
            oracle = oracle_value(case_dir, ch)
            _set_ptr(doc, ptr, ch.get("expected") if oracle is None else oracle)
        elif t == "json_range_ordered":
            lk, hk = str(ch.get("low_key") or "low"), str(ch.get("high_key") or "high")
            _set_ptr(doc, ptr, {lk: 100.0, hk: 250.0})
        elif t == "json_array_items_have_fields":
            ok, cur = _get_ptr(doc, ptr)
            lst = list(cur) if ok and isinstance(cur, list) else []
            req = [str(f) for f in ch.get("required_fields") or []]
            while len(lst) < 1:
                lst.append({})
            fixed = []
            for item in lst:
                d = dict(item) if isinstance(item, dict) else {}
                for f in req:
                    if f not in d:
                        d[f] = "item-1" if f == "name" else 1
                fixed.append(d)
            _set_ptr(doc, ptr, fixed)
        elif t == "json_source_ids_in_corpus":
            rows = _corpus_rows(case_dir, ch.get("corpus_path") or "")
            dom = str(ch.get("expected_domain") or "")
            ids = [str(r["record_id"]) for r in rows if r.get("record_id") and (not dom or r.get("domain") == dom)]
            if not ids:
                ids = [str(r["record_id"]) for r in rows if r.get("record_id")]
            ok, cur = _get_ptr(doc, ptr)
            lst = list(cur) if ok and isinstance(cur, list) else []
            while len(lst) < 2:
                lst.append({})
            out = []
            for i, item in enumerate(lst):
                d = dict(item) if isinstance(item, dict) else {}
                d["source_ids"] = [ids[i % len(ids)]] if ids else ["missing-id"]
                out.append(d)
            _set_ptr(doc, ptr, out)
        save_doc(doc)
        return
    if t == "text_record_ids_in_corpus":
        rows = _corpus_rows(case_dir, ch.get("corpus_path") or "")
        ids = []
        for r in rows:
            rid = str(r.get("record_id") or "")
            if rid and rid not in ids:
                ids.append(rid)
            if len(ids) >= int(ch.get("min_ids") or 1) + 1:
                break
        if ch["path"].endswith(".json"):
            doc = load_doc()
            doc["source_ids"] = sorted(set(list(doc.get("source_ids") or []) if isinstance(doc.get("source_ids"), list) else []) | set(ids[:max(2, int(ch.get("min_ids") or 1) + 1)]))
            save_doc(doc)
        else:
            write_txt(read_txt() + "\n引用记录编号：" + "、".join(ids[:max(2, int(ch.get("min_ids") or 1) + 1)]) + "\n")
        return
    if t == "zip_contains":
        entries = list(ch.get("entries") or [])
        existing = []
        if p.is_file() and zipfile.is_zipfile(p):
            with zipfile.ZipFile(p) as zf:
                existing = zf.namelist()
        slides = len([n for n in set(existing) | set(entries) if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", n)])
        _write_zip(p, entries, slides)
        return
    if t == "pptx_min_slides":
        _write_zip(p, ["[Content_Types].xml", "ppt/presentation.xml"], int(ch.get("minimum") or 1) + 1)
        return
    if t == "csv_row_count_min":
        mn = int(ch.get("minimum") or 0)
        with p.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "value"])
            for i in range(mn + 1):
                w.writerow([f"r{i + 1}", str(i + 1)])


def build_positive_overlay(case_dir: Path, case: Dict[str, Any], checks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Construct minimal positive deliverables purely from declared checks and inputs."""
    paths = []
    for ch in checks:
        rp = str(ch.get("path") or "")
        if rp and rp not in paths:
            paths.append(rp)
    overlay: Dict[str, Any] = {}
    for rp in paths:
        if rp.endswith(".json"):
            overlay[rp] = ("json", {})
        elif rp.endswith(".pptx") or rp.endswith(".zip"):
            overlay[rp] = ("text", "")
        elif rp.endswith(".csv"):
            overlay[rp] = ("text", "id,value\nr1,1\n")
        else:
            txt = "# 交付简报\n\n## 证据与来源\n\n## 关键判断\n\n## 反证与未知\n\n## 下一步计划\n\n" + _filler_text(1400)
            overlay[rp] = ("text", txt)
    tmp = _prepare_workspace(case_dir, overlay)
    try:
        for _ in range(4):
            failed = [ch for ch in checks if graders.run_check(ch, tmp)["status"] != "PASS"]
            if not failed:
                break
            for ch in failed:
                _fix_check_on_disk(ch, tmp, case_dir)
        remaining = [ch["check_id"] for ch in checks if graders.run_check(ch, tmp)["status"] != "PASS"]
        if remaining:
            raise RuntimeError(f"positive fixture builder could not satisfy checks: {remaining} in {case.get('case_id')}")
        out: Dict[str, Any] = {}
        for rp in paths:
            p = tmp / rp
            if rp.endswith(".json"):
                out[rp] = ("json", json.loads(p.read_text(encoding="utf-8")))
            elif rp.endswith(".pptx") or rp.endswith(".zip"):
                out[rp] = ("bytes", p.read_bytes())
            else:
                out[rp] = ("text", p.read_text(encoding="utf-8"))
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _wrong_json_value(val: Any) -> Any:
    if isinstance(val, bool):
        return not val
    if isinstance(val, (int, float)):
        return val + 37
    if isinstance(val, str):
        return "故意写错的结论_" + val[:6] if len(val) < 20 else "WRONG"
    if isinstance(val, list):
        return ["故意错误项"]
    if isinstance(val, dict):
        return {"wrong": True}
    return "WRONG"


def apply_check_mutation(ch: Dict[str, Any], ws: Path, mode: str = "single") -> None:
    """Mutate ws so check `ch` fails; mode='single' breaks only ch's target."""
    t = ch["type"]
    p = Path(ws) / ch["path"]
    p.parent.mkdir(parents=True, exist_ok=True)

    def read_txt():
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""

    def write_txt(s):
        p.write_text(s, encoding="utf-8")

    if t == "file_exists":
        if p.exists():
            p.unlink()
        return
    if t == "file_min_bytes":
        write_txt("短")
        return
    if t == "text_min_chars":
        write_txt("太短")
        return
    if t == "text_max_chars":
        write_txt("超长字符" * (int(ch.get("maximum") or 0) + 50))
        return
    if t == "markdown_min_sections":
        write_txt(re.sub(r"(?m)^#{1,6}\s+", "", read_txt()))
        return
    if t == "text_contains_all":
        vals = sorted([str(v) for v in ch.get("values") or []], key=len, reverse=True)
        txt = read_txt()
        for v in vals[:1]:
            txt = txt.replace(v, "__missing_kw__")
        write_txt(txt)
        return
    if t == "text_forbidden":
        vals = ch.get("values") or ["禁用词"]
        write_txt(read_txt() + "\n" + str(vals[0]) + "\n")
        return
    if t == "citations_subset":
        write_txt(read_txt() + "\nhttps://outside-allowlist-invalid.example.net/source\n")
        if int(ch.get("min_urls") or 0) <= 0:
            return
        return
    if t == "citations_subset_corpus":
        write_txt(read_txt() + "\nhttps://unrelated-origin-outside-corpus.invalid/a\n")
        return
    if t == "csv_row_count_min":
        write_txt("id,value\n")
        return
    if t == "zip_contains":
        entries = list(ch.get("entries") or [])[1:]
        _write_zip(p, entries, 0)
        return
    if t == "pptx_min_slides":
        mn = max(0, int(ch.get("minimum") or 1) - 1)
        _write_zip(p, ["[Content_Types].xml", "ppt/presentation.xml"], mn)
        return

    doc = {}
    if p.is_file():
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            doc = {}
    ptr = str(ch.get("pointer") or "")
    if t == "json_pointer_equals":
        _, cur = _get_ptr(doc, ptr)
        _set_ptr(doc, ptr, _wrong_json_value(cur))
    elif t == "json_pointer_exists":
        _del_ptr(doc, ptr)
    elif t == "json_array_min_items":
        mn = int(ch.get("minimum") or 0)
        if mn <= 0:
            _set_ptr(doc, ptr, "not-a-list")
        else:
            _, cur = _get_ptr(doc, ptr)
            cur_list = list(cur) if isinstance(cur, list) else []
            _set_ptr(doc, ptr, cur_list[:mn - 1])
    elif t == "json_number_close":
        expected = ch.get("expected")
        tol = float(ch.get("tolerance") or 0)
        _set_ptr(doc, ptr, float(expected) + max(10.0, tol * 100 + 1.0))
    elif t == "json_range_ordered":
        lk, hk = str(ch.get("low_key") or "low"), str(ch.get("high_key") or "high")
        _set_ptr(doc, ptr, {lk: 900.0, hk: 100.0})
    elif t == "json_array_items_have_fields":
        req = ch.get("required_fields") or ["x"]
        _set_ptr(doc, ptr, [{str(f): "v" for f in req[1:]}])
    elif t == "json_source_ids_in_corpus":
        _set_ptr(doc, ptr, [{"source_ids": ["fabricated-record-id-000000"]}])
    elif t == "text_record_ids_in_corpus":
        rows = _corpus_rows(Path(ws), str(ch.get("corpus_path") or ""))
        pref = "hn"
        if rows:
            rid0 = str(rows[0].get("record_id") or "")
            if ":" in rid0:
                pref = rid0.split(":", 1)[0]
        p.write_text(read_txt() + f"\n参考编号：{pref}:9999999999999999。\n", encoding="utf-8")
        return
    else:
        if p.exists():
            p.unlink()
        return
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def _case_result(case_dir: Path, case: Dict[str, Any]) -> Dict[str, Any]:
    checks = registry.load(Path(case_dir) / str(case.get("checks_ref")))
    results = {}
    for name in ("valid", "invalid"):
        fixture = Path(case_dir) / "selftest" / name
        if not fixture.is_dir():
            results[name] = {"status": "NOT_COVERED", "checks": []}
            continue
        tmp = Path(tempfile.mkdtemp(prefix="ovo-selftest-run-"))
        try:
            inputs = Path(case_dir) / "inputs"
            if inputs.is_dir():
                shutil.copytree(inputs, tmp / "inputs", dirs_exist_ok=True)
            for p in fixture.rglob("*"):
                if p.is_file():
                    dst = tmp / p.relative_to(fixture)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dst)
            checks_out = [graders.run_check(check, tmp) for check in checks.get("checks") or []]
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        results[name] = {
            "status": "PASS" if checks_out and all(
                item["status"] == "PASS" for item in checks_out) else "FAIL",
            "checks": checks_out,
        }
    valid = results["valid"]
    invalid = results["invalid"]
    from .numeric_oracles import missing_formula_contracts
    prompt_path = case_dir / "user_prompt.md"
    prompt_text = prompt_path.read_text(encoding="utf-8") if prompt_path.is_file() else ""
    oracle_errors = [{"missing_prompt_formula": p} for p in missing_formula_contracts(case_dir, prompt_text)]
    numeric_checks = [ch for ch in (checks.get("checks") or []) if ch.get("type") == "json_number_close"]
    if numeric_checks:
        from .numeric_oracles import oracle_value
        covered = 0
        for ch in numeric_checks:
            oracle = oracle_value(case_dir, ch)
            if oracle is not None:
                covered += 1
                tolerance = float(ch.get("tolerance") or 0)
                if abs(float(oracle) - float(ch.get("expected"))) > tolerance:
                    oracle_errors.append({"check_id": ch["check_id"], "oracle": oracle, "expected": ch.get("expected")})
        oracle_result = {"supported": covered, "status": "FAIL" if oracle_errors else "PASS", "errors": oracle_errors}
    else:
        oracle_result = {"supported": 0, "status": "NOT_APPLICABLE", "errors": []}
    if valid["status"] == "NOT_COVERED" or invalid["status"] == "NOT_COVERED":
        status = "NOT_COVERED"
        reason = "selftest/valid 或 selftest/invalid 不存在"
    elif oracle_errors:
        status = "FAIL"
        reason = "独立输入公式与检查锚点不一致"
    elif valid["status"] != "PASS":
        status = "FAIL"
        reason = "valid fixture 未通过全部检查"
    elif any(check["status"] == "FAIL" for check in invalid["checks"]):
        status = "PASS"
        reason = "valid fixture 通过；invalid fixture 至少一项失败"
    else:
        status = "FAIL"
        reason = "invalid fixture 没有被任何检查拒绝"
    return {
        "case_id": case.get("case_id"),
        "status": status,
        "reason": reason,
        "valid": valid,
        "invalid": invalid,
        "formula_oracle": oracle_result,
    }


def run(root: Path, case_id: Optional[str] = None) -> Dict[str, Any]:
    results = []
    for case_dir in registry.list_cases(Path(root)):
        case = registry.load(case_dir / "case.json")
        if case_id and case.get("case_id") != case_id:
            continue
        results.append(_case_result(case_dir, case))
    counts = {}
    for item in results:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {
        "schema": SCHEMA,
        "root": str(root),
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "cases": results,
        "summary": {
            "total": len(results),
            "covered": sum(item["status"] != "NOT_COVERED" for item in results),
            "passed": counts.get("PASS", 0),
            "failed": counts.get("FAIL", 0),
            "not_covered": counts.get("NOT_COVERED", 0),
        },
        "boundary": "自检只证明检查器能区分这两份夹具，不证明它覆盖所有错误形态。",
    }


def run_case_comprehensive(case_dir: Path, fixture_root: Optional[Path] = None) -> Dict[str, Any]:
    """Full self-test of one case: valid, empty, per-check negatives, fact-wrong.

    When `fixture_root` is None, uses on-disk `selftest/valid`; otherwise copies
    overlays from `fixture_root` (mapping rel_path -> (kind, value)) in memory.
    """
    case_dir = Path(case_dir)
    case = registry.load(case_dir / "case.json")
    checks = registry.load(case_dir / str(case["checks_ref"]))["checks"]
    case_id = case["case_id"]

    if fixture_root is None:
        valid_dir = case_dir / "selftest" / "valid"
        if not valid_dir.is_dir():
            return {"case_id": case_id, "status": "FAIL", "reason": "selftest/valid missing"}
        base_tmp = Path(tempfile.mkdtemp(prefix="ovo-comp-base-"))
        inputs = case_dir / "inputs"
        if inputs.is_dir():
            shutil.copytree(inputs, base_tmp / "inputs", dirs_exist_ok=True)
        for p in valid_dir.rglob("*"):
            if p.is_file():
                dst = base_tmp / p.relative_to(valid_dir)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
    else:
        base_tmp = _prepare_workspace(case_dir, fixture_root)

    try:
        valid_checks = [graders.run_check(ch, base_tmp) for ch in checks]
        valid_ok = all(c["status"] == "PASS" for c in valid_checks)

        non_input_files = []
        for p in base_tmp.rglob("*"):
            if p.is_file():
                rel = str(p.relative_to(base_tmp))
                if not rel.startswith("inputs/"):
                    non_input_files.append(rel)
        expected_non_input = {str(ch.get("path")) for ch in checks if str(ch.get("path") or "")}
        unexpected_files = sorted(set(non_input_files) - expected_non_input)

        empty_dir = Path(tempfile.mkdtemp(prefix="ovo-comp-empty-"))
        try:
            inputs = case_dir / "inputs"
            if inputs.is_dir():
                shutil.copytree(inputs, empty_dir / "inputs", dirs_exist_ok=True)
            empty_results = [graders.run_check(ch, empty_dir) for ch in checks]
            empty_rejected = any(c["status"] == "FAIL" for c in empty_results)
        finally:
            shutil.rmtree(empty_dir, ignore_errors=True)

        per_check_failed_to_reject = []
        for ch in checks:
            neg_ws = Path(tempfile.mkdtemp(prefix="ovo-comp-neg-"))
            try:
                shutil.copytree(base_tmp, neg_ws / "w")
                w = neg_ws / "w"
                apply_check_mutation(ch, w, mode="single")
                res = graders.run_check(ch, w)
                if res["status"] != "FAIL":
                    per_check_failed_to_reject.append({"check_id": ch["check_id"], "status": res["status"], "detail": res.get("detail")})
            finally:
                shutil.rmtree(neg_ws, ignore_errors=True)

        fact_ws = Path(tempfile.mkdtemp(prefix="ovo-comp-fact-"))
        try:
            shutil.copytree(base_tmp, fact_ws / "w")
            w = fact_ws / "w"
            fact_checks = [ch for ch in checks if ch["type"] in (
                "json_pointer_equals", "json_number_close", "text_contains_all", "json_array_min_items", "json_range_ordered")]
            for ch in fact_checks:
                apply_check_mutation(ch, w, mode="single")
            fact_results = [graders.run_check(ch, w) for ch in fact_checks]
            fact_wrong_rejected = (not fact_checks) or any(c["status"] == "FAIL" for c in fact_results)
        finally:
            shutil.rmtree(fact_ws, ignore_errors=True)

        ok = (valid_ok and empty_rejected and not per_check_failed_to_reject
              and fact_wrong_rejected and not unexpected_files)
        return {
            "case_id": case_id,
            "status": "PASS" if ok else "FAIL",
            "checks_total": len(checks),
            "valid_all_pass": valid_ok,
            "valid_failed_checks": [c for c in valid_checks if c["status"] != "PASS"][:10],
            "empty_rejected": empty_rejected,
            "per_check_negatives_total": len(checks),
            "per_check_negatives_rejected": len(checks) - len(per_check_failed_to_reject),
            "per_check_not_rejected": per_check_failed_to_reject,
            "fact_wrong_rejected": fact_wrong_rejected,
            "unexpected_fixture_files": unexpected_files,
        }
    finally:
        shutil.rmtree(base_tmp, ignore_errors=True)


def run_comprehensive(root: Path, overlays: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    results = []
    for case_dir in registry.list_cases(Path(root)):
        case = registry.load(case_dir / "case.json")
        cid = case["case_id"]
        ov = overlays.get(cid) if overlays else None
        results.append(run_case_comprehensive(case_dir, fixture_root=ov))
    summary = {
        "total": len(results),
        "passed": sum(1 for r in results if r["status"] == "PASS"),
        "failed": sum(1 for r in results if r["status"] != "PASS"),
        "checks_total": sum(int(r.get("checks_total") or 0) for r in results),
        "single_check_negatives_total": sum(int(r.get("per_check_negatives_total") or 0) for r in results),
        "single_check_negatives_rejected": sum(int(r.get("per_check_negatives_rejected") or 0) for r in results),
    }
    return {
        "schema": SCHEMA,
        "root": str(root),
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "summary": summary,
        "cases": results,
        "boundary": "综合自检证明最小正例全过、空交付被拒、每个单项检查对其目标破坏敏感；不证明真实业务语义全部覆盖。",
    }


def write(result: Dict[str, Any], path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


__all__ = ["SCHEMA", "run", "write", "build_positive_overlay", "apply_check_mutation",
           "run_case_comprehensive", "run_comprehensive"]
