// Crowd simulation: agents, zones, steering. Fixed time step, seeded, deterministic. No three.js imports.
// Ground coordinates are the Blender ones (x right, y towards the stage), metres.
import { buildSite, siteDef } from './site.js';

export const DT = 1 / 30;
export const ZONE = { SIDE: 0, FRONT: 1, BACK: 2, BAR1: 3, BAR2: 4 };
export const ZONE_NAMES = ['side', 'front', 'back', 'bar1', 'bar2'];
export const MODE = { SETTLED: 0, MOVING: 1, WANDER: 2, EXITING: 3 };
const CAP = 4800, MAXWP = 7;
const CELL = 0.5, CC = 2.0;   // neighbour grid and collider grid cell sizes; the grids span the site's area (site.js), set per instance in _alloc

export function mulberry32(seed) {
  let a = seed >>> 0;
  const f = function () { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  f.get = () => a; f.set = (s) => { a = s >>> 0; };
  return f;
}

export function pointInPoly(x, y, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i][0], yi = poly[i][1], xj = poly[j][0], yj = poly[j][1];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
export function polyArea(poly) { let s = 0; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) s += poly[j][0] * poly[i][1] - poly[i][0] * poly[j][1]; return Math.abs(s) / 2; }

function segSegDist(ax, ay, bx, by, cx, cy, dx, dy) {   // min distance between two segments
  const d1x = bx - ax, d1y = by - ay, d2x = dx - cx, d2y = dy - cy;
  const den = d1x * d2y - d1y * d2x;
  if (Math.abs(den) > 1e-12) {
    const t = ((cx - ax) * d2y - (cy - ay) * d2x) / den, u = ((cx - ax) * d1y - (cy - ay) * d1x) / den;
    if (t >= 0 && t <= 1 && u >= 0 && u <= 1) return 0;
  }
  return Math.min(ptSeg(ax, ay, cx, cy, dx, dy), ptSeg(bx, by, cx, cy, dx, dy), ptSeg(cx, cy, ax, ay, bx, by), ptSeg(dx, dy, ax, ay, bx, by));
}
function ptSeg(px, py, ax, ay, bx, by) {
  const dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy;
  let t = L2 > 0 ? ((px - ax) * dx + (py - ay) * dy) / L2 : 0; t = t < 0 ? 0 : t > 1 ? 1 : t;
  return Math.hypot(px - (ax + dx * t), py - (ay + dy * t));
}

// Smooth value noise in 0..1 (hashed lattice), used only by sites that define `organic` (see site.js); draws no random numbers.
function hash2(seed, i, j) { let h = Math.imul(i, 374761393) ^ Math.imul(j, 668265263) ^ Math.imul(seed, 2246822519); h = Math.imul(h ^ (h >>> 13), 1274126177); return ((h ^ (h >>> 16)) >>> 0) / 4294967296; }
function vnoise(seed, x, y) {
  const i = Math.floor(x), j = Math.floor(y); let fx = x - i, fy = y - j; fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy);
  const a = hash2(seed, i, j), b = hash2(seed, i + 1, j), c = hash2(seed, i, j + 1), d = hash2(seed, i + 1, j + 1);
  return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
}
const fbm = (seed, x, y) => 0.62 * vnoise(seed, x, y) + 0.38 * vnoise(seed + 101, x * 2.7, y * 2.7);
const sstep = (t) => t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t);

export class Crowd {
  constructor(opts = {}) {
    this.siteName = opts.site ?? 'default';   // 'default' or 'beachplease' (site.js)
    this.params = { front: 560, back: 470, total: 1400, barFill: 14, clump: 0.6, energy: 0.5, penW: 16, penD: 13, transferTime: 6, rush: 1,
      barFill1: -1, barFill2: -1, serviceMin: 6, serviceMax: 14, legacyRules: 0 };   // legacyRules 1: the queue and steering rules of captures made before 12 Dec (_assignHome, _queues, _move)   // per-bar queue targets (-1: follow barFill); seconds to serve one person
    this.onServed = null;   // optional callback (i, queueIndex) when the person at the front of a bar queue has been served (sensors.js)
    Object.assign(this.params, siteDef(this.siteName).defaults);   // a site may start with its own sliders (empty for the default site)
    this.seed = opts.seed ?? 7;
    this.stepCount = 0;
    this.time = 0;
    this.pending = [];
    this.history = [];
    this._alloc();
    this.reset(this.seed, opts.params);
  }

  _alloc() {
    const A = siteDef(this.siteName).area;
    this.bx0 = A[0]; this.by0 = A[1]; this.gw = Math.ceil((A[2] - A[0]) / CELL); this.gh = Math.ceil((A[3] - A[1]) / CELL);   // neighbour grid
    this.cx0 = A[0]; this.cy0 = A[1]; this.cgw = Math.ceil((A[2] - A[0]) / CC); this.cgh = Math.ceil((A[3] - A[1]) / CC);        // collider grid
    const GW = this.gw, GH = this.gh;
    const F = (n = CAP) => new Float64Array(n), I8 = () => new Int8Array(CAP);
    this.x = F(); this.y = F(); this.vx = F(); this.vy = F(); this.hx = F(); this.hy = F();
    this.v0 = F(); this.rad = F(); this.timer = F(); this.delay = F(); this.prop = F(); this.heading = F(); this.ftgt = F(); this.gid = new Int32Array(CAP);
    this.alive = new Uint8Array(CAP); this.zone = I8(); this.mode = I8(); this.sit = new Uint8Array(CAP); this.aux = I8();
    this.qslot = new Int16Array(CAP); this.uid = new Int32Array(CAP); this.wpn = new Uint8Array(CAP); this.wpi = new Uint8Array(CAP);
    this.wpx = new Float64Array(CAP * MAXWP); this.wpy = new Float64Array(CAP * MAXWP);
    this.px = F(); this.py = F(); this.elev = F(); this.steward = new Uint8Array(CAP); this.speed = F(); this.aux2 = new Uint8Array(CAP);
    this.hnext = new Int32Array(CAP); this.hcell = new Int32Array(CAP);
    this.head = new Int32Array(GW * GH);
    this.ncount = new Int32Array(GW * GH + 1); this.nitems = new Int32Array(CAP);
    this.nvx = F(); this.nvy = F();
    this.stuck = F();   // seconds a walking person has not moved while the straight way to their goal is blocked
    this.qid = new Int16Array(CAP);   // quest this person was last offered (-1: none); see quest()
    this.party = new Int32Array(CAP).fill(-1); this.partyUid = new Int32Array(CAP);   // friend group per slot, set by feed.js (a pure add-on: nothing here reads it); valid while partyUid[i] === uid[i]
    this.cgrid = null;
  }

  // ------------------------------------------------------------------ setup
  reset(seed = this.seed, params = {}) {
    this.seed = seed;
    this.rnd = mulberry32(seed * 7919 + 13);
    Object.assign(this.params, params);
    this.stepCount = 0; this.time = 0; this.pending = []; this.history = [];
    this.alive.fill(0); this.head.fill(-1); this.hi = 0; this.freeList = []; this.nextUid = 1;
    this.cnt = [0, 0, 0, 0, 0]; this.acc = 0; this.moveBudget = 0; this.flowRate = 0;
    this.quests = []; this.qdelta = [0, 0, 0, 0, 0]; this.qid.fill(-1);
    this.extQuest = new Map(); this.questEvents = []; this.party.fill(-1); this.partyUid.fill(0);   // explicit-people quests (feed.js), see questOfferTo
    this._site(this.params.penW, this.params.penD);
    this._fields();
    this._normaliseTargets();
    this._populate();
  }

