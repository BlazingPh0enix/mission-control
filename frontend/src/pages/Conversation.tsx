import { useCallback, useEffect, useMemo, useRef, useState,
         type FormEvent, type KeyboardEvent } from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, ApiError, type ChatDetail, type ChatMessage, type Quota } from "../lib/api";
import { useMe } from "../lib/auth";
import { useBuildStore, type BuildJson, type ReportJson } from "../lib/store";
import { streamChat, type StreamResult } from "../lib/stream";

type ModelOption = { label: string; id: string };

/** Map an HTTP failure to something a player can act on. */
function describeError(err: unknown): { text: string; retry: boolean } {
  const status = (err as ApiError).status ?? 0;
  const message = err instanceof Error ? err.message : "Something went wrong";
  if (status === 401) return { text: "Your session expired — sign in again.", retry: false };
  if (status === 402) return { text: "No OpenRouter key on this account yet.", retry: false };
  if (status === 422) return { text: message, retry: false };
  if (status === 429) {
    return { text: "Out of free requests for today. Try again later or use your own key.",
             retry: false };
  }
  if (status === 503 || status >= 500) {
    return { text: "The model provider failed. Try again in a moment.", retry: true };
  }
  return { text: message || "Something went wrong.", retry: true };
}

/** One transcript row: user bubble, assistant prose, and hover actions. */
function Message({ message, onRegenerate, isLast }: {
  message: ChatMessage; onRegenerate?: () => void; isLast: boolean;
}) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard blocked: ignore */ }
  }

  if (message.role === "user") {
    return (
      <motion.div
        layout
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: "easeOut" }}
        className="group flex justify-end"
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
      className="group"
    >
      <div className="prose prose-sm prose-chat dark:prose-invert">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
      </div>
      <div className="mt-1 flex gap-3 text-[11px] text-zinc-400 opacity-0 transition
                      group-hover:opacity-100 focus-within:opacity-100">
        <button onClick={copy}
                className="hover:text-emerald-600 focus-visible:ring-2
                           focus-visible:ring-emerald-500">
          {copied ? "Copied ✓" : "Copy"}
        </button>
        {isLast && onRegenerate && (
          <button onClick={onRegenerate}
                  className="hover:text-emerald-600 focus-visible:ring-2
                             focus-visible:ring-emerald-500">
            Regenerate
          </button>
        )}
      </div>
    </motion.div>
  );
}

