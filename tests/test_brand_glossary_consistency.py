"""品牌术语表必须与四仓 README、官网逐字一致。

2026-11-29 的叙事升级被写进了官网和三份 GitHub README，同时族级建了一张自称
"对外表达正本"的 `01-AI资料/族级文档/族级治理/OVO品牌术语表-v1-20261129.json`。当天三个产品
仓库各做过一次二次复审并**主动改写**了 Hero：

* Growovo `25c7567` Hero = `Turn products into users.` → `97afed1` 明确写
  "new slogan"，改为 `Find users. Grow adoption.`；
* Verovo `39004eb` Hero = `Know what your agents are worth.` → `af65f24`
  "cost-and-delivery slogan"，改为 `Know what your agents cost. Know what they
  deliver.`。

术语表没有跟上。一张自称正本的表，当天就与已发布措辞脱节，而且没有任何东西
会报红——这正是 `ovo家族-三产品策略蔓延复审-20261129` 记的那类病：**每处都
写了规则，却没有一处自动校验"声明集合 == 执行集合"**。

这里把它变成可执行的判断，断言三件事：

* 术语表里每个 Slogan 都逐字出现在它声明的对外面上（README 中英、官网中英）；
* 已退役的 Slogan 不出现在任何对外面、BP 源文件或产业研究文章里；
* 品牌 Slogan 中英两版都在官网首页与 About 页上。

**方向与其他守卫相反**：产品 README 是权威，术语表跟随已发布措辞更新。改一边
必须改另一边，两边不一致就红——但红的时候先看 README，不要"改回去"。

术语表不在时（`ovo-lab` 单独取用、族工作区不在）跳过。
"""
from __future__ import annotations

import json
import re
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()

GLOSSARY = FAMILY / "01-AI资料/族级文档" / "族级治理" / "OVO品牌术语表-v1-20261129.json"

#: 每个产品的 Slogan 必须逐字出现在这些对外面上。键是 `products.<name>.slogan` 的语言。
#: 官网中英双版都只挂英文 Slogan，中文 Slogan 落在中文 README 上。
SLOGAN_SURFACES = {
    "askovo": {
        "zh": ["Askovo/README.zh-CN.md"],
        "en": ["Askovo/README.md", "website/index.html", "website/en.html"],
    },
    "growovo": {
        "zh": ["Growovo/代码仓库/Growovo/README.md"],
        "en": [
            "Growovo/代码仓库/Growovo/README.en.md",
            "website/index.html",
            "website/en.html",
        ],
    },
    "verovo": {
        "zh": ["Verovo/代码仓库/README.zh-CN.md"],
        "en": [
            "Verovo/代码仓库/README.md",
            "website/index.html",
            "website/en.html",
        ],
    },
    "folovo": {
        "zh": ["Folovo/README.zh-CN.md"],
        "en": [
            "Folovo/README.md",
            "website/index.html",
            "website/en.html",
        ],
    },
}

#: 品牌 Slogan 必须出现在这些页面上（中英各自）。
BRAND_SLOGAN_SURFACES = {
    "zh": ["website/index.html", "website/about.html"],
    "en": ["website/en.html", "website/en-about.html"],
}

#: 2026-11-30 起对外统一为 OVO Lab。旧名只允许留在历史版本、发布记录和内部契约名里。
BRAND_NAME = "OVO Lab"
FORMER_BRAND_NAMES = (
    "ovo family",
    "OVO family",
    "ovo 产品族",
    "OVO 产品族",
    "ovo 家族",
    "OVO 家族",
)

#: 品牌名必须出现在这些对外面上。产品页保持产品名，不强制出现族名。
BRAND_NAME_SURFACES = (
    "README.md",
    "llms.txt",
    "website/index.html",
    "website/en.html",
    "website/about.html",
    "website/en-about.html",
    "website/README.md",
    "website/llms.txt",
    "02-工程与数据/dsh-plugins/README.md",
    "Askovo/README.md",
    "Askovo/README.zh-CN.md",
    "Growovo/代码仓库/Growovo/README.md",
    "Growovo/代码仓库/Growovo/README.en.md",
    "Verovo/代码仓库/README.md",
    "Verovo/代码仓库/README.zh-CN.md",
    "Folovo/README.md",
    "Folovo/README.zh-CN.md",
    "ovo-lab/README.md",
)

#: 已退役的 Slogan。这些词只允许留在 CHANGELOG、RELEASE 记录和 `90-历史版本/` 里。
RETIRED_SLOGANS = (
    "Turn products into users",
    "Know what your agents are worth",
    "让好产品找到真正的用户",
    "知道 Agent 花了多少钱，又创造了多少价值",
)

