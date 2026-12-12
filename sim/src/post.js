// Render pipeline: scene -> HDR target (MSAA + depth texture) -> depth-only ambient occlusion (half res, bilateral blur)
// -> bloom (dual filter) -> one final pass: AO, bloom, exposure, AgX tone mapping, softness, grain, vignette, grade, label.
import * as THREE from 'three';

const FS_VERT = 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';

function fsq() {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 2, 0, 0, 2], 2));
  return g;
}

const AO_FS = `#include <packing>
varying vec2 vUv; uniform sampler2D tDepth; uniform vec2 uTexel; uniform float uNear, uFar, uRadius, uProjX, uProjY, uStrength, uFrame;
  float vz(vec2 uv){ float d = texture2D(tDepth, uv).x; return perspectiveDepthToViewZ(d, uNear, uFar); }
  vec3 vp(vec2 uv){ float z = vz(uv); return vec3((uv * 2.0 - 1.0) * vec2(-z / uProjX, -z / uProjY), z); }
  float ign(vec2 p){ return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }
  void main(){
    float d0 = texture2D(tDepth, vUv).x; if (d0 > 0.99999) { gl_FragColor = vec4(1.0); return; }
    vec3 P = vp(vUv); vec2 dx = vec2(uTexel.x, 0.0), dy = vec2(0.0, uTexel.y);
    vec3 Pl = vp(vUv - dx), Pr = vp(vUv + dx), Pu = vp(vUv + dy), Pd = vp(vUv - dy);
    vec3 ex = abs(Pr.z - P.z) < abs(P.z - Pl.z) ? Pr - P : P - Pl; vec3 ey = abs(Pu.z - P.z) < abs(P.z - Pd.z) ? Pu - P : P - Pd;
    vec3 N = normalize(cross(ex, ey)); if (N.z < 0.0) N = -N;
    float rpx = clamp(uRadius * uProjY * 0.5 / -P.z / uTexel.y * 0.5, 2.0, 70.0);   // radius in texels of the AO target
    float ang0 = ign(gl_FragCoord.xy + uFrame) * 6.2831853, sum = 0.0;
    for (int i = 0; i < 14; i++) {
      float f = (float(i) + 0.5) / 14.0; float a = ang0 + float(i) * 2.399963; float r = rpx * f * f * 0.9 + 1.0;
      vec2 uv = vUv + vec2(cos(a), sin(a)) * r * uTexel;
      vec3 S = vp(uv); vec3 v = S - P; float vv = dot(v, v), l = sqrt(vv);
      float w = smoothstep(uRadius * 1.6, uRadius * 0.4, l);
      sum += max(0.0, dot(N, v) / max(l, 1e-4) - 0.12) * w;
    }
    float ao = clamp(1.0 - sum / 14.0 * 2.0 * uStrength, 0.0, 1.0);
    gl_FragColor = vec4(vec3(ao), 1.0);
  }`;

const BLUR_FS = `#include <packing>
varying vec2 vUv; uniform sampler2D tAO, tDepth; uniform vec2 uDir; uniform float uNear, uFar;
  void main(){
    float zc = perspectiveDepthToViewZ(texture2D(tDepth, vUv).x, uNear, uFar); float sum = 0.0, ws = 0.0;
    for (int i = -4; i <= 4; i++) {
      vec2 uv = vUv + uDir * float(i); float z = perspectiveDepthToViewZ(texture2D(tDepth, uv).x, uNear, uFar);
      float w = exp(-abs(z - zc) / max(0.05, -zc * 0.02)) * (1.0 - abs(float(i)) / 5.0); sum += texture2D(tAO, uv).r * w; ws += w;
    }
    gl_FragColor = vec4(vec3(sum / max(ws, 1e-4)), 1.0);
  }`;

const BRIGHT_FS = `varying vec2 vUv; uniform sampler2D tSrc; uniform vec2 uTexel; uniform float uThreshold;
  vec3 s(vec2 o){ return texture2D(tSrc, vUv + o * uTexel).rgb; }
  void main(){
    vec3 c = (s(vec2(-1.0, -1.0)) + s(vec2(1.0, -1.0)) + s(vec2(-1.0, 1.0)) + s(vec2(1.0, 1.0))) * 0.25;
    float l = max(c.r, max(c.g, c.b)); float k = max(l - uThreshold, 0.0) / max(l, 1e-4);
    gl_FragColor = vec4(min(c * k, vec3(40.0)), 1.0);
  }`;
