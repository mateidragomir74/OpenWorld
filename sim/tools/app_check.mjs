// One command for "does the whole loop work, and what does it look like": starts the app on its own port, opens the
// organizer page (and, on a feed site, the simulator as the festival) in headless Edge, runs calm -> surge -> quests,
// saves screenshots and prints PASS/FAIL lines. Exit code 1 on any FAIL. Everything it starts is killed by PID.
//
//   node sim/tools/app_check.mjs                      Beach, Please! with the simulator feeding (about 2.5 min)
//   node sim/tools/app_check.mjs --site default       the small test ground, app's own crowd (about 1 min)
//   node sim/tools/app_check.mjs --secs 90 --out some/dir --port 8899 --size 1280x720 --shots-only
//
// --shots-only: skip the scenario, just load the pages, wait for the first camera counts (32 s; 8 s on the test ground) and save the screenshots.
// Screenshots: <out>/organizer_*.png, <out>/sim_*.jpg, <out>/feed_frame.jpg; the last snapshot: <out>/snapshot.json.
import fs from 'node:fs';
import path from 'node:path';
import { spawn, execSync } from 'node:child_process';
import { startEdge, sleep, killAll, SIM } from './harness.mjs';

const arg = (name, dflt) => { const i = process.argv.indexOf('--' + name); return i < 0 ? dflt : (process.argv[i + 1] ?? true); };
const ROOT = path.resolve(SIM, '..'), site = arg('site', 'beachplease'), port = Number(arg('port', 8899));
const OUT = path.resolve(arg('out', path.join(ROOT, 'data/work/app_check'))), shotsOnly = process.argv.includes('--shots-only');
const [W, H] = String(arg('size', '1440x900')).split('x').map(Number), K = 'k=localcheck', A = `http://127.0.0.1:${port}`;
fs.mkdirSync(OUT, { recursive: true });
const results = [], check = (ok, what) => { results.push(ok); console.log(`${ok ? 'PASS' : 'FAIL'}  ${what}`); };
const snap = async () => (await fetch(`${A}/api/snapshot?${K}`)).json();
const post = async (p, body) => (await fetch(`${A}${p}?${K}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: body ? JSON.stringify(body) : undefined })).json().catch(() => ({}));

const app = spawn(path.join(ROOT, '.venv/Scripts/python.exe'), ['-m', 'app.server', '--port', String(port), '--no-camera', '--speed', '10', '--site', site],
  { cwd: ROOT, env: { ...process.env, ORG_TOKEN: 'localcheck', JOIN_TOKEN: 'localjoin', SITE: '' }, stdio: ['ignore', fs.openSync(path.join(OUT, 'app.log'), 'w'), 'inherit'] });
const stopApp = () => { try { execSync(`taskkill /PID ${app.pid} /T /F`, { stdio: 'ignore' }); } catch { } };
process.on('exit', stopApp);
let org = null, sim = null, code = 1;
try {
  for (let i = 0; ; i++) { try { await snap(); break; } catch { if (i > 150) throw new Error(`the app did not start on ${port}, see ${OUT}/app.log`); await sleep(200); } }
  const s0 = await snap(), feed = !!(s0.feed && s0.feed.available);
  org = await (await startEdge({ port: port + 500, width: W, height: H })).init();
  await org.goto(`${A}/?${K}`, 'document.readyState === "complete"');
  if (feed) { sim = await (await startEdge({ port: port + 501 })).init(); await sim.goto(`${A}/?${K}`, 'document.readyState === "complete"'); await sim.goto(`${A}/sim/?site=${site}&feed=1`); }
  const shot = async (name) => {
    fs.writeFileSync(path.join(OUT, `organizer_${name}.png`), Buffer.from((await org.send('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
    if (sim) fs.writeFileSync(path.join(OUT, `sim_${name}.jpg`), Buffer.from((await sim.eval(`sim.capture('image/jpeg', 0.9)`)).split(',')[1], 'base64'));
  };
  const line = (t, s) => console.log(`t=${String(t).padStart(3)}  ` + (feed ? (s.feed.areas || []).filter(a => a.camera != null).map(a => `${a.zone_id} cam ${a.camera} bcn ${a.beacon}${a.crowded ? ' CROWDED' : ''}`).join(' | ') : s.zones.filter(z => z.crowded).map(z => z.id + ' CROWDED').join(' ')) + ` | drafts ${s.quests.drafts.length} live ${s.quests.active.length} moved ${s.stats.people_moved.value}`);
  if (shotsOnly) { await sleep(feed ? 32000 : 8000); await shot('idle'); }   // a feed site needs ~25 s before the first camera count
  else {
    const secs = Number(arg('secs', feed ? 150 : 60)), tSurge = feed ? 35 : 5, t0 = Date.now();
    let surged = false, calmOk = null, crowdedAt = null, waveShot = false, s = s0;
    while (Date.now() - t0 < secs * 1000) {
      await sleep(5000); const t = Math.round((Date.now() - t0) / 1000); s = await snap(); line(t, s);
      const pen = feed ? (s.feed.areas || [])[0] : null, crowded = feed ? !!(pen && pen.crowded) : s.zones.some(z => z.crowded);
      if (!surged && t >= tSurge) {
        if (feed) calmOk = s.feed.live && !crowded;
        await shot('calm'); surged = true; await post('/api/scenario/surge_main'); await post('/api/autopilot', { on: true }); console.log('--- surge at the main stage, autopilot on');
      } else if (surged && crowded && crowdedAt === null) crowdedAt = t;
      if (!waveShot && crowdedAt !== null && t >= crowdedAt + 35) { waveShot = true; await shot('wave'); if (sim) fs.writeFileSync(path.join(OUT, 'feed_frame.jpg'), Buffer.from((await sim.eval('sim.feedFrame()')).split(',')[1], 'base64')); }
    }
    await shot('end');
    if (feed) { check(calmOk === true, 'feed live and the front pen NOT crowded before the surge'); check(s.feed.live, 'feed still live at the end'); check((await sim.eval('String(sim.feed.lastError)')) === 'null', 'simulator reports no feed error'); }
    check(crowdedAt !== null, `main stage read as crowded after the surge${crowdedAt !== null ? ` (t=${crowdedAt})` : ''}`);
    check(s.stats.people_moved.value > 0, `people moved by quests: ${s.stats.people_moved.value}`);
    fs.writeFileSync(path.join(OUT, 'snapshot.json'), JSON.stringify(s, null, 1));
  }
  const errs = [...org.errors, ...(sim ? sim.errors : [])].filter(e => !e.includes('favicon'));
  check(errs.length === 0, `no page errors${errs.length ? ': ' + errs.slice(0, 4).join(' || ') : ''}`);
  console.log(`screenshots: ${OUT}`);
  code = results.every(Boolean) ? 0 : 1;
} catch (e) { console.log('FAIL  ' + (e && e.message || e)); }
finally { try { org && org.close(); sim && sim.close(); } catch { } killAll(); stopApp(); process.exit(code); }
