import { useSyncExternalStore } from "react";

export type Theme = "system" | "light" | "dark";

const KEY = "kinbudget-theme";
/** The key from before the rename. theme-init.js still reads it; any new choice replaces it. */
const OLD_KEY = "homepulse-theme";

export const THEMES: Theme[] = ["system", "light", "dark"];

/** Applies and stores the choice. "system" removes the attribute so the OS setting decides. */
export function setTheme(theme: Theme) {
  const root = document.documentElement;
  if (theme === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", theme);
  listeners.forEach((listener) => listener());
  try {
    localStorage.removeItem(OLD_KEY);
    if (theme === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, theme);
  } catch {
    // Storage can be blocked; the choice then lasts until the page closes.
  }
}

const listeners = new Set<() => void>();
const dark = () => window.matchMedia("(prefers-color-scheme: dark)");

function subscribe(listener: () => void) {
  listeners.add(listener);
  dark().addEventListener("change", listener);
  return () => {
    listeners.delete(listener);
    dark().removeEventListener("change", listener);
  };
}

/** The saved choice, kept in step wherever it is changed. */
export const useTheme = () => useSyncExternalStore(subscribe, () => document.documentElement.getAttribute("data-theme") ?? "system") as Theme;

/** Whether the screen is dark now, whether chosen or from the device. */
export const useIsDark = () => {
  const theme = useTheme();
  const device = useSyncExternalStore(subscribe, () => dark().matches);
  return theme === "system" ? device : theme === "dark";
};
