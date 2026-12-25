"""Frontend rendering compatibility checks for WeChat, HTML and Deck outputs.

Catches format-vs-document mismatches before publication:
- WeChat Official Account (``mp.weixin.qq.com``): strips ``<style>``, ``<script>``,
  CSS custom properties (``var(--...)``), ``position:fixed``, CSS Grid, ``<h1>``,
  and breaks external ``<a href>`` links; mobile screens squash wide tables.
- Standalone HTML report/blog: needs ``viewport`` meta, responsive layout,
  ``@media print``, table scroll wrappers, and no broken local relative images.
- HTML 16:9 Deck: needs ``@page`` / ``@media print`` pagination, stage sizing,
  and responsive image containment.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

from ovo_acceptance.verdicts import aggregate

_HREF_RE = re.compile(r'<a\b[^>]*\bhref=["\']([^"\']+)["\']', re.I)
_IMG_SRC_RE = re.compile(r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']', re.I)
_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.I)
_SVG_TAG_RE = re.compile(r"<svg\b[^>]*>", re.I)
_SVG_PX_WIDTH_RE = re.compile(r'\bwidth\s*=\s*["\']\s*(\d+(?:\.\d+)?)(?:px)?\s*["\']', re.I)


def _finding(code: str, severity: str, detail: str, **extra: Any) -> Dict[str, Any]:
    row: Dict[str, Any] = {"code": code, "severity": severity, "detail": detail}
    row.update(extra)
    return row


def _is_remote_or_data(src: str) -> bool:
    low = str(src or "").strip().lower()
    return low.startswith(("http://", "https://", "data:"))


def audit_wechat_html(html: str, *, base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Audit a WeChat Official Account HTML fragment for editor compatibility."""
    text = str(html or "")
    findings: List[Dict[str, Any]] = []

    if re.search(r"<script\b", text, re.I):
        findings.append(_finding("wechat_script_forbidden", "error", "公众号正文禁止包含 <script> 标签"))
    if re.search(r"<style\b", text, re.I):
        findings.append(_finding("wechat_style_tag_stripped", "error", "公众号编辑器会剥离 <style> 块，所有样式必须内联到元素 style 属性"))
    if re.search(r"<h1\b", text, re.I):
        findings.append(_finding("wechat_h1_duplicate", "warning", "公众号标题由独立标题栏填写，正文不应重复出现 <h1>"))
    if "var(--" in text:
        findings.append(_finding("wechat_css_var_unsupported", "error", "公众号编辑器不支持 CSS 变量 var(--*)，请输出具体十六进制色值"))
    if re.search(r"position\s*:\s*(?:fixed|sticky)", text, re.I):
        findings.append(_finding("wechat_position_unsupported", "error", "公众号正文不支持 position:fixed/sticky"))
    if re.search(r"display\s*:\s*grid\b", text, re.I):
        findings.append(_finding("wechat_grid_unsupported", "error", "公众号移动端对 CSS Grid 兼容性差，请改用块级或横向滚动容器"))

    # External anchors (outside mp.weixin.qq.com) are stripped/broken by WeChat.
    bad_links: List[str] = []
    for match in _HREF_RE.finditer(text):
        href = match.group(1).strip()
        parsed = urlsplit(href)
        if parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() != "mp.weixin.qq.com":
            bad_links.append(href)
    if bad_links:
        findings.append(_finding(
            "wechat_external_anchor", "error",
            "正文有 %d 处外部 <a href> 链接会被公众号屏蔽；请转为脚标文字并在文末展示纯文本 URL" % len(bad_links),
            links=bad_links[:5],
        ))

    # Tables must sit inside a horizontal scroll wrapper for 375px mobile screens.
    if re.search(r"<table\b", text, re.I) and not re.search(r"overflow-x\s*:\s*auto", text, re.I):
        findings.append(_finding(
            "wechat_table_unwrapped", "warning",
            "公众号表格未包裹 overflow-x:auto 容器，手机端多列表格易挤压折行",
        ))

    # Lists: WeChat resets native markers; explicit list-style-type or a manual
    # prefix must survive the paste.
    uls = re.findall(r"<ul\b([^>]*)>", text, re.I)
    ols = re.findall(r"<ol\b([^>]*)>", text, re.I)
    li_first = re.findall(r"<li\b[^>]*>(.{0,20})", text, re.I | re.S)
    manual_marker = any(
        re.match(r"\s*(?:•|\d+[.、])", re.sub(r"<[^>]+>", "", item))
        for item in li_first
    )
    inline_list_style = any("list-style" in attrs for attrs in uls + ols)
    if (uls or ols) and not (manual_marker or inline_list_style):
        findings.append(_finding(
            "wechat_list_marker_missing", "warning",
            "列表未写入内联 list-style-type 或手动项目符号；公众号正文会重置列表符号",
        ))

    # The editor structure checker reads the table/pre node itself, not only
    # its scroll wrapper; both need data-ignore-width.
    if re.search(r"<table\b", text, re.I) and not re.search(
            r"<table\b[^>]*data-ignore-width", text, re.I):
        findings.append(_finding(
            "wechat_table_ignore_width_missing", "warning",
            "表格缺少 data-ignore-width，公众号宽度检查可能把整篇判为超宽",
        ))
    if re.search(r"<pre\b", text, re.I) and not re.search(
            r"<pre\b[^>]*data-ignore-width", text, re.I):
        findings.append(_finding(
            "wechat_code_ignore_width_missing", "warning",
            "代码块缺少 data-ignore-width，窄屏会被判溢出",
        ))

    # WeChat paints its own grey bar on blockquote; the renderer should replace it.
    if re.search(r"<blockquote\b", text, re.I):
        findings.append(_finding(
            "wechat_blockquote_double_bar", "warning",
            "blockquote 会与公众号自带灰色竖条重叠；应转为 section",
        ))

    # SMIL is paused or stripped by the reader in tested clients.
    if re.search(r"<animate\b", text, re.I) or 'begin="click"' in text:
        findings.append(_finding(
            "wechat_smil_paused", "warning",
            "SMIL 动画在微信阅读页可能被暂停/剥离；动图用 GIF/WebP，真实点击交互用 H5/小程序",
        ))

    # Inline SVGs must not hardcode pixel widths that overflow 677px/375px columns.
    overflow_svgs = 0
    for svg_tag in _SVG_TAG_RE.findall(text):
        wm = _SVG_PX_WIDTH_RE.search(svg_tag)
        has_responsive_style = bool(re.search(r"(?:max-)?width\s*:\s*100%", svg_tag, re.I))
        if wm:
            px_w = float(wm.group(1))
            if px_w > 677 or not has_responsive_style:
                overflow_svgs += 1
        elif not has_responsive_style and not re.search(r'\bwidth\s*=\s*["\']100%["\']', svg_tag, re.I):
            overflow_svgs += 1
    if overflow_svgs:
        findings.append(_finding(
            "wechat_svg_overflow_risk", "warning",
            "有 %d 张内联 SVG 使用固定像素宽度或缺少 100%% 响应式约束，公众号预览与手机端易向右溢出；请保留 viewBox 并改用 width=\"100%%\" 与 max-width:100%%;height:auto"
            % overflow_svgs,
        ))

    # Images should constrain width for mobile and warn on local un-uploaded paths.
    local_imgs: List[str] = []
    unconstrained_imgs = 0
    for tag in _IMG_TAG_RE.findall(text):
        if not re.search(r"(?:max-)?width\s*:\s*100%", tag, re.I):
            unconstrained_imgs += 1
        m = _IMG_SRC_RE.search(tag)
        if m and not _is_remote_or_data(m.group(1)):
            local_imgs.append(m.group(1))
    if unconstrained_imgs:
        findings.append(_finding(
            "wechat_img_unconstrained", "warning",
            "有 %d 张图片缺少 width/max-width:100%% 内联约束，手机端可能溢出" % unconstrained_imgs,
        ))
    if local_imgs:
        findings.append(_finding(
            "wechat_local_image_notice", "warning",
            "有 %d 张本地路径图片（%s），粘贴进公众号编辑器后需上传或改用图床/内联预览"
            % (len(local_imgs), "、".join(local_imgs[:3])),
            images=local_imgs[:5],
        ))

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    return {
        "format": "wechat",
        "ok": not errors,
        "verdict": aggregate(errors=len(errors), warnings=len(warnings)),
        "counts": {"error": len(errors), "warning": len(warnings)},
        "findings": findings,
    }


