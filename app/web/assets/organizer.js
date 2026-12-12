import { $, $$, esc, fmt, pct, mmss, chip, patch, connect, api } from '/assets/common.js';

const NS = 'http://www.w3.org/2000/svg';
// heat ramp: palm green (calm) -> hot pink -> orange -> sun yellow (packed); the last value is the fill opacity
const STOPS = [[0, [31, 224, 138, 0.42]], [0.3, [31, 224, 138, 0.5]], [0.5, [255, 46, 147, 0.62]], [0.72, [255, 90, 46, 0.78]], [0.9, [255, 150, 40, 0.86]], [1, [255, 233, 74, 0.92]]];
const REASON = { filled: 'Filled', expired: 'Time ran out', source_cleared: 'Crowd cleared', dest_filling: 'Destination filling up', budget: 'Budget reached', rejected: 'Rejected' };
const FILM = { drop_your_clip: 'Clip quest', film_the_festival: 'Clip quest', dispersal_angle: 'Clip quest', first_set_crew: 'Clip quest' };

let snap = null, built = false, prevTier = {}, raisedUntil = {}, ends = {}, prevCounters = {}, pending = new Set();
let prevActive = new Set(), camMode = null, movers = [], routes = {}, geo = {};

const zoneColor = (f) => {
  f = Math.max(0, Math.min(1, f));
  for (let i = 1; i < STOPS.length; i++) {
    if (f <= STOPS[i][0]) {
      const [a, ca] = STOPS[i - 1], [b, cb] = STOPS[i], k = (f - a) / (b - a);
      const v = ca.map((c, j) => c + (cb[j] - c) * k);
      return `rgba(${v.slice(0, 3).map(Math.round).join(',')},${v[3].toFixed(2)})`;
    }
  }
  return 'rgba(255,233,74,0.92)';
};
const shortName = (n) => String(n || '').split('\u00b7').pop().trim();
const centroid = (pts) => [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length];
const el = (tag, attrs = {}, parent) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); parent && parent.appendChild(e); return e; };

// ---------- map ----------
// Everything is laid out in the map's own coordinates. `f` is how many map units one screen pixel is,
// so label sizes stay the same on screen on the 1000x600 default map and the 1020x585 Beach, Please! map.
let mapU = 1, mapW = 0, mapH = 0, zoneLay = {};
const clean = (t) => String(t || '').replace(/Â/g, '').trim();   // the Beach, Please! backdrop names carry a stray character
const rectOf = (pts) => { const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };
const hit = (a, b, m = 0) => a[0] < b[2] + m && b[0] < a[2] + m && a[1] < b[3] + m && b[1] < a[3] + m;
const REM = () => parseFloat(getComputedStyle(document.documentElement).fontSize) || 12;

function measure(svg, txt, px, cls) {
  const t = el('text', { class: 'ztext ' + cls, x: 0, y: 0 }, svg);
  t.style.fontSize = px + 'px'; t.textContent = txt;
  let w = 0;
  try { w = t.getComputedTextLength(); } catch (e) { /* not rendered */ }
  t.remove();
  return w || txt.length * px * 0.58;
}

