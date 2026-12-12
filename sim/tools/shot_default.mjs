import { startServer, startEdge, killAll, SIM } from './harness.mjs';
import path from 'node:path';
const args = process.argv.slice(2);
const query = args[0] || 'manual=1', out = args[1] || path.join(SIM, 'evidence/_default.jpg');
const srv = await startServer(8781);
const page = await (await startEdge({ port: 9333 })).init();
try {
  await page.goto(`http://127.0.0.1:${srv.port}/index.html?${query}`);
  console.log('GPU:', await page.eval('sim.gpu'));
  console.log(JSON.stringify(await page.shot(out)));
  console.log('errors:', page.errors.slice(0, 10), 'logs:', page.logs.slice(0, 10));
} catch (e) { console.log('FAIL', e.message, page.errors.slice(0, 10), page.logs.slice(0, 10)); }
page.close(); killAll();
