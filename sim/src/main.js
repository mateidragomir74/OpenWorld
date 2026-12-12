import * as THREE from 'three';
import { Crowd, DT, ZONE_NAMES, ZONE, MODE } from './crowd.js';
import { World } from './world.js';
import { People } from './people.js';
import { Weather, WEATHER_PRESETS } from './weather.js';
import { CamRig, CAM_PRESETS } from './camera.js';
import { Post } from './post.js';
import { Panel, SCHEMA } from './ui.js';
import { createCapture } from './capture.js';
import { CROWD_KEYS } from './scenario.js';

const q = new URLSearchParams(location.search);
const MANUAL = q.get('manual') === '1';
const FEED = q.get('feed') === '1';   // festival feed mode (feed.js): the page plays the festival for the app
const SITE = q.get('site') === 'beachplease' ? 'beachplease' : 'default';
const W = Number(q.get('w')) || 1920, H = Number(q.get('h')) || 1080;
const BASE_EXPOSURE = 1.0;

// ---------------------------------------------------------------- renderer and scene
const canvas = document.getElementById('c');
canvas.width = W; canvas.height = H;
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance', alpha: false, stencil: false });
renderer.setPixelRatio(1); renderer.setSize(W, H, false);
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
renderer.toneMapping = SITE === 'beachplease' ? THREE.NeutralToneMapping : THREE.AgXToneMapping;   // flat map colours keep their saturation with the neutral curve renderer.toneMappingExposure = 1.0; renderer.outputColorSpace = THREE.SRGBColorSpace;
const BP_HI = ['plan', 'aerial', 'site'];   // overview presets of the big site: clean image, no vignette / softness / grain / grade unless asked
const userSet = new Set();
const gl = renderer.getContext(); const dbg = gl.getExtension('WEBGL_debug_renderer_info');
const GPU = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);

const scene = new THREE.Scene();
const sun = new THREE.DirectionalLight(0xffffff, 3);
sun.castShadow = true; sun.shadow.mapSize.set(4096, 4096); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.03; sun.shadow.radius = 2.2;
scene.add(sun, sun.target);
const world = new World(scene, SITE);
const weather = new Weather(renderer, scene, world, sun);
const rig = new CamRig(W / H, SITE);
const post = new Post(renderer, W, H);
const crowd = new Crowd({ seed: Number(q.get('seed')) || 7, site: SITE });
const people = new People(scene, 4800);
let barrierSite = null;
rig.cam.layers.enableAll();   // 0 world, 1 people, 2 sky / rain / light beams (left out of the id pass)

// ---------------------------------------------------------------- id pass: every person in a unique flat colour, same camera and size as the frame
let idRT = null, idBuf = null; const idBlack = new THREE.MeshBasicMaterial({ color: 0x000000, fog: false, toneMapped: false, side: THREE.DoubleSide });
function idPass() {
  const r = renderer, w = renderer.domElement.width, h = renderer.domElement.height;
  if (!idRT || idRT.width !== w || idRT.height !== h) { idRT?.dispose(); idRT = new THREE.WebGLRenderTarget(w, h, { type: THREE.UnsignedByteType, format: THREE.RGBAFormat, colorSpace: THREE.NoColorSpace, depthBuffer: true, samples: 0 }); idBuf = new Uint8Array(w * h * 4); }
  const cam = rig.cam, oldBg = scene.background, oldFog = scene.fog, oldAuto = r.shadowMap.autoUpdate, oldTM = r.toneMapping, cc = new THREE.Color(); r.getClearColor(cc); const ca = r.getClearAlpha();
  r.shadowMap.autoUpdate = false; scene.background = null; scene.fog = null; r.toneMapping = THREE.NoToneMapping; r.setClearColor(0x000000, 1);
  r.setRenderTarget(idRT); r.autoClear = true;
  cam.layers.set(0); scene.overrideMaterial = idBlack; r.render(scene, cam); scene.overrideMaterial = null;     // everything that can hide a person
  for (const m of people.meshes) m.material = m.userData.idMat;
  r.autoClear = false; cam.layers.set(1); r.render(scene, cam);                                                // the people, depth-tested against the world
  for (const m of people.meshes) m.material = m.userData.colMat;
  r.readRenderTargetPixels(idRT, 0, 0, w, h, idBuf);
  cam.layers.enableAll(); r.setRenderTarget(null); r.autoClear = true; r.shadowMap.autoUpdate = oldAuto; scene.background = oldBg; scene.fog = oldFog; r.toneMapping = oldTM; r.setClearColor(cc, ca);
  // count pixels per row id; head pixels have B = 255
  const vis = new Int32Array(MAXID), head = new Int32Array(MAXID);
  for (let p = 0, n = w * h * 4; p < n; p += 4) { const id = idBuf[p] | (idBuf[p + 1] << 8); if (id) { vis[id]++; if (idBuf[p + 2] > 127) head[id]++; } }
  return { vis, head, w, h };
}
const MAXID = 5300;