function buildMap(zones, info) {
  const svg = $('#map');
  svg.innerHTML = '';
  geo = {}; zoneLay = {};
  const bd = (info && Array.isArray(info.backdrop)) ? info.backdrop : [];
  const outline = bd.find((b) => b.kind === 'outline');
  let pts = zones.flatMap((z) => z.shape);
  if (outline) pts = pts.concat(outline.poly); else bd.forEach((b) => { pts = pts.concat(b.poly); });
  const [bx0, by0, bx1, by1] = rectOf(pts), pad = Math.max(48, (bx1 - bx0) * 0.05);
  const vb = [bx0 - pad, by0 - pad, bx1 - bx0 + 2 * pad, by1 - by0 + 2 * pad];
  svg.setAttribute('viewBox', vb.map((v) => v.toFixed(1)).join(' '));
  const pw = svg.clientWidth || 700, ph = svg.clientHeight || 600;
  mapW = pw; mapH = ph;
  const f = 1 / Math.min(pw / vb[2], ph / vb[3]), R = REM() * f;   // R = one rem in map units
  mapU = f;
  svg.style.setProperty('--u', f.toFixed(3));
  const VB = [vb[0], vb[1], vb[0] + vb[2], vb[1] + vb[3]];

  const gb = el('g', { class: 'backdrop' }, svg);
  const gr = info && info.ground;   // flat ground plan of the real site under everything (Beach, Please!)
  if (gr && gr.src) {
    const im = el('image', { class: 'bd-ground', x: gr.x, y: gr.y, width: gr.width, height: gr.height, preserveAspectRatio: 'none' }, gb);
    im.setAttribute('href', gr.src);
    svg.classList.add('has-ground');
  } else svg.classList.remove('has-ground');
  const gz = el('g', {}, svg);
  el('g', { id: 'routes' }, svg);
  const gl = el('g', { class: 'zlabels' }, svg);
  el('g', { id: 'walkers' }, svg);

  // backdrop shapes under the zones: outline, then buildings, then stages
  const order = { outline: 0, path: 1, building: 2, bar: 2, stage: 3 };
  [...bd].sort((a, b) => (order[a.kind] ?? 2) - (order[b.kind] ?? 2)).forEach((b) => {
    el('polygon', { class: 'bd bd-' + (order[b.kind] === undefined ? 'building' : b.kind), points: b.poly.map((p) => p.join(',')).join(' ') }, gb);
  });

  // zone shapes
  const L = zones.map((z) => ({ z, box: rectOf(z.shape) }));
  for (const { z } of L) {
    const pts2 = z.shape.map((p) => p.join(',')).join(' ');
    const [cx, cy] = centroid(z.shape);
    geo[z.id] = [cx, cy];
    const g = el('g', { 'data-z': z.id }, gz);
    el('polygon', { class: 'zone', points: pts2 }, g);
    el('polygon', { class: 'zhalo', points: pts2 }, g);
    el('title', {}, g);
  }

  // label layout: inside when it fits, else outside (above, below, right, left; then further away with a leader)
  const RL = R * Math.max(1, Math.min(1.6, pw / 700));   // labels grow with the map on a big screen
  const fsName = 0.72 * RL, fsPct = 1.2 * RL, fsCnt = 0.65 * RL, fsTag = 0.6 * RL, gap = 0.8 * RL, pd = 0.7 * RL;
  const placed = [], zboxes = L.map((l) => l.box);
  const inside = [], outside = [];
  for (const l of L) {
    const [x0, y0, x1, y1] = l.box, bw = x1 - x0, bh = y1 - y0, name = l.z.name;
    let done = false;
    for (const k of [1, 0.82]) {
      const nw = Math.max(measure(svg, name, fsName * k, 'zname'), measure(svg, '10,000', fsPct, 'zpct'));
      const h2 = fsName * k * 1.2 + fsPct * 1.1;
      if (bw >= nw + 2 * pd && bh >= h2 + 2 * pd) {
        const wide = bw >= measure(svg, '10,000 people', fsCnt, 'zcnt') + 2 * pd && bh >= h2 + (fsCnt + fsTag) * 1.25 + 2 * pd;
        l.lay = { mode: 'in', k, wide }; done = true; break;
      }
    }
    (done ? inside : outside).push(l);
  }
  for (const l of inside) {
    const [x0, y0, x1, y1] = l.box, cx = geo[l.z.id][0], cy = geo[l.z.id][1];
    const lines = l.lay.wide ? [['zname', fsName * l.lay.k], ['zpct', fsPct], ['zcnt', fsCnt], ['ztag', fsTag]] : [['zname', fsName * l.lay.k], ['zpct', fsPct]];
    const tot = lines.reduce((a, [, fs]) => a + fs * 1.18, 0);
    let y = cy - tot / 2;
    l.lay.lines = lines.map(([cls, fs]) => { const base = y + fs * 0.9; y += fs * 1.18; return { cls, fs, x: cx, y: base }; });
    placed.push([cx - (x1 - x0) / 2, cy - tot / 2, cx + (x1 - x0) / 2, cy + tot / 2]);
  }
  outside.sort((a, b) => a.box[1] - b.box[1] || a.box[0] - b.box[0]);
  for (const l of outside) {
    const [x0, y0, x1, y1] = l.box, cx = geo[l.z.id][0], cy = geo[l.z.id][1];
    const fn = 0.72 * RL, fp = 1.0 * RL;
    const nw = measure(svg, l.z.name, fn, 'zname out'), pw2 = measure(svg, '10,000', fp, 'zpct out');
    const w = Math.max(nw, pw2), h = fn * 1.25 + fp * 1.25, gp = 0.4 * R, w1 = nw + gp + pw2, h1 = fp * 1.3;
    const cands = [];
    for (const d of [gap, 2.6 * R, 4.2 * R]) {
      cands.push({ r: [cx - w / 2, y0 - d - h, cx + w / 2, y0 - d], a: 'middle', d }, { r: [cx - w / 2, y1 + d, cx + w / 2, y1 + d + h], a: 'middle', d },
        { r: [x1 + d, cy - h / 2, x1 + d + w, cy + h / 2], a: 'start', d }, { r: [x0 - d - w, cy - h / 2, x0 - d, cy + h / 2], a: 'end', d },
        { r: [cx - w1 / 2, y0 - d - h1, cx + w1 / 2, y0 - d], a: 'row', d }, { r: [cx - w1 / 2, y1 + d, cx + w1 / 2, y1 + d + h1], a: 'row', d });
    }
    const spill = (r) => Math.max(0, VB[0] - r[0]) + Math.max(0, r[2] - VB[2]) + Math.max(0, VB[1] - r[1]) + Math.max(0, r[3] - VB[3]);
    const ok = (c) => spill(c.r) === 0 && !zboxes.some((b) => hit(c.r, b, 1)) && !placed.some((b) => hit(c.r, b, 0.9 * R));
    const c = cands.find(ok) || cands.slice().sort((p1, p2) => spill(p1.r) - spill(p2.r))[0];
    placed.push(c.r);
    if (c.a === 'row') {
      const by = c.r[1] + fp * 0.95, mx0 = (c.r[0] + c.r[2]) / 2;
      l.lay = { mode: 'out', d: c.d, lines: [{ cls: 'zname out', fs: fn, x: c.r[0] + nw, y: by, a: 'end' }, { cls: 'zpct out', fs: fp, x: c.r[0] + nw + gp, y: by, a: 'start' }] };
    } else {
      const ax = c.a === 'middle' ? (c.r[0] + c.r[2]) / 2 : c.a === 'start' ? c.r[0] : c.r[2];
      l.lay = { mode: 'out', a: c.a, d: c.d, lines: [{ cls: 'zname out', fs: fn, x: ax, y: c.r[1] + fn * 0.95 }, { cls: 'zpct out', fs: fp, x: ax, y: c.r[1] + fn * 1.25 + fp * 0.95 }] };
    }
    if (c.d > gap + 0.01) {   // thin leader from the label to the nearest point of the zone box
      const mx = (c.r[0] + c.r[2]) / 2, my = (c.r[1] + c.r[3]) / 2;
      l.lay.lead = [Math.max(c.r[0], Math.min(c.r[2], cx)), Math.max(c.r[1], Math.min(c.r[3], cy)), Math.max(x0, Math.min(x1, mx)), Math.max(y0, Math.min(y1, my))];
    }
  }
  for (const l of L) {
    const g = el('g', { 'data-l': l.z.id, class: 'zl ' + l.lay.mode, tabindex: 0, role: 'button', 'aria-label': `${l.z.name}. Choose an action for this area` }, gl);
    if (l.lay.lead) { const [a, b, c2, d2] = l.lay.lead; el('line', { class: 'zlead', x1: a, y1: b, x2: c2, y2: d2 }, g); }
    // the label sits on a card, like the 3D map's: sized from the widest wording each line can have
    let cb = [1e9, 1e9, -1e9, -1e9];
    for (const t of l.lay.lines) {
      const base = t.cls.split(' ')[0], sample = base === 'zname' ? l.z.name : base === 'zpct' ? '100%' : base === 'zcnt' ? '10,000 people' : 'Crowded';
      const w = measure(svg, sample, t.fs, t.cls), an = t.a || l.lay.a || 'middle';
      const x0 = an === 'middle' ? t.x - w / 2 : an === 'start' ? t.x : t.x - w;
      cb = [Math.min(cb[0], x0), Math.min(cb[1], t.y - t.fs * 0.95), Math.max(cb[2], x0 + w), Math.max(cb[3], t.y + t.fs * 0.3)];
    }
    const cp = 0.5 * R;
    el('rect', { class: 'zcard', x: (cb[0] - cp).toFixed(1), y: (cb[1] - cp * 0.8).toFixed(1), width: (cb[2] - cb[0] + 2 * cp).toFixed(1), height: (cb[3] - cb[1] + 1.6 * cp).toFixed(1), rx: (0.7 * R).toFixed(1) }, g);
    for (const t of l.lay.lines) {
      const e = el('text', { class: 'ztext ' + t.cls, x: t.x.toFixed(1), y: t.y.toFixed(1) }, g);
      e.style.fontSize = t.fs.toFixed(1) + 'px';
      const an = t.a || l.lay.a;
      if (an) e.setAttribute('text-anchor', an);
      if (t.cls.startsWith('zname')) e.textContent = l.z.name;
    }
    zoneLay[l.z.id] = l.lay;
  }

  // muted names for the big stage / landmark shapes of the backdrop, only where they do not touch a zone or a zone label
  const fb = 0.78 * R, bl = [];
  for (const b of bd) {
    const nm = clean(b.name);
    if (!nm || b.kind === 'outline' || b.kind === 'path' || /wing/i.test(nm)) continue;
    if (b.kind !== 'stage' && b.kind !== 'building') continue;
    const r = rectOf(b.poly), w = measure(svg, nm, fb, 'bdname');
    if (r[2] - r[0] < w + 2 * pd || r[3] - r[1] < fb * 2) continue;
    const cx = (r[0] + r[2]) / 2, hh = r[3] - r[1];
    let spot = null;
    for (const k of [0.5, 0.78, 0.22, 0.9]) {   // middle first, then lower and upper parts, so a zone label on the shape does not hide its name
      const cy = r[1] + hh * k, lr = [cx - w / 2, cy - fb, cx + w / 2, cy + fb * 0.4];
      if (lr[1] < r[1] || lr[3] > r[3]) continue;
      if (zboxes.some((zb) => hit(lr, zb, 2)) || placed.some((pb) => hit(lr, pb, 2)) || bl.some((o) => hit(lr, o, 2))) continue;
      spot = { cy, lr }; break;
    }
    if (!spot) continue;
    bl.push(spot.lr);
    const cy = spot.cy;
    const e = el('text', { class: 'bdname', x: cx.toFixed(1), y: cy.toFixed(1) }, gb);
    e.style.fontSize = fb.toFixed(1) + 'px'; e.textContent = nm;
  }
}
function paintMap(zones) {
  let cam = false, sim = false;
  for (const z of zones) {
    const g = $(`[data-z="${z.id}"]`), l = $(`[data-l="${z.id}"]`);
    if (!g || !l) continue;
    const poly = g.querySelector('.zone'), lay = zoneLay[z.id] || {};
    poly.style.fill = z.crowded ? zoneColor(0.96) : zoneColor(Math.min(z.fill, 0.8));   // yellow exactly when the zone's own crowded line is crossed (the main stage has its own)
    poly.classList.toggle('crowded', !!z.crowded);
    g.querySelector('.zhalo').classList.toggle('on', !!z.crowded);
    const set = (sel, v) => { const e = l.querySelector(sel); if (e) e.textContent = v; };
    set('.zpct', pct(z.fill));   // the percentage is the big number; the count is the small line under it (where the zone is big enough)
    l.classList.toggle('hot', !!z.crowded);
    set('.zcnt', `${fmt(z.occupancy)} people`);
    const state = z.crowded ? 'Crowded' : z.idle ? 'Idle' : '';
    set('.ztag', state);
    l.setAttribute('aria-label', `${z.name}, ${pct(z.fill)} full, ${fmt(z.occupancy)} people. Choose an action for this area`);
    const isCam = z.source === 'camera';
    cam = cam || isCam; sim = sim || !isCam;
    const t = g.querySelector('title');
    if (t) t.textContent = `${z.name}: ${fmt(z.occupancy)} people, of ${fmt(z.capacity)} at most`
      + (state ? `. ${state}` : '') + (z.per_m2 != null ? `. ${Number(z.per_m2).toFixed(2)} people per m²` : '')
      + (z.gps_estimate != null ? `. App GPS about ${fmt(z.gps_estimate)}` : '') + `. ${isCam ? 'Counted by the camera' : 'Simulated number'}`;
  }
  patch($('#lg-src'), (cam ? `${chip('cam')} camera count ` : '') + (sim ? `${chip('sim')} simulated numbers` : ''));
}
const curve = (a, b) => {
  const [x0, y0] = geo[a], [x2, y2] = geo[b];
  const dx = x2 - x0, dy = y2 - y0, len = Math.hypot(dx, dy) || 1;
  const cx = (x0 + x2) / 2 - (dy / len) * len * 0.14, cy = (y0 + y2) / 2 + (dx / len) * len * 0.14;
  return { x0, y0, cx, cy, x2, y2 };
};
const at = (c, s) => [(1 - s) ** 2 * c.x0 + 2 * (1 - s) * s * c.cx + s * s * c.x2, (1 - s) ** 2 * c.y0 + 2 * (1 - s) * s * c.cy + s * s * c.y2];
function paintRoutes(quests) {
  const g = $('#routes');
  const want = [...quests.active.map((q) => [q, 'route']), ...quests.drafts.map((q) => [q, 'route draft'])]
    .filter(([q]) => q.source.id !== q.dest.id && geo[q.source.id] && geo[q.dest.id]);
  const key = want.map(([q, c]) => q.id + c + q.dest.id).join('|');   // the model can move a draft to another place
  if (g.__k === key) return;
  g.__k = key; g.innerHTML = ''; routes = {};
  for (const [q, cls] of want) {
    const c = curve(q.source.id, q.dest.id);
    routes[q.id] = c;
    el('path', { class: cls, d: `M${c.x0},${c.y0} Q${c.cx},${c.cy} ${c.x2},${c.y2}` }, g);
  }
}
// walkers: server sends progress once a second, we extrapolate between snapshots
function setMovers(list, quests, speed) {
  const rate = {};
  for (const q of [...quests.active, ...quests.closed]) rate[q.id] = speed / (Math.max(0.5, q.walk_min) * 60);
  const now = performance.now();
  const sorted = [...list].sort((a, b) => a.quest_id.localeCompare(b.quest_id) || b.progress - a.progress);
  const g = $('#walkers');
  while (g.children.length < sorted.length) el('circle', { class: 'walker', r: (3.4 * mapU).toFixed(1), cx: -20, cy: -20 }, g);
  while (g.children.length > sorted.length) g.lastChild.remove();
  movers = sorted.map((m, i) => {
    const prev = movers[i];
    return { ...m, t0: now, r: rate[m.quest_id] || 0.01, node: g.children[i], x: prev ? prev.x : null, y: prev ? prev.y : null, route: null };
  });
}
function frame() {
  if (hm) return;   // the 3D map draws its own walkers
  const now = performance.now();
  for (const m of movers) {
    const c = routes[m.quest_id] || (geo[m.from] && geo[m.to] ? curve(m.from, m.to) : null);
    if (!c) continue;
    const s = Math.min(1, m.progress + ((now - m.t0) / 1000) * m.r);
    const [tx, ty] = at(c, s);
    m.x = m.x == null ? tx : m.x + (tx - m.x) * 0.25;
    m.y = m.y == null ? ty : m.y + (ty - m.y) * 0.25;
    m.node.setAttribute('cx', m.x.toFixed(1)); m.node.setAttribute('cy', m.y.toFixed(1));
  }
  requestAnimationFrame(frame);
}

