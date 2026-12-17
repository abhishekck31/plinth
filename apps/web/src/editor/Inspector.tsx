import { ArrowLeftRight, FileInput, FlipHorizontal2, ImagePlus, Plus, Ruler, Trash2 } from "lucide-react";
import { useRef } from "react";
import { api } from "../api/client";
import { importDrawing, uploadUnderlay } from "../api/hooks";
import { placeImported } from "../plan/imported";
import { add, area, mul, wallDir, wallLength } from "../plan/geometry";
import {
  FLOOR_FINISHES,
  PRESETS,
  ROOM_TYPES,
  type Level,
  type Opening,
  type OpeningType,
  type Plan,
  type Room,
  type StairFlight,
  type Wall,
} from "../plan/types";
import { defaults, fmtArea, scaleFor } from "../plan/units";
import { toast } from "../ui/toasts";
import { NumField, SelectField, TextField } from "./fields";
import { levelOf, newOpening, removeSelection, resyncRooms, useEditor } from "./store";

function Section({
  title,
  children,
  actions,
}: {
  title: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <section className="insp-section">
      <header>
        <h3>{title}</h3>
        {actions}
      </header>
      <div className="insp-body">{children}</div>
    </section>
  );
}

const DeleteButton = ({ label }: { label: string }) => {
  const { edit, select } = useEditor.getState();
  const sel = useEditor((s) => s.sel);
  return (
    <button
      type="button"
      className="btn btn-sm btn-ghost btn-danger"
      onClick={() => {
        edit((p, lv) => removeSelection(p, lv, sel));
        select(null);
      }}
    >
      <Trash2 /> {label}
    </button>
  );
};

/** Set a wall's length by moving its end joint, so connected walls follow. */
function setWallLength(lv: Level, w: Wall, L: number) {
  const old = w.end;
  const to = add(w.start, mul(wallDir(w), L));
  for (const x of lv.walls) {
    if (Math.hypot(x.start[0] - old[0], x.start[1] - old[1]) < 1e-3) x.start = [to[0], to[1]];
    if (Math.hypot(x.end[0] - old[0], x.end[1] - old[1]) < 1e-3) x.end = [to[0], to[1]];
  }
  for (const r of lv.rooms)
    r.polygon = r.polygon.map((q) => (Math.hypot(q[0] - old[0], q[1] - old[1]) < 1e-3 ? [to[0], to[1]] : q));
}

