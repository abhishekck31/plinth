import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Copy, ExternalLink, Link2, RefreshCw, Share2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, NavLink, Navigate, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import {
  keys,
  useBuilds,
  useDeleteProject,
  usePlan,
  useProject,
  useShareSettings,
  useUpdateProject,
  useVersions,
} from "../api/hooks";
import type { Build, Manifest, PlanResponse, Project } from "../api/types";
import { Editor } from "../editor/Editor";
import { useEditor } from "../editor/store";
import { blankPlan } from "../plan/blank";
import { fmtArea } from "../plan/units";
import { PageSpinner, Spinner } from "../ui/Spinner";
import { toast } from "../ui/toasts";
import { Viewer } from "../viewer/Viewer";
import { QuoteTab } from "./Quote";

const TABS = [
  { id: "plan", label: "Plan" },
  { id: "3d", label: "3D model" },
  { id: "quote", label: "Estimate" },
  { id: "share", label: "Share" },
  { id: "project", label: "Project" },
] as const;

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const mb = (n: number) => `${(n / 1_048_576).toFixed(n > 10_485_760 ? 0 : 1)} MB`;

function BuildProgress({ b }: { b: Build | null }) {
  if (!b || (b.status !== "queued" && b.status !== "running")) return null;
  return (
    <div className="build-progress" role="status">
      <span>{b.status === "queued" ? "Waiting for a free builder" : `Building: ${b.stage ?? "starting"}`}</span>
      <progress max={1} value={b.status === "queued" ? undefined : b.progress} />
    </div>
  );
}

function PlanTab({ project, onBuilt }: { project: Project; onBuilt: () => void }) {
  const plan = usePlan(project.id, project.latest_version !== null);
  if (project.latest_version !== null && plan.isPending) return <PageSpinner />;
  if (plan.isError) return <p className="notice notice-error page-notice">{(plan.error as ApiError).message}</p>;
  const initial = plan.data?.plan ?? blankPlan(project.name, "ft");
  return (
    <Editor project={project} initialPlan={initial} initialIssues={plan.data?.version.issues ?? []} onBuilt={onBuilt} />
  );
}

function useLatestModel(projectId: string) {
  const builds = useBuilds(projectId);
  const ok = builds.data?.find((b) => b.status === "succeeded") ?? null;
  const manifest = useQuery({
    queryKey: ["manifest", ok?.id],
    queryFn: () => api<Manifest>(ok!.manifest_url!),
    enabled: !!ok?.manifest_url,
    staleTime: Infinity,
  });
  return { builds, build: ok, manifest };
}

function ModelTab({ project }: { project: Project }) {
  const { builds, build, manifest } = useLatestModel(project.id);
  const nav = useNavigate();
  const qc = useQueryClient();
  const latest = project.latest_build;
  // refresh the list when a running build finishes
  useEffect(() => {
    if (latest?.status === "succeeded" && builds.data && builds.data[0]?.id !== latest.id)
      void qc.invalidateQueries({ queryKey: keys.builds(project.id) });
  }, [latest, builds.data, qc, project.id]);
  if (builds.isPending || (build && manifest.isPending)) return <PageSpinner />;
  if (!build || !manifest.data) {
    return (
      <div className="center-page">
        <div className="empty">
          <h2>
            {latest?.status === "running" || latest?.status === "queued" ? "Building the model" : "No 3D model yet"}
          </h2>
          <p className="muted">
            {latest?.status === "failed"
              ? `The last build stopped: ${latest.error ?? "unknown error"}.`
              : latest?.status === "running" || latest?.status === "queued"
                ? "It usually takes a few seconds. This page fills in when it's ready."
                : "Draw the plan, then press Build 3D."}
          </p>
          {latest?.status === "running" || latest?.status === "queued" ? (
            <Spinner />
          ) : (
            <button className="btn btn-primary" onClick={() => nav(`/p/${project.id}/plan`)}>
              Open the plan
            </button>
          )}
        </div>
      </div>
    );
  }
  const stale = project.latest_version !== null && build.version_number < project.latest_version;
  return (
    <div className="model-tab">
      {stale && (
        <p className="notice model-stale">
          This model shows version {build.version_number}. The plan has changed since. Press Build 3D on the plan to
          update it.
        </p>
      )}
      <Viewer
        key={build.id}
        modelUrl={build.model_url!}
        manifest={manifest.data}
        actions={
          <button type="button" className="btn btn-sm btn-chalk" onClick={() => nav(`/p/${project.id}/share`)}>
            <Share2 /> <span className="hide-sm">Share</span>
          </button>
        }
      />
    </div>
  );
}