// ---------- top bar ----------
const SIMTAG = '<span class="simtag" title="Simulated number, not measured">simulated</span>';
const TOP3 = ['moved', 'rev', 'live'];
function counters(s) {
  const st = s.stats, src = st.source || { name: '', fill_now: 0, fill_without_quests: null };
  const items = [
    ['moved', 'People moved', `${fmt(st.people_moved.value)}`, null, st.people_moved.value],
    ['rev', 'Extra revenue', `+${fmt(st.extra_revenue.value)}<small>lei</small>`, 'sim', st.extra_revenue.value],
    ['live', 'Quests live', `${fmt(s.quests.active.length)}`, null, s.quests.active.length],
    ['fill', `${String(src.name).split('·').pop().trim()} fill: without quests, with quests`, `${src.fill_without_quests == null ? '--' : pct(src.fill_without_quests)}<span class="arrow">&rarr;</span>${pct(src.fill_now)}`, 'sim', src.fill_now],
    ['cost', 'Reward cost', `${fmt(st.reward_cost.value)}<small>lei</small>`, 'sim', st.reward_cost.value],
    ['fees', 'Sponsor fees', `${fmt(st.sponsor_fees.value)}<small>lei</small>`, 'sim', st.sponsor_fees.value],
    ['clips', 'Clips collected', `${fmt(st.clips_received.value)}`, st.clips_received.simulated ? 'sim' : null, st.clips_received.value],
  ];
  const box = $('#counters'), more = $('#counters-more');
  if (!box.children.length) {
    const tile = (i) => `<div class="ctr" id="c-${i[0]}"></div>`;
    box.innerHTML = items.filter((i) => TOP3.includes(i[0])).map(tile).join('');
    more.innerHTML = items.filter((i) => !TOP3.includes(i[0])).map(tile).join('');
  }
  for (const [id, label, val, kind, raw] of items) {
    const e = $('#c-' + id);
    const note = id === 'clips' && st.clips_social ? `<div class="ctr-note">${fmt(st.clips_social.value)} selected for social</div>` : '';
    patch(e, `<div class="lbl"><span class="t" title="${esc(label)}">${esc(label)}</span>${kind ? (id === 'moved' || id === 'rev' ? SIMTAG : chip(kind)) : ''}</div><div class="val num">${val}</div>${note}`);
    prevCounters[id] = raw;
  }
}
function topbar(s) {
  $('#clock').textContent = s.clock;
  $('#festival').textContent = s.festival;
  $('#speed').textContent = `Night clock ${s.speed}x`;
  $('#modeflag').hidden = s.mode !== 'fake';
  const ap = s.autopilot;
  $('#ap-switch').setAttribute('aria-checked', ap.on);
  $('#ap-state').textContent = ap.on ? 'on' : 'off';
  patch($('#ap-sub'), ap.on ? 'Approves within budget' : 'You approve each quest');
  patch($('#budget'), `Autopilot budget left ${fmt(ap.budget_left)} lei ${chip('sim')}`);
}

