// Test phone: one simulated fan the organizer stands in an area. Renders the fan payload (docs/CONTRACT.md, "Fan").
import { $, esc, mmss, patch, connect } from '/assets/common.js';

const KEY = 'hackstage_phone_sid';
let sid = localStorage.getItem(KEY), st = null, zones = [], seenOffers = new Set(), firstState = true, busy = false, sock = null, uploading = false;

const ICON = {
  walk: '<svg width="20" height="20" viewBox="0 0 24 24" fill="#fff"><circle cx="13.5" cy="4" r="2.2"/><path d="M10.2 8.6l3.4-1.2c.9-.3 1.8.2 2.1 1l1.3 3.4 2.6 1.1-.8 1.8-3.4-1.4-.8-2-1.2 4.1 2.8 2.8V24h-2v-4.6l-3.1-3-1.4 4.6-.8 3H7l1.2-4.5 2.1-7.6-1.8.7v3.2h-2V10l3.7-1.4z"/></svg>',
  clip: '<svg width="20" height="20" viewBox="0 0 24 24" fill="#fff"><path d="M4 6h11a2 2 0 0 1 2 2v1.5l4-2.3v9.6l-4-2.3V16a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z"/></svg>',
  clock: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2h6"/></svg>',
  gift: '<svg width="26" height="26" viewBox="0 0 24 24" fill="#00ff00"><path d="M20 7h-2.2A3 3 0 0 0 12 4.4 3 3 0 0 0 6.2 7H4a1 1 0 0 0-1 1v3a1 1 0 0 0 1 1v8a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-8a1 1 0 0 0 1-1V8a1 1 0 0 0-1-1zm-5-1a1 1 0 1 1 0 2h-2a2 2 0 0 1 2-2zm-6 0a2 2 0 0 1 2 2H9a1 1 0 1 1 0-2zm2 14H6v-8h5zm0-10H5V9h6zm8 10h-5v-8h5zm1-10h-6V9h6z"/></svg>',
  cup: '<svg class="glyph" width="92" height="92" viewBox="0 0 64 64" aria-hidden="true"><path d="M14 8h36l-4 44a4 4 0 0 1-4 4H22a4 4 0 0 1-4-4z" fill="#fff"/><path d="M17 20h30l-2.6 30a3 3 0 0 1-3 2.7H22.6a3 3 0 0 1-3-2.7z" fill="#000" opacity=".85"/><circle cx="27" cy="33" r="2.4" fill="#00ff00"/><circle cx="36" cy="40" r="1.8" fill="#00ff00"/><circle cx="31" cy="26" r="1.5" fill="#00ff00"/></svg>',
  cam: '<svg class="glyph" width="96" height="96" viewBox="0 0 64 64" aria-hidden="true"><rect x="6" y="18" width="40" height="30" rx="6" fill="#fff"/><path d="M46 28l12-7v22l-12-7z" fill="#fff"/><circle cx="18" cy="26" r="3.2" fill="#000"/><rect x="12" y="35" width="28" height="4" rx="2" fill="#000" opacity=".18"/></svg>',
};

async function api(path, body) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify(body || {}) });
  let d = {}; try { d = await r.json(); } catch (_) {}
  return { ok: r.ok, status: r.status, d };
}

function showErr(msg) { const e = $('#err'); e.textContent = msg || ''; e.hidden = !msg; }

async function join(zone_id) {
  const r = await api('/api/phone/join', { sid, zone_id });
  if (!r.ok) { showErr(r.d.detail || 'Open this page from the organizer link (it needs the organizer token).'); return; }
  showErr('');
  if (r.d.sid !== sid) { sid = r.d.sid; localStorage.setItem(KEY, sid); if (sock) location.reload(); }
  zones = r.d.zones || [];
  $('#fest').textContent = r.d.festival || 'Festival';
  render(r.d.state);
  if (!sock) sock = connect(`/ws/fan/${encodeURIComponent(sid)}`, (p) => { if (p.type === 'fan') render(p); },
    (s, code) => { if (s === 'closed' && code === 4401) { localStorage.removeItem(KEY); sid = null; join(); } });
}

