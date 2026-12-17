import { dist, projectToSegment } from "../plan/geometry";
import type { Level, Pt } from "../plan/types";

export type SnapKind = "end" | "wall" | "axis" | "grid" | "free";
export interface Snapped {
  p: Pt;
  kind: SnapKind;
}

const roundTo = (v: number, step: number) => Math.round(v / step) * step;
const clean = (v: number) => Math.round(v * 1e4) / 1e4;

/**
 * Snap a point the way drafters expect: to wall ends first, then onto walls,
 * then square to the previous point, then to the grid. Holding Shift (free)
 * turns off everything except wall ends.
 */
export function snapPoint(
  raw: Pt,
  level: Level,
  opts: {
    tol: number;
    grid: number;
    from?: Pt;
    free?: boolean;
    extra?: Pt[];
    skip?: (wallId: string, end: "start" | "end") => boolean;
  },
): Snapped {
  const { tol, grid, from, free, extra = [], skip } = opts;
  let best: Pt | null = null;
  let bestD = tol;
  const consider = (p: Pt) => {
    const d = dist(p, raw);
    if (d < bestD) {
      bestD = d;
      best = p;
    }
  };
  for (const w of level.walls) {
    if (!skip?.(w.id, "start")) consider(w.start);
    if (!skip?.(w.id, "end")) consider(w.end);
  }
  for (const p of extra) consider(p);
  if (best) return { p: [clean((best as Pt)[0]), clean((best as Pt)[1])], kind: "end" };

  let p: Pt = raw;
  let kind: SnapKind = "free";
  if (from && !free) {
    const dx = raw[0] - from[0];
    const dy = raw[1] - from[1];
    const ang = Math.abs(Math.atan2(dy, dx)) % (Math.PI / 2);
    const lock = Math.PI / 22; // about 8 degrees
    if (ang < lock || ang > Math.PI / 2 - lock) {
      p = Math.abs(dx) >= Math.abs(dy) ? [roundTo(raw[0], grid), from[1]] : [from[0], roundTo(raw[1], grid)];
      kind = "axis";
    }
  }
  if (kind === "free" && !free) {
    p = [roundTo(raw[0], grid), roundTo(raw[1], grid)];
    kind = "grid";
  }
  // onto a wall's centre line (useful for T-junctions)
  for (const w of level.walls) {
    if (skip?.(w.id, "start") && skip?.(w.id, "end")) continue;
    const pr = projectToSegment(raw, w.start, w.end);
    if (pr.distance < tol * 0.8 && pr.t > 0.02 && pr.t < 0.98) {
      if (kind === "axis" && from) {
        // keep the square line and slide to where it meets the wall
        const q = projectToSegment(p, w.start, w.end);
        if (q.distance < tol) return { p: [clean(q.point[0]), clean(q.point[1])], kind: "wall" };
      }
      return { p: [clean(pr.point[0]), clean(pr.point[1])], kind: "wall" };
    }
  }
  return { p: [clean(p[0]), clean(p[1])], kind };
}
