// Scene and props. Built in Blender coordinates (x right, y towards the stage, z up) inside a group rotated
// so that three.js sees (x, z, -y). No text, logos or flags anywhere.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { STAGE, TENTS, BAR_COUNTERS, TOWERS, PALMS } from './site.js';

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
  constructor(scene) {
    this.scene = scene;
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
