"""安装版本与对外声称必须同源：一处发版，五处跟着走。

2026-11-30 复审的 O-02 抓到的是一条已经重复发生过的病：产品发到 2.26.1 / 1.1.2 /
1.1.1，README 和 llms.txt 的安装命令还钉在 2.25.2 / 1.0.2 / 1.0.0。同一件事在
`INCIDENTS.md` 里已经记过一次（Growovo 1.0.0 已发布、Stable 命令仍是 0.23.0），
说明「发版时记得改 README」这条规则本身不起作用——没有任何东西会报红。

这里把版本面变成可执行的断言。每个产品的版本正本只有一个，其余都是它的投影：

* 正本：`Askovo/VERSION`、`Growovo/代码仓库/Growovo/pyproject.toml`、
  `Verovo/代码仓库/healthcheck/verovo_healthcheck/__init__.py`；
* 投影：CHANGELOG 顶部条目、README / README.en / README.zh-CN / llms.txt 里的
  `<!--OVO:<product>-stable|preview-->` 块、官网 `<!--VERSION:...-->` 块与其
  `data-copy` 复制串、`website/versions.json`、`website/agent-tools.json`。

`90-历史版本/`、`临时工作区/`、`archive/`、`runs/` 里的旧 pin 是历史记录，不参与。
族工作区不在时跳过（`ovo-lab` 可以单独取用）。
"""
from __future__ import annotations

import json
import re
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()

#: 产品 → 版本正本。读法不对时整条断言失败，不猜。
VERSION_SOURCES = {
    "askovo": "Askovo/VERSION",
    "growovo": "Growovo/代码仓库/Growovo/pyproject.toml",
    "verovo": "Verovo/代码仓库/healthcheck/verovo_healthcheck/__init__.py",
    "folovo": "Folovo/pyproject.toml",
    "vidovo": "Vidovo/360-agent/pyproject.toml",
}

CHANGELOGS = {
    "askovo": "Askovo/CHANGELOG.md",
    "growovo": "Growovo/代码仓库/Growovo/CHANGELOG.md",
    "verovo": "Verovo/代码仓库/CHANGELOG.md",
    "folovo": "Folovo/CHANGELOG.md",
}

#: 参与扫描的现行对外面（相对族根）。
SURFACES = (
    "Askovo/README.md",
    "Askovo/README.zh-CN.md",
    "Askovo/llms.txt",
    "Growovo/代码仓库/Growovo/README.md",
    "Growovo/代码仓库/Growovo/README.en.md",
    "Growovo/代码仓库/Growovo/llms.txt",
    "Verovo/代码仓库/README.md",
    "Verovo/代码仓库/README.zh-CN.md",
    "Verovo/代码仓库/llms.txt",
    "website/index.html",
    "website/en.html",
    "website/start.html",
    "website/en-start.html",
    "website/llms.txt",
    "website/agent-tools.json",
    "website/askovo/index.html",
    "website/askovo/en.html",
    "website/growovo/index.html",
    "website/growovo/en.html",
    "website/verovo/index.html",
    "website/verovo/en.html",
    "website/folovo/index.html",
    "website/folovo/en.html",
    "website/vidovo/index.html",
    "website/vidovo/en.html",
    "website/ovo-lab/index.html",
    "website/ovo-lab/en.html",
    "website/README.md",
    "ovo-lab/README.md",
    "ovo-lab/agent-tools.json",
    "Folovo/README.md",
    "Folovo/README.zh-CN.md",
    "Folovo/llms.txt",
    "Vidovo/README.md",
)

#: Folovo has no PyPI package yet; it installs from a Git tag.
FOLOVO_TAG_RE = re.compile(r"Folovo\.git@v(\d+\.\d+\.\d+)")

#: 扫到的面少于这个数说明路径写错，不要静默通过。
MIN_EXPECTED_SURFACES = 15

PIN_RE = re.compile(r"(askovo|growovo|verovo|vidovo)==(\d+\.\d+\.\d+)")
FOLOVO_PIN_RE = re.compile(r"folovo==(\d+\.\d+\.\d+)")
OVO_LAB_PIN_RE = re.compile(r"ovo-lab==(\d+\.\d+\.\d+)")
OVO_BLOCK_RE = re.compile(
    r"<!--OVO:(askovo|growovo|verovo)-(stable|preview)-->(.*?)<!--/OVO:\1-\2-->",
    re.S)
VERSION_BLOCK_RE = re.compile(
    r"<!--VERSION:(askovo|growovo|verovo)-(stable|preview)-->(.*?)<!--/VERSION:\1-\2-->",
    re.S)
