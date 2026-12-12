// /social: the social team's page. Polls GET /api/social/state every 2 s. Every write goes to /api/social/*.
// Cards are patched one by one and never while you type in them or watch a video in them.
import { $, esc, fmt, patch } from '/assets/common.js';

const REASONS = { below_threshold: 'Too shaky or dark', no_artist: 'No artist matched', needs_check: 'Needs a check', no_consent: 'No permission to post' };
const SKIPS = { no_track: 'Skipped: no matched song for clean sound', clip_too_short: 'Skipped: the clip is too short for this length', disabled: 'Skipped: template switched off' };
const WHY = { best: 'Best so far', testing: 'Testing it' };
const SOURCE = { local: 'Local estimate', opusclip: 'OpusClip' };
const openMore = new Set();      // clip ids whose "Show all variants" is open
const playing = new Set();       // "clip|template" shown as a player
let state = null;
let busy = false;

const api = async (url, body) => {
  const r = await fetch(url, { method: body === undefined ? 'GET' : 'POST', headers: body === undefined ? {} : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body), credentials: 'same-origin' });
  let data = null;
  try { data = await r.json(); } catch (_) { /* not JSON */ }
  return { ok: r.ok, status: r.status, data };
};

function say(text, bad = false) {
  const s = $('#status');
  s.textContent = text || '';
  s.classList.toggle('err', !!bad);
}

// ---------- templates ----------
function templatesHtml(s) {
  const rows = [...s.templates].sort((a, b) => b.mean - a.mean);
  if (!rows.length) return '<p class="empty">No templates in social.json.</p>';
  return rows.map((t) => `<div class="tpl ${t.enabled ? '' : 'off'}">
    <button class="switch" role="switch" aria-checked="${t.enabled}" data-tpl="${esc(t.id)}" aria-label="${esc(t.name)} ${t.enabled ? 'on' : 'off'}"><span class="knob"></span></button>
    <div class="nm">${esc(t.name)}</div>
    <div class="ds">${esc(t.description)}</div>
    <div class="bar" title="Average ${Math.round(t.mean)} out of 99"><i style="--v:${Math.max(0, Math.min(1, t.mean / 99)).toFixed(3)}"></i></div>
    <div class="mean">${Math.round(t.mean)}${t.n_sim > 0 ? '<span class="chip sim" title="Includes simulated views">SIM</span>' : ''}</div>
    <div class="posts">${t.posts} ${t.posts === 1 ? 'post' : 'posts'}</div>
  </div>`).join('');
}

// ---------- clips ----------
function stateWord(v) {
  if (v.status === 'queued') return '<span class="state-word">Queued</span>';
  if (v.status === 'rendering') return '<span class="state-word">Rendering...</span>';
  if (v.status === 'skipped') return `<span class="state-word">${esc(SKIPS[v.reason] || 'Skipped')}</span>`;
  if (v.status === 'failed') return `<span class="state-word failed">Failed${v.reason ? ` (${esc(v.reason)})` : ''}</span>`;
  return '';
}

function variantHtml(c, v) {
  const key = `${c.clip_id}|${v.template_id}`;
  const ready = v.status === 'ready';
  const player = !ready ? '' : playing.has(key)
    ? `<video class="player" src="${esc(v.url)}" controls playsinline preload="metadata" autoplay></video>`
    : `<button class="btn" data-play="${esc(key)}">Play</button>`;
  const obs = !ready ? stateWord(v) : `<div class="obs">
      <label><input type="checkbox" data-posted="${esc(key)}" ${v.posted ? 'checked' : ''}>Posted</label>
      <span class="views"><span class="vl">Views after 24h</span><input type="number" min="0" max="1000000000" step="1" inputmode="numeric" data-views="${esc(key)}"
        value="${v.views == null ? '' : v.views}" aria-label="Views after 24 hours for ${esc(v.template_name)}">${v.sim ? '<span class="chip sim">SIM</span>' : ''}</span>
    </div>`;
  return `<div class="var ${v.recommended ? 'rec' : ''}">
    <div class="var-head"><span class="tn">${esc(v.template_name)}</span>${v.recommended ? `<span class="reason ${v.why}">${WHY[v.why]}</span>` : ''}</div>
    ${player}
    ${ready ? `<div class="note">Note <b>${v.note ?? '--'}</b> <span>${esc(SOURCE[v.note_source] || 'Local estimate')}</span></div>` : ''}
    ${obs}
  </div>`;
}

