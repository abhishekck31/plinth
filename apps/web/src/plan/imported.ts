import type { Level, Plan } from "./types";
import { scaleFor } from "./units";

/**
 * Put the first floor of an imported plan (always in metres) onto `target`, in
 * the plan's own units. Ids get the floor's id in front so they stay unique
 * across the house. Walls and rooms on `target` are replaced; stairs and
 * columns are kept, since the importer doesn't read those.
 */
export function placeImported(imported: Plan, target: Level, units: Plan["units"]) {
  const src = imported.levels[0];
  if (!src) return;
  const k = 1 / scaleFor(units);
  const r = (v: number) => Math.round(v * k * 1000) / 1000;
  const id = (s: string) => `${target.id}_${s}`.slice(0, 64);
  target.walls = src.walls.map((w) => ({
    ...w,
    id: id(w.id),
    start: [r(w.start[0]), r(w.start[1])],
    end: [r(w.end[0]), r(w.end[1])],
    thickness: r(w.thickness),
    openings: (w.openings ?? []).map((o) => ({ ...o, id: id(o.id), offset: r(o.offset), width: r(o.width) })),
  }));
  target.rooms = src.rooms.map((room) => ({
    ...room,
    id: id(room.id),
    polygon: room.polygon.map(([x, y]) => [r(x), r(y)] as [number, number]),
  }));
}
