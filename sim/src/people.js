// Instanced human figures. One InstancedMesh per body variant; every person is posed from a bone texture
// (13 rigid bones, 2-bone leg IK with distance-driven walk phase so planted feet do not slide).
import * as THREE from 'three';
import { MODE, ZONE } from './crowd.js';

const BONES = 13, TEX_W = 32, MAX_ROWS = 5200, VAR_CAP = 2600;
const B = { PELVIS: 0, TORSO: 1, HEAD: 2, THIGH: 3, SHIN: 5, FOOT: 7, UARM: 9, FARM: 11 };
const M = { SKIN: 0, HAIR: 1, SHIRT: 2, PANTS: 3, SHOE: 4, ACC: 5 };

// ---------------------------------------------------------------- palettes (same as look_festival.py)
const PAL = {
  shirt: [['#16161a', .20], ['#6e1f24', .10], ['#f1efe8', .10], ['#8a8d92', .10], ['#3f5f86', .09], ['#5a5f4a', .05], ['#2b3550', .06], ['#7a2a2a', .06], ['#b8a98c', .05], ['#4a6e70', .04], ['#a33b30', .04], ['#d4a92e', .03], ['#3c8f4f', .02], ['#d9642b', .02], ['#c4c6c9', .04]],
  pants: [['#18181b', .30], ['#3f5a82', .25], ['#44464c', .12], ['#8a7a5c', .10], ['#222a40', .10], ['#5a4636', .08], ['#9aa0a6', .05]],
  skin: [['#f0c8a0', .08], ['#d9a577', .14], ['#b9794e', .20], ['#8a5634', .24], ['#5f3a24', .22], ['#40271a', .12]],
  hair: [['#15100c', .60], ['#2a1a10', .20], ['#4a3020', .08], ['#9a9a98', .05], ['#8a6a3a', .04], ['#7a3a1c', .03]],
  shoe: [['#1d1d20', .4], ['#e8e8e4', .2], ['#5a4636', .2], ['#2b3a55', .2]],
  acc: [['#16161a', .3], ['#f1efe8', .2], ['#6e1f24', .2], ['#3f5f86', .2], ['#d4a92e', .1]],
};
const palLin = {};
for (const k in PAL) { palLin[k] = PAL[k].map(([h, w]) => ({ c: new THREE.Color(h), w })); const t = palLin[k].reduce((a, b) => a + b.w, 0); palLin[k].forEach(e => e.w /= t); }
function pick(pal, u) { let a = 0; for (const e of pal) { a += e.w; if (u < a) return e.c; } return pal[pal.length - 1].c; }

// ---------------------------------------------------------------- variants
const VARIANTS = [
  { name: 'm_avg', sex: 'm', shW: 0.205, hipW: 0.095, chest: 0.185, belly: 0.0, leg: 1.0, hair: 'short' },
  { name: 'm_cap', sex: 'm', shW: 0.2, hipW: 0.095, chest: 0.178, belly: 0.01, leg: 1.0, hair: 'short', cap: true },
  { name: 'm_broad_pack', sex: 'm', shW: 0.235, hipW: 0.105, chest: 0.215, belly: 0.025, leg: 1.12, hair: 'short', bag: true },
  { name: 'm_slim_shorts', sex: 'm', shW: 0.19, hipW: 0.09, chest: 0.165, belly: 0.0, leg: 0.92, hair: 'none', shorts: true },
  { name: 'f_long', sex: 'f', shW: 0.178, hipW: 0.1, chest: 0.158, belly: 0.0, leg: 0.95, hair: 'long' },
  { name: 'f_dress', sex: 'f', shW: 0.175, hipW: 0.098, chest: 0.155, belly: 0.0, leg: 0.95, hair: 'long', skirt: true },
  { name: 'f_shorts_bag', sex: 'f', shW: 0.18, hipW: 0.1, chest: 0.16, belly: 0.005, leg: 0.97, hair: 'bun', shorts: true, bag: true },
  { name: 'm_stocky', sex: 'm', shW: 0.225, hipW: 0.108, chest: 0.205, belly: 0.05, leg: 1.1, hair: 'short', shorts: true },
];

