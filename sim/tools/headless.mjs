// Headless run of the crowd simulator with simulated payments and app GPS (no rendering, no browser).
//
//   node sim/tools/headless.mjs <scenario.json> --out data/sim/<run> [--phase hold=300 ...] [--scale 2]
//        [--set sensors.gps.app_share=0.5 ...] [--check-truth data/sim/res_4k/truth.csv] [--quiet]
//
// Plays the scenario exactly as the browser capture does (same start sequence, events applied at the same captured-frame
// boundaries, 30 steps per second), so for the same scenario the crowd is identical to the captured video's (checked with
// --check-truth against a capture's truth.csv; captures made before 12 Dec used the old bar-queue and steering rules: add
// --set initial.legacyRules=1 to reproduce them). Writes into --out:
//   scenario.json           the scenario with the overrides applied
//   scenario_resolved.json  phases with start_s/end_s, timeline with absolute t, duration_s
//   truth_zones.csv         per truth tick: true counts per zone (feet in polygon), bar queue state, sensor totals
//   payments.csv            t, payment_id, wristband_id, terminal_id, bar, amount, currency   (what the payment system sees)
//   gps.csv                 t, device_id, lat, lon, accuracy_m                              (what the app server receives)
//   gps_truth.csv           per fix: device_id, uid, true x/y (m), true zone, fix x/y (m)   (for scoring only)
//   zones_m.json            zone polygons in metres and the lat/lon origin
//   run.json                summary (site, counts, wall time, crowd hash, overrides)
// A scenario names its ground at top level ("site": "beachplease"; default "default"); --set site=beachplease overrides it.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { Crowd } from '../src/crowd.js';
import { resolveScenario, applyOverrides, applyEvent, scenarioSite, CROWD_KEYS } from '../src/scenario.js';
import { Sensors, sensorConfig } from '../src/sensors.js';

function parseArgs(argv) {
  const a = { phases: {}, set: {}, scale: 1, out: null, scenario: null, checkTruth: null, quiet: false, noSensors: false };
  const val = (v) => { if (v === 'true') return true; if (v === 'false') return false; const n = Number(v); if (v !== '' && isFinite(n)) return n; try { return JSON.parse(v); } catch { return v; } };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    const kv = () => { const s = argv[++i]; const j = s.indexOf('='); if (j < 1) throw new Error(`${k} needs key=value, got ${s}`); return [s.slice(0, j), s.slice(j + 1)]; };
    if (k === '--out') a.out = argv[++i];
    else if (k === '--phase') { const [n, v] = kv(); a.phases[n] = Number(v); }
    else if (k === '--set') { const [n, v] = kv(); a.set[n] = val(v); }
    else if (k === '--scale') a.scale = Number(argv[++i]);
    else if (k === '--check-truth') a.checkTruth = argv[++i];
    else if (k === '--quiet') a.quiet = true;
    else if (k === '--no-sensors') a.noSensors = true;
    else if (k.startsWith('--')) throw new Error(`unknown option ${k}`);
    else a.scenario = k;
  }
  if (!a.scenario) throw new Error('usage: node sim/tools/headless.mjs <scenario.json> --out <dir> [--phase name=s] [--scale f] [--set key=value]');
  return a;
}

function csv(rows, cols) {
  const esc = (v) => (typeof v === 'number' ? (Number.isInteger(v) ? String(v) : v.toFixed(Math.abs(v) < 1000 ? 6 : 3).replace(/0+$/, '').replace(/\.$/, '')) : String(v ?? ''));
  return [cols.join(','), ...rows.map(r => cols.map(c => esc(r[c])).join(','))].join('\n') + '\n';
}

export function runScenario(raw, { phases = {}, scale = 1, set = {}, sensors = true, onFrame = null } = {}) {
  const scn = applyOverrides(raw, { phases, scale, set });
  const R = resolveScenario(scn);
  const sps = R.steps_per_second, fps = R.capture_fps, per = sps / fps;
  const N = Math.floor(R.duration_s * fps + 1e-9);
  // the browser's start(): crowd keys and seed go through crowd.set, one step applies them, then a fresh crowd with that seed
  const site = scenarioSite(R);
  const crowd = new Crowd({ seed: 7, site });
  const init = { ...(R.initial || {}), seed: R.seed ?? R.initial?.seed ?? 7 }, cr = {};
  for (const [k, v] of Object.entries(init)) if (CROWD_KEYS.includes(k) || k === 'seed') cr[k] = Number(v);
  crowd.set(cr); crowd.step(); crowd.reset(crowd.seed, { ...crowd.params });
  const cfg = sensorConfig(R.sensors, R.seed, site);
  const truthEvery = fps / cfg.truth_hz;
  if (!Number.isInteger(truthEvery) || truthEvery < 1) throw new Error(`capture_fps (${fps}) must be a multiple of sensors.truth_hz (${cfg.truth_hz})`);
  const S = sensors ? new Sensors(crowd, cfg, sps) : null;
  const ev = R.timeline; let ei = 0;
  for (let k = 0; k < N; k++) {
    const tk = k / fps;
    while (ei < ev.length && ev[ei].t <= tk + 1e-9) applyEvent(crowd, ev[ei++]);
    if (k > 0) for (let s = 0; s < per; s++) { crowd.step(); if (S) S.afterStep(); }
    if (S && k % truthEvery === 0) S.truth(tk);
    if (onFrame) onFrame(k, tk, crowd);
  }
  if (S) S.detach();
  return { scn, R, cfg, crowd, S, frames: N };
}