const DOWN_FS = `varying vec2 vUv; uniform sampler2D tSrc; uniform vec2 uTexel;
  vec3 s(vec2 o){ return texture2D(tSrc, vUv + o * uTexel).rgb; }
  void main(){ vec3 c = s(vec2(0.0)) * 4.0 + s(vec2(-1.0, -1.0)) + s(vec2(1.0, -1.0)) + s(vec2(-1.0, 1.0)) + s(vec2(1.0, 1.0)); gl_FragColor = vec4(c / 8.0, 1.0); }`;
const UP_FS = `varying vec2 vUv; uniform sampler2D tSrc; uniform vec2 uTexel; uniform float uGain;
  vec3 s(vec2 o){ return texture2D(tSrc, vUv + o * uTexel).rgb; }
  void main(){ vec3 c = s(vec2(-1.0, 0.0)) * 2.0 + s(vec2(1.0, 0.0)) * 2.0 + s(vec2(0.0, -1.0)) * 2.0 + s(vec2(0.0, 1.0)) * 2.0 + s(vec2(-1.0, -1.0)) + s(vec2(1.0, -1.0)) + s(vec2(-1.0, 1.0)) + s(vec2(1.0, 1.0)); gl_FragColor = vec4(c / 12.0 * uGain, 1.0); }`;

const FINAL_FS = `varying vec2 vUv; uniform sampler2D tScene, tAO, tBloom, tLabel; uniform vec2 uRes; uniform float uExposure, uBloom, uAO, uGrain, uSoft, uVignette, uFrame, uGrade, uUseAO;
  float hash(vec3 p){ p = fract(p * 0.1031); p += dot(p, p.yzx + 33.33); return fract((p.x + p.y) * p.z); }
  vec3 scn(vec2 o){ return texture2D(tScene, vUv + o / uRes).rgb; }
  void main(){
    vec3 c = scn(vec2(0.0));
    if (uSoft > 0.001) { float r = 0.7 * uSoft; vec3 b = (scn(vec2(r, r)) + scn(vec2(-r, r)) + scn(vec2(r, -r)) + scn(vec2(-r, -r)) + scn(vec2(r * 1.6, 0.0)) + scn(vec2(-r * 1.6, 0.0)) + scn(vec2(0.0, r * 1.6)) + scn(vec2(0.0, -r * 1.6))) / 8.0; c = mix(c, b, 0.6); }
    if (uUseAO > 0.5) c *= mix(1.0, texture2D(tAO, vUv).r, uAO);
    c += texture2D(tBloom, vUv).rgb * uBloom;
    c *= uExposure;
    vec3 t = toneMapping(c);
    vec3 d = linearToOutputTexel(vec4(t, 1.0)).rgb;
    float l = dot(d, vec3(0.299, 0.587, 0.114));
    d = mix(vec3(l), d, mix(1.0, 0.84, uGrade));                       // desaturate like the Blender look
    d = mix(d, (d - 0.5) * 1.05 + 0.5, uGrade) - 0.012 * uGrade;
    vec2 q = vUv - 0.5; q.x *= uRes.x / uRes.y; float rr = length(q);
    d *= 1.0 - uVignette * 0.55 * smoothstep(0.25, 1.05, rr) * smoothstep(0.25, 1.05, rr) * 1.35;
    d += (hash(vec3(gl_FragCoord.xy, uFrame)) - 0.5) * 2.0 * uGrain * 0.024;
    vec4 lab = texture2D(tLabel, vUv);
    d = mix(d, lab.rgb, lab.a);
    gl_FragColor = vec4(clamp(d, 0.0, 1.0), 1.0);
  }`;

