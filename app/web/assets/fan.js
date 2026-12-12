import { $, $$, esc, mmss, patch, connect, api } from '/assets/common.js';
import * as net from '/assets/net.js';   // link status, cached state, outbox, safety (see net.js)
import * as clip from '/assets/clip.js'; // film quests: proof now, full-quality clip now or later (see clip.js)

const token = new URLSearchParams(location.search).get('j') || '';
const store = (() => { try { localStorage.setItem('_t', '1'); return localStorage; } catch (_) { return { getItem: () => null, setItem() {}, removeItem() {} }; } })();
let sid = store.getItem('hs_sid');
let st = null, picked = [], tastes = [], conn = null, toast = '', toastUntil = 0;
let upload = { phase: 'idle', pct: 0, qid: null, err: '' };
let ends = {}, prevTier = {}, raisedUntil = {}, prevActive = null, busy = false;
const seen = () => Number(store.getItem('hs_seen_' + sid) || 0);
const setSeen = (n) => store.setItem('hs_seen_' + sid, String(n));
const dismissed = () => store.getItem('hs_clipdone_' + sid);

// ---------- phone test mode (only active when the server says so: join/config reply carries pm:true) ----------
// Nothing below sends a message unless pm is true, so the page behaves exactly as before when the mode is off.
let pm = false, readyMs = null, joinMs = null;
let liveWs = null;                                   // connect() in common.js hides its socket; remember the newest one
{ const Native = window.WebSocket; window.WebSocket = class extends Native { constructor(...a) { super(...a); liveWs = this; } }; }
const outbox = [];                                   // reports are resent after every reconnect; the server drops duplicates
const wire = (o) => { try { liveWs.send(JSON.stringify({ ...o.m, ago_ms: Date.now() - o.at })); } catch (_) {} };
function pmSend(kind, fields) {
  if (!pm) return;
  const o = { m: { type: 'pm', kind, id: Math.random().toString(36).slice(2, 10), ...fields }, at: Date.now() };
  outbox.push(o);
  if (outbox.length > 30) outbox.shift();
  if (liveWs && liveWs.readyState === 1) wire(o);
}
const pmFlush = () => { if (pm && liveWs && liveWs.readyState === 1) outbox.forEach(wire); };
function pmAck(probe, shown) {                       // immediate or dropped: a late ack would only measure the outage
  if (liveWs && liveWs.readyState === 1) { try { liveWs.send(JSON.stringify({ type: 'pm', kind: 'ack', probe, shown })); } catch (_) {} }
}
let hiddenAt = null;
document.addEventListener('visibilitychange', () => {
  if (!pm) return;
  if (document.hidden) { hiddenAt = Date.now(); pmSend('visibility', { state: 'hidden' }); }
  else { pmSend('visibility', { state: 'visible', hidden_ms: hiddenAt ? Date.now() - hiddenAt : undefined }); hiddenAt = null; }
});
const playReported = new Set();                      // media events do not bubble, and patch() recreates the <video>: capture on document
document.addEventListener('playing', (e) => {
  if (!pm || !e.target || e.target.tagName !== 'VIDEO' || playReported.has('p' + e.target.currentSrc)) return;
  playReported.add('p' + e.target.currentSrc);
  pmSend('edit_play', { state: 'playing' });
}, true);
document.addEventListener('error', (e) => {
  if (!pm || !e.target || e.target.tagName !== 'VIDEO' || playReported.has('e' + e.target.currentSrc)) return;
  playReported.add('e' + e.target.currentSrc);
  pmSend('edit_play', { state: 'error', code: e.target.error ? e.target.error.code : 0 });
}, true);

const REASON = {
  full: 'Someone took the last spot.', not_active: 'That quest just closed.', already_on_quest: 'Finish your current quest first.',
  not_accepted: 'That quest is no longer yours. The timer may have run out.', expired: 'The timer ran out.',
  no_terminal: 'There is no wristband point there.', slow_down: 'Too many people joined at once. Try again in a minute.',
  bad_token: 'This link is not valid. Scan the QR code again.', full_demo: 'The demo is full.',
};
const why = (r) => (r.network ? 'No connection right now. Try again when the signal is back.' : null)
  || REASON[r.data && (r.data.reason || r.data.error)] || (r.data && r.data.detail) || 'Something went wrong. Try again.';