class Geo {
  constructor(rest) { this.p = []; this.n = []; this.b = []; this.m = []; this.i = []; this.rest = rest; }
  // rings: [{t, cx, cz, rx, rz}] along y  or  [{t, cx, cy, rx, ry}] along z. Positions absolute (rest pose).
  loft(bone, mat, rings, sides = 10, axis = 'y') {
    const o = this.rest[bone], base = this.p.length / 3, R = rings.length;
    for (const g of rings) for (let s = 0; s < sides; s++) {
      const a = (s / sides) * Math.PI * 2, c = Math.cos(a), sn = Math.sin(a);
      let x, y, z;
      if (axis === 'y') { x = g.cx + g.rx * c; y = g.t; z = g.cz + g.rz * sn; } else { x = g.cx + g.rx * c; y = g.cy + g.ry * sn; z = g.t; }
      this.p.push(x - o[0], y - o[1], z - o[2]); this.b.push(bone); this.m.push(mat);
    }
    const tri = [];
    let score = 0;
    for (let r = 0; r < R - 1; r++) for (let s = 0; s < sides; s++) {
      const a = base + r * sides + s, b2 = base + r * sides + (s + 1) % sides, c = base + (r + 1) * sides + (s + 1) % sides, d = base + (r + 1) * sides + s;
      tri.push([a, b2, c], [a, c, d]);
    }
    // orientation test: face normal vs direction away from the axis
    for (const [a, b2, c] of tri) {
      const A = [this.p[a * 3], this.p[a * 3 + 1], this.p[a * 3 + 2]], Bv = [this.p[b2 * 3], this.p[b2 * 3 + 1], this.p[b2 * 3 + 2]], C = [this.p[c * 3], this.p[c * 3 + 1], this.p[c * 3 + 2]];
      const e1 = [Bv[0] - A[0], Bv[1] - A[1], Bv[2] - A[2]], e2 = [C[0] - A[0], C[1] - A[1], C[2] - A[2]];
      const nx = e1[1] * e2[2] - e1[2] * e2[1], ny = e1[2] * e2[0] - e1[0] * e2[2], nz = e1[0] * e2[1] - e1[1] * e2[0];
      const ox = (A[0] + Bv[0] + C[0]) / 3, oy = (A[1] + Bv[1] + C[1]) / 3, oz = (A[2] + Bv[2] + C[2]) / 3;
      // away from the loft axis (axis through ring centres ~ x=cx,z=cz): use the mean ring centre as reference
      const k = axis === 'y' ? [ox - (rings[0].cx - o[0]), 0, oz - (rings[0].cz - o[2])] : [ox - (rings[0].cx - o[0]), oy - (rings[0].cy - o[1]), 0];
      score += nx * k[0] + ny * k[1] + nz * k[2];
    }
    for (const t of tri) { if (score < 0) this.i.push(t[0], t[2], t[1]); else this.i.push(t[0], t[1], t[2]); }
  }
  // capsule along y from p0 (centre of top cap) to p1 (centre of bottom cap)
  capsule(bone, mat, x, z, y0, y1, r0, r1, sx = 1, sz = 1, sides = 8) {
    const rings = [];
    const cap = (yc, r, dir) => { for (const a of [90, 60, 30]) { const rr = a * Math.PI / 180; rings.push({ t: yc + dir * r * Math.sin(rr), cx: x, cz: z, rx: r * Math.cos(rr) * sx, rz: r * Math.cos(rr) * sz }); } };
    cap(y0, r0, 1);
    for (const u of [0, 0.5, 1]) { const r = r0 + (r1 - r0) * u; rings.push({ t: y0 + (y1 - y0) * u, cx: x, cz: z, rx: r * sx, rz: r * sz }); }
    const bot = []; for (const a of [30, 60, 90]) { const rr = a * Math.PI / 180; bot.push({ t: y1 - r1 * Math.sin(rr), cx: x, cz: z, rx: r1 * Math.cos(rr) * sx, rz: r1 * Math.cos(rr) * sz }); }
    // rings run bottom-to-top reversed order: keep top-to-bottom, so reverse the top cap order
    const top = rings.slice(0, 3).reverse(), mid = rings.slice(3);
    // top cap currently from pole (a=90) ... we want pole first: a=90 is first -> fine; re-order to pole,60,30
    this.loft(bone, mat, [...rings.slice(0, 3), ...mid, ...bot], sides, 'y');
  }
  ellipsoid(bone, mat, cx, cy, cz, rx, ry, rz, sides = 10, rings = 7) {
    const R = [];
    for (let k = 0; k <= rings; k++) { const a = Math.PI / 2 - (k / rings) * Math.PI; R.push({ t: cy + ry * Math.sin(a), cx, cz, rx: Math.max(0, rx * Math.cos(a)), rz: Math.max(0, rz * Math.cos(a)) }); }
    this.loft(bone, mat, R, sides, 'y');
  }
  geometry() {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(this.p, 3));
    g.setAttribute('aBone', new THREE.Float32BufferAttribute(this.b, 1));
    g.setAttribute('aMat', new THREE.Float32BufferAttribute(this.m, 1));
    g.setIndex(this.i);
    g.computeVertexNormals();
    return g;
  }
}

