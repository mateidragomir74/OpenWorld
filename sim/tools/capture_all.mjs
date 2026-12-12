// Evidence screenshots at 1920x1080 (canvas pixels, JPEG under 500 KB). Usage: node tools/capture_all.mjs [name ...]
import { startServer, startEdge, killAll, SIM } from './harness.mjs';
import path from 'node:path';
const EV = path.join(SIM, 'evidence');
const SC = {
  default_packed: { q: '' , file: 'default_packed_560_470.jpg' },
  calm: { q: 'front=224&back=606', file: 'calm_224_606.jpg' },
  overcast: { q: 'weather=overcast', file: 'weather_overcast.jpg' },
  haze: { q: 'weather=haze', file: 'weather_haze.jpg' },
  fog: { q: 'weather=fog', file: 'weather_fog.jpg' },
  rain: { q: 'weather=rain', file: 'weather_rain.jpg', steps: 20 },
  dusk: { q: 'weather=dusk', file: 'weather_dusk.jpg' },
  night: { q: 'weather=night', file: 'weather_night.jpg' },
  low: { q: 'camPreset=low', file: 'camera_low_8m.jpg' },
  drone: { q: 'camPreset=drone', file: 'camera_drone_40m.jpg' },
  closeup: { q: 'camMode=free&orbitTx=-1&orbitTy=-6.5&orbitTz=1.1&orbitDist=7&orbitAz=28&orbitEl=16', file: 'orbit_closeup_group.jpg' },
};
const names = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(SC);
const srv = await startServer(8781);
const page = await (await startEdge({ port: 9333 })).init();
try {
  for (const n of names) {
    const s = SC[n]; if (!s) { console.log('unknown', n); continue; }
    await page.goto(`http://127.0.0.1:${srv.port}/index.html?manual=1${s.q ? '&' + s.q : ''}`);
    if (s.steps) await page.eval(`sim.step(${s.steps})`);
    console.log(n, JSON.stringify(await page.shot(path.join(EV, s.file))));
  }
  console.log('GPU:', await page.eval('sim.gpu')); console.log('errors:', page.errors.slice(0, 6));
} catch (e) { console.log('FAIL', e.message, page.errors.slice(0, 6)); }
page.close(); killAll();
