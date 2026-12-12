import { startServer, startEdge, killAll } from './harness.mjs';
const expr = process.argv[2], query = process.argv[3] || 'manual=1';
const srv = await startServer(8781); const page = await (await startEdge({ port: 9333 })).init();
try { await page.goto(`http://127.0.0.1:${srv.port}/index.html?${query}`); console.log(JSON.stringify(await page.eval(expr), null, 1)); console.log('errors', page.errors.slice(0, 5)); }
catch (e) { console.log('FAIL', e.message); }
page.close(); killAll();
