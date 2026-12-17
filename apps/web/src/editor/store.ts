import { create } from "zustand";
import type { Issue } from "../api/types";
import { uid } from "../plan/blank";
import { syncRooms } from "../plan/rooms";
import type { Level, Opening, Plan, Room, StairFlight, Wall } from "../plan/types";
import { defaults, scaleFor } from "../plan/units";

export type Tool = "select" | "wall" | "room" | "door" | "window" | "stair" | "calibrate";
export type Selection =
  | { kind: "wall"; id: string }
  | { kind: "room"; id: string }
  | { kind: "opening"; wall: string; id: string }
  | { kind: "stair"; id: string }
  | { kind: "column"; id: string }
  | null;

interface EditorState {
  projectId: string | null;
  plan: Plan;
  level: string;
  tool: Tool;
  wallKind: "exterior" | "interior";
  sel: Selection;
  past: Plan[];
  future: Plan[];
  rev: number;
  savedRev: number;
  issues: Issue[];
  load: (projectId: string, plan: Plan, issues?: Issue[]) => void;
  /** Change the plan as one undoable step. */
  edit: (fn: (p: Plan, lv: Level) => void) => void;
  /** Start a drag: remember the plan once so the whole drag undoes in one go. */
  begin: () => void;
  /** Change during a drag, without adding history. */
  live: (fn: (p: Plan, lv: Level) => void) => void;
  undo: () => void;
  redo: () => void;
  select: (s: Selection) => void;
  setTool: (t: Tool) => void;
  setLevel: (id: string) => void;
  setWallKind: (k: "exterior" | "interior") => void;
  markSaved: (issues: Issue[]) => void;
}

const empty: Plan = { name: "", units: "m", levels: [] };
const LIMIT = 100;

export function levelOf(p: Plan, id: string): Level {
  return p.levels.find((l) => l.id === id) ?? p.levels[0]!;
}

export const useEditor = create<EditorState>((set, get) => ({
  projectId: null,
  plan: empty,
  level: "",
  tool: "select",
  wallKind: "exterior",
  sel: null,
  past: [],
  future: [],
  rev: 0,
  savedRev: 0,
  issues: [],
  load: (projectId, plan, issues = []) =>
    set({
      projectId,
      plan,
      level: plan.levels[0]?.id ?? "",
      sel: null,
      tool: "select",
      past: [],
      future: [],
      rev: 0,
      savedRev: 0,
      issues,
      wallKind: plan.levels.some((l) => l.walls.length) ? "interior" : "exterior",
    }),
  edit: (fn) => {
    const { plan, past, level, rev } = get();
    const next = structuredClone(plan);
    fn(next, levelOf(next, level));
    set({ plan: next, past: [...past, plan].slice(-LIMIT), future: [], rev: rev + 1 });
  },
  begin: () => {
    const { plan, past } = get();
    set({ past: [...past, plan].slice(-LIMIT), future: [] });
  },
  live: (fn) => {
    const { plan, level, rev } = get();
    const next = structuredClone(plan);
    fn(next, levelOf(next, level));
    set({ plan: next, rev: rev + 1 });
  },
  undo: () => {
    const { past, plan, future, rev, level } = get();
    const prev = past[past.length - 1];
    if (!prev) return;
    set({
      plan: prev,
      past: past.slice(0, -1),
      future: [plan, ...future].slice(0, LIMIT),
      rev: rev + 1,
      sel: null,
      level: prev.levels.some((l) => l.id === level) ? level : (prev.levels[0]?.id ?? ""),
    });
  },
  redo: () => {
    const { past, plan, future, rev, level } = get();
    const next = future[0];
    if (!next) return;
    set({
      plan: next,
      past: [...past, plan].slice(-LIMIT),
      future: future.slice(1),
      rev: rev + 1,
      sel: null,
      level: next.levels.some((l) => l.id === level) ? level : (next.levels[0]?.id ?? ""),
    });
  },
  select: (sel) => set({ sel }),
  setTool: (tool) => set({ tool, sel: tool === "select" ? get().sel : null }),
  setLevel: (level) => set({ level, sel: null }),
  setWallKind: (wallKind) => set({ wallKind }),
  markSaved: (issues) => set({ savedRev: get().rev, issues }),
}));

