import { Raycaster, Vector3, type Object3D } from "three";

export const EYE = 1.6;
const RADIUS = 0.28;
const STEP_UP = 0.25;
const GRAVITY = 9.8;
/** Further than this below your feet is a drop you won't walk into (stairwells are fine: they have steps). */
const MAX_DROP = 1.2;

const ray = new Raycaster();
const down = new Vector3(0, -1, 0);

function shown(o: Object3D): boolean {
  // a furniture collider stands in for its piece, which may be hidden with its level
  const start = (o.userData.proxyOf as Object3D | undefined) ?? o;
  for (let p: Object3D | null = start; p; p = p.parent) if (!p.visible) return false;
  return true;
}

function firstHit(origin: Vector3, dir: Vector3, far: number, targets: Object3D[]) {
  ray.set(origin, dir);
  ray.far = far;
  for (const h of ray.intersectObjects(targets, true)) if (shown(h.object)) return h;
  return null;
}

/**
 * One step of walking: slide along walls and furniture, follow floors and
 * stairs up and down. `pos` is the eye position and is changed in place.
 */
export function stepWalker(
  pos: Vector3,
  move: Vector3,
  state: { vy: number },
  colliders: Object3D[],
  ground: Object3D[],
  dt: number,
) {
  const feet = pos.y - EYE;
  const before = pos.clone();
  // horizontal: test at knee and chest height, slide along what we hit
  if (move.lengthSq() > 1e-10) {
    for (let pass = 0; pass < 2; pass++) {
      const dist = move.length();
      if (dist < 1e-6) break;
      const dir = move.clone().normalize();
      let hit: ReturnType<typeof firstHit> = null;
      for (const h of [STEP_UP + 0.05, 1.1, EYE - 0.1]) {
        const hh = firstHit(new Vector3(pos.x, feet + h, pos.z), dir, dist + RADIUS, colliders);
        if (hh && (!hit || hh.distance < hit.distance)) hit = hh;
      }
      if (!hit || !hit.face) break;
      const n = hit.face.normal.clone().transformDirection(hit.object.matrixWorld);
      n.y = 0;
      if (n.lengthSq() < 1e-6) break;
      n.normalize();
      if (n.dot(dir) > 0) n.negate();
      // stop at the radius, then keep only the part of the move along the wall
      const allowed = Math.max(0, hit.distance - RADIUS);
      const along = move.clone().sub(n.clone().multiplyScalar(move.dot(n)));
      pos.addScaledVector(dir, Math.min(allowed, dist));
      move.copy(along.multiplyScalar(Math.max(0, 1 - allowed / dist)));
    }
    pos.add(move);
  }
  // vertical: stand on the highest floor below the knee
  let g = firstHit(new Vector3(pos.x, feet + STEP_UP + 0.05, pos.z), down, 50, ground);
  if (!g || g.point.y < feet - MAX_DROP) {
    // nothing to stand on (the edge of the site, or a hole): don't step there
    pos.x = before.x;
    pos.z = before.z;
    g = firstHit(new Vector3(pos.x, feet + STEP_UP + 0.05, pos.z), down, 50, ground);
  }
  const floorY = g ? g.point.y : -Infinity;
  if (floorY >= feet - 0.05) {
    // on the floor or stepping up a stair
    pos.y = Math.min(feet + STEP_UP, floorY) + EYE;
    state.vy = 0;
  } else {
    state.vy -= GRAVITY * dt;
    const next = feet + state.vy * dt;
    if (next <= floorY) {
      pos.y = floorY + EYE;
      state.vy = 0;
    } else pos.y = next + EYE;
  }
  if (pos.y < -20) pos.y = EYE;
}
