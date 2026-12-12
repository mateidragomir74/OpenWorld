// The fan's personal upload page (/up/<token>): the clips they filmed at the festival, waiting for the full-quality
// file. Pick the clip from the gallery; the server matches it (size + lastModified, else duration) and the upload goes in
// chunks that resume after a dropped connection. No session or join token needed: the link itself is the key.
import { api, esc, patch } from '/assets/common.js';
import { readClip, sendFile } from '/assets/clip.js';

const tok = (location.pathname.match(/^\/up\/([A-Za-z0-9_-]{8,64})$/) || [])[1] || '';
let data = null, busy = null, note = '', choosing = null;      // busy: {clip_id, pct, waiting}; choosing: candidate ids
const view = document.getElementById('view');
const when = (t) => new Date(t * 1000).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' });
const mb = (b) => (b / 1048576).toFixed(b > 104857600 ? 0 : 1) + ' MB';

const STATUS = {
  awaiting: 'Waiting for the full-quality file', uploading: 'Partly uploaded: pick the clip to continue', checking: 'Checking your clip...',
  received: 'Clip received', editing: 'Making your edit...', ready: 'Your edit is ready', failed: 'No edit this time, your clip is kept',
};

function card(c) {
  const up = busy && busy.clip_id === c.clip_id;
  const pick = c.open && !busy ? `<label class="cta alt" for="f-${esc(c.clip_id)}">${c.uploaded ? 'Continue with this clip' : 'Choose this clip'}</label>
    <input class="hidden" type="file" accept="video/*" id="f-${esc(c.clip_id)}" data-clip="${esc(c.clip_id)}">` : '';
  const prog = up ? `<div class="bar-up"><i style="width:${busy.pct}%"></i></div><p>${busy.pct}%. ${busy.waiting ? 'Waiting for the connection: it continues where it stopped.' : 'Keep this page open.'}</p>`
    : (c.open && c.uploaded && c.upload_size ? `<p>${mb(c.uploaded)} of ${mb(c.upload_size)} already on the server.</p>` : '');
  const links = [c.edit_url && `<a class="cta pink" href="${esc(c.edit_url)}">Watch the edit</a>`,
    c.original_url && `<a class="cta alt" href="${esc(c.original_url)}" download>Download full quality</a>`].filter(Boolean).join('');
  const hl = choosing && choosing.includes(c.clip_id) ? ' style="outline:4px solid var(--sun)"' : '';
  return `<div class="hd"${hl}>${c.thumb_url ? `<img class="thumb" alt="" src="${esc(c.thumb_url)}">` : ''}
    <h3>${esc(c.quest_title)}</h3>
    <p>${esc(STATUS[c.status] || c.status)}${c.message ? '. ' + esc(c.message) : ''}</p>
    <p class="fine">Filmed ${esc(when(c.created))}${c.duration ? `, ${Math.round(c.duration)} s` : ''}${c.name ? `, ${esc(c.name)}` : ''}, ${mb(c.size)}.
      ${c.open ? `Upload until ${esc(when(c.deadline))}.` : c.status === 'awaiting' || c.status === 'uploading' ? 'The upload window has closed.' : ''}</p>
    ${prog}<div class="row2">${pick}${links}</div></div>`;
}

function render() {
  if (!data) return;
  const open = data.clips.filter((c) => c.open);
  const general = open.length && !busy ? `<label class="cta" for="f-any">Choose the clip from your gallery</label>
    <input class="hidden" type="file" accept="video/*" id="f-any" data-clip="">
    <p class="fine">On Wi-Fi is best. Pick the original from your gallery; it is matched to the right quest by itself.</p>` : '';
  patch(view, `<h1 class="poster mid">Your festival clips</h1>
    ${note ? `<div class="toast">${esc(note)}</div>` : ''}
    ${general}
    ${data.clips.map(card).join('') || '<p class="lead">No clips on this link.</p>'}`);
}

async function load() {
  const r = await api(`/api/up/${tok}`, 'GET');
  if (r.ok) { data = r.data; render(); }
  else if (!data) patch(view, r.network ? '<h1 class="poster">No<br>signal</h1><p class="lead">Open this link again when you are online.</p>'
    : '<h1 class="poster">Link<br>not valid</h1><p class="lead">Check that you opened the whole link.</p>');
  const live = data && data.clips.some((c) => ['checking', 'received', 'editing'].includes(c.status) && !c.edit_url && c.status !== 'failed');
  setTimeout(load, busy ? 8000 : live ? 4000 : 20000);
}

async function upload(file, clipId) {
  note = '';
  if (data && file.size > data.max_bytes) { note = `That file is over ${mb(data.max_bytes)}.`; render(); return; }
  if (!clipId) {
    const { duration } = await readClip(file);
    const m = await api(`/api/up/${tok}/match`, 'POST', { size: file.size, last_modified: file.lastModified, duration, type: file.type || 'video/mp4', name: file.name });
    if (!m.ok) {
      choosing = (m.data && m.data.candidates) || null;
      note = m.network ? 'No connection right now. Try again in a moment.' : (m.data.detail || 'We could not match that file.');
      render(); return;
    }
    clipId = m.data.clip_id;
  }
  choosing = null;
  busy = { clip_id: clipId, pct: 0, waiting: false };
  render();
  try {
    const res = await sendFile({
      tok, clipId, file, chunk: (data && data.chunk) || 4 * 1048576,
      onProgress: (f) => { busy.pct = Math.round(f * 100); render(); },
      onWait: (w) => { busy.waiting = w; render(); },
    });
    note = res.quest_completed ? 'Uploaded. Thank you!' : 'Uploaded. It goes to the artist pack.';
  } catch (x) {
    note = (x && x.detail) || 'The upload was refused.';
  }
  busy = null;
  render();
  const r = await api(`/api/up/${tok}`, 'GET');
  if (r.ok) { data = r.data; render(); }
}

document.addEventListener('change', (e) => {
  const t = e.target;
  if (!t || t.dataset.clip === undefined || !t.files || !t.files.length) return;
  const f = t.files[0];
  t.value = '';
  upload(f, t.dataset.clip || null);
});
const banner = document.getElementById('upbanner');
const net = () => { banner.hidden = navigator.onLine !== false; banner.className = 'banner off'; banner.textContent = 'Offline. The upload continues when the connection is back.'; };
window.addEventListener('online', net);
window.addEventListener('offline', net);
if (tok) load(); else patch(view, '<h1 class="poster">Link<br>not valid</h1>');
