"""Universal HTML and PPTX deck inspector, Chrome measurer and PDF/PNG exporter.

Lets Folovo and ``ovo_content`` audit any existing ``.pptx`` or ``.html`` deck
directly — without requiring a full article project workflow or custom per-deck
scripts — and always emits schema-valid ``ovo.deck-review/1`` documents.
"""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import deck, deck_hygiene

_EMU_PER_PT = 12700.0
_NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}

_UNIVERSAL_PROBE_JS = r"""
<script>
(function(){
  function runProbe(){
    var slides = [].slice.call(document.querySelectorAll('section.slide, .slide'));
    if(!slides.length){
      slides = [].slice.call(document.querySelectorAll('section'));
    }
    var out = [];
    slides.forEach(function(slide, idx){
      var prevDisp = slide.style.display;
      var prevPos = slide.style.position;
      var hadActiveAttr = slide.hasAttribute('data-active');
      var prevActiveAttr = slide.getAttribute('data-active');
      var hadActiveCls = slide.classList.contains('active');
      slide.setAttribute('data-active', 'true');
      slide.classList.add('active');
      var cs0 = getComputedStyle(slide);
      if(cs0.display === 'none'){
        var useFlex = (cs0.flexDirection && cs0.flexDirection !== 'row') || cs0.gridTemplateColumns === 'none' && (cs0.justifyContent !== 'normal' || cs0.alignItems !== 'normal');
        slide.style.display = (cs0.gridTemplateColumns && cs0.gridTemplateColumns !== 'none') ? 'grid' : (useFlex ? 'flex' : 'block');
      }
      if(getComputedStyle(slide).position === 'static'){ slide.style.position = 'relative'; }
      var sr = slide.getBoundingClientRect();
      var W = sr.width || 1600, H = sr.height || 900;
      var titleEl = slide.querySelector('h1, .s-h1, .slide-title, [data-role="title"]');
      var titleText = titleEl ? (titleEl.innerText || '').replace(/\s+/g, ' ').trim() : '';
      var titleFs = titleEl ? Math.round(parseFloat(getComputedStyle(titleEl).fontSize) || 0) : null;

      var clone = slide.cloneNode(true);
      clone.querySelectorAll('script, style, .s-head, .s-foot, .chrome-top, .chrome-bottom, footer, .footer, .deck-counter, svg text').forEach(function(n){ n.remove(); });
      var visibleText = (clone.innerText || clone.textContent || '').replace(/\s+/g, ' ').trim();
      var textChars = visibleText.replace(/\s+/g, '').length;

      var fontPairs = [];
      var blocks = [];
      var minTop = Infinity, minLeft = Infinity, maxBottom = -Infinity, maxRight = -Infinity;
      var all = slide.querySelectorAll('*');
      var elems = [];
      for(var i=0;i<all.length;i++){
        var el = all[i];
        if(el.closest('script, style, .deck-counter, .grid-bg')){ continue; }
        var st = getComputedStyle(el);
        if(st.display === 'none' || st.visibility === 'hidden'){ continue; }
        var r = el.getBoundingClientRect();
        if(r.width <= 1 || r.height <= 1){ continue; }
        var tagLow = (el.tagName || '').toLowerCase();
        var inSvg = !!(el.closest && el.closest('svg') && tagLow !== 'svg');
        if(inSvg){ continue; }
        var hasDirectText = false;
        for(var n=el.firstChild; n; n=n.nextSibling){
          if(n.nodeType === 3 && n.textContent.trim()){ hasDirectText = true; break; }
        }
        var isChrome = !!el.closest('.s-head, .s-foot, .chrome-top, .chrome-bottom, footer, .footer');
        var isMedia = (tagLow==='img'||tagLow==='svg'||tagLow==='canvas'||tagLow==='video');
        if(!isChrome && (hasDirectText || isMedia)){
          minTop = Math.min(minTop, r.top - sr.top);
          minLeft = Math.min(minLeft, r.left - sr.left);
          maxBottom = Math.max(maxBottom, r.bottom - sr.top);
          maxRight = Math.max(maxRight, r.right - sr.left);
        }
        if(hasDirectText && !isChrome){
          var ch = (el.innerText || el.textContent || '').replace(/\s+/g, '').length;
          var fs = parseFloat(st.fontSize) || 0;
          if(ch > 0 && fs > 0){ fontPairs.push([fs, ch, el === titleEl]); }
        }
        if(hasDirectText && blocks.length < 60 && st.display !== 'inline' && st.display !== 'contents'){
          var role = 'text';
          if(el.closest('.s-foot, .chrome-bottom, footer, .footer')){ role = 'footer'; }
          else if(el.closest('.s-head, .chrome-top')){ role = 'chrome'; }
          else if(el === titleEl){ role = 'title'; }
          var parentIdx = -1;
          for(var p=el.parentElement; p; p=p.parentElement){
            var at = elems.indexOf(p);
            if(at >= 0){ parentIdx = at; break; }
          }
          elems.push(el);
          blocks.push({
            role: role,
            text: (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60),
            font: Math.round(parseFloat(st.fontSize) || 0) || null,
            parent: parentIdx,
            rect: {
              x: +((r.left - sr.left) / W).toFixed(4),
              y: +((r.top - sr.top) / H).toFixed(4),
              w: +(r.width / W).toFixed(4),
              h: +(r.height / H).toFixed(4)
            }
          });
        }
      }
      var bodyPairs = fontPairs.filter(function(p){ return !p[2]; });
      if(!bodyPairs.length){ bodyPairs = fontPairs; }
      bodyPairs.sort(function(a,b){ return a[0] - b[0]; });
      var totalCh = bodyPairs.reduce(function(s,p){ return s + p[1]; }, 0);
      var medFs = null, minFs = null;
      if(totalCh > 0){
        minFs = Math.round(bodyPairs[0][0]);
        var acc = 0;
        for(var k=0;k<bodyPairs.length;k++){
          acc += bodyPairs[k][1];
          if(acc >= totalCh / 2){ medFs = Math.round(bodyPairs[k][0]); break; }
        }
      }
      var footer = slide.querySelector('.s-foot, .chrome-bottom, footer, .footer');
      var footerTop = null;
      if(footer){
        var fr = footer.getBoundingClientRect();
        var fOff = fr.top - sr.top;
        if(fOff > H * 0.6 && fOff <= H){ footerTop = +(fOff / H).toFixed(3); }
      }
      var broken = 0;
      slide.querySelectorAll('img').forEach(function(img){
        if(img.complete && img.naturalWidth === 0){ broken += 1; }
      });
      var hasVisual = !!slide.querySelector('img, svg, canvas, video, table');
      // Measure both intra-card mid-gap AND trailing bottom void (stretched half-empty cards).
      var maxCardGap = 0, maxTrailingVoid = 0;
      var cardCandidates = [];
      for(var ci=0; ci<all.length; ci++){
        var cel = all[ci];
        if(cel.closest('script, style, .s-head, .s-foot, .chrome-top, .chrome-bottom, footer, .footer, .deck-counter')){ continue; }
        var cst = getComputedStyle(cel);
        if(cst.display==='none'||cst.visibility==='hidden'){ continue; }
        var cr = cel.getBoundingClientRect();
        if(cr.width < 160 || cr.height < 160 || cr.width > W * 0.92){ continue; }
        var filled = cst.backgroundColor && cst.backgroundColor !== 'rgba(0, 0, 0, 0)' && cst.backgroundColor !== 'transparent';
        var bCount = 0;
        ['Top','Right','Bottom','Left'].forEach(function(side){ if(parseFloat(cst['border'+side+'Width'])){ bCount += 1; } });
        if(bCount < 2 && !filled){ continue; }
        cardCandidates.push({el: cel, rect: cr});
      }
      var deepestCards = cardCandidates.filter(function(c){
        return !cardCandidates.some(function(o){ return o !== c && c.el.contains(o.el); });
      });
      deepestCards.forEach(function(c){
        var bands = [];
        var kids = c.el.querySelectorAll('*');
        for(var ki=0; ki<kids.length; ki++){
          var kel = kids[ki];
          var kst = getComputedStyle(kel);
          if(kst.display==='none'||kst.visibility==='hidden'){ continue; }
          var kr = kel.getBoundingClientRect();
          if(kr.width<=1||kr.height<=1){ continue; }
          var hasT = false;
          for(var kn=kel.firstChild; kn; kn=kn.nextSibling){ if(kn.nodeType===3 && kn.textContent.trim()){ hasT=true; break; } }
          var isM = (kel.tagName==='IMG'||kel.tagName==='SVG'||kel.tagName==='CANVAS'||kel.tagName==='VIDEO'||kel.tagName==='TABLE');
          if(hasT || isM){ bands.push([kr.top - c.rect.top, kr.bottom - c.rect.top]); }
        }
        if(!bands.length){ return; }
        bands.sort(function(a,b){ return a[0]-b[0]; });
        var gap = 0, end = bands[0][1];
        for(var bi=1; bi<bands.length; bi++){
          if(bands[bi][0] > end){ gap = Math.max(gap, bands[bi][0] - end); }
          end = Math.max(end, bands[bi][1]);
        }
        maxCardGap = Math.max(maxCardGap, gap / (c.rect.height || 1));
        var padBot = parseFloat(getComputedStyle(c.el).paddingBottom) || 0;
        var trailing = Math.max(0, c.rect.height - end - padBot);
        maxTrailingVoid = Math.max(maxTrailingVoid, trailing / (c.rect.height || 1));
      });
      var declaredTheme = (slide.getAttribute('data-theme') || '').toLowerCase();
      var theme = (declaredTheme === 'light' || declaredTheme === 'dark') ? declaredTheme : null;
      if(!theme){
        var bg = getComputedStyle(slide).backgroundColor || '';
        var m = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(bg);
        if(m){ theme = (0.2126*+m[1]+0.7152*+m[2]+0.0722*+m[3]) > 140 ? 'light' : 'dark'; }
      }
      var marked = slide.querySelectorAll('[data-deck-item]').length;
      var items = marked >= 2 ? marked : null;
      var geom = (isFinite(minTop) && isFinite(maxBottom)) ? {
        x: +(minLeft / W).toFixed(3),
        y: +(minTop / H).toFixed(3),
        w: +((maxRight - minLeft) / W).toFixed(3),
        h: +((maxBottom - minTop) / H).toFixed(3)
      } : null;
      var overflowed = (slide.scrollHeight > slide.clientHeight + 2) || (slide.scrollWidth > slide.clientWidth + 2);
      slide.style.display = prevDisp;
      slide.style.position = prevPos;
      if(hadActiveAttr){ slide.setAttribute('data-active', prevActiveAttr); } else { slide.removeAttribute('data-active'); }
      if(!hadActiveCls){ slide.classList.remove('active'); }
      out.push({
        index: Number(slide.getAttribute('data-index') || (idx + 1)),
        label: (slide.getAttribute('data-page-label') || slide.getAttribute('data-label') || String(idx + 1)).trim().slice(0, 12),
        track: (slide.getAttribute('data-track') || '').trim(),
        role: (slide.getAttribute('data-role') || (idx === 0 ? 'cover' : 'argument')).trim(),
        theme: theme,
        title: titleText.slice(0, 120),
        text: visibleText.slice(0, 1200),
        text_chars: textChars,
        title_font_px: titleFs || null,
        body_font_px: medFs,
        min_font_px: minFs,
        overflow: overflowed,
        geometry: geom,
        footer_top: footerTop,
        items: items,
        broken_media: broken,
        has_visual: hasVisual,
        card_gap: +maxCardGap.toFixed(2),
        card_trailing_void: +maxTrailingVoid.toFixed(2),
        blocks: blocks
      });
    });
    var pre = document.createElement('pre');
    pre.id = '__OVO_DECK_PROBE__';
    pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  window.addEventListener('load', function(){
    if(document.fonts && document.fonts.ready){ document.fonts.ready.then(runProbe); }
    else { runProbe(); }
  });
})();
</script>
"""


