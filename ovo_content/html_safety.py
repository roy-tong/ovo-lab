"""Conservative sanitizer for host-supplied slide HTML.

The structured DeckPlan path escapes text. A custom ``slide.html`` fragment is
different: it may come from an agent or an untrusted source. By default the
renderer keeps layout markup but removes scripts, event handlers, embedded
frames/objects, credential-bearing URLs and external resource loads. Trusted
local templates can opt out explicitly.
"""
from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser
from typing import Dict, Iterable, List, Tuple

ALLOWED_TAGS = frozenset({
    "a", "abbr", "article", "aside", "b", "blockquote", "br", "caption", "code",
    "col", "colgroup", "dd", "div", "dl", "dt", "em", "figcaption", "figure",
    "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "i", "img",
    "li", "main", "mark", "ol", "p", "pre", "section", "small", "span", "strong",
    "sub", "sup", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "u",
    "ul", "video", "source",
})
VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
    "param", "source", "track", "wbr",
})
DROP_WITH_CONTENT = frozenset({
    "script", "style", "iframe", "frame", "frameset", "object", "embed",
    "applet", "form", "input", "button", "select", "option", "textarea",
    "link", "meta", "base", "svg", "math", "noscript", "template", "canvas",
})
GLOBAL_ATTRS = frozenset({
    "class", "id", "title", "role", "style", "lang", "dir", "tabindex",
})
TAG_ATTRS = {
    "a": {"href", "target", "rel", "download"},
    "img": {"src", "srcset", "alt", "width", "height", "loading"},
    "video": {"src", "poster", "controls", "width", "height", "preload"},
    "source": {"src", "srcset", "type", "media"},
    "td": {"colspan", "rowspan", "headers"},
    "th": {"colspan", "rowspan", "scope", "headers"},
    "col": {"span"},
    "colgroup": {"span"},
}
CONTROL_CHARS = re.compile(r"[\x00-\x20\x7f]+")
CSS_ESCAPES = re.compile(r"\\(?:[0-9a-f]{1,6}\s?|.)", re.I)
STYLE_DANGER = re.compile(
    r"(expression\s*\(|javascript\s*:|vbscript\s*:|-moz-binding|behavior\s*:|@import)",
    re.I)
URL_DANGER = re.compile(
    r"^(javascript|vbscript|file|data:text/html|data:image/svg)", re.I)
EXTERNAL_URL = re.compile(r"^\s*(https?:)?//", re.I)
CSS_URL_FUNC = re.compile(r"url\s*\(([^)]*)\)", re.I)


