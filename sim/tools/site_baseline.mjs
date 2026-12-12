// Fingerprints of the default site's crowd for fixed seeds and control histories. `node sim/tools/site_baseline.mjs` prints JSON;
// `node sim/tools/site_baseline.mjs --check sim/tools/site_baseline.json` compares against a saved copy (exit 1 on any difference).
// Any change to site.js / crowd.js must keep these identical: the camera benchmark and the sensor runs depend on it.
import { readFileSync } from 'node:fs';
import { Crowd } from '../src/crowd.js';
function run(seed, params, script) {
  const c = new Crowd({ seed, params }), out = [c.hash()];
  for (const [n, act] of script) { if (act) act(c); for (let i = 0; i < n; i++) c.step(); out.push(c.hash(), c.cnt.join('/'), c.active); }
  return out;
}
const R = {
  s7_default: run(7, undefined, [[300], [600, c => c.surge(0.6)], [600, c => c.disperse(0.25)], [300, c => c.set({ total: 1700 })], [300, c => c.set({ total: 1000, front: 100 })]]),
  s3_big: run(3, { front: 900, back: 900, total: 4000 }, [[200], [300, c => c.set({ barFill: 40 })]]),
  s11_pen: run(11, { penW: 24, penD: 9 }, [[200], [300, c => c.set({ penW: 12, penD: 13 })], [300, c => c.surge(0.5)]]),
  s5_quest: run(5, undefined, [[100], [900, c => c.quest({ from: 'back', to: 'bar1', offered: 120 })], [600, c => c.quest({ from: 'front', to: 'side', offered: 80, appeal: 0.8 })]]),
  s7_legacy: run(7, { legacyRules: 1 }, [[300], [600, c => c.surge(0.6)], [600, c => c.disperse(0.25)]]),
  s9_bars: run(9, { barFill1: 30, barFill2: 0, serviceMin: 4, serviceMax: 9 }, [[900], [600, c => c.set({ barFill2: 25 })]]),
};
const i = process.argv.indexOf('--check');
if (i < 0) console.log(JSON.stringify(R, null, 1));
else {
  const want = JSON.parse(readFileSync(process.argv[i + 1], 'utf8')); let bad = 0;
  for (const k of Object.keys(want)) if (JSON.stringify(want[k]) !== JSON.stringify(R[k])) { bad++; console.log('DIFFERENT', k); }
  console.log(bad ? `${bad} of ${Object.keys(want).length} runs differ` : `all ${Object.keys(want).length} runs identical`); process.exit(bad ? 1 : 0);
}
