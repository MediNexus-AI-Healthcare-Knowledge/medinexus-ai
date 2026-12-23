import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import type { Role } from "./api/types";
import { AUTHORIZATIONS, CLAIMS } from "./cases";
import { Layout } from "./components/Layout";
import { AdminPage } from "./pages/AdminPage";
import { AssistantPage } from "./pages/AssistantPage";
import { CasePage } from "./pages/CasePage";
import { CasesPage } from "./pages/CasesPage";
import { DashboardPage } from "./pages/DashboardPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { HistoryPage } from "./pages/HistoryPage";
import { LoginPage } from "./pages/LoginPage";
import { MonitoringPage } from "./pages/MonitoringPage";
import "./styles.css";

function ForRoles({ roles }: { roles: Role[] }) {
  const { hasRole } = useAuth();
  if (hasRole(...roles)) return <Outlet />;
  return (
    <main className="page">
      <h1>You don't have access to this page</h1>
      <p>Your role doesn't include it. Ask an administrator if you need it.</p>
    </main>
  );
}

function App() {
  const { user, loading } = useAuth();
  if (loading) return <p className="centered">Loading…</p>;
  if (!user) return <LoginPage />;
  return (
    <Routes>
      <Route element={<Layout />}>
        {/* The key resets the page when someone else signs in. */}
        <Route path="/dashboard" element={<DashboardPage key={user.subject} />} />
        <Route path="/assistant/:conversationId?" element={<AssistantPage key={user.subject} />} />
        <Route path="/history" element={<HistoryPage key={user.subject} />} />
        <Route path="/documents" element={<DocumentsPage key={user.subject} />} />
        {[CLAIMS, AUTHORIZATIONS].map((kind) => (
          <Route key={kind.path} element={<ForRoles roles={kind.roles} />}>
            <Route path={kind.path} element={<CasesPage key={kind.path} kind={kind} />} />
            <Route path={`${kind.path}/:caseId`} element={<CasePage key={kind.path} kind={kind} />} />
          </Route>
        ))}
        <Route element={<ForRoles roles={["reviewer_admin"]} />}>
          <Route path="/admin" element={<AdminPage />} />
          <Route path="/monitoring" element={<MonitoringPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Route>
    </Routes>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
);
