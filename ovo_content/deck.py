"""Deterministic review of a deck against its own declared contract.

A deck fails in ways that are visible without a browser and without taste:

* the title promises seven assets and the page shows three;
* body copy is 12px on a 1600px canvas, or a page carries 900 characters;
* light and dark pages alternate one for one until the room hurts;
* two text blocks sit on top of each other in the lower-left corner, or the
  last line runs into the footer;
* a number is rendered at display size but never says what it measures, so a
  reader asks "5,000万次 of what?";
* a stage is positioned at ``50%/50%`` without re-centering, so the whole
  page sits in the bottom-right corner;
* a source point the author said was mandatory never appears in any page;
* sections run out of order or one has no takeaway;
* every page carries a caveat, so the evidence boundary becomes the argument.

Those are mechanical, so this module checks them mechanically. It does not
judge composition, imagery or whether the argument is true; a PASS here is
not a design review and not a business verdict. A dimension without an input
is reported as ``UNCHECKED`` together with the missing names — a deck that was
never measured does not get a free PASS.

The document is ``ovo.deck-review/1``: pages declare their section, role,
theme, claim, printed ``label``, ``blocks`` and ``metrics``; the deck declares
its spine, anchors, canvas and type scale, and ``review`` returns findings.
Every finding cites the printed label when the page declares one, so a reader
who says "p18" and the machine that says "index 19" are talking about the same
page. Callers build the document; this module owns the rules so Folovo, a host
agent and the acceptance layer read the same thresholds.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from ovo_acceptance.verdicts import aggregate

from . import boundary, deck_hygiene, language

SCHEMA = "ovo.deck-review/1"

CANVAS = {"width": 1600, "height": 900}
TYPE_REFERENCE_WIDTH = 1600
#: 1600 宽画布上的下限；画布更窄时按比例换算，见 ``type_floor``。
TYPE_FLOOR = {"body": 18.0, "title": 34.0}
#: 每页可见文字预算。低于下限通常是「一页一句」，高于上限是「把文档搬上页面」。
TEXT_BUDGET = {"min": 40, "max": 420}
#: 相邻页换主题的次数 / 换页次数。超过就说明在闪，不是在设计节奏。
THEME_FLIP_RATIO = 0.34
#: 连续多少页严格深浅交替就算一run闪烁。
THEME_FLIP_RUN = 3
#: 连续多少页使用同一版式组件时给出提示。
SAME_COMPONENT_RUN = 3
SAFE_MARGIN = 0.04
#: 真正越出画布才判错；安全边距是建议，不是 3px 误差就失败。
EDGE_TOLERANCE = 0.02
CENTER_TOLERANCE = 0.03
#: 内容块占画布高度的下限。低于它通常不是「留白」，是页没排完。
MIN_FILL = 0.50
#: 卡片内部上下内容之间的空洞：>=0.55 判错，>=0.40 提示。
CARD_GAP_ERROR = 0.55
CARD_GAP_WARN = 0.40
#: 两块文字的重叠面积达到较小块的这个比例，就是互相压字，不是「贴得近」。
BLOCK_COLLISION_RATIO = 0.15
#: 重叠高度低于画布的这个比例时，只算基线相邻，不判压字。
BLOCK_COLLISION_MIN_HEIGHT = 0.008
#: 文字块压到页脚/页眉的比例。页脚通常只有一行，3% 已经压到字。
CHROME_OVERLAP_RATIO = 0.03
#: 展示级数字：字号达到本页正文的这一倍数，就必须说明它测的是什么。
DISPLAY_NUMBER_SCALE = 1.35
#: 同一页最多报几处压字；一处堆叠会牵连相邻块，不刷二十条。
COLLISION_LIMIT = 3
#: 允许出现在 ``blocks`` 里的角色；未登记的角色按正文处理。
BLOCK_ROLES = ("text", "title", "label", "metric", "footer", "chrome",
               "media", "decoration")
TEXT_BLOCK_ROLES = ("text", "title", "label", "metric")
#: 区域统计至少要有这么多字，否则不拿它的字号判。
REGION_MIN_CHARS = 60
#: 上下留白差超过这个值，内容就是明显偏上。
TOP_HEAVY_GAP = 0.18
#: 创意档至少要量到这几项，否则只能判 UNCHECKED，不能判 PASS。
CREATIVE_CORE = ("type_floor", "geometry", "text_budget", "collisions")
#: 趋势/比较判断的词。带这些词的主张必须有依据页；否则只是编辑判断。
TREND_MARKERS = ("集中", "增长", "下降", "提升", "超过", "多数", "转向",
                 "取代", "更多", "更少", "最快", "最高", "最大", "加速")
#: 需要「主张—依据」绑定的页面角色；收尾页可复述结论，不在此列。
CITED_ROLES = ("argument", "evidence", "chart")
#: 叙事节拍。投资人 BP 必须回答的十个问题；产品叙事沿用七节点主链。
NARRATIVE_BEATS = {
    "investor": ("problem", "customer", "solution", "proof", "market",
                 "competition", "model", "traction", "team", "ask"),
    "report": ("question", "method", "findings", "implication", "boundary"),
    "product": ("scene", "user", "pain", "need", "feature", "product", "business"),
}
NARRATIVE_LABELS = {
    "problem": "问题", "customer": "目标客户", "solution": "方案", "proof": "证据",
    "market": "市场", "competition": "竞争", "model": "商业模式", "traction": "进展",
    "team": "团队", "ask": "融资与用途", "question": "研究问题", "method": "方法",
    "findings": "发现", "implication": "含义", "boundary": "边界",
    "scene": "场景", "user": "用户", "pain": "痛点", "need": "需求",
    "feature": "特性", "product": "产品", "business": "商业",
}
ROLES = ("cover", "agenda", "section", "argument", "evidence", "chart", "decision", "appendix")
THEMES = ("light", "dark")
#: 需要「一页一个判断」的页面角色；封面、目录、分隔页不要求。
CLAIM_ROLES = ("argument", "evidence", "chart", "decision")
#: 允许稀疏的页面角色。
SPARSE_OK = ("cover", "section", "agenda")
BOUNDARY = ("机械检查只覆盖可判定的版式、对账与证据边界位置；"
            "视觉审美、事实真实性和业务判断仍需人工复核")

_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
              "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_RANGE = re.compile(r"\d+\s*[-–—~至]\s*\d+")
_COUNT = re.compile(r"([一二两三四五六七八九十]{1,3}|\d{1,3})\s*"
                    r"(个|项|类|条|层|张|款|种|步|阶段|问|域)")
_STRONG_UNITS = ("个", "项", "类", "条", "层", "款", "种", "阶段", "步", "域")


def _text(value: Any, limit: int = 200) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _as_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _cn_int(token: str) -> Optional[int]:
    if token.isdigit():
        return int(token)
    if "十" in token:
        left, _, right = token.partition("十")
        tens = _CN_DIGITS.get(left, 1) if left else 1
        ones = _CN_DIGITS.get(right, 0) if right else 0
        return tens * 10 + ones
    if len(token) == 1:
        return _CN_DIGITS.get(token)
    return None


def claim_count(text: str) -> Optional[Tuple[int, str]]:
    """Find the count a title or claim promises, e.g. 「7 个产品资产」→ (7, 「7 个」).

    Ranges (「3–5 个」) are skipped because they do not promise an exact
    number. Single units are skipped because 「一个问题」 is prose, not a count.
    """
    body = _text(text, 200)
    if not body or _RANGE.search(body):
        return None
    for match in _COUNT.finditer(body):
        raw, unit = match.group(1), match.group(2)
        number = _cn_int(raw)
        if number is None or number < 2 or number > 99:
            continue
        if unit not in _STRONG_UNITS:
            continue
        return number, match.group(0)
    return None


def type_floor(canvas_width: Any = None, key: str = "body") -> float:
    width = _as_int(canvas_width) or CANVAS["width"]
    return round(TYPE_FLOOR.get(key, 18.0) * width / TYPE_REFERENCE_WIDTH, 2)


def _page_geometry(page: Dict[str, Any]) -> Optional[Dict[str, float]]:
    raw = page.get("geometry")
    if not isinstance(raw, dict):
        return None
    values = {}
    for key in ("x", "y", "w", "h"):
        try:
            values[key] = float(raw.get(key))
        except (TypeError, ValueError):
            return None
    if values["w"] <= 0 or values["h"] <= 0:
        return None
    return values


def validate_document(doc: Any) -> List[str]:
    """Structural check of a review document before anything is reviewed."""
    if not isinstance(doc, dict):
        return ["document must be an object"]
    errors: List[str] = list(deck_hygiene.check_schema_aliases(doc))
    if doc.get("schema") != SCHEMA:
        errors.append("schema must be %s" % SCHEMA)
    if doc.get("mode") not in (None, "brief", "creative"):
        errors.append("mode must be 'brief' or 'creative'")
    canvas = doc.get("canvas") or {}
    if not isinstance(canvas, dict):
        errors.append("canvas must be an object")
    else:
        for key in ("width", "height"):
            if _as_int(canvas.get(key)) is None or _as_int(canvas.get(key)) <= 0:
                errors.append("canvas.%s must be a positive integer" % key)
    scale = doc.get("type_scale") or {}
    if scale and not isinstance(scale, dict):
        errors.append("type_scale must be an object")
    pages = doc.get("pages")
    if not isinstance(pages, list) or not pages:
        errors.append("pages must be a non-empty list")
        return errors
    seen = set()
    for index, page in enumerate(pages):
        if not isinstance(page, dict):
            errors.append("pages[%d] must be an object" % index)
            continue
        number = _as_int(page.get("index"))
        if number is None or number < 1:
            errors.append("pages[%d].index must be a positive integer" % index)
        elif number in seen:
            errors.append("pages[%d].index %r is duplicated" % (index, number))
        else:
            seen.add(number)
        if page.get("role") not in ROLES:
            errors.append("pages[%d].role must be one of %r" % (index, ROLES))
        if page.get("theme") is not None and page.get("theme") not in THEMES:
            errors.append("pages[%d].theme must be one of %r" % (index, THEMES))
        for key in ("items", "text_chars", "claim_items"):
            value = page.get(key)
            if value is not None and (_as_int(value) is None or _as_int(value) < 0):
                errors.append("pages[%d].%s must be a non-negative integer" % (index, key))
        for key in ("body_font_px", "min_font_px", "title_font_px"):
            value = page.get(key)
            if value is not None and (_as_int(value) is None or _as_int(value) <= 0):
                errors.append("pages[%d].%s must be a positive integer" % (index, key))
        if page.get("overflow") not in (None, True, False):
            errors.append("pages[%d].overflow must be a boolean" % index)
        regions = page.get("regions")
        if regions is not None:
            if not isinstance(regions, dict):
                errors.append("pages[%d].regions must be an object" % index)
            else:
                for name, row in regions.items():
                    if not isinstance(row, dict):
                        errors.append("pages[%d].regions.%s must be an object" % (index, name))
        for key in ("card_gap",):
            value = page.get(key)
            if value is not None:
                try:
                    if not 0 <= float(value) <= 1:
                        errors.append("pages[%d].%s must be between 0 and 1" % (index, key))
                except (TypeError, ValueError):
                    errors.append("pages[%d].%s must be a number" % (index, key))
        for key in ("empty_blocks", "broken_media"):
            value = page.get(key)
            if value is not None and (_as_int(value) is None or _as_int(value) < 0):
                errors.append("pages[%d].%s must be a non-negative integer" % (index, key))
        footer_top = page.get("footer_top")
        if footer_top is not None:
            try:
                if not 0 <= float(footer_top) <= 1:
                    errors.append("pages[%d].footer_top must be between 0 and 1" % index)
            except (TypeError, ValueError):
                errors.append("pages[%d].footer_top must be a number" % index)
        if page.get("label") not in (None, "") and not _text(page.get("label"), 12):
            errors.append("pages[%d].label must be a non-empty string" % index)
        blocks = page.get("blocks")
        if blocks is not None:
            if not isinstance(blocks, list):
                errors.append("pages[%d].blocks must be a list" % index)
            else:
                for pos, block in enumerate(blocks):
                    if not isinstance(block, dict):
                        errors.append("pages[%d].blocks[%d] must be an object" % (index, pos))
                        continue
                    rect = block.get("rect")
                    if not isinstance(rect, dict):
                        errors.append("pages[%d].blocks[%d].rect must be an object" % (index, pos))
                    else:
                        for key in ("x", "y", "w", "h"):
                            try:
                                float(rect.get(key))
                            except (TypeError, ValueError):
                                errors.append(
                                    "pages[%d].blocks[%d].rect.%s must be a number"
                                    % (index, pos, key))
                    if block.get("role") is not None and str(block.get("role")) not in BLOCK_ROLES:
                        errors.append("pages[%d].blocks[%d].role must be one of %r"
                                      % (index, pos, BLOCK_ROLES))
                    if block.get("parent") is not None and _as_int(block.get("parent")) is None:
                        errors.append("pages[%d].blocks[%d].parent must be an integer" % (index, pos))
        metrics = page.get("metrics")
        if metrics is not None:
            if not isinstance(metrics, list):
                errors.append("pages[%d].metrics must be a list" % index)
            else:
                for pos, metric in enumerate(metrics):
                    if not isinstance(metric, dict) or metric.get("value") in (None, ""):
                        errors.append("pages[%d].metrics[%d] needs a value" % (index, pos))
        if _page_geometry(page) is None and isinstance(page.get("geometry"), dict):
            errors.append("pages[%d].geometry needs numeric x/y/w/h" % index)
    anchors = doc.get("anchors") or []
    if anchors and not isinstance(anchors, list):
        errors.append("anchors must be a list")
    for index, anchor in enumerate(anchors if isinstance(anchors, list) else []):
        if not isinstance(anchor, dict) or not _text(anchor.get("id"), 40):
            errors.append("anchors[%d] needs an id" % index)
    narrative = doc.get("narrative")
    if narrative is not None:
        if not isinstance(narrative, dict):
            errors.append("narrative must be an object")
        else:
            if narrative.get("kind") not in NARRATIVE_BEATS:
                errors.append("narrative.kind must be one of %r" % (tuple(NARRATIVE_BEATS),))
            if not isinstance(narrative.get("beats"), list):
                errors.append("narrative.beats must be a list")
            else:
                for index, beat in enumerate(narrative["beats"]):
                    if not isinstance(beat, dict) or not _text(beat.get("id"), 40):
                        errors.append("narrative.beats[%d] needs an id" % index)
    spine = doc.get("spine") or []
    if spine and not isinstance(spine, list):
        errors.append("spine must be a list")
    for index, entry in enumerate(spine if isinstance(spine, list) else []):
        if not isinstance(entry, dict) or not _text(entry.get("section"), 60):
            errors.append("spine[%d] needs a section" % index)
    return errors


def _finding_id(code: str, page: Optional[int], detail: str) -> str:
    """Stable id for one finding: same defect keeps its id across revisions.

    Numeric measurements (ratios, font sizes) are stripped before hashing so a
    reflow that changes 40% to 38% does not look like a different defect.
    """
    seed = "%s|%s|%s" % (code, page if page is not None else "",
                         re.sub(r"\d+(?:\.\d+)?", "", detail))
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8]
    return "%s@%s#%s" % (code, "p%s" % page if page is not None else "deck", digest)


def _finding(code: str, severity: str, detail: str, page: Optional[int] = None,
             **extra: Any) -> Dict[str, Any]:
    item = {"id": _finding_id(code, page, detail),
            "code": code, "severity": severity, "detail": detail}
    if page is not None:
        item["page"] = page
    item.update(extra)
    return item


def _block_rows(page: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Measured text/navigation boxes, normalised to the canvas.

    ``rect`` values are 0–1 of the page; ``parent`` is the index of the nearest
    measured ancestor, so nested boxes are not mistaken for overlapping ones.
    """
    rows: List[Dict[str, Any]] = []
    for pos, raw in enumerate(page.get("blocks") or []):
        if not isinstance(raw, dict):
            continue
        rect = raw.get("rect") or {}
        try:
            x, y = float(rect["x"]), float(rect["y"])
            w, h = float(rect["w"]), float(rect["h"])
        except (KeyError, TypeError, ValueError):
            continue
        if w <= 0 or h <= 0:
            continue
        role = str(raw.get("role") or "text")
        rows.append({
            "pos": pos,
            "role": role if role in BLOCK_ROLES else "text",
            "x": x, "y": y, "w": w, "h": h,
            "text": _text(raw.get("text"), 60),
            "font": float(raw["font"]) if isinstance(raw.get("font"), (int, float)) else None,
            "inline": bool(raw.get("inline")),
            "parent": _as_int(raw.get("parent")),
        })
    return rows


