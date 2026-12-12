import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useBuildStore } from "../lib/store";
import ShipViewer from "./ShipViewer";

type PanelTab = "ship" | "build" | "saved" | "parts" | "mods" | "profile";

const ROLES = ["", "engine", "tank", "command", "decoupler", "parachute", "power",
  "antenna", "science", "rcs", "docking", "heat_shield"];

function Table({ headers, rows, empty }: {
  headers: string[]; rows: ReactNode[][]; empty?: string;
}) {
  if (rows.length === 0) {
    return <p className="px-1 py-3 text-xs text-zinc-400">{empty ?? "Nothing yet."}</p>;
  }
  return (
    <table className="w-full text-left text-xs">
      <thead>
        <tr className="text-zinc-500">
          {headers.map((h) => <th key={h} className="border-b py-1.5 pr-2 font-medium">{h}</th>)}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, i) => (
          <tr key={i} className="border-b border-zinc-100 dark:border-zinc-800/60">
            {row.map((cell, j) => <td key={j} className="py-1.5 pr-2 align-top">{cell}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Right-hand panel: current build, saved builds, parts, mods, profile (phase 4).
 * On screens below xl it is a slide-over sheet (open/onClose come from ChatLayout). */
export default function BuildPanel({ open = false, onClose }: {
  open?: boolean; onClose?: () => void;
}) {
  const [tab, setTab] = useState<PanelTab>("ship");
  const qc = useQueryClient();

  const { build, report, set: setBuild } = useBuildStore();
  const [saveName, setSaveName] = useState("");
  const [savedFlash, setSavedFlash] = useState(false);
  const [partQuery, setPartQuery] = useState("");
  const [role, setRole] = useState("");
  const [profileDraft, setProfileDraft] = useState({ game_mode: "career", unlocked_tech: "",
                                                    preferences: "" });
  const [profileLoaded, setProfileLoaded] = useState(false);
  const [profileFlash, setProfileFlash] = useState(false);

  const saveBuild = useMutation({
    mutationFn: () => api.post<{ id: number }>("/api/builds",
      { build, report, name: saveName.trim() || null }),
    onSuccess: () => {
      setSaveName("");
      setSavedFlash(true);
      window.setTimeout(() => setSavedFlash(false), 2000);
      void qc.invalidateQueries({ queryKey: ["builds"] });
    },
  });

  const { data: saved } = useQuery({
    queryKey: ["builds"],
    queryFn: () => api.get<{ id: number; name: string; mission: string;
                             total_dv: number | null; status: string;
                             outcome: string | null }[]>("/api/builds"),
    enabled: tab === "saved",
  });

  const openSaved = useMutation({
    mutationFn: (id: number) =>
      api.get<{ build: Record<string, unknown>; report: Record<string, unknown> | null }>(
        `/api/builds/${id}`),
    onSuccess: (data) => {
      setBuild(data.build as never, data.report as never);
      setTab("ship");
    },
  });

  const { data: parts, refetch: searchParts } = useQuery({
    queryKey: ["parts", partQuery, role],
    queryFn: () => api.get<{ name: string; title: string; mod: string;
                             mass_t: number; thrust_kn?: number }[]>(
      `/api/parts?query=${encodeURIComponent(partQuery)}&role=${role}&limit=25`),
    enabled: false,  // search on submit
  });

  const { data: mods } = useQuery({
    queryKey: ["mods"],
    queryFn: () => api.get<{ identifier: string; version: string; latest: string;
                             ksp_max: string }[]>("/api/mods"),
    enabled: tab === "mods",
  });

  const { data: profile } = useQuery({
    queryKey: ["profile"],
    queryFn: () => api.get<Record<string, string>>("/api/profile"),
    enabled: tab === "profile",
  });
  // Load the server values once per visit — switching tabs re-reads them, so a
  // saved edit never leaves stale text in the form.
  if (profile && tab === "profile" && !profileLoaded) {
    setProfileDraft({ game_mode: profile.game_mode ?? "career",
                      unlocked_tech: profile.unlocked_tech ?? "",
                      preferences: profile.preferences ?? "" });
    setProfileLoaded(true);
  }

  const saveProfile = useMutation({
    mutationFn: () => api.put("/api/profile", profileDraft),
    onSuccess: () => {
      setProfileFlash(true);
      window.setTimeout(() => setProfileFlash(false), 2000);
      void qc.invalidateQueries({ queryKey: ["profile"] });
    },
  });

  const stages = report?.stages ?? [];
  const outdated = (mods ?? []).filter((m) => m.latest && m.latest !== m.version);
  const tabs: [PanelTab, string][] = [["ship", "3D"], ["build", "Stages"],
    ["saved", "Saved"], ["parts", "Parts"], ["mods", "Mods"], ["profile", "Profile"]];

  return (
    <aside
      aria-label="Build panel"
      className={
        "fixed inset-y-0 right-0 z-40 flex w-[min(24rem,92vw)] shrink-0 flex-col " +
        "overflow-y-auto border-l border-zinc-200 bg-zinc-50 p-3 transition-transform " +
        "dark:border-zinc-800 dark:bg-zinc-950 xl:static xl:z-auto xl:w-[24rem] " +
        "xl:translate-x-0 " + (open ? "translate-x-0" : "translate-x-full")
      }
    >
      <div className="mb-3 flex items-center justify-between xl:hidden">
        <span className="text-sm font-semibold">Build</span>
        <button onClick={onClose} aria-label="Close build panel"
                className="rounded-lg px-2 py-1 text-zinc-500 hover:bg-zinc-100
                           dark:hover:bg-zinc-800">
          ✕
        </button>
      </div>

      <div role="tablist" aria-label="Build panel sections" className="mb-3 flex flex-wrap gap-1 text-xs">
        {tabs.map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            onClick={() => { setTab(key); if (key !== "profile") setProfileLoaded(false); }}
            className={
              "rounded-lg px-2 py-1 transition " +
              (tab === key
                ? "bg-emerald-600 font-semibold text-white"
                : "text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800")
            }
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "ship" && <ShipViewer />}

      {tab === "build" && (
        <div className="space-y-3 text-xs">
          {!build ? (
            <p className="text-zinc-400">Design a rocket in the chat — it will
              appear here.</p>
          ) : (
            <>
              <p className="text-lg font-bold">{String(build.name)}</p>
              <p className="text-zinc-500">{String(build.mission)}</p>
              {report && (
                <p className="font-medium">
                  Δv {report.total_dv_vac.toLocaleString()} m/s · TWR{" "}
                  {report.launch_twr.toFixed(2)}
                </p>
              )}
              {report && stages.length > 0 && (
                <Table
                  headers={["Stage", "Δv vac", "TWR", "Burn (s)"]}
                  rows={stages.map((s) => [
                    s.label,
                    `${Math.round(s.dv_vac).toLocaleString()} m/s`,
                    s.twr_start.toFixed(2),
                    Math.round(s.burn_time_s),
                  ])}
                />
              )}
              {report?.warnings?.length ? (
                <ul className="list-inside list-disc text-amber-600">
                  {report.warnings.map((w, i) => <li key={i}>{w}</li>)}
                </ul>
              ) : null}
              <div className="flex gap-2 pt-2">
                <input
                  value={saveName}
                  onChange={(e) => setSaveName(e.target.value)}
                  placeholder="Name this build…"
                  aria-label="Build name"
                  className="min-w-0 flex-1 rounded-lg border border-zinc-300 px-2 py-1.5
                             text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
                <button
                  onClick={() => saveBuild.mutate()}
                  disabled={saveBuild.isPending}
                  className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white
                             transition hover:bg-emerald-500 disabled:opacity-60"
                >
                  {saveBuild.isPending ? "Saving…" : savedFlash ? "Saved ✓" : "Save"}
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {tab === "saved" && (
        <div className="space-y-2">
          <Table
            headers={["Name", "Mission", "Δv", "Result"]}
            empty="No saved builds yet — save one from the Stages tab."
            rows={(saved ?? []).map((b) => [
              <button
                key={b.id}
                onClick={() => openSaved.mutate(b.id)}
                className="text-left font-medium text-emerald-600 hover:underline"
                title="Open in the 3D viewer"
              >
                {b.name ?? "(unnamed)"}
              </button>,
              b.mission ?? "",
              b.total_dv ? Math.round(b.total_dv).toLocaleString() : "—",
              b.outcome ? b.outcome : <span className="text-zinc-400">{b.status}</span>,
            ])}
          />
        </div>
      )}

      {tab === "parts" && (
        <div className="space-y-2">
          <form
            className="flex gap-2"
            onSubmit={(e) => { e.preventDefault(); void searchParts(); }}
          >
            <input
              value={partQuery}
              onChange={(e) => setPartQuery(e.target.value)}
              placeholder="2.5m vacuum engine"
              aria-label="Search parts"
              className="min-w-0 flex-1 rounded-lg border border-zinc-300 px-2 py-1.5
                         text-xs dark:border-zinc-700 dark:bg-zinc-900"
            />
            <select
              value={role}
              onChange={(e) => setRole(e.target.value)}
              aria-label="Part role"
              className="rounded-lg border border-zinc-300 text-xs
                         dark:border-zinc-700 dark:bg-zinc-900"
            >
              {ROLES.map((r) => <option key={r} value={r}>{r || "any"}</option>)}
            </select>
            <button
              className="rounded-lg border border-zinc-300 px-2 py-1.5 text-xs
                         hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
            >
              Go
            </button>
          </form>
          {parts && (
            <p className="text-[11px] text-zinc-400">
              {parts.length === 0 ? "No matches." :
                `${parts.length} part${parts.length === 1 ? "" : "s"}${parts.length === 25 ? " (first 25)" : ""}`}
            </p>
          )}
          {parts && (
            <Table
              headers={["Part", "Mod", "Mass", "Thrust"]}
              rows={parts.map((p) => [
                p.title, p.mod,
                `${p.mass_t} t`,
                p.thrust_kn ? `${Math.round(p.thrust_kn)} kN` : "—",
              ])}
            />
          )}
        </div>
      )}

      {tab === "mods" && (
        <div className="space-y-2">
          {mods && (
            <p className="text-[11px] text-zinc-400">
              {mods.length} installed ·{" "}
              <span className={outdated.length ? "text-amber-600" : "text-emerald-600"}>
                {outdated.length} outdated
              </span>
            </p>
          )}
          <Table
            headers={["Mod", "Installed", "Latest", "KSP"]}
            empty="No mod data."
            rows={(mods ?? []).map((m) => [
              m.identifier,
              m.version,
              m.latest === m.version ? (
                <span className="text-emerald-600">{m.latest} ✓</span>
              ) : (
                <span className="rounded bg-amber-100 px-1 text-amber-700
                                 dark:bg-amber-950 dark:text-amber-300">{m.latest}</span>
              ),
              m.ksp_max,
            ])}
          />
        </div>
      )}

      {tab === "profile" && (
        <div className="space-y-2 text-xs">
          <label className="block text-zinc-500" htmlFor="panel-mode">Game mode</label>
          <select
            id="panel-mode"
            value={profileDraft.game_mode}
            onChange={(e) => setProfileDraft({ ...profileDraft, game_mode: e.target.value })}
            className="w-full rounded-lg border border-zinc-300 px-2 py-1.5
                       dark:border-zinc-700 dark:bg-zinc-900"
          >
            {["career", "science", "sandbox"].map((m) => <option key={m}>{m}</option>)}
          </select>
          <label className="block text-zinc-500" htmlFor="panel-tech">Unlocked tech nodes</label>
          <input
            id="panel-tech"
            value={profileDraft.unlocked_tech}
            onChange={(e) => setProfileDraft({ ...profileDraft, unlocked_tech: e.target.value })}
            placeholder="e.g. basicRocketry, generalRocketry"
            className="w-full rounded-lg border border-zinc-300 px-2 py-1.5
                       dark:border-zinc-700 dark:bg-zinc-900"
          />
          <label className="block text-zinc-500" htmlFor="panel-prefs">Preferences</label>
          <textarea
            id="panel-prefs"
            value={profileDraft.preferences}
            onChange={(e) => setProfileDraft({ ...profileDraft, preferences: e.target.value })}
            placeholder="e.g. no modded engines, reuse saved boosters"
            className="w-full resize-none rounded-lg border border-zinc-300 px-2 py-1.5
                       dark:border-zinc-700 dark:bg-zinc-900"
          />
          <button
            onClick={() => saveProfile.mutate()}
            disabled={saveProfile.isPending}
            className="w-full rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white
                       transition hover:bg-emerald-500 disabled:opacity-60"
          >
            {saveProfile.isPending ? "Saving…" : profileFlash ? "Saved ✓" : "Save profile"}
          </button>
        </div>
      )}
    </aside>
  );
}
