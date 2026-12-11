import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router";
import { api, type ChatDetail } from "../lib/api";

/** The selected conversation. Streaming lands in phase 3. */
export default function Conversation() {
  const { chatId } = useParams();
  const { data: chat, isLoading } = useQuery({
    queryKey: ["chats", chatId],
    queryFn: () => api.get<ChatDetail>(`/api/chats/${chatId}`),
    enabled: chatId !== undefined,
  });

  if (isLoading || !chat) {
    return <div className="grid h-full place-items-center text-zinc-400">Loading…</div>;
  }

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-zinc-200 px-6 py-3 dark:border-zinc-800">
        <h1 className="font-semibold">{chat.title}</h1>
      </div>
      <div className="flex-1 overflow-y-auto px-6 py-4">
        {chat.messages.length === 0 && (
          <p className="text-sm text-zinc-400">
            Empty chat — describe a mission once streaming lands (phase 3).
          </p>
        )}
        <div className="space-y-4">
          {chat.messages.map((message, index) => (
            <div key={index} className={message.role === "user" ? "flex justify-end" : ""}>
              {message.role === "user" ? (
                <div className="max-w-[70%] rounded-2xl bg-emerald-600/10 px-4 py-2
                                text-sm text-zinc-800 dark:bg-emerald-500/10 dark:text-zinc-100">
                  {message.content}
                </div>
              ) : (
                <div className="max-w-[85%] whitespace-pre-wrap text-[15px] leading-relaxed
                                text-zinc-800 dark:text-zinc-100">
                  {message.content}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
      <div className="border-t border-zinc-200 p-4 dark:border-zinc-800">
        <textarea
          disabled
          rows={2}
          placeholder="Streaming arrives in phase 3 — describe a mission…"
          className="w-full resize-none rounded-xl border border-zinc-300 px-4 py-2 text-sm
                     disabled:opacity-50 dark:border-zinc-700 dark:bg-zinc-900"
        />
      </div>
    </div>
  );
}
