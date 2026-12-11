import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, ApiError, type ChatDetail, type ChatMessage } from "../lib/api";
import { useBuildStore, type BuildJson, type ReportJson } from "../lib/store";
import { streamChat, type StreamResult } from "../lib/stream";

type ModelOption = { label: string; id: string };

function Message({ message }: { message: ChatMessage }) {
  if (message.role === "user") {
    return (
      <motion.div
        layout
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: "easeOut" }}
        className="flex justify-end"
      >
        <div className="max-w-[70%] rounded-2xl bg-emerald-600/10 px-4 py-2 text-sm
                        dark:bg-emerald-500/10">
          {message.content}
        </div>
      </motion.div>
    );
  }
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2, ease: "easeOut" }}
      className="prose prose-sm max-w-[85%] dark:prose-invert"
    >
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
    </motion.div>
  );
}

/** The streaming conversation (phase 3): composer, live deltas, status chip. */
export default function Conversation() {
  const { chatId } = useParams();
  const id = Number(chatId);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const setBuild = useBuildStore((s) => s.set);

  const { data: models } = useQuery({
    queryKey: ["models"],
    queryFn: () => api.get<ModelOption[]>("/api/models"),
    staleTime: 1000 * 60 * 60,
  });
  const { data: quota } = useQuery({
    queryKey: ["quota"],
    queryFn: () => api.get<{ used: number; limit: number }>("/api/quota"),
  });

  const { data: chat, isLoading } = useQuery({
    queryKey: ["chats", chatId],
    queryFn: () => api.get<ChatDetail>(`/api/chats/${chatId}`),
    enabled: Number.isFinite(id),
  });

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [streamText, setStreamText] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [model, setModel] = useState<string>("auto");
  const [error, setError] = useState<string | null>(null);
  const streaming = useRef(false);
  const scroller = useRef<HTMLDivElement>(null);

  // sync server state into local messages
  useEffect(() => {
    if (chat) {
      setMessages(chat.messages);
      const lastBuild = [...chat.messages].reverse()
        .find((m) => m.role === "assistant" && m.build);
      if (lastBuild) {
        setBuild(lastBuild.build as BuildJson, lastBuild.report as ReportJson);
      }
    }
  }, [chat]);
  // reset when switching chats
  useEffect(() => {
    setStreamText("");
    setStatus(null);
    setError(null);
  }, [chatId]);

  // keep the newest message in view while streaming
  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [messages, streamText, status]);

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["chats"] });
    void qc.invalidateQueries({ queryKey: ["quota"] });
  };

  async function send(event?: FormEvent) {
    event?.preventDefault();
    const message = draft.trim();
    if (!message || streaming.current || !Number.isFinite(id)) return;
    streaming.current = true;
    setError(null);
    setDraft("");
    setMessages((prev) => [...prev, { role: "user", content: message,
                                     build: null, report: null }]);
    setStreamText("");
    try {
      await streamChat(id, { message, model: model === "auto" ? null : model }, {
        onDelta: (piece) => setStreamText((prev) => prev + piece),
        onStatus: (text) => {
          setStatus(text);
          setStreamText("");  // a new tool round replaces the streamed text
        },
        onResult: (result: StreamResult) => {
          setStreamText("");
          setStatus(null);
          setMessages((prev) => [...prev, {
            role: "assistant", content: result.text,
            build: result.build, report: result.report,
          }]);
          setBuild(result.build as BuildJson, result.report as ReportJson);
          invalidate();
        },
        onError: (message_) => setError(message_),
      });
    } catch (err) {
      // 402 = BYOK: no OpenRouter key on this account → send them to /settings
      if ((err as ApiError).status === 402) {
        navigate("/settings");
        return;
      }
      setError((err as Error).message);
    } finally {
      streaming.current = false;
      setStatus(null);
      void qc.invalidateQueries({ queryKey: ["chats", String(id)] });
    }
  }

  const waiting = streaming.current || status !== null;
  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-zinc-200 px-6 py-3 dark:border-zinc-800">
        <h1 className="font-semibold">{chat?.title ?? "Chat"}</h1>
      </div>

      <div ref={scroller} className="flex-1 space-y-4 overflow-y-auto px-6 py-4">
        {isLoading && <p className="text-sm text-zinc-400">Loading…</p>}
        {messages.map((message, index) => <Message key={index} message={message} />)}
        <AnimatePresence>
          {(streamText || status) && (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2, ease: "easeOut" }}
            >
              <AnimatePresence mode="wait">
                {status ? (
                  <motion.div
                    key="status"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    className="inline-flex items-center gap-2 rounded-full
                               bg-zinc-200/60 px-3 py-1 text-xs
                               dark:bg-zinc-800/80"
                  >
                    <span className="h-2 w-2 animate-pulse rounded-full
                                     bg-emerald-500" />
                    🛠️ {status}
                  </motion.div>
                ) : (
                  <motion.div
                    key="stream"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    className="prose prose-sm max-w-[85%] dark:prose-invert"
                  >
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {streamText}
                    </ReactMarkdown>
                  </motion.div>
                )}
              </AnimatePresence>
            </motion.div>
          )}
        </AnimatePresence>
        <AnimatePresence>
          {error && (
            <motion.p
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="text-sm text-red-500"
            >
              {error}
            </motion.p>
          )}
        </AnimatePresence>
      </div>

      <form
        onSubmit={send}
        className="border-t border-zinc-200 p-4 dark:border-zinc-800"
      >
        <div className="flex items-end gap-2">
          <textarea
            ref={composerRef}
            rows={2}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void send();
              }
            }}
            placeholder="Describe a mission — e.g. a Mun lander for career mode…"
            className="flex-1 resize-none rounded-xl border border-zinc-300 px-4 py-2
                       text-sm outline-none focus:border-emerald-500
                       dark:border-zinc-700 dark:bg-zinc-900"
          />
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="max-w-52 rounded-lg border border-zinc-300 px-2 py-2 text-xs
                       dark:border-zinc-700 dark:bg-zinc-900"
          >
            <option value="auto">Auto (default chain)</option>
            {models?.map((option) => (
              <option key={option.id} value={option.id}>{option.label}</option>
            ))}
          </select>
          <button
            type="submit"
            disabled={waiting || !draft.trim()}
            className="rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white
                       transition hover:bg-emerald-500 active:scale-[0.98]
                       disabled:cursor-not-allowed disabled:opacity-60"
          >
            Send
          </button>
        </div>
        {quota && (
          <p className="mt-2 text-right text-xs text-zinc-400">
            Requests today: {quota.used} / {quota.limit}
          </p>
        )}
      </form>
    </div>
  );
}
