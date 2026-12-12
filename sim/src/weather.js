// Sky, sun, fog, rain, wetness and stage lighting. Everything is driven by a few continuous parameters,
// the presets only set those parameters.
import * as THREE from 'three';

export const WEATHER_PRESETS = {
  clear:    { sunEl: 23, sunAz: 189, cloud: 0.15, haze: 0.35, fog: 0.0055, rain: 0, stageLights: 0 },
  overcast: { sunEl: 32, sunAz: 189, cloud: 1.0, haze: 0.5, fog: 0.0045, rain: 0, stageLights: 0 },
  haze:     { sunEl: 20, sunAz: 189, cloud: 0.3, haze: 1.0, fog: 0.0085, rain: 0, stageLights: 0 },
  fog:      { sunEl: 24, sunAz: 189, cloud: 0.7, haze: 1.0, fog: 0.02, rain: 0, stageLights: 0 },
  rain:     { sunEl: 28, sunAz: 189, cloud: 1.0, haze: 0.8, fog: 0.0075, rain: 1, stageLights: 0 },
  dusk:     { sunEl: 2, sunAz: 200, cloud: 0.2, haze: 0.5, fog: 0.004, rain: 0, stageLights: 0.8 },
  night:    { sunEl: -22, sunAz: 189, cloud: 0.0, haze: 0.3, fog: 0.0045, rain: 0, stageLights: 1 },
};

const L = (a, b, t) => a + (b - a) * t;
const lerpC = (a, b, t) => [L(a[0], b[0], t), L(a[1], b[1], t), L(a[2], b[2], t)];
function keyed(keys, e) {   // keys: [[elevation, [r,g,b]], ...] ascending elevation
  if (e <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i++) if (e <= keys[i][0]) { const t = (e - keys[i - 1][0]) / (keys[i][0] - keys[i - 1][0]); return lerpC(keys[i - 1][1], keys[i][1], t); }
  return keys[keys.length - 1][1];
}
const ZEN = [[-20, [0.003, 0.005, 0.014]], [-8, [0.012, 0.02, 0.05]], [2, [0.05, 0.08, 0.2]], [10, [0.16, 0.26, 0.46]], [25, [0.2, 0.34, 0.6]], [50, [0.15, 0.3, 0.68]]];
const HOR = [[-20, [0.01, 0.014, 0.028]], [-8, [0.07, 0.055, 0.09]], [2, [0.85, 0.36, 0.2]], [10, [0.95, 0.66, 0.46]], [25, [0.78, 0.74, 0.68]], [50, [0.56, 0.68, 0.84]]];
const SUNC = [[-4, [1, 0.35, 0.15]], [0, [1, 0.45, 0.2]], [8, [1, 0.62, 0.36]], [23, [1, 0.86, 0.72]], [45, [1, 0.95, 0.88]]];

const SKY_VS = `varying vec3 vDir; void main(){ vDir = normalize(position); vec4 p = modelViewMatrix * vec4(position,1.0); gl_Position = projectionMatrix * p; gl_Position.z = gl_Position.w; }`;
const SKY_FS = `varying vec3 vDir; uniform vec3 uZenith, uHorizon, uFog, uSunDir, uSunCol; uniform float uSunGlow, uCloud, uTime, uDrawSun;
  float h21(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
  float vn(vec2 p){ vec2 i = floor(p), f = fract(p); f = f*f*(3.0-2.0*f); return mix(mix(h21(i), h21(i+vec2(1,0)), f.x), mix(h21(i+vec2(0,1)), h21(i+vec2(1,1)), f.x), f.y); }
  void main(){
    vec3 d = normalize(vDir); float el = d.y;
    float t = pow(clamp(el, 0.0, 1.0), 0.5);
    vec3 c = mix(uHorizon, uZenith, t);
    float below = smoothstep(0.0, -0.15, el); c = mix(c, uFog, below);
    float band = exp(-abs(el) * 9.0); c = mix(c, uFog, band * 0.55);
    float sd = max(dot(d, uSunDir), 0.0);
    c += uSunCol * (pow(sd, 8.0) * 0.35 + pow(sd, 400.0) * 40.0 * uDrawSun) * uSunGlow;
    if (uCloud > 0.01 && el > 0.0) { vec2 q = d.xz / (el + 0.25) * 2.2 + uTime * 0.01; float n = vn(q) * 0.55 + vn(q * 2.1) * 0.3 + vn(q * 4.3) * 0.15; float cl = smoothstep(0.55 - uCloud * 0.35, 0.8, n) * smoothstep(0.0, 0.2, el); vec3 cc = mix(uHorizon, uFog, 0.5) * 0.9; c = mix(c, cc, cl * clamp(uCloud, 0.0, 1.0)); }
    gl_FragColor = vec4(c, 1.0);
  }`;

