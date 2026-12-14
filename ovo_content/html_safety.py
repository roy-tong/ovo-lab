"""Conservative sanitizer for host-supplied slide HTML and CSS.

The structured DeckPlan path escapes text. A custom ``slide.html`` or CSS
fragment is different: it may come from an agent or an untrusted source. By
default the renderer keeps layout markup but removes scripts, event handlers,
embedded frames/objects, ``</style>`` breakouts, credential-bearing URLs and
external resource loads, and locks inline execution to the SHA-256 hash of the
built-in deck navigation script. Trusted local templates can opt out explicitly.
"""
from __future__ import annotations

import base64
import hashlib
import re
from html import escape
from html.parser import HTMLParser
from typing import Dict, Iterable, List, Tuple
from urllib.parse import urlparse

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
CSS_COMMENTS = re.compile(r"/\*[\s\S]*?(?:\*/|$)")
CSS_HEX_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?")
CSS_CHAR_ESCAPE = re.compile(r"\\([^\r\n\f0-9a-fA-F])")
CSS_ESCAPES = re.compile(r"\\(?:[0-9a-f]{1,6}(?:\r\n|[ \t\r\n\f])?|.)", re.I)
STYLE_DANGER = re.compile(
    r"(expression\s*\(|javascript\s*:|vbscript\s*:|-moz-binding|behavior\s*:|@import\b|@charset\b)",
    re.I)
STYLE_IMPORT_RULE = re.compile(r"@import\b[^;\n]*(?:;|$)", re.I)
STYLE_TAG_BREAKOUT = re.compile(r"<\s*/?\s*style\b[^>]*>|<\s*script\b|</\s*script", re.I)
URL_DANGER = re.compile(
    r"^(javascript|vbscript|file|data:text/html|data:image/svg)", re.I)
EXTERNAL_URL = re.compile(r"^\s*(https?:)?//", re.I)
CSS_URL_FUNC = re.compile(r"url\s*\(([^)]*)\)", re.I)


def _decode_css_escapes(text: str) -> str:
    """Decode CSS Syntax Level 3 escape sequences into their real characters.

    Stripping escapes instead of decoding them allows ``@im\\70ort`` or
    ``u\\72l(...)`` to evade danger matching while still executing in browsers.
    """
    def _hex_repl(match: re.Match) -> str:
        codepoint = int(match.group(1), 16)
        if codepoint == 0 or codepoint > 0x10FFFF or (0xD800 <= codepoint <= 0xDFFF):
            return "\ufffd"
        return chr(codepoint)

    decoded = CSS_HEX_ESCAPE.sub(_hex_repl, text)
    decoded = CSS_CHAR_ESCAPE.sub(lambda m: m.group(1), decoded)
    return decoded


def _normalize_css_tokens(text: str) -> str:
    """Strip CSS comments, null bytes and decode CSS escapes for safe inspection."""
    without_nulls = text.replace("\x00", "")
    without_comments = CSS_COMMENTS.sub("", without_nulls)
    return _decode_css_escapes(without_comments)


def _has_credentials(url: str) -> bool:
    text = str(url or "").strip()
    if not text:
        return False
    probe = "https:" + text if text.startswith("//") else text
    try:
        parsed = urlparse(probe)
    except ValueError:
        return True
    if parsed.username is not None or parsed.password is not None:
        return True
    if "@" in (parsed.netloc or ""):
        return True
    return False


