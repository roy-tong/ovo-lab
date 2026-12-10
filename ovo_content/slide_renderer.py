"""Built-in zero-dependency HTML slide deck renderer for OVO content products.

Provides a clean default editorial HTML deck shell (1600x900 responsive stage,
keyboard navigation, hash URLs and ``window.__deckLayout`` metadata) so content
products such as Folovo can render static HTML decks without depending on
external executable scripts. Optional declarative theme tokens (for example
from a user's ``my-voice`` pack) can overlay colors and typography.
"""
from __future__ import annotations

import hashlib
import json
import re
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "ovo.slide-render-manifest/1"
DEFAULT_COLORS = {
    "bg": "#FAFBF9",
    "surface": "#FFFFFF",
    "ink": "#182D26",
    "muted": "#44544A",
    "accent": "#176B57",
    "line": "#D8E0DC",
}


def load_theme_colors(theme: str, voice_home: Optional[Path] = None) -> Dict[str, str]:
    """Return built-in theme colors overlaid with optional declarative tokens.json."""
    colors = dict(DEFAULT_COLORS)
    if voice_home is None:
        return colors
    token_path = Path(voice_home) / "design" / "tokens.json"
    if not token_path.is_file():
        return colors
    try:
        tokens = json.loads(token_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return colors
    palette = tokens.get("color", {}).get("themes", {}).get(theme, {})
    if isinstance(palette, dict):
        for key in ("bg", "surface", "ink", "accent", "line"):
            value = (palette.get(key) or {}).get("$value", "") if isinstance(palette.get(key), dict) else ""
            if re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)):
                colors[key] = str(value)
    return colors



