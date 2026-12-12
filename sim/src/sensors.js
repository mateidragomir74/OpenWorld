// Simulated payment terminals and festival-app GPS, observing a Crowd. No three.js. Every number here is simulated.
//
// Payments: a person at the front of a bar queue who finishes being served (crowd.js _queues) pays once, by wristband, at one
// of that bar's terminals. People who leave a queue from the back without being served do not pay.
// GPS: a fixed share of visitors (decided per person id, so a larger share keeps the same phones and adds more) have the app
// with location on. Each such phone reports a position every interval_s (with jitter); the error is a correlated 2D Gaussian
// whose size grows with crowd density, plus rare far outliers; a phone can drop out for good (battery saver, app closed).
//
// None of this draws from the crowd's random stream: separate mulberry32 streams, so turning sensors on or changing their
// settings never changes the crowd.
import { mulberry32, ZONE_NAMES, pointInPoly } from './crowd.js';
import { siteDef } from './site.js';

export const SENSOR_DEFAULTS = {
  seed: null,                 // null: the scenario seed
  truth_hz: 1,                // truth rows per simulated second (capture_fps must be a multiple)
  payments: {
    currency: 'RON',
    bars: { bar1: { terminals: ['B1-1', 'B1-2', 'B1-3'] }, bar2: { terminals: ['B2-1', 'B2-2', 'B2-3'] } },
    amount: { mean: 24, sd: 9, min: 6, round_to: 1 },
    wristband_share: 1.0,     // share of served people who pay by wristband (the festival is cashless: 1)
  },
  gps: {
    app_share: 0.30,          // visitors with the app installed (assumption, not festival data)
    location_share: 0.70,     // of those, share that allow location (assumption)
    interval_s: 15, interval_jitter_s: 3,
    accuracy_m: { open: 5, dense: 15, dense_at_per_m2: 3.0 },   // 68% radius the error is drawn from, by local density
    reported_accuracy_noise: 0.25,                              // phones misreport their accuracy (log-normal sd)
    correlation_s: 30,        // GPS error drifts slowly: AR(1) with this time constant
    outlier_share: 0.02, outlier_m: [25, 60],
    dropout_per_min: 0.01,    // chance per simulated minute that a reporting phone stops for good
    origin: { lat: 43.9500, lon: 28.6370, bearing_deg: 90 },    // site (0,0) and the compass bearing of +y (towards the stage)
  },
};

function merge(a, b) {
  if (b === undefined || b === null) return JSON.parse(JSON.stringify(a));
  if (typeof a !== 'object' || a === null || Array.isArray(a) || typeof b !== 'object' || Array.isArray(b)) return JSON.parse(JSON.stringify(b));
  const out = JSON.parse(JSON.stringify(a));
  for (const [k, v] of Object.entries(b)) out[k] = k in a ? merge(a[k], v) : JSON.parse(JSON.stringify(v));
  return out;
}
// site: the GPS origin comes from the site when it has one (beachplease: the real ground); a scenario's sensors.gps.origin still wins
export function sensorConfig(scnSensors, scnSeed, site = 'default') {
  const geo = siteDef(site).geo, base = geo ? merge(SENSOR_DEFAULTS, { gps: { origin: geo } }) : SENSOR_DEFAULTS;
  const c = merge(base, scnSensors || {});
  if (c.seed === null || c.seed === undefined) c.seed = scnSeed ?? 7;
  return c;
}

// stable per-id uniform in [0,1) (no state): used to decide who has the app, so shares are nested
function hashU(id, salt) {
  let h = (Math.imul(id ^ 0x9E3779B9, 0x85EBCA6B) ^ Math.imul(salt + 0x632BE5AB, 0xC2B2AE35)) >>> 0;
  h ^= h >>> 16; h = Math.imul(h, 0x7FEB352D) >>> 0; h ^= h >>> 15; h = Math.imul(h, 0x846CA68B) >>> 0; h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}
const hex = (u, n) => Math.floor(u * 2 ** 32).toString(16).padStart(8, '0').slice(0, n);