def sanitize_css(css: str, *, allow_external: bool = False) -> Tuple[str, List[str]]:
    """Neutralize ``</style>`` breakouts, CSS escape/comment obfuscation, dangerous functions and external loads."""
    text = str(css or "")
    if not text:
        return "", []
    removed: List[str] = []

    if STYLE_TAG_BREAKOUT.search(text):
        removed.append("css:style-breakout")
        text = STYLE_TAG_BREAKOUT.sub("", text)
    # Also strip any raw '<' followed by '/' + 'style' hidden with nulls/control chars
    if re.search(r"<[\x00-\x20]*/[\x00-\x20]*s[\x00-\x20]*t[\x00-\x20]*y[\x00-\x20]*l[\x00-\x20]*e", text, re.I):
        removed.append("css:style-breakout-obfuscated")
        text = re.sub(
            r"<[\x00-\x20]*/[\x00-\x20]*s[\x00-\x20]*t[\x00-\x20]*y[\x00-\x20]*l[\x00-\x20]*e[^>]*>",
            "",
            text,
            flags=re.I,
        )

    # Normalize CSS comments and escape sequences so browsers and the sanitizer
    # see the exact same tokens (prevents @im\70ort, expr/**/ession(, u\72l(...)).
    normalized_css = _normalize_css_tokens(text)
    if normalized_css != text:
        if STYLE_TAG_BREAKOUT.search(normalized_css):
            removed.append("css:style-breakout-decoded")
            normalized_css = STYLE_TAG_BREAKOUT.sub("", normalized_css)

    # Work on normalized_css whenever comments or escapes could hide dangerous tokens or urls.
    working = normalized_css if (
        STYLE_DANGER.search(normalized_css)
        or CSS_URL_FUNC.search(normalized_css)
        or "</style" in normalized_css.lower()
    ) else text

    def _clean_url(match):
        raw = match.group(1).strip().strip("'\"").strip()
        decoded_raw = _normalize_css_tokens(raw)
        compact = CONTROL_CHARS.sub("", decoded_raw).lower()
        if URL_DANGER.search(compact) or (
            compact.startswith("data:") and not compact.startswith("data:image/")
        ):
            removed.append("css:url")
            return "url('')"
        if _has_credentials(decoded_raw):
            removed.append("css:credential-url")
            return "url('')"
        if not allow_external and EXTERNAL_URL.search(decoded_raw):
            removed.append("css:external-url")
            return "url('')"
        return match.group(0)

    cleaned = CSS_URL_FUNC.sub(_clean_url, working)
    if STYLE_IMPORT_RULE.search(cleaned):
        removed.append("css:import")
        cleaned = STYLE_IMPORT_RULE.sub("", cleaned)
    if STYLE_DANGER.search(cleaned):
        removed.append("css:danger")
        while True:
            updated = STYLE_DANGER.sub("", cleaned)
            if updated == cleaned:
                break
            cleaned = updated
    # Final defense: no raw </style substring can survive into a <style> block.
    if "</style" in cleaned.lower():
        removed.append("css:style-end")
        cleaned = re.sub(r"</\s*style", "", cleaned, flags=re.I)
    return cleaned, removed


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
        cleaned, style_removed = sanitize_css(value, allow_external=self.allow_external)
        for marker in style_removed:
            self.removed.append(marker.replace("css:", "style:", 1))
        return cleaned

    def _sanitize_url(self, value: str, *, attr: str) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        compact = CONTROL_CHARS.sub("", text).lower()
        if URL_DANGER.search(compact):
            self.removed.append("%s:%s" % (attr, text[:60]))
            return ""
        if _has_credentials(text):
            self.removed.append("%s:credential-url" % attr)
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


def script_csp_hash(script_body: str) -> str:
    """Return a CSP ``'sha256-...'`` token for one exact inline script body."""
    digest = hashlib.sha256(str(script_body or "").encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


def csp_meta(
    *,
    allow_external: bool = False,
    script_hashes: Iterable[str] = (),
    allow_unsafe_inline_scripts: bool = False,
) -> str:
    img = "img-src 'self' data:" + (" https:" if allow_external else "")
    media = "media-src 'self' data:" + (" https:" if allow_external else "")
    hashes = [str(h).strip() for h in script_hashes if str(h or "").strip()]
    if allow_unsafe_inline_scripts:
        script_src = "script-src 'unsafe-inline'"
    elif hashes:
        script_src = "script-src " + " ".join(hashes)
    else:
        script_src = "script-src 'none'"
    return (
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        + img + "; style-src 'unsafe-inline' 'self' data:; " + script_src + "; "
        + media + "; font-src 'self' data:; connect-src 'none'; frame-src 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'none'\">"
    )


__all__ = ["ALLOWED_TAGS", "csp_meta", "sanitize_css", "sanitize_html", "script_csp_hash"]