function buildVariant(v) {
  const sg = [1, -1];   // side 0 = +x (left), 1 = -x
  const hw = v.hipW, sw = v.shW;
  const rest = [];
  rest[B.PELVIS] = [0, 0.90, 0]; rest[B.TORSO] = [0, 0.98, 0]; rest[B.HEAD] = [0, 1.50, 0];
  for (let s = 0; s < 2; s++) {
    rest[B.THIGH + s] = [sg[s] * hw, 0.90, 0]; rest[B.SHIN + s] = [sg[s] * hw, 0.49, 0]; rest[B.FOOT + s] = [sg[s] * hw, 0.08, 0];
    rest[B.UARM + s] = [sg[s] * sw, 1.40, 0]; rest[B.FARM + s] = [sg[s] * sw, 1.12, 0];
  }
  const g = new Geo(rest), f = v.sex === 'f', lg = v.leg;
  const ring = (t, rx, rz, cx = 0, cz = 0) => ({ t, cx, cz, rx, rz });
  // pelvis
  g.loft(B.PELVIS, M.PANTS, [ring(0.74, 0, 0), ring(0.79, 0.12, 0.085), ring(0.86, hw * 1.75 + (f ? 0.02 : 0), 0.105), ring(0.95, hw * 1.65, 0.10), ring(1.01, 0.14, 0.088)], 12);
  if (v.skirt) g.loft(B.PELVIS, M.PANTS, [ring(1.0, 0.15, 0.10), ring(0.9, 0.19, 0.14), ring(0.75, 0.24, 0.19), ring(0.62, 0.275, 0.225), ring(0.60, 0.27, 0.22)], 12);
  // torso
  const c = v.chest, bl = v.belly;
  g.loft(B.TORSO, M.SHIRT, [ring(0.93, 0.152, 0.098), ring(1.06, 0.148 + bl * 0.6, 0.095 + bl), ring(1.18, c * 0.95 + bl * 0.5, 0.108 + bl), ring(1.30, c, 0.114 + (f ? 0.012 : 0)), ring(1.38, sw * 0.98, 0.104), ring(1.45, 0.125, 0.082), ring(1.50, 0.06, 0.052), ring(1.53, 0, 0)], 12);
  // head
  g.capsule(B.HEAD, M.SKIN, 0, 0.005, 1.50, 1.62, 0.053, 0.05, 1, 1, 8);          // neck
  g.ellipsoid(B.HEAD, M.SKIN, 0, 1.665, 0.006, 0.082, 0.108, 0.097, 12, 8);
  g.ellipsoid(B.HEAD, M.SKIN, 0, 1.652, 0.099, 0.012, 0.021, 0.02, 6, 4);          // nose
  for (const x of [-1, 1]) g.ellipsoid(B.HEAD, M.SKIN, x * 0.082, 1.668, 0.0, 0.01, 0.026, 0.02, 6, 4);
  if (v.hair !== 'none') {
    g.ellipsoid(B.HEAD, M.HAIR, 0, 1.688, -0.013, 0.09, 0.093, 0.106, 12, 7);
    if (v.hair === 'long') g.loft(B.HEAD, M.HAIR, [ring(1.74, 0.082, 0.04, 0, -0.07), ring(1.56, 0.086, 0.05, 0, -0.082), ring(1.40, 0.08, 0.05, 0, -0.082), ring(1.30, 0.055, 0.035, 0, -0.075), ring(1.27, 0, 0, 0, -0.075)], 8);
    if (v.hair === 'bun') g.ellipsoid(B.HEAD, M.HAIR, 0, 1.78, -0.07, 0.045, 0.045, 0.045, 8, 5);
  }
  if (v.cap) {
    g.loft(B.HEAD, M.ACC, [ring(1.705, 0.098, 0.11, 0, -0.005), ring(1.75, 0.099, 0.112, 0, -0.005), ring(1.8, 0.085, 0.095, 0, -0.005), ring(1.82, 0, 0, 0, -0.005)], 12);
    g.loft(B.HEAD, M.ACC, [{ t: 0.07, cx: 0, cy: 1.725, rx: 0.075, ry: 0.006 }, { t: 0.16, cx: 0, cy: 1.72, rx: 0.07, ry: 0.006 }, { t: 0.19, cx: 0, cy: 1.72, rx: 0.04, ry: 0.004 }], 8, 'z');
  }
  // arms
  const sleeves = v.sleeve ?? (f ? 1 : 1);
  for (let s = 0; s < 2; s++) {
    const x = sg[s] * sw;
    g.capsule(B.UARM + s, M.SHIRT, x, 0, 1.40, 1.12, 0.052, 0.046, 1, 1, 10);
    g.capsule(B.FARM + s, M.SKIN, x, 0, 1.12, 0.87, 0.033, 0.03, 1, 1, 8);
    g.ellipsoid(B.FARM + s, M.SKIN, x, 0.81, 0.012, 0.032, 0.062, 0.04, 8, 5);
  }
  // legs and shoes
  for (let s = 0; s < 2; s++) {
    const x = sg[s] * hw;
    g.capsule(B.THIGH + s, v.skirt ? M.SKIN : M.PANTS, x, 0, 0.90, 0.49, 0.086 * lg, 0.066 * lg, 1, 1, 8);
    g.capsule(B.SHIN + s, v.shorts || v.skirt ? M.SKIN : M.PANTS, x, 0, 0.49, 0.08, 0.06 * lg, 0.043, 1, 1.0, 8);
    g.loft(B.FOOT + s, M.SHOE, [{ t: -0.075, cx: x, cy: 0.045, rx: 0.03, ry: 0.035 }, { t: -0.045, cx: x, cy: 0.05, rx: 0.048, ry: 0.05 }, { t: 0.06, cx: x, cy: 0.04, rx: 0.052, ry: 0.046 }, { t: 0.14, cx: x, cy: 0.032, rx: 0.05, ry: 0.036 }, { t: 0.2, cx: x, cy: 0.025, rx: 0.03, ry: 0.022 }, { t: 0.215, cx: x, cy: 0.025, rx: 0, ry: 0 }], 8, 'z');
  }
  // the loft rest origin of feet: ankle at y 0.08, so ring cy values are absolute heights (0.025..0.05 -> shoe near the ground)
  if (v.bag) g.ellipsoid(B.TORSO, M.ACC, 0, 1.22, -0.135, 0.1, 0.16, 0.06, 10, 6);
  const geo = g.geometry();
  return { geo, rest: { hipW: hw, shW: sw, ...v } };
}

