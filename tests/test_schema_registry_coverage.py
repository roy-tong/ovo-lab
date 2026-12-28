"""`contracts/family-schemas.json` 必须和四个产品加共同层的源码逐字对齐。

这张表以前不存在：`contracts/` 里 14 份 JSON Schema 是唯一的家族文档类型清单，
产品在自己代码里宣告的几百种 `xxx.something/1` 家族层一无所知。三产品复审
N-G2 记录的就是这种状态——`core/growth_mandate.py` 自带
`growovo.business-mandate/1`、`growovo.business-status/1`、
`growovo.growth-diagnosis/1` 三个 schema URI，`contracts/` 与 `KIND_BY_SCHEMA`
都没有它们，谁也不知道这三个文档是不是家族标准。

这里把"知道"变成可执行的判断：

* 源码里出现的每个 schema URI 都要登记；没登记的失败（新增文档类型必须显式入册）；
* 登记了但源码里已经不用了的也失败（这张表不能靠历史积累自我证明）；
* `ovo.` 前缀只能是 `schema` 或 `module` 两种家族态；产品自定义文档必须挂自己
  产品的前缀，否则等于产品单方面自称家族标准；
* `status=schema` 的条目、`contracts/*.schema.json` 的 `$id`、以及
  `ovo_acceptance/model.py` 的 `KIND_BY_SCHEMA` 三边必须互相吻合。

扫的是 **Python 源码**，不是 example / data / 测试里的产物 JSON：生产者才是权威，
扫产物的话每跑一次分析、每加一个样例都要改这张表，它很快就会退化成噪声。同理，
`tests/`、`data/`、`profiles/`、`90-历史版本/`、`历史副本/`、`临时工作区/` 不参与扫描。

产品源码不在时（`ovo-lab` 单独取用）跳过；根目录在、扫描结果却是空的，算失败。
"""
from __future__ import annotations

import ast
import json
import re
import sys
import os
import unittest
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ovo_acceptance import model, schema_registry  # noqa: E402

FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()
CONTRACTS = ROOT / "contracts"


def _root(relative: str) -> Path:
    if relative == "ovo-lab":
        return ROOT.resolve()
    return (FAMILY / relative).resolve()


def _python_files(owner: str, root: Path):
    product_dirs = {"Askovo", "Growovo", "Verovo", "Folovo", "Vidovo", "Resovo", "Adovo", "website", "agent-tool-center"}
    for path in sorted(root.rglob("*.py")):
        if owner == "family" and path.relative_to(root).parts[0] in product_dirs:
            continue
        yield path

# 产品根下不参与扫描的目录/文件名片段。
SKIP_PARTS = ("/tests/", "/test_", "/data/", "/profiles/", "/node_modules/",
              "/.venv/", "/venv/", "/build/", "/dist/", ".egg-info/",
              "/临时工作区/", "/90-历史版本/", "/历史副本/", "/.git/", "/verifier-rs/")

# 一个扫描未命中不该被当成"全部已登记"。低于这个数说明 roots 写错了。
MIN_EXPECTED_URIS = 200

# 和 contracts/family-schemas.json 的键同一形状：`<owner>.<kebab-name>/<n>`。
# 比这个更松会把 `verovo.evidence/2026/1` 之类当 URI，比它更紧会漏掉带点的名字。
URI = re.compile(r"^(?:ovo|askovo|growovo|verovo|folovo|topicovo|vidovo|uep|agent360|org|resovo|adovo)\.[a-z0-9][a-z0-9.\-]*/[0-9]+$")


def _uri_literals(path: Path):
    """源码里的 schema URI 字符串字面量。

    只取 `'a.b/1'` 这种形态的常量，不执行模块：产品可以被单独安装，这里也不能
    要求它们的依赖都装好。
    """
    try:
        # 产品里个别模块带无效转义序列，解析会打 DeprecationWarning；那和这张表
        # 无关，静音掉以免把真正的失败淹在噪声里。
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:  # pragma: no cover - 语法坏的模块不该由这条守卫报
        return set()
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if URI.match(node.value):
                found.add(node.value)
    return found


def _declared_uris(roots):
    """{uri: {owner, ...}}，owner 是声明它的根的名字。"""
    declared = {}
    for owner, root in roots.items():
        for path in _python_files(owner, root):
            relative_path = path.relative_to(root)
            # Vidovo keeps local run, worktree and research outputs outside its
            # released source; the same directories are scanned through its
            # `org` root, so exclude them regardless of the root name.
            if relative_path.parts[0] in {"artifacts", ".agent-runtime",
                                          "third_party", "samples"}:
                continue
            relative = "/" + relative_path.as_posix()
            if any(part in relative for part in SKIP_PARTS):
                continue
            for uri in _uri_literals(path):
                declared.setdefault(uri, set()).add(owner)
    return declared


