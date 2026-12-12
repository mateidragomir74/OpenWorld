// Site layout in Blender ground coordinates (metres): x right of the camera, y towards the stage, z up.
// Same site as spikes/5-synthetic-crowd/look_festival.py. No three.js imports: shared by the simulation and the scene.
// Two sites: 'default' (the small test ground below) and 'beachplease' (the real Beach, Please! 2026 ground, data in site_bp_data.js).
import { BP } from './site_bp_data.js';

export const CAM_BLENDER = { x: 0, y: -50, z: 22, pitchDeg: 35, lensMm: 24 };

export const STAGE = { x0: -16.5, y0: 0.0, x1: 16.5, y1: 10.5 };
export const TENTS = [  // cx, cy, sx, sy, height, wall sides
  { cx: -27.0, cy: -12.0, sx: 8, sy: 12, h: 2.6, walls: 'ne' },
  { cx: -27.0, cy: -26.0, sx: 8, sy: 9, h: 2.6, walls: 'w' },
  { cx: 27.0, cy: -8.0, sx: 7, sy: 9, h: 2.6, walls: 'en' },
  { cx: 27.5, cy: -24.0, sx: 7, sy: 8, h: 2.6, walls: 'e' },
  { cx: -13.5, cy: -19.7, sx: 5, sy: 5, h: 2.5, walls: 'sew' },   // sound desk, inside the back area
  { cx: -31.0, cy: 8.0, sx: 6, sy: 6, h: 2.6, walls: 'w' },
];
export const BAR_COUNTERS = [{ cx: 22.6, cy: -8.0, sx: 0.8, sy: 8 }, { cx: 23.3, cy: -24.0, sx: 0.8, sy: 7 }];
export const TOWERS = [{ x: -11.8, y: -5.0 }, { x: 11.8, y: -5.0 }];
export const PALMS = [[-17, 6, 6.5], [17, 7, 7.0], [-24, -3, 5.5], [24.5, -1, 6.0], [25, 14, 6.5], [-36, -6, 6.0], [-8, 12, 7], [9, 13, 6.5], [30, -32, 5.5]];
export const SOUND_DESK = { x: -13.5, y: -18.2 };

// areas where people may stand and walk outside the zones (x0, y0, x1, y1)
export const SIDE_RECTS = [
  [-22.4, -37.0, -16.9, -1.0], [16.9, -37.0, 22.0, -1.0],      // paths along the back area
  [-15.4, -13.6, -9.2, -1.8], [9.2, -13.6, 15.4, -1.8],        // beside the pen
  [-28.0, -45.5, 26.0, -36.0],                                  // entrance strip behind the back area
  [-58.0, -40.0, -32.5, 4.0],                                   // open sand beyond the left tents
];

export const BACK_POLY = [[-16, -34], [16, -34], [16, -14], [-16, -14]];
export const MAX_PEN_W = 30, MIN_PEN_W = 8, MAX_PEN_D = 13, MIN_PEN_D = 6;

function seg(a, b, bunting = false, kind = 'barrier') { return { a, b, bunting, kind }; }

// split barrier segments into collision pieces of at most 1.25 m
function splitPieces(barriers) {
  const pieces = [];
  for (const s of barriers) {
    const L = Math.hypot(s.b[0] - s.a[0], s.b[1] - s.a[1]), k = Math.max(1, Math.ceil(L / 1.25));
    for (let i = 0; i < k; i++) {
      pieces.push([s.a[0] + (s.b[0] - s.a[0]) * i / k, s.a[1] + (s.b[1] - s.a[1]) * i / k,
        s.a[0] + (s.b[0] - s.a[0]) * (i + 1) / k, s.a[1] + (s.b[1] - s.a[1]) * (i + 1) / k]);
    }
  }
  return pieces;
}