function clipHtml(c) {
  const recs = c.variants.filter((v) => v.recommended).sort((a, b) => (a.why === 'best' ? -1 : 1) - (b.why === 'best' ? -1 : 1));
  const rest = c.variants.filter((v) => !v.recommended);
  const pending = c.variants.filter((v) => v.status === 'queued' || v.status === 'rendering').length;
  let body = '';
  if (!c.eligible) {
    body = `<div class="why-not">Not in the pack: <b>${esc(REASONS[c.reason] || (c.status === 'ready' ? 'Not selected' : 'Still being checked'))}</b>.
      The fan still got their own edit.</div>`;
  } else {
    body = `${recs.length ? `<div class="vars">${recs.map((v) => variantHtml(c, v)).join('')}</div>` : '<p class="empty">The first edits are still rendering.</p>'}
      ${rest.length ? `<details class="more" data-more="${esc(c.clip_id)}" ${openMore.has(c.clip_id) ? 'open' : ''}>
        <summary>Show all variants (${rest.length} more${pending ? `, ${pending} still rendering` : ''})</summary>
        <div class="vars">${rest.map((v) => variantHtml(c, v)).join('')}</div></details>` : ''}`;
  }
  return `<div class="poster">${c.poster_url ? `<img src="${esc(c.poster_url)}" alt="" loading="lazy">` : ''}</div>
    <div class="clip-body">
      <div class="clip-head">
        <h3>${esc(c.artist || 'Unknown artist')}${c.song ? ` <small>&middot; ${esc(c.song)}</small>` : ''}</h3>
        ${c.eligible ? `<button class="btn leave" data-leave="${esc(c.clip_id)}" aria-pressed="${c.excluded}">${c.excluded ? 'Left out (undo)' : 'Leave out'}</button>` : ''}
      </div>
      <div class="clip-meta">${esc(c.fan_label)} &middot; clip score <b>${Math.round(c.score * 100)}</b>${c.excluded ? ' &middot; not in the pack' : ''}</div>
    </div>
    <div class="clip-main">${body}</div>`;
}

function busyCard(el) {
  if (!el) return false;
  if (el.contains(document.activeElement) && document.activeElement !== document.body) return true;
  return [...el.querySelectorAll('video')].some((v) => !v.paused && !v.ended);
}

function renderClips(s) {
  const box = $('#clips');
  const order = [...s.clips.filter((c) => c.eligible), ...s.clips.filter((c) => !c.eligible)];
  if (!order.length) { patch(box, '<p class="empty">No clips yet. Clips appear here once a fan uploads one and ticks "The festival may post my clip".</p>'); return; }
  if (box.querySelector('.empty')) { box.innerHTML = ''; box.__h = null; }
  const keep = new Set(order.map((c) => c.clip_id));
  for (const el of [...box.children]) if (!keep.has(el.dataset.clip)) el.remove();
  let prev = null;
  for (const c of order) {
    let el = box.querySelector(`[data-clip="${CSS.escape(c.clip_id)}"]`);
    if (!el) { el = document.createElement('article'); el.dataset.clip = c.clip_id; }
    el.className = `clip${c.eligible ? '' : ' ineligible'}${c.excluded ? ' out' : ''}`;
    if (!busyCard(el)) patch(el, clipHtml(c));
    const want = prev ? prev.nextSibling : box.firstChild;
    if (want !== el) box.insertBefore(el, want);
    prev = el;
  }
}

// ---------- page ----------
function render(s) {
  state = s;
  $('#festival').textContent = s.festival || 'Festival';
  $('#scorer').textContent = SOURCE[s.scorer] || 'Local estimate';
  $('#sim-banner').hidden = !s.sim_active;
  $('#clear-sim').hidden = !s.sim_active;
  const pr = $('#problems');
  pr.hidden = !s.problems.length;
  patch(pr, s.problems.length ? `<h2>Problems in social.json (these entries were left out)</h2><ul>${s.problems.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>` : '');
  patch($('#templates'), templatesHtml(s));
  renderClips(s);
  patch($('#quests'), s.quests.length ? s.quests.map((q) => `<li><b>${esc(q.title)}</b><p>${esc(q.body)}</p><small>${esc(q.where || q.set_id || q.zone_id || '')}</small></li>`).join('')
    : '<li class="empty">No filming quests in social.json.</li>');
}