async function move(zid) {
  if (!sid || !st || st.fan.zone_id === zid) return;
  const r = await api(`/api/phone/${encodeURIComponent(sid)}/zone/${encodeURIComponent(zid)}`);
  if (r.status === 401 && r.d.error === 'bad_session') { localStorage.removeItem(KEY); sid = null; return join(zid); }
  if (!r.ok) return showErr(r.d.detail || 'Could not move the phone.');
  showErr(''); render(r.d.state);
}

const walkMeta = (o) => `${esc(o.dest_name)} · ${Math.max(1, Math.round(o.walk_min))} min walk`;

function card(o, active) {
  const film = o.proof === 'clip';
  const left = o.seconds_left, hot = left < 120;
  const r = o.reward || {};
  const isNew = !active && !firstState && !seenOffers.has(o.id);
  const tier = r.tiers ? `<span class="tier">Tier ${(r.tier || 0) + 1} of ${r.tiers}</span>` : '';
  const foot = active
    ? (o.proof === 'tap'
      ? `<span class="slots">Tap your wristband at ${esc(o.dest_name)}</span><button class="btn solid" data-act="tap" data-id="${esc(o.quest_id)}" ${busy ? 'disabled' : ''}>Tap wristband</button>`
      : `<span class="slots"><label><input type="checkbox" id="pconsent" checked> The festival may post it</label></span><label class="btn solid" for="clipfile">${uploading ? 'Uploading...' : 'Upload clip'}</label><input type="file" id="clipfile" accept="video/*" hidden ${uploading ? 'disabled' : ''}>`)
    : `<span class="slots"><b data-slots>${o.slots_left}</b>spots left</span><button class="btn outline" data-act="accept" data-id="${esc(o.id)}" ${busy ? 'disabled' : ''}>Accept quest</button>`;
  return `<article class="qcard${isNew ? ' new' : ''}">
    <div class="hero"><div class="tri"></div>${film ? ICON.cam : ICON.cup}
      <div class="rbtn" title="${film ? 'Clip quest' : 'Walk quest'}">${film ? ICON.clip : ICON.walk}</div>
      <div class="tchip${hot ? ' hot' : ''}">${ICON.clock}<span data-left="${left}">${mmss(left)}</span> left</div>
      <div class="nbar"><div>${active ? '<span class="onit">On it</span>' : ''}<div class="tt">${esc(o.title)}</div><div class="meta">${walkMeta(o)}</div></div></div>
    </div>
    <div class="qbody"><p>${esc(o.body)}</p>
      <div class="reward">${ICON.gift}<div class="rl"><small>Your reward</small><b>${esc(r.label)}</b></div>${tier}</div>
      <div class="row2">${foot}</div>
    </div></article>`;
}

