// Festival feed, the part that needs no browser: parties, wristband beacons, payments, the 1 s tick body and the reply handler.
// Wire contract: docs/FEED.md. No three.js. Everything here only READS the crowd (positions, zones, uids) and writes crowd.party;
// its random numbers come from its own mulberry32 streams, so the crowd's positions and hash are identical with or without it.
// The one thing that touches the crowd is the quest calls (questOfferTo / questGo / ...), which only exist in feed mode.
import { mulberry32, ZONE_NAMES } from './crowd.js';
import { SENSOR_DEFAULTS } from './sensors.js';

export const RECEIVERS = ['R_front', 'R_back', 'R_bar1', 'R_bar2', 'R_field'];
const RX_OF_ZONE = ['R_field', 'R_front', 'R_back', 'R_bar1', 'R_bar2'];          // by crowd zone index (side, front, back, bar1, bar2)
const PARTY_P = [0.22, 0.30, 0.22, 0.16, 0.10];                                    // sizes 1..5, mean 2.62
const MAX_FRIEND_M = 7;                                                            // friends' homes are at most this far from the first of them
export const LIMITS = { beacons: 2000, payments: 200, quest_rows: 500 };

const gauss = (r) => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());

export class FeedCore {
  constructor(crowd, o = {}) {
    this.crowd = crowd; this.site = o.site ?? 'beachplease';
    const seed = (o.seed ?? crowd.seed) >>> 0;
    this.rParty = mulberry32((seed ^ 0xA5F00D11) >>> 0);   // separate streams: the crowd's own stream is never drawn from
    this.rBeacon = mulberry32((seed ^ 0xBEAC0B22) >>> 0);
    this.rPay = mulberry32((seed ^ 0x9A1D0C33) >>> 0);
    this.session = o.session ?? Math.floor(Math.random() * 0xffffff).toString(16).padStart(6, '0');
    this.seq = 0; this.nextParty = 1; this.minAge = o.minAge ?? 8;
    const CAP = crowd.x.length;
    this.seenUid = new Int32Array(CAP); this.seenT = new Float64Array(CAP);   // when an unassigned person was first noticed
    this.payOut = []; this.qOut = { accept: [], arrived: [], gone: [] };
    this.stats = { payments: 0, beacons: 0, accepts: 0, arrived: 0, gone: 0, offers: 0, refused: 0, closed: 0 };
    // receivers sit in their zone (centroid); the field receiver is 'nearest of the others' for the distance term
    this.rxPos = [1, 2, 3, 4].map(z => { const p = crowd.zonePolys[z]; let x = 0, y = 0; for (const q of p) { x += q[0]; y += q[1]; } return [x / p.length, y / p.length]; });
    this.prevServed = crowd.onServed || null;
    this._hook = (i, qi) => { if (this.prevServed) this.prevServed(i, qi); this._served(i, qi); };
    crowd.onServed = this._hook;
    this.assignParties(true);
  }
  detach() { if (this.crowd.onServed === this._hook) this.crowd.onServed = this.prevServed; }

  // ------------------------------------------------------------------ parties
  // People whose HOMES are next to each other in the same zone are friends: greedy nearest neighbours, sizes 1..5 (mean ~2.6).
  // Stewards and performers are parties of one. Late arrivals wait `minAge` seconds (so a stream of newcomers can find each other),
  // then are grouped among themselves. all = true: group everybody who has no party yet now.
  assignParties(all = false) {
    const c = this.crowd, r = this.rParty, byZone = [[], [], [], [], []];
    for (let i = 0; i < c.hi; i++) {
      if (!c.alive[i] || c.partyUid[i] === c.uid[i]) continue;
      if (c.steward[i]) { this._set(i, this.nextParty++); continue; }
      if (this.seenUid[i] !== c.uid[i]) { this.seenUid[i] = c.uid[i]; this.seenT[i] = c.time; }
      if (all || c.time - this.seenT[i] >= this.minAge) byZone[c.zone[i]].push(i);
    }
    for (const list of byZone) {
      while (list.length) {
        const a = list.splice(Math.floor(r() * list.length), 1)[0];
        let u = r(), size = 1; for (let k = 0; k < 5; k++) { if (u < PARTY_P[k]) { size = k + 1; break; } u -= PARTY_P[k]; }
        const pid = this.nextParty++; this._set(a, pid);
        for (let k = 1; k < size && list.length; k++) {   // nearest remaining home
          let bi = 0, bd = 1e18; const ax = c.hx[a], ay = c.hy[a];
          for (let j = 0; j < list.length; j++) { const d = (c.hx[list[j]] - ax) ** 2 + (c.hy[list[j]] - ay) ** 2; if (d < bd) { bd = d; bi = j; } }
          if (bd > MAX_FRIEND_M * MAX_FRIEND_M) break;   // nobody close enough: a smaller party
          this._set(list.splice(bi, 1)[0], pid);
        }
      }
    }
  }
  _set(i, pid) { this.crowd.party[i] = pid; this.crowd.partyUid[i] = this.crowd.uid[i]; }
  partyOf(i) { const c = this.crowd; return c.partyUid[i] === c.uid[i] ? c.party[i] : -1; }

