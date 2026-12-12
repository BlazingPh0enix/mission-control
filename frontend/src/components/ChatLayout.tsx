import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe, useSetMe } from "../lib/auth";
import { api, type ChatSummary } from "../lib/api";
import BuildPanel from "./BuildPanel";
import ThemeToggle from "./ThemeToggle";

/** Relative timestamp for the sidebar ("2h", "3d") — updated_at is ISO text. */
function relativeTime(iso: string | null): string {
  if (!iso) return "";
  const then = Date.parse(iso.includes("T") ? iso : `${iso.replace(" ", "T")}Z`);
  if (!Number.isFinite(then)) return "";
  const minutes = Math.round((Date.now() - then) / 60000);
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.round(hours / 24);
  return days < 30 ? `${days}d` : `${Math.round(days / 30)}mo`;
}

/**
 * App shell. Three columns on wide screens (≥ xl); on smaller screens the
 * sidebar is a slide-over drawer and the build panel is a right sheet.
 */
export default function ChatLayout() {
  const { data: me } = useMe();
  const navigate = useNavigate();
  const setMe = useSetMe();
  const qc = useQueryClient();
  const [renaming, setRenaming] = useState<number | null>(null);
  const [title, setTitle] = useState("");
  const [confirming, setConfirming] = useState<number | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);

  const { data: chats } = useQuery({
    queryKey: ["chats"],
    queryFn: () => api.get<ChatSummary[]>("/api/chats"),
  });

  const invalidate = () => void qc.invalidateQueries({ queryKey: ["chats"] });

  const newChat = useMutation({
    mutationFn: () => api.post<ChatSummary>("/api/chats"),
    onSuccess: (chat) => {
      invalidate();
      setSidebarOpen(false);
      navigate(`/chat/${chat.id}`);
    },
  });

  const deleteChat = useMutation({
    mutationFn: (id: number) => api.delete(`/api/chats/${id}`),
    onSuccess: (_data, id) => {
      invalidate();
      setConfirming(null);
      // Only leave the conversation you were reading if you deleted it.
      const active = Number(window.location.pathname.split("/").pop());
      if (active === id) navigate("/chat");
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

  // Close the mobile drawers when the route changes.
  const location = useLocation();
  useEffect(() => {
    setSidebarOpen(false);
    setPanelOpen(false);
  }, [location.pathname]);

  return (
    <div className="relative flex h-dvh overflow-hidden bg-zinc-50 text-zinc-900
                    dark:bg-zinc-950 dark:text-zinc-100">
      {/* mobile scrim */}
      {(sidebarOpen || panelOpen) && (
        <div
          onClick={() => { setSidebarOpen(false); setPanelOpen(false); }}
          className="fixed inset-0 z-30 bg-black/40 lg:hidden"
          aria-hidden
        />
      )}

      <aside
        aria-label="Conversations"
        className={
          "fixed inset-y-0 left-0 z-40 flex w-72 shrink-0 flex-col border-r bg-zinc-50 " +
          "border-zinc-200 transition-transform dark:border-zinc-800 dark:bg-zinc-950 " +
          "lg:static lg:z-auto lg:translate-x-0 " +
          (sidebarOpen ? "translate-x-0" : "-translate-x-full")
        }
      >
        <div className="flex items-center justify-between p-3">
          <span className="text-sm font-bold">🚀 Kerbal Copilot</span>
          <button
            onClick={() => setSidebarOpen(false)}
            className="rounded-lg p-1.5 text-zinc-500 hover:bg-zinc-100 lg:hidden
                       dark:hover:bg-zinc-800"
            aria-label="Close conversations"
          >
            ✕
          </button>
        </div>
        <div className="px-3 pb-3">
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
          {chats?.map((chat) => {
            const active = Number(location.pathname.split("/").pop()) === chat.id;
            return (
            <div key={chat.id} className="group relative flex items-center">
              {renaming === chat.id ? (
                <input
                  autoFocus
                  value={title}
                  aria-label="Chat title"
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
                    "min-w-0 flex-1 rounded-lg px-3 py-2 text-sm " +
                    (isActive
                      ? "bg-zinc-200/70 font-medium dark:bg-zinc-800"
                      : "hover:bg-zinc-100 dark:hover:bg-zinc-800/60")
                  }
                >
                  <span className="block truncate">{chat.title}</span>
                  <span className="mt-0.5 flex gap-2 text-[11px] font-normal text-zinc-400">
                    {chat.message_count > 0 && (
                      <span>{chat.message_count} {chat.message_count === 1 ? "msg" : "msgs"}</span>
                    )}
                    {relativeTime(chat.updated_at) && <span>· {relativeTime(chat.updated_at)}</span>}
                  </span>
                </NavLink>
              )}
              {renaming !== chat.id && confirming !== chat.id && (
                <span className={"absolute right-2 flex gap-0.5 transition " +
                                 (active ? "opacity-100" : "opacity-0 group-hover:opacity-100") +
                                 " focus-within:opacity-100"}>
                  <button
                    title="Rename"
                    aria-label={`Rename ${chat.title}`}
                    className="rounded px-1.5 py-1 text-xs text-zinc-400 hover:text-zinc-700
                               focus-visible:ring-2 focus-visible:ring-emerald-500
                               dark:hover:text-zinc-200"
                    onClick={() => { setRenaming(chat.id); setTitle(chat.title); }}
                  >
                    ✎
                  </button>
                  <button
                    title="Delete"
                    aria-label={`Delete ${chat.title}`}
                    className="rounded px-1.5 py-1 text-xs text-zinc-400 hover:text-red-500
                               focus-visible:ring-2 focus-visible:ring-red-400"
                    onClick={() => setConfirming(chat.id)}
                  >
                    ✕
                  </button>
                </span>
              )}
              {confirming === chat.id && (
                <span className="absolute right-1 flex items-center gap-1 rounded-lg
                                 border border-red-300 bg-white px-1.5 py-1 text-[11px]
                                 shadow-sm dark:border-red-800 dark:bg-zinc-900">
                  Delete?
                  <button
                    onClick={() => deleteChat.mutate(chat.id)}
                    className="rounded bg-red-600 px-1.5 py-0.5 font-semibold text-white"
                  >
                    Yes
                  </button>
                  <button
                    onClick={() => setConfirming(null)}
                    className="rounded px-1.5 py-0.5 text-zinc-500 hover:bg-zinc-100
                               dark:hover:bg-zinc-800"
                  >
                    No
                  </button>
                </span>
              )}
            </div>
          );
          })}
        </nav>
        <footer className="space-y-2 border-t border-zinc-200 p-3 dark:border-zinc-800">
          <div className="flex items-center justify-between gap-2 text-xs">
            <span className="truncate font-medium text-zinc-600 dark:text-zinc-300">
              {me?.username}
            </span>
            <span className="shrink-0 text-zinc-400">
              {me?.has_credits ? "credits" : "free tier"}
            </span>
          </div>
          <div className="grid gap-2">
            <ThemeToggle />
            <div className="grid grid-cols-2 gap-2">
              <Link
                to="/settings"
                className="rounded-lg border border-zinc-300 px-2 py-1 text-center text-xs
                           whitespace-nowrap hover:bg-zinc-100 dark:border-zinc-700
                           dark:hover:bg-zinc-800"
                title="OpenRouter key and model tier"
              >
                Keys
              </Link>
              <button
                onClick={logout}
                className="rounded-lg border border-zinc-300 px-2 py-1 text-xs
                           whitespace-nowrap hover:bg-zinc-100 dark:border-zinc-700
                           dark:hover:bg-zinc-800"
              >
                Log out
              </button>
            </div>
          </div>
        </footer>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2 border-b border-zinc-200 px-3 py-2
                        dark:border-zinc-800 lg:hidden">
          <button
            onClick={() => setSidebarOpen(true)}
            className="rounded-lg border border-zinc-300 px-2 py-1 text-sm
                       dark:border-zinc-700"
            aria-label="Open conversations"
          >
            ☰
          </button>
          <span className="truncate text-sm font-semibold">Kerbal Copilot</span>
          <button
            onClick={() => setPanelOpen(true)}
            className="ml-auto rounded-lg border border-zinc-300 px-2 py-1 text-sm
                       dark:border-zinc-700 xl:hidden"
            aria-label="Open build panel"
          >
            Build
          </button>
        </div>
        <div className="min-h-0 flex-1">
          <Outlet />
        </div>
      </main>

      <BuildPanel open={panelOpen} onClose={() => setPanelOpen(false)} />
    </div>
  );
}