function render(p) {
  st = p;
  const f = p.fan, offers = p.offers || [];
  $('#lvl').textContent = `Level ${f.level}`;
  // area pickers: the select inside the phone, the list beside it
  patch($('#zsel'), zones.map((z) => `<option value="${esc(z.id)}"${z.id === f.zone_id ? ' selected' : ''}>${esc(z.name)}</option>`).join(''));
  $('#zsel').value = f.zone_id;
  patch($('#zones'), zones.map((z) => `<button type="button" role="radio" aria-checked="${z.id === f.zone_id}" data-z="${esc(z.id)}">${esc(z.name)}</button>`).join(''));
  const n = offers.length + (p.active ? 1 : 0);
  const tk = [`${n} quest${n === 1 ? '' : 's'} open`, `You're at ${f.zone_name}`, `Level ${f.level}`];
  patch($('#ticker'), [...tk, ...tk].map((t) => `<span>${esc(t)}</span>`).join(''));
  $('#badge').hidden = !n; $('#badge').textContent = n;

  let html = '';
  const res = p.last_result;
  if (res && res.reward_label) html += `<div class="done">Done: ${esc(res.quest_title)}. ${esc(res.reward_label)} is yours${res.level_up ? `, and you're Level ${res.level} now` : ''}.</div>`;
  const c = p.clip;
  if (c && c.status) html += `<div class="done">Your clip: ${esc(c.message || c.status)}</div>`;
  if (p.active) html += card(p.active, true);
  html += offers.map((o) => card(o, false)).join('');
  if (!n) html += `<div class="empty"><div class="pulse"></div><b>No quests here yet</b>Stay put at ${esc(f.zone_name)}. When the organizer moves this crowd, your quest shows up here.</div>`;
  // the timers tick on their own; rebuild only when the cards themselves change
  const sig = JSON.stringify([p.active && p.active.quest_id, offers.map((o) => o.id), p.last_result && p.last_result.id, busy, uploading, f.zone_id, p.clip && [p.clip.clip_id, p.clip.status, p.clip.message]]);
  const list = $('#list');
  if (list.__sig !== sig) {
    list.__sig = sig; list.innerHTML = html;
    if (!firstState && offers.some((o) => !seenOffers.has(o.id)) && navigator.vibrate && navigator.userActivation?.hasBeenActive) navigator.vibrate([80, 60, 80]);
  } else {
    list.querySelectorAll('[data-left]').forEach((el, i) => {
      const q = p.active ? [p.active, ...offers][i] : offers[i];
      if (q) { el.textContent = mmss(q.seconds_left); el.closest('.tchip').classList.toggle('hot', q.seconds_left < 120); }
    });
    list.querySelectorAll('[data-slots]').forEach((el, i) => { if (offers[i]) el.textContent = offers[i].slots_left; });
  }
  offers.forEach((o) => seenOffers.add(o.id));
  firstState = false;
}

$('#zsel').addEventListener('change', (e) => move(e.target.value));
$('#zones').addEventListener('click', (e) => { const b = e.target.closest('[data-z]'); if (b) move(b.dataset.z); });
$('#list').addEventListener('click', async (e) => {
  const b = e.target.closest('button[data-act]');
  if (!b || busy) return;
  busy = true; render(st);
  const path = b.dataset.act === 'accept' ? 'accept' : 'complete';
  const r = await api(`/api/fan/${encodeURIComponent(sid)}/${path}/${encodeURIComponent(b.dataset.id)}`);
  busy = false;
  showErr(r.ok ? '' : `Could not ${b.dataset.act === 'accept' ? 'accept' : 'finish'} that quest (${r.d.reason || r.status}).`);
  const s = await fetch(`/api/fan/${encodeURIComponent(sid)}/state`).then((x) => x.json()).catch(() => null);
  render(s && s.type === 'fan' ? s : st);
});

$('#list').addEventListener('change', async (e) => {
  if (e.target.id !== 'clipfile' || !e.target.files.length || !st.active) return;
  const f = e.target.files[0], consent = $('#pconsent') && $('#pconsent').checked;
  if (!consent) { showErr('Tick the box to let the festival post your clip.'); return; }
  uploading = true; render(st);
  const fd = new FormData(); fd.append('file', f, f.name || 'clip.mp4');
  const r = await fetch(`/api/fan/${encodeURIComponent(sid)}/clip/${encodeURIComponent(st.active.quest_id)}?consent=1`, { method: 'POST', body: fd, credentials: 'same-origin' });
  let d = {}; try { d = await r.json(); } catch (_) {}
  uploading = false;
  showErr(r.ok ? '' : `The clip was not accepted (${d.detail || d.reason || r.status}).`);
  const s = await fetch(`/api/fan/${encodeURIComponent(sid)}/state`).then((x) => x.json()).catch(() => null);
  render(s && s.type === 'fan' ? s : st);
});

setInterval(() => { const d = new Date(); $('#clock').textContent = `${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')}`; }, 1000);
join();