export function toLatLon(x, y, origin) {
  const b = origin.bearing_deg * Math.PI / 180, R = 6371008.8;
  const east = x * Math.cos(b) + y * Math.sin(b), north = -x * Math.sin(b) + y * Math.cos(b);
  const lat = origin.lat + north / R * 180 / Math.PI;
  const lon = origin.lon + east / (R * Math.cos(origin.lat * Math.PI / 180)) * 180 / Math.PI;
  return [lat, lon];
}

export class Sensors {
  constructor(crowd, cfg, sps = 30) {
    this.crowd = crowd; this.cfg = cfg; this.sps = sps;
    const s = cfg.seed >>> 0;
    this.rPay = mulberry32(s * 2654435761 + 101);
    this.rGps = mulberry32(s * 2246822519 + 202);
    this.payments = []; this.fixes = []; this.fixTruth = []; this.truthRows = [];
    this.servedCum = { bar1: 0, bar2: 0 }; this.paidCum = { bar1: 0, bar2: 0 }; this.revenueCum = { bar1: 0, bar2: 0 };
    this.fixCum = 0; this.payN = 0;
    this.zoneDensity = [0.3, 0, 0, 0, 0];
    const CAP = crowd.x.length;
    this.uidAt = new Int32Array(CAP).fill(-1); this.phone = new Uint8Array(CAP); this.nextT = new Float64Array(CAP);
    this.ex = new Float64Array(CAP); this.ey = new Float64Array(CAP); this.lastT = new Float64Array(CAP); this.dead = new Uint8Array(CAP);
    this.devId = new Array(CAP).fill('');
    crowd.onServed = (i, qi) => this._served(i, qi);
    for (let i = 0; i < crowd.hi; i++) if (crowd.alive[i]) this._newPerson(i);   // phones of the people already on site
  }

  detach() { if (this.crowd.onServed) this.crowd.onServed = null; }

