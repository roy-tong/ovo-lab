"""Skill 上下文预算：量一下每个产品的 SKILL.md 到底有多重，别让它悄悄长回来。

为什么要有这一层
----------------
E-02 的做法一直是「把 SKILL.md 里能搬的段落搬到 references/」。搬完没人量，
下次有人加三段就又长回去了——压缩变成一次性动作，不是约束。这里把「有多重」
变成可测的数：行数、字节、估算 token，以及 SKILL.md 里指向的参考文件是否真的存在。

边界
----
- 量的是**上下文重量**，不是质量：短不等于清楚，长不等于完整。
- token 数是估算（中文按字符、ASCII 按 4 字符/token），只用来比较同一份文件的前后
  变化，不当成计费或模型上限的依据。
- 只读：不移动、不删除、不改写任何 SKILL.md。超预算只报告，不自动压缩。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "ovo.skill-context-budget/1"
BOUNDARY = ("量的是上下文重量，不是质量：行数/token 少不等于清楚；"
            "只读报告，不自动搬段落、不改写任何 SKILL.md")

#: 产品根目录 -> 该产品的 skill 目录（相对产品根）。找不到产品时跳过。
PRODUCT_SKILLS: Dict[str, str] = {
    "askovo": "skills/askovo",
    "growovo": "代码仓库/Growovo/skills",
    "verovo": "代码仓库/skills",
    "folovo": "skills",
}

#: 每个 skill 的 SKILL.md 行数预算。超了要么压缩，要么显式上调并说明理由——
#: 两种都是决定，唯独不能靠"这次先多写一点"默默变长。
BUDGETS: Dict[str, int] = {
    # v2.39 adds dynamic-market and product-portfolio method rows; the
    # operational entry points stay in the main skill, so the budget moves by one line.
    "askovo": 421,
    "growovo-gtm": 380,
    "github-project-ops": 130,
    "verovo": 200,
    # 0.13 adds the professional-delivery loop and joined host/evaluation operations;
    # keep those operational rules in the main skill because they gate real delivery.
    "folovo": 300,
}

#: 缺省预算：没列进 BUDGETS 的新 skill 也不能无上限。
DEFAULT_BUDGET = 300


def _tokens(text: str) -> int:
    """粗略估算：ASCII 4 字符 1 token，非 ASCII 1 字符 1 token。只用于同文件前后比较。"""
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    other = len(text) - ascii_chars
    return int(ascii_chars / 4 + other)


def _reference_links(text: str) -> List[str]:
    """SKILL.md 里指向 references/ 的相对链接目标（Markdown 链接或行内反引号）。"""
    import re

    found: List[str] = []
    for match in re.finditer(r"\]\((references/[^)\s]+)\)", text):
        found.append(match.group(1))
    for match in re.finditer(r"`(references/[^`\s]+)`", text):
        found.append(match.group(1))
    return sorted(dict.fromkeys(found))


def measure_skill(skill_dir: Path) -> Dict[str, Any]:
    path = skill_dir / "SKILL.md"
    if not path.is_file():
        return {"skill": skill_dir.name, "present": False}
    text = path.read_text(encoding="utf-8")
    lines = text.count("\n") + (0 if text.endswith("\n") else 1)
    budget = BUDGETS.get(skill_dir.name, DEFAULT_BUDGET)
    missing = [link for link in _reference_links(text)
               if not (skill_dir / link).is_file()]
    return {
        "skill": skill_dir.name,
        "present": True,
        "path": str(path),
        "lines": lines,
        "bytes": len(text.encode("utf-8")),
        "estimated_tokens": _tokens(text),
        "budget_lines": budget,
        "over_budget": lines > budget,
        "headroom_lines": budget - lines,
        "references": _reference_links(text),
        "missing_references": missing,
    }


def discover(family_root: Any) -> List[Path]:
    root = Path(family_root)
    out: List[Path] = []
    for product, relative in PRODUCT_SKILLS.items():
        base = root / product / relative
        if not base.is_dir():
            continue
        if (base / "SKILL.md").is_file():  # 单 skill 产品（askovo / verovo 直接是 skill 目录）
            out.append(base)
            continue
        for child in sorted(base.iterdir()):
            if child.is_dir() and (child / "SKILL.md").is_file():
                out.append(child)
    return out


def report(family_root: Any) -> Dict[str, Any]:
    skills = [measure_skill(path) for path in discover(family_root)]
    present = [row for row in skills if row.get("present")]
    return {
        "schema": SCHEMA,
        "family_root": str(Path(family_root)),
        "skills": skills,
        "totals": {
            "skills": len(present),
            "lines": sum(row["lines"] for row in present),
            "bytes": sum(row["bytes"] for row in present),
            "estimated_tokens": sum(row["estimated_tokens"] for row in present),
        },
        "over_budget": [row["skill"] for row in present if row["over_budget"]],
        "missing_references": {row["skill"]: row["missing_references"]
                               for row in present if row["missing_references"]},
        "boundary": BOUNDARY,
    }


def render(payload: Dict[str, Any]) -> str:
    lines = ["Skill 上下文重量：%d 个 SKILL.md，共 %d 行 / 估算 %d token"
             % (payload["totals"]["skills"], payload["totals"]["lines"],
                payload["totals"]["estimated_tokens"])]
    for row in payload["skills"]:
        if not row.get("present"):
            lines.append("  %-20s 未找到 SKILL.md（跳过）" % row["skill"])
            continue
        flag = "超预算" if row["over_budget"] else "余 %d 行" % row["headroom_lines"]
        lines.append("  %-20s %4d 行 / %5d token / 预算 %d（%s）"
                     % (row["skill"], row["lines"], row["estimated_tokens"],
                        row["budget_lines"], flag))
        if row["missing_references"]:
            lines.append("    指向不存在的参考文件：%s" % "、".join(row["missing_references"]))
    lines.append("\n边界：%s" % payload["boundary"])
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    import sys

    arguments = list(sys.argv[1:] if argv is None else argv)
    root = Path(arguments[0]) if arguments and not arguments[0].startswith("-") else Path.cwd()
    payload = report(root)
    if "--json" in arguments:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render(payload))
    return 1 if payload["over_budget"] or payload["missing_references"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
