// Scene and props. Built in Blender coordinates (x right, y towards the stage, z up) inside a group rotated
// so that three.js sees (x, z, -y). No text, logos or flags anywhere.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { STAGE, TENTS, BAR_COUNTERS, TOWERS, PALMS } from './site.js';
import { BP } from './site_bp_data.js';

export const BP_ACCENT = '#ffa01a';
const col = (h) => new THREE.Color(h);
const _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _s = new THREE.Vector3(), _p = new THREE.Vector3(), _e = new THREE.Euler();

// Collects boxes / cylinders / pyramids / triangles into one merged geometry.
class Parts {
  constructor() { this.g = []; }
  _add(geo, m) { geo.applyMatrix4(m); this.g.push(geo.index ? geo : geo.toNonIndexed()); }
  box(c, sz, rz = 0, rx = 0) {
    _e.set(rx, 0, rz); _q.setFromEuler(_e); _m.compose(_p.set(c[0], c[1], c[2]), _q, _s.set(sz[0], sz[1], sz[2]));
    this._add(new THREE.BoxGeometry(1, 1, 1), _m);
  }
  beam(a, b, t) {   // box of thickness t from a to b
    const d = new THREE.Vector3(b[0] - a[0], b[1] - a[1], b[2] - a[2]), L = d.length();
    _q.setFromUnitVectors(new THREE.Vector3(1, 0, 0), d.normalize());
    _m.compose(_p.set((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2), _q, _s.set(L, t, t));
    this._add(new THREE.BoxGeometry(1, 1, 1), _m);
  }
  cyl(c, r0, r1, h, seg = 8) {   // base at c (z up), top radius r1
    _q.setFromEuler(_e.set(Math.PI / 2, 0, 0)); _m.compose(_p.set(c[0], c[1], c[2] + h / 2), _q, _s.set(1, 1, 1));
    this._add(new THREE.CylinderGeometry(r1, r0, h, seg), _m);
  }
  pyramid(c, sx, sy, h, top = 0.0) {   // base centre c, apex above; top = fraction of the base kept at the apex
    const g = new THREE.CylinderGeometry(Math.max(top, 0.0001) * 0.7071, 0.7071, h, 4, 1);
    g.rotateY(Math.PI / 4); g.rotateX(Math.PI / 2);
    _m.compose(_p.set(c[0], c[1], c[2] + h / 2), _q.identity(), _s.set(sx, sy, 1));
    this._add(g, _m);
  }
  tri(a, b, c) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute([...a, ...b, ...c], 3));
    const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], v = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    let nx = u[1] * v[2] - u[2] * v[1], ny = u[2] * v[0] - u[0] * v[2], nz = u[0] * v[1] - u[1] * v[0]; const nl = Math.hypot(nx, ny, nz) || 1; nx /= nl; ny /= nl; nz /= nl;
    g.setAttribute('normal', new THREE.Float32BufferAttribute([nx, ny, nz, nx, ny, nz, nx, ny, nz], 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 0.5, 1], 2));
    this.g.push(g);
  }
  geometry() { const gs = this.g.map(g => { const n = g.index ? g.toNonIndexed() : g; return n; }); const out = mergeGeometries(gs, false); gs.forEach(g => g.dispose()); return out; }
}

function mat(color, rough = 0.8, metal = 0, extra = {}) { return new THREE.MeshStandardMaterial({ color: col(color), roughness: rough, metalness: metal, ...extra }); }

// ---------------------------------------------------------------- small procedural textures
function noiseCanvas(w, h, seed, lo = 0, hi = 255) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const x = c.getContext('2d'), id = x.createImageData(w, h);
  let a = seed >>> 0; const r = () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  for (let i = 0; i < w * h; i++) { const v = lo + (hi - lo) * r(); id.data[i * 4] = id.data[i * 4 + 1] = id.data[i * 4 + 2] = v; id.data[i * 4 + 3] = 255; }
  x.putImageData(id, 0, 0); return c;
}

function makeGroundTexture(region) {
  const W = 3072, H = 2048, c = document.createElement('canvas'); c.width = W; c.height = H; const x = c.getContext('2d');
  x.fillStyle = '#cdb98f'; x.fillRect(0, 0, W, H);
  // coloured large-scale variation: noise at several scales, drawn upscaled with smoothing
  const octave = (cw, ch, seed, alpha, comp, tint) => {
    const n = noiseCanvas(cw, ch, seed); const t = document.createElement('canvas'); t.width = cw; t.height = ch; const tx = t.getContext('2d');
    tx.drawImage(n, 0, 0); if (tint) { tx.globalCompositeOperation = 'multiply'; tx.fillStyle = tint; tx.fillRect(0, 0, cw, ch); }
    x.save(); x.globalAlpha = alpha; x.globalCompositeOperation = comp; x.imageSmoothingEnabled = true; x.imageSmoothingQuality = 'high'; x.drawImage(t, 0, 0, W, H); x.restore();
  };
  octave(12, 8, 11, 0.34, 'overlay'); octave(34, 23, 12, 0.3, 'overlay'); octave(96, 64, 13, 0.24, 'overlay'); octave(300, 200, 14, 0.16, 'overlay'); octave(900, 600, 15, 0.10, 'overlay');
  // darker, damper band along the sea side and a slightly pale dry zone elsewhere
  const px = (X) => (X - region.x0) / (region.x1 - region.x0) * W, py = (Y) => (1 - (Y - region.y0) / (region.y1 - region.y0)) * H;
  // trampled areas: soft dark patches with grainy mask
  const tr = document.createElement('canvas'); tr.width = W; tr.height = H; const t = tr.getContext('2d');
  const soft = (x0, y0, x1, y1, a, blur) => { t.save(); t.filter = `blur(${blur}px)`; t.fillStyle = `rgba(70,55,38,${a * 0.8})`; t.fillRect(px(x0), py(y1), px(x1) - px(x0), py(y0) - py(y1)); t.restore(); };
  soft(-8.5, -14.5, 8.5, -0.5, 0.55, 22); soft(-16.5, -34.5, 16.5, -14, 0.38, 40); soft(-23, -38, -16.5, -2, 0.3, 26); soft(16.5, -38, 23, -2, 0.3, 26); soft(-30, -45, 28, -35, 0.22, 30);
  // grainy breakup so the dark layer looks like trampled sand, not paint
  const g = noiseCanvas(W / 2, H / 2, 77, 0, 255), gx = g.getContext('2d'); gx.globalCompositeOperation = 'source-over';
  const mask = document.createElement('canvas'); mask.width = W; mask.height = H; const mx = mask.getContext('2d'); mx.imageSmoothingEnabled = true; mx.drawImage(g, 0, 0, W, H);
  const oc = document.createElement('canvas'); oc.width = 300; oc.height = 200; const ox = oc.getContext('2d'); ox.drawImage(noiseCanvas(30, 20, 99), 0, 0, 300, 200);
  t.globalCompositeOperation = 'destination-in'; t.globalAlpha = 1; t.drawImage(oc, 0, 0, W, H);
  x.drawImage(tr, 0, 0);
  // litter / footprints: specks
  x.globalAlpha = 0.35; for (let i = 0; i < 2500; i++) { const X = -16 + 32 * Math.random(), Y = -34 + 20 * Math.random(); x.fillStyle = Math.random() < 0.6 ? '#4a3a2a' : '#cfc6b2'; x.fillRect(px(X), py(Y), 2 + Math.random() * 2, 2 + Math.random() * 2); }
  x.globalAlpha = 1;
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8; tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping; return tex;
}

function makeFineBump() {
  const c = document.createElement('canvas'); c.width = c.height = 512; const x = c.getContext('2d');
  x.fillStyle = '#808080'; x.fillRect(0, 0, 512, 512);
  for (const [s, a, seed] of [[32, 0.4, 1], [64, 0.5, 2], [128, 0.5, 3], [256, 0.35, 4]]) { x.save(); x.globalAlpha = a; x.imageSmoothingEnabled = true; x.drawImage(noiseCanvas(s, s, seed), 0, 0, 512, 512); x.restore(); }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; return t;
}

