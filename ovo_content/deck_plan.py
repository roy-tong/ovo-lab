"""Unified deck page contract (``ovo.deck-plan/1``) and ``ovo.deck-review/1`` projector.

Provides one canonical representation shared across Folovo editions, component
briefs, host-authored creative decks, built-in HTML rendering, editable PPTX
export and deterministic layout review:

* ``PageBox`` — one bounded 1600x900 text/chrome box with a role strictly in
  ``ovo_content.deck.BLOCK_ROLES``.
* ``DeckPage`` — one slide page (``boxes``, ``component`` or ``custom_html``)
  with a role strictly in ``ovo_content.deck.ROLES``.
* ``DeckPlan`` — full deck plan (``schema: "ovo.deck-plan/1"``) with JSON
  round-trip (``to_dict`` / ``from_dict``).
* ``compile_component_boxes`` — deterministic 1600x900 box layout compiler for
  all five My Taste standard components.
* ``render_page_boxes_html`` — absolute-positioned bounded HTML stage fragment.
* ``to_review_document`` — single canonical ``ovo.deck-review/1`` projector.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from html import escape
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Sequence

from . import deck, design_systems

SCHEMA = "ovo.deck-plan/1"
PAGE_KINDS = ("boxes", "component", "custom_html")
DEFAULT_CANVAS = {"width": 1600, "height": 900}


def _clean_text(value: Any, limit: int = 200) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _normalize_role(role: str, default: str = "argument") -> str:
    value = str(role or "").strip().lower()
    return value if value in deck.ROLES else default


def _normalize_block_role(role: str) -> str:
    value = str(role or "").strip().lower()
    if value == "heading":
        return "title"
    return value if value in deck.BLOCK_ROLES else "text"


def _theme_polarity(theme: str) -> str:
    value = str(theme or "").strip().lower()
    if value in deck.THEMES:
        return value
    if not value:
        return ""
    if value in design_systems.DESIGN_SYSTEMS:
        pol = str(design_systems.DESIGN_SYSTEMS[value].get("polarity") or "")
        return pol if pol in deck.THEMES else ""
    alias = design_systems.THEME_ALIASES.get(value)
    if alias and alias in design_systems.DESIGN_SYSTEMS:
        pol = str(design_systems.DESIGN_SYSTEMS[alias].get("polarity") or "")
        return pol if pol in deck.THEMES else ""
    return ""


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: List[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag.lower() in ("style", "script"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in ("style", "script") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and str(data).strip():
            self.parts.append(str(data).strip())


def extract_html_text(html: str) -> str:
    """Extract visible text from an HTML slide fragment, skipping style/script."""
    parser = _VisibleTextParser()
    parser.feed(str(html or ""))
    return "".join(parser.parts)


def component_visible_text(data: Dict[str, Any]) -> str:
    """Extract visible reader copy from a component slide payload."""
    if not isinstance(data, dict):
        return ""
    parts: List[str] = []
    title = _clean_text(data.get("title") or data.get("statement") or "", 120)
    if title:
        parts.append(title)
    for key in ("lede", "claim", "statement", "gap"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(value)
    for key in ("facts", "items", "steps", "milestones", "proof_points"):
        for row in data.get(key) or []:
            if not isinstance(row, dict):
                continue
            for field_name in ("claim", "label", "name", "desc", "text", "title"):
                value = row.get(field_name)
                if isinstance(value, str) and value.strip():
                    parts.append(value)
    return "\n".join(parts)


@dataclass
class PageBox:
    """One bounded 1600x900 text or chrome element shared across HTML, PPTX and review."""

    key: str
    text: str
    role: str
    x: int
    y: int
    width: int
    height: int
    size: int
    line: int
    color: str
    bold: bool = False
    url: str = ""

    def __post_init__(self) -> None:
        self.key = str(self.key or "box")
        self.text = str(self.text or "")
        self.role = str(self.role or "")
        if self.role not in deck.BLOCK_ROLES:
            raise ValueError(
                f"PageBox.role must be one of {deck.BLOCK_ROLES!r}, got {self.role!r}"
            )
        self.x = int(self.x)
        self.y = int(self.y)
        self.width = int(self.width)
        self.size = int(self.size)
        self.line = int(self.line)
        self.height = int(self.height)
        if self.height <= 0:
            self.height = max(1, self.line) * max(1, len(self.text.splitlines()))
        self.color = str(self.color or "ink")
        self.bold = bool(self.bold)
        self.url = str(self.url or "")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PageBox":
        return cls(
            key=str(data.get("key") or "box"), text=str(data.get("text") or ""),
            role=str(data.get("role") or "text"), x=int(data.get("x") or 0),
            y=int(data.get("y") or 0), width=int(data.get("width") or 0),
            height=int(data.get("height") or 0), size=int(data.get("size") or 20),
            line=int(data.get("line") or 28), color=str(data.get("color") or "ink"),
            bold=bool(data.get("bold", False)), url=str(data.get("url") or ""),
        )


@dataclass
class DeckPage:
    """One page inside a unified ``DeckPlan``."""

    index: int
    label: str
    role: str
    title: str
    claim: str = ""
    section: str = ""
    notes: str = ""
    theme: str = "light"
    track: str = ""
    boundary: bool = False
    covers: List[str] = field(default_factory=list)
    metrics: List[Dict[str, Any]] = field(default_factory=list)
    kind: str = "boxes"
    boxes: List[PageBox] = field(default_factory=list)
    component: str = ""
    data: Dict[str, Any] = field(default_factory=dict)
    html: str = ""
    css: str = ""
    items: Optional[int] = None
    claim_items: Optional[int] = None
    has_visual: Optional[bool] = None
    measurements: Optional[Dict[str, Any]] = None

    def __post_init__(self) -> None:
        self.index = int(self.index)
        if self.index < 1:
            raise ValueError(f"DeckPage.index must be >= 1, got {self.index!r}")
        self.label = str(self.label or "")
        self.role = str(self.role or "")
        if self.role not in deck.ROLES:
            raise ValueError(
                f"DeckPage.role must be one of {deck.ROLES!r}, got {self.role!r}"
            )
        if self.kind not in PAGE_KINDS:
            raise ValueError(
                f"DeckPage.kind must be one of {PAGE_KINDS!r}, got {self.kind!r}"
            )
        self.title = str(self.title or "")
        self.claim = str(self.claim or "")
        self.section = str(self.section or "")
        self.notes = str(self.notes or "")
        self.theme = str(self.theme or "")
        self.track = str(self.track or "")
        self.boundary = bool(self.boundary)
        self.covers = [str(c) for c in (self.covers or []) if str(c).strip()]
        self.metrics = [dict(m) for m in (self.metrics or []) if isinstance(m, dict)]
        self.boxes = [
            b if isinstance(b, PageBox) else PageBox.from_dict(b)
            for b in (self.boxes or [])
        ]
        self.component = str(self.component or "")
        self.data = dict(self.data) if isinstance(self.data, dict) else {}
        self.html = str(self.html or "")
        self.css = str(self.css or "")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DeckPage":
        return cls(
            index=int(data.get("index") or 1), label=str(data.get("label") or ""),
            role=str(data.get("role") or "argument"), title=str(data.get("title") or ""),
            claim=str(data.get("claim") or ""), section=str(data.get("section") or ""),
            notes=str(data.get("notes") or ""),
            theme=str(data.get("theme") if data.get("theme") is not None else "light"),
            track=str(data.get("track") or ""), boundary=bool(data.get("boundary", False)),
            covers=list(data.get("covers") or []), metrics=list(data.get("metrics") or []),
            kind=str(data.get("kind") or "boxes"),
            boxes=[PageBox.from_dict(b) for b in (data.get("boxes") or []) if isinstance(b, dict)],
            component=str(data.get("component") or ""),
            data=dict(data.get("data") or {}) if isinstance(data.get("data"), dict) else {},
            html=str(data.get("html") or ""), css=str(data.get("css") or ""),
            items=data.get("items"), claim_items=data.get("claim_items"),
            has_visual=data.get("has_visual"),
            measurements=dict(data["measurements"]) if isinstance(data.get("measurements"), dict) else None,
        )


@dataclass
class DeckPlan:
    """Canonical deck plan (``ovo.deck-plan/1``) shared across renderers and reviewers."""

    schema: str = SCHEMA
    deck_id: str = ""
    title: str = ""
    subtitle: str = ""
    mode: str = "brief"
    tier: str = "structural-draft"
    theme: str = "executive-editorial"
    canvas: Dict[str, int] = field(default_factory=lambda: dict(DEFAULT_CANVAS))
    pages: List[DeckPage] = field(default_factory=list)
    spine: List[Dict[str, Any]] = field(default_factory=list)
    anchors: List[Dict[str, Any]] = field(default_factory=list)
    type_scale: Dict[str, Any] = field(default_factory=dict)
    narrative: Optional[Dict[str, Any]] = None

    def __post_init__(self) -> None:
        self.schema = str(self.schema or SCHEMA)
        self.deck_id = str(self.deck_id or "")
        self.title = str(self.title or "")
        self.subtitle = str(self.subtitle or "")
        self.mode = self.mode if self.mode in ("brief", "creative") else "brief"
        self.tier = str(self.tier or "structural-draft")
        self.theme = str(self.theme or "executive-editorial")
        raw_canvas = self.canvas if isinstance(self.canvas, dict) else {}
        self.canvas = {
            "width": max(1, int(raw_canvas.get("width") or 1600)),
            "height": max(1, int(raw_canvas.get("height") or 900)),
        }
        self.pages = [
            p if isinstance(p, DeckPage) else DeckPage.from_dict(p)
            for p in (self.pages or [])
        ]
        self.spine = [dict(s) for s in (self.spine or []) if isinstance(s, dict)]
        self.anchors = [dict(a) for a in (self.anchors or []) if isinstance(a, dict)]
        self.type_scale = dict(self.type_scale) if isinstance(self.type_scale, dict) else {}
        self.narrative = dict(self.narrative) if isinstance(self.narrative, dict) else None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DeckPlan":
        return cls(
            schema=str(data.get("schema") or SCHEMA), deck_id=str(data.get("deck_id") or ""),
            title=str(data.get("title") or ""), subtitle=str(data.get("subtitle") or ""),
            mode=str(data.get("mode") or "brief"), tier=str(data.get("tier") or "structural-draft"),
            theme=str(data.get("theme") or "executive-editorial"),
            canvas=dict(data.get("canvas") or DEFAULT_CANVAS),
            pages=[DeckPage.from_dict(p) for p in (data.get("pages") or []) if isinstance(p, dict)],
            spine=list(data.get("spine") or []), anchors=list(data.get("anchors") or []),
            type_scale=dict(data.get("type_scale") or {}),
            narrative=dict(data["narrative"]) if isinstance(data.get("narrative"), dict) else None,
        )


def _scale_boxes(boxes: List[PageBox], canvas: Optional[Dict[str, Any]]) -> List[PageBox]:
    if not isinstance(canvas, dict):
        return boxes
    w = int(canvas.get("width") or 1600)
    h = int(canvas.get("height") or 900)
    if w == 1600 and h == 900:
        return boxes
    sx, sy = w / 1600.0, h / 900.0
    sf = min(sx, sy)
    return [
        PageBox(
            key=b.key, text=b.text, role=b.role,
            x=int(round(b.x * sx)), y=int(round(b.y * sy)),
            width=max(1, int(round(b.width * sx))), height=max(1, int(round(b.height * sy))),
            size=max(10, int(round(b.size * sf))), line=max(12, int(round(b.line * sf))),
            color=b.color, bold=b.bold, url=b.url,
        )
        for b in boxes
    ]


def _header_boxes(data: Dict[str, Any]) -> List[PageBox]:
    boxes: List[PageBox] = []
    eyebrow = _clean_text(data.get("eyebrow") or "", 60)
    title = _clean_text(data.get("title") or data.get("statement") or "", 120)
    lede = _clean_text(data.get("lede") or data.get("subtitle") or "", 180)
    if eyebrow:
        boxes.append(PageBox("eyebrow", eyebrow, "label", 100, 56, 1400, 30, 20, 28, "accent", bold=True))
    if title:
        boxes.append(PageBox("title", title, "title", 100, 96, 1400, 68, 44, 56, "ink", bold=True))
    if lede:
        boxes.append(PageBox("lede", lede, "text", 100, 174, 1400, 48, 22, 32, "muted"))
    return boxes


def _footer_boxes(data: Dict[str, Any], index: int, total: int) -> List[PageBox]:
    boxes: List[PageBox] = []
    source = _clean_text(data.get("source") or "", 110)
    if source:
        boxes.append(PageBox("source", source, "footer", 100, 820, 1160, 32, 18, 26, "muted"))
    folio = f"{max(1, index):02d} / {max(1, total):02d}"
    boxes.append(PageBox("folio", folio, "footer", 1310, 820, 190, 32, 20, 28, "accent"))
    return boxes


def _compile_hero(data: Dict[str, Any], index: int, total: int) -> List[PageBox]:
    boxes: List[PageBox] = []
    eyebrow = _clean_text(data.get("eyebrow") or "", 60)
    statement = _clean_text(data.get("statement") or data.get("title") or "", 120)
    lede = _clean_text(data.get("lede") or data.get("subtitle") or "", 200)
    if eyebrow:
        boxes.append(PageBox("eyebrow", eyebrow, "label", 100, 108, 1400, 34, 22, 30, "accent", bold=True))
    if statement:
        boxes.append(PageBox("title", statement, "title", 100, 166, 1400, 152, 58, 72, "ink", bold=True))
    if lede:
        boxes.append(PageBox("lede", lede, "text", 100, 342, 1360, 96, 26, 38, "muted"))
    points = [row for row in (data.get("proof_points") or []) if isinstance(row, dict)][:4]
    if points:
        gap = 32
        col_w = (1400 - gap * (len(points) - 1)) // len(points)
        val_size, val_line = (44, 54) if index == 1 else (24, 34)
        for pos, row in enumerate(points):
            cx = 100 + pos * (col_w + gap)
            val = _clean_text(row.get("value") or "", 32)
            lbl = _clean_text(row.get("label") or "", 48)
            if val:
                boxes.append(PageBox(f"proof-val-{pos + 1}", val, "metric", cx, 490, col_w, 58, val_size, val_line, "accent", bold=True))
            if lbl:
                boxes.append(PageBox(f"proof-lbl-{pos + 1}", lbl, "label", cx, 560, col_w, 42, 20, 28, "ink"))
    meta = [str(item).strip() for item in (data.get("meta") or []) if str(item).strip()]
    if meta:
        boxes.append(PageBox("meta", "  ·  ".join(meta), "label", 100, 676, 1400, 34, 20, 28, "muted"))
    boxes.extend(_footer_boxes(data, index, total))
    return boxes


def _compile_flow(data: Dict[str, Any], index: int, total: int) -> List[PageBox]:
    boxes = _header_boxes(data)
    steps = [row for row in (data.get("steps") or []) if isinstance(row, dict)][:6]
    if steps:
        if len(steps) <= 5:
            gap = 24
            col_w = (1400 - gap * (len(steps) - 1)) // len(steps)
            for pos, step in enumerate(steps):
                cx = 100 + pos * (col_w + gap)
                no = _clean_text(step.get("no") or f"{pos + 1:02d}", 8)
                stitle = _clean_text(step.get("title") or step.get("name") or f"步骤 {pos + 1}", 40)
                boxes.append(PageBox(f"step-head-{pos + 1}", f"{no} · {stitle}", "label", cx, 252, col_w, 60, 22, 30, "accent", bold=True))
                body_parts = [_clean_text(step.get("desc") or "", 100), _clean_text(step.get("detail") or "", 80)]
                body_text = "\n".join(p for p in body_parts if p)
                if body_text:
                    boxes.append(PageBox(f"step-body-{pos + 1}", body_text, "text", cx, 326, col_w, 276, 20, 30, "ink"))
                output = _clean_text(step.get("output") or "", 48)
                if output:
                    out_lbl = _clean_text(data.get("output_label") or "输出", 20)
                    boxes.append(PageBox(f"step-out-{pos + 1}", f"{out_lbl}：{output}", "label", cx, 618, col_w, 64, 18, 26, "muted"))
        else:
            gap_x, gap_y = 28, 20
            col_w = (1400 - gap_x * 2) // 3
            for pos, step in enumerate(steps):
                r, c = divmod(pos, 3)
                cx = 100 + c * (col_w + gap_x)
                cy = 250 + r * (220 + gap_y)
                no = _clean_text(step.get("no") or f"{pos + 1:02d}", 8)
                stitle = _clean_text(step.get("title") or step.get("name") or f"步骤 {pos + 1}", 40)
                boxes.append(PageBox(f"step-head-{pos + 1}", f"{no} · {stitle}", "label", cx, cy, col_w, 42, 21, 28, "accent", bold=True))
                body_text = _clean_text(step.get("desc") or step.get("detail") or "", 100)
                if body_text:
                    boxes.append(PageBox(f"step-body-{pos + 1}", body_text, "text", cx, cy + 50, col_w, 108, 19, 27, "ink"))
                output = _clean_text(step.get("output") or "", 48)
                if output:
                    boxes.append(PageBox(f"step-out-{pos + 1}", output, "label", cx, cy + 166, col_w, 38, 18, 25, "muted"))
    note_l = _clean_text(data.get("note_left") or "", 64)
    note_r = _clean_text(data.get("note_right") or "", 64)
    if note_l:
        boxes.append(PageBox("note-left", note_l, "label", 100, 732, 680, 36, 19, 28, "muted"))
    if note_r:
        boxes.append(PageBox("note-right", note_r, "label", 820, 732, 680, 36, 19, 28, "accent"))
    boxes.extend(_footer_boxes(data, index, total))
    return boxes


def _compile_bento(data: Dict[str, Any], index: int, total: int) -> List[PageBox]:
    boxes = _header_boxes(data)
    items = [row for row in (data.get("items") or []) if isinstance(row, dict)][:6]
    if items:
        cols = 2 if len(items) <= 4 else 3
        rows = (len(items) + cols - 1) // cols
        gap_x, gap_y = 32, 24
        cell_w = (1400 - gap_x * (cols - 1)) // cols
        cell_h = (520 - gap_y * (rows - 1)) // rows
        for pos, item in enumerate(items):
            r, c = divmod(pos, cols)
            cx = 100 + c * (cell_w + gap_x)
            cy = 248 + r * (cell_h + gap_y)
            lbl = _clean_text(item.get("label") or item.get("title") or f"项 {pos + 1}", 48)
            val = _clean_text(item.get("value") or "", 32)
            desc = _clean_text(item.get("desc") or item.get("text") or "", 140)
            boxes.append(PageBox(f"bento-lbl-{pos + 1}", lbl, "label", cx, cy, cell_w, 34, 21, 28, "accent", bold=True))
            offset = 44
            if val:
                boxes.append(PageBox(f"bento-val-{pos + 1}", val, "metric", cx, cy + offset, cell_w, 42, 24, 34, "ink", bold=True))
                offset += 50
            if desc:
                boxes.append(PageBox(f"bento-desc-{pos + 1}", desc, "text", cx, cy + offset, cell_w, max(44, cell_h - offset - 8), 20, 28, "muted"))
    boxes.extend(_footer_boxes(data, index, total))
    return boxes


def _compile_roadmap(data: Dict[str, Any], index: int, total: int) -> List[PageBox]:
    boxes = _header_boxes(data)
    milestones = [row for row in (data.get("milestones") or []) if isinstance(row, dict)][:6]
    if milestones:
        if len(milestones) <= 4:
            gap_y = 18
            row_h = (468 - gap_y * (len(milestones) - 1)) // len(milestones)
            for pos, ms in enumerate(milestones):
                ry = 248 + pos * (row_h + gap_y)
                phase = _clean_text(ms.get("phase") or f"{pos + 1:02d}", 12)
                name = _clean_text(ms.get("name") or ms.get("title") or "", 48)
                desc = _clean_text(ms.get("desc") or "", 100)
                evid = _clean_text(ms.get("evidence") or "", 56)
                boxes.append(PageBox(f"ms-phase-{pos + 1}", phase, "metric", 100, ry, 104, 40, 24, 32, "accent", bold=True))
                body = f"{name} — {desc}" if name and desc else (name or desc)
                if body:
                    boxes.append(PageBox(f"ms-body-{pos + 1}", body, "text", 224, ry, 920, max(40, row_h - 8), 21, 30, "ink"))
                if evid:
                    boxes.append(PageBox(f"ms-evid-{pos + 1}", evid, "label", 1164, ry, 336, max(40, row_h - 8), 18, 26, "muted"))
        else:
            rows = (len(milestones) + 1) // 2
            gap_x, gap_y = 40, 20
            col_w = (1400 - gap_x) // 2
            row_h = (468 - gap_y * (rows - 1)) // rows
            for pos, ms in enumerate(milestones):
                r, c = divmod(pos, 2)
                cx = 100 + c * (col_w + gap_x)
                ry = 248 + r * (row_h + gap_y)
                phase = _clean_text(ms.get("phase") or f"{pos + 1:02d}", 12)
                name = _clean_text(ms.get("name") or ms.get("title") or f"阶段 {pos + 1}", 48)
                desc = _clean_text(ms.get("desc") or "", 90)
                evid = _clean_text(ms.get("evidence") or "", 48)
                boxes.append(PageBox(f"ms-head-{pos + 1}", f"{phase} · {name}", "label", cx, ry, col_w, 34, 21, 28, "accent", bold=True))
                detail = f"{desc}（{evid}）" if desc and evid else (desc or evid)
                if detail:
                    boxes.append(PageBox(f"ms-body-{pos + 1}", detail, "text", cx, ry + 42, col_w, max(40, row_h - 48), 19, 27, "ink"))
    focus = _clean_text(data.get("focus") or "", 120)
    if focus:
        boxes.append(PageBox("focus", focus, "label", 100, 736, 1400, 38, 20, 28, "accent"))
    boxes.extend(_footer_boxes(data, index, total))
    return boxes


def _compile_fact_grid(data: Dict[str, Any], index: int, total: int) -> List[PageBox]:
    boxes = _header_boxes(data)
    facts = [row for row in (data.get("facts") or []) if isinstance(row, dict)]
    max_shown = 8 if str(data.get("variant") or "") == "compact" and len(facts) > 6 else 6
    shown = facts[:max_shown]
    has_gap = bool(_clean_text(data.get("gap") or "", 140))
    if shown:
        cols = 1 if len(shown) == 1 else 2
        rows = (len(shown) + cols - 1) // cols
        area_h = 468 if has_gap else 524
        gap_x, gap_y = 32, 18
        cell_w = (1400 - gap_x * (cols - 1)) // cols
        cell_h = (area_h - gap_y * (rows - 1)) // rows
        body_size, body_line = (18, 25) if rows >= 4 else (20, 28)
        for pos, row in enumerate(shown):
            r, c = divmod(pos, cols)
            cx = 100 + c * (cell_w + gap_x)
            cy = 248 + r * (cell_h + gap_y)
            fid = _clean_text(row.get("id") or f"F{pos + 1:02d}", 16)
            src = _clean_text(row.get("source") or "", 48)
            tag = f"{fid} · {src}" if src else fid
            claim = _clean_text(row.get("claim") or row.get("text") or "", 140)
            boxes.append(PageBox(f"fact-meta-{pos + 1}", tag, "label", cx, cy, cell_w, 28, 18, 24, "accent", bold=True))
            if claim:
                boxes.append(PageBox(f"fact-claim-{pos + 1}", claim, "text", cx, cy + 34, cell_w, max(32, cell_h - 40), body_size, body_line, "ink"))
    if has_gap:
        gap_text = _clean_text(data.get("gap") or "", 160)
        boxes.append(PageBox("gap", f"缺口：{gap_text}", "label", 100, 734, 1400, 42, 19, 27, "accent"))
    boxes.extend(_footer_boxes(data, index, total))
    return boxes


def compile_component_boxes(
    component: str,
    data: Dict[str, Any],
    *,
    index: int = 1,
    total: int = 1,
    canvas: Optional[Dict[str, Any]] = None,
) -> List[PageBox]:
    """Deterministically compile a standard My Taste component into 1600x900 ``PageBox`` items."""
    payload = data if isinstance(data, dict) else {}
    comp = str(component or "").strip()
    if comp == "brand.hero-statement":
        boxes = _compile_hero(payload, index, total)
    elif comp == "workflow.animated-flow":
        boxes = _compile_flow(payload, index, total)
    elif comp == "product.business-bento":
        boxes = _compile_bento(payload, index, total)
    elif comp == "roadmap.milestone-story":
        boxes = _compile_roadmap(payload, index, total)
    elif comp == "evidence.fact-grid":
        boxes = _compile_fact_grid(payload, index, total)
    else:
        boxes = _header_boxes(payload)
        body = _clean_text(component_visible_text(payload), 260)
        if body:
            boxes.append(PageBox("body", body, "text", 100, 250, 1400, 460, 22, 32, "ink"))
        boxes.extend(_footer_boxes(payload, index, total))
    return _scale_boxes(boxes, canvas)


def _resolve_color(name: str, colors: Dict[str, str]) -> str:
    if name.startswith("#") or name.startswith("rgb"):
        return name
    return colors.get(name) or colors.get("ink") or "#152326"


def render_page_boxes_html(boxes: Sequence[PageBox], colors: Dict[str, str]) -> str:
    """Render ``PageBox`` items into a bounded 1600x900 HTML stage fragment."""
    bg = _resolve_color("bg", colors) if "bg" in colors else "#F0EEE9"
    accent = _resolve_color("accent", colors) if "accent" in colors else "#1F5F63"
    parts = [
        f'<div style="position:absolute;inset:0;background:{escape(bg)}">',
        f'<div style="position:absolute;left:100px;right:100px;top:38px;height:2px;'
        f'background:{escape(accent)};opacity:.75"></div>',
    ]
    for box in boxes:
        tag = "a" if box.url else "div"
        href = f' href="{escape(box.url, quote=True)}"' if box.url else ""
        cls = ""
        if box.role == "title":
            cls = ' class="slide-title"'
        elif box.role == "footer":
            cls = ' class="chrome-bottom"'
        elif box.role == "chrome":
            cls = ' class="chrome-top"'
        color_val = _resolve_color(box.color, colors)
        style = (
            f"position:absolute;left:{box.x}px;top:{box.y}px;width:{box.width}px;"
            f"color:{escape(color_val)};font-size:{box.size}px;line-height:{box.line}px;"
            f"font-weight:{700 if box.bold else 400};white-space:pre-wrap;"
            f"overflow-wrap:anywhere;margin:0"
        )
        parts.append(
            f'<{tag}{cls} data-block-id="{escape(box.key, quote=True)}" '
            f'data-role="{escape(box.role, quote=True)}"{href} style="{style}">'
            f"{escape(box.text)}</{tag}>"
        )
    parts.append("</div>")
    return "".join(parts)


def apply_measurements_to_page(page: Dict[str, Any], row: Dict[str, Any]) -> None:
    """Merge one browser/static measurement row into a ``ovo.deck-review/1`` page."""
    if not isinstance(row, dict):
        return
    if isinstance(row.get("geometry"), dict):
        page["geometry"] = dict(row["geometry"])
    else:
        try:
            top, bottom = float(row["top"]), float(row["bottom"])
            left, right = float(row["left"]), float(row["right"])
        except (KeyError, TypeError, ValueError):
            top = bottom = left = right = None
        if None not in (top, bottom, left, right) and right > left and bottom > top:
            page["geometry"] = {
                "x": round(left, 4),
                "y": round(top, 4),
                "w": round(right - left, 4),
                "h": round(bottom - top, 4),
            }
    for font_key in ("body_font_px", "min_font_px", "title_font_px"):
        font = row.get(font_key)
        if isinstance(font, (int, float)) and not isinstance(font, bool) and font > 0:
            page[font_key] = int(round(float(font)))
    theme = _theme_polarity(str(row.get("theme") or ""))
    if theme in deck.THEMES:
        page["theme"] = theme
    items = row.get("items")
    if isinstance(items, int) and not isinstance(items, bool) and items > 0:
        page["items"] = items
    if row.get("overflow") is True:
        page["overflow"] = True
    label = row.get("label")
    if isinstance(label, str) and label.strip():
        page["label"] = label.strip()[:12]
    blocks = row.get("blocks")
    if isinstance(blocks, list):
        clean_blocks: List[Dict[str, Any]] = []
        for block in blocks[:60]:
            if isinstance(block, dict) and isinstance(block.get("rect"), dict):
                normalized = dict(block)
                if normalized.get("role") is not None:
                    normalized["role"] = _normalize_block_role(str(normalized["role"]))
                clean_blocks.append(normalized)
        page["blocks"] = clean_blocks
    for key in ("footer_top", "card_gap", "empty_blocks", "broken_media"):
        if row.get(key) is not None:
            page[key] = row[key]
    if isinstance(row.get("visual"), dict) and row["visual"]:
        page["visual"] = dict(row["visual"])
    regions = row.get("regions")
    if isinstance(regions, dict):
        page["regions"] = {
            name: value for name, value in regions.items() if isinstance(value, dict)
        }


def apply_measurements_to_pages(pages: List[Dict[str, Any]], measurements: Any) -> None:
    """Merge browser measurement rows (``window.__deckLayout``) into review pages."""
    if not isinstance(measurements, list):
        return
    rows = {
        int(row["index"]): row
        for row in measurements
        if isinstance(row, dict) and str(row.get("index") or "").isdigit()
    }
    for page in pages:
        row = rows.get(int(page["index"]))
        if row:
            apply_measurements_to_page(page, row)


def _boxes_to_review_blocks(boxes: Sequence[PageBox], width: int, height: int) -> List[Dict[str, Any]]:
    w, h = float(max(1, width)), float(max(1, height))
    return [
        {
            "id": box.key,
            "role": _normalize_block_role(box.role),
            "text": _clean_text(box.text, 60),
            "font": int(box.size),
            "rect": {
                "x": round(box.x / w, 4),
                "y": round(box.y / h, 4),
                "w": round(box.width / w, 4),
                "h": round(box.height / h, 4),
            },
        }
        for box in boxes
    ]


def to_review_document(plan: DeckPlan) -> Dict[str, Any]:
    """Project a canonical ``DeckPlan`` into a schema-valid ``ovo.deck-review/1`` document."""
    width = int(plan.canvas.get("width") or 1600)
    height = int(plan.canvas.get("height") or 900)
    review_pages: List[Dict[str, Any]] = []
    for page in plan.pages:
        role = "appendix" if page.boundary else _normalize_role(page.role)
        entry: Dict[str, Any] = {
            "index": int(page.index),
            "title": _clean_text(page.title, 120),
            "component": page.component or ("boxes" if page.kind == "boxes" else "Custom"),
            "role": role,
        }
        if page.label:
            entry["label"] = _clean_text(page.label, 12)
        if page.section:
            entry["section"] = page.section
        polarity = _theme_polarity(page.theme)
        if polarity in deck.THEMES:
            entry["theme"] = polarity
        if page.track:
            entry["track"] = page.track
        if page.claim:
            entry["claim"] = page.claim
        if plan.mode == "brief" or page.notes:
            entry["notes"] = str(page.notes or "")
        if page.covers:
            entry["covers"] = list(page.covers)
        valid_metrics = [
            dict(m) for m in page.metrics
            if isinstance(m, dict) and m.get("value") not in (None, "")
        ]
        if valid_metrics:
            entry["metrics"] = valid_metrics
        if page.boundary:
            entry["boundary"] = True
            entry["role"] = "appendix"
        if page.items is not None:
            entry["items"] = int(page.items)
        if page.claim_items is not None:
            entry["claim_items"] = int(page.claim_items)
        if page.has_visual is not None:
            entry["has_visual"] = bool(page.has_visual)

        if page.kind == "custom_html":
            visible = re.sub(r"\s", "", extract_html_text(page.html))
            entry["text_chars"] = len(visible)
            entry["text"] = visible[:400]
        elif page.kind == "component":
            visible_raw = component_visible_text(page.data)
            entry["text_chars"] = len(re.sub(r"\s", "", visible_raw))
            entry["text"] = visible_raw[:400]
        else:
            content_boxes = [
                b for b in page.boxes if b.role not in ("footer", "chrome", "decoration")
            ]
            visible_raw = "\n".join(b.text for b in content_boxes if b.text)
            entry["text_chars"] = len(re.sub(r"\s", "", visible_raw))
            entry["text"] = visible_raw[:400]
            body_sizes = [b.size for b in content_boxes if b.role != "title" and b.size > 0]
            title_sizes = [b.size for b in content_boxes if b.role == "title" and b.size > 0]
            if body_sizes:
                entry["body_font_px"] = min(body_sizes)
            elif title_sizes:
                entry["body_font_px"] = min(title_sizes)
            if title_sizes:
                entry["title_font_px"] = max(title_sizes)

        if page.boxes:
            entry["blocks"] = _boxes_to_review_blocks(page.boxes, width, height)
            footer_ys = [b.y for b in page.boxes if b.role == "footer"]
            if footer_ys:
                footer_ratio = round(min(footer_ys) / float(max(1, height)), 4)
                if 0.0 <= footer_ratio <= 1.0:
                    entry["footer_top"] = footer_ratio

        if isinstance(page.measurements, dict) and page.measurements:
            apply_measurements_to_page(entry, page.measurements)

        review_pages.append(entry)

    doc: Dict[str, Any] = {
        "schema": deck.SCHEMA,
        "mode": plan.mode if plan.mode in ("brief", "creative") else "brief",
        "deck_id": _clean_text(plan.deck_id, 120),
        "title": _clean_text(plan.title, 160),
        "canvas": {"width": width, "height": height},
        "pages": review_pages,
    }
    if plan.type_scale:
        doc["type_scale"] = dict(plan.type_scale)
    if plan.anchors:
        doc["anchors"] = list(plan.anchors)
    if plan.spine:
        doc["spine"] = list(plan.spine)
    if plan.narrative:
        doc["narrative"] = dict(plan.narrative)
    return doc
