// "Safety mode" on the organizer screen: one text field, one switch. When on, every fan phone shows the message
// full screen, above the quests. It changes nothing about quests. Talks to GET/POST /api/safety (organizer cookie).
import { api, esc } from '/assets/common.js';

const css = `
#sf-btn { position: fixed; right: 18px; bottom: 18px; z-index: 900; border: 3px solid #fff; border-radius: 999px; background: #b00020; color: #fff;
  font: 800 15px system-ui, sans-serif; padding: 10px 18px; cursor: pointer; box-shadow: 0 6px 18px rgba(0,0,0,.35); }
#sf-btn.on { animation: sfpulse 1.2s ease-in-out infinite; }
@keyframes sfpulse { 50% { box-shadow: 0 0 0 10px rgba(176,0,32,.35); } }
#sf-card { position: fixed; right: 18px; bottom: 74px; z-index: 900; width: min(380px, calc(100vw - 36px)); background: #160008; color: #fff;
  border: 3px solid #b00020; border-radius: 16px; padding: 14px; font: 500 14px/1.4 system-ui, sans-serif; box-shadow: 0 10px 30px rgba(0,0,0,.5); }
#sf-card[hidden] { display: none; }
#sf-card h3 { margin: 0 0 6px; font-size: 16px; }
#sf-card p { margin: 0 0 8px; opacity: .85; }
#sf-card textarea { width: 100%; box-sizing: border-box; min-height: 84px; border-radius: 10px; border: 2px solid #555; background: #fff; color: #000;
  font: 600 15px/1.35 system-ui, sans-serif; padding: 8px; resize: vertical; }
#sf-card .row { display: flex; gap: 8px; margin-top: 10px; }
#sf-card button { flex: 1; border: 0; border-radius: 10px; padding: 10px; font: 800 14px system-ui, sans-serif; cursor: pointer; }
#sf-send { background: #b00020; color: #fff; }
#sf-stop { background: #fff; color: #160008; }
#sf-card .st { margin-top: 8px; font-weight: 700; }
#sf-card .er { color: #ff8a9a; font-weight: 700; margin-top: 6px; }
#sf-bar { position: fixed; top: 0; left: 0; right: 0; z-index: 899; background: #b00020; color: #fff; text-align: center; font: 800 14px system-ui, sans-serif; padding: 6px; }
#sf-bar[hidden] { display: none; }`;
document.head.insertAdjacentHTML('beforeend', `<style>${css}</style>`);
document.body.insertAdjacentHTML('beforeend', `
<div id="sf-bar" hidden></div>
<button id="sf-btn" type="button" aria-expanded="false" aria-controls="sf-card">Safety mode</button>
<section id="sf-card" hidden aria-label="Safety message to all fan phones">
  <h3>Safety message</h3>
  <p>Shown full screen on every fan phone, above the quests, until you stop it. Quests are not changed.</p>
  <textarea id="sf-text" maxlength="280" placeholder="e.g. Main Stage front is closed. Move to the left exits, follow the staff."></textarea>
  <div class="row"><button id="sf-send" type="button">Send to all phones</button><button id="sf-stop" type="button">Stop</button></div>
  <div class="st" id="sf-st"></div><div class="er" id="sf-er" hidden></div>
</section>`);

const $ = (s) => document.querySelector(s);
let state = { on: false, text: '' };
function paint() {
  $('#sf-btn').classList.toggle('on', state.on);
  $('#sf-btn').textContent = state.on ? 'Safety mode ON' : 'Safety mode';
  $('#sf-bar').hidden = !state.on;
  $('#sf-bar').innerHTML = state.on ? `Safety message on all fan phones: ${esc(state.text)}` : '';
  $('#sf-st').textContent = state.on ? `On since ${new Date(state.since * 1000).toLocaleTimeString()}.` : 'Off.';
  $('#sf-stop').disabled = !state.on;
}
async function load() {
  const r = await api('/api/safety', 'GET');
  if (r.ok) { state = r.data; if (state.on && !$('#sf-text').value) $('#sf-text').value = state.text; paint(); }
}
async function set(on) {
  $('#sf-er').hidden = true;
  const r = await api('/api/safety', 'POST', { on, text: $('#sf-text').value });
  if (r.ok) { state = r.data; paint(); return; }
  $('#sf-er').textContent = r.network ? 'No connection to the server.' : (r.data.detail || 'Could not change the safety message.');
  $('#sf-er').hidden = false;
}
$('#sf-btn').addEventListener('click', () => {
  const card = $('#sf-card');
  card.hidden = !card.hidden;
  $('#sf-btn').setAttribute('aria-expanded', String(!card.hidden));
  if (!card.hidden) $('#sf-text').focus();
});
$('#sf-send').addEventListener('click', () => set(true));
$('#sf-stop').addEventListener('click', () => set(false));
load();
setInterval(load, 5000);