class _Sanitizer(HTMLParser):
    def __init__(self, *, allow_external: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.allow_external = allow_external
        self.parts: List[str] = []
        self.removed: List[str] = []
        self._drop_stack: List[str] = []

    def _dropping(self) -> bool:
        return bool(self._drop_stack)

    def _sanitize_style(self, value: str) -> str:
        # Remove CSS backslash escapes and control characters before checking dangerous tokens.
        def _clean_url(match):
            raw = match.group(1).strip().strip("'\"").strip()
            normalized = CONTROL_CHARS.sub("", CSS_ESCAPES.sub("", raw)).lower()
            if URL_DANGER.search(normalized) or normalized.startswith("data:") and not normalized.startswith("data:image/"):
                self.removed.append("style:url")
                return "url('')"
            if not self.allow_external and EXTERNAL_URL.search(raw):
                self.removed.append("style:external-url")
                return "url('')"
            return match.group(0)

        cleaned = CSS_URL_FUNC.sub(_clean_url, str(value or ""))
        deescaped = CSS_ESCAPES.sub("", cleaned)
        if STYLE_DANGER.search(deescaped):
            self.removed.append("style:danger")
            cleaned = deescaped
            while True:
                updated = STYLE_DANGER.sub("", cleaned)
                if updated == cleaned:
                    break
                cleaned = updated
        return cleaned

    def _sanitize_url(self, value: str, *, attr: str) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        compact = CONTROL_CHARS.sub("", text).lower()
        if URL_DANGER.search(compact):
            self.removed.append("%s:%s" % (attr, text[:60]))
            return ""
        if not self.allow_external and EXTERNAL_URL.search(text):
            self.removed.append("%s:%s" % (attr, text[:60]))
            return ""
        if attr in ("href", "src", "poster") and compact.startswith("data:") \
                and not compact.startswith("data:image/"):
            self.removed.append("%s:%s" % (attr, text[:60]))
            return ""
        return text

    def _sanitize_attrs(self, tag: str, attrs) -> List[Tuple[str, str]]:
        allowed = GLOBAL_ATTRS | TAG_ATTRS.get(tag, set())
        clean: List[Tuple[str, str]] = []
        for name, value in attrs:
            name = str(name or "").lower()
            value = "" if value is None else str(value)
            if name.startswith("on") or name in ("srcdoc", "formaction", "xlink:href"):
                self.removed.append("attr:%s" % name)
                continue
            if name not in allowed and not name.startswith(("data-", "aria-")):
                continue
            if name == "style":
                value = self._sanitize_style(value)
            elif name in ("href", "src", "poster"):
                value = self._sanitize_url(value, attr=name)
            elif name == "srcset":
                rows = []
                for candidate in value.split(","):
                    url = candidate.strip().split(" ")[0]
                    kept = self._sanitize_url(url, attr=name)
                    if kept:
                        rows.append(kept)
                value = ", ".join(rows)
            elif name == "target" and value not in ("_blank", "_self"):
                value = "_self"
            if value or name in ("alt", "title"):
                clean.append((name, value))
        if tag == "a" and any(n == "target" and v == "_blank" for n, v in clean):
            if not any(n == "rel" for n, _ in clean):
                clean.append(("rel", "noopener noreferrer"))
        return clean

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = str(tag or "").lower()
        if self._dropping():
            if tag in DROP_WITH_CONTENT and tag not in VOID_TAGS:
                self._drop_stack.append(tag)
            return
        if tag in DROP_WITH_CONTENT:
            self.removed.append("tag:%s" % tag)
            if tag not in VOID_TAGS:
                self._drop_stack.append(tag)
            return
        if tag not in ALLOWED_TAGS:
            self.removed.append("tag:%s" % tag)
            return
        clean = self._sanitize_attrs(tag, attrs)
        rendered = "".join(' %s="%s"' % (name, escape(value, quote=True))
                           for name, value in clean)
        self.parts.append("<%s%s%s>" % (tag, rendered, " /" if tag in VOID_TAGS else ""))

    def handle_startendtag(self, tag: str, attrs) -> None:
        tag = str(tag or "").lower()
        if self._dropping():
            return
        if tag in DROP_WITH_CONTENT:
            self.removed.append("tag:%s" % tag)
            return
        if tag not in ALLOWED_TAGS:
            self.removed.append("tag:%s" % tag)
            return
        clean = self._sanitize_attrs(tag, attrs)
        rendered = "".join(' %s="%s"' % (name, escape(value, quote=True))
                           for name, value in clean)
        if tag in VOID_TAGS:
            self.parts.append("<%s%s />" % (tag, rendered))
        else:
            self.parts.append("<%s%s></%s>" % (tag, rendered, tag))

    def handle_endtag(self, tag: str) -> None:
        tag = str(tag or "").lower()
        if self._dropping():
            if self._drop_stack and self._drop_stack[-1] == tag:
                self._drop_stack.pop()
            return
        if tag in ALLOWED_TAGS and tag not in VOID_TAGS:
            self.parts.append("</%s>" % tag)

    def handle_data(self, data: str) -> None:
        if not self._dropping():
            self.parts.append(escape(str(data), quote=False))

    def handle_comment(self, data: str) -> None:
        self.removed.append("comment")

    def handle_decl(self, decl: str) -> None:
        self.removed.append("decl")

    def handle_pi(self, data: str) -> None:
        self.removed.append("pi")


def sanitize_html(fragment: str, *, allow_external: bool = False) -> Tuple[str, List[str]]:
    """Return ``(safe_fragment, removed_markers)``; never executes input."""
    parser = _Sanitizer(allow_external=allow_external)
    try:
        parser.feed(str(fragment or ""))
        parser.close()
    except Exception:  # a malformed fragment must not crash the render
        return "", ["malformed"]
    return "".join(parser.parts), parser.removed


def csp_meta(*, allow_external: bool = False) -> str:
    img = "img-src 'self' data:" + (" https:" if allow_external else "")
    media = "media-src 'self' data:" + (" https:" if allow_external else "")
    return (
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        + img + "; style-src 'unsafe-inline' 'self' data:; script-src 'unsafe-inline'; "
        + media + "; font-src 'self' data:; connect-src 'none'; frame-src 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'none'>"
    )


__all__ = ["ALLOWED_TAGS", "csp_meta", "sanitize_html"]
