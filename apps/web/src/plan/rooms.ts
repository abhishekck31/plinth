import { area, dist, labelPoint, pointInPolygon, projectToSegment, segmentIntersection, signedArea } from "./geometry";
import type { Level, Pt, Room, RoomType } from "./types";

/**
 * Find the enclosed areas formed by a level's wall centre lines.
 *
 * Walls are split where they cross or where one wall ends on another, joined
 * into a planar graph, and its faces are walked by always taking the sharpest
 * turn. Interior faces come out with positive signed area.
 */
export function detectFaces(level: Level, tol = 0.02, minArea = 0.5): Pt[][] {
  const segs = level.walls.map((w) => [w.start, w.end] as [Pt, Pt]);
  // 1. split points along every segment
  const cuts: number[][] = segs.map(() => [0, 1]);
  for (let i = 0; i < segs.length; i++) {
    const [a, b] = segs[i]!;
    for (let j = 0; j < segs.length; j++) {
      if (i === j) continue;
      const [c, d] = segs[j]!;
      const hit = segmentIntersection(a, b, c, d);
      if (hit) cuts[i]!.push(hit.t);
      for (const p of [c, d]) {
        const pr = projectToSegment(p, a, b);
        if (pr.distance <= tol) cuts[i]!.push(pr.t);
      }
    }
  }
  // 2. vertices (merged within tol) and undirected edges
  const verts: Pt[] = [];
  const vid = (p: Pt) => {
    for (let k = 0; k < verts.length; k++) if (dist(verts[k]!, p) <= tol) return k;
    verts.push(p);
    return verts.length - 1;
  };
  const edges = new Set<string>();
  segs.forEach(([a, b], i) => {
    const ts = [...new Set(cuts[i]!.map((t) => Math.round(t * 1e6) / 1e6))].sort((x, y) => x - y);
    let prev = vid(a);
    for (const t of ts.slice(1)) {
      const cur = vid([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
      if (cur !== prev) edges.add(prev < cur ? `${prev},${cur}` : `${cur},${prev}`);
      prev = cur;
    }
  });
  // 3. adjacency sorted by angle; drop dangling vertices repeatedly
  const adj = new Map<number, Set<number>>();
  for (const e of edges) {
    const [u, v] = e.split(",").map(Number) as [number, number];
    if (!adj.has(u)) adj.set(u, new Set());
    if (!adj.has(v)) adj.set(v, new Set());
    adj.get(u)!.add(v);
    adj.get(v)!.add(u);
  }
  let pruned = true;
  while (pruned) {
    pruned = false;
    for (const [v, ns] of adj) {
      if (ns.size < 2) {
        for (const n of ns) adj.get(n)?.delete(v);
        adj.delete(v);
        pruned = true;
      }
    }
  }
  const ang = (u: number, v: number) => Math.atan2(verts[v]![1] - verts[u]![1], verts[v]![0] - verts[u]![0]);
  const sorted = new Map<number, number[]>();
  for (const [v, ns] of adj)
    sorted.set(
      v,
      [...ns].sort((a, b) => ang(v, a) - ang(v, b)),
    );

  // 4. walk faces
  const used = new Set<string>();
  const faces: Pt[][] = [];
  for (const [u, ns] of sorted) {
    for (const v0 of ns) {
      if (used.has(`${u}>${v0}`)) continue;
      const face: number[] = [];
      let a = u;
      let b = v0;
      let guard = 0;
      while (!used.has(`${a}>${b}`) && guard++ < 10000) {
        used.add(`${a}>${b}`);
        face.push(a);
        const around = sorted.get(b)!;
        const i = around.indexOf(a);
        // next edge clockwise from the way we came in = the sharpest left turn in y-up maths
        const c = around[(i - 1 + around.length) % around.length]!;
        a = b;
        b = c;
      }
      const poly = face.map((k) => verts[k]!);
      if (poly.length >= 3 && signedArea(poly) > 0 && area(poly) >= minArea) faces.push(simplify(poly));
    }
  }
  return faces;
}

function simplify(poly: Pt[]): Pt[] {
  const out: Pt[] = [];
  for (let i = 0; i < poly.length; i++) {
    const p = poly[(i - 1 + poly.length) % poly.length]!;
    const c = poly[i]!;
    const n = poly[(i + 1) % poly.length]!;
    const cr = (c[0] - p[0]) * (n[1] - c[1]) - (c[1] - p[1]) * (n[0] - c[0]);
    if (Math.abs(cr) > 1e-9) out.push([Math.round(c[0] * 1e4) / 1e4, Math.round(c[1] * 1e4) / 1e4]);
  }
  return out;
}

/** Faces with no existing room in them, ready to become rooms. */
export function newRoomFaces(level: Level, minArea: number, tol = 0.02): Pt[][] {
  return detectFaces(level, tol, minArea).filter(
    (f) =>
      !level.rooms.some((r) => pointInPolygon(labelPoint(r.polygon), f) || pointInPolygon(labelPoint(f), r.polygon)),
  );
}

export function guessRoom(poly: Pt[], metres2: number, index: number): Pick<Room, "name" | "type"> {
  let type: RoomType = "other";
  if (metres2 < 4.5) type = "toilet";
  else if (metres2 > 18) type = "living";
  else if (metres2 > 9) type = "bedroom";
  void poly;
  const names: Partial<Record<RoomType, string>> = { toilet: "Toilet", living: "Living", bedroom: "Bedroom" };
  return { type, name: `${names[type] ?? "Room"} ${index}` };
}

/**
 * Re-derive room outlines after walls change, keeping what people typed.
 *
 * Every enclosed face keeps the room whose label point sits inside it (the
 * biggest one if several do, which is what happens after a wall is removed);
 * faces with no room become new rooms. Rooms drawn by hand outside any face,
 * like an open balcony, are left alone.
 */
export function syncRooms(
  level: Level,
  minArea: number,
  metresPerUnit: number,
  newId: () => string,
  tol = 0.02,
): Room[] {
  const faces = detectFaces(level, tol, minArea);
  const claimed = new Set<string>();
  const dropped = new Set<string>();
  const out: Room[] = [];
  let n = level.rooms.length;
  for (const f of faces.sort((a, b) => area(b) - area(a))) {
    const inside = level.rooms.filter(
      (r) => !claimed.has(r.id) && !dropped.has(r.id) && pointInPolygon(labelPoint(r.polygon), f),
    );
    if (inside.length) {
      inside.sort((a, b) => area(b.polygon) - area(a.polygon));
      const keep = inside[0]!;
      claimed.add(keep.id);
      for (const r of inside.slice(1)) dropped.add(r.id);
      out.push({ ...keep, polygon: f });
    } else {
      const g = guessRoom(f, area(f) * metresPerUnit * metresPerUnit, ++n);
      out.push({ id: newId(), polygon: f, ...g });
    }
  }
  for (const r of level.rooms) if (!claimed.has(r.id) && !dropped.has(r.id)) out.push(r);
  // keep the order people know: existing rooms first, in their original order
  const order = new Map(level.rooms.map((r, i) => [r.id, i]));
  return out.sort((a, b) => (order.get(a.id) ?? 1e9) - (order.get(b.id) ?? 1e9));
}
