import { $, $$, esc } from '/assets/common.js';

const BARS = [['steadiness', 'Steady'], ['sharpness', 'Sharp'], ['sound', 'Sound'], ['motion', 'Motion']];
const playing = new Set();       // clip ids currently shown as a video
let last = '';

const n = (v, one, many) => `${v} ${v === 1 ? one : many}`;
const tile = (c, big, rank) => `<article class="tile" data-clip="${esc(c.clip_id)}">
  <div class="shot">
    ${playing.has(c.clip_id) ? `<video src="${esc(c.edit_url)}" controls playsinline preload="metadata"${c.poster_url ? ` poster="${esc(c.poster_url)}"` : ''}></video>`
      : `${c.poster_url ? `<img src="${esc(c.poster_url)}" alt="" loading="lazy">` : '<span class="blank"></span>'}<button class="playbtn" data-play="${esc(c.clip_id)}" data-edit="${esc(c.edit_url)}" data-poster="${esc(c.poster_url || '')}" aria-label="Play the edit by ${esc(c.fan_label)}"><span class="play"></span></button>`}
    <span class="sc" title="Clip score out of 100">${Math.round(c.score * 100)}</span>
  </div>
  <div class="meta">
    <div class="who">${esc(c.fan_label)}${rank ? `<span class="rk">${rank}</span>` : ''}</div>
    <div class="qt">${esc(c.quest_type)}</div>
    <div class="bars">${BARS.map(([k, l]) => `<span>${l}</span><i${(c.bars[k] || 0) < 0.35 ? ' class="lo"' : ''} style="--v:${Math.max(0, Math.min(1, c.bars[k] || 0)).toFixed(2)}" title="${l} ${Math.round((c.bars[k] || 0) * 100)}"></i><em>${Math.round(Math.max(0, Math.min(1, c.bars[k] || 0)) * 100)}</em>`).join('')}</div>
    ${c.position_ambiguous ? '<div class="uncertain">Position in the song is uncertain. This part repeats.</div>' : ''}
  </div>
</article>`;

function setHtml(s) {
  const feat = s.clips.filter((c) => s.featured.includes(c.clip_id));
  const rest = s.clips.filter((c) => !s.featured.includes(c.clip_id));
  const pend = s.received - s.ready;
  return `<section class="set" id="set-${esc(s.set_id)}" data-set="${esc(s.set_id)}">
    <div class="set-head">
      <h2>${esc(s.artist)}</h2>
      ${s.song ? `<div class="song">${esc(s.song)}</div>` : ''}
      <div class="when">${esc(s.stage)}${s.time ? `, ${esc(s.time)}` : ''}</div>
      <div class="count"><b>${s.ready}</b>${s.ready === 1 ? 'edit ready' : 'edits ready'}</div>
      ${pend > 0 ? `<div class="waiting">${n(pend, 'more clip', 'more clips')} still being edited or not usable.</div>` : ''}
    </div>
    ${feat.length ? `<div class="featured">${feat.map((c, i) => tile(c, true, 'Top ' + (i + 1))).join('')}</div>` : `<p class="none-yet">No edits for this set yet.</p>`}
    ${rest.length ? `<h3 class="more-h">More from this set</h3><div class="more">${rest.map((c) => tile(c, false, '')).join('')}</div>` : ''}
  </section>`;
}

function render(p) {
  $('#fest').textContent = p.festival;
  $('#day').textContent = p.day;
  const t = p.totals;
  $('#lede').innerHTML = t.clips_received
    ? `<b>${t.clips_received}</b> ${t.clips_received === 1 ? 'clip' : 'clips'} from <b>${t.fans_filmed}</b> ${t.fans_filmed === 1 ? 'fan' : 'fans'}, and <b>${t.edits_ready}</b> finished ${t.edits_ready === 1 ? 'edit' : 'edits'}.${t.edits_pending ? ` ${t.edits_pending} still rendering.` : ''}`
    : 'Waiting for the first clip.';
  const root = $('#sets');
  if (!t.clips_received) {
    const h = `<div class="empty"><h2>No clips yet</h2><p>When fans film for a quest, their edits appear here, sorted by set and ranked. This page refreshes by itself.</p><div class="ghosts" aria-hidden="true">${[1, 2, 3].map((i) => `<div class="ghost"><div class="gs"></div><div class="gm"><b>Top ${i}</b><i></i><i></i><i></i><i></i></div></div>`).join('')}</div></div>`;
    if (root.__h !== h) { root.__h = h; root.innerHTML = h; }
    return;
  }
  if (root.querySelector('.empty')) root.innerHTML = '';
  const ids = p.sets.map((s) => s.set_id);
  for (const el of $$('.set', root)) if (!ids.includes(el.dataset.set)) el.remove();
  let prev = null;
  for (const s of p.sets) {
    let el = document.getElementById('set-' + s.set_id);
    const html = setHtml(s);
    const busy = el && el.querySelector('video') && !el.querySelector('video').paused && !el.querySelector('video').ended;
    if (!el) {
      const tmp = document.createElement('div');
      tmp.innerHTML = html;
      el = tmp.firstElementChild;
      el.__h = html;
      root.insertBefore(el, prev ? prev.nextSibling : root.firstChild);
    } else if (el.__h !== html && !busy) {
      const tmp = document.createElement('div');
      tmp.innerHTML = html;
      el.replaceWith(tmp.firstElementChild);
      el = document.getElementById('set-' + s.set_id);
      el.__h = html;
    }
    prev = el;
  }
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-play]');
  if (!b) return;
  const id = b.dataset.play, box = b.closest('.shot');
  playing.add(id);
  box.querySelector('img')?.remove();
  b.replaceWith(Object.assign(document.createElement('video'), { src: b.dataset.edit, controls: true, playsInline: true, poster: b.dataset.poster || '' }));
  const v = box.querySelector('video');
  v.addEventListener('ended', () => playing.delete(id));
  v.play().catch(() => {});
});

async function poll() {
  try {
    const r = await fetch('/api/artist/pack', { credentials: 'same-origin' });
    $('#offline').hidden = r.ok;
    if (r.ok) {
      const text = await r.text();
      if (text !== last) { last = text; render(JSON.parse(text)); }
    }
  } catch (_) { $('#offline').hidden = false; }
}
poll();
setInterval(poll, 4000);
