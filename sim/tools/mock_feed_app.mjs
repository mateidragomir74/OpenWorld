// Tiny mock of the app's feed routes, for a browser run of the simulator in feed mode (no app needed).
//   node sim/tools/mock_feed_app.mjs <port> <frame.jpg path>
// Serves sim/ statically (like sim/serve.py), saves the latest POST /api/feed/frame body to the given path, logs POST /api/feed/tick,
// and after 10 ticks offers quest q1 (back -> bar1) to whole parties of people last heard at R_back (about 60 people). Every accept is answered
// with accepted. GET /stats returns the counters as JSON. CORS is open (with credentials) so ?app=http://127.0.0.1:<port> works from another origin.
import http from 'node:http';
import { readFile, writeFile } from 'node:fs/promises';
import { dirname, join, extname, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const port = Number(process.argv[2]) || 8791, framePath = process.argv[3] || 'feed_frame.jpg';
const MIME = { '.js': 'text/javascript', '.html': 'text/html', '.json': 'application/json', '.jpg': 'image/jpeg', '.png': 'image/png', '.css': 'text/css' };
const S = { ticks: 0, frames: 0, frameBytes: 0, sessions: new Set(), beaconRows: 0, payments: 0, bars: {}, receivers: {}, accepts: 0, acceptPeople: 0, arrived: new Set(), gone: new Set(), offered: [], seen: new Map(), tickRows: [], lastT: 0, offeredAtTick: null };
let pendingAccepted = [], offerDone = false;

function cors(req, res) {
  const o = req.headers.origin; res.setHeader('Access-Control-Allow-Origin', o || '*'); res.setHeader('Access-Control-Allow-Credentials', 'true');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type'); res.setHeader('Access-Control-Allow-Methods', 'GET,POST,OPTIONS');
}
const body = (req) => new Promise((ok) => { const b = []; req.on('data', d => b.push(d)); req.on('end', () => ok(Buffer.concat(b))); });

http.createServer(async (req, res) => {
  cors(req, res);
  const u = new URL(req.url, 'http://x');
  if (req.method === 'OPTIONS') { res.writeHead(204); return res.end(); }
  if (req.method === 'POST' && u.pathname === '/api/feed/frame') {
    const b = await body(req); S.frames++; S.frameBytes = b.length; await writeFile(framePath, b);
    res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end('{"ok":true}');
  }
  if (req.method === 'POST' && u.pathname === '/api/feed/tick') {
    const t = JSON.parse((await body(req)).toString()); S.ticks++; S.sessions.add(t.session); S.lastT = t.t;
    S.beaconRows += t.beacons.length; S.payments += t.payments.length; S.tickRows.push(t.beacons.length);
    for (const p of t.payments) S.bars[p.bar] = (S.bars[p.bar] || 0) + 1;
    for (const r of t.beacons) { S.receivers[r[1]] = (S.receivers[r[1]] || 0) + 1; S.seen.set(r[0], { rx: r[1], party: r[3], t: t.t }); }
    const accepted = pendingAccepted; pendingAccepted = [];
    for (const a of t.accept) { S.accepts++; S.acceptPeople += a.pids.length; pendingAccepted.push({ quest: a.quest, pids: a.pids }); }
    for (const a of t.arrived) S.arrived.add(a.pid); for (const g of t.gone) S.gone.add(g.pid);
    const offers = [];
    if (S.ticks >= 10 && !offerDone) {
      offerDone = true; S.offeredAtTick = S.ticks;
      const parties = new Map(); for (const [pid, v] of S.seen) if (v.rx === 'R_back' && t.t - v.t < 8) (parties.get(v.party) || parties.set(v.party, []).get(v.party)).push(pid);
      const pids = []; for (const l of parties.values()) { if (pids.length + l.length > 60) continue; pids.push(...l); }
      S.offered = pids; offers.push({ quest: 'q1', from: 'back', to: 'bar1', title: 'Skip the queue at the VIP bar', pids });
    }
    if (S.ticks % 10 === 0) console.log(`tick ${S.ticks} t=${t.t} beacons=${t.beacons.length} pay=${S.payments} frames=${S.frames} acc=${S.accepts} arrived=${S.arrived.size} gone=${S.gone.size}`);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify({ ok: true, seq: t.seq, offers, accepted, refused: [], closed: [] }));
  }
  if (u.pathname === '/stats') {
    const r = S.tickRows; res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(JSON.stringify({ ...S, sessions: [...S.sessions], arrived: S.arrived.size, gone: S.gone.size, seen: S.seen.size, offeredN: S.offered.length, tickRows: undefined, beaconsPerTick: r.length ? r.reduce((a, b) => a + b, 0) / r.length : 0 }));
  }
  let p = normalize(decodeURIComponent(u.pathname)); if (p.endsWith('/') || p === '\\' || p === '/') p = join(p, 'index.html');
  if (p.includes('..')) { res.writeHead(400); return res.end(); }
  try { const d = await readFile(join(ROOT, p)); res.writeHead(200, { 'Content-Type': MIME[extname(p)] || 'application/octet-stream', 'Cache-Control': 'no-store' }); res.end(d); }
  catch { res.writeHead(404); res.end('not found'); }
}).listen(port, '127.0.0.1', () => console.log(`mock feed app on http://127.0.0.1:${port}/ , frame -> ${framePath}`));