const say = (t) => { toast = t; toastUntil = Date.now() + 5000; render(); };

// ---------- join ----------
async function loadConfig() {
  const r = await api('/api/fan/config?j=' + encodeURIComponent(token), 'GET');
  if (r.network) return { network: true };
  if (!r.ok) return null;
  return r.data;
}
// No network while booting: keep the session, say so, and try again (2 s, growing to 15 s). Never drop the sid for it.
let bootRetry = null, bootDelay = 2000, bootGen = 0;
function retryBoot() {
  clearTimeout(bootRetry);
  bootRetry = setTimeout(boot, bootDelay);
  bootDelay = Math.min(15000, bootDelay * 1.6);
}
window.addEventListener('online', () => { if (bootRetry) boot(); });   // waiting to retry and the signal is back: now
async function boot() {
  const gen = ++bootGen;                         // only the newest boot applies its answer (e.g. the one after a 4401)
  clearTimeout(bootRetry); bootRetry = null;
  if (sid) {
    const c = (!st || st.netError) && net.cachedState(sid);
    // show the last state at once, even with no signal; the WebSocket waits until the server confirms the session
    if (c) { st = net.aged(c); net.offlineBoot(); net.useOutbox(sid, onAction); clip.attach(sid); render(); }
    const r = await api('/api/fan/join', 'POST', { token, sid, tastes: net.savedTastes() });
    if (gen !== bootGen) return;
    if (r.ok) {
      if (r.data.sid !== sid) { net.keepVoucher(c ? c.st : st); net.dropState(sid); sid = r.data.sid; store.setItem('hs_sid', sid); }
      bootDelay = 2000; pm = !!r.data.pm; st = r.data.state; start(); render(); return;
    }
    if (r.network) { if (!st) st = { netError: true }; net.offlineBoot(); render(); retryBoot(); return; }
    store.removeItem('hs_sid'); sid = null;
  }
  const c = await loadConfig();
  if (gen !== bootGen) return;
  if (c && c.network) { st = { netError: true }; net.offlineBoot(); render(); retryBoot(); return; }
  bootDelay = 2000;
  tastes = c ? c.tastes : [];
  if (!picked.length) picked = net.savedTastes().filter((t) => tastes.includes(t));
  st = c ? null : { joinError: true };
  pm = !!(c && c.pm);
  render();
  if (pm) readyMs = Math.round(performance.now());   // page start until the join screen is on screen
}
async function join() {
  if (busy || !picked.length) return;
  busy = true; render();
  const t0 = performance.now();
  let r;
  try { r = await api('/api/fan/join', 'POST', pm ? { token, tastes: picked, ready_ms: readyMs } : { token, tastes: picked }); }
  finally { busy = false; }
  if (!r.ok) { say(why(r)); return; }
  sid = r.data.sid; store.setItem('hs_sid', sid); st = r.data.state; net.saveTastes(picked);
  if (r.data.pm) {
    pm = true; joinMs = Math.round(performance.now() - t0);
    if (readyMs !== null) pmSend('join_client', { ready_ms: readyMs, join_ms: joinMs, total_ms: readyMs + joinMs });   // page + config + join, without the time spent choosing
  }
  start(); render();
}
function start() {
  if (conn) conn.stop();
  net.useOutbox(sid, onAction);
  clip.attach(sid);
  conn = connect(`/ws/fan/${sid}`, (p) => { net.heard(); net.onMessage(p); onState(p); }, (s, code) => {
    net.wsState(s);
    if (s === 'open') pmFlush();
    if (s === 'closed' && code === 4401) { net.wsState('idle'); net.keepVoucher(st); net.dropState(sid); net.clearOutbox(); store.removeItem('hs_sid'); sid = null; st = null; boot(); }
  });
}
// The outbox (net.js) got a final answer for an action, or dropped it because its timer ran out.
async function onAction(it, r) {
  if (r.expired) say('Sent too late: the timer ran out before the signal came back.');
  else if (r.status === 401) return;                                  // the WebSocket's 4401 takes the page back to joining
  else if (!r.ok) say(why(r));
  else if (it.kind === 'arrive') say('Arrival confirmed.');
  if (it.kind === 'proof') clip.proofResult(it, r);
  const s = await api(`/api/fan/${sid}/state`, 'GET');
  if (s.ok) onState(s.data); else render();
}