const BEAM_VS = `varying vec3 vN; varying vec3 vV; varying float vZ; void main(){ vZ = position.z; vec4 wp = modelMatrix * vec4(position, 1.0); vN = normalize(mat3(modelMatrix) * normal); vV = normalize(cameraPosition - wp.xyz); gl_Position = projectionMatrix * viewMatrix * wp; }`;
const BEAM_FS = `varying vec3 vN; varying vec3 vV; varying float vZ; uniform vec3 uColor; uniform float uAlpha;
  void main(){ float f = pow(abs(dot(normalize(vN), normalize(vV))), 1.6); float a = f * (1.0 - vZ * 0.85) * uAlpha; gl_FragColor = vec4(uColor * a, a); }`;

export class Weather {
  constructor(renderer, scene, world, sun) {
    this.renderer = renderer; this.scene = scene; this.world = world; this.sun = sun;
    this.state = { sunEl: 23, sunAz: 189, cloud: 0.15, haze: 0.35, fog: 0.0055, rain: 0, stageLights: 0, wind: 0.3, exposure: 0 };
    this.uni = {
      uZenith: { value: new THREE.Color() }, uHorizon: { value: new THREE.Color() }, uFog: { value: new THREE.Color() }, uSunDir: { value: new THREE.Vector3(0, 1, 0) },
      uSunCol: { value: new THREE.Color() }, uSunGlow: { value: 1 }, uCloud: { value: 0 }, uTime: { value: 0 }, uDrawSun: { value: 1 },
    };
    this.skyMat = new THREE.ShaderMaterial({ uniforms: this.uni, vertexShader: SKY_VS, fragmentShader: SKY_FS, side: THREE.BackSide, depthWrite: false, fog: false, toneMapped: false });
    this.sky = new THREE.Mesh(new THREE.SphereGeometry(1000, 32, 16), this.skyMat); this.sky.renderOrder = -10; this.sky.frustumCulled = false; this.sky.layers.set(2); scene.add(this.sky);
    // environment map from the same sky (no sun disc, the directional light is the sun)
    this.envScene = new THREE.Scene();
    this.envUni = THREE.UniformsUtils.clone(this.uni); for (const k in this.uni) this.envUni[k] = this.uni[k];
    this.envUni.uDrawSun = { value: 0 };
    this.envMesh = new THREE.Mesh(new THREE.SphereGeometry(10, 32, 16), new THREE.ShaderMaterial({ uniforms: this.envUni, vertexShader: SKY_VS, fragmentShader: SKY_FS, side: THREE.BackSide, depthWrite: false, toneMapped: false }));
    this.envScene.add(this.envMesh);
    this.pmrem = new THREE.PMREMGenerator(renderer); this.envRT = null;
    this.hemi = new THREE.HemisphereLight(0x8899bb, 0x6a5a40, 0.0); scene.add(this.hemi);
    scene.fog = new THREE.FogExp2(0xaaaaaa, 0.004);
    this.moon = sun;    // the same light is the moon at night
    this.buildRain(); this.buildLights();
    this.dirty = true; this.envAge = 1e9;
    this.sunDir = new THREE.Vector3(); this.wet = 0; this.stage = 0; this.exposureAuto = 1; this.bloomAuto = 1; this.nightness = 0;
  }

  set(p) { Object.assign(this.state, p); this.dirty = true; }

