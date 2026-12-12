// Right-hand control panel (plain HTML). Every control goes through sim.set().
import { BP } from './site_bp_data.js';
export const SCHEMA = [
  { group: 'Crowd', items: [
    { k: 'front', label: 'Front pen', min: 0, max: 900, step: 1 },
    { k: 'back', label: 'Back area', min: 0, max: 900, step: 1 },
    { k: 'total', label: 'Total on site', min: 0, max: 4000, step: 10 },
    { k: 'barFill', label: 'Bar queue (each)', min: 0, max: 60, step: 1 },
    { k: 'clump', label: 'Clumpiness', min: 0, max: 1, step: 0.01 },
    { k: 'energy', label: 'Energy (arms up)', min: 0, max: 1, step: 0.01 },
    { k: 'rush', label: 'Rush (walk speed x)', min: 1, max: 2.5, step: 0.05 },
    { k: 'share', label: 'Share to move', min: 0.05, max: 1, step: 0.05 },
    { type: 'buttons', items: [{ label: 'Surge to the front', act: 'surge' }, { label: 'Disperse to the bar', act: 'disperse' }, { label: 'Quest: free drink at bar 1', act: 'quest' }] },
    { k: 'speed', label: 'Simulation speed', min: 0, max: 4, step: 0.1 },
    { k: 'paused', label: 'Pause', type: 'check' },
    { k: 'seed', label: 'Seed', type: 'number' },
  ] },
  { group: 'Placement', items: [
    { k: 'camPreset', label: 'Camera preset', type: 'select', options: ['mast', 'low', 'drone', 'custom'] },
    { k: 'camMode', label: 'View', type: 'select', options: ['fixed', 'free'] },
    { k: 'camH', label: 'Height (m)', min: 5, max: 40, step: 0.5 },
    { k: 'camDist', label: 'Distance (m)', min: 15, max: 90, step: 1 },
    { k: 'camPitch', label: 'Pitch down (deg)', min: 0, max: 85, step: 0.5 },
    { k: 'lens', label: 'Lens (mm)', min: 14, max: 85, step: 1 },
    { k: 'penW', label: 'Pen width (m)', min: 8, max: 30, step: 0.5 },
    { k: 'penD', label: 'Pen depth (m)', min: 6, max: 13, step: 0.5 },
    { type: 'note', text: 'Mast = 22 m, 35 deg down, 24 mm. Free view: drag to orbit, right-drag to pan, wheel to zoom.' },
  ] },
  { group: 'Weather and light', items: [
    { k: 'weather', label: 'Preset', type: 'select', options: ['clear', 'overcast', 'haze', 'fog', 'rain', 'dusk', 'night', 'custom'] },
    { k: 'sunEl', label: 'Sun elevation', min: -25, max: 70, step: 0.5 },
    { k: 'sunAz', label: 'Sun direction', min: 0, max: 360, step: 1 },
    { k: 'cloud', label: 'Cloud', min: 0, max: 1, step: 0.01 },
    { k: 'haze', label: 'Haze', min: 0, max: 1, step: 0.01 },
    { k: 'fog', label: 'Fog density', min: 0, max: 0.04, step: 0.0005 },
    { k: 'rain', label: 'Rain', min: 0, max: 1, step: 0.01 },
    { k: 'wind', label: 'Wind (bunting)', min: 0, max: 1, step: 0.01 },
    { k: 'stageLights', label: 'Stage lights', min: 0, max: 1, step: 0.01 },
  ] },
  { group: 'Camera effects', items: [
    { k: 'exposure', label: 'Exposure (stops)', min: -3, max: 3, step: 0.05 },
    { k: 'grain', label: 'Grain', min: 0, max: 1, step: 0.01 },
    { k: 'soft', label: 'Softness', min: 0, max: 1, step: 0.01 },
    { k: 'vignette', label: 'Vignette', min: 0, max: 1, step: 0.01 },
    { k: 'bloom', label: 'Bloom', min: 0, max: 1, step: 0.01 },
    { k: 'ao', label: 'Ambient occlusion', min: 0, max: 1.5, step: 0.05 },
    { k: 'quality', label: 'Quality', type: 'select', options: ['full', 'fast'] },
  ] },
  { group: 'Scenario', items: [{ type: 'buttons', items: [{ label: 'Copy scenario', act: 'copy' }, { label: 'Save frame (jpg)', act: 'save' }] }] },
];