def render_measured_deck(title: str, css: str, slides: List[Dict[str, Any]],
                    canvas: Dict[str, Any], theme: str = "executive-editorial",
                    themes_css: str = "") -> str:
    """A fixed 16:9 stage: centered, scaled to fit, one page at a time.

    The previous shell used ``min-height:100vh`` per slide, so page geometry
    depended on the viewport and any absolutely positioned content drifted.
    This one owns the stage: the canvas never reflows, and the host's page
    markup sits inside a bounded box.

    When My Voice is installed, ``themes_css`` carries its named theme tokens;
    otherwise the CSS falls back to neutral dark values. The shell is a host
    fallback, not a second design system.
    """
    from html import escape

    width = int(canvas.get("width") or 1600)
    height = int(canvas.get("height") or 900)
    theme = str(theme or "executive-editorial")
    sections = "\n".join(
        '<section class="slide" data-index="%d" data-page-label="%s"%s aria-label="%s">%s</section>'
        % (index,
           escape(str(slide.get("label") or index), quote=True),
           ' data-theme="%s"' % escape(str(slide.get("theme") or theme)) if slide.get("theme") else "",
           escape(str(slide.get("title") or "Slide %d" % index), quote=True),
           slide["html"])
        for index, slide in enumerate(slides, start=1))
    shell = """<!doctype html><html lang="zh" data-theme="@@THEME@@"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>@@TITLE@@</title>
<style>
@@THEMES_CSS@@
html,body{margin:0;height:100%;background:#0d0f0e;color:var(--ink,#f5f3ec);font-family:system-ui,-apple-system,"PingFang SC",sans-serif;overflow:hidden}
.deck-stage{position:absolute;left:50%;top:50%;width:@@WIDTH@@px;height:@@HEIGHT@@px;transform:translate(-50%,-50%) scale(var(--deck-zoom,1));transform-origin:center center;background:var(--bg,#0d0f0e);overflow:hidden}
.slide{position:absolute;inset:0;box-sizing:border-box;overflow:hidden;padding:64px 72px;display:none;background:var(--bg,#0d0f0e);color:var(--ink,#f5f3ec)}
.slide[data-active="true"]{display:block}
.slide[data-theme="light"]{background:#f4f2eb;color:#191e1b}
.slide[data-theme="dark"]{background:#0d0f0e;color:#f5f3ec}
.deck-counter{position:fixed;right:18px;bottom:14px;font:12px/1 ui-monospace,monospace;color:#8a918c;pointer-events:none}
@@CSS@@
@page{size:@@WIDTH@@px @@HEIGHT@@px;margin:0}
@media print{html,body{overflow:visible;background:#fff}.deck-stage{position:static;transform:none;width:auto;height:auto}.slide{display:block!important;position:relative;inset:auto;width:@@WIDTH@@px;height:@@HEIGHT@@px;page-break-after:always}.deck-counter{display:none}}
</style>
</head><body>
<div class="deck-stage" id="deck-stage">
@@SLIDES@@
</div>
<div class="deck-counter" aria-hidden="true">1 / @@TOTAL@@</div>
<script>
(function(){
  var stage=document.getElementById('deck-stage');
  var slides=[].slice.call(stage.querySelectorAll('.slide'));
  var total=slides.length,current=0;
  function fit(){
    var scale=Math.min(window.innerWidth/@@WIDTH@@,window.innerHeight/@@HEIGHT@@);
    document.documentElement.style.setProperty('--deck-zoom',String(scale));
  }
  function show(next){
    current=Math.max(0,Math.min(total-1,next));
    slides.forEach(function(slide,index){slide.setAttribute('data-active',index===current?'true':'false');});
    var counter=document.querySelector('.deck-counter');
    if(counter){counter.textContent=(current+1)+' / '+total;}
    try{history.replaceState(null,'',current?'#p='+(current+1):location.pathname+location.search);}catch(error){}
  }
  window.addEventListener('resize',fit);fit();
  window.addEventListener('keydown',function(event){
    var key=event.key;
    if(key==='ArrowRight'||key==='PageDown'||key===' '){event.preventDefault();show(current+1);}
    else if(key==='ArrowLeft'||key==='PageUp'){event.preventDefault();show(current-1);}
    else if(key==='Home'){show(0);}
    else if(key==='End'){show(total-1);}
  });
  var match=/p=(\\d+)/.exec(location.hash);
  show(match?parseInt(match[1],10)-1:0);
  function contentRows(root,box){
    var rows=[];
    var elements=root.querySelectorAll('*');
    for(var i=0;i<elements.length;i++){
      var element=elements[i];
      if(element.closest('.chrome-top,.chrome-bottom,.deck-counter,.grid-bg')){continue;}
      var style=window.getComputedStyle(element);
      if(style.display==='none'||style.visibility==='hidden'){continue;}
      var rect=element.getBoundingClientRect();
      if(rect.width*rect.height<=0){continue;}
      var hasText=false;
      for(var node=element.firstChild;node;node=node.nextSibling){
        if(node.nodeType===3&&node.textContent.trim()){hasText=true;break;}
      }
      var media=element.tagName==='IMG'||element.tagName==='SVG'||element.tagName==='CANVAS'||element.tagName==='VIDEO';
      if(!hasText&&!media){continue;}
      rows.push({element:element,rect:rect,hasText:hasText,media:media,
                 font:parseFloat(style.fontSize),
                 chars:hasText?element.textContent.replace(/\s/g,'').length:0});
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
      if(element.closest('.chrome-top,.chrome-bottom,.deck-counter,.grid-bg')){continue;}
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
    slides.forEach(function(slide,index){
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
      // 文字块必须在页面还可见时量；display 恢复成 none 后再量，全部是 0。
      var pageBlocks=textBlocks(slide,box,width,height);
      slide.style.display=previous;
      layout.push({
        index:index+1,
        label:pageLabel(slide,index),
        theme:slideTheme(slide),
        items:countItems(slide),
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
    window.__deckLayout=layout;
    try{document.documentElement.setAttribute('data-deck-layout',JSON.stringify(layout));}catch(error){}
    var overflow=layout.filter(function(row){return row.overflow;}).map(function(row){return row.index;});
    if(overflow.length){
      document.documentElement.setAttribute('data-deck-overflow',overflow.join(','));
      if(typeof console!=='undefined'){console.warn('Folovo deck: pages overflow '+overflow.join(','));}
    }
    if(window.location.search.indexOf('audit=1')>=0&&typeof console!=='undefined'&&console.table){console.table(layout);}
  }
  measure();
  window.addEventListener('load',measure);
  if(document.fonts&&document.fonts.ready&&document.fonts.ready.then){document.fonts.ready.then(measure);}
})();
</script>
</body></html>"""
    for token, value in (("@@TITLE@@", escape(title or "Folovo Creative Deck")),
                         ("@@WIDTH@@", str(width)), ("@@HEIGHT@@", str(height)),
                         ("@@THEME@@", escape(theme)), ("@@THEMES_CSS@@", themes_css),
                         ("@@CSS@@", css), ("@@SLIDES@@", sections),
                         ("@@TOTAL@@", str(len(slides)))):
        shell = shell.replace(token, value)
    return shell


