"""Builds the three organizer-dashboard mockups (static HTML, sample numbers) from the real Beach, Please! site config.

  python mockups/organizer/build.py     ->  a_inspired.html, b_neutral.html, c_festival.html next to this file

Mockups only: nothing here is loaded by the app. The map geometry is the app's own (app/config/festival.beachplease.json)."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / "../../app/config/festival.beachplease.json").resolve().read_text(encoding="utf-8"))

# sample moment: just after "Surge at the main stage" (numbers from a real local run)
OCC = {"main_front": 2027, "main_back": 512, "bar_vip": 13, "bar_12": 14, "arena": 254, "bar_13": 41, "ultra_vip": 61}
LABEL_AT = {"main_front": (375, 505, "-50%,-50%"), "main_back": (375, 192, "-50%,-112%"), "bar_vip": (228, 108, "-40%,-125%"), "bar_12": (678, 114, "-50%,-125%"),
            "arena": (930, 348, "-40%,-118%"), "bar_13": (705, 290, "-96%,-60%"), "ultra_vip": (708, 450, "-50%,18%")}


def pts(poly):
    return " ".join(f"{x:.0f},{y:.0f}" for x, y in poly)


def plane(theme):
    g = CFG["map"]["ground"]
    out = [f'<svg class="ground" viewBox="0 0 1020 585" aria-hidden="true"><defs>'
           f'<filter id="heat" x="-40%" y="-40%" width="180%" height="180%"><feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="3" seed="7" result="n"/>'
           f'<feDisplacementMap in="SourceGraphic" in2="n" scale="26"/><feGaussianBlur stdDeviation="7"/></filter>'
           f'<filter id="core" x="-60%" y="-60%" width="220%" height="220%"><feTurbulence type="fractalNoise" baseFrequency="0.05" numOctaves="2" seed="3" result="n"/>'
           f'<feDisplacementMap in="SourceGraphic" in2="n" scale="34"/><feGaussianBlur stdDeviation="9"/></filter>'
           f'<radialGradient id="fade" cx="48%" cy="55%" r="62%"><stop offset="62%" stop-color="#fff"/><stop offset="100%" stop-color="#000"/></radialGradient>'
           f'<mask id="edge"><rect x="-200" y="-200" width="1420" height="985" fill="url(#fade)"/></mask></defs><g mask="url(#edge)">'
           f'<image class="plan" href="../../sim/assets/bp_ground.png" x="{g["x"]}" y="{g["y"]}" width="{g["width"]}" height="{g["height"]}" preserveAspectRatio="none"/>']
    for b in CFG["map"]["backdrop"]:
        if b["name"] == "Site outline":
            continue
        cls = "bld stage" if "Stage" in b["name"] and "wing" not in b["name"] else "bld"
        out.append(f'<polygon class="{cls}" points="{pts(b["poly"])}"/>')
    for z in CFG["zones"]:
        f = OCC[z["id"]] / z["capacity"]
        xs = [p[0] for p in z["shape"]]; ys = [p[1] for p in z["shape"]]
        x, y, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        lvl = "hot" if f > 0.7 else "warm" if f > 0.19 else "cool"
        out.append(f'<rect class="heat {lvl}" filter="url(#heat)" x="{x + 6}" y="{y + 6}" width="{w - 12}" height="{h - 12}" rx="10"/>')
        if lvl == "hot":
            out.append(f'<ellipse class="heat core" filter="url(#core)" cx="{x + w * .56}" cy="{y + h * .3}" rx="{w * .3}" ry="{h * .2}"/>'
                       f'<ellipse class="heat core" filter="url(#core)" cx="{x + w * .3}" cy="{y + h * .68}" rx="{w * .16}" ry="{h * .12}"/>')
        out.append(f'<polygon class="zone {lvl}" points="{pts(z["shape"])}"/>')
    out.append('<path class="flow" d="M375 372 C 330 300, 280 230, 232 140"/><path class="flow" d="M410 228 C 520 300, 600 400, 700 408"/>'
               '<circle class="dot" cx="318" cy="262" r="5"/><circle class="dot" cx="262" cy="178" r="5"/><circle class="dot" cx="520" cy="304" r="5"/><circle class="dot" cx="628" cy="392" r="5"/>')
    out.append("</g></svg>")
    for z in CFG["zones"]:
        x, y, _ = LABEL_AT[z["id"]]
        out.append(f'<i class="anc" data-for="{z["id"]}" style="left:{x / 10.2:.2f}%;top:{y / 5.85:.2f}%"></i>')
    return "\n".join(out)


def labels():
    out = []
    for z in CFG["zones"]:
        f = OCC[z["id"]] / z["capacity"]
        hot = f > 0.7
        out.append(f'<div class="lab{" hot" if hot else ""}" id="lab-{z["id"]}" style="translate:{LABEL_AT[z["id"]][2].replace(",", " ")}"><div class="card">'
                   f'<span class="nm">{z["name"]}</span><span class="row"><b class="pct">{round(f * 100)}%</b>'
                   f'<span class="ppl">{OCC[z["id"]]:,} people</span></span>{"<span class=pill>Crowded</span>" if hot else ""}</div></div>')
    return "\n".join(out)


QUESTS = """
<section class="quests" aria-labelledby="q-h">
  <header class="qhead"><h2 id="q-h">Quests</h2><span class="count">1 to approve · 1 live</span></header>
  <h3>Waiting for your approval</h3>
  <article class="quest draft">
    <p class="kind">Go quest · proof is a wristband tap</p>
    <h4>Skip the crush: VIP bars</h4>
    <p class="why">Front pen at 1.10 people/m² on camera. VIP bars are quiet: 0 taps a minute.</p>
    <p class="route"><span>Stage A · Front pen</span><svg viewBox="0 0 24 12" aria-hidden="true"><path d="M1 6h20M16 1l5 5-5 5"/></svg><span>VIP bars</span><em>3 min walk</em></p>
    <dl><div><dt>Reward</dt><dd>A free drink</dd></div><div><dt>Slots</dt><dd>24</dd></div><div><dt>Offered to</dt><dd>whole groups</dd></div></dl>
    <div class="actions"><button class="go" type="button">Approve</button><button type="button">Edit</button><button type="button">Reject</button></div>
  </article>
  <h3>Live</h3>
  <article class="quest live">
    <p class="kind">Clip quest · proof is a video</p>
    <h4>Film the festival, not the stage</h4>
    <p class="route"><span>Stage A · Field</span><svg viewBox="0 0 24 12" aria-hidden="true"><path d="M1 6h20M16 1l5 5-5 5"/></svg><span>Ultra VIP deck</span><em>2.5 min walk</em></p>
    <div class="prog" role="img" aria-label="49 of 107 accepted, 22 arrived"><i style="width:45.8%"></i><i class="in" style="width:20.6%"></i></div>
    <p class="nums"><b>49</b> of 107 accepted · <b>22</b> arrived <span class="sim">simulated</span><span class="left">1:56 left</span></p>
  </article>
