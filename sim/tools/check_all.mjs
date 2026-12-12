// Truth, determinism, surge motion. Writes evidence/truth_overlay.jpg, motion_surge_*.jpg and prints numbers.
import { startServer, startEdge, killAll, SIM } from './harness.mjs';
import path from 'node:path'; import fs from 'node:fs'; import crypto from 'node:crypto';
const EV = path.join(SIM, 'evidence');
const srv = await startServer(8781); const page = await (await startEdge({ port: 9333 })).init();
const url = (q) => `http://127.0.0.1:${srv.port}/index.html?manual=1${q ? '&' + q : ''}`;
function pip(x, y, poly) { let c = false; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) { const [xi, yi] = poly[i], [xj, yj] = poly[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; }
try {
  // ---- truth: independent polygon count and overlay
  await page.goto(url('front=560&back=470'));
  await page.eval('sim.step(40)');
  const T = await page.eval('sim.truth()'), Z = await page.eval('sim.zones()');
  const mine = { front: 0, back: 0, bar1: 0, bar2: 0, other: 0 };
  let zoneMismatch = 0;
  for (const p of T.people) {
    let z = 'other'; for (const zz of Z) if (pip(p.x, p.y, zz.polygon_m)) { z = zz.name; break; }
    mine[z]++; if ((z === 'other' ? 'side' : z) !== p.zone) zoneMismatch++;
  }
  const rep = Object.fromEntries(T.zones.map(z => [z.name, z.count]));
  console.log('TRUTH step', T.step, 'people', T.total, '| sim.truth() zones', JSON.stringify(rep), '| independent polygon test', JSON.stringify(mine), '| per-person zone mismatches', zoneMismatch);
  console.log('per m2', T.zones.map(z => `${z.name} ${z.per_m2.toFixed(2)}`).join(', '));
  // overlay: feet (yellow) and head (red) from truth(), zone polygons from zones()
  const dataUrl = await page.eval(`(async () => {
    const T = sim.truth(), Z = sim.zones(); const img = new Image(); img.src = sim.capture('image/jpeg', 0.95); await img.decode();
    const c = document.createElement('canvas'); c.width = 1920; c.height = 1080; const x = c.getContext('2d'); x.drawImage(img, 0, 0);
    x.lineWidth = 2; x.strokeStyle = '#00e5ff'; for (const z of Z) { x.beginPath(); z.image.forEach(([u, v], i) => { i ? x.lineTo(u * 1920, v * 1080) : x.moveTo(u * 1920, v * 1080); }); x.closePath(); x.stroke(); }
    for (const p of T.people) { if (!p.in_frame) continue; x.fillStyle = '#ffe600'; x.fillRect(p.feet.u * 1920 - 1.5, p.feet.v * 1080 - 1.5, 3, 3); x.fillStyle = '#ff2a2a'; x.fillRect(p.head.u * 1920 - 1, p.head.v * 1080 - 1, 2, 2); }
    return c.toDataURL('image/jpeg', 0.85); })()`);
  fs.writeFileSync(path.join(EV, 'truth_overlay.jpg'), Buffer.from(dataUrl.split(',')[1], 'base64'));
  console.log('overlay kb', Math.round(fs.statSync(path.join(EV, 'truth_overlay.jpg')).size / 1024));

  // ---- determinism: two fresh page loads, same seed and control history
  const hist = `(async () => { sim.set({ front: 700, back: 300, total: 1600 }); sim.step(50); sim.surge(0.3); sim.step(60); sim.set({ penW: 12, penD: 10, clump: 0.9, energy: 0.8 }); sim.step(190); return JSON.stringify(sim.truth().people.map(p => [p.id, p.zone, p.assigned, p.x, p.y, p.state])); })()`;
  const hashes = [];
  for (let r = 0; r < 2; r++) { await page.goto(url('seed=11')); const s = await page.eval(hist); hashes.push(crypto.createHash('sha1').update(s).digest('hex')); }
  await page.goto(url('seed=12')); const s3 = await page.eval(hist); hashes.push(crypto.createHash('sha1').update(s3).digest('hex'));
  console.log('DETERMINISM 300 steps: run1', hashes[0].slice(0, 12), 'run2', hashes[1].slice(0, 12), 'identical:', hashes[0] === hashes[1], '| different seed:', hashes[2].slice(0, 12), hashes[2] !== hashes[0]);

  // ---- surge motion
  await page.goto(url(''));
  await page.eval('sim.surge(0.5)');
  const rows = [];
  for (let t = 0; t <= 40; t += 2) {
    const r = await page.eval(`(() => { const c = sim.crowd.countsInPolygons(); return { t: sim.crowd.time, pen: c[1], back: c[2], assignedFront: sim.crowd.cnt[1], target: sim.crowd.tgt[1] }; })()`);
    rows.push(r); await page.eval('sim.step(60)');
  }
  console.log('SURGE pen count over time (t s: pen / target):', rows.map(r => `${r.t.toFixed(0)}:${r.pen}/${r.target}`).join('  '));
  const tgt = rows.at(-1).target, settled = rows.filter(r => r.t > 0 && r.target === tgt && Math.abs(r.pen - tgt) <= 2).map(r => r.t);
  const t90 = rows.find(r => r.pen >= 560 + 0.9 * (tgt - 560));
  console.log(`SURGE: 90% of the move at t=${t90.t.toFixed(0)} s, within 2 of target (${tgt}) from t=${settled[0].toFixed(0)} s and stays: ${rows.filter(r => r.t >= settled[0]).every(r => Math.abs(r.pen - tgt) <= 2)}`);
  await page.goto(url('')); await page.eval('sim.surge(0.5); sim.step(150)');   // t = 5 s
  const a = await page.eval('sim.truth().people.map(p => [p.id, p.x, p.y])'); console.log(JSON.stringify(await page.shot(path.join(EV, 'motion_surge_t05s.jpg'))));
  await page.eval('sim.step(30)'); const b = await page.eval('sim.truth().people.map(p => [p.id, p.x, p.y])'); console.log(JSON.stringify(await page.shot(path.join(EV, 'motion_surge_t06s.jpg'))));
  const mb = new Map(b.map(p => [p[0], p])); let moved = 0, sum = 0, n = 0; for (const p of a) { const q = mb.get(p[0]); if (!q) continue; const d = Math.hypot(q[1] - p[1], q[2] - p[2]); sum += d; n++; if (d > 0.5) moved++; }
  console.log(`SURGE t=5s -> 6s: ${moved} of ${n} people moved more than 0.5 m, mean displacement ${(sum / n).toFixed(2)} m`);
  console.log('errors', page.errors.slice(0, 5));
} catch (e) { console.log('FAIL', e.stack, page.errors.slice(0, 5)); }
page.close(); killAll();