/* ---------- plan operations, used by the canvas and the inspector ---------- */

export function resyncRooms(p: Plan, lv: Level) {
  const d = defaults(p.units);
  lv.rooms = syncRooms(lv, d.minRoomArea, scaleFor(p.units), () => uid("r-"));
}

export function addWalls(p: Plan, lv: Level, pts: [number, number][], kind: "exterior" | "interior") {
  const d = defaults(p.units);
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i]!;
    const b = pts[i + 1]!;
    if (Math.hypot(b[0] - a[0], b[1] - a[1]) < d.grid / 2) continue;
    const w: Wall = {
      id: uid("w-"),
      start: a,
      end: b,
      thickness: kind === "exterior" ? d.exteriorWall : d.interiorWall,
      kind,
      openings: [],
    };
    lv.walls.push(w);
  }
  resyncRooms(p, lv);
}

export function removeSelection(p: Plan, lv: Level, sel: Selection) {
  if (!sel) return;
  if (sel.kind === "wall") {
    lv.walls = lv.walls.filter((w) => w.id !== sel.id);
    resyncRooms(p, lv);
  } else if (sel.kind === "room") lv.rooms = lv.rooms.filter((r) => r.id !== sel.id);
  else if (sel.kind === "opening") {
    const w = lv.walls.find((x) => x.id === sel.wall);
    if (w) w.openings = (w.openings ?? []).filter((o) => o.id !== sel.id);
  } else if (sel.kind === "stair") lv.stairs = (lv.stairs ?? []).filter((s) => s.id !== sel.id);
  else if (sel.kind === "column") lv.columns = (lv.columns ?? []).filter((c) => c.id !== sel.id);
}

export function newOpening(p: Plan, type: "door" | "window", offset: number): Opening {
  const d = defaults(p.units);
  return type === "door"
    ? { id: uid("d-"), type: "door", offset, width: d.doorWidth, hinge: "start", swing: "left", leaves: 1 }
    : {
        id: uid("win-"),
        type: "window",
        offset,
        width: d.windowWidth,
        sill: p.units === "ft" ? 3 : 0.9,
        head: p.units === "ft" ? 7 : 2.1,
      };
}

export function newStair(p: Plan, lv: Level, start: [number, number], end: [number, number]): StairFlight {
  const d = defaults(p.units);
  const levels = [...p.levels].sort((a, b) => (a.elevation ?? 0) - (b.elevation ?? 0));
  const above = levels.find((l) => (l.elevation ?? 0) > (lv.elevation ?? 0));
  const rise = above ? (above.elevation ?? 0) - (lv.elevation ?? 0) : (lv.height ?? d.levelHeight);
  return {
    id: uid("s-"),
    start,
    end,
    width: p.units === "ft" ? 3.5 : 1.05,
    z_start: 0,
    z_end: Math.round(rise * 1000) / 1000,
  };
}

export function findById(p: Plan, id: string): { level: string; sel: Selection } | null {
  for (const lv of p.levels) {
    for (const w of lv.walls) {
      if (w.id === id) return { level: lv.id, sel: { kind: "wall", id } };
      for (const o of w.openings ?? [])
        if (o.id === id) return { level: lv.id, sel: { kind: "opening", wall: w.id, id } };
    }
    if (lv.rooms.some((r: Room) => r.id === id)) return { level: lv.id, sel: { kind: "room", id } };
    if ((lv.stairs ?? []).some((s) => s.id === id)) return { level: lv.id, sel: { kind: "stair", id } };
    if ((lv.columns ?? []).some((c) => c.id === id)) return { level: lv.id, sel: { kind: "column", id } };
  }
  return null;
}