async function refresh() {
  try {
    const r = await api('/api/social/state');
    if (r.status === 401) { say('Open this page from the organizer link (it needs the organizer token).', true); return; }
    $('#offline').hidden = r.ok;
    if (r.ok) render(r.data);
  } catch (_) {
    $('#offline').hidden = false;
  }
}

async function act(fn) {
  if (busy) return;
  busy = true;
  try { await fn(); } finally { busy = false; }
  await refresh();
}

const variantOf = (key) => {
  const [cid, tid] = key.split('|');
  const c = state && state.clips.find((x) => x.clip_id === cid);
  return { cid, tid, v: c && c.variants.find((x) => x.template_id === tid) };
};

async function saveObs(key, posted, viewsText, input) {
  const { cid, tid } = variantOf(key);
  let views = null;
  if (viewsText !== '' && viewsText != null) {
    if (!/^\d+$/.test(String(viewsText).trim())) { input && input.classList.add('bad'); say('Views must be a whole number, for example 12000.', true); return; }
    views = Number(String(viewsText).trim());
    posted = true;                                  // typed views means it was posted
  }
  const r = await api('/api/social/views', { clip_id: cid, template_id: tid, posted, views: posted ? views : null });
  if (!r.ok) { input && input.classList.add('bad'); say((r.data && r.data.detail) || 'Could not save.', true); return; }
  input && input.classList.remove('bad');
  say(posted ? (views == null ? 'Marked as posted.' : `Saved ${fmt(views)} views.`) : 'Unmarked.');
}

document.addEventListener('click', (e) => {
  const sw = e.target.closest('[data-tpl]');
  if (sw) {
    const on = sw.getAttribute('aria-checked') !== 'true';
    act(async () => { const r = await api(`/api/social/template/${encodeURIComponent(sw.dataset.tpl)}`, { enabled: on }); say(r.ok ? '' : 'Could not change the template.', !r.ok); });
    return;
  }
  const lv = e.target.closest('[data-leave]');
  if (lv) {
    const out = lv.getAttribute('aria-pressed') !== 'true';
    act(async () => { const r = await api(`/api/social/clip/${encodeURIComponent(lv.dataset.leave)}`, { excluded: out }); say(r.ok ? (out ? 'Left out of the pack.' : 'Back in the pack.') : 'Could not change the clip.', !r.ok); });
    return;
  }
  const pl = e.target.closest('[data-play]');
  if (pl) {
    playing.add(pl.dataset.play);
    const card = pl.closest('.clip');
    const c = state.clips.find((x) => x.clip_id === card.dataset.clip);
    card.__h = null;
    patch(card, clipHtml(c));
  }
});

document.addEventListener('change', (e) => {
  const t = e.target;
  if (t.dataset.posted) {
    const box = t.closest('.var').querySelector('[data-views]');
    const views = t.checked && box ? box.value : '';
    act(() => saveObs(t.dataset.posted, t.checked, views, box));
  } else if (t.dataset.views) {
    act(() => saveObs(t.dataset.views, true, t.value, t));
    t.blur();
  }
});

document.addEventListener('toggle', (e) => {
  const d = e.target;
  if (d.dataset && d.dataset.more) { if (d.open) openMore.add(d.dataset.more); else openMore.delete(d.dataset.more); }
}, true);

$('#simulate').addEventListener('click', () => act(async () => {
  const r = await api('/api/social/simulate', {});
  say(r.ok ? (r.data.added ? `Simulated 24 hours: ${r.data.added} new view counts.` : 'Nothing new to simulate: every recommended edit already has views.') : 'Simulation failed.', !r.ok);
}));
$('#clear-sim').addEventListener('click', () => act(async () => {
  const r = await api('/api/social/clear_sim', {});
  say(r.ok ? `Removed ${r.data.removed} simulated view counts.` : 'Could not clear.', !r.ok);
}));
$('#pack').addEventListener('click', async (e) => {
  e.preventDefault();
  say('Building the pack...');
  const r = await fetch('/api/social/pack.zip', { credentials: 'same-origin' });
  if (!r.ok) {
    let d = null;
    try { d = await r.json(); } catch (_) { /* not JSON */ }
    say((d && d.detail) || 'Could not build the pack.', true);
    return;
  }
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement('a');
  a.href = url; a.download = 'Day-1.zip';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  say('Pack downloaded.');
});

refresh();
setInterval(refresh, 2000);