// ---------------------------------------------------------------- state outside the crowd / camera / weather modules
const misc = { speed: 1, paused: false, share: 0.5, exposure: 0, grain: 1, soft: 1, vignette: 1, bloom: 0.12, ao: 1, quality: 'full', weather: 'clear', labels: SITE === 'beachplease' && !MANUAL };
// CROWD_KEYS (which sim.set keys go to the crowd model) is shared with the headless runner: src/scenario.js
const WEATHER_KEYS = ['sunEl', 'sunAz', 'cloud', 'haze', 'fog', 'rain', 'wind', 'stageLights'];
const CAM_KEYS = ['camPreset', 'camMode', 'camH', 'camDist', 'camPitch', 'lens', 'camX', 'camYaw', 'orbitTx', 'orbitTy', 'orbitTz', 'orbitDist', 'orbitAz', 'orbitEl'];
let frameNo = 0, lastRender = { alpha: 0 };

function applyQuality(qv) {
  post.setQuality(qv);
  const sz = qv === 'full' ? 4096 : 2048;
  if (sun.shadow.mapSize.x !== sz) { sun.shadow.mapSize.set(sz, sz); sun.shadow.map?.dispose(); sun.shadow.map = null; }
}

function set(p) {
  p = { ...(p && p.state && typeof p.state === 'object' ? p.state : p) };   // accepts a scenario object or a plain params object
  delete p.effectiveTotal;
  const hadPreset = p.weather !== undefined;
  if (p.weather !== undefined) {
    const pr = WEATHER_PRESETS[p.weather];
    if (pr) { weather.set(pr); misc.weather = p.weather; }
    else misc.weather = 'custom';
    delete p.weather;
  }
  if (p.orbit) { for (const [k, v] of Object.entries(p.orbit)) p['orbit' + k[0].toUpperCase() + k.slice(1)] = v; delete p.orbit; }
  const w = {}, c = {}, cr = {};
  for (const [k, v] of Object.entries(p)) {
    if (CROWD_KEYS.includes(k)) cr[k] = Number(v);
    else if (k === 'seed') cr.seed = Number(v);
    else if (WEATHER_KEYS.includes(k)) { w[k] = Number(v); }
    else if (CAM_KEYS.includes(k)) c[k] = ['camPreset', 'camMode'].includes(k) ? v : Number(v);
    else if (k === 'labels') { misc.labels = v === 'all' ? 'all' : (v === true || v === 'true' || v === 1 || v === '1'); world.setLabels(misc.labels); }
    else if (k in misc) {
      if (['vignette', 'soft', 'grain'].includes(k)) userSet.add(k);
      if (typeof misc[k] === 'boolean') misc[k] = v === true || v === 'true' || v === 1 || v === '1';
      else if (typeof misc[k] === 'number') misc[k] = Number(v); else misc[k] = v;
      if (k === 'quality') applyQuality(misc.quality);
    }
  }
  if (Object.keys(w).length) { weather.set(w); if (!hadPreset) misc.weather = 'custom'; }
  if (Object.keys(c).length) rig.set(c);
  if (Object.keys(cr).length) crowd.set(cr);
  return get();
}

