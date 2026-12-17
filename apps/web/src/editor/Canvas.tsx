import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as RPE } from "react";
import { doorSymbol, planBounds, polyPath, solidRuns, windowLines } from "../plan/draw";
import {
  add,
  area,
  dist,
  dot,
  labelPoint,
  leftNormal,
  mul,
  projectToSegment,
  sub,
  unit,
  wallDir,
  wallLength,
  wallQuad,
} from "../plan/geometry";
import type { Level, Plan, Pt, Underlay } from "../plan/types";
import { defaults, fmtArea, fmtLength } from "../plan/units";
import { snapPoint, type Snapped } from "./snap";
import { addWalls, levelOf, newOpening, newStair, resyncRooms, useEditor } from "./store";

interface View {
  x: number;
  y: number;
  k: number;
}

type Drag =
  | { t: "pan"; sx: number; sy: number; vx: number; vy: number }
  | { t: "joint"; at: Pt; walls: [string, "start" | "end"][]; rooms: [string, number][] }
  | { t: "wall"; id: string; grab: Pt; n: Pt; a: Pt; b: Pt; ja: Joint; jb: Joint }
  | { t: "opening"; wall: string; id: string }
  | { t: "stair"; start: Pt };

interface Joint {
  walls: [string, "start" | "end"][];
  rooms: [string, number][];
}

const ROOM_TONE: Record<string, string> = {
  living: "day",
  dining: "day",
  foyer: "day",
  corridor: "day",
  study: "day",
  pooja: "day",
  staircase: "day",
  bedroom: "night",
  master_bedroom: "night",
  kids_bedroom: "night",
  kitchen: "wet",
  bathroom: "wet",
  toilet: "wet",
  utility: "wet",
  store: "wet",
  balcony: "out",
  terrace: "out",
  parking: "out",
};

function jointAt(lv: Level, p: Pt, tol: number): Joint {
  const walls: [string, "start" | "end"][] = [];
  for (const w of lv.walls) {
    if (dist(w.start, p) <= tol) walls.push([w.id, "start"]);
    if (dist(w.end, p) <= tol) walls.push([w.id, "end"]);
  }
  const rooms: [string, number][] = [];
  for (const r of lv.rooms) r.polygon.forEach((q, i) => dist(q, p) <= tol && rooms.push([r.id, i]));
  return { walls, rooms };
}

function moveJoint(lv: Level, j: Joint, to: Pt) {
  for (const [id, end] of j.walls) {
    const w = lv.walls.find((x) => x.id === id);
    if (w) w[end] = [to[0], to[1]];
  }
  for (const [id, i] of j.rooms) {
    const r = lv.rooms.find((x) => x.id === id);
    if (r && r.polygon[i]) r.polygon[i] = [to[0], to[1]];
  }
}

/** Keep openings inside their wall after the wall changes length. */
function clampOpenings(lv: Level) {
  for (const w of lv.walls) {
    const L = wallLength(w);
    for (const o of w.openings ?? []) {
      o.width = Math.min(o.width, Math.max(0.1, L - 0.05));
      o.offset = Math.min(Math.max(o.offset, o.width / 2), L - o.width / 2);
    }
  }
}