// ---------------------------------------------------------------- truss helpers
function trussTower(P, cx, cy, z0, z1, w = 0.55, seg = 1.0, t = 0.045) {
  const h = w / 2, corners = [[-h, -h], [h, -h], [h, h], [-h, h]];
  for (const [dx, dy] of corners) P.box([cx + dx, cy + dy, (z0 + z1) / 2], [t, t, z1 - z0]);
  const n = Math.max(1, Math.round((z1 - z0) / seg)), dz = (z1 - z0) / n;
  for (let k = 0; k <= n; k++) {
    const z = z0 + k * dz;
    for (let i = 0; i < 4; i++) { const a = corners[i], b = corners[(i + 1) % 4]; P.beam([cx + a[0], cy + a[1], z], [cx + b[0], cy + b[1], z], t * 0.7); }
    if (k < n) for (let i = 0; i < 4; i++) { const a = corners[i], b = corners[(i + 1) % 4]; const up = k % 2 === 0; P.beam([cx + a[0], cy + a[1], up ? z : z + dz], [cx + b[0], cy + b[1], up ? z + dz : z], t * 0.7); }
  }
}
function trussSpan(P, p0, p1, w = 0.5, seg = 1.0, t = 0.04) {
  const a = new THREE.Vector3(...p0), b = new THREE.Vector3(...p1), d = b.clone().sub(a), L = d.length(); d.normalize();
  const up = new THREE.Vector3(0, 0, 1), side = new THREE.Vector3().crossVectors(d, up).normalize();
  if (Math.abs(d.z) > 0.9) side.set(1, 0, 0);
  const h = w / 2, off = [[h, h], [-h, h], [-h, -h], [h, -h]];
  const pt = (s, u, v) => { const p = a.clone().addScaledVector(d, s).addScaledVector(side, u).addScaledVector(up, v); return [p.x, p.y, p.z]; };
  for (const [u, v] of off) P.beam(pt(0, u, v), pt(L, u, v), t);
  const n = Math.max(1, Math.round(L / seg)), ds = L / n;
  for (let k = 0; k <= n; k++) {
    for (let i = 0; i < 4; i++) { const [u0, v0] = off[i], [u1, v1] = off[(i + 1) % 4]; P.beam(pt(k * ds, u0, v0), pt(k * ds, u1, v1), t * 0.7); }
    if (k < n) for (let i = 0; i < 4; i++) { const [u0, v0] = off[i], [u1, v1] = off[(i + 1) % 4]; const fw = k % 2 === 0; P.beam(pt(fw ? k * ds : (k + 1) * ds, u0, v0), pt(fw ? (k + 1) * ds : k * ds, u1, v1), t * 0.7); }
  }
}

function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

// ---------------------------------------------------------------- the world
export class World {
  constructor(scene, siteName = 'default') {
    this.scene = scene; this.siteName = siteName === 'beachplease' ? 'beachplease' : 'default';
    this.root = new THREE.Group(); this.root.rotation.x = -Math.PI / 2; this.root.name = 'site';
    scene.add(this.root);
    this.materials = {}; this.uniforms = { uTime: { value: 0 }, uWind: { value: 0.3 }, uNight: { value: 0 } };
    this.lamps = []; this.spots = []; this.beams = [];
    this.build();
  }
  add(geo, material, { cast = true, receive = true, name } = {}) {
    const m = new THREE.Mesh(geo, material); m.castShadow = cast; m.receiveShadow = receive; if (name) m.name = name; this.root.add(m); return m;
  }
  parts(fn, material, opts) { const P = new Parts(); fn(P); const g = P.geometry(); return this.add(g, material, opts); }

  build() {
    if (this.siteName === 'beachplease') { this.buildBP(); this.barrierGroup = new THREE.Group(); this.root.add(this.barrierGroup); return; }
    const r = rng(5);
    this.buildGround(r); this.buildSea(); this.buildStage(); this.buildTents(); this.buildCables(r); this.buildPalms(r); this.buildFar(r);
    this.barrierGroup = new THREE.Group(); this.root.add(this.barrierGroup);
  }