function get() {
  const pend = {}; for (const q of crowd.pending) Object.assign(pend, q.params);   // requested values show immediately; they apply at the next step boundary
  return { site: SITE, ...crowd.params, seed: crowd.seed, ...pend, ...misc, ...weather.state, ...rig.s, orbitAz: rig.s.orbitAz, effectiveTotal: pend.total ?? crowd.params.total };
}

// ---------------------------------------------------------------- render
// Draw the post-processed scene from `cam`. hi: an overview preset (clean image). advance: count this draw in the grain frame number.
function drawView(cam, hi, advance = true) {
  const bp = SITE === 'beachplease';
  const expo = BASE_EXPOSURE * Math.pow(2, misc.exposure) * weather.exposureAuto * (bp ? (weather.bpExposure ?? 1) : 1);
  const clean = (k) => (hi && !userSet.has(k)) ? 0 : misc[k];
  post.render(scene, cam, { ao: misc.ao, bloom: misc.bloom * (0.6 + 0.9 * weather.nightness + 0.7 * weather.stage), exposure: expo, grain: clean('grain'), soft: clean('soft'), vignette: clean('vignette'), grade: bp ? (hi ? 0 : 0.35) : undefined, frame: advance ? frameNo++ : frameNo, bloomThreshold: 1.3 - 0.5 * weather.nightness });
}
// feed.js hooks in here: beforeDraw(T) runs after the frame is updated and before the user's view is drawn; true = it drew (shadow map is current)
const hooks = { beforeDraw: null };
// the feed camera pass: the same scene and look from the fixed feed camera, without the world labels (the user's view is drawn right after)
const feedRig = FEED ? new CamRig(W / H, SITE) : null;
if (feedRig) { feedRig.setAspect(W / H); feedRig.cam.layers.disableAll(); for (const l of [0, 1, 2]) feedRig.cam.layers.enable(l); }   // not layer 3: the quest highlight
function drawFeedView(T) {
  const lg = world.labelGroup, vis = lg ? lg.visible : false;
  if (lg) lg.visible = false;
  weather.update(T, feedRig.cam, misc.quality);
  drawView(feedRig.cam, false, false);
  weather.update(T, rig.cam, misc.quality);
  if (lg) lg.visible = vis;
}

function renderFrame(alpha = 0) {
  if (barrierSite !== crowd.site) { world.buildBarriers(crowd.site); barrierSite = crowd.site; }
  const T = crowd.time + alpha * DT;
  people.update(crowd, alpha, T, crowd.params.energy, crowd.seed);
  if (SITE === 'beachplease') { const s = rig.s; weather.focus = s.camMode === 'free' && s.orbitDist < 260 ? { x: s.orbitTx, y: s.orbitTy, r: Math.min(130, Math.max(60, s.orbitDist * 0.9)) } : null; world.updateLabels(rig.cam); }
  weather.update(T, rig.cam, misc.quality);
  sun.position.copy(sun.position);
  const bp = SITE === 'beachplease', hi = bp && BP_HI.includes(rig.s.camPreset) && rig.s.camMode !== 'free';
  const fed = hooks.beforeDraw ? hooks.beforeDraw(T) : false;
  if (fed) renderer.shadowMap.autoUpdate = false;   // the feed pass just rendered the shadow map for this frame
  drawView(rig.cam, hi);
  if (fed) renderer.shadowMap.autoUpdate = true;
  lastRender.alpha = alpha;
}

