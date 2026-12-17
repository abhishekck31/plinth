import { uid } from "../plan/blank";
import type { Level, Plan } from "../plan/types";
import { defaults } from "../plan/units";
import { resyncRooms, useEditor } from "./store";

/** Add a floor on top of the highest one, optionally carrying its outer walls and windows up. */
export function addLevel(plan: Plan, copyOuter: boolean) {
  const { edit, setLevel } = useEditor.getState();
  const d = defaults(plan.units);
  const top = [...plan.levels].sort((a, b) => (b.elevation ?? 0) - (a.elevation ?? 0))[0];
  const id = uid("l-");
  edit((p) => {
    const elevation = top
      ? (top.elevation ?? 0) + (top.height ?? d.levelHeight) + (top.slab ?? (plan.units === "ft" ? 0.5 : 0.15))
      : 0;
    const n = p.levels.length;
    const walls =
      copyOuter && top
        ? top.walls
            .filter((w) => w.kind === "exterior")
            .map((w) => ({
              ...structuredClone(w),
              id: uid("w-"),
              openings: (w.openings ?? []).filter((o) => o.type === "window").map((o) => ({ ...o, id: uid("win-") })),
            }))
        : [];
    const lv: Level = {
      id,
      name: n === 1 ? "First floor" : n === 2 ? "Second floor" : `Floor ${n}`,
      elevation: Math.round(elevation * 1000) / 1000,
      height: top?.height ?? d.levelHeight,
      walls,
      rooms: [],
    };
    p.levels.push(lv);
    resyncRooms(p, lv);
  });
  setLevel(id);
}
