// Browser run of the festival feed against tools/mock_feed_app.mjs (start that first: node sim/tools/mock_feed_app.mjs 8795 <frame.jpg>).
//   node sim/tools/feed_run.mjs [port=8795] [seconds=70]
// Opens headless Edge (GPU) at 1920x1080 on ?site=beachplease&feed=1, lets it run, prints the feed counters, the fps with the feed on and
// off, and saves evidence/feed_frame.jpg is written by the mock; evidence/feed_view_highlight.jpg is the page's own view at the same moment.
import fs from 'node:fs';
import path from 'node:path';
import { startEdge, sleep, SIM, killAll } from './harness.mjs';

const port = Number(process.argv[2]) || 8795, secs = Number(process.argv[3]) || 70;
const base = `http://127.0.0.1:${port}/index.html?site=beachplease`;
const page = await (await startEdge({ port: 9341 })).init();
try {
  await page.goto(`${base}&feed=1&app=http://127.0.0.1:${port}`);
  console.log('feed on, running', secs, 's');
  const t0 = Date.now(); let fpsOn = [];
  while (Date.now() - t0 < secs * 1000) { await sleep(5000); fpsOn.push(Math.round(await page.eval('sim.stats.fps'))); }
  const out = await page.eval(`(async () => {
    const f = sim.feed, snap = sim.feedFrame(), view = sim.capture('image/jpeg', 0.9);
    const count = async (url) => { const im = new Image(); im.src = url; await im.decode(); const c = document.createElement('canvas'); c.width = im.width; c.height = im.height; const x = c.getContext('2d'); x.drawImage(im, 0, 0); const d = x.getImageData(0, 0, c.width, c.height).data; let amber = 0, cyan = 0, green = 0;
      for (let p = 0; p < d.length; p += 4) { const r = d[p], g = d[p + 1], b = d[p + 2]; if (r > 230 && g > 150 && g < 215 && b < 90) amber++; else if (r < 60 && g > 200 && b > 200) cyan++; else if (r < 90 && g > 200 && b < 110) green++; } return { w: im.width, h: im.height, amber, cyan, green }; };
    return JSON.stringify({ feed: { on: f.on, session: f.session, ticks: f.ticks, frames: f.frames, bytes: f.frameBytes, err: f.lastError, quests: f.quests, line: f.line, highlight: f.highlight },
      snapMarkers: await count(snap), viewMarkers: await count(view), snap, view });
  })()`);
  const o = JSON.parse(out);
  fs.mkdirSync(path.join(SIM, 'evidence'), { recursive: true });
  fs.writeFileSync(path.join(SIM, 'evidence', 'feed_frame_page.jpg'), Buffer.from(o.snap.split(',')[1], 'base64'));
  fs.writeFileSync(path.join(SIM, 'evidence', 'feed_view_highlight.jpg'), Buffer.from(o.view.split(',')[1], 'base64'));
  delete o.snap; delete o.view; console.log(JSON.stringify(o, null, 1));
  console.log('fps (sim.stats.fps every 5 s), feed on:', fpsOn.join(' '));
  console.log('page errors:', page.errors.slice(0, 5));
  const stats = await (await fetch(`http://127.0.0.1:${port}/stats`)).json(); console.log('mock saw:', JSON.stringify(stats));
  // feed off
  await page.goto(base); await sleep(8000); const off = []; for (let i = 0; i < 4; i++) { await sleep(5000); off.push(Math.round(await page.eval('sim.stats.fps'))); }
  console.log('fps feed off:', off.join(' '));
} finally { page.close(); killAll(); }