// ---------------------------------------------------------------- truth
function stateName(i) {
  if (crowd.sit[i]) return 'sit';
  return crowd.speed[i] > 0.3 ? 'walk' : 'stand';
}
const HEAD_MIN_PX = 3;   // a head counts as visible when at least this many of its pixels survive in the id pass
function truth(opts = {}) {
  const counts = crowd.countsInPolygons(), polys = crowd.zonePolys;
  const idp = opts.visibility === false ? null : (renderFrame(lastRender.alpha), idPass());
  const zones = [], zvis = [0, 0, 0, 0, 0], zbody = [0, 0, 0, 0, 0];
  for (let z = 1; z <= 4; z++) zones.push({ id: z, name: ZONE_NAMES[z], count: counts[z], area_m2: crowd.zoneArea[z], per_m2: counts[z] / crowd.zoneArea[z] });
  const out = [], pr = {};
  for (let i = 0; i < crowd.hi; i++) {
    if (!crowd.alive[i]) continue;
    people.appearance(crowd, i, crowd.seed);
    const x = crowd.x[i], y = crowd.y[i], z = crowd.elev[i], h = people.appH[i];
    const f = rig.project(x, y, z, {}), hd = rig.project(x, y, z + h, {});
    const zi = crowd.zoneOfPoint(x, y);
    let vpx = null, hpx = null, hv = null;
    if (idp) { const id = people.rowOf[i] + 1; vpx = idp.vis[id]; hpx = idp.head[id]; hv = hpx >= HEAD_MIN_PX; if (zi > 0) { if (hv) zvis[zi]++; if (vpx > 0) zbody[zi]++; } }
    out.push({ id: crowd.uid[i], zone: ZONE_NAMES[zi], assigned: ZONE_NAMES[crowd.zone[i]], x: +x.toFixed(3), y: +y.toFixed(3), state: stateName(i), role: crowd.steward[i] === 2 ? 'performer' : crowd.steward[i] ? 'steward' : 'visitor', height_m: +h.toFixed(3),
      feet: { u: +f.u.toFixed(5), v: +f.v.toFixed(5) }, head: { u: +hd.u.toFixed(5), v: +hd.v.toFixed(5) }, in_frame: f.inFront && f.u >= 0 && f.u <= 1 && f.v >= 0 && f.v <= 1, visible_px: vpx, head_px: hpx, head_visible: hv, quest: crowd.questOf(i) });
  }
  if (idp) for (const z of zones) { z.visible = zvis[z.id]; z.visible_body = zbody[z.id]; }
  return { step: crowd.stepCount, time_s: crowd.time, total: out.length, camera: { mode: rig.s.camMode, preset: rig.s.camPreset }, zones, people: out };
}
function zones() {
  const out = [];
  for (let z = 1; z <= 4; z++) {
    const poly = crowd.zonePolys[z];
    out.push({ id: z, name: ZONE_NAMES[z], polygon_m: poly.map(p => [p[0], p[1]]), image: poly.map(p => { const r = rig.project(p[0], p[1], 0, {}); return [+r.u.toFixed(5), +r.v.toFixed(5)]; }) });
  }
  return out;
}

// ---------------------------------------------------------------- sim API
const sim = {
  set, get,
  step(n = 1) { for (let i = 0; i < n; i++) crowd.step(); acc = 0; renderFrame(0); return crowd.stepCount; },
  render() { renderFrame(lastRender.alpha); },
  truth, zones,
  surge(share = misc.share) { crowd.surge(share); }, disperse(share = misc.share) { crowd.disperse(share); },
  quest(o) { return crowd.quest(o); }, quests() { return crowd.questStatus(); },
  action(a) {
    if (a === 'surge') this.surge(); else if (a === 'disperse') this.disperse();
    else if (a === 'quest') this.quest({ from: 'back', to: 'bar1', offered: 120, name: 'free drink at bar 1' });
    else if (a === 'copy') { const s = JSON.stringify(this.scenario(), null, 1); (navigator.clipboard?.writeText(s) || Promise.reject()).catch(() => { const t = document.createElement('textarea'); t.value = s; document.body.appendChild(t); t.select(); document.execCommand('copy'); t.remove(); }); }
    else if (a === 'save') { const a2 = document.createElement('a'); a2.href = this.capture(); a2.download = 'crowd_frame.jpg'; a2.click(); }
  },
  scenario() { return { version: 1, state: get(), seed: crowd.seed, step: crowd.stepCount, control_history: crowd.history, url: location.href }; },
  capture(type = 'image/jpeg', quality = 0.92) { renderFrame(lastRender.alpha); return canvas.toDataURL(type, quality); },
  readout: () => hudText(), crowd, people, rig, weather, world, post, renderer, scene, gpu: GPU, manual: MANUAL,
  stats: { fps: 0, ms: 0 },
  async bench(seconds = 10) {   // continuous rendering for N seconds, reports ms per frame
    const t0 = performance.now(); let n = 0, worst = 0, last = t0;
    while (performance.now() - t0 < seconds * 1000) {
      if (!misc.paused && !MANUAL) { crowd.step(); } else crowd.step();
      renderFrame(0); gl.finish(); const now = performance.now(); worst = Math.max(worst, now - last); last = now; n++;
      if (n % 8 === 0) await new Promise(r => setTimeout(r, 0));
    }
    const dt = performance.now() - t0; return { frames: n, seconds: dt / 1000, fps: n / (dt / 1000), ms_per_frame: dt / n, worst_ms: worst, active: crowd.active };
  },
};
// start a scenario from scratch: parameters (weather preset first), then a fresh crowd with that seed
function start(init) {
  const p = { ...init };
  if (p.weather) { set({ weather: p.weather }); delete p.weather; }
  set(p); crowd.step();
  crowd.reset(crowd.seed, { ...crowd.params }); weather.recompute(); renderFrame(0);
}
const cap = createCapture({ sim, canvas, start, stepN: (n) => { for (let i = 0; i < n; i++) crowd.step(); acc = 0; },
  project: (x, y, z) => rig.project(x, y, z, {}),
  cameraInfo: () => ({ ...rig.s, aspect: W / H, sensor_width_mm: 36 }),
  zonePolys: () => zones().map(z => ({ ...z, area_m2: crowd.zoneArea[z.id] })) });
