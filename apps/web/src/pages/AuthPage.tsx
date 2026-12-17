import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { useAuth, useMe } from "../api/hooks";
import { PlanDrawing } from "../components/PlanDrawing";
import type { Plan } from "../plan/types";
import demo from "../samples/demo-duplex.json";
import { Wordmark } from "../ui/Logo";

const sample = demo as unknown as Plan;

export function AuthPage({ mode }: { mode: "login" | "signup" }) {
  const me = useMe();
  const { login, signup } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next") || "/";
  const [form, setForm] = useState({ email: "", password: "", name: "", workspace: "" });
  const busy = login.isPending || signup.isPending;
  const err = (mode === "login" ? login.error : signup.error) as ApiError | null;

  if (me.data) return <Navigate to={next} replace />;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const done = { onSuccess: () => nav(next.startsWith("/") ? next : "/", { replace: true }) };
    if (mode === "login") login.mutate({ email: form.email, password: form.password }, done);
    else
      signup.mutate(
        { email: form.email, password: form.password, name: form.name, workspace: form.workspace || undefined },
        done,
      );
  };
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  return (
    <div className="auth">
      <section className="auth-form">
        <Wordmark />
        <form onSubmit={submit} className="auth-card" noValidate>
          <h1>{mode === "login" ? "Sign in" : "Create your studio"}</h1>
          <p className="muted">
            {mode === "login"
              ? "Pick up where you left off."
              : "Draw a plan once, send your client a 3D model they can walk through in the browser."}
          </p>
          {mode === "signup" && (
            <div className="grid-2">
              <label className="field">
                <span>Your name</span>
                <input className="input" autoComplete="name" required value={form.name} onChange={set("name")} />
              </label>
              <label className="field">
                <span>Studio name</span>
                <input
                  className="input"
                  autoComplete="organization"
                  placeholder="Optional"
                  value={form.workspace}
                  onChange={set("workspace")}
                />
              </label>
            </div>
          )}
          <label className="field">
            <span>Email</span>
            <input
              className="input"
              type="email"
              autoComplete="email"
              required
              value={form.email}
              onChange={set("email")}
            />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              className="input"
              type="password"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              minLength={mode === "signup" ? 10 : undefined}
              required
              value={form.password}
              onChange={set("password")}
            />
            {mode === "signup" && <small>At least 10 characters.</small>}
          </label>
          {err && <p className="notice notice-error">{err.message}</p>}
          <button className="btn btn-primary btn-block" disabled={busy}>
            {busy ? "One moment…" : mode === "login" ? "Sign in" : "Create studio"}
          </button>
          <p className="muted auth-switch">
            {mode === "login" ? (
              <>
                New to Plinth? <Link to="/signup">Create a studio</Link>
              </>
            ) : (
              <>
                Already have a studio? <Link to="/login">Sign in</Link>
              </>
            )}
          </p>
        </form>
      </section>
      <aside className="auth-sheet" aria-hidden="true">
        <div className="sheet-frame">
          <PlanDrawing plan={sample} levelId={sample.levels[0]?.id} className="auth-plan" />
          <div className="titleblock">
            <span className="tb-name">{sample.name}</span>
            <span>Ground floor</span>
            <span className="num">Scale to fit</span>
          </div>
        </div>
      </aside>
    </div>
  );
}
