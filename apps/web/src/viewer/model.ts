import { Box3, MathUtils, Mesh, SRGBColorSpace, Vector3, type Material, type Object3D, type Texture } from "three";
import type { Manifest } from "../api/types";

export interface ModelIndex {
  /** level id -> its group in the scene */
  levels: Map<string, Object3D>;
  ceilings: Object3D[];
  /** things walk mode bumps into */
  colliders: Object3D[];
  /** things walk mode stands on */
  ground: Object3D[];
  box: Box3;
  /** meshes that carry a baked lightmap */
  baked: number;
}

// Stairs are walked on, not bumped into, so they are ground only.
const SOLID = new Set(["walls", "doors", "glass", "frames", "columns", "furniture"]);
const GROUND = new Set(["floors", "stairs", "site"]);

/**
 * Walk the glTF scene once: tag every mesh with its kind and level (custom
 * properties travel as userData), set up shadows and glass, and index the parts
 * the viewer switches and collides with.
 */
export function indexModel(root: Object3D): ModelIndex {
  const idx: ModelIndex = { levels: new Map(), ceilings: [], colliders: [], ground: [], box: new Box3(), baked: 0 };
  const visit = (o: Object3D, kind: string | undefined, level: string | undefined) => {
    const k = (o.userData.plinth_kind as string | undefined) ?? kind;
    const lv = (o.userData.plinth_level as string | undefined) ?? level;
    if (o.userData.plinth_kind === "level" && lv) idx.levels.set(lv, o);
    if (o.userData.plinth_kind === "ceiling") idx.ceilings.push(o);
    if (o.userData.plinth_kind && SOLID.has(o.userData.plinth_kind)) idx.colliders.push(o);
    if (o.userData.plinth_kind && GROUND.has(o.userData.plinth_kind)) idx.ground.push(o);
    if (o instanceof Mesh) {
      o.userData.kind = k;
      o.userData.level = lv;
      const mats = (Array.isArray(o.material) ? o.material : [o.material]) as Material[];
      const glassy = mats.some((m) => m.transparent || m.opacity < 1);
      for (const m of mats) {
        if (m.transparent || m.opacity < 1) {
          m.transparent = true;
          m.depthWrite = false;
        }
      }
      const lit = mats.some((m) => (m as Material & { lightMap?: Texture | null }).lightMap);
      if (lit) idx.baked += 1;
      // Baked light already holds the shadows; live shadows are only for unbaked models.
      o.castShadow = !lit && !glassy && k !== "floors" && k !== "site";
      o.receiveShadow = !lit;
    }
    for (const c of o.children) visit(c, k, lv);
  };
  visit(root, undefined, undefined);
  idx.box.setFromObject(root);
  return idx;
}

/** Show the chosen level and everything below it; hide what is above, like lifting the roof off. */
export function applyVisibility(idx: ModelIndex, manifest: Manifest, levelId: string, ceilings: boolean) {
  const current = manifest.levels.find((l) => l.id === levelId);
  const top = current ? current.elevation + 0.01 : Infinity;
  for (const l of manifest.levels) {
    const g = idx.levels.get(l.id);
    if (g) g.visible = l.elevation <= top;
  }
  for (const c of idx.ceilings) {
    const lv = c.userData.plinth_level as string | undefined;
    c.visible = ceilings && (!lv || (manifest.levels.find((l) => l.id === lv)?.elevation ?? 0) <= top);
  }
}

export function sortedLevels(manifest: Manifest) {
  return [...manifest.levels].sort((a, b) => a.elevation - b.elevation);
}

/** Loads a glTF texture by index, as GLTFLoader's parser does. */
export type TextureLoaderFn = (index: number) => Promise<Texture>;

/**
 * Put the builder's baked lightmaps on the model. The builder tags each lit node with
 * extras `plinth_lightmap` (a texture index) and `plinth_lightmap_scale`; the light is
 * stored sRGB-encoded on the second UV set, divided by that scale. three.js divides
 * light-map irradiance by pi, so the intensity puts it back. Safe to call twice.
 */
export async function applyLightmaps(root: Object3D, load: TextureLoaderFn): Promise<number> {
  const jobs: Promise<void>[] = [];
  let count = 0;
  root.traverse((node) => {
    const ud = node.userData as { plinth_lightmap?: number; plinth_lightmap_scale?: number };
    if (ud.plinth_lightmap === undefined) return;
    const meshes: Mesh[] = [];
    node.traverse((m) => {
      if (m instanceof Mesh && m.geometry.attributes.uv1 && !m.userData.plinthLit) meshes.push(m);
    });
    count += meshes.length;
    const scale = ud.plinth_lightmap_scale ?? 1;
    jobs.push(
      load(ud.plinth_lightmap).then((tex) => {
        tex.channel = 1;
        tex.colorSpace = SRGBColorSpace;
        tex.flipY = false;
        tex.needsUpdate = true;
        for (const m of meshes) {
          const one = (mat: Material) => {
            const c = mat.clone() as Material & { lightMap: Texture | null; lightMapIntensity: number };
            c.lightMap = tex;
            c.lightMapIntensity = Math.PI * scale;
            return c;
          };
          m.material = Array.isArray(m.material) ? m.material.map(one) : one(m.material);
          m.userData.plinthLit = true;
        }
      }),
    );
  });
  await Promise.all(jobs);
  return count;
}

/** Where the baked sun came from, as a direction in glTF space (x right, y up, z = plan down). */
export function sunDirection(sun: { azimuth: number; elevation: number }): Vector3 {
  const az = MathUtils.degToRad(sun.azimuth);
  const el = MathUtils.degToRad(sun.elevation);
  return new Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
}