#: 参与"退役 Slogan 不得出现"扫描的现行对外面。历史发布记录不在此列。
LIVE_SURFACES = (
    "Askovo/README.md",
    "Askovo/README.zh-CN.md",
    "Growovo/代码仓库/Growovo/README.md",
    "Growovo/代码仓库/Growovo/README.en.md",
    "Verovo/代码仓库/README.md",
    "Verovo/代码仓库/README.zh-CN.md",
    "website/index.html",
    "website/en.html",
    "website/about.html",
    "website/en-about.html",
    "website/start.html",
    "website/en-start.html",
    "website/cases.html",
    "website/en-cases.html",
    "Folovo/README.md",
    "Folovo/README.zh-CN.md",
    "website/folovo/index.html",
    "website/folovo/en.html",
    "README.md",
    "llms.txt",
    "website/README.md",
    "website/llms.txt",
    "02-工程与数据/dsh-plugins/README.md",
    "website/askovo/index.html",
    "website/askovo/en.html",
    "website/growovo/index.html",
    "website/growovo/en.html",
    "website/verovo/index.html",
    "website/verovo/en.html",
    "Askovo/website/faq.html",
    "Askovo/website/en/faq.html",
    "Askovo/website/glossary.html",
    "Askovo/website/en/glossary.html",
    "Askovo/website/guides/need-validation.html",
    "Askovo/website/en/guides/need-validation.html",
    "Growovo/代码仓库/Growovo/docs/cases/README.md",
    "Growovo/代码仓库/Growovo/docs/cases/README.en.md",
    "Growovo/代码仓库/Growovo/docs/cases/askovo.md",
    "Growovo/代码仓库/Growovo/docs/cases/askovo.en.md",
    "Growovo/代码仓库/Growovo/docs/cases/verovo.md",
    "Growovo/代码仓库/Growovo/docs/cases/verovo.en.md",
    "00-当前交付/产品族-BP/OVO-BP-20261129-专业服务叙事版/逐页文案与讲稿.md",
    "00-当前交付/产品族-BP/OVO-BP-20261129-专业服务叙事版/内部/slides.json",
    "01-AI资料/族级文档/研究/ovo-产业研究文章/01-askovo-从信息获取到产品决策-20261129.md",
    "01-AI资料/族级文档/研究/ovo-产业研究文章/02-growovo-当生产不再稀缺增长为何成为瓶颈-20261129.md",
    "01-AI资料/族级文档/研究/ovo-产业研究文章/03-verovo-超越曝光与点击-20261129.md",
    "01-AI资料/族级文档/研究/ovo-产业研究文章/04-ovo-从智能助手到专业服务-20261129.md",
)

#: 扫到的现行对外面少于这个数，说明路径写错了，不要静默通过。
MIN_EXPECTED_SURFACES = 30


def _load():
    return json.loads(GLOSSARY.read_text(encoding="utf-8"))


def _plain(text):
    """去掉 HTML 标签，留下页面上真正读到的文字。

    官网把中文 Slogan 排成 `不止于辅助，<br>交付<em>业务结果。</em>`——视觉上是
    一句，原始 HTML 里不是。比对可见文字，不比对源码。
    """
    return re.sub(r"<[^>]+>", "", text)


def _read(relative):
    text = (FAMILY / relative).read_text(encoding="utf-8")
    if relative.endswith((".html", ".htm")):
        return _plain(text)
    # Markdown 里反引号包的是路径和命令，不是对外措辞：族目录本身就叫
    # `01-商业项目/ovo family/`，README 引它时必须写真名。比对外表达时把
    # 行内代码整段去掉，避免把「写对了的路径」判成「还在用旧族名」。
    return re.sub(r"`[^`\n]*`", "", text)


class BrandGlossaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not GLOSSARY.exists():
            raise unittest.SkipTest("族工作区不在，品牌术语表不可达")
        cls.doc = _load()
        cls.present = [p for p in LIVE_SURFACES if (FAMILY / p).exists()]

    def setUp(self):
        if not self.present:
            self.skipTest("现行对外面一个都不在")

    def test_the_glossary_is_structurally_sound(self):
        self.assertEqual("ovo.brand-glossary/1", self.doc["schema"])
        for key in ("brand", "gaps", "products", "status_words"):
            self.assertIn(key, self.doc, "术语表缺 %r" % key)
        for name, block in self.doc["products"].items():
            self.assertIn(name, SLOGAN_SURFACES, "术语表新增了没登记对外面的产品 %r" % name)
            for lang in ("zh", "en"):
                self.assertTrue(block["slogan"][lang].strip(),
                                "%s 的 %s Slogan 是空的" % (name, lang))

    def test_the_brand_name_is_ovo_lab(self):
        brand = self.doc["brand"]
        self.assertEqual(BRAND_NAME, brand["ovo_name"]["zh"])
        self.assertEqual(BRAND_NAME, brand["ovo_name"]["en"])
        self.assertEqual("ovo lab", brand["wordmark"]["zh"])
        self.assertEqual("ovo lab", brand["wordmark"]["en"])

    def test_the_brand_name_appears_on_its_declared_surfaces(self):
        checked = 0
        for relative in BRAND_NAME_SURFACES:
            if not (FAMILY / relative).exists():
                continue
            checked += 1
            self.assertIn(
                BRAND_NAME, _read(relative),
                "品牌名 %r 没有出现在 %s；对外面仍在使用旧族名"
                % (BRAND_NAME, relative),
            )
        self.assertGreater(checked, 0, "一条品牌名对外面都没扫到")

    def test_former_brand_names_are_gone_from_live_surfaces(self):
        offenders = []
        for relative in self.present:
            text = _read(relative)
            for former in FORMER_BRAND_NAMES:
                if re.search(r"(?<![A-Za-z])" + re.escape(former), text):
                    offenders.append("%s: %s" % (relative, former))
        self.assertEqual([], offenders,
                         "旧族名还留在现行对外面上：%r" % (offenders,))

    def test_the_four_gaps_are_declared(self):
        gaps = self.doc["gaps"]
        self.assertEqual(
            {"expertise_gap", "growth_gap", "accountability_gap", "content_gap"}, set(gaps),
            "结构性缺口的键变了；族级叙事正本是这四条",
        )
        products = {gaps[key]["product"] for key in gaps}
        self.assertEqual({"Askovo", "Growovo", "Verovo", "Folovo"}, products)

    def test_every_product_slogan_appears_on_its_declared_surfaces(self):
        checked = 0
        for name, langs in SLOGAN_SURFACES.items():
            for lang, files in langs.items():
                slogan = self.doc["products"][name]["slogan"][lang]
                for relative in files:
                    if relative not in self.present:
                        continue
                    text = _read(relative)
                    checked += 1
                    self.assertIn(
                        slogan, text,
                        "%s 的 %s Slogan %r 没有出现在 %s；"
                        "术语表与已发布措辞不一致（以 README 为准）"
                        % (name, lang, slogan, relative),
                    )
        self.assertGreater(checked, 0, "一条都没比对到，SLOGAN_SURFACES 大概写错了")

    def test_the_brand_slogan_appears_on_the_site(self):
        for lang, files in BRAND_SLOGAN_SURFACES.items():
            slogan = self.doc["brand"]["slogan"][lang]
            for relative in files:
                if relative not in self.present:
                    continue
                self.assertIn(
                    slogan, _read(relative),
                    "品牌 %s Slogan %r 没有出现在 %s" % (lang, slogan, relative),
                )

    def test_retired_slogans_are_gone_from_live_surfaces(self):
        # 术语表自己的 `slogan_policy` 有意记录改名历史，不参与这条扫描。
        offenders = []
        for relative in self.present:
            text = _read(relative)
            for retired in RETIRED_SLOGANS:
                if retired in text:
                    offenders.append("%s: %s" % (relative, retired))
        self.assertEqual([], offenders,
                         "已退役的 Slogan 还留在现行对外面上：%r" % (offenders,))


class ScanCoverageTest(unittest.TestCase):
    """扫描面本身也要有下限，否则删掉一个文件就能让上一条测试静默通过。"""

    @classmethod
    def setUpClass(cls):
        if not GLOSSARY.exists():
            raise unittest.SkipTest("族工作区不在，品牌术语表不可达")

    def setUp(self):
        if not FAMILY.is_dir():
            self.skipTest("族工作区不在")

    def test_the_scan_saw_the_live_surfaces(self):
        present = [p for p in LIVE_SURFACES if (FAMILY / p).exists()]
        self.assertGreaterEqual(
            len(present), MIN_EXPECTED_SURFACES,
            "只扫到 %d 个现行对外面（期望 >= %d），LIVE_SURFACES 的路径大概写错了"
            % (len(present), MIN_EXPECTED_SURFACES),
        )


if __name__ == "__main__":
    unittest.main()
