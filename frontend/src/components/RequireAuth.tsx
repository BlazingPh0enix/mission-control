import type { ReactNode } from "react";
import { Navigate } from "react-router";
import { useMe } from "../lib/auth";

export function RequireAuth({ children }: { children: ReactNode }) {
  const { data: me, isLoading } = useMe();
  if (isLoading) {
    return <div className="grid min-h-dvh place-items-center text-zinc-400">Loading…</div>;
  }
  if (!me) return <Navigate to="/signin" replace />;
  return <>{children}</>;
}