</section>"""

SEES = """
<section class="sees" aria-labelledby="s-h">
  <h2 id="s-h">What the computer sees</h2>
  <figure class="cam"><img src="../../sim/evidence/feed_frame.jpg" alt="Fixed camera over the main stage field"><figcaption>Camera · simulated festival <span class="live">live · 2 frames/s</span></figcaption></figure>
  <table class="areas"><thead><tr><th>Area</th><th>Camera</th><th>Beacons</th><th>per m²</th></tr></thead><tbody>
    <tr class="hot"><th>Stage A · Front pen</th><td>2,027</td><td>1,786</td><td>1.10</td></tr>
    <tr><th>Stage A · Field</th><td>512</td><td>567</td><td>0.27</td></tr>
    <tr><th>VIP bars</th><td>–</td><td>13</td><td>0.04</td></tr>
    <tr><th>BAR 12</th><td>–</td><td>14</td><td>0.04</td></tr></tbody></table>
  <table class="bars"><thead><tr><th>Bar</th><th>Taps a minute</th></tr></thead><tbody>
    <tr><th>VIP bars</th><td>0.4 <span class="idle">idle</span></td></tr><tr><th>BAR 12</th><td>0.6</td></tr></tbody></table>
</section>"""

TOP = """
<header class="top">
  <div class="clock"><time>21:47</time><span class="fest">{fest}</span></div>
  <label class="auto"><span class="sw" aria-hidden="true"></span><span><b>Autopilot off</b><small>You approve each quest</small></span></label>
  <dl class="stats"><div><dt>People moved</dt><dd>24</dd></div><div><dt>Extra revenue <span class="sim">simulated</span></dt><dd>+0 <small>lei</small></dd></div><div><dt>Quests live</dt><dd>1</dd></div></dl>
</header>"""

STATUS = """<div class="status" role="status"><h1>{head}</h1><p><b>84%</b> full · 2,027 people · read by the camera 4 s ago</p></div>"""

MAP = """
<section class="map" aria-label="Crowd heat map">
  {status}
  <div class="scene"><div class="plane">{plane}</div></div>
  <div class="labels">{labels}</div>
  <p class="legend"><span>fewer people</span><span class="ramp" aria-hidden="true"></span><span>packed</span><span class="key"><i class="d"></i>fans on a quest</span><span class="key"><i class="c"></i>camera count</span></p>
  <p class="chip"><i></i>Live crowd heat map</p>
