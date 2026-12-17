import type { Plan } from "../plan/types";

export interface User {
  id: string;
  email: string;
  name: string;
}
export interface Workspace {
  id: string;
  name: string;
  tier: string;
  brand_name: string | null;
  brand_color: string | null;
  brand_contact: string | null;
  rates?: RateCard | null;
}
export interface Me {
  user: User;
  workspace: Workspace;
}

export interface Issue {
  severity: "error" | "warning";
  code: string;
  message: string;
  path: string;
  element_id?: string | null;
}

export interface BuildStats {
  triangles: number;
  furniture_items: number;
  glb_bytes: number;
  build_seconds: number;
  preset: string;
}

export interface Build {
  id: string;
  project_id: string;
  version_number: number;
  status: "queued" | "running" | "succeeded" | "failed";
  progress: number;
  stage: string | null;
  error: string | null;
  options: Record<string, unknown>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  stats: BuildStats | null;
  model_url: string | null;
  manifest_url: string | null;
}

export interface LevelSummary {
  id: string;
  name: string;
  elevation: number;
  rooms: { id: string; name: string; type: string; area_m2: number; area_sqft: number }[];
  walls: number;
  doors: number;
  windows: number;
}

export interface Project {
  id: string;
  name: string;
  client_name: string | null;
  address: string | null;
  notes: string | null;
  archived: boolean;
  share_enabled: boolean;
  share_quote?: boolean;
  share_url: string | null;
  has_underlay: boolean;
  created_at: string;
  updated_at: string;
  latest_version: number | null;
  latest_build: Build | null;
  summary: { name: string; units: string; levels: LevelSummary[]; room_area_m2: number; room_area_sqft: number } | null;
}

export interface Version {
  number: number;
  message: string | null;
  valid: boolean;
  created_at: string;
  issues: Issue[];
}
export interface PlanResponse {
  version: Version;
  plan: Plan;
}
export interface Share {
  enabled: boolean;
  url: string | null;
  token: string;
}

export interface ManifestRoom {
  id: string;
  name: string;
  type: string;
  level: string;
  area_m2: number;
  label: [number, number, number];
  bbox: [number, number, number, number];
}
export interface ManifestLevel {
  id: string;
  name: string;
  elevation: number;
  height: number;
  rooms: string[];
}
export interface Manifest {
  name: string;
  units: string;
  display_units: "ft" | "m";
  levels: ManifestLevel[];
  rooms: ManifestRoom[];
  bounds: { plan: [number, number, number, number]; min: [number, number, number]; max: [number, number, number] };
  spawn: { level: string; room?: string; position: [number, number, number]; yaw: number };
  /** Stair flights in glTF coordinates (metres, y up), bottom to top. */
  stairs?: {
    id: string;
    level: string;
    start: [number, number, number];
    end: [number, number, number];
    width: number;
  }[];
  stats?: BuildStats;
  /** How the model is lit: baked lightmaps (from the builder) or live lights in the browser. */
  lighting?: ManifestLighting;
}

export interface ManifestLighting {
  mode: "baked" | "live";
  quality?: "draft" | "standard" | "high";
  /** compass degrees clockwise from plan-up, and height above the horizon */
  sun?: { azimuth: number; elevation: number };
  bake_seconds?: number;
  /** suggested tone-mapping exposure for the baked light */
  exposure?: number;
  lightmaps?: { group: string; size: number; scale: number }[];
}

export interface PublicShare {
  project: string;
  client_name: string | null;
  brand: { name: string | null; color: string | null; contact: string | null };
  model_url: string | null;
  manifest: Manifest | null;
  built_at: string | null;
  quote?: Estimate | null;
}

export interface Billing {
  provider: string;
  tier: string;
  tier_name: string;
  limits: { projects: number | null; builds_per_month: number | null; branding: boolean };
  usage: { projects: number; builds_this_month: number };
}

export interface ApiToken {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
}

/** Unit rates: areas per m², lengths per m, volumes per m³. */
export interface RateCard {
  currency: string;
  floor: Record<string, number>;
  interior_paint: number;
  exterior_paint: number;
  ceiling_paint: number;
  wall_tile: number;
  skirting: number;
  masonry: number;
  door: number;
  sliding_door: number;
  window: number;
  contingency_pct: number;
  tax_pct: number;
}

export interface EstimateLine {
  code: string;
  item: string;
  level: string | null;
  qty: number;
  unit: string;
  rate: number;
  amount: number;
}

export interface Estimate {
  name: string;
  currency: string;
  rates?: RateCard;
  lines: EstimateLine[];
  subtotal: number;
  contingency_pct: number;
  contingency: number;
  tax_pct: number;
  tax: number;
  total: number;
  note: string;
}
