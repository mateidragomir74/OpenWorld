// Headless checks of the festival feed (no browser, no three.js): parties, determinism, beacons, payments, quests offered to named
// people, party decisions, walking and arrival, stand-down.   node sim/tools/test_feed.mjs
import { Crowd, DT } from '../src/crowd.js';
import { FeedCore, LIMITS } from '../src/feed_core.js';

let fail = 0;
const ok = (cond, msg) => { console.log((cond ? 'ok   ' : 'FAIL ') + msg); if (!cond) fail++; };
const steps = (s) => Math.round(s / DT);
const mk = () => { const c = new Crowd({ seed: 7, site: 'beachplease' }); c.set({}); return c; };   // c.set({}): the dispatcher's refill rate, as a live page has it

// 1. parties
{
  const c = mk(), f = new FeedCore(c, { session: 't1' });
  const sizes = new Map(); let missing = 0, visitors = 0;
  for (let i = 0; i < c.hi; i++) { if (!c.alive[i]) continue; if (f.partyOf(i) < 0) missing++; else sizes.set(c.party[i], (sizes.get(c.party[i]) || 0) + 1); if (!c.steward[i]) visitors++; }
  const vals = [...sizes.values()], mean = [...sizes.entries()].reduce((a, [, n]) => a + n, 0) / sizes.size;
  ok(missing === 0, `every one of ${c.active} people has a party (${sizes.size} parties)`);
  ok(Math.min(...vals) >= 1 && Math.max(...vals) <= 5, `party sizes ${Math.min(...vals)}..${Math.max(...vals)}`);
  const hist = [0, 0, 0, 0, 0, 0]; for (const n of vals) hist[n]++;
  ok(mean > 2.2 && mean < 2.9, `mean party size ${mean.toFixed(2)} (sizes 1..5: ${hist.slice(1).join('/')})`);
  let cross = 0, far = 0; const zoneOf = new Map(), mem = new Map();
  for (let i = 0; i < c.hi; i++) if (c.alive[i] && !c.steward[i]) { const p = c.party[i]; (mem.get(p) || mem.set(p, []).get(p)).push(i); }
  for (const l of mem.values()) { if (new Set(l.map(i => c.zone[i])).size > 1) cross++; for (const i of l) for (const j of l) if (Math.hypot(c.hx[i] - c.hx[j], c.hy[i] - c.hy[j]) > 14) far++; }
  ok(cross === 0, 'a party never spans two zones');
  ok(far === 0, 'friends have homes within 14 m of each other (7 m of the first)');
}

// 2. determinism: same crowd with and without the feed (parties, beacons every tick, payments)
{
  const a = mk(), b = mk(), f = new FeedCore(b, { session: 't2' });
  let beaconRows = 0, pays = 0, late = 0;
  for (let s = 0; s < steps(300); s++) {
    a.step(); b.step();
    if (s % 30 === 29) { const body = f.build(s * DT); beaconRows += body.beacons.length; pays += body.payments.length; }
  }
  let same = a.hi === b.hi; for (let i = 0; same && i < a.hi; i++) if (a.x[i] !== b.x[i] || a.y[i] !== b.y[i] || a.uid[i] !== b.uid[i]) same = false;
  ok(a.hash() === b.hash() && same, `crowd hash and every position identical after 300 s with and without the feed (${a.hash()})`);
  ok(beaconRows > 600 && pays > 0, `beacons (${beaconRows} rows in 300 ticks) and payments (${pays}) were generated`);
  for (let i = 0; i < b.hi; i++) if (b.alive[i] && f.partyOf(i) < 0) late++;
  ok(late <= 8 * 3, `people who arrived late get a party within ${f.minAge} s (${late} still waiting)`);
}