// ---------- camera, taps ----------
const dash = '<span class="na">&ndash;</span>';
const cnt = (v) => (v == null ? dash : fmt(v));
function camera(s) {
  const c = s.camera || { available: false, areas: [] }, fd = s.feed, on = !!(fd && fd.available), mode = c.available ? 'live' : 'none';
  if (mode !== camMode) {
    camMode = mode;
    $('#camview').innerHTML = mode === 'live'
      ? '<img src="/camera.mjpg" alt="Live camera with the counting marks">'
      : `<div class="none"><b>No camera feed</b><span>${esc(c.reason || 'The camera is not running.')}</span>${on ? '' : '<span>Zone counts on the map are simulated.</span>'}</div>`;
    if (mode === 'live') $('#camview img').onerror = () => { camMode = null; };
  }
  $('#cam-cap').textContent = on ? 'Camera · simulated festival' : 'Camera';
  const live = (on ? fd.live : c.available);
  $('#cam-chip').innerHTML = live ? `live${c.fps ? ' \u00b7 ' + (Math.round(c.fps * 10) / 10) + ' frames/s' : ''}` : on ? chip('sim') : '';
  let html;
  if (on) {
    const rows = (fd.areas || []).map((a) => `<tr class="${a.crowded ? 'hot' : ''}"><td class="nm">${esc(a.name)}</td><td class="num">${cnt(a.camera)}</td><td class="num">${cnt(a.beacon)}</td><td class="num">${a.per_m2 == null ? dash : Number(a.per_m2).toFixed(2)}</td></tr>`).join('');
    html = rows ? `<table class="tbl feedt"><thead><tr><th>Area</th><th>Camera</th><th>Beacons</th><th>per m&sup2;</th></tr></thead><tbody>${rows}</tbody></table>` : '';
  } else {
    const rows = (c.available ? c.areas || [] : []).map((a) => `<tr><td class="nm">${esc(a.name)}</td><td class="num">${cnt(a.count)}</td></tr>`).join('');
    html = rows ? `<table class="tbl"><thead><tr><th>Area</th><th>People, camera estimate</th></tr></thead><tbody>${rows}</tbody></table>` : '';
  }
  patch($('#areas'), html || '<div class="empty">No camera counts right now.</div>');
  // bars: from the feed when there is one, else today's wristband-tap list
  $('#bars-block').hidden = !on;
  $('#taps-block').hidden = on;
  if (on) patch($('#bars'), (fd.bars || []).map((b) => `<li class="${b.idle ? 'isidle' : ''}"><span class="bn">${esc(b.name)}</span><span class="bv num">${b.taps_per_min == null ? dash : Number(b.taps_per_min).toFixed(1)}</span>${b.idle ? '<span class="idle">idle</span>' : ''}</li>`).join('') || '<li class="empty">No bars reported.</li>');
  // the simulation is not connected: say so calmly, hide the empty camera and tables
  const off = on && !fd.live;
  $('#feed-off').hidden = !off;
  $('#sees-body').hidden = off;
}
function gps(s) {
  const g = s.gps || { available: false }, panel = $('#gps-panel');
  panel.hidden = !g.available;
  if (!g.available) return;
  const clk = (t) => `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
  $('#gps-run').innerHTML = `<span title="${esc(g.note || '')}">run ${clk(g.t_run)} of ${clk(g.duration_s)}, ${g.active_phones} phones active, people x${g.people_scale}</span>`;
  patch($('#gps-areas'), g.areas.map((a) => `<li title="Simulated: ${a.phones} phones in ${esc(a.sim_zone)}, scaled to people by site total, then x${g.people_scale} for the festival map"><span>${esc(a.name)}<br><small style="color:var(--dim)">${a.phones} phones</small></span><span class="n">&asymp; ${fmt(a.people)}<small>people ${chip('sim')}</small></span></li>`).join(''));
}
function spark(h) {
  if (!h.length) return '';
  const max = Math.max(1, ...h) * 1.15;
  const pts = h.map((v, i) => `${(i / Math.max(1, h.length - 1) * 100).toFixed(1)},${(30 - (v / max) * 28).toFixed(1)}`).join(' ');
  return `<svg viewBox="0 0 100 30" preserveAspectRatio="none"><polyline points="${pts}"/></svg>`;
}
function taps(s) {
  patch($('#tapfeed'), s.taps.map((t) => `<li class="${t.idle ? 'isidle' : ''}"><div class="nm">${esc(t.name)}${t.idle ? '<span class="idle">Idle</span>' : ''}<span class="rt"><b>${t.rate.toFixed(1)}</b> ${t.source === 'replay' ? 'payments/min' : 'taps/min'}${t.source === 'replay' ? '<span class="src" title="Wristband payments from a simulated replay (crowd-simulator run), not live data"> · sim replay</span>' : ''}</span></div>${spark(t.history)}</li>`).join(''));
}

// ---------- quests ----------
const ladder = (q, draft) => `<ul class="ladder">${q.tiers.map((t, i) => {
  const cls = i === q.tier_index ? 'cur' : i < q.tier_index ? 'past' : '';
  const tag = i === q.tier_index ? (draft ? 'Starts with' : 'Now') : i < q.tier_index ? 'Before' : 'If too few accept';
  return `<li class="${cls}"><small>${tag}</small>${esc(t.label)}</li>`;
}).join('')}</ul>`;
const route = (q) => q.source.id === q.dest.id
  ? `<div class="croute"><b>${esc(q.dest.name)}</b><span class="walk">stay and film</span></div>`
  : `<div class="croute"><b>${esc(q.source.name)}</b><span class="to">&rarr;</span><b>${esc(q.dest.name)}</b><span class="walk">${q.walk_min} min walk</span></div>`;
const draftTag = (q) => (q.drafted_by === 'social' ? '<span class="tag social">Social team</span>'
  : `<span class="tag ${q.drafted_by === 'llm' ? 'llm' : ''}">${q.drafted_by === 'llm' ? (q.kind === 'go' ? 'AI pick' : 'AI draft') : 'Template'}</span>`);
const kindLabel = (q) => (q.kind === 'film' ? 'Clip quest \u00b7 proof is a video' : 'Go quest \u00b7 proof is a wristband tap');

let crowdedQueue = false;
function draftCard(q) {
  const busy = pending.has(q.id);
  const small = crowdedQueue;   // several drafts waiting: show the short form so the live quests stay in view
  const reward = q.tiers[q.tier_index].label;
  return `<div class="ctop"><span>${kindLabel(q)}</span>${draftTag(q)}</div>
  <div class="ctitle">${esc(q.title)}</div>${small ? '' : `<div class="cbody">${esc(q.body)}</div>`}${q.reason ? `<div class="why"><b>Why:</b> ${esc(q.reason)}</div>` : ''}${route(q)}
  <div class="cmeta"><span>Reward<b>${esc(reward)}</b>${q.tiers.length > 1 && !small ? '<span class="sub">rises if too few accept</span>' : ''}</span><span>Slots<b>${fmt(q.slots)}</b></span><span>Funded by<b>${esc(q.sponsor || q.funded_by)}</b></span></div>
  <div class="actions"><button class="btn primary" data-act="approve" data-id="${q.id}" ${busy ? 'disabled' : ''}>${busy ? 'Approving...' : 'Approve'}</button>
  <button class="btn ghost" data-act="edit" data-id="${q.id}" ${busy ? 'disabled' : ''}>Edit</button>
  <button class="btn ghost" data-act="reject" data-id="${q.id}" ${busy ? 'disabled' : ''}>Reject</button></div>`;
}

// ---------- inline editor ----------
// The editor lives in its own element (.cedit) that patch() never touches, and while it is open the
// card's read-only view (.cview) is frozen too, so a 1 s snapshot cannot move focus, caret or the card.
const editing = new Map();   // quest id -> { busy }
const EDIT_ERR = {
  bad_edit: 'Those values are not valid.', budget: 'Not enough budget left for that reward or number of spots.',
  not_draft: 'This quest was already handled.', not_a_draft: 'This quest was already handled.',
  dest_filling: 'The destination is filling up, so this quest was dropped.', no_capacity: 'There is no room at the destination.',
  source_cleared: 'The crowd has cleared, so this quest was dropped.', unknown_quest: 'This quest no longer exists.',
};
const editorHtml = (q) => `<div class="edtitle">Edit before approving</div>
  <label class="fld"><span>Title</span><input type="text" class="f-title" maxlength="40" value="${esc(q.title)}" autocomplete="off"></label>
  <label class="fld"><span>Message</span><textarea class="f-body" rows="4" maxlength="140">${esc(q.body)}</textarea></label>
  <div class="frow">
    <label class="fld"><span>Spots</span><input type="number" class="f-slots" min="1" max="${q.slots}" step="1" value="${q.slots}"></label>
    <label class="fld"><span>Starting reward</span><select class="f-tier">${q.tiers.map((t, i) => `<option value="${i}" ${i === q.tier_index ? 'selected' : ''}>${esc(t.label)}</option>`).join('')}</select></label>
  </div>
  <div class="cerr" role="alert" hidden></div>
  <div class="actions two"><button class="btn primary" data-act="save" data-id="${q.id}">Approve with changes</button>
  <button class="btn ghost" data-act="cancel" data-id="${q.id}">Cancel</button></div>`;
function openEditor(id) {
  const q = snap && snap.quests.drafts.find((x) => x.id === id);
  const card = $(`#l-d .card[data-id="${id}"]`);
  if (!q || !card || editing.has(id)) return;
  // remember what the editor opened with: only fields the organizer changes are sent, so wording the
  // language model delivers while the editor is open is not overwritten by the older text in these boxes
  editing.set(id, { busy: false, was: { title: q.title, body: q.body, slots: q.slots, tier_index: q.tier_index } });
  const ed = card.querySelector('.cedit');
  ed.innerHTML = editorHtml(q);
  ed.hidden = false;
  card.classList.add('editing');
  ed.querySelector('.f-title').focus();
}
function closeEditor(id) {
  editing.delete(id);
  const card = $(`#l-d .card[data-id="${id}"]`);
  if (!card) return;
  const ed = card.querySelector('.cedit');
  ed.hidden = true; ed.innerHTML = '';
  card.classList.remove('editing');
  const q = snap && snap.quests.drafts.find((x) => x.id === id);
  if (q) patch(card.querySelector('.cview'), draftCard(q));
}
async function saveEditor(id) {
  const card = $(`#l-d .card[data-id="${id}"]`), st = editing.get(id);
  if (!card || !st || st.busy) return;
  const ed = card.querySelector('.cedit'), err = ed.querySelector('.cerr');
  const slots = parseInt(ed.querySelector('.f-slots').value, 10);
  if (!Number.isInteger(slots) || slots < 1) { err.textContent = 'Spots must be a whole number, 1 or more.'; err.hidden = false; return; }
  const now = { title: ed.querySelector('.f-title').value, body: ed.querySelector('.f-body').value, slots, tier_index: parseInt(ed.querySelector('.f-tier').value, 10) };
  const body = {};
  for (const k of Object.keys(now)) if (now[k] !== st.was[k]) body[k] = now[k];
  st.busy = true;
  const btns = $$('button', ed);
  btns.forEach((b) => { b.disabled = true; });
  err.hidden = true;
  const r = await api(`/api/quests/${id}/approve`, 'POST', body);
  st.busy = false;
  if (r.ok) { closeEditor(id); return; }
  if (!editing.has(id)) return;   // the draft vanished meanwhile
  btns.forEach((b) => { b.disabled = false; });
  const why = r.data && (r.data.reason || r.data.detail);
  err.textContent = EDIT_ERR[why] || why || 'Could not approve with those changes.';
  err.hidden = false;
}
function activeCard(q) {
  const r = raisedUntil[q.id] > Date.now();
  const a = Math.min(100, (q.accepted / Math.max(1, q.slots)) * 100), c = Math.min(100, (q.completed / Math.max(1, q.slots)) * 100);
  const sim = q.simulated ? SIMTAG : '';
  return `<div class="ctop"><span>${kindLabel(q)}</span>${draftTag(q)}</div>
  <div class="ctitle">${esc(q.title)}</div>${route(q)}
  ${r ? `<div class="raisedbar">Reward raised: ${esc(q.tiers[q.tier_index].label)}</div>` : ''}
  <div class="prog" role="img" aria-label="${fmt(q.accepted)} of ${fmt(q.slots)} accepted, ${fmt(q.completed)} arrived"><i style="width:${a}%"></i><b style="width:${c}%"></b></div>
  <div class="pnums"><span><span class="big">${fmt(q.accepted)}</span> of ${fmt(q.slots)} accepted &middot; <span class="big">${fmt(q.completed)}</span> arrived${sim}</span><span class="timeleft" data-cd="${q.id}">${mmss(q.seconds_left ?? 0)}</span></div>
  <div class="cmeta"><span>Reward<b>${esc(q.tiers[q.tier_index].label)}</b></span><span>Funded by<b>${esc(q.sponsor || q.funded_by)}</b></span></div>`;
}
function closedCard(q) {
  return `<div class="ctitle">${esc(q.title)}</div>
  <div class="res num">${fmt(q.completed)}<small>arrived${q.simulated ? ' ' + SIMTAG : ''}</small></div>
  <div class="why">${esc(q.source.name)} to ${esc(q.dest.name)}. ${esc(REASON[q.closed_reason] || q.closed_reason || 'Closed')}</div>`;
}
function reconcile(list, quests, render, cls) {
  const have = new Map([...list.children].map((c) => [c.dataset.id, c]));
  quests.forEach((q, i) => {
    let n = have.get(q.id);
    if (!n) {
      n = document.createElement('div'); n.className = 'card ' + cls; n.dataset.id = q.id;
      if (cls === 'draft') n.innerHTML = '<div class="cview"></div><div class="cedit" hidden></div>';
    }
    have.delete(q.id);
    if (!(cls === 'draft' && editing.has(q.id))) patch(cls === 'draft' ? n.firstChild : n, render(q));
    if (list.children[i] !== n) list.insertBefore(n, list.children[i] || null);
  });
  for (const [id, n] of have) { n.remove(); editing.delete(id); }
}
function queue(s) {
  const root = $('#queue');
  if (!root.children.length) root.innerHTML = '<div class="qsec" id="s-d">Waiting for your approval</div><div id="l-d" class="list"></div><div class="qsec" id="s-a">Live</div><div id="l-a" class="list"></div>';
  for (const id of ['l-d', 'l-a']) Object.assign($('#' + id).style, { display: 'flex', flexDirection: 'column', gap: '0.7rem' });
  const Q = s.quests;
  for (const q of Q.active) {
    if (prevTier[q.id] !== undefined && q.tier_index > prevTier[q.id]) raisedUntil[q.id] = Date.now() + 9000;
    prevTier[q.id] = q.tier_index;
    ends[q.id] = performance.now() + (q.seconds_left ?? 0) * 1000;
  }
  prevActive = new Set(Q.active.map((q) => q.id));
  for (const q of Q.drafts) pending.has(q.id) && false;
  crowdedQueue = Q.drafts.length > 1;
  reconcile($('#l-d'), Q.drafts, draftCard, 'draft');
  reconcile($('#l-a'), Q.active, activeCard, 'active');
  reconcile($('#l-c'), Q.closed, closedCard, 'closed');
  for (const n of $$('#l-a .card')) {
    const q = Q.active.find((x) => x.id === n.dataset.id);
    const now = prevTier['_seen_' + q.id];
    if (q && raisedUntil[q.id] > Date.now() && now !== raisedUntil[q.id]) {
      prevTier['_seen_' + q.id] = raisedUntil[q.id];
      n.classList.remove('raised'); void n.offsetWidth; n.classList.add('raised');
    }
  }
  if (flashId) {
    const n = $(`#l-d .card[data-id="${flashId}"]`);
    if (n) { flashId = null; n.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); n.classList.toggle('flash', false); void n.offsetWidth; n.classList.add('flash'); }
    else if (Date.now() > flashUntil) flashId = null;
  }
  if (liveId) {
    const n = $(`#l-a .card[data-id="${liveId}"]`);
    if (n) { liveId = null; n.scrollIntoView({ block: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); }
    else if (Date.now() > liveUntil) liveId = null;
  }
  $('#s-d').hidden = !Q.drafts.length;
  $('#s-a').hidden = !Q.active.length; $('#closed-sec').hidden = !Q.closed.length;
  let empty = $('#q-empty');
  if (!Q.drafts.length && !Q.active.length) {
    if (!empty) { empty = document.createElement('div'); empty.id = 'q-empty'; empty.className = 'empty-q'; root.prepend(empty); }
    const crowded = s.zones.filter((z) => z.crowded);
    empty.textContent = crowded.length ? 'Drafting a quest for ' + crowded[0].name + '...' : `Watching ${s.zones.length} zones. A quest is drafted when a zone gets crowded and a quiet place is nearby.`;
  } else if (empty) empty.remove();
  $('#qcount').textContent = `${Q.drafts.length} to approve, ${Q.active.length} live`;
}

