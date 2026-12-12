// FPS at 1920x1080: people counts x quality, 10 s each, with nvidia-smi beside each. Prints a table.
import { startServer, startEdge, killAll } from './harness.mjs';
import { execSync } from 'node:child_process';
const smi = () => { try { return execSync('nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader', { encoding: 'utf8' }).trim().replace(/\n/g, ' | '); } catch { return 'n/a'; } };
const srv = await startServer(8781); const page = await (await startEdge({ port: 9333 })).init();
const cases = [[1000, 450, 520], [2000, 900, 900], [4000, 900, 900]];
try {
  for (const [total, f, b] of cases) for (const q of ['full', 'fast']) {
    const fr = total === 1000 ? 400 : f, bk = total === 1000 ? 560 : b;
    await page.goto(`http://127.0.0.1:${srv.port}/index.html?manual=1&front=${fr}&back=${bk}&total=${total}&quality=${q}`);
    await page.eval('sim.step(30)');
    const before = smi();
    const r = await page.eval('sim.bench(10)');
    console.log(`people ${total} quality ${q}:`, JSON.stringify(r), '| gpu before', before, '| after', smi());
  }
  console.log('errors', page.errors.slice(0, 5));
} catch (e) { console.log('FAIL', e.stack); }
page.close(); killAll();
