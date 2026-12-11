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