def find_chrome(explicit: str = "") -> str:
    candidates = [
        explicit,
        os.environ.get("FOLOVO_CHROME") or "",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chrome") or "",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise FileNotFoundError("找不到 Chrome/Chromium；请通过 FOLOVO_CHROME 或 --chrome 指定")


def _parse_native_layout(dom: str) -> Optional[List[Dict[str, Any]]]:
    match = re.search(r'data-deck-layout="([^"]*)"', dom or "")
    if not match:
        return None
    raw = html_lib.unescape(match.group(1))
    try:
        rows = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(rows, list) or not rows:
        return None
    return [row for row in rows if isinstance(row, dict)]


def measure_html_universal(html_path: str, *, chrome: str = "", timeout: int = 60) -> Dict[str, Any]:
    """Measure any HTML slide deck in headless Chrome (native or injected probe)."""
    path = Path(html_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("HTML 文件不存在：%s" % path)
    html_text = path.read_text(encoding="utf-8")
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    browser = find_chrome(chrome)

    # Inject universal probe into a sibling temp file so relative image URLs still resolve.
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", suffix=".html", prefix=".ovo_probe_", dir=str(path.parent),
            delete=False, encoding="utf-8",
        ) as handle:
            patched = html_text.replace("</body>", _UNIVERSAL_PROBE_JS + "</body>") if "</body>" in html_text else (html_text + _UNIVERSAL_PROBE_JS)
            handle.write(patched)
            tmp_path = Path(handle.name)
        cmd = [
            browser, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--window-size=1600,900", "--hide-scrollbars",
            "--virtual-time-budget=3500", "--dump-dom", tmp_path.as_uri(),
        ]
        completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if completed.returncode != 0:
            raise RuntimeError("headless Chrome 测量失败：%s" % (completed.stderr or completed.stdout)[-600:])
        dom = completed.stdout
        native_rows = _parse_native_layout(dom)
        probe_match = re.search(r'<pre id="__OVO_DECK_PROBE__">(.*?)</pre>', dom, re.S)
        probe_rows: List[Dict[str, Any]] = json.loads(html_lib.unescape(probe_match.group(1))) if probe_match else []
        if not probe_rows and not native_rows:
            raise ValueError("未在 HTML 中检测到可测量的幻灯片页面（.slide / section）")
        # Merge native Folovo metrics (card_gap, regions, empty_blocks) with universal probe fields.
        native_by_idx = {int(r.get("index")): r for r in (native_rows or []) if r.get("index") is not None}
        merged: List[Dict[str, Any]] = []
        base_rows = probe_rows if probe_rows else (native_rows or [])
        for pos, row in enumerate(base_rows, start=1):
            idx = int(row.get("index") or pos)
            item = dict(row)
            native = native_by_idx.get(idx)
            if native:
                for key in ("card_gap", "empty_blocks", "regions", "items", "footer_top"):
                    if item.get(key) is None and native.get(key) is not None:
                        item[key] = native[key]
                if item.get("geometry") is None and native.get("top") is not None:
                    item["geometry"] = {
                        "x": native.get("left"), "y": native.get("top"),
                        "w": round(float(native.get("right") or 0) - float(native.get("left") or 0), 3),
                        "h": round(float(native.get("bottom") or 0) - float(native.get("top") or 0), 3),
                    }
            merged.append(item)
        return {
            "html": str(path),
            "html_sha256": digest,
            "probe_mode": "native+probe" if native_rows else "universal_probe",
            "pages": merged,
        }
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _normalize_role(raw: str, index: int, title: str, text_chars: int, has_chart: bool = False) -> str:
    role = str(raw or "").strip().lower()
    if role in deck.ROLES:
        return role
    if index == 1:
        return "cover"
    if any(title.startswith(h) for h in ("附录", "Appendix", "证据边界", "边界")):
        return "appendix"
    if text_chars <= 45 and not has_chart:
        return "section"
    if any(k in title for k in ("决议", "签批", "支持", "下一步", "试点")):
        return "decision"
    if has_chart:
        return "chart"
    return "argument"


def inspect_html(html_path: str, *, mode: str = "creative",
                 redline: Optional[Sequence[str]] = None,
                 chrome: str = "", timeout: int = 60) -> Dict[str, Any]:
    """Measure an HTML deck and build a schema-valid ``ovo.deck-review/1`` doc."""
    path = Path(html_path).expanduser().resolve()
    raw_html = path.read_text(encoding="utf-8")
    meta_match = re.search(
        r'<script[^>]*id="ovo-deck-metadata"[^>]*>(.*?)</script>',
        raw_html,
        re.S,
    )
    deck_meta: Dict[str, Any] = {}
    if meta_match:
        try:
            loaded = json.loads(meta_match.group(1))
            if isinstance(loaded, dict):
                deck_meta = loaded
        except ValueError:
            deck_meta = {}
    meta_pages = deck_meta.get("pages") if isinstance(deck_meta.get("pages"), list) else []

    measured = measure_html_universal(str(path), chrome=chrome, timeout=timeout)
    pages: List[Dict[str, Any]] = []
    for pos, row in enumerate(measured["pages"], start=1):
        idx = int(row.get("index") or pos)
        title = str(row.get("title") or "").strip()
        text_chars = int(row.get("text_chars") or 0)
        pmeta = meta_pages[pos - 1] if pos - 1 < len(meta_pages) and isinstance(meta_pages[pos - 1], dict) else {}
        role = _normalize_role(str(pmeta.get("role") or row.get("role") or ""), idx, title, text_chars)
        page: Dict[str, Any] = {
            "index": idx,
            "label": str(row.get("label") or idx),
            "role": role,
            "title": title,
            "claim": str(pmeta.get("claim") or title),
            "text": str(row.get("text") or ""),
            "text_chars": text_chars,
            "has_visual": bool(row.get("has_visual")),
            "overflow": bool(row.get("overflow")),
            "broken_media": int(row.get("broken_media") or 0),
        }
        for mkey in ("notes", "metrics", "covers"):
            if pmeta.get(mkey) is not None:
                page[mkey] = pmeta[mkey]
        if row.get("theme") in deck.THEMES:
            page["theme"] = row["theme"]
        if row.get("track"):
            page["track"] = str(row["track"])
        for key in ("body_font_px", "title_font_px", "items",
                    "footer_top", "card_gap", "card_trailing_void", "empty_blocks", "geometry", "regions", "blocks"):
            if row.get(key) is not None:
                page[key] = row[key]
        pages.append(page)
    doc: Dict[str, Any] = {
        "schema": deck.SCHEMA,
        "mode": mode if mode in ("brief", "creative") else "creative",
        "title": path.stem,
        "html_sha256": measured["html_sha256"],
        "canvas": {"width": 1600, "height": 900},
        "type_scale": {"body": 18, "title": 34},
        "pages": pages,
    }
    if deck_meta.get("spine"):
        doc["spine"] = deck_meta["spine"]
    if deck_meta.get("narrative"):
        doc["narrative"] = deck_meta["narrative"]
    for mkey in ("rhythm", "themes_used", "visual_kinds", "page_routes"):
        if deck_meta.get(mkey) is not None:
            doc[mkey] = deck_meta[mkey]
    if redline:
        doc["redline"] = list(redline)
    review = deck.review(doc)
    raw_leaks = deck_hygiene.redline_audit(raw_html, redline or []) if redline else []
    if raw_leaks and not any(f.get("code") == "redline_leak" for f in review.get("findings") or []):
        # Catch leaks hidden inside HTML comments or attributes not in visible slide text.
        review["findings"].append({
            "id": "redline_leak@html#raw",
            "code": "redline_leak",
            "severity": "error",
            "detail": "HTML 源码（含注释或属性）命中 %d 项保密红线词：%s"
            % (len(raw_leaks), "、".join(h["keyword"] for h in raw_leaks[:6])),
            "hits": raw_leaks[:10],
        })
        review["counts"]["error"] = int(review["counts"].get("error") or 0) + 1
        review["verdict"] = "FAIL"
        review["ok"] = False
    return {
        "source": str(path),
        "kind": "html",
        "sha256": measured["html_sha256"],
        "probe_mode": measured["probe_mode"],
        "document": doc,
        "review": review,
        "redline_raw_hits": raw_leaks,
    }


def _pptx_slide_order(zf: zipfile.ZipFile) -> Tuple[List[str], float, float]:
    """Return ordered slide XML paths and slide width/height in points."""
    width_pt, height_pt = 960.0, 540.0
    slide_paths: List[str] = []
    if "ppt/presentation.xml" in zf.namelist():
        pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
        sld_sz = pres_root.find("p:sldSz", _NS)
        if sld_sz is not None:
            try:
                width_pt = float(sld_sz.attrib.get("cx", 0)) / _EMU_PER_PT or width_pt
                height_pt = float(sld_sz.attrib.get("cy", 0)) / _EMU_PER_PT or height_pt
            except ValueError:
                pass
        rels: Dict[str, str] = {}
        if "ppt/_rels/presentation.xml.rels" in zf.namelist():
            rel_root = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
            for rel in rel_root.findall("rel:Relationship", _NS):
                rid = rel.attrib.get("Id") or ""
                target = (rel.attrib.get("Target") or "").lstrip("/")
                if target.startswith("slides/"):
                    target = "ppt/" + target
                rels[rid] = target
        for sld_id in pres_root.findall(".//p:sldIdLst/p:sldId", _NS):
            rid = sld_id.attrib.get("{%s}id" % _NS["r"]) or ""
            target = rels.get(rid)
            if target and target in zf.namelist():
                slide_paths.append(target)
    if not slide_paths:
        slide_paths = sorted(
            (n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)),
        )
    return slide_paths, width_pt, height_pt


