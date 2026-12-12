// Scenario resolution, shared by the browser capture (capture.js) and the headless runner (tools/headless.mjs). No three.js.
//
// A scenario is { seed, capture_fps, steps_per_second, initial:{...sim.set keys}, timeline:[...], duration_s? , phases?, sensors?, site? }.
// site names the ground: "default" (the small test ground) or "beachplease" (the real festival ground); see site.js. Overridable with --set site=beachplease.
// Durations are configurable two ways:
//   phases: [{name, duration_s}, ...]   the run lasts the sum; phases are named so a benchmark can score per phase
//   duration_s                           used when there are no phases (old format: one phase called "all")
// Timeline events give their time either absolutely ({t: 12}) or relative to a phase ({phase: "hold", at_s: 30} or
// {phase: "hold", at: 0.5} as a share of that phase), so changing a phase's length moves its events with it.
// Overrides (headless CLI): phase lengths {hold: 300}, a factor for all phases (scale: 2), and dotted keys
// ("sensors.gps.app_share": 0.1, "initial.barFill2": 0).

import { SITE_NAMES } from './site.js';

// keys of sim.set() that go to the crowd model (main.js routes the rest to weather, camera and rendering)
export const CROWD_KEYS = ['front', 'back', 'total', 'barFill', 'clump', 'energy', 'penW', 'penD', 'transferTime', 'rush',
  'barFill1', 'barFill2', 'serviceMin', 'serviceMax', 'legacyRules'];

// the site a scenario runs on (validated)
export function scenarioSite(scn) {
  const n = scn.site ?? 'default';
  if (!SITE_NAMES.includes(n)) throw new Error(`unknown site "${n}"; sites are ${SITE_NAMES.join(', ')}`);
  return n;
}

export function deepCopy(o) { return JSON.parse(JSON.stringify(o)); }

export function setDotted(obj, key, value) {
  const parts = key.split('.');
  let o = obj;
  for (let i = 0; i < parts.length - 1; i++) {
    if (o[parts[i]] === undefined || typeof o[parts[i]] !== 'object') o[parts[i]] = {};
    o = o[parts[i]];
  }
  o[parts[parts.length - 1]] = value;
}

// returns a new scenario with overrides applied (phase lengths, scale, dotted keys); the input is not changed
export function applyOverrides(scn, { phases = {}, scale = 1, set = {} } = {}) {
  const s = deepCopy(scn);
  if (s.phases) {
    for (const p of s.phases) {
      if (phases[p.name] !== undefined) p.duration_s = Number(phases[p.name]);
      p.duration_s = Number(p.duration_s) * scale;
    }
    const unknown = Object.keys(phases).filter(n => !s.phases.some(p => p.name === n));
    if (unknown.length) throw new Error(`unknown phase(s): ${unknown.join(', ')}; phases are ${s.phases.map(p => p.name).join(', ')}`);
  } else {
    if (Object.keys(phases).length) throw new Error('this scenario has no phases; use duration_s or add phases');
    s.duration_s = Number(s.duration_s) * scale;
    if (scale !== 1) for (const e of s.timeline || []) if (e.t !== undefined) e.t *= scale;
  }
  for (const [k, v] of Object.entries(set)) setDotted(s, k, v);
  return s;
}

// -> { ...scn, duration_s, phases:[{name, start_s, end_s}], timeline:[{t, ...}] sorted by t }
export function resolveScenario(scn) {
  const s = deepCopy(scn);
  let phases;
  if (Array.isArray(s.phases) && s.phases.length) {
    let t = 0;
    phases = s.phases.map(p => {
      const d = Number(p.duration_s);
      if (!(d >= 0) || !p.name) throw new Error(`phase needs a name and duration_s >= 0: ${JSON.stringify(p)}`);
      const out = { ...p, name: String(p.name), duration_s: d, start_s: t, end_s: t + d }; t += d; return out;
    });
    const names = phases.map(p => p.name);
    if (new Set(names).size !== names.length) throw new Error(`phase names must be unique: ${names.join(', ')}`);
    s.duration_s = t;
  } else {
    if (!(Number(s.duration_s) > 0)) throw new Error('scenario needs duration_s or phases');
    s.duration_s = Number(s.duration_s);
    phases = [{ name: 'all', duration_s: s.duration_s, start_s: 0, end_s: s.duration_s }];
  }
  const byName = Object.fromEntries(phases.map(p => [p.name, p]));
  const tl = (s.timeline || []).map((e, i) => {
    const out = { ...e };
    if (e.phase !== undefined) {
      const p = byName[e.phase];
      if (!p) throw new Error(`timeline event ${i} names unknown phase "${e.phase}"`);
      const off = e.at_s !== undefined ? Number(e.at_s) : e.at !== undefined ? Number(e.at) * p.duration_s : 0;
      out.t = p.start_s + off;
    } else if (e.t === undefined) throw new Error(`timeline event ${i} needs t or phase`);
    out.t = Number(out.t);
    return out;
  });
  tl.sort((a, b) => a.t - b.t);     // stable: events with the same t keep their file order
  s.phases = phases;
  s.timeline = tl;
  s.capture_fps = s.capture_fps || 10;
  s.steps_per_second = s.steps_per_second || 30;
  if (s.steps_per_second % s.capture_fps) throw new Error('steps_per_second must be a multiple of capture_fps');
  return s;
}

// apply one timeline event to a Crowd (same mapping as capture.js)
export function applyEvent(crowd, e) {
  if (e.action === 'surge') crowd.surge(e.share ?? 0.5);
  else if (e.action === 'disperse') crowd.disperse(e.share ?? 0.5);
  else if (e.action === 'quest') crowd.quest(e);   // {action:'quest', from, to, offered, appeal, decide_s, noShow, slots, name}
  else if (e.set) crowd.set(e.set);
}
