"""Built-in zero-dependency HTML slide deck renderer for OVO content products.

Provides a clean default editorial HTML deck shell (1600x900 responsive stage,
keyboard navigation, hash URLs and ``window.__deckLayout`` metadata) so content
products such as Folovo can render static HTML decks without depending on
external executable scripts. Optional declarative theme tokens (for example
from a user's ``my-taste`` pack) can overlay colors and typography.
"""
from __future__ import annotations

import hashlib
import json
import re
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import deck_motion, design_systems, html_safety

SCHEMA = "ovo.slide-render-manifest/1"
DEFAULT_COLORS = dict(design_systems.get_theme("executive-editorial")["colors"])


def load_theme_colors(theme: str, voice_home: Optional[Path] = None) -> Dict[str, str]:
    """Return curated design-system colors overlaid with optional declarative tokens.json."""
    return dict(design_systems.get_theme(theme, voice_home)["colors"])



def render_measured_deck_with_report(
    title: str,
    css: str,
    slides: List[Dict[str, Any]],
    canvas: Dict[str, Any],
    theme: str = "executive-editorial",
    themes_css: str = "",
    *,
    deck_mode: str = "",
    trusted_html: bool = False,
    allow_external_resources: bool = False,
    source: str = "",
    source_version: str = "",
    extra_script: str = "",
) -> tuple[str, Dict[str, Any]]:
    """Render the fixed 16:9 measured deck and return ``(html_doc, safety_report)``.

    By default (``trusted_html=False``):
    - Every ``slide["html"]`` fragment passes through ``html_safety.sanitize_html``.
    - Caller-supplied ``css`` and ``themes_css`` pass through ``html_safety.sanitize_css``
      so ``</style>`` breakouts, ``@import``, ``expression()`` and external loads cannot
      escape into script execution.
    - The Content-Security-Policy locks ``script-src`` to the exact SHA-256 hash of
      the built-in deck navigation/measurement script (no ``'unsafe-inline'``).
    """
    width = int(canvas.get("width") or 1600)
    height = int(canvas.get("height") or 900)
    theme = str(theme or "cloud-teal")
    theme_spec = design_systems.get_theme(theme)
    default_motif = str(theme_spec.get("motif") or "optical-axis")

    input_fingerprint_payload = json.dumps(
        {
            "title": str(title or ""),
            "theme": theme,
            "css": str(css or ""),
            "themes_css": str(themes_css or ""),
            "slides": [str(s.get("html") or "") for s in slides],
        },
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    input_sha256 = "sha256:" + hashlib.sha256(input_fingerprint_payload).hexdigest()

    sanitized_removed: List[str] = []
    css_removed: List[str] = []
    safe_css = str(css or "")
    safe_themes_extra = str(themes_css or "")
    if not trusted_html:
        safe_css, removed_main_css = html_safety.sanitize_css(
            safe_css, allow_external=allow_external_resources
        )
        css_removed.extend(removed_main_css)
        if safe_themes_extra:
            safe_themes_extra, removed_theme_css = html_safety.sanitize_css(
                safe_themes_extra, allow_external=allow_external_resources
            )
            css_removed.extend(removed_theme_css)

    combined_themes_css = design_systems.theme_css_bundle(theme) + (
        "\n" + safe_themes_extra if safe_themes_extra else ""
    )
    safe_slides: List[Dict[str, Any]] = []
    for slide in slides:
        entry = dict(slide)
        if trusted_html:
            entry["html"] = str(slide.get("html") or "")
        else:
            clean, removed = html_safety.sanitize_html(
                str(slide.get("html") or ""),
                allow_external=allow_external_resources,
            )
            entry["html"] = clean
            sanitized_removed.extend(removed)
        safe_slides.append(entry)
    slides = safe_slides
    track_names: List[str] = []
    for slide in slides:
        tr = str(slide.get("track") or "").strip()
        if tr and tr != "common" and tr not in track_names:
            track_names.append(tr)
    sections = "\n".join(
        '<section class="slide" data-index="%d" data-page-label="%s" data-motif="%s"%s%s%s%s aria-label="%s">%s</section>'
        % (index,
           escape(str(slide.get("label") or index), quote=True),
           escape(str(slide.get("motif") or default_motif), quote=True),
           ' data-theme="%s"' % escape(str(slide.get("theme") or theme)) if slide.get("theme") else "",
           ' data-track="%s"' % escape(str(slide.get("track") or "").strip(), quote=True) if slide.get("track") else "",
           ' data-role="%s"' % escape(str(slide.get("role") or "").strip(), quote=True) if slide.get("role") else "",
           ' data-notes="%s"' % escape(str(slide.get("notes") or "").strip(), quote=True) if slide.get("notes") else "",
           escape(str(slide.get("title") or "Slide %d" % index), quote=True),
           slide["html"])
        for index, slide in enumerate(slides, start=1))
    track_bar = ""
    if track_names:
        buttons = ['<button type="button" data-track-btn="all" class="is-active">全量</button>']
        for name in track_names:
            buttons.append('<button type="button" data-track-btn="%s">%s</button>' % (
                escape(name, quote=True), escape(name)))
        buttons.append('<button type="button" data-track-print="1">导出当前 PDF</button>')
        track_bar = '<div class="deck-track-bar" id="deck-track-bar">' + "".join(buttons) + "</div>"
    mode_attr = ' data-deck-mode="%s"' % escape(str(deck_mode), quote=True) if deck_mode else ""
    shell = """<!doctype html><html lang="zh" data-theme="@@THEME@@" data-deck-layout="[]"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>@@TITLE@@</title>
@@CSP@@
<style>
@@THEMES_CSS@@
html,body{margin:0;height:100%;background:#0d0f0e;color:var(--ink,#f5f3ec);font-family:system-ui,-apple-system,"PingFang SC",sans-serif;overflow:hidden}
.deck-stage{position:absolute;left:50%;top:50%;width:@@WIDTH@@px;height:@@HEIGHT@@px;transform:translate(-50%,-50%) scale(var(--deck-zoom,1));transform-origin:center center;background:var(--bg,#0d0f0e);overflow:hidden;perspective:1400px}
.deck-progress{position:absolute;top:0;left:0;right:0;height:2px;z-index:25;pointer-events:none;background:transparent}
.deck-progress-fill{height:100%;width:100%;background:var(--accent,#c89d54);transform-origin:0 50%;transform:scaleX(0);transition:transform .62s cubic-bezier(.16,1,.3,1)}
.slide{position:absolute;inset:0;box-sizing:border-box;overflow:hidden;padding:64px 72px;display:none;background:var(--bg,#0d0f0e);color:var(--ink,#f5f3ec);will-change:transform,opacity;backface-visibility:hidden}
.deck-stage[data-deck-mode="builtin-editorial"] .slide{padding:0}
@@KEYNOTE_CSS@@
.slide[data-track-hidden="true"]{display:none!important}
.slide[data-theme="light"]{background:#f4f2eb;color:#191e1b}
.slide[data-theme="dark"]{background:#0d0f0e;color:#f5f3ec}
.deck-counter{position:fixed;right:18px;bottom:14px;font:12px/1 ui-monospace,monospace;color:#8a918c;pointer-events:none}
.deck-hud{position:fixed;right:78px;bottom:10px;display:flex;gap:6px;align-items:center;z-index:20;opacity:.38;transition:opacity .25s ease}
.deck-hud:hover,.deck-hud:focus-within{opacity:1}
.deck-hud button{border:1px solid rgba(255,255,255,.18);background:rgba(15,18,17,.88);color:#d7ddd9;font:11.5px/1.2 ui-monospace,monospace;padding:5px 10px;border-radius:0;cursor:pointer;transition:background .16s,color .16s,border-color .16s}
.deck-hud button:hover,.deck-hud button.is-active{background:#f4f2eb;color:#111513;border-color:#f4f2eb}
.deck-nav-pills{display:inline-flex;gap:3px;margin-right:4px}
.deck-nav-pills button{padding:5px 7px;min-width:26px}
.deck-notes-panel{position:fixed;left:50%;bottom:52px;transform:translateX(-50%);width:min(760px,88vw);max-height:30vh;overflow:auto;padding:16px 20px;border-radius:0;background:rgba(13,16,18,.96);color:#eef2f0;border:1px solid rgba(255,255,255,.22);font:14.5px/1.55 system-ui,-apple-system,"PingFang SC",sans-serif;z-index:30;display:none}
.deck-notes-panel.is-open{display:block}
.deck-notes-head{display:flex;align-items:center;justify-content:space-between;font:600 12px/1.2 ui-monospace,monospace;color:#9aa3a0;margin-bottom:6px;text-transform:uppercase;letter-spacing:.08em}
.deck-track-bar{position:fixed;left:18px;bottom:12px;display:flex;gap:4px;align-items:center;padding:4px 6px;border-radius:0;background:rgba(15,18,17,.90);border:1px solid rgba(255,255,255,.18);z-index:20}
.deck-track-bar button{border:0;background:transparent;color:#c7cec9;font:12px/1.2 ui-monospace,monospace;padding:5px 10px;border-radius:0;cursor:pointer}
.deck-track-bar button.is-active{background:#f4f2eb;color:#111513;font-weight:600}
html[data-hud="0"] .deck-counter,html[data-hud="0"] .deck-track-bar,html[data-hud="0"] .deck-hud,html[data-hud="0"] .deck-notes-panel{display:none!important}
@@CSS@@
@page{size:@@WIDTH@@px @@HEIGHT@@px;margin:0}
@media print{html,body{overflow:visible;background:#fff}.deck-stage{position:static;transform:none;width:auto;height:auto}.slide{display:block!important;position:relative;inset:auto;width:@@WIDTH@@px;height:@@HEIGHT@@px;page-break-after:always}.slide[data-track-hidden="true"]{display:none!important}.deck-counter,.deck-track-bar,.deck-hud,.deck-notes-panel{display:none!important}}
</style>
</head><body>
<div class="deck-stage" id="deck-stage"@@DECK_MODE@@>
<div class="deck-progress" aria-hidden="true"><div class="deck-progress-fill" data-deck-progress="1"></div></div>
@@SLIDES@@
</div>
@@TRACK_BAR@@
<div class="deck-hud" aria-label="演示控制">
  <div class="deck-nav-pills" data-deck-nav-pills="1"></div>
  <button type="button" data-deck-prev-btn="1" title="上一页 (←)">←</button>
  <button type="button" data-deck-next-btn="1" title="下一页 (→)">→</button>
  <button type="button" data-deck-build-btn="1" title="切换 Keynote 逐条点击演进 (B)">逐条 B</button>
  <button type="button" data-deck-notes-btn="1" title="讲者备注 (N)">备注 N</button>
  <button type="button" data-deck-fs-btn="1" title="全屏演示 (F)">全屏 F</button>
</div>
<aside class="deck-notes-panel" id="deck-notes-panel" role="region" aria-label="讲者备注">
  <div class="deck-notes-head"><span>Speaker Notes</span><span data-deck-notes-page="1">1 / @@TOTAL@@</span></div>
  <div data-deck-notes-body="1"></div>
</aside>
<div class="deck-counter" aria-hidden="true">1 / @@TOTAL@@</div>
<script>
(function(){
  var stage=document.getElementById('deck-stage');
  var slides=[].slice.call(stage.querySelectorAll('.slide'));
  var visible=slides.slice(),current=-1,leaveTimer=0,buildMode=false,buildStep=0;
  var params=new URLSearchParams(location.search||'');
  if(params.get('hud')==='0'){document.documentElement.setAttribute('data-hud','0');}
  if(params.get('build')==='step'){buildMode=true;document.documentElement.setAttribute('data-build-mode','step');}
  @@KEYNOTE_JS@@
  function fit(){
    var scale=Math.min(window.innerWidth/@@WIDTH@@,window.innerHeight/@@HEIGHT@@);
    document.documentElement.style.setProperty('--deck-zoom',String(scale));
  }
  function syncNotes(){
    var panel=document.getElementById('deck-notes-panel');
    var body=document.querySelector('[data-deck-notes-body]');
    var pg=document.querySelector('[data-deck-notes-page]');
    if(!panel||!body||!visible.length){return;}
    var note=(visible[current].getAttribute('data-notes')||'').trim();
    body.textContent=note||'（本页未填写讲者备注）';
    if(pg){pg.textContent=(current+1)+' / '+visible.length;}
  }
  function toggleNotes(){
    var panel=document.getElementById('deck-notes-panel');
    var btn=document.querySelector('[data-deck-notes-btn]');
    if(!panel){return;}
    var open=panel.classList.toggle('is-open');
    if(btn){btn.classList.toggle('is-active',open);}
    if(open){syncNotes();}
  }
  function toggleFullscreen(){
    try{
      if(!document.fullscreenElement){
        var root=document.documentElement;
        if(root.requestFullscreen){root.requestFullscreen();}
      }else if(document.exitFullscreen){
        document.exitFullscreen();
      }
    }catch(error){}
  }
  function show(next){
    if(!visible.length){return;}
    var targetIdx=Math.max(0,Math.min(visible.length-1,next));
    var prevSlide=(current>=0&&current<visible.length&&current!==targetIdx)?visible[current]:null;
    var dir=(current<0)?'init':(targetIdx>current?'next':'prev');
    current=targetIdx;
    if(leaveTimer){clearTimeout(leaveTimer);leaveTimer=0;}
    slides.forEach(function(slide){
      slide.removeAttribute('data-leaving');
      slide.removeAttribute('data-enter');
      slide.setAttribute('data-active','false');
    });
    var active=visible[current];
    var items=prepSlideMotion(active);
    buildStep=buildMode?0:items.length;
    if(prevSlide&&!motionOff()){
      prevSlide.setAttribute('data-leaving',dir);
      leaveTimer=setTimeout(function(){prevSlide.removeAttribute('data-leaving');},600);
    }
    active.setAttribute('data-enter',dir);
    active.setAttribute('data-active','true');
    if(!buildMode){rollMetrics(active);}
    var counter=document.querySelector('.deck-counter');
    if(counter){counter.textContent=(current+1)+' / '+visible.length;}
    document.querySelectorAll('[data-deck-jump]').forEach(function(b){
      b.classList.toggle('is-active',parseInt(b.getAttribute('data-deck-jump')||'0',10)===current);
    });
    syncProgress();
    syncNotes();
    try{history.replaceState(null,'',current?'#p='+(current+1):location.pathname+location.search);}catch(error){}
  }
  function applyTrack(track){
    visible=[];
    slides.forEach(function(slide){
      var tr=(slide.getAttribute('data-track')||'').trim();
      var keep=(!track||track==='all'||!tr||tr==='common'||tr===track);
      slide.setAttribute('data-track-hidden',keep?'false':'true');
      if(keep){visible.push(slide);}
    });
    visible.forEach(function(slide,idx){
      var num=String(idx+1).padStart(2,'0');
      slide.querySelectorAll('[data-auto-num]').forEach(function(el){el.textContent=num;});
    });
    document.querySelectorAll('[data-track-btn]').forEach(function(btn){
      btn.classList.toggle('is-active',btn.getAttribute('data-track-btn')===(track||'all'));
    });
    show(0);
  }
  document.querySelectorAll('[data-track-btn]').forEach(function(btn){
    btn.addEventListener('click',function(){applyTrack(btn.getAttribute('data-track-btn'));});
  });
  var printBtn=document.querySelector('[data-track-print]');
  if(printBtn){printBtn.addEventListener('click',function(){window.print();});}
  var navWrap=document.querySelector('[data-deck-nav-pills]');
  function buildNavPills(){
    if(!navWrap){return;}
    navWrap.innerHTML='';
    visible.forEach(function(sl,idx){
      var b=document.createElement('button');
      b.type='button';
      b.setAttribute('data-deck-jump',String(idx));
      b.textContent=sl.getAttribute('data-page-label')||String(idx+1).padStart(2,'0');
      b.addEventListener('click',function(){show(idx);});
      navWrap.appendChild(b);
    });
  }
  buildNavPills();
  var prevBtn=document.querySelector('[data-deck-prev-btn]');
  if(prevBtn){prevBtn.addEventListener('click',function(){stepNav(-1);});}
  var nextBtn=document.querySelector('[data-deck-next-btn]');
  if(nextBtn){nextBtn.addEventListener('click',function(){stepNav(1);});}
  var buildBtn=document.querySelector('[data-deck-build-btn]');
  if(buildBtn){
    if(buildMode){buildBtn.classList.add('is-active');}
    buildBtn.addEventListener('click',toggleBuildMode);
  }
  var notesBtn=document.querySelector('[data-deck-notes-btn]');
  if(notesBtn){notesBtn.addEventListener('click',toggleNotes);}
  var fsBtn=document.querySelector('[data-deck-fs-btn]');
  if(fsBtn){fsBtn.addEventListener('click',toggleFullscreen);}
  window.addEventListener('resize',fit);fit();
  window.addEventListener('keydown',function(event){
    var target=event.target;
    var tag=target&&target.tagName?target.tagName.toLowerCase():'';
    if(tag==='input'||tag==='textarea'||tag==='select'){return;}
    var key=event.key;
    if(key==='ArrowRight'||key==='PageDown'||key===' '){event.preventDefault();stepNav(1);}
    else if(key==='ArrowLeft'||key==='PageUp'){event.preventDefault();stepNav(-1);}
    else if(key==='Home'){show(0);}
    else if(key==='End'){show(visible.length-1);}
    else if(key==='b'||key==='B'){event.preventDefault();toggleBuildMode();}
    else if(key==='r'||key==='R'){event.preventDefault();replaySlide();}
    else if(key==='f'||key==='F'){event.preventDefault();toggleFullscreen();}
    else if(key==='n'||key==='N'){event.preventDefault();toggleNotes();}
  });
  var touchX=null,touchY=null;
  stage.addEventListener('touchstart',function(event){
    if(!event.touches||event.touches.length!==1){return;}
    if(event.target&&event.target.closest&&event.target.closest('[data-ovo-widget],input,button')){touchX=null;return;}
    touchX=event.touches[0].clientX;touchY=event.touches[0].clientY;
  },{passive:true});
  stage.addEventListener('touchend',function(event){
    if(touchX===null||!event.changedTouches||!event.changedTouches.length){return;}
    var dx=event.changedTouches[0].clientX-touchX;
    var dy=event.changedTouches[0].clientY-touchY;
    touchX=null;
    if(Math.abs(dx)>56&&Math.abs(dx)>Math.abs(dy)*1.4){
      if(dx<0){stepNav(1);}else{stepNav(-1);}
    }
  },{passive:true});
  if(params.get('track')){applyTrack(params.get('track'));}
  var qSlide=parseInt(params.get('slide')||'',10);
  var match=/p=(\\d+)/.exec(location.hash);
  show(qSlide>=1?qSlide-1:(match?parseInt(match[1],10)-1:0));
  function contentRows(root,box){
    var rows=[];
    var elements=root.querySelectorAll('*');
    for(var i=0;i<elements.length;i++){
      var element=elements[i];
      if(element.closest('.chrome-top,.chrome-bottom,.deck-counter,.deck-hud,.deck-notes-panel,.grid-bg,.ovo-ba-divider,.ovo-ba-range,.ovo-sim-track,.ovo-morph-track,.ovo-scrub-progress')){continue;}
      var style=window.getComputedStyle(element);
      if(style.display==='none'||style.visibility==='hidden'){continue;}
      var rect=element.getBoundingClientRect();
      if(rect.width*rect.height<=0){continue;}
      var tagLow=(element.tagName||'').toLowerCase();
      var inSvg=!!(element.closest&&element.closest('svg')&&tagLow!=='svg');
      if(inSvg){continue;}
      var hasText=false;
      for(var node=element.firstChild;node;node=node.nextSibling){
        if(node.nodeType===3&&node.textContent.trim()){hasText=true;break;}
      }
      var media=tagLow==='img'||tagLow==='svg'||tagLow==='canvas'||tagLow==='video';
      if(!hasText&&!media){continue;}
      rows.push({element:element,rect:rect,hasText:hasText,media:media,
                 font:parseFloat(style.fontSize),
                 chars:hasText?element.textContent.replace(/\\s/g,'').length:0});
    }
    return rows;
  }
  function medianFont(rows){
    var fonts=rows.filter(function(row){return row.hasText&&row.chars;})
                   .map(function(row){return [row.font,row.chars];})
                   .sort(function(a,b){return a[0]-b[0];});
    var total=0;fonts.forEach(function(row){total+=row[1];});
    if(!total){return null;}
    var acc=0;
    for(var i=0;i<fonts.length;i++){acc+=fonts[i][1];if(acc>=total/2){return +fonts[i][0].toFixed(1);}}
    return null;
  }
  function unionBox(rows,box){
    if(!rows.length){return null;}
    var top=Infinity,left=Infinity,bottom=-Infinity,right=-Infinity;
    rows.forEach(function(row){
      top=Math.min(top,row.rect.top-box.top);left=Math.min(left,row.rect.left-box.left);
      bottom=Math.max(bottom,row.rect.bottom-box.top);right=Math.max(right,row.rect.right-box.left);
    });
    return {top:top,left:left,bottom:bottom,right:right};
  }
  function region(rows,box,height,width){
    var shape=unionBox(rows,box);
    if(!shape){return {chars:0,body_font_px:null,top:null,bottom:null,height:null};}
    return {
      chars:rows.reduce(function(sum,row){return sum+row.chars;},0),
      body_font_px:medianFont(rows),
      top:+(shape.top/height).toFixed(3),
      bottom:+(shape.bottom/height).toFixed(3),
      height:+((shape.bottom-shape.top)/height).toFixed(3)
    };
  }
  function cardGap(slide){
    var candidates=[],elements=slide.querySelectorAll('*');
    for(var i=0;i<elements.length;i++){
      var element=elements[i];
      if(element.closest('.chrome-top,.chrome-bottom,.deck-counter,.deck-hud,.deck-notes-panel,.grid-bg,.ovo-ba-divider,.ovo-ba-range,.ovo-sim-track,.ovo-morph-track,.ovo-scrub-progress')){continue;}
      var style=window.getComputedStyle(element);
      if(style.display==='none'||style.visibility==='hidden'){continue;}
      var rect=element.getBoundingClientRect();
      if(rect.width<140||rect.height<120){continue;}
      var borders=0;
      ['Top','Right','Bottom','Left'].forEach(function(side){
        if(parseFloat(style['border'+side+'Width'])){borders+=1;}
      });
      var filled=style.backgroundColor&&style.backgroundColor!=='rgba(0, 0, 0, 0)'&&style.backgroundColor!=='transparent';
      if(borders<2&&!filled){continue;}
      candidates.push({element:element,rect:rect,inner:contentRows(element,rect)});
    }
    var deepest=candidates.filter(function(candidate){
      return !candidates.some(function(other){
        return other!==candidate&&candidate.element.contains(other.element);
      });
    });
    var largest=0,emptyBlocks=0;
    deepest.forEach(function(candidate){
      if(!candidate.inner.length){
        var pseudo=window.getComputedStyle(candidate.element,'::before').content;
        if(!pseudo||pseudo==='none'||pseudo==='normal'||pseudo==='""'){emptyBlocks+=1;}
        return;
      }
      var bands=candidate.inner.map(function(row){
        return [row.rect.top-candidate.rect.top,row.rect.bottom-candidate.rect.top];
      }).sort(function(a,b){return a[0]-b[0];});
      var gap=0,end=bands[0][1];
      for(var j=1;j<bands.length;j++){
        if(bands[j][0]>end){gap=Math.max(gap,bands[j][0]-end);}
        end=Math.max(end,bands[j][1]);
      }
      largest=Math.max(largest,gap/(candidate.rect.height||1));
    });
    return {gap:+largest.toFixed(2),empty:emptyBlocks};
  }
  function slideTheme(slide){
    var declared=(slide.getAttribute('data-theme')||'').toLowerCase();
    if(declared==='light'||declared==='dark'){return declared;}
    var background=window.getComputedStyle(slide).backgroundColor||'';
    var rgb=/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/.exec(background);
    if(!rgb){return null;}
    var luminance=0.2126*Number(rgb[1])+0.7152*Number(rgb[2])+0.0722*Number(rgb[3]);
    return luminance>140?'light':'dark';
  }
  function countItems(slide){
    var marked=slide.querySelectorAll('[data-deck-item]');
    if(marked.length){return marked.length;}
    var groups=slide.querySelectorAll('[data-deck-items]');
    var best=0;
    for(var i=0;i<groups.length;i++){
      var count=0;
      for(var node=groups[i].firstElementChild;node;node=node.nextElementSibling){
        if(node.nodeType!==1){continue;}
        var style=window.getComputedStyle(node);
        if(style.display==='none'||style.visibility==='hidden'){continue;}
        var rect=node.getBoundingClientRect();
        if(rect.width<40||rect.height<30){continue;}
        if((node.textContent||'').replace(/\\s/g,'')||node.querySelector('img,svg,canvas,video')){count+=1;}
      }
      if(count>best){best=count;}
    }
    return best>=2?best:null;
  }
  function pageLabel(slide,index){
    var declared=(slide.getAttribute('data-page-label')||'').replace(/\\s+/g,' ').trim();
    if(declared){return declared.slice(0,12);}
    return String(index+1);
  }
  function blockRole(element){
    if(element.closest('.chrome-bottom,footer,.footer')){return 'footer';}
    if(element.closest('.chrome-top')){return 'chrome';}
    if(element.closest('.deck-counter,.grid-bg')){return 'decoration';}
    var declared=(element.getAttribute('data-role')||'').trim();
    if(declared==='title'||declared==='label'||declared==='metric'||declared==='text'){return declared;}
    return 'text';
  }
  // 读者报的是「左下角两块字压住了」；只有把文字块的位置量出来，
  // 审查器才能算重叠，而不是只看整页并集是否出画布。
  function chromeBlocks(slide,box,width,height){
    var out=[], seen=[];
    var groups=[['.chrome-bottom,footer,.footer','footer'],['.chrome-top','chrome']];
    for(var g=0;g<groups.length;g++){
      var nodes=slide.querySelectorAll(groups[g][0]);
      for(var i=0;i<nodes.length;i++){
        var node=nodes[i];
        if(seen.indexOf(node)>=0){continue;}
        seen.push(node);
        var text=(node.textContent||'').replace(/\\s+/g,' ').trim();
        if(!text){continue;}
        var rect=node.getBoundingClientRect();
        if(rect.width*rect.height<=0){continue;}
        out.push({role:groups[g][1],text:text.slice(0,40),font:null,parent:-1,
          rect:{x:+((rect.left-box.left)/width).toFixed(4),
                y:+((rect.top-box.top)/height).toFixed(4),
                w:+(rect.width/width).toFixed(4),
                h:+(rect.height/height).toFixed(4)}});
      }
    }
    return out;
  }
  function textBlocks(slide,box,width,height){
    var rows=contentRows(slide,box), elements=[], blocks=[];
    for(var i=0;i<rows.length;i++){elements.push(rows[i].element);}
    for(var i=0;i<rows.length&&blocks.length<60;i++){
      var row=rows[i];
      if(!row.hasText){continue;}
      var display=window.getComputedStyle(row.element).display;
      if(display==='inline'||display==='contents'){continue;}
      var role=blockRole(row.element);
      if(role==='decoration'){continue;}
      var parent=-1;
      for(var node=row.element.parentElement;node;node=node.parentElement){
        var at=elements.indexOf(node);
        if(at>=0){parent=at;break;}
      }
      blocks.push({
        role:role,
        text:(row.element.textContent||'').replace(/\\s+/g,' ').trim().slice(0,40),
        font:row.font||null,
        parent:parent,
        rect:{
          x:+((row.rect.left-box.left)/width).toFixed(4),
          y:+((row.rect.top-box.top)/height).toFixed(4),
          w:+(row.rect.width/width).toFixed(4),
          h:+(row.rect.height/height).toFixed(4)
        }
      });
    }
    return blocks.concat(chromeBlocks(slide,box,width,height));
  }
  function measure(){
    var layout=[];
    document.documentElement.setAttribute('data-measuring','1');
    slides.forEach(function(slide,index){
      restoreMetrics(slide);
      var previous=slide.style.display;
      slide.style.display='block';
      var box=slide.getBoundingClientRect();
      var height=box.height||1,width=box.width||1;
      var rows=contentRows(slide,box);
      var frame=unionBox(rows,box);
      var footer=slide.querySelector('.chrome-bottom,footer,.footer');
      var footerTop=null;
      if(footer){
        var footerRect=footer.getBoundingClientRect();
        var footerOffset=footerRect.top-box.top;
        if(footerOffset>height*0.6&&footerOffset<=height){footerTop=+(footerOffset/height).toFixed(3);}
      }
      var midX=box.left+width/2,midY=box.top+height/2;
      var leftRows=rows.filter(function(row){return (row.rect.left+row.rect.right)/2<midX;});
      var rightRows=rows.filter(function(row){return (row.rect.left+row.rect.right)/2>=midX;});
      var topRows=rows.filter(function(row){return (row.rect.top+row.rect.bottom)/2<midY;});
      var bottomRows=rows.filter(function(row){return (row.rect.top+row.rect.bottom)/2>=midY;});
      var cards=cardGap(slide);
      var broken=0;
      slide.querySelectorAll('img').forEach(function(image){
        if(image.complete&&image.naturalWidth===0){broken+=1;}
      });
      var overflowed=slide.scrollHeight>slide.clientHeight+2;
      var titleEl=slide.querySelector('h1,.s-h1,.slide-title');
      var titlePx=titleEl?Math.round(parseFloat(window.getComputedStyle(titleEl).fontSize)||0)||null:null;
      var textChars=rows.reduce(function(sum,row){return sum+row.chars;},0);
      var visibleText=rows.filter(function(r){return r.hasText;}).map(function(r){return (r.element.textContent||'').replace(/\\s+/g,' ').trim();}).join(' ').slice(0,1200);
      var hasVisual=!!slide.querySelector('img,svg,canvas,video,table,[data-ovo-widget]');
      var widgets=[].slice.call(slide.querySelectorAll('[data-ovo-widget]'));
      var widgetInfo=widgets.length?{
        total:widgets.length,
        ready:widgets.filter(function(w){return w.getAttribute('data-widget-ready')==='1';}).length,
        kinds:widgets.map(function(w){return w.getAttribute('data-ovo-widget')||'unknown';})
      }:null;
      // 文字块必须在页面还可见时量；display 恢复成 none 后再量，全部是 0。
      var pageBlocks=textBlocks(slide,box,width,height);
      slide.style.display=previous;
      layout.push({
        index:index+1,
        label:pageLabel(slide,index),
        theme:slideTheme(slide),
        track:(slide.getAttribute('data-track')||'').trim()||null,
        items:countItems(slide),
        text_chars:textChars,
        text:visibleText,
        has_visual:hasVisual,
        interactive_widgets:widgetInfo,
        title_font_px:titlePx,
        top:frame?+(frame.top/height).toFixed(3):null,
        bottom:frame?+(frame.bottom/height).toFixed(3):null,
        left:frame?+(frame.left/width).toFixed(3):null,
        right:frame?+(frame.right/width).toFixed(3):null,
        body_font_px:medianFont(rows),
        overflow:overflowed,
        footer_top:footerTop,
        regions:{left:region(leftRows,box,height,width),right:region(rightRows,box,height,width)},
        top_chars:topRows.reduce(function(sum,row){return sum+row.chars;},0),
        bottom_chars:bottomRows.reduce(function(sum,row){return sum+row.chars;},0),
        card_gap:cards.gap,
        empty_blocks:cards.empty,
        broken_media:broken,
        blocks:pageBlocks
      });
    });
    document.documentElement.removeAttribute('data-measuring');
    window.__deckLayout=layout;
    try{document.documentElement.setAttribute('data-deck-layout',JSON.stringify(layout));}catch(error){}
    var overflow=layout.filter(function(row){return row.overflow;}).map(function(row){return row.index;});
    if(overflow.length){
      document.documentElement.setAttribute('data-deck-overflow',overflow.join(','));
      if(typeof console!=='undefined'){console.warn('Folovo deck: pages overflow '+overflow.join(','));}
    }
    if(window.location.search.indexOf('audit=1')>=0&&typeof console!=='undefined'&&console.table){console.table(layout);}
  }
  @@EXTRA_SCRIPT@@
  measure();
  window.addEventListener('load',measure);
  if(document.fonts&&document.fonts.ready&&document.fonts.ready.then){document.fonts.ready.then(measure);}
})();
</script>
</body></html>"""
    for token, value in (("@@TITLE@@", escape(title or "Folovo Creative Deck")),
                         ("@@WIDTH@@", str(width)), ("@@HEIGHT@@", str(height)),
                         ("@@THEME@@", escape(theme)), ("@@THEMES_CSS@@", combined_themes_css),
                         ("@@CSS@@", safe_css), ("@@SLIDES@@", sections),
                         ("@@TRACK_BAR@@", track_bar),
                         ("@@DECK_MODE@@", mode_attr),
                         ("@@TOTAL@@", str(len(slides))),
                         ("@@KEYNOTE_CSS@@", deck_motion.KEYNOTE_TRANSITION_CSS),
                         ("@@KEYNOTE_JS@@", deck_motion.KEYNOTE_RUNTIME_JS),
                         ("@@EXTRA_SCRIPT@@", str(extra_script or ""))):
        shell = shell.replace(token, value)
    # Compute the exact SHA-256 CSP hash of the built-in deck script after width/height substitution.
    script_start = shell.rfind("<script>")
    script_end = shell.rfind("</script>")
    script_body = shell[script_start + len("<script>"):script_end] if script_start >= 0 and script_end > script_start else ""
    script_hash = html_safety.script_csp_hash(script_body) if script_body else ""
    csp = html_safety.csp_meta(
        allow_external=allow_external_resources,
        script_hashes=(script_hash,) if script_hash else (),
        allow_unsafe_inline_scripts=bool(trusted_html),
    )
    shell = shell.replace("@@CSP@@", csp)
    html_sha256 = "sha256:" + hashlib.sha256(shell.encode("utf-8")).hexdigest()
    safety_report: Dict[str, Any] = {
        "mode": "trusted" if trusted_html else "sanitized",
        "allow_external_resources": bool(allow_external_resources),
        "source": str(source or ""),
        "source_version": str(source_version or ""),
        "input_sha256": input_sha256,
        "html_sha256": html_sha256,
        "csp_script_hash": script_hash,
        "sanitized_removed": sanitized_removed,
        "css_removed": css_removed,
    }
    return shell, safety_report


def render_measured_deck(title: str, css: str, slides: List[Dict[str, Any]],
                    canvas: Dict[str, Any], theme: str = "executive-editorial",
                    themes_css: str = "", *, deck_mode: str = "",
                    trusted_html: bool = False,
                    allow_external_resources: bool = False,
                    source: str = "",
                    source_version: str = "",
                    extra_script: str = "") -> str:
    """A fixed 16:9 stage: centered, scaled to fit, one page at a time."""
    html_doc, _report = render_measured_deck_with_report(
        title,
        css,
        slides,
        canvas,
        theme=theme,
        themes_css=themes_css,
        deck_mode=deck_mode,
        trusted_html=trusted_html,
        allow_external_resources=allow_external_resources,
        source=source,
        source_version=source_version,
        extra_script=extra_script,
    )
    return html_doc


def render_html_deck(title: str, slides: List[Dict[str, Any]], *,
                     theme: str = "cloud-teal",
                     colors: Optional[Dict[str, str]] = None,
                     out_path: Optional[Path] = None,
                     canvas: Optional[Dict[str, Any]] = None,
                     css: str = "",
                     trusted_html: bool = False,
                     allow_external_resources: bool = False,
                     source: str = "",
                     source_version: str = "") -> Dict[str, Any]:
    """Render a self-contained measured 1600x900 static HTML deck from slide fragments."""
    theme_spec = design_systems.get_theme(theme)
    palette = dict(theme_spec["colors"])
    if colors:
        palette.update({k: v for k, v in colors.items() if isinstance(v, str) and v})
    motif = str(theme_spec.get("motif") or "optical-axis")
    normalized_slides: List[Dict[str, Any]] = []
    for idx, slide in enumerate(slides, 1):
        entry = dict(slide)
        entry.setdefault("label", f"{idx:02d}")
        entry.setdefault("motif", motif)
        entry.setdefault("theme", theme)
        entry["html"] = str(slide.get("html") or "")
        normalized_slides.append(entry)
    palette_css = (
        ":root{"
        f"--bg:{escape(palette['bg'])};--ink:{escape(palette['ink'])};"
        f"--accent:{escape(palette['accent'])};--line:{escape(palette['line'])};"
        f"--muted:{escape(palette.get('muted', palette['ink']))};"
        f"--surface:{escape(palette.get('surface', palette['bg']))};"
        "}"
    )
    combined_css = palette_css + ("\n" + css if css else "")
    html_doc, safety_report = render_measured_deck_with_report(
        title,
        combined_css,
        normalized_slides,
        canvas or {"width": 1600, "height": 900},
        theme=theme,
        deck_mode="builtin-editorial",
        trusted_html=trusted_html,
        allow_external_resources=allow_external_resources,
        source=source,
        source_version=source_version,
    )
    digest = safety_report["html_sha256"]
    manifest: Dict[str, Any] = {
        "schema": SCHEMA,
        "renderer": "ovo_content.slide_renderer",
        "theme": theme,
        "slide_count": len(slides),
        "html_sha256": digest,
        "html_safety": {
            "mode": safety_report["mode"],
            "allow_external_resources": safety_report["allow_external_resources"],
            "source": safety_report["source"],
            "source_version": safety_report["source_version"],
            "input_sha256": safety_report["input_sha256"],
            "csp_script_hash": safety_report["csp_script_hash"],
            "sanitized_removed": safety_report["sanitized_removed"],
            "css_removed": safety_report["css_removed"],
        },
    }
    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_doc, encoding="utf-8")
        manifest["html"] = str(out_path)
    return {
        "ok": True,
        "html": html_doc,
        "renderer_identity": {
            "provider": "ovo_content.slide_renderer",
            "mode": "builtin-editorial",
            "theme": theme,
        },
        "rendered_manifest": manifest,
    }