function EmbedSnippet({ url }: { url: string }) {
  const code = `<iframe src="${url}?embed=1" title="3D model" width="100%" height="560" style="border:0" allow="fullscreen" loading="lazy"></iframe>`;
  return (
    <div className="embed">
      <h3>Put it on your website</h3>
      <p className="muted">
        Paste this into a listing or project page. It shows the model with your name and no Plinth header.
      </p>
      <textarea className="input mono" readOnly rows={3} value={code} onFocus={(e) => e.target.select()} />
      <button
        type="button"
        className="btn btn-sm"
        onClick={() => navigator.clipboard.writeText(code).then(() => toast("Embed code copied"))}
      >
        <Copy /> Copy embed code
      </button>
    </div>
  );
}

function ShareTab({ project }: { project: Project }) {
  const { query, update } = useShareSettings(project.id);
  const { build } = useLatestModel(project.id);
  const s = query.data;
  const url = s?.url ? new URL(s.url, location.origin).toString() : null;
  return (
    <div className="page page-narrow">
      <section className="panel">
        <div className="panel-head">
          <h2>Share with your client</h2>
          <p className="muted">
            Anyone with the link can look around the latest 3D model of this house. They don't need an account, and they
            can't see the plan editor, other projects or earlier versions.
          </p>
        </div>
        {!build && (
          <p className="notice">Build the 3D model first. The link shows the newest model that built successfully.</p>
        )}
        <label className="check switch">
          <input
            type="checkbox"
            checked={!!s?.enabled}
            disabled={!s || update.isPending}
            onChange={(e) => update.mutate({ enabled: e.target.checked })}
          />
          Link is {s?.enabled ? "on" : "off"}
        </label>
        {s?.enabled && url && (
          <>
            <div className="share-link">
              <Link2 aria-hidden="true" />
              <input
                className="input"
                readOnly
                value={url}
                onFocus={(e) => e.target.select()}
                aria-label="Share link"
              />
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => navigator.clipboard.writeText(url).then(() => toast("Link copied"))}
              >
                <Copy /> Copy link
              </button>
              <a className="btn" href={url} target="_blank" rel="noreferrer">
                <ExternalLink /> Open
              </a>
            </div>
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => {
                if (confirm("Make a new link? The old link will stop working for anyone who has it."))
                  update.mutate({ enabled: true, rotate: true }, { onSuccess: () => toast("New link made") });
              }}
            >
              <RefreshCw /> Make a new link
            </button>
            <EmbedSnippet url={url} />
          </>
        )}
      </section>
    </div>
  );
}

function ProjectTab({ project }: { project: Project }) {
  const upd = useUpdateProject(project.id);
  const del = useDeleteProject();
  const versions = useVersions(project.id);
  const builds = useBuilds(project.id);
  const nav = useNavigate();
  const qc = useQueryClient();
  const [f, setF] = useState({
    name: project.name,
    client_name: project.client_name ?? "",
    address: project.address ?? "",
    notes: project.notes ?? "",
  });
  const openVersion = async (n: number) => {
    const r = await api<PlanResponse>(`/api/projects/${project.id}/plan?version=${n}`);
    const st = useEditor.getState();
    st.load(project.id, r.plan, r.version.issues);
    // counts as an unsaved change on top of the latest version
    useEditor.setState({ rev: 1, savedRev: 0 });
    void qc.invalidateQueries({ queryKey: keys.plan(project.id) });
    nav(`/p/${project.id}/plan`);
    toast(`Opened version ${n}. Save to make it the latest.`);
  };
  const s = project.summary;
  return (
    <div className="page page-narrow">
      <form
        className="panel"
        onSubmit={(e) => {
          e.preventDefault();
          upd.mutate(
            {
              name: f.name,
              client_name: f.client_name || null,
              address: f.address || null,
              notes: f.notes || null,
            } as never,
            { onSuccess: () => toast("Project saved") },
          );
        }}
      >
        <div className="panel-head">
          <h2>Details</h2>
          {s && (
            <p className="muted num">
              {s.levels.length} floor{s.levels.length === 1 ? "" : "s"},{" "}
              {s.levels.reduce((n, l) => n + l.rooms.length, 0)} rooms,{" "}
              {fmtArea(s.units === "ft" ? s.room_area_sqft : s.room_area_m2, s.units as "ft" | "m")} of rooms
            </p>
          )}
        </div>
        <div className="grid-2">
          <label className="field">
            <span>Project name</span>
            <input className="input" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          </label>
          <label className="field">
            <span>Client</span>
            <input
              className="input"
              value={f.client_name}
              onChange={(e) => setF({ ...f, client_name: e.target.value })}
            />
          </label>
        </div>
        <label className="field">
          <span>Site address</span>
          <input className="input" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} />
        </label>
        <label className="field">
          <span>Notes for your team</span>
          <textarea className="textarea" value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} />
        </label>
        <footer className="panel-foot">
          <button className="btn btn-primary" disabled={upd.isPending}>
            Save details
          </button>
        </footer>
      </form>

      <section className="panel">
        <div className="panel-head">
          <h2>Plan versions</h2>
          <p className="muted">Every save keeps a version. Open an old one to look at it or bring it back.</p>
        </div>
        <ul className="list">
          {(versions.data ?? []).map((v) => (
            <li key={v.number}>
              <span>
                <b className="num">Version {v.number}</b> <span className="muted">{v.message ?? ""}</span>
              </span>
              <span className="muted">
                {when(v.created_at)}
                {!v.valid && ", has problems"}
              </span>
              <button type="button" className="btn btn-sm" onClick={() => void openVersion(v.number)}>
                Open
              </button>
            </li>
          ))}
          {versions.data?.length === 0 && <li className="muted">Nothing saved yet.</li>}
        </ul>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2>Builds</h2>
        </div>
        <ul className="list">
          {(builds.data ?? []).map((b) => (
            <li key={b.id}>
              <span>
                <span className="dot" data-tone={b.status} /> <b className="num">Version {b.version_number}</b>
              </span>
              <span className="muted num">
                {b.status === "succeeded" && b.stats
                  ? `${b.stats.triangles.toLocaleString()} triangles, ${mb(b.stats.glb_bytes)}, ${b.stats.build_seconds.toFixed(1)} s`
                  : b.status === "failed"
                    ? (b.error ?? "Failed")
                    : b.status === "running"
                      ? `${Math.round(b.progress * 100)}%`
                      : "Waiting"}
              </span>
              <span className="muted">{when(b.created_at)}</span>
            </li>
          ))}
          {builds.data?.length === 0 && <li className="muted">No builds yet.</li>}
        </ul>
      </section>

      <section className="panel panel-quiet">
        <div className="row wrap">
          <button
            type="button"
            className="btn"
            onClick={() =>
              upd.mutate(
                { archived: !project.archived },
                { onSuccess: () => toast(project.archived ? "Project restored" : "Project archived") },
              )
            }
          >
            {project.archived ? "Restore project" : "Archive project"}
          </button>
          <button
            type="button"
            className="btn btn-danger"
            onClick={() => {
              if (confirm(`Delete ${project.name}? Its plans, models and share link are removed for good.`))
                del.mutate(project.id, { onSuccess: () => nav("/") });
            }}
          >
            Delete project
          </button>
        </div>
      </section>
    </div>
  );
}

