import { startServer, startEdge, killAll, SIM } from './harness.mjs';
import fs from 'node:fs'; import path from 'node:path';
const srv = await startServer(8782); const page = await (await startEdge({ port: 9334 })).init();
try {
  await page.goto(`http://127.0.0.1:${srv.port}/index.html?manual=1`);
  await page.eval('sim.step(30)');
  const t0 = Date.now();
  const r = await page.eval(`(() => { const T = sim.truth(); const z = T.zones.map(z => ({ n: z.name, count: z.count, vis: z.visible, body: z.visible_body })); const P = T.people; const nv = P.filter(p => p.visible_px === 0 && p.in_frame).length; return { z, inFrameNoPixels: nv, total: P.length, sample: P.slice(0, 3) }; })()`);
  console.log('ms', Date.now() - t0, JSON.stringify(r));
  console.log('errors', page.errors.slice(0, 5));
} catch (e) { console.log('FAIL', e.stack, page.errors.slice(0, 5)); }
page.close(); killAll();