  _served(i, qi) {
    const bar = qi === 0 ? 'bar1' : 'bar2', pc = this.cfg.payments, r = this.rPay;
    this.servedCum[bar]++;
    if (r() >= pc.wristband_share) return;
    const terms = (pc.bars[bar] && pc.bars[bar].terminals) || [bar];
    const a = pc.amount, g = Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());
    const step = a.round_to || 1, amount = Math.max(a.min, Math.round((a.mean + a.sd * g) / step) * step);
    const uid = this.crowd.uid[i];
    this.payN++; this.paidCum[bar]++; this.revenueCum[bar] += amount;
    this.payments.push({ t: this.crowd.stepCount / this.sps, payment_id: `P${String(this.payN).padStart(6, '0')}`,
      wristband_id: `WB-${hex(hashU(uid, this.cfg.seed + 7), 8)}`, terminal_id: terms[Math.floor(r() * terms.length) % terms.length],
      bar, amount, currency: pc.currency });
  }

  // once per truth tick: per-zone density (people per m2) for the GPS error model
  _densities(counts) {
    const c = this.crowd;
    for (let z = 1; z <= 4; z++) this.zoneDensity[z] = c.zoneArea[z] > 0 ? counts[z] / c.zoneArea[z] : 0;
    this.zoneDensity[0] = 0.3;   // open sand and paths around the zones
  }

  _newPerson(i) {
    const c = this.crowd, g = this.cfg.gps, uid = c.uid[i];
    this.uidAt[i] = uid; this.dead[i] = 0; this.ex[i] = 0; this.ey[i] = 0; this.lastT[i] = -1;
    const visitor = c.steward[i] === 0;
    this.phone[i] = visitor && hashU(uid, this.cfg.seed) < g.app_share && hashU(uid, this.cfg.seed + 1) < g.location_share ? 1 : 0;
    this.devId[i] = this.phone[i] ? `D-${hex(hashU(uid, this.cfg.seed + 3), 8)}` : '';
    this.nextT[i] = c.stepCount / this.sps + hashU(uid, this.cfg.seed + 5) * g.interval_s;   // phones are not in step
  }

  _gauss() { const r = this.rGps; return Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r()); }

  // after every crowd step
  afterStep() {
    const c = this.crowd, g = this.cfg.gps, t = c.stepCount / this.sps, r = this.rGps;
    const pDrop = 1 - Math.pow(1 - g.dropout_per_min, 1 / (60 * this.sps));
    for (let i = 0; i < c.hi; i++) {
      if (!c.alive[i]) continue;
      if (this.uidAt[i] !== c.uid[i]) this._newPerson(i);
      if (!this.phone[i] || this.dead[i]) continue;
      if (pDrop > 0 && r() < pDrop) { this.dead[i] = 1; continue; }
      if (t + 1e-9 < this.nextT[i]) continue;
      // error: AR(1) per axis with 68% radius = accuracy; accuracy from the density of the zone the person stands in
      const zi = c.zoneOfPoint(c.x[i], c.y[i]), A = g.accuracy_m;
      const acc = A.open + (A.dense - A.open) * Math.min(1, this.zoneDensity[zi] / A.dense_at_per_m2), sd = acc / 1.51;
      const dt = this.lastT[i] < 0 ? 1e9 : t - this.lastT[i], rho = g.correlation_s > 0 ? Math.exp(-dt / g.correlation_s) : 0, k = Math.sqrt(1 - rho * rho);
      this.ex[i] = rho * this.ex[i] + k * sd * this._gauss(); this.ey[i] = rho * this.ey[i] + k * sd * this._gauss();
      let fx = c.x[i] + this.ex[i], fy = c.y[i] + this.ey[i];
      if (r() < g.outlier_share) { const d = g.outlier_m[0] + (g.outlier_m[1] - g.outlier_m[0]) * r(), a = 2 * Math.PI * r(); fx += d * Math.cos(a); fy += d * Math.sin(a); }
      const rep = acc * Math.exp(g.reported_accuracy_noise * this._gauss());
      const [lat, lon] = toLatLon(fx, fy, g.origin);
      this.fixes.push({ t, device_id: this.devId[i], lat: lat.toFixed(7), lon: lon.toFixed(7), accuracy_m: +rep.toFixed(1) });   // 7 decimals, as phones report
      this.fixTruth.push({ t, device_id: this.devId[i], uid: c.uid[i], x_m: c.x[i], y_m: c.y[i], zone: ZONE_NAMES[zi], fix_x_m: fx, fix_y_m: fy });
      this.fixCum++; this.lastT[i] = t;
      this.nextT[i] = t + Math.max(1, g.interval_s + (2 * r() - 1) * g.interval_jitter_s);
    }
  }

  // a truth row at simulation time t (feet-in-polygon counts, queue state, sensor totals)
  truth(t) {
    const c = this.crowd, counts = c.countsInPolygons();
    this._densities(counts);
    let visitors = 0, phones = 0;
    const queue = [0, 0], waiting = [0, 0];
    for (let i = 0; i < c.hi; i++) {
      if (!c.alive[i]) continue;
      if (c.steward[i] === 0) visitors++;
      if (this.uidAt[i] === c.uid[i] && this.phone[i] && !this.dead[i]) phones++;
      const z = c.zone[i];
      if ((z === 3 || z === 4) && c.qslot[i] >= 0 && c.mode[i] !== 3) { queue[z - 3]++; if (c.mode[i] === 0) waiting[z - 3]++; }
    }
    const row = { t, step: c.stepCount, total_on_site: c.active, visitors, phones_reporting: phones, fixes_cum: this.fixCum };
    ZONE_NAMES.forEach((n, z) => { row[`count_${n}`] = counts[z]; });
    ['bar1', 'bar2'].forEach((b, k) => {
      row[`queue_${b}`] = queue[k]; row[`waiting_${b}`] = waiting[k]; row[`served_cum_${b}`] = this.servedCum[b];
      row[`paid_cum_${b}`] = this.paidCum[b]; row[`revenue_cum_${b}`] = this.revenueCum[b];
    });
    this.truthRows.push(row);
    return row;
  }

  zonesJson() {
    const c = this.crowd, out = { units: 'metres, site coordinates (x right of the camera, y towards the stage)', origin: this.cfg.gps.origin, zones: {} };
    for (let z = 1; z <= 4; z++) out.zones[ZONE_NAMES[z]] = { polygon_m: c.zonePolys[z].map(p => [+p[0].toFixed(3), +p[1].toFixed(3)]), area_m2: +c.zoneArea[z].toFixed(2) };
    out.site_bounds_m = c.site.clamp.slice();
    out.queue_serve_points_m = Object.fromEntries(c.site.queues.map(q => [q.name, q.serve]));
    return out;
  }
}

export { pointInPoly };