// bar queues: polyline of slots 0.62 m apart, slot 0 is served at the counter.
// Serpentine lanes, 0.62 m between people along a lane, 1 m between lanes.
function serpentine(name, y0, dy, xa, xb, lanes, serve) {
  const slots = [];
  for (let l = 0; l < lanes; l++) {
    const y = y0 + dy * l, from = l % 2 === 0 ? xa : xb, to = l % 2 === 0 ? xb : xa, n = Math.floor(Math.abs(to - from) / 0.62);
    for (let k = 0; k <= n; k++) slots.push([from + (to - from) * k / n, y]);
  }
  const xs = [xa, xb], m = 0.55, ylo = Math.min(y0, y0 + dy * (lanes - 1)) - m, yhi = Math.max(y0, y0 + dy * (lanes - 1)) + m;
  return { name, slots, serve, poly: [[Math.min(...xs) - m, ylo], [Math.max(...xs) + m, ylo], [Math.max(...xs) + m, yhi], [Math.min(...xs) - m, yhi]] };
}

// What the crowd model needs to know about a site besides the pen-dependent geometry (read by crowd.js; no site constants live there).
//   area: where people can be (neighbour and collider grids); clamp: position limits; back/backBox/backSample/backH/backFenced: the back zone
//   (polygon, its bounding box, the box homes are drawn from, depth for the density gradient, whether a fence runs around it);
//   blobCount [front, back]: clump blobs per zone; sitArea: where sitting groups form; sideRects: where side people stand and stroll;
//   limits: caps on the sliders; spawn/exit: where people arrive and leave; performers + performerElev: the six on the stage deck;
//   stage: stage deck rect; anchors: who is picked first when people are sent somewhere; questAnchor: the sides' point for quest walks;
//   geo: GPS origin {lat, lon, bearing_deg} or null (sensors.js uses its own default); defaults: starting params (empty: Crowd's own).
const DEFAULT_DEF = {
  name: 'default',
  area: [-64, -52, 48, 18], clamp: [-62, -51, 46, 16],
  penLimits: { minW: 8, maxW: 30, minD: 6, maxD: 13 },
  back: BACK_POLY, backFenced: true, backBox: [-16, -34, 16, -14], backSample: [-15.6, -33.6, 15.6, -14.5], backH: 20,
  blobCount: [26, 34], sitArea: [-13, -32.5, 13, -21.5], sideRects: SIDE_RECTS,
  limits: { front: 1200, back: 1200, total: 4600 },      // total: 4800 (the crowd's capacity) - 200
  spawn: { x: 0, y: -46.5, jx: 4, jy: 1.5 }, exit: [0, -47.5],
  performers: [[-5, 3.6], [-2.2, 4.6], [3.3, 4.3], [-4.6, 6.2], [5.8, 3.4], [0.2, 3.0]], performerElev: 1.5,
  stage: [STAGE.x0, STAGE.y0, STAGE.x1, STAGE.y1],
  anchors: { back: [0, -20], bar1: [14, -6], bar2: [18, -19], side: [0, -38], out: [0, -46], sideFromFront: [14, -10], sideFromBack: [18, -24], sideFromOther: [0, -46] },
  questAnchor: [0, -38],
  geo: null, defaults: {},
};
const BP_S = BP.sim;
const BP_DEF = {
  name: 'beachplease',
  area: BP_S.area, clamp: [BP_S.area[0] + 2, BP_S.area[1] + 1, BP_S.area[2] - 2, BP_S.area[3] - 2],
  penLimits: { minW: BP_S.pen.min_w, maxW: BP_S.pen.max_w, minD: BP_S.pen.min_d, maxD: BP_S.pen.max_d },
  back: BP_S.back, backFenced: false, backBox: [-40, -88, 40, -64], backSample: [-39.6, -87.6, 39.6, -64.5], backH: 24,
  blobCount: [60, 50], sitArea: BP_S.sit_area, sideRects: BP_S.side_rects,
  limits: { ...BP_S.limits },
  spawn: { x: BP_S.entrance[0], y: BP_S.entrance[1], jx: 4, jy: 1.5 }, exit: [BP_S.entrance[0], BP_S.entrance[1] - 1],
  performers: BP_S.performers, performerElev: BP.stage.deck_h,
  stage: BP.stage.deck,
  anchors: { back: [0, -76], bar1: [BP_S.counters[0].cx - 4.5, BP_S.counters[0].cy + 5.6], bar2: [BP_S.counters[1].cx + 13, BP_S.counters[1].cy + 9], side: [0, -130], out: BP_S.entrance, sideFromFront: [30, -25], sideFromBack: [45, -76], sideFromOther: BP_S.entrance },
  questAnchor: [0, -130],
  geo: { lat: BP.geo.lat, lon: BP.geo.lon, bearing_deg: BP.geo.bearing_y_deg }, defaults: { ...BP_S.defaults },
  // Organic crowd shapes (read by crowd.js _orgBack / _orgPen / _orgSide; absent on the default site, whose crowd is unchanged). Zone polygons stay as they are:
  // only where people stand inside them changes.
  //   back: each edge retreats from the zone box by [base, amplitude, noise id] metres along its length, so the outline is ragged and the two ends differ;
  //     soft: edge fade width; patch: size of thick/thin patches [x, y]; lo/hi: patch density range; tilt: left/right slope (negative: thinner on the left; x is the site's x, so left is -x)
  //   pen: tilt (positive: denser on the +x side), a thin corner (centre as a share of half width and depth, radii likewise, strength), patch size and range
  //   side: loose groups: big/small noise scale, lo: floor, at/span: where the clump threshold sits, rectWeights: extra weight per side rect
  //   pickBias: metres of extra distance a person in a thin patch is given when people are picked to leave a zone
  organic: {
    back: { scale: 9, soft: 2.5, patch: [13, 8], lo: 0.12, hi: 1.7, tilt: -0.35,
      left: [8, 16, 1], right: [0.5, 10, 2], near: [0.5, 8, 3], far: [0.5, 9, 4] },
    pen: { tilt: 0.55, corner: [-0.55, 0.85], cornerR: [0.55, 0.3], cornerThin: 0.85, patch: 7, lo: 0.55, hi: 1.35 },
    side: { big: 16, small: 5, lo: 0.04, at: 0.4, span: 0.3, rectWeights: [1.0, 0.45, 0.8, 0.55] },
    pickBias: 5,
  },
};
export const SITE_NAMES = ['default', 'beachplease'];
export function siteDef(name = 'default') {
  if (name === 'default') return DEFAULT_DEF;
  if (name === 'beachplease') return BP_DEF;
  throw new Error(`unknown site "${name}"; sites are ${SITE_NAMES.join(', ')}`);
}