// 3. tick body and beacons
{
  const c = mk(), f = new FeedCore(c, { session: 'abc' });
  const seen = new Set(); let body, recv = {}, rssi = [];
  for (let k = 1; k <= 5; k++) { body = f.build(k); for (const r of body.beacons) { seen.add(r[0]); recv[r[1]] = (recv[r[1]] || 0) + 1; rssi.push(r[2]); } if (k === 1) var first = body; }
  ok(first.session === 'abc' && first.seq === 1 && first.site === 'beachplease' && first.simulated === true && Array.isArray(first.payments) && Array.isArray(first.accept) && Array.isArray(first.arrived) && Array.isArray(first.gone), 'tick body has the FEED.md fields');
  const vis = []; for (let i = 0; i < c.hi; i++) if (c.alive[i] && c.steward[i] === 0) vis.push(c.uid[i]);
  ok(seen.size > 0.9 * vis.length && seen.size <= vis.length, `5 ticks hear ${seen.size} of ${vis.length} visitors (about 5% missed)`);
  ok(first.beacons.every(r => r[0] % 5 === 1) && body.beacons.every(r => r[0] % 5 === 0), 'each tick reports one fifth by uid % 5');
  ok(Object.keys(recv).every(k => ['R_front', 'R_back', 'R_bar1', 'R_bar2', 'R_field'].includes(k)) && recv.R_front > 0 && recv.R_back > 0 && recv.R_field > 0, `receivers heard: ${JSON.stringify(recv)}`);
  ok(Math.min(...rssi) >= -100 && Math.max(...rssi) <= -45 && rssi.every(Number.isInteger), `rssi in dBm ${Math.min(...rssi)}..${Math.max(...rssi)}`);
  ok(first.beacons.every(r => r.length === 4 && r[3] === c.party[c._slotOfUid(r[0])]), 'row = [pid, receiver, rssi, party]');
  // a walker changes receiver: send one front person to the sides, watch the receiver change
  const i = vis.map(u => c._slotOfUid(u)).find(i => c.zone[i] === 1);
  ok(c.zoneOfPoint(c.x[i], c.y[i]) === 1, 'person standing in the front pen');
  c.sendTo(i, 0, 0); for (let s = 0; s < steps(120); s++) c.step();
  ok(c.zoneOfPoint(c.x[i], c.y[i]) !== 1, 'the same person, 120 s later, is outside the front area (heard by another receiver)');
  const mid = mk(), g = new FeedCore(mid, { session: 'x' }); for (let s = 0; s < steps(600); s++) mid.step();
  let bodyP = null, n = 0; for (let k = 0; k < 600 && !n; k++) { for (let s = 0; s < 30; s++) mid.step(); bodyP = g.build(k); n = bodyP.payments.length; }
  const pay = g.payOut.length ? null : bodyP.payments[0];
  ok(n > 0 && bodyP.payments.every(p => /^B[12]-[123]$/.test(p.terminal) && p.bar === (p.terminal[1] === '1' ? 'bar1' : 'bar2') && p.amount >= 6 && Number.isInteger(p.amount) && p.pid > 0), `payments look right (${JSON.stringify(bodyP.payments[0])})`);
  void pay;
}

