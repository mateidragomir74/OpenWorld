// The demo-video loop in a real browser: organizer presses an area -> "Disperse this crowd" -> draft (first, flashed) -> Approve
// -> the test phone (/phonesim, standing in that area) gets the offer -> Accept -> reward raised on the organizer card -> the
// phone is moved to the destination -> "Tap wristband" -> reward on the phone, quest/KPIs on the organizer. Then a clip quest on a
// second phone: accept, upload a small video, see the result and /artist. Prints PASS/FAIL lines, exit code 1 on any FAIL.
// Starts its own app the way the server does (Beach, Please!, --no-camera --speed 10), headless Edge: organizer 1920x1080, phone 390x844.
//
//   node sim/tools/phone_flow_check.mjs                 both runs: no feed simulator connected, then with it (about 2 min)
//   node sim/tools/phone_flow_check.mjs --feed 0        only without the simulator;  --feed 1  only with it
//   node sim/tools/phone_flow_check.mjs --port 3081 --out some/dir
// Screenshots: <out>/<run>_NN_<step>.png (run = nofeed | feed), app log <out>/<run>_app.log. Default out: data/work/phone_flow/
import fs from 'node:fs';
import path from 'node:path';
import { spawn, execSync } from 'node:child_process';
import { startEdge, sleep, killAll, SIM } from './harness.mjs';