  _site(w, d) {
    this.site = buildSite(w, d, this.siteName);
    const s = this.site;
    this.params.penW = s.penW; this.params.penD = s.penD;
    this.zonePolys = [null, s.pen, s.back, s.queues[0].poly, s.queues[1].poly];
    this.zoneArea = this.zonePolys.map(p => (p ? polyArea(p) : 0));
    this.qOwner = s.queues.map(q => new Int32Array(q.slots.length).fill(-1));
    // collider grid
    const CX0 = this.cx0, CY0 = this.cy0, CGW = this.cgw, CGH = this.cgh;
    this.cgrid = Array.from({ length: CGW * CGH }, () => []);
    const add = (kind, idx, x0, y0, x1, y1) => {
      const i0 = Math.max(0, Math.floor((x0 - 0.7 - CX0) / CC)), i1 = Math.min(CGW - 1, Math.floor((x1 + 0.7 - CX0) / CC));
      const j0 = Math.max(0, Math.floor((y0 - 0.7 - CY0) / CC)), j1 = Math.min(CGH - 1, Math.floor((y1 + 0.7 - CY0) / CC));
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) this.cgrid[j * CGW + i].push([kind, idx]);
    };
    s.pieces.forEach((p, k) => add(0, k, Math.min(p[0], p[2]), Math.min(p[1], p[3]), Math.max(p[0], p[2]), Math.max(p[1], p[3])));
    s.rects.forEach((r, k) => add(1, k, r[0], r[1], r[2], r[3]));
    s.circles.forEach((c, k) => add(2, k, c[0] - c[2], c[1] - c[2], c[0] + c[2], c[1] + c[2]));
    // route graph
    const n = s.nodes.length;
    const INF = 1e9;
    // four route graphs: edges that run through the pen / the back area are only usable by people going to or from that zone
    this.DM = []; this.NXM = [];
    for (let mask = 0; mask < 4; mask++) {
      const D = Array.from({ length: n }, () => new Float64Array(n).fill(INF)), NX = Array.from({ length: n }, () => new Int16Array(n).fill(-1));
      for (let i = 0; i < n; i++) { D[i][i] = 0; NX[i][i] = i; }
      for (const [a, b, kind] of s.edges) {
        if ((kind === 'front' && !(mask & 1)) || (kind === 'back' && !(mask & 2))) continue;
        const L = Math.hypot(s.nodes[a].x - s.nodes[b].x, s.nodes[a].y - s.nodes[b].y);
        D[a][b] = D[b][a] = L; NX[a][b] = b; NX[b][a] = a;
      }
      for (let k = 0; k < n; k++) for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
        if (D[i][k] + D[k][j] < D[i][j]) { D[i][j] = D[i][k] + D[k][j]; NX[i][j] = NX[i][k]; }
      }
      this.DM.push(D); this.NXM.push(NX);
    }
    this.penBox = [-s.penW / 2 - 0.9, s.pen[0][1] - 0.9, s.penW / 2 + 0.9, -0.1];
  }

  _fields() {   // clump blobs (per zone) and sit blobs; from a separate stream so control changes do not shift the main stream
    const r = mulberry32(this.seed * 104729 + 5);
    const blobs = (x0, y0, x1, y1, n, nearStage) => {
      const b = [];
      for (let i = 0; i < n; i++) {
        const u = r(); const y = nearStage ? y1 - (y1 - y0) * Math.pow(r(), 1.5) : y0 + (y1 - y0) * r();
        b.push({ x: x0 + (x1 - x0) * r(), y, s: u < 0.45 ? 0.6 + 0.4 * r() : 1.5 + 2.4 * r(), w: 0.6 + 0.8 * r() });
      }
      return b;
    };
    const s = this.site;
    this._org = s.organic || null; this._orgSeed = (this.seed * 2654435 + 17) | 0;   // organic crowd shapes (Beach, Please! only), see _orgBack
    const bb = s.backBox, sa = s.sitArea;
    this.blobs = [null, blobs(-s.penW / 2, s.pen[0][1], s.penW / 2, -1, s.blobCount[0], true), blobs(bb[0], bb[1], bb[2], bb[3], s.blobCount[1], true), null, null];
    this.sitBlobs = [];
    for (let i = 0; i < 8; i++) this.sitBlobs.push({ x: sa[0] + (sa[2] - sa[0]) * r(), y: sa[1] + (sa[3] - sa[1]) * r(), s: 1.4 + 1.0 * r() });
  }

  _normaliseTargets() {
    const p = this.params, s = this.site;
    p.front = Math.max(0, Math.min(s.limits.front, Math.round(p.front)));
    p.back = Math.max(0, Math.min(s.limits.back, Math.round(p.back)));
    const capQ = s.queues.map(q => q.slots.length);
    const bf = [p.barFill1 >= 0 ? p.barFill1 : p.barFill, p.barFill2 >= 0 ? p.barFill2 : p.barFill];
    // qdelta: people quests have moved (source -1, destination +1), on top of the slider targets, so the dispatcher keeps them where they went
    const qd = this.qdelta || [0, 0, 0, 0, 0];
    this.tgt = [0, Math.max(0, p.front + qd[1]), Math.max(0, p.back + qd[2]), Math.min(capQ[0], Math.max(0, Math.round(bf[0]) + qd[3])), Math.min(capQ[1], Math.max(0, Math.round(bf[1]) + qd[4]))];
    const used = this.tgt[1] + this.tgt[2] + this.tgt[3] + this.tgt[4];
    p.total = Math.max(Math.round(p.total), used + 14);   // 8 stewards and 6 performers are always on site
    if (p.total > s.limits.total) p.total = s.limits.total;
    this.tgt[0] = Math.max(0, p.total - used);
  }

  // ------------------------------------------------------------------ geometry queries
  zoneOfPoint(x, y) {
    for (let z = 1; z <= 4; z++) if (pointInPoly(x, y, this.zonePolys[z])) return z;
    return 0;
  }

  _blockedPoint(x, y, m) {
    const gi = Math.floor((x - this.cx0) / CC), gj = Math.floor((y - this.cy0) / CC);
    if (gi < 0 || gj < 0 || gi >= this.cgw || gj >= this.cgh) return false;
    const s = this.site;
    for (const [k, idx] of this.cgrid[gj * this.cgw + gi]) {
      if (k === 0) { const p = s.pieces[idx]; if (ptSeg(x, y, p[0], p[1], p[2], p[3]) < m + 0.05) return true; }
      else if (k === 1) { const r = s.rects[idx]; if (x > r[0] - m && x < r[2] + m && y > r[1] - m && y < r[3] + m) return true; }
      else { const c = s.circles[idx]; if (Math.hypot(x - c[0], y - c[1]) < c[2] + m) return true; }
    }
    return false;
  }

  segBlocked(ax, ay, bx, by, m = 0.2) {
    const s = this.site;
    for (const p of s.pieces) if (segSegDist(ax, ay, bx, by, p[0], p[1], p[2], p[3]) < m) return true;
    const sx0 = Math.min(ax, bx), sx1 = Math.max(ax, bx), sy0 = Math.min(ay, by), sy1 = Math.max(ay, by);
    for (const r of s.rects) {   // segment vs expanded rect (sampled, fine at this scale)
      if (sx1 <= r[0] - m || sx0 >= r[2] + m || sy1 <= r[1] - m || sy0 >= r[3] + m) continue;   // no sample can fall inside: skip (same result, much faster on a big site)
      const L = Math.hypot(bx - ax, by - ay), k = Math.max(2, Math.ceil(L / 0.4));
      for (let i = 0; i <= k; i++) { const x = ax + (bx - ax) * i / k, y = ay + (by - ay) * i / k; if (x > r[0] - m && x < r[2] + m && y > r[1] - m && y < r[3] + m) return true; }
    }
    for (const c of s.circles) if (ptSeg(c[0], c[1], ax, ay, bx, by) < c[2] + m) return true;
    return false;
  }

  _insideSideForbidden(x, y) {   // keep side people off the pen and its barriers
    const b = this.penBox; return x > b[0] && x < b[2] && y > b[1] && y < b[3];
  }

  // ------------------------------------------------------------------ homes
  _cellOf(x, y) {
    const i = Math.floor((x - this.bx0) / CELL), j = Math.floor((y - this.by0) / CELL);
    return (i < 0 || j < 0 || i >= this.gw || j >= this.gh) ? -1 : j * this.gw + i;
  }
  _insertHome(i) { const c = this._cellOf(this.hx[i], this.hy[i]); this.hcell[i] = c; if (c < 0) return; this.hnext[i] = this.head[c]; this.head[c] = i; }
  _removeHome(i) {
    const c = this.hcell[i]; if (c < 0) return;
    let k = this.head[c], prev = -1;
    while (k >= 0) { if (k === i) { if (prev < 0) this.head[c] = this.hnext[k]; else this.hnext[prev] = this.hnext[k]; break; } prev = k; k = this.hnext[k]; }
    this.hcell[i] = -1;
  }
  _nearestHomeDist(x, y, cap) {
    const GW = this.gw, GH = this.gh, ci = Math.floor((x - this.bx0) / CELL), cj = Math.floor((y - this.by0) / CELL), r = Math.ceil(cap / CELL);
    let best = cap * cap;
    for (let j = Math.max(0, cj - r); j <= Math.min(GH - 1, cj + r); j++) for (let i = Math.max(0, ci - r); i <= Math.min(GW - 1, ci + r); i++) {
      for (let k = this.head[j * GW + i]; k >= 0; k = this.hnext[k]) { const dx = this.hx[k] - x, dy = this.hy[k] - y, d = dx * dx + dy * dy; if (d < best) best = d; }
    }
    return Math.sqrt(best);
  }

  // Organic crowd shapes (sites with an `organic` block): the back field gets ragged, unequal edges (each side retreats by its own noisy amount),
  // a left/right tilt and thick and thin patches; the pen gets a side bias, a thin back corner and patches; side groups get clumps and empty ground.
  // Pure functions of position and the seed: no random numbers are drawn, so no other stream moves.
  _orgBack(x, y) {
    const o = this._org.back, b = this.site.backBox, S = this._orgSeed;
    const ret = (e, t) => e[0] + e[1] * fbm(S + e[2], t / o.scale, e[2]);
    const m = sstep((x - (b[0] + ret(o.left, y))) / o.soft) * sstep(((b[2] - ret(o.right, y)) - x) / o.soft)
      * sstep(((b[3] - ret(o.near, x)) - y) / o.soft) * sstep((y - (b[1] + ret(o.far, x))) / o.soft);
    if (m <= 0) return 0;
    const p = fbm(S + 7, x / o.patch[0], y / o.patch[1]);
    return m * (o.lo + (o.hi - o.lo) * sstep((p - 0.25) / 0.5)) * (1 + o.tilt * x / (b[2] - b[0]) * 2);
  }
  _orgPen(x, y) {
    const o = this._org.pen, S = this._orgSeed, hw = this.site.penW / 2, yb = this.site.pen[0][1];
    const corner = 1 - o.cornerThin * Math.exp(-(((x - o.corner[0] * hw) / (o.cornerR[0] * hw)) ** 2 + ((y - (yb * o.corner[1])) / (o.cornerR[1] * -yb)) ** 2));
    const p = fbm(S + 31, x / o.patch, y / o.patch);
    return corner * (1 + o.tilt * x / hw) * (o.lo + (o.hi - o.lo) * sstep((p - 0.2) / 0.6));
  }
  _orgSide(x, y) {   // 0..1 acceptance for a loose-group person at (x, y)
    const o = this._org.side, S = this._orgSeed;
    const p = 0.65 * vnoise(S + 53, x / o.big, y / o.big) + 0.35 * vnoise(S + 59, x / o.small, y / o.small);
    return o.lo + (1 - o.lo) * sstep((p - o.at) / o.span);
  }

  _density(z, x, y) {   // placement weight in zone z, 0..~3
    const c = this.params.clump, s = this.site;
    if (z === ZONE.FRONT) {
      const f = (-1 - y) / s.penD;                      // 0 at the stage barrier, 1 at the rear
      let w = 0.45 + 1.7 * Math.pow(1 - f, 1.6);
      if (this._org) w *= this._orgPen(x, y);
      let fld = 0; for (const b of this.blobs[1]) { const d2 = (x - b.x) ** 2 + (y - b.y) ** 2; fld += b.w * Math.exp(-d2 / (2 * b.s * b.s)); }
      return w * ((1 - c) + c * (0.25 + 1.3 * Math.min(1, fld)));
    }
    if (z === ZONE.BACK) {
      const b = s.backBox, f = (b[3] - y) / s.backH;
      let w = 0.7 + 0.8 * (1 - f);
      if (this._org) { w *= this._orgBack(x, y); if (w <= 0) return 0; }
      if (s.backFenced) { const edge = Math.min(x - b[0], b[2] - x, y - b[1]); if (edge < 1.1) w += 1.0 * c; }   // rows along the barriers
      let fld = 0; for (const b of this.blobs[2]) { const d2 = (x - b.x) ** 2 + (y - b.y) ** 2; fld += b.w * Math.exp(-d2 / (2 * b.s * b.s)); }
      return w * ((1 - c) + c * (0.04 + 1.9 * Math.min(1, fld)));
    }
    return 1;
  }

  _sampleHome(z, sit = false) {
    const s = this.site, rnd = this.rnd;
    let x0, y0, x1, y1;
    if (z === ZONE.FRONT) { x0 = -s.penW / 2 + 0.3; x1 = s.penW / 2 - 0.3; y0 = s.pen[0][1] + 0.3; y1 = -1.3; }
    else if (z === ZONE.BACK) { x0 = s.backSample[0]; x1 = s.backSample[2]; y0 = s.backSample[1]; y1 = s.backSample[3]; }
    else {
      // side: pick a rect by area
      const SR = s.sideRects;
      const sw = this._org ? this._org.side.rectWeights : null;   // organic: some rects hold more people than their area suggests
      const aw = (k) => (SR[k][2] - SR[k][0]) * (SR[k][3] - SR[k][1]) * (sw ? sw[k] ?? 1 : 1);
      let tot = 0; for (let k = 0; k < SR.length; k++) tot += aw(k);
      let u = rnd() * tot, k = 0; for (; k < SR.length - 1; k++) { const a = aw(k); if (u < a) break; u -= a; }
      const r = SR[k];
      for (let t = 0; t < (this._org ? 90 : 40); t++) {
        const x = r[0] + (r[2] - r[0]) * rnd(), y = r[1] + (r[3] - r[1]) * rnd();
        if (this._blockedPoint(x, y, 0.3) || this._insideSideForbidden(x, y) || this._nearQueue(x, y)) continue;
        if (this._org && rnd() > this._orgSide(x, y)) continue;
        return { x, y, rect: k };
      }
      return { x: (r[0] + r[2]) / 2, y: (r[1] + r[3]) / 2, rect: k };
    }
    const c = this.params.clump;
    const K = sit ? 14 : Math.max(3, Math.round(18 - 16 * c));
    let best = null, bd = -1;
    for (let t = 0; t < K; t++) {
      let x, y, ok = false;
      for (let tries = 0; tries < 30 && !ok; tries++) {
        if (sit) { const b = this.sitBlobs[(rnd() * this.sitBlobs.length) | 0]; x = b.x + (rnd() + rnd() + rnd() - 1.5) * b.s * 1.3; y = b.y + (rnd() + rnd() + rnd() - 1.5) * b.s * 1.3; }
        else { x = x0 + (x1 - x0) * rnd(); y = y0 + (y1 - y0) * rnd(); if (rnd() * 3.2 > this._density(z, x, y)) continue; }
        if (x < x0 || x > x1 || y < y0 || y > y1) continue;
        if (this._blockedPoint(x, y, 0.28)) continue;
        if (sit && this._org && z === ZONE.BACK && rnd() > this._orgBack(x, y)) continue;   // sitters keep to the ragged outline too
        ok = true;
      }
      if (!ok) continue;
      const d = this._nearestHomeDist(x, y, sit ? 1.1 : 0.9);
      if (d > bd) { bd = d; best = { x, y, d }; }
      if (sit && bd > 0.85) break;
    }
    return best || { x: (x0 + x1) / 2 + (rnd() - 0.5) * 3, y: (y0 + y1) / 2 + (rnd() - 0.5) * 3 };
  }
  _nearQueue(x, y) { for (const q of this.site.queues) for (const p of q.poly) { /* cheap: poly bbox test below */ } for (const z of [3, 4]) { const poly = this.zonePolys[z]; if (pointInPoly(x, y, poly)) return true; } return false; }

  _assignHome(i, z) {
    const s = this.site;
    this._removeHome(i);
    if (z === ZONE.BAR1 || z === ZONE.BAR2) {
      // join at the back of the line (behind the last person), never in a gap at the front: until 12 Dec a newcomer took the
      // first free slot, so when the front slot was free for one step after a service, someone from across the site could
      // take it and the whole queue waited while they walked there (gaps of 1 to 3 minutes with no service)
      const qi = z - 3, own = this.qOwner[qi]; let last = -1;
      for (let m = own.length - 1; m >= 0; m--) if (own[m] >= 0) { last = m; break; }
      let k = this.params.legacyRules ? own.length : last + 1;
      if (k >= own.length) { k = 0; while (k < own.length && own[k] >= 0) k++; if (k >= own.length) k = own.length - 1; }
      own[k] = i; this.qslot[i] = k; this.hx[i] = s.queues[qi].slots[k][0]; this.hy[i] = s.queues[qi].slots[k][1];
      this.sit[i] = 0; this.timer[i] = this.params.serviceMin + (this.params.serviceMax - this.params.serviceMin) * this.rnd();
      return;
    }
    this.qslot[i] = -1;
    let sit = false;
    if (z === ZONE.BACK) sit = this.rnd() < 0.1 + 0.1 * this.params.clump;
    else if (z === ZONE.SIDE) sit = this.rnd() < 0.05;
    let h = this._sampleHome(z, sit && z === ZONE.BACK);
    if (z === ZONE.SIDE && this.alive[i] && this.hcell[i] !== undefined && (this.x[i] !== 0 || this.y[i] !== 0)) {   // a person sent to the sides picks a free spot near where they are
      for (let t = 0; t < 7; t++) { const h2 = this._sampleHome(z, false); if (Math.hypot(h2.x - this.x[i], h2.y - this.y[i]) < Math.hypot(h.x - this.x[i], h.y - this.y[i])) h = h2; }
    }
    this.hx[i] = h.x; this.hy[i] = h.y;
    this.aux[i] = h.rect ?? 0;
    this._insertHome(i);
    this.sit[i] = sit ? 1 : 0;
    this._assignFacing(i, z);
  }
  // Where a settled person looks: mostly at the stage (within about 35 degrees); about a third stand in groups of 2 to 5 facing each other.
  _assignFacing(i, z) {
    const r = this.rnd, g = (r() + r() + r() - 1.5) * 0.5;              // roughly normal, sd 0.25 rad
    this.ftgt[i] = Math.PI / 2 + Math.max(-0.61, Math.min(0.61, g * 1.5));
    this.gid[i] = -1;
    if (z === ZONE.BAR1 || z === ZONE.BAR2 || this.steward[i]) return;
    if (r() > (z === ZONE.SIDE ? 0.55 : 0.34)) return;
    const hx = this.hx[i], hy = this.hy[i], want = 1 + Math.floor(r() * 4);   // 1 to 4 partners
    const GW = this.gw, GH = this.gh, ci = Math.floor((hx - this.bx0) / CELL), cj = Math.floor((hy - this.by0) / CELL), R = Math.ceil(2.2 / CELL);
    const cand = [];
    for (let j = Math.max(0, cj - R); j <= Math.min(GH - 1, cj + R); j++) for (let k = Math.max(0, ci - R); k <= Math.min(GW - 1, ci + R); k++) {
      for (let m = this.head[j * GW + k]; m >= 0; m = this.hnext[m]) {
        if (m === i || !this.alive[m] || this.steward[m] || this.zone[m] !== z || this.gid[m] >= 0) continue;
        const d = Math.hypot(this.hx[m] - hx, this.hy[m] - hy); if (d < 2.2) cand.push([d, m]);
      }
    }
    if (!cand.length) return;
    cand.sort((a, b) => a[0] - b[0]);
    const mem = [i]; for (let q = 0; q < Math.min(want, cand.length); q++) mem.push(cand[q][1]);
    let cx = 0, cy = 0; for (const m of mem) { cx += this.hx[m]; cy += this.hy[m]; } cx /= mem.length; cy /= mem.length;
    const id = this.uid[i];
    for (const m of mem) {
      this.gid[m] = id;
      const dx = cx - this.hx[m], dy = cy - this.hy[m];
      if (Math.hypot(dx, dy) > 0.12) this.ftgt[m] = Math.atan2(dy, dx);
      else { const o = mem.find(q => q !== m); this.ftgt[m] = Math.atan2(this.hy[o] - this.hy[m], this.hx[o] - this.hx[m]); }
    }
  }
  _freeQueue(i) {
    const q = this.qslot[i]; if (q < 0) return;
    const z = this.zone[i]; if (z === ZONE.BAR1 || z === ZONE.BAR2) { const own = this.qOwner[z - 3]; if (own[q] === i) own[q] = -1; }
    this.qslot[i] = -1;
  }

  // ------------------------------------------------------------------ agents
  _spawn(x, y, z) {
    let i = this.freeList.length ? this.freeList.pop() : this.hi++;
    if (i >= CAP) { this.hi = CAP; return -1; }
    const r = this.rnd;
    this.alive[i] = 1; this.uid[i] = this.nextUid++; this.zone[i] = z; this.cnt[z]++;
    this.x[i] = x; this.y[i] = y; this.px[i] = x; this.py[i] = y; this.steward[i] = 0; this.elev[i] = 0; this.vx[i] = 0; this.vy[i] = 0;
    this.v0[i] = 1.05 + 0.4 * r(); this.rad[i] = 0.2 + 0.04 * r(); this.prop[i] = r(); this.timer[i] = 0; this.delay[i] = 0;
    this.mode[i] = MODE.SETTLED; this.aux2[i] = 0; this.heading[i] = Math.PI / 2; this.ftgt[i] = Math.PI / 2; this.gid[i] = -1; this.wpn[i] = 0; this.wpi[i] = 0; this.sit[i] = 0; this.qslot[i] = -1; this.hcell[i] = -1; this.speed[i] = 0; this.stuck[i] = 0; this.qid[i] = -1;
    return i;
  }
  _kill(i) {
    this._freeQueue(i); this._removeHome(i); this.cnt[this.zone[i]]--; this.alive[i] = 0; this.freeList.push(i);
  }

  _populate() {
    const s = this.site;
    for (let z = 1; z <= 4; z++) {
      for (let k = 0; k < this.tgt[z]; k++) {
        const i = this._spawn(0, 0, z); if (i < 0) break;
        this._assignHome(i, z);
        this.x[i] = this.px[i] = this.hx[i] + (this.rnd() - 0.5) * 0.1; this.y[i] = this.py[i] = this.hy[i] + (this.rnd() - 0.5) * 0.1;
        this.heading[i] = z === ZONE.FRONT || z === ZONE.BACK ? this.ftgt[i] : this._queueHeading(z);
      }
    }
    const spots = this._stewardSpots();
    for (let k = 0; k < Math.min(spots.length, this.tgt[0]); k++) {
      const i = this._spawn(spots[k][0], spots[k][1], 0); if (i < 0) break;
      this.steward[i] = 1; this.hx[i] = spots[k][0]; this.hy[i] = spots[k][1]; this._insertHome(i); this.heading[i] = spots[k][2];
    }
    for (const [px, py] of s.performers) {
      const i = this._spawn(px, py, 0); if (i < 0) break;
      this.steward[i] = 2; this.elev[i] = s.performerElev; this.hx[i] = px; this.hy[i] = py; this.heading[i] = -Math.PI / 2; this.mode[i] = MODE.SETTLED;
    }
    for (let k = this.cnt[0]; k < this.tgt[0]; k++) {
      const i = this._spawn(0, 0, 0); if (i < 0) break;
      this._assignHome(i, 0);
      this.x[i] = this.px[i] = this.hx[i]; this.y[i] = this.py[i] = this.hy[i]; this.heading[i] = this.gid[i] >= 0 ? this.ftgt[i] : this.rnd() * Math.PI * 2;
      if (!this.sit[i] && this.rnd() < 0.32) { this.mode[i] = MODE.WANDER; this.timer[i] = this.rnd() * 5; }
    }
    this.moveBudget = 0;
  }
  _stewardSpots() {
    const s = this.site, hw = s.penW / 2, yb = s.pen[0][1], g = s.gates, cy = -1 - s.penD / 2, out = [];
    const add = (x, y) => out.push([x, y, Math.atan2(cy - y, 0 - x)]);
    add(-(hw + 1.1), -1.5); add(hw + 1.1, -1.5); add(-(hw + 1.2), g.gy + g.gh + 0.9); add(hw + 1.2, g.gy - g.gh - 0.9);
    add(-(hw + 1.3), yb + 1.0); add(hw + 1.3, yb + 1.0); add(-(hw + 1.2), g.gy - g.gh - 1.0); add(hw + 1.2, g.gy + g.gh + 0.9);
    return out;
  }
  _queueHeading(z) {   // people in a line face its counter; a line may name two headings and draw one per person
    const q = this.site.queues[z - 3];
    return q.faces ? (this.rnd() < 0.5 ? q.faces[0] : q.faces[1]) : q.face;
  }

  // ------------------------------------------------------------------ routing
  _route(i, dest) {
    const s = this.site, N = s.nodes, n = N.length, px = this.x[i], py = this.y[i], hx = this.hx[i], hy = this.hy[i];
    this.wpn[i] = 0; this.wpi[i] = 0;
    const zfrom = this.zoneOfPoint(px, py);
    const mask = ((dest === ZONE.FRONT || zfrom === ZONE.FRONT) ? 1 : 0) | ((dest === ZONE.BACK || zfrom === ZONE.BACK) ? 2 : 0);
    const D = this.DM[mask], NX = this.NXM[mask];
    let entries;
    if (dest === ZONE.FRONT) entries = s.entries.front; else if (dest === ZONE.BACK) entries = s.entries.back;
    else if (dest === ZONE.BAR1) entries = s.entries.bar1; else if (dest === ZONE.BAR2) entries = s.entries.bar2;
    else entries = s.sideEntries;
    // already inside the destination zone area: walk straight
    if (dest >= 1 && zfrom === dest && !this.segBlocked(px, py, hx, hy, 0.15)) return;
    const vis = (x, y, k) => !this.segBlocked(x, y, N[k].x, N[k].y, 0.18);
    const startC = []; for (let k = 0; k < n; k++) if (Math.hypot(px - N[k].x, py - N[k].y) < 70 && vis(px, py, k)) startC.push(k);
    const goalC = []; for (const k of entries) if (vis(hx, hy, k)) goalC.push(k);
    let bestA = -1, bestB = -1, bc = 1e18;
    const SC = startC.length ? startC : N.map((_, k) => k), GC = goalC.length ? goalC : entries;
    for (const a of SC) for (const b of GC) {
      const c = Math.hypot(px - N[a].x, py - N[a].y) + D[a][b] + Math.hypot(hx - N[b].x, hy - N[b].y);
      if (c < bc) { bc = c; bestA = a; bestB = b; }
    }
    // direct line if it is free and shorter than the graph route
    if (bc > Math.hypot(px - hx, py - hy) * 1.02 && !this.segBlocked(px, py, hx, hy, 0.18)) return;
    const base = i * MAXWP; let cnt = 0, cur = bestA;
    const push = (k) => { if (cnt < MAXWP) { this.wpx[base + cnt] = N[k].x + (this.rnd() - 0.5) * 0.8; this.wpy[base + cnt] = N[k].y + (this.rnd() - 0.5) * 0.8; cnt++; } };
    push(cur);
    while (cur !== bestB && cnt < MAXWP) { cur = NX[cur][bestB]; if (cur < 0) break; push(cur); }
    this.wpn[i] = cnt;
  }

  _routeToExit(i) {
    const s = this.site, N = s.nodes, px = this.x[i], py = this.y[i], goal = s.ids.EN;
    const zf = this.zoneOfPoint(px, py), mask = (zf === ZONE.FRONT ? 1 : 0) | (zf === ZONE.BACK ? 2 : 0), D = this.DM[mask], NX = this.NXM[mask];
    this.wpn[i] = 0; this.wpi[i] = 0;
    let bestA = -1, bc = 1e18;
    for (let k = 0; k < N.length; k++) { if (this.segBlocked(px, py, N[k].x, N[k].y, 0.18)) continue; const c = Math.hypot(px - N[k].x, py - N[k].y) + D[k][goal]; if (c < bc) { bc = c; bestA = k; } }
    if (bestA < 0) bestA = 0;
    const base = i * MAXWP; let cnt = 0, cur = bestA;
    while (cnt < MAXWP) { this.wpx[base + cnt] = N[cur].x; this.wpy[base + cnt] = N[cur].y; cnt++; if (cur === goal) break; cur = NX[cur][goal]; if (cur < 0) break; }
    this.wpn[i] = cnt;
  }

  // send agent i to zone `dest` (assigns the new home now; the agent walks there)
  sendTo(i, dest, delay = 0) {
    const zo = this.zone[i];
    this._freeQueue(i); this.cnt[zo]--; this.zone[i] = dest; this.cnt[dest]++;
    this._retarget(i, dest, delay + (this.sit[i] ? 0.9 : 0));
  }
  _retarget(i, dest, delay) {
    this._assignHome(i, dest);
    this.aux2[i] = this.sit[i]; this.sit[i] = 0;      // sit down on arrival
    this.mode[i] = MODE.MOVING; this.v0[i] = (1.1 + 0.35 * this.rnd()) * this.params.rush;   // rush: walking speed factor for people sent to another zone
    this.delay[i] = delay;
    this._route(i, dest);
  }
  _targetsChanged() { this.flowRate = 0; }

  // ------------------------------------------------------------------ control
  set(params) {   // applied at the next step boundary
    this.pending.push({ step: this.stepCount, params: { ...params } });
  }
  _apply(p) {
    const P = this.params, old = { ...P };
    for (const k of Object.keys(p)) if (k in P && typeof p[k] === 'number' && isFinite(p[k])) P[k] = p[k];
    if (p.seed !== undefined && p.seed !== this.seed) { this.history.push({ step: this.stepCount, params: { ...p } }); this.reset(p.seed, P); return; }
    if (P.penW !== old.penW || P.penD !== old.penD) this._resizePen();
    if (P.clump !== old.clump) { /* new placements only */ }
    this._normaliseTargets();
    const imb = this._imbalance();
    this.flowRate = Math.max(2.5, imb / Math.max(2, P.transferTime * 0.7));
  }
  _imbalance() { let s = 0; for (let z = 0; z < 5; z++) s += Math.abs(this.cnt[z] - this.tgt[z]); return s / 2; }

  surge(share = 0.5) {   // move a share of the back area into the pen
    const n = Math.round(this.cnt[ZONE.BACK] * share);
    this.set({ front: this.params.front + n, back: this.params.back - n });
  }
  disperse(share = 0.5) {   // a share of the pen goes to the bar queues (as many as fit), the rest to the sides; a bar with its own barFill1/2 keeps it
    const n = Math.round(this.cnt[ZONE.FRONT] * share);
    this.set({ front: this.params.front - n, barFill: Math.max(this.params.barFill, Math.min(60, Math.ceil(n / 2))) });
  }

  _resizePen() {
    this._site(this.params.penW, this.params.penD);
    this._fields();
    this.penBox = [-this.site.penW / 2 - 0.9, this.site.pen[0][1] - 0.9, this.site.penW / 2 + 0.9, -0.1];
    // queues keep their slots (geometry is constant); re-home front people, move people standing in the new pen area out
    const spots = this._stewardSpots(); let sk = 0;
    for (let i = 0; i < this.hi; i++) {
      if (!this.alive[i]) continue;
      const z = this.zone[i];
      if (this.steward[i] === 2) continue;
      if (this.steward[i]) { const sp = spots[sk++ % spots.length]; this._removeHome(i); this.hx[i] = sp[0]; this.hy[i] = sp[1]; this._insertHome(i); this.x[i] = this.px[i] = sp[0]; this.y[i] = this.py[i] = sp[1]; this.heading[i] = sp[2]; continue; }
      if (z === ZONE.BAR1 || z === ZONE.BAR2) { this.qOwner[z - 3][this.qslot[i]] = i; continue; }
      const inBox = this.x[i] > this.penBox[0] && this.x[i] < this.penBox[2] && this.y[i] > this.penBox[1] && this.y[i] < this.penBox[3];
      if (z === ZONE.FRONT) {
        this._removeHome(i); this._assignHome(i, z); this.aux2[i] = 0; this.sit[i] = 0;
        if (!pointInPoly(this.x[i], this.y[i], this.site.pen)) { this.x[i] = this.px[i] = this.hx[i]; this.y[i] = this.py[i] = this.hy[i]; }
        else { this.mode[i] = MODE.MOVING; this.wpn[i] = 0; this.v0[i] = 1.1; }
      } else if (inBox) {
        this._removeHome(i); this._assignHome(i, z); this.x[i] = this.px[i] = this.hx[i]; this.y[i] = this.py[i] = this.hy[i]; this.mode[i] = MODE.SETTLED; this.vx[i] = this.vy[i] = 0;
      } else if (z === ZONE.BACK || z === ZONE.SIDE) { this._removeHome(i); this._insertHome(i); }
    }
    for (let i = 0; i < this.hi; i++) if (this.alive[i] && (this.zone[i] === ZONE.BAR1 || this.zone[i] === ZONE.BAR2)) this._removeHome(i), this._insertHome(i);
  }

  // ------------------------------------------------------------------ step
  _dispatch() {
    const tgt = this.tgt, cnt = this.cnt;
    this.moveBudget += this.flowRate * DT;
    let guard = 0;
    while (this.moveBudget >= 1 && guard++ < 40) {
      let src = -1, dst = -1, se = 0, de = 0;
      // do not count agents already walking out to the exit as present
      for (let z = 0; z < 5; z++) { const d = cnt[z] - tgt[z]; if (d > se) { se = d; src = z; } if (-d > de && (z < 3 || true)) { de = -d; dst = z; } }
      for (const z of [3, 4]) if (cnt[z] < tgt[z]) { dst = z; break; }
      if (src < 0 && dst < 0) { this.moveBudget = 0; break; }
      this.moveBudget -= 1;
      if (src < 0) {   // spawn at the entrance
        const sp = this.site.spawn, i = this._spawn(sp.x + (this.rnd() - 0.5) * sp.jx, sp.y - this.rnd() * sp.jy, dst); if (i < 0) break;
        this._retarget(i, dst, this.rnd() * 0.5);
        continue;
      }
      // choose the settled agent in src closest to the destination
      let anchor; const an = this.site.anchors;
      if (dst === ZONE.FRONT) anchor = [0, -1 - this.site.penD / 2]; else if (dst === ZONE.BACK) anchor = an.back;
      else if (dst === ZONE.BAR1) anchor = an.bar1; else if (dst === ZONE.BAR2) anchor = an.bar2;
      else if (dst >= 0) anchor = an.side; else anchor = an.out;
      if (dst === ZONE.SIDE || dst < 0) { anchor = src === ZONE.FRONT ? [(this.rnd() < 0.5 ? -1 : 1) * an.sideFromFront[0], an.sideFromFront[1]] : src === ZONE.BACK ? [(this.rnd() < 0.5 ? -1 : 1) * an.sideFromBack[0], an.sideFromBack[1]] : an.sideFromOther; }
      let bi = -1, bs = 1e18;
      for (let i = 0; i < this.hi; i++) {
        if (!this.alive[i] || this.steward[i] || this.zone[i] !== src || (this.mode[i] !== MODE.SETTLED && this.mode[i] !== MODE.WANDER)) continue;
        if (src >= 3 && this.qslot[i] !== -1 && this.qslot[i] !== this.qOwner[src - 3].length - 1 && this.qOwner[src - 3][this.qslot[i] + 1] >= 0) continue;
        let sc = (this._org && src === ZONE.BACK ? 0.5 * Math.abs(this.y[i] - anchor[1]) : Math.hypot(this.x[i] - anchor[0], this.y[i] - anchor[1])) + this.rnd() * 5;   // organic back: nearest rows first, whatever the x (a wide field is not emptied from its middle)
        if (this._org && (src === ZONE.BACK || src === ZONE.FRONT)) sc += this._org.pickBias * (Math.min(1, (src === ZONE.BACK ? this._orgBack(this.hx[i], this.hy[i]) : this._orgPen(this.hx[i], this.hy[i])) / 1.2));   // people in thin patches leave first, so clumps and ragged edges survive a transfer
        if (sc < bs) { bs = sc; bi = i; }
      }
      if (bi < 0) { this.moveBudget = Math.min(this.moveBudget, 0); break; }
      if (dst < 0) { this._exit(bi); } else this.sendTo(bi, dst, this.rnd() * 1.5);
    }
  }
  _exit(i) {
    this._freeQueue(i); this._removeHome(i); this.mode[i] = MODE.EXITING; this.sit[i] = 0; this.delay[i] = this.rnd(); this.v0[i] = 1.2 + 0.3 * this.rnd();
    this._routeToExit(i);
  }

  step() {
    // apply queued control changes at the step boundary
    if (this.pending.length) {
      const list = this.pending; this.pending = [];
      for (const c of list) {
        if (c.quest) { this.history.push({ step: this.stepCount, quest: c.quest }); this._startQuest(c.quest); }
        else if (c.questCmd) { this.history.push({ step: this.stepCount, questCmd: c.questCmd }); this._questCmd(c.questCmd); }
        else if (c.questExt) { this.history.push({ step: this.stepCount, questExt: c.questExt }); this._questExt(c.questExt); }
        else { this.history.push({ step: this.stepCount, params: c.params }); this._apply(c.params); }
      }
    }
    // despawn surplus / spawn deficits happen through _dispatch: surplus counts as excess in a zone with no deficit
    if (this.quests.length) this._questStep();
    this._dispatchExit();
    this._dispatch();
    this._queues();
    this._move();
    this.stepCount++; this.time += DT;
  }
  _dispatchExit() {   // zones above target with nowhere to send people: let them leave the site
    const cnt = this.cnt, tgt = this.tgt;
    let anyDef = false, ex = 0; for (let z = 0; z < 5; z++) { if (cnt[z] < tgt[z]) anyDef = true; if (cnt[z] > tgt[z]) ex += cnt[z] - tgt[z]; }
    if (anyDef || ex === 0) return;
    this.flowRate = Math.max(this.flowRate, 3);
  }

  _queues() {
    const s = this.site, legacy = this.params.legacyRules;
    for (let qi = 0; qi < 2; qi++) {
      const own = this.qOwner[qi], slots = s.queues[qi].slots;
      const serve = () => {
        const f = own[0];
        if (f >= 0 && this.mode[f] === MODE.SETTLED) {
          this.timer[f] -= DT;
          if (this.timer[f] <= 0 && this.cnt[qi + 3] > 0) { if (this.onServed) this.onServed(f, qi); if (this.qid[f] >= 0) this._questServed(f, qi + 3); this.sendTo(f, ZONE.SIDE, 0.1); }
        }
      };
      // serve first, then move the line up in the same step, so the free slot is at the back before anyone new joins
      // (until 12 Dec the front slot stayed free for one step, and with a full queue a newcomer was put in it)
      if (!legacy) serve();
      for (let k = 1; k < own.length; k++) {
        if (own[k] >= 0 && own[k - 1] < 0) {
          const i = own[k]; own[k - 1] = i; own[k] = -1; this.qslot[i] = k - 1; this.hx[i] = slots[k - 1][0]; this.hy[i] = slots[k - 1][1];
          if (this.mode[i] === MODE.SETTLED) { this.mode[i] = MODE.MOVING; this.wpn[i] = 0; this.v0[i] = 0.9; }
          // someone still walking to the line gets a new route to the new slot: until 12 Dec they kept the old one, and a
          // straight last leg from the pen could run into a barrier and stall the bar for good (legacyRules keeps the old rule)
          else if (this.mode[i] === MODE.MOVING && !legacy && this.segBlocked(this.x[i], this.y[i], this.hx[i], this.hy[i], 0.18)) this._route(i, qi + 3);
          this.delay[i] = Math.max(this.delay[i], 0.2 * this.rnd());
        }
      }
      if (legacy) serve();
    }
  }

  _gridBuild() {
    const nc = this.ncount; nc.fill(0);
    for (let i = 0; i < this.hi; i++) { if (!this.alive[i]) continue; const c = this._cellOf(this.x[i], this.y[i]); nc[(c < 0 ? 0 : c) + 1]++; }
    const GW = this.gw, GH = this.gh;
    for (let c = 0; c < GW * GH; c++) nc[c + 1] += nc[c];
    const fill = this._fill || (this._fill = new Int32Array(GW * GH));
    fill.fill(0);
    for (let i = 0; i < this.hi; i++) { if (!this.alive[i]) continue; const c0 = this._cellOf(this.x[i], this.y[i]), c = c0 < 0 ? 0 : c0; this.nitems[nc[c] + fill[c]++] = i; }
  }

  _move() {
    this._gridBuild();
    const nc = this.ncount, ni = this.nitems, x = this.x, y = this.y, vx = this.vx, vy = this.vy;
    const kv = 1 - Math.exp(-DT / 0.28), GW = this.gw, GH = this.gh, ST = this.site;
    for (let i = 0; i < this.hi; i++) {
      if (!this.alive[i]) continue;
      if (this.steward[i] === 2) { this.nvx[i] = this.nvy[i] = 0; continue; }
      const mode = this.mode[i];
      let dx = 0, dy = 0;       // desired velocity
      if (this.delay[i] > 0) { this.delay[i] -= DT; }
      else if (mode === MODE.SETTLED) {
        const ex = this.hx[i] - x[i], ey = this.hy[i] - y[i], d = Math.hypot(ex, ey);
        if (d > 0.03) { const sp = Math.min(0.5, d * 2.2); dx = ex / d * sp; dy = ey / d * sp; }
      } else if (mode === MODE.WANDER) {
        if (this.timer[i] > 0) { this.timer[i] -= DT; if (this.timer[i] <= 0) this._pickWander(i); }
        else {
          const ex = this.hx[i] - x[i], ey = this.hy[i] - y[i], d = Math.hypot(ex, ey);
          if (d < 0.5) { this.timer[i] = 1.5 + 6 * this.rnd(); } else { dx = ex / d * this.v0[i] * 0.95; dy = ey / d * this.v0[i] * 0.95; }
        }
      } else {   // MOVING or EXITING
        let tx, ty, last = false;
        if (this.wpi[i] < this.wpn[i]) { tx = this.wpx[i * MAXWP + this.wpi[i]]; ty = this.wpy[i * MAXWP + this.wpi[i]]; }
        else if (mode === MODE.EXITING) { tx = ST.exit[0]; ty = ST.exit[1]; last = true; }
        else { tx = this.hx[i]; ty = this.hy[i]; last = true; }
        const ex = tx - x[i], ey = ty - y[i], d = Math.hypot(ex, ey);
        if (!last && d < 0.9) { this.wpi[i]++; }
        else if (last && mode === MODE.EXITING && d < 1.5) { this._kill(i); continue; }
        else if (last && d < 0.25) {
          this.mode[i] = MODE.SETTLED;
          if (this.aux2[i]) { this.sit[i] = 1; this.aux2[i] = 0; }
          if (this.zone[i] === ZONE.SIDE && !this.sit[i] && this.rnd() < 0.3) { this.mode[i] = MODE.WANDER; this.timer[i] = 2 + 4 * this.rnd(); }
        } else { const sp = last ? Math.min(this.v0[i], d * 1.6 + 0.15) : this.v0[i]; dx = ex / d * sp; dy = ey / d * sp; }
        // stuck on the last leg against a barrier (the straight way is blocked and they have not moved for 2 s): plan a new route.
        // Until 12 Dec nobody re-planned, so one person pressed against a pen barrier could stall a bar queue for minutes.
        if (last && mode === MODE.MOVING && !this.params.legacyRules && d >= 0.25) {
          if (this.speed[i] < 0.08) {
            this.stuck[i] += DT;
            if (this.stuck[i] > 2 && this.segBlocked(x[i], y[i], tx, ty, 0.18)) { this.stuck[i] = 0; this._route(i, this.zone[i]); }
          } else this.stuck[i] = 0;
        }
      }
      // separation from neighbours
      let sx = 0, sy = 0;
      const c0 = this._cellOf(x[i], y[i]);
      if (c0 >= 0) {
        const ci = c0 % GW, cj = (c0 / GW) | 0, ri = this.rad[i], mi = mode === MODE.SETTLED || mode === MODE.WANDER;
        for (let j = Math.max(0, cj - 1); j <= Math.min(GH - 1, cj + 1); j++) for (let k = Math.max(0, ci - 1); k <= Math.min(GW - 1, ci + 1); k++) {
          const c = j * GW + k;
          for (let p = nc[c], e = nc[c + 1]; p < e; p++) {
            const o = ni[p]; if (o === i) continue;
            const ex = x[i] - x[o], ey = y[i] - y[o], d2 = ex * ex + ey * ey, R = ri + this.rad[o] + 0.06;
            if (d2 >= R * R) continue;
            let d = Math.sqrt(d2); if (d < 1e-4) { sx += (this.prop[i] - 0.5) * 0.2; sy += (this.prop[o] - 0.5) * 0.2; continue; }
            let f = (R - d) * 4.0;
            const mo = this.mode[o] === MODE.SETTLED || this.mode[o] === MODE.WANDER;
            if (mi && !mo) f *= 1.6; else if (!mi && mo) f *= 0.55;
            sx += ex / d * f; sy += ey / d * f;
          }
        }
        const m = Math.hypot(sx, sy); if (m > 1.3) { sx *= 1.3 / m; sy *= 1.3 / m; }
      }
      this.nvx[i] = vx[i] + (dx + sx - vx[i]) * kv; this.nvy[i] = vy[i] + (dy + sy - vy[i]) * kv;
      const m = Math.hypot(this.nvx[i], this.nvy[i]), cap = mode === MODE.SETTLED ? 0.9 : 1.9; if (m > cap) { this.nvx[i] *= cap / m; this.nvy[i] *= cap / m; }
    }
    for (let i = 0; i < this.hi; i++) {
      if (!this.alive[i]) continue;
      if (this.steward[i] === 2) { this.px[i] = x[i]; this.py[i] = y[i]; this.speed[i] = 0; continue; }
      vx[i] = this.nvx[i]; vy[i] = this.nvy[i];
      this.px[i] = x[i]; this.py[i] = y[i];
      x[i] += vx[i] * DT; y[i] += vy[i] * DT;
      this._collide(i);
      const sp = Math.hypot(this.vx[i], this.vy[i]);
      this.speed[i] += (sp - this.speed[i]) * 0.35;
      if (sp > 0.12) { const h = Math.atan2(vy[i], vx[i]); let dh = h - this.heading[i]; dh = Math.atan2(Math.sin(dh), Math.cos(dh)); this.heading[i] += dh * Math.min(1, DT * (sp > 0.5 ? 9 : 2.5)); }
      else if (this.mode[i] === MODE.SETTLED && this.zone[i] !== ZONE.BAR1 && this.zone[i] !== ZONE.BAR2) {
        // face the stage when standing around it
        const tx = this.zone[i] === ZONE.FRONT || this.zone[i] === ZONE.BACK || this.gid[i] >= 0 ? this.ftgt[i] : this.heading[i];
        let dh = tx - this.heading[i]; dh = Math.atan2(Math.sin(dh), Math.cos(dh)); this.heading[i] += dh * DT * 0.6;
      }
      const cl = ST.clamp; if (x[i] < cl[0]) x[i] = cl[0]; if (x[i] > cl[2]) x[i] = cl[2]; if (y[i] < cl[1]) y[i] = cl[1]; if (y[i] > cl[3]) y[i] = cl[3];
    }
  }

  _pickWander(i) {
    const SR = this.site.sideRects, r = SR[this.aux[i]] || SR[0];
    for (let t = 0; t < (this._org ? 60 : 20); t++) {
      const gx = r[0] + (r[2] - r[0]) * this.rnd(), gy = r[1] + (r[3] - r[1]) * this.rnd();
      if (this._blockedPoint(gx, gy, 0.3) || this._insideSideForbidden(gx, gy) || this._nearQueue(gx, gy)) continue;
      if (this._org && this.rnd() > this._orgSide(gx, gy)) continue;
      if (this.segBlocked(this.x[i], this.y[i], gx, gy, 0.2)) continue;
      this._removeHome(i); this.hx[i] = gx; this.hy[i] = gy; this._insertHome(i); return;
    }
    this.timer[i] = 2;
  }

  _collide(i) {
    const s = this.site, r = this.rad[i] + 0.04;
    for (let pass = 0; pass < 2; pass++) {
      const gi = Math.floor((this.x[i] - this.cx0) / CC), gj = Math.floor((this.y[i] - this.cy0) / CC);
      if (gi < 0 || gj < 0 || gi >= this.cgw || gj >= this.cgh) return;
      for (const [k, idx] of this.cgrid[gj * this.cgw + gi]) {
        let px = this.x[i], py = this.y[i];
        if (k === 0) {
          const p = s.pieces[idx], ax = p[0], ay = p[1], bx = p[2], by = p[3], dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy;
          let t = ((px - ax) * dx + (py - ay) * dy) / L2; t = t < 0 ? 0 : t > 1 ? 1 : t;
          const cx = ax + dx * t, cy = ay + dy * t; let ex = px - cx, ey = py - cy; const d = Math.hypot(ex, ey);
          if (d < r) {
            if (d < 1e-6) { const L = Math.sqrt(L2); ex = -dy / L; ey = dx / L; } else { ex /= d; ey /= d; }
            this.x[i] = cx + ex * r; this.y[i] = cy + ey * r;
            const vn = this.vx[i] * ex + this.vy[i] * ey; if (vn < 0) { this.vx[i] -= vn * ex; this.vy[i] -= vn * ey; }
          }
        } else if (k === 1) {
          const q = s.rects[idx], x0 = q[0] - r, y0 = q[1] - r, x1 = q[2] + r, y1 = q[3] + r;
          if (px > x0 && px < x1 && py > y0 && py < y1) {
            const dl = px - x0, dr = x1 - px, db = py - y0, dtp = y1 - py, m = Math.min(dl, dr, db, dtp);
            if (m === dl) { this.x[i] = x0; if (this.vx[i] > 0) this.vx[i] = 0; } else if (m === dr) { this.x[i] = x1; if (this.vx[i] < 0) this.vx[i] = 0; }
            else if (m === db) { this.y[i] = y0; if (this.vy[i] > 0) this.vy[i] = 0; } else { this.y[i] = y1; if (this.vy[i] < 0) this.vy[i] = 0; }
          }
        } else {
          const c = s.circles[idx]; const ex = px - c[0], ey = py - c[1], d = Math.hypot(ex, ey), R = c[2] + r;
          if (d < R) { const nx = d < 1e-6 ? 1 : ex / d, ny = d < 1e-6 ? 0 : ey / d; this.x[i] = c[0] + nx * R; this.y[i] = c[1] + ny * R; }
        }
      }
    }
  }

  // ------------------------------------------------------------------ queries
  // ------------------------------------------------------------------ quests
  // An offer goes to `offered` visitors standing in zone `from`, picked at random. Each decides on their own after a delay:
  //   chance = appeal x taste x walk, at most 0.95
  //   taste: fixed per person, 0.5 to 1.5 (some people like offers more than others)
  //   walk:  1 next to the destination, down to 0.4 at 75 m or more away
  // Of those who accept, a share `noShow` never go. The rest walk to `to` and stay there (front, back, side) or queue
  // and get served (bar1, bar2), then go to the sides like any served person. `slots` caps acceptances; a bar quest
  // also stops accepting when the queue is full. Draws come from the quest's own random stream, so a run without
  // quests is unchanged, and the same seed with the same quests gives the same crowd.
  quest(o = {}) {   // applied at the next step boundary, like set()
    const q = { from: o.from ?? 'back', to: o.to ?? 'bar1', offered: o.offered ?? 100, appeal: o.appeal ?? 0.5, decide_s: o.decide_s ?? 20,
      noShow: o.noShow ?? 0.1, slots: o.slots ?? 1e9, name: o.name ?? '', external: !!o.external };
    for (const k of ['from', 'to']) if (!ZONE_NAMES.includes(q[k])) throw new Error(`quest ${k} must be one of ${ZONE_NAMES.join(', ')}`);
    if (q.from === q.to) throw new Error('quest from and to must differ');
    this.pending.push({ step: this.stepCount, quest: q });
    return this.quests.length + this.pending.filter(c => c.quest).length - 1;   // the id it will get
  }
  _startQuest(o) {
    const id = this.quests.length, from = ZONE_NAMES.indexOf(o.from), to = ZONE_NAMES.indexOf(o.to);
    const r = mulberry32((this.seed * 2654435761 + (id + 1) * 40503) >>> 0);
    const poly = this.zonePolys[to];
    let ax = this.site.questAnchor[0], ay = this.site.questAnchor[1];   // the sides: a point near the entrance road
    if (poly) { ax = 0; ay = 0; for (const p of poly) { ax += p[0]; ay += p[1]; } ax /= poly.length; ay /= poly.length; }
    const cand = [];
    for (let i = 0; i < this.hi; i++) if (this._questFree(i) && this.zone[i] === from) cand.push(i);
    const n = Math.max(0, Math.min(Math.round(o.offered), cand.length));
    for (let k = 0; k < n; k++) { const j = k + Math.floor(r() * (cand.length - k)); const t = cand[k]; cand[k] = cand[j]; cand[j] = t; }
    const q = { id, ...o, fromZ: from, toZ: to, t0: this.time, entries: [], accepted: 0, r, closed: false };
    for (let k = 0; k < n; k++) {
      const i = cand[k], d = Math.hypot(this.x[i] - ax, this.y[i] - ay);
      const taste = 0.5 + r(), walk = Math.max(0.4, Math.min(1, 1 - 0.6 * d / 75));
      const p = Math.min(0.95, o.appeal * taste * walk);
      const at = this.time + 1 - Math.log(1 - r()) * o.decide_s;   // at least 1 s to read it
      q.entries.push({ i, uid: this.uid[i], p, at, roll: r(), noshow: r() < o.noShow, state: 'pending' });
      this.qid[i] = id;
    }
    this.quests.push(q);
  }
  _questFree(i) {   // a visitor standing or strolling, not already deciding on or walking to a quest
    if (!this.alive[i] || this.steward[i] || (this.mode[i] !== MODE.SETTLED && this.mode[i] !== MODE.WANDER)) return false;
    const id = this.qid[i]; if (id < 0) return true;
    const e = this.quests[id]?.entries.find(e => e.i === i && e.uid === this.uid[i]);
    return !e || !(e.state === 'pending' || e.state === 'yes' || e.state === 'walking' || (e.state === 'arrived' && this.quests[id].toZ >= 3));   // arrived in a queue: still busy
  }
  _questStep() {
    for (const q of this.quests) {
      if (q.explicit) this._partyStep(q);
      for (const e of q.entries) {
        if (e.state !== 'pending' && e.state !== 'walking') continue;
        const i = e.i;
        if (!this.alive[i] || this.uid[i] !== e.uid) { const was = e.state; e.state = 'gone'; if (q.explicit && was === 'walking') this._qEvent(q, e, 'gone'); continue; }
        if (e.state === 'walking') {
          if (this.zone[i] !== q.toZ) { e.state = 'gone'; this.qid[i] = -1; if (q.explicit) this._qEvent(q, e, 'gone'); continue; }
          if (this.mode[i] === MODE.SETTLED && this.delay[i] <= 0 && Math.hypot(this.x[i] - this.hx[i], this.y[i] - this.hy[i]) < 0.6) { e.state = 'arrived'; e.t_arrived = this.time; if (q.explicit) this._qEvent(q, e, 'arrived'); }
          continue;
        }
        if (q.external || this.time < e.at) continue;   // external: the app decides (questAccept / questClose)
        e.t_decided = this.time;
        if (this.zone[i] !== q.fromZ || (this.mode[i] !== MODE.SETTLED && this.mode[i] !== MODE.WANDER)) { e.state = 'gone'; this.qid[i] = -1; continue; }
        if (e.roll >= e.p) { e.state = 'declined'; this.qid[i] = -1; continue; }
        if (q.accepted >= q.slots) { e.state = 'closed'; this.qid[i] = -1; continue; }
        if (q.toZ >= 3 && this.tgt[q.toZ] >= this.site.queues[q.toZ - 3].slots.length) { e.state = 'full'; this.qid[i] = -1; continue; }
        q.accepted++;
        if (e.noshow) { e.state = 'noshow'; this.qid[i] = -1; continue; }
        this.qdelta[q.fromZ]--; this.qdelta[q.toZ]++; this._normaliseTargets();
        this.sendTo(i, q.toZ, 0.3);
        e.state = 'walking';
      }
    }
  }

  // External quests (linked to the app): the app's quest engine decides how many say yes; the crowd only picks who.
  // questAccept(id, n): n more offered people say yes, picked at random weighted by their own chance (taste x walk),
  // so people near the destination who like offers go first. questClose(id): everyone still deciding says no.
  questAccept(id, n) { this.pending.push({ step: this.stepCount, questCmd: { id, accept: Math.max(0, Math.round(n)) } }); }
  questClose(id) { this.pending.push({ step: this.stepCount, questCmd: { id, close: true } }); }
  _questCmd(c) {
    const q = this.quests[c.id]; if (!q) return;
    if (c.close) {
      q.closed = true;
      for (const e of q.entries) if (e.state === 'pending') { e.state = 'declined'; e.t_decided = this.time; if (this.qid[e.i] === q.id && this.uid[e.i] === e.uid) this.qid[e.i] = -1; }
      return;
    }
    for (let k = 0; k < c.accept; k++) {
      const pool = q.entries.filter(e => e.state === 'pending');
      if (!pool.length) break;
      let tot = 0; for (const e of pool) tot += e.p + 0.01;
      let u = q.r() * tot, e = pool[pool.length - 1];
      for (const x of pool) { u -= x.p + 0.01; if (u <= 0) { e = x; break; } }
      const i = e.i; e.t_decided = this.time;
      if (!this.alive[i] || this.uid[i] !== e.uid || this.zone[i] !== q.fromZ || (this.mode[i] !== MODE.SETTLED && this.mode[i] !== MODE.WANDER)) {
        e.state = 'gone'; if (this.alive[i] && this.uid[i] === e.uid) this.qid[i] = -1; k--; continue;   // pick someone else
      }
      if (q.toZ >= 3 && this.tgt[q.toZ] >= this.site.queues[q.toZ - 3].slots.length) { e.state = 'full'; this.qid[i] = -1; continue; }
      q.accepted++;
      this.qdelta[q.fromZ]--; this.qdelta[q.toZ]++; this._normaliseTargets();
      this.sendTo(i, q.toZ, 0.3 + q.r() * 1.5);
      e.state = 'walking';
    }
  }
  _questServed(i, z) {   // a quest person at the front of a bar queue has been served: the bar's extra place goes with them
    const q = this.quests[this.qid[i]], e = q && q.toZ === z && q.entries.find(e => e.i === i && e.uid === this.uid[i]);
    this.qid[i] = -1;
    if (!e || (e.state !== 'walking' && e.state !== 'arrived')) return;
    if (e.state === 'walking') { e.t_arrived = this.time; if (q.explicit) this._qEvent(q, e, 'arrived'); }
    e.state = 'served'; e.t_served = this.time;
    this.qdelta[z]--; this._normaliseTargets();   // sendTo(SIDE) follows: the bar target and count drop together, the sides gain one
  }
  // Explicit-people quests (feed.js): the app names WHO is offered a quest (by uid) and people decide party by party.
  //   questOfferTo(appId, {from, to, uids, name}): offer the quest to exactly these people (one internal external quest per appId,
  //     reused by later offers; people who are gone, stewards or already busy with a quest are skipped).
  //   A party (everyone offered the same quest who shares crowd.party) decides as a unit after an exponential delay (mean 12 s of
  //   sim time): one draw against the mean of the members' own chance (taste x walk). A yes does NOT walk yet: it queues an
  //   {type: 'accept', quest, party, uids} event for the app. questGo(appId, uids): the app said yes, these people walk
  //   (same start delay for the party; 8% of parties never go and report 'gone' after about 20 s). questStandDown: the app refused.
  //   questEnd(appId): everyone still deciding (or waiting for the app) stands down; walkers keep going.
  //   Events {type: 'accept'|'arrived'|'gone', quest, ...} are collected for drainQuestEvents(). All draws come from the quest's
  //   own stream, so a run without these calls is untouched.
  questOfferTo(appId, o = {}) {   // applied at the next step boundary, like quest()
    for (const k of ['from', 'to']) if (!ZONE_NAMES.includes(o[k])) throw new Error(`quest ${k} must be one of ${ZONE_NAMES.join(', ')}`);
    this.pending.push({ step: this.stepCount, questExt: { op: 'offer', appId: String(appId), from: o.from, to: o.to, uids: [...(o.uids || [])], name: o.name || '' } });
  }
  questGo(appId, uids) { this.pending.push({ step: this.stepCount, questExt: { op: 'go', appId: String(appId), uids: [...uids] } }); }
  questStandDown(appId, uids) { this.pending.push({ step: this.stepCount, questExt: { op: 'down', appId: String(appId), uids: [...uids] } }); }
  questEnd(appId) { this.pending.push({ step: this.stepCount, questExt: { op: 'end', appId: String(appId) } }); }
  drainQuestEvents() { const e = this.questEvents; this.questEvents = []; return e; }
  _qEvent(q, e, type) {
    if (e.sent === type || (type === 'gone' && e.sent === 'arrived')) return;
    e.sent = type; this.questEvents.push({ type, quest: q.appId, pid: e.uid });
  }
  _slotOfUid(uid) { for (let i = 0; i < this.hi; i++) if (this.alive[i] && this.uid[i] === uid) return i; return -1; }
  _questExt(c) {
    let q = this.extQuest.get(c.appId);
    if (c.op === 'offer') {
      if (!q) {
        const id = this.quests.length, r = mulberry32((this.seed * 2654435761 + (id + 1) * 40503) >>> 0);
        q = { id, from: c.from, to: c.to, offered: 0, appeal: 0.5, decide_s: 12, noShow: 0.08, slots: 1e9, name: c.name, external: true, explicit: true, appId: c.appId,
          fromZ: ZONE_NAMES.indexOf(c.from), toZ: ZONE_NAMES.indexOf(c.to), t0: this.time, entries: [], accepted: 0, r, closed: false, parties: new Map() };
        this.quests.push(q); this.extQuest.set(c.appId, q);
      }
      if (q.closed) return;
      const poly = this.zonePolys[q.toZ]; let ax = this.site.questAnchor[0], ay = this.site.questAnchor[1];
      if (poly) { ax = 0; ay = 0; for (const p of poly) { ax += p[0]; ay += p[1]; } ax /= poly.length; ay /= poly.length; }
      const slot = new Map(); for (const u of c.uids) slot.set(u, -1);
      for (let i = 0; i < this.hi; i++) if (this.alive[i] && slot.has(this.uid[i])) slot.set(this.uid[i], i);
      const r = q.r;
      for (const uid of c.uids) {
        const i = slot.get(uid); if (i === undefined || i < 0 || !this._questFree(i) || q.entries.some(e => e.uid === uid)) continue;
        const d = Math.hypot(this.x[i] - ax, this.y[i] - ay), taste = 0.5 + r(), walk = Math.max(0.4, Math.min(1, 1 - 0.6 * d / 75));
        const pid = this.partyUid[i] === uid && this.party[i] >= 0 ? this.party[i] : -uid;   // an unassigned person is a party of one
        let pa = q.parties.get(pid);
        if (pa && pa.state !== 'pending') { pa.state = 'pending'; pa.at = this.time + 1 - Math.log(1 - r()) * (q.decide_s - 1); pa.roll = r(); }   // a later offer to a party that already decided: it decides again
        if (!pa) { pa = { id: pid, at: this.time + 1 - Math.log(1 - r()) * (q.decide_s - 1), roll: r(), noshow: r() < q.noShow, delay: 0.3 + r() * 1.5, state: 'pending', goneAt: 0 }; q.parties.set(pid, pa); }
        q.entries.push({ i, uid, p: Math.min(0.95, q.appeal * taste * walk), at: pa.at, roll: 0, noshow: false, state: 'pending', party: pid });
        q.offered++; this.qid[i] = q.id;
      }
      return;
    }
    if (!q) return;
    if (c.op === 'end') {
      q.closed = true;
      for (const e of q.entries) if (e.state === 'pending' || e.state === 'yes') this._standDown(q, e);
      this.questEvents = this.questEvents.filter(e => !(e.type === 'accept' && e.quest === q.appId));   // a yes the app has not heard yet is withdrawn
      return;
    }
    const want = new Set(c.uids);
    for (const e of q.entries) {
      if (!want.has(e.uid)) continue;
      if (c.op === 'down') { if (e.state === 'pending' || e.state === 'yes') this._standDown(q, e); continue; }
      if (e.state !== 'yes') continue;   // go: only people who said yes and waited for the app
      const i = e.i, pa = q.parties.get(e.party); e.t_decided = e.t_decided ?? this.time;
      if (!this.alive[i] || this.uid[i] !== e.uid || (this.mode[i] !== MODE.SETTLED && this.mode[i] !== MODE.WANDER)) { e.state = 'gone'; if (this.alive[i] && this.uid[i] === e.uid) this.qid[i] = -1; this._qEvent(q, e, 'gone'); continue; }
      if (q.toZ >= 3 && this.tgt[q.toZ] >= this.site.queues[q.toZ - 3].slots.length) { e.state = 'full'; this.qid[i] = -1; this._qEvent(q, e, 'gone'); continue; }
      if (pa.noshow) { e.state = 'noshow'; this.qid[i] = -1; if (!pa.goneAt) pa.goneAt = this.time + 20; continue; }   // said yes, never goes: 'gone' after 20 s (_partyStep)
      q.accepted++;
      this.qdelta[this.zone[i]]--; this.qdelta[q.toZ]++; this._normaliseTargets();
      this.sendTo(i, q.toZ, pa.delay);
      e.state = 'walking';
    }
  }
  _standDown(q, e) { e.state = 'declined'; e.t_decided = this.time; if (this.alive[e.i] && this.uid[e.i] === e.uid && this.qid[e.i] === q.id) this.qid[e.i] = -1; }
  _partyStep(q) {   // parties whose time has come decide as a unit; no-show parties report 'gone'
    for (const pa of q.parties.values()) {
      if (pa.state === 'pending' && this.time >= pa.at && !q.closed) {
        const mem = [];
        for (const e of q.entries) {
          if (e.party !== pa.id || e.state !== 'pending') continue;
          const i = e.i;
          if (!this.alive[i] || this.uid[i] !== e.uid || (this.mode[i] !== MODE.SETTLED && this.mode[i] !== MODE.WANDER)) { e.state = 'gone'; if (this.alive[i] && this.uid[i] === e.uid) this.qid[i] = -1; continue; }
          mem.push(e);
        }
        pa.state = 'done';
        if (!mem.length) continue;
        let p = 0; for (const e of mem) p += e.p; p /= mem.length;
        if (pa.roll < p) {
          pa.state = 'yes'; for (const e of mem) { e.state = 'yes'; e.t_decided = this.time; }
          this.questEvents.push({ type: 'accept', quest: q.appId, party: pa.id < 0 ? -pa.id : pa.id, uids: mem.map(e => e.uid) });
        } else for (const e of mem) { e.state = 'declined'; e.t_decided = this.time; this.qid[e.i] = -1; }
      }
      if (pa.goneAt && this.time >= pa.goneAt) {
        pa.goneAt = 0;
        for (const e of q.entries) if (e.party === pa.id && e.state === 'noshow') this._qEvent(q, e, 'gone');
      }
    }
  }
  questStatus() {
    return this.quests.map(q => {
      const c = { pending: 0, declined: 0, walking: 0, arrived: 0, served: 0, noshow: 0, full: 0, closed: 0, gone: 0 };
      for (const e of q.entries) c[e.state]++;
      return { id: q.id, name: q.name, from: q.from, to: q.to, appeal: q.appeal, external: q.external, ended: q.closed, started_s: +q.t0.toFixed(2), offered: q.entries.length, accepted: q.accepted, ...c };
    });
  }
  questOf(i) {   // {id, state} of the person's current or last quest, or null
    const id = this.qid[i]; if (id < 0) return null;
    const e = this.quests[id]?.entries.find(e => e.i === i && e.uid === this.uid[i]);
    return e ? { id, state: e.state } : null;
  }

  countsInPolygons() {   // true counts: feet inside each zone polygon
    const c = [0, 0, 0, 0, 0];
    for (let i = 0; i < this.hi; i++) if (this.alive[i]) c[this.zoneOfPoint(this.x[i], this.y[i])]++;
    return c;
  }
  get active() { let n = 0; for (let i = 0; i < this.hi; i++) n += this.alive[i]; return n; }
  hash() {   // state fingerprint for determinism checks
    let h = 2166136261 >>> 0;
    const mix = (v) => { h ^= v | 0; h = Math.imul(h, 16777619) >>> 0; };
    for (let i = 0; i < this.hi; i++) if (this.alive[i]) { mix(this.uid[i]); mix(Math.round(this.x[i] * 1000)); mix(Math.round(this.y[i] * 1000)); mix(this.zone[i]); mix(this.mode[i]); mix(this.sit[i]); }
    return h >>> 0;
  }
}
