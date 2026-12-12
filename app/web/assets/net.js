// Network robustness for the fan page (and the small pages that share its outbox: arrive, up).
// No dependencies. Everything here degrades to "do nothing" when storage, service workers or timers are missing.
//
//   link status   ws open/closed + age of the last server message -> online | weak | offline | back; paints #banner
//   cached state  the last fan state per session, with the time it arrived, so a reload without signal shows it
//   outbox        accept / tap / proof / arrive actions, kept in localStorage until the server gives a final answer;
//                 every action carries an Idempotency-Key, so a resend after a lost answer is applied once
//   safety        a full-screen message from the organizers; wins over everything else on the page
//   service worker registration (the worker itself is /sw.js)
import { api, esc } from '/assets/common.js';

export const store = (() => {
  try { localStorage.setItem('_t', '1'); return localStorage; } catch (_) { return { getItem: () => null, setItem() {}, removeItem() {} }; }
})();
const jget = (k) => { try { return JSON.parse(store.getItem(k) || 'null'); } catch (_) { return null; } };
const jset = (k, v) => { try { store.setItem(k, JSON.stringify(v)); } catch (_) { /* quota: keep going without */ } };
export const rid = () => {
  const a = new Uint8Array(9);
  (self.crypto || window.crypto).getRandomValues(a);
  return Array.from(a, (b) => 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'[b % 62]).join('').slice(0, 12);
};
export const PRIO = { safety: 0, quest: 1, info: 2 };

// ------------------------------------------------------------------ link status
let wsOpen = false, lastMsg = 0, closedAt = Date.now(), backUntil = 0, lastStateAt = 0, replayed = 0, tracking = false;
const netListeners = [];
export function onNet(cb) { netListeners.push(cb); }       // cb(offline_ms, replayed) when the link comes back
export function heard() { lastMsg = Date.now(); }
// The page started without reaching the server (cached state or the "No signal" screen): show "Offline" at once.
export function offlineBoot() { tracking = true; if (!wsOpen) closedAt = Date.now() - 5000; paint(); }
export function wsState(s) {
  const now = Date.now();
  if (s === 'idle') { tracking = false; wsOpen = false; closedAt = now; paint(); return; }   // no session: nothing to report
  tracking = true;
  if (s === 'open' && !wsOpen) {
    wsOpen = true;
    lastMsg = now;
    const away = closedAt ? now - closedAt : 0;
    if (away > 2500) {
      backUntil = now + 2500;
      const n = replayed; replayed = 0;
      setTimeout(() => netListeners.forEach((f) => { try { f(away, n); } catch (_) {} }), 1500);   // after the outbox had its go
    }
    closedAt = 0;
    flush();
  } else if (s !== 'open' && wsOpen) {
    wsOpen = false;
    closedAt = now;
  }
  paint();
}
export function linkState() {
  const now = Date.now();
  if (!wsOpen) return (navigator.onLine === false || now - closedAt > 4000) ? 'offline' : 'connecting';
  if (now - lastMsg > 3500) return 'weak';
  if (now < backUntil) return 'back';
  return 'online';
}
export const isOffline = () => linkState() === 'offline';
const hhmm = (t) => { const d = new Date(t); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };
const ago = (t) => { const s = Math.max(0, Math.round((Date.now() - t) / 1000)); return s < 90 ? `${s} s` : `${Math.round(s / 60)} min`; };

export function paint() {
  const b = document.getElementById('banner');
  if (!b) return;
  const st = linkState(), n = count();
  const wait = n ? ` · ${n} action${n === 1 ? '' : 's'} waiting to send` : '';
  let cls = '', txt = '';
  if (!tracking && !n) { b.hidden = true; return; }        // no socket asked for yet (join screen): nothing to report
  if (st === 'offline') { cls = 'off'; txt = `Offline. Showing what you had${lastStateAt ? ' at ' + hhmm(lastStateAt) : ''}.${wait}`; }
  else if (st === 'connecting') { cls = 'weak'; txt = `Reconnecting...${wait}`; }
  else if (st === 'weak') { cls = 'weak'; txt = `Weak signal. Last update ${ago(lastMsg)} ago.${wait}`; }
  else if (st === 'back') { cls = 'ok'; txt = 'Back online.'; }
  else if (n) { cls = 'weak'; txt = `Sending${wait.replace(' · ', ' ').replace(' waiting to send', '')}...`; }
  b.className = 'banner ' + cls;
  b.hidden = !txt;
  if (b.textContent !== txt) b.textContent = txt;
}
setInterval(paint, 1000);
window.addEventListener('online', () => { paint(); flush(); });
window.addEventListener('offline', paint);
document.addEventListener('visibilitychange', () => { if (!document.hidden) flush(); });

// ------------------------------------------------------------------ cached state
let saveAt = 0;
export function saveState(sid, st) {
  lastStateAt = Date.now();
  if (!sid || !st || st.type !== 'fan') return;
  if (lastStateAt - saveAt < 2000) return;                   // ~2 KB, at most every 2 s
  saveAt = lastStateAt;
  const { probe, ...keep } = st;
  jset('hs_state_' + sid, { at: lastStateAt, st: keep });
}
export function cachedState(sid) {
  const c = sid ? jget('hs_state_' + sid) : null;
  return c && c.st && c.st.type === 'fan' ? c : null;
}
export function dropState(sid) { if (sid) store.removeItem('hs_state_' + sid); }
// A cached state, with every timer moved on by the time it spent in storage. Offers that ran out are hidden.
export function aged(c) {
  const gone = (Date.now() - c.at) / 1000;
  const st = JSON.parse(JSON.stringify(c.st));
  st.offers = (st.offers || []).map((o) => ({ ...o, seconds_left: o.seconds_left - gone })).filter((o) => o.seconds_left > 0);
  if (st.active) st.active.seconds_left = Math.max(0, st.active.seconds_left - gone);
  lastStateAt = c.at;
  return st;
}
// The last reward stays on the phone through a server restart: it is what the counter staff look at.
export function keepVoucher(st) { if (st && st.last_result) jset('hs_voucher', { r: st.last_result, at: Date.now() }); }
export function voucherHtml() {
  const v = jget('hs_voucher');
  if (!v || !v.r || Date.now() - v.at > 12 * 3600e3) return '';
  return `<div class="voucher"><small>Earned before the app restarted (${hhmm(v.at)})</small><b>${esc(v.r.reward_label)}</b><span>${esc(v.r.quest_title)}</span></div>`;
}
export function saveTastes(t) { jset('hs_tastes', t); }
export function savedTastes() { const t = jget('hs_tastes'); return Array.isArray(t) ? t.slice(0, 2) : []; }

// ------------------------------------------------------------------ outbox
// kind -> [path, method, body] for a session. The server answers each with JSON; 2xx and 4xx are final, the rest retry.
const ROUTES = {
  accept: (sid, d) => [`/api/fan/${sid}/accept/${encodeURIComponent(d.qid)}`, 'POST', undefined],
  tap: (sid, d) => [`/api/fan/${sid}/complete/${encodeURIComponent(d.qid)}`, 'POST', undefined],
  proof: (sid, d) => [`/api/fan/${sid}/proof/${encodeURIComponent(d.qid)}`, 'POST', d.body],
  arrive: (sid, d) => [`/api/fan/${sid}/arrive`, 'POST', { token: d.token }],
};
let obSid = null, items = [], running = null, obTimer = null, obDelay = 2000, onResult = () => {};
const obKey = () => 'hs_outbox_' + obSid;
const obSave = () => { if (obSid) jset(obKey(), items); };
export function useOutbox(sid, cb) {
  if (cb) onResult = cb;
  if (sid === obSid) { flush(); return; }
  obSid = sid;
  items = (sid && jget(obKey())) || [];
  flush();
}
// Adds an action unless the same one (kind + key) is already waiting. expires: ms timestamp after which the server
// would refuse it anyway (the quest timer); it is then dropped and reported as { expired: true }.
export function enqueue(kind, data, { prio = 'quest', expires = 0, key = '' } = {}) {
  const k = key || data.qid || data.token || '';
  const have = items.find((i) => i.kind === kind && i.key === k);
  if (have) return have;
  const it = { op: rid(), kind, key: k, data, prio, at: Date.now(), expires, tries: 0 };
  items.push(it);
  obSave();
  paint();
  flush();
  return it;
}
export const pending = (kind, key) => items.some((i) => i.kind === kind && (key === undefined || i.key === key));
export const count = () => items.length;
export function clearOutbox() { items = []; obSave(); paint(); }
function drop(it) { items = items.filter((i) => i !== it); obSave(); }
function later() { clearTimeout(obTimer); obTimer = setTimeout(flush, obDelay); obDelay = Math.min(15000, obDelay * 1.6); }

// Sends what is waiting, in order. Resolves when the run is over: 'blocked' if it stopped on a network failure (the
// rest waits for the retry timer), 'done' otherwise. A call during a run returns that run.
export function flush() {
  if (running) return running;
  if (!obSid || !items.length) return Promise.resolve('done');
  running = run().finally(() => { running = null; });
  return running;
}
async function run() {
  try {
    items.sort((a, b) => (PRIO[a.prio] ?? 9) - (PRIO[b.prio] ?? 9) || a.at - b.at);   // safety first, then oldest
    for (const it of [...items]) {
      if (!items.includes(it)) continue;
      if (it.expires && Date.now() > it.expires) { drop(it); onResult(it, { ok: false, expired: true, data: {} }); continue; }
      const route = ROUTES[it.kind];
      if (!route) { drop(it); continue; }
      const [path, method, body] = route(obSid, it.data);
      it.tries += 1;
      const r = await api(path, method, body, { headers: { 'Idempotency-Key': it.op }, timeout: it.kind === 'proof' ? 30000 : 12000 });
      if (r.network || r.status >= 500 || r.status === 429) { obSave(); later(); return 'blocked'; }   // keep it and its place in line
      drop(it);
      if (it.tries > 1 || !wsOpen) replayed += 1;
      obDelay = 2000;
      if (r.status === 401) { onResult(it, r); clearOutbox(); return 'done'; }                  // the session is gone
      onResult(it, r);
    }
    return 'done';
  } finally {
    paint();
  }
}

// ------------------------------------------------------------------ safety
let safety = jget('hs_safety') || { on: false, text: '' };
export function onMessage(p) {
  if (!p || typeof p !== 'object') return;
  if (p.type === 'safety') setSafety(p);
  else if (p.type === 'fan' && p.safety) setSafety(p.safety);
}
function setSafety(s) {
  const next = { on: !!s.on, text: String(s.text || '').slice(0, 400) };
  if (next.on === safety.on && next.text === safety.text) return;
  safety = next;
  jset('hs_safety', safety);
  showSafety();
}
export function showSafety() {
  let el = document.getElementById('safety');
  if (!safety.on) { if (el) el.hidden = true; document.body.classList.remove('safety-on'); return; }
  if (!el) {
    el = document.createElement('div');
    el.id = 'safety';
    el.setAttribute('role', 'alertdialog');
    el.setAttribute('aria-live', 'assertive');
    document.body.appendChild(el);
  }
  el.innerHTML = `<div class="safety-box"><small>Safety message from the organizers</small><p>${esc(safety.text || 'Please follow the instructions of the staff.')}</p></div>`;
  el.hidden = false;
  document.body.classList.add('safety-on');
}

// ------------------------------------------------------------------ service worker
export function registerSW() {
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;      // plain http on a LAN: skipped quietly
  navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
  navigator.serviceWorker.ready.then((reg) => {                    // keep a copy of this page for a reload without signal
    if (reg.active && navigator.onLine !== false) reg.active.postMessage({ type: 'keep-page', url: location.href });
  }).catch(() => {});
}
