import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useBuildStore } from "../lib/store";
import ShipViewer from "./ShipViewer";

type PanelTab = "ship" | "build" | "saved" | "parts" | "mods" | "profile";

const ROLES = ["", "engine", "tank", "command", "decoupler", "parachute", "power",
  "antenna", "science", "rcs", "docking", "heat_shield"];

function Table({ headers, rows }: { headers: string[]; rows: (string | number)[][] }) {
  if (rows.length === 0) return <p className="px-1 py-3 text-xs text-zinc-400">Nothing yet.</p>;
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

/** Right-hand panel: current build, saved builds, parts, mods, profile (phase 4). */
export default function BuildPanel() {
  const [tab, setTab] = useState<PanelTab>("ship");
  const qc = useQueryClient();

  const { build, report, set: setBuild, clear } = useBuildStore();
  const [saveName, setSaveName] = useState("");
  const [partQuery, setPartQuery] = useState("");
  const [role, setRole] = useState("");
  const [profileDraft, setProfileDraft] = useState({ game_mode: "career", unlocked_tech: "",
                                            preferences: "" });

  const saveBuild = useMutation({
    mutationFn: () => api.post<{ id: number }>("/api/builds",
      { build, report, name: saveName.trim() || null }),
    onSuccess: () => {
      setSaveName("");
      void qc.invalidateQueries({ queryKey: ["builds"] });
    },
  });

  const { data: saved } = useQuery({
    queryKey: ["builds"],
    queryFn: () => api.get<{ id: number; name: string; mission: string;
                             total_dv: number | null; status: string;
                             outcome: string }[]>("/api/builds"),
    enabled: tab === "saved",
  });

  const { data: parts, refetch: searchParts } = useQuery({
    queryKey: ["parts", partQuery, role],
    queryFn: () => api.get<{ name: string; title: string; mod: string;
                             mass_t: number; thrust_kn?: number }[]>(
      `/api/parts?query=${encodeURIComponent(partQuery)}&role=${role}`),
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
  const [loadedProfile, setLoadedProfile] = useState(false);
  if (profile && tab === "profile" && !loadedProfile) {
    setProfileDraft({ game_mode: profile.game_mode ?? "career",
                      unlocked_tech: profile.unlocked_tech ?? "",
                      preferences: profile.preferences ?? "" });
    setLoadedProfile(true);
  }

  const saveProfile = useMutation({
    mutationFn: () => api.put("/api/profile", profileDraft),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["profile"] }),
  });

  const stages = report?.stages ?? [];
  const tabs: [PanelTab, string][] = [["ship", "3D"], ["build", "Stages"],
    ["saved", "Saved"], ["parts", "Parts"], ["mods", "Mods"], ["profile", "Profile"]];

  return (
    <div className="flex h-full w-[24rem] shrink-0 flex-col overflow-y-auto border-l
                    border-zinc-200 p-3 dark:border-zinc-800">
      <div className="mb-3 flex gap-1 text-xs">
        {tabs.map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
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

      {tab === "ship" && (
        <div className="space-y-2">
          <ShipViewer />
          {build && (
            <button
              onClick={clear}
              className="w-full rounded-lg border border-zinc-300 px-3 py-1.5 text-xs
                         hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
            >
              Clear viewer
            </button>
          )}
        </div>
      )}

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
                  placeholder="Save as…"
                  className="min-w-0 flex-1 rounded-lg border border-zinc-300 px-2 py-1.5
                             text-xs dark:border-zinc-700 dark:bg-zinc-900"
                />
                <button
                  onClick={() => saveBuild.mutate()}
                  disabled={saveBuild.isPending || !saveName.trim()}
                  className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white
                             transition hover:bg-emerald-500 disabled:opacity-60"
                >
                  Save
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {tab === "saved" && (
        <Table
          headers={["Id", "Name", "Mission", "Δv", "Status"]}
          rows={(saved ?? []).map((b) => [
            b.id, b.name ?? "", b.mission ?? "",
            b.total_dv ? Math.round(b.total_dv).toLocaleString() : "—", b.status,
          ])}
        />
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
              className="min-w-0 flex-1 rounded-lg border border-zinc-300 px-2 py-1.5
                         text-xs dark:border-zinc-700 dark:bg-zinc-900"
            />
            <select
              value={role}
              onChange={(e) => setRole(e.target.value)}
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
            <Table
              headers={["Name", "Title", "Mod", "Mass", "Thrust"]}
              rows={parts.map((p) => [
                p.name, p.title, p.mod,
                `${p.mass_t} t`,
                p.thrust_kn ? `${Math.round(p.thrust_kn)} kN` : "—",
              ])}
            />
          )}
        </div>
      )}

      {tab === "mods" && (
        <Table
          headers={["Mod", "Installed", "Latest", "KSP"]}
          rows={(mods ?? []).map((m) => [m.identifier, m.version, m.latest, m.ksp_max])}
        />
      )}

      {tab === "profile" && (
        <div className="space-y-2 text-xs">
          <select
            value={profileDraft.game_mode}
            onChange={(e) => setProfileDraft({ ...profileDraft, game_mode: e.target.value })}
            className="w-full rounded-lg border border-zinc-300 px-2 py-1.5
                       dark:border-zinc-700 dark:bg-zinc-900"
          >
            {["career", "science", "sandbox"].map((m) => <option key={m}>{m}</option>)}
          </select>
          <input
            value={profileDraft.unlocked_tech}
            onChange={(e) => setProfileDraft({ ...profileDraft, unlocked_tech: e.target.value })}
            placeholder="Unlocked tech nodes (comma-separated)"
            className="w-full rounded-lg border border-zinc-300 px-2 py-1.5
                       dark:border-zinc-700 dark:bg-zinc-900"
          />
          <textarea
            value={profileDraft.preferences}
            onChange={(e) => setProfileDraft({ ...profileDraft, preferences: e.target.value })}
            placeholder="Preferences"
            className="w-full resize-none rounded-lg border border-zinc-300 px-2 py-1.5
                       dark:border-zinc-700 dark:bg-zinc-900"
          />
          <button
            onClick={() => saveProfile.mutate()}
            disabled={saveProfile.isPending}
            className="w-full rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white
                       transition hover:bg-emerald-500 disabled:opacity-60"
          >
            {saveProfile.isPending ? "Saving…" : "Save profile"}
          </button>
        </div>
      )}
    </div>
  );
}
