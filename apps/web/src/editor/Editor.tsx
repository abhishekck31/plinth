import {
  Box,
  DoorOpen,
  Footprints,
  Maximize,
  MousePointer2,
  PenLine,
  Redo2,
  Save,
  Spline,
  SquareDashed,
  Trash2,
  Undo2,
  AppWindow,
  Plus,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ApiError } from "../api/client";
import { useSavePlan, useStartBuild } from "../api/hooks";
import type { Issue, Project } from "../api/types";
import { dist } from "../plan/geometry";
import type { Plan, Pt } from "../plan/types";
import { fmtLength } from "../plan/units";
import { Dialog } from "../ui/Dialog";
import { toast } from "../ui/toasts";
import { EditorCanvas } from "./Canvas";
import { Inspector } from "./Inspector";
import { addLevel } from "./levels";
import { findById, levelOf, removeSelection, useEditor, type Tool } from "./store";

const TOOLS: { id: Tool; label: string; key: string; icon: ReactNode; help: string }[] = [
  {
    id: "select",
    label: "Select",
    key: "V",
    icon: <MousePointer2 />,
    help: "Click to pick. Drag a wall to move it, drag its end squares to reshape. Alt-drag or Space-drag to pan.",
  },
  {
    id: "wall",
    label: "Walls",
    key: "W",
    icon: <PenLine />,
    help: "Click to place corners. Click the first corner, double-click or press Enter to finish. Hold Shift to draw at any angle.",
  },
  {
    id: "room",
    label: "Room",
    key: "R",
    icon: <SquareDashed />,
    help: "Rooms appear by themselves when walls enclose them. Draw one here for open areas like a balcony.",
  },
  {
    id: "door",
    label: "Door",
    key: "D",
    icon: <DoorOpen />,
    help: "Click on a wall to add a door. Drag it along the wall afterwards with Select.",
  },
  { id: "window", label: "Window", key: "N", icon: <AppWindow />, help: "Click on a wall to add a window." },
  {
    id: "stair",
    label: "Stair",
    key: "S",
    icon: <Footprints />,
    help: "Drag from the bottom step to the top step. It climbs to the floor above.",
  },
];

function LevelRail({ plan }: { plan: Plan }) {
  const level = useEditor((s) => s.level);
  const { setLevel, edit } = useEditor.getState();
  const [adding, setAdding] = useState(false);
  const sorted = [...plan.levels].sort((a, b) => (b.elevation ?? 0) - (a.elevation ?? 0));
  const u = plan.units;
  return (
    <nav className="rail" aria-label="Floors">
      <div className="stack stack-rail">
        {sorted.map((l) => (
          <button
            key={l.id}
            type="button"
            className="stack-level"
            data-state={l.id === level ? "on" : "below"}
            aria-pressed={l.id === level}
            onClick={() => setLevel(l.id)}
          >
            <span className="stack-slab" aria-hidden="true" />
            <span className="stack-name">{l.name}</span>
            <span className="stack-elev num">{fmtLength(l.elevation ?? 0, u)}</span>
          </button>
        ))}
        <span className="stack-ground" aria-hidden="true" />
      </div>
      {adding ? (
        <div className="rail-add">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              addLevel(plan, true);
              setAdding(false);
            }}
          >
            Copy outer walls up
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              addLevel(plan, false);
              setAdding(false);
            }}
          >
            Empty floor
          </button>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAdding(false)}>
            Cancel
          </button>
        </div>
      ) : (
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAdding(true)}>
          <Plus /> Add floor
        </button>
      )}
      {plan.levels.length > 1 && (
        <button
          type="button"
          className="btn btn-sm btn-ghost btn-danger"
          onClick={() => {
            const lv = levelOf(plan, level);
            if (!confirm(`Delete ${lv.name} and everything on it?`)) return;
            edit((p) => (p.levels = p.levels.filter((x) => x.id !== lv.id)));
            setLevel(useEditor.getState().plan.levels[0]?.id ?? "");
          }}
        >
          <Trash2 /> Delete this floor
        </button>
      )}
    </nav>
  );
}

