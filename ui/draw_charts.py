"""Charts that draw themselves from midnight to midnight, the way a graph is drawn on a board.
Every point comes from the simulated day; afterwards the cursor reads any point. Visualization only."""
import json
import numpy as np

BLUE, WARM, ORANGE, RED, GREEN, GREY = "#6FA8DC", "#D9A441", "#D97B3F", "#E06A50", "#8FB39A", "#8A929C"


def _panels(day):
    x, s = day.series, day.settings
    step = max(1, int(round(600 / (x["hour"][1] - x["hour"][0]) / 3600)))        # one point every 10 minutes
    g = lambda a: [None if v != v else round(float(v), 4) for v in np.asarray(a, float)[::step]]
    liquid = s.rack_cooling == "liquid"
    dt_h = float(x["hour"][1] - x["hour"][0])
    bill = np.concatenate([[0.0], np.cumsum(0.5 * ((x["P_cool"] / 1e6 * x["price"])[1:] + (x["P_cool"] / 1e6 * x["price"])[:-1]) * dt_h)])
    temps = [dict(name="outdoor air", color=GREY, y=g(x["T_db"])),
             dict(name="coolant to cold plates" if liquid else "server inlet air", color=BLUE, y=g(x["T_inlet"])),
             dict(name="limit", color=RED, y=g(x["T_limit"]), dash=True)]
    if liquid:
        temps.insert(2, dict(name="GPU junction", color=WARM, y=g(x["T_junction"])))
    return dict(t=g(x["hour"]), events=[dict(t=e.t, title=e.title) for e in getattr(day, "events", ()) if e.title], panels=[
        dict(title="Temperatures", unit="°C", nd=1, series=temps),
        dict(title="Who carries the heat", unit="MW", nd=2, series=[
            dict(name="heat from the servers", color=GREY, y=g(x["Q_it"] / 1e6)),
            dict(name="outside air (free cooling)", color=BLUE, y=g(x["Q_fc"] / 1e6)),
            dict(name="chillers", color=WARM, y=g(x["Q_ch"] / 1e6)),
            dict(name="not removed", color=RED, y=g(x["shortfall"] / 1e6))]),
        dict(title="Electricity used for cooling", unit="MW", nd=3, series=[
            dict(name="compressors", color=WARM, y=g(x["W_comp"] / 1e6)),
            dict(name="pumps and fans", color=ORANGE, y=g((x["P_chw"] + x["P_cw"] + x["P_fans"] + x["P_crah"]) / 1e6))]),
        dict(title="Price and the cooling bill so far", unit="$", nd=0, series=[
            dict(name="cooling bill so far [$]", color=GREEN, y=g(bill)),
            dict(name="price [$/MWh] ×10", color=GREY, y=g(x["price"] * 10), dash=True)]),
    ])


def draw_html(day, seconds=7, ghost=None):
    """ghost: another run of the same day (an earlier attempt), drawn as faint lines behind this one."""
    d = _panels(day)
    if ghost is not None:
        for p, q in zip(d["panels"], _panels(ghost)["panels"]):
            for a, b in zip(p["series"], q["series"]):
                if a["name"] == b["name"] and not a.get("dash"):
                    a["g"] = b["y"]
    d["ghost"] = ghost is not None
    return _T.replace("__D__", json.dumps(d)).replace("__S__", str(seconds))


