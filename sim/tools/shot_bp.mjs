// Beach, Please! 2026 captures (1920x1080 JPEG) + default-site regression shot + fps of both sites.
// Usage: node tools/shot_bp.mjs [name ...]
import { startServer, startEdge, killAll, SIM, sleep } from './harness.mjs';
import path from 'node:path';
import { BP } from '../src/site_bp_data.js';
const [c1, c2] = BP.sim.counters;
const EV = path.join(SIM, 'evidence'), WORK = path.resolve(SIM, '../data/work');
const B = 'site=beachplease&manual=1';
const SC = {
  plan: { q: `${B}&camPreset=plan`, file: 'bp_plan_view.jpg', fit: true },
  site: { q: `${B}&camPreset=site`, file: 'bp_site_view.jpg', fit: true },
  plan_labels: { q: `${B}&camPreset=plan&labels=1`, file: 'bp_plan_view_labels.jpg' },
  site_labels: { q: `${B}&camPreset=site&labels=1`, file: 'bp_site_view_labels.jpg' },
  aerial: { q: `${B}&camPreset=aerial`, file: 'bp_aerial.jpg', fit: true },
  aerial_labels: { q: `${B}&camPreset=aerial&labels=1`, file: 'bp_aerial_labels.jpg' },
  mast: { q: `${B}&camPreset=mast`, file: 'bp_mast.jpg', zones: true },
  drone: { q: `${B}&camPreset=drone`, file: 'bp_drone.jpg' },
  low: { q: `${B}&camPreset=low`, file: 'bp_low.jpg' },
  stage_close: { q: `${B}&camMode=free&orbitTx=0&orbitTy=-12&orbitTz=8&orbitDist=95&orbitAz=25&orbitEl=14`, file: 'bp_stage_close.jpg' },
  bar_west: { q: `${B}&camMode=free&orbitTx=${c1.cx}&orbitTy=${c1.cy}&orbitTz=1&orbitDist=34&orbitAz=-70&orbitEl=24`, file: 'bp_bar_west.jpg' },
  bar_east: { q: `${B}&camMode=free&orbitTx=${c2.cx}&orbitTy=${c2.cy}&orbitTz=1&orbitDist=34&orbitAz=70&orbitEl=24`, file: 'bp_bar_east.jpg' },
  night: { q: `${B}&camPreset=mast&weather=night`, file: 'bp_night.jpg' },
  default_after: { q: 'manual=1', file: null, out: path.join(WORK, 'default_after_bp.jpg') },
};
const names = process.argv.slice(2).filter(a => !a.startsWith('--')), bench = process.argv.includes('--bench');
const todo = names.length ? names : Object.keys(SC);
const srv = await startServer(8781);
const page = await (await startEdge({ port: 9333 })).init();
try {
  for (const n of todo) {
    const s = SC[n]; if (!s) { console.log('unknown', n); continue; }
    await page.goto(`http://127.0.0.1:${srv.port}/index.html?${s.q}`);
    await page.eval('sim.step(20)'); await sleep(300);
    console.log(n, JSON.stringify(await page.shot(s.out || path.join(EV, s.file))));
    if (s.fit) console.log('  outline in frame (u,v range):', JSON.stringify(await page.eval(`(async()=>{const {BP}=await import('./src/site_bp_data.js');let u0=9,u1=-9,v0=9,v1=-9,ok=true;for(const p of BP.outline){const r=sim.rig.project(p[0],p[1],0,{});u0=Math.min(u0,r.u);u1=Math.max(u1,r.u);v0=Math.min(v0,r.v);v1=Math.max(v1,r.v);}return {u0,u1,v0,v1};})()`)));
    if (s.zones) console.log('  pen/back corners:', JSON.stringify(await page.eval(`(()=>{const o=[];for(const [x,y,z] of [[-20,-1,0],[20,-1,0],[-20,-47,0],[20,-47,0],[-40,-86,0],[40,-86,0],[-40,-62,0],[40,-62,0],[-36,0,2.6],[36,0,2.6],[0,0,24]]){const r=sim.rig.project(x,y,z,{});o.push([x,y,z,+r.u.toFixed(3),+r.v.toFixed(3)]);}return o;})()`)));
  }
  if (bench) {
    for (const [lbl, q] of [['default', 'manual=1'], ['beachplease mast', `${B}&camPreset=mast`], ['beachplease plan', `${B}&camPreset=plan`]]) {
      await page.goto(`http://127.0.0.1:${srv.port}/index.html?${q}`); await page.eval('sim.step(30)');
      console.log('bench', lbl, JSON.stringify(await page.eval('sim.bench(5)')));
    }
  }
  console.log('GPU:', await page.eval('sim.gpu')); console.log('errors:', page.errors.slice(0, 10), 'logs:', page.logs.filter(l => /warn|error/i.test(l)).slice(0, 10));
} catch (e) { console.log('FAIL', e.message, page.errors.slice(0, 10)); }
page.close(); killAll();