function Issues({ issues }: { issues: Issue[] }) {
  const plan = useEditor((s) => s.plan);
  if (!issues.length) return null;
  const errors = issues.filter((i) => i.severity === "error");
  return (
    <section className="issues" aria-label="Problems in the plan">
      <h3>
        {errors.length
          ? `${errors.length} thing${errors.length === 1 ? "" : "s"} to fix before building`
          : `${issues.length} note${issues.length === 1 ? "" : "s"}`}
      </h3>
      <ul>
        {issues.slice(0, 30).map((i, n) => (
          <li key={n} data-severity={i.severity}>
            <button
              type="button"
              disabled={!i.element_id}
              onClick={() => {
                const hit = i.element_id ? findById(plan, i.element_id) : null;
                if (hit) {
                  useEditor.getState().setLevel(hit.level);
                  useEditor.getState().setTool("select");
                  useEditor.getState().select(hit.sel);
                }
              }}
            >
              {i.message}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Calibrate({ a, b, onClose, onUnderlay }: { a: Pt; b: Pt; onClose: () => void; onUnderlay: () => void }) {
  const plan = useEditor((s) => s.plan);
  const [val, setVal] = useState("");
  const measured = dist(a, b);
  return (
    <Dialog open onClose={onClose} title="Set the drawing's scale">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const real = Number(val);
          const ul = plan.meta?.underlay;
          if (!ul || !(real > 0) || measured <= 0) return;
          const f = real / measured;
          useEditor.getState().edit((p) => {
            const u = p.meta!.underlay!;
            u.x = a[0] - (a[0] - u.x) * f;
            u.y = a[1] - (a[1] - u.y) * f;
            u.scale = u.scale * f;
          });
          useEditor.getState().setTool("select");
          onUnderlay();
          onClose();
          setTimeout(() => window.dispatchEvent(new Event("plinth:fit")), 0);
        }}
      >
        <h2>How long is that line really?</h2>
        <p className="muted">
          You measured {fmtLength(measured, plan.units)} on the drawing. Type the length written on the plan, and the
          drawing will be resized to match.
        </p>
        <label className="field">
          <span>Real length in {plan.units === "ft" ? "feet" : "metres"}</span>
          <input
            className="input num"
            autoFocus
            inputMode="decimal"
            value={val}
            onChange={(e) => setVal(e.target.value)}
          />
        </label>
        <footer>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={!(Number(val) > 0)}>
            Set scale
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

export function Editor({
  project,
  initialPlan,
  initialIssues,
  onBuilt,
}: {
  project: Project;
  initialPlan: Plan;
  initialIssues: Issue[];
  onBuilt: () => void;
}) {
  const plan = useEditor((s) => s.plan);
  const tool = useEditor((s) => s.tool);
  const wallKind = useEditor((s) => s.wallKind);
  const issues = useEditor((s) => s.issues);
  const dirty = useEditor((s) => s.rev !== s.savedRev);
  const canUndo = useEditor((s) => s.past.length > 0);
  const canRedo = useEditor((s) => s.future.length > 0);
  const loadedFor = useEditor((s) => s.projectId);
  const save = useSavePlan(project.id);
  const build = useStartBuild(project.id);
  const [cal, setCal] = useState<{ a: Pt; b: Pt } | null>(null);
  const [ulRev, setUlRev] = useState(0);
  const [hasUl, setHasUl] = useState(project.has_underlay);

  useEffect(() => {
    if (loadedFor !== project.id) useEditor.getState().load(project.id, structuredClone(initialPlan), initialIssues);
  }, [project.id, initialPlan, initialIssues, loadedFor]);

  const doSave = useCallback(async () => {
    const st = useEditor.getState();
    try {
      const r = await save.mutateAsync({ plan: st.plan });
      useEditor.getState().markSaved(r.version.issues);
      const errs = r.version.issues.filter((i) => i.severity === "error").length;
      toast(
        errs
          ? `Saved as version ${r.version.number}, with ${errs} thing${errs === 1 ? "" : "s"} to fix`
          : `Saved as version ${r.version.number}`,
        errs ? "error" : "info",
      );
      return r;
    } catch (e) {
      toast((e as ApiError).message, "error");
      return null;
    }
  }, [save]);

  const doBuild = async () => {
    let ok = true;
    if (useEditor.getState().rev !== useEditor.getState().savedRev || !project.latest_version) {
      const r = await doSave();
      ok = !!r && r.version.valid;
    } else ok = !useEditor.getState().issues.some((i) => i.severity === "error");
    if (!ok) return toast("Fix the problems listed on the right, then build again.", "error");
    build.mutate(
      {},
      {
        onSuccess: () => {
          toast("Building the 3D model");
          onBuilt();
        },
        onError: (e) => toast((e as ApiError).message, "error"),
      },
    );
  };

  // keyboard shortcuts
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t instanceof HTMLInputElement || t instanceof HTMLTextAreaElement || t instanceof HTMLSelectElement) return;
      const mod = e.ctrlKey || e.metaKey;
      const st = useEditor.getState();
      if (mod && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void doSave();
      } else if (mod && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) st.redo();
        else st.undo();
      } else if (mod && e.key.toLowerCase() === "y") {
        e.preventDefault();
        st.redo();
      } else if ((e.key === "Delete" || e.key === "Backspace") && st.sel) {
        e.preventDefault();
        st.edit((p, lv) => removeSelection(p, lv, st.sel));
        st.select(null);
      } else if (!mod && !e.altKey) {
        const tl = TOOLS.find((x) => x.key.toLowerCase() === e.key.toLowerCase());
        if (tl) st.setTool(tl.id);
        else if (e.key === "Escape" && st.tool === "select") st.select(null);
        else if (e.key.toLowerCase() === "f") window.dispatchEvent(new Event("plinth:fit"));
      }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [doSave]);

  // warn before leaving with unsaved changes
  useEffect(() => {
    const on = (e: BeforeUnloadEvent) => {
      if (useEditor.getState().rev !== useEditor.getState().savedRev) e.preventDefault();
    };
    window.addEventListener("beforeunload", on);
    return () => window.removeEventListener("beforeunload", on);
  }, []);

  const underlayUrl = useMemo(
    () => (hasUl ? `/api/projects/${project.id}/underlay?v=${ulRev}` : null),
    [hasUl, project.id, ulRev],
  );
  const active = TOOLS.find((t) => t.id === tool);
  const busyBuild =
    build.isPending || project.latest_build?.status === "queued" || project.latest_build?.status === "running";
  if (loadedFor !== project.id || !plan.levels.length) return null;

  return (
    <div className="editor">
      <div className="editor-bar">
        <div className="seg tools" role="toolbar" aria-label="Drawing tools">
          {TOOLS.map((t) => (
            <button
              key={t.id}
              type="button"
              aria-pressed={tool === t.id}
              onClick={() => useEditor.getState().setTool(t.id)}
              title={`${t.label} (${t.key})`}
            >
              {t.icon}
              <span className="hide-md">{t.label}</span>
            </button>
          ))}
        </div>
        {tool === "wall" && (
          <div className="seg" role="group" aria-label="Wall kind">
            <button
              type="button"
              aria-pressed={wallKind === "exterior"}
              onClick={() => useEditor.getState().setWallKind("exterior")}
            >
              Outer
            </button>
            <button
              type="button"
              aria-pressed={wallKind === "interior"}
              onClick={() => useEditor.getState().setWallKind("interior")}
            >
              Inner
            </button>
          </div>
        )}
        <div className="row tight">
          <button
            type="button"
            className="btn btn-sm btn-ghost btn-icon"
            disabled={!canUndo}
            onClick={() => useEditor.getState().undo()}
            aria-label="Undo"
            title="Undo (Ctrl+Z)"
          >
            <Undo2 />
          </button>
          <button
            type="button"
            className="btn btn-sm btn-ghost btn-icon"
            disabled={!canRedo}
            onClick={() => useEditor.getState().redo()}
            aria-label="Redo"
            title="Redo (Ctrl+Shift+Z)"
          >
            <Redo2 />
          </button>
          <button
            type="button"
            className="btn btn-sm btn-ghost btn-icon"
            onClick={() => window.dispatchEvent(new Event("plinth:fit"))}
            aria-label="Fit to screen"
            title="Fit to screen (F)"
          >
            <Maximize />
          </button>
        </div>
        <div className="editor-bar-end">
          <span className="save-state muted">
            {save.isPending
              ? "Saving…"
              : dirty
                ? "Unsaved changes"
                : project.latest_version
                  ? `Version ${project.latest_version}`
                  : "Not saved yet"}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void doSave()}
            disabled={save.isPending || (!dirty && !!project.latest_version)}
          >
            <Save /> Save
          </button>
          <button type="button" className="btn btn-sm btn-chalk" onClick={() => void doBuild()} disabled={busyBuild}>
            <Box /> {busyBuild ? "Building…" : "Build 3D"}
          </button>
        </div>
      </div>
      <div className="editor-body">
        <LevelRail plan={plan} />
        <div className="canvas-wrap">
          <EditorCanvas underlayUrl={underlayUrl} onCalibrate={(a, b) => setCal({ a, b })} />
          {active && <p className="canvas-help">{active.help}</p>}
          {tool === "calibrate" && (
            <p className="canvas-help">
              <Spline aria-hidden="true" /> Click both ends of a length you know on the drawing, like a dimensioned
              wall.
            </p>
          )}
          {!levelOf(plan, useEditor.getState().level).walls.length && tool === "select" && (
            <div className="canvas-empty">
              <p>
                <b>Start with the outside walls.</b> Pick <PenLine aria-hidden="true" className="inline-icon" /> Walls,
                or press W, and click around the house.
              </p>
            </div>
          )}
        </div>
        <aside className="inspector" aria-label="Details">
          <Inspector
            projectId={project.id}
            hasUnderlay={hasUl}
            onUnderlayChange={() => {
              setHasUl(!!useEditor.getState().plan.meta?.underlay);
              setUlRev((n) => n + 1);
            }}
            onStartCalibrate={() => useEditor.getState().setTool("calibrate")}
          />
          <Issues issues={issues} />
        </aside>
      </div>
      {cal && <Calibrate a={cal.a} b={cal.b} onClose={() => setCal(null)} onUnderlay={() => setUlRev((n) => n + 1)} />}
    </div>
  );
}
