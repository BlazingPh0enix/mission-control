export type Theme = "light" | "dark" | "system";

/** Apply a theme to <html>: light removes the class, dark adds it, system follows
 * the OS preference live. Persisted in localStorage (device-level, §4.5). */
export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  const dark = theme === "dark" ||
    (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  root.classList.toggle("dark", dark);
  localStorage.setItem("theme", theme);
}

export function loadTheme(): Theme {
  const stored = localStorage.getItem("theme");
  return stored === "light" || stored === "dark" || stored === "system"
    ? stored : "system";
}