// ---------- trend, timetable ----------
function trend(s) {
  const src = s.stats.source, hist = (s.history && s.history[src.zone_id]) || [];
  const N = 180;
  $('#trend-title').textContent = `${src.name}: how full, last 3 minutes`;
  $('#trend-chip').innerHTML = chip(src.simulated ? 'sim' : 'cam');
  const svg = $('#trend'), w = svg.clientWidth || 600, h = svg.clientHeight || 150;
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  const L = 34, R = 8, T = 8, B = 6, lo = 0.3, hi = 1.0;
  const y = (f) => T + (1 - (Math.max(lo, Math.min(hi, f)) - lo) / (hi - lo)) * (h - T - B);
  const x = (i) => L + ((i + (N - hist.length)) / (N - 1)) * (w - L - R);
  let out = '';
  for (const [v, c, lab] of [[0.85, '#ffe94a', '85%'], [0.75, '#e8b7d6', '75%']]) out += `<line x1="${L}" x2="${w - R}" y1="${y(v)}" y2="${y(v)}" stroke="${c}" stroke-dasharray="4 4" stroke-width="1"/><text x="${L - 4}" y="${y(v) + 4}" text-anchor="end">${lab}</text>`;
  for (const q of s.quests.active) {
    if (q.source.id !== src.zone_id || q.approved_ago_s == null) continue;
    const i = hist.length - 1 - q.approved_ago_s;
    if (i >= 0) out += `<line x1="${x(i)}" x2="${x(i)}" y1="${T}" y2="${h - B}" stroke="#1fe08a" stroke-width="1.5"/><text x="${x(i) + (x(i) > w - 90 ? -4 : 4)}" y="${h - B - 6}" text-anchor="${x(i) > w - 90 ? 'end' : 'start'}" style="fill:#1fe08a">Approved</text>`;
  }
  if (hist.length > 1) {
    const pts = hist.map((f, i) => `${x(i).toFixed(1)},${y(f).toFixed(1)}`).join(' ');
    const last = hist[hist.length - 1];
    out += `<polygon points="${x(0)},${h - B} ${pts} ${x(hist.length - 1)},${h - B}" fill="${last >= 0.85 ? '#ffe94a40' : '#1fe08a30'}"/><polyline points="${pts}" fill="none" stroke="${last >= 0.85 ? '#ffe94a' : '#1fe08a'}" stroke-width="2.5" stroke-linejoin="round"/>`;
    out += `<text x="${w - R - 4}" y="${Math.max(T + 14, y(last) - 8)}" text-anchor="end" style="fill:#fff;font-size:15px;font-weight:700">${pct(last)}</text>`;
  }
  svg.innerHTML = out;
}
function timetable(s) {
  patch($('#timetable'), s.timetable.map((t) => `<li class="${t.state}"><span class="a">${esc(t.artist)}${t.state === 'live' ? '<span class="livetag">Live</span>' : ''}</span><span class="tm num">${t.start}-${t.end}</span><span class="z">${esc(t.zone_name)}</span></li>`).join(''));
}

