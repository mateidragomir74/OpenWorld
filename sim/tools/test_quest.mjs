// Headless checks of quests (no browser): not everyone accepts, accepters walk and stay, the crowd total is unchanged,
// runs are deterministic, and a run without quests is untouched.   node sim/tools/test_quest.mjs
import { Crowd, DT } from '../src/crowd.js';

let fail = 0;
const ok = (cond, msg) => { console.log((cond ? 'ok   ' : 'FAIL ') + msg); if (!cond) fail++; };
const steps = (s) => Math.round(s / DT);

function run(seed, quests, seconds) {
  const c = new Crowd({ seed });
  const at = new Map(quests.map(q => [steps(q.t), q]));
  c.set({}); // as the page and headless.mjs do at start: sets the refill rate the dispatcher uses
  const spawned0 = c.nextUid;
  for (let s = 0; s < steps(seconds); s++) { const q = at.get(s); if (q) c.quest(q); c.step(); }
  return { c, spawned: c.nextUid - spawned0 };
}

// 1. bar quest: back area -> bar 1, 120 offered
const Q = [{ t: 2, from: 'back', to: 'bar1', offered: 120, appeal: 0.5 }];
const a = run(7, Q, 300), b = run(7, Q, 300);
const st = a.c.questStatus()[0];
console.log(JSON.stringify(st));
ok(a.c.hash() === b.c.hash() && JSON.stringify(st) === JSON.stringify(b.c.questStatus()[0]), 'same seed and quest: identical crowd and decisions');
ok(st.offered === 120 && st.pending === 0, 'all 120 offered people decided');
ok(st.accepted > 10 && st.accepted < 90, `some but not all accepted (${st.accepted} of 120)`);
ok(st.declined > 0, `some declined (${st.declined})`);
ok(st.served > 0, `quest people reached the bar and were served (${st.served})`);
ok(a.c.active === 1400 && a.spawned === 0, `nobody spawned or left: ${a.c.active} on site`);
ok(a.c.cnt.every((n, z) => n === a.c.tgt[z]), `counts match targets ${a.c.cnt} / ${a.c.tgt}`);
const d = run(8, Q, 60).c.questStatus()[0];
ok(d.accepted !== st.accepted || d.declined !== st.declined, `another seed decides differently (${d.accepted} vs ${st.accepted} accepted)`);

// 2. stay quest: back -> front pen; people who accept stay there
const F = run(7, [{ t: 2, from: 'back', to: 'front', offered: 200, appeal: 0.4, noShow: 0.1 }], 120);
const fs = F.c.questStatus()[0];
console.log(JSON.stringify(fs));
const poly = F.c.countsInPolygons();
ok(fs.arrived + fs.walking === fs.accepted - fs.noshow, 'every accepter who goes is walking or there');
ok(fs.arrived > 0.9 * (fs.accepted - fs.noshow), `most accepters arrived within 2 minutes (${fs.arrived})`);
ok(F.c.tgt[1] === 560 + fs.arrived + fs.walking && Math.abs(poly[1] - F.c.tgt[1]) <= 3, `front pen grew by the accepters: target ${F.c.tgt[1]}, in pen ${poly[1]}`);
ok(F.c.tgt[2] === 470 - fs.arrived - fs.walking, `back area shrank by the same: target ${F.c.tgt[2]}`);

// 3. slots and a full bar
const S = run(7, [{ t: 1, from: 'back', to: 'bar1', offered: 200, appeal: 0.9, slots: 15 }], 60).c.questStatus()[0];
ok(S.accepted === 15 && S.closed > 0, `slots cap acceptances (${S.accepted} accepted, ${S.closed} too late)`);
const B = run(7, [{ t: 1, from: 'side', to: 'bar2', offered: 300, appeal: 0.95, decide_s: 5 }], 20).c;
ok(B.tgt[4] <= B.site.queues[1].slots.length && B.questStatus()[0].full > 0, `a full queue turns people away (${B.questStatus()[0].full} full)`);

// 4. external (app-driven) quests: nobody moves on their own; questAccept moves exactly n; questClose declines the rest
{
  const c = new Crowd({ seed: 7 }); c.set({});
  for (let s = 0; s < 30; s++) c.step();
  const id = c.quest({ from: 'front', to: 'bar2', external: true, offered: 60, slots: 20, name: 'app q1' });
  for (let s = 0; s < steps(60); s++) c.step();
  let st = c.questStatus()[id];
  ok(st.offered === 60 && st.pending === 60 && st.accepted === 0, `external quest: all 60 wait for the app (${st.pending} pending)`);
  c.questAccept(id, 7); for (let s = 0; s < steps(5); s++) c.step();
  c.questAccept(id, 5); for (let s = 0; s < steps(90); s++) c.step();
  st = c.questStatus()[id];
  ok(st.accepted === 12, `app said 7 then 5 more: 12 accepted in 3D (${st.accepted})`);
  ok(st.walking + st.arrived + st.served === 12, `all 12 walking, queued or served (${st.walking}/${st.arrived}/${st.served})`);
  c.questClose(id); c.step();
  st = c.questStatus()[id];
  ok(st.pending === 0 && st.declined === 48 && st.ended, `closing declines the other 48 (${st.declined})`);
  ok(c.cnt.every((n, z) => n === c.tgt[z]) || c.cnt.reduce((a, b) => a + b) === c.tgt.reduce((a, b) => a + b), `targets hold: ${c.cnt} / ${c.tgt}`);
}

// 5. a run without quests is unchanged (hash printed by test_crowd.mjs before quests existed: 3728794168)
const c = new Crowd({ seed: 7 });
const hist = new Map([[20, { front: 700, back: 300, total: 1600 }], [100, 'surge'], [160, { penW: 12, penD: 10, clump: 0.9 }]]);
for (let s = 0; s < 300; s++) { const h = hist.get(s); if (h === 'surge') c.surge(0.3); else if (h) c.set(h); c.step(); }
ok(c.hash() === 3728794168, `no-quest run hash unchanged (${c.hash()})`);

console.log(fail ? `${fail} FAILED` : 'all passed');
process.exit(fail ? 1 : 0);
