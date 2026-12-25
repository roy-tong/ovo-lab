from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path

from ovo_acceptance import capability_registry
from ovo_eval import constants, core35, registry, selftest

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
BENCH = ROOT / "benchmarks"


def _load(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


class CaseCalibrationConsistencyTest(unittest.TestCase):
    def test_all_198_cases_have_declared_files_fields_keywords_and_contract_paths(self):
        case_dirs = [p for p in (BENCH / "cases").iterdir() if (p / "case.json").is_file()]
        self.assertEqual(198, len(case_dirs))
        problems = []
        for cd in sorted(case_dirs):
            case = _load(cd / "case.json")
            prompt = (cd / "user_prompt.md").read_text(encoding="utf-8")
            tc = _load(cd / "task-contract.json")
            self.assertEqual([], __import__("ovo_acceptance").model.validate_document(tc, "task"), cd.name)
            self.assertEqual(case["product"], tc["product"])
            tc_txt = json.dumps(tc, ensure_ascii=False)
            chs = _load(cd / case["checks_ref"])["checks"]
            for ch in chs:
                p = str(ch.get("path") or "")
                if not p or p.startswith(("verifier-out/", "inputs/")):
                    continue
                if p not in prompt:
                    problems.append((cd.name, "grader file not in prompt", p))
                ptr = ch.get("pointer")
                if ptr and p.endswith(".json"):
                    top = ptr.strip("/").split("/")[0]
                    if top and top not in prompt:
                        problems.append((cd.name, "pointer key not in prompt", top))
                if ch["type"] == "text_contains_all":
                    for v in ch.get("values") or []:
                        if str(v) not in prompt:
                            problems.append((cd.name, "contains value not in prompt", v))
            for m in re.findall(r"交付文件 (deliverables/[A-Za-z0-9_.-]+)", tc_txt):
                if m not in prompt:
                    problems.append((cd.name, "contract deliverable not in prompt", m))
            # Minimal positive must not contain undeclared deliverables or legacy template leftovers
            for p in (cd / "selftest" / "valid").rglob("*"):
                if p.is_file():
                    rel = str(p.relative_to(cd / "selftest" / "valid"))
                    if rel == "deliverables/research-brief.md" and "research-brief.md" not in prompt:
                        problems.append((cd.name, "legacy template file in minimal positive", rel))
                    if rel.startswith("deliverables/") and rel not in prompt:
                        problems.append((cd.name, "selftest/valid extra undeclared deliverable", rel))
        self.assertEqual([], problems[:20], problems[:5])

    def test_original_40_drift_cases_are_resolved_without_stuffing_both_file_sets(self):
        old_drift = FAMILY / "01-AI资料/族级文档/测试与验收/sandbox-matrix-20261224/results/all-171-case-prompt-grader-drift.json"
        if not old_drift.is_file():
            self.skipTest("private/external sandbox-matrix drift snapshot not present in standalone checkout")
        self.assertTrue(old_drift.is_file())
        doc = _load(old_drift)
        ids40 = [c["case_id"] for c in doc["cases"]
                 if c.get("files_absent_in_prompt_and_contract") or c.get("ptr_fields_absent_in_prompt_and_contract")]
        self.assertEqual(40, len(ids40))
        for cid in ids40:
            cd = BENCH / "cases" / cid
            chs = _load(cd / "graders/deterministic.json")["checks"]
            prompt = (cd / "user_prompt.md").read_text(encoding="utf-8")
            non_v_files = {c["path"] for c in chs if str(c.get("path", "")).startswith("deliverables/")}
            valid_files = {str(p.relative_to(cd / "selftest/valid")) for p in (cd / "selftest/valid").rglob("*") if p.is_file()}
            self.assertTrue(valid_files <= non_v_files, (cid, valid_files - non_v_files))
            self.assertTrue(all(f in prompt for f in non_v_files), cid)

    def test_comprehensive_selftest_198_passes_and_rejects_every_single_check_negative(self):
        res = selftest.run_comprehensive(BENCH)
        self.assertEqual(198, res["summary"]["total"])
        self.assertEqual(198, res["summary"]["passed"], [c for c in res["cases"] if c["status"] != "PASS"][:3])
        self.assertEqual(0, res["summary"]["failed"])
        self.assertEqual(res["summary"]["single_check_negatives_total"],
                         res["summary"]["single_check_negatives_rejected"])
        self.assertGreater(res["summary"]["checks_total"], 1500)


class CapabilityAndScenarioRegistryRepairTest(unittest.TestCase):
    def test_catalog_counts_and_clean_coverage(self):
        val = registry.validate_all(BENCH)
        self.assertTrue(val["ok"], val["errors"][:5])
        cov = registry.coverage(BENCH)
        self.assertEqual(76, cov["totals"]["capabilities"])
        self.assertEqual(98, cov["totals"]["scenarios"])
        self.assertEqual(198, cov["totals"]["cases"])
        self.assertEqual(98, cov["totals"]["scenario_contracts"])
        self.assertEqual([], cov["missing"]["capabilities_without_scenario"])
        self.assertEqual([], cov["missing"]["scenarios_without_case"])
        self.assertEqual([], cov["missing"]["scenarios_without_contract"])
        self.assertEqual([], cov["missing"]["products_without_flagship_case"])
        sc_doc = _load(BENCH / "registry/scenarios.json")
        self.assertFalse(any(s.get("input_class") is None for s in sc_doc["scenarios"]))
        self.assertFalse(any(s.get("implementation_status") == "unknown" for s in sc_doc["scenarios"]))

    def test_capability_registry_76_rows_valid_and_mcp_tier_counts(self):
        manifest_path = FAMILY / "website/release-manifest.json"
        if not manifest_path.is_file():
            self.skipTest("sibling website/release-manifest.json not present in standalone checkout")
        doc = capability_registry.load(ROOT / "contracts/capability-registry.json")
        self.assertEqual(76, len(doc["capabilities"]))
        val = _load(BENCH / "registry/scenarios.json")
        caps_doc = _load(BENCH / "registry/capabilities.json")
        fam_caps = _load(BENCH / "registry/family-capabilities.json")
        errs = capability_registry.validate(
            doc,
            schemas=_load(ROOT / "contracts/family-schemas.json"),
            scenarios={r["scenario_id"]: r for r in val["scenarios"]},
            capabilities={r["capability_id"]: r for r in list(caps_doc["capabilities"]) + list(fam_caps["capabilities"])},
            suites={r["suite_id"]: r for r in _load(BENCH / "registry/suites.json")["suites"]},
            manifest=_load(FAMILY / "website/release-manifest.json"),
            adapters=_load(ROOT / "eval_policies/host-adapters.json"),
            case_ids={p.name for p in (BENCH / "cases").iterdir() if (p / "case.json").is_file()},
        )
        self.assertEqual([], errs)
        for row in doc["capabilities"]:
            self.assertTrue(row["acceptance"]["case_ids"], row["capability_id"])
            self.assertTrue(row["scenario_ids"], row["capability_id"])
            self.assertTrue(row["entrypoints"]["cli"] or row["entrypoints"]["mcp"], row["capability_id"])
            for cid in row["acceptance"]["case_ids"]:
                case_dir = BENCH / "cases" / cid
                self.assertTrue(case_dir.is_dir(), (row["capability_id"], cid))
                chs = _load(case_dir / "graders/deterministic.json")["checks"]
                self.assertTrue(chs, (row["capability_id"], cid, "no assertions"))

        mcp_src = (FAMILY / "Adovo/adovo/mcp.py").read_text(encoding="utf-8")
        tree = ast.parse(mcp_src)
        counts = {}
        for node in tree.body:
            targets = node.targets if isinstance(node, ast.Assign) else ([node.target] if isinstance(node, ast.AnnAssign) else [])
            for t in targets:
                if isinstance(t, ast.Name) and isinstance(node.value, (ast.Set, ast.List, ast.Tuple)):
                    if t.id == "ALL_MCP_TOOLS":
                        counts["full"] = len(node.value.elts)
                    elif t.id == "TASK_TOOL_NAMES":
                        counts["task"] = len(node.value.elts)
        self.assertEqual(12, counts.get("full"), counts)
        self.assertEqual(10, counts.get("task"), counts)
        manifest = _load(FAMILY / "website/release-manifest.json")
        self.assertEqual(10, manifest["products"]["adovo"]["mcp_tool_count"])
        self.assertEqual(12, manifest["products"]["adovo"]["mcp_full_tool_count"])
        self.assertEqual(11, manifest["products"]["resovo"]["mcp_tool_count"])

    def test_core30_bindings_preserved_and_core35_validates(self):
        c30 = core35.registry.load(core35.core30_path(BENCH))
        from ovo_eval import benchmark_25
        self.assertTrue(benchmark_25.validate_core25(c30)["ok"])
        self.assertEqual(30, len(c30["scenarios"]))
        self.assertEqual("core-30-2026-12-17", c30["catalog_key"])
        for r in c30["scenarios"]:
            self.assertTrue((BENCH / r["task_contract_ref"]).is_file())
            self.assertTrue((BENCH / r["checks_ref"]).is_file())
            self.assertTrue(all((BENCH / "cases" / r["case_id"] / ref).exists() for ref in r["input_refs"]), r["case_id"])
        v = core35.validate_core35(bench=BENCH)
        self.assertTrue(v["ok"], v["errors"][:5])
        self.assertEqual(35, v["counts"]["total"])
        self.assertEqual(5, v["counts"]["adovo_count"])


if __name__ == "__main__":
    unittest.main()
