import { Color, DirectionalLight, Object3D, RectAreaLight } from "three";
import type { Manifest } from "../api/types";
import { sunDirection } from "./model";

const OUTDOOR = new Set(["balcony", "terrace", "parking"]);

/** The lights a photo is taken with, built from the manifest. Kept apart from the component so tests can build it. */
export function photoLights(manifest: Manifest, visibleUpTo: number): Object3D {
  const rig = new Object3D();
  rig.name = "plinth-photo-lights";
  const [x0, , z0] = manifest.bounds.min;
  const [x1, , z1] = manifest.bounds.max;
  const cx = (x0 + x1) / 2;
  const cz = (z0 + z1) / 2;
  const span = Math.hypot(x1 - x0, z1 - z0);
  const sun = new DirectionalLight(new Color("#fff3e2"), 3.2);
  sun.position.copy(sunDirection(manifest.lighting?.sun ?? { azimuth: 235, elevation: 40 })).multiplyScalar(span);
  sun.position.x += cx;
  sun.position.z += cz;
  sun.target.position.set(cx, 0, cz);
  rig.add(sun, sun.target);
  for (const r of manifest.rooms) {
    if (OUTDOOR.has(r.type)) continue;
    const lv = manifest.levels.find((l) => l.id === r.level);
    if (!lv || lv.elevation > visibleUpTo) continue;
    const [bx0, by0, bx1, by1] = r.bbox;
    const w = Math.max(0.4, (bx1 - bx0) * 0.5);
    const d = Math.max(0.4, (by1 - by0) * 0.5);
    const light = new RectAreaLight(new Color("#ffe2bf"), 2.2, w, d);
    light.position.set((bx0 + bx1) / 2, lv.elevation + lv.height - 0.08, (by0 + by1) / 2);
    light.rotation.x = -Math.PI / 2; // face the floor
    rig.add(light);
  }
  return rig;
}