  // ------------------------------------------------------------------ stage lights
  buildLights() {
    this.spots = []; const w = this.world;
    const coneG = new THREE.ConeGeometry(1, 1, 24, 1, true); coneG.rotateX(Math.PI / 2); coneG.translate(0, 0, 0.5); coneG.scale(1, 1, -1);   // apex at origin, opens towards +z... fixed below
    const geo = new THREE.ConeGeometry(1, 1, 24, 1, true); geo.translate(0, -0.5, 0); geo.rotateX(-Math.PI / 2);   // apex at origin, axis +z, radius 1 at z = 1
    this.beamGeo = geo;
    const pos = w.lampPos;
    this.spotGroup = new THREE.Group(); this.scene.add(this.spotGroup);
    for (let k = 0; k < pos.length; k++) {
      const sl = new THREE.SpotLight(0xffffff, 0, w.lampDist ?? 60, 0.28, 0.65, 2); sl.castShadow = false;
      const [x, y, z] = pos[k]; sl.position.set(x, z, -y); sl.target.position.set(x, 0, -y + 10);
      this.spotGroup.add(sl); this.spotGroup.add(sl.target);
      const bm = new THREE.ShaderMaterial({ uniforms: { uColor: { value: new THREE.Color(1, 1, 1) }, uAlpha: { value: 0 } }, vertexShader: BEAM_VS, fragmentShader: BEAM_FS, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.FrontSide, fog: false });
      const beam = new THREE.Mesh(geo, bm); beam.frustumCulled = false; beam.renderOrder = 5; beam.layers.set(2); this.spotGroup.add(beam);
      this.spots.push({ light: sl, beam, home: new THREE.Vector3(x, z, -y), k });
    }
    this.ledLight = new THREE.PointLight(0xff80c0, 0, w.ledLightDist ?? 60, 2); this.ledLight.position.set(...(w.ledLightPos ?? [0, 4.5, -8.0])); this.scene.add(this.ledLight);
  }

  // ------------------------------------------------------------------ rain
  buildRain() {
    const N = 32000, pos = new Float32Array(N * 2 * 3), seed = new Float32Array(N * 2 * 3), end = new Float32Array(N * 2);
    let a = 12345; const r = () => { a = (a * 1664525 + 1013904223) >>> 0; return a / 4294967296; };
    for (let i = 0; i < N; i++) { const s = [r(), r(), r()]; for (let k = 0; k < 2; k++) { seed.set(s, (i * 2 + k) * 3); end[i * 2 + k] = k; } }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('aSeed', new THREE.BufferAttribute(seed, 3)); g.setAttribute('aEnd', new THREE.BufferAttribute(end, 1));
    this.rainUni = { uTime: { value: 0 }, uCenter: { value: new THREE.Vector3() }, uAmount: { value: 0 }, uWind: { value: 0.2 } };
    this.rainMat = new THREE.ShaderMaterial({
      uniforms: this.rainUni, transparent: true, depthWrite: false, fog: false,
      vertexShader: `attribute vec3 aSeed; attribute float aEnd; uniform float uTime, uAmount, uWind; uniform vec3 uCenter; varying float vA;
        void main(){ vec3 s = aSeed; float vis = step(s.x * 0.999, uAmount);
          vec3 p = vec3((s.x * 7.13 - floor(s.x * 7.13)) * 100.0 - 50.0, 0.0, (s.z) * 150.0 - 110.0) + vec3(uCenter.x, 0.0, uCenter.z);
          float fall = 11.0; float y = mod(s.y * 40.0 - uTime * fall + s.x * 17.0, 40.0);
          p.y = y; p.x += uWind * (40.0 - y) * 0.15; vec3 tail = p + vec3(uWind * 0.12, 0.55, 0.0);
          vec3 w = mix(p, tail, aEnd); vA = (1.0 - aEnd * 0.9) * vis * 0.3 * smoothstep(0.0, 2.0, y);
          gl_Position = projectionMatrix * viewMatrix * vec4(w, 1.0); }`,
      fragmentShader: 'varying float vA; void main(){ gl_FragColor = vec4(vec3(0.75, 0.8, 0.88), vA); }',
    });
    this.rain = new THREE.LineSegments(g, this.rainMat); this.rain.frustumCulled = false; this.rain.renderOrder = 6; this.rain.layers.set(2); this.scene.add(this.rain);
  }

