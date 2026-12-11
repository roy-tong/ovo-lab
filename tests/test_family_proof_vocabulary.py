"""家族证明契约的词汇，在产品里必须只有一份副本，且和正本逐字相同。

`ovo_acceptance/proof.py` 是 `ovo.proof/1`、`ovo.proof-checks/1`、
`ovo.replay-manifest/1` 和三产品共用的五态（`PASS` / `FAIL` / `UNCHECKED` /
`INDETERMINATE` / `EXPIRED`）的正本。

三个产品各自独立可安装（Askovo 是 skill，Growovo 是可 pip 装的新浪执行层，
Verovo 是 healthcheck + buyer-ledger 两个包），**运行时不能 import 兄弟目录**，
所以每处只能声明自己的一份副本。副本之间没有任何机制保证一致——这正是这里
要补的：一份静态守卫，不需要 import 任何一个产品，也不需要它们装得上。

它锁四件事：

1. 每个产品声明的 `PROOF_SCHEMA` / `CHECKS_SCHEMA` / `REPLAY_SCHEMA` /
   `PROOF_STATUSES` 都和 `proof.py` 里的正本相等。
2. 这几个 schema URI 在产品源码里**只出现在常量定义处**，不再有裸字面量
   （以前是 `"schema": "ovo.proof/1"` 直接写在几处 dict 里，改族级契约只能靠
   grep）。
3. 每个产品的 `_status()`（把逐项检查压成一个态的地方）返回的字符串都在家族
   五态之内。之前它返回 `BLOCKED`——一个家族里不存在的态，下游按家族状态机
   读 `proof_status` 时读到的是自己不认识的值。
4. 上面这些提取都不允许"什么都没提到"就算通过：形状变了要吵，不能静默跳过。

产品目录不存在时（`ovo-lab` 被单独取出来用，或将来独立成协议仓库）
整个测试跳过；产品目录在、文件却不在，算失败——那是改名或者挪走，不该被
当成"这里没有产品"。
"""
from __future__ import annotations

import ast
import sys
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ovo_acceptance import proof  # noqa: E402

FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or ROOT.parent).absolute()

SCHEMA_CONSTANTS = {
    "PROOF_SCHEMA": proof.PROOF_SCHEMA,
    "CHECKS_SCHEMA": proof.CHECKS_SCHEMA,
    "REPLAY_SCHEMA": proof.REPLAY_SCHEMA,
}

# (产品, 产品目录, 声明了这些常量的源文件, 是否产出聚合态)
# buyer-ledger 只写 schema URI，不聚合检查态，所以不要求它有 `PROOF_STATUSES`
# 和 `_status()`；把这条显式写出来，比让它"碰巧没找到就跳过"要可靠。
PRODUCTS = (
    ("Askovo", FAMILY / "Askovo", "skills/askovo/scripts/proof_export.py", True),
    ("Growovo", FAMILY / "Growovo/代码仓库/Growovo", "core/domains/misc/proof_export.py", True),
    ("Verovo", FAMILY / "Verovo/代码仓库/healthcheck",
     "verovo_healthcheck/proof_export.py", True),
    ("Verovo/buyer-ledger", FAMILY / "Verovo/代码仓库/buyer-ledger",
     "buyer_ledger/reproduce_proof.py", False),
)


def _present_products():
    return [item for item in PRODUCTS if item[1].is_dir()]


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _is_delegated(path: Path) -> bool:
    """T2-3: products may delegate to the canonical ovo-lab module."""
    return "ovo_acceptance.proof_export" in path.read_text(encoding="utf-8")


def _string_elements(node: ast.AST):
    """`frozenset({...})` / `{...}` / `(...)` / `[...]` 里的字符串字面量。"""
    if isinstance(node, ast.Call) and node.args:
        return _string_elements(node.args[0])
    if isinstance(node, (ast.Set, ast.Tuple, ast.List)):
        values = []
        for element in node.elts:
            if isinstance(element, ast.Constant) and isinstance(element.value, str):
                values.append(element.value)
        return values
    return None


def _module_constants(tree: ast.Module) -> dict:
    found = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            found[target.id] = node.value.value
            continue
        values = _string_elements(node.value)
        if values is not None:
            found[target.id] = frozenset(values)
    return found


def _schema_literal_sites(tree: ast.Module, uri: str):
    """源码里出现给定 schema URI 的每一处（行号，是否在常量定义里）。"""
    declared = {id(node.value) for node in tree.body
                if isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Constant)}
    sites = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == uri:
            sites.append((node.lineno, id(node) in declared))
    return sites


