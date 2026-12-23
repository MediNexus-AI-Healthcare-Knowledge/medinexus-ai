import { NavLink, Outlet } from "react-router-dom";
import { ROLE_NAMES } from "../api/types";
import { useAuth } from "../auth";

export function Layout() {
  const { user, signOut } = useAuth();
  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">MediNexus AI</span>
        <nav aria-label="Main">
          <NavLink to="/assistant">Assistant</NavLink>
          <NavLink to="/documents">Documents</NavLink>
        </nav>
        <div className="account">
          <span className="account-name">
            {user?.display_name}
            <small>{user?.roles.map((role) => ROLE_NAMES[role]).join(", ")}</small>
          </span>
          <button type="button" className="quiet" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>
      <Outlet />
    </div>
  );
}
