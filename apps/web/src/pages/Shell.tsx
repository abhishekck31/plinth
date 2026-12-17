import { LogOut, Settings as Cog } from "lucide-react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth, useMe } from "../api/hooks";
import { Wordmark } from "../ui/Logo";

export function Shell() {
  const me = useMe();
  const { logout } = useAuth();
  const nav = useNavigate();
  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="topbar-home" aria-label="Plinth, all projects">
          <Wordmark />
        </Link>
        <nav className="topbar-nav" aria-label="Main">
          <NavLink to="/" end>
            Projects
          </NavLink>
        </nav>
        <div className="topbar-end">
          <span className="topbar-ws">{me.data?.workspace.name}</span>
          <NavLink to="/settings" className="btn btn-ghost btn-icon" aria-label="Settings" title="Settings">
            <Cog />
          </NavLink>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            aria-label="Sign out"
            title="Sign out"
            onClick={() => logout.mutate(undefined, { onSuccess: () => nav("/login") })}
          >
            <LogOut />
          </button>
        </div>
      </header>
      <main className="shell-main">
        <Outlet />
      </main>
    </div>
  );
}
