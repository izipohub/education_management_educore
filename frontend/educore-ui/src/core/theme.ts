/**
 * Light or dark screens: the viewer's choice on this browser, or the device's own setting ("system"). Dark adds the
 * class .app-dark to <html>, which PrimeVue's dark preset (main.ts) and the dark values in styles/main.css follow.
 */
import { ref } from "vue";

export type Theme = "light" | "dark" | "system";
const KEY = "ec-theme";

function read(): Theme {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

export const theme = ref<Theme>(read());

function prefersDark(): boolean {
  return typeof window !== "undefined" && Boolean(window.matchMedia?.("(prefers-color-scheme: dark)").matches);
}

export function isDark(t: Theme = theme.value): boolean {
  return t === "dark" || (t === "system" && prefersDark());
}

export function applyTheme(t: Theme = theme.value) {
  document.documentElement.classList.toggle("app-dark", isDark(t));
}

export function setTheme(t: Theme) {
  theme.value = t;
  try {
    if (t === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, t);
  } catch {
    // kept for this visit only
  }
  applyTheme(t);
}

/** applied before the app mounts, and again when the device's setting changes while on "system" */
export function startTheme() {
  applyTheme();
  window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", () => {
    if (theme.value === "system") applyTheme();
  });
}