// ---------- state ----------
function onState(p) {
  if (p.type !== 'fan') return;
  net.saveState(sid, p);
  const now = performance.now();
  for (const o of p.offers) {
    if (prevTier[o.id] !== undefined && o.reward.tier > prevTier[o.id]) raisedUntil[o.id] = Date.now() + 8000;
    prevTier[o.id] = o.reward.tier;
    ends['o' + o.id] = now + o.seconds_left * 1000;
  }
  if (p.active) {
    const k = p.active.quest_id;
    if (prevTier['a' + k] !== undefined && p.active.reward.tier > prevTier['a' + k]) raisedUntil['a' + k] = Date.now() + 8000;
    prevTier['a' + k] = p.active.reward.tier;
    ends['a' + k] = now + p.active.seconds_left * 1000;
  } else if (prevActive && (!p.last_result || p.last_result.id <= seen()) && !p.clip && upload.phase === 'idle') {
    toast = 'That quest ended before you finished. Another will come.'; toastUntil = Date.now() + 6000;
  }
  prevActive = p.active;
  if (upload.phase === 'wait' && p.clip && p.clip.quest_id === upload.qid) upload.phase = 'idle';
  st = p;
  render();
  if (pm && p.probe) {
    const shown = !!$('#offers') && !document.hidden;           // the offer card is really on screen, and the phone is awake
    if (!shown) pmAck(p.probe, false);
    else requestAnimationFrame(() => setTimeout(() => pmAck(p.probe, true), 0));
  }
}

// ---------- views ----------
const rewardBox = (r, up) => `<div class="reward ${up ? 'up' : ''}"><small>You get</small><b>${esc(r.label)}</b></div>`;

function joinView() {
  if (st && st.joinError) return `<h1 class="poster">Link<br>expired</h1><p class="lead">This join link is not valid. Scan the QR code on the big screen again.</p>`;
  const list = tastes.length ? tastes : ['trap', 'pop', 'house', 'rock', 'manele'];
  return `${net.voucherHtml()}<h1 class="poster">Pick your<br>sound</h1>
  <p class="lead">Pick one or two sounds. Quests are matched to your taste. No name, no sign-up.</p>
  <div class="tastes">${list.map((t) => `<button class="taste" data-taste="${esc(t)}" aria-pressed="${picked.includes(t)}">${esc(t)}</button>`).join('')}</div>
  <p class="fine">${picked.length ? `${picked.length} of 2 picked` : 'Pick at least one'}</p>
  <div class="dock"><button class="cta alt" data-act="join" ${picked.length && !busy ? '' : 'disabled'}>${busy ? 'Joining...' : 'Join the night'}</button></div>`;
}

function offerCard(o) {
  const up = raisedUntil['o' + o.id] > Date.now();
  const film = o.proof === 'clip';
  return `<article class="quest">
    <h2 class="poster">${esc(o.title)}</h2>
    <p>${esc(o.body)}</p>
    ${up ? '<div class="rose">The reward just went up</div><br>' : ''}
    ${rewardBox(o.reward, up)}
    <div class="facts">
      ${o.source_name === o.dest_name ? `<span class="fact">Right here</span>` : `<span class="fact">${o.walk_min} min walk to ${esc(o.dest_name)}</span>`}
      <span class="fact">${film ? 'Film a clip' : 'Tap your wristband'}</span>
      <span class="fact">${o.slots_left} spot${o.slots_left === 1 ? '' : 's'} left</span>
      <span class="fact hot"><span data-cd="o${o.id}">${mmss(o.seconds_left)}</span> left</span>
    </div>
    ${net.pending('accept', o.id) ? `<button class="cta" disabled>Sending...</button>${net.isOffline() ? '<p class="pending-note">Saved on your phone. It sends by itself when the signal is back.</p>' : ''}`
      : `<button class="cta" data-act="accept" data-id="${esc(o.id)}" ${busy || net.pending('accept') ? 'disabled' : ''}>Accept</button>`}
  </article>`;
}
let pick = null, pickedByHand = false;
function stepOffer(d) {
  const n = st.offers.length;
  if (n < 2) return;
  const i = Math.max(0, st.offers.findIndex((o) => o.id === pick));
  pick = st.offers[(i + d + n) % n].id;
  pickedByHand = true;
  render();
}
function homeView() {
  const t = toast && Date.now() < toastUntil ? `<div class="toast">${esc(toast)}</div>` : '';
  if (!st.offers.length) return `${t}<div class="wait"><span class="pulse"></span><h1 class="poster mid">Nothing<br>for you yet</h1>
    <p class="lead">Enjoy the set. When your zone gets crowded, a reward quest shows up here.</p>
    <p class="fine">Quests done: ${st.fan.completed_count}</p></div>`;
  const n = st.offers.length, i = pickedByHand ? Math.max(0, st.offers.findIndex((o) => o.id === pick)) : 0;
  pick = st.offers[i].id;
  const pager = n > 1 ? `<nav class="pager" aria-label="Your quests">
      <button data-act="prev" aria-label="Previous quest">&lsaquo;</button>
      <span class="pgtxt">${i + 1} of ${n}${i === 0 ? ', best for you' : ''}</span>
      <button data-act="next" aria-label="Next quest">&rsaquo;</button></nav>` : '';
  return `${t}<h1 class="poster mid">${n > 1 ? 'Quests for you' : 'A quest for you'}</h1><div id="offers">${offerCard(st.offers[i])}</div>${pager}`;
}

