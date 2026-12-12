import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api, type ChatSummary } from "../lib/api";

const MISSIONS = [
  "Low Kerbin orbit on a budget",
  "Mun landing and return",
  "Minmus biome hopping",
  "Duna flyby with a relay",
  "Kerbin-to-station crew ferry",
];

/** No chat selected: pick a mission (or write your own) and it starts immediately. */
export default function ChatEmpty() {
  const navigate = useNavigate();
  const qc = useQueryClient();

  const start = useMutation({
    mutationFn: async (firstMessage: string) => {
      const chat = await api.post<ChatSummary>("/api/chats");
      return { chat, firstMessage };
    },
    onSuccess: ({ chat, firstMessage }) => {
      void qc.invalidateQueries({ queryKey: ["chats"] });
      navigate(`/chat/${chat.id}`, { state: { initialMessage: firstMessage } });
    },
  });

  function begin(text: string) {
    if (!start.isPending) start.mutate(text);
  }

  return (
    <div className="grid h-full place-items-center overflow-y-auto px-4 py-8">
      <div className="w-full max-w-xl text-center">
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
          🚀 What are we launching?
        </h1>
        <p className="mt-2 text-sm text-zinc-500 dark:text-zinc-400">
          Pick a mission to start a design, or describe your own in the next chat.
        </p>

        <div className="mt-8 grid gap-2 sm:grid-cols-2">
          {MISSIONS.map((mission) => (
            <button
              key={mission}
              onClick={() => begin(mission)}
              disabled={start.isPending}
              className="rounded-xl border border-zinc-200 bg-white px-4 py-3 text-left
                         text-sm transition hover:border-emerald-500 hover:shadow-sm
                         disabled:opacity-60 dark:border-zinc-800 dark:bg-zinc-900"
            >
              <span className="font-medium">{mission}</span>
            </button>
          ))}
        </div>

        <p className="mt-6 text-xs text-zinc-400">
          {start.isPending ? "Opening a new design…" :
            "The copilot designs from the mods you actually have installed."}
        </p>
        {start.error && (
          <p role="alert" className="mt-2 text-sm text-red-500">
            Could not start a chat — try again.
          </p>
        )}

        <button
          onClick={() => begin("Design me a rocket for a Mun landing and return.")}
          disabled={start.isPending}
          className="mt-6 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white
                     transition hover:bg-emerald-500 active:scale-[0.98]
                     disabled:opacity-60"
        >
          Start with a blank design
        </button>
      </div>
    </div>
  );
}
