// Live page (no ?manual): full-page screenshot, HUD vs truth(), button clicks, scenario round trip, quality switch, sit heights, barrier crossings in transit.
import { startServer, startEdge, killAll, sleep, SIM } from './harness.mjs';
import fs from 'node:fs'; import path from 'node:path';
const srv = await startServer(8781); const page = await (await startEdge({ port: 9333 })).init();
try {
  await page.send('Emulation.setDeviceMetricsOverride', { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
  await page.goto(`http://127.0.0.1:${srv.port}/index.html`);
  await sleep(3000);
  const hud = await page.eval(`document.getElementById('hud').textContent`);
  const T = await page.eval('sim.truth()');
  console.log('HUD:\n' + hud); console.log('truth zones', T.zones.map(z => `${z.name} ${z.count}`).join(', '));
  const clickBtn = (label) => page.eval(`[...document.querySelectorAll('button')].find(b => b.textContent.includes(${JSON.stringify(label)})).click(), sim.crowd.tgt.join(',')`);
  const before = await page.eval('sim.crowd.tgt.join(",")');
  console.log('targets before', before, '| after Surge click', await clickBtn('Surge to the front'));
  // barrier crossings in transit during the surge
  const cross = await page.eval(`(async () => { sim.set({ paused: true }); let bad = 0, samples = 0; const c = sim.crowd; for (let k = 0; k < 450; k++) { sim.step(1); for (let i = 0; i < c.hi; i++) { if (!c.alive[i] || c.steward[i] === 2) continue; samples++; if (c.segBlocked(c.px[i], c.py[i], c.x[i], c.y[i])) bad++; } } return { bad, samples }; })()`);
  console.log('surge 15 s: moves crossing a barrier/obstacle', JSON.stringify(cross));
  console.log('after 15 s: front count', await page.eval('sim.crowd.countsInPolygons()[1]'), 'target', await page.eval('sim.crowd.tgt[1]'));
  console.log('targets after Disperse click', await clickBtn('Disperse to the bar'));
  // scenario round trip
  const rt = await page.eval(`(() => { sim.set({ front: 300, back: 200, total: 900, weather: 'fog', camPreset: 'low', energy: 0.9, seed: 5 }); const s = sim.scenario(); const g1 = JSON.stringify(sim.get()); sim.set({ front: 100, weather: 'clear', camPreset: 'mast' }); sim.set(typeof s === 'string' ? JSON.parse(s) : s); return { same: g1 === JSON.stringify(sim.get()), keys: Object.keys(typeof s === 'string' ? JSON.parse(s) : s).length }; })()`);
  console.log('scenario round trip via set():', JSON.stringify(rt));
  const q = await page.eval(`(() => { const r = {}; for (const m of ['full', 'fast']) { sim.set({ quality: m }); r[m] = { get: sim.get().quality, shadow: sim.weather.sun.shadow.mapSize.x, msaa: sim.post.sceneRT ? sim.post.sceneRT.samples : (sim.post.rt && sim.post.rt.samples) }; } return r; })()`);
  console.log('quality switch', JSON.stringify(q));
  // full page screenshot (panel + HUD)
  await page.eval(`sim.set({ paused: false, quality: 'full', front: 560, back: 470, total: 1400, weather: 'clear', camPreset: 'mast' })`); await sleep(1500);
  const shot = await page.send('Page.captureScreenshot', { format: 'jpeg', quality: 80 });
  fs.writeFileSync(path.join(SIM, 'evidence/live_page_full.jpg'), Buffer.from(shot.data, 'base64'));
  console.log('live page kb', Math.round(fs.statSync(path.join(SIM, 'evidence/live_page_full.jpg')).size / 1024));
  // URL query reproduces
  await page.goto(`http://127.0.0.1:${srv.port}/index.html?manual=1&front=300&back=200&total=900&weather=fog&camPreset=low&energy=0.9&seed=5`);
  const g = await page.eval('JSON.stringify(sim.get())'); const gj = JSON.parse(g);
  console.log('URL query:', ['front', 'back', 'total', 'weather', 'camPreset', 'energy', 'seed'].map(k => `${k}=${gj[k]}`).join(' '));
  // sitting head height
  await page.goto(`http://127.0.0.1:${srv.port}/index.html?manual=1`); await page.eval('sim.step(20)');
  const sit = await page.eval(`(() => { const T = sim.truth(); const rig = sim.rig; const s = T.people.filter(p => p.state === 'sit').slice(0, 40), st = T.people.filter(p => p.state === 'stand').slice(0, 40); const dv = a => a.reduce((m, p) => m + (p.feet.v - p.head.v), 0) / a.length; return { sit: s.length, stand: st.length, headAboveFeet_v_sit: dv(s), stand_v: dv(st) }; })()`);
  console.log('head-feet image gap (v, frac of height): sit', sit.headAboveFeet_v_sit?.toFixed(4), 'stand', sit.stand_v?.toFixed(4), 'counts', sit.sit, sit.stand);
  console.log('errors', page.errors.slice(0, 5));
} catch (e) { console.log('FAIL', e.stack, page.errors.slice(0, 5)); }
page.close(); killAll();
