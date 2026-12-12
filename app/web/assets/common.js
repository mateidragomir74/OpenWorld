// Shared helpers for organizer and fan pages. No dependencies.
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const fmt = (n) => Math.round(Number(n) || 0).toLocaleString('en-US');
export const pct = (f) => Math.round((Number(f) || 0) * 100) + '%';
export const mmss = (s) => {
  s = Math.max(0, Math.ceil(s));
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
};

// "SIM" = simulated number, "CAM" = measured by the camera. Same marks everywhere.
export const chip = (kind) =>
  kind === 'cam'
    ? '<span class="chip cam" title="Measured by the live camera">CAM</span>'
    : '<span class="chip sim" title="Simulated number, not measured">SIM</span>';

// Set innerHTML only when it changed, so focus, hover and CSS animations survive the 1 s refresh.
export function patch(el, html) {
  if (el && el.__h !== html) { el.__h = html; el.innerHTML = html; }
}

// WebSocket with automatic reconnect (backoff) and stale detection.
// stop() and a 4401 close are final: no timer, interval or visibility handler may reopen the socket afterwards.
// Reconnect delays get +-30% jitter so a crowd of phones does not retry in lockstep; after 5 failures in a row the
// ceiling grows from 5 s to 15 s. While the browser says it is offline nothing is retried; 'online' retries at once.
export function connect(path, onMsg, onState) {
  let ws, delay = 400, last = 0, stopped = false, timer, fails = 0;
  const open = () => {
    if (stopped) return;
    clearTimeout(timer);
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}${path}`);
    ws.onopen = () => { delay = 400; fails = 0; last = Date.now(); onState && onState('open'); };
    ws.onmessage = (e) => { last = Date.now(); try { onMsg(JSON.parse(e.data)); } catch (err) { console.error(err); } };
    ws.onclose = (e) => {
      if (e.code === 4401) stop();
      onState && onState('closed', e.code);
      if (stopped) return;
      fails += 1;
      if (navigator.onLine === false) return;                     // the 'online' event reopens it
      timer = setTimeout(open, delay * (0.7 + Math.random() * 0.6));
      delay = Math.min(fails > 5 ? 15000 : 5000, delay * 1.6);
    };
    ws.onerror = () => { try { ws.close(); } catch (_) {} };
  };
  const stale = setInterval(() => { if (ws && ws.readyState === 1 && Date.now() - last > 7000) { try { ws.close(); } catch (_) {} } }, 2000);
  const onVisible = () => {
    if (!stopped && !document.hidden && (!ws || ws.readyState > 1)) { clearTimeout(timer); delay = 400; open(); }
  };
  const onOnline = () => { if (!stopped && (!ws || ws.readyState > 1)) { delay = 400; open(); } };
  const onOffline = () => { clearTimeout(timer); };
  function stop() {
    stopped = true;
    clearTimeout(timer);
    clearInterval(stale);
    document.removeEventListener('visibilitychange', onVisible);
    window.removeEventListener('online', onOnline);
    window.removeEventListener('offline', onOffline);
    try { ws.close(); } catch (_) {}
  }
  open();
  document.addEventListener('visibilitychange', onVisible);
  window.addEventListener('online', onOnline);
  window.addEventListener('offline', onOffline);
  return { stop };
}

// Never throws. A network failure or a timeout comes back as { ok: false, status: 0, network: true, data: {} },
// so callers that check r.ok keep working and nothing is left half-done (busy flags, empty pages).
export async function api(path, method = 'POST', body, opts = {}) {
  const ctl = typeof AbortController === 'function' ? new AbortController() : null;
  const t = ctl ? setTimeout(() => ctl.abort(), opts.timeout || 10000) : null;
  try {
    const r = await fetch(path, {
      method,
      headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...(opts.headers || {}) },
      body: body ? JSON.stringify(body) : undefined,
      credentials: 'same-origin',
      signal: ctl ? ctl.signal : undefined,
    });
    let data = {};
    try { data = await r.json(); } catch (_) {}
    return { ok: r.ok, status: r.status, data };
  } catch (_) {
    return { ok: false, status: 0, network: true, data: {} };
  } finally {
    clearTimeout(t);
  }
}