// per-site copy of the schema: slider ranges, extra presets and the site selector
export function schemaFor(site) {
  const out = SCHEMA.map(g => ({ ...g, items: g.items.map(it => ({ ...it })) }));
  const find = (k) => { for (const g of out) for (const it of g.items) if (it.k === k) return it; };
  const place = out.find(g => g.group === 'Placement').items;
  place.unshift({ k: 'site', label: 'Site', type: 'select', options: ['default', 'beachplease'] });
  place.splice(place.findIndex(it => it.k === 'penD') + 1, 0, { type: 'note', text: 'Labels (Beach, Please! only) name the stages, zones and bars.' });
  if (site === 'beachplease') {
    const L = BP.sim.limits, pen = BP.sim.pen;
    Object.assign(find('front'), { max: L.front }); Object.assign(find('back'), { max: L.back }); Object.assign(find('total'), { max: L.total });
    Object.assign(find('camPreset'), { options: ['mast', 'low', 'drone', 'site', 'plan', 'aerial', 'custom'] });
    Object.assign(find('camH'), { min: 2, max: 700, step: 1 }); Object.assign(find('camDist'), { min: -700, max: 700, step: 1 });
    Object.assign(find('penW'), { min: pen.min_w, max: pen.max_w }); Object.assign(find('penD'), { min: pen.min_d, max: pen.max_d });
    place.splice(place.findIndex(it => it.k === 'camDist') + 1, 0, { k: 'camX', label: 'Sideways x (m)', min: -500, max: 300, step: 1 }, { k: 'camYaw', label: 'Yaw (deg)', min: -180, max: 360, step: 1 });
    place.splice(place.findIndex(it => it.k === 'penD') + 2, 0, { k: 'labels', label: 'Labels', type: 'check' });
    const note = place.find(it => it.type === 'note' && it.text.startsWith('Mast')); if (note) note.text = 'Presets: mast 40 m / 22 deg, site = from the north, aerial = from the south-west, plan = straight down (map up = -y). Free view: drag to orbit, right-drag to pan, wheel to zoom.';
  }
  return out;
}

export class Panel {
  constructor(root, sim, site = 'default') {
    this.sim = sim; this.els = {}; this.site = site;
    for (const g of schemaFor(site)) {
      const h = document.createElement('h2'); h.textContent = g.group; root.appendChild(h);
      for (const it of g.items) root.appendChild(this.make(it));
    }
  }
  make(it) {
    if (it.type === 'buttons') {
      const d = document.createElement('div'); d.className = 'btns';
      for (const b of it.items) { const e = document.createElement('button'); e.textContent = b.label; e.onclick = () => this.sim.action(b.act); d.appendChild(e); }
      return d;
    }
    if (it.type === 'note') { const d = document.createElement('div'); d.style.cssText = 'color:#7d8793;margin:4px 0'; d.textContent = it.text; return d; }
    const row = document.createElement('div'); row.className = 'row';
    const lab = document.createElement('label'); lab.textContent = it.label; row.appendChild(lab);
    const k = it.k;
    if (it.type === 'select') {
      const s = document.createElement('select'); for (const o of it.options) { const e = document.createElement('option'); e.value = o; e.textContent = o; s.appendChild(e); }
      s.onchange = k === 'site' ? () => { const u = new URLSearchParams(location.search); u.set('site', s.value); location.search = u.toString(); } : () => this.sim.set({ [k]: s.value }); row.appendChild(s); this.els[k] = { el: s, it };
    } else if (it.type === 'check') {
      const c = document.createElement('input'); c.type = 'checkbox'; c.onchange = () => this.sim.set({ [k]: c.checked }); row.appendChild(c); this.els[k] = { el: c, it };
    } else if (it.type === 'number') {
      const n = document.createElement('input'); n.type = 'number'; n.onchange = () => this.sim.set({ [k]: Number(n.value) }); row.appendChild(n); this.els[k] = { el: n, it };
    } else {
      const r = document.createElement('input'); r.type = 'range'; r.min = it.min; r.max = it.max; r.step = it.step;
      const o = document.createElement('output');
      r.oninput = () => { this.sim.set({ [k]: Number(r.value) }); o.textContent = this.fmt(it, Number(r.value)); };
      row.appendChild(r); row.appendChild(o); this.els[k] = { el: r, out: o, it };
    }
    return row;
  }
  fmt(it, v) { const d = it.step < 0.01 ? 4 : it.step < 1 ? 2 : 0; return Number(v).toFixed(d); }
  refresh(state) {
    for (const k in this.els) {
      const { el, out, it } = this.els[k]; const v = state[k]; if (v === undefined || document.activeElement === el) continue;
      if (el.type === 'checkbox') el.checked = !!v; else if (el.tagName === 'SELECT') el.value = String(v); else el.value = v;
      if (out) out.textContent = this.fmt(it, v);
    }
  }
}
