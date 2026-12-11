"""`family-vocabulary.json` 的 `local_vocabularies` 必须和产品源码逐字对齐。

这张表以前只被共同层自己读，三个产品零引用——它解释不了也阻止不了产品内
判决词表的分裂（三产品复审 V3 / F-A1）。这里把它变成契约：

* 每个登记的 文件 + 符号，都真的去产品源码里读出来，按集合比对；
* `kind=verdict` 的每个取值都要映射到 `verdicts.canonical` 里的一个词，
  `kind=state` 映射到 `lifecycle.canonical`；
* `subset_of` 声明的子集关系要真的成立；
* 还有**发现**这一半：Verovo 的 `conformance/runners/` 下任何定义了 `PASS`
  的脚本、以及任何名字属于判定类（`VERDICTS` / `CONCLUSIONS` / `GRADES` /
  `STATUS_KNOWN` / `STATUS_REALIZED` / `CHAIN_NODE_STATUSES` /
  `CONTEXT_CLAIM_STATUSES`）的模块级常量，都必须已经登记。没有这一半，
  新增第 9 套词表时这张表会安静地过期。

产品源码不在时（`ovo-lab` 单独取用）跳过；根目录在、文件却不在，算失败。
"""
from __future__ import annotations

import ast
import sys
import os
import unittest
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ovo_acceptance import vocabulary  # noqa: E402

FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()

# 判定类常量的名字。这里只收"这组取值构成一次判断"的名字；`STATUSES` 之类的
# 产品内部属性表不在此列（全族 300 多个，收进来只会把这张表变成另一份噪声）。
JUDGEMENT_NAMES = frozenset({
    "VERDICTS", "CONCLUSIONS", "GRADES",
    "STATUS_KNOWN", "STATUS_REALIZED",
    "CHAIN_NODE_STATUSES", "CONTEXT_CLAIM_STATUSES",
})

# 产品根下不参与扫描的目录/文件名片段。
SKIP_PARTS = ("/tests/", "/test_", "/data/", "/profiles/", "/node_modules/",
              "/.venv/", "/venv/", "/build/", "/dist/", ".egg-info/",
              "/临时工作区/", "/90-历史版本/", "/历史副本/")


def _doc():
    return vocabulary.load_vocabulary()


def _roots(doc):
    block = doc.get("local_vocabularies") or {}
    return {name: (FAMILY / relative).resolve() for name, relative in (block.get("roots") or {}).items()}


def _entries(doc):
    return ((doc.get("local_vocabularies") or {}).get("entries") or {})


def _source(path: Path):
    # 只解析、不执行：产品里个别模块带无效转义序列，解析时会打 DeprecationWarning，
    # 那些和这张表无关，静音掉以免把真正的失败淹在噪声里。
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _string_list(node):
    if isinstance(node, ast.Call) and node.args:
        return _string_list(node.args[0])
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        out = []
        for element in node.elts:
            if isinstance(element, ast.Constant) and isinstance(element.value, str):
                out.append(element.value)
            else:
                return None
        return out
    return None


def _module_string_constants(tree: ast.Module):
    """模块级名字 -> 它声明的字符串（单值给 [str]，集合/元组给列表）。"""
    found = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                values = _string_list(node.value)
                if values is not None:
                    found[target.id] = values
                elif isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    found[target.id] = [node.value.value]
            elif isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple):
                for name_node, value_node in zip(target.elts, node.value.elts):
                    if (isinstance(name_node, ast.Name) and isinstance(value_node, ast.Constant)
                            and isinstance(value_node.value, str)):
                        found[name_node.id] = [value_node.value]
    return found


def _source_trees(path: Path):
    yield _source(path)
    parts_dir = path.with_name(path.stem + "_parts")
    if parts_dir.is_dir():
        for part in sorted(parts_dir.glob("*.py")):
            yield _source(part)


def _values_for(path: Path, symbol_field: str):
    constants = {}
    for tree in _source_trees(path):
        constants.update(_module_string_constants(tree))
    symbols = [part.strip() for part in symbol_field.split(",") if part.strip()]
    missing = [symbol for symbol in symbols if symbol not in constants]
    if missing:
        return None, missing
    values = []
    for symbol in symbols:
        values.extend(constants[symbol])
    return values, []


def _logical_relative(path: Path, root: Path) -> str:
    """Attribute a generated source fragment to its facade module."""
    parts = path.relative_to(root).parts
    if len(parts) >= 2 and parts[-2].endswith("_parts"):
        facade = parts[-2][:-6] + ".py"
        return str(Path(*parts[:-2], facade))
    return str(path.relative_to(root))


def _product_sources(product_root: Path):
    for path in sorted(product_root.rglob("*.py")):
        text = "/" + str(path.relative_to(product_root))
        if any(part in text for part in SKIP_PARTS):
            continue
        yield path


class DeclaredEntriesMatchSourceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = _doc()
        cls.roots = _roots(cls.doc)
        cls.entries = _entries(cls.doc)
        cls.present = [name for name, root in cls.roots.items() if root.is_dir()]

    def setUp(self):
        if not self.present:
            self.skipTest("ovo-lab 单独取用，产品目录不在")

    def test_the_registry_itself_is_structurally_sound(self):
        self.assertEqual([], vocabulary.validate_vocabulary(self.doc))

    def test_every_entry_points_at_a_real_file(self):
        for key, entry in self.entries.items():
            path = self.roots[entry["product"]] / entry["file"]
            self.assertTrue(path.is_file(), "%s: %s 不存在（改名或挪走？）" % (key, path))

    def test_every_declared_value_set_equals_the_product_source(self):
        products = (self.doc.get("lifecycle") or {}).get("products") or {}
        for key, entry in self.entries.items():
            path = self.roots[entry["product"]] / entry["file"]
            values, missing = _values_for(path, entry["symbol"])
            self.assertEqual([], missing, "%s: 源码里找不到符号 %r" % (key, missing))
            # mirrors 条目比的不是一份新映射，而是 lifecycle.products.<product>
            # 那张表的键；这一条让"家族表"和"产品源码"之间第一次有了断言。
            expected = vocabulary._declared_values(entry, products)
            self.assertEqual(sorted(expected), sorted(values),
                             "%s: 登记表和 %s 不一致" % (key, entry["file"]))

    def test_every_verdict_maps_into_the_canonical_verdicts(self):
        canonical = set(self.doc["verdicts"]["canonical"])
        for key, entry in self.entries.items():
            if entry["kind"] != "verdict":
                continue
            unmapped = sorted(set(entry["maps_to"].values()) - canonical)
            self.assertEqual([], unmapped, "%s 映射到家族里没有的判决：%r" % (key, unmapped))


class NewVocabularyMustBeRegisteredTest(unittest.TestCase):
    """发现这一半：没登记的新词表要被抓出来，而不是安静地成为第 9 套。"""

    @classmethod
    def setUpClass(cls):
        cls.doc = _doc()
        cls.roots = _roots(cls.doc)
        cls.entries = _entries(cls.doc)
        cls.present = [name for name, root in cls.roots.items() if root.is_dir()]

    def setUp(self):
        if not self.present:
            self.skipTest("ovo-lab 单独取用，产品目录不在")

    def _registered(self, product: str, relative: str, symbol: str) -> bool:
        for entry in self.entries.values():
            if entry["product"] != product or entry["file"] != relative:
                continue
            if symbol in [part.strip() for part in entry["symbol"].split(",")]:
                return True
        return False

    def test_judgement_like_constants_are_all_registered(self):
        unregistered = []
        present = 0
        for product, root in self.roots.items():
            if not root.is_dir():
                continue
            present += 1
            sources = list(_product_sources(root))
            # 目录在、源码却扫不到，说明根路径写错了；这时继续跑只会安静地通过。
            self.assertTrue(sources, "%s 目录在，但没扫到任何源码：%s" % (product, root))
            for path in sources:
                relative = _logical_relative(path, root)
                try:
                    constants = {}
                    for tree in _source_trees(path):
                        constants.update(_module_string_constants(tree))
                except SyntaxError:  # pragma: no cover - 语法坏的模块不该由这条守卫报
                    continue
                for symbol in constants:
                    if symbol not in JUDGEMENT_NAMES:
                        continue
                    if not self._registered(product, relative, symbol):
                        unregistered.append("%s:%s" % (relative, symbol))
        if present == 0:
            self.skipTest("产品仓库不在，跨产品词表不可达")
        self.assertEqual([], sorted(unregistered),
                         "这些判定类常量没有登记进 local_vocabularies：%r" % (sorted(unregistered),))

    def test_every_conformance_runner_that_declares_a_verdict_is_registered(self):
        runners = self.roots.get("verovo")
        if runners is None or not (runners / "conformance").is_dir():
            self.skipTest("Verovo conformance 目录不在")
        unregistered = []
        for path in sorted((runners / "conformance" / "runners").glob("*.py")):
            try:
                constants = _module_string_constants(_source(path))
            except SyntaxError:  # pragma: no cover
                continue
            if "PASS" not in constants:
                continue
            relative = str(path.relative_to(runners))
            if not self._registered("verovo", relative, "PASS"):
                unregistered.append(relative)
        self.assertEqual([], unregistered,
                         "这些 runner 自己定义了 PASS，却没登记：%r" % (unregistered,))


if __name__ == "__main__":
    unittest.main()
