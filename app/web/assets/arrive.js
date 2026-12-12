// Opened by the signed QR code at a destination (/fan/arrive?t=<token>). Puts the code in this phone's outbox, waits
// for the server's answer and then: confirmed -> back to the fan page; refused -> the reason, with a way back;
// no signal -> "saved, it sends when you have signal" and back to the fan page, whose outbox sends it later.
// Works offline through the service worker. The code is checked on the server (app/arrive.py); this page shows no quest.
import { esc } from '/assets/common.js';
import * as net from '/assets/net.js';

const view = document.getElementById('view');
const t = new URLSearchParams(location.search).get('t') || '';
const sid = net.store.getItem('hs_sid');
const j = net.store.getItem('hs_j');
const back = j ? '/fan?j=' + encodeURIComponent(j) : '/fan';
const go = () => location.replace(back);
const say = (h, p, btn) => {
  view.innerHTML = `<h1 class="poster">${h}</h1><p class="lead">${esc(p)}</p>`
    + (btn ? `<div class="dock"><a class="cta alt" href="${esc(back)}">Back to your quest</a></div>` : '');
};

async function send() {
  const key = t.slice(-24);
  let answered = false;
  net.useOutbox(sid, (it, r) => {
    if (it.kind !== 'arrive' || it.key !== key) return;       // other waiting actions: the fan page refreshes on open
    answered = true;
    if (r.ok) { say('You<br>arrived', 'Confirmed. Taking you back to your quest...'); setTimeout(go, 500); }
    else if (r.expired) say('Too<br>late', 'The timer ran out before the signal came back.', true);
    else if (r.status === 401) say('Join<br>again', 'Your session ended. Open the festival page again.', true);
    else say('Not<br>accepted', (r.data && r.data.detail) || 'This code was not accepted.', true);
  });
  say('One<br>moment', 'Sending your arrival...');
  const c = net.cachedState(sid);
  const left = c && c.st.active ? c.st.active.seconds_left - (Date.now() - c.at) / 1000 : 0;
  net.enqueue('arrive', { token: t }, { key, expires: left > 0 ? Date.now() + left * 1000 : 0 });
  // A run that was already going when the code was added may end before reaching it: go again until it is answered
  // or a run stops on a network failure.
  for (let i = 0; i < 4 && !answered; i++) {
    const res = await net.flush();
    if (answered || res === 'blocked' || !net.pending('arrive', key)) break;
  }
  if (!answered && net.pending('arrive', key)) {
    say('Saved', 'Saved on your phone. It sends by itself when you have signal.');
    setTimeout(go, 1800);
  }
}

if (!/^[A-Za-z0-9_-]{8,300}\.[A-Za-z0-9_-]{16,40}$/.test(t)) {
  say('Code<br>not valid', 'Scan the code at the counter again.', !!j);
} else if (!sid) {
  say('Join<br>first', 'Open the festival page first: scan the QR code on the big screen, then scan this one again.');
} else {
  send();
}
