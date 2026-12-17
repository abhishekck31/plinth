// Mirrors packages/planspec/src/plinth_planspec/models.py (schema 1.0).
// Coordinates: x grows right, y grows down the page, in the plan's units.

export type Pt = [number, number];
export type Units = "ft" | "m";
export type OpeningType = "door" | "sliding_door" | "window" | "opening";
export type WallKind = "exterior" | "interior" | "parapet";
export type RoomType =
  | "living"
  | "dining"
  | "kitchen"
  | "bedroom"
  | "master_bedroom"
  | "kids_bedroom"
  | "bathroom"
  | "toilet"
  | "study"
  | "balcony"
  | "utility"
  | "foyer"
  | "corridor"
  | "pooja"
  | "store"
  | "staircase"
  | "parking"
  | "terrace"
  | "other";
export type FloorFinish = "marble" | "wood" | "tile" | "bath_tile" | "stone" | "outdoor" | "concrete" | "carpet";
export type StylePreset = "warm-modern" | "minimal" | "earthy" | "monochrome";

export interface Opening {
  id: string;
  type: OpeningType;
  offset: number;
  width: number;
  sill?: number | null;
  head?: number | null;
  hinge?: "start" | "end";
  swing?: "left" | "right";
  leaves?: 1 | 2;
  panes?: number;
  open_angle?: number;
  finish?: string | null;
}

export interface Wall {
  id: string;
  start: Pt;
  end: Pt;
  thickness: number;
  height?: number | null;
  base?: number;
  kind?: WallKind;
  openings?: Opening[];
}

export interface FurnitureItem {
  type: string;
  position: Pt;
  rotation?: number;
  size?: [number, number, number] | null;
  variant?: string | null;
}

export interface Room {
  id: string;
  name: string;
  type?: RoomType;
  polygon: Pt[];
  floor?: FloorFinish | null;
  ceiling?: boolean;
  furnish?: boolean;
  furniture?: FurnitureItem[] | null;
}

export interface Column {
  id: string;
  center: Pt;
  size: [number, number];
  height?: number | null;
}

export interface StairFlight {
  id: string;
  start: Pt;
  end: Pt;
  width: number;
  z_start: number;
  z_end: number;
  steps?: number | null;
}

export interface Level {
  id: string;
  name: string;
  elevation?: number;
  height?: number | null;
  slab?: number | null;
  walls: Wall[];
  rooms: Room[];
  columns?: Column[];
  stairs?: StairFlight[];
}

export interface Underlay {
  x: number;
  y: number;
  /** plan units per image pixel */
  scale: number;
  opacity: number;
  level?: string;
}

export interface Plan {
  schema_version?: "1.0";
  name: string;
  units: Units;
  levels: Level[];
  style?: { preset?: StylePreset; wall_interior?: string; wall_exterior?: string; accent?: string; trim?: string };
  site?: { ground?: boolean; ground_finish?: "grass" | "paving" | "none"; margin?: number };
  meta?: { underlay?: Underlay; [k: string]: unknown };
}

export const ROOM_TYPES: { value: RoomType; label: string }[] = [
  { value: "living", label: "Living" },
  { value: "dining", label: "Dining" },
  { value: "kitchen", label: "Kitchen" },
  { value: "master_bedroom", label: "Master bedroom" },
  { value: "bedroom", label: "Bedroom" },
  { value: "kids_bedroom", label: "Kids' bedroom" },
  { value: "bathroom", label: "Bathroom" },
  { value: "toilet", label: "Toilet" },
  { value: "study", label: "Study" },
  { value: "foyer", label: "Foyer" },
  { value: "corridor", label: "Corridor" },
  { value: "staircase", label: "Staircase" },
  { value: "utility", label: "Utility" },
  { value: "pooja", label: "Pooja room" },
  { value: "store", label: "Store" },
  { value: "balcony", label: "Balcony" },
  { value: "terrace", label: "Terrace" },
  { value: "parking", label: "Parking" },
  { value: "other", label: "Other" },
];

export const FLOOR_FINISHES: { value: FloorFinish; label: string }[] = [
  { value: "marble", label: "Marble" },
  { value: "wood", label: "Wood" },
  { value: "tile", label: "Tile" },
  { value: "bath_tile", label: "Bath tile" },
  { value: "stone", label: "Stone" },
  { value: "outdoor", label: "Outdoor pavers" },
  { value: "concrete", label: "Concrete" },
  { value: "carpet", label: "Carpet" },
];

export const PRESETS: { value: StylePreset; label: string }[] = [
  { value: "warm-modern", label: "Warm modern" },
  { value: "minimal", label: "Minimal" },
  { value: "earthy", label: "Earthy" },
  { value: "monochrome", label: "Monochrome" },
];
