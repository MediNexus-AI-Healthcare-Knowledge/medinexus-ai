import { NavLink, Outlet } from "react-router-dom";
import { ROLE_NAMES, type Role } from "../api/types";
import { useAuth } from "../auth";
import { AUTHORIZATIONS, CLAIMS } from "../cases";

/** Hiding a link is a convenience. The services check the role on every request. */
const PAGES: { path: string; name: string; roles?: Role[] }[] = [
  { path: "/dashboard", name: "Dashboard" },
  { path: "/assistant", name: "Assistant" },
  { path: "/history", name: "History" },
  { path: "/documents", name: "Documents" },
  { path: "/claims", name: "Claims", roles: CLAIMS.roles },
  { path: "/authorizations", name: "Prior authorization", roles: AUTHORIZATIONS.roles },
  { path: "/admin", name: "Admin", roles: ["reviewer_admin"] },
  { path: "/monitoring", name: "Monitoring", roles: ["reviewer_admin"] },
];

export function Layout() {
  const { user, signOut, hasRole } = useAuth();
  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">MediNexus AI</span>
        <nav aria-label="Main">
          {PAGES.filter((page) => !page.roles || hasRole(...page.roles)).map((page) => (
            <NavLink key={page.path} to={page.path}>
              {page.name}
            </NavLink>
          ))}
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