// ---------- 3D heat map (Beach, Please! site only; the flat SVG map stays everywhere else and whenever WebGL is missing) ----------
let hm = null;
async function start3d(s) {
  const m = s.map;
  if (!(m && m.ground && m.ground.src && Array.isArray(m.backdrop) && m.backdrop.length)) return;
  try {
    const host = $('#hm');
    host.hidden = false;
    const h = await (await import('/assets/heatmap3d.js')).createHeatmap(host, m, s.zones, { onPick: (id, opener) => (id ? selectZone(id, opener) : closePop()), pads: () => ({ top: $('#status').offsetHeight, bottom: $('.mapfoot').offsetHeight }) });
    h.onLost = () => { h.dispose(); hm = null; off3d(); };
    hm = h;
    $('.mapbox').classList.add('is3d');
    h.update(snap);
    if (sel) h.setSelected(sel.id);
  } catch (e) {
    console.info('3D map not available, using the flat map:', e && e.message);
    $('#hm').hidden = true; hm = null;
  }
}
function off3d() {
  $('#hm').hidden = true; $('.mapbox').classList.remove('is3d');
  if (snap) { buildMap(snap.zones, snap.map); paintMap(snap.zones); paintRoutes(snap.quests); setMovers(snap.movers, snap.quests, snap.speed); }
  requestAnimationFrame(frame);
}