const arg = (name, dflt) => { const i = process.argv.indexOf('--' + name); return i < 0 ? dflt : (process.argv[i + 1] ?? true); };
const ROOT = path.resolve(SIM, '..'), port = Number(arg('port', 3081)), OUT = path.resolve(arg('out', path.join(ROOT, 'data/work/phone_flow')));
const feedArg = String(arg('feed', 'both')), K = 'k=localcheck', A = `http://127.0.0.1:${port}`;
const PY = [path.join(ROOT, '.venv/Scripts/python.exe'), 'D:/hackstage/.venv/Scripts/python.exe'].find((p) => fs.existsSync(p));
fs.mkdirSync(OUT, { recursive: true });
let results = [], run = '', step = 0;
const check = (ok, what) => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  [${run}] ${what}`); return ok; };
const api = async (p, body, method = 'POST') => { const r = await fetch(`${A}${p}${p.includes('?') ? '&' : '?'}${K}`, { method, headers: { 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }); return r.json().catch(() => ({})); };
const snap = () => api('/api/snapshot', null, 'GET');
async function until(fn, ms, what) { const t0 = Date.now(); for (;;) { const v = await fn().catch(() => null); if (v) return v; if (Date.now() - t0 > ms) return null; await sleep(150); } }

// real mouse click in the middle of the element matched by a JS expression (returns the element), after a scroll into view
async function click(page, expr) {
  const r = await page.eval(`(() => { const e = (${expr}); if (!e) return null; e.scrollIntoView({block:'nearest'}); const b = e.getBoundingClientRect(); return b.width && b.height ? [b.left + b.width / 2, b.top + b.height / 2] : null; })()`);
  if (!r) throw new Error('nothing to click: ' + expr);
  await page.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: r[0], y: r[1] });
  await page.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: r[0], y: r[1], button: 'left', clickCount: 1 });
  await page.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: r[0], y: r[1], button: 'left', clickCount: 1 });
}
const shot = async (page, name) => { const f = path.join(OUT, `${run}_${String(++step).padStart(2, '0')}_${name}.png`); fs.writeFileSync(f, Buffer.from((await page.send('Page.captureScreenshot', { format: 'png' })).data, 'base64')); return f; };
// do two boxes overlap / does a box leave the viewport (cheap clipping check for the pieces a step shows)
const boxes = (sels) => `(() => { const out = []; for (const s of ${JSON.stringify(sels)}) { const e = document.querySelector(s); if (!e) { out.push([s, null]); continue; } const b = e.getBoundingClientRect(); out.push([s, [b.left, b.top, b.right, b.bottom]]); } return out; })()`;
const inView = (b, W, H) => b && b[0] >= -1 && b[1] >= -1 && b[2] <= W + 1 && b[3] <= H + 1;

function startApp(tag, launcher) {
  const log = fs.openSync(path.join(OUT, `${tag}_app.log`), 'w');
  const app = spawn(PY, [...(launcher ? [path.join(SIM, 'tools', launcher)] : ['-m', 'app.server']), '--host', '127.0.0.1', '--port', String(port), '--no-camera', '--speed', '10'],
    { cwd: ROOT, env: { ...process.env, ORG_TOKEN: 'localcheck', JOIN_TOKEN: 'localjoin', SITE: '' }, stdio: ['ignore', log, log] });
  return { pid: app.pid, stop() { try { execSync(`taskkill /PID ${app.pid} /T /F`, { stdio: 'ignore' }); } catch { } } };
}

async function runOne(feed) {
  run = feed ? 'feed' : 'nofeed'; step = 0;
  const app = startApp(run); let org, ph, ph2, sim;
  try {
    for (let i = 0; ; i++) { try { await snap(); break; } catch { if (i > 150) throw new Error(`the app did not start on ${port}, see ${OUT}/${run}_app.log`); await sleep(200); } }
    org = await (await startEdge({ port: port + 500, width: 1920, height: 1080 })).init();
    ph = await (await startEdge({ port: port + 501, width: 390, height: 844 })).init();
    await org.goto(`${A}/?${K}`, 'document.readyState === "complete" && !!document.querySelector("#zpop")');
    if (feed) {
      sim = await (await startEdge({ port: port + 502 })).init();
      await sim.goto(`${A}/?${K}`, 'document.readyState === "complete"'); await sim.goto(`${A}/sim/?site=beachplease&feed=1`);
      check(!!(await until(async () => (await snap()).feed.live, 90000)), 'feed simulator connected (feed.live)');
      await api('/api/scenario/surge_main');
      const cr = await until(async () => (await snap()).zones.find((z) => z.id === 'main_front').crowded, 150000);
      check(!!cr, 'after the surge the front pen reads as crowded (camera count from the simulator)');
    } else {
      const off = await org.eval('!document.querySelector("#feed-off").hidden');
      check(off, 'organizer shows the "festival simulation is not connected" state');
    }
    await ph.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
    await ph.goto(`${A}/phonesim?${K}`, 'document.readyState === "complete" && document.querySelector("#zsel") && document.querySelector("#zsel").options.length > 0');
    check(true, 'phone page loaded');
    const Z = 'main_front';
    // the phone stands in the crowded area BEFORE the organizer asks (the order in the video)
    await ph.eval(`(() => { const s = document.querySelector('#zsel'); s.value = '${Z}'; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    check(!!(await until(async () => (await ph.eval('document.querySelector("#zsel").value')) === Z && (await ph.eval('document.querySelector(".where span:nth-child(2)") && true')), 4000)), `phone stands in ${Z}`);
    await sleep(1500);
    let s = await snap(); const zone0 = s.zones.find((z) => z.id === Z);
    console.log(`      ${Z}: ${Math.round(zone0.fill * 100)}% full, crowded=${zone0.crowded}, suggest=${zone0.suggest}, drafts waiting ${s.quests.drafts.length}`);
    await shot(org, 'organizer_before');

    // ---- 1. press the area -> popover -> Disperse
    const lab = `document.querySelector('.hm-l[data-z="${Z}"]') || document.querySelector('#map [data-l="${Z}"]')`;
    await click(org, lab);
    check(!!(await until(() => org.eval('!document.querySelector("#zpop").hidden'), 3000)), 'popover opens when the area is pressed');
    await sleep(400);
    const goText = await org.eval('document.querySelector("#zpop .zp-go").textContent');
    check(goText === 'Disperse this crowd', `popover button reads "${goText}"`);
    const pb = await org.eval(boxes(['#zpop', '#zpop .zp-go', '#zpop .zp-alt', '#mapbox']));
    check(pb.every(([, b]) => inView(b, 1920, 1080)) && pb[0][1][2] <= pb[3][1][2] + 1 && pb[0][1][0] >= pb[3][1][0] - 1, 'popover stays inside the map box');
    await shot(org, 'popover');
    const before = new Set((await snap()).quests.drafts.map((q) => q.id));
    const t0 = Date.now();
    await click(org, 'document.querySelector("#zpop .zp-go")');

    // ---- 2. the draft just asked for is first in the list and flashed (several automatic drafts are waiting)
    // the card that gets flashed is the answer to the click: it must be the first of the waiting drafts and be a draft that moves people out of Z
    const flashedId = await until(() => org.eval(`(() => { const c = document.querySelector('#l-d .card.flash'); return c ? c.dataset.id : null; })()`), 8000);
    const askedId = flashedId;
    check(!!flashedId, `a draft card is flashed after the click (${Date.now() - t0} ms)`);
    const draftsNow = (await snap()).quests.drafts;
    const isNew = draftsNow.some((q) => q.id === flashedId && !before.has(q.id));
    const dq = draftsNow.find((q) => q.id === flashedId);
    check(!!dq && dq.source.id === Z, `it is a draft that moves people out of ${Z}${isNew ? ' (newly drafted)' : ' (already waiting, handed back)'}`);
    const first = await org.eval(`document.querySelector('#l-d .card').dataset.id === '${flashedId}'`);
    check(first === true, `it is the FIRST card of ${draftsNow.length} waiting drafts`);
    s = await snap();
    const qd = s.quests.drafts.find((q) => q.id === askedId) || {};
    check(qd.kind === 'go' || qd.kind === 'film', `drafted quest: ${qd.kind} "${qd.title}" -> ${JSON.stringify(qd.dest_name || qd.dest || qd.dest_id)}`);
    await sleep(500); await shot(org, 'draft_flashed');
    const cb = await org.eval(boxes([`#l-d .card[data-id="${askedId}"]`, `#l-d .card[data-id="${askedId}"] [data-act=approve]`, '#queue']));
    check(cb.every(([, b]) => inView(b, 1920, 1080)), 'draft card and Approve are inside the screen');

    // ---- 3. Approve -> offer on the phone within ~2 s
    const tA = Date.now();
    await click(org, `document.querySelector('#l-d .card[data-id="${askedId}"] [data-act=approve]')`);
    const offer = await until(() => ph.eval(`(() => { const b = document.querySelector('#list button[data-act=accept]'); return b ? document.querySelector('#list .tt').textContent : null; })()`), 6000);
    const dt = Date.now() - tA;
    check(!!offer && dt < 2500, `offer on the phone ${dt} ms after Approve${offer ? ': ' + offer : ''}`);
    await sleep(600); await shot(ph, 'phone_offer');
    const pbx = await ph.eval(boxes(['.screen', '.qcard', '.qcard .btn', '.tabs']));
    console.log('      phone boxes ' + JSON.stringify(pbx.map(([k, b]) => [k, b && b.map(Math.round)])));
    await sleep(1200);
    const vis = await org.eval(`(() => { const c = document.querySelector('#l-a .card[data-id="${askedId}"]'), q = document.querySelector('#queue'); if (!c) return false; const a = c.getBoundingClientRect(), b = q.getBoundingClientRect(); return a.top >= b.top - 2 && a.bottom <= b.bottom + 2; })()`);
    check(vis, 'the live quest card is fully visible in the quest list (scrolled to, below the waiting drafts)');
    await shot(org, 'organizer_live_unaccepted');

    // ---- 4. escalation: nobody accepts for a while -> "Reward raised" on the organizer card
    const q0 = (await snap()).quests.active.find((q) => q.id === askedId);
    check(!!q0, 'quest is live on the organizer');
    const tier0 = q0 ? q0.tier_index : 0;
    if (q0 && q0.tiers && q0.tiers.length > 1) {
      const raised = await until(async () => (await org.eval(`!!document.querySelector('#l-a .card[data-id="${askedId}"] .raisedbar')`)), 40000);
      check(!!raised, `"Reward raised" shows on the organizer card for the slow quest (tier ${tier0} -> ${(await snap()).quests.active.find((q) => q.id === askedId)?.tier_index})`);
      await sleep(900); await shot(org, 'organizer_reward_raised');
    } else console.log('      only one reward tier on this quest: escalation not checkable here');

    // ---- 5. Accept on the phone
    await click(ph, 'document.querySelector("#list button[data-act=accept]")');
    const acc = await until(() => ph.eval('!!document.querySelector("#list .onit")'), 5000);
    check(!!acc, 'phone: Accept shows "On it"');
    await sleep(500); await shot(ph, 'phone_accepted');
    const act = await ph.eval('JSON.parse(JSON.stringify({ meta: document.querySelector("#list .meta").textContent, tap: !!document.querySelector("#list button[data-act=tap]"), foot: document.querySelector("#list .row2").textContent }))');
    console.log('      active card: ' + JSON.stringify(act));
    s = await snap(); const qa = s.quests.active.find((q) => q.id === askedId);
    check(qa && qa.accepted >= 1, `organizer counts the accept (accepted ${qa && qa.accepted}/${qa && qa.slots})`);
    await sleep(1200); await shot(org, 'organizer_accepted_route');

    // ---- 6. the phone walks to the destination (area picker) and taps
    const dest = qa.dest.id;
    const proofTap = act.tap;
    if (proofTap) {
      await ph.eval(`(() => { const s = document.querySelector('#zsel'); s.value = '${dest}'; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
      check(!!(await until(async () => (await ph.eval('document.querySelector("#zsel").value')) === dest, 3000)), `phone moved to the destination ${dest}`);
      await sleep(700); await shot(ph, 'phone_at_destination');
      await click(ph, 'document.querySelector("#list button[data-act=tap]")');
      const done = await until(() => ph.eval('(document.querySelector("#list .done") || {}).textContent || null'), 6000);
      check(!!done, `phone shows the reward: ${done}`);
      await sleep(600); await shot(ph, 'phone_reward');
      await sleep(1500);
      s = await snap(); const qc = [...s.quests.active, ...(s.quests.closed || [])].find((q) => q.id === askedId);
      check(qc && qc.completed >= 1, `organizer counts the arrival (arrived ${qc && qc.completed}/${qc && qc.accepted}, status ${qc && qc.status})`);
      check(s.stats.people_moved.value >= 1, `People moved on the KPI strip: ${s.stats.people_moved.value}`);
      const kpi = await org.eval('document.querySelector("#counters").innerText.replace(/\\s+/g, " ")');
      console.log('      KPI strip: ' + kpi);
      check(/moved/i.test(kpi), 'KPI strip shows a People moved counter');
      await shot(org, 'organizer_after');
    } else {
      check(false, 'the phone page has a control to finish this quest');
    }

    // ---- 7. second phone: a clip quest, accept, upload, result
    ph2 = await (await startEdge({ port: port + 503, width: 390, height: 844 })).init();
    await clipPhase(org, ph2, feed);
    const errs = [...org.errors, ...ph.errors, ...(ph2 ? ph2.errors : []), ...(sim ? sim.errors : [])].filter((e) => !e.includes('favicon'));
    check(errs.length === 0, `no page errors${errs.length ? ': ' + errs.slice(0, 4).join(' || ') : ''}`);
  } catch (e) { check(false, 'script error: ' + (e && e.stack || e)); }
  finally { for (const p of [org, ph, ph2, sim]) { try { p && p.close(); } catch { } } killAll(); app.stop(); await sleep(600); }
}

const ffmpegPath = () => { for (const c of ['ffmpeg', ...[...(function* () { const base = path.join(process.env.USERPROFILE || '', 'AppData/Local/Microsoft/WinGet/Packages'); if (fs.existsSync(base)) for (const d of fs.readdirSync(base)) { const bin = path.join(base, d); try { for (const sub of fs.readdirSync(bin)) { const f = path.join(bin, sub, 'bin/ffmpeg.exe'); if (fs.existsSync(f)) yield f; } } catch { } } })()]]) { try { execSync(`"${c}" -version`, { stdio: 'ignore' }); return c; } catch { } } return null; };

// a film quest: phone 2 stands in its source area, the organizer approves the draft in the UI, nobody accepts for a while
// ("Reward raised"), then accept, walk, upload a 3 s video, see the result and /artist.
async function clipPhase(org, ph2, feed) {
  const ff = ffmpegPath(), clipFile = path.join(OUT, 'test_clip.mp4');
  if (ff) execSync(`"${ff}" -y -f lavfi -i testsrc2=size=320x568:rate=24 -f lavfi -i sine=frequency=440 -t 3 -pix_fmt yuv420p -c:v libx264 -c:a aac -shortest "${clipFile}"`, { stdio: 'ignore' });
  check(!!ff && fs.existsSync(clipFile), 'made a 3 s test video with ffmpeg');
  let s = await snap();
  let q = s.quests.drafts.find((x) => x.proof === 'clip' && x.tiers.length > 1) || s.quests.drafts.find((x) => x.proof === 'clip');
  if (!q) {   // none waiting: ask for one on the field
    await api('/api/zones/main_back/quest', { mode: 'disperse' }); s = await snap(); q = s.quests.drafts.find((x) => x.proof === 'clip');
  }
  if (!check(!!q, `a film quest draft exists${q ? ': ' + q.title + ' (' + q.source.name + ' -> ' + q.dest.name + ', ' + q.tiers.length + ' reward tiers)' : ''}`)) return;
  const src = q.source.id, dst = q.dest.id;
  await ph2.send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await ph2.goto(`${A}/phonesim?${K}`, 'document.readyState === "complete" && document.querySelector("#zsel") && document.querySelector("#zsel").options.length > 0');
  const setZone = (z) => ph2.eval(`(() => { const s = document.querySelector('#zsel'); s.value = '${z}'; s.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  await setZone(src); await sleep(1200);
  check((await ph2.eval('document.querySelector("#zsel").value')) === src, `second phone stands in ${src}`);
  await click(org, `document.querySelector('#l-d .card[data-id="${q.id}"] [data-act=approve]')`);
  const offer = await until(() => ph2.eval('!!document.querySelector("#list button[data-act=accept]")'), 6000);
  check(!!offer, 'film quest offered to the second phone');
  await sleep(500); await shot(ph2, 'clip_phone_offer');
  await click(ph2, 'document.querySelector("#list button[data-act=accept]")');
  check(!!(await until(() => ph2.eval('!!document.querySelector("#list .onit")'), 5000)), 'second phone: Accept shows "On it"');
  if (dst !== src) { await setZone(dst); await sleep(800); }
  await sleep(400); await shot(ph2, 'clip_phone_accepted');
  const hasUp = await ph2.eval('!!document.querySelector("#clipfile")');
  check(hasUp, 'phone offers an Upload clip control');
  if (hasUp) {
    const obj = (await ph2.send('Runtime.evaluate', { expression: 'document.querySelector("#clipfile")' })).result.objectId;
    await ph2.send('DOM.enable'); await ph2.send('DOM.setFileInputFiles', { files: [clipFile], objectId: obj });
    const res = await until(() => ph2.eval('(document.querySelector("#list .done") || {}).textContent || null'), 15000);
    check(!!res, `phone shows a result after the upload: ${res}`);
    await sleep(800);
    const text = await ph2.eval('document.querySelector("#list").innerText.replace(/\\s+/g, " ")');
    console.log('      phone after upload: ' + text);
    // the auto edit: without data/ (no tracks) it may fail or stay unmatched; wait for a final state and say what the phone shows
    const fin = await until(async () => { const t = (await fetch(`${A}/api/artist/pack?${K}`).then((r) => r.json())).totals; return t.edits_ready + t.edits_failed > 0 || t.edits_pending === 0 ? t : null; }, 60000);
    const phoneText = await ph2.eval('document.querySelector("#list").innerText.replace(/\\s+/g, " ")');
    console.log(`      edit state after ${fin ? 'finishing' : '60 s (still pending)'}: ${JSON.stringify(fin || (await fetch(`${A}/api/artist/pack?${K}`).then((r) => r.json())).totals)}\n      phone then shows: ${phoneText}`);
    check(!!fin, 'the clip edit reaches a final state (ready, failed or received) within 60 s');
    await sleep(1000); await shot(ph2, 'clip_phone_result');
    await org.goto(`${A}/artist?${K}`, 'document.readyState === "complete" && !!document.body.innerText.trim()');
    await sleep(1500);
    const at = await org.eval('document.body.innerText.replace(/\\s+/g, " ")');
    console.log('      /artist page: ' + at.slice(0, 400));
    check(/Your clip|clip/i.test(at) && !/401|token required/i.test(at), '/artist page opens');
    await shot(org, 'artist_page');
    await org.goto(`${A}/?${K}`, 'document.readyState === "complete" && !!document.querySelector("#zpop")');
    s = await snap(); console.log(`      organizer clips received: ${s.stats.clips_received.value}`);
    check(s.stats.clips_received.value >= 1, 'organizer counts the received clip');
    await shot(org, 'organizer_after_clip');
  }
}

// "Reward raised": needs a quest that fills too slowly; the normal crowd fills them fast, so this run uses the slow-quests launcher.
async function runRaise() {
  run = 'raise'; step = 0;
  const app = startApp(run, 'slow_quests_server.py'); let org;
  try {
    for (let i = 0; ; i++) { try { await snap(); break; } catch { if (i > 150) throw new Error('the app did not start'); await sleep(200); } }
    org = await (await startEdge({ port: port + 500, width: 1920, height: 1080 })).init();
    await org.goto(`${A}/?${K}`, 'document.readyState === "complete" && !!document.querySelector("#zpop")');
    const q = (await snap()).quests.drafts.find((x) => x.tiers.length > 1);
    if (!check(!!q, `a draft with more than one reward tier exists${q ? ': ' + q.title : ''}`)) return;
    await sleep(1500);
    await click(org, `document.querySelector('#l-d .card[data-id="${q.id}"] [data-act=approve]')`);
    const raised = await until(() => org.eval(`!!document.querySelector('#l-a .card[data-id="${q.id}"] .raisedbar')`), 60000);
    const a = (await snap()).quests.active.find((x) => x.id === q.id);
    check(!!raised, `"Reward raised" bar on the live card (tier 0 -> ${a && a.tier_index}, ${a && a.accepted}/${a && a.slots} accepted)`);
    await sleep(900); await shot(org, 'organizer_reward_raised');
    if (raised) { const t = await org.eval(`document.querySelector('#l-a .card[data-id="${q.id}"] .raisedbar').innerText`); check(/Reward raised: \S/.test(t), `bar text: ${t}`); }
    const cb = await org.eval(boxes([`#l-a .card[data-id="${q.id}"]`, '#queue']));
    check(cb.every(([, b]) => inView(b, 1920, 1080)), 'live card inside the screen');
    const errs = org.errors.filter((e) => !e.includes('favicon'));
    check(errs.length === 0, `no page errors${errs.length ? ': ' + errs.slice(0, 3).join(' || ') : ''}`);
  } catch (e) { check(false, 'script error: ' + (e && e.stack || e)); }
  finally { try { org && org.close(); } catch { } killAll(); app.stop(); await sleep(600); }
}

const t00 = Date.now();
if (feedArg !== 'raise') for (const f of feedArg === 'both' ? [false, true] : [feedArg === '1']) await runOne(f);
if (feedArg === 'both' || feedArg === 'raise') await runRaise();
console.log(`screenshots: ${OUT}  (${Math.round((Date.now() - t00) / 1000)} s)`);
const ok = results.length > 0 && results.every(Boolean);
console.log(ok ? 'ALL PASS' : 'SOME FAILED');
process.exit(ok ? 0 : 1);