export class Post {
  constructor(renderer, w, h) {
    this.renderer = renderer; this.w = w; this.h = h; this.quality = 'full';
    this.geo = fsq(); this.cam = new THREE.Camera(); this.mesh = new THREE.Mesh(this.geo, null); this.mesh.frustumCulled = false; this.scn = new THREE.Scene(); this.scn.add(this.mesh);
    const mk = (fs, uniforms, extra = {}) => new THREE.ShaderMaterial({ vertexShader: FS_VERT, fragmentShader: fs, uniforms, depthTest: false, depthWrite: false, toneMapped: false, ...extra });
    this.u = { exposure: 1 };
    this.aoMat = mk(AO_FS, { tDepth: { value: null }, uTexel: { value: new THREE.Vector2() }, uNear: { value: 0.3 }, uFar: { value: 3000 }, uRadius: { value: 0.9 }, uProjX: { value: 1 }, uProjY: { value: 1 }, uStrength: { value: 1 }, uFrame: { value: 0 } });
    this.blurMat = mk(BLUR_FS, { tAO: { value: null }, tDepth: { value: null }, uDir: { value: new THREE.Vector2() }, uNear: { value: 0.3 }, uFar: { value: 3000 } });
    this.brightMat = mk(BRIGHT_FS, { tSrc: { value: null }, uTexel: { value: new THREE.Vector2() }, uThreshold: { value: 1.0 } });
    this.downMat = mk(DOWN_FS, { tSrc: { value: null }, uTexel: { value: new THREE.Vector2() } });
    this.upMat = mk(UP_FS, { tSrc: { value: null }, uTexel: { value: new THREE.Vector2() }, uGain: { value: 1 } }, { blending: THREE.AdditiveBlending, transparent: true });
    this.labelTex = null;
    this.finalMat = new THREE.ShaderMaterial({
      vertexShader: FS_VERT, fragmentShader: FINAL_FS, depthTest: false, depthWrite: false, toneMapped: true,
      uniforms: { tScene: { value: null }, tAO: { value: null }, tBloom: { value: null }, tLabel: { value: null }, uRes: { value: new THREE.Vector2(w, h) }, uExposure: { value: 1 }, uBloom: { value: 0.1 }, uAO: { value: 1 }, uGrain: { value: 1 }, uSoft: { value: 0.5 }, uVignette: { value: 1 }, uFrame: { value: 0 }, uGrade: { value: 1 }, uUseAO: { value: 1 } },
    });
    this.build(w, h);
  }

  build(w, h) {
    this.w = w; this.h = h;
    for (const t of [this.rtScene, this.rtAO, this.rtAO2, ...(this.bloom || [])]) t?.dispose();
    const samples = this.quality === 'full' ? 4 : 0;
    this.rtScene = new THREE.WebGLRenderTarget(w, h, { type: THREE.HalfFloatType, samples, depthTexture: new THREE.DepthTexture(w, h, THREE.FloatType), colorSpace: THREE.LinearSRGBColorSpace });
    this.rtScene.depthTexture.format = THREE.DepthFormat; this.rtScene.depthTexture.minFilter = this.rtScene.depthTexture.magFilter = THREE.NearestFilter;
    const aw = Math.ceil(w / 2), ah = Math.ceil(h / 2), o = { type: THREE.HalfFloatType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false };
    this.rtAO = new THREE.WebGLRenderTarget(aw, ah, o); this.rtAO2 = new THREE.WebGLRenderTarget(aw, ah, o);
    this.bloom = []; let bw = Math.ceil(w / 2), bh = Math.ceil(h / 2);
    for (let i = 0; i < 6; i++) { this.bloom.push(new THREE.WebGLRenderTarget(bw, bh, o)); bw = Math.max(2, Math.ceil(bw / 2)); bh = Math.max(2, Math.ceil(bh / 2)); }
    this.finalMat.uniforms.uRes.value.set(w, h);
    this.makeLabel();
  }

