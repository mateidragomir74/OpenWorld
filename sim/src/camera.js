// Camera rig: fixed mast / low / drone presets (Blender conventions: 36 mm sensor width, y towards the stage) and a free orbit view.
import * as THREE from 'three';

export const CAM_PRESETS = {
  mast: { camH: 22, camDist: 50, camPitch: 35, lens: 24, camX: 0 },      // same as the Blender festival camera
  low: { camH: 8, camDist: 48, camPitch: 13, lens: 24, camX: 0 },
  drone: { camH: 40, camDist: 48, camPitch: 58, lens: 24, camX: 0 },
};
const SENSOR_W = 36;

export class CamRig {
  constructor(aspect) {
    this.cam = new THREE.PerspectiveCamera(45, aspect, 0.3, 3000);
    this.cam.rotation.order = 'YXZ';
    this.s = { camPreset: 'mast', camMode: 'fixed', ...CAM_PRESETS.mast, orbitTx: 0, orbitTy: -8, orbitTz: 1.2, orbitDist: 9, orbitAz: 20, orbitEl: 22 };
    this.aspect = aspect;
  }
  set(p) {
    if (p.camPreset && CAM_PRESETS[p.camPreset]) { Object.assign(this.s, CAM_PRESETS[p.camPreset]); this.s.camPreset = p.camPreset; this.s.camMode = this.s.camMode === 'free' && p.camMode === undefined ? 'free' : this.s.camMode; }
    for (const k of Object.keys(p)) if (k in this.s && k !== 'camPreset') { this.s[k] = p[k]; if (['camH', 'camDist', 'camPitch', 'lens', 'camX'].includes(k) && p.camPreset === undefined) this.s.camPreset = 'custom'; }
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
      c.near = Math.max(0.05, Math.min(0.3, d * 0.02));
    } else {
      c.position.set(s.camX, s.camH, s.camDist); c.rotation.set(-THREE.MathUtils.degToRad(s.camPitch), 0, 0); c.near = 0.3;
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
  zoom(f) { this.s.orbitDist = Math.max(1.5, Math.min(120, this.s.orbitDist * f)); this.update(); }
}