// ---------------------------------------------------------------- shader patch
const PATCH_UNI = `
uniform highp sampler2D uPose; uniform int uBase;
attribute float aBone; attribute float aMat;
varying vec3 vPCol;
`;
function patchMaterial(mat, uniforms, withColour) {
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.uPose = uniforms.uPose; sh.uniforms.uBase = uniforms.uBase;
    sh.vertexShader = sh.vertexShader.replace('void main() {', PATCH_UNI + '\nvoid main() {');
    const poseCode = `
      int pRow = uBase + gl_InstanceID; int pBone = int(aBone + 0.5);
      vec4 pQ = texelFetch(uPose, ivec2(pBone * 2, pRow), 0);
      vec4 pT = texelFetch(uPose, ivec2(pBone * 2 + 1, pRow), 0);`;
    if (withColour === true) {
      sh.vertexShader = sh.vertexShader.replace('#include <beginnormal_vertex>', `#include <beginnormal_vertex>\n${poseCode}\n objectNormal = objectNormal + 2.0 * cross(pQ.xyz, cross(pQ.xyz, objectNormal) + pQ.w * objectNormal);`);
      sh.vertexShader = sh.vertexShader.replace('#include <begin_vertex>', `vec3 transformed = position * pT.w; transformed += 2.0 * cross(pQ.xyz, cross(pQ.xyz, transformed) + pQ.w * transformed); transformed += pT.xyz;
        vPCol = texelFetch(uPose, ivec2(26 + int(aMat + 0.5), pRow), 0).rgb;`);
      sh.fragmentShader = sh.fragmentShader.replace('void main() {', 'varying vec3 vPCol;\nvoid main() {').replace('#include <color_fragment>', 'diffuseColor.rgb *= vPCol;');
    } else if (withColour === 'id') {   // flat id colour: R, G = row + 1 (16 bit), B = 255 on the head bone
      sh.vertexShader = sh.vertexShader.replace('varying vec3 vPCol;', 'flat varying vec3 vPCol;');
      sh.vertexShader = sh.vertexShader.replace('#include <begin_vertex>', `${poseCode}\n vec3 transformed = position * pT.w; transformed += 2.0 * cross(pQ.xyz, cross(pQ.xyz, transformed) + pQ.w * transformed); transformed += pT.xyz;
        int pid = pRow + 1; vPCol = vec3(float(pid & 255), float((pid >> 8) & 255), pBone == 2 ? 255.0 : 0.0) / 255.0;`);
      sh.fragmentShader = sh.fragmentShader.replace('void main() {', 'flat varying vec3 vPCol;\nvoid main() {').replace('#include <opaque_fragment>', 'gl_FragColor = vec4(vPCol, 1.0);');
    } else {   // depth material
      sh.vertexShader = sh.vertexShader.replace('#include <begin_vertex>', `${poseCode}\n vec3 transformed = position * pT.w; transformed += 2.0 * cross(pQ.xyz, cross(pQ.xyz, transformed) + pQ.w * transformed); transformed += pT.xyz;`);
    }
  };
  mat.customProgramCacheKey = () => 'people' + (withColour === 'id' ? 'i' : withColour ? 'c' : 'd');
}

// ---------------------------------------------------------------- pose math (allocation free)
const Q = (n) => new Float64Array(4 * n);
function qmul(o, a, b) {
  const ax = a[0], ay = a[1], az = a[2], aw = a[3], bx = b[0], by = b[1], bz = b[2], bw = b[3];
  o[0] = aw * bx + ax * bw + ay * bz - az * by; o[1] = aw * by - ax * bz + ay * bw + az * bx; o[2] = aw * bz + ax * by - ay * bx + az * bw; o[3] = aw * bw - ax * bx - ay * by - az * bz;
}
function qaxis(o, ax, ay, az, ang) { const s = Math.sin(ang / 2); o[0] = ax * s; o[1] = ay * s; o[2] = az * s; o[3] = Math.cos(ang / 2); }
function qfromto(o, fx, fy, fz, tx, ty, tz) {    // unit vectors
  const d = fx * tx + fy * ty + fz * tz;
  if (d < -0.9999) { o[0] = 1; o[1] = 0; o[2] = 0; o[3] = 0; return; }
  let cx = fy * tz - fz * ty, cy = fz * tx - fx * tz, cz = fx * ty - fy * tx;
  const w = 1 + d; const l = Math.hypot(cx, cy, cz, w); o[0] = cx / l; o[1] = cy / l; o[2] = cz / l; o[3] = w / l;
}
function qrot(q, x, y, z, out) {   // rotate vector
  const qx = q[0], qy = q[1], qz = q[2], qw = q[3];
  const tx = 2 * (qy * z - qz * y), ty = 2 * (qz * x - qx * z), tz = 2 * (qx * y - qy * x);
  out[0] = x + qw * tx + (qy * tz - qz * ty); out[1] = y + qw * ty + (qz * tx - qx * tz); out[2] = z + qw * tz + (qx * ty - qy * tx);
}
const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const mix = (a, b, t) => a + (b - a) * t;

