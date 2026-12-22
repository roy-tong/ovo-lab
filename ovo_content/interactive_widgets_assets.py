"""CSS & JS runtime assets for OVO interactive deck widgets.

Extracted from ``ovo_content.interactive_widgets`` to keep modules under 800 lines.
"""
from __future__ import annotations

INTERACTIVE_CSS = """
.ovo-widget{width:100%;height:100%;flex:1;min-height:360px;display:flex;flex-direction:column;gap:12px;box-sizing:border-box;color:var(--ink);font-family:var(--font-sans)}
.ovo-widget-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;font:500 18px/1.35 var(--font-sans);color:var(--muted)}
.ovo-widget-hint{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ovo-widget-readout{font:700 18px/1.2 var(--font-mono);color:var(--accent);flex:none}
.ovo-widget-cap{font:400 18px/1.4 var(--font-sans);color:var(--muted)}
.ovo-range{width:100%;accent-color:var(--accent);cursor:pointer;margin:0}
.ovo-chip{border:1px solid var(--line);background:color-mix(in srgb,var(--surface) 88%,transparent);color:var(--ink);font:600 15px/1.2 var(--font-mono);padding:7px 14px;border-radius:999px;cursor:pointer;transition:background .18s,border-color .18s,color .18s,transform .18s}
.ovo-chip:hover,.ovo-chip.is-active{background:var(--accent);border-color:var(--accent);color:var(--bg);transform:translateY(-1px)}
/* Before / After Auto-Sweep Luminous Wipe */
.ovo-ba-stage{position:relative;flex:1;min-height:360px;border-radius:12px;overflow:hidden;border:1px solid var(--line);background:var(--surface);box-shadow:0 24px 64px rgba(0,0,0,.32);user-select:none;touch-action:none}
.ovo-ba-layer{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;overflow:hidden}
.ovo-ba-layer--before{clip-path:inset(0 calc(100% - var(--ovo-split,50%)) 0 0);background:var(--surface-2,var(--surface))}
.ovo-ba-layer--before .ovo-ba-card{align-items:flex-start;text-align:left;padding:64px 52% 28px 34px}
.ovo-ba-layer--after .ovo-ba-card{align-items:flex-end;text-align:right;padding:64px 34px 28px 52%}
.ovo-ba-img{width:100%;height:100%;object-fit:cover;display:block;pointer-events:none}
.ovo-ba-svg{width:100%;height:100%;padding:14px;box-sizing:border-box;display:flex;align-items:center;justify-content:center}
.ovo-ba-svg svg{width:100%;height:100%;max-height:100%}
.ovo-ba-card{width:100%;height:100%;display:flex;flex-direction:column;justify-content:center;gap:12px;padding:30px;box-sizing:border-box}
.ovo-ba-card-lbl{font:700 18px/1.25 var(--font-mono);text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.ovo-ba-card-val{font:700 32px/1.15 var(--font-mono);color:var(--accent)}
.ovo-ba-card-cap{font:400 18px/1.45 var(--font-sans);color:var(--ink);max-width:26ch}
.ovo-ba-badge{position:absolute;top:16px;padding:7px 14px;border-radius:8px;background:rgba(10,14,18,.84);border:1px solid rgba(255,255,255,.16);color:#f5f7fa;font:600 15px/1.2 var(--font-mono);backdrop-filter:blur(8px);pointer-events:none;z-index:3}
.ovo-ba-badge--before{left:16px}
.ovo-ba-badge--after{right:16px}
.ovo-ba-divider{position:absolute;top:0;bottom:0;left:var(--ovo-split,50%);width:2px;background:var(--accent);transform:translateX(-1px);pointer-events:none;z-index:4;box-shadow:0 0 18px var(--accent),0 0 36px color-mix(in srgb,var(--accent) 55%,transparent)}
.ovo-ba-beam{position:absolute;inset:0 -18px;background:linear-gradient(90deg,transparent,color-mix(in srgb,var(--accent) 26%,transparent),transparent)}
.ovo-ba-knob{position:absolute;bottom:16px;left:50%;transform:translateX(-50%);width:36px;height:36px;border-radius:50%;background:var(--accent);color:var(--bg);display:flex;align-items:center;justify-content:center;font:700 16px/1 sans-serif;box-shadow:0 4px 18px rgba(0,0,0,.45)}
.ovo-ba-range{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:ew-resize;z-index:5}
/* Keynote Scenario Morph (Zero Sliders, Eased Rolling Numbers) */
.ovo-morph{background:linear-gradient(155deg,color-mix(in srgb,var(--surface) 94%,var(--accent) 6%),var(--surface));border:1px solid var(--line);border-radius:14px;padding:24px 28px;gap:18px;box-shadow:0 24px 64px rgba(0,0,0,.28);justify-content:space-between}
.ovo-morph-tabs{display:flex;gap:10px;flex-wrap:wrap}
.ovo-morph-tab{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--line);background:transparent;color:var(--muted);padding:9px 16px;border-radius:999px;font:600 16px/1.2 var(--font-sans);cursor:pointer;transition:all .24s cubic-bezier(.22,1,.36,1)}
.ovo-morph-tab-idx{font:700 13px/1 var(--font-mono);opacity:.7}
.ovo-morph-tab.is-active{background:var(--accent);border-color:var(--accent);color:var(--bg);box-shadow:0 6px 20px color-mix(in srgb,var(--accent) 35%,transparent)}
.ovo-morph-banner{display:flex;flex-direction:column;gap:6px;padding:12px 0 8px;border-bottom:1px solid var(--line)}
.ovo-morph-kicker{font:700 13px/1.2 var(--font-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--accent)}
.ovo-morph-headline{font:700 28px/1.22 var(--font-display);color:var(--ink)}
.ovo-morph-summary{font:400 18px/1.45 var(--font-sans);color:var(--muted)}
.ovo-morph-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;flex:1;align-content:stretch}
.ovo-morph-card{background:color-mix(in srgb,var(--bg) 72%,var(--surface));border:1px solid var(--line);border-radius:12px;padding:18px 20px;display:flex;flex-direction:column;justify-content:center;gap:10px;transition:border-color .3s,transform .3s,box-shadow .3s}
.ovo-morph-card.is-hi{border-color:var(--accent);background:linear-gradient(135deg,var(--accent-soft),color-mix(in srgb,var(--bg) 78%,var(--surface)));box-shadow:0 10px 30px color-mix(in srgb,var(--accent) 14%,transparent)}
.ovo-morph-card-top{display:flex;align-items:center;justify-content:space-between;gap:8px}
.ovo-morph-lbl{font:600 18px/1.25 var(--font-sans);color:var(--muted)}
.ovo-morph-delta{font:700 14px/1 var(--font-mono);color:var(--accent)}
.ovo-morph-val{font:700 40px/1.05 var(--font-mono);color:var(--ink);letter-spacing:-.03em;font-variant-numeric:tabular-nums}
.ovo-morph-card.is-hi .ovo-morph-val{color:var(--accent)}
.ovo-morph-track{height:8px;border-radius:999px;background:var(--line);overflow:hidden}
.ovo-morph-fill{height:100%;border-radius:999px;background:linear-gradient(90deg,var(--accent),color-mix(in srgb,var(--accent) 65%,#ffffff));transition:width .65s cubic-bezier(.22,1,.36,1)}
/* Parameter Simulator */
.ovo-sim{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:20px 24px;gap:16px}
.ovo-sim-head{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;padding-bottom:12px;border-bottom:1px solid var(--line)}
.ovo-sim-title{font:700 21px/1.25 var(--font-sans);color:var(--ink)}
.ovo-sim-sub{font:400 18px/1.38 var(--font-sans);color:var(--muted);margin-top:4px}
.ovo-sim-presets{display:flex;flex-wrap:wrap;gap:8px;justify-content:flex-end}
.ovo-sim-body{display:grid;grid-template-columns:1fr 1.15fr;gap:20px;flex:1;min-height:0;align-items:stretch}
.ovo-sim-controls{display:flex;flex-direction:column;justify-content:space-evenly;gap:14px;padding-right:18px;border-right:1px solid var(--line)}
.ovo-sim-ctrl{display:flex;flex-direction:column;gap:8px}
.ovo-sim-ctrl-top{display:flex;align-items:center;justify-content:space-between;font:600 18px/1.3 var(--font-sans);color:var(--ink)}
.ovo-sim-ctrl-val{font:700 18px/1.2 var(--font-mono);color:var(--accent)}
.ovo-sim-outputs{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-content:stretch}
.ovo-sim-out{background:var(--surface-2,var(--bg));border:1px solid var(--line);border-radius:10px;padding:16px 18px;display:flex;flex-direction:column;justify-content:center;gap:8px}
.ovo-sim-out.is-hi{border-color:var(--accent);background:var(--accent-soft)}
.ovo-sim-out-lbl{font:600 18px/1.25 var(--font-sans);color:var(--muted)}
.ovo-sim-out-val{font:700 30px/1.1 var(--font-mono);color:var(--ink);letter-spacing:-.02em}
.ovo-sim-out.is-hi .ovo-sim-out-val{color:var(--accent)}
.ovo-sim-track{height:7px;border-radius:999px;background:var(--line);overflow:hidden;margin-top:4px}
.ovo-sim-fill{height:100%;background:var(--accent);border-radius:999px;transition:width .25s ease-out}
.ovo-sim-note{font:400 15px/1.35 var(--font-sans);color:var(--muted)}
/* Cinema Reel & 60fps Spherical 360° Panorama */
.ovo-scrub-stage{position:relative;flex:1;min-height:360px;border-radius:12px;overflow:hidden;border:1px solid var(--line);background:#090d11;box-shadow:0 24px 64px rgba(0,0,0,.35);cursor:grab;user-select:none;touch-action:none}
.ovo-scrub-stage:active{cursor:grabbing}
.ovo-scrub-frame{position:absolute;inset:0;display:none;align-items:center;justify-content:center;overflow:hidden}
.ovo-scrub-frame.is-active{display:flex}
.ovo-scrub-img,.ovo-pano-canvas{width:100%;height:100%;object-fit:cover;display:block;pointer-events:none}
.ovo-pano-canvas{position:absolute;inset:0;opacity:0;transition:opacity .25s ease}
.ovo-pano-canvas.is-ready{opacity:1}
.ovo-scrub-svg{width:100%;height:100%;padding:14px;box-sizing:border-box;display:flex;align-items:center;justify-content:center}
.ovo-scrub-svg svg{width:100%;height:100%}
.ovo-scrub-badge{position:absolute;left:16px;top:16px;padding:7px 14px;border-radius:8px;background:rgba(9,13,17,.82);border:1px solid rgba(255,255,255,.16);color:#f5f7fa;font:600 15px/1.2 var(--font-mono);backdrop-filter:blur(8px);pointer-events:none;z-index:3}
.ovo-scrub-metric{position:absolute;right:16px;top:16px;padding:7px 14px;border-radius:8px;background:var(--accent);color:var(--bg);font:700 15px/1.2 var(--font-mono);pointer-events:none;z-index:3;box-shadow:0 4px 16px rgba(0,0,0,.3)}
.ovo-scrub-progress{position:absolute;left:0;right:0;bottom:0;height:4px;background:rgba(255,255,255,.12);z-index:4;pointer-events:none}
.ovo-scrub-progress-fill{height:100%;width:0%;background:var(--accent);transition:width .08s linear;box-shadow:0 0 12px var(--accent)}
.ovo-scrub-bar{display:flex;align-items:center;gap:10px}
.ovo-scrub-bar--sleek{justify-content:flex-end}
.ovo-scrub-presets{display:flex;gap:8px;flex:none}
/* Frameless Architectural / Fashion-Editorial Widget Mode (Zero Nested Rounded Cards, Zero Glow, Zero Blur) */
[data-frameless="1"] .ovo-chip,.ovo-widget[data-ovo-frameless="1"] .ovo-chip{border-radius:0;background:transparent;border:1px solid var(--line);font:600 13.5px/1.15 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;padding:6px 12px}
[data-frameless="1"] .ovo-chip:hover,[data-frameless="1"] .ovo-chip.is-active,.ovo-widget[data-ovo-frameless="1"] .ovo-chip:hover,.ovo-widget[data-ovo-frameless="1"] .ovo-chip.is-active{background:var(--ink);border-color:var(--ink);color:var(--bg);transform:none}
[data-frameless="1"] .ovo-ba-stage,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-stage{border-radius:0;box-shadow:none;border:1px solid var(--line-strong);background:transparent}
[data-frameless="1"] .ovo-ba-layer--before,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-layer--before{background:var(--surface-2,var(--surface))}
[data-frameless="1"] .ovo-ba-badge,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-badge{border-radius:0;backdrop-filter:none;background:var(--ink);color:var(--bg);border:none;font:600 13px/1.15 var(--font-mono);letter-spacing:.08em;text-transform:uppercase;padding:5px 10px}
[data-frameless="1"] .ovo-ba-divider,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-divider{width:1px;box-shadow:none;background:var(--accent)}
[data-frameless="1"] .ovo-ba-beam,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-beam{display:none}
[data-frameless="1"] .ovo-ba-knob,.ovo-widget[data-ovo-frameless="1"] .ovo-ba-knob{width:28px;height:28px;border-radius:0;box-shadow:none;background:var(--ink);color:var(--bg);border:1px solid var(--accent);font:600 13px/1 var(--font-mono)}
[data-frameless="1"] .ovo-morph,.ovo-widget[data-ovo-frameless="1"].ovo-morph{background:transparent;border:none;border-top:1.5px solid var(--line-strong);border-radius:0;padding:18px 0 0;box-shadow:none;gap:20px}
[data-frameless="1"] .ovo-morph-tabs,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-tabs{gap:0;border-bottom:1px solid var(--line)}
[data-frameless="1"] .ovo-morph-tab,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-tab{border:none;border-bottom:2px solid transparent;border-radius:0;padding:10px 18px 12px 0;margin-right:18px;background:transparent;color:var(--muted);font:600 18px/1.25 var(--font-sans);letter-spacing:.01em;text-transform:none}
[data-frameless="1"] .ovo-morph-tab.is-active,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-tab.is-active{background:transparent;color:var(--ink);border-bottom-color:var(--accent);box-shadow:none}
[data-frameless="1"] .ovo-morph-grid,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-grid{display:flex;flex-direction:column;gap:0;flex:1}
[data-frameless="1"] .ovo-morph-card,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-card{flex:1;background:transparent;border:none;border-top:1px solid var(--line);border-radius:0;padding:18px 0;box-shadow:none;justify-content:center;gap:12px}
[data-frameless="1"] .ovo-morph-card:first-child,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-card:first-child{border-top:none}
[data-frameless="1"] .ovo-morph-card.is-hi,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-card.is-hi{background:transparent;border-top:2px solid var(--accent);box-shadow:none}
[data-frameless="1"] .ovo-morph-val,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-val{font:700 54px/1.02 var(--font-display);letter-spacing:-.03em}
[data-frameless="1"] .ovo-morph-track,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-track{height:2px;border-radius:0;background:var(--line)}
[data-frameless="1"] .ovo-morph-fill,.ovo-widget[data-ovo-frameless="1"] .ovo-morph-fill{border-radius:0;background:var(--accent)}
[data-frameless="1"] .ovo-sim,.ovo-widget[data-ovo-frameless="1"].ovo-sim{background:transparent;border:none;border-top:1.5px solid var(--line-strong);border-bottom:1px solid var(--line);border-radius:0;padding:16px 0;box-shadow:none}
[data-frameless="1"] .ovo-sim-outputs,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-outputs{gap:0 24px}
[data-frameless="1"] .ovo-sim-out,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-out{background:transparent;border:none;border-top:1px solid var(--line);border-radius:0;padding:18px 0 12px;justify-content:flex-start}
[data-frameless="1"] .ovo-sim-out.is-hi,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-out.is-hi{background:transparent;border-top:2px solid var(--accent)}
[data-frameless="1"] .ovo-sim-track,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-track{height:2px;border-radius:0;background:var(--line)}
[data-frameless="1"] .ovo-sim-fill,.ovo-widget[data-ovo-frameless="1"] .ovo-sim-fill{border-radius:0;background:var(--accent)}
[data-frameless="1"] .ovo-scrub-stage,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-stage{border-radius:0;box-shadow:none;border:1px solid var(--line-strong)}
[data-frameless="1"] .ovo-scrub-badge,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-badge,[data-frameless="1"] .ovo-scrub-metric,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-metric{border-radius:0;backdrop-filter:none;box-shadow:none;padding:5px 10px;font-size:13px;letter-spacing:.08em}
[data-frameless="1"] .ovo-scrub-progress,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-progress{height:2px}
[data-frameless="1"] .ovo-scrub-progress-fill,.ovo-widget[data-ovo-frameless="1"] .ovo-scrub-progress-fill{box-shadow:none}
@media (prefers-reduced-motion:reduce){.ovo-morph-fill,.ovo-sim-fill,.ovo-scrub-progress-fill{transition:none!important}}
@media print{.ovo-widget-controls,.ovo-ba-range,.ovo-scrub-progress{display:none!important}}
""".strip()


