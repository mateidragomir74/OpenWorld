// Headless checks of the simulation (no browser): determinism, convergence, barrier integrity, graph edges.
import { Crowd, ZONE, DT, pointInPoly } from '../src/crowd.js';
const t0 = Date.now();
function run(seed, history, steps) {
  const c = new Crowd({ seed });
  const events = new Map(history.map(h => [h.step, h]));
  for (let s = 0; s < steps; s++) {
    const h = events.get(s); if (h) { if (h.surge !== undefined) c.surge(h.surge); else c.set(h.params); }
    c.step();
  }
  return c;
}
const hist = [{ step: 20, params: { front: 700, back: 300, total: 1600 } }, { step: 100, surge: 0.3 }, { step: 160, params: { penW: 12, penD: 10, clump: 0.9 } }];
const a = run(7, hist, 300), b = run(7, hist, 300), d = run(8, hist, 300);
console.log('determinism: same seed', a.hash() === b.hash(), a.hash(), b.hash(), ' different seed differs', a.hash() !== d.hash());
// graph edges free
const c0 = new Crowd({ seed: 1 });
for (const [i, j] of c0.site.edges) { const A = c0.site.nodes[i], B = c0.site.nodes[j]; if (c0.segBlocked(A.x, A.y, B.x, B.y, 0.25)) console.log('BLOCKED EDGE', A.name, B.name); }
// convergence of a surge
const c = new Crowd({ seed: 7 });
console.log('start', c.cnt.join(','), 'poly', c.countsInPolygons().join(','), 'active', c.active);
c.surge(0.5);
const rows = [];
for (let s = 0; s <= 900; s++) {
  if (s % 60 === 0) rows.push(`t=${(s * DT).toFixed(0)}s poly=${c.countsInPolygons().join(',')} assigned=${c.cnt.join(',')} target=${c.tgt.join(',')}`);
  c.step();
}
console.log(rows.join('\n'));
// integrity: nobody inside the barrier lines or the obstacles
let bad = 0;
const S = c.site;
for (let i = 0; i < c.hi; i++) if (c.alive[i]) { if (c._blockedPoint(c.x[i], c.y[i], 0.0)) bad++; }
console.log('agents inside obstacles/barrier lines:', bad, 'of', c.active);
// pen occupancy at 560 / disperse
c.disperse(0.5); for (let s = 0; s < 600; s++) c.step();
console.log('after disperse t+20s poly', c.countsInPolygons().join(','), 'assigned', c.cnt.join(','), 'target', c.tgt.join(','));
// timing at 4000
const big = new Crowd({ seed: 3, params: { front: 900, back: 900, total: 4000 } });
const t1 = performance.now(); for (let s = 0; s < 60; s++) big.step(); console.log('4000 agents: ms/step', ((performance.now() - t1) / 60).toFixed(2), 'active', big.active);

