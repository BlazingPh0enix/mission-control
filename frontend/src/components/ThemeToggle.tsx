import { useEffect, useState } from "react";
import { applyTheme, loadTheme, type Theme } from "../lib/theme";

const OPTIONS: [Theme, string][] = [
  ["light", "☀ Light"],
  ["dark", "☾ Dark"],
  ["system", "◐ System"],
];

/** Tri-state theme switch (Duck.ai pattern, §4.5 of MIGRATION.md). */
export default function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>("system");

  useEffect(() => setTheme(loadTheme()), []);

  // follow the OS while in system mode
  useEffect(() => {
    if (theme !== "system") return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => applyTheme("system");
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, [theme]);

  return (
    <div className="flex overflow-hidden rounded-lg border border-zinc-300 text-xs
                    dark:border-zinc-700">
      {OPTIONS.map(([value, label]) => (
        <button
          key={value}
          onClick={() => { setTheme(value); applyTheme(value); }}
          className={
            "px-2 py-1 transition " +
            (theme === value
              ? "bg-emerald-600 font-semibold text-white"
              : "text-zinc-500 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800")
          }
        >
          {label}
        </button>
      ))}
    </div>
  );
}
