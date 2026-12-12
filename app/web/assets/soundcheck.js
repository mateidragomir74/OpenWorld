import { $, esc, api } from '/assets/common.js';

const player = $('#player');
let tracks = [], current = null, shown = null, failed = '';

function paint() {
  $('#tracks').innerHTML = tracks.map((t) => {
    const on = current === t.stem;
    return `<button class="trk" data-id="${esc(t.id)}" aria-pressed="${on}" ${t.available ? '' : 'disabled'}>
      <span class="ico" aria-hidden="true">${on ? '||' : '&#9654;'}</span>
      <span class="txt"><span class="a">${esc(t.artist)}</span><br><span class="t">${esc(t.title)} &middot; ${esc(t.stem)}${t.available ? '' : ' (file missing)'}</span></span>
      <span class="st">${on ? 'Playing' : 'Play'}</span></button>`;
  }).join('');
  const now = $('#now'), t = tracks.find((x) => x.stem === current);
  now.className = 'now' + (failed ? ' bad' : t ? ' on' : '');
  now.textContent = failed || (t ? `Playing "${t.title}" by ${t.artist}. Turn it up and point the phones at the speaker.` : 'Nothing playing.');
}

// report only changes: the server keeps "what is playing" for the upload log
function report(event, stem) {
  if (!stem) return;
  api('/api/soundcheck/event', 'POST', { event, track: stem });
}
function stopped() {
  if (current) { report('stop', current); current = null; paint(); }
}

player.addEventListener('playing', () => {
  const t = tracks.find((x) => x.id === shown);
  if (t && current !== t.stem) { current = t.stem; failed = ''; report('play', t.stem); paint(); }
});
player.addEventListener('pause', stopped);
player.addEventListener('error', () => { failed = 'The audio could not be played. Check the file in data/tracks.'; current = null; paint(); });
window.addEventListener('pagehide', () => {
  if (current) navigator.sendBeacon('/api/soundcheck/event', new Blob([JSON.stringify({ event: 'stop', track: current })], { type: 'application/json' }));
});

$('#tracks').addEventListener('click', (e) => {
  const b = e.target.closest('.trk');
  if (!b) return;
  const t = tracks.find((x) => x.id === b.dataset.id);
  if (current === t.stem) { player.pause(); return; }
  if (current) { report('stop', current); current = null; }     // switching tracks: close the old one first
  shown = t.id; failed = '';
  player.src = `/api/soundcheck/audio/${encodeURIComponent(t.id)}`;
  player.play().catch(() => { failed = 'The browser blocked playback. Click the button again.'; paint(); });
  paint();
});

const r = await api('/api/soundcheck/tracks', 'GET');
if (r.ok) { tracks = r.data.tracks; $('#off').hidden = !!r.data.enabled; }
else $('#now').textContent = 'Could not load the track list. Open this page from the organizer link.';
paint();
