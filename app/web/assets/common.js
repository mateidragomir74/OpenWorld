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
export function connect(path, onMsg, onState) {
  let ws, delay = 400, last = 0, stopped = false, timer;
  const open = () => {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}${path}`);
    ws.onopen = () => { delay = 400; last = Date.now(); onState && onState('open'); };
    ws.onmessage = (e) => { last = Date.now(); try { onMsg(JSON.parse(e.data)); } catch (err) { console.error(err); } };
    ws.onclose = (e) => {
      onState && onState('closed', e.code);
      if (stopped || e.code === 4401) return;
      timer = setTimeout(open, delay);
      delay = Math.min(5000, delay * 1.6);
    };
    ws.onerror = () => { try { ws.close(); } catch (_) {} };
  };
  open();
  setInterval(() => { if (ws && ws.readyState === 1 && Date.now() - last > 7000) { try { ws.close(); } catch (_) {} } }, 2000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && (!ws || ws.readyState > 1)) { clearTimeout(timer); delay = 400; open(); }
  });
  return { stop() { stopped = true; try { ws.close(); } catch (_) {} } };
}

export async function api(path, method = 'POST', body) {
  const r = await fetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
    credentials: 'same-origin',
  });
  let data = {};
  try { data = await r.json(); } catch (_) {}
  return { ok: r.ok, status: r.status, data };
}