function WallPanel({ plan, w }: { plan: Plan; w: Wall }) {
  const { edit, select } = useEditor.getState();
  const u = plan.units;
  const L = wallLength(w);
  const ed = (fn: (w: Wall, lv: Level, p: Plan) => void) =>
    edit((p, l) => {
      const x = l.walls.find((y) => y.id === w.id);
      if (x) fn(x, l, p);
    });
  const addOpening = (type: "door" | "window") => {
    const o = newOpening(plan, type, L / 2);
    if (o.width > L - 0.05) return toast("This wall is too short for that.", "error");
    if ((w.openings ?? []).some((x) => Math.abs(x.offset - L / 2) < (x.width + o.width) / 2))
      return toast("There's already an opening in the middle of this wall. Drag it aside first.", "error");
    ed((x) => (x.openings = [...(x.openings ?? []), o]));
    select({ kind: "opening", wall: w.id, id: o.id });
  };
  return (
    <Section
      title={w.kind === "exterior" ? "Outer wall" : w.kind === "parapet" ? "Parapet" : "Inner wall"}
      actions={<DeleteButton label="Delete" />}
    >
      <div className="grid-2">
        <NumField
          label="Length"
          units={u}
          value={L}
          min={0.1}
          onCommit={(v) =>
            v &&
            ed((x, l, p) => {
              setWallLength(l, x, v);
              resyncRooms(p, l);
            })
          }
        />
        <NumField
          label="Thickness"
          units={u}
          value={w.thickness}
          min={0.01}
          onCommit={(v) => v && ed((x) => (x.thickness = v))}
        />
      </div>
      <div className="grid-2">
        <SelectField
          label="Kind"
          value={w.kind ?? "interior"}
          options={[
            { value: "exterior", label: "Outer wall" },
            { value: "interior", label: "Inner wall" },
            { value: "parapet", label: "Parapet" },
          ]}
          onChange={(v) => ed((x) => (x.kind = v))}
        />
        <NumField
          label="Height"
          units={u}
          value={w.height}
          placeholder="Floor height"
          min={0.1}
          onCommit={(v) => ed((x) => (x.height = v))}
        />
      </div>
      <div className="row">
        <button type="button" className="btn btn-sm" onClick={() => addOpening("door")}>
          <Plus /> Door
        </button>
        <button type="button" className="btn btn-sm" onClick={() => addOpening("window")}>
          <Plus /> Window
        </button>
      </div>
      {(w.openings ?? []).length > 0 && (
        <ul className="insp-list">
          {(w.openings ?? []).map((o) => (
            <li key={o.id}>
              <button type="button" onClick={() => select({ kind: "opening", wall: w.id, id: o.id })}>
                {o.type === "window"
                  ? "Window"
                  : o.type === "door"
                    ? "Door"
                    : o.type === "sliding_door"
                      ? "Sliding door"
                      : "Opening"}
                <span className="muted num">{defaultsLabel(o.width, u)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

const defaultsLabel = (v: number, u: Plan["units"]) =>
  u === "ft" ? `${Math.round(v * 12) / 12} ft wide` : `${v.toFixed(2)} m wide`;

function OpeningPanel({ plan, wallId, id }: { plan: Plan; wallId: string; id: string }) {
  const { edit, select } = useEditor.getState();
  const lv = levelOf(plan, useEditor.getState().level);
  const w = lv.walls.find((x) => x.id === wallId);
  const o = w?.openings?.find((x) => x.id === id);
  if (!w || !o) return null;
  const u = plan.units;
  const L = wallLength(w);
  const ed = (fn: (o: Opening) => void) =>
    edit((_p, l) => {
      const x = l.walls.find((y) => y.id === wallId)?.openings?.find((y) => y.id === id);
      if (x) fn(x);
    });
  const types: { value: OpeningType; label: string }[] = [
    { value: "door", label: "Door" },
    { value: "sliding_door", label: "Sliding door" },
    { value: "window", label: "Window" },
    { value: "opening", label: "Open passage" },
  ];
  const isWindow = o.type === "window";
  return (
    <Section
      title={types.find((t) => t.value === o.type)?.label ?? "Opening"}
      actions={<DeleteButton label="Delete" />}
    >
      <SelectField
        label="Type"
        value={o.type}
        options={types}
        onChange={(v) =>
          ed((x) => {
            x.type = v;
            if (v === "window") {
              x.sill ??= u === "ft" ? 3 : 0.9;
            } else x.sill = null;
          })
        }
      />
      <div className="grid-2">
        <NumField
          label="Width"
          units={u}
          value={o.width}
          min={0.2}
          max={L - 0.05}
          onCommit={(v) => v && ed((x) => (x.width = v))}
        />
        <NumField
          label="From wall start"
          units={u}
          value={o.offset - o.width / 2}
          min={0}
          max={L - o.width}
          onCommit={(v) => v !== null && ed((x) => (x.offset = v + x.width / 2))}
        />
      </div>
      {isWindow ? (
        <div className="grid-2">
          <NumField
            label="Sill height"
            units={u}
            value={o.sill}
            min={0}
            onCommit={(v) => ed((x) => (x.sill = v ?? 0))}
          />
          <NumField
            label="Head height"
            units={u}
            value={o.head}
            placeholder="Automatic"
            min={0.1}
            onCommit={(v) => ed((x) => (x.head = v))}
          />
        </div>
      ) : (
        <NumField
          label="Head height"
          units={u}
          value={o.head}
          placeholder="Automatic"
          min={0.1}
          onCommit={(v) => ed((x) => (x.head = v))}
        />
      )}
      {o.type === "door" && (
        <>
          <div className="row">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => ed((x) => (x.hinge = x.hinge === "end" ? "start" : "end"))}
            >
              <ArrowLeftRight /> Hinge side
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => ed((x) => (x.swing = x.swing === "right" ? "left" : "right"))}
            >
              <FlipHorizontal2 /> Swing side
            </button>
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={o.leaves === 2}
              onChange={(e) => ed((x) => (x.leaves = e.target.checked ? 2 : 1))}
            />
            Double door
          </label>
        </>
      )}
      <button type="button" className="btn btn-sm btn-ghost" onClick={() => select({ kind: "wall", id: wallId })}>
        Back to the wall
      </button>
    </Section>
  );
}

function RoomPanel({ plan, id }: { plan: Plan; id: string }) {
  const { edit } = useEditor.getState();
  const lv = levelOf(plan, useEditor.getState().level);
  const r = lv.rooms.find((x) => x.id === id);
  if (!r) return null;
  const ed = (fn: (r: Room) => void) =>
    edit((_p, l) => {
      const x = l.rooms.find((y) => y.id === id);
      if (x) fn(x);
    });
  return (
    <Section title="Room" actions={<DeleteButton label="Delete" />}>
      <TextField label="Name" value={r.name} onCommit={(v) => ed((x) => (x.name = v))} />
      <SelectField
        label="Used as"
        value={r.type ?? "other"}
        options={ROOM_TYPES}
        onChange={(v) => ed((x) => (x.type = v))}
      />
      <SelectField
        label="Floor"
        value={r.floor ?? "auto"}
        options={[{ value: "auto", label: "To suit the room" }, ...FLOOR_FINISHES]}
        onChange={(v) => ed((x) => (x.floor = v === "auto" ? null : v))}
      />
      <label className="check">
        <input
          type="checkbox"
          checked={r.furnish !== false}
          onChange={(e) => ed((x) => (x.furnish = e.target.checked))}
        />
        Furnish this room in 3D
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={r.ceiling !== false}
          onChange={(e) => ed((x) => (x.ceiling = e.target.checked))}
        />
        Has a ceiling
      </label>
      <p className="muted num">{fmtArea(area(r.polygon), plan.units)}</p>
    </Section>
  );
}

function StairPanel({ plan, id }: { plan: Plan; id: string }) {
  const { edit } = useEditor.getState();
  const lv = levelOf(plan, useEditor.getState().level);
  const s = (lv.stairs ?? []).find((x) => x.id === id);
  if (!s) return null;
  const u = plan.units;
  const ed = (fn: (s: StairFlight) => void) =>
    edit((_p, l) => {
      const x = (l.stairs ?? []).find((y) => y.id === id);
      if (x) fn(x);
    });
  return (
    <Section title={s.z_start === s.z_end ? "Landing" : "Stair flight"} actions={<DeleteButton label="Delete" />}>
      <div className="grid-2">
        <NumField label="Width" units={u} value={s.width} min={0.3} onCommit={(v) => v && ed((x) => (x.width = v))} />
        <NumField
          label="Steps"
          units=""
          value={s.steps}
          placeholder="Automatic"
          min={1}
          max={64}
          onCommit={(v) => ed((x) => (x.steps = v === null ? null : Math.round(v)))}
        />
      </div>
      <div className="grid-2">
        <NumField
          label="Starts at"
          units={u}
          value={s.z_start}
          hint="Above this floor"
          onCommit={(v) => v !== null && ed((x) => (x.z_start = v))}
        />
        <NumField label="Ends at" units={u} value={s.z_end} onCommit={(v) => v !== null && ed((x) => (x.z_end = v))} />
      </div>
      <button type="button" className="btn btn-sm" onClick={() => ed((x) => ([x.start, x.end] = [x.end, x.start]))}>
        <ArrowLeftRight /> Reverse direction
      </button>
    </Section>
  );
}

function LevelPanel({
  plan,
  lv,
  projectId,
  hasUnderlay,
  onUnderlayChange,
  onStartCalibrate,
}: {
  plan: Plan;
  lv: Level;
  projectId: string;
  hasUnderlay: boolean;
  onUnderlayChange: () => void;
  onStartCalibrate: () => void;
}) {
  const { edit } = useEditor.getState();
  const u = plan.units;
  const file = useRef<HTMLInputElement>(null);
  const cad = useRef<HTMLInputElement>(null);
  const onCad = async (f: File) => {
    if ((lv.walls.length || lv.rooms.length) && !confirm(`Replace the walls and rooms on ${lv.name} with the drawing?`))
      return;
    try {
      const { plan: got } = await importDrawing(f);
      const src = (got.meta?.source ?? {}) as Record<string, unknown>;
      edit((p) => {
        const x = p.levels.find((y) => y.id === lv.id);
        if (x) placeImported(got, x, p.units);
        p.meta = { ...(p.meta ?? {}), source: src };
      });
      const notes = (src.warnings as string[] | undefined) ?? [];
      toast(
        `Read ${src.walls} walls, ${src.doors} doors, ${src.windows} windows and ${src.rooms} rooms. Check them, then save.` +
          (notes.length ? ` ${notes[0]}` : ""),
      );
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };
  const edLevel = (fn: (l: Level) => void) =>
    edit((p) => {
      const x = p.levels.find((y) => y.id === lv.id);
      if (x) fn(x);
    });
  const ul = plan.meta?.underlay;
  const onFile = async (f: File) => {
    try {
      await uploadUnderlay(projectId, f);
      const k = 1 / scaleFor(u);
      edit((p) => {
        p.meta = { ...(p.meta ?? {}), underlay: { x: 0, y: 0, scale: 0.01 * k, opacity: 0.55, level: lv.id } };
      });
      onUnderlayChange();
      toast("Drawing added. Next, set its scale by measuring one known length.");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };
  return (
    <>
      <Section title="This floor">
        <TextField label="Name" value={lv.name} onCommit={(v) => edLevel((l) => (l.name = v))} />
        <div className="grid-2">
          <NumField
            label="Floor level"
            units={u}
            value={lv.elevation ?? 0}
            hint="Above ground"
            onCommit={(v) => v !== null && edLevel((l) => (l.elevation = v))}
          />
          <NumField
            label="Ceiling height"
            units={u}
            value={lv.height}
            placeholder={String(defaults(u).levelHeight)}
            min={0.5}
            onCommit={(v) => edLevel((l) => (l.height = v))}
          />
        </div>
        <p className="muted insp-counts num">
          {lv.walls.length} walls, {lv.rooms.length} rooms,{" "}
          {lv.walls.reduce((n, w) => n + (w.openings?.length ?? 0), 0)} doors and windows
        </p>
      </Section>
      <Section title="Import from CAD">
        <input
          ref={cad}
          type="file"
          accept=".dxf,.pdf,application/pdf,application/dxf,image/vnd.dxf"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) void onCad(f);
          }}
        />
        <p className="muted">Read walls, doors, windows and room names from a DXF or a PDF exported from CAD.</p>
        <button type="button" className="btn btn-sm" onClick={() => cad.current?.click()}>
          <FileInput /> Import DXF or PDF
        </button>
      </Section>
      <Section title="Drawing to trace">
        <input
          ref={file}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          hidden
          onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])}
        />
        {hasUnderlay && ul ? (
          <>
            <label className="field">
              <span>Fade</span>
              <input
                type="range"
                min={0.1}
                max={1}
                step={0.05}
                value={ul.opacity}
                onChange={(e) =>
                  useEditor
                    .getState()
                    .live((p) => p.meta?.underlay && (p.meta.underlay.opacity = Number(e.target.value)))
                }
                onPointerDown={() => useEditor.getState().begin()}
              />
            </label>
            <div className="row wrap">
              <button type="button" className="btn btn-sm" onClick={onStartCalibrate}>
                <Ruler /> Set scale
              </button>
              <button type="button" className="btn btn-sm" onClick={() => file.current?.click()}>
                Replace
              </button>
              <button
                type="button"
                className="btn btn-sm btn-ghost btn-danger"
                onClick={async () => {
                  await api(`/api/projects/${projectId}/underlay`, { method: "DELETE" });
                  edit((p) => {
                    if (p.meta) delete p.meta.underlay;
                  });
                  onUnderlayChange();
                }}
              >
                Remove
              </button>
            </div>
          </>
        ) : (
          <>
            <p className="muted">Put a photo or scan of the floor plan under the grid and trace over it.</p>
            <button type="button" className="btn btn-sm" onClick={() => file.current?.click()}>
              <ImagePlus /> Add drawing
            </button>
          </>
        )}
      </Section>
      <Section title="Whole house">
        <TextField label="Plan name" value={plan.name} onCommit={(v) => edit((p) => (p.name = v))} />
        <SelectField
          label="Look"
          value={plan.style?.preset ?? "warm-modern"}
          options={PRESETS}
          onChange={(v) => edit((p) => (p.style = { ...(p.style ?? {}), preset: v }))}
        />
        <SelectField
          label="Around the house"
          value={plan.site?.ground === false ? "none" : (plan.site?.ground_finish ?? "grass")}
          options={[
            { value: "grass", label: "Lawn" },
            { value: "paving", label: "Paving" },
            { value: "none", label: "Nothing" },
          ]}
          onChange={(v) => edit((p) => (p.site = { ...(p.site ?? {}), ground: v !== "none", ground_finish: v }))}
        />
        <p className="muted">Measured in {u === "ft" ? "feet" : "metres"}.</p>
      </Section>
    </>
  );
}

export function Inspector(props: {
  projectId: string;
  hasUnderlay: boolean;
  onUnderlayChange: () => void;
  onStartCalibrate: () => void;
}) {
  const plan = useEditor((s) => s.plan);
  const sel = useEditor((s) => s.sel);
  const levelId = useEditor((s) => s.level);
  const lv = levelOf(plan, levelId);
  if (!lv) return null;
  if (sel?.kind === "wall") {
    const w = lv.walls.find((x) => x.id === sel.id);
    if (w) return <WallPanel plan={plan} w={w} />;
  }
  if (sel?.kind === "opening") return <OpeningPanel plan={plan} wallId={sel.wall} id={sel.id} />;
  if (sel?.kind === "room") return <RoomPanel plan={plan} id={sel.id} />;
  if (sel?.kind === "stair") return <StairPanel plan={plan} id={sel.id} />;
  return <LevelPanel plan={plan} lv={lv} {...props} />;
}