function hash32(n) { n = Math.imul(n ^ (n >>> 16), 0x45d9f3b); n = Math.imul(n ^ (n >>> 16), 0x45d9f3b); return (n ^ (n >>> 16)) >>> 0; }
function rngFrom(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

// ---------------------------------------------------------------- renderer
export class People {
  constructor(scene, capacity = 4800) {
    this.scene = scene; this.cap = capacity;
    this.pose = new Float32Array(TEX_W * MAX_ROWS * 4);
    this.tex = new THREE.DataTexture(this.pose, TEX_W, MAX_ROWS, THREE.RGBAFormat, THREE.FloatType);
    this.tex.minFilter = this.tex.magFilter = THREE.NearestFilter; this.tex.generateMipmaps = false; this.tex.needsUpdate = true;
    this.variants = []; this.meshes = [];
    const ident = new THREE.Matrix4();
    for (let k = 0; k < VARIANTS.length; k++) {
      const { geo, rest } = buildVariant(VARIANTS[k]);
      this.variants.push(rest);
      const uniforms = { uPose: { value: this.tex }, uBase: { value: 0 } };
      const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.82, metalness: 0.0 });
      patchMaterial(mat, uniforms, true);
      const idm = new THREE.MeshBasicMaterial({ color: 0xffffff, fog: false, toneMapped: false }); patchMaterial(idm, uniforms, 'id');
      const depth = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking });
      patchMaterial(depth, uniforms, false);
      const mesh = new THREE.InstancedMesh(geo, mat, VAR_CAP);
      for (let i = 0; i < VAR_CAP; i++) mesh.setMatrixAt(i, ident);
      mesh.instanceMatrix.needsUpdate = true; mesh.instanceMatrix.usage = THREE.StaticDrawUsage;
      mesh.frustumCulled = false; mesh.castShadow = true; mesh.receiveShadow = true; mesh.customDepthMaterial = depth; mesh.count = 0;
      mesh.userData.uniforms = uniforms; mesh.userData.idMat = idm; mesh.userData.colMat = mat; mesh.layers.set(1); mesh.name = 'people_' + VARIANTS[k].name;
      scene.add(mesh); this.meshes.push(mesh);
    }
    const n = capacity;
    this.appUid = new Int32Array(n).fill(-1); this.appVar = new Uint8Array(n); this.appH = new Float32Array(n);
    this.appCol = new Float32Array(n * 18);
    this.phase = new Float32Array(n); this.sitAmt = new Float32Array(n); this.armAmt = new Float32Array(n); this.walkAmt = new Float32Array(n);
    this.rx = new Float64Array(n); this.ry = new Float64Array(n); this.lastRX = new Float64Array(n); this.lastRY = new Float64Array(n); this.fresh = new Uint8Array(n);
    this.counts = new Int32Array(VARIANTS.length); this.rowOf = new Int32Array(n);
    this.energy = 0.5; this.time = 0; this.lastTime = 0;
    this.s = { q: Q(14), t: new Float64Array(14 * 3), tmpq: Q(6) };
    this._pool = Array.from({ length: 48 }, () => new Float64Array(4)); this._pi = 0; this._q = () => this._pool[this._pi++];
    this._qo = new Float64Array(4); this.v3 = new Float64Array(3); this.v3b = new Float64Array(3);
    this.stats = { drawn: 0 };
  }

  appearance(crowd, i, seed) {
    const uid = crowd.uid[i];
    if (this.appUid[i] === uid) return;
    this.appUid[i] = uid; this.fresh[i] = 1;
    const r = rngFrom(hash32(uid * 2654435761 + seed * 97 + 13));
    const steward = crowd.steward ? (crowd.steward[i] === 1 ? 1 : 0) : 0;
    const vi = Math.min(VARIANTS.length - 1, Math.floor(r() * VARIANTS.length));
    const fem = VARIANTS[vi].sex === 'f';
    const g = () => (r() + r() + r() + r() - 2) / 0.58;   // roughly N(0,1)
    let h = fem ? 1.645 + 0.06 * g() : 1.775 + 0.07 * g();
    if (steward) h = 1.8 + 0.05 * g();
    this.appVar[i] = vi; this.appH[i] = Math.min(1.95, Math.max(1.55, h));
    const skin = pick(palLin.skin, r()), hair = pick(palLin.hair, r());
    let shirt = pick(palLin.shirt, r()), pants = pick(palLin.pants, r());
    if (VARIANTS[vi].skirt && r() < 0.6) pants = shirt;
    if (steward) { shirt = new THREE.Color('#c4d818'); pants = new THREE.Color('#18181b'); }
    const shoe = pick(palLin.shoe, r()), acc = pick(palLin.pants, r());
    const o = i * 18, set = (k, c) => { this.appCol[o + k * 3] = c.r; this.appCol[o + k * 3 + 1] = c.g; this.appCol[o + k * 3 + 2] = c.b; };
    set(0, skin); set(1, hair); set(2, shirt); set(3, pants); set(4, shoe); set(5, steward ? new THREE.Color('#c4d818') : acc);
  }

  // alpha: interpolation between the previous and current sim state (0..1)
  update(crowd, alpha, simTime, energy, seed = 0) {
    const dtSim = Math.max(0, simTime - this.lastTime); this.lastTime = simTime;
    this.counts.fill(0);
    const n = crowd.hi;
    for (let i = 0; i < n; i++) { if (!crowd.alive[i]) continue; this.appearance(crowd, i, seed); this.counts[this.appVar[i]]++; }
    // row bases
    let base = 0; const bases = [];
    for (let k = 0; k < VARIANTS.length; k++) { bases.push(base); const c = Math.min(this.counts[k], VAR_CAP); this.meshes[k].count = c; this.meshes[k].userData.uniforms.uBase.value = base; base += this.counts[k]; }
    const fillRow = bases.slice();
    let drawn = 0;
    for (let i = 0; i < n; i++) {
      if (!crowd.alive[i]) continue;
      const k = this.appVar[i];
      const row = fillRow[k]++; if (row >= MAX_ROWS || row - bases[k] >= VAR_CAP) continue;
      this.rowOf[i] = row;
      this.poseAgent(crowd, i, row, alpha, simTime, dtSim, energy);
      drawn++;
    }
    this.stats.drawn = drawn;
    this.tex.needsUpdate = true;
  }

  poseAgent(crowd, i, row, alpha, T, dtSim, energy) {
    const var_ = this.variants[this.appVar[i]], P = this.pose, o = row * TEX_W * 4;
    const px = crowd.px ? crowd.px[i] : crowd.x[i], py = crowd.px ? crowd.py[i] : crowd.y[i];
    const X = px + (crowd.x[i] - px) * alpha, Y = py + (crowd.y[i] - py) * alpha;
    if (this.fresh[i]) { this.lastRX[i] = X; this.lastRY[i] = Y; this.fresh[i] = 0; this.phase[i] = (hash32(crowd.uid[i]) % 1000) / 1000; this.sitAmt[i] = crowd.sit[i]; this.walkAmt[i] = 0; this.armAmt[i] = 0; }
    const dist = Math.hypot(X - this.lastRX[i], Y - this.lastRY[i]); this.lastRX[i] = X; this.lastRY[i] = Y;
    const s = this.appH[i] / 1.75, sp = crowd.speed[i], prop = crowd.prop[i];
    let zone = crowd.zone[i], mode = crowd.mode[i];
    const elev = crowd.elev[i], performer = crowd.steward[i] === 2;
    if (performer) { zone = ZONE.FRONT; energy = 1; }
    const moving = sp > 0.18 && crowd.sit[i] === 0 && dist < 2;
    const wTarget = moving ? smooth(0.15, 0.55, sp) : 0;
    this.walkAmt[i] += (wTarget - this.walkAmt[i]) * Math.min(1, dtSim * 8);
    this.sitAmt[i] += ((crowd.sit[i] ? 1 : 0) - this.sitAmt[i]) * Math.min(1, dtSim * 2.2);
    const walk = this.walkAmt[i], sit = this.sitAmt[i];
    const S = s * (0.8 + 0.35 * Math.min(1, sp / 1.4));
    if (moving) this.phase[i] = (this.phase[i] + dist / S) % 1000;
    const ph = this.phase[i];
    // arms up
    let armT = 0;
    if (performer) armT = smooth(0.35, 0.65, 0.5 + 0.5 * Math.sin(2 * Math.PI * (T / 5 + prop * 3)));
    else if (!moving && sit < 0.3 && energy > 0.02) {
      const stage = zone === ZONE.FRONT ? 1 : zone === ZONE.BACK ? 0.5 : 0.12;
      const wave = 0.5 + 0.5 * Math.sin(2 * Math.PI * (T / 7.5 - Y / 24) + prop * 3);
      const score = 0.55 * prop + 0.45 * wave;
      armT = smooth(1.02 - 0.55 * energy * stage - 0.05, 1.02 - 0.55 * energy * stage + 0.05, score) * (stage > 0.3 ? 1 : 0.6);
    }
    this.armAmt[i] += (armT - this.armAmt[i]) * Math.min(1, dtSim * 3.5);
    const arm = this.armAmt[i];
    const uidr = (crowd.uid[i] * 0.6180339) % 1;
    const armMode = uidr < 0.7 ? 3 : uidr < 0.85 ? 1 : 2;      // both / left / right
    // --- agent frame pose
    const swayF = 0.35 + 0.15 * prop, swayP = prop * 6.28;
    const sw = Math.sin(2 * Math.PI * swayF * T + swayP);
    const stand = 1 - walk, ground = 1 - sit;
    const bounce = energy * stand * ground * (zone === ZONE.FRONT ? 1 : 0.5) * Math.abs(Math.sin(2 * Math.PI * (1.0 + 0.5 * prop) * T + swayP)) * 0.022 * s;
    const hipW = var_.hipW * s, L1 = 0.41 * s, L2 = 0.41 * s;
    const sq = this.s.q, st = this.s.t;
    // legs: ankle targets in agent frame
    const ankle = [0, 0, 0, 0, 0, 0];
    let pelvisY = 0.90 * s;
    let leg0 = 0, leg1 = 0, lift0 = 0, lift1 = 0, pitch0 = 0, pitch1 = 0;
    const D = 0.6 * S;
    if (walk > 0.01) {
      for (let k = 0; k < 2; k++) {
        const u = (ph + (k ? 0.5 : 0)) % 1; let z, lift, pitch;
        if (u < 0.6) { z = D / 2 - D * (u / 0.6); lift = 0; pitch = mix(0.28, -0.35, smooth(0.78, 1.0, u / 0.6)) * (u / 0.6 < 0.2 ? 1 - (u / 0.6) / 0.2 * 0.8 : 0.2); }
        else { const w = (u - 0.6) / 0.4; z = -D / 2 + D * (0.5 - 0.5 * Math.cos(Math.PI * w)); lift = 0.085 * s * Math.sin(Math.PI * w); pitch = mix(-0.35, 0.3, smooth(0.0, 1.0, w)); }
        if (k) { leg1 = z; lift1 = lift; pitch1 = pitch; } else { leg0 = z; lift0 = lift; pitch0 = pitch; }
      }
      const Leff = 0.985 * (L1 + L2);
      let needs = 1e9;
      for (const [z, l] of [[leg0, lift0], [leg1, lift1]]) { if (l < 0.01) needs = Math.min(needs, Math.sqrt(Math.max(0.01, Leff * Leff - z * z))); }
      if (needs > 1e8) needs = Leff;
      pelvisY = mix(0.90 * s, 0.08 * s + needs, walk);
    }
    // standing / sitting blend of the ankle targets
    const sitY = 0.11 * s;
    pelvisY = mix(pelvisY, sitY, sit);
    pelvisY += bounce * (1 - sit);
    const pelvisX = (sw * 0.012 * s + 0.0) * stand * ground;
    const pelvisZ = 0;
    const toe = 0.12 + 0.06 * prop;
    const legAnkle = (side) => {   // returns ankle target x,y,z in agent frame
      const sgn = side ? -1 : 1;
      const wz = side ? leg1 : leg0, wl = side ? lift1 : lift0;
      let ax = sgn * (hipW + 0.012 * s), ay = 0.08 * s, az = 0;
      const standX = sgn * (hipW + 0.02 * s + 0.01 * (prop - 0.5)), standZ = (side ? -1 : 1) * 0.04 * s * (prop - 0.4);
      const sx = sgn * (hipW + 0.04 * s), sy = 0.08 * s, sz = (0.42 + 0.12 * ((crowd.uid[i] * 0.37) % 1) + (side ? 0.07 : 0)) * s;
      ax = mix(mix(standX, sgn * (hipW + 0.012 * s), walk), sx, sit);
      ay = mix(0.08 * s + wl * walk, sy, sit);
      az = mix(mix(standZ, wz, walk), sz, sit);
      return [ax, ay, az];
    };
    const poleY = sit * 0.9, poleZ = 1 - sit * 0.5;
    // write helper
    const W = (bone, qx, qy, qz, qw, tx, ty, tz, scl) => { const b = o + bone * 8; P[b] = qx; P[b + 1] = qy; P[b + 2] = qz; P[b + 3] = qw; P[b + 4] = tx; P[b + 5] = ty; P[b + 6] = tz; P[b + 7] = scl; };
    // yaw (agent frame -> world): forward z maps to heading
    const th = crowd.heading[i];
    const psi = Math.atan2(Math.cos(th), -Math.sin(th));
    this._pi = 0; const qyaw = this._q(); qaxis(qyaw, 0, 1, 0, psi);
    const wx = X, wz = -Y;
    const tmp = this.v3;
    const out = (bone, ql, lx, ly, lz, scl) => {   // local agent-frame quat + position -> world
      const qw_ = this._qo; qmul(qw_, qyaw, ql);
      qrot(qyaw, lx, ly, lz, tmp);
      W(bone, qw_[0], qw_[1], qw_[2], qw_[3], wx + tmp[0], tmp[1] + elev, wz + tmp[2], scl);
    };
    // pelvis
    const lean = (0.04 * walk + (energy > 0.3 ? 0 : 0)) + sit * 0.0;
    const pool = this._pool; const qp = pool[40], qa = pool[41], qb = pool[42];
    qaxis(qa, 0, 0, 1, sw * 0.02 * stand * ground + (walk > 0.01 ? Math.sin(2 * Math.PI * ph) * 0.04 * walk : 0));   // roll
    qaxis(qb, 1, 0, 0, lean);
    qmul(qp, qb, qa);
    out(B.PELVIS, qp, pelvisX, pelvisY, pelvisZ, s);
    // torso
    const qt = this._q(), qt1 = this._q(), qt2 = this._q(), qt3 = this._q();
    qaxis(qt1, 0, 0, 1, -sw * 0.035 * stand * ground - (walk > 0.01 ? Math.sin(2 * Math.PI * ph) * 0.05 * walk : 0));
    qaxis(qt2, 0, 1, 0, (walk > 0.01 ? Math.sin(2 * Math.PI * ph) * 0.12 * walk : 0) + 0.06 * Math.sin(T * 0.7 + swayP) * stand);
    qaxis(qt3, 1, 0, 0, 0.03 + 0.05 * walk - 0.05 * sit + 0.03 * (var_.belly > 0.03 ? 1 : 0) + (prop - 0.5) * 0.04);
    const qtt = this._q(); qmul(qtt, qt2, qt1); qmul(qt, qt3, qtt);
    const qtw = this._q(); qmul(qtw, qp, qt);                      // torso world(agent) rotation
    const tor = [0, 0, 0]; qrot(qp, 0, 0.08 * s, 0, tor);
    const tox = pelvisX + tor[0], toy = pelvisY + tor[1], toz = pelvisZ + tor[2];
    out(B.TORSO, qtw, tox, toy, toz, s);
    // head
    const hv = [0, 0, 0]; qrot(qtw, 0, 0.52 * s, 0, hv);
    const qh = this._q(), qh1 = this._q(), qh2 = this._q(), qhw = this._q();
    const up = (zone === ZONE.FRONT ? -0.16 : zone === ZONE.BACK ? -0.07 : 0) * ground;
    qaxis(qh1, 1, 0, 0, up + 0.05 * Math.sin(T * 0.9 + swayP * 2)); qaxis(qh2, 0, 1, 0, 0.35 * Math.sin(T * 0.45 + swayP) * stand + (prop - 0.5) * 0.3 * ground);
    qmul(qh, qh2, qh1); qmul(qhw, qtw, qh);
    out(B.HEAD, qhw, tox + hv[0], toy + hv[1], toz + hv[2], s);
    // legs
    const H = [0, 0, 0], K = [0, 0, 0], A = [0, 0, 0];
    for (let side = 0; side < 2; side++) {
      const sgn = side ? -1 : 1;
      const a = legAnkle(side);
      const hip = [pelvisX + sgn * hipW, pelvisY, pelvisZ];
      let dx = a[0] - hip[0], dy = a[1] - hip[1], dz = a[2] - hip[2], d = Math.hypot(dx, dy, dz);
      const dmax = (L1 + L2) * 0.998, dmin = Math.abs(L1 - L2) + 0.02;
      const dc = Math.min(dmax, Math.max(dmin, d));
      const ux = dx / d, uy = dy / d, uz = dz / d;
      const ca = (L1 * L1 + dc * dc - L2 * L2) / (2 * L1 * dc), al = Math.acos(Math.min(1, Math.max(-1, ca)));
      // pole direction (forward, up when sitting), orthogonalised against the hip-ankle axis; knees slightly out
      let pxv = sgn * 0.12 * sit, pyv = poleY, pzv = poleZ;
      const dp = pxv * ux + pyv * uy + pzv * uz; pxv -= dp * ux; pyv -= dp * uy; pzv -= dp * uz;
      const pl = Math.hypot(pxv, pyv, pzv) || 1; pxv /= pl; pyv /= pl; pzv /= pl;
      const cs = Math.cos(al), sn = Math.sin(al);
      K[0] = hip[0] + L1 * (cs * ux + sn * pxv); K[1] = hip[1] + L1 * (cs * uy + sn * pyv); K[2] = hip[2] + L1 * (cs * uz + sn * pzv);
      const ax_ = hip[0] + ux * dc, ay_ = hip[1] + uy * dc, az_ = hip[2] + uz * dc;     // reachable ankle
      let kx = K[0] - hip[0], ky = K[1] - hip[1], kz = K[2] - hip[2], kl = Math.hypot(kx, ky, kz); kx /= kl; ky /= kl; kz /= kl;
      const qth = this._q(); qfromto(qth, 0, -1, 0, kx, ky, kz);
      out(B.THIGH + side, qth, hip[0], hip[1], hip[2], s);
      let sx = ax_ - K[0], sy = ay_ - K[1], sz = az_ - K[2], sl = Math.hypot(sx, sy, sz); sx /= sl; sy /= sl; sz /= sl;
      const qsh = this._q(); qfromto(qsh, 0, -1, 0, sx, sy, sz);
      out(B.SHIN + side, qsh, K[0], K[1], K[2], s);
      // foot: flat on the ground, pitch from the walk cycle, toes out
      const qf = this._q(), qf1 = this._q(), qf2 = this._q();
      const fp = side ? pitch1 : pitch0;
      qaxis(qf1, 1, 0, 0, -fp * walk - sit * 0.15); qaxis(qf2, 0, 1, 0, sgn * toe * (1 - sit * 0.3));
      qmul(qf, qf2, qf1);
      out(B.FOOT + side, qf, a[0], a[1], a[2], s);
    }
    // arms (directions in torso frame)
    const shoulderY = 0.42 * s;
    for (let side = 0; side < 2; side++) {
      const sgn = side ? -1 : 1;
      const sh = [0, 0, 0]; qrot(qtw, sgn * var_.shW * s, shoulderY, 0, sh);
      const shx = tox + sh[0], shy = toy + sh[1], shz = toz + sh[2];
      // swing opposite to the same-side leg
      const sa = Math.sin(2 * Math.PI * (ph + (side ? 0 : 0.5)));
      const swing = 0.42 * walk * sa;
      let ux = sgn * 0.13, uy = -0.98, uz = 0.02 + Math.sin(swing) * 1.0;
      uy = -Math.cos(swing) * 0.98;
      // sitting: hands on knees
      ux = mix(ux, sgn * 0.12, sit); uz = mix(uz, 0.38, sit); uy = mix(uy, -0.9, sit);
      // arms up
      const raise = ((armMode & (side ? 2 : 1)) ? 1 : 0) * arm;
      const wv = Math.sin(2 * Math.PI * (1.6 + prop * 0.6) * T + prop * 9 + side * 1.7);
      const upx = sgn * 0.42 + 0.12 * wv, upy = 0.85, upz = 0.22;
      ux = mix(ux, upx, raise); uy = mix(uy, upy, raise); uz = mix(uz, upz, raise);
      let ul = Math.hypot(ux, uy, uz); ux /= ul; uy /= ul; uz /= ul;
      let fx = ux * 0.5 + sgn * 0.02, fy = uy * 0.5 - 0.55, fz = uz * 0.5 + 0.55 * (1 - raise) + 0.35 * walk * Math.max(0, -sa) + 0.2 * sit;
      fy = mix(fy, 0.95, raise); fx = mix(fx, sgn * 0.1 + 0.4 * wv * 0.5, raise); fz = mix(fz, 0.1, raise);
      let fl = Math.hypot(fx, fy, fz); fx /= fl; fy /= fl; fz /= fl;
      const qu = this._q(), quw = this._q(); qfromto(qu, 0, -1, 0, ux, uy, uz); qmul(quw, qtw, qu);
      out(B.UARM + side, quw, shx, shy, shz, s);
      const el = [0, 0, 0]; qrot(qtw, ux * 0.28 * s, uy * 0.28 * s, uz * 0.28 * s, el);
      const qf_ = this._q(), qfw = this._q(); qfromto(qf_, 0, -1, 0, fx, fy, fz); qmul(qfw, qtw, qf_);
      out(B.FARM + side, qfw, shx + el[0], shy + el[1], shz + el[2], s);
    }
    // colours
    const c = i * 18, b0 = o + 26 * 4;
    for (let k = 0; k < 6; k++) { P[b0 + k * 4] = this.appCol[c + k * 3]; P[b0 + k * 4 + 1] = this.appCol[c + k * 3 + 1]; P[b0 + k * 4 + 2] = this.appCol[c + k * 3 + 2]; }
  }
}
