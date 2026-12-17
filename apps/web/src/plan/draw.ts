import { add, dist, mul, pointOnWall, sub, unit, wallDir, wallLength, leftNormal } from "./geometry";
import type { Level, Opening, Plan, Pt, Wall } from "./types";
import { defaults } from "./units";

/** Solid runs of a wall between its openings, as [from, to] offsets along it. */
export function solidRuns(w: Wall): [number, number][] {
  const L = wallLength(w);
  const cuts = (w.openings ?? [])
    .filter((o) => o.type !== "window" || (o.sill ?? 0) < 0.05)
    .map((o) => [Math.max(0, o.offset - o.width / 2), Math.min(L, o.offset + o.width / 2)] as [number, number])
    .sort((a, b) => a[0] - b[0]);
  const runs: [number, number][] = [];
  let at = 0;
  for (const [a, b] of cuts) {
    if (a > at) runs.push([at, a]);
    at = Math.max(at, b);
  }
  if (at < L) runs.push([at, L]);
  return runs;
}

export const polyPath = (pts: Pt[], close = true) =>
  pts.length ? `M${pts.map((p) => `${fx(p[0])} ${fx(p[1])}`).join("L")}${close ? "Z" : ""}` : "";

const fx = (v: number) => Math.round(v * 1000) / 1000;

/** Door swing: leaf line and arc, in plan units. */
export function doorSymbol(w: Wall, o: Opening): { leaf: string; arc: string } {
  const d = wallDir(w);
  const n = leftNormal(d);
  const side = o.swing === "right" ? -1 : 1;
  const hingeAt = o.hinge === "end" ? o.offset + o.width / 2 : o.offset - o.width / 2;
  const freeAt = o.hinge === "end" ? o.offset - o.width / 2 : o.offset + o.width / 2;
  const leaves = o.leaves === 2 ? 2 : 1;
  const parts: { leaf: string; arc: string }[] = [];
  const one = (h: number, f: number) => {
    const hinge = pointOnWall(w, h);
    const r = Math.abs(f - h);
    const tip = add(hinge, mul(n, side * r * (w.thickness > 0 ? 1 : 1)));
    const closed = pointOnWall(w, f);
    const sweep = (f > h ? 1 : 0) ^ (side > 0 ? 1 : 0);
    parts.push({
      leaf: `M${fx(hinge[0])} ${fx(hinge[1])}L${fx(tip[0])} ${fx(tip[1])}`,
      arc: `M${fx(tip[0])} ${fx(tip[1])}A${fx(r)} ${fx(r)} 0 0 ${sweep} ${fx(closed[0])} ${fx(closed[1])}`,
    });
  };
  if (leaves === 2) {
    one(o.offset - o.width / 2, o.offset);
    one(o.offset + o.width / 2, o.offset);
  } else one(hingeAt, freeAt);
  return { leaf: parts.map((p) => p.leaf).join(""), arc: parts.map((p) => p.arc).join("") };
}

/** Window symbol: the glass line drawn through the wall gap. */
export function windowLines(w: Wall, o: Opening): string {
  const a = pointOnWall(w, o.offset - o.width / 2);
  const b = pointOnWall(w, o.offset + o.width / 2);
  const n = mul(leftNormal(wallDir(w)), w.thickness / 2);
  const l = (p: Pt, q: Pt) => `M${fx(p[0])} ${fx(p[1])}L${fx(q[0])} ${fx(q[1])}`;
  return [l(add(a, n), add(b, n)), l(a, b), l(sub(a, n), sub(b, n))].join("");
}

export function planBounds(level: Level | undefined, plan: Plan, pad = 0): [number, number, number, number] {
  const pts: Pt[] = [];
  const levels = level ? [level] : plan.levels;
  for (const lv of levels) {
    for (const w of lv.walls) pts.push(w.start, w.end);
    for (const r of lv.rooms) pts.push(...r.polygon);
  }
  if (!pts.length) {
    const g = defaults(plan.units).levelHeight * 2;
    return [-pad, -pad, g + pad, g + pad];
  }
  let x0 = Infinity,
    y0 = Infinity,
    x1 = -Infinity,
    y1 = -Infinity;
  for (const [x, y] of pts) {
    x0 = Math.min(x0, x);
    y0 = Math.min(y0, y);
    x1 = Math.max(x1, x);
    y1 = Math.max(y1, y);
  }
  return [x0 - pad, y0 - pad, x1 + pad, y1 + pad];
}

/** Dimension ticks along a wall: a short line either side, used in the editor while drawing. */
export function wallMidLabel(w: Wall, offset: number): Pt {
  const d = unit(sub(w.end, w.start));
  const mid = add(w.start, mul(d, wallLength(w) / 2));
  return add(mid, mul(leftNormal(d), offset));
}

export const near = (a: Pt, b: Pt, tol: number) => dist(a, b) <= tol;
