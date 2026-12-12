// 3D crowd heat map for the organizer page (Beach, Please! site). Loaded on demand by organizer.js;
// createHeatmap() throws when WebGL is not available, and the page then keeps its flat SVG map.
// Zone heat is drawn by one ground shader (zones are treated as their bounding boxes, which are the
// zone shapes on the Beach, Please! site). Labels are HTML, projected from 3D each frame.
import * as THREE from '/sim/vendor/three.module.js';

const MAXZ = 16, FPS_MS = 1000 / 30, NS = 'http://www.w3.org/2000/svg';
const clean = (t) => String(t || '').replace(/Â/g, '').trim();
const fmt = (n) => Math.round(Number(n) || 0).toLocaleString('en-US');
const rectOf = (pts) => { const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
const inPoly = (x, y, poly) => { let c = false; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) { const [xi, yi] = poly[i], [xj, yj] = poly[j]; if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c; } return c; };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

const GROUND_VS = `
varying vec2 vUv; varying vec2 vW;
void main(){ vUv = uv; vec4 w = modelMatrix * vec4(position,1.0); vW = w.xz; gl_Position = projectionMatrix * viewMatrix * w; }`;

const GROUND_FS = `
precision highp float;
#define MAXZ ${MAXZ}
uniform sampler2D uTex; uniform float uTime; uniform int uN;
uniform vec4 uRect[MAXZ]; uniform float uHeat[MAXZ]; uniform float uCrowd[MAXZ]; uniform float uSeed[MAXZ]; uniform float uSel[MAXZ];
uniform vec4 uSite; varying vec2 vUv; varying vec2 vW;
float h21(vec2 p){ p = fract(p*vec2(123.34,456.21)); p += dot(p,p+45.32); return fract(p.x*p.y); }
float vn(vec2 p){ vec2 i=floor(p), f=fract(p); f=f*f*(3.0-2.0*f);
  return mix(mix(h21(i),h21(i+vec2(1,0)),f.x), mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x), f.y); }
float fbm(vec2 p){ float a=0.5,s=0.0; for(int i=0;i<4;i++){ s+=a*vn(p); p=p*2.03+17.1; a*=0.5; } return s; }
vec3 ramp(float h){
  vec3 c0=vec3(0.10,0.62,0.40), c1=vec3(0.12,0.88,0.54), c2=vec3(1.0,0.18,0.58), c3=vec3(1.0,0.35,0.18), c4=vec3(1.0,0.60,0.16), c5=vec3(1.0,0.91,0.29);
  vec3 c = mix(c0,c1,smoothstep(0.0,0.2,h)); c = mix(c,c2,smoothstep(0.3,0.52,h)); c = mix(c,c3,smoothstep(0.5,0.72,h));
  c = mix(c,c4,smoothstep(0.7,0.88,h)); return mix(c,c5,smoothstep(0.88,1.0,h)); }
float sdBox(vec2 p, vec2 c, vec2 hx, float r){ vec2 q = abs(p-c)-(hx-r); return length(max(q,0.0))+min(max(q.x,q.y),0.0)-r; }
void main(){
  vec3 t = texture2D(uTex, vUv).rgb;
  float lum = dot(t, vec3(0.30,0.55,0.15));
  vec3 navy = vec3(0.035,0.12,0.085), lift = vec3(0.17,0.44,0.32);
  vec3 col = mix(navy, lift, pow(lum,1.6)*0.9);
  vec2 p = vW;
  vec3 glow = vec3(0.0);
  for(int i=0;i<MAXZ;i++){
    if(i>=uN) break;
    vec4 R = uRect[i]; float hz = uHeat[i], cr = uCrowd[i], sd = uSeed[i];
    float d = sdBox(p, R.xy, R.zw, 5.0);
    float pulse = 0.5+0.5*sin(uTime*3.0+sd);
    float feather = 11.0;
    float w = smoothstep(feather, -feather*0.8, d);
    float core = smoothstep(0.0, -min(R.z,R.w)*0.9, d);
    vec2 q = (p - R.xy) + vec2(sd*13.7, sd*7.3);
    float n = fbm(q*0.052 + vec2(uTime*0.010, -uTime*0.007));
    float n2 = fbm(q*0.021 + 5.0 + vec2(-uTime*0.004, uTime*0.005));
    float dens = (0.38 + 1.05*n) * (0.65 + 0.7*n2) * (0.8 + 0.4*core);
    float local = hz * dens * (1.0 + cr*0.10*(pulse-0.5)*2.0);
    // individual people: small bright specks that get denser with the heat
    vec2 cell = floor(p/4.2); vec2 f = fract(p/4.2);
    vec2 jit = vec2(h21(cell+sd), h21(cell+sd+7.7));
    float dd = length(f-(0.25+0.5*jit));
    float on = step(h21(cell*1.7+sd*3.1), clamp(local*0.9,0.0,0.95));
    float speck = on*smoothstep(0.32,0.05,dd);
    local += speck*0.16*hz;
    float vis = smoothstep(0.03,0.30,local);
    float a = clamp(vis * w * (0.62+0.45*clamp(local,0.0,1.0)), 0.0, 1.0);
    col = mix(col, ramp(clamp(local*0.9,0.0,1.0)), a * 0.94);
    glow += vec3(1.0,0.91,0.29) * cr * 0.22 * exp(-max(d,0.0)/24.0) * (0.55+0.45*pulse) * (1.0-w*0.4);
    float sel = uSel[i];
    float e = exp(-abs(d)/(1.25 + 1.5*sel));
    vec3 ec = mix(vec3(0.44,0.94,0.71), vec3(1.0,0.62,0.80), clamp((hz-0.4)*2.5,0.0,1.0));
    ec = mix(ec, vec3(1.0,0.91,0.29), cr);
    ec = mix(ec, vec3(1.0), sel*0.75);
    glow += ec * e * (0.75 + 0.3*cr*pulse + 0.6*sel);
  }
  col += glow;
  // fade the ground into the page background outside the site
  float sx = max(max(uSite.x - p.x, p.x - uSite.z), max(uSite.y - p.y, p.y - uSite.w));
  col = mix(col, vec3(0.102,0.024,0.149), smoothstep(10.0, 150.0, sx));
  gl_FragColor = vec4(col, 1.0);
}`;

