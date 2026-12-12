// Foot-planting check: a steady walker, world position of both ankles over 90 frames; during stance (ankle at ground height) the
// ankle must not move in world space. Reports the drift of each stance interval.
import { startServer, startEdge, killAll } from './harness.mjs';
const srv = await startServer(8781); const page = await (await startEdge({ port: 9333 })).init();
try {
  await page.goto(`http://127.0.0.1:${srv.port}/index.html?manual=1&front=0&back=0&total=200`);
  const res = await page.eval(`(async () => {
    sim.step(30);
    const c = sim.crowd, P = sim.people;
    let pick = -1;
    for (let k = 0; k < 400 && pick < 0; k++) { sim.step(1);
      for (let i = 0; i < c.hi; i++) { if (c.alive[i] && !c.steward[i] && c.mode[i] === 2 && c.timer[i] <= 0 && c.speed[i] > 1.1) { pick = i; break; } } }
    if (pick < 0) return { error: 'no walker' };
    const rec = [];
    for (let k = 0; k < 120; k++) {
      sim.step(1); sim.render();
      if (!c.alive[pick] || c.mode[pick] !== 2 || c.timer[pick] > 0) break;
      const row = P.rowOf[pick], o = row * 32 * 4, s = P.appH[pick] / 1.75;
      const f = [0, 1].map(side => { const b = o + (7 + side) * 8; return { x: P.pose[b + 4], y: P.pose[b + 5], z: P.pose[b + 6] }; });
      rec.push({ k, sp: c.speed[pick], head: c.heading[pick], f, s });
    }
    return { rec, uid: c.uid[pick] };
  })()`);
  if (res.error) { console.log(res.error); } else {
    const rec = res.rec; console.log('frames', rec.length, 'speed', rec[0].sp.toFixed(2), '->', rec.at(-1).sp.toFixed(2), 'heading change deg', ((rec.at(-1).head - rec[0].head) * 180 / Math.PI).toFixed(1));
    for (const side of [0, 1]) {
      // stance: ankle height at its minimum (within 4 mm); drift = movement of the ankle between consecutive stance frames minus nothing (world frame)
      const ys = rec.map(r => r.f[side].y), ymin = Math.min(...ys);
      let runs = [], cur = [];
      rec.forEach((r, i) => { if (r.f[side].y < ymin + 0.004) cur.push(i); else { if (cur.length > 3) runs.push(cur); cur = []; } }); if (cur.length > 3) runs.push(cur);
      const out = runs.map(rn => { const a = rec[rn[0]].f[side], b = rec[rn.at(-1)].f[side]; return { frames: rn.length, drift_mm: +(Math.hypot(b.x - a.x, b.z - a.z) * 1000).toFixed(1), travelled_mm: +(rec[rn.at(-1)].k - rec[rn[0]].k) * 1.3 * 1000 / 30 }; });
      console.log('foot', side, 'ankle height min', ymin.toFixed(3), 'stance runs', JSON.stringify(out));
    }
  }
  console.log('errors', page.errors.slice(0, 5));
} catch (e) { console.log('FAIL', e.message, page.errors.slice(0, 5)); }
page.close(); killAll();