def _area(row: Dict[str, Any]) -> float:
    return row["w"] * row["h"]


def _overlap(left: Dict[str, Any], right: Dict[str, Any]) -> Tuple[float, float, float]:
    width = min(left["x"] + left["w"], right["x"] + right["w"]) - max(left["x"], right["x"])
    height = min(left["y"] + left["h"], right["y"] + right["h"]) - max(left["y"], right["y"])
    if width <= 0 or height <= 0:
        return 0.0, 0.0, 0.0
    return width, height, width * height


def _ancestors(rows: List[Dict[str, Any]], pos: int) -> set:
    chain, current, guard = set(), rows[pos]["parent"], 0
    while current is not None and 0 <= current < len(rows) and guard < 64:
        if current in chain:
            break
        chain.add(current)
        current = rows[current]["parent"]
        guard += 1
    return chain


def _inside_ancestor(candidate: int, ancestor: int, rows: List[Dict[str, Any]]) -> bool:
    return ancestor in _ancestors(rows, candidate)


def _review_layout_blocks(page: Dict[str, Any], index: int) -> List[Dict[str, Any]]:
    """Judge measured boxes against each other, not against a page average.

    The union of all content can look healthy while two paragraphs are printed
    on top of each other in one corner; only a pairwise check sees that.
    """
    rows = _block_rows(page)
    if not rows:
        return []
    findings: List[Dict[str, Any]] = []
    for row in rows:
        if (row["x"] < -EDGE_TOLERANCE or row["y"] < -EDGE_TOLERANCE
                or row["x"] + row["w"] > 1 + EDGE_TOLERANCE
                or row["y"] + row["h"] > 1 + EDGE_TOLERANCE):
            findings.append(_finding(
                "block_outside_canvas", "error",
                "「%s」这一块越出画布（左 %.2f 上 %.2f 右 %.2f 下 %.2f）"
                % (row["text"] or "未标注文字", row["x"], row["y"],
                   row["x"] + row["w"], row["y"] + row["h"]), index))
    collisions = 0
    chrome_hits = 0
    for left_pos, left in enumerate(rows):
        for right_pos in range(left_pos + 1, len(rows)):
            right = rows[right_pos]
            if left["role"] == "decoration" or right["role"] == "decoration":
                continue
            both_text = left["role"] in TEXT_BLOCK_ROLES and right["role"] in TEXT_BLOCK_ROLES
            chrome_pair = ((left["role"] in ("footer", "chrome")) !=
                           (right["role"] in ("footer", "chrome"))) and (
                left["role"] in TEXT_BLOCK_ROLES or right["role"] in TEXT_BLOCK_ROLES)
            if not both_text and not chrome_pair:
                continue
            if left["inline"] or right["inline"]:
                continue
            if (_inside_ancestor(right_pos, left_pos, rows)
                    or _inside_ancestor(left_pos, right_pos, rows)):
                continue
            _, height, area = _overlap(left, right)
            if not area:
                continue
            smaller = min(_area(left), _area(right))
            ratio = area / smaller if smaller else 0.0
            if both_text:
                if ratio < BLOCK_COLLISION_RATIO or height < BLOCK_COLLISION_MIN_HEIGHT:
                    continue
                if collisions >= COLLISION_LIMIT:
                    continue
                collisions += 1
                findings.append(_finding(
                    "text_collision", "error",
                    "「%s」和「%s」互相压住了 %.0f%%；两块文字不能共用同一位置"
                    % (left["text"] or "未标注文字", right["text"] or "未标注文字", ratio * 100),
                    index, ratio=round(ratio, 3),
                    blocks=[left["pos"], right["pos"]]))
            else:
                if ratio < CHROME_OVERLAP_RATIO:
                    continue
                if chrome_hits >= COLLISION_LIMIT:
                    continue
                chrome_hits += 1
                text_row = left if left["role"] in TEXT_BLOCK_ROLES else right
                chrome_row = right if text_row is left else left
                findings.append(_finding(
                    "chrome_overlap", "error",
                    "「%s」压到%s %.0f%%；页脚/页眉是页面固定元素，正文要让开"
                    % (text_row["text"] or "未标注文字",
                       "页脚" if chrome_row["role"] == "footer" else "页眉", ratio * 100),
                    index, ratio=round(ratio, 3), blocks=[text_row["pos"], chrome_row["pos"]]))
    return findings