// 4. quests to named people: offer, party decision, the app answers, walk, arrive
{
  const c = mk(), f = new FeedCore(c, { session: 't4' });
  const back = []; for (let i = 0; i < c.hi; i++) if (c.alive[i] && !c.steward[i] && c.zone[i] === 2) back.push(i);
  const parties = new Map(); for (const i of back) (parties.get(c.party[i]) || parties.set(c.party[i], []).get(c.party[i])).push(c.uid[i]);
  const chosen = []; for (const [, u] of parties) { if (chosen.length + u.length > 200) break; chosen.push(...u); }
  const other = back.map(i => c.uid[i]).find(u => !chosen.includes(u));
  const ghost = 999999;
  f.handleReply({ offers: [{ quest: 'q1', from: 'back', to: 'bar1', title: 'Skip the queue', pids: [...chosen, ghost] }] });
  c.step();
  const q = c.quests[0];
  ok(q && q.appId === 'q1' && q.explicit && q.toZ === 3, 'one internal external quest per app quest id');
  ok(q.entries.length === chosen.length && q.entries.every(e => chosen.includes(e.uid)) && c.qid[c._slotOfUid(other)] === -1, `offered exactly the ${chosen.length} named people (unknown uid skipped, others untouched)`);
  f.handleReply({ offers: [{ quest: 'q1', from: 'back', to: 'bar1', title: 'x', pids: chosen.slice(0, 5) }] }); c.step();
  ok(q.entries.length === chosen.length, 'a repeated offer does not duplicate people');
  // busy people are skipped
  f.handleReply({ offers: [{ quest: 'q2', from: 'back', to: 'bar2', title: 'y', pids: chosen.slice(0, 10) }] }); c.step();
  ok(c.quests[1].entries.length === 0, 'people already busy with a quest are not offered another');
  // let parties decide
  const accepts = []; let t = 0;
  for (; t < steps(90); t++) { c.step(); if (t % 30 === 0) { const b = f.build(t * DT); accepts.push(...b.accept); } }
  const states = new Map(); for (const e of q.entries) (states.get(e.party) || states.set(e.party, new Set()).get(e.party)).add(e.state === 'pending' ? 'pending' : e.state === 'declined' ? 'no' : 'yes');
  ok([...states.values()].every(s => s.size === 1) && ![...states.values()].some(s => s.has('pending')), `all ${states.size} parties decided, each as a unit`);
  const yes = accepts.reduce((n, a) => n + a.pids.length, 0);
  ok(accepts.length > 3 && accepts.length < states.size, `${accepts.length} of ${states.size} parties said yes (${yes} people)`);
  ok(accepts.every(a => a.quest === 'q1' && a.pids.every(u => c.party[c._slotOfUid(u)] === a.party)), 'accept rows carry the quest, the party and only that party\'s pids');
  ok(q.entries.filter(e => e.state === 'yes').every(e => c.mode[e.i] !== 1 && c.zone[e.i] === 2), 'people who said yes do not walk until the app answers');
  // the app accepts all of them but one party is refused
  const refusedParty = accepts[0]; const goParties = accepts.slice(1);
  f.handleReply({ accepted: goParties.map(a => ({ quest: 'q1', pids: a.pids })), refused: [{ quest: 'q1', pids: refusedParty.pids, reason: 'full' }] });
  for (let s = 0; s < steps(150); s++) { c.step(); if (s % 30 === 0) f.build(t * DT), void 0; }
  const rows = { arrived: [], gone: [] };
  // arrival and gone rows were swallowed by the loop above: re-run on a fresh crowd below, here check states
  const cnt = {}; for (const e of q.entries) cnt[e.state] = (cnt[e.state] || 0) + 1;
  ok(refusedParty.pids.every(u => q.entries.find(e => e.uid === u).state === 'declined'), 'refused people stand down');
  ok((cnt.walking || 0) + (cnt.arrived || 0) + (cnt.served || 0) + (cnt.noshow || 0) + (cnt.full || 0) + (cnt.gone || 0) === yes - refusedParty.pids.length, `accepted people left their state 'yes': ${JSON.stringify(cnt)}`);
  ok(cnt.yes === undefined, 'nobody is left waiting');
  void rows;
}

