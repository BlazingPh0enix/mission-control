import type { ReactNode } from "react";
import { Navigate } from "react-router";
import { useMe } from "../lib/auth";

/** Signed in AND connected to an OpenRouter key (BYOK §7.11). */
export function RequireKey({ children }: { children: ReactNode }) {
  const { data: me, isLoading } = useMe();
  if (isLoading) {
    return <div className="grid min-h-dvh place-items-center text-zinc-400">Loading…</div>;
  }
  if (!me) return <Navigate to="/signin" replace />;
  if (!me.has_openrouter_key) return <Navigate to="/settings" replace />;
  return <>{children}</>;
}
