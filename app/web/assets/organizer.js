import { $, $$, esc, fmt, pct, mmss, chip, patch, connect, api } from '/assets/common.js';

const NS = 'http://www.w3.org/2000/svg';
const STOPS = [[0, [28, 63, 88]], [0.55, [38, 112, 138]], [0.7, [176, 128, 30]], [0.84, [214, 96, 40]], [0.9, [236, 66, 58]], [1, [255, 59, 59]]];
const REASON = { filled: 'Filled', expired: 'Time ran out', source_cleared: 'Crowd cleared', dest_filling: 'Destination filling up', budget: 'Budget reached', rejected: 'Rejected' };
const FILM = { drop_your_clip: 'Clip quest', film_the_festival: 'Clip quest', dispersal_angle: 'Clip quest', first_set_crew: 'Clip quest' };

let snap = null, built = false, prevTier = {}, raisedUntil = {}, ends = {}, prevCounters = {}, pending = new Set();
let prevActive = new Set(), camMode = null, movers = [], routes = {}, geo = {};

const zoneColor = (f) => {
  f = Math.max(0, Math.min(1, f));
  for (let i = 1; i < STOPS.length; i++) {
    if (f <= STOPS[i][0]) {
      const [a, ca] = STOPS[i - 1], [b, cb] = STOPS[i], k = (f - a) / (b - a);
      return `rgb(${ca.map((c, j) => Math.round(c + (cb[j] - c) * k)).join(',')})`;
    }
  }
  return 'rgb(255,59,59)';
};
const centroid = (pts) => [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length];
const el = (tag, attrs = {}, parent) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); parent && parent.appendChild(e); return e; };