// Everything that depends on the pen size.
export function buildSite(penW = 16, penD = 13, name = 'default') {
  if (name !== 'default') return buildBeachPlease(penW, penD);
  penW = Math.min(MAX_PEN_W, Math.max(MIN_PEN_W, penW));
  penD = Math.min(MAX_PEN_D, Math.max(MIN_PEN_D, penD));
  const hw = penW / 2, yFront = -1, yBack = -1 - penD;
  const pen = [[-hw, yBack], [hw, yBack], [hw, yFront], [-hw, yFront]];
  const gy = yFront - 0.69 * penD, gh = Math.min(2.5, penD * 0.25);        // side gate centre and half width
  const rh = Math.min(4, hw - 1);                                           // rear gate half width
  const bx = hw + 0.1, by0 = yFront + 0.2, by1 = yBack - 0.1;
  const barriers = [
    seg([-bx, by0], [bx, by0], true),
    seg([-bx, by0], [-bx, gy + gh], true), seg([-bx, gy - gh], [-bx, by1], true),
    seg([bx, by0], [bx, gy + gh], true), seg([bx, gy - gh], [bx, by1], true),
    seg([-bx, by1], [-rh, by1], true), seg([rh, by1], [bx, by1], true),
  ];
  if (bx < 16.1) {
    barriers.push(seg([-16.1, -14.1], [-bx, -14.1]), seg([bx, -14.1], [16.1, -14.1]));
  }
  barriers.push(seg([-16.1, -14.1], [-16.1, -22], true), seg([-16.1, -26], [-16.1, -34.2]),
    seg([16.1, -14.1], [16.1, -22], true), seg([16.1, -26], [16.1, -34.2]), seg([-16.1, -34.2], [16.1, -34.2], true));
  const pieces = splitPieces(barriers);
  const rects = [[STAGE.x0, STAGE.y0, STAGE.x1, STAGE.y1]];
  for (const t of TENTS) rects.push([t.cx - t.sx / 2 - 0.2, t.cy - t.sy / 2 - 0.2, t.cx + t.sx / 2 + 0.2, t.cy + t.sy / 2 + 0.2]);
  for (const c of BAR_COUNTERS) rects.push([c.cx - c.sx / 2, c.cy - c.sy / 2, c.cx + c.sx / 2, c.cy + c.sy / 2]);
  const circles = [];
  for (const t of TOWERS) circles.push([t.x, t.y, 0.5]);
  for (const p of PALMS) circles.push([p[0], p[1], 0.3]);

  const queues = [
    serpentine('bar1', -5.8, -1.0, 21.4, 13.2, 4, [22.3, -5.8]),      // 4 lanes of 14 = 56 people, east of the pen
    serpentine('bar2', -29.3, -1.0, 23.5, 29.0, 5, [23.3, -28.2]),    // 5 lanes of 9 = 45 people, south of the second counter
  ];
  queues[0].face = 0;                                  // heading of a person waiting in the line (0: towards +x); bar 2: either of two, drawn per person
  queues[1].faces = [0, -Math.PI / 2];

  // route graph (straight edges, all unblocked, checked by the self-test)
  const N = []; const E = [];
  const node = (name, x, y) => { N.push({ name, x, y }); return N.length - 1; };
  const edge = (a, b, k = null) => E.push([a, b, k]);
  const S0 = node('S0', -37, -38.5), S1 = node('S1', -19.3, -38.5), S2 = node('S2', 0, -38.5), S3 = node('S3', 19.3, -38.5), S4 = node('S4', 26, -38.5);
  const EN = node('EN', 0, -46.5);
  edge(S0, S1); edge(S1, S2); edge(S2, S3); edge(S3, S4); edge(EN, S2);
  const LC1 = node('LC1', -19.3, -24), LC2 = node('LC2', -19.3, -19.8), LC3 = node('LC3', -19.3, gy), LC4 = node('LC4', -19.3, -3.5);
  const RC1 = node('RC1', 19.3, -24), RC2 = node('RC2', 19.3, -16.2), RC3 = node('RC3', 19.3, gy), RC4 = node('RC4', 19.3, -3.5);
  edge(S1, LC1); edge(LC1, LC2); edge(LC2, LC3); edge(LC3, LC4);
  edge(S3, RC1); edge(RC1, RC2); edge(RC2, RC3); edge(RC3, RC4);
  const FL1 = node('FL1', -33.5, -19.8), FL2 = node('FL2', -38, -19.8), FL3 = node('FL3', -38, -35), FL4 = node('FL4', -38, -3);
  edge(LC2, FL1); edge(FL1, FL2); edge(FL2, FL3); edge(FL3, S0); edge(FL2, FL4);
  const BLi = node('BLi', -14.6, -24), BRi = node('BRi', 14.6, -24);
  edge(LC1, BLi, 'back'); edge(RC1, BRi, 'back');
  const topY = Math.min(-15.3, yBack - 1.2);
  const BTop = node('BTop', 0, topY), PRi = node('PRi', 0, yBack + 1.3);
  const BC = node('BC', 0, -27.5);
  edge(BTop, PRi, 'front'); edge(BTop, BC, 'back'); edge(BC, BLi, 'back'); edge(BC, BRi, 'back');
  const PLo = node('PLo', -hw - 1.4, gy), PRo = node('PRo', hw + 1.4, gy), PLi = node('PLi', -hw + 1.3, gy), PRi2 = node('PRi2', hw - 1.3, gy);
  edge(PLo, PLi, 'front'); edge(PRo, PRi2, 'front'); edge(LC3, PLo); edge(RC3, PRo); edge(PLi, PRi, 'front'); edge(PRi2, PRi, 'front');
  const BQ1 = node('BQ1', 20.4, -10.2), BQ2 = node('BQ2', 29.6, -35.2);
  edge(RC3, BQ1); edge(S4, BQ2);
  const entries = {
    front: [PRi, PLi, PRi2],
    back: [BTop, BLi, BRi],
    bar1: [BQ1, RC3], bar2: [BQ2, S4],
  };
  const sideEntries = N.map((n, i) => i).filter(i => !['PLi', 'PRi', 'PRi2'].includes(N[i].name));
  return { ...DEFAULT_DEF, penW, penD, pen, back: BACK_POLY, barriers, pieces, rects, circles, queues, counters: BAR_COUNTERS, gates: { gy, gh, rh }, nodes: N, edges: E, entries, sideEntries, ids: { EN, S2 } };
}