  makeLabel() {
    const w = this.w, h = this.h, c = document.createElement('canvas'); c.width = w; c.height = h; const x = c.getContext('2d');
    const fs = Math.round(h * 0.0389), m = Math.round(h * 0.0167), ph = Math.round(h * 0.0105);
    x.font = `${fs}px "Segoe UI", Arial, sans-serif`;
    const text = 'Simulated crowd (computer-generated)', tw = x.measureText(text).width, bh = Math.round(fs * 1.2);
    x.fillStyle = 'rgba(0,0,0,0.62)'; x.fillRect(m, h - m - bh, tw + ph * 2, bh);
    x.fillStyle = '#ffffff'; x.fillText(text, m + ph, h - m - Math.round(bh * 0.24));
    this.labelTex?.dispose();
    this.labelTex = new THREE.CanvasTexture(c); this.labelTex.colorSpace = THREE.NoColorSpace; this.labelTex.minFilter = this.labelTex.magFilter = THREE.NearestFilter; this.labelTex.generateMipmaps = false;
    this.finalMat.uniforms.tLabel.value = this.labelTex;
  }

  setQuality(q) { if (q !== this.quality) { this.quality = q; this.build(this.w, this.h); } }

  pass(mat, target, clear = true) {
    const r = this.renderer; this.mesh.material = mat; r.setRenderTarget(target); r.autoClear = clear; r.render(this.scn, this.cam);
  }

  render(scene, camera, o) {
    const r = this.renderer, u = this.finalMat.uniforms;
    // 1. scene
    r.setRenderTarget(this.rtScene); r.autoClear = true; r.render(scene, camera);
    const ao = o.ao > 0.001 && this.quality === 'full';
    let aoTex = null;
    if (ao) {
      const m = this.aoMat.uniforms, w2 = this.rtAO.width, h2 = this.rtAO.height;
      m.tDepth.value = this.rtScene.depthTexture; m.uTexel.value.set(1 / w2, 1 / h2); m.uNear.value = camera.near; m.uFar.value = camera.far;
      m.uProjX.value = camera.projectionMatrix.elements[0]; m.uProjY.value = camera.projectionMatrix.elements[5]; m.uRadius.value = o.aoRadius ?? 0.9; m.uStrength.value = o.ao; m.uFrame.value = o.frame % 64;
      this.pass(this.aoMat, this.rtAO);
      const b = this.blurMat.uniforms; b.tDepth.value = this.rtScene.depthTexture; b.uNear.value = camera.near; b.uFar.value = camera.far;
      b.tAO.value = this.rtAO.texture; b.uDir.value.set(1 / w2, 0); this.pass(this.blurMat, this.rtAO2);
      b.tAO.value = this.rtAO2.texture; b.uDir.value.set(0, 1 / h2); this.pass(this.blurMat, this.rtAO);
      aoTex = this.rtAO.texture;
    }
    // 2. bloom
    const bl = o.bloom > 0.001; let bloomTex = this.bloom[0].texture;
    if (bl) {
      const B = this.bloom;
      this.brightMat.uniforms.tSrc.value = this.rtScene.texture; this.brightMat.uniforms.uTexel.value.set(1 / this.w, 1 / this.h); this.brightMat.uniforms.uThreshold.value = o.bloomThreshold ?? 1.2; this.pass(this.brightMat, B[0]);
      for (let i = 1; i < B.length; i++) { this.downMat.uniforms.tSrc.value = B[i - 1].texture; this.downMat.uniforms.uTexel.value.set(1 / B[i - 1].width, 1 / B[i - 1].height); this.pass(this.downMat, B[i]); }
      for (let i = B.length - 1; i > 0; i--) { this.upMat.uniforms.tSrc.value = B[i].texture; this.upMat.uniforms.uTexel.value.set(1 / B[i].width, 1 / B[i].height); this.upMat.uniforms.uGain.value = 1.0; this.pass(this.upMat, B[i - 1], false); }
    }
    // 3. final
    u.tScene.value = this.rtScene.texture; u.tAO.value = aoTex || this.rtAO.texture; u.tBloom.value = bloomTex;
    u.uUseAO.value = ao ? 1 : 0; u.uAO.value = 1; u.uBloom.value = bl ? o.bloom : 0; u.uExposure.value = o.exposure; u.uGrain.value = o.grain; u.uSoft.value = o.soft; u.uVignette.value = o.vignette; u.uFrame.value = o.frame % 997; u.uGrade.value = o.grade ?? 1;
    this.pass(this.finalMat, null);
  }

  dispose() { for (const t of [this.rtScene, this.rtAO, this.rtAO2, ...this.bloom]) t.dispose(); }
}