export function EditorCanvas({
  underlayUrl,
  onCalibrate,
}: {
  underlayUrl: string | null;
  onCalibrate: (a: Pt, b: Pt) => void;
}) {
  const plan = useEditor((s) => s.plan);
  const levelId = useEditor((s) => s.level);
  const tool = useEditor((s) => s.tool);
  const sel = useEditor((s) => s.sel);
  const wallKind = useEditor((s) => s.wallKind);
  const { edit, begin, live, select } = useEditor.getState();
  const level = levelOf(plan, levelId);
  const below = useMemo(() => {
    const sorted = [...plan.levels].sort((a, b) => (a.elevation ?? 0) - (b.elevation ?? 0));
    const i = sorted.findIndex((l) => l.id === levelId);
    return i > 0 ? sorted[i - 1] : undefined;
  }, [plan.levels, levelId]);
  const d = defaults(plan.units);
  const svg = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState({ w: 800, h: 600 });
  const [view, setView] = useState<View>({ x: -2, y: -2, k: 40 });
  const [cursor, setCursor] = useState<Snapped | null>(null);
  const [draft, setDraft] = useState<Pt[]>([]);
  const [space, setSpace] = useState(false);
  const drag = useRef<Drag | null>(null);
  const fitted = useRef<string>("");
  const [img, setImg] = useState<{ w: number; h: number } | null>(null);
  const tol = 10 / view.k;
  const underlay: Underlay | undefined = plan.meta?.underlay;

  // container size
  useLayoutEffect(() => {
    const el = svg.current?.parentElement;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => e && setSize({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const fit = useCallback(() => {
    let [x0, y0, x1, y1] = planBounds(level.walls.length || level.rooms.length ? level : undefined, plan);
    if (underlay && img && !level.walls.length) {
      x0 = Math.min(x0, underlay.x);
      y0 = Math.min(y0, underlay.y);
      x1 = Math.max(x1, underlay.x + img.w * underlay.scale);
      y1 = Math.max(y1, underlay.y + img.h * underlay.scale);
    }
    const w = Math.max(x1 - x0, 1);
    const h = Math.max(y1 - y0, 1);
    const k = Math.min(size.w / (w * 1.2), size.h / (h * 1.2));
    setView({ k, x: x0 + w / 2 - size.w / k / 2, y: y0 + h / 2 - size.h / k / 2 });
  }, [level, plan, size, underlay, img]);

  // fit once per level (and once the size is known)
  useEffect(() => {
    const key = `${levelId}:${size.w > 0}`;
    if (fitted.current === key || size.w < 10) return;
    fitted.current = key;
    fit();
  }, [levelId, size, fit]);

  useEffect(() => {
    const on = () => fit();
    window.addEventListener("plinth:fit", on);
    return () => window.removeEventListener("plinth:fit", on);
  }, [fit]);

  // underlay natural size
  useEffect(() => {
    if (!underlayUrl) return setImg(null);
    const im = new Image();
    im.onload = () => setImg({ w: im.naturalWidth, h: im.naturalHeight });
    im.src = underlayUrl;
  }, [underlayUrl]);

  // leaving a tool drops its draft
  useEffect(() => setDraft([]), [tool, levelId]);

  // space to pan, escape and enter for drafts
  useEffect(() => {
    const typing = (e: KeyboardEvent) =>
      e.target instanceof HTMLInputElement ||
      e.target instanceof HTMLSelectElement ||
      e.target instanceof HTMLTextAreaElement;
    const down = (e: KeyboardEvent) => {
      if (typing(e)) return;
      if (e.code === "Space") {
        setSpace(true);
        e.preventDefault();
      }
      if (e.key === "Escape" || e.key === "Enter") finishDraft(e.key === "Enter");
    };
    const up = (e: KeyboardEvent) => e.code === "Space" && setSpace(false);
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  });

  const toPlan = (e: { clientX: number; clientY: number }): Pt => {
    const r = svg.current!.getBoundingClientRect();
    return [view.x + (e.clientX - r.left) / view.k, view.y + (e.clientY - r.top) / view.k];
  };

  const finishDraft = (commit = true) => {
    if (tool === "wall" && commit && draft.length >= 2) edit((p, lv) => addWalls(p, lv, draft, wallKind));
    if (tool === "room" && commit && draft.length >= 3) commitRoom(draft);
    if (tool === "calibrate" && draft.length === 2) onCalibrate(draft[0]!, draft[1]!);
    setDraft([]);
  };

  const commitRoom = (pts: Pt[]) => {
    if (area(pts) < d.minRoomArea) return;
    edit((_p, lv) => {
      const n = lv.rooms.length + 1;
      lv.rooms.push({
        id: `r-${Math.random().toString(36).slice(2, 8)}`,
        name: `Room ${n}`,
        type: "other",
        polygon: pts,
      });
    });
  };

  /* ---------- hover target for doors and windows ---------- */
  const openingGhost = useMemo(() => {
    if ((tool !== "door" && tool !== "window") || !cursor) return null;
    let best: { w: (typeof level.walls)[number]; t: number; dd: number } | null = null;
    for (const w of level.walls) {
      const pr = projectToSegment(cursor.p, w.start, w.end);
      const lim = w.thickness / 2 + tol;
      if (pr.distance < lim && (!best || pr.distance < best.dd)) best = { w, t: pr.t, dd: pr.distance };
    }
    if (!best) return null;
    const o = newOpening(plan, tool, 0);
    const L = wallLength(best.w);
    if (o.width > L - 0.05) return null;
    let off = Math.round((best.t * L) / (d.grid / 2)) * (d.grid / 2);
    off = Math.min(Math.max(off, o.width / 2), L - o.width / 2);
    const clash = (best.w.openings ?? []).some((x) => Math.abs(x.offset - off) < (x.width + o.width) / 2);
    return { wall: best.w, opening: { ...o, offset: off }, clash };
  }, [tool, cursor, level, plan, tol, d.grid]);

  /* ---------- pointer handling ---------- */
  const onDown = (e: RPE<SVGSVGElement>) => {
    if (e.button === 1 || space || (e.button === 0 && e.altKey)) {
      drag.current = { t: "pan", sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y };
      svg.current?.setPointerCapture(e.pointerId);
      return;
    }
    if (e.button !== 0) return;
    const raw = toPlan(e);
    if (tool === "select") {
      select(null);
      return;
    }
    if (tool === "wall" || tool === "room" || tool === "calibrate") {
      const s = cursor ?? snapPoint(raw, level, { tol, grid: d.grid, free: e.shiftKey });
      const p = tool === "calibrate" ? raw : s.p;
      if (tool === "calibrate") {
        const next = [...draft, p];
        if (next.length === 2) {
          onCalibrate(next[0]!, next[1]!);
          setDraft([]);
        } else setDraft(next);
        return;
      }
      if (draft.length >= 2 && dist(p, draft[0]!) < tol) {
        const closed = [...draft, draft[0]!];
        if (tool === "wall") edit((pl, lv) => addWalls(pl, lv, closed, wallKind));
        else commitRoom(draft);
        setDraft([]);
        return;
      }
      if (draft.length && dist(p, draft[draft.length - 1]!) < 1e-6) return;
      setDraft([...draft, p]);
      return;
    }
    if ((tool === "door" || tool === "window") && openingGhost && !openingGhost.clash) {
      const { wall, opening } = openingGhost;
      edit((_p, lv) => {
        const w = lv.walls.find((x) => x.id === wall.id);
        if (w) w.openings = [...(w.openings ?? []), opening];
      });
      select({ kind: "opening", wall: wall.id, id: opening.id });
      return;
    }
    if (tool === "stair") {
      drag.current = { t: "stair", start: snapPoint(raw, level, { tol, grid: d.grid }).p };
      svg.current?.setPointerCapture(e.pointerId);
    }
  };

  const onMove = (e: RPE<SVGSVGElement>) => {
    const raw = toPlan(e);
    const g = drag.current;
    if (g?.t === "pan") {
      setView((v) => ({ ...v, x: g.vx - (e.clientX - g.sx) / v.k, y: g.vy - (e.clientY - g.sy) / v.k }));
      return;
    }
    if (g?.t === "joint") {
      const moving = new Set(g.walls.map(([id, end]) => `${id}:${end}`));
      const s = snapPoint(raw, level, {
        tol,
        grid: d.grid,
        free: e.shiftKey,
        skip: (id, end) => moving.has(`${id}:${end}`),
      });
      setCursor(s);
      live((_p, lv) => {
        moveJoint(lv, g, s.p);
        clampOpenings(lv);
      });
      return;
    }
    if (g?.t === "wall") {
      let k = dot(sub(raw, g.grab), g.n);
      if (!e.shiftKey) k = Math.round(k / d.grid) * d.grid;
      const delta = mul(g.n, k);
      live((_p, lv) => {
        moveJoint(lv, g.ja, add(g.a, delta));
        moveJoint(lv, g.jb, add(g.b, delta));
        clampOpenings(lv);
      });
      return;
    }
    if (g?.t === "opening") {
      live((_p, lv) => {
        const w = lv.walls.find((x) => x.id === g.wall);
        const o = w?.openings?.find((x) => x.id === g.id);
        if (!w || !o) return;
        const L = wallLength(w);
        let off = projectToSegment(raw, w.start, w.end).t * L;
        if (!e.shiftKey) off = Math.round(off / (d.grid / 2)) * (d.grid / 2);
        o.offset = Math.min(Math.max(off, o.width / 2), L - o.width / 2);
      });
      return;
    }
    const last = draft[draft.length - 1];
    if (tool === "calibrate") setCursor({ p: raw, kind: "free" });
    else if (tool === "select") setCursor(null);
    else
      setCursor(
        snapPoint(raw, level, {
          tol,
          grid: d.grid,
          from: tool === "stair" && g?.t === "stair" ? g.start : last,
          free: e.shiftKey,
          extra: draft,
        }),
      );
  };

  const onUp = (e: RPE<SVGSVGElement>) => {
    const g = drag.current;
    drag.current = null;
    if (!g) return;
    if (g.t === "joint" || g.t === "wall") live((p, lv) => resyncRooms(p, lv));
    if (g.t === "stair") {
      const end = cursor?.p ?? toPlan(e);
      if (dist(g.start, end) > d.grid * 2) {
        const st = newStair(plan, level, g.start, end);
        edit((_p, lv) => (lv.stairs = [...(lv.stairs ?? []), st]));
        select({ kind: "stair", id: st.id });
      }
    }
  };

  const onWheel = (e: React.WheelEvent<SVGSVGElement>) => {
    const [px, py] = toPlan(e);
    const f = Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015));
    setView((v) => {
      const k = Math.min(2000, Math.max(2, v.k * f));
      return { k, x: px - (px - v.x) * (v.k / k), y: py - (py - v.y) * (v.k / k) };
    });
  };

  // block page scroll while zooming the canvas
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const stop = (e: WheelEvent) => e.preventDefault();
    el.addEventListener("wheel", stop, { passive: false });
    return () => el.removeEventListener("wheel", stop);
  }, []);

  /* ---------- element handlers (select tool) ---------- */
  const grabWall = (e: RPE, id: string) => {
    if (tool !== "select" || e.button !== 0 || space) return;
    e.stopPropagation();
    select({ kind: "wall", id });
    const w = level.walls.find((x) => x.id === id)!;
    begin();
    drag.current = {
      t: "wall",
      id,
      grab: toPlan(e),
      n: leftNormal(wallDir(w)),
      a: w.start,
      b: w.end,
      ja: jointAt(level, w.start, 1e-3),
      jb: jointAt(level, w.end, 1e-3),
    };
    svg.current?.setPointerCapture(e.pointerId);
  };
  const grabJoint = (e: RPE, at: Pt) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    begin();
    drag.current = { t: "joint", at, ...jointAt(level, at, 1e-3) };
    svg.current?.setPointerCapture(e.pointerId);
  };
  const grabOpening = (e: RPE, wall: string, id: string) => {
    if (tool !== "select" || e.button !== 0 || space) return;
    e.stopPropagation();
    select({ kind: "opening", wall, id });
    begin();
    drag.current = { t: "opening", wall, id };
    svg.current?.setPointerCapture(e.pointerId);
  };
  const pick = (e: RPE, s: NonNullable<typeof sel>) => {
    if (tool !== "select" || e.button !== 0 || space) return;
    e.stopPropagation();
    select(s);
  };

  /* ---------- drawing ---------- */
  const px = (n: number) => n / view.k;
  const vb = `${view.x} ${view.y} ${size.w / view.k} ${size.h / view.k}`;
  const showLevelUnderlay = underlay && underlayUrl && img && (!underlay.level || underlay.level === levelId);
  const selWall = sel?.kind === "wall" ? level.walls.find((w) => w.id === sel.id) : undefined;
  const last = draft[draft.length - 1];
  const live2 = cursor && last && (tool === "wall" || tool === "room" || tool === "calibrate") ? cursor.p : null;
  const minor = d.grid * (view.k * d.grid < 6 ? (plan.units === "ft" ? 10 : 10) : 1);
  const major = plan.units === "ft" ? 10 : 5;
  const stairDraft = drag.current?.t === "stair" && cursor ? { a: drag.current.start, b: cursor.p } : null;

  const cursorClass = space || drag.current?.t === "pan" ? "is-pan" : tool === "select" ? "" : "is-draw";

  return (
    <svg
      ref={svg}
      className={`canvas ${cursorClass}`}
      width={size.w}
      height={size.h}
      viewBox={vb}
      onPointerDown={onDown}
      onPointerMove={onMove}
      onPointerUp={onUp}
      onPointerLeave={() => !drag.current && setCursor(null)}
      onDoubleClick={() => finishDraft(true)}
      onWheel={onWheel}
      role="application"
      aria-label={`Plan of ${level.name}. ${level.walls.length} walls, ${level.rooms.length} rooms.`}
    >
      <defs>
        <pattern id="grid-minor" width={minor} height={minor} patternUnits="userSpaceOnUse">
          <path d={`M${minor} 0H0V${minor}`} className="grid-line" vectorEffect="non-scaling-stroke" />
        </pattern>
        <pattern id="grid-major" width={major} height={major} patternUnits="userSpaceOnUse">
          <rect width={major} height={major} fill="url(#grid-minor)" />
          <path d={`M${major} 0H0V${major}`} className="grid-line-major" vectorEffect="non-scaling-stroke" />
        </pattern>
      </defs>
      <rect x={view.x} y={view.y} width={size.w / view.k} height={size.h / view.k} fill="url(#grid-major)" />

      {showLevelUnderlay && (
        <image
          href={underlayUrl!}
          x={underlay!.x}
          y={underlay!.y}
          width={img!.w * underlay!.scale}
          height={img!.h * underlay!.scale}
          opacity={underlay!.opacity}
          preserveAspectRatio="none"
          className="underlay"
        />
      )}

      {below && (
        <g className="ghost-level" aria-hidden="true">
          {below.walls.map((w) => (
            <path key={w.id} d={polyPath(wallQuad(w))} vectorEffect="non-scaling-stroke" />
          ))}
        </g>
      )}

      <g className="rooms">
        {level.rooms.map((r) => (
          <path
            key={r.id}
            d={polyPath(r.polygon)}
            data-tone={ROOM_TONE[r.type ?? "other"] ?? "other"}
            data-selected={sel?.kind === "room" && sel.id === r.id}
            onPointerDown={(e) => pick(e, { kind: "room", id: r.id })}
          />
        ))}
      </g>

      <g className="stairs">
        {(level.stairs ?? []).map((s) => {
          const dir = unit(sub(s.end, s.start));
          const n = mul(leftNormal(dir), s.width / 2);
          const L = dist(s.start, s.end);
          const steps =
            s.steps ?? Math.max(2, Math.round(Math.abs(s.z_end - s.z_start) / (plan.units === "ft" ? 0.58 : 0.175)));
          const treads = Array.from({ length: steps - 1 }, (_, i) => {
            const c = add(s.start, mul(dir, ((i + 1) * L) / steps));
            return `M${add(c, n).join(" ")}L${sub(c, n).join(" ")}`;
          }).join("");
          const tip = add(s.start, mul(dir, L * 0.92));
          const arrow = `M${add(s.start, mul(dir, L * 0.1)).join(" ")}L${tip.join(" ")}M${add(tip, add(mul(dir, -s.width * 0.18), mul(n, 0.35))).join(" ")}L${tip.join(" ")}L${add(tip, add(mul(dir, -s.width * 0.18), mul(n, -0.35))).join(" ")}`;
          return (
            <g
              key={s.id}
              data-selected={sel?.kind === "stair" && sel.id === s.id}
              onPointerDown={(e) => pick(e, { kind: "stair", id: s.id })}
            >
              <path
                className="stair-body"
                d={polyPath([add(s.start, n), add(s.end, n), sub(s.end, n), sub(s.start, n)])}
                vectorEffect="non-scaling-stroke"
              />
              <path className="stair-treads" d={treads} vectorEffect="non-scaling-stroke" />
              <path className="stair-arrow" d={arrow} vectorEffect="non-scaling-stroke" />
            </g>
          );
        })}
      </g>

      <g className="walls">
        {level.walls.map((w) => {
          const on = sel?.kind === "wall" && sel.id === w.id;
          return (
            <g key={w.id} data-kind={w.kind ?? "interior"} data-selected={on} onPointerDown={(e) => grabWall(e, w.id)}>
              <path className="wall-hit" d={polyPath(wallQuad(w))} />
              {solidRuns(w).map(([a, b], i) => (
                <path key={i} className="wall-solid" d={polyPath(wallQuad(w, a, b))} />
              ))}
            </g>
          );
        })}
      </g>

      <g className="openings">
        {level.walls.map((w) =>
          (w.openings ?? []).map((o) => {
            const on = sel?.kind === "opening" && sel.id === o.id;
            const hit = wallQuad(
              { ...w, thickness: Math.max(w.thickness, px(14)) },
              o.offset - o.width / 2,
              o.offset + o.width / 2,
            );
            return (
              <g key={o.id} data-type={o.type} data-selected={on} onPointerDown={(e) => grabOpening(e, w.id, o.id)}>
                {o.type === "window" ? (
                  <path className="window" d={windowLines(w, o)} vectorEffect="non-scaling-stroke" />
                ) : o.type === "door" ? (
                  <>
                    <path className="door-leaf" d={doorSymbol(w, o).leaf} vectorEffect="non-scaling-stroke" />
                    <path className="door-arc" d={doorSymbol(w, o).arc} vectorEffect="non-scaling-stroke" />
                  </>
                ) : (
                  <path
                    className="opening-gap"
                    d={polyPath(wallQuad(w, o.offset - o.width / 2, o.offset + o.width / 2))}
                    vectorEffect="non-scaling-stroke"
                  />
                )}
                <path className="opening-hit" d={polyPath(hit)} />
              </g>
            );
          }),
        )}
      </g>

      <g className="room-labels" aria-hidden="true">
        {level.rooms.map((r) => {
          const [x, y] = labelPoint(r.polygon);
          const a = area(r.polygon);
          return (
            <text key={r.id} x={x} y={y} fontSize={px(13)} textAnchor="middle">
              <tspan x={x} className="rl-name">
                {r.name}
              </tspan>
              <tspan x={x} dy={px(15)} className="rl-area">
                {fmtArea(a, plan.units)}
              </tspan>
            </text>
          );
        })}
      </g>

      {selWall && tool === "select" && (
        <g className="handles">
          <WallDimension w={selWall} k={view.k} units={plan.units} />
          {[selWall.start, selWall.end].map((p, i) => (
            <rect
              key={i}
              x={p[0] - px(6)}
              y={p[1] - px(6)}
              width={px(12)}
              height={px(12)}
              className="handle"
              onPointerDown={(e) => grabJoint(e, p)}
              vectorEffect="non-scaling-stroke"
            />
          ))}
        </g>
      )}

      {/* tool overlays */}
      {draft.length > 0 && (
        <g className={tool === "calibrate" ? "draft draft-cal" : "draft"}>
          <path d={polyPath(live2 ? [...draft, live2] : draft, false)} vectorEffect="non-scaling-stroke" />
          {draft.map((p, i) => (
            <circle
              key={i}
              cx={p[0]}
              cy={p[1]}
              r={px(i === 0 && draft.length > 1 ? 6 : 4)}
              className={i === 0 ? "draft-first" : ""}
            />
          ))}
          {live2 && last && tool !== "calibrate" && (
            <text
              x={(last[0] + live2[0]) / 2}
              y={(last[1] + live2[1]) / 2}
              dy={px(-9)}
              fontSize={px(13)}
              textAnchor="middle"
              className="draft-len"
            >
              {fmtLength(dist(last, live2), plan.units)}
            </text>
          )}
        </g>
      )}
      {stairDraft && (
        <path className="draft" d={polyPath([stairDraft.a, stairDraft.b], false)} vectorEffect="non-scaling-stroke" />
      )}
      {openingGhost && (
        <g className={openingGhost.clash ? "ghost-opening is-clash" : "ghost-opening"}>
          <path
            d={polyPath(
              wallQuad(
                { ...openingGhost.wall, thickness: openingGhost.wall.thickness + px(4) },
                openingGhost.opening.offset - openingGhost.opening.width / 2,
                openingGhost.opening.offset + openingGhost.opening.width / 2,
              ),
            )}
            vectorEffect="non-scaling-stroke"
          />
        </g>
      )}
      {cursor && tool !== "select" && tool !== "door" && tool !== "window" && (
        <g className="snap" data-kind={cursor.kind}>
          {cursor.kind === "end" || cursor.kind === "wall" ? (
            <rect
              x={cursor.p[0] - px(5)}
              y={cursor.p[1] - px(5)}
              width={px(10)}
              height={px(10)}
              vectorEffect="non-scaling-stroke"
            />
          ) : (
            <path
              d={`M${cursor.p[0] - px(7)} ${cursor.p[1]}h${px(14)}M${cursor.p[0]} ${cursor.p[1] - px(7)}v${px(14)}`}
              vectorEffect="non-scaling-stroke"
            />
          )}
        </g>
      )}
    </svg>
  );
}

function WallDimension({
  w,
  k,
  units,
}: {
  w: { start: Pt; end: Pt; thickness: number };
  k: number;
  units: Plan["units"];
}) {
  const d = unit(sub(w.end, w.start));
  const n = leftNormal(d);
  const off = w.thickness / 2 + 18 / k;
  const a = add(w.start, mul(n, off));
  const b = add(w.end, mul(n, off));
  const mid = mul(add(a, b), 0.5);
  const tick = (p: Pt) => `M${add(p, mul(n, 5 / k)).join(" ")}L${add(p, mul(n, -5 / k)).join(" ")}`;
  let ang = (Math.atan2(d[1], d[0]) * 180) / Math.PI;
  if (ang > 90 || ang < -90) ang += 180;
  return (
    <g className="dim">
      <path d={`M${a.join(" ")}L${b.join(" ")}${tick(a)}${tick(b)}`} vectorEffect="non-scaling-stroke" />
      <text
        x={mid[0]}
        y={mid[1]}
        dy={-5 / k}
        fontSize={12 / k}
        textAnchor="middle"
        transform={`rotate(${ang} ${mid[0]} ${mid[1]})`}
      >
        {fmtLength(dist(w.start, w.end), units)}
      </text>
    </g>
  );
}
