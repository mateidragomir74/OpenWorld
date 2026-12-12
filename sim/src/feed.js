// Festival feed mode: the page is the festival. Opened as /sim/?site=beachplease&feed=1 (served by the app; the organizer cookie is
// already set) or ?feed=1&app=http://127.0.0.1:8791 (any page, credentials sent). Wire contract: docs/FEED.md; the logic that needs no
// browser (parties, beacons, payments, tick body, reply handler) is feed_core.js. This file is the browser part:
//   - the FEED CAMERA PASS: about 2 times per second the scene is drawn from the fixed mast camera (the one sim.set({camPreset:'mast'})
//     gives at the page size) just before the user's own view, JPEG-encoded and POSTed to /api/feed/frame. The user's view is drawn
//     right after in the same frame, so it never flashes. The pass hides the world labels and the quest highlight (camera layers).
//   - the 1 s tick (POST /api/feed/tick) and its reply;
//   - the quest HIGHLIGHT for the human viewer: rings on the ground under people who were offered a quest, on three.js layer 3
//     (the feed camera and the id pass never draw layer 3). Toggle in the panel, key h.
import { FeedCore } from './feed_core.js';

export function startFeed(sim, q, env) {
  const { THREE, scene, canvas, hooks } = env;   // env.onClock(fn(t, background)) is the Web Worker clock (not throttled in hidden tabs); env.isBackground() says rAF is not running
  try { navigator.locks && navigator.locks.request('hackstage-simulator-feed', () => new Promise(() => { })); } catch (e) { }   // a held Web Lock keeps Chrome/Edge from freezing the page after minutes in the background (not verified headless)
  const crowd = sim.crowd, base = (q.get('app') || '').replace(/\/+$/, '');
  crowd.reset(crowd.seed, { ...crowd.params, front: 900, back: 1100 });   // start at the app's calm setting (feed.calm in the site config), so nothing reads crowded on connect
  const t0 = performance.now(), core = new FeedCore(crowd, { site: q.get('site') === 'beachplease' ? 'beachplease' : 'default' });
  core.onCommand = (m) => { const s = {}; for (const k of ['front', 'back', 'total', 'rush', 'transferTime']) if (typeof m.set[k] === 'number') s[k] = m.set[k]; sim.set(s); };   // the app's demo buttons drive this crowd
  const feed = { on: true, session: core.session, ticks: 0, frames: 0, lastError: null, frameBytes: 0, quests: core.questCounts(), highlight: true, core, line: 'festival feed: connecting' };
  sim.feed = feed;
  sim.link = feed;   // the HUD shows sim.link.line (as in linked mode)
  crowd.set({});     // starts the dispatcher's refill rate, so bar queues keep their length during a live session
  let encoding = 0, postBusy = false, lastDataUrl = '', due = false, tickOk = false; const frameTimes = [];
  sim.feedFrame = () => lastDataUrl;

  const post = (path, body, type) => fetch(base + path, { method: 'POST', credentials: 'include', cache: 'no-store', headers: { 'Content-Type': type }, body });
  const failMsg = (r) => (r.status === 401 || r.status === 403) ? 'open the organizer link first, then this page' : r.status === 409 ? 'another simulator page is already the festival (close it, or wait)' : `${r.status}`;

  // ---------------------------------------------------------------- feed camera pass (called by renderFrame before the user's view)
  // JPEG encoding is asynchronous and can take about 1 s on a slow machine (measured in the Browser pane), so up to 3 encodes run at
  // once, each from its own snapshot canvas; only one POST is ever in flight (a frame that finishes while one is posting is dropped).
  const WARMUP_MS = 20000;   // the crowd needs about 20 s to settle into the app's calm setting; no camera frames before that (no false alarm)
  const snaps = [];
  function framePass(T) {
    env.drawFeedView(T);
    const s = snaps.pop() || (() => { const c = document.createElement('canvas'); c.width = canvas.width; c.height = canvas.height; return { c, x: c.getContext('2d') }; })();
    s.x.drawImage(canvas, 0, 0);   // snapshot now (reads the drawing buffer synchronously), so the user's view drawn next does not leak in
    encoding++;
    const send = async (blob) => {
      encoding--; snaps.push(s);
      if (!blob || postBusy) return;
      postBusy = true;
      try {
        const r = await post('/api/feed/frame', blob, 'image/jpeg');
        if (!r.ok) throw new Error('frame ' + failMsg(r));
        feed.frames++; feed.frameBytes = blob.size; frameTimes.push(performance.now()); feed.lastError = null;
        const fr = new FileReader(); fr.onload = () => { lastDataUrl = fr.result; }; fr.readAsDataURL(blob);
      } catch (e) { feed.lastError = String(e.message || e); }
      postBusy = false;
    };
    if (env.isBackground && env.isBackground()) {   // hidden page: toBlob callbacks can stall, so encode synchronously
      let blob = null;
      try { const b = atob(s.c.toDataURL('image/jpeg', 0.85).split(',')[1]), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); blob = new Blob([u], { type: 'image/jpeg' }); } catch (e) { }
      send(blob);
    } else s.c.toBlob(send, 'image/jpeg', 0.85);
    return true;
  }
  const markDue = () => { if (encoding < 3 && tickOk && performance.now() - t0 > WARMUP_MS) due = true; };
  let nextDue = 0; setInterval(markDue, 500);
  if (env.onClock) env.onClock((t) => { if (t >= nextDue) { nextDue = t + 500; markDue(); } });   // the same, from the worker clock when the page timer is throttled   // no frames until the app has accepted this page's ticks

  // ---------------------------------------------------------------- the 1 s tick
  let ticking = false, nextTickAt = 0;
  async function tick() {
    if (ticking || performance.now() < nextTickAt - 5) return;   // called from a page timer and from the worker clock: whichever comes first runs it
    ticking = true;
    const t = (performance.now() - t0) / 1000, body = core.build(t), t1 = performance.now();
    try {
      const r = await post('/api/feed/tick', JSON.stringify(body), 'application/json');
      if (!r.ok) throw new Error('tick ' + failMsg(r));
      core.handleReply(await r.json());
      feed.ticks++; tickOk = true; feed.lastError = null;
    } catch (e) { core.requeue(body); tickOk = false; feed.lastError = String(e.message || e); }
    feed.quests = core.questCounts();
    const now = performance.now(); while (frameTimes.length && now - frameTimes[0] > 10000) frameTimes.shift();
    const fps = frameTimes.length / Math.min(10, Math.max(1, (now - t0) / 1000));
    feed.line = tickOk ? `festival feed: live, ${fps.toFixed(1)} frames/s, ${feed.quests.quests} quests (${feed.quests.offered} offered, ${feed.quests.walking + feed.quests.accepted} going, ${feed.quests.arrived} there)` : `festival feed: ${feed.lastError}`;
    ticking = false; const wait = Math.max(50, 1000 - (now - t1)); nextTickAt = performance.now() + wait; setTimeout(tick, wait);
  }
  nextTickAt = performance.now() + 1000; setTimeout(tick, 1000);
  if (env.onClock) env.onClock((t) => { if (t >= nextTickAt) tick(); });

  // ---------------------------------------------------------------- highlight rings (layer 3)
  const MAXM = 800, geo = new THREE.RingGeometry(0.55, 1.0, 24); geo.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide, fog: false, toneMapped: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 });
  const ring = new THREE.InstancedMesh(geo, mat, MAXM); ring.frustumCulled = false; ring.layers.set(3); ring.renderOrder = 50; ring.count = 0; ring.name = 'quest_highlight';
  ring.instanceMatrix.setUsage(THREE.DynamicDrawUsage); ring.setColorAt(0, new THREE.Color(1, 1, 1)); ring.instanceColor.setUsage(THREE.DynamicDrawUsage);
  scene.add(ring);
  const COLORS = [new THREE.Color(1.5, 0.95, 0.0), new THREE.Color(0.0, 1.5, 1.7), new THREE.Color(0.1, 1.4, 0.25)];   // amber, bright cyan, green
  const m4 = new THREE.Matrix4(), pos = new THREE.Vector3(), quat = new THREE.Quaternion(), scl = new THREE.Vector3(), list = [];
  function updateHighlight() {
    ring.visible = feed.highlight;
    if (!feed.highlight) return;
    core.markers(list); let n = 0;
    for (const [x, y, z, kind, age] of list) {
      if (n >= MAXM) break;
      let k = 1; if (kind === 2 && age > 10) { k = 1 - (age - 10) / 4; if (k <= 0) continue; }   // green: 10 s, then it shrinks away
      pos.set(x, z + 0.08, -y); scl.set(k, 1, k);
      m4.compose(pos, quat, scl); ring.setMatrixAt(n, m4); ring.setColorAt(n, COLORS[kind]); n++;
    }
    ring.count = n; ring.instanceMatrix.needsUpdate = true; if (ring.instanceColor) ring.instanceColor.needsUpdate = true;
  }
  hooks.beforeDraw = (T) => { updateHighlight(); if (due && encoding < 3) { due = false; return framePass(T); } return false; };

  // ---------------------------------------------------------------- panel toggle and key h
  const panel = document.getElementById('panel');
  const h = document.createElement('h2'); h.textContent = 'Festival feed'; panel.insertBefore(h, panel.firstChild);
  const row = document.createElement('div'); row.className = 'row';
  const lab = document.createElement('label'); lab.textContent = 'Highlight quest wave (h)';
  const box = document.createElement('input'); box.type = 'checkbox'; box.checked = true; row.append(lab, box); h.after(row);
  const setHi = (on) => { feed.highlight = !!on; box.checked = feed.highlight; };
  box.onchange = () => setHi(box.checked);
  window.addEventListener('keydown', (e) => { if (e.key === 'h' && !e.ctrlKey && !e.metaKey && !e.altKey && !/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement?.tagName || '')) setHi(!feed.highlight); });
  return feed;
}
