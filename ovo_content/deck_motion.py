"""Apple Keynote-grade HTML deck transition CSS and zero-dependency motion runtime.

Extracted from ``slide_renderer.py`` so every runtime module stays modular (<800 lines).
All motion is 100% GPU-composited, CSP-hashed alongside the built-in shell script,
and disabled automatically under ``?hud=0``, ``data-measuring="1"``, ``@media print``,
and ``prefers-reduced-motion: reduce``.
"""
from __future__ import annotations

KEYNOTE_TRANSITION_CSS = """
@keyframes knEnterNext{0%{opacity:0;transform:translate3d(54px,0,0) scale(1.014);clip-path:inset(0 0 0 2.5%)}100%{opacity:1;transform:translate3d(0,0,0) scale(1);clip-path:inset(0 0 0 0)}}
@keyframes knEnterPrev{0%{opacity:0;transform:translate3d(-54px,0,0) scale(1.014);clip-path:inset(0 2.5% 0 0)}100%{opacity:1;transform:translate3d(0,0,0) scale(1);clip-path:inset(0 0 0 0)}}
@keyframes knEnterInit{0%{opacity:0;transform:translate3d(0,12px,0) scale(.992)}100%{opacity:1;transform:translate3d(0,0,0) scale(1)}}
@keyframes knLeaveNext{0%{opacity:1;transform:translate3d(0,0,0) scale(1);filter:blur(0)}100%{opacity:0;transform:translate3d(-44px,0,0) scale(.966);filter:blur(1.5px)}}
@keyframes knLeavePrev{0%{opacity:1;transform:translate3d(0,0,0) scale(1);filter:blur(0)}100%{opacity:0;transform:translate3d(44px,0,0) scale(.966);filter:blur(1.5px)}}
.slide[data-active="true"]{display:block;z-index:3;animation:knEnterInit .52s cubic-bezier(.16,1,.3,1) both}
.slide[data-active="true"][data-enter="next"]{animation:knEnterNext .64s cubic-bezier(.16,1,.3,1) both}
.slide[data-active="true"][data-enter="prev"]{animation:knEnterPrev .64s cubic-bezier(.16,1,.3,1) both}
.slide[data-leaving="next"]{display:block;z-index:1;pointer-events:none;animation:knLeaveNext .56s cubic-bezier(.32,.72,0,1) both}
.slide[data-leaving="prev"]{display:block;z-index:1;pointer-events:none;animation:knLeavePrev .56s cubic-bezier(.32,.72,0,1) both}
html[data-hud="0"] .slide,html[data-hud="0"] .slide *:not(svg):not(svg *),html[data-measuring="1"] .slide,html[data-measuring="1"] .slide *:not(svg):not(svg *){animation:none!important;transition:none!important;filter:none!important;clip-path:none!important}
html[data-hud="0"] .slide,html[data-hud="0"] .slide [data-deck-item="1"],html[data-measuring="1"] .slide,html[data-measuring="1"] .slide [data-deck-item="1"]{opacity:1!important}
html[data-hud="0"] .slide[data-leaving],html[data-measuring="1"] .slide[data-leaving]{display:none!important}
html[data-hud="0"] .deck-progress{display:none!important}
@media print,(prefers-reduced-motion:reduce){.slide,.slide *:not(svg):not(svg *){animation:none!important;transition:none!important;filter:none!important;clip-path:none!important}.slide,.slide [data-deck-item="1"]{opacity:1!important}.slide[data-leaving]{display:none!important}.deck-progress{display:none!important}}
""".strip()

