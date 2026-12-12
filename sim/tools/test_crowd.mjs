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
console.log('done in', Date.now() - t0, 'ms');
