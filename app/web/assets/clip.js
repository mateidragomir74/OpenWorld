// Film quests without burning mobile data: the phone sends a proof (one JPEG frame + size, duration, lastModified,
// name) through the outbox, so it works without signal. The full-quality clip follows "now" or later on Wi-Fi through
// the fan's personal link (/up/<token>), in chunks that resume where they stopped. Server side: app/hd_upload.py.
//
// Fan page wiring (fan.js): attach(sid), choose(file, active), proofResult(item, answer), panel(qid), card(state).
// It asks fan.js to redraw with the 'hs:render' event and to fetch a fresh state with 'hs:refresh'.
import { api, esc } from '/assets/common.js';
import * as net from '/assets/net.js';

export const MAX_BYTES = 500 * 1024 * 1024;
const PHONE_CHUNK = 1024 * 1024;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const supported = () => typeof Blob !== 'undefined' && !!Blob.prototype.slice && typeof fetch === 'function'
  && !!(window.crypto && crypto.getRandomValues) && typeof document.createElement('canvas').toDataURL === 'function';

// ------------------------------------------------------------------ reading a clip in the browser
// One frame as a JPEG (longest side 480 px, under ~110 KB) and the duration. Never rejects: a browser that cannot
// decode the file (HEVC on some Android phones) gives { thumb: null, duration: null } and the proof still goes.
export function readClip(file) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const v = document.createElement('video');
    let done = false;
    const dur = () => (Number.isFinite(v.duration) && v.duration > 0 ? v.duration : null);
    const finish = (thumb) => {
      if (done) return;
      done = true;
      clearTimeout(t);
      const d = dur();
      try { v.removeAttribute('src'); v.load(); } catch (_) {}
      URL.revokeObjectURL(url);
      resolve({ thumb, duration: d });
    };
    const t = setTimeout(() => finish(null), 8000);
    v.muted = true; v.playsInline = true; v.preload = 'auto';
    v.setAttribute('muted', ''); v.setAttribute('playsinline', '');
    v.onloadedmetadata = () => { try { v.currentTime = Math.min(1, (dur() || 2) / 2); } catch (_) { finish(null); } };
    v.onseeked = () => {
      try {
        const k = Math.min(1, 480 / Math.max(v.videoWidth || 1, v.videoHeight || 1));
        const c = document.createElement('canvas');
        c.width = Math.max(1, Math.round((v.videoWidth || 320) * k));
        c.height = Math.max(1, Math.round((v.videoHeight || 240) * k));
        c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
        let q = 0.7, data = c.toDataURL('image/jpeg', q);
        while (data.length > 150000 && q > 0.3) { q -= 0.15; data = c.toDataURL('image/jpeg', q); }
        finish(data.startsWith('data:image/jpeg') ? data.split(',')[1] : null);
      } catch (_) { finish(null); }
    };
    v.onerror = () => finish(null);
    v.src = url;
    try { v.load(); } catch (_) {}
  });
}

// ------------------------------------------------------------------ chunked upload (fan page and /up page)
async function putChunk(tok, clipId, offset, blob, timeout) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), timeout);
  try {
    const r = await fetch(`/api/up/${tok}/${clipId}?offset=${offset}`, {
      method: 'PUT', body: blob, headers: { 'Content-Type': 'application/octet-stream' }, signal: ctl.signal, credentials: 'same-origin',
    });
    let data = {};
    try { data = await r.json(); } catch (_) {}
    return { ok: r.ok, status: r.status, data };
  } catch (_) {
    return { ok: false, status: 0, network: true, data: {} };
  } finally { clearTimeout(t); }
}
const waitOnline = () => new Promise((r) => {
  if (navigator.onLine !== false) return r();
  window.addEventListener('online', function on() { window.removeEventListener('online', on); r(); });
});