// ---------------------------------------------------------------- the second site: Beach, Please! 2026 at true scale
console.log('--- site beachplease');
const bpRun = (seed, params) => new Crowd({ seed, site: 'beachplease', params });
{
  const a = bpRun(7), b = bpRun(7), d = bpRun(8);
  for (let s = 0; s < 300; s++) { a.step(); b.step(); d.step(); }
  console.log('determinism: same seed', a.hash() === b.hash(), ' different seed differs', a.hash() !== d.hash(), ' siteName', a.siteName);
}
// graph edges free (margin 0.25) for every pen size in range
let bpBlocked = 0, bpSizes = 0;
for (const W of [20, 40, 80]) for (const D of [46, 60]) {
  const k = bpRun(1, { penW: W, penD: D }); bpSizes++;
  for (const [i, j] of k.site.edges) { const A = k.site.nodes[i], B = k.site.nodes[j]; if (k.segBlocked(A.x, A.y, B.x, B.y, 0.25)) { bpBlocked++; console.log('BLOCKED EDGE', `${W}x${D}`, A.name, B.name); } }
}
console.log(`blocked graph edges over ${bpSizes} pen sizes (20/40/80 x 46/60):`, bpBlocked);
// 60 s from the default start: nobody inside an obstacle or the runway (the six performers stand on the stage deck by design)
const bp = bpRun(7, undefined);
console.log('start', bp.cnt.join(','), 'poly', bp.countsInPolygons().join(','), 'active', bp.active, 'params', JSON.stringify({ front: bp.params.front, back: bp.params.back, total: bp.params.total, penW: bp.params.penW, penD: bp.params.penD }));
for (let s = 0; s < 1800; s++) bp.step();
let bpBad = 0, inRunway = 0;
const RW = bp.site.rects[1];
for (let i = 0; i < bp.hi; i++) if (bp.alive[i] && bp.steward[i] !== 2) {
  if (bp._blockedPoint(bp.x[i], bp.y[i], 0.0)) bpBad++;
  if (bp.x[i] > RW[0] && bp.x[i] < RW[2] && bp.y[i] > RW[1] && bp.y[i] < RW[3]) inRunway++;
}
console.log('agents inside obstacles/barrier lines after 60 s:', bpBad, 'of', bp.active, ' inside the runway rect:', inRunway);
// a surge of 0.6 (back -> front, about 100 m walks) reaches its target
{
  const c = bpRun(7), want = c.params.front + Math.round(c.cnt[2] * 0.6); c.surge(0.6);
  let hit = -1;
  for (let s = 0; s <= 30 * 180; s++) { if (s % 30 === 0 && hit < 0 && c.countsInPolygons()[1] >= Math.floor(want * 0.98)) hit = s / 30; c.step(); }
  console.log(`surge 0.6: front target ${want}, reached 98% at t=${hit < 0 ? 'NEVER' : hit + 's'} (limit 180 s), poly at 180 s ${c.countsInPolygons().join(',')}`);
}
// a disperse fills both bar queues and both bars keep serving
{
  const c = bpRun(7); c.surge(0.6); for (let s = 0; s < 30 * 120; s++) c.step();
  const sv = [[], []]; c.onServed = (i, q) => sv[q].push(c.time);
  const t0 = c.time; c.disperse(0.5);
  const qlen = [[], []];
  for (let s = 0; s < 30 * 400; s++) {
    c.step();
    if (s % 30 === 29) for (let q = 0; q < 2; q++) { let n = 0; for (let i = 0; i < c.hi; i++) if (c.alive[i] && c.zone[i] === 3 + q && c.qslot[i] >= 0 && c.mode[i] !== 3) n++; qlen[q].push(n); }
  }
  const cap = c.site.queues.map(q => q.slots.length);
  const stalls = [0, 1].map(q => {
    const ts = [t0, ...sv[q].map(t => t), c.time]; let worst = 0;
    for (let k = 1; k < ts.length; k++) { const a = Math.floor(ts[k - 1] - t0), b = Math.floor(ts[k] - t0); if (b - a > 1 && Math.min(...qlen[q].slice(a, b)) > 0) worst = Math.max(worst, ts[k] - ts[k - 1]); }
    return +worst.toFixed(1);
  });
  console.log(`disperse: bar queues ${qlen[0].at(-1)}/${cap[0]} and ${qlen[1].at(-1)}/${cap[1]} people, served ${sv[0].length} and ${sv[1].length}, longest silent gap with a queue ${stalls[0]} s and ${stalls[1]} s (limit 40 s)`);
}
const bpBig = bpRun(3, { front: 1500, back: 1500, total: 4000 });
const tb = performance.now(); for (let s = 0; s < 60; s++) bpBig.step(); console.log('beachplease 4000 agents: ms/step', ((performance.now() - tb) / 60).toFixed(2), 'active', bpBig.active);
console.log('done in', Date.now() - t0, 'ms');