sim.start = start; sim.play = (scn, run) => { cap.play(scn, run); return true; }; sim.playRandom = (sc, run) => { cap.playRandom(sc, run); return true; }; sim.playState = cap.state;
window.sim = sim;

// ---------------------------------------------------------------- loop
let acc = 0, lastT = performance.now(), fpsAcc = 0, fpsN = 0, hudT = 0, uiT = 0;
// advance(now, draw): one step of the page (crowd steps in real time, optional render, HUD). Called by requestAnimationFrame, and in feed mode
// also by the background clock below when rAF is not running (hidden, minimised or covered window).
function advance(now, draw) {
  const dt = Math.min(0.1, Math.max(0, (now - lastT) / 1000)); lastT = Math.max(lastT, now);
  if (!misc.paused) { acc += dt * misc.speed; let n = 0; while (acc >= DT && n++ < 6) { crowd.step(); acc -= DT; } if (acc > DT) acc = 0; }
  if (draw) renderFrame(misc.paused ? 0 : acc / DT);
  fpsAcc += dt; fpsN++;
  if (fpsAcc > 0.5) { sim.stats.fps = fpsN / fpsAcc; sim.stats.ms = 1000 * fpsAcc / fpsN; fpsAcc = 0; fpsN = 0; }
  hudT += dt; uiT += dt;
  if (hudT > 0.25) { hudT = 0; document.getElementById('hud').textContent = hudText(); }
  if (uiT > 0.6) { uiT = 0; panel.refresh(get()); }
}
let lastRaf = performance.now(), lastBgDraw = 0;
function frame(now) { lastRaf = performance.now(); advance(now, true); requestAnimationFrame(frame); }
// Feed mode only: a Web Worker clock (worker timers are not throttled in background tabs, page timers are clamped to 1 s and later to 1 per
// minute). Every ~66 ms it runs the page's step itself when rAF has been silent for 250 ms or the page is hidden; otherwise rAF does it, never both.
const bgSubs = [];
let bgActive = false;
const isBackground = () => FEED && (document.hidden || performance.now() - lastRaf > 250);
function startBgClock() {
  let w; try { w = new Worker(URL.createObjectURL(new Blob(['setInterval(() => postMessage(0), 66);'], { type: 'text/javascript' }))); } catch (e) { console.warn('background clock unavailable', e); return; }
  w.onmessage = () => {
    const t = performance.now();
    bgActive = isBackground();
    if (bgActive) { const draw = t - lastBgDraw >= 120; if (draw) lastBgDraw = t; advance(t, draw); }   // about 8 renders per second, crowd stepped in real time
    for (const f of bgSubs) f(t, bgActive);
  };
}
function hudText() {
  const c = crowd.countsInPolygons(), z = crowd.zoneArea;
  return [...(sim.link ? [sim.link.line] : []), `fps ${sim.stats.fps.toFixed(0)}   ${sim.stats.ms.toFixed(1)} ms`,
    `people on site ${crowd.active}`,
    `front pen  ${String(c[1]).padStart(4)}  ${(c[1] / z[1]).toFixed(2)} /m2`,
    `back area  ${String(c[2]).padStart(4)}  ${(c[2] / z[2]).toFixed(2)} /m2`,
    `bar queues ${String(c[3] + c[4]).padStart(4)}`,
    `elsewhere  ${String(c[0]).padStart(4)}`,
    `target ${crowd.tgt[1]} / ${crowd.tgt[2]}   t ${crowd.time.toFixed(1)} s`,
    ...crowd.questStatus().slice(-3).map(q => `quest ${q.id}${q.name ? ' "' + q.name.slice(0, 28) + '"' : ''} ${q.from}>${q.to}${q.ended ? ' (ended)' : ''}: offered ${q.offered}, deciding ${q.pending}, said no ${q.declined}, yes ${q.accepted} (walking ${q.walking}, there ${q.arrived + q.served}, no-show ${q.noshow}${q.full ? `, queue full ${q.full}` : ''})`)].join('\n');
}