// Resolves with the server's final answer ({done:true, quest_completed, ...}). A dropped connection only pauses it:
// it asks the server where to continue and goes on from there. Rejects only on a final refusal (4xx with a reason).
export async function sendFile({ tok, clipId, file, chunk = PHONE_CHUNK, onProgress = () => {}, onWait = () => {}, isCancelled = () => false }) {
  let delay = 1000, offset = null;
  const meta = { size: file.size, type: file.type || 'video/mp4', duration: undefined };
  for (;;) {
    if (isCancelled()) throw { cancelled: true, detail: '' };
    if (offset === null) {
      const s = await api(`/api/up/${tok}/${clipId}/start`, 'POST', meta, { timeout: 20000 });
      if (s.ok && s.data.done) { onProgress(1); return s.data; }
      if (s.ok && s.data.checking) { onWait(true); await sleep(3000); continue; }
      if (s.ok) { offset = s.data.offset; onWait(false); onProgress(offset / file.size); continue; }
      if (!s.network && s.status < 500 && s.status !== 429) throw s.data;
      onWait(true); await waitOnline(); await sleep(delay); delay = Math.min(15000, delay * 1.6);
      continue;
    }
    const end = Math.min(file.size, offset + chunk);
    const r = await putChunk(tok, clipId, offset, file.slice(offset, end), 60000);
    if (r.ok) {
      delay = 1000; onWait(false);
      offset = r.data.offset;
      onProgress(offset / file.size);
      if (r.data.done) return r.data;
      continue;
    }
    if (r.status === 409 && typeof r.data.offset === 'number' && r.data.error === 'wrong_offset') { offset = r.data.offset; continue; }
    if (r.status === 409) { offset = null; continue; }                     // not started (e.g. a restart): ask again
    if (!r.network && r.status < 500 && r.status !== 429) throw r.data;
    onWait(true);
    await waitOnline();
    await sleep(delay);
    delay = Math.min(15000, delay * 1.6);
    offset = null;                                                          // the server says where it stands
  }
}