def _number_key(value: Any) -> str:
    text = str(value if value is not None else "").strip()
    match = re.search(r"\d+(?:[.,]\d+)?", text)
    if not match:
        return ""
    return match.group(0).replace(",", "")


def _numeric_core(text: str) -> str:
    return re.sub(r"[\d\s,，.．%％+\-~–—/|]", "", str(text or ""))


def _is_display_number(row: Dict[str, Any], body_font: float,
                       page_label: str = "") -> bool:
    """A short, prominent, mostly-numeric block: the "5,000万次" failure."""
    text = re.sub(r"\s", "", row["text"])
    if not text or len(text) > 16 or not re.search(r"\d", text):
        return False
    if page_label and text == re.sub(r"\s", "", page_label):
        return False
    core = _numeric_core(text)
    if len(core) > 3:
        return False
    if not core and re.fullmatch(r"(?:19|20)\d{2}", text):
        # 大号年份是时间标识，不是待解释的指标。
        return False
    font = row["font"]
    return font is not None and font >= body_font * DISPLAY_NUMBER_SCALE


def _review_page_metrics(page: Dict[str, Any], index: int, floor_body: float) -> List[Dict[str, Any]]:
    """Every prominent number must say what it measures, for whom and per what.

    A declared metric is the page's own statement: ``value`` + ``unit`` is the
    number, ``label`` what it counts, ``scope`` the population/period, and
    ``source`` where it came from. Missing any of them is the failure a reader
    reports as "我看不懂这个 98%".
    """
    metrics = [row for row in page.get("metrics") or [] if isinstance(row, dict)]
    findings: List[Dict[str, Any]] = []
    placeholders = ("来源未标", "待补", "未知", "n/a", "N/A", "-")
    for metric in metrics:
        missing = []
        if len(_text(metric.get("label"), 40)) < 2:
            missing.append("label")
        if not _number_key(metric.get("value")):
            missing.append("value")
        scope = _text(metric.get("scope"), 80)
        if not scope or scope in placeholders:
            missing.append("scope")
        source = _text(metric.get("source"), 120)
        if not source or source in placeholders:
            missing.append("source")
        if missing:
            needs = {"label": "label（这个数字数的是什么）",
                     "value": "value",
                     "scope": "scope（总体/分母与时间范围）",
                     "source": "source"}
            findings.append(_finding(
                "metric_incomplete", "error",
                "数字「%s」还没写清：%s；读者无法判断它说明什么"
                % (_text(metric.get("value"), 20) or "?",
                   "、".join(needs[name] for name in missing)), index,
                metric=_text(metric.get("value"), 20), missing=missing))
    declared = {_number_key(metric.get("value")) for metric in metrics}
    declared.discard("")
    body_font = float(_as_int(page.get("body_font_px")) or floor_body)
    page_label = _text(page.get("label"), 12)
    if page.get("role") not in SPARSE_OK:
        for row in _block_rows(page):
            if row["role"] not in TEXT_BLOCK_ROLES:
                continue
            if not _is_display_number(row, body_font, page_label):
                continue
            key = _number_key(row["text"])
            if key and key in declared:
                continue
            findings.append(_finding(
                "number_unexplained", "error",
                "本页醒目数字「%s」没有说明它测的是什么；补一条 metric（名称、口径、来源），"
                "或把它降成正文里的普通数字" % _text(row["text"], 30), index,
                number=_text(row["text"], 30)))
    if metrics:
        visible = _text(page.get("text"), 4000) + "\n" + "\n".join(
            row["text"] for row in _block_rows(page))
        present = {match.group(0).replace(",", "")
                   for match in re.finditer(r"\d+(?:[.,]\d+)?", visible)}
        for metric in metrics:
            key = _number_key(metric.get("value"))
            if key and key not in present:
                findings.append(_finding(
                    "metric_value_absent", "warning",
                    "声明了数字 %s，但本页没有出现；要么补上这个数字，要么删掉这条 metric"
                    % _text(metric.get("value"), 20), index,
                    metric=_text(metric.get("value"), 20)))
    return findings