function activeView() {
  const a = st.active, up = raisedUntil['a' + a.quest_id] > Date.now();
  const t = toast && Date.now() < toastUntil ? `<div class="toast">${esc(toast)}</div>` : '';
  const stay = a.proof === 'clip' && a.walk_min === 0;
  let proof;
  if (a.proof === 'clip') {
    const u = upload, hp = clip.panel(a.quest_id);
    if (hp) proof = hp;
    else if (u.phase === 'up') proof = `<div class="panel"><h3 class="poster">Uploading</h3><div class="bar-up"><i style="width:${u.pct}%"></i></div><p>${u.pct}%. Keep this screen open.</p></div>`;
    else if (u.phase === 'check' || u.phase === 'wait') proof = `<div class="panel"><h3 class="poster"><span class="spin"></span>Checking your clip...</h3><p>Making sure the video plays.</p></div>`;
    else proof = `${u.err ? `<div class="err">${esc(u.err)}</div>` : ''}
      <label class="cta alt" for="clipfile">Film 15 seconds</label>
      <input class="hidden" type="file" id="clipfile" accept="video/*" capture="environment">
      <p class="fine">${clip.supported() ? 'A small preview goes now; the full quality can wait for Wi-Fi.' : 'Up to 80 MB.'} We cut your clip to the real sound.</p>`;
  } else {
    proof = net.pending('tap', a.quest_id) || net.pending('arrive') ? `<button class="cta alt" disabled>Sending your arrival...</button><p class="pending-note">Saved on your phone. It sends by itself when the signal is back.</p>`
      : `<button class="cta alt" data-act="tap" data-id="${esc(a.quest_id)}" ${busy ? 'disabled' : ''}>Tap wristband at ${esc(a.dest_name)}</button>
      <p class="fine">Simulated tap: this demo has no real wristband.</p>`;
  }
  return `${t}<div class="goto">${stay ? 'Stay here and film' : 'Go to'}</div>
    <h1 class="poster dest">${esc(a.dest_name)}</h1>
    <div class="walk">${stay ? esc(a.title) : `${a.walk_min} min walk from ${esc(st.fan.zone_name)}`}</div>
    <div class="timer"><b data-cd="a${a.quest_id}">${mmss(a.seconds_left)}</b><span>left to finish</span></div>
    ${up ? '<div class="rose">The reward just went up</div><br>' : ''}
    ${rewardBox(a.reward, up)}
    <div class="dock">${proof}</div>`;
}

function unlockView(res) {
  return `<div class="unlock"><div class="burst">+1</div><h1 class="poster">Reward<br>unlocked</h1>
    <div class="reward"><small>${esc(res.quest_title)}</small><b>${esc(res.reward_label)}</b></div>
    ${res.level_up ? `<div class="lvup">You are level ${res.level}</div>` : ''}
    <p class="fine">Show this screen at the counter.</p>
    <div class="dock"><button class="cta alt" data-act="seen">Back to quests</button></div></div>`;
}

