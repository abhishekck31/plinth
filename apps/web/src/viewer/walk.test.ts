/**
 * Checks the viewer's model handling and walk physics against a real built
 * model. Needs a .glb and its manifest from the builder, so it only runs when
 * PLINTH_TEST_GLB points at one:
 *
 *   plinth-build examples/plans/demo-duplex.json --out /tmp/duplex
 *   PLINTH_TEST_GLB=/tmp/duplex/model.glb npm test
 */
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { Mesh, Texture, Vector3, type Group, type MeshStandardMaterial } from "three";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { describe, expect, it } from "vitest";
import type { Manifest } from "../api/types";
import { applyLightmaps, applyVisibility, indexModel } from "./model";
import { EYE, stepWalker } from "./walk";

const glbPath = process.env.PLINTH_TEST_GLB;
const run = glbPath && existsSync(glbPath) ? describe : describe.skip;

async function load() {
  // Node has no image decoding; textures are irrelevant to these checks.
  const g = globalThis as Record<string, unknown>;
  g.createImageBitmap ??= async () => ({ width: 1, height: 1, close() {} });
  g.self ??= globalThis;
  const buf = readFileSync(glbPath!);
  const manifest = JSON.parse(readFileSync(join(dirname(glbPath!), "manifest.json"), "utf8")) as Manifest;
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  const gltf = await new Promise<{ scene: Group }>((res, rej) =>
    new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parse(ab as ArrayBuffer, "", res as never, rej),
  );
  gltf.scene.updateMatrixWorld(true);
  return { scene: gltf.scene, manifest, index: indexModel(gltf.scene) };
}

function walk(pos: Vector3, yaw: number, seconds: number, index: ReturnType<typeof indexModel>) {
  const st = { vy: 0 };
  const dt = 1 / 30;
  for (let i = 0; i < seconds / dt; i++) {
    const move = new Vector3(-Math.sin(yaw), 0, -Math.cos(yaw)).multiplyScalar(1.7 * dt);
    stepWalker(pos, move, st, index.colliders, index.ground, dt);
  }
  return pos;
}

run("viewer against a built model", () => {
  it("finds every level and hides the ones above", async () => {
    const { manifest, index } = await load();
    expect(index.levels.size).toBe(manifest.levels.length);
    expect(index.colliders.length).toBeGreaterThan(0);
    expect(index.ground.length).toBeGreaterThan(0);
    const sorted = [...manifest.levels].sort((a, b) => a.elevation - b.elevation);
    applyVisibility(index, manifest, sorted[0]!.id, false);
    for (const l of sorted.slice(1)) expect(index.levels.get(l.id)!.visible).toBe(false);
    applyVisibility(index, manifest, sorted[sorted.length - 1]!.id, true);
    for (const l of sorted) expect(index.levels.get(l.id)!.visible).toBe(true);
  });

  it("keeps a walker on the floors and inside the site", async () => {
    const { manifest, index } = await load();
    const ground = [...manifest.levels].sort((a, b) => a.elevation - b.elevation)[0]!;
    applyVisibility(index, manifest, ground.id, true);
    // Walls stop you, an open door lets you out into the garden, and the
    // edge of the site stops you too; you never fall through the floor.
    const [x0, , z0] = manifest.bounds.min;
    const [x1, , z1] = manifest.bounds.max;
    const margin = 12;
    const top = Math.max(...manifest.levels.map((l) => l.elevation));
    for (let k = 0; k < 16; k++) {
      const yaw = (k / 16) * Math.PI * 2;
      const p = walk(new Vector3(...manifest.spawn.position), yaw, 20, index);
      expect(p.x).toBeGreaterThan(x0 - margin);
      expect(p.x).toBeLessThan(x1 + margin);
      expect(p.z).toBeGreaterThan(z0 - margin);
      expect(p.z).toBeLessThan(z1 + margin);
      // on the ground floor, or partway up a stair, never under the floor or on the roof
      expect(p.y - EYE).toBeGreaterThan(ground.elevation - 0.3);
      expect(p.y - EYE).toBeLessThan(top + 0.3);
    }
  });

  it("stops at a solid wall", async () => {
    const { manifest, index } = await load();
    applyVisibility(index, manifest, manifest.spawn.level, true);
    // Walk in each axis direction; at least one should end against a wall,
    // a radius away from it, rather than passing through.
    const ends = [0, Math.PI / 2, Math.PI, -Math.PI / 2].map((yaw) =>
      walk(new Vector3(...manifest.spawn.position), yaw, 20, index),
    );
    const inside = ends.filter(
      (p) =>
        p.x > manifest.bounds.min[0] &&
        p.x < manifest.bounds.max[0] &&
        p.z > manifest.bounds.min[2] &&
        p.z < manifest.bounds.max[2],
    );
    expect(inside.length).toBeGreaterThan(0);
  });
});

run("baked lighting", () => {
  it("puts the baked lightmaps on the second UV set", async () => {
    const { scene, manifest } = await load();
    if (manifest.lighting?.mode !== "baked") return; // built with --lighting live
    const n = await applyLightmaps(scene, async () => new Texture());
    expect(n).toBeGreaterThan(0);
    const index = indexModel(scene);
    expect(index.baked).toBe(n);
    let lit = 0;
    scene.traverse((o) => {
      if (!(o instanceof Mesh) || !o.userData.plinthLit) return;
      const m = (Array.isArray(o.material) ? o.material[0] : o.material) as MeshStandardMaterial;
      expect(m.lightMap?.channel).toBe(1);
      expect(m.lightMapIntensity).toBeGreaterThan(0);
      expect(o.castShadow).toBe(false); // the bake already holds the shadows
      lit += 1;
    });
    expect(lit).toBe(n);
    // calling it again changes nothing
    expect(await applyLightmaps(scene, async () => new Texture())).toBe(0);
  });
});

run("stairs", () => {
  it("climbs every stair flight from bottom to top", async () => {
    const { manifest, index } = await load();
    const top = [...manifest.levels].sort((a, b) => b.elevation - a.elevation)[0]!;
    applyVisibility(index, manifest, top.id, true);
    for (const s of manifest.stairs ?? []) {
      const [a, b] = s.start[1] <= s.end[1] ? [s.start, s.end] : [s.end, s.start];
      const dx = b[0] - a[0];
      const dz = b[2] - a[2];
      const len = Math.hypot(dx, dz);
      const yaw = Math.atan2(-dx, -dz);
      // start half a metre before the first step, walk the flight's length plus a bit
      const startAt = new Vector3(a[0] - (dx / len) * 0.5, a[1] + EYE, a[2] - (dz / len) * 0.5);
      const p = walk(startAt, yaw, (len + 1.5) / 1.7, index);
      expect(p.y - EYE).toBeGreaterThan(b[1] - 0.2);
    }
  });
});