  // ------------------------------------------------------------------ payments
  _served(i, qi) {   // as sensors.js: one payment by wristband at one of the bar's terminals, amount ~ N(24, 9), min 6, whole lei
    const bar = qi === 0 ? 'bar1' : 'bar2', pc = SENSOR_DEFAULTS.payments, r = this.rPay, a = pc.amount;
    const terms = pc.bars[bar].terminals, g = gauss(r), step = a.round_to || 1;
    const amount = Math.max(a.min, Math.round((a.mean + a.sd * g) / step) * step);
    this.payOut.push({ terminal: terms[Math.floor(r() * terms.length) % terms.length], bar, amount, pid: this.crowd.uid[i] });
    if (this.payOut.length > 5000) this.payOut.splice(0, this.payOut.length - 5000);
  }

  // ------------------------------------------------------------------ beacons
  _rssi(x, y, z) {
    const r = this.rBeacon; let d;
    if (z > 0) d = Math.hypot(x - this.rxPos[z - 1][0], y - this.rxPos[z - 1][1]);
    else { d = 1e9; for (const p of this.rxPos) d = Math.min(d, Math.hypot(x - p[0], y - p[1])); }
    const v = -55 - 16 * Math.log10(Math.max(1, d)) + 3 * gauss(r);
    return Math.max(-100, Math.min(-45, Math.round(v)));
  }
  beacons(seq) {   // the fifth of the wristbands whose uid % 5 === seq % 5; about 5% of sightings are missed
    const c = this.crowd, r = this.rBeacon, rows = [], bucket = seq % 5;
    for (let i = 0; i < c.hi && rows.length < LIMITS.beacons; i++) {
      if (!c.alive[i] || c.steward[i] === 2 || c.uid[i] % 5 !== bucket || c.partyUid[i] !== c.uid[i]) continue;
      if (r() < 0.05) continue;
      const z = c.zoneOfPoint(c.x[i], c.y[i]);
      rows.push([c.uid[i], RX_OF_ZONE[z], this._rssi(c.x[i], c.y[i], z), c.party[i]]);
    }
    return rows;
  }

  // ------------------------------------------------------------------ tick
  // Body of POST /api/feed/tick. Quest rows are taken from the crowd's event queue; if the post fails call requeue(body) so they go again.
  build(t) {
    const c = this.crowd;
    this.assignParties(false);
    for (const e of c.drainQuestEvents()) {
      if (e.type === 'accept') this.qOut.accept.push({ quest: e.quest, party: e.party, pids: e.uids });
      else this.qOut[e.type].push({ quest: e.quest, pid: e.pid });
    }
    const seq = ++this.seq, beacons = this.beacons(seq), payments = this.payOut.splice(0, LIMITS.payments);
    let room = LIMITS.quest_rows; const take = (k) => { const n = Math.min(room, this.qOut[k].length); room -= n; return this.qOut[k].splice(0, n); };
    const accept = take('accept'), arrived = take('arrived'), gone = take('gone');
    this.stats.payments += payments.length; this.stats.beacons += beacons.length; this.stats.accepts += accept.length; this.stats.arrived += arrived.length; this.stats.gone += gone.length;
    return { session: this.session, seq, t: +t.toFixed(2), site: this.site, simulated: true, payments, beacons, accept, arrived, gone };
  }
  requeue(body) {   // the post failed: quest rows go again next tick (beacons and payments are dropped)
    for (const k of ['accept', 'arrived', 'gone']) this.qOut[k].unshift(...body[k]);
  }

  // ------------------------------------------------------------------ reply
  handleReply(rep) {
    const c = this.crowd;
    for (const o of rep.offers || []) { this.stats.offers++; c.questOfferTo(o.quest, { from: o.from, to: o.to, uids: o.pids, name: o.title }); }
    for (const a of rep.accepted || []) c.questGo(a.quest, a.pids);
    for (const a of rep.refused || []) { this.stats.refused += a.pids.length; c.questStandDown(a.quest, a.pids); }
    for (const q of rep.closed || []) { this.stats.closed++; c.questEnd(q); }
    for (const m of rep.commands || []) if (m && m.set && this.onCommand) this.onCommand(m);   // crowd settings from the app (calm, surge)
  }

  // ------------------------------------------------------------------ read-outs
  questCounts() {   // over the quests the app offered: how many people are in each state
    const n = { quests: 0, offered: 0, deciding: 0, accepted: 0, walking: 0, arrived: 0, declined: 0, gone: 0 };
    for (const q of this.crowd.quests) {
      if (!q.explicit) continue;
      n.quests++;
      for (const e of q.entries) {
        n.offered++;
        if (e.state === 'pending') n.deciding++;
        else if (e.state === 'yes') n.accepted++;
        else if (e.state === 'walking') n.walking++;
        else if (e.state === 'arrived' || e.state === 'served') n.arrived++;
        else if (e.state === 'declined') n.declined++;
        else n.gone++;   // gone, noshow, full
      }
    }
    return n;
  }
  // Highlight markers for the human viewer: [x, y, elev, kind, age_s], kind 0 amber (deciding), 1 cyan (accepted / walking), 2 green (arrived), declined: none.
  markers(out = []) {
    const c = this.crowd; out.length = 0;
    for (const q of c.quests) {
      if (!q.explicit) continue;
      for (const e of q.entries) {
        const i = e.i; if (!c.alive[i] || c.uid[i] !== e.uid || c.qid[i] !== q.id) continue;
        const s = e.state;
        if (s === 'pending') out.push([c.x[i], c.y[i], c.elev[i], 0, 0]);
        else if (s === 'yes' || s === 'walking') out.push([c.x[i], c.y[i], c.elev[i], 1, 0]);
        else if (s === 'arrived' || s === 'served') out.push([c.x[i], c.y[i], c.elev[i], 2, c.time - (e.t_arrived ?? c.time)]);
      }
    }
    return out;
  }
}

export { ZONE_NAMES };
