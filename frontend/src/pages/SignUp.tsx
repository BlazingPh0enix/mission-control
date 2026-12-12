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
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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
        <fieldset className="rounded-xl border border-zinc-200 p-3 text-sm
                             dark:border-zinc-700">
          <legend className="px-1 text-xs font-medium text-zinc-500">
            OpenRouter balance
          </legend>
          <div className="space-y-2">
            <label className="flex items-start gap-2">
              <input type="radio" name="credits" checked={!hasCredits}
                     onChange={() => setHasCredits(false)}
                     className="mt-1 accent-emerald-600" />
              <span>
                <strong>No credits</strong> — free models only
                <span className="block text-xs text-zinc-500">
                  Nothing is ever charged. Some free models are weaker at tool calls.
                </span>
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input type="radio" name="credits" checked={hasCredits}
                     onChange={() => setHasCredits(true)}
                     className="mt-1 accent-emerald-600" />
              <span>
                <strong>I have credits</strong> — cheap, accurate models
                <span className="block text-xs text-zinc-500">
                  Only a short list of low-cost models is shown; typical turns cost cents.
                </span>
              </span>
            </label>
          </div>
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