export default function ProjectPage() {
  const { id = "", tab } = useParams();
  const project = useProject(id);
  const qc = useQueryClient();
  const current = useMemo(() => TABS.find((t) => t.id === tab)?.id, [tab]);
  const prevStatus = useMemo(() => ({ v: project.data?.latest_build?.status }), []); // eslint-disable-line react-hooks/exhaustive-deps

  // tell people when a build finishes, wherever they are in the project
  const status = project.data?.latest_build?.status;
  useEffect(() => {
    if (prevStatus.v && (prevStatus.v === "running" || prevStatus.v === "queued")) {
      if (status === "succeeded") {
        toast("The 3D model is ready");
        void qc.invalidateQueries({ queryKey: keys.builds(id) });
      } else if (status === "failed")
        toast(`The build stopped: ${project.data?.latest_build?.error ?? "unknown error"}`, "error");
    }
    prevStatus.v = status;
  }, [status, prevStatus, qc, id, project.data]);

  if (project.isPending) return <PageSpinner />;
  if (project.isError) {
    return (
      <div className="center-page">
        <div className="empty">
          <h2>Project not found</h2>
          <p className="muted">{(project.error as ApiError).message}</p>
          <Link className="btn" to="/">
            All projects
          </Link>
        </div>
      </div>
    );
  }
  const p = project.data;
  if (!current) return <Navigate to={`/p/${id}/${p.latest_build?.status === "succeeded" ? "3d" : "plan"}`} replace />;

  return (
    <div className="project" data-tab={current}>
      <header className="project-head">
        <Link to="/" className="btn btn-ghost btn-icon" aria-label="All projects">
          <ArrowLeft />
        </Link>
        <div className="project-title">
          <h1>{p.name}</h1>
          {p.client_name && <span className="muted">{p.client_name}</span>}
        </div>
        <nav className="tabs" aria-label="Project">
          {TABS.map((t) => (
            <NavLink key={t.id} to={`/p/${id}/${t.id}`} className="tab">
              {t.label}
            </NavLink>
          ))}
        </nav>
        <BuildProgress b={p.latest_build} />
      </header>
      <div className="project-body">
        {current === "plan" && (
          <PlanTab project={p} onBuilt={() => void qc.invalidateQueries({ queryKey: keys.project(id) })} />
        )}
        {current === "3d" && <ModelTab project={p} />}
        {current === "quote" && <QuoteTab project={p} />}
        {current === "share" && <ShareTab project={p} />}
        {current === "project" && <ProjectTab project={p} />}
      </div>
    </div>
  );
}
