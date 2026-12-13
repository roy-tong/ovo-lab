"""Release channels, pinned website, live tags and PyPI floors agree."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location(
        "_release_sync", str(ROOT / "scripts" / "check_release_sync.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReleaseSyncTest(unittest.TestCase):
    def test_version_order_ignores_prereleases(self):
        module = _load()
        self.assertEqual("1.12.2", module.latest_version(
            ["v1.12.1", "v1.12.2", "v1.13.0rc1", "not-a-version"]))
        self.assertEqual((1, 12, 2), module.parse_version("v1.12.2"))

    def _workspace(self, tmp: Path, pinned: str, main: str, floor: str = "1.1.1"):
        website = tmp / "website"
        website_main = tmp / "website-main"
        website.mkdir()
        website_main.mkdir()
        for directory, version in ((website, pinned), (website_main, main)):
            (directory / "versions.json").write_text(json.dumps({
                "schema": "ovo.release-channels/1",
                "products": {"verovo": {"stable": version}},
            }), encoding="utf-8")
        (website / "release-manifest.json").write_text(json.dumps({
            "shared_runtime": {"source_version": "1.1.5"},
        }), encoding="utf-8")
        config = tmp / "family-checkout.json"
        config.write_text(json.dumps({
            "products": {"verovo": {"repository": "roy-tong/Verovo",
                                    "path": "Verovo", "tag_prefix": "v"}},
        }), encoding="utf-8")
        product = tmp / "products" / "Verovo"
        product.mkdir(parents=True)
        (product / "pyproject.toml").write_text(
            '[project]\nname = "verovo"\ndependencies = ["ovo-lab>=%s"]\n' % floor,
            encoding="utf-8")
        return website, website_main, config, tmp / "products"

    def test_pin_lag_and_runtime_floor_are_reported(self):
        module = _load()
        with tempfile.TemporaryDirectory(prefix="release-sync-") as tmp:
            website, main, config, products = self._workspace(
                Path(tmp), "1.12.1", "1.12.2", floor="1.1.6")
            with mock.patch.object(module, "git_tags", return_value=["v1.12.2"]), \
                    mock.patch.object(module, "_pypi_versions",
                                      return_value={"info": {"version": "1.1.5"}}):
                payload = module.check(
                    website=website, config=config, website_main=main,
                    products_root=products)
        problems = "\n".join(payload["problems"])
        self.assertIn("pinned website has 1.12.1, website main has 1.12.2", problems)
        self.assertIn("latest tag is 1.12.2", problems)
        self.assertIn("requires ovo-lab>=1.1.6", problems)

    def test_matching_channels_have_no_problem(self):
        module = _load()
        with tempfile.TemporaryDirectory(prefix="release-sync-ok-") as tmp:
            website, main, config, products = self._workspace(
                Path(tmp), "1.12.2", "1.12.2")
            with mock.patch.object(module, "git_tags", return_value=["v1.12.2"]), \
                    mock.patch.object(module, "_pypi_versions",
                                      return_value={"info": {"version": "1.1.5"}}):
                payload = module.check(
                    website=website, config=config, website_main=main,
                    products_root=products)
        self.assertEqual([], payload["problems"])


if __name__ == "__main__":
    unittest.main()