INTERACTIVE_JS = """
(function(){
  var reducedMotion=document.documentElement.getAttribute('data-hud')==='0'||!!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  function isSlideActive(el){
    var sl=el.closest&&el.closest('.slide');
    return !sl||sl.getAttribute('data-active')==='true';
  }
  function tokenize(expr){
    var out=[],i=0,s=String(expr||'');
    while(i<s.length){
      var ch=s[i];
      if(/\\s/.test(ch)){i++;continue;}
      if(/[0-9.]/.test(ch)){
        var j=i;while(j<s.length&&/[0-9.]/.test(s[j])){j++;}
        out.push({t:'N',v:parseFloat(s.slice(i,j))});i=j;continue;
      }
      if(/[A-Za-z_]/.test(ch)){
        var k=i;while(k<s.length&&/[A-Za-z0-9_]/.test(s[k])){k++;}
        out.push({t:'I',v:s.slice(i,k)});i=k;continue;
      }
      if('+-*/^(),'.indexOf(ch)>=0){out.push({t:'O',v:ch});i++;continue;}
      return [];
    }
    return out;
  }
  function evalExpr(expr,env){
    var toks=tokenize(expr),pos=0;
    function peek(){return pos<toks.length?toks[pos]:null;}
    function take(){return toks[pos++];}
    function parseAdd(){
      var v=parseMul();
      while(peek()&&peek().t==='O'&&(peek().v==='+'||peek().v==='-')){
        var op=take().v,r=parseMul();v=op==='+'?v+r:v-r;
      }
      return v;
    }
    function parseMul(){
      var v=parsePow();
      while(peek()&&peek().t==='O'&&(peek().v==='*'||peek().v==='/')){
        var op=take().v,r=parsePow();
        v=op==='*'?v*r:(Math.abs(r)>1e-12?v/r:0);
      }
      return v;
    }
    function parsePow(){
      var b=parseUnary();
      if(peek()&&peek().t==='O'&&peek().v==='^'){take();return Math.pow(b,parsePow());}
      return b;
    }
    function parseUnary(){
      if(peek()&&peek().t==='O'&&peek().v==='-'){take();return -parseUnary();}
      if(peek()&&peek().t==='O'&&peek().v==='+'){take();return parseUnary();}
      return parsePrimary();
    }
    function parsePrimary(){
      var tk=peek();if(!tk){return 0;}
      if(tk.t==='N'){take();return tk.v;}
      if(tk.t==='I'){
        var name=take().v;
        if(peek()&&peek().t==='O'&&peek().v==='('){
          take();var args=[];
          if(!(peek()&&peek().v===')')){
            args.push(parseAdd());
            while(peek()&&peek().v===','){take();args.push(parseAdd());}
          }
          if(peek()&&peek().v===')'){take();}
          if(name==='abs'){return Math.abs(args[0]||0);}
          if(name==='min'){return Math.min.apply(null,args);}
          if(name==='max'){return Math.max.apply(null,args);}
          if(name==='round'){
            var p=Math.pow(10,args.length>1?Math.round(args[1]):0);
            return Math.round((args[0]||0)*p)/p;
          }
          return 0;
        }
        return Object.prototype.hasOwnProperty.call(env,name)?Number(env[name]):0;
      }
      if(tk.t==='O'&&tk.v==='('){take();var v=parseAdd();if(peek()&&peek().v===')'){take();}return v;}
      return 0;
    }
    var res=parseAdd();
    return isFinite(res)?res:0;
  }
  function fmtNum(val,prefix,unit,decimals){
    var d=Math.max(0,Math.min(4,Number(decimals)||0));
    var n=isFinite(val)?val:0;
    var s=d===0?Math.round(n).toLocaleString('en-US'):n.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
    return (prefix||'')+s+(unit||'');
  }
  var registry=[];
  document.querySelectorAll('[data-ovo-widget]').forEach(function(el,idx){
    var kind=el.getAttribute('data-ovo-widget');
    if(kind==='before_after_slider'){
      var bcfg={};
      try{bcfg=JSON.parse(el.getAttribute('data-ovo-config')||'{}');}catch(e){bcfg={};}
      var range=el.querySelector('.ovo-ba-range');
      var pctEl=el.querySelector('[data-ovo-ba-pct]');
      var manual=false,rafId=0,startTs=0;
      function setSplit(v){
        var cl=Math.max(5,Math.min(95,Number(v)||50));
        el.style.setProperty('--ovo-split',cl.toFixed(1)+'%');
        if(range){range.value=String(Math.round(cl));}
        if(pctEl){pctEl.textContent=Math.round(cl)+'%';}
      }
      if(range){
        range.addEventListener('pointerdown',function(){manual=true;});
        range.addEventListener('input',function(){manual=true;setSplit(range.value);});
      }
      function sweepStep(ts){
        if(!manual&&!reducedMotion&&bcfg.autoplay!==false){
          if(isSlideActive(el)){
            if(!startTs){startTs=ts;}
            var dur=Math.max(1800,Number(bcfg.duration_ms)||3600);
            var phase=((ts-startTs)%dur)/dur;
            var wave=0.5-0.5*Math.cos(phase*Math.PI*2);
            setSplit(14+wave*72);
          }else{startTs=0;}
          rafId=requestAnimationFrame(sweepStep);
        }
      }
      if(!reducedMotion&&bcfg.autoplay!==false){rafId=requestAnimationFrame(sweepStep);}
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,ready:true,setSplit:setSplit});
    }else if(kind==='scenario_morph'){
      var mcfg={};
      try{mcfg=JSON.parse(el.getAttribute('data-ovo-config')||'{}');}catch(e){mcfg={};}
      var scs=mcfg.scenarios||[];
      var curIdx=mcfg.initial_index||0,curVals=[],animRaf=0,autoTimer=null,userLocked=false;
      if(scs[curIdx]){(scs[curIdx].metrics||[]).forEach(function(m,i){curVals[i]=Number(m.value)||0;});}
      function applyScenario(nextIdx,animate){
        if(!scs.length){return;}
        curIdx=((nextIdx%scs.length)+scs.length)%scs.length;
        var sc=scs[curIdx];
        el.querySelectorAll('[data-ovo-morph-tab]').forEach(function(t){
          t.classList.toggle('is-active',parseInt(t.getAttribute('data-ovo-morph-tab')||'0',10)===curIdx);
        });
        var kEl=el.querySelector('[data-ovo-morph-kicker]');if(kEl){kEl.textContent=sc.kicker||'';}
        var hEl=el.querySelector('[data-ovo-morph-head]');if(hEl){hEl.textContent=sc.headline||'';}
        var sEl=el.querySelector('[data-ovo-morph-sum]');if(sEl){sEl.textContent=sc.summary||'';}
        var ms=sc.metrics||[];
        var fromVals=ms.map(function(m,i){return curVals[i]!==undefined?curVals[i]:(Number(m.value)||0);});
        var toVals=ms.map(function(m){return Number(m.value)||0;});
        ms.forEach(function(m,i){
          var lEl=el.querySelector('[data-ovo-morph-lbl="'+i+'"]');if(lEl){lEl.textContent=m.label||'';}
          var dEl=el.querySelector('[data-ovo-morph-delta="'+i+'"]');if(dEl){dEl.textContent=m.delta||'';}
          var bEl=el.querySelector('[data-ovo-morph-bar="'+i+'"]');
          if(bEl&&m.bar_max>0){bEl.style.width=Math.max(4,Math.min(100,(toVals[i]/m.bar_max)*100)).toFixed(1)+'%';}
        });
        if(animRaf){cancelAnimationFrame(animRaf);}
        if(!animate||reducedMotion){
          ms.forEach(function(m,i){
            curVals[i]=toVals[i];
            var vEl=el.querySelector('[data-ovo-morph-val="'+i+'"]');
            if(vEl){vEl.textContent=fmtNum(toVals[i],m.prefix,m.unit,m.decimals);}
          });
          return;
        }
        var t0=performance.now(),dur=620;
        function tick(now){
          var u=Math.min(1,(now-t0)/dur);
          var ease=1-Math.pow(1-u,3);
          ms.forEach(function(m,i){
            var v=fromVals[i]+(toVals[i]-fromVals[i])*ease;
            curVals[i]=v;
            var vEl=el.querySelector('[data-ovo-morph-val="'+i+'"]');
            if(vEl){vEl.textContent=fmtNum(v,m.prefix,m.unit,m.decimals);}
          });
          if(u<1){animRaf=requestAnimationFrame(tick);}
        }
        animRaf=requestAnimationFrame(tick);
      }
      el.querySelectorAll('[data-ovo-morph-tab]').forEach(function(btn){
        btn.addEventListener('click',function(){
          userLocked=true;
          if(autoTimer){clearInterval(autoTimer);autoTimer=null;}
          applyScenario(parseInt(btn.getAttribute('data-ovo-morph-tab')||'0',10),true);
        });
      });
      if(!reducedMotion&&mcfg.autoplay!==false&&scs.length>1){
        autoTimer=setInterval(function(){
          if(!userLocked&&isSlideActive(el)){applyScenario(curIdx+1,true);}
        },Math.max(2200,Number(mcfg.interval_ms)||3800));
      }
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,ready:true,setScenario:function(i){applyScenario(i,true);}});
    }else if(kind==='param_simulator'){
      var cfg={};
      try{cfg=JSON.parse(el.getAttribute('data-ovo-config')||'{}');}catch(e){cfg={};}
      var env={};
      (cfg.controls||[]).forEach(function(c){env[c.id]=Number(c.value)||0;});
      function recalc(){
        (cfg.controls||[]).forEach(function(c){
          var valEl=el.querySelector('[data-ovo-ctrl-val="'+c.id+'"]');
          var inp=el.querySelector('[data-ovo-ctrl="'+c.id+'"]');
          if(inp){inp.value=String(env[c.id]);}
          if(valEl){valEl.textContent=fmtNum(env[c.id],c.prefix,c.unit,c.decimals);}
        });
        (cfg.outputs||[]).forEach(function(o){
          var v=evalExpr(o.expr,env);
          env[o.id]=v;
          var outEl=el.querySelector('[data-ovo-out-val="'+o.id+'"]');
          if(outEl){outEl.textContent=fmtNum(v,o.prefix,o.unit,o.decimals);}
          var barEl=el.querySelector('[data-ovo-out-bar="'+o.id+'"]');
          if(barEl&&o.bar_max>0){barEl.style.width=Math.max(0,Math.min(100,(v/o.bar_max)*100)).toFixed(1)+'%';}
        });
      }
      el.querySelectorAll('[data-ovo-ctrl]').forEach(function(inp){
        inp.addEventListener('input',function(){
          env[inp.getAttribute('data-ovo-ctrl')]=parseFloat(inp.value)||0;
          el.querySelectorAll('[data-ovo-preset]').forEach(function(b){b.classList.remove('is-active');});
          recalc();
        });
      });
      el.querySelectorAll('[data-ovo-preset]').forEach(function(btn){
        btn.addEventListener('click',function(){
          var p=(cfg.presets||[])[parseInt(btn.getAttribute('data-ovo-preset')||'0',10)];
          if(!p||!p.values){return;}
          Object.keys(p.values).forEach(function(k){env[k]=Number(p.values[k]);});
          el.querySelectorAll('[data-ovo-preset]').forEach(function(b){b.classList.toggle('is-active',b===btn);});
          recalc();
        });
      });
      recalc();
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,ready:true,getValues:function(){return Object.assign({},env);}});
    }else if(kind==='frame_scrubber'){
      var scfg={};
      try{scfg=JSON.parse(el.getAttribute('data-ovo-config')||'{}');}catch(e){scfg={};}
      var mode=scfg.mode||'sequence';
      var frames=[].slice.call(el.querySelectorAll('[data-ovo-frame]'));
      var stage=el.querySelector('[data-ovo-drag-stage]');
      var lbl=el.querySelector('[data-ovo-scrub-label]');
      var cap=el.querySelector('[data-ovo-scrub-cap]');
      var met=el.querySelector('[data-ovo-scrub-metric]');
      var prog=el.querySelector('[data-ovo-scrub-prog]');
      var cur=scfg.initial_index||0,yaw=Number(scfg.initial_yaw)||0;
      var playing=!reducedMotion&&scfg.autoplay!==false,dir=1,lastTick=0,dragging=false;
      /* 60fps Canvas spherical equirectangular reprojection for panorama mode */
      var panoCanvas=el.querySelector('.ovo-pano-canvas');
      var panoCtx=panoCanvas&&panoCanvas.getContext?panoCanvas.getContext('2d'):null;
      var panoBuf=null,panoSw=0,panoSh=0,panoMap=null;
      if(mode==='panorama'&&panoCanvas&&panoCtx){
        var pSrc=panoCanvas.getAttribute('data-ovo-pano-src')||'';
        if(pSrc){
          var pImg=new Image();
          pImg.onload=function(){
            var off=document.createElement('canvas');
            off.width=panoSw=pImg.width;off.height=panoSh=pImg.height;
            var oc=off.getContext('2d');oc.drawImage(pImg,0,0);
            try{panoBuf=new Uint32Array(oc.getImageData(0,0,panoSw,panoSh).data.buffer);}catch(e){panoBuf=null;}
            if(panoBuf){
              var w=panoCanvas.width,h=panoCanvas.height;
              panoMap=new Int32Array(w*h);
              var halfFov=(Number(scfg.hfov_deg)||86)*Math.PI/360;
              var f=(w/2)/Math.tan(halfFov);
              for(var x=0;x<w;x++){
                var a=(x+0.5-w/2)/f;
                var lon=Math.floor((0.5+Math.atan(a)/(2*Math.PI))*panoSw);
                if(lon<0){lon=0;}if(lon>=panoSw){lon=panoSw-1;}
                var len=Math.hypot(a,1)*f;
                for(var y=0;y<h;y++){
                  var lat=Math.floor((0.5+Math.atan((y+0.5-h/2)/len)/Math.PI)*panoSh);
                  if(lat<0){lat=0;}if(lat>=panoSh){lat=panoSh-1;}
                  panoMap[y*w+x]=lat*panoSw+lon;
                }
              }
              panoCanvas.classList.add('is-ready');
              renderPano(yaw);
            }
          };
          pImg.src=pSrc;
        }
      }
      function renderPano(yDeg){
        yaw=((Number(yDeg)||0)%360+360)%360;
        if(lbl){lbl.textContent='360° · '+Math.round(yaw)+'°';}
        if(prog){prog.style.width=((yaw/360)*100).toFixed(1)+'%';}
        var pr=el.querySelector('[data-ovo-pano-range]');if(pr){pr.value=String(Math.round(yaw));}
        if(!panoBuf||!panoMap||!panoCtx){return;}
        var w=panoCanvas.width,h=panoCanvas.height;
        var dest=panoCtx.createImageData(w,h),out=new Uint32Array(dest.data.buffer);
        var shift=Math.round(panoSw*yaw/360)%panoSw;
        for(var i=0;i<out.length;i++){
          var a=panoMap[i];
          var col=a%panoSw;
          out[i]=panoBuf[a+shift-(col+shift>=panoSw?panoSw:0)];
        }
        panoCtx.putImageData(dest,0,0);
      }
      function setFrame(next){
        if(!frames.length){return;}
        cur=((next%frames.length)+frames.length)%frames.length;
        frames.forEach(function(f,i){f.classList.toggle('is-active',i===cur);});
        var sr=el.querySelector('[data-ovo-scrub-range]');if(sr){sr.value=String(cur);}
        if(prog){prog.style.width=(frames.length>1?(cur/(frames.length-1))*100:100).toFixed(1)+'%';}
        var m=(scfg.frames||[])[cur]||{};
        var ang=m.angle_deg!==null&&m.angle_deg!==undefined?' · '+m.angle_deg+'°':'';
        if(lbl){lbl.textContent=(m.label||((cur+1)+'/'+frames.length))+ang;}
        if(cap&&m.caption){cap.textContent=m.caption;}
        if(met){
          if(m.metric){met.textContent=m.metric;met.hidden=false;}
          else{met.hidden=true;}
        }
      }
      var sr=el.querySelector('[data-ovo-scrub-range]');
      if(sr){sr.addEventListener('input',function(){playing=false;setFrame(parseInt(sr.value,10)||0);});}
      var pr=el.querySelector('[data-ovo-pano-range]');
      if(pr){pr.addEventListener('input',function(){playing=false;renderPano(pr.value);});}
      el.querySelectorAll('[data-ovo-jump]').forEach(function(btn){
        btn.addEventListener('click',function(){playing=false;setFrame(parseInt(btn.getAttribute('data-ovo-jump')||'0',10));});
      });
      el.querySelectorAll('[data-ovo-yaw]').forEach(function(btn){
        btn.addEventListener('click',function(){playing=false;renderPano(parseFloat(btn.getAttribute('data-ovo-yaw')||'0'));});
      });
      var playBtn=el.querySelector('[data-ovo-play]');
      if(playBtn){
        playBtn.addEventListener('click',function(){
          playing=!playing;
          playBtn.textContent=playing?'暂停':'播放';
          playBtn.classList.toggle('is-active',playing);
        });
      }
      if(stage){
        var startX=0,startVal=0,moved=false;
        stage.addEventListener('pointerdown',function(ev){
          dragging=true;moved=false;startX=ev.clientX;startVal=mode==='panorama'?yaw:cur;
          if(stage.setPointerCapture){try{stage.setPointerCapture(ev.pointerId);}catch(e){}}
        });
        stage.addEventListener('pointermove',function(ev){
          if(!dragging){return;}
          var dx=ev.clientX-startX;
          if(Math.abs(dx)>6){moved=true;playing=false;}
          if(mode==='panorama'){renderPano(startVal-(dx*0.32));}
          else if(frames.length>1){setFrame(startVal+Math.round(dx/28));}
        });
        stage.addEventListener('pointerup',function(){
          if(dragging&&!moved){playing=!playing;}
          dragging=false;
        });
        stage.addEventListener('pointercancel',function(){dragging=false;});
      }
      var stepMs=Math.max(40,Math.round(1000/(Number(scfg.fps)||12)));
      var dps=Number(scfg.pano_speed_dps)||26;
      var pauseUntil=0;
      function autoLoop(ts){
        if(playing&&!dragging&&isSlideActive(el)){
          if(mode==='panorama'){
            if(lastTick&&panoBuf){renderPano(yaw+((ts-lastTick)/1000)*dps);}
            lastTick=ts;
          }else if(frames.length>1){
            if(ts>=pauseUntil&&ts-lastTick>=stepMs){
              lastTick=ts;
              var nxt=cur+dir;
              if(scfg.ping_pong!==false){
                if(nxt>=frames.length-1){setFrame(frames.length-1);dir=-1;pauseUntil=ts+1100;}
                else if(nxt<=0){setFrame(0);dir=1;pauseUntil=ts+900;}
                else{setFrame(nxt);}
              }else{setFrame(nxt);}
            }
          }
        }else{lastTick=ts;}
        requestAnimationFrame(autoLoop);
      }
      if(mode==='panorama'){renderPano(yaw);}else{setFrame(cur);}
      if(!reducedMotion){requestAnimationFrame(autoLoop);}
      el.setAttribute('data-widget-ready','1');
      registry.push({index:idx,kind:kind,mode:mode,ready:true,setFrame:setFrame,setYaw:renderPano});
    }
  });
  window.__ovoInteractive=registry;
})();
""".strip()
