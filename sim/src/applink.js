// Linked mode: the 3D crowd follows the app's quests. Active when the page is served by the app at /sim/ (same origin,
// organizer cookie) or opened with ?link=1 on the app's own address.
//
// The app's quest engine stays the one source of truth for how many people say yes. Every 1.5 s this reads the
// organizer snapshot and:
//   - a quest that turns active becomes a 3D quest (crowd.quest with external: true) offered to 3x its scaled slots
//     in the mapped source zone;
//   - each rise in the app's `accepted` count makes that many more 3D people say yes (scaled), picked by their own
//     chance (taste x walk), so the organizer card and the 3D read-out move together;
//   - a quest that closes or is rejected: everyone still deciding says no.
// The app runs on a faster clock (--speed 10) than the 3D crowd (real time), so only counts are mirrored, not timing.

const ZONE_MAP = { main_front: 'front', main_back: 'back', bar_sud: 'bar1', bar_nord: 'bar2' };   // as app/config/sensors.json
export const toSimZone = (appZone) => ZONE_MAP[appZone] || 'side';   // every other app zone is off this camera: people walk to the sides

export function startLink(sim, q) {
  const scale = Number(q.get('scale')) || 6.5;   // app people per 3D person (app main_front ~3600 vs 3D pen 560)
  const known = new Map();                       // app quest id -> { sid, sent }
  const link = { on: true, scale, error: null, quests: 0, lastT: null, line: 'linked to the app: connecting' };
  sim.link = link;
  sim.set({});   // starts the dispatcher's refill rate, so bar queues keep their length during a live session

  function syncQuest(aq) {
    let k = known.get(aq.id);
    const closed = aq.status === 'closed' || aq.status === 'rejected';
    if (!k) {
      if (aq.status !== 'active') return;
      const from = toSimZone(aq.source.id), to = toSimZone(aq.dest.id);
      if (from === to) { known.set(aq.id, { sid: -1, sent: 0 }); return; }   // both off camera: nothing to show
      const slots = Math.max(1, Math.ceil(aq.slots / scale));
      const sid = sim.quest({ from, to, external: true, offered: slots * 3, slots, name: aq.title || aq.id });
      k = { sid, sent: 0 }; known.set(aq.id, k);
    }
    if (k.sid < 0) return;
    const want = Math.round(aq.accepted / scale);
    if (want > k.sent) { sim.crowd.questAccept(k.sid, want - k.sent); k.sent = want; }
    if (closed && !k.closed) { sim.crowd.questClose(k.sid); k.closed = true; }
  }

  async function poll() {
    try {
      const r = await fetch('/api/snapshot', { credentials: 'same-origin', cache: 'no-store' });
      if (r.status === 401 || r.status === 403) throw new Error('open the organizer link first, then this page');
      if (!r.ok) throw new Error(`snapshot ${r.status}`);
      const s = await r.json();
      if (link.lastT !== null && s.t < link.lastT - 30) {   // the app's scenario was reset: close what we had, start over
        for (const k of known.values()) if (k.sid >= 0 && !k.closed) sim.crowd.questClose(k.sid);
        known.clear();
      }
      link.lastT = s.t;
      for (const aq of [...s.quests.active, ...s.quests.closed]) syncQuest(aq);
      link.quests = [...known.values()].filter(k => k.sid >= 0).length;
      link.error = null;
      link.line = `linked to the app (${s.clock}): ${s.quests.active.length} active quests, ${link.quests} shown here, 1 person here = ${scale} there`;
    } catch (e) {
      link.error = String(e.message || e);
      link.line = `linked to the app: ${link.error}`;
    }
    setTimeout(poll, 1500);
  }
  poll();
  return link;
}
