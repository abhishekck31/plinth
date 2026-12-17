import { Copy, KeyRound, Trash2 } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { useBilling, useMe, useTokens, useWorkspace } from "../api/hooks";
import { toast } from "../ui/toasts";
import { RatesPanel } from "./Quote";

function Studio() {
  const me = useMe();
  const save = useWorkspace();
  const ws = me.data?.workspace;
  const [f, setF] = useState({ name: "", brand_name: "", brand_color: "#18232e", brand_contact: "" });
  useEffect(() => {
    if (ws)
      setF({
        name: ws.name,
        brand_name: ws.brand_name ?? "",
        brand_color: ws.brand_color ?? "#18232e",
        brand_contact: ws.brand_contact ?? "",
      });
  }, [ws]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate(
      {
        name: f.name,
        brand_name: f.brand_name || null,
        brand_color: f.brand_color,
        brand_contact: f.brand_contact || null,
      },
      { onSuccess: () => toast("Studio saved"), onError: (er) => toast((er as ApiError).message, "error") },
    );
  };
  return (
    <form className="panel" onSubmit={submit}>
      <div className="panel-head">
        <h2>Studio</h2>
        <p className="muted">Your name and colour appear on every model you share, so clients know who sent it.</p>
      </div>
      <div className="grid-2">
        <label className="field">
          <span>Studio name</span>
          <input className="input" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </label>
        <label className="field">
          <span>Name on share pages</span>
          <input
            className="input"
            placeholder={f.name}
            value={f.brand_name}
            onChange={(e) => setF({ ...f, brand_name: e.target.value })}
          />
        </label>
        <label className="field">
          <span>Contact line</span>
          <input
            className="input"
            placeholder="Phone or email for clients"
            value={f.brand_contact}
            onChange={(e) => setF({ ...f, brand_contact: e.target.value })}
          />
        </label>
        <label className="field">
          <span>Brand colour</span>
          <span className="color-field">
            <input
              type="color"
              value={f.brand_color}
              onChange={(e) => setF({ ...f, brand_color: e.target.value })}
              aria-label="Brand colour"
            />
            <input
              className="input num"
              value={f.brand_color}
              onChange={(e) => setF({ ...f, brand_color: e.target.value })}
              pattern="#[0-9a-fA-F]{6}"
            />
          </span>
        </label>
      </div>
      <div className="share-preview" style={{ ["--brand" as string]: f.brand_color }}>
        <span className="brand-chip" />
        <b>{f.brand_name || f.name}</b>
        <span className="muted">{f.brand_contact}</span>
      </div>
      <footer className="panel-foot">
        <button className="btn btn-primary" disabled={save.isPending}>
          Save studio
        </button>
      </footer>
    </form>
  );
}

function Tokens() {
  const { list, create, revoke } = useTokens();
  const [name, setName] = useState("");
  const [fresh, setFresh] = useState<string | null>(null);
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>API tokens</h2>
        <p className="muted">
          For scripts and the Claude skill. A token can do anything you can do in this studio, so keep it private.
        </p>
      </div>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate(name || "Token", {
            onSuccess: (t) => {
              setFresh(t.token);
              setName("");
            },
          });
        }}
      >
        <input
          className="input"
          placeholder="What it's for, like “Claude skill”"
          value={name}
          onChange={(e) => setName(e.target.value)}
          aria-label="Token name"
        />
        <button className="btn" disabled={create.isPending}>
          <KeyRound /> Create token
        </button>
      </form>
      {fresh && (
        <div className="notice notice-ok token-fresh">
          <p>Copy this token now. Plinth won't show it again.</p>
          <div className="row">
            <code className="token">{fresh}</code>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => navigator.clipboard.writeText(fresh).then(() => toast("Token copied"))}
            >
              <Copy /> Copy
            </button>
          </div>
        </div>
      )}
      {list.data?.length ? (
        <ul className="list">
          {list.data.map((t) => (
            <li key={t.id}>
              <span>
                <b>{t.name}</b> <code className="muted">{t.prefix}…</code>
              </span>
              <span className="muted">
                {t.last_used_at ? `Used ${new Date(t.last_used_at).toLocaleDateString()}` : "Never used"}
              </span>
              <button
                className="btn btn-sm btn-ghost btn-danger"
                onClick={() => revoke.mutate(t.id)}
                aria-label={`Revoke ${t.name}`}
              >
                <Trash2 /> Revoke
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">No tokens yet.</p>
      )}
    </section>
  );
}

function Usage() {
  const b = useBilling();
  if (!b.data) return null;
  const { limits, usage } = b.data;
  const meter = (used: number, max: number | null) => (max ? Math.min(1, used / max) : 0);
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Plan and usage</h2>
        <p className="muted">
          {b.data.tier_name}
          {b.data.provider === "none" && ", self-hosted with no limits"}
        </p>
      </div>
      <dl className="usage">
        <div>
          <dt>Projects</dt>
          <dd className="num">
            {usage.projects}
            {limits.projects !== null && ` of ${limits.projects}`}
          </dd>
          {limits.projects !== null && <meter min={0} max={1} value={meter(usage.projects, limits.projects)} />}
        </div>
        <div>
          <dt>Builds this month</dt>
          <dd className="num">
            {usage.builds_this_month}
            {limits.builds_per_month !== null && ` of ${limits.builds_per_month}`}
          </dd>
          {limits.builds_per_month !== null && (
            <meter min={0} max={1} value={meter(usage.builds_this_month, limits.builds_per_month)} />
          )}
        </div>
        <div>
          <dt>Your branding on share pages</dt>
          <dd>{limits.branding ? "Included" : "Not on this plan"}</dd>
        </div>
      </dl>
    </section>
  );
}

export function Settings() {
  return (
    <div className="page page-narrow">
      <header className="page-head">
        <h1>Settings</h1>
      </header>
      <Studio />
      <RatesPanel />
      <Usage />
      <Tokens />
    </div>
  );
}
