// Camera rig: fixed mast / low / drone presets (Blender conventions: 36 mm sensor width, y towards the stage) and a free orbit view.
import * as THREE from 'three';

export const CAM_PRESETS = {
  mast: { camH: 22, camDist: 50, camPitch: 35, lens: 24, camX: 0 },      // same as the Blender festival camera
  low: { camH: 8, camDist: 48, camPitch: 13, lens: 24, camX: 0 },
  drone: { camH: 40, camDist: 48, camPitch: 58, lens: 24, camX: 0 },
};
// Beach, Please! 2026 (true scale: the front pen is y -1..-47, the back zone y -64..-88, the main stage front edge is y = 0)
export const CAM_PRESETS_BP = {
  mast: { camH: 40, camDist: 150, camPitch: 22, lens: 28, camX: 0, camYaw: 0 },
  low: { camH: 8, camDist: 140, camPitch: 5, lens: 24, camX: 0, camYaw: 0 },
  drone: { camH: 80, camDist: 130, camPitch: 45, lens: 24, camX: 0, camYaw: 0 },
  site: { camH: 450, camDist: 705, camPitch: 38, lens: 29, camX: -145, camYaw: 0 },      // from the north, looking towards the stage side
  plan: { camH: 560, camDist: 127, camPitch: 90, lens: 24, camX: -145, camYaw: 180 },   // straight down, map orientation: -y at the top, +x on the left
  aerial: { camH: 375, camDist: -278, camPitch: 45, lens: 28, camX: -27, camYaw: 160 },   // from the south-west behind the main stage, looking north-east
};
const SENSOR_W = 36;

export class CamRig {
  constructor(aspect, site = 'default') {
    this.cam = new THREE.PerspectiveCamera(45, aspect, 0.3, 3000);
    this.cam.rotation.order = 'YXZ';
    this.bp = site === 'beachplease'; this.presets = this.bp ? CAM_PRESETS_BP : CAM_PRESETS;
    this.s = { camPreset: 'mast', camMode: 'fixed', camYaw: 0, ...this.presets.mast, orbitTx: 0, orbitTy: -8, orbitTz: 1.2, orbitDist: 9, orbitAz: 20, orbitEl: 22 };
    if (this.bp) Object.assign(this.s, { orbitTx: 0, orbitTy: -30, orbitTz: 3, orbitDist: 120, orbitAz: 20, orbitEl: 25 });
    this.aspect = aspect;
  }
  set(p) {
    if (p.camPreset && this.presets[p.camPreset]) { Object.assign(this.s, this.presets[p.camPreset]); this.s.camPreset = p.camPreset; this.s.camMode = this.s.camMode === 'free' && p.camMode === undefined ? 'free' : this.s.camMode; }
    for (const k of Object.keys(p)) if (k in this.s && k !== 'camPreset') { this.s[k] = p[k]; if (['camH', 'camDist', 'camPitch', 'lens', 'camX', 'camYaw'].includes(k) && p.camPreset === undefined) this.s.camPreset = 'custom'; }
    this.update();
  }
  setAspect(a) { this.aspect = a; this.update(); }
  update() {
    const s = this.s, c = this.cam;
    const hfov = 2 * Math.atan(SENSOR_W / 2 / s.lens);
    c.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(hfov / 2) / this.aspect)); c.aspect = this.aspect;
    if (s.camMode === 'free') {
      const az = THREE.MathUtils.degToRad(s.orbitAz), el = THREE.MathUtils.degToRad(s.orbitEl), d = s.orbitDist;
      // Blender coordinates: camera south (-y) of the target at az = 0
      const bx = s.orbitTx + d * Math.cos(el) * Math.sin(az), by = s.orbitTy - d * Math.cos(el) * Math.cos(az), bz = s.orbitTz + d * Math.sin(el);
      c.position.set(bx, bz, -by); c.up.set(0, 1, 0); c.lookAt(s.orbitTx, s.orbitTz, -s.orbitTy);
      c.near = this.bp ? Math.max(0.05, Math.min(0.3, d * 0.02), d * 0.01) : Math.max(0.05, Math.min(0.3, d * 0.02));
    } else {
      c.position.set(s.camX, s.camH, s.camDist); c.rotation.set(-THREE.MathUtils.degToRad(s.camPitch), THREE.MathUtils.degToRad(s.camYaw || 0), 0); c.near = this.bp ? Math.max(0.3, s.camH * 0.04) : 0.3;
    }
    c.updateProjectionMatrix(); c.updateMatrixWorld(true);
  }
  // blender ground coordinates -> image 0..1 (v down)
  project(x, y, z, out = {}) {
    const v = new THREE.Vector3(x, z, -y).project(this.cam);
    out.u = (v.x + 1) / 2; out.v = (1 - v.y) / 2; out.depth = v.z; out.inFront = v.z < 1;
    return out;
  }
  // pointer interaction for the free view
  drag(dx, dy, mode) {
    const s = this.s;
    if (mode === 'orbit') { s.orbitAz -= dx * 0.3; s.orbitEl = Math.max(2, Math.min(88, s.orbitEl + dy * 0.3)); }
    else {   // pan along the ground
      const az = THREE.MathUtils.degToRad(s.orbitAz), k = s.orbitDist * 0.0016;
      s.orbitTx += (-dx * Math.cos(az) - dy * Math.sin(az)) * k; s.orbitTy += (-dx * Math.sin(az) + dy * Math.cos(az)) * k;
    }
    this.update();
  }
  zoom(f) { this.s.orbitDist = Math.max(1.5, Math.min(this.bp ? 900 : 120, this.s.orbitDist * f)); this.update(); }
}