  // ------------------------------------------------------------------ apply
  recompute() {
    const s = this.state, e = s.sunEl, cloud = s.cloud, haze = s.haze;
    const ad = THREE.MathUtils.degToRad(s.sunAz), el = THREE.MathUtils.degToRad(e);
    // direction towards the sun in Blender ground coordinates -> three (x, z, -y)
    const bx = Math.cos(ad) * Math.cos(el), by = Math.sin(ad) * Math.cos(el), bz = Math.sin(el);
    this.sunDir.set(bx, bz, -by);
    const day = THREE.MathUtils.smoothstep(e, -6, 14);
    let zen = keyed(ZEN, e), hor = keyed(HOR, e);
    const grey = L(0.2, 0.55, day) * 0.9;
    const cl = Math.min(1, cloud);
    zen = lerpC(zen, [grey * 0.85, grey * 0.9, grey], cl * 0.85); hor = lerpC(hor, [grey * 1.05, grey * 1.07, grey * 1.1], cl * 0.7);
    const hz = Math.min(1, haze * (this.world.hazeScale ?? 1));
    this.bpExposure = this.world.exposureBoost ?? 1;
    const hazeCol = [L(0.62, 0.45, 1 - day) * (0.8 + 0.2 * day), L(0.66, 0.46, 1 - day) * (0.8 + 0.2 * day), L(0.68, 0.5, 1 - day) * (0.85 + 0.15 * day)];
    hor = lerpC(hor, lerpC(hor, hazeCol, 0.6), hz * 0.7); zen = lerpC(zen, lerpC(zen, hazeCol, 0.5), hz * 0.35);
    const fogCol = hor.map(v => v * 0.96);
    this.uni.uZenith.value.setRGB(zen[0], zen[1], zen[2]); this.uni.uHorizon.value.setRGB(hor[0], hor[1], hor[2]); this.uni.uFog.value.setRGB(fogCol[0], fogCol[1], fogCol[2]);
    this.uni.uSunDir.value.copy(this.sunDir);
    const sc = keyed(SUNC, e); this.uni.uSunCol.value.setRGB(sc[0], sc[1], sc[2]);
    this.uni.uSunGlow.value = (1 - cl * 0.95) * THREE.MathUtils.smoothstep(e, -6, 4);
    this.uni.uCloud.value = cl;
    // fog
    const fog = this.scene.fog; fog.color.setRGB(fogCol[0], fogCol[1], fogCol[2]); fog.density = s.fog;
    // sun and ambient
    const dayLight = THREE.MathUtils.smoothstep(e, -3, 12);
    const direct = (1 - cl * 0.93) * (1 - hz * 0.25) * dayLight;
    const sunI = 7.5 * (0.55 + 0.45 * Math.min(1, Math.max(0, e) / 30)) * direct * (1 - 0.35 * Math.min(1, s.rain));
    this.sun.color.setRGB(sc[0], sc[1], sc[2]); this.sun.intensity = sunI;
    // moon at night: dim, bluish, high
    const night = 1 - THREE.MathUtils.smoothstep(e, -10, 2); this.nightness = night;
    if (sunI < 0.05) {
      const md = new THREE.Vector3(-0.3, 0.8, 0.45).normalize(); this.sun.color.setRGB(0.55, 0.65, 1.0); this.sun.intensity = 0.22 * night; this.lightDir = md;
    } else this.lightDir = this.sunDir.clone();
    this.scene.environmentIntensity = L(0.34, 1.25, Math.min(1, cl * 0.9 + hz * 0.45)) * L(1, 1.1, night);
    this.hemi.intensity = 0.0;
    this.wet = Math.min(1, s.rain);
    // stage lights
    const ramp = 1 - THREE.MathUtils.smoothstep(e, -4, 8);   // 0 in daylight, 1 once the sun is low
    this.stage = Math.max(s.stageLights, ramp * 0.9);
    this.exposureAuto = L(1.0, 1.7, night) * L(1.0, 1.15, cl);
    this.ledLight.intensity = 60 * this.stage * (this.world.ledLightGain ?? 1);
    // ground and sea response to wetness
    const w = this.world, gm = w.groundMat;
    gm.roughness = L(0.97, 0.32, this.wet); gm.color.copy(w.groundBase.color).multiplyScalar(L(1.0, 0.58, this.wet));
    w.outerMat.color.set(w.outerBase ?? '#bda57c').multiplyScalar(L(1.0, 0.62, this.wet)); w.wetMat.color.set(w.wetBase ?? '#8f8571').multiplyScalar(L(1, 0.7, this.wet));
    w.seaMat.color.set(w.seaBase ?? '#93b3b6').lerp(new THREE.Color(w.seaDark ?? '#6d8588'), cl * 0.6);
    w.ledMat.uniforms.uGain.value = L(2.2, 3.2, night) * (w.ledGainScale ?? 1);
    w.lensMat.color.setRGB(1, 0.94, 0.8).multiplyScalar(L(4, 14, this.stage));
    w.uniforms.uWind.value = s.wind;
    this.rainUni.uAmount.value = Math.min(1, s.rain); this.rainUni.uWind.value = 0.15 + s.wind * 0.8;
    this.dirty = false; this.envAge = 1e9;
  }