// ---------- map ----------
function buildMap(zones) {
  const svg = $('#map');
  svg.innerHTML = '';
  const gz = el('g', {}, svg);
  el('g', { id: 'routes' }, svg);
  const gl = el('g', {}, svg);
  el('g', { id: 'walkers' }, svg);
  for (const z of zones) {
    const pts = z.shape.map((p) => p.join(',')).join(' ');
    const [cx, cy] = centroid(z.shape);
    geo[z.id] = [cx, cy];
    const g = el('g', { 'data-z': z.id }, gz);
    el('polygon', { class: 'zone', points: pts }, g);
    el('polygon', { class: 'zhalo', points: pts }, g);
    const xs = z.shape.map((p) => p[0]), ys = z.shape.map((p) => p[1]);
    const l = el('g', { 'data-l': z.id }, gl);
    const t = (cls, y) => { const e = el('text', { class: 'ztext ' + cls, x: cx, y }, l); return e; };
    t('zname', cy - 16).textContent = z.name;
    t('zpct', cy + 18); t('zcnt', cy + 38); t('ztag', cy + 57);
    const c = el('g', { class: 'zchip', 'data-chip': z.id, transform: `translate(${Math.min(...xs) + 6},${Math.min(...ys) + 6})` }, l);
    el('rect', { width: 28, height: 14, rx: 3 }, c); el('text', { x: 14, y: 11 }, c);
  }
}
function paintMap(zones) {
  for (const z of zones) {
    const g = $(`[data-z="${z.id}"]`), l = $(`[data-l="${z.id}"]`);
    if (!g) continue;
    const poly = g.firstChild;
    poly.style.fill = zoneColor(z.fill);
    poly.classList.toggle('crowded', z.crowded);
    g.children[1].classList.toggle('on', z.crowded);
    const tx = l.querySelectorAll('text.ztext');
    tx[1].textContent = pct(z.fill);
    tx[2].textContent = `${fmt(z.occupancy)} / ${fmt(z.capacity)}`;
    tx[3].textContent = [z.crowded ? 'Crowded' : z.idle ? 'Idle' : '', z.gps_estimate != null ? `GPS ≈ ${fmt(z.gps_estimate)}` : ''].filter(Boolean).join('  ');
    const c = l.querySelector('.zchip');
    c.setAttribute('class', 'zchip ' + (z.source === 'camera' ? 'cam' : 'sim'));
    c.querySelector('text').textContent = z.source === 'camera' ? 'CAM' : 'SIM';
  }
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
  while (g.children.length < sorted.length) el('circle', { class: 'walker', r: 3.6, cx: -20, cy: -20 }, g);
  while (g.children.length > sorted.length) g.lastChild.remove();
  movers = sorted.map((m, i) => {
    const prev = movers[i];
    return { ...m, t0: now, r: rate[m.quest_id] || 0.01, node: g.children[i], x: prev ? prev.x : null, y: prev ? prev.y : null, route: null };
  });
}
function frame() {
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
function counters(s) {
  const st = s.stats, src = st.source;
  const items = [
    ['moved', 'People moved', `${fmt(st.people_moved.value)}`, 'sim', st.people_moved.value],
    ['fill', `${src.name.split('\u00b7').pop().trim()} fill: without quests, with quests`, `${src.fill_without_quests == null ? '--' : pct(src.fill_without_quests)}<span class="arrow">&rarr;</span>${pct(src.fill_now)}`, 'sim', src.fill_now],
    ['rev', 'Extra revenue', `+${fmt(st.extra_revenue.value)}<small>lei</small>`, 'sim', st.extra_revenue.value],
    ['cost', 'Reward cost', `${fmt(st.reward_cost.value)}<small>lei</small>`, 'sim', st.reward_cost.value],
    ['fees', 'Sponsor fees', `${fmt(st.sponsor_fees.value)}<small>lei</small>`, 'sim', st.sponsor_fees.value],
    ['clips', 'Clips collected', `${fmt(st.clips_received.value)}`, st.clips_received.simulated ? 'sim' : null, st.clips_received.value],
  ];
  const box = $('#counters');
  if (!box.children.length) box.innerHTML = items.map((i) => `<div class="ctr" id="c-${i[0]}"></div>`).join('');
  for (const [id, label, val, kind, raw] of items) {
    const e = $('#c-' + id);
    const note = id === 'clips' && st.clips_social ? `<div class="ctr-note">${fmt(st.clips_social.value)} selected for social</div>` : '';
    patch(e, `<div class="lbl"><span class="t" title="${esc(label)}">${esc(label)}</span>${kind ? chip(kind) : ''}</div><div class="val num">${val}</div>${note}`);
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
  patch($('#ap-sub'), ap.on ? `Approves within budget` : `You approve each quest`);
  const b = `Budget left ${fmt(ap.budget_left)} lei ${chip('sim')}`;
  patch($('#ap-sub'), (ap.on ? 'Approves within budget. ' : 'You approve each quest. ') + '<br>' + b);
}

// ---------- camera, taps ----------
function camera(s) {
  const c = s.camera, mode = c.available ? 'live' : 'none';
  if (mode !== camMode) {
    camMode = mode;
    $('#camview').innerHTML = mode === 'live'
      ? '<img src="/camera.mjpg" alt="Live camera with the counting marks">'
      : `<div class="none"><b>No camera feed</b><span>${esc(c.reason || 'The camera is not running.')}</span><span>Zone counts on the map are simulated.</span></div>`;
    if (mode === 'live') $('#camview img').onerror = () => { camMode = null; };
  }
  $('#cam-chip').innerHTML = c.available ? `${chip('cam')}` : '';
  const items = c.available ? c.areas.map((a) => `<li><span>${esc(a.name)}<br><small style="color:var(--dim)">Camera estimate, live</small></span><span class="n">${fmt(a.count)}<small>people ${chip('cam')}</small></span></li>`).join('') : '';
  patch($('#areas'), items || '<li class="empty">No camera counts right now.</li>');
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
const kindLabel = (q) => (q.kind === 'film' ? 'Clip quest, proof is a video' : 'Walk quest, proof is a wristband tap');

let crowdedQueue = false;
function draftCard(q) {
  const busy = pending.has(q.id);
  const small = crowdedQueue;   // several drafts waiting: show the short form so the live quests stay in view
  return `<div class="ctop"><span>${kindLabel(q)}</span>${draftTag(q)}</div>
  <div class="ctitle">${esc(q.title)}</div>${small ? '' : `<div class="cbody">${esc(q.body)}</div>`}${q.reason ? `<div class="why"><b>Why:</b> ${esc(q.reason)}</div>` : ''}${route(q)}
  ${small ? `<div class="cmeta"><span>Reward <b>${esc(q.tiers[q.tier_index].label)}</b>${q.tiers.length > 1 ? ', rises if too few accept' : ''}</span></div>` : ladder(q, true)}
  <div class="cmeta"><span><b>${fmt(q.slots)}</b> slots</span><span>Funded by <b>${esc(q.sponsor || q.funded_by)}</b></span></div>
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
  const sim = q.simulated ? ' ' + chip('sim') : '';
  return `<div class="ctop"><span>${kindLabel(q)}</span>${draftTag(q)}</div>
  <div class="ctitle">${esc(q.title)}</div>${route(q)}
  ${r ? `<div class="raisedbar">Reward raised: ${esc(q.tiers[q.tier_index].label)}</div>` : ''}
  ${ladder(q, false)}
  <div class="pnums"><span><span class="big">${fmt(q.accepted)}</span> / ${fmt(q.slots)} accepted${sim}</span><span><span class="big">${fmt(q.completed)}</span> arrived${sim}</span></div>
  <div class="prog"><i style="width:${a}%"></i><b style="width:${c}%"></b></div>
  <div class="cmeta"><span>Funded by <b>${esc(q.sponsor || q.funded_by)}</b></span><span>Time left <span class="timeleft" data-cd="${q.id}">${mmss(q.seconds_left ?? 0)}</span></span></div>`;
}
function closedCard(q) {
  return `<div class="ctitle">${esc(q.title)}</div>
  <div class="res num">${fmt(q.completed)}<small>arrived${q.simulated ? ' ' + chip('sim') : ''}</small></div>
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
  if (!root.children.length) root.innerHTML = '<div class="qsec" id="s-d">Waiting for your approval</div><div id="l-d" class="list"></div><div class="qsec" id="s-a">Live</div><div id="l-a" class="list"></div><div class="qsec" id="s-c">Finished</div><div id="l-c" class="list"></div>';
  for (const id of ['l-d', 'l-a', 'l-c']) Object.assign($('#' + id).style, { display: 'flex', flexDirection: 'column', gap: '0.7rem' });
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
  $('#s-d').hidden = !Q.drafts.length;
  $('#s-a').hidden = !Q.active.length; $('#s-c').hidden = !Q.closed.length;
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
  for (const [v, c, lab] of [[0.85, '#ff4d45', '85%'], [0.75, '#7f8da0', '75%']]) out += `<line x1="${L}" x2="${w - R}" y1="${y(v)}" y2="${y(v)}" stroke="${c}" stroke-dasharray="4 4" stroke-width="1"/><text x="${L - 4}" y="${y(v) + 4}" text-anchor="end">${lab}</text>`;
  for (const q of s.quests.active) {
    if (q.source.id !== src.zone_id || q.approved_ago_s == null) continue;
    const i = hist.length - 1 - q.approved_ago_s;
    if (i >= 0) out += `<line x1="${x(i)}" x2="${x(i)}" y1="${T}" y2="${h - B}" stroke="#63d2ff" stroke-width="1.5"/><text x="${x(i) + (x(i) > w - 90 ? -4 : 4)}" y="${h - B - 6}" text-anchor="${x(i) > w - 90 ? 'end' : 'start'}" style="fill:#63d2ff">Approved</text>`;
  }
  if (hist.length > 1) {
    const pts = hist.map((f, i) => `${x(i).toFixed(1)},${y(f).toFixed(1)}`).join(' ');
    const last = hist[hist.length - 1];
    out += `<polygon points="${x(0)},${h - B} ${pts} ${x(hist.length - 1)},${h - B}" fill="${last >= 0.85 ? '#ff4d4540' : '#63d2ff22'}"/><polyline points="${pts}" fill="none" stroke="${last >= 0.85 ? '#ff6a63' : '#63d2ff'}" stroke-width="2.5" stroke-linejoin="round"/>`;
    out += `<text x="${w - R - 4}" y="${Math.max(T + 14, y(last) - 8)}" text-anchor="end" style="fill:#fff;font-size:15px;font-weight:700">${pct(last)}</text>`;
  }
  svg.innerHTML = out;
}
function timetable(s) {
  patch($('#timetable'), s.timetable.map((t) => `<li class="${t.state}"><span class="a">${esc(t.artist)}${t.state === 'live' ? '<span class="livetag">Live</span>' : ''}</span><span class="tm num">${t.start}-${t.end}</span><span class="z">${esc(t.zone_name)}</span></li>`).join(''));
}

// ---------- wiring ----------
function render(s) {
  if (s.type !== 'snapshot') return;
  snap = s;
  if (!built) { buildMap(s.zones); built = true; requestAnimationFrame(frame); $('#qr').src = '/qr.png'; }
  topbar(s); counters(s); camera(s); gps(s); taps(s);
  paintMap(s.zones); paintRoutes(s.quests); setMovers(s.movers, s.quests, s.speed);
  queue(s); trend(s); timetable(s);
  patch($('#demo-links'), '<a href="/artist" target="_blank" rel="noopener">Artist morning pack</a><a href="/soundcheck" target="_blank" rel="noopener">Sound check</a>' + (s.sponsors || []).map((x) => `<a href="/sponsor/${encodeURIComponent(x.id)}" target="_blank" rel="noopener">${esc(x.name)} receipt</a>`).join(''));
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
  if (!r.ok) alert((r.data && (r.data.detail || r.data.reason)) || 'Could not do that');
});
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