/** The streaming conversation: composer, live deltas, status chip, stop/retry. */
export default function Conversation() {
  const { chatId } = useParams();
  const id = Number(chatId);
  const navigate = useNavigate();
  const location = useLocation();
  const qc = useQueryClient();
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const setBuild = useBuildStore((s) => s.set);
  const { data: me } = useMe();

  const { data: models } = useQuery({
    // Keyed by tier so a change on /settings can never show a stale list.
    queryKey: ["models", me?.has_credits ?? null, me?.is_admin ?? null],
    queryFn: () => api.get<ModelOption[]>("/api/models"),
    enabled: me !== undefined,
    staleTime: 0,
    refetchOnMount: "always",
  });
  const { data: quota } = useQuery({
    queryKey: ["quota"],
    queryFn: () => api.get<Quota>("/api/quota"),
  });

  const { data: chat, isLoading, error: loadError } = useQuery({
    queryKey: ["chats", chatId],
    queryFn: () => api.get<ChatDetail>(`/api/chats/${chatId}`),
    enabled: Number.isFinite(id),
    retry: false,
  });

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [streamText, setStreamText] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [model, setModel] = useState<string>("auto");
  const [error, setError] = useState<string | null>(null);
  const [retryable, setRetryable] = useState(false);
  const [needsKey, setNeedsKey] = useState(false);
  const [busy, setBusy] = useState(false);
  const [atBottom, setAtBottom] = useState(true);

  // If the selected model is no longer offered (tier change), fall back to Automatic.
  useEffect(() => {
    if (models && model !== "auto" && !models.some((option) => option.id === model)) {
      setModel("auto");
    }
  }, [models, model]);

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
  }, [chat, setBuild]);

  // reset when switching chats
  useEffect(() => {
    setStreamText("");
    setStatus(null);
    setError(null);
    setDraft("");
  }, [chatId]);

  // a deleted / unknown chat is not a blank shell
  useEffect(() => {
    if ((loadError as ApiError | null)?.status === 404) navigate("/chat", { replace: true });
  }, [loadError, navigate]);

  const scrollToBottom = useCallback(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, []);

  // keep the newest message in view ONLY while the reader is pinned to the bottom
  useEffect(() => {
    if (atBottom) scrollToBottom();
  }, [messages, streamText, status, atBottom, scrollToBottom]);

  const onScroll = () => {
    const el = scroller.current;
    if (!el) return;
    setAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < 80);
  };

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ["chats"] });
    void qc.invalidateQueries({ queryKey: ["quota"] });
  };

  const runTurn = useCallback(async (message: string, appendUser = true) => {
    if (busy || !Number.isFinite(id)) return;
    setBusy(true);
    setError(null);
    setRetryable(false);
    setNeedsKey(false);
    setStreamText("");
    setStatus(null);
    if (appendUser) {
      setMessages((prev) => [...prev, { role: "user", content: message,
                                       build: null, report: null }]);
    }
    setAtBottom(true);
    const controller = new AbortController();
    abortRef.current = controller;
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
        onError: (message_) => {
          const described = describeError(new ApiError(500, message_));
          setError(described.text);
          setRetryable(described.retry);
        },
      }, controller.signal);
    } catch (err) {
      if (controller.signal.aborted) {
        // Stopped by the user: the server keeps the partial turn, say so plainly.
        setError("Stopped. The partial reply is saved in this conversation.");
        setRetryable(true);
        return;
      }
      if ((err as ApiError).status === 402) {
        // No key on the account: keep the draft so nothing typed is lost.
        setDraft(message);
        setNeedsKey(true);
        setError("Connect an OpenRouter key to run turns on this account.");
        setRetryable(false);
        return;
      }
      const described = describeError(err);
      setError(described.text);
      setRetryable(described.retry);
    } finally {
      abortRef.current = null;
      setBusy(false);
      setStatus(null);
      setStreamText("");
      void qc.invalidateQueries({ queryKey: ["chats", String(id)] });
    }
  }, [busy, id, model, navigate, qc, setBuild]);

  // ChatEmpty ?q=… chips: send the first message as soon as the chat exists.
  const initialSent = useRef(false);
  const initialMessage = (location.state as { initialMessage?: string } | null)?.initialMessage;
  useEffect(() => {
    if (!initialMessage || initialSent.current || !chat) return;
    initialSent.current = true;
    void runTurn(initialMessage);
    navigate(location.pathname, { replace: true, state: null });
  }, [initialMessage, chat, runTurn, navigate, location.pathname]);

  function send(event?: FormEvent) {
    event?.preventDefault();
    const message = draft.trim();
    if (!message || busy || !Number.isFinite(id)) return;
    setDraft("");
    void runTurn(message);
  }

  function stop() {
    abortRef.current?.abort();
  }

  function retry() {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (lastUser) void runTurn(lastUser.content, false);
  }

  function regenerate() {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (lastUser) void runTurn(lastUser.content, false);
  }

  function onComposerKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    // Never hijack Enter while an IME (e.g. Japanese) is composing.
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  }

  const lastAssistantIndex = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      if (messages[i].role === "assistant") return i;
    }
    return -1;
  }, [messages]);

  const grouped = useMemo(() => {
    const free = (models ?? []).filter(
      (m) => (m.id.endsWith(":free") || m.id === "auto") && !m.label.startsWith("Pinned:"));
    const paid = (models ?? []).filter(
      (m) => !m.id.endsWith(":free") && m.id !== "auto" && !m.label.startsWith("Pinned:"));
    const pinned = (models ?? []).filter((m) => m.label.startsWith("Pinned:"));
    return { free, paid, pinned };
  }, [models]);

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-zinc-200 px-6 py-3 dark:border-zinc-800">
        <h1 className="truncate font-semibold" title={chat?.title ?? "Chat"}>
          {chat?.title ?? "Chat"}
        </h1>
      </header>

      <div ref={scroller} onScroll={onScroll} role="log" aria-live="polite"
           aria-label="Conversation"
           className="relative flex-1 space-y-4 overflow-y-auto px-4 py-4 sm:px-6">
        {isLoading && <p className="text-sm text-zinc-400">Loading…</p>}
        {!isLoading && messages.length === 0 && !busy && (
          <p className="text-sm text-zinc-400">
            Describe what you want to build — the copilot searches your installed parts,
            stages them, and returns a checked design.
          </p>
        )}
        {messages.map((message, index) => (
          <Message key={index} message={message}
                   isLast={index === lastAssistantIndex && !busy}
                   onRegenerate={index === lastAssistantIndex ? regenerate : undefined} />
        ))}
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
                    className="prose prose-sm prose-chat dark:prose-invert"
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
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              role="alert"
              className="flex flex-wrap items-center gap-3 rounded-xl border border-red-300
                         bg-red-50 px-3 py-2 text-sm text-red-700
                         dark:border-red-900 dark:bg-red-950/50 dark:text-red-300"
            >
              <span>{error}</span>
              {retryable && (
                <button onClick={retry}
                        className="rounded-lg border border-red-400 px-2 py-1 text-xs
                                   font-semibold hover:bg-red-100 dark:hover:bg-red-900">
                  Retry
                </button>
              )}
              {needsKey && (
                <button onClick={() => navigate("/settings")}
                        className="rounded-lg bg-emerald-600 px-2 py-1 text-xs
                                   font-semibold text-white hover:bg-emerald-500">
                  Connect a key
                </button>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {!atBottom && (
        <button
          onClick={scrollToBottom}
          className="mx-auto -mt-10 mb-1 rounded-full border border-zinc-300 bg-white
                     px-3 py-1 text-xs shadow-sm dark:border-zinc-700 dark:bg-zinc-900"
        >
          ↓ Jump to latest
        </button>
      )}

      <form
        onSubmit={send}
        className="border-t border-zinc-200 p-3 dark:border-zinc-800 sm:p-4"
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <label htmlFor="composer" className="sr-only">Message</label>
          <textarea
            id="composer"
            ref={composerRef}
            rows={2}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onComposerKey}
            placeholder="Describe a mission — e.g. a Mun lander for career mode…"
            className="max-h-40 min-h-[44px] flex-1 resize-none rounded-xl border
                       border-zinc-300 px-4 py-2 text-sm outline-none
                       focus:border-emerald-500 focus-visible:ring-2
                       focus-visible:ring-emerald-500/40
                       dark:border-zinc-700 dark:bg-zinc-900"
          />
          <div className="flex items-center gap-2">
            <label htmlFor="model-picker" className="sr-only">Model</label>
            <select
              id="model-picker"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="max-w-[13rem] flex-1 rounded-lg border border-zinc-300 px-2 py-2
                         text-xs dark:border-zinc-700 dark:bg-zinc-900 sm:max-w-[16rem]"
            >
              <option value="auto">Automatic</option>
              {grouped.free.length > 1 && (
                <optgroup label={me?.has_credits ? "Free" : "Free models"}>
                  {grouped.free.filter((m) => m.id !== "auto").map((option) => (
                    <option key={option.id} value={option.id}>{option.label}</option>
                  ))}
                </optgroup>
              )}
              {grouped.paid.length > 0 && (
                <optgroup label="Your credits (cheap & good)">
                  {grouped.paid.map((option) => (
                    <option key={option.id} value={option.id}>{option.label}</option>
                  ))}
                </optgroup>
              )}
              {grouped.pinned.length > 0 && (
                <optgroup label="Your pinned model">
                  {grouped.pinned.map((option) => (
                    <option key={option.id} value={option.id}>{option.label}</option>
                  ))}
                </optgroup>
              )}
            </select>
            {busy ? (
              <button
                type="button"
                onClick={stop}
                className="rounded-xl border border-red-400 px-4 py-2 text-sm font-semibold
                           text-red-600 transition hover:bg-red-50 dark:hover:bg-red-950"
              >
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!draft.trim()}
                className="rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white
                           transition hover:bg-emerald-500 active:scale-[0.98]
                           disabled:cursor-not-allowed disabled:opacity-60"
              >
                Send
              </button>
            )}
          </div>
        </div>
        {quota?.kind === "shared" && (
          <p className="mt-2 text-right text-[11px] text-zinc-400">
            Free-tier requests today: {quota.used} / {quota.limit}
            {typeof quota.wallet === "number" && ` · Wallet: $${quota.wallet.toFixed(2)}`}
          </p>
        )}
        {quota?.kind === "user_key" && typeof quota.usage === "number" && (
          <p className="mt-2 text-right text-[11px] text-zinc-400">
            Your key: ${quota.usage.toFixed(4)} used
            {typeof quota.limit === "number" ? ` of $${quota.limit}` : ""}
            {typeof quota.wallet === "number" &&
              ` · Wallet: $${quota.wallet.toFixed(2)}`}
          </p>
        )}
      </form>
    </div>
  );
}
