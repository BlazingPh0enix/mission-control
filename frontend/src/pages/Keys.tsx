import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type Me } from "../lib/api";
import { useMe, useSetMe } from "../lib/auth";
import { PrimaryButton } from "./SignIn";

type KeyStatus = {
  has_key: boolean;
  masked: string | null;
  info: Record<string, unknown>;
  free_models_hint?: string;
};

type ModelDetails = {
  id: string; name: string; prompt_price: number; completion_price: number;
  free: boolean; context_length: number | null; supports_tools: boolean;
};

/** BYOK: connect an OpenRouter key so the account can run its own turns (§7.11). */
export default function Keys() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data: me } = useMe();
  const setMe = useSetMe();
  const { data: status, isLoading } = useQuery({
    queryKey: ["keystatus"],
    queryFn: () => api.get<KeyStatus>("/api/keys/openrouter"),
  });

  const [apiKey, setApiKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tierSaved, setTierSaved] = useState(false);
  const [walletDraft, setWalletDraft] = useState<string | null>(null);
  const [pastedModel, setPastedModel] = useState("");
  const [pinned, setPinned] = useState<{ id: string; label: string } | null>(null);

  useEffect(() => {
    if (status && !status.has_key) return; // stay on the page until a key is saved
  }, [status]);

  async function save() {
    setError(null);
    setBusy(true);
    try {
      await api.put("/api/keys/openrouter", { api_key: apiKey.trim() });
      setApiKey("");
      void qc.invalidateQueries({ queryKey: ["keystatus"] });
      void qc.invalidateQueries({ queryKey: ["me"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    try {
      await api.delete("/api/keys/openrouter");
      void qc.invalidateQueries({ queryKey: ["keystatus"] });
      void qc.invalidateQueries({ queryKey: ["me"] });
    } finally {
      setBusy(false);
    }
  }

  async function setCredits(value: boolean) {
    setBusy(true);
    setError(null);
    try {
      const wallet = walletDraft === null
        ? (me?.credit_wallet ?? null)
        : (walletDraft.trim() === "" ? null : Number(walletDraft));
      if (wallet !== null && (!Number.isFinite(wallet) || (wallet ?? 0) < 0)) {
        throw new ApiError(400, "Wallet must be a number of dollars");
      }
      const updated = await api.put<Me>("/api/auth/credits",
        { has_credits: value, wallet });
      setMe(updated);
      setTierSaved(true);
      window.setTimeout(() => setTierSaved(false), 4000);
      // Drop the cached picker list: it is per-tier, so the chat must refetch.
      await qc.invalidateQueries({ queryKey: ["models"] });
      await qc.refetchQueries({ queryKey: ["models"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update the tier");
    } finally {
      setBusy(false);
    }
  }

  async function pinModel() {
    setError(null);
    setBusy(true);
    try {
      const id = pastedModel.trim();
      const res = await api.put<{ custom_model: string; details: ModelDetails | null }>(
        "/api/auth/model", { model: id || null });
      setPinned(res.details
        ? { id: res.custom_model ?? "",
            label: `${res.details.name} — $${res.details.prompt_price.toFixed(2)} in / $${res.details.completion_price.toFixed(2)} out per 1M` }
        : null);
      setPastedModel("");
      void qc.invalidateQueries({ queryKey: ["models"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not set the model");
    } finally {
      setBusy(false);
    }
  }

  const usage = status?.info?.usage as number | undefined;
  const limit = status?.info?.limit as number | undefined;

  return (
    <div className="min-h-dvh bg-zinc-50 px-4 py-10 dark:bg-zinc-950">
      <div className="mx-auto max-w-lg space-y-4">
        <div className="rounded-2xl border border-zinc-200 bg-white p-8 shadow-sm
                        dark:border-zinc-800 dark:bg-zinc-900">
          <h1 className="text-xl font-bold">🔑 Connect your OpenRouter key</h1>
          <p className="mt-2 text-sm text-zinc-500 dark:text-zinc-400">
            Kerbal Copilot is free — <strong>you bring your own model key</strong>.
            Every chat turn runs on <em>your</em> OpenRouter key, so the service never
            pays for your usage and your key is stored encrypted.
            {me?.has_credits
              ? " Your key has credits, so only cheap, accurate models are offered."
              : " Without credits it uses free models only and never charges you."}
          </p>

          <ol className="mt-4 list-inside list-decimal space-y-1 text-sm
                         text-zinc-600 dark:text-zinc-300">
            <li>
              Create a free account at{" "}
              <a href="https://openrouter.ai" target="_blank" rel="noreferrer"
                 className="text-emerald-600 hover:underline">openrouter.ai</a>
            </li>
            <li>
              Create a key at{" "}
              <a href="https://openrouter.ai/settings/keys" target="_blank"
                 rel="noreferrer" className="text-emerald-600 hover:underline">
                openrouter.ai/settings/keys</a>
            </li>
            <li>
              {me?.has_credits
                ? "Paste it below. Add a few dollars of credit — a design usually costs cents."
                : "Paste it below. Free models work immediately; no payment needed."}
            </li>
          </ol>

          {isLoading ? (
            <p className="mt-6 text-sm text-zinc-400">Loading…</p>
          ) : status?.has_key ? (
            <div className="mt-6 rounded-xl border border-emerald-300/50 bg-emerald-50
                            p-4 text-sm dark:border-emerald-800 dark:bg-emerald-950/40">
              <p className="font-semibold">Key connected: {status.masked}</p>
              {usage !== undefined && (
                <p className="mt-1 text-zinc-600 dark:text-zinc-300">
                  OpenRouter usage today: ${usage.toFixed(4)}
                  {limit !== null ? ` of $${limit}` : " (no hard limit)"}
                </p>
              )}
              {typeof status.info?.error === "string" && (
                <p className="mt-1 text-red-500">{status.info.error}</p>
              )}
              <button
                onClick={remove}
                disabled={busy}
                className="mt-3 rounded-lg border border-red-300 px-3 py-1.5 text-xs
                           text-red-600 transition hover:bg-red-50
                           dark:border-red-800 dark:hover:bg-red-950"
              >
                Remove key
              </button>
            </div>
          ) : (
            <div className="mt-6 space-y-3">
              <input
                type="password"
                aria-label="OpenRouter API key"
                placeholder="sk-or-v1-…"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                className="w-full rounded-lg border border-zinc-300 px-3 py-2 text-sm
                           outline-none focus:border-emerald-500
                           focus-visible:ring-2 focus-visible:ring-emerald-500/40
                           dark:border-zinc-700 dark:bg-zinc-800"
              />
              <PrimaryButton onClick={save} disabled={busy || !apiKey.trim()}>
                {busy ? "Validating…" : "Connect key"}
              </PrimaryButton>
            </div>
          )}
          {error && (
            <p role="alert" className="mt-3 text-sm text-red-500">{error}</p>
          )}
        </div>

        <div className="rounded-2xl border border-zinc-200 bg-white p-5 shadow-sm
                        dark:border-zinc-800 dark:bg-zinc-900">
          <h2 className="text-sm font-semibold">Model tier</h2>
          <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
            {me?.has_credits
              ? "Credits: the picker offers only a few cheap, accurate models (3 total)."
              : "No credits: the picker offers free models only, and nothing is charged."}
          </p>
          <label className="mt-3 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={Boolean(me?.has_credits)}
                   disabled={busy || !me}
                   onChange={(e) => void setCredits(e.target.checked)}
                   className="accent-emerald-600" />
            My OpenRouter account has credits
          </label>
          {tierSaved && (
            <p className="mt-2 text-xs text-emerald-600">
              Tier updated — the model list in the chat changes immediately.
            </p>
          )}
          {me?.has_credits && (
            <label className="mt-3 block text-xs">
              <span className="font-medium text-zinc-600 dark:text-zinc-300">
                Wallet balance (USD) — how much credit you have
              </span>
              <div className="mt-1 flex gap-2">
                <input
                  type="number" min={0} step="0.01" inputMode="decimal"
                  value={walletDraft ?? String(me.credit_wallet ?? "")}
                  onChange={(e) => setWalletDraft(e.target.value)}
                  placeholder="e.g. 10"
                  aria-label="Wallet balance in USD"
                  className="w-32 rounded-lg border border-zinc-300 bg-white px-2 py-1.5
                             text-sm outline-none focus:border-emerald-500
                             dark:border-zinc-600 dark:bg-zinc-900"
                />
                <button
                  onClick={() => { setWalletDraft(walletDraft ?? ""); void setCredits(true); }}
                  disabled={busy}
                  className="rounded-lg border border-zinc-300 px-3 py-1.5 text-xs
                             hover:bg-zinc-100 disabled:opacity-60 dark:border-zinc-600
                             dark:hover:bg-zinc-800"
                >
                  Save wallet
                </button>
              </div>
            </label>
          )}
        </div>

        <div className="rounded-2xl border border-zinc-200 bg-white p-5 shadow-sm
                        dark:border-zinc-800 dark:bg-zinc-900">
          <h2 className="text-sm font-semibold">Use a specific model</h2>
          <p className="mt-1 text-xs text-zinc-500 dark:text-zinc-400">
            Copy a model id from{" "}
            <a href="https://openrouter.ai/models" target="_blank" rel="noreferrer"
               className="text-emerald-600 hover:underline">openrouter.ai/models</a>{" "}
            (e.g. <code className="rounded bg-zinc-200/70 px-1 dark:bg-zinc-800">
              qwen/qwen3-next-80b</code>) and paste it. Its price is checked with
            OpenRouter, then the chat uses exactly that model.
            {!me?.has_credits && " Free accounts can only pin free models."}
          </p>
          <div className="mt-3 flex gap-2">
            <input
              value={pastedModel}
              onChange={(e) => setPastedModel(e.target.value)}
              placeholder="vendor/model-name"
              aria-label="OpenRouter model id"
              className="min-w-0 flex-1 rounded-lg border border-zinc-300 bg-white px-3
                         py-2 text-sm outline-none focus:border-emerald-500
                         dark:border-zinc-600 dark:bg-zinc-900"
            />
            <button
              onClick={() => void pinModel()}
              disabled={busy || !pastedModel.trim()}
              className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-semibold
                         text-white transition hover:bg-emerald-500
                         disabled:opacity-60"
            >
              {busy ? "Checking…" : "Pin model"}
            </button>
          </div>
          {pinned && (
            <p className="mt-2 rounded-lg border border-emerald-300/60 bg-emerald-50 px-3
                          py-2 text-xs text-emerald-800 dark:border-emerald-800
                          dark:bg-emerald-950/40 dark:text-emerald-300">
              Pinned <strong>{pinned.id}</strong> — {pinned.label}. It is now in the
              chat's model picker.
            </p>
          )}
          {me?.custom_model && !pinned && (
            <p className="mt-2 text-xs text-zinc-500 dark:text-zinc-400">
              Currently pinned: <strong>{me.custom_model}</strong>
            </p>
          )}
        </div>

        <div className="text-center">
          <button
            onClick={() => navigate("/chat")}
            className="text-sm text-emerald-600 hover:underline"
          >
            {status?.has_key ? "← Back to the copilot" : "← Back"}
          </button>
        </div>
      </div>
    </div>
  );
}