// ---------- status headline over the map ----------
let statusH = 0;
function status(s) {
  const zs = s.zones, hot = zs.filter((z) => z.crowded).sort((a, b) => b.fill - a.fill), z = hot[0] || zs.slice().sort((a, b) => b.fill - a.fill)[0];
  if (!z) return;
  $('#status').classList.toggle('calm', !hot.length);
  patch($('#status-head'), hot.length ? `${esc(shortName(z.name))} is ${z.fill >= 0.8 ? 'packed' : 'crowded'}` : 'No area is crowded');
  const fd = s.feed || {}, age = fd.available && fd.age_s != null ? ` ${Math.round(fd.age_s)} s ago` : '';
  const src = z.source === 'camera' ? `read by the camera${age}` : fd.live && z.beacon_estimate != null ? `counted from beacons${age}` : 'simulated number';
  patch($('#status-sub'), `<b>${pct(z.fill)}</b> full${hot.length ? '' : ' in ' + esc(shortName(z.name))} &middot; ${fmt(z.occupancy)} people &middot; ${src}`);
  const live = !!(fd.live || (s.camera && s.camera.available));
  $('#mapchip').classList.toggle('live', live);
  $('#mapchip-t').textContent = hm ? (live ? 'Live crowd heat map' : 'Crowd heat map · simulated') : (live ? 'Live crowd map' : 'Crowd map · simulated numbers');
  const h = $('#status').offsetHeight;
  document.documentElement.style.setProperty('--stH', h + 'px'); document.documentElement.style.setProperty('--ftH', $('.mapfoot').offsetHeight + 'px');
  if (hm && statusH && Math.abs(h - statusH) > 6) hm.refit();   // the headline wrapped to another line: leave room for it
  statusH = h;
}

// ---------- click an area, ask for a quest ----------
const pop = $('#zpop');
let sel = null, popBusy = false, popRaf = 0, flashId = null, flashUntil = 0, liveId = null, liveUntil = 0;
const suggestOf = (z) => (z.suggest === 'disperse' || z.suggest === 'attract' ? z.suggest : (z.crowded || z.fill >= 0.4 ? 'disperse' : 'attract'));
const MODES = { disperse: { go: 'Disperse this crowd', alt: 'Bring a crowd here instead' }, attract: { go: 'Bring a crowd here', alt: 'Disperse this crowd instead' } };
const otherMode = (m) => (m === 'disperse' ? 'attract' : 'disperse');
const X_ICON = '<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg>';

function anchorOf(id) {
  if (hm) return hm.labelEl(id);
  return document.querySelector(`#map [data-l="${id}"]`);
}
function placePop() {
  if (!sel || pop.hidden) return;
  const a = anchorOf(sel.id), box = $('#mapbox').getBoundingClientRect();
  if (!a) return;
  const r = a.getBoundingClientRect(), pw = pop.offsetWidth, ph = pop.offsetHeight, foot = $('.mapfoot').offsetHeight, top0 = $('#status').offsetHeight * 0.6;
  let x = r.left + r.width / 2 - box.left - pw / 2, y = r.bottom - box.top + 10;
  if (y + ph > box.height - foot - 6) y = r.top - box.top - ph - 10;   // no room below: open above the label
  x = Math.max(8, Math.min(box.width - pw - 8, x)); y = Math.max(top0, Math.min(box.height - ph - foot, y));
  const t = `${Math.round(x)}px,${Math.round(y)}px`;
  if (pop.__t !== t) { pop.__t = t; pop.style.transform = `translate(${t})`; }
}
function popLoop() { placePop(); popRaf = sel ? requestAnimationFrame(popLoop) : 0; }
function setSelected(id) {
  if (hm) hm.setSelected(id);
  for (const n of $$('#map .zone.sel, #map .zl.sel')) n.classList.toggle('sel', false);
  if (id) { const g = document.querySelector(`#map [data-z="${id}"] .zone`), l = document.querySelector(`#map [data-l="${id}"]`); g && g.classList.add('sel'); l && l.classList.add('sel'); }
}
function popMsg(text) { const m = pop.querySelector('.zp-msg'); m.textContent = text || ''; m.hidden = !text; }
function popButtons() {
  const z = snap && snap.zones.find((x) => x.id === sel.id);
  if (!z) return;
  const mode = suggestOf(z), go = pop.querySelector('.zp-go'), alt = pop.querySelector('.zp-alt');
  go.className = 'zp-go ' + mode; go.dataset.mode = mode; go.textContent = popBusy ? 'Asking for a quest…' : MODES[mode].go;
  alt.dataset.mode = otherMode(mode); alt.textContent = MODES[mode].alt;
  go.disabled = alt.disabled = popBusy;
  pop.className = 'zpop ' + (mode === 'disperse' ? 'yellow' : 'green');
}
function popUpdate(s) {
  if (!sel || pop.hidden) return;
  const z = s.zones.find((x) => x.id === sel.id);
  if (!z) return closePop();
  pop.querySelector('.zp-name').textContent = clean(z.name);
  pop.querySelector('.zp-num').innerHTML = `<b>${pct(z.fill)}</b> full &middot; ${fmt(z.occupancy)} people`;
  popButtons();
  placePop();
}
function selectZone(id, opener) {
  if (!snap || !snap.zones.some((z) => z.id === id)) return;
  if (sel && sel.id === id && !pop.hidden) { pop.querySelector('.zp-go').focus(); return; }
  sel = { id, opener }; popBusy = false;
  pop.innerHTML = `<button class="zp-x" type="button" aria-label="Close">${X_ICON}</button><div class="zp-name"></div><div class="zp-num"></div><button class="zp-go" type="button"></button><button class="zp-alt" type="button"></button><div class="zp-msg" role="status" hidden></div>`;
  pop.hidden = false;
  setSelected(id); popUpdate(snap);
  pop.querySelector('.zp-go').focus({ preventScroll: true });
  if (!popRaf) popRaf = requestAnimationFrame(popLoop);
}
function closePop(restoreFocus) {
  if (!sel) return;
  const op = sel.opener;
  sel = null; popBusy = false; pop.hidden = true; pop.__t = null; setSelected(null);
  if (restoreFocus && op && op.isConnected) op.focus({ preventScroll: true });
}
async function askQuest(mode) {
  if (!sel || popBusy) return;
  const id = sel.id;
  popBusy = true; popMsg(''); popButtons();
  let msg = '', done = false;
  try {
    const r = await api(`/api/zones/${encodeURIComponent(id)}/quest`, 'POST', { mode });
    const d = r.data || {};
    if (d.ok === true) { done = true; flashId = d.quest_id || null; flashUntil = Date.now() + 8000; }
    else if (typeof d.reason === 'string' && d.reason && r.status !== 404) msg = d.reason;
    else msg = 'Could not ask for a quest. Try again.';
  } catch (e) { msg = 'Could not ask for a quest. Try again.'; }
  finally { popBusy = false; }
  if (!sel || sel.id !== id) { if (done && snap) queue(snap); return; }
  if (done) { closePop(); if (snap) queue(snap); return; }
  popButtons(); popMsg(msg);
}
pop.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.classList.contains('zp-x')) closePop(true);
  else if (b.classList.contains('zp-go') || b.classList.contains('zp-alt')) askQuest(b.dataset.mode);
});
// the flat SVG map: areas are clickable shapes and focusable labels
$('#map').addEventListener('click', (e) => {
  const t = e.target.closest('[data-z],[data-l]');
  if (t) selectZone(t.dataset.z || t.dataset.l, document.querySelector(`#map [data-l="${t.dataset.z || t.dataset.l}"]`));
  else closePop();
});
$('#map').addEventListener('keydown', (e) => {
  const t = e.target.closest && e.target.closest('[data-l]');
  if (t && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); selectZone(t.dataset.l, t); }
});
document.addEventListener('pointerdown', (e) => {
  if (!sel || pop.contains(e.target) || e.target.closest('#map [data-z], #map [data-l], .hm-l, .hm-canvas')) return;
  closePop();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && sel) { e.preventDefault(); closePop(true); }
});

