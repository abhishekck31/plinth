import type { Units } from "./types";

export const FT = 0.3048;

/** Metres per plan unit. */
export const scaleFor = (u: Units) => (u === "ft" ? FT : 1);

/** Sensible defaults expressed in the plan's own units. */
export function defaults(u: Units) {
  const k = 1 / scaleFor(u);
  return {
    exteriorWall: u === "ft" ? 0.75 : 0.23,
    interiorWall: u === "ft" ? 0.375 : 0.115,
    doorWidth: u === "ft" ? 3 : 0.9,
    windowWidth: u === "ft" ? 4 : 1.2,
    levelHeight: u === "ft" ? 10 : 3,
    grid: u === "ft" ? 0.5 : 0.1,
    snap: 0.35 * k,
    minRoomArea: 1.0 * k * k,
  };
}

/** Format a length for people: 12' 6" or 3.80 m. */
export function fmtLength(v: number, u: Units): string {
  if (u === "m") return `${v.toFixed(2)} m`;
  const inches = Math.round(Math.abs(v) * 12);
  const ft = Math.floor(inches / 12);
  const inch = inches % 12;
  return `${v < 0 ? "-" : ""}${ft}′${inch ? ` ${inch}″` : ""}`;
}

export function fmtArea(a: number, u: Units): string {
  if (u === "m") return `${a.toFixed(1)} m²`;
  return `${Math.round(a)} sq ft`;
}
