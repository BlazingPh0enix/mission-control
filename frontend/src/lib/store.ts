import { create } from "zustand";

export type BuildJson = Record<string, unknown> | null;
export type ReportJson = {
  stages: { label: string; dv_vac: number; dv_asl: number; twr_start: number;
            burn_time_s: number }[];
  total_dv_vac: number;
  launch_twr: number;
  warnings: string[];
} | null;

/** The build currently shown in the right-hand panel. */
interface BuildState {
  build: BuildJson;
  report: ReportJson;
  set: (build: BuildJson, report: ReportJson) => void;
  clear: () => void;
}

export const useBuildStore = create<BuildState>((set) => ({
  build: null,
  report: null,
  set: (build, report) => set({ build, report }),
  clear: () => set({ build: null, report: null }),
}));