KEYNOTE_RUNTIME_JS = r"""
  function motionOff(){
    return document.documentElement.getAttribute('data-hud')==='0'||
      document.documentElement.getAttribute('data-measuring')==='1'||
      !!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }
  function prepSlideMotion(slide){
    var items=[].slice.call(slide.querySelectorAll('[data-deck-item="1"]'));
    items.forEach(function(el,idx){
      el.style.setProperty('--kn-i',String(Math.min(idx,10)));
      el.setAttribute('data-kn-built',buildMode?'0':'1');
    });
    return items;
  }
  function restoreMetrics(slide){
    slide.querySelectorAll('[data-role="metric"][data-kn-orig]').forEach(function(el){
      el.textContent=el.getAttribute('data-kn-orig');
    });
  }
  function rollMetrics(slide){
    if(motionOff()){restoreMetrics(slide);return;}
    slide.querySelectorAll('[data-role="metric"]').forEach(function(el){
      if(el.closest('[data-ovo-widget]')){return;}
      var orig=el.getAttribute('data-kn-orig');
      if(orig===null){orig=(el.textContent||'').trim();el.setAttribute('data-kn-orig',orig);}
      if(!orig||/[\/:~—–]/.test(orig)){return;}
      var m=/^([^0-9\-+]*)([\-+]?\d[\d,]*(?:\.\d+)?)(.*)$/.exec(orig);
      if(!m){return;}
      var prefix=m[1],numStr=m[2],suffix=m[3];
      var target=parseFloat(numStr.replace(/,/g,''));
      if(!isFinite(target)||target===0){return;}
      var dec=(numStr.indexOf('.')>=0)?(numStr.split('.')[1].length):0;
      var hasComma=numStr.indexOf(',')>=0;
      var startTs=0,dur=720;
      el.textContent=prefix+(dec>0?(0).toFixed(dec):'0')+suffix;
      function tick(ts){
        if(slide.getAttribute('data-active')!=='true'||motionOff()){el.textContent=orig;return;}
        if(!startTs){startTs=ts;}
        var t=Math.min(1,(ts-startTs)/dur);
        var eased=1-Math.pow(1-t,4);
        var val=target*eased;
        var s=dec>0?val.toFixed(dec):String(Math.round(val));
        if(hasComma){var parts=s.split('.');parts[0]=parts[0].replace(/\B(?=(\d{3})+(?!\d))/g,',');s=parts.join('.');}
        el.textContent=t>=1?orig:(prefix+s+suffix);
        if(t<1){requestAnimationFrame(tick);}
      }
      setTimeout(function(){if(slide.getAttribute('data-active')==='true'){requestAnimationFrame(tick);}},190);
    });
  }
  function syncProgress(){
    var bar=document.querySelector('[data-deck-progress]');
    if(bar&&visible.length){bar.style.transform='scaleX('+((current+1)/visible.length)+')';}
  }
  function toggleBuildMode(){
    buildMode=!buildMode;
    document.documentElement.setAttribute('data-build-mode',buildMode?'step':'auto');
    var btn=document.querySelector('[data-deck-build-btn]');
    if(btn){btn.classList.toggle('is-active',buildMode);}
    if(visible[current]){
      var items=prepSlideMotion(visible[current]);
      buildStep=buildMode?0:items.length;
    }
  }
  function replaySlide(){
    if(!visible[current]||motionOff()){return;}
    var sl=visible[current];
    sl.setAttribute('data-active','false');
    void sl.offsetWidth;
    prepSlideMotion(sl);
    sl.setAttribute('data-enter','init');
    sl.setAttribute('data-active','true');
    if(!buildMode){rollMetrics(sl);}
  }
  function stepNav(delta){
    if(!visible.length){return;}
    if(buildMode&&visible[current]){
      var items=[].slice.call(visible[current].querySelectorAll('[data-deck-item="1"]'));
      if(delta>0&&buildStep<items.length){
        items[buildStep].setAttribute('data-kn-built','1');
        buildStep+=1;
        return;
      }
      if(delta<0&&buildStep>0){
        buildStep-=1;
        items[buildStep].setAttribute('data-kn-built','0');
        return;
      }
    }
    show(current+delta);
  }
""".strip()
