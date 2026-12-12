from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT.parent
WORKFLOW = ROOT / ".github" / "workflows" / "shared-consumers.yml"

PINS = {
    "askovo": ("roy-tong/Askovo", "v2.29.0"),
    "growovo": ("roy-tong/Growovo", "v1.7.1"),
    "verovo": ("roy-tong/Verovo", "v1.3.1"),
    "folovo": ("roy-tong/Folovo", "v0.11.1"),
    "vidovo": ("roy-tong/Vidovo", "v1.10.0"),
}


class SharedConsumerWorkflowTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def job(self, name: str) -> str:
        match = re.search(r"(?ms)^  %s:\n(.*?)(?=^  [a-z][a-z0-9-]*:\n|\Z)" % re.escape(name),
                          self.text)
        self.assertIsNotNone(match, "missing job: %s" % name)
        return match.group(1)

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML is not installed")
    def test_workflow_is_valid_yaml(self) -> None:
        import yaml

        document = yaml.safe_load(self.text)
        self.assertEqual(
            {"runtime-identity", "build-shared-wheel", "pinned-release", "latest-source", "full-install-consumer"},
            set(document["jobs"]),
        )
        # Ensure Vidovo pytest entries always use real file paths, not dotted module names
        for job_name in ("pinned-release", "latest-source", "full-install-consumer"):
            for entry in document["jobs"][job_name]["strategy"]["matrix"]["include"]:
                if entry.get("test_runner") == "pytest":
                    self.assertTrue(
                        entry["test_module"].endswith(".py"),
                        f"{job_name}/{entry['product']} pytest entry must be a file path: {entry['test_module']}",
                    )
        # Ensure Folovo pinned tags are valid releases (not the nonexistent v0.22.0)
        pinned_entries = document["jobs"]["pinned-release"]["strategy"]["matrix"]["include"]
        self.assertFalse(any(e.get("tag") == "v0.22.0" for e in pinned_entries))

    def test_runtime_identity_covers_python_39_and_311(self) -> None:
        runtime = self.job("runtime-identity")
        self.assertIn('python-version: "3.9"', runtime)
        self.assertIn('python-version: "3.11"', runtime)
        self.assertIn("os: ubuntu-22.04", runtime)
        self.assertIn("os: ubuntu-latest", runtime)
        self.assertIn("runs-on: ${{ matrix.os }}", runtime)
        self.assertIn("tests.test_runtime_manifest", runtime)
        self.assertIn("tests.test_shared_consumer_ci", runtime)

    def test_pinned_matrix_uses_exact_immutable_product_tags(self) -> None:
        pinned = self.job("pinned-release")
        for product, (repository, tag) in PINS.items():
            with self.subTest(product=product):
                self.assertIn("product: %s" % product, pinned)
                self.assertIn("repository: %s" % repository, pinned)
                self.assertIn("tag: %s" % tag, pinned)
        self.assertIn("ref: ${{ matrix.tag }}", pinned)

    def test_pinned_track_never_uses_a_new_main_checkout(self) -> None:
        pinned = self.job("pinned-release")
        self.assertNotRegex(pinned, r"(?m)^\s*ref:\s*[\"']?main[\"']?\s*$")
        self.assertNotRegex(pinned, r"(?m)^\s*tag:\s*[\"']?main[\"']?\s*$")

    def test_latest_source_track_is_separate_and_existing_product_jobs_remain(self) -> None:
        latest = self.job("latest-source")
        self.assertRegex(latest, r"(?m)^\s*ref:\s*main\s*$")
        for relative in (
            "Askovo/.github/workflows/tests.yml",
            "Growovo/代码仓库/Growovo/.github/workflows/tests.yml",
            "Folovo/.github/workflows/tests.yml",
        ):
            path = FAMILY / relative
            if not path.is_file():
                continue
            with self.subTest(path=relative):
                self.assertIn("shared-consumer:", path.read_text(encoding="utf-8"))

    def test_pinned_and_latest_tracks_consume_the_current_shared_wheel_artifact(self) -> None:
        for name in ("pinned-release", "latest-source"):
            with self.subTest(job=name):
                job = self.job(name)
                self.assertIn("needs: build-shared-wheel", job)
                self.assertIn("actions/download-artifact@", job)
                self.assertIn("ovo-lab-current-wheel", job)
                self.assertIn(".whl", job)

    def test_installed_wheel_smoke_runs_outside_source_tree(self) -> None:
        build = self.job("build-shared-wheel")
        self.assertIn("python3 -m build --wheel", build)
        self.assertIn("Smoke installed shared wheel outside the source tree", build)
        self.assertIn('cd "$RUNNER_TEMP"', build)
        self.assertIn("runtime_manifest.module_record", build)
        self.assertIn("distribution_version", build)
        self.assertIn("source_commit", build)
        self.assertIn("source_dirty", build)

    def test_workflow_rejects_source_tree_pythonpath_smoke_tests(self) -> None:
        self.assertNotRegex(
            self.text,
            r"(?m)^\s*(?:export\s+)?PYTHONPATH(?:=|:)",
            "shared-wheel CI must use an installed wheel, never source-tree PYTHONPATH")


if __name__ == "__main__":
    unittest.main()