def _review_page(page: Dict[str, Any], floor_body: float, floor_title: float,
                 canvas_width: int) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    index = _as_int(page.get("index")) or 0
    role = str(page.get("role") or "")
    title = _text(page.get("title"), 120)
    claim = _text(page.get("claim"), 200)
    items = _as_int(page.get("items"))
    declared = _as_int(page.get("claim_items"))

    promised = declared
    matched = ""
    if promised is None:
        for source in (title, claim):
            found = claim_count(source)
            if found:
                promised, matched = found
                break
    if promised is not None and items is not None and promised != items:
        findings.append(_finding(
            "claim_count_mismatch", "error",
            "文案写了 %d 个内容单元，本页只排了 %d 个；标题与页面必须对得上"
            % (promised, items), index,
            claimed=promised, rendered=items, matched=matched))
    elif promised is not None and items is None:
        findings.append(_finding(
            "claim_count_unverified", "warning",
            "文案写了 %d 个内容单元，但本页没有实际条目数；无法对账，不能算通过"
            % promised, index, claimed=promised))

    text_chars = _as_int(page.get("text_chars")) or 0
    if text_chars:
        if text_chars > TEXT_BUDGET["max"] and role != "appendix":
            findings.append(_finding(
                "text_over_budget", "error",
                "本页可见文字 %d 字，超过建议上限 %d；拆页或删到结论层"
                % (text_chars, TEXT_BUDGET["max"]), index, chars=text_chars))
        elif text_chars < TEXT_BUDGET["min"] and role not in SPARSE_OK:
            findings.append(_finding(
                "text_under_budget", "warning",
                "本页可见文字只有 %d 字，低于建议下限 %d；补证据或合并到相邻页"
                % (text_chars, TEXT_BUDGET["min"]), index, chars=text_chars))

    body_font = _as_int(page.get("body_font_px"))
    if body_font is not None and role not in SPARSE_OK and body_font < floor_body:
        findings.append(_finding(
            "type_below_floor", "error",
            "本页正文字号约 %dpx，低于画布宽度 %d 下正文下限 %.1fpx"
            % (body_font, canvas_width, floor_body), index, font_px=body_font))
    if page.get("overflow") is True:
        findings.append(_finding(
            "page_overflow", "error",
            "页面内容高于画布，打印或演示时会被裁切", index))
    min_font = _as_int(page.get("min_font_px"))
    if min_font is not None and min_font < floor_body:
        findings.append(_finding(
            "type_below_floor", "error",
            "本页最小字号 %dpx，低于画布宽度 %d 下正文下限 %.1fpx"
            % (min_font, canvas_width, floor_body), index, font_px=min_font))
    title_font = _as_int(page.get("title_font_px"))
    if title_font is not None and title_font < floor_title:
        findings.append(_finding(
            "type_below_floor", "error",
            "本页标题字号 %dpx，低于画布宽度 %d 下标题下限 %.1fpx"
            % (title_font, canvas_width, floor_title), index, font_px=title_font))

    if not _text(page.get("notes"), 400):
        findings.append(_finding("missing_notes", "warning",
                                 "缺少讲者备注，现场容易照读页面", index))
    if role in CLAIM_ROLES and not claim:
        findings.append(_finding("claim_missing", "warning",
                                 "这一页没有写出要让读者带走的判断", index))

    visual = page.get("visual")
    if isinstance(visual, dict) and visual:
        missing = [key for key in ("subject", "carries", "source")
                   if not _text(visual.get(key), 160)]
        if missing:
            findings.append(_finding(
                "visual_without_basis", "warning",
                "配图没有写清主体、承担的论点或来源（缺 %s），无法判断与业务是否相关"
                % "/".join(missing), index))

    page_font = _as_int(page.get("body_font_px"))
    page_underfilled = False
    shape = _page_geometry(page)
    if shape and role not in SPARSE_OK and shape["h"] < MIN_FILL:
        page_underfilled = True
    regions = page.get("regions") if isinstance(page.get("regions"), dict) else {}
    for name in ("left", "right"):
        row = regions.get(name)
        if not isinstance(row, dict):
            continue
        chars = _as_int(row.get("chars")) or 0
        if chars < REGION_MIN_CHARS:
            continue
        font = _as_int(row.get("body_font_px"))
        # 整页正文已经低于下限时，不再重复报同一栏；区域检查只抓「整页平均合格、
        # 某一栏明显更小」的盲区。
        if (font is not None and font < floor_body
                and (page_font is None or font <= page_font - 3)):
            findings.append(_finding(
                "region_type_below_floor", "error",
                "%s 栏正文字号约 %dpx，明显小于本页其余正文；不要把整页平均值当合格"
                % ("左" if name == "left" else "右", font), index,
                region=name, font_px=font))
        height = row.get("height")
        try:
            height_value = float(height)
        except (TypeError, ValueError):
            height_value = None
        # 整页已经判过版心不足时，不再按栏重复；区域检查只抓「整页铺满、
        # 但某一栏空着」的情况。
        if height_value is not None and height_value < MIN_FILL and not page_underfilled:
            findings.append(_finding(
                "region_underfilled", "error",
                "%s 栏内容只占画布高度 %.0f%%，低于 %.0f%%；这一栏没排完或内容缺失"
                % ("左" if name == "left" else "右", height_value * 100, MIN_FILL * 100),
                index, region=name, fill=round(height_value, 3)))

    footer_top = page.get("footer_top")
    if footer_top is not None:
        try:
            footer_value = float(footer_top)
        except (TypeError, ValueError):
            footer_value = None
        content_bottom = None
        shape = _page_geometry(page)
        if shape:
            content_bottom = shape["y"] + shape["h"]
        elif page.get("bottom") is not None:
            try:
                content_bottom = float(page["bottom"])
            except (TypeError, ValueError):
                content_bottom = None
        if footer_value is not None and content_bottom is not None:
            if content_bottom > footer_value + 0.01:
                findings.append(_finding(
                    "footer_overlap", "error",
                    "正文底部 %.2f 压到页脚 %.2f，导出的 PDF 会叠字"
                    % (content_bottom, footer_value), index,
                    bottom=round(content_bottom, 3), footer_top=round(footer_value, 3)))

    card_gap = page.get("card_gap")
    try:
        gap_value = float(card_gap) if card_gap is not None else None
    except (TypeError, ValueError):
        gap_value = None
    if gap_value is not None:
        if gap_value >= CARD_GAP_ERROR:
            findings.append(_finding(
                "card_internal_gap", "error",
                "卡片中部空白占卡片高度 %.0f%%，上下各贴一块内容；补图标或内容，或缩小卡片高度"
                % (gap_value * 100), index, gap=round(gap_value, 3)))
        elif gap_value >= CARD_GAP_WARN:
            findings.append(_finding(
                "card_internal_gap", "warning",
                "卡片中部空白占卡片高度 %.0f%%，读者会以为是空框" % (gap_value * 100),
                index, gap=round(gap_value, 3)))

    empty_blocks = _as_int(page.get("empty_blocks")) or 0
    if empty_blocks:
        findings.append(_finding(
            "empty_block", "error",
            "有 %d 个卡片/容器没有任何文字、图像或图标" % empty_blocks, index,
            count=empty_blocks))
    broken_media = _as_int(page.get("broken_media")) or 0
    if broken_media:
        findings.append(_finding(
            "broken_media", "error",
            "有 %d 张图片加载失败（naturalWidth=0），页面会留空框" % broken_media, index,
            count=broken_media))

    geometry = _page_geometry(page)
    if geometry:
        left, top = geometry["x"], geometry["y"]
        right, bottom = left + geometry["w"], top + geometry["h"]
        if (left < -EDGE_TOLERANCE or top < -EDGE_TOLERANCE
                or right > 1 + EDGE_TOLERANCE or bottom > 1 + EDGE_TOLERANCE):
            findings.append(_finding(
                "page_outside_safe_area", "error",
                "内容块越出画布（左 %.2f 上 %.2f 右 %.2f 下 %.2f）"
                % (left, top, right, bottom), index))
        cx, cy = left + geometry["w"] / 2, top + geometry["h"] / 2
        if (left < -EDGE_TOLERANCE or top < -EDGE_TOLERANCE
                or right > 1 + EDGE_TOLERANCE or bottom > 1 + EDGE_TOLERANCE):
            if abs(cx - 0.5) > CENTER_TOLERANCE or abs(cy - 0.5) > CENTER_TOLERANCE:
                findings.append(_finding(
                    "page_off_center", "error",
                    "内容块中心在 (%.2f, %.2f)，且越出安全边距；"
                    "检查容器是否只写了缩放、漏了居中位移"
                    % (cx, cy), index, center=[round(cx, 3), round(cy, 3)]))
        if role not in SPARSE_OK:
            if geometry["h"] < MIN_FILL:
                findings.append(_finding(
                    "page_underfilled", "error",
                    "内容只占画布高度 %.0f%%，低于 %.0f%%；补证据或把相邻页并进来"
                    % (geometry["h"] * 100, MIN_FILL * 100), index,
                    fill=round(geometry["h"], 3)))
            elif (1 - bottom) - top > TOP_HEAVY_GAP:
                findings.append(_finding(
                    "page_top_heavy", "warning",
                    "上方留白 %.0f%%、下方留白 %.0f%%，内容明显偏上"
                    % (top * 100, (1 - bottom) * 100), index,
                    top_gap=round(top, 3), bottom_gap=round(1 - bottom, 3)))
    findings.extend(_review_layout_blocks(page, index))
    findings.extend(_review_page_metrics(page, index, floor_body))
    label = _text(page.get("label"), 12)
    if label:
        for item in findings:
            if item.get("page") == index:
                item.setdefault("page_label", label)
    return findings