def render_html_deck(title: str, slides: List[Dict[str, Any]], *,
                     theme: str = "executive-editorial",
                     colors: Optional[Dict[str, str]] = None,
                     out_path: Optional[Path] = None) -> Dict[str, Any]:
    """Render a self-contained 1600x900 static HTML deck from slide fragments."""
    palette = dict(DEFAULT_COLORS)
    if colors:
        palette.update({k: v for k, v in colors.items() if isinstance(v, str) and v})
    sections = []
    for idx, slide in enumerate(slides, 1):
        slide_theme = escape(str(slide.get("theme") or theme))
        inner = str(slide.get("html") or "")
        sections.append(
            f'<section class="slide" data-slide="{idx}" data-theme="{slide_theme}">'
            f'<div class="stage">{inner}</div></section>'
        )
    html_doc = f"""<!doctype html>
<html lang="zh-CN" data-theme="{escape(theme)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}</title>
<style>
:root {{
  --slide-w: 1600px;
  --slide-h: 900px;
  --bg: {escape(palette["bg"])};
  --ink: {escape(palette["ink"])};
  --accent: {escape(palette["accent"])};
  --line: {escape(palette["line"])};
  --font-sans: "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", "Microsoft YaHei", system-ui, sans-serif;
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0; padding: 0; background: #141916; color: var(--ink);
  font-family: var(--font-sans); min-height: 100vh;
}}
main.deck {{
  display: flex; flex-direction: column; align-items: center; gap: 28px;
  padding: 28px 16px 56px;
}}
.slide {{
  width: min(96vw, var(--slide-w));
  aspect-ratio: 16 / 9;
  position: relative;
  overflow: hidden;
  border-radius: 4px;
  box-shadow: 0 12px 36px rgba(0, 0, 0, 0.28);
  background: var(--bg);
}}
.stage {{
  position: absolute; top: 0; left: 0;
  width: var(--slide-w); height: var(--slide-h);
  transform-origin: top left;
}}
@media print {{
  html, body {{ background: var(--bg); }}
  main.deck {{ padding: 0; gap: 0; }}
  .slide {{ width: var(--slide-w); height: var(--slide-h); box-shadow: none; break-after: page; }}
}}
</style>
</head>
<body>
<main class="deck" data-deck-layout="builtin-editorial">
{"".join(sections)}
</main>
<script>
(function () {{
  function scaleStages() {{
    document.querySelectorAll('.slide').forEach(function (slide) {{
      var stage = slide.querySelector('.stage');
      if (!stage) return;
      var ratio = slide.clientWidth / 1600;
      stage.style.transform = 'scale(' + ratio + ')';
    }});
  }}
  window.addEventListener('resize', scaleStages);
  scaleStages();
  window.__deckLayout = {{
    renderer: 'ovo_content.slide_renderer',
    theme: {json.dumps(theme)},
    slide_count: {len(slides)}
  }};
}})();
</script>
</body>
</html>
"""
    digest = "sha256:" + hashlib.sha256(html_doc.encode("utf-8")).hexdigest()
    manifest: Dict[str, Any] = {
        "schema": SCHEMA,
        "renderer": "ovo_content.slide_renderer",
        "theme": theme,
        "slide_count": len(slides),
        "html_sha256": digest,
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
