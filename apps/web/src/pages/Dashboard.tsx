import { FileUp, Plus, Search } from "lucide-react";
import { useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError } from "../api/client";
import { useCreateProject, usePlan, useProjects } from "../api/hooks";
import type { Project } from "../api/types";
import { PlanDrawing } from "../components/PlanDrawing";
import { blankPlan } from "../plan/blank";
import type { Plan, Units } from "../plan/types";
import { fmtArea } from "../plan/units";
import demo from "../samples/demo-duplex.json";
import { Dialog } from "../ui/Dialog";
import { Spinner } from "../ui/Spinner";

const ago = (iso: string) => {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
};

function Tile({ p }: { p: Project }) {
  const plan = usePlan(p.id, p.latest_version !== null);
  const b = p.latest_build;
  const status =
    b?.status === "running" || b?.status === "queued"
      ? "Building the model"
      : b?.status === "succeeded"
        ? "3D model ready"
        : b?.status === "failed"
          ? "Last build failed"
          : p.latest_version
            ? "Not built yet"
            : "Empty plan";
  return (
    <Link to={`/p/${p.id}`} className="tile">
      <div className="tile-sheet">
        {plan.data ? (
          <PlanDrawing plan={plan.data.plan} labels={false} className="tile-plan" />
        ) : (
          <span className="tile-empty">No walls yet</span>
        )}
      </div>
      <div className="tile-body">
        <h3 className="tile-name">{p.name}</h3>
        <p className="muted tile-meta">{[p.client_name, p.address].filter(Boolean).join(", ") || "No client set"}</p>
        <p className="tile-status">
          <span className="dot" data-tone={b?.status ?? "none"} />
          {status}
          <span className="muted"> · {ago(p.updated_at)}</span>
        </p>
      </div>
    </Link>
  );
}