DATA_COPY_RE = re.compile(r'data-copy="([^"]*)"')


def _read(relative: str) -> str:
    return (FAMILY / relative).read_text(encoding="utf-8")


def _version(product: str) -> str:
    source = VERSION_SOURCES[product]
    path = FAMILY / source
    text = path.read_text(encoding="utf-8")
    if source.endswith("VERSION"):
        got = text.strip()
    elif source.endswith("pyproject.toml"):
        match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
        got = match.group(1) if match else ""
    else:
        match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
        got = match.group(1) if match else ""
    if not re.fullmatch(r"\d+\.\d+\.\d+", got or ""):
        raise AssertionError("读不出 %s 的版本（%s）：%r" % (product, source, got))
    return got


def _ovo_lab_version() -> str:
    setup_text = (ROOT / "setup.py").read_text(encoding="utf-8")
    match = re.search(r'version\s*=\s*"([^"]+)"', setup_text)
    got = match.group(1) if match else ""
    if not re.fullmatch(r"\d+\.\d+\.\d+", got):
        raise AssertionError("读不出 ovo-lab 的版本（setup.py）：%r" % (got,))
    return got


class VersionSurfacesAgreeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        missing = [p for p in VERSION_SOURCES.values() if not (FAMILY / p).exists()]
        if len(missing) == len(VERSION_SOURCES):
            raise unittest.SkipTest("族工作区不在，版本正本不可达")
        cls.versions = {product: _version(product) for product in VERSION_SOURCES}
        cls.ovo_lab_version = _ovo_lab_version()
        cls.present = [p for p in SURFACES if (FAMILY / p).exists()]

    def setUp(self):
        if not self.present:
            self.skipTest("现行对外面一个都不在")

    def test_changelog_top_entry_is_the_shipped_version(self):
        for product, relative in CHANGELOGS.items():
            path = FAMILY / relative
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
            match = re.search(r"^##\s*(\d+\.\d+\.\d+)", text, re.M)
            self.assertIsNotNone(match, "%s 没有版本标题" % relative)
            self.assertEqual(self.versions[product], match.group(1),
                             "%s 顶部条目不是已发布的 %s" % (relative, self.versions[product]))

    def test_every_install_pin_matches_the_shipped_version(self):
        checked, wrong = 0, []
        for relative in self.present:
            for product, pinned in PIN_RE.findall(_read(relative)):
                checked += 1
                if pinned != self.versions[product]:
                    wrong.append("%s: %s==%s（已发布 %s）"
                                 % (relative, product, pinned, self.versions[product]))
        self.assertGreater(checked, 0, "一条安装命令都没扫到，SURFACES 大概写错了")
        self.assertEqual([], wrong,
                         "安装命令与已发布版本不一致：\n  " + "\n  ".join(wrong))

    def test_marker_blocks_carry_the_shipped_version(self):
        checked, wrong = 0, []
        for relative in self.present:
            text = _read(relative)
            for pattern in (OVO_BLOCK_RE, VERSION_BLOCK_RE):
                for product, channel, body in pattern.findall(text):
                    checked += 1
                    if "==%s" % self.versions[product] not in body:
                        wrong.append("%s: %s-%s 块没有钉 %s"
                                     % (relative, product, channel,
                                        self.versions[product]))
        self.assertGreater(checked, 0, "一个版本块都没扫到")
        self.assertEqual([], wrong, "版本块与已发布版本不一致：\n  " + "\n  ".join(wrong))

    def test_copy_buttons_copy_the_shipped_version(self):
        checked, wrong = 0, []
        for relative in self.present:
            if not relative.endswith(".html"):
                continue
            for payload in DATA_COPY_RE.findall(_read(relative)):
                for product, pinned in PIN_RE.findall(payload):
                    checked += 1
                    if pinned != self.versions[product]:
                        wrong.append("%s: 复制串 %s==%s" % (relative, product, pinned))
        self.assertGreater(checked, 0, "官网复制按钮的版本没扫到")
        self.assertEqual([], wrong, "复制串与已发布版本不一致：\n  " + "\n  ".join(wrong))

    def test_folovo_tag_pins_match_the_shipped_version(self):
        version = self.versions.get("folovo")
        if not version:
            self.skipTest("Folovo 不在版本正本里")
        checked, wrong = 0, []
        for relative in self.present:
            for pinned in FOLOVO_TAG_RE.findall(_read(relative)):
                checked += 1
                if pinned != version:
                    wrong.append("%s: v%s（已发布 v%s）" % (relative, pinned, version))
        self.assertGreater(checked, 0, "一条 Folovo Git tag 安装命令都没扫到")
        self.assertEqual([], wrong, "Folovo 安装 tag 与已发布版本不一致：\n  " + "\n  ".join(wrong))

    def test_folovo_stays_preview_only(self):
        if "folovo" not in self.versions:
            self.skipTest("Folovo 不在版本正本里")
        tools_path = FAMILY / "website" / "agent-tools.json"
        if not tools_path.exists():
            self.skipTest("agent-tools.json 不在")
        doc = json.loads(tools_path.read_text(encoding="utf-8"))
        row = (doc.get("products") or {}).get("folovo") or {}
        installation = row.get("installation") or {}
        self.assertIn("preview", installation, "agent-tools.json 没有 Folovo 的 preview 安装命令")
        self.assertNotIn(
            "stable", installation,
            "Folovo 仍是 early preview，不能出现在 stable 渠道（v%s）" % self.versions["folovo"])

    def test_versions_json_and_agent_tools_agree(self):
        versions_path = FAMILY / "website" / "versions.json"
        tools_path = FAMILY / "website" / "agent-tools.json"
        if versions_path.exists():
            doc = json.loads(versions_path.read_text(encoding="utf-8"))
            for product, version in self.versions.items():
                block = doc["products"].get(product)
                if block is None:
                    if product == "folovo":
                        continue
                    self.fail("versions.json 缺 %s" % product)
                if product in ("folovo", "vidovo") and "stable" not in block:
                    self.assertIn("preview", block,
                                  "versions.json %s 缺 preview" % product)
                    self.assertEqual(version, block["preview"],
                                     "versions.json %s.preview" % product)
                    continue
                self.assertIn("stable", block, "versions.json %s 缺 stable" % product)
                for channel in ("stable", "preview"):
                    if channel not in block:
                        continue
                    self.assertEqual(version, block[channel],
                                     "versions.json %s.%s" % (product, channel))
        if tools_path.exists():
            doc = json.loads(tools_path.read_text(encoding="utf-8"))
            products = doc.get("products") or {}
            self.assertIsInstance(products, dict, "agent-tools.json 的 products 应是对象")
            for product, row in products.items():
                if product not in self.versions:
                    continue
                for channel, command in (row.get("installation") or {}).items():
                    if channel not in ("stable", "preview"):
                        continue
                    for name, pinned in PIN_RE.findall(str(command)):
                        self.assertEqual(self.versions[name], pinned,
                                         "agent-tools.json %s.%s" % (product, channel))

    def test_ovo_lab_version_pins_and_metadata_agree(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.M)
        self.assertIsNotNone(match, "ovo-lab/pyproject.toml 缺 version")
        self.assertEqual(self.ovo_lab_version, match.group(1),
                         "ovo-lab/pyproject.toml 与 setup.py 版本不一致")
        versions_path = FAMILY / "website" / "versions.json"
        if versions_path.exists():
            doc = json.loads(versions_path.read_text(encoding="utf-8"))
            shared = doc.get("shared_runtime") or {}
            self.assertEqual(self.ovo_lab_version, shared.get("stable"),
                             "website/versions.json shared_runtime.stable 与 ovo-lab/setup.py 不一致")
        checked, wrong = 0, []
        for relative in self.present:
            for pinned in OVO_LAB_PIN_RE.findall(_read(relative)):
                checked += 1
                if pinned != self.ovo_lab_version:
                    wrong.append("%s: ovo-lab==%s（当前 %s）"
                                 % (relative, pinned, self.ovo_lab_version))
        self.assertGreater(checked, 0, "一条 ovo-lab==X.Y.Z 安装命令都没扫到")
        self.assertEqual([], wrong, "ovo-lab 安装版本不一致：\n  " + "\n  ".join(wrong))

        folovo_ver = self.versions.get("folovo")
        if folovo_ver:
            folovo_wrong = []
            for relative in self.present:
                if not relative.startswith("website/"):
                    continue
                for pinned in FOLOVO_PIN_RE.findall(_read(relative)):
                    if pinned != folovo_ver:
                        folovo_wrong.append("%s: folovo==%s（已发布 %s）" % (relative, pinned, folovo_ver))
            self.assertEqual([], folovo_wrong, "website Folovo 安装版本不一致：\n  " + "\n  ".join(folovo_wrong))

    def test_history_directories_are_not_scanned(self):
        """历史目录里的旧 pin 属于快照，这条测试防止有人把它们「顺手改新」。"""
        self.assertTrue(SURFACES)
        for relative in SURFACES:
            self.assertNotIn("90-历史版本", relative)
            self.assertNotIn("临时工作区", relative)
            self.assertNotIn("/archive/", relative)


if __name__ == "__main__":
    unittest.main()
