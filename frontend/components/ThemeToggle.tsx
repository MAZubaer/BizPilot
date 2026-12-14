"use client";

// Light / dark switch (lib/theme.ts keeps the theme on <html data-theme> and in localStorage).

import { toggleTheme, useTheme } from "@/lib/theme";
import { MoonIcon, SunIcon } from "./Icons";

export default function ThemeToggle() {
  const theme = useTheme();
  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
      className="lift flex h-11 w-11 shrink-0 items-center justify-center rounded-btn border border-border bg-panel text-text"
    >
      {theme === "dark" ? <SunIcon /> : <MoonIcon />}
    </button>
  );
}
