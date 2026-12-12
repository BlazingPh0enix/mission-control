import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { useSetMe } from "../lib/auth";
import { api, ApiError, type Me } from "../lib/api";
import { AuthCard, AuthInput, PrimaryButton } from "./SignIn";

export default function SignUp() {
  const navigate = useNavigate();
  const setMe = useSetMe();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [hasCredits, setHasCredits] = useState(false);
  const [wallet, setWallet] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const walletValue = wallet.trim() === "" ? null : Number(wallet);
  const walletValid = walletValue === null ||
    (Number.isFinite(walletValue) && (walletValue ?? 0) >= 0);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const me = await api.post<Me>("/api/auth/signup", {
        username: username.trim(),
        email: email.trim() || null,
        password,
        has_credits: hasCredits,
        credit_wallet: hasCredits && walletValid ? walletValue : null,
      });
      setMe(me);
      navigate("/settings");  // BYOK: new users connect their OpenRouter key first
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Create your account" subtitle="Your builds, chats and profile — private to you.">
      <form onSubmit={submit} className="space-y-3">
        <AuthInput
          placeholder="Username (letters, digits, . - _)"
          autoComplete="username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          required
        />
        <AuthInput
          type="email"
          placeholder="Email (optional)"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <AuthInput
          type="password"
          placeholder="Password (at least 8 characters)"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          minLength={8}
        />
        <fieldset className="rounded-xl border border-zinc-300 bg-zinc-100/60 p-3
                             text-sm dark:border-zinc-600 dark:bg-zinc-800/70">
          <legend className="px-1 text-xs font-semibold text-zinc-600 dark:text-zinc-300">
            OpenRouter balance
          </legend>
          <div className="space-y-2">
            <label className="flex cursor-pointer items-start gap-2 rounded-lg p-2
                              transition hover:bg-zinc-200/70 dark:hover:bg-zinc-700/60">
              <input type="radio" name="credits" checked={!hasCredits}
                     onChange={() => setHasCredits(false)}
                     className="mt-1 accent-emerald-600" />
              <span className="text-zinc-900 dark:text-zinc-100">
                <strong>No credits</strong> — free models only
                <span className="block text-xs text-zinc-500 dark:text-zinc-400">
                  Nothing is ever charged. Some free models are weaker at tool calls.
                </span>
              </span>
            </label>
            <label className="flex cursor-pointer items-start gap-2 rounded-lg p-2
                              transition hover:bg-zinc-200/70 dark:hover:bg-zinc-700/60">
              <input type="radio" name="credits" checked={hasCredits}
                     onChange={() => setHasCredits(true)}
                     className="mt-1 accent-emerald-600" />
              <span className="text-zinc-900 dark:text-zinc-100">
                <strong>I have credits</strong> — cheap, accurate models
                <span className="block text-xs text-zinc-500 dark:text-zinc-400">
                  Only a short list of low-cost models is shown; typical turns cost cents.
                </span>
              </span>
            </label>
          </div>
          {hasCredits && (
            <label className="mt-2 block px-2">
              <span className="text-xs font-medium text-zinc-600 dark:text-zinc-300">
                Wallet balance (USD, optional)
              </span>
              <input
                type="number" min={0} step="0.01" inputMode="decimal"
                value={wallet}
                onChange={(e) => setWallet(e.target.value)}
                placeholder="e.g. 10"
                className={"mt-1 w-full rounded-lg border bg-white px-3 py-2 text-sm " +
                           "outline-none focus:border-emerald-500 dark:bg-zinc-900 " +
                           (walletValid ? "border-zinc-300 dark:border-zinc-600"
                                        : "border-red-400")}
                aria-label="Wallet balance in USD"
              />
              {!walletValid && (
                <span className="mt-1 block text-xs text-red-500">
                  Enter a number of dollars (or leave it empty).
                </span>
              )}
            </label>
          )}
        </fieldset>
        {error && <p className="text-sm text-red-500">{error}</p>}
        <PrimaryButton disabled={busy}>{busy ? "Creating…" : "Create account"}</PrimaryButton>
      </form>
      <p className="mt-4 text-center text-sm text-zinc-500 dark:text-zinc-400">
        Already have an account?{" "}
        <Link to="/signin" className="font-medium text-emerald-600 hover:underline">
          Sign in
        </Link>
      </p>
    </AuthCard>
  );
}