def audit_article_html(html: str, *, base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Audit standalone HTML article/report for responsive & print readiness."""
    text = str(html or "")
    findings: List[Dict[str, Any]] = []

    if "<!doctype html" not in text.lower():
        findings.append(_finding("html_missing_doctype", "error", "缺少 <!doctype html> 声明，浏览器可能进入怪异模式"))
    if not re.search(r'<meta[^>]+name=["\']viewport["\']', text, re.I):
        findings.append(_finding("html_missing_viewport", "error", "缺少 viewport meta，移动端缩放与排版会错乱"))
    if "@media print" not in text:
        findings.append(_finding("html_missing_print_css", "warning", "缺少 @media print 样式，导出 PDF 时可能带上侧边栏或控件"))
    if re.search(r"<table\b", text, re.I) and "ov-table-wrap" not in text and "overflow" not in text:
        findings.append(_finding("html_table_overflow_risk", "warning", "表格缺少横向滚动保护，窄屏可能撑破版面"))

    missing_local: List[str] = []
    for match in _IMG_SRC_RE.finditer(text):
        src = match.group(1).strip()
        if not _is_remote_or_data(src) and base_dir is not None:
            candidate = (base_dir / src).resolve()
            if not candidate.is_file():
                missing_local.append(src)
    if missing_local:
        findings.append(_finding(
            "html_broken_local_image", "error",
            "有 %d 张本地图片路径不存在：%s" % (len(missing_local), "、".join(missing_local[:4])),
            images=missing_local[:5],
        ))

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    return {
        "format": "html",
        "ok": not errors,
        "verdict": aggregate(errors=len(errors), warnings=len(warnings)),
        "counts": {"error": len(errors), "warning": len(warnings)},
        "findings": findings,
    }


def audit_deck_html(html: str, *, base_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Audit 16:9 HTML deck shell for stage scaling, print pagination and media safety."""
    text = str(html or "")
    findings: List[Dict[str, Any]] = []

    if "<!doctype html" not in text.lower():
        findings.append(_finding("deck_missing_doctype", "error", "Deck HTML 缺少 <!doctype html>"))
    if "@media print" not in text:
        findings.append(_finding("deck_missing_print_css", "error", "Deck 缺少 @media print 规则，打印/导出 PDF 会断页错乱"))
    if not re.search(r"page-break-after|break-after", text):
        findings.append(_finding("deck_missing_page_break", "warning", "Deck 打印规则缺少 page-break-after/break-after，导出 PDF 可能多页粘连"))
    if not re.search(r"class=[\"'][^\"']*\bslide\b", text):
        findings.append(_finding("deck_missing_slide_nodes", "error", "未检测到 .slide 页面容器"))

    missing_local: List[str] = []
    for match in _IMG_SRC_RE.finditer(text):
        src = match.group(1).strip()
        if not _is_remote_or_data(src) and base_dir is not None:
            if not (base_dir / src).resolve().is_file():
                missing_local.append(src)
    if missing_local:
        findings.append(_finding(
            "deck_broken_local_image", "error",
            "Deck 中有 %d 张本地图片不存在：%s" % (len(missing_local), "、".join(missing_local[:4])),
            images=missing_local[:5],
        ))

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    return {
        "format": "deck",
        "ok": not errors,
        "verdict": aggregate(errors=len(errors), warnings=len(warnings)),
        "counts": {"error": len(errors), "warning": len(warnings)},
        "findings": findings,
    }


def audit_html_file(path: str, fmt: str = "html") -> Dict[str, Any]:
    target = Path(path).expanduser().resolve()
    content = target.read_text(encoding="utf-8")
    if fmt == "wechat":
        return audit_wechat_html(content, base_dir=target.parent)
    if fmt == "deck":
        return audit_deck_html(content, base_dir=target.parent)
    return audit_article_html(content, base_dir=target.parent)