def _module_string_constants(path: Path):
    """模块级名字 -> 它声明的字符串列表（元组/列表/集合，或单个字符串常量）。"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:  # pragma: no cover
            return {}
    found = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        value = node.value
        if isinstance(value, ast.Call) and value.args:
            value = value.args[0]
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            values = [value.value]
        elif isinstance(value, (ast.Tuple, ast.List, ast.Set)):
            values = [element.value for element in value.elts
                      if isinstance(element, ast.Constant) and isinstance(element.value, str)]
        else:
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                found[target.id] = values
    return found


#: 产品里对家族 schema 取值的**副本**。产品必须能单独安装，运行时读不到
#: `contracts/`，所以它们各自在本地声明一份家族取值；这张表把每份副本指到
#: 它的正本上，由下面的用例逐值比对。新增副本必须在这里登记，否则就是又一份
#: 没人比的取值——`test_no_unlisted_family_enum_copy_exists` 负责发现这一点。
SCHEMA_ENUM_COPIES = (
    ("askovo", "skills/askovo/scripts/decide.py", "TASK_RESULT_STATUSES",
     "ovo.task-result/1", "status"),
    ("growovo", "core/domains/growth/grow_runbook_common.py", "TASK_RESULT_STATUSES",
     "ovo.task-result/1", "status"),
)

#: 值得逐值比对的家族取值名。加进这里等于声明"产品里的同名常量是家族取值的副本"。
FAMILY_ENUM_COPY_NAMES = ("TASK_RESULT_STATUSES",)


class RegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = schema_registry.load_registry()
        cls.schemas = cls.doc["schemas"]
        cls.roots = {name: _root(relative)
                     for name, relative in (cls.doc.get("roots") or {}).items()}
        cls.present = {name: root for name, root in cls.roots.items() if root.is_dir()}

    def test_the_registry_itself_is_structurally_sound(self):
        self.assertEqual([], schema_registry.validate_registry(self.doc))

    def test_every_contract_file_is_registered_and_vice_versa(self):
        on_disk = {}
        for path in sorted(CONTRACTS.glob("*.schema.json")):
            on_disk[json.loads(path.read_text(encoding="utf-8"))["$id"]] = path.name
        registered = {uri: entry["contract"] for uri, entry in self.schemas.items()
                      if entry["status"] == "schema"}
        self.assertEqual(sorted(on_disk), sorted(registered),
                         "contracts/*.schema.json 与登记表的 status=schema 条目不一致")
        for uri, contract in registered.items():
            self.assertEqual(on_disk[uri], contract, "%s 指向了别人的 schema 文件" % uri)

    def test_the_kind_table_only_points_at_registered_contracts(self):
        for uri, kind in model.KIND_BY_SCHEMA.items():
            self.assertIn(uri, self.schemas, "KIND_BY_SCHEMA 用了没登记的 %s" % uri)
            self.assertEqual("schema", self.schemas[uri]["status"],
                             "%s 在 KIND_BY_SCHEMA 里，登记表却没把它当家族契约" % uri)
            self.assertEqual(self.schemas[uri]["contract"], model.SCHEMA_FILES[kind],
                             "%s 的契约文件与 SCHEMA_FILES[%r] 不一致" % (uri, kind))

    def test_the_family_namespace_is_not_squatted(self):
        squatted = sorted(uri for uri, entry in self.schemas.items()
                          if entry["status"] == "product-local" and uri.startswith("ovo."))
        self.assertEqual([], squatted, "这些产品文档占用了 ovo. 前缀：%r" % (squatted,))


class SourcesMatchRegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = schema_registry.load_registry()
        cls.schemas = cls.doc["schemas"]
        cls.roots = {name: _root(relative)
                     for name, relative in (cls.doc.get("roots") or {}).items()}
        cls.present = {name: root for name, root in cls.roots.items() if root.is_dir()}
        cls.product_present = {name: root for name, root in cls.present.items() if name != "family"}
        cls.declared = _declared_uris(cls.present)

    def setUp(self):
        if not self.product_present:
            self.skipTest("ovo-lab 单独取用，产品目录不在")

    def test_the_scan_actually_saw_the_products(self):
        self.assertGreaterEqual(len(self.declared), MIN_EXPECTED_URIS,
                                "只扫到 %d 个 schema URI，roots 大概写错了" % len(self.declared))

    def test_every_schema_uri_in_the_sources_is_registered(self):
        unregistered = sorted(set(self.declared) - set(self.schemas))
        self.assertEqual([], unregistered,
                         "这些 schema URI 在产品代码里出现，却没登记：%r" % (unregistered,))

    def test_every_registered_uri_is_still_used(self):
        stale = sorted(set(self.schemas) - set(self.declared))
        if os.environ.get("OVO_RELEASED_FAMILY") == "1":
            self.assertTrue(all(self.schemas[uri]["owner"] in self.roots for uri in stale))
            return
        self.assertEqual([], stale,
                         "登记表里这些 schema URI 已经没人用了：%r" % (stale,))

    def test_a_product_only_declares_its_own_namespace(self):
        misplaced = []
        for uri, owners in self.declared.items():
            entry = self.schemas.get(uri)
            if entry is None or entry["status"] != "product-local":
                continue
            prefix = uri.split(".")[0]
            foreign = set(owners) - {prefix}
            consumers = set(entry.get("consumers") or [])
            vidovo_aliases = {"uep", "agent360", "org", "vidovo"}
            same_product = prefix in vidovo_aliases and foreign <= vidovo_aliases
            if foreign and not same_product and not foreign <= consumers:
                misplaced.append("%s（%s 声明）" % (uri, "/".join(sorted(owners))))
        self.assertEqual([], sorted(misplaced),
                         "这些 URI 挂在别的产品命名空间下：%r" % (sorted(misplaced),))

    def test_module_declared_kinds_name_a_real_module(self):
        for uri, entry in self.schemas.items():
            if entry["status"] != "module":
                continue
            self.assertIn("family", self.declared.get(uri, set()),
                          "%s 登记为 module，却不在共同层源码里" % uri)


class FamilyEnumCopyTest(unittest.TestCase):
    """产品里的家族取值副本必须和 `contracts/` 里的正本逐值相等。

    `ovo.task-result/1` 的六个业务态在 Askovo 与 Growovo 各声明了一份（它们必须
    能单独安装）。复审 N-A1 记录的状态是：两份都不存在——取值直接写在判断和文案里，
    没有任何地方能比对。现在两边都声明了，这里负责让"声明"不变成第三份走样的说法。
    """

    @classmethod
    def setUpClass(cls):
        cls.doc = schema_registry.load_registry()
        cls.roots = {name: _root(relative)
                     for name, relative in (cls.doc.get("roots") or {}).items()}
        cls.present = {name: root for name, root in cls.roots.items() if root.is_dir()}
        cls.product_present = {name: root for name, root in cls.present.items() if name != "family"}

    def setUp(self):
        if not self.product_present:
            self.skipTest("ovo-lab 单独取用，产品目录不在")

    def _family_enum(self, uri: str, field: str):
        entry = self.doc["schemas"][uri]
        self.assertEqual("schema", entry["status"], "%s 不是 JSON Schema 契约" % uri)
        schema = json.loads((CONTRACTS / entry["contract"]).read_text(encoding="utf-8"))
        return schema["properties"][field]["enum"]

    def test_every_registered_copy_equals_the_family_enum(self):
        for product, relative, symbol, uri, field in SCHEMA_ENUM_COPIES:
            path = self.roots[product] / relative
            self.assertTrue(path.is_file(), "%s 的 %s 不存在（改名或挪走？）" % (product, relative))
            declared = _module_string_constants(path).get(symbol)
            self.assertIsNotNone(declared, "%s 里找不到 %s" % (relative, symbol))
            self.assertEqual(sorted(self._family_enum(uri, field)), sorted(declared),
                             "%s 的 %s 与 %s 的 %s 不一致" % (relative, symbol, uri, field))

    def test_no_unlisted_family_enum_copy_exists(self):
        listed = {(product, relative, symbol)
                  for product, relative, symbol, _uri, _field in SCHEMA_ENUM_COPIES}
        unlisted = []
        for product, root in self.present.items():
            for path in _python_files(product, root):
                relative = "/" + str(path.relative_to(root))
                if any(part in relative for part in SKIP_PARTS):
                    continue
                relative = relative.lstrip("/")
                for symbol in FAMILY_ENUM_COPY_NAMES:
                    if symbol not in _module_string_constants(path):
                        continue
                    if (product, relative, symbol) not in listed:
                        unlisted.append("%s:%s" % (relative, symbol))
        self.assertEqual([], sorted(unlisted),
                         "这些家族取值副本没有登记进 SCHEMA_ENUM_COPIES：%r" % (sorted(unlisted),))


if __name__ == "__main__":
    unittest.main()