// ---------------------------------------------------------------- pointer (free view)
let drag = null;
canvas.addEventListener('contextmenu', e => e.preventDefault());
canvas.addEventListener('pointerdown', e => { if (rig.s.camMode !== 'free') return; drag = { x: e.clientX, y: e.clientY, mode: e.button === 2 ? 'pan' : 'orbit' }; canvas.setPointerCapture(e.pointerId); });
canvas.addEventListener('pointermove', e => { if (!drag) return; const sc = W / canvas.getBoundingClientRect().width; rig.drag((e.clientX - drag.x) * sc, (e.clientY - drag.y) * sc, drag.mode); drag.x = e.clientX; drag.y = e.clientY; });
canvas.addEventListener('pointerup', () => { drag = null; });
canvas.addEventListener('wheel', e => { if (rig.s.camMode !== 'free') return; e.preventDefault(); rig.zoom(e.deltaY > 0 ? 1.1 : 0.91); }, { passive: false });

// ---------------------------------------------------------------- start
const panel = new Panel(document.getElementById('panel'), sim, SITE);
const initial = {};
for (const [k, v] of q.entries()) { if (['manual', 'w', 'h', 'site'].includes(k)) continue; initial[k] = isNaN(Number(v)) || v === '' ? v : Number(v); }
// weather first, then the rest
if (initial.weather) { set({ weather: initial.weather }); delete initial.weather; }
applyQuality(misc.quality);
rig.setAspect(W / H);
set(initial);
crowd.step();   // apply queued parameters at step 0
if (Object.keys(initial).some(k => ['front', 'back', 'total', 'penW', 'penD', 'seed', 'clump', 'barFill'].includes(k))) {
  // initial parameters from the URL define the starting crowd (not a transfer)
  const p = { ...crowd.params }; crowd.reset(crowd.seed, p);
}
weather.recompute();
renderFrame(0);
panel.refresh(get());
document.getElementById('hud').textContent = hudText();
world.setLabels(misc.labels);
if (world.groundReady) { await world.groundReady; renderFrame(0); }
window.simReady = true;
if (!MANUAL && FEED) import('./feed.js').then(m => m.startFeed(sim, q, { THREE, scene, canvas, hooks, drawFeedView, W, H, onClock: (f) => bgSubs.push(f), isBackground }));   // feed mode replaces the app link
else if (!MANUAL && (location.pathname.startsWith('/sim/') || q.get('link') === '1')) import('./applink.js').then(m => m.startLink(sim, q));
if (!MANUAL && FEED) startBgClock();
if (!MANUAL) requestAnimationFrame(frame);