function NewProject({ open, onClose }: { open: boolean; onClose: () => void }) {
  const create = useCreateProject();
  const nav = useNavigate();
  const file = useRef<HTMLInputElement>(null);
  const [start, setStart] = useState<"blank" | "sample" | "file">("blank");
  const [units, setUnits] = useState<Units>("ft");
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [imported, setImported] = useState<Plan | null>(null);
  const [fileErr, setFileErr] = useState<string | null>(null);

  const readFile = async (f: File) => {
    setFileErr(null);
    try {
      const data = JSON.parse(await f.text()) as Plan;
      if (!data || !Array.isArray(data.levels)) throw new Error("no levels");
      setImported(data);
      if (!name) setName(data.name ?? f.name.replace(/\.json$/i, ""));
    } catch {
      setImported(null);
      setFileErr("That file isn't a Plinth plan. Plans are JSON files with a list of levels.");
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const title = name.trim() || (start === "sample" ? "Sample duplex" : "Untitled house");
    const plan =
      start === "sample"
        ? { ...(demo as unknown as Plan), name: title }
        : start === "file"
          ? imported
          : blankPlan(title, units);
    if (!plan) return;
    create.mutate(
      { name: title, client_name: client.trim() || undefined, plan },
      { onSuccess: (p) => nav(`/p/${p.id}/${start === "blank" ? "plan" : "3d"}`) },
    );
  };

  return (
    <Dialog open={open} onClose={onClose} title="New project">
      <form onSubmit={submit}>
        <h2>New project</h2>
        <label className="field">
          <span>Project name</span>
          <input
            className="input"
            autoFocus
            placeholder="Sharma residence"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="field">
          <span>Client</span>
          <input
            className="input"
            placeholder="Optional, shown on the share page"
            value={client}
            onChange={(e) => setClient(e.target.value)}
          />
        </label>
        <fieldset className="choices">
          <legend>Start from</legend>
          <label className="choice">
            <input type="radio" name="start" checked={start === "blank"} onChange={() => setStart("blank")} />
            <span>
              <b>A blank plan</b>
              <small>Trace walls over a scan of your drawing.</small>
            </span>
          </label>
          {start === "blank" && (
            <div className="seg choice-sub" role="group" aria-label="Units">
              <button type="button" aria-pressed={units === "ft"} onClick={() => setUnits("ft")}>
                Feet
              </button>
              <button type="button" aria-pressed={units === "m"} onClick={() => setUnits("m")}>
                Metres
              </button>
            </div>
          )}
          <label className="choice">
            <input type="radio" name="start" checked={start === "sample"} onChange={() => setStart("sample")} />
            <span>
              <b>The sample duplex</b>
              <small>Two floors, ready to build, to see how it works.</small>
            </span>
          </label>
          <label className="choice">
            <input
              type="radio"
              name="start"
              checked={start === "file"}
              onChange={() => {
                setStart("file");
                file.current?.click();
              }}
            />
            <span>
              <b>A plan file</b>
              <small>
                {imported
                  ? `${imported.name}, ${imported.levels.length} level${imported.levels.length === 1 ? "" : "s"}`
                  : "A .json plan exported from Plinth or the API."}
              </small>
            </span>
          </label>
          <input
            ref={file}
            type="file"
            accept="application/json,.json"
            hidden
            onChange={(e) => e.target.files?.[0] && readFile(e.target.files[0])}
          />
          {start === "file" && (
            <button type="button" className="btn btn-sm choice-sub" onClick={() => file.current?.click()}>
              <FileUp /> Choose file
            </button>
          )}
        </fieldset>
        {fileErr && <p className="notice notice-error">{fileErr}</p>}
        {create.error && <p className="notice notice-error">{(create.error as ApiError).message}</p>}
        <footer>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={create.isPending || (start === "file" && !imported)}>
            {create.isPending ? "Creating…" : "Create project"}
          </button>
        </footer>
      </form>
    </Dialog>
  );
}

export function Dashboard() {
  const [archived, setArchived] = useState(false);
  const projects = useProjects(archived);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const list = useMemo(() => {
    const t = q.trim().toLowerCase();
    return (projects.data ?? []).filter(
      (p) => !t || `${p.name} ${p.client_name ?? ""} ${p.address ?? ""}`.toLowerCase().includes(t),
    );
  }, [projects.data, q]);
  const total = projects.data?.reduce((s, p) => s + (p.summary?.room_area_sqft ?? 0), 0) ?? 0;

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>{archived ? "Archived" : "Projects"}</h1>
          {projects.data && !archived && projects.data.length > 0 && (
            <p className="muted num">
              {projects.data.length} project{projects.data.length === 1 ? "" : "s"}
              {total > 0 && `, ${fmtArea(total, "ft")} drawn`}
            </p>
          )}
        </div>
        <div className="row">
          {(projects.data?.length ?? 0) > 3 && (
            <label className="search">
              <Search aria-hidden="true" />
              <input
                className="input"
                placeholder="Find a project"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                aria-label="Find a project"
              />
            </label>
          )}
          <button className="btn btn-ghost" onClick={() => setArchived(!archived)}>
            {archived ? "Back to projects" : "Archived"}
          </button>
          <button className="btn btn-chalk" onClick={() => setOpen(true)}>
            <Plus /> New project
          </button>
        </div>
      </header>

      {projects.isPending ? (
        <div className="center-page">
          <Spinner />
        </div>
      ) : list.length ? (
        <div className="tiles">
          {list.map((p) => (
            <Tile key={p.id} p={p} />
          ))}
        </div>
      ) : archived ? (
        <p className="muted empty-line">Nothing archived.</p>
      ) : q ? (
        <p className="muted empty-line">No project matches “{q}”.</p>
      ) : (
        <section className="empty">
          <h2>Your first house</h2>
          <p className="muted">
            Trace a floor plan, press Build, and send the client a link. They can orbit the model, look down on each
            floor and walk through the rooms on their phone.
          </p>
          <div className="row">
            <button className="btn btn-chalk" onClick={() => setOpen(true)}>
              <Plus /> New project
            </button>
          </div>
        </section>
      )}
      <NewProject open={open} onClose={() => setOpen(false)} />
    </div>
  );
}
