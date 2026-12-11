import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { useSetMe } from "../lib/auth";
import { api, ApiError, type Me } from "../lib/api";

/** Shared shell for the sign-in / sign-up cards. */
export function AuthCard(
  { title, subtitle, children }: { title: string; subtitle: string; children: ReactNode },
) {
  return (
    <div className="grid min-h-dvh place-items-center bg-zinc-50 px-4 dark:bg-zinc-950">
      <div className="w-full max-w-sm rounded-2xl border border-zinc-200 bg-white p-8
                      shadow-sm dark:border-zinc-800 dark:bg-zinc-900">
        <div className="mb-6 text-center">
          <h1 className="text-2xl font-bold tracking-tight">🚀 Kerbal Copilot</h1>
          <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">{subtitle}</p>
        </div>
        <h2 className="mb-4 text-center text-lg font-semibold">{title}</h2>
        {children}
      </div>
    </div>
  );
}

export function AuthInput(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      {...props}
      className="w-full rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm
                 outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-500/30
                 dark:border-zinc-700 dark:bg-zinc-800"
    />
  );
}

export function PrimaryButton(props: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      {...props}
      className="w-full rounded-lg bg-emerald-600 px-3 py-2 text-sm font-semibold text-white
                 transition hover:bg-emerald-500 active:scale-[0.98]
                 disabled:cursor-not-allowed disabled:opacity-60"
    />
  );
}

export default function SignIn() {
  const navigate = useNavigate();
  const setMe = useSetMe();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const me = await api.post<Me>("/api/auth/login", { username, password });
      setMe(me);
      navigate(me.has_openrouter_key ? "/chat" : "/settings");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Sign in" subtitle="Design rockets that fit your tech tree and mods.">
      <form onSubmit={submit} className="space-y-3">
        <AuthInput
          placeholder="Username"
          autoComplete="username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          required
        />
        <AuthInput
          type="password"
          placeholder="Password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
        {error && <p className="text-sm text-red-500">{error}</p>}
        <PrimaryButton disabled={busy}>{busy ? "Signing in…" : "Sign in"}</PrimaryButton>
      </form>
      <p className="mt-4 text-center text-sm text-zinc-500 dark:text-zinc-400">
        No account yet?{" "}
        <Link to="/signup" className="font-medium text-emerald-600 hover:underline">
          Sign up
        </Link>
      </p>
    </AuthCard>
  );
}