// ------------------------------------------------------------------ fan page state
let sid = null, hd = {};
const files = {};                                                         // qid -> File, memory only (never stored)
const key = () => 'hs_hd_' + sid;
const save = () => { try { if (sid) net.store.setItem(key(), JSON.stringify(hd)); } catch (_) {} };
const redraw = () => document.dispatchEvent(new Event('hs:render'));
const refresh = () => document.dispatchEvent(new Event('hs:refresh'));
const linkOf = (e) => location.origin + e.url;
const when = (t) => new Date(t * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' });

export function attach(s) {
  if (s === sid) return;
  sid = s;
  try { hd = JSON.parse(net.store.getItem(key()) || '{}') || {}; } catch (_) { hd = {}; }
  for (const e of Object.values(hd)) if (e.phase === 'up' || e.phase === 'reading') e.phase = e.token ? 'ready' : 'error';
}

export async function choose(file, active) {
  if (!active) return;
  const qid = active.quest_id;
  if (file.size > MAX_BYTES) { hd[qid] = { phase: 'error', err: 'That clip is over 500 MB. Film a shorter one.', title: active.title }; redraw(); return; }
  files[qid] = file;
  hd[qid] = { phase: 'reading', title: active.title, name: file.name, size: file.size };
  save(); redraw();
  const { thumb, duration } = await readClip(file);
  const body = { thumb, size: file.size, duration, last_modified: file.lastModified, name: file.name, type: file.type || 'video/mp4' };
  hd[qid].phase = 'queued';
  save(); redraw();
  net.enqueue('proof', { qid, body }, { key: qid, expires: Date.now() + Math.max(0, active.seconds_left) * 1000 });
}

export function proofResult(it, r) {
  const qid = it.data && it.data.qid, e = hd[qid];
  if (!e) return;
  if (r.ok) {
    Object.assign(e, { phase: 'ready', clip_id: r.data.clip_id, token: r.data.token, url: r.data.upload_url, deadline: r.data.deadline,
      completed: !!r.data.quest_completed, err: '' });
    net.store.setItem('hs_uplink', JSON.stringify({ url: r.data.upload_url, deadline: r.data.deadline }));
    save(); redraw();
    if (!e.completed && files[qid] && !net.isOffline()) startUpload(qid);  // the quest needs the clip in time: go now
    return;
  }
  e.phase = 'error';
  e.err = r.expired ? 'The timer ran out before the preview could be sent.' : ((r.data && r.data.detail) || 'The clip was not accepted.');
  save(); redraw();
}

async function startUpload(qid) {
  const e = hd[qid];
  if (!e || !e.token || !files[qid] || e.phase === 'up') return;
  Object.assign(e, { phase: 'up', pct: 0, waiting: false, err: '' });
  redraw();
  const t0 = Date.now();
  const pm = (ok) => document.dispatchEvent(new CustomEvent('hs:pm', { detail: { kind: 'upload_client',
    fields: { clip: String(e.clip_id || '').slice(0, 6) || undefined, client_ms: Date.now() - t0, ok } } }));
  try {
    const res = await sendFile({
      tok: e.token, clipId: e.clip_id, file: files[qid],
      onProgress: (f) => { const p = Math.round(f * 100); if (p !== e.pct) { e.pct = p; redraw(); } },
      onWait: (w) => { if (w !== e.waiting) { e.waiting = w; redraw(); } },
      isCancelled: () => e.phase === 'later',
    });
    Object.assign(e, { phase: 'done', completed: e.completed || !!res.quest_completed });
    delete files[qid];
    pm(true);
  } catch (x) {
    if (x && x.cancelled) e.phase = 'later';
    else pm(false), Object.assign(e, { phase: e.token ? 'ready' : 'error', err: (x && x.detail) || 'The upload stopped. Try again.' });
  }
  save(); redraw(); refresh();
}

const shareBtn = (e) => `<button class="cta ghost" data-hd="share" data-q="${esc(e.qid)}">Share or copy my link</button>`;
const repick = (qid) => `<label class="cta" for="hdfile-${esc(qid)}">Choose the clip again</label>
  <input class="hidden" type="file" id="hdfile-${esc(qid)}" data-hdq="${esc(qid)}" accept="video/*">`;

function body(qid, e, compact) {
  e.qid = qid;
  const err = e.err ? `<div class="err">${esc(e.err)}</div>` : '';
  if (e.phase === 'reading') return `<div class="hd"><h3><span class="spin"></span>Preparing your clip</h3><p>Taking a small preview from the video.</p></div>`;
  if (e.phase === 'queued') return `<div class="hd"><h3>Clip saved</h3><p>${net.isOffline() ? 'No signal: the preview sends by itself when the signal is back. Keep the clip in your gallery.' : 'Sending a small preview...'}</p></div>`;
  if (e.phase === 'up') return `<div class="hd"><h3>Uploading full quality</h3><div class="bar-up"><i style="width:${e.pct || 0}%"></i></div>
    <p>${e.pct || 0}%. ${e.waiting ? 'Waiting for signal: it continues where it stopped.' : 'Keep this screen open.'}</p>
    <button class="cta ghost" data-hd="later" data-q="${esc(qid)}">Finish at home instead</button></div>`;
  if (e.phase === 'error' && !e.token) return `<div class="hd">${err}<button class="cta alt" data-hd="reset" data-q="${esc(qid)}">Try again</button></div>`;
  if (e.phase === 'ready' || e.phase === 'later' || e.phase === 'error') {
    const thumb = e.clip_id ? `<img class="thumb" alt="" src="/api/up/${esc(e.token)}/${esc(e.clip_id)}/thumb">` : '';
    const now = files[e.qid] ? `<button class="cta alt" data-hd="now" data-q="${esc(qid)}">Upload now</button>` : repick(qid);
    const done = e.completed ? '<p><b>Quest done.</b> Your reward counts already.</p>'
      : '<p>The quest finishes when the clip is uploaded before the timer runs out.</p>';
    return `<div class="hd">${thumb}<h3>${compact ? esc(e.title || 'Your clip') : 'Your clip is registered'}</h3>${err}${compact ? '' : done}
      <p>Full quality on Wi-Fi, until ${esc(when(e.deadline))}, with your personal link:</p>
      <span class="link">${esc(linkOf(e))}</span>
      <div class="row2">${now}${shareBtn(e)}</div>
      ${compact ? `<button class="cta ghost" data-hd="hide" data-q="${esc(qid)}">Hide</button>` : ''}</div>`;
  }
  return '';
}
// The film panel of the active quest, replacing the old "uploading" panel. '' when this quest has no clip yet.
export function panel(qid) { const e = hd[qid]; return e && e.phase !== 'done' ? body(qid, e, false) : ''; }
// Clips of other quests that still wait for their full-quality upload, shown above the page.
export function card(st) {
  const act = st && st.active && st.active.quest_id;
  return Object.entries(hd).filter(([q, e]) => q !== act && e.token && !e.hidden && (e.phase === 'ready' || e.phase === 'later' || e.phase === 'up')
    && Date.now() / 1000 < e.deadline).map(([q, e]) => body(q, e, true)).join('');
}

document.addEventListener('click', async (ev) => {
  const b = ev.target.closest('[data-hd]');
  if (!b) return;
  const qid = b.dataset.q, e = hd[qid];
  if (!e) return;
  if (b.dataset.hd === 'now') startUpload(qid);
  if (b.dataset.hd === 'later') { e.phase = 'later'; save(); redraw(); }      // the running upload stops before its next chunk
  if (b.dataset.hd === 'reset') { delete hd[qid]; save(); redraw(); }
  if (b.dataset.hd === 'hide') { e.hidden = true; save(); redraw(); }
  if (b.dataset.hd === 'share') {
    const url = linkOf(e);
    try { if (navigator.share) { await navigator.share({ title: 'My festival clip upload link', url }); return; } } catch (x) { if (x && x.name === 'AbortError') return; }
    try { await navigator.clipboard.writeText(url); b.textContent = 'Link copied'; } catch (_) { b.textContent = 'Long-press the link to copy it'; }
  }
});
document.addEventListener('change', (ev) => {
  const q = ev.target && ev.target.dataset && ev.target.dataset.hdq;
  if (!q || !ev.target.files.length || !hd[q]) return;
  files[q] = ev.target.files[0];
  ev.target.value = '';
  startUpload(q);
});
