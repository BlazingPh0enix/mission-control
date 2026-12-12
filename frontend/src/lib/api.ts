/** Tiny fetch wrapper: same-origin cookies, JSON bodies, FastAPI error shapes. */
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: "same-origin",
    ...init,
    headers: init?.body
      ? { "Content-Type": "application/json", ...init?.headers }
      : init?.headers,
  });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      const detail = body.detail ?? message;
      message =
        Array.isArray(detail)
          ? detail.map((d: { msg?: string }) => d.msg ?? String(d)).join("; ")
          : String(detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};

export type Me = { id: number; username: string; email: string | null;
                   is_admin: boolean; has_openrouter_key: boolean;
                   has_credits: boolean; credit_wallet: number | null;
                   custom_model: string | null };
export type ChatSummary = {
  id: number;
  title: string;
  updated_at: string | null;
  message_count: number;
};
export type ChatMessage = {
  role: "user" | "assistant";
  content: string;
  build: Record<string, unknown> | null;
  report: Record<string, unknown> | null;
  created_at?: string | null;
};
export type ChatDetail = ChatSummary & { messages: ChatMessage[] };
export type Quota =
  | { kind: "shared"; used: number; limit: number; has_credits: boolean;
      wallet: number | null }
  | { kind: "user_key"; usage: number | null; limit: number | null;
      has_credits: boolean; wallet: number | null; error?: string };
export type ModelDetails = {
  id: string; name: string; prompt_price: number; completion_price: number;
  free: boolean; context_length: number | null; supports_tools: boolean;
};