// 5. arrival and no-show rows, closed quests, requeue after a failed post (fresh crowd, tick by tick)
{
  const c = mk(), f = new FeedCore(c, { session: 't5' });
  const back = []; for (let i = 0; i < c.hi; i++) if (c.alive[i] && !c.steward[i] && c.zone[i] === 2) back.push(c.uid[i]);
  f.handleReply({ offers: [{ quest: 'q9', from: 'back', to: 'front', title: 'Come to the front', pids: back.slice(0, 400) }] });
  const acc = [], arr = [], gone = [], seenArr = new Set(); let dup = 0;
  for (let t = 0; t < steps(240); t++) {
    c.step();
    if (t % 30 === 0) {
      const b = f.build(t * DT);
      if (b.accept.length) f.handleReply({ accepted: b.accept.map(a => ({ quest: a.quest, pids: a.pids })) });
      acc.push(...b.accept); gone.push(...b.gone);
      for (const r of b.arrived) { arr.push(r); if (seenArr.has(r.pid)) dup++; seenArr.add(r.pid); }
    }
  }
  const yes = acc.reduce((n, a) => n + a.pids.length, 0);
  ok(yes > 20, `${acc.length} parties (${yes} people) said yes among 400 offered`);
  ok(arr.length > 0.8 * (yes - gone.length) && dup === 0, `${arr.length} arrived rows, each person once (${gone.length} gone)`);
  ok(gone.length > 0 && gone.length < 0.25 * yes, `no-show parties report gone (${gone.length} of ${yes}, about 8% of parties)`);
  ok(arr.every(r => r.quest === 'q9') && arr.every(r => c.zone[c._slotOfUid(r.pid)] === 1), 'arrived people stand in the destination zone');
  const q = c.quests[0], inFront = c.countsInPolygons()[1];
  ok(c.tgt[1] === 560 + c.quests[0].accepted - c.quests[0].entries.filter(e => e.state === 'gone').length || inFront > 560, `front pen grew (${inFront} in pen, target ${c.tgt[1]})`);
  void q;
  // failed post: quest rows are kept, beacons dropped
  c.questEvents.push({ type: 'arrived', quest: 'qz', pid: 5 }, { type: 'gone', quest: 'qz', pid: 6 }, { type: 'accept', quest: 'qz', party: 3, uids: [5, 6] });
  const b1 = f.build(1); f.requeue(b1); const b2 = f.build(2);
  ok(b2.arrived.some(r => r.pid === 5) && b2.gone.some(r => r.pid === 6) && b2.accept.some(r => r.party === 3), 'unsent quest rows go again in the next tick');
  ok(b2.seq === b1.seq + 1, 'seq keeps counting');
  ok(LIMITS.quest_rows === 500 && LIMITS.beacons === 2000 && LIMITS.payments === 200, 'row limits match FEED.md');
}

// 6. closed: everyone still deciding stands down, walkers keep going
{
  const c = mk(), f = new FeedCore(c, { session: 't6' });
  const back = []; for (let i = 0; i < c.hi; i++) if (c.alive[i] && !c.steward[i] && c.zone[i] === 2) back.push(c.uid[i]);
  f.handleReply({ offers: [{ quest: 'q3', from: 'back', to: 'bar1', title: 't', pids: back.slice(0, 150) }] });
  let walkers = [], accepted = [];
  for (let t = 0; t < steps(60) && !accepted.length; t++) { c.step(); if (t % 30 === 0) accepted.push(...f.build(t * DT).accept); }
  f.handleReply({ accepted: [{ quest: 'q3', pids: accepted[0].pids }] }); for (let s = 0; s < 40; s++) c.step();   // one party walks
  walkers = accepted[0].pids;
  const before = c.quests[0].entries.filter(e => e.state === 'pending').length;
  f.handleReply({ closed: ['q3'] }); c.step();
  const st = c.quests[0].entries;
  ok(before > 20, `${before} still deciding when the quest closes`);
  ok(st.filter(e => e.state === 'pending' || e.state === 'yes').length === 0, 'closed: nobody is left deciding');
  ok(walkers.every(u => ['walking', 'arrived', 'noshow', 'full', 'served'].includes(st.find(e => e.uid === u).state)), 'people already walking keep going');
  for (let s = 0; s < steps(40); s++) c.step();
  ok(c.questEvents.every(e => e.type !== 'accept'), 'no new accepts after the quest closed');
  const n = f.questCounts(); ok(n.quests === 1 && n.offered === st.length, `questCounts ${JSON.stringify(n)}`);
  const m = f.markers(); ok(m.every(r => r[3] === 1 || r[3] === 2 || r[3] === 0) && m.length >= 1, `markers for the highlight: ${m.length}`);
}

console.log(fail ? `${fail} FAILED` : 'all passed');
process.exit(fail ? 1 : 0);