_T = r"""<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;background:transparent;overflow:hidden;color-scheme:dark;font-family:Inter,system-ui,sans-serif;color:#E6E8EB}
#g{display:grid;grid-template-columns:1fr 1fr;gap:14px} .p{background:#151A21;border:1px solid #2A313B;border-radius:8px;padding:10px 12px 6px}
.h{font-size:13px;font-weight:600;margin-bottom:2px} .lg{font-size:11.5px;color:#B4BAC2;display:flex;flex-wrap:wrap;gap:4px 12px;min-height:34px}
.lg b{font-family:'IBM Plex Mono',monospace;font-weight:400;color:#E6E8EB} .lg i{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:5px;vertical-align:middle}
#bar{display:flex;align-items:center;gap:12px;margin-bottom:10px} button{background:#1B2129;color:#E6E8EB;border:1px solid #3A4350;border-radius:6px;padding:6px 14px;font-size:13.5px;cursor:pointer}
button:hover{border-color:#6FA8DC} #clock{font-family:'IBM Plex Mono',monospace;font-size:20px;color:#6FA8DC} #note{font-size:12.5px;color:#8A929C}
text{font-family:'IBM Plex Mono',monospace;font-size:10px;fill:#8A929C}
</style></head><body><div id="w"><div id="bar"><button id="re">▶ Draw again</button><button id="sk">Show all</button><span id="clock">00:00</span>
<span id="note">The lines are drawn from midnight to midnight. Move the mouse over a graph to read any point.</span><span id="gn" style="font-size:12.5px;color:#D9A441"></span></div><div id="g"></div></div>
<script>
const D=__D__, SEC=__S__, W=520, H=190, L=44, R=10, T=8, B=22, n=D.t.length, NS="http://www.w3.org/2000/svg";
const X=h=>L+(W-L-R)*h/24, hh=h=>String(Math.floor(h)).padStart(2,"0")+":"+String(Math.round(h%1*60)%60).padStart(2,"0");
const P=D.panels.map((p,pi)=>{ const all=p.series.flatMap(s=>s.y.concat(s.g||[])).filter(v=>v!==null); let lo=Math.min(0,...all), hi=Math.max(...all); if(p.unit==="°C"){lo=Math.min(...all)-2;} hi+= (hi-lo)*0.08||1;
  const Y=v=>T+(H-T-B)*(1-(v-lo)/(hi-lo)); const d=document.createElement("div"); d.className="p";
  let s=`<div class="h">${p.title}</div><div class="lg" id="lg${pi}"></div><svg viewBox="0 0 ${W} ${H}" width="100%"><defs><clipPath id="c${pi}"><rect id="cr${pi}" x="0" y="0" width="0" height="${H}"/></clipPath></defs>`;
  for(let k=0;k<=4;k++){ const v=lo+(hi-lo)*k/4, y=Y(v); s+=`<line x1="${L}" x2="${W-R}" y1="${y}" y2="${y}" stroke="#20262E"/><text x="${L-6}" y="${y+3}" text-anchor="end">${p.unit==="$"?Math.round(v).toLocaleString():v.toFixed(p.nd>1?1:0)}</text>`; }
  for(let h=0;h<=24;h+=6) s+=`<text x="${X(h)}" y="${H-6}" text-anchor="${h===24?"end":"middle"}">${String(h).padStart(2,"0")}:00</text>`;
  D.events.forEach(e=>{ s+=`<line x1="${X(e.t)}" x2="${X(e.t)}" y1="${T}" y2="${H-B}" stroke="#E06A50" stroke-dasharray="3 4" opacity=".8"/>`; });
  p.series.forEach(q=>{ if(!q.g) return; let dd="", pen=false; q.g.forEach((v,i)=>{ if(v===null){pen=false;return;} dd+=(pen?"L":"M")+X(D.t[i]).toFixed(1)+" "+Y(v).toFixed(1); pen=true; });
    s+=`<path d="${dd}" fill="none" stroke="${q.color}" stroke-width="1.6" stroke-dasharray="2 4" opacity=".55"/>`; });
  s+=`<g clip-path="url(#c${pi})">`;
  p.series.forEach(q=>{ let dd="", pen=false; q.y.forEach((v,i)=>{ if(v===null){pen=false;return;} dd+=(pen?"L":"M")+X(D.t[i]).toFixed(1)+" "+Y(v).toFixed(1); pen=true; });
    s+=`<path d="${dd}" fill="none" stroke="${q.color}" stroke-width="${q.dash?1.4:2.2}" ${q.dash?'stroke-dasharray="5 4"':''} stroke-linejoin="round"/>`; });
  s+=`</g><line id="cu${pi}" y1="${T}" y2="${H-B}" stroke="#E6E8EB" stroke-width="1" opacity=".55"/>`+p.series.map((q,k)=>`<circle id="dt${pi}_${k}" r="3.6" fill="${q.color}" stroke="#0E1116"/>`).join("")+`</svg>`;
  d.innerHTML=s; document.getElementById("g").appendChild(d); return {p,Y,pi,svg:d.querySelector("svg")}; });
function show(f){ const i=Math.min(n-1,Math.max(0,Math.round(f))), h=D.t[i];
  document.getElementById("clock").textContent=hh(h);
  P.forEach(({p,Y,pi})=>{ document.getElementById("cu"+pi).setAttribute("x1",X(h)); document.getElementById("cu"+pi).setAttribute("x2",X(h));
    document.getElementById("lg"+pi).innerHTML=p.series.map((q,k)=>{ const v=q.y[i], c=document.getElementById(`dt${pi}_${k}`);
      if(v===null){c.setAttribute("opacity",0);} else {c.setAttribute("opacity",1);c.setAttribute("cx",X(h));c.setAttribute("cy",Y(v));}
      return `<span><i style="background:${q.color}"></i>${q.name} <b>${v===null?"off":(p.unit==="$"?Math.round(v).toLocaleString():v.toFixed(p.nd))}</b></span>`; }).join(""); }); }
function reveal(f){ P.forEach(({pi})=>document.getElementById("cr"+pi).setAttribute("width", f>=n-1?W:X(D.t[Math.floor(f)])+ (X(D.t[Math.min(n-1,Math.floor(f)+1)])-X(D.t[Math.floor(f)]))*(f%1))); }
if(D.ghost) document.getElementById("gn").textContent="Dotted lines: your last attempt.";
let raf=0, done=false;
function play(){ cancelAnimationFrame(raf); done=false; const t0=performance.now();
  (function step(now){ const f=Math.min(n-1,(now-t0)/(SEC*1000)*(n-1)); reveal(f); show(f); if(f<n-1) raf=requestAnimationFrame(step); else done=true; })(t0); }
document.getElementById("re").onclick=play;
document.getElementById("sk").onclick=()=>{ cancelAnimationFrame(raf); done=true; reveal(n-1); show(n-1); };
P.forEach(({svg})=>{ svg.addEventListener("mousemove",e=>{ if(!done) return; const r=svg.getBoundingClientRect(), h=((e.clientX-r.left)/r.width*W-L)/(W-L-R)*24; show(Math.max(0,Math.min(24,h))/24*(n-1)); }); });
function fit(){ try{ const fe=window.frameElement; if(!fe) return; const h=Math.ceil(document.getElementById("w").getBoundingClientRect().height)+6; if(Math.abs(parseFloat(fe.style.height||0)-h)>3){fe.style.height=h+"px";fe.setAttribute("height",h);} }catch(e){} }
try{ new ResizeObserver(fit).observe(document.getElementById("w")); }catch(e){} fit(); play();
</script></body></html>"""
