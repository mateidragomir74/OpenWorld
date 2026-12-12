// Close-up sequence of a walker: 4 frames 0.2 s apart, camera follows the person. Output: evidence/walk_cycle_4frames.jpg
import { startServer, startEdge, killAll, SIM } from './harness.mjs';
import path from 'node:path'; import fs from 'node:fs';
const srv = await startServer(8781); const page = await (await startEdge({ port: 9333 })).init();
try {
  await page.goto(`http://127.0.0.1:${srv.port}/index.html?manual=1&camMode=free&orbitDist=4.6&orbitEl=10&orbitAz=70`);
  await page.eval(`sim.step(90)`);
  const pick = await page.eval(`(() => { const c = sim.crowd; let best = -1, bs = 0; for (let i = 0; i < c.hi; i++) { if (!c.alive[i] || c.steward[i] || c.mode[i] !== 2 || c.timer[i] > 0) continue; if (c.speed[i] > 0.9 && c.zone[i] === 0 && c.y[i] > -34 && c.y[i] < -4) { let near = 0; for (let j = 0; j < c.hi; j++) if (j !== i && c.alive[j] && Math.hypot(c.x[j] - c.x[i], c.y[j] - c.y[i]) < 3) near++; const sc = c.speed[i] - near * 0.5; if (best < 0 || sc > bs) { bs = sc; best = i; } } } return { i: best, uid: c.uid[best], x: c.x[best], y: c.y[best], sp: c.speed[best] }; })()`);
  console.log('walker', JSON.stringify(pick));
  const frames = [];
  for (let k = 0; k < 4; k++) {
    await page.eval(`(() => { const c = sim.crowd, i = ${pick.i}; sim.set({ orbitTx: c.x[i], orbitTy: c.y[i], orbitTz: 0.85, orbitAz: c.heading[i] * 180 / Math.PI, orbitDist: 4.2, orbitEl: 6 }); sim.render(); })()`);
    const info = await page.eval(`(() => { const c = sim.crowd, i = ${pick.i}; return { x: c.x[i], y: c.y[i], v: c.speed[i], phase: sim.people.phase[i] }; })()`);
    console.log('frame', k, JSON.stringify(info));
    const f = path.join(SIM, `evidence/_walk_${k}.jpg`); await page.shot(f, 900); frames.push(f);
    await page.eval(`sim.step(6)`);
  }
  console.log('errors', page.errors.slice(0, 5));
} catch (e) { console.log('FAIL', e.message, page.errors.slice(0, 5)); }
page.close(); killAll();