const dotTexture = () => {
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const g = c.getContext('2d'), gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.28, 'rgba(255,255,255,0.85)'); gr.addColorStop(0.6, 'rgba(255,255,255,0.18)'); gr.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
  const t = new THREE.CanvasTexture(c); return t;
};

export async function createHeatmap(host, info, zones0, opts = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });   // throws without WebGL
  const gl = renderer.getContext();
  if (!gl) { renderer.dispose(); throw new Error('no webgl'); }
  renderer.setClearColor(0x1a0626, 1);
  host.innerHTML = '';
  const canvas = renderer.domElement; canvas.className = 'hm-canvas'; host.appendChild(canvas);
  const labelsEl = document.createElement('div'); labelsEl.className = 'hm-labels'; host.appendChild(labelsEl);
  const leads = document.createElementNS(NS, 'svg'); leads.setAttribute('class', 'hm-leads'); labelsEl.appendChild(leads);

  const scene = new THREE.Scene();
  scene.fog = null;
  const camera = new THREE.PerspectiveCamera(30, 1, 10, 6000);
  const disposables = [];
  const own = (o) => { disposables.push(o); return o; };

  // ---- ground ----
  const gr = info.ground, W = info.width || 1020, H = info.height || 585;
  const tex = own(new THREE.TextureLoader().load(gr.src));
  tex.anisotropy = 4; tex.generateMipmaps = true; tex.minFilter = THREE.LinearMipmapLinearFilter;
  const zones = zones0.slice(0, MAXZ);
  const zinfo = zones.map((z, i) => {
    const [x0, y0, x1, y1] = rectOf(z.shape);
    return { z, id: z.id, cx: (x0 + x1) / 2, cz: (y0 + y1) / 2, hx: (x1 - x0) / 2, hz: (y1 - y0) / 2, heat: 0, heatT: 0, crowd: 0, crowdT: 0, sel: 0, selT: 0, seed: (i * 7.31 + 1.7) % 17, lab: null };
  });
  const u = {
    uTex: { value: tex }, uTime: { value: 0 }, uN: { value: zinfo.length },
    uRect: { value: Array.from({ length: MAXZ }, (_, i) => new THREE.Vector4(zinfo[i]?.cx || 0, zinfo[i]?.cz || 0, zinfo[i]?.hx || 1, zinfo[i]?.hz || 1)) },
    uHeat: { value: new Array(MAXZ).fill(0) }, uSel: { value: new Array(MAXZ).fill(0) }, uCrowd: { value: new Array(MAXZ).fill(0) }, uSeed: { value: zinfo.map((q) => q.seed).concat(new Array(MAXZ).fill(0)).slice(0, MAXZ) },
    uSite: { value: new THREE.Vector4(0, 0, W, H) },
  };
  const gmat = own(new THREE.ShaderMaterial({ uniforms: u, vertexShader: GROUND_VS, fragmentShader: GROUND_FS }));
  const ggeo = own(new THREE.PlaneGeometry(gr.width, gr.height));
  ggeo.rotateX(-Math.PI / 2);
  const ground = new THREE.Mesh(ggeo, gmat);
  ground.position.set(gr.x + gr.width / 2, 0, gr.y + gr.height / 2);
  scene.add(ground);

  // ---- buildings ----
  scene.add(own(new THREE.HemisphereLight(0xc9a6ff, 0x1d0a2e, 1.25)));
  const sun = new THREE.DirectionalLight(0xffd6ec, 1.5); sun.position.set(-300, 500, 400); scene.add(sun);
  const rim = new THREE.DirectionalLight(0xb48cff, 0.6); rim.position.set(400, 200, -300); scene.add(rim);
  const bside = own(new THREE.MeshStandardMaterial({ color: 0x3a1157, roughness: 0.85, metalness: 0.05, flatShading: true, side: THREE.DoubleSide }));
  const bcap = own(new THREE.MeshStandardMaterial({ color: 0x5b1d82, roughness: 0.6, metalness: 0.05, emissive: 0x3a1157, emissiveIntensity: 0.7, flatShading: true, side: THREE.DoubleSide }));
  const scap = own(new THREE.MeshStandardMaterial({ color: 0xff2e93, roughness: 0.55, metalness: 0.05, emissive: 0xc41a6c, emissiveIntensity: 0.8, flatShading: true, side: THREE.DoubleSide }));
  const smat = own(new THREE.MeshStandardMaterial({ color: 0xc41a73, roughness: 0.7, metalness: 0.05, emissive: 0x7a0f48, emissiveIntensity: 0.6, flatShading: true, side: THREE.DoubleSide }));
  const topLine = own(new THREE.LineBasicMaterial({ color: 0xb04fd6, transparent: true, opacity: 0.9 }));
  const stageLine = own(new THREE.LineBasicMaterial({ color: 0xffd0e6 }));
  const footLine = own(new THREE.LineBasicMaterial({ color: 0x8a3dbd, transparent: true, opacity: 0.6 }));
  const outlineLine = own(new THREE.LineBasicMaterial({ color: 0x2fbf85, transparent: true, opacity: 0.75 }));
  const loop = (poly, y, mat) => {
    const g = own(new THREE.BufferGeometry().setFromPoints(poly.map((p) => new THREE.Vector3(p[0], y, p[1]))));
    const l = new THREE.LineLoop(g, mat); scene.add(l); return l;
  };
  let siteOutline = null; const bpts = [], bnames = [];
  for (const b of info.backdrop) {
    if (!b.poly || b.poly.length < 3) continue;
    if (b.kind === 'outline') { siteOutline = b.poly; loop(b.poly, 0.3, outlineLine); continue; }
    if (b.kind === 'path') continue;
        const hasZone = zinfo.some((q) => inPoly(q.cx, q.cz, b.poly));
    if (hasZone) { loop(b.poly, 0.4, footLine); continue; }   // a zone stands here: keep the ground clear so its heat shows
    const [bx0, by0, bx1, by1] = rectOf(b.poly);
    const isStage = b.kind === 'stage' && !/arena/i.test(b.name || '');
    const h = isStage ? 15 : /wing/i.test(b.name || '') ? 5 : b.kind === 'bar' ? 4 : 7;
    const shape = new THREE.Shape(b.poly.map((p) => new THREE.Vector2(p[0], p[1])));
    const geo = own(new THREE.ExtrudeGeometry(shape, { depth: h, bevelEnabled: false }));
    geo.rotateX(Math.PI / 2); geo.translate(0, h, 0);
    scene.add(new THREE.Mesh(geo, isStage ? [scap, smat] : [bcap, bside]));
    bpts.push(...b.poly);
    const nm = clean(b.name);
    if (nm && !/wing/i.test(nm) && (b.kind === 'stage' || b.kind === 'building') && (bx1 - bx0) * (by1 - by0) > 2500) bnames.push({ name: nm.replace(/^[A-Z] · /, '').replace(/Beach, Please! /, ''), x: (bx0 + bx1) / 2, z: (by0 + by1) / 2, y: h });
    loop(b.poly, h + 0.15, isStage ? stageLine : topLine);
  }

  // ---- quest flows ----
  const flows = new THREE.Group(); scene.add(flows);
  const dotTex = own(dotTexture());
  const mkPoints = (size) => {
    const geo = own(new THREE.BufferGeometry());
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(3 * 200), 3));
    geo.setDrawRange(0, 0);
    const mat = own(new THREE.PointsMaterial({ size, map: dotTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, sizeAttenuation: false }));
    const p = new THREE.Points(geo, mat); p.frustumCulled = false; scene.add(p); return { p, geo, mat };
  };
  const pulses = mkPoints(11); pulses.mat.color.set(0x1fe08a);
  const walkers = mkPoints(13); walkers.mat.color.set(0xd9ffee);
  const zpos = Object.fromEntries(zinfo.map((q) => [q.id, q]));
  const arcOf = (a, b) => {
    const A = zpos[a], B = zpos[b]; if (!A || !B) return null;
    const dx = B.cx - A.cx, dz = B.cz - A.cz, len = Math.hypot(dx, dz) || 1;
    const mx = (A.cx + B.cx) / 2 - (dz / len) * len * 0.10, mz = (A.cz + B.cz) / 2 + (dx / len) * len * 0.10;
    return new THREE.QuadraticBezierCurve3(new THREE.Vector3(A.cx, 1, A.cz), new THREE.Vector3(mx, Math.min(len * 0.45, 130), mz), new THREE.Vector3(B.cx, 1, B.cz));
  };
  const flowMat = (draft) => own(new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    uniforms: { uTime: u.uTime, uDraft: { value: draft ? 1 : 0 } },
    vertexShader: 'varying float vA; void main(){ vA = uv.x; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
    fragmentShader: 'varying float vA; uniform float uTime; uniform float uDraft; void main(){ float s = 0.5+0.5*sin((vA*9.0 - uTime*1.6)*6.2831); float a = uDraft>0.5 ? 0.16 : 0.20+0.30*s*s; vec3 c = uDraft>0.5 ? vec3(0.75,0.65,0.95) : mix(vec3(0.12,0.88,0.54), vec3(0.85,1.0,0.93), s*s); gl_FragColor = vec4(c*a*2.0, a); }',
  }));
  const mats = { live: flowMat(false), draft: flowMat(true) };
  let routes = [], routeKey = '', curveCache = {};
  const setRoutes = (quests) => {
    const want = [...quests.active.map((q) => [q, false]), ...quests.drafts.map((q) => [q, true])].filter(([q]) => q.source.id !== q.dest.id && zpos[q.source.id] && zpos[q.dest.id]);
    const key = want.map(([q, d]) => q.id + d + q.dest.id).join('|');
    if (key === routeKey) return; routeKey = key;
    flows.children.slice().forEach((m) => { m.geometry.dispose(); flows.remove(m); });
    routes = [];
    want.forEach(([q, draft], i) => {
      const c = arcOf(q.source.id, q.dest.id);
      const m = new THREE.Mesh(new THREE.TubeGeometry(c, 56, 0.85, 5, false), draft ? mats.draft : mats.live);
      flows.add(m); routes.push({ id: q.id, curve: c, draft, phase: i * 0.37 });
    });
  };
  let movers = [], moverRate = {};
  const setMovers = (list, quests, speed) => {
    moverRate = {}; for (const q of [...quests.active, ...quests.closed]) moverRate[q.id] = speed / (Math.max(0.5, q.walk_min) * 60);
    const now = performance.now();
    const sorted = [...list].sort((a, b) => a.quest_id.localeCompare(b.quest_id) || b.progress - a.progress);
    movers = sorted.map((m, i) => ({ ...m, t0: now, r: moverRate[m.quest_id] || 0.01, x: movers[i] ? movers[i].x : null, y: 1, z: movers[i] ? movers[i].z : null }));
  };

  // ---- labels ----
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  for (const q of zinfo) {
    const d = document.createElement('div'); d.className = 'hm-l'; d.tabIndex = 0; d.setAttribute('role', 'button'); d.dataset.z = q.id;
    d.setAttribute('aria-label', `${clean(q.z.name)}. Choose an action for this area`);
    d.addEventListener('click', () => opts.onPick && opts.onPick(q.id, d));
    d.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); opts.onPick && opts.onPick(q.id, d); } });
    d.innerHTML = `<span class="hm-n">${esc(clean(q.z.name))}</span><span class="hm-v"><b>0%</b><i>0 people</i></span><span class="hm-c" hidden>crowded</span>`;
    labelsEl.appendChild(d);
    q.lab = { el: d, b: d.querySelector('b'), p: d.querySelector('i'), c: d.querySelector('.hm-c'), w: 0, h: 0, sel: 0, x: 0, y: 0, txt: '' };
    q.lab.line = document.createElementNS(NS, 'line'); leads.appendChild(q.lab.line);
    q.lab.dot = document.createElementNS(NS, 'circle'); q.lab.dot.setAttribute('r', 2.2); leads.appendChild(q.lab.dot);
  }

  const bl = bnames.map((n) => { const d = document.createElement('div'); d.className = 'hm-b'; d.textContent = n.name; labelsEl.appendChild(d); return { ...n, el: d }; });

  // ---- camera and orbit ----
  const site = [[0, 0], [W, 0], [W, H], [0, H]];
  const view = { yaw: 0, el: 57 * Math.PI / 180, zoom: 1 }, base = { d: 900, tz: H / 2, tx: W / 2 };
  const tmp = new THREE.Vector3();
  const place = () => {
    const d = base.d * view.zoom, c = Math.cos(view.el), s = Math.sin(view.el);
    camera.position.set(base.tx + d * Math.sin(view.yaw) * c, d * s, base.tz + d * Math.cos(view.yaw) * c);
    camera.lookAt(base.tx, 0, base.tz); camera.updateMatrixWorld(); camera.updateProjectionMatrix();
  };
  const ndcOf = (x, y, z) => tmp.set(x, y, z).project(camera);
  const YAW0 = -0.72;
  const fit = () => {
    const all = bpts.concat(...zinfo.map((q) => [[q.cx - q.hx, q.cz - q.hz], [q.cx + q.hx, q.cz + q.hz], [q.cx - q.hx, q.cz + q.hz], [q.cx + q.hx, q.cz - q.hz]]));
    const fx0 = Math.min(...all.map((p) => p[0])), fx1 = Math.max(...all.map((p) => p[0]));
    const fz0 = Math.min(...all.map((p) => p[1])), fz1 = Math.max(...all.map((p) => p[1]));
    const pts = all;
    const hh = host.clientHeight || 1, pad = opts.pads ? opts.pads() : { top: 0, bottom: 0 };
    const yTop = 0.9 - 2 * pad.top / hh, yBot = -0.9 + 2 * pad.bottom / hh, yMid = (yTop + yBot) / 2;
    view.yaw = YAW0; view.el = 63 * Math.PI / 180; view.zoom = 1; base.tx = (fx0 + fx1) / 2; base.tz = (fz0 + fz1) / 2;
    for (let it = 0; it < 5; it++) {
      let lo = 150, hi = 6000;
      for (let k = 0; k < 30; k++) {
        const mid = (lo + hi) / 2; base.d = mid; place();
        const ok = pts.every(([x, z]) => { const p = ndcOf(x, 0, z); return Math.abs(p.x) <= 0.93 && p.y <= yTop && p.y >= yBot; });
        ok ? (hi = mid) : (lo = mid);
      }
      base.d = hi; place();
      const ys = pts.map(([x, z]) => ndcOf(x, 0, z).y), cy = (Math.max(...ys) + Math.min(...ys)) / 2 - yMid;
      const xs = pts.map(([x, z]) => ndcOf(x, 0, z).x), cx = (Math.max(...xs) + Math.min(...xs)) / 2, kk = base.d * Math.tan(camera.fov * Math.PI / 360);
      const kx = kk * camera.aspect * 0.9, ky = kk / Math.sin(view.el) * 0.9, sy = Math.sin(view.yaw), cyw = Math.cos(view.yaw);
      base.tx += cx * kx * cyw + cy * ky * -sy; base.tz += cx * kx * -sy + cy * ky * -cyw;
    }
    place();
  };
  const resize = () => {
    const w = host.clientWidth, h = host.clientHeight; if (!w || !h) return;
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    renderer.setSize(w, h, false); canvas.style.width = w + 'px'; canvas.style.height = h + 'px';
    leads.setAttribute('width', w); leads.setAttribute('height', h);
    camera.aspect = w / h; fit(); dirty = true;
  };
  let dirty = true;
  let drag = null;
  const ray = new THREE.Raycaster(), gplane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), hitv = new THREE.Vector3();
  const zoneAt = (e) => {   // which area is under the pointer: the ground point, tested against the zone shapes (smallest wins)
    const r = canvas.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
    if (!ray.ray.intersectPlane(gplane, hitv)) return null;
    let best = null;
    for (const q of zinfo) {
      const inside = q.z.shape && q.z.shape.length > 2 ? inPoly(hitv.x, hitv.z, q.z.shape) : Math.abs(hitv.x - q.cx) <= q.hx && Math.abs(hitv.z - q.cz) <= q.hz;
      if (inside && (!best || q.hx * q.hz < best.hx * best.hz)) best = q;
    }
    return best;
  };
  let moved = false, downAt = null;
  const onDown = (e) => { drag = { x: e.clientX, y: e.clientY }; downAt = { x: e.clientX, y: e.clientY }; moved = false; canvas.style.cursor = ''; canvas.setPointerCapture(e.pointerId); canvas.classList.add('grab'); };
  const onMove = (e) => {
    if (!drag) { canvas.style.cursor = zoneAt(e) ? 'pointer' : ''; return; }
    if (downAt && Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y) > 6) moved = true;   // a drag that orbits the camera is not a click
    if (!moved) return;
    view.yaw = clamp(view.yaw - (e.clientX - drag.x) * 0.0035, YAW0 - 0.4, YAW0 + 0.4);
    view.el = clamp(view.el + (e.clientY - drag.y) * 0.0028, 40 * Math.PI / 180, 72 * Math.PI / 180);
    drag = { x: e.clientX, y: e.clientY }; place(); dirty = true;
  };
  const onUp = (e) => {
    const wasClick = drag && !moved && e.type === 'pointerup';
    drag = null; canvas.classList.remove('grab'); try { canvas.releasePointerCapture(e.pointerId); } catch (_) { /* gone */ }
    if (wasClick && opts.onPick) { const q = zoneAt(e); opts.onPick(q ? q.id : null, q ? q.lab.el : null); }
  };
  const onWheel = (e) => { e.preventDefault(); view.zoom = clamp(view.zoom * (e.deltaY > 0 ? 1.06 : 0.94), 0.72, 1.3); place(); dirty = true; };
  const onDbl = () => { fit(); dirty = true; };
  canvas.addEventListener('pointerdown', onDown); canvas.addEventListener('pointermove', onMove); canvas.addEventListener('pointerup', onUp);
  canvas.addEventListener('pointercancel', onUp); canvas.addEventListener('wheel', onWheel, { passive: false }); canvas.addEventListener('dblclick', onDbl);
  const ro = new ResizeObserver(resize); ro.observe(host);

  // ---- label layout: each label wants to sit on its zone; if that overlaps another it moves to a free spot with a leader line ----
  const layout = () => {
    const w = host.clientWidth, h = host.clientHeight;
    const items = zinfo.map((q) => {
      const L = q.lab; let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
      for (const [sx, sz] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
        const p = ndcOf(q.cx + sx * q.hx, 0, q.cz + sz * q.hz), px = (p.x * 0.5 + 0.5) * w, py = (-p.y * 0.5 + 0.5) * h;
        x0 = Math.min(x0, px); x1 = Math.max(x1, px); y0 = Math.min(y0, py); y1 = Math.max(y1, py);
      }
      L.zb = [x0, y0, x1, y1]; L.w = L.el.offsetWidth; L.h = L.el.offsetHeight; return q;
    }).sort((a, b) => (b.crowd > 0.5) - (a.crowd > 0.5) || b.z.occupancy - a.z.occupancy);
    const placed = [], g = 5, pd = opts.pads ? opts.pads() : { top: 0, bottom: 0 };
    for (const n of bl) {
      const p = ndcOf(n.x, n.y, n.z), x = (p.x * 0.5 + 0.5) * w, y = (-p.y * 0.5 + 0.5) * h, bw = n.el.offsetWidth, bh = n.el.offsetHeight;
      n.el.style.transform = `translate(${(x - bw / 2).toFixed(1)}px,${(y - bh / 2).toFixed(1)}px)`;
      placed.push([x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2]);
    }
    const hit = (a, b) => a[0] < b[2] + 4 && b[0] < a[2] + 4 && a[1] < b[3] + 3 && b[1] < a[3] + 3;
    for (const q of items) {
      const L = q.lab, bw = L.w, bh = L.h, [x0, y0, x1, y1] = L.zb, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      // spots around the zone: the labels sit beside the heat, not on it
      const cand = [[cx - bw / 2, y0 - g - bh], [cx - bw / 2, y1 + g], [x1 + g + 4, cy - bh / 2], [x0 - g - 4 - bw, cy - bh / 2],
        [x1 - bw * 0.2, y0 - g - bh], [x0 - bw * 0.8, y0 - g - bh], [x1 - bw * 0.2, y1 + g], [x0 - bw * 0.8, y1 + g],
        [cx - bw / 2, y0 - 2 * g - 2 * bh - 8], [cx - bw / 2, y1 + 2 * g + bh + 8], [x1 + 3 * g + bw * 0.4, cy - bh / 2 - bh], [x0 - 3 * g - bw * 1.4, cy - bh / 2 - bh],
        [x1 + 3 * g + bw * 0.4, cy - bh / 2 + bh], [x0 - 3 * g - bw * 1.4, cy - bh / 2 + bh]]
        .map(([x, y]) => [clamp(x, 4, w - bw - 4), clamp(y, pd.top + 2, h - bh - pd.bottom - 2)]);
      const box = (c) => [c[0], c[1], c[0] + bw, c[1] + bh];
      const clearZone = (c) => !zinfo.some((o) => o !== q && hit(box(c), [o.lab.zb[0] + 6, o.lab.zb[1] + 6, o.lab.zb[2] - 6, o.lab.zb[3] - 6]));
      const order = [L.sel, ...cand.keys()].filter((v, i2, a2) => a2.indexOf(v) === i2);
      let pick = order.find((i) => !placed.some((b) => hit(box(cand[i]), b)) && clearZone(cand[i]));
      if (pick === undefined) pick = order.find((i) => !placed.some((b) => hit(box(cand[i]), b)));
      if (pick === undefined) pick = L.sel;
      L.sel = pick;
      const b = box(cand[pick]); placed.push(b);
      L.el.style.transform = `translate(${b[0].toFixed(1)}px,${b[1].toFixed(1)}px)`;
      const ex = clamp(cx, b[0], b[2]), ey = clamp(cy, b[1], b[3]);
      const far = Math.hypot(clamp(ex, x0, x1) - ex, clamp(ey, y0, y1) - ey) > 14;
      L.line.style.display = L.dot.style.display = far ? '' : 'none';
      if (far) {
        const zx = clamp(ex, x0, x1), zy = clamp(ey, y0, y1);
        L.line.setAttribute('x1', zx.toFixed(1)); L.line.setAttribute('y1', zy.toFixed(1)); L.line.setAttribute('x2', ex.toFixed(1)); L.line.setAttribute('y2', ey.toFixed(1));
        L.dot.setAttribute('cx', zx.toFixed(1)); L.dot.setAttribute('cy', zy.toFixed(1));
      }
      L.el.classList.toggle('hot', q.crowd > 0.5);
    }
  };

  // ---- data in ----
  const REF = 0.95;   // people per m2 that reads as fully packed
  const update = (s) => {
    for (const z of s.zones) {
      const q = zpos[z.id]; if (!q) continue;
      q.z = z;
      const x = z.per_m2 != null ? z.per_m2 / REF : z.fill;
      q.heatT = z.crowded ? Math.max(0.93, Math.pow(clamp(x, 0, 1), 0.72)) : Math.min(0.8, Math.pow(clamp(x, 0, 1), 0.72));
      q.crowdT = z.crowded ? 1 : 0;
      const pc = Math.round((Number(z.fill) || 0) * 100) + '%', txt = pc + ' ' + fmt(z.occupancy) + (z.crowded ? '!' : '');
      if (q.lab.txt !== txt) {
        q.lab.txt = txt; q.lab.b.textContent = pc; q.lab.p.textContent = fmt(z.occupancy) + ' people'; q.lab.c.hidden = !z.crowded;
        q.lab.el.title = `${clean(z.name)}: ${pc} full, ${fmt(z.occupancy)} people` + (z.per_m2 != null ? `, ${Number(z.per_m2).toFixed(2)} per m²` : '');
        q.lab.el.setAttribute('aria-label', `${clean(z.name)}, ${pc} full, ${fmt(z.occupancy)} people${z.crowded ? ', crowded' : ''}. Choose an action for this area`);
      }
    }
    setRoutes(s.quests); setMovers(s.movers || [], s.quests, s.speed);
    dirty = true;
  };
  for (const q of zinfo) { q.heat = q.heatT; }

  // ---- loop ----
  let raf = 0, last = 0, t0 = performance.now(), lostCb = null, alive = true;
  const dotsAt = (t) => {
    const pa = pulses.geo.attributes.position.array; let n = 0;
    for (const r of routes) if (!r.draft) for (let i = 0; i < 3 && n < 200; i++) {
      const s = ((t * 0.11 + i / 3 + r.phase) % 1 + 1) % 1; r.curve.getPoint(s, tmp);
      pa[3 * n] = tmp.x; pa[3 * n + 1] = tmp.y + 1.5; pa[3 * n + 2] = tmp.z; n++;
    }
    pulses.geo.setDrawRange(0, n); pulses.geo.attributes.position.needsUpdate = true;
    const wa = walkers.geo.attributes.position.array; let m = 0; const now = performance.now();
    for (const mv of movers) {
      if (m >= 200) break;
      const key = mv.from + '|' + mv.to;
      const rt = routes.find((r) => r.id === mv.quest_id);
      const c = rt ? rt.curve : (curveCache[key] || (curveCache[key] = arcOf(mv.from, mv.to)));
      if (!c) continue;
      const s = Math.min(1, mv.progress + ((now - mv.t0) / 1000) * mv.r); c.getPoint(s, tmp);
      mv.x = mv.x == null ? tmp.x : mv.x + (tmp.x - mv.x) * 0.25; mv.z = mv.z == null ? tmp.z : mv.z + (tmp.z - mv.z) * 0.25;
      wa[3 * m] = mv.x; wa[3 * m + 1] = tmp.y + 2; wa[3 * m + 2] = mv.z; m++;
    }
    walkers.geo.setDrawRange(0, m); walkers.geo.attributes.position.needsUpdate = true;
  };
  const tick = (now) => {
    raf = requestAnimationFrame(tick);
    if (document.hidden || now - last < FPS_MS - 1) return;
    const dt = Math.min(0.25, (now - last) / 1000); last = now;
    const k = 1 - Math.exp(-dt / 0.38);   // about one second to settle
    zinfo.forEach((q, i) => {
      q.heat += (q.heatT - q.heat) * k; q.crowd += (q.crowdT - q.crowd) * k; q.sel += (q.selT - q.sel) * Math.min(1, k * 2);
      u.uHeat.value[i] = q.heat; u.uCrowd.value[i] = q.crowd; u.uSel.value[i] = q.sel;
    });
    const t = (now - t0) / 1000; u.uTime.value = t;
    dotsAt(t); layout();
    renderer.render(scene, camera);
  };
  const onLost = (e) => { e.preventDefault(); cancelAnimationFrame(raf); lostCb && lostCb(); };
  canvas.addEventListener('webglcontextlost', onLost);
  resize();
  update({ zones: zones0, quests: { active: [], drafts: [], closed: [] }, movers: [], speed: 1 });
  raf = requestAnimationFrame(tick);

  return {
    update, set onLost(f) { lostCb = f; },
    setSelected(id) { zinfo.forEach((q) => { q.selT = q.id === id ? 1 : 0; q.lab.el.classList.toggle('sel', q.id === id); }); dirty = true; },
    labelEl(id) { return zpos[id] ? zpos[id].lab.el : null; },
    refit() { fit(); dirty = true; },
    dispose() {
      if (!alive) return; alive = false;
      cancelAnimationFrame(raf); ro.disconnect();
      canvas.removeEventListener('webglcontextlost', onLost);
      flows.children.forEach((m) => m.geometry.dispose());
      disposables.forEach((o) => o.dispose && o.dispose());
      renderer.dispose(); try { renderer.forceContextLoss(); } catch (_) { /* already gone */ }
      host.innerHTML = '';
    },
  };
}
