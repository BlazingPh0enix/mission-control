import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api, type ChatSummary } from "../lib/api";

/** No chat selected: an empty state that opens a new design chat. */
export default function ChatEmpty() {
  const navigate = useNavigate();
  const qc = useQueryClient();

  const newChat = useMutation({
    mutationFn: () => api.post<ChatSummary>("/api/chats"),
    onSuccess: (chat) => {
      void qc.invalidateQueries({ queryKey: ["chats"] });
      navigate(`/chat/${chat.id}`);
    },
  });

  return (
    <div className="grid h-full place-items-center px-6">
      <div className="text-center">
        <h1 className="text-2xl font-bold tracking-tight">
          🚀 What are we launching?
        </h1>
        <p className="mt-2 text-sm text-zinc-500 dark:text-zinc-400">
          Pick a chat on the left, or start a new design.
        </p>
        <button
          onClick={() => newChat.mutate()}
          disabled={newChat.isPending}
          className="mt-6 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold
                     text-white transition hover:bg-emerald-500 active:scale-[0.98]
                     disabled:opacity-60"
        >
          {newChat.isPending ? "Creating…" : "+ New design"}
        </button>
      </div>
    </div>
  );
}
