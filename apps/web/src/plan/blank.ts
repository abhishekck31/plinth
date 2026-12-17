import type { Plan, Units } from "./types";
import { defaults } from "./units";

export const uid = (prefix: string) => `${prefix}${Math.random().toString(36).slice(2, 8)}`;

export function blankPlan(name: string, units: Units): Plan {
  const d = defaults(units);
  return {
    schema_version: "1.0",
    name,
    units,
    levels: [{ id: "gf", name: "Ground floor", elevation: 0, height: d.levelHeight, walls: [], rooms: [] }],
    style: { preset: "warm-modern" },
    site: { ground: true, ground_finish: "grass" },
  };
}