def _status_returns(tree: ast.Module):
    """`_status()` 里可能返回的字符串常量。

    包含两种形状：直接 `return "X"`，以及 `for status in ("A", "B", ...)`
    这种候选元组。返回 None 表示这个模块里没有 `_status`。
    """
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name != "_status":
            continue
        values = []
        for inner in ast.walk(node):
            if isinstance(inner, ast.Return) and isinstance(inner.value, ast.Constant):
                if isinstance(inner.value.value, str):
                    values.append(inner.value.value)
            if isinstance(inner, ast.For) and isinstance(inner.iter, (ast.Tuple, ast.List, ast.Set)):
                for element in inner.iter.elts:
                    if isinstance(element, ast.Constant) and isinstance(element.value, str):
                        values.append(element.value)
        return values
    return None


class SchemaConstantsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.products = _present_products()

    def test_the_family_is_assembled(self):
        if not self.products:
            self.skipTest("ovo-lab 单独使用，兄弟产品目录不在")
        self.assertTrue(FAMILY.is_dir())

    def test_every_product_source_is_present(self):
        if not self.products:
            self.skipTest("ovo-lab 单独使用，兄弟产品目录不在")
        for name, base, relative, _aggregates in self.products:
            self.assertTrue((base / relative).is_file(),
                            "%s 的 %s 不见了（改名或挪走？）" % (name, relative))

    def test_every_product_declares_the_family_schema_uris(self):
        if not self.products:
            self.skipTest("ovo-lab 单独使用，兄弟产品目录不在")
        for name, base, relative, _aggregates in self.products:
            if _is_delegated(base / relative):
                continue
            declared = _module_constants(_parse(base / relative))
            for constant, expected in SCHEMA_CONSTANTS.items():
                self.assertEqual(expected, declared.get(constant),
                                 "%s.%s 与 ovo_acceptance.proof 的正本不一致"
                                 % (name, constant))

    def test_schema_uris_appear_only_at_the_constant_declaration(self):
        """再写裸字面量就会在这里报出来——那时改族级契约又要靠 grep。"""
        if not self.products:
            self.skipTest("ovo-lab 单独使用，兄弟产品目录不在")
        for name, base, relative, _aggregates in self.products:
            tree = _parse(base / relative)
            for uri in SCHEMA_CONSTANTS.values():
                stray = [line for line, is_declaration in _schema_literal_sites(tree, uri)
                         if not is_declaration]
                self.assertEqual([], stray,
                                 "%s 里 %s 还有裸字面量（行 %r），应改用常量"
                                 % (name, uri, stray))

    def test_every_product_uses_the_family_status_vocabulary(self):
        if not self.products:
            self.skipTest("ovo-lab 单独使用，兄弟产品目录不在")
        self.assertEqual(("PASS", "FAIL", "UNCHECKED", "INDETERMINATE", "EXPIRED"),
                         tuple(proof.STATUSES))
        for name, base, relative, aggregates in self.products:
            if _is_delegated(base / relative):
                continue
            declared = _module_constants(_parse(base / relative))
            if not aggregates:
                self.assertNotIn("PROOF_STATUSES", declared,
                                 "%s 不产出聚合态，不该声明 PROOF_STATUSES" % name)
                continue
            self.assertEqual(frozenset(proof.STATUSES), declared.get("PROOF_STATUSES"),
                             "%s.PROOF_STATUSES 与 ovo_acceptance.proof.STATUSES 不一致"
                             % name)


class AggregateStatusTest(unittest.TestCase):
    """聚合态只能是家族五态之一。"""

    @classmethod
    def setUpClass(cls):
        cls.products = [item for item in _present_products() if item[3]]

    def test_no_product_aggregates_into_a_status_outside_the_family(self):
        if not self.products:
            self.skipTest("ovo-lab 单独使用，兄弟产品目录不在")
        for name, base, relative, _aggregates in self.products:
            if _is_delegated(base / relative):
                continue
            values = _status_returns(_parse(base / relative))
            self.assertIsNotNone(values, "%s 里找不到 `_status()`，形状变了？" % name)
            self.assertTrue(values, "%s 的 `_status()` 没有提取到任何返回态，形状变了？" % name)
            outside = sorted(set(values) - set(proof.STATUSES))
            self.assertEqual([], outside,
                             "%s 的 `_status()` 会返回家族词汇以外的态：%r" % (name, outside))

    def test_the_vocabulary_the_guard_reads_is_the_published_one(self):
        """这条防的是守卫本身走样：正本被改宽以后，上面的检查会一起变宽。"""
        self.assertEqual(5, len(proof.STATUSES))
        self.assertIn("INDETERMINATE", proof.STATUSES)
        self.assertIn("UNCHECKED", proof.STATUSES)
        self.assertNotIn("BLOCKED", proof.STATUSES)


if __name__ == "__main__":
    unittest.main()