function clipView() {
  const c = st.clip, res = st.last_result && st.last_result.id > seen() ? st.last_result : null;
  let body;
  if (upload.phase === 'up') body = `<div class="panel"><h3 class="poster">Uploading</h3><div class="bar-up"><i style="width:${upload.pct}%"></i></div><p>${upload.pct}%. Keep this screen open.</p></div>`;
  else if (!c || upload.phase === 'check' || upload.phase === 'wait' || c.status === 'checking') body = `<div class="panel"><h3 class="poster"><span class="spin"></span>Checking your clip...</h3><p>Making sure the video plays.</p></div>`;
  else if (c.status === 'ready' && c.edit_url) body = `<div class="panel good"><h3 class="poster">Your edit is ready</h3><video controls playsinline preload="metadata" src="${esc(c.edit_url)}"></video>
      <div class="row2"><button class="cta alt" data-act="share" data-url="${esc(c.edit_url)}">Share</button><a class="cta pink" href="${esc(c.edit_url)}" download="my-festival-edit.mp4">Download</a></div></div>`;
  else if (c.status === 'failed') body = `<div class="panel"><h3 class="poster">No edit this time</h3><p>${esc(c.message || 'The edit could not be made.')} Your reward still counts.</p></div>`;
  else if (c.status === 'editing') body = `<div class="panel"><h3 class="poster"><span class="spin"></span>Making your edit...</h3><p>This takes about a minute. You can keep this screen open.</p></div>`;
  else body = `<div class="panel"><h3 class="poster">Clip received</h3><p>${esc(c.message || 'Your clip is in.')}</p></div>`;
  const t = toast && Date.now() < toastUntil ? `<div class="toast">${esc(toast)}</div>` : '';
  const done = c && ['ready', 'failed', 'received'].includes(c.status) && upload.phase === 'idle';
  return `${t}${res ? `<div class="unlock" style="padding-top:0"><h1 class="poster mid">Reward<br>unlocked</h1><div class="reward"><small>${esc(res.quest_title)}</small><b>${esc(res.reward_label)}</b></div></div>` : ''}
    ${body}${done ? '<button class="cta alt" data-act="clipdone">Done</button>' : ''}`;
}

function render() {
  const view = $('#view');
  if (st && st.netError) { $('#bar').hidden = true; patch(view, `<h1 class="poster">No<br>signal</h1><p class="lead">We cannot reach the festival right now. Trying again by itself, keep this page open.</p>`); return; }
  if (!sid || !st) { $('#bar').hidden = true; patch(view, st && st.joinError ? joinView() : sid ? '<h1 class="poster">Loading</h1>' : joinView()); return; }
  $('#bar').hidden = false;
  $('#lvl').textContent = 'LVL ' + st.fan.level;
  $('#who').textContent = st.fan.name;
  patch($('#where'), `<small>You are at</small>${esc(st.fan.zone_name)}`);
  const clipLive = upload.phase === 'up' || upload.phase === 'check' || upload.phase === 'wait' || (st.clip && st.clip.clip_id !== dismissed());
  const res = st.last_result && st.last_result.id > seen() ? st.last_result : null;
  let html;
  if (clipLive) html = clipView();
  else if (res) html = unlockView(res);
  else if (st.active) html = activeView();
  else html = homeView();
  patch(view, clip.card(st) + html);
}

// ---------- actions ----------
document.addEventListener('click', async (e) => {
  const tb = e.target.closest('[data-taste]');
  if (tb) {
    const t = tb.dataset.taste;
    picked = picked.includes(t) ? picked.filter((x) => x !== t) : [...picked, t].slice(-2);
    render(); return;
  }
  const b = e.target.closest('[data-act]');
  if (!b || b.disabled) return;
  const act = b.dataset.act;
  if (act === 'join') return join();
  if (act === 'prev' || act === 'next') { stepOffer(act === 'next' ? 1 : -1); return; }
  if (act === 'seen') { setSeen(st.last_result.id); render(); return; }
  if (act === 'clipdone') { store.setItem('hs_clipdone_' + sid, st.clip.clip_id); if (st.last_result) setSeen(st.last_result.id); render(); return; }
  if (act === 'share') return share(b.dataset.url);
  if (act === 'accept' || act === 'tap') {
    const q = act === 'accept' ? st.offers.find((o) => o.id === b.dataset.id) : st.active;
    net.enqueue(act, { qid: b.dataset.id }, { expires: q ? Date.now() + q.seconds_left * 1000 : 0 });
    render();
  }
});