</section>"""

PLACE = """
// labels are flat HTML placed at the projected position of their anchor on the tilted ground
function place(){const k=Math.min(innerWidth/1920,innerHeight/1080),app=document.querySelector('.app');app.style.transform='scale('+k+')';const m=document.querySelector('.map').getBoundingClientRect();document.querySelectorAll('.anc').forEach(a=>{const r=a.getBoundingClientRect(),l=document.getElementById('lab-'+a.dataset.for);l.style.left=(r.left-m.left)/k+'px';l.style.top=(r.top-m.top)/k+'px';});}
addEventListener('resize',place);addEventListener('load',place);place();
"""

BASE_CSS = """
*{box-sizing:border-box;margin:0}html,body{height:100%}body{overflow:hidden;font-size:16px;line-height:1.35;-webkit-font-smoothing:antialiased}
h1,h2,h3,h4{font-weight:inherit;font-size:inherit}table{border-collapse:collapse;width:100%}th{text-align:left;font-weight:inherit}button{font:inherit;cursor:pointer}
td,dd,time,.pct,.ppl,.nums b{font-variant-numeric:tabular-nums}
.areas td,.areas thead th:not(:first-child){padding-left:12px;white-space:nowrap}.areas tbody th{white-space:nowrap}
.app{width:1920px;height:1080px;display:grid;transform-origin:0 0}  /* drawn for a 1920x1080 projector; scaled to fit other windows */
.scene{position:absolute;inset:0;display:grid;place-items:center;perspective:1500px;overflow:hidden}
.plane{position:relative;width:min(118%,150vh);aspect-ratio:1020/585;transform:translateY(4%) rotateX(56deg) rotateZ(-36deg);transform-style:preserve-3d}
.ground{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.flow{fill:none;stroke-width:2;stroke-dasharray:2 9;stroke-linecap:round}
.anc{position:absolute;width:0;height:0}.labels{position:absolute;inset:0;z-index:2;pointer-events:none}
.lab{position:absolute;left:0;top:0}.lab .card{white-space:nowrap;display:grid;gap:2px;padding:10px 14px 9px}
.lab .row{display:flex;align-items:baseline;gap:10px}
.map{position:relative;overflow:hidden;min-height:0}
.status{position:absolute;z-index:3}
.legend{position:absolute;z-index:3;left:24px;bottom:18px;display:flex;align-items:center;gap:10px;font-size:.84rem}
.legend .ramp{width:150px;height:8px;border-radius:4px}.legend .key{display:flex;align-items:center;gap:7px;margin-left:14px}
.legend .key i{width:10px;height:10px;border-radius:50%;display:block}
.chip{position:absolute;z-index:3;display:flex;align-items:center;gap:8px;font-size:.8rem}
.chip i{width:8px;height:8px;border-radius:50%;animation:pulse 1.6s ease-in-out infinite}
@keyframes pulse{50%{opacity:.35}}@keyframes breathe{50%{opacity:.72}}
.heat.core{animation:breathe 2.4s ease-in-out infinite}
@media (prefers-reduced-motion:reduce){.chip i,.heat.core{animation:none}}
.cam img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover}
.route{display:flex;align-items:center;gap:9px;flex-wrap:wrap}.route svg{width:22px;height:11px;fill:none;stroke:currentColor;stroke-width:1.6;flex:none}
.actions{display:grid;grid-template-columns:1.5fr 1fr 1fr;gap:8px}
.prog{position:relative;height:8px;border-radius:4px;overflow:hidden}.prog i{position:absolute;left:0;top:0;bottom:0}
.nums .left{float:right}
.quest dl{display:flex;gap:22px}.stats{display:flex}
button:focus-visible{outline:2px solid currentColor;outline-offset:3px}
"""

THEMES = {
    # A: our own night-beach look, festival-inspired. The map is the whole screen; everything else floats on its edges.
    "a_inspired": dict(title="A · Inspired by the festival, our own look", fest="Beach, Please! 2026", head="Front pen is crowded", fonts=[("Unbounded", "unbounded", "400 900"), ("Manrope", "manrope", "300 800")], css="""