// ---------------------------------------------------------------------------------------------------------------------------
// Beach, Please! 2026 (Costinesti): the real ground at true scale. The field is open, so most trips are a straight line; the route
// graph only has to get people through the pen's gates (from either side, to homes on either side of the runway), around the VIP
// building and the counters to the two bar queues, and between the entrance and everywhere.
function buildBeachPlease(penW, penD) {
  const P = BP_DEF.penLimits;
  penW = Math.min(P.maxW, Math.max(P.minW, penW));
  penD = Math.min(P.maxD, Math.max(P.minD, penD));
  const hw = penW / 2, yFront = -1, yBack = -1 - penD;
  const pen = [[-hw, yBack], [hw, yBack], [hw, yFront], [-hw, yFront]];
  const gy = yFront - 0.69 * penD, gh = Math.min(2.5, penD * 0.25);        // side gate centre and half width
  const rx = hw / 2, rh = Math.min(4, rx - 1);                              // rear gates: centred at x = -rx and +rx, half width rh
  const bx = hw + 0.1, by0 = yFront + 0.2, by1 = yBack - 0.1;
  const ru = BP.stage.runway, rw = ru[2] + 0.2;                             // front barrier is broken where the runway crosses
  const barriers = [
    seg([-bx, by0], [-rw, by0], true), seg([rw, by0], [bx, by0], true),
    seg([-bx, by0], [-bx, gy + gh], true), seg([-bx, gy - gh], [-bx, by1], true),
    seg([bx, by0], [bx, gy + gh], true), seg([bx, gy - gh], [bx, by1], true),
    seg([-bx, by1], [-rx - rh, by1], true), seg([-rx + rh, by1], [rx - rh, by1], true), seg([rx + rh, by1], [bx, by1], true),
  ];                                                                         // no fence around the back zone
  const pieces = splitPieces(barriers);
  const rects = [BP.stage.deck.slice(), ru.slice()];
  for (const w of BP.stage.wings) rects.push(w.rect.slice());
  for (const b of BP.boxes) rects.push(b.rect.slice());
  for (const r of BP.rotated) {                                              // axis-aligned bounding box of the rotated block
    const a = r.angle_deg * Math.PI / 180, c = Math.abs(Math.cos(a)), sn = Math.abs(Math.sin(a));
    const hx = r.len / 2 * c + r.depth / 2 * sn, hy = r.len / 2 * sn + r.depth / 2 * c;
    rects.push([r.c[0] - hx, r.c[1] - hy, r.c[0] + hx, r.c[1] + hy]);
  }
  for (const c of BP_S.counters) rects.push([c.cx - c.sx / 2, c.cy - c.sy / 2, c.cx + c.sx / 2, c.cy + c.sy / 2]);
  const circles = [[BP.stage.runway_tip.c[0], BP.stage.runway_tip.c[1], BP.stage.runway_tip.r]];
  for (const d of BP.domes) circles.push([d.c[0], d.c[1], d.r]);
  for (const t of BP.trees) circles.push([t[0], t[1], 0.4]);
  const queues = BP_S.queues.map(q => serpentine(q.name, q.y0, q.dy, q.xa, q.xb, q.lanes, q.serve));
  queues[0].face = 0; queues[1].face = Math.PI;                              // bar 1's counter is east of its line, bar 2's west

  const N = [], E = [];
  const node = (name, x, y) => { N.push({ name, x, y }); return N.length - 1; };
  const edge = (a, b, k = null) => E.push([a, b, k]);
  // inside the pen (edges that touch these are 'front': only used by people going to or from the pen)
  const SLi = node('SLi', -hw + 1.3, gy), SRi = node('SRi', hw - 1.3, gy);
  const RLi = node('RLi', -rx, yBack + 1.3), RRi = node('RRi', rx, yBack + 1.3);
  const LF = node('LF', -rx, yFront - 0.25 * penD), RF = node('RF', rx, yFront - 0.25 * penD);
  // gates, outside
  const PLo = node('PLo', -hw - 1.4, gy), PRo = node('PRo', hw + 1.4, gy);
  const ROL = node('ROL', -rx, yBack - 1.3), ROR = node('ROR', rx, yBack - 1.3);
  edge(SLi, PLo, 'front'); edge(SRi, PRo, 'front'); edge(RLi, ROL, 'front'); edge(RRi, ROR, 'front');
  edge(SLi, LF, 'front'); edge(SRi, RF, 'front'); edge(SLi, RLi, 'front'); edge(SRi, RRi, 'front');
  edge(RLi, RRi, 'front');                                                   // behind the runway tip, never across the runway
  // open field around the pen
  const WA = node('WA', -47, gy), EA = node('EA', 47, gy), WB = node('WB', -47, -80), EB = node('EB', 47, -80);
  const RC = node('RC', 0, yBack - 6);
  edge(PLo, WA); edge(PRo, EA); edge(WA, WB); edge(EA, EB); edge(ROL, RC); edge(ROR, RC); edge(RC, WB); edge(RC, EB);
  // back zone (open) and the way to the entrance
  const BKc = node('BKc', 0, -76), BKw = node('BKw', -30, -76), BKe = node('BKe', 30, -76);
  edge(RC, BKc); edge(BKc, BKw); edge(BKc, BKe);
  const en = BP_S.entrance;
  const EN = node('EN', en[0], en[1]), EG = node('EG', en[0], en[1] + 15);    // EG: south of the buildings that flank the entrance
  edge(EN, EG); edge(EG, RC); edge(EG, WB); edge(EG, EB);
  // bar 1 (VIP side, east) and bar 2 (field east, west): approach nodes on three sides of each line
  const k1 = BP_S.counters[0];     // approach nodes sit at fixed offsets from the counter, so the queue can move with the data
  const BQ1n = node('BQ1n', k1.cx - 3.3, k1.cy - 1.8), BQ1w = node('BQ1w', k1.cx - 11.8, k1.cy - 6.9), BQ1s = node('BQ1s', k1.cx - 3.3, k1.cy - 12.3);
  edge(EB, BQ1n); edge(BQ1n, BQ1w); edge(BQ1w, BQ1s); edge(EG, BQ1s);
  const k2 = BP_S.counters[1];
  const BQ2e = node('BQ2e', k2.cx + 8.5, k2.cy + 8.3), BQ2n = node('BQ2n', k2.cx + 1, k2.cy + 12.8), BQ2s = node('BQ2s', k2.cx + 1, k2.cy + 3.8);
  edge(WB, BQ2e); edge(WB, BQ2n); edge(BQ2e, BQ2n); edge(BQ2e, BQ2s); edge(EG, BQ2s);
  const entries = {
    front: [SLi, SRi, RLi, RRi, LF, RF],
    back: [BKc, BKw, BKe],
    bar1: [BQ1w, BQ1n, BQ1s], bar2: [BQ2e, BQ2n, BQ2s],
  };
  const sideEntries = N.map((n, i) => i).filter(i => ![SLi, SRi, RLi, RRi, LF, RF].includes(i));
  return { ...BP_DEF, penW, penD, pen, barriers, pieces, rects, circles, queues, counters: BP_S.counters, gates: { gy, gh, rh, rx }, nodes: N, edges: E, entries, sideEntries, ids: { EN, S2: EG } };
}