def _review_claim_support(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A page that judges must say what the judgement rests on.

    「数据无法说明论证」是读者最常报的问题：页面上有数字、有趋势判断，但
    没有一条 covers 指向证据。带数字的主张判 error，趋势判断判 warning。
    """
    findings: List[Dict[str, Any]] = []
    for page in pages:
        if page.get("role") not in CITED_ROLES:
            continue
        claim = _text(page.get("claim"), 200)
        if not claim:
            continue
        cited = bool(page.get("covers")) or bool(page.get("metrics"))
        if cited:
            continue
        index = _as_int(page.get("index"))
        if re.search(r"\d", claim):
            findings.append(_finding(
                "claim_uncited", "error",
                "这一页用数字下判断，但没有指向任何依据；给 covers 或 metric，"
                "否则读者无法复核「%s」" % claim, index))
        elif any(marker in claim for marker in TREND_MARKERS):
            findings.append(_finding(
                "claim_uncited", "warning",
                "这一页是趋势判断，但没标依据；在 covers 里指向支撑它的证据，"
                "或把判断降成假设", index))
    return findings


def _review_theme(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    themes = [str(page.get("theme")) for page in pages if page.get("theme") in THEMES]
    if len(themes) < 4:
        return []
    flips = sum(1 for left, right in zip(themes, themes[1:]) if left != right)
    transitions = len(themes) - 1
    findings: List[Dict[str, Any]] = []
    if flips / transitions > THEME_FLIP_RATIO:
        findings.append(_finding(
            "theme_alternation", "error",
            "%d 次换页里主题翻转 %d 次；深浅逐页交替会让眼睛持续重新适应，"
            "应按章节分主题，不要按页交替" % (transitions, flips),
            flips=flips, transitions=transitions))
    run = 1
    for left, right in zip(themes, themes[1:]):
        run = run + 1 if left != right else 1
        if run == THEME_FLIP_RUN + 1:
            findings.append(_finding(
                "theme_alternation", "error",
                "连续 %d 页严格深浅交替，属于闪烁式切换" % run))
            break
    return findings


def _review_spine(pages: List[Dict[str, Any]], spine: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    indexes = {_as_int(page.get("index")) for page in pages}
    if not spine:
        if pages:
            findings.append(_finding(
                "spine_missing", "warning",
                "没有声明主线；页序无法证明是论证顺序，而不是素材顺序"))
        return findings
    declared = set()
    last = 0
    for entry in spine:
        section = _text(entry.get("section"), 60)
        if not _text(entry.get("takeaway"), 200):
            findings.append(_finding(
                "spine_missing_takeaway", "error",
                "主线小节「%s」没有写出要落地的判断" % section, section=section))
        numbers = [number for number in (_as_int(value) for value in entry.get("pages") or [])
                   if number in indexes]
        if not numbers:
            findings.append(_finding(
                "spine_gap", "error",
                "主线小节「%s」没有对应页面" % section, section=section))
            continue
        if numbers != sorted(numbers) or any(number <= last for number in numbers):
            findings.append(_finding(
                "spine_gap", "error",
                "主线小节「%s」的页序不是递增且连续的" % section, section=section))
        if numbers and numbers[0] != last + 1 and last:
            findings.append(_finding(
                "spine_gap", "error",
                "第 %d 页到第 %d 页之间没有归入任何主线小节"
                % (last + 1, numbers[0] - 1), section=section))
        last = max(numbers)
        declared.update(numbers)
    orphans = sorted(number for number in indexes if number and number not in declared)
    if orphans:
        findings.append(_finding(
            "page_outside_spine", "warning",
            "这些页面不在任何主线小节里：%s" % ", ".join(str(number) for number in orphans),
            pages=orphans))
    return findings


def _review_anchors(pages: List[Dict[str, Any]], anchors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    covered = set()
    for page in pages:
        for item in page.get("covers") or []:
            covered.add(str(item))
    for anchor in anchors:
        anchor_id = _text(anchor.get("id"), 40)
        if not anchor_id:
            continue
        if anchor_id in covered:
            continue
        severity = "error" if anchor.get("must_cover", True) else "warning"
        findings.append(_finding(
            "anchor_uncovered", severity,
            "源材料要点「%s」没有被任何页面承接，信息在这一版里丢了"
            % _text(anchor.get("text") or anchor_id, 120), anchor=anchor_id))
    return findings


def _review_repetition(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    previous, run = "", 1
    for page in pages:
        component = _text(page.get("component"), 80)
        if component and component == previous:
            run += 1
        else:
            previous, run = component, 1
        if run == SAME_COMPONENT_RUN:
            findings.append(_finding(
                "component_repetition", "warning",
                "连续 %d 页使用同一版式组件 %s，读者会失去节奏" % (run, component),
                _as_int(page.get("index"))))
    return findings


def checked_dimensions(doc: Dict[str, Any], pages: List[Dict[str, Any]]) -> Dict[str, bool]:
    """Report which dimensions actually had an input; a missing one is not a pass."""
    return {
        "text_budget": any(_as_int(page.get("text_chars")) for page in pages),
        "type_floor": bool(doc.get("type_scale")) or any(
            page.get(key) is not None
            for page in pages for key in ("body_font_px", "min_font_px", "title_font_px")),
        "geometry": any(_page_geometry(page) is not None for page in pages),
        "collisions": any(_block_rows(page) for page in pages),
        "metrics": any(page.get("metrics") for page in pages),
        "theme": len([page for page in pages if page.get("theme") in THEMES]) >= 2,
        "anchors": bool(doc.get("anchors")),
        "spine": bool(doc.get("spine")),
        "claim_counts": any(page.get("items") is not None for page in pages),
        "visual": any(isinstance(page.get("visual"), dict) and page.get("visual") for page in pages),
        "notes": any("notes" in page for page in pages),
    }


def _review_narrative(doc: Dict[str, Any], pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    narrative = doc.get("narrative")
    if not isinstance(narrative, dict):
        if doc.get("mode") == "creative":
            return [_finding(
                "narrative_undeclared", "warning",
                "没有声明叙事节拍；无法确认客户、问题、市场与融资是否都回答")]
        return []
    kind = narrative.get("kind")
    entries = [row for row in narrative.get("beats") or [] if isinstance(row, dict)]
    by_id = {str(row.get("id")): row for row in entries}
    indexes = {_as_int(page.get("index")) for page in pages}
    findings: List[Dict[str, Any]] = []
    for beat_id in NARRATIVE_BEATS.get(kind, ()):
        label = NARRATIVE_LABELS.get(beat_id, beat_id)
        entry = by_id.get(beat_id)
        if entry is None:
            findings.append(_finding(
                "narrative_gap", "error",
                "叙事缺少「%s」（%s）；投资人 BP 必须回答这一节" % (label, beat_id), beat=beat_id))
            continue
        numbers = [number for number in (_as_int(value) for value in entry.get("pages") or []) if number]
        if not numbers:
            findings.append(_finding(
                "narrative_gap", "error",
                "叙事节拍「%s」没有对应页面" % label, beat=beat_id))
            continue
        dangling = [number for number in numbers if number not in indexes]
        if dangling:
            findings.append(_finding(
                "narrative_gap", "error",
                "叙事节拍「%s」指向不存在的页 %s" % (label, ", ".join(str(number) for number in dangling)),
                beat=beat_id, pages=dangling))
    return findings


def _review_visual(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if len(pages) <= 8:
        return []
    visual = [page for page in pages
              if page.get("role") == "chart" or page.get("visual") or page.get("chart")]
    if visual:
        return []
    return [_finding(
        "visual_evidence_missing", "warning",
        "%d 页里没有图表或配图页；业务汇报至少要有一页数据图或示意图" % len(pages))]


def discharge(findings: List[Dict[str, Any]],
              waivers: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Turn a finding list into a disposition: every error is fixed or waived.

    "大多数是阈值误报" is not a disposition. A waiver names the finding id and a
    reason, so a later reader can see what was consciously shipped.
    """
    wanted: Dict[str, str] = {}
    for row in waivers or []:
        if not isinstance(row, dict):
            continue
        finding_id = _text(row.get("id"), 80)
        reason = _text(row.get("reason"), 240)
        if finding_id and reason:
            wanted[finding_id] = reason
    waived: List[Dict[str, Any]] = []
    outstanding: List[Dict[str, Any]] = []
    for item in findings or []:
        if not isinstance(item, dict) or item.get("severity") != "error":
            continue
        row = {"id": item.get("id"), "code": item.get("code"),
               "page": item.get("page"), "page_label": item.get("page_label"),
               "detail": item.get("detail")}
        if row["id"] in wanted:
            row["reason"] = wanted[row["id"]]
            waived.append(row)
        else:
            outstanding.append(row)
    return {"ok": not outstanding, "waived": waived, "outstanding": outstanding,
            "counts": {"waived": len(waived), "outstanding": len(outstanding)}}


def diff_reviews(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """Compare two review results by finding id, not by count.

    After a reflow, a lower error count can hide a regression: three old
    collisions fixed, three new ones introduced. This reports resolved,
    persisting and **new** findings, and calls out new error-severity ones.
    """
    def index(result: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        rows = {}
        for item in result.get("findings") or []:
            if isinstance(item, dict) and item.get("id"):
                rows[str(item["id"])] = item
        return rows

    before, after = index(old), index(new)
    resolved = [before[key] for key in before if key not in after]
    added = [after[key] for key in after if key not in before]
    persisting = [after[key] for key in after if key in before]

    def row(item: Dict[str, Any]) -> Dict[str, Any]:
        entry = {"id": item.get("id"), "code": item.get("code"),
                 "severity": item.get("severity"), "page": item.get("page"),
                 "page_label": item.get("page_label"),
                 "detail": _text(item.get("detail"), 160)}
        return entry

    regressions = [row(item) for item in added if item.get("severity") == "error"]
    return {
        "verdict": {"before": old.get("verdict"), "after": new.get("verdict")},
        "counts": {"before": len(before), "after": len(after),
                   "resolved": len(resolved), "persisting": len(persisting),
                   "new": len(added), "new_errors": len(regressions)},
        "resolved": [row(item) for item in resolved],
        "persisting": [row(item) for item in persisting],
        "new": [row(item) for item in added],
        "regressions": regressions,
        "summary": ("新增 %d 条 error；改版引入了新问题，不能算修好"
                    % len(regressions)) if regressions else "没有新增 error",
    }


def _bigrams(text: str) -> set:
    body = re.sub(r"\s+", "", str(text or ""))
    return {body[index:index + 2] for index in range(len(body) - 1)}


def _review_duplicate_arguments(pages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Adjacent pages that argue the same thing: one argument, one page.

    「信息有点分散，可以整合」 is usually two pages splitting one claim; the
    reader pays for a page turn and learns nothing new.
    """
    findings: List[Dict[str, Any]] = []
    roles = ("argument", "evidence", "chart")
    for previous, current in zip(pages, pages[1:]):
        if previous.get("role") not in roles or current.get("role") not in roles:
            continue
        left = _text("%s %s" % (previous.get("title") or "", previous.get("claim") or ""), 240)
        right = _text("%s %s" % (current.get("title") or "", current.get("claim") or ""), 240)
        if len(left) < 16 or len(right) < 16:
            continue
        a, b = _bigrams(left), _bigrams(right)
        if not a or not b:
            continue
        overlap = len(a & b) / float(len(a | b))
        if overlap < 0.60:
            continue
        findings.append(_finding(
            "argument_repeated", "warning",
            "相邻两页在说同一件事（措辞重合 %.0f%%）；合并成一页，或让后一页推进到下一个判断"
            % (overlap * 100), _as_int(current.get("index")),
            overlap=round(overlap, 2), previous=_as_int(previous.get("index"))))
    return findings


def diff_documents(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    """Compare two deck documents so a revision cannot silently drop pages or claims."""
    def index(doc):
        return {int(page["index"]): page for page in doc.get("pages") or []
                if isinstance(page, dict) and _as_int(page.get("index"))}
    before, after = index(old), index(new)
    fields = ("title", "claim", "role", "items", "covers", "label")

    def entry(number: int, page: Dict[str, Any]) -> Dict[str, Any]:
        row = {"page": number, "title": _text(page.get("title"), 80)}
        label = _text(page.get("label"), 12)
        if label:
            row["label"] = label
        return row

    def titles(index_rows):
        rows = {}
        for number, page in index_rows.items():
            title = _text(page.get("title"), 80)
            if title:
                rows.setdefault(title, []).append(number)
        return rows

    # 合并两页会让后面所有页码前移；按标题配对，才能把"同一页换了位置"和
    # "内容被删"分开报。标题重复时不猜，仍按新增/删除处理。
    old_titles, new_titles = titles(before), titles(after)
    moved, moved_old, moved_new = [], set(), set()
    for title, olds in old_titles.items():
        news = new_titles.get(title) or []
        if len(olds) != 1 or len(news) != 1 or olds[0] == news[0]:
            continue
        target = after[news[0]]
        moved.append({"from": olds[0], "to": news[0], "title": title,
                      **({"label": _text(target.get("label"), 12)}
                         if _text(target.get("label"), 12) else {})})
        moved_old.add(olds[0])
        moved_new.add(news[0])
    added = [entry(number, after[number]) for number in sorted(after)
             if number not in before and number not in moved_new]
    removed = [entry(number, before[number]) for number in sorted(before)
               if number not in after and number not in moved_old]
    changed = []
    for number in sorted(set(before) & set(after)):
        diff = [field for field in fields if before[number].get(field) != after[number].get(field)]
        if diff:
            changed.append({"page": number, "fields": diff,
                            "before": {field: before[number].get(field) for field in diff},
                            "after": {field: after[number].get(field) for field in diff}})
    return {"added": added, "removed": removed,
            "moved": moved, "changed": changed,
            "counts": {"pages_before": len(before), "pages_after": len(after),
                       "added": len(added), "removed": len(removed),
                       "moved": len(moved), "changed": len(changed)}}


def review(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Return findings for one deck document. ``ok`` means no error-severity finding."""
    structural = validate_document(doc)
    if structural:
        return {"schema": SCHEMA, "ok": False, "verdict": "INDETERMINATE",
                "invalid": structural, "findings": [],
                "counts": {"error": 0, "warning": 0}, "boundary": BOUNDARY}
    canvas = doc.get("canvas") or CANVAS
    width = _as_int(canvas.get("width")) or CANVAS["width"]
    scale = doc.get("type_scale") or {}
    declared_body = float(scale.get("body") or 0)
    declared_title = float(scale.get("title") or 0)
    # 页面按声明的字号下限判；声明本身低于画布下限时，另外记一条。
    floor_body = declared_body or type_floor(width, "body")
    floor_title = declared_title or type_floor(width, "title")
    pages = sorted((page for page in doc.get("pages") or [] if isinstance(page, dict)),
                   key=lambda page: _as_int(page.get("index")) or 0)
    findings: List[Dict[str, Any]] = []
    if declared_body and declared_body < type_floor(width, "body"):
        findings.append(_finding(
            "type_below_floor", "error",
            "声明的正文下限 %.1fpx 低于画布宽度 %d 下的 %.1fpx"
            % (declared_body, width, type_floor(width, "body")),
            font_px=declared_body))
    if declared_title and declared_title < type_floor(width, "title"):
        findings.append(_finding(
            "type_below_floor", "error",
            "声明的标题下限 %.1fpx 低于画布宽度 %d 下的 %.1fpx"
            % (declared_title, width, type_floor(width, "title")),
            font_px=declared_title))
    for page in pages:
        findings.extend(_review_page(page, floor_body, floor_title, width))
    findings.extend(_review_claim_support(pages))
    findings.extend(_review_theme(pages))
    findings.extend(_review_spine(pages, [entry for entry in doc.get("spine") or []
                                       if isinstance(entry, dict)]))
    findings.extend(_review_anchors(pages, [entry for entry in doc.get("anchors") or []
                                        if isinstance(entry, dict)]))
    findings.extend(_review_repetition(pages))
    findings.extend(_review_duplicate_arguments(pages))
    findings.extend(_review_narrative(doc, pages))
    findings.extend(_review_visual(pages))
    findings.extend(boundary.review_pages(pages) + language.review_pages(pages) + deck_hygiene.review_hygiene(doc, pages))
    errors = [item for item in findings if item["severity"] == "error"]
    dimensions = checked_dimensions(doc, pages)
    core = CREATIVE_CORE if doc.get("mode") == "creative" else ("text_budget",)
    unchecked = [name for name in core if not dimensions.get(name)]
    claim_unverified = any(
        page.get("items") is None and (
            _as_int(page.get("claim_items")) is not None
            or claim_count(_text(page.get("title"), 120))
            or claim_count(_text(page.get("claim"), 200)))
        for page in pages)
    if claim_unverified or (
            any(claim_count(_text(page.get("title"), 120))
                or claim_count(_text(page.get("claim"), 200)) for page in pages)
            and not dimensions.get("claim_counts")):
        unchecked.append("claim_counts")
    if doc.get("mode") == "creative" and len(pages) >= 4 and not dimensions.get("theme"):
        unchecked.append("theme")
    labeled = [page for page in pages if _text(page.get("label"), 12)]
    if labeled and len(labeled) < len(pages):
        findings.append(_finding(
            "label_partial", "warning",
            "只有 %d/%d 页声明了印刷页标；读者报页码时会和机器页序对不上"
            % (len(labeled), len(pages))))
    unchecked = list(dict.fromkeys(unchecked))
    if not doc.get("spine") and not doc.get("anchors") and not doc.get("type_scale"):
        findings.append(_finding(
            "contract_missing", "warning",
            "没有声明主线、源材料要点或字号下限；本次只检查了能测到的部分"))
    if errors:
        verdict, ok = "FAIL", False
    elif unchecked:
        verdict, ok = "UNCHECKED", None
    else:
        # 有提示但都测到了：PASS_WITH_GAP，不是 PASS。同一个现象在 language 检查
        # 下本来就是 PASS_WITH_GAP，汇总判 PASS 会让「标题只有主题词」的 deck
        # 一路绿灯——这正是判决词不统一最贵的那一半。
        verdict, ok = aggregate(warnings=len(findings)), True
    return {
        "schema": SCHEMA,
        "ok": ok,
        "verdict": verdict,
        "findings": findings,
        "counts": {"error": len(errors),
                   "warning": len(findings) - len(errors)},
        "dimensions": dimensions,
        "unchecked": unchecked,
        "checked": {"pages": len(pages),
                    "anchors": len(doc.get("anchors") or []),
                    "spine_sections": len(doc.get("spine") or []),
                    "theme_transitions": max(len(pages) - 1, 0),
                    "labeled_pages": len(labeled),
                    "pages_with_blocks": len([page for page in pages if _block_rows(page)]),
                    "pages_with_metrics": len([page for page in pages if page.get("metrics")])},
        "boundary": BOUNDARY,
    }

