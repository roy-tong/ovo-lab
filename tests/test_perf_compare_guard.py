from __future__ import annotations
import unittest
from scripts.perf_baseline import find_regressions
from scripts.check_rust_version_lock import check_pairs, collect_errors
from pathlib import Path
import scripts.family_ci as family_ci
from tests.test_architecture_guards import _iter_prod_files

class PerfCompareGuardTest(unittest.TestCase):
    def test_30_percent_regression_fails_25pct_limit(self):
        rows = find_regressions([{"name": "x", "duration_ms": 130.0}], {"benchmarks": [{"name": "x", "duration_ms": 100.0}]}, 25.0)
        self.assertEqual(1, len(rows))
        self.assertEqual(30.0, rows[0]["regression_pct"])

    def test_actual_production_monoliths_ratchet(self):
        import tests.test_architecture_guards as guards
        count = sum(1 for _, path in _iter_prod_files() if len(path.read_text(encoding="utf-8", errors="ignore").splitlines()) > 800)
        verovo_cli = guards.FAMILY / "Verovo/代码仓库/healthcheck/verovo_healthcheck/cli.py"
        main_splits_present = verovo_cli.is_file() and len(verovo_cli.read_text(encoding="utf-8").splitlines()) < 800
        self.assertLessEqual(count, 55 if main_splits_present else 69)

    def test_normal_baseline_passes_25pct_limit(self):
        self.assertEqual([], find_regressions([{"name": "x", "duration_ms": 110.0}], {"benchmarks": [{"name": "x", "duration_ms": 100.0}]}, 25.0))

    def test_version_drift_detected_and_current_lock_passes(self):
        self.assertEqual(1, len(check_pairs([("demo", "2.0.2", "2.0.1")])))
        self.assertEqual(0, len(check_pairs([("demo", "2.0.2", "2.0.2")])))
        self.assertEqual([], collect_errors(family_ci.ROOT, family_ci.VEROVO.parent))

if __name__ == "__main__":
    unittest.main()