def _pptx_notes_text(zf: zipfile.ZipFile, slide_path: str) -> str:
    stem = Path(slide_path).name
    rels_path = "ppt/slides/_rels/%s.rels" % stem
    if rels_path not in zf.namelist():
        return ""
    rel_root = ET.fromstring(zf.read(rels_path))
    for rel in rel_root.findall("rel:Relationship", _NS):
        rtype = rel.attrib.get("Type") or ""
        if "notesSlide" not in rtype:
            continue
        target = rel.attrib.get("Target") or ""
        norm = str(Path("ppt/slides", target)).replace("\\", "/")
        parts = []
        for seg in norm.split("/"):
            if seg == "..":
                if parts:
                    parts.pop()
            elif seg and seg != ".":
                parts.append(seg)
        resolved = "/".join(parts)
        if resolved in zf.namelist():
            root = ET.fromstring(zf.read(resolved))
            chunks = [t.text.strip() for t in root.findall(".//a:t", _NS) if t.text and t.text.strip()]
            return " ".join(chunks)
    return ""


def inspect_pptx(pptx_path: str, *, redline: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Inspect any ``.pptx`` file using pure stdlib XML parsing and run ``ovo.deck-review/1``."""
    path = Path(pptx_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("PPTX 文件不存在：%s" % path)
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    pages: List[Dict[str, Any]] = []
    all_text_chunks: List[str] = []

    with zipfile.ZipFile(str(path), "r") as zf:
        slide_paths, width_pt, _height_pt = _pptx_slide_order(zf)
        scale = 1600.0 / max(width_pt, 1.0)
        for index, spath in enumerate(slide_paths, start=1):
            root = ET.fromstring(zf.read(spath))
            title = ""
            best_title_sz = 0.0
            texts: List[str] = []
            font_samples: List[Tuple[float, int]] = []
            shape_count = 0

            for sp in root.findall(".//p:sp", _NS):
                ph = sp.find(".//p:nvPr/p:ph", _NS)
                ph_type = ph.attrib.get("type", "") if ph is not None else ""
                sp_runs: List[str] = []
                sp_max_sz = 0.0
                for run in sp.findall(".//a:r", _NS):
                    t_el = run.find("a:t", _NS)
                    val = (t_el.text or "").strip() if t_el is not None else ""
                    if not val:
                        continue
                    sp_runs.append(val)
                    rpr = run.find("a:rPr", _NS)
                    if rpr is not None and "sz" in rpr.attrib:
                        try:
                            pt = float(rpr.attrib["sz"]) / 100.0
                            sp_max_sz = max(sp_max_sz, pt)
                            font_samples.append((pt, len(re.sub(r"\s+", "", val))))
                        except ValueError:
                            pass
                sp_text = " ".join(sp_runs).strip()
                if not sp_text:
                    continue
                shape_count += 1
                texts.append(sp_text)
                if ph_type in ("title", "ctrTitle") and not title:
                    title = sp_text
                    best_title_sz = sp_max_sz or best_title_sz
                elif sp_max_sz > best_title_sz and len(sp_text) <= 90:
                    best_title_sz = sp_max_sz
                    if not title:
                        title = sp_text

            # Also collect table cell text and font sizes.
            tables = root.findall(".//a:tbl", _NS)
            for tbl in tables:
                for run in tbl.findall(".//a:r", _NS):
                    t_el = run.find("a:t", _NS)
                    val = (t_el.text or "").strip() if t_el is not None else ""
                    if not val:
                        continue
                    texts.append(val)
                    rpr = run.find("a:rPr", _NS)
                    if rpr is not None and "sz" in rpr.attrib:
                        try:
                            font_samples.append((float(rpr.attrib["sz"]) / 100.0, len(re.sub(r"\s+", "", val))))
                        except ValueError:
                            pass

            if not title and texts:
                title = texts[0]
            full_text = "\n".join(texts)
            all_text_chunks.append(full_text)
            text_chars = len(re.sub(r"\s+", "", full_text))
            has_pic = bool(root.findall(".//p:pic", _NS))
            has_chart = "chart" in zf.read(spath).decode("utf-8", errors="ignore").lower()
            has_table = bool(tables)
            has_visual = has_pic or has_chart or has_table

            body_px = None
            min_px = None
            if font_samples:
                font_samples.sort(key=lambda item: item[0])
                total_w = sum(w for _, w in font_samples)
                min_px = max(1, int(round(font_samples[0][0] * scale)))
                acc = 0
                for pt, weight in font_samples:
                    acc += weight
                    if acc >= total_w / 2.0:
                        body_px = max(1, int(round(pt * scale)))
                        break
            title_px = max(1, int(round(best_title_sz * scale))) if best_title_sz > 0 else None
            notes = _pptx_notes_text(zf, spath)
            role = _normalize_role("", index, title, text_chars, has_chart=has_chart)

            page: Dict[str, Any] = {
                "index": index,
                "label": str(index),
                "role": role,
                "title": title[:120],
                "claim": title[:200],
                "text": full_text[:1600],
                "text_chars": text_chars,
                "has_visual": has_visual,
                "notes": notes[:400],
            }
            if body_px is not None:
                page["body_font_px"] = body_px
            if title_px is not None:
                page["title_font_px"] = title_px
            pages.append(page)

    doc: Dict[str, Any] = {
        "schema": deck.SCHEMA,
        "mode": "brief",
        "title": path.stem,
        "canvas": {"width": 1600, "height": 900},
        "type_scale": {"body": 18, "title": 34},
        "pages": pages,
    }
    if redline:
        doc["redline"] = list(redline)
    review = deck.review(doc)
    raw_leaks = deck_hygiene.redline_audit("\n".join(all_text_chunks), redline or []) if redline else []
    return {
        "source": str(path),
        "kind": "pptx",
        "sha256": digest,
        "slide_count": len(pages),
        "document": doc,
        "review": review,
        "redline_raw_hits": raw_leaks,
    }


def export_html_pdf(html_path: str, pdf_out: str, *, chrome: str = "", timeout: int = 60) -> Dict[str, Any]:
    """Export an HTML deck to 16:9 vector PDF via headless Chrome."""
    src = Path(html_path).expanduser().resolve()
    dst = Path(pdf_out).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError("HTML 文件不存在：%s" % src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    browser = find_chrome(chrome)
    cmd = [
        browser, "--headless=new", "--disable-gpu", "--no-sandbox",
        "--no-pdf-header-footer", "--print-to-pdf-no-header",
        f"--print-to-pdf={dst}", src.as_uri(),
    ]
    completed = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if completed.returncode != 0 or not dst.is_file():
        raise RuntimeError("PDF 导出失败：%s" % (completed.stderr or completed.stdout)[-600:])
    raw = dst.read_bytes()
    pages = len(re.findall(rb"/Type\s*/Page(?!s)\b", raw))
    return {
        "pdf": str(dst),
        "pages": pages,
        "bytes": len(raw),
        "sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
    }


def render_html_pngs(html_path: str, out_dir: str, slide_count: int, *,
                     chrome: str = "", width: int = 1600, height: int = 900,
                     timeout: int = 120) -> List[str]:
    """Render per-slide PNG screenshots (cleaning stale slide_*.png first).

    Automatically isolates individual ``.slide`` elements when the target HTML
    does not natively handle ``?slide=N`` query navigation.
    """
    src = Path(html_path).expanduser().resolve()
    target = Path(out_dir).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError("HTML 文件不存在：%s" % src)
    target.mkdir(parents=True, exist_ok=True)
    for stale in target.glob("slide_*.png"):
        stale.unlink()
    browser = find_chrome(chrome)
    raw_html = src.read_text(encoding="utf-8")
    handles_query = "params.get('slide')" in raw_html or 'params.get("slide")' in raw_html
    tmp_path: Optional[Path] = None
    render_src = src
    if not handles_query:
        isolator = (
            "<script>(function(){var q=parseInt(new URLSearchParams(location.search).get('slide')||'',10);"
            "if(!q)return;var ss=[].slice.call(document.querySelectorAll('section.slide,.slide'));"
            "ss.forEach(function(s,i){s.style.display=(i===q-1)?'flex':'none';if(i===q-1){"
            "s.style.position='fixed';s.style.inset='0';s.style.margin='0';s.style.boxShadow='none';}});"
            "document.querySelectorAll('.deck-counter,.deck-track-bar,.nav,.hud').forEach(function(n){n.style.display='none';});"
            "})();</script>"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".html", prefix=".ovo_png_", dir=str(src.parent),
            delete=False, encoding="utf-8",
        ) as handle:
            patched = raw_html.replace("</body>", isolator + "</body>") if "</body>" in raw_html else (raw_html + isolator)
            handle.write(patched)
            tmp_path = Path(handle.name)
            render_src = tmp_path
    written: List[str] = []
    try:
        for idx in range(1, max(0, int(slide_count)) + 1):
            out_png = target / f"slide_{idx:02d}.png"
            url = f"{render_src.as_uri()}?hud=0&slide={idx}"
            cmd = [
                browser, "--headless=new", "--disable-gpu", "--no-sandbox",
                f"--window-size={int(width)},{int(height)}", "--hide-scrollbars",
                f"--screenshot={out_png}", url,
            ]
            subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True)
            written.append(str(out_png))
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return written


def inspect_deck(path: str, *, mode: str = "auto", redline: Optional[Sequence[str]] = None,
                 chrome: str = "", timeout: int = 60) -> Dict[str, Any]:
    """Auto-dispatch ``.pptx``, ``.html`` or ``.json`` deck inspection."""
    target = Path(path).expanduser().resolve()
    suffix = target.suffix.lower()
    if suffix == ".pptx":
        return inspect_pptx(str(target), redline=redline)
    if suffix in (".html", ".htm"):
        effective_mode = "creative" if mode == "auto" else mode
        return inspect_html(str(target), mode=effective_mode, redline=redline,
                            chrome=chrome, timeout=timeout)
    if suffix == ".json":
        raw = json.loads(target.read_text(encoding="utf-8"))
        doc = raw.get("document") if isinstance(raw.get("document"), dict) else raw
        if redline:
            doc = dict(doc, redline=list(redline))
        return {
            "source": str(target),
            "kind": "json",
            "sha256": "sha256:" + hashlib.sha256(target.read_bytes()).hexdigest(),
            "document": doc,
            "review": deck.review(doc),
        }
    raise ValueError("不支持的 deck 文件格式：%s（支持 .html / .pptx / .json）" % suffix)


def diff_decks(old_path: str, new_path: str, *, chrome: str = "") -> Dict[str, Any]:
    """Diff two decks (.pptx / .html / .json) across pages and review regressions."""
    old_info = inspect_deck(old_path, chrome=chrome)
    new_info = inspect_deck(new_path, chrome=chrome)
    return {
        "old": {"source": old_info["source"], "kind": old_info["kind"], "sha256": old_info["sha256"]},
        "new": {"source": new_info["source"], "kind": new_info["kind"], "sha256": new_info["sha256"]},
        "pages": deck.diff_documents(old_info["document"], new_info["document"]),
        "review": deck.diff_reviews(old_info["review"], new_info["review"]),
    }