// ---------- wiring ----------
function render(s) {
  if (s.type !== 'snapshot') return;
  snap = s;
  if (!built) { buildMap(s.zones, s.map); built = true; requestAnimationFrame(frame); $('#qr').src = '/qr.png'; start3d(s); }
  topbar(s); counters(s); camera(s); gps(s); taps(s);
  paintMap(s.zones); status(s);
  if (hm) hm.update(s); else { paintRoutes(s.quests); setMovers(s.movers, s.quests, s.speed); }
  queue(s); trend(s); timetable(s); popUpdate(s);
  patch($('#demo-links'), '<a href="/artist" target="_blank" rel="noopener">Artist morning pack</a><a href="/soundcheck" target="_blank" rel="noopener">Sound check</a>' + (s.sponsors || []).map((x) => `<a href="/sponsor/${encodeURIComponent(x.id)}" target="_blank" rel="noopener">${esc(x.name)} receipt</a>`).join(''));
  const idleZone = s.roles && s.zones.find((z) => z.id === s.roles.idle_bar);
  const idleBtn = document.querySelector('button[data-sc="bar_nord_idle"]');
  if (idleZone && idleBtn && s.roles.idle_bar !== 'bar_nord') idleBtn.textContent = `${idleZone.name} goes idle`;
  $('#joined').textContent = s.fans_joined ? `${s.fans_joined} phone${s.fans_joined === 1 ? '' : 's'} joined` : 'Scan with your phone';
}

$('#queue').addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-act]');
  if (!b) return;
  const id = b.dataset.id;
  if (b.dataset.act === 'edit') return openEditor(id);
  if (b.dataset.act === 'cancel') return closeEditor(id);
  if (b.dataset.act === 'save') return saveEditor(id);
  pending.add(id);
  const r = await api(`/api/quests/${id}/${b.dataset.act}`);
  pending.delete(id);
  if (r.ok && b.dataset.act === 'approve') { liveId = id; liveUntil = Date.now() + 8000; if (snap) queue(snap); }   // with drafts waiting, the live card sits below them: bring it into view
  if (!r.ok) alert((r.data && (r.data.detail || r.data.reason)) || 'Could not do that');
});

// "More" drawer: one quiet control, remembers open/closed for this tab
const drawer = $('#drawer'), moreBtn = $('#more-btn');
function setMore(open) {
  drawer.hidden = !open;
  moreBtn.setAttribute('aria-expanded', String(open));
  $('#centre').classList.toggle('more-open', open);
  try { sessionStorage.setItem('org.more', open ? '1' : '0'); } catch (e) { /* private mode */ }
  if (open && snap) trend(snap);   // the chart measures itself, so redraw once it is visible
}
moreBtn.addEventListener('click', () => setMore(drawer.hidden));
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !drawer.hidden && !e.defaultPrevented) { const inside = drawer.contains(document.activeElement); setMore(false); if (inside) moreBtn.focus(); }
});
try { if (sessionStorage.getItem('org.more') === '1') setMore(true); } catch (e) { /* ignore */ }

$('#sim-start').addEventListener('click', () => {
  const w = window.open('/sim/?site=beachplease&feed=1', 'festival', 'width=1280,height=760');
  $('#sim-blocked').hidden = !!w;
});
// labels depend on the map's size on screen: lay them out again when it changes a lot
let rz = 0;
new ResizeObserver(() => {
  clearTimeout(rz);
  rz = setTimeout(() => {
    const w = $('#map').clientWidth;
    const h2 = $('#map').clientHeight;
    if (!snap || !built || !w || (Math.abs(w - mapW) / (mapW || 1) < 0.06 && Math.abs(h2 - mapH) / (mapH || 1) < 0.06)) return;
    buildMap(snap.zones, snap.map); paintMap(snap.zones); paintRoutes(snap.quests); setMovers(snap.movers, snap.quests, snap.speed);
  }, 150);
}).observe($('#map'));
// label cards are sized from the text, so lay them out again once the display font has loaded
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { if (snap && built && !hm) { buildMap(snap.zones, snap.map); paintMap(snap.zones); paintRoutes(snap.quests); setMovers(snap.movers, snap.quests, snap.speed); } });
$('#ap-switch').addEventListener('click', () => api('/api/autopilot', 'POST', { on: !(snap && snap.autopilot.on) }));
$('#demo').addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-sc]');
  if (!b) return;
  if (b.dataset.sc === 'reset') { prevTier = {}; raisedUntil = {}; }
  await api('/api/scenario/' + b.dataset.sc);
});
setInterval(() => {
  const now = performance.now();
  for (const n of $$('[data-cd]')) n.textContent = mmss(((ends[n.dataset.cd] || now) - now) / 1000);
  if (snap) for (const q of snap.quests.active) if (raisedUntil[q.id] && raisedUntil[q.id] < Date.now() + 300 && raisedUntil[q.id] > Date.now() - 600) queue(snap);
}, 250);
connect('/ws/organizer', render, (st) => { $('#offline').hidden = st === 'open'; });