  buildGround() {
    const region = { x0: -70, x1: 50, y0: -62, y1: 20 };
    const tex = makeGroundTexture(region);
    const bump = makeFineBump(); bump.repeat.set(120 / 3.2, 82 / 3.2);
    const gm = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.97, metalness: 0, bumpMap: bump, bumpScale: 0.35 });
    this.groundMat = gm; this.groundBase = { color: gm.color.clone(), rough: 0.97 };
    const inner = new THREE.Mesh(new THREE.PlaneGeometry(region.x1 - region.x0, region.y1 - region.y0), gm);
    inner.position.set((region.x0 + region.x1) / 2, (region.y0 + region.y1) / 2, 0); inner.receiveShadow = true; inner.name = 'ground'; this.root.add(inner);
    const outer = new THREE.Mesh(new THREE.PlaneGeometry(1400, 1400), new THREE.MeshStandardMaterial({ color: col('#bda57c'), roughness: 1 }));
    outer.position.set(0, 0, -0.03); outer.receiveShadow = true; this.root.add(outer); this.outerMat = outer.material;
  }

  buildSea() {
    // wet sand and the sea on the right (same polygons as the Blender scene)
    const poly = (pts, z, m) => { const s = new THREE.Shape(pts.map(p => new THREE.Vector2(p[0], p[1]))); const g = new THREE.ShapeGeometry(s); const me = new THREE.Mesh(g, m); me.position.z = z; me.receiveShadow = true; this.root.add(me); return me; };
    this.wetMat = mat('#8f8571', 0.35); poly([[31.5, -62], [27.0, 10], [11.0, 120], [400, 120], [400, -62]], 0.012, this.wetMat);
    const nm = noiseCanvas(256, 256, 5); const nt = new THREE.CanvasTexture(nm); nt.wrapS = nt.wrapT = THREE.RepeatWrapping; nt.repeat.set(40, 40);
    this.seaMat = new THREE.MeshStandardMaterial({ color: col('#93b3b6'), roughness: 0.12, metalness: 0.0, bumpMap: nt, bumpScale: 0.4 });
    this.seaTex = nt;
    poly([[35.0, -62], [30.5, 10], [14.5, 120], [400, 120], [400, -62]], 0.04, this.seaMat).castShadow = false;
  }

  buildStage() {
    const R = this.root;
    this.add(new THREE.BoxGeometry(26, 10, 1.5).translate(0, 5.0, 0.75), mat('#25282e', 0.55), { name: 'deck' });
    this.add(new THREE.BoxGeometry(26.1, 0.12, 1.1).translate(0, 0.06, 0.62), mat('#c27a2a', 0.7));
    const pa = mat('#141417', 0.6);
    this.parts(P => {
      for (const sx of [-15.0, 15.0]) {
        P.box([sx, 2.0, 2.4], [2.6, 1.7, 5.8]); P.box([sx, 2.0, 5.9], [2.4, 1.5, 1.2]);
        for (let k = 0; k < 4; k++) P.box([sx, 2.0 - 0.86, 0.9 + k * 1.3], [2.3, 0.06, 1.05]);     // cabinet faces
      }
      P.box([0, 9.4, 4.6], [22, 0.5, 6.2]);
      for (const dx of [-5, 0, 5]) P.box([dx, 0.8, 1.75], [1.8, 1.2, 0.5]);
    }, pa, { name: 'pa' });
    // LED screen with an abstract moving colour pattern (no text)
    this.ledMat = new THREE.ShaderMaterial({
      uniforms: { uTime: this.uniforms.uTime, uGain: { value: 1.0 } }, toneMapped: true, fog: false,
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
      fragmentShader: `varying vec2 vUv; uniform float uTime; uniform float uGain;
        void main(){
          vec2 p = vUv * vec2(3.0, 1.0) * 2.2; float t = uTime * 0.35;
          float w = sin(p.x * 3.0 + sin(p.y * 5.0 + t * 2.0) * 1.8 + t) + sin(p.y * 7.0 + sin(p.x * 2.0 - t) * 2.2) * 0.8 + sin((p.x + p.y) * 2.5 + t * 1.3) * 0.7;
          w = w * 0.18 + 0.5; vec3 a = vec3(0.75, 0.05, 0.25), b = vec3(0.04, 0.45, 0.85), c = vec3(0.95, 0.42, 0.05);
          vec3 col = w < 0.5 ? mix(a, c, w * 2.0) : mix(c, b, w * 2.0 - 1.0);
          float px = step(0.08, fract(vUv.x * 150.0)) * step(0.08, fract(vUv.y * 50.0));
          gl_FragColor = vec4(col * uGain * mix(0.8, 1.0, px), 1.0);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }`,
    });
    const led = this.add(new THREE.BoxGeometry(15, 0.2, 5).translate(0, 9.0, 5.0), this.ledMat, { cast: false, receive: false, name: 'led' });
    led.renderOrder = 0;
    // drum kit and amps
    this.parts(P => {
      for (const [x, y, z, r, h] of [[0.0, 6.3, 1.5, 0.28, 0.5], [-0.6, 5.6, 1.5, 0.22, 0.35], [0.7, 5.7, 1.5, 0.22, 0.35], [0, 5.4, 1.5, 0.16, 0.7]]) P.cyl([x, y, z], r, r, h, 12);
      for (const x of [-6, -4.5, 5, 6.5]) P.box([x, 7.5, 2.25], [1.1, 0.6, 1.5]);
      P.box([3.3, 5.0, 2.0], [1.6, 0.5, 0.1]);
      for (const x of [3.0, 3.6]) P.box([x, 5.0, 1.75], [0.05, 0.05, 0.5]);
    }, mat('#1a1a1d', 0.5), { name: 'instruments' });
    this.parts(P => { for (const [x, y, z] of [[-0.5, 6.5, 2.4], [0.9, 6.0, 2.3], [-0.9, 5.9, 2.2]]) P.cyl([x, y, z], 0.2, 0.2, 0.02, 12); }, mat('#b69a50', 0.3, 0.9));
    // truss frame and canopy
    const truss = mat('#a8abb0', 0.4, 0.85);
    this.parts(P => {
      for (const sx of [-12.8, 12.8]) for (const sy of [0.4, 9.2]) trussTower(P, sx, sy, 1.5, 8.5, 0.6);
      for (const sy of [0.4, 9.2]) trussSpan(P, [-12.8, sy, 8.6], [12.8, sy, 8.6], 0.6);
      for (const sx of [-12.8, 12.8]) trussSpan(P, [sx, 0.4, 8.6], [sx, 9.2, 8.6], 0.6);
      trussSpan(P, [-12.8, 0.9, 7.2], [12.8, 0.9, 7.2], 0.5);
      for (const s of TOWERS) trussTower(P, s.x, s.y, 0, 9.0, 0.55);
    }, truss, { name: 'truss' });
    this.parts(P => P.pyramid([0, 4.8, 8.9], 27.5, 11.5, 2.6, 0.0), new THREE.MeshStandardMaterial({ color: col('#efece3'), roughness: 0.95, side: THREE.DoubleSide }), { name: 'canopy' });
    // lamps: black bodies + bright lenses; real spot lights are created in weather.js
    const lampBody = new Parts(), lampLens = new Parts();
    this.lampPos = [];
    for (let k = 0; k < 10; k++) { const x = -11.5 + k * 2.55; lampBody.box([x, 0.9, 6.9], [0.5, 0.45, 0.45]); lampLens.box([x, 0.9, 6.62], [0.34, 0.3, 0.06]); this.lampPos.push([x, 0.9, 6.62]); }
    for (const sx of [-12.8, 12.8]) for (const sy of [0.4, 9.2]) { lampBody.box([sx, sy, 8.9], [0.7, 0.5, 0.45]); lampLens.box([sx, sy, 8.62], [0.5, 0.34, 0.06]); }
    for (const s of TOWERS) { lampBody.box([s.x, s.y, 9.3], [1.5, 0.5, 0.5]); lampLens.box([s.x, s.y, 9.0], [1.2, 0.3, 0.06]); this.lampPos.push([s.x, s.y, 9.0]); }
    this.add(lampBody.geometry(), mat('#121214', 0.5));
    this.lensMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(1, 0.94, 0.8).multiplyScalar(5) });
    this.add(lampLens.geometry(), this.lensMat, { cast: false, receive: false });
  }

  buildTents() {
    const white = new THREE.MeshStandardMaterial({ color: col('#ece9e0'), roughness: 0.95, side: THREE.DoubleSide });
    const parts = new Parts(), poles = new Parts(), dark = new Parts(), wood = new Parts();
    for (const t of TENTS) {
      const { cx, cy, sx, sy, h } = t;
      for (const dx of [-1, 1]) for (const dy of [-1, 1]) poles.box([cx + dx * sx / 2, cy + dy * sy / 2, h / 2], [0.1, 0.1, h]);
      parts.pyramid([cx, cy, h], sx + 0.5, sy + 0.5, 3.4, 0.12);
      for (const wl of t.walls) {
        if (wl === 'n') parts.box([cx, cy + sy / 2, h / 2], [sx, 0.05, h]); if (wl === 's') parts.box([cx, cy - sy / 2, h / 2], [sx, 0.05, h]);
        if (wl === 'w') parts.box([cx - sx / 2, cy, h / 2], [0.05, sy, h]); if (wl === 'e') parts.box([cx + sx / 2, cy, h / 2], [0.05, sy, h]);
      }
      dark.box([cx, cy, 0.03], [sx - 0.2, sy - 0.2, 0.02]);
    }
    for (const c of BAR_COUNTERS) { wood.box([c.cx, c.cy, 0.55], [c.sx, c.sy, 1.1]); wood.box([c.cx - 0.05, c.cy, 1.14], [c.sx + 0.2, c.sy + 0.1, 0.06]); }
    wood.box([-13.5, -18.2, 0.75], [3.0, 1.0, 1.5]);
    this.add(parts.geometry(), white, { name: 'tents' });
    this.add(poles.geometry(), mat('#c9ccd1', 0.4, 0.6));
    this.add(dark.geometry(), mat('#1a1a1c', 1.0));
    this.add(wood.geometry(), mat('#6b4a2e', 0.7));
    // plastic crates and bottles on the bar counters (abstract, no labels)
    const bot = new Parts(), rn = rng(3);
    for (const c of BAR_COUNTERS) for (let k = 0; k < 16; k++) bot.cyl([c.cx - 0.1 + (rn() - 0.5) * 0.3, c.cy + (rn() - 0.5) * (c.sy - 1), 1.17], 0.045, 0.04, 0.24, 6);
    this.add(bot.geometry(), mat('#5d7f58', 0.3, 0.0));
  }

  buildCables(r) {
    const cab = new Parts();
    for (const [x, y, ln] of [[0, -15.0, 5], [-8.8, -10.0, 3.4], [8.8, -10.0, 3.4], [16.8, -24.0, 3.4], [-16.8, -24.0, 3.4]]) cab.box([x, y, 0.025], [ln, 0.35, 0.05]);
    cab.box([0, -6, 0.025], [0.35, 12, 0.05]);
    this.add(cab.geometry(), mat('#2a2b2e', 0.8), { cast: false });
    const lit = new Parts(); const rl = rng(8);
    for (let k = 0; k < 160; k++) lit.box([-16 + 32 * rl(), -34 + 20 * rl(), 0.012], [0.05 + 0.07 * rl(), 0.04 + 0.05 * rl(), 0.02], rl() * 3);
    this.add(lit.geometry(), mat('#cfc9b8', 0.8), { cast: false });
  }

  buildPalms(r) {
    const trunk = new Parts(), frond = new Parts(), pot = new Parts();
    const fr = rng(21);
    const leaf = (cx, cy, cz, ang, len, droop) => {
      const segs = 5, w0 = 0.34, dx = Math.cos(ang), dy = Math.sin(ang);
      let prev = null;
      for (let k = 0; k <= segs; k++) {
        const t = k / segs, d = len * t, x = cx + dx * d, y = cy + dy * d, z = cz + Math.sin(t * 1.5) * len * 0.12 - droop * t * t * len;
        const w = w0 * (1 - t * 0.85) * (k === 0 ? 0.3 : 1), nx = -dy * w, ny = dx * w;
        const L = [x + nx, y + ny, z - 0.05 * t], Rr = [x - nx, y - ny, z - 0.05 * t];
        if (prev) { frond.tri(prev[0], prev[1], L); frond.tri(prev[1], Rr, L); }
        prev = [L, Rr];
      }
    };
    for (const [x, y, h] of PALMS) {
      trunk.cyl([x, y, 0], 0.22, 0.14, h, 7);
      const n = 9;
      for (let k = 0; k < n; k++) leaf(x, y, h, k * Math.PI * 2 / n + fr() * 0.5, 2.4 + fr() * 0.6, 0.5 + fr() * 0.5);
    }
    for (let k = 0; k < 7; k++) { const x = -11 + k * 22 / 6; pot.cyl([x, 10.5, 0], 0.32, 0.26, 0.5, 8); for (let j = 0; j < 5; j++) frond.tri([x, 10.5, 0.5], [x + Math.cos(j * 1.3) * 0.5, 10.5 + Math.sin(j * 1.3) * 0.5, 1.2], [x + Math.cos(j * 1.3 + 0.5) * 0.3, 10.5 + Math.sin(j * 1.3 + 0.5) * 0.3, 1.0]); }
    this.add(trunk.geometry(), mat('#6b5a44', 0.9));
    this.add(frond.geometry(), new THREE.MeshStandardMaterial({ color: col('#4e7a3c'), roughness: 0.75, side: THREE.DoubleSide }));
    this.add(pot.geometry(), mat('#7a5a40', 0.9));
  }

  buildFar(r) {
    const rr = rng(33);
    const hill = new Parts();
    for (const [x, y, rad, h] of [[-120, 90, 60, 22], [-40, 110, 70, 28], [30, 120, 50, 18], [-190, 80, 50, 20]]) { const g = new THREE.CylinderGeometry(rad * 0.35, rad, h, 14, 1); g.rotateX(Math.PI / 2); _m.compose(_p.set(x, y, h / 2), _q.identity(), _s.set(1, 1, 1)); g.applyMatrix4(_m); hill.g.push(g.toNonIndexed()); }
    this.add(hill.geometry(), mat('#8da094', 1.0), { cast: false, receive: false });
    const bld = new Parts();
    for (let k = 0; k < 14; k++) { const hb = 6 + 8 * rr(); bld.box([-100 + 85 * rr(), 52 + 12 * rr(), hb / 2], [5 + 6 * rr(), 5 + 4 * rr(), hb]); }
    this.add(bld.geometry(), mat('#d6d4cb', 0.9), { cast: false });
    const ft = new Parts();
    for (let k = 0; k < 7; k++) { const x = -62 + k * 6.5; ft.box([x, 33, 1.4], [4.5, 6, 2.8]); ft.pyramid([x, 33, 2.8], 5.0, 6.5, 1.6, 0.1); }
    for (let k = 0; k < 3; k++) { ft.box([18 + k * 5, 24, 1.4], [4, 5, 2.8]); ft.pyramid([18 + k * 5, 24, 2.8], 4.4, 5.4, 1.5, 0.1); }
    this.add(ft.geometry(), new THREE.MeshStandardMaterial({ color: col('#e6e3da'), roughness: 0.95 }));
    // tree line (instanced trunks + canopies)
    const n = 220, trunkG = new THREE.CylinderGeometry(0.18, 0.25, 1, 6, 1).rotateX(Math.PI / 2).translate(0, 0, 0.5), leafG = new THREE.IcosahedronGeometry(1, 1);
    const tm = new THREE.InstancedMesh(trunkG, mat('#5a4028', 1), n), lm = new THREE.InstancedMesh(leafG, mat('#5f7a4a', 0.95), n);
    for (let k = 0; k < n; k++) {
      const x = -118 + 140 * rr(), y = 27 + 26 * rr(), h = 5 + 4 * rr(), rad = 1.8 + 1.2 * rr();
      _m.compose(_p.set(x, y, 0), _q.identity(), _s.set(1, 1, h * 0.55)); tm.setMatrixAt(k, _m);
      _m.compose(_p.set(x, y, h * 0.7), _q.identity(), _s.set(rad, rad, rad * 1.3)); lm.setMatrixAt(k, _m);
      lm.setColorAt(k, new THREE.Color().setHSL(0.24 + 0.05 * rr(), 0.18 + 0.08 * rr(), 0.3 + 0.1 * rr()));
    }
    tm.castShadow = lm.castShadow = false; tm.frustumCulled = lm.frustumCulled = false;
    this.root.add(tm, lm);
  }

  // ================================================================ Beach, Please! 2026 (low detail, true scale, traced footprints)
  buildBP() {
    this.fogScale = 0.25; this.hazeScale = 0.4; this.exposureBoost = 1.12; this.ledGainScale = 0.45; this.lampGain = 9; this.lampReach = 2.5; this.lampDist = 130; this.ledLightPos = [0, 12, -22]; this.ledLightGain = 6; this.ledLightDist = 120;
    this.outerBase = '#3e5c3a'; this.wetBase = '#c4b68f'; this.seaBase = '#5f93a6'; this.seaDark = '#4d6f78';
    this.buildBPGround(); this.buildBPSurround(); this.buildBPMainStage();
    this.buildBPFootprints(BP.footprints || []); this.buildBPDomes(); this.buildBPBars(); this.buildBPFence(); this.buildBPTrees(); this.buildBPFar();
    this.labelGroup = new THREE.Group(); this.labelGroup.name = 'labels'; this.root.add(this.labelGroup); this.labels = [];
    if (BP.labels) this.addLabels(BP.labels);
  }

  buildBPGround() {
    const gi = BP.ground_image || {}, [x0, y0, x1, y1] = gi.bounds || BP.bounds;
    const gm = new THREE.MeshStandardMaterial({ color: col('#e6dfc8'), roughness: 0.97, metalness: 0 });
    this.groundMat = gm; this.groundBase = { color: gm.color.clone(), rough: 0.97 };
    const geo = new THREE.PlaneGeometry(x1 - x0, y1 - y0); geo.translate((x0 + x1) / 2, (y0 + y1) / 2, 0);
    const pos = geo.attributes.position, uv = geo.attributes.uv;   // image left = +x (west), image top = -y (north)
    for (let i = 0; i < pos.count; i++) uv.setXY(i, (x1 - pos.getX(i)) / (x1 - x0), (y1 - pos.getY(i)) / (y1 - y0));
    const m = new THREE.Mesh(geo, gm); m.receiveShadow = true; m.name = 'ground'; this.root.add(m);
    this.groundReady = gi.src ? new Promise((res) => new THREE.TextureLoader().load(gi.src, (t) => {
      t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter;
      gm.map = t; gm.color.set('#ffffff'); this.groundBase.color.set('#ffffff'); gm.needsUpdate = true; this.groundFromImage = true; res(true);
    }, undefined, () => res(false))) : null;
  }

  buildBPSurround() {
    const big = (x0, y0, x1, y1, z, material, name) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(x1 - x0, y1 - y0).translate((x0 + x1) / 2, (y0 + y1) / 2, z), material); m.receiveShadow = true; m.name = name; this.root.add(m); return m; };
    this.outerMat = new THREE.MeshStandardMaterial({ color: col(this.outerBase), roughness: 0.97 });
    big(-3500, -3500, 3500, 3500, -0.1, this.outerMat, 'outer');
    this.wetMat = new THREE.MeshStandardMaterial({ color: col(this.wetBase), roughness: 0.6 });   // (weather.js tints it; no beach strip is drawn)
    const nm = noiseCanvas(256, 256, 5), nt = new THREE.CanvasTexture(nm); nt.wrapS = nt.wrapT = THREE.RepeatWrapping; nt.repeat.set(60, 60); this.seaTex = nt;
    this.seaMat = new THREE.MeshStandardMaterial({ color: col(this.seaBase), roughness: 0.15, metalness: 0, bumpMap: nt, bumpScale: 0.3 });
    const xs = BP.sea.map(p => p[0]), ys = BP.sea.map(p => p[1]);
    big(Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys), -0.04, this.seaMat, 'sea').castShadow = false;
  }

  buildBPMainStage() {
    const S = BP.stage, [dx0, dy0, dx1, dy1] = S.deck, rh = S.roof_h;
    const dark = mat('#f0a8e4', 0.6), slab = mat('#1f1029', 0.6), steel = mat('#2a1634', 0.5, 0.3);
    this.add(new THREE.BoxGeometry(dx1 - dx0, dy1 - dy0, S.deck_h).translate((dx0 + dx1) / 2, (dy0 + dy1) / 2, S.deck_h / 2), dark, { name: 'deck' });
    // LED wall: dark body, animated screen on its front face
    const [lx0, ly0, lx1, ly1] = S.led_wall;
    this.ledMat = new THREE.ShaderMaterial({
      uniforms: { uTime: this.uniforms.uTime, uGain: { value: 1.0 } }, toneMapped: true, fog: false,
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
      fragmentShader: `varying vec2 vUv; uniform float uTime; uniform float uGain;
        void main(){
          vec2 p = vUv * vec2(3.0, 1.0) * 2.2; float t = uTime * 0.35;
          float w = sin(p.x * 3.0 + sin(p.y * 5.0 + t * 2.0) * 1.8 + t) + sin(p.y * 7.0 + sin(p.x * 2.0 - t) * 2.2) * 0.8 + sin((p.x + p.y) * 2.5 + t * 1.3) * 0.7;
          w = w * 0.18 + 0.5; vec3 a = vec3(0.95, 0.08, 0.62), b = vec3(0.55, 0.1, 0.95), c = vec3(1.0, 0.3, 0.75);
          vec3 col = w < 0.5 ? mix(a, c, w * 2.0) : mix(c, b, w * 2.0 - 1.0);
          float px = step(0.08, fract(vUv.x * 150.0)) * step(0.08, fract(vUv.y * 50.0));
          gl_FragColor = vec4(col * uGain * mix(0.8, 1.0, px), 1.0);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }`,
    });
    const lz0 = S.deck_h, lh = S.led_h - lz0;
    this.add(new THREE.BoxGeometry(lx1 - lx0, ly1 - ly0, lh).translate((lx0 + lx1) / 2, (ly0 + ly1) / 2, lz0 + lh / 2), slab, { name: 'led_body' });
    this.add(new THREE.BoxGeometry(lx1 - lx0 - 1, 0.1, lh - 1.5).translate((lx0 + lx1) / 2, ly0 - 0.06, lz0 + 0.75 + (lh - 1.5) / 2), this.ledMat, { cast: false, receive: false, name: 'led' });
    // roof, posts, front truss
    const [rx0, ry0, rx1, ry1] = S.roof;
    this.parts(P => {
      P.box([(rx0 + rx1) / 2, (ry0 + ry1) / 2, rh - 0.7], [rx1 - rx0, ry1 - ry0, 1.4]);
      for (const x of [rx0 + 0.8, rx1 - 0.8]) for (const y of [ry0 + 0.8, ry1 - 0.8]) P.box([x, y, (rh + S.deck_h) / 2], [1.2, 1.2, rh - S.deck_h]);
      P.box([(rx0 + rx1) / 2, ry0 + 0.8, rh - 2.4], [rx1 - rx0, 1.0, 1.6]);
    }, steel, { name: 'roof' });
    // catwalk
    const [cx0, cy0, cx1] = S.runway, rwm = new THREE.MeshStandardMaterial({ color: col('#3ee05a'), emissive: col('#1fa83a'), emissiveIntensity: 0.6, roughness: 0.6 });
    this.add(new THREE.BoxGeometry(cx1 - cx0, -cy0, S.runway_h).translate((cx0 + cx1) / 2, cy0 / 2, S.runway_h / 2), rwm, { name: 'catwalk' });
    this.parts(P => P.cyl([S.runway_tip.c[0], S.runway_tip.c[1], 0], S.runway_tip.r, S.runway_tip.r, S.runway_h, 28), rwm, { name: 'catwalk_tip' });
    // wings: dark slabs of their height
    this.parts(P => { for (const w of S.wings) { const [a, b, c, d] = w.rect; P.box([(a + c) / 2, (b + d) / 2, w.h / 2], [c - a, d - b, w.h]); } }, slab, { name: 'wings' });
    // wings: magenta LED faces on the crowd-facing (-y) side
    const wl = [];
    for (const wg of S.wings) { const [a, b, c] = wg.rect, g = new THREE.PlaneGeometry(c - a - 0.6, wg.h - 3); g.rotateX(Math.PI / 2); g.translate((a + c) / 2, b - 0.08, 2.2 + (wg.h - 3) / 2); wl.push(g); }
    if (wl.length) { const g = mergeGeometries(wl, false); wl.forEach(x => x.dispose()); this.add(g, this.ledMat, { cast: false, receive: false, name: 'wing_led' }); }
    // lamps under the roof front beam: 14 along y = 8.4
    const body = new Parts(), lens = new Parts(); this.lampPos = [];
    const n = 14, zl = rh - 3.4;
    for (let k = 0; k < n; k++) { const x = -29.5 + k * 59 / (n - 1); body.box([x, 8.4, zl + 0.3], [1.3, 1.1, 1.0]); lens.box([x, 8.4, zl - 0.25], [0.9, 0.7, 0.12]); this.lampPos.push([x, 8.4, zl - 0.3]); }
    this.add(body.geometry(), mat('#121214', 0.5));
    this.lensMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(1, 0.94, 0.8).multiplyScalar(5) });
    this.add(lens.geometry(), this.lensMat, { cast: false, receive: false });
  }


  buildBPFootprints(list) {
    const REF = [-250, -110], accent = new THREE.MeshStandardMaterial({ color: col(BP_ACCENT), roughness: 0.6 });
    const ST = { stalls: ['#b01fc0', '#e257e8'], topup: ['#d03088', '#ff70b8'], service: ['#2b1238', '#4a2563'], building: ['#5a1488', '#8226b8'], toilets: ['#7e848c', '#9aa0a8'], medical: ['#f6f6f6', '#d02828'] };
    const G = {}, put = (key, color, geo) => { (G[key] ||= { color, g: [] }).g.push(geo); };
    const clean = (poly) => { const out = []; for (const p of poly) { const q = out[out.length - 1]; if (!q || Math.hypot(p[0] - q[0], p[1] - q[1]) > 0.01) out.push(p); } if (out.length > 1 && Math.hypot(out[0][0] - out[out.length - 1][0], out[0][1] - out[out.length - 1][1]) < 0.01) out.pop(); return out; };
    const ext = (poly, depth, z0 = 0) => { const g = new THREE.ExtrudeGeometry(new THREE.Shape(poly.map(p => new THREE.Vector2(p[0], p[1]))), { depth, bevelEnabled: false, curveSegments: 1 }); if (z0) g.translate(0, 0, z0); return g; };
    const info = (poly) => { let cx = 0, cy = 0; for (const p of poly) { cx += p[0]; cy += p[1]; } cx /= poly.length; cy /= poly.length; let r = 0; for (const p of poly) r += Math.hypot(p[0] - cx, p[1] - cy); return { cx, cy, r: r / poly.length }; };
    // frame of a quad: centre, unit long axis u and short axis v (perpendicular), lengths
    const frame = (poly) => { const c = info(poly), e0 = [poly[1][0] - poly[0][0], poly[1][1] - poly[0][1]], e1 = [poly[2][0] - poly[1][0], poly[2][1] - poly[1][1]], l0 = Math.hypot(...e0), l1 = Math.hypot(...e1), long = l0 >= l1 ? e0 : e1, L = Math.max(l0, l1), S = Math.min(l0, l1); const u = [long[0] / L, long[1] / L]; return { cx: c.cx, cy: c.cy, u, v: [-u[1], u[0]], L, S, ang: Math.atan2(u[1], u[0]) }; };
    const dup = new Set();   // footprints that are the same object as a bar in bars[]
    for (const f of list) if (f.kind === 'bar') { const c = info(f.poly); for (const b of BP.bars) if (Math.hypot(c.cx - b.pos[0], c.cy - b.pos[1]) < 3) dup.add(f.id); }
    const rides = new Parts(), P = new Parts(), fence = new Parts(), arch = new Parts(), led = [];
    for (let f of list) {
      const poly = clean(f.poly); if (poly.length < 3 || dup.has(f.id)) continue; const h = f.h || 3, k = f.kind;
      if (ST[k]) { put(k + '_body', ST[k][0], ext(poly, Math.max(0.5, h - 0.25))); put(k + '_roof', ST[k][1], ext(poly, 0.25, h - 0.25)); }
      else if (k === 'bar') put('bar_extra', BP_ACCENT, ext(poly, h));
      else if (k === 'court') {
        put('court', '#2a74d6', ext(poly, 0.15));
        const fh = Math.min(h, 3.2); for (let i = 0; i < poly.length; i++) { const a = poly[i], b = poly[(i + 1) % poly.length], L = Math.hypot(b[0] - a[0], b[1] - a[1]), an = Math.atan2(b[1] - a[1], b[0] - a[0]); for (const z of [fh * 0.5, fh]) fence.box([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, z], [L, 0.06, 0.06], an); fence.box([a[0], a[1], fh / 2], [0.1, 0.1, fh]); }
      } else if (k === 'stage') {
        put('stage_deck', '#0d0714', ext(poly, 1.5));
        const q = poly.length === 4 ? poly : null; if (!q) continue;
        const e = [0, 1, 2, 3].map(i => Math.hypot(q[(i + 1) % 4][0] - q[i][0], q[(i + 1) % 4][1] - q[i][1])), pair = (e[0] + e[2] >= e[1] + e[3]) ? 0 : 1, c = info(q);
        const far = (i) => { const a = q[i], b = q[(i + 1) % 4]; return Math.hypot((a[0] + b[0]) / 2 - REF[0], (a[1] + b[1]) / 2 - REF[1]); };
        const i0 = far(pair) >= far(pair + 2) ? pair : pair + 2, a = q[i0], b = q[(i0 + 1) % 4], d = [b[0] - a[0], b[1] - a[1]], L = Math.hypot(...d); d[0] /= L; d[1] /= L;
        let n = [-d[1], d[0]]; if (n[0] * (c.cx - a[0]) + n[1] * (c.cy - a[1]) < 0) n = [-n[0], -n[1]];
        const t = 1.2; put('stage_wall', '#0a0510', ext([a, b, [b[0] + n[0] * t, b[1] + n[1] * t], [a[0] + n[0] * t, a[1] + n[1] * t]], h));
        const lh = h - 1.5 - 0.8, g = new THREE.PlaneGeometry(L - 1, lh);   // LED face on the wall's inner side (normal = n)
        const X = [-n[1], n[0]];
        _m.makeBasis(new THREE.Vector3(X[0], X[1], 0), new THREE.Vector3(0, 0, 1), new THREE.Vector3(n[0], n[1], 0)); _m.setPosition((a[0] + b[0]) / 2 + n[0] * (t + 0.05), (a[1] + b[1]) / 2 + n[1] * (t + 0.05), 1.5 + 0.4 + lh / 2); g.applyMatrix4(_m); led.push(g);
      } else if (k === 'gate') {
        const F = frame(poly); put('gate_base', '#e6e0f0', ext(poly, 0.05));
        for (const s of [-1, 1]) arch.box([F.cx + F.u[0] * s * (F.L / 2 - 0.5), F.cy + F.u[1] * s * (F.L / 2 - 0.5), h / 2], [1.0, F.S, h], F.ang);
        arch.box([F.cx, F.cy, h - 0.4], [F.L, F.S, 0.8], F.ang);
      } else if (k === 'wheel') {
        const F = frame(poly), R = (h - 3) / 2, hz = h - R - 1.5, ux = [F.u[0], F.u[1], 0];
        _m.makeBasis(new THREE.Vector3(...ux), new THREE.Vector3(0, 0, 1), new THREE.Vector3(F.u[1], -F.u[0], 0)); _m.setPosition(F.cx, F.cy, hz);
        const tg = new THREE.TorusGeometry(R, 0.45, 6, 44), tg2 = new THREE.TorusGeometry(R * 0.55, 0.25, 6, 30); rides._add(tg, _m.clone()); rides._add(tg2, _m.clone());
        for (let i = 0; i < 12; i++) { const an = i * Math.PI / 6, px = F.u[0] * Math.cos(an) * R, py = F.u[1] * Math.cos(an) * R, pz = Math.sin(an) * R; rides.beam([F.cx, F.cy, hz], [F.cx + px, F.cy + py, hz + pz], 0.18); }
        for (const w of [-1, 1]) for (const s of [-1, 1]) rides.beam([F.cx + F.v[0] * w * 1.6, F.cy + F.v[1] * w * 1.6, hz], [F.cx + F.v[0] * w * 2.2 + F.u[0] * s * R * 0.7, F.cy + F.v[1] * w * 2.2 + F.u[1] * s * R * 0.7, 0], 0.6);
      } else if (k === 'ride') {
        const c = info(poly);
        if (/Fly/i.test(f.name)) { rides.cyl([c.cx, c.cy, 0], 1.2, 0.7, h, 12); const tg = new THREE.TorusGeometry(5, 0.6, 6, 28); _m.makeTranslation(c.cx, c.cy, h * 0.8); rides._add(tg, _m.clone()); put('ride_base', '#cfc3e0', ext(poly, 0.4)); }
        else if (/Enter/i.test(f.name)) { rides.cyl([c.cx, c.cy, 0], 0.9, 0.9, 6, 10); const g = new THREE.CylinderGeometry(c.r * 0.9, c.r * 0.9, 0.7, 32); g.rotateX(Math.PI / 2); _q.setFromEuler(_e.set(0.5, 0, 0)); _m.compose(_p.set(c.cx, c.cy, 7), _q, _s.set(1, 1, 1)); rides._add(g, _m.clone()); put('ride_base', '#cfc3e0', ext(poly, 0.4)); }
        else { const F = frame(poly), apex = [F.cx, F.cy, h]; for (const sx of [-1, 1]) for (const sy of [-1, 1]) rides.beam([F.cx + F.u[0] * sx * F.L / 2 + F.v[0] * sy * F.S / 2, F.cy + F.u[1] * sx * F.L / 2 + F.v[1] * sy * F.S / 2, 0], apex, 0.6);
          const sw = [F.cx + F.u[0] * 8, F.cy + F.u[1] * 8, h - 10.5]; rides.beam(apex, sw, 0.4); rides.box([sw[0], sw[1], sw[2] - 0.8], [6, 2.2, 1.4], F.ang); }
      }
    }
    for (const [key, o] of Object.entries(G)) { const g = mergeGeometries(o.g, false); o.g.forEach(x => x.dispose()); this.add(g, new THREE.MeshStandardMaterial({ color: col(o.color), roughness: 0.9 }), { name: `fp_${key}` }); }
    for (const [pp, color, name] of [[rides, '#d9cfe8', 'rides'], [fence, '#9aa0a6', 'court_fences'], [arch, '#e6e0f0', 'gates']]) if (pp.g.length) this.add(pp.geometry(), mat(color, 0.6), { name });
    if (led.length) { const g = mergeGeometries(led, false); led.forEach(x => x.dispose()); this.add(g, this.ledMat, { cast: false, receive: false, name: 'stage_led' }); }
    this.bpDup = dup;
  }

  buildBPDomes() {
    const dm = new Parts();
    for (const d of BP.domes || []) { const g = new THREE.SphereGeometry(1, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2); g.rotateX(Math.PI / 2); _m.compose(_p.set(d.c[0], d.c[1], 0), _q.identity(), _s.set(d.r, d.r, d.h)); dm._add(g, _m); }
    if (dm.g.length) this.add(dm.geometry(), new THREE.MeshStandardMaterial({ color: col('#7a4aa6'), roughness: 0.8 }), { name: 'domes' });
  }

  buildBPBars() {   // each bar: its traced footprint extruded 3.6 m with a slightly larger flat canopy, all in the one accent colour
    const body = [], can = [], ctr = (poly) => { let x = 0, y = 0; for (const p of poly) { x += p[0]; y += p[1]; } return [x / poly.length, y / poly.length]; };
    for (const b of BP.bars || []) {
      const poly = b.poly; if (!poly || poly.length < 3) continue; const c = ctr(poly);
      let r = 0; for (const p of poly) r += Math.hypot(p[0] - c[0], p[1] - c[1]); r /= poly.length; const sc = 1 + 1.0 / Math.max(r, 1);
      const top = this.bpTopAt(c[0], c[1], 3, 3), hb = top > 3.6 ? top + 0.4 : 3.6;   // never hidden under a roof: every bar stays visible from above
      const sh = (pp) => new THREE.Shape(pp.map(p => new THREE.Vector2(p[0], p[1])));
      body.push(new THREE.ExtrudeGeometry(sh(poly), { depth: hb, bevelEnabled: false, curveSegments: 1 }));
      const cg = new THREE.ExtrudeGeometry(sh(poly.map(p => [c[0] + (p[0] - c[0]) * sc, c[1] + (p[1] - c[1]) * sc])), { depth: 0.35, bevelEnabled: false, curveSegments: 1 }); cg.translate(0, 0, hb); can.push(cg);
    }
    const acc = new THREE.MeshStandardMaterial({ color: col(BP_ACCENT), roughness: 0.6 });
    for (const [arr, name] of [[body, 'bars'], [can, 'bar_canopies']]) if (arr.length) { const g = mergeGeometries(arr, false); arr.forEach(x => x.dispose()); this.add(g, acc, { name }); }
  }

  bpTopAt(x, y, hx, hy) {   // height of the tallest traced building that overlaps the neighbourhood of (x, y)
    let t = 0;
    for (const f of BP.footprints || []) {
      if (!['building', 'stalls', 'topup', 'service', 'stage', 'medical', 'toilets'].includes(f.kind) || f.kind === 'bar') continue;
      const q = f.poly; let near = false;
      for (const [dx, dy] of [[0, 0], [hx, 0], [-hx, 0], [0, hy], [0, -hy]]) { let ins = false; for (let i = 0, j = q.length - 1; i < q.length; j = i++) if ((q[i][1] > y + dy) !== (q[j][1] > y + dy) && x + dx < (q[j][0] - q[i][0]) * (y + dy - q[i][1]) / (q[j][1] - q[i][1]) + q[i][0]) ins = !ins; if (ins) { near = true; break; } }
      if (near) t = Math.max(t, f.h || 3);
    }
    return t;
  }

  buildBPFence() {
    const P = new Parts(), O = BP.outline;
    for (let i = 0; i < O.length; i++) { const a = O[i], b = O[(i + 1) % O.length], L = Math.hypot(b[0] - a[0], b[1] - a[1]); P.box([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 1.0], [L + 0.1, 0.12, 2.0], Math.atan2(b[1] - a[1], b[0] - a[0])); }
    this.add(P.geometry(), mat('#d9d4e0', 0.7), { name: 'fence' });
    const G = new Parts();
    for (const e of BP.entrances || []) {
      let best = 0, bd = 1e9;
      for (let i = 0; i < O.length; i++) { const a = O[i], b = O[(i + 1) % O.length], dx = b[0] - a[0], dy = b[1] - a[1], t = Math.max(0, Math.min(1, ((e.pos[0] - a[0]) * dx + (e.pos[1] - a[1]) * dy) / (dx * dx + dy * dy))), d = Math.hypot(a[0] + dx * t - e.pos[0], a[1] + dy * t - e.pos[1]); if (d < bd) { bd = d; best = Math.atan2(dy, dx); } }
      const ux = Math.cos(best), uy = Math.sin(best);
      for (const s of [-1, 1]) G.box([e.pos[0] + ux * 4 * s, e.pos[1] + uy * 4 * s, 2.75], [0.9, 0.9, 5.5], best);
      G.box([e.pos[0], e.pos[1], 5.5], [9, 1.0, 1.0], best);
    }
    if (G.g.length) this.add(G.geometry(), mat('#f0f0ee', 0.6), { name: 'entrance_gates' });
  }

  buildBPTrees() {
    const T = BP.trees || [], n = T.length, rr = rng(9); if (!n) return;
    const trunkG = new THREE.CylinderGeometry(0.18, 0.28, 1, 6, 1).rotateX(Math.PI / 2).translate(0, 0, 0.5), leafG = new THREE.IcosahedronGeometry(1, 1);
    const tm = new THREE.InstancedMesh(trunkG, mat('#5a4028', 1), n), lm = new THREE.InstancedMesh(leafG, mat('#ffffff', 0.95), n);
    T.forEach(([x, y, h], k) => {
      const rad = h * 0.36;
      _m.compose(_p.set(x, y, 0), _q.identity(), _s.set(1, 1, h * 0.55)); tm.setMatrixAt(k, _m);
      _m.compose(_p.set(x, y, h * 0.7), _q.identity(), _s.set(rad, rad, rad * 1.05)); lm.setMatrixAt(k, _m);
      lm.setColorAt(k, new THREE.Color().setHSL(0.31 + 0.03 * rr(), 0.42 + 0.1 * rr(), 0.2 + 0.07 * rr()));
    });
    tm.castShadow = lm.castShadow = false; tm.receiveShadow = lm.receiveShadow = true; tm.frustumCulled = lm.frustumCulled = false; this.root.add(tm, lm);
  }

  buildBPFar() {   // a few low blocks of the town on the far (south) side of the street behind the stage
    const rr = rng(33), B = new Parts();
    for (let k = 0; k < 90; k++) { const x = -420 + 600 * rr(), y = 150 + 160 * rr(), h = 6 + 9 * rr(); B.box([x, y, h / 2], [10 + 16 * rr(), 10 + 14 * rr(), h]); }
    this.add(B.geometry(), mat('#d6d2c6', 0.95), { cast: false, name: 'town' });
  }

  // ---------------------------------------------------------------- text labels (camera-facing sprites on layer 2: left out of the id pass)
  addLabels(list) {
    if (!this.labelGroup) return;
    const FR = { 1: 0.030, 2: 0.021, 3: 0.017, 4: 0.015 }, FS = { 1: 60, 2: 46, 3: 36, 4: 32 }, cache = new Map();
    for (const l of list) {
      const t = l.tier || 2, key = t + '|' + l.text; let e = cache.get(key);
      if (!e) {
        const cv = document.createElement('canvas'), g = cv.getContext('2d'), px = FS[t] || 36, font = `${t <= 2 ? 'bold ' : ''}${px}px "Segoe UI", Arial, sans-serif`;
        g.font = font; const tw = Math.ceil(g.measureText(l.text).width), ph = Math.round(px * 1.5), pw = tw + Math.round(ph * 0.8);
        cv.width = pw; cv.height = ph; g.font = font; g.fillStyle = t === 3 ? 'rgba(168,92,0,0.97)' : 'rgba(14,17,22,0.95)'; g.beginPath(); g.roundRect(0, 0, pw, ph, ph * 0.3); g.fill();
        g.fillStyle = '#fff'; g.textBaseline = 'middle'; g.textAlign = 'center'; g.fillText(l.text, pw / 2, ph / 2 + 1);
        const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace; tex.generateMipmaps = false; tex.minFilter = THREE.LinearFilter;
        e = { mat: new THREE.SpriteMaterial({ map: tex, depthTest: false, depthWrite: false, sizeAttenuation: false, transparent: true, fog: false, toneMapped: false }), aspect: pw / ph }; cache.set(key, e);
      }
      const sp = new THREE.Sprite(e.mat); sp.position.set(l.pos[0], l.pos[1], (l.h || 0) + (t >= 3 ? 2.5 : 4)); sp.layers.set(2); sp.renderOrder = 100 - t; sp.userData = { frac: FR[t] || 0.02, aspect: e.aspect, tier: t, w: new THREE.Vector3(l.pos[0], (l.h || 0) + (t >= 3 ? 2.5 : 4), -l.pos[1]) };
      this.labelGroup.add(sp); this.labels.push(sp);
    }
  }
  setLabels(mode) { this.labelMode = mode; if (this.labelGroup) this.labelGroup.visible = !!mode; }
  updateLabels(cam) {   // constant on-screen size; greedy placement in screen space: stages first, then bars, then zones; a label that would overlap a placed one moves just above or below its spot, and is hidden only when that fails too
    if (!this.labelGroup || !this.labelGroup.visible || !this.labels.length) return;
    const k = 2 / cam.projectionMatrix.elements[5], cx = cam.position.x, cy = -cam.position.z, cz = cam.position.y, all = this.labelMode === 'all';
    if (!this._lsort) { const ord = { 1: 0, 3: 1, 2: 2, 4: 3 }; this._lsort = [...this.labels].sort((a, b) => ord[a.userData.tier] - ord[b.userData.tier]); }
    const placed = [], v = this._lv || (this._lv = new THREE.Vector3());
    for (const s of this._lsort) {
      const u = s.userData; s.scale.set(u.frac * k * u.aspect, u.frac * k, 1);
      if (u.tier >= 4 && !all && Math.hypot(s.position.x - cx, s.position.y - cy, s.position.z - cz) >= 150) { s.visible = false; continue; }
      v.copy(u.w).applyMatrix4(cam.matrixWorldInverse); const zc = v.z; v.applyMatrix4(cam.projectionMatrix);
      if (zc > 0 || Math.abs(v.x) > 1.2 || Math.abs(v.y) > 1.2) { s.visible = false; continue; }
      const hw = u.frac * u.aspect / cam.aspect * 1.05, hh = u.frac * 1.05; let ok = false;
      for (const n of (u.tier === 3 ? [0, 1.1, -1.1, 2.2, -2.2] : [0, 1.1, -1.1])) {     // n = shift in label heights
        const y = v.y + n * 2 * hh, r = [v.x - hw, y - hh, v.x + hw, y + hh];
        let hit = false; for (const q of placed) if (r[0] < q[2] && r[2] > q[0] && r[1] < q[3] && r[3] > q[1]) { hit = true; break; }
        if (!hit) { placed.push(r); s.center.set(0.5, 0.5 - n * 1.05); ok = true; break; }
      }
      s.visible = ok;
    }
  }

  // ---------------------------------------------------------------- barriers (rebuilt when the pen size changes)
  buildBarriers(site) {
    if (this.barrierGroup) { for (const c of [...this.barrierGroup.children]) { this.barrierGroup.remove(c); c.geometry?.dispose(); } }
    // one panel, 2.5 m long along x
    const P = new Parts(); const L = 2.5;
    for (const z of [0.12, 1.02]) P.box([0, 0, z], [L, 0.03, 0.035]);
    const nb = 17; for (let j = 0; j < nb; j++) P.box([-L / 2 + 0.07 + j * (L - 0.14) / (nb - 1), 0, 0.57], [0.012, 0.012, 0.9]);
    for (const e of [-1, 1]) { P.box([e * L / 2, 0, 0.52], [0.05, 0.05, 1.05]); P.box([e * L / 2, 0, 0.02], [0.05, 0.6, 0.04]); }
    const geo = P.geometry(), m = mat('#b9bdc2', 0.45, 0.75);
    const items = [];
    for (const s of site.barriers) {
      const Lr = Math.hypot(s.b[0] - s.a[0], s.b[1] - s.a[1]), k = Math.max(1, Math.round(Lr / L)), ang = Math.atan2(s.b[1] - s.a[1], s.b[0] - s.a[0]);
      for (let i = 0; i < k; i++) { const cx = s.a[0] + (s.b[0] - s.a[0]) * (i + 0.5) / k, cy = s.a[1] + (s.b[1] - s.a[1]) * (i + 0.5) / k; items.push([cx, cy, ang, Lr / k / L]); }
    }
    const im = new THREE.InstancedMesh(geo, m, items.length);
    items.forEach((it, i) => { _q.setFromEuler(_e.set(0, 0, it[2])); _m.compose(_p.set(it[0], it[1], 0), _q, _s.set(it[3], 1, 1)); im.setMatrixAt(i, _m); });
    im.castShadow = true; im.receiveShadow = true; im.frustumCulled = false; this.barrierGroup.add(im);
    // bunting: small triangles in three colours, swaying a little in the wind
    const colors = ['#a8332c', '#e9e4d6', '#d9a62e'], bp = colors.map(() => new Parts());
    for (const s of site.barriers) {
      if (!s.bunting) continue;
      const Lr = Math.hypot(s.b[0] - s.a[0], s.b[1] - s.a[1]), nbn = Math.max(1, Math.floor(Lr / 0.42)), ang = Math.atan2(s.b[1] - s.a[1], s.b[0] - s.a[0]);
      for (let j = 0; j < nbn; j++) {
        const t = (j + 0.5) / nbn, qx = s.a[0] + (s.b[0] - s.a[0]) * t, qy = s.a[1] + (s.b[1] - s.a[1]) * t, sag = 0.12 * Math.sin(Math.PI * ((j % 6) / 6)), z = 1.12 - sag;
        const dx = Math.cos(ang) * 0.13, dy = Math.sin(ang) * 0.13;
        bp[j % 3].tri([qx - dx, qy - dy, z], [qx + dx, qy + dy, z], [qx, qy, z - 0.24]);
      }
    }
    this.buntMats = [];
    bp.forEach((p, i) => {
      if (!p.g.length) return;
      const bm = new THREE.MeshStandardMaterial({ color: col(colors[i]), roughness: 0.8, side: THREE.DoubleSide });
      const u = this.uniforms;
      bm.onBeforeCompile = (sh) => { sh.uniforms.uTime = u.uTime; sh.uniforms.uWind = u.uWind; sh.vertexShader = 'uniform float uTime; uniform float uWind;\n' + sh.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>
          float sw = clamp((1.12 - transformed.z) / 0.24, 0.0, 1.0);
          transformed.xy += vec2(sin(uTime * 3.0 + transformed.x * 5.0 + transformed.y * 4.0), cos(uTime * 2.6 + transformed.y * 5.0)) * 0.05 * uWind * sw;`); };
      const g = p.geometry(); const mesh = new THREE.Mesh(g, bm); mesh.castShadow = true; mesh.frustumCulled = false; this.barrierGroup.add(mesh);
    });
  }
}