:root{--bg:#0b0714;--ink:#f6eee8;--dim:#b9a9c4;--line:#2b1f3d;--pink:#ff3d8b;--sun:#ffb347;--cyan:#6fe7ff;--panel:#150e24}
body{background:var(--bg);color:var(--ink);font-family:Manrope,sans-serif}
::selection{background:var(--pink);color:#14050c}
.app{grid-template:64px 1fr/1fr 400px;grid-template-areas:"top top" "map quests"}
.top{grid-area:top;display:flex;align-items:center;gap:36px;padding:0 28px;border-bottom:1px solid var(--line)}
.clock{display:flex;align-items:baseline;gap:14px}.clock time{font:800 1.7rem Unbounded}.fest{font-weight:600;color:var(--dim)}
.auto{display:flex;align-items:center;gap:12px}.auto small{display:block;color:var(--dim);font-size:.8rem}.sw{width:44px;height:24px;border-radius:12px;background:#33264a;position:relative}.sw::after{content:"";position:absolute;left:3px;top:3px;width:18px;height:18px;border-radius:50%;background:var(--dim)}
.stats{margin-left:auto;gap:40px}.stats dt{font-size:.78rem;color:var(--dim)}.stats dd{font:800 1.35rem Unbounded}.stats small{font:600 .8rem Manrope;color:var(--dim)}
.sim{font:600 .68rem Manrope;color:var(--dim);border:1px dashed #5a4a70;border-radius:3px;padding:0 5px;margin-left:4px}
.map{grid-area:map;background:radial-gradient(120% 90% at 40% 60%,#1a1030 0%,var(--bg) 70%)}
.plane{width:96%;transform:translate(4%,9%) rotateX(54deg) rotateZ(-36deg)}
.plan{opacity:.2;filter:grayscale(1) contrast(1.3) brightness(.9)}
.bld{fill:#2a1d45;stroke:#5b3f8f;stroke-width:1}.bld.stage{fill:#5a1846;stroke:var(--pink);stroke-width:1.5}
.zone{fill:none;stroke:#8a63d2;stroke-width:1.2}.zone.hot{stroke:#ffd9a0;stroke-width:2}
.heat.cool{fill:#5b2bbd;opacity:.5}.heat.warm{fill:#c0278f;opacity:.7}.heat.hot{fill:#ff3d8b}.heat.core{fill:#ffd27a}
.flow{stroke:var(--cyan)}.dot{fill:#eaffff}
.lab .card{background:rgb(17 10 30/.86);border:1px solid #4a3470;border-radius:10px;box-shadow:0 10px 24px -8px rgb(0 0 0/.7)}
.lab .nm{font-weight:600;font-size:.86rem;color:var(--dim)}.lab .pct{font:800 1.75rem/1 Unbounded}.lab .ppl{font-size:.92rem;color:var(--dim)}
.lab.hot .card{border-color:var(--pink);background:rgb(48 8 30/.92)}.lab.hot .pct{font-size:2.5rem;color:#ffd9a0}.lab.hot .ppl,.lab.hot .nm{color:#ffc2d9}
.pill{justify-self:start;font:800 .66rem Unbounded;letter-spacing:.08em;text-transform:uppercase;background:var(--pink);color:#1c0410;border-radius:20px;padding:3px 10px;margin-top:4px}
.status{left:28px;top:54px}.status h1{font:800 3rem/1.02 Unbounded;letter-spacing:-.02em;max-width:9.5em;text-wrap:balance}.status p{margin-top:12px;font-size:1.1rem;color:#ffc2d9}.status p b{color:var(--sun)}
.chip{left:28px;top:20px;color:var(--dim)}.chip i{background:var(--pink)}
.legend{color:var(--dim);left:auto;right:24px}.ramp{background:linear-gradient(90deg,#3b1d86,#c0278f,#ff3d8b,#ffb347,#fff1c9)}.key .d{background:var(--cyan)}.key .c{background:#ffd9a0}
.sees{position:absolute;z-index:4;left:28px;bottom:22px;width:372px;background:rgb(17 10 30/.9);border:1px solid var(--line);border-radius:14px;padding:14px;display:grid;gap:10px;box-shadow:0 18px 40px -16px #000}
.sees h2{font:800 .86rem Unbounded}.cam{display:grid;grid-template-columns:150px 1fr;gap:12px;align-items:end}.cam img{border-radius:8px}.cam figcaption{font-size:.78rem;color:var(--dim)}.cam .live{display:block;color:var(--sun)}
.areas{font-size:.84rem}.areas thead th{font-size:.7rem;color:var(--dim);padding-bottom:4px}.areas td,.areas thead th:not(:first-child){text-align:right}.areas td,.areas tbody th{padding:3px 0;border-top:1px solid var(--line)}.areas .hot th,.areas .hot td{color:#ffb7d2;font-weight:800}
.bars{display:none}
.quests{grid-area:quests;border-left:1px solid var(--line);background:var(--panel);padding:22px;overflow:auto;display:grid;align-content:start;gap:14px}
.qhead{display:flex;align-items:baseline;justify-content:space-between}.qhead h2{font:800 1.3rem Unbounded}.count,.quests h3{color:var(--dim);font-size:.86rem}.quests h3{font-weight:600;margin-top:6px}
.quest{border:1px solid var(--line);border-radius:14px;padding:18px;display:grid;gap:10px;background:#1b1230}.quest.draft{border-color:#7b3a68;background:#241030}
.kind{font-size:.78rem;color:var(--dim)}.quest h4{font:800 1.3rem/1.15 Unbounded}.why{color:#ffc2d9}.route{font-weight:600}.route em{font-style:normal;color:var(--dim);font-weight:400}
.quest dt{font-size:.72rem;color:var(--dim)}.quest dd{font-weight:800}
.actions button{border-radius:10px;padding:12px 0;border:1px solid #4a3470;background:none;color:var(--ink);font-weight:600}.actions .go{background:var(--pink);border-color:var(--pink);color:#1c0410;font-weight:800}
.prog{background:#33264a}.prog i{background:#7a4fd0}.prog .in{background:var(--cyan)}.nums{font-size:.88rem;color:var(--dim)}.nums b{color:var(--ink);font-size:1.1rem}
"""),
    # B: neutral product. Graphite, hairline seams, one accent kept for the operator's action; the festival is only the current site.
    "b_neutral": dict(title="B · Neutral product, the festival is the current site", fest="Site: Beach, Please! 2026", head="Stage A · Front pen is crowded", fonts=[("Schibsted Grotesk", "schibsted-grotesk", "400 900")], css="""
:root{--bg:#101214;--p:#15181b;--ink:#e9ecee;--dim:#98a2ab;--line:#272c31;--acc:#b6f36a;--hot:#ff5a3c;--warm:#f2a33a}
body{background:var(--bg);color:var(--ink);font-family:"Schibsted Grotesk",sans-serif}
::selection{background:var(--acc);color:#0b1005}
.app{grid-template:56px 1fr/340px 1fr 400px;grid-template-areas:"top top top" "sees map quests"}
.top{grid-area:top;display:flex;align-items:center;gap:32px;padding:0 20px;border-bottom:1px solid var(--line);background:var(--p)}
.clock{display:flex;align-items:baseline;gap:14px}.clock time{font-weight:800;font-size:1.5rem}.fest{color:var(--dim);font-size:.9rem}
.auto{display:flex;align-items:center;gap:10px}.auto small{display:block;color:var(--dim);font-size:.78rem}.sw{width:40px;height:22px;border-radius:11px;background:#2c3238;position:relative}.sw::after{content:"";position:absolute;left:3px;top:3px;width:16px;height:16px;border-radius:50%;background:var(--dim)}
.stats{margin-left:auto}.stats div{padding:0 24px;border-left:1px solid var(--line)}.stats dt{font-size:.74rem;color:var(--dim)}.stats dd{font-weight:800;font-size:1.25rem}.stats small{font-size:.8rem;color:var(--dim);font-weight:400}
.sim{font-size:.66rem;color:var(--dim);border:1px dashed #4a535b;border-radius:3px;padding:0 4px;margin-left:4px;font-weight:400}
.sees{grid-area:sees;border-right:1px solid var(--line);background:var(--p);padding:20px;display:grid;align-content:start;gap:18px;overflow:hidden}
.sees h2,.qhead h2{font-weight:800;font-size:1.05rem}.cam img{border:1px solid var(--line)}.cam figcaption{font-size:.78rem;color:var(--dim);margin-top:6px;display:flex;justify-content:space-between}.cam .live{color:var(--acc)}
.areas,.bars{font-size:.9rem}thead th{font-size:.72rem;color:var(--dim);font-weight:400;padding-bottom:6px}.areas td,.areas thead th:not(:first-child),.bars td,.bars thead th:last-child{text-align:right}tbody th,tbody td{padding:8px 0;border-top:1px solid var(--line)}.areas .hot td,.areas .hot th{color:var(--hot);font-weight:800}
.idle{font-size:.7rem;color:var(--warm);border:1px solid #6a4a1c;border-radius:3px;padding:0 5px;margin-left:6px}
.map{grid-area:map;background:var(--bg)}
.plane{width:118%;transform:translate(0,6%) rotateX(54deg) rotateZ(-36deg)}
.plan{opacity:.13;filter:grayscale(1) contrast(1.4)}
.bld{fill:#1d2227;stroke:#3a434b;stroke-width:1}.bld.stage{fill:#2a3138;stroke:#6b7780}
.zone{fill:none;stroke:#56616b;stroke-width:1.2}.zone.hot{stroke:var(--hot);stroke-width:2}
.heat.cool{fill:#3d5a73;opacity:.45}.heat.warm{fill:#b9772a;opacity:.6}.heat.hot{fill:#ff5a3c}.heat.core{fill:#ffe08a}
.flow{stroke:var(--acc)}.dot{fill:#f1ffd9}
.lab .card{background:rgb(21 24 27/.94);border:1px solid #39424a;border-radius:4px;box-shadow:0 8px 18px -8px #000}
.lab .nm{font-size:.82rem;color:var(--dim)}.lab .pct{font-weight:800;font-size:1.7rem;line-height:1}.lab .ppl{font-size:.9rem;color:var(--dim)}
.lab.hot .card{border-color:var(--hot)}.lab.hot .pct{font-size:2.4rem;color:var(--hot)}
.pill{justify-self:start;font-size:.68rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#190703;background:var(--hot);border-radius:3px;padding:2px 8px;margin-top:4px}
.status{left:24px;top:52px}.status h1{font-weight:800;font-size:2.3rem;line-height:1.05;letter-spacing:-.02em}.status p{margin-top:8px;color:var(--dim);font-size:1.02rem}.status p b{color:var(--hot)}
.chip{left:24px;top:20px;color:var(--dim)}.chip i{background:var(--acc)}
.legend{color:var(--dim)}.ramp{background:linear-gradient(90deg,#2b4257,#b9772a,#ff5a3c,#ffe08a)}.key .d{background:var(--acc)}.key .c{background:var(--hot)}
.quests{grid-area:quests;border-left:1px solid var(--line);background:var(--p);padding:20px;overflow:auto;display:grid;align-content:start;gap:14px}
.qhead{display:flex;align-items:baseline;justify-content:space-between}.count,.quests h3{color:var(--dim);font-size:.84rem}.quests h3{margin-top:6px}
.quest{border:1px solid var(--line);border-radius:6px;padding:16px;display:grid;gap:10px;background:var(--bg)}.quest.draft{border-color:#55613f}
.kind{font-size:.76rem;color:var(--dim)}.quest h4{font-weight:800;font-size:1.25rem;line-height:1.15}.why{color:#c8d0d6}.route{font-weight:600}.route em{font-style:normal;color:var(--dim);font-weight:400}
.quest dt{font-size:.72rem;color:var(--dim)}.quest dd{font-weight:800}
.actions button{border-radius:4px;padding:11px 0;border:1px solid #3a434b;background:none;color:var(--ink);font-weight:600}.actions .go{background:var(--acc);border-color:var(--acc);color:#0b1005;font-weight:800}
.prog{background:#2c3238}.prog i{background:#6c7a52}.prog .in{background:var(--acc)}.nums{font-size:.86rem;color:var(--dim)}.nums b{color:var(--ink);font-size:1.05rem}
"""),
    # C: as close as we can get to the festival's own poster look without its official assets: hot pink, sun yellow, heavy caps.
    "c_festival": dict(title="C · As close as possible to the festival look", fest="Beach, Please! 2026", head="Front pen is packed", fonts=[("Anton", "anton-400", "400"), ("Archivo", "archivo", "400 900")], css="""
:root{--pink:#ff2e93;--deep:#2a0a3d;--night:#190524;--sun:#ffe94a;--ink:#fff7fb;--dim:#e8b7d6;--line:#5a2470}
body{background:var(--night);color:var(--ink);font-family:Archivo,sans-serif}
::selection{background:var(--sun);color:#2a0a3d}
.app{grid-template:60px 1fr/330px 1fr 400px;grid-template-areas:"top top top" "sees map quests"}
.top{grid-area:top;display:flex;align-items:center;gap:32px;padding:0 24px;background:var(--pink);color:#2a0520}
.clock{display:flex;align-items:baseline;gap:14px}.clock time{font:400 2.1rem/1 Anton}.fest{font:400 1.35rem/1 Anton;text-transform:uppercase;letter-spacing:.02em}
.auto{display:flex;align-items:center;gap:10px;font-weight:700}.auto small{display:block;font-size:.78rem;font-weight:400}.sw{width:42px;height:24px;border-radius:12px;background:#a31560;position:relative}.sw::after{content:"";position:absolute;left:3px;top:3px;width:18px;height:18px;border-radius:50%;background:#ffd0e6}
.stats{margin-left:auto;gap:34px}.stats dt{font-size:.74rem;font-weight:700}.stats dd{font:400 1.6rem/1 Anton}.stats small{font:700 .8rem Archivo}
.sim{font:700 .64rem Archivo;border:1px dashed currentColor;border-radius:3px;padding:0 4px;margin-left:4px}
.sees{grid-area:sees;background:var(--deep);padding:20px;display:grid;align-content:start;gap:16px;overflow:hidden}
.sees h2,.qhead h2{font:400 1.6rem/1 Anton;text-transform:uppercase;letter-spacing:.01em;color:var(--sun)}
.cam img{border:3px solid var(--pink);border-radius:12px}.cam figcaption{font-size:.78rem;color:var(--dim);margin-top:6px;display:flex;justify-content:space-between}.cam .live{color:var(--sun);font-weight:700}
.areas,.bars{font-size:.9rem}thead th{font-size:.7rem;color:var(--dim);font-weight:700;padding-bottom:6px}.areas td,.areas thead th:not(:first-child),.bars td,.bars thead th:last-child{text-align:right}tbody th,tbody td{padding:8px 0;border-top:1px solid var(--line)}.areas .hot td,.areas .hot th{color:var(--sun);font-weight:900}
.idle{font-size:.68rem;font-weight:900;text-transform:uppercase;color:#2a0a3d;background:var(--sun);border-radius:10px;padding:1px 7px;margin-left:6px}
.map{grid-area:map;background:radial-gradient(110% 80% at 50% 62%,#3c0f57,var(--night) 72%)}
.plane{width:118%;transform:translate(0,12%) rotateX(54deg) rotateZ(-36deg)}
.plan{opacity:.22;filter:grayscale(1) contrast(1.3) sepia(1) hue-rotate(250deg) saturate(3)}
.bld{fill:#4a1668;stroke:#b04fd6;stroke-width:1}.bld.stage{fill:var(--pink);stroke:#ffd0e6;stroke-width:1.5}
.zone{fill:none;stroke:#d77cff;stroke-width:1.3}.zone.hot{stroke:var(--sun);stroke-width:2.5}
.heat.cool{fill:#8a3be0;opacity:.5}.heat.warm{fill:#ff2e93;opacity:.6}.heat.hot{fill:#ff5a2e}.heat.core{fill:var(--sun)}
.flow{stroke:#fff}.dot{fill:var(--sun)}
.lab .card{background:var(--deep);border:2px solid #b04fd6;border-radius:14px;box-shadow:0 12px 22px -10px #000}
.lab .nm{font-weight:700;font-size:.82rem;color:var(--dim)}.lab .pct{font:400 2rem/1 Anton}.lab .ppl{font-size:.9rem;font-weight:700;color:var(--dim)}
.lab.hot .card{background:var(--sun);border-color:#fff;color:#2a0a3d}.lab.hot .pct{font-size:3rem}.lab.hot .ppl,.lab.hot .nm{color:#5a1a50}
.pill{justify-self:start;font:400 .86rem Anton;letter-spacing:.06em;text-transform:uppercase;background:#2a0a3d;color:var(--sun);border-radius:20px;padding:2px 12px;margin-top:4px}
.status{left:0;right:0;top:0;display:flex;align-items:baseline;gap:22px;padding:18px 26px 14px;background:linear-gradient(#190524 55%,transparent)}
.status h1{font:400 4.6rem/.92 Anton;text-transform:uppercase;color:var(--sun)}.status p{font-weight:700;font-size:1.1rem;color:var(--dim)}.status p b{font:400 1.7rem Anton;color:#fff}
.chip{right:24px;bottom:20px;color:var(--dim);font-weight:700}.chip i{background:var(--sun)}
.legend{color:var(--dim);font-weight:700}.ramp{background:linear-gradient(90deg,#5a22a8,#ff2e93,#ff5a2e,#ffe94a)}.key .d{background:#fff}.key .c{background:var(--sun)}
.quests{grid-area:quests;background:var(--deep);padding:20px;overflow:auto;display:grid;align-content:start;gap:14px}
.qhead{display:flex;align-items:baseline;justify-content:space-between}.count,.quests h3{color:var(--dim);font-size:.84rem;font-weight:700}.quests h3{text-transform:uppercase;letter-spacing:.05em;font-size:.74rem;margin-top:6px}
.quest{border-radius:18px;padding:18px;display:grid;gap:10px;background:#3a1152}.quest.draft{background:var(--pink);color:#2a0520}
.kind{font-size:.76rem;font-weight:700;opacity:.8}.quest h4{font:400 1.9rem/1 Anton;text-transform:uppercase}.why{font-weight:700}.route{font-weight:900}.route em{font-style:normal;font-weight:400;opacity:.8}
.quest dt{font-size:.7rem;font-weight:700;opacity:.75}.quest dd{font-weight:900}
.actions button{border-radius:24px;padding:12px 0;border:2px solid #2a0520;background:none;color:inherit;font-weight:900}.actions .go{background:var(--sun);color:#2a0a3d}
.prog{background:#5a2470;height:10px;border-radius:5px}.prog i{background:#d77cff}.prog .in{background:var(--sun)}.nums{font-size:.86rem;color:var(--dim)}.nums b{color:#fff;font-size:1.1rem}
"""),
}


# C2: version C with palm green added. Green means calm and moving (live signals, quiet areas, quest flows, Approve);
# yellow stays the alarm colour, pink stays the brand.
_c = dict(THEMES["c_festival"]); _c["title"] = "C · Festival look with green"
_css = _c["css"]
for old, new in [
    (":root{--pink:#ff2e93;", ":root{--green:#1fe08a;--palm:#0c5a3f;--pink:#ff2e93;"),
    (".cam .live{color:var(--sun);font-weight:700}", ".cam .live{color:var(--green);font-weight:700}"),
    (".cam img{border:3px solid var(--pink);", ".cam img{border:3px solid var(--green);"),
    (".plan{opacity:.22;filter:grayscale(1) contrast(1.3) sepia(1) hue-rotate(250deg) saturate(3)}", ".plan{opacity:.3;filter:grayscale(1) contrast(1.3) sepia(1) hue-rotate(95deg) saturate(2.2)}"),
    (".heat.cool{fill:#8a3be0;opacity:.5}", ".heat.cool{fill:#1fe08a;opacity:.5}"),
    (".zone{fill:none;stroke:#d77cff;stroke-width:1.3}", ".zone{fill:none;stroke:#d77cff;stroke-width:1.3}.zone.cool{stroke:#6ff0b6}"),
    (".flow{stroke:#fff}.dot{fill:var(--sun)}", ".flow{stroke:var(--green)}.dot{fill:#d9ffee}"),
    (".chip i{background:var(--sun)}", ".chip i{background:var(--green)}"),
    (".ramp{background:linear-gradient(90deg,#5a22a8,#ff2e93,#ff5a2e,#ffe94a)}.key .d{background:#fff}", ".ramp{background:linear-gradient(90deg,#1fe08a,#ff2e93,#ff5a2e,#ffe94a)}.key .d{background:var(--green)}"),
    (".actions .go{background:var(--sun);color:#2a0a3d}", ".actions .go{background:var(--green);color:#06281b;border-color:#06281b}"),
    (".prog .in{background:var(--sun)}", ".prog .in{background:var(--green)}"),
    (".sw{width:42px;height:24px;border-radius:12px;background:#a31560;", ".sw{width:42px;height:24px;border-radius:12px;background:#0c5a3f;"),
    (".map{grid-area:map;background:radial-gradient(110% 80% at 50% 62%,#3c0f57,var(--night) 72%)}", ".map{grid-area:map;background:radial-gradient(90% 60% at 50% 64%,#12402f 0%,#2a0d42 46%,var(--night) 78%)}"),
]:
    assert old in _css, old[:50]
    _css = _css.replace(old, new)
_css += """
.lab:not(.hot) .card{border-color:#2fbf85}.lab:not(.hot) .pct{color:#b9ffdf}
.areas tbody tr:not(.hot) td:last-child{color:var(--green)}
.quest.live{border:2px solid #1c7f5b}.stats div:first-child dd{color:#06281b}
"""
_c["css"] = _css
THEMES["c2_festival_green"] = _c


def face(name, file, weights):
    return (f'@font-face{{font-family:"{name}";src:url(fonts/{file}-latin.woff2) format("woff2");font-weight:{weights};font-display:swap}}')


for key, t in THEMES.items():
    inside = SEES if key == "a_inspired" else ""          # A docks "what the computer sees" inside the map
    mp = MAP.format(status=STATUS.format(head=t["head"]), plane=plane(key), labels=labels()).replace("</section>", inside + "</section>") if inside else MAP.format(status=STATUS.format(head=t["head"]), plane=plane(key), labels=labels())
    body = TOP.format(fest=t["fest"]) + ("" if inside else SEES) + mp + QUESTS
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Organizer mockup {t["title"]}</title><style>{"".join(face(*f) for f in t["fonts"])}{BASE_CSS}{t["css"]}</style></head>'
            f'<body><div class="app">{body}</div><script>{PLACE}</script></body></html>')
    (HERE / f"{key}.html").write_text(html, encoding="utf-8")
    print("wrote", key)
