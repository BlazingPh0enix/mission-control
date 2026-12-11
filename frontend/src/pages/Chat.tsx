import { useNavigate } from "react-router";
import { useMe, useSetMe } from "../lib/auth";
import { api } from "../lib/api";

/** Placeholder chat surface — the real streaming chat lands in phase 3. */
export default function Chat() {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const setMe = useSetMe();

  async function logout() {
    await api.post("/api/auth/logout");
    setMe(null);
    navigate("/signin");
  }

  return (
    <div className="min-h-dvh bg-zinc-50 dark:bg-zinc-950">
      <header className="flex items-center justify-between border-b border-zinc-200 px-6 py-3
                         dark:border-zinc-800">
        <h1 className="text-lg font-bold">🚀 Kerbal Copilot</h1>
        <div className="flex items-center gap-3 text-sm">
          <span className="text-zinc-500 dark:text-zinc-400">
            Signed in as <strong>{me?.username}</strong>
          </span>
          <button
            onClick={logout}
            className="rounded-lg border border-zinc-300 px-3 py-1.5 transition
                       hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
          >
            Log out
          </button>
        </div>
      </header>
      <main className="grid place-items-center px-4 py-24 text-center text-zinc-500
                       dark:text-zinc-400">
        <div>
          <p className="text-lg font-medium text-zinc-700 dark:text-zinc-200">
            The chat arrives in phase 3.
          </p>
          <p className="mt-2 max-w-md">
            Accounts are live: this session is your own private space, and every future
            chat, build and profile fact will belong to it.
          </p>
        </div>
      </main>
    </div>
  );
}
