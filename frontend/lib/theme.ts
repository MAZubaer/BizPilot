"use client";

// The theme lives on <html data-theme> (set before paint by app/layout.tsx; dark by default) and is
// saved in localStorage when possible. A tiny store so the header switch and the command palette agree.

import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
const KEY = "bizpilot.theme";
const listeners = new Set<() => void>();

export function getTheme(): Theme {
  return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
}

export function setTheme(theme: Theme): void {
  document.documentElement.setAttribute("data-theme", theme);
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // not saved; the theme still changes for this page
  }
  listeners.forEach((notify) => notify());
}

export function toggleTheme(): void {
  setTheme(getTheme() === "dark" ? "light" : "dark");
}

function subscribe(notify: () => void) {
  listeners.add(notify);
  return () => listeners.delete(notify);
}

export function useTheme(): Theme {
  return useSyncExternalStore(subscribe, getTheme, () => "dark");
}