  fitShadow(sun) {   // fit the sun's shadow camera around the site
    const bp = this.world.siteName === 'beachplease';
    let R = [-46, 36, -46, 12, -0.5, 11];   // x0 x1 y0 y1 z0 z1 (Blender metres)
    if (bp) { const f = this.focus; R = f ? [f.x - f.r, f.x + f.r, f.y - f.r, f.y + f.r, -0.5, 42] : [-135, 115, -125, 42, -0.5, 42]; }
    const dir = this.lightDir, c = bp ? new THREE.Vector3((R[0] + R[1]) / 2, 2, -(R[2] + R[3]) / 2) : new THREE.Vector3(-4, 2, 17);   // site centre in three coordinates (x, z, -y)
    sun.position.copy(c).addScaledVector(dir, 200); sun.target.position.copy(c);
    sun.updateMatrixWorld(); sun.target.updateMatrixWorld();
    const cam = new THREE.OrthographicCamera(); cam.position.copy(sun.position); cam.up.set(0, 1, 0); cam.lookAt(c); cam.updateMatrixWorld(); const inv = cam.matrixWorldInverse.copy(cam.matrixWorld).invert();
    let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9, z0 = 1e9, z1 = -1e9; const v = new THREE.Vector3();
    for (const X of [R[0], R[1]]) for (const Y of [R[2], R[3]]) for (const Z of [R[4], R[5]]) { v.set(X, Z, -Y).applyMatrix4(inv); x0 = Math.min(x0, v.x); x1 = Math.max(x1, v.x); y0 = Math.min(y0, v.y); y1 = Math.max(y1, v.y); z0 = Math.min(z0, v.z); z1 = Math.max(z1, v.z); }
    const sc = sun.shadow.camera; sc.left = x0; sc.right = x1; sc.bottom = y0; sc.top = y1; sc.near = -z1 - 5; sc.far = -z0 + 5; sc.updateProjectionMatrix();
    this.shadowTexel = Math.max(x1 - x0, y1 - y0) / sun.shadow.mapSize.x;
  }

  // ------------------------------------------------------------------ per frame
  update(time, camera, quality) {
    if (this.dirty) this.recompute();
    this.uni.uTime.value = time; this.world.uniforms.uTime.value = time; this.rainUni.uTime.value = time;
    this.sky.position.copy(camera.position);
    if (this.envAge > 0.2 || !this.envRT) {   // rebuild the environment after changes (throttled by caller)
      if (this.envAge > 1e8 || !this.envRT) { this.envMesh.position.set(0, 0, 0); const rt = this.pmrem.fromScene(this.envScene, 0, 0.1, 100); if (this.envRT) this.envRT.dispose(); this.envRT = rt; this.scene.environment = rt.texture; this.envAge = 0; }
    }
    this.envAge += 0.016;
    this.fitShadow(this.sun);
    if (this.world.fogScale !== undefined) this.scene.fog.density = this.state.fog * this.world.fogScale * Math.min(1, Math.max(0.1, 110 / Math.max(110, camera.position.y)));
    this.rainUni.uCenter.value.set(camera.position.x, 0, camera.position.z - 40 * Math.cos(camera.rotation.y));
    this.rain.visible = this.state.rain > 0.01;
    // moving stage lights
    const st = this.stage, k = this.spots.length, tt = time;
    for (const sp of this.spots) {
      const i = sp.k, ph = i * 1.7;
      const tx = Math.sin(tt * 0.6 + ph) * 5 + (sp.home.x * 0.4), ty = (-1 - 4.5 - 4.5 * (0.5 + 0.5 * Math.sin(tt * 0.45 + ph * 1.3)) - (i % 3) * 2) * (this.world.lampReach ?? 1);
      const target = new THREE.Vector3(tx, 0.9, -ty);
      sp.light.target.position.copy(target); sp.light.target.updateMatrixWorld();
      const hue = (0.55 + 0.35 * Math.sin(tt * 0.2 + ph) + i * 0.09) % 1, c = new THREE.Color().setHSL(hue, 0.85, 0.6);
      sp.light.color.copy(c); sp.light.intensity = 900 * st * (this.world.lampGain ?? 1) * (quality === 'fast' ? 0.6 : 1);
      sp.light.visible = st > 0.02;
      const dir = new THREE.Vector3().subVectors(target, sp.home), len = dir.length();
      sp.beam.position.copy(sp.home); sp.beam.lookAt(target); sp.beam.scale.set(Math.tan(0.24) * len * 1.25, Math.tan(0.24) * len * 1.25, len * 1.25);
      sp.beam.material.uniforms.uColor.value.copy(c); sp.beam.material.uniforms.uAlpha.value = 0.55 * st; sp.beam.visible = st > 0.02;
    }
    this.ledLight.color.setHSL((0.9 + 0.1 * Math.sin(time * 0.3)) % 1, 0.8, 0.6);
  }

  dispose() { this.pmrem.dispose(); }
}
