// Deterministic capture driven from inside the page: plays a scenario (initial parameters + a timeline of control changes) at a fixed
// 30 steps per second, and for every captured frame posts the JPEG and the truth to the server (sim/serve.py, POST /post/...).
// The page is opened with ?manual=1 so nothing but this loop advances time.

import { resolveScenario } from './scenario.js';

const ZN = ['front', 'back', 'bar1', 'bar2'];

export function createCapture(env) {
  const { sim, canvas } = env;
  const state = { running: false, done: false, run: null, frame: 0, frames: 0, error: null, t0: 0, ms: 0 };

  async function post(kind, run, params, body, type) {
    const qs = new URLSearchParams({ run, ...params }).toString();
    let r;
    for (let attempt = 0; ; attempt++) {         // a dropped connection is retried (the server ignores a truth row it already has)
      try { r = await fetch(`/post/${kind}?${qs}`, { method: 'POST', body, headers: type ? { 'Content-Type': type } : {} }); break; }
      catch (e) { if (attempt >= 5) throw e; await new Promise((ok) => setTimeout(ok, 300 * (attempt + 1))); }
    }
    if (!r.ok) throw new Error(`POST ${kind} ${r.status}`);
  }
  const blobOf = () => new Promise((res) => canvas.toBlob(res, 'image/jpeg', 0.92));

  // ground-plane sample points for the image -> ground homography (fitted in Python)
  function homographyPoints() {
    const pts = [];
    for (let x = -40; x <= 40; x += 5) for (let y = -45; y <= 12; y += 5) { const p = env.project(x, y, 0); if (p.inFront && p.u > 0.02 && p.u < 0.98 && p.v > 0.02 && p.v < 0.98) pts.push([x, y, +p.u.toFixed(6), +p.v.toFixed(6)]); }
    return pts;
  }
  function areasJson() {
    const out = { camera: env.cameraInfo(), image_size: [canvas.width, canvas.height], homography_points_xy_uv: homographyPoints() };
    for (const z of env.zonePolys()) {
      const lift = (h) => z.polygon_m.map(([x, y]) => { const p = env.project(x, y, h); return [+p.u.toFixed(6), +p.v.toFixed(6)]; });
      out[z.name] = { ground: lift(0), body: lift(0.9), head: lift(1.65), ground_poly_world_m: z.polygon_m, area_m2: z.area_m2 };
    }
    return out;
  }
  function truthPayload(frame, T) {
    const people = T.people.map(p => [p.id, p.zone, p.feet.u, p.feet.v, p.head.u, p.head.v, p.visible_px, p.head_visible ? 1 : 0, p.x, p.y, p.state, p.role, p.in_frame ? 1 : 0]);
    return { frame, time_s: +T.time_s.toFixed(4), step: T.step, total: T.total, zones: ZN.map(n => { const z = T.zones.find(q => q.name === n); return { name: n, count: z.count, visible: z.visible, per_m2: +z.per_m2.toFixed(4) }; }), people };
  }

  // scenario: { seed, initial:{...}, timeline:[{t, action:'surge'|'disperse', share} | {t, set:{...}}], duration_s, capture_fps, steps_per_second }
  // phases (named, with duration_s) and phase-relative events are resolved first (scenario.js); the old format still works
  async function play(scn, run) {
    Object.assign(state, { running: true, done: false, run, frame: 0, error: null, t0: performance.now() });
    try {
      const given = scn; scn = resolveScenario(scn);
      const sps = scn.steps_per_second || 30, fps = scn.capture_fps || 10;
      if (sps % fps) throw new Error('steps_per_second must be a multiple of capture_fps');
      const per = sps / fps, N = Math.floor(scn.duration_s * fps), ev = [...(scn.timeline || [])].sort((a, b) => a.t - b.t);
      state.frames = N;
      await post('begin', run, {});
      env.start({ ...(scn.initial || {}), seed: scn.seed ?? scn.initial?.seed ?? 7 });
      await post('file', run, { name: 'scenario.json' }, JSON.stringify(given, null, 1), 'application/json');
      await post('file', run, { name: 'scenario_resolved.json' }, JSON.stringify(scn, null, 1), 'application/json');
      await post('file', run, { name: 'areas.json' }, JSON.stringify(areasJson(), null, 1), 'application/json');
      let ei = 0, pending = Promise.resolve();
      for (let k = 0; k < N; k++) {
        const tk = k / fps;
        while (ei < ev.length && ev[ei].t <= tk + 1e-9) {
          const e = ev[ei++];
          if (e.action === 'surge') sim.surge(e.share ?? 0.5); else if (e.action === 'disperse') sim.disperse(e.share ?? 0.5); else if (e.action === 'quest') sim.quest(e); else if (e.set) sim.set(e.set);
        }
        if (k > 0) env.stepN(per);
        const T = sim.truth();                 // renders the frame, then the id pass
        const blob = await blobOf();
        await pending;
        pending = Promise.all([post('frame', run, { n: k }, blob, 'image/jpeg'), post('truth', run, { n: k }, JSON.stringify(truthPayload(k, T)), 'application/json')]);
        state.frame = k + 1;
      }
      await pending;
      await post('end', run, {});
      state.done = true;
    } catch (e) { state.error = String(e && e.stack || e); }
    state.running = false; state.ms = performance.now() - state.t0;
    return state;
  }

  // one frame per random scene (labelled data)
  async function playRandom(scenes, run, settleSteps = 60) {
    Object.assign(state, { running: true, done: false, run, frame: 0, frames: scenes.length, error: null, t0: performance.now() });
    try {
      await post('begin', run, {});
      await post('file', run, { name: 'scenes.json' }, JSON.stringify(scenes, null, 1), 'application/json');
      let pending = Promise.resolve();
      for (let k = 0; k < scenes.length; k++) {
        const sc = scenes[k];
        env.start({ ...sc.params, seed: sc.seed });
        env.stepN(sc.steps ?? settleSteps);
        const T = sim.truth(); const blob = await blobOf();
        await pending;
        pending = Promise.all([post('frame', run, { n: k }, blob, 'image/jpeg'), post('truth', run, { n: k }, JSON.stringify(truthPayload(k, T)), 'application/json'),
          post('file', run, { name: `areas_${String(k).padStart(4, '0')}.json` }, JSON.stringify(areasJson()), 'application/json')]);
        state.frame = k + 1;
      }
      await pending; await post('end', run, {}); state.done = true;
    } catch (e) { state.error = String(e && e.stack || e); }
    state.running = false; state.ms = performance.now() - state.t0;
    return state;
  }

  return { play, playRandom, state };
}