function main() {
  const a = parseArgs(process.argv.slice(2));
  const raw = JSON.parse(readFileSync(a.scenario, 'utf8'));
  let check = null, mism = 0, checked = 0, firstBad = null;
  if (a.checkTruth) {
    const lines = readFileSync(a.checkTruth, 'utf8').trim().split(/\r?\n/), hdr = lines[0].split(',');
    const ix = (n) => hdr.indexOf(n);
    check = lines.slice(1).map(l => { const v = l.split(','); return { frame: +v[ix('frame')], front: +v[ix('front_count')], back: +v[ix('back_count')], bar1: +v[ix('bar1_count')], bar2: +v[ix('bar2_count')], total: +v[ix('total_on_site')] }; });
  }
  const t0 = performance.now();
  const res = runScenario(raw, { phases: a.phases, scale: a.scale, set: a.set, sensors: !a.noSensors, onFrame: check ? (k, tk, crowd) => {
    const row = check[k]; if (!row) return;
    const c = crowd.countsInPolygons(); checked++;
    const ok = c[1] === row.front && c[2] === row.back && c[3] === row.bar1 && c[4] === row.bar2 && crowd.active === row.total;
    if (!ok) { mism++; if (!firstBad) firstBad = { frame: k, headless: { front: c[1], back: c[2], bar1: c[3], bar2: c[4], total: crowd.active }, capture: row }; }
  } : null });
  const wall = (performance.now() - t0) / 1000;
  const { R, S, crowd, cfg } = res;
  const summary = {
    scenario_file: resolve(a.scenario), site: crowd.siteName, overrides: { phases: a.phases, scale: a.scale, set: a.set }, duration_s: R.duration_s,
    phases: R.phases.map(p => ({ name: p.name, start_s: p.start_s, end_s: p.end_s })), frames: res.frames, wall_s: +wall.toFixed(2),
    crowd_hash_end: crowd.hash(), node: process.version,
  };
  if (S) Object.assign(summary, { payments: S.payments.length, fixes: S.fixes.length, served: S.servedCum, revenue: S.revenueCum,
    phones_reporting_end: S.truthRows.at(-1)?.phones_reporting, truth_rows: S.truthRows.length });
  if (check) Object.assign(summary, { check_truth: { file: resolve(a.checkTruth), frames_checked: checked, frames_different: mism, first_difference: firstBad } });
  if (a.out) {
    mkdirSync(a.out, { recursive: true });
    const w = (n, s) => writeFileSync(resolve(a.out, n), s);
    w('scenario.json', JSON.stringify(res.scn, null, 1));
    w('scenario_resolved.json', JSON.stringify({ ...R, sensors: cfg }, null, 1));
    if (S) {
      const tcols = Object.keys(S.truthRows[0] || { t: 0 });
      w('truth_zones.csv', csv(S.truthRows, tcols));
      w('payments.csv', csv(S.payments, ['t', 'payment_id', 'wristband_id', 'terminal_id', 'bar', 'amount', 'currency']));
      w('gps.csv', csv(S.fixes, ['t', 'device_id', 'lat', 'lon', 'accuracy_m']));
      w('gps_truth.csv', csv(S.fixTruth, ['t', 'device_id', 'uid', 'x_m', 'y_m', 'zone', 'fix_x_m', 'fix_y_m']));
      w('zones_m.json', JSON.stringify(S.zonesJson(), null, 1));
    }
    w('run.json', JSON.stringify(summary, null, 1));
  }
  if (!a.quiet) console.log(JSON.stringify(summary, null, 1));
  if (check && mism) process.exitCode = 3;
}

if (import.meta.url === `file:///${process.argv[1].replace(/\\/g, '/')}` || process.argv[1].endsWith('headless.mjs')) main();
