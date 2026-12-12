/* Pre-paint theme: runs as an external same-origin script because the CSP
   forbids inline scripts (script-src 'self'). Keeps the first paint in the
   right colour scheme. */
try {
  var t = localStorage.theme;
  if (t === "dark" || (t !== "light" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches)) {
    document.documentElement.classList.add("dark");
  }
} catch (e) { /* localStorage unavailable */ }
