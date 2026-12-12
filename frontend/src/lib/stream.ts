import { ApiError } from "./api";

export type StreamResult = {
  text: string;
  build: Record<string, unknown> | null;
  report: Record<string, unknown> | null;
  quota?: { used: number; limit: number };
};

export type StreamHandlers = {
  onDelta: (text: string) => void;
  onStatus: (text: string) => void;
  onResult: (result: StreamResult) => void;
  onError?: (message: string) => void;
};

/** POST one agent turn and feed SSE events to handlers (EventSource can't POST).
 * `signal` lets the user stop a running turn; aborting closes the reader. */
export async function streamChat(
  chatId: number,
  body: { message: string; model?: string | null },
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`/api/chats/${chatId}/stream`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const detail = (await res.json()).detail;
      if (typeof detail === "string") message = detail;
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, message);
  }

  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return;
      buffer += decoder.decode(value, { stream: true });

      let sep: number;
      while ((sep = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, sep);
        buffer = buffer.slice(sep + 2);
        let event = "message";
        const dataLines: string[] = [];
        for (const line of frame.split("\n")) {
          if (line.startsWith("event:")) event = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLines.push(line.slice(5).replace(/^ /, ""));
        }
        if (!dataLines.length) continue;
        const raw = dataLines.join("\n");
        if (event === "done") return;
        try {
          const data = JSON.parse(raw); // all payloads are JSON-encoded
          if (event === "delta") handlers.onDelta(data);
          else if (event === "status") handlers.onStatus(data);
          else if (event === "result") handlers.onResult(data);
          else if (event === "error") handlers.onError?.(String(data.error ?? data));
        } catch {
          /* ignore malformed keep-alive frames */
        }
      }
    }
  } finally {
    // Release the socket on abort (Stopping a turn must not leak the stream).
    try { void reader.cancel(); } catch { /* already closed */ }
  }
}