let sx = null, sy = 0;
document.addEventListener('touchstart', (e) => { const t = e.touches[0]; sx = e.target.closest('#offers') ? t.clientX : null; sy = t.clientY; }, { passive: true });
document.addEventListener('touchend', (e) => {
  if (sx === null) return;
  const t = e.changedTouches[0], dx = t.clientX - sx, dy = t.clientY - sy;
  sx = null;
  if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.5) stepOffer(dx < 0 ? 1 : -1);
}, { passive: true });

document.addEventListener('change', (e) => {
  if (e.target.id !== 'clipfile' || !e.target.files.length) return;
  const f = e.target.files[0];
  e.target.value = '';
  if (clip.supported()) { clip.choose(f, st.active); return; }
  if (f.size > 80 * 1024 * 1024) { upload.err = 'That clip is over 80 MB. Film a shorter one.'; render(); return; }
  sendClip(f);
});

function sendClip(f) {
  const qid = st.active.quest_id;
  upload = { phase: 'up', pct: 0, qid, err: '' };
  render();
  const x = new XMLHttpRequest();
  const tUp = Date.now();
  const fd = new FormData();
  fd.append('file', f, f.name || 'clip.mp4');
  x.open('POST', `/api/fan/${sid}/clip/${encodeURIComponent(qid)}`);
  x.upload.onprogress = (ev) => { if (ev.lengthComputable) { upload.pct = Math.round((ev.loaded / ev.total) * 100); render(); } };
  x.upload.onload = () => { upload.phase = 'check'; render(); };
  x.onerror = () => { pmSend('upload_client', { client_ms: Date.now() - tUp, ok: false }); upload = { phase: 'idle', pct: 0, qid, err: 'The upload failed. Check your connection and try again.' }; render(); };
  x.onload = async () => {
    let d = {}; try { d = JSON.parse(x.responseText); } catch (_) {}
    pmSend('upload_client', { clip: String(d.clip_id || '').slice(0, 6) || undefined, client_ms: Date.now() - tUp, ok: x.status >= 200 && x.status < 300 });
    if (x.status >= 200 && x.status < 300) {
      upload.phase = 'wait';
      const s = await api(`/api/fan/${sid}/state`, 'GET');
      if (s.ok) onState(s.data); else render();
    } else {
      upload = { phase: 'idle', pct: 0, qid, err: d.detail || 'The clip was not accepted. Try again.' };
      render();
    }
  };
  x.send(fd);
}

async function share(url) {
  try {
    const blob = await (await fetch(url)).blob();
    const file = new File([blob], 'my-festival-edit.mp4', { type: blob.type || 'video/mp4' });
    if (navigator.canShare && navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], title: 'My festival edit' }); return; }
    if (navigator.share) { await navigator.share({ title: 'My festival edit', url: location.origin + url }); return; }
  } catch (err) { if (err && err.name === 'AbortError') return; }
  say('Sharing is not available here. Use Download.');
}

setInterval(() => {
  const now = performance.now();
  for (const n of $$('[data-cd]')) n.textContent = mmss(((ends[n.dataset.cd] || now) - now) / 1000);
  if (toast && Date.now() > toastUntil) { toast = ''; render(); }
}, 250);

document.addEventListener('hs:render', () => render());
document.addEventListener('hs:pm', (e) => pmSend(e.detail.kind, e.detail.fields));   // phone test reports from clip.js
net.onNet((ms, n) => pmSend('net', { state: 'online', offline_ms: ms, replayed: n }));  // only sent in phone test mode
document.addEventListener('hs:refresh', async () => { if (!sid) return; const s = await api(`/api/fan/${sid}/state`, 'GET'); if (s.ok) onState(s.data); });
if (token) store.setItem('hs_j', token);       // the arrival page (/fan/arrive) goes back here
net.showSafety();
net.registerSW();
boot();
