import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe, useSetMe } from "../lib/auth";
import { api, type ChatSummary } from "../lib/api";
import BuildPanel from "./BuildPanel";
import ThemeToggle from "./ThemeToggle";

/** App shell: chat sidebar on the left, the active conversation on the right. */
export default function ChatLayout() {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const setMe = useSetMe();
  const qc = useQueryClient();
  const [renaming, setRenaming] = useState<number | null>(null);
  const [title, setTitle] = useState("");

  const { data: chats } = useQuery({
    queryKey: ["chats"],
    queryFn: () => api.get<ChatSummary[]>("/api/chats"),
  });

  const invalidate = () => void qc.invalidateQueries({ queryKey: ["chats"] });

  const newChat = useMutation({
    mutationFn: () => api.post<ChatSummary>("/api/chats"),
    onSuccess: (chat) => {
      invalidate();
      navigate(`/chat/${chat.id}`);
    },
  });

  const deleteChat = useMutation({
    mutationFn: (id: number) => api.delete(`/api/chats/${id}`),
    onSuccess: () => {
      invalidate();
      navigate("/chat");
    },
  });

  const renameChat = useMutation({
    mutationFn: ({ id, title }: { id: number; title: string }) =>
      api.patch(`/api/chats/${id}`, { title }),
    onSuccess: invalidate,
  });

  async function logout() {
    await api.post("/api/auth/logout");
    setMe(null);
    navigate("/signin");
  }

  return (
    <div className="flex h-dvh bg-zinc-50 text-zinc-900 dark:bg-zinc-950 dark:text-zinc-100">
      <aside
        className="flex w-72 shrink-0 flex-col border-r border-zinc-200 dark:border-zinc-800"
      >
        <div className="p-3">
          <button
            onClick={() => newChat.mutate()}
            disabled={newChat.isPending}
            className="w-full rounded-lg bg-emerald-600 px-3 py-2 text-sm font-semibold
                       text-white transition hover:bg-emerald-500 active:scale-[0.98]
                       disabled:cursor-not-allowed disabled:opacity-60"
          >
            {newChat.isPending ? "Creating…" : "+ New design"}
          </button>
        </div>
        <nav className="flex-1 overflow-y-auto px-2">
          {chats?.length === 0 && (
            <p className="px-3 py-2 text-xs text-zinc-400">No chats yet.</p>
          )}
          {chats?.map((chat) => (
            <div key={chat.id} className="group relative flex items-center">
              {renaming === chat.id ? (
                <input
                  autoFocus
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && title.trim()) {
                      renameChat.mutate({ id: chat.id, title: title.trim() });
                      setRenaming(null);
                    }
                    if (e.key === "Escape") setRenaming(null);
                  }}
                  onBlur={() => setRenaming(null)}
                  className="w-full rounded-lg border border-emerald-500 px-3 py-2 text-sm
                             outline-none dark:bg-zinc-900"
                />
              ) : (
                <NavLink
                  to={`/chat/${chat.id}`}
                  className={({ isActive }) =>
                    "flex-1 truncate rounded-lg px-3 py-2 text-sm " +
                    (isActive
                      ? "bg-zinc-200/70 font-medium dark:bg-zinc-800"
                      : "hover:bg-zinc-100 dark:hover:bg-zinc-800/60")
                  }
                >
                  {chat.title}
                  {chat.message_count > 0 && (
                    <span className="ml-2 text-xs text-zinc-400">{chat.message_count}</span>
                  )}
                </NavLink>
              )}
              {renaming !== chat.id && (
                <span className="absolute right-2 hidden group-hover:flex">
                  <button
                    title="Rename"
                    className="px-1 text-xs text-zinc-400 hover:text-zinc-600"
                    onClick={() => {
                      setRenaming(chat.id);
                      setTitle(chat.title);
                    }}
                  >
                    ✎
                  </button>
                  <button
                    title="Delete"
                    className="px-1 text-xs text-zinc-400 hover:text-red-500"
                    onClick={() => deleteChat.mutate(chat.id)}
                  >
                    ✕
                  </button>
                </span>
              )}
            </div>
          ))}
        </nav>
        <footer
          className="flex items-center justify-between gap-2 border-t border-zinc-200 p-3
                     text-sm dark:border-zinc-800"
        >
          <span className="truncate text-zinc-500 dark:text-zinc-400">
            {me?.username}
          </span>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Link
              to="/settings"
              className="rounded-lg border border-zinc-300 px-2 py-1 text-xs
                         hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
              title="Connect your OpenRouter key"
            >
              🔑 Keys
            </Link>
            <button
              onClick={logout}
              className="rounded-lg border border-zinc-300 px-2 py-1 text-xs
                         hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
            >
              Log out
            </button>
          </div>
        </footer>
      </aside>
      <main className="min-w-0 flex-1">
        <Outlet />
      </main>
      <BuildPanel />
    </div>
  );
}
