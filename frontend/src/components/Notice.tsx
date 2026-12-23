import type { ReactNode } from "react";
import { ApiError } from "../api/client";

export function Notice({ tone, children }: { tone: "error" | "warning" | "info"; children: ReactNode }) {
  return (
    <div className={`notice ${tone}`} role={tone === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function ErrorNotice({ error }: { error: unknown }) {
  if (!error) return null;
  const known = error instanceof ApiError;
  return (
    <Notice tone="error">
      {known ? error.message : "Something went wrong. Reload the page and try again."}
      {known && error.status >= 500 && error.correlationId && <small> Reference: {error.correlationId}</small>}
    </Notice>
  );
}
