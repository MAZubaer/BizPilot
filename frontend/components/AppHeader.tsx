"use client";

// Top bar: menu (small screens), spinning logo, name, demo-data badge, the search button that opens
// the command palette, the agents' status and the theme switch. On the conversation screen it also
// shows the chat's title and a button for the trace drawer (below the xl breakpoint).

import { HexLogo, MenuIcon, SearchIcon, TraceIcon } from "./Icons";
import ThemeToggle from "./ThemeToggle";

type Props = {
  chatTitle?: string;
  onOpenMenu: () => void;
  onOpenPalette: () => void;
  onOpenTrace?: () => void; // only in a conversation
};

/** "⌘K" on Apple devices, "Ctrl K" elsewhere. */
export function shortcutLabel(): string {
  const nav = navigator as Navigator & { userAgentData?: { platform?: string } };
  const platform = nav.userAgentData?.platform ?? navigator.platform ?? "";
  return /mac|iphone|ipad/i.test(platform) ? "⌘K" : "Ctrl K";
}

const iconButton =
  "lift flex h-11 w-11 shrink-0 items-center justify-center rounded-btn border border-border bg-panel text-text";

export default function AppHeader({ chatTitle, onOpenMenu, onOpenPalette, onOpenTrace }: Props) {
  const shortcut = shortcutLabel();
  return (
    <header className="relative z-20 flex items-center gap-3 border-b border-border bg-[var(--header-glass)] px-3 py-2.5 backdrop-blur sm:gap-4 sm:px-6">
      <button type="button" onClick={onOpenMenu} aria-label="Open menu" className={`${iconButton} lg:hidden`}>
        <MenuIcon />
      </button>

      <div className="flex shrink-0 items-center gap-2.5">
        <HexLogo spin className="h-[30px] w-[30px]" />
        <span className="font-display text-lg font-semibold">BizPilot</span>
        <span className="hidden text-[13px] text-muted xl:inline">AI Copilot for Business</span>
      </div>

      <span className="hidden shrink-0 rounded-full border border-amber-border bg-amber-bg px-2 py-0.5 font-mono text-[11px] text-amber-text sm:inline">
        Demo data: Nobo Industries Ltd.
      </span>
      {chatTitle && <span className="hidden min-w-0 truncate text-[13px] text-muted 2xl:inline">{chatTitle}</span>}

      <div className="flex-1" />

      <button
        type="button"
        onClick={onOpenPalette}
        aria-keyshortcuts="Control+K Meta+K"
        className="lift hidden h-10 w-72 min-w-0 items-center gap-2.5 rounded-btn border border-border bg-panel px-3 text-left text-muted pointer-coarse:h-11 lg:flex"
      >
        <SearchIcon className="h-4 w-4 shrink-0" />
        <span className="flex-1 truncate">Search or ask anything…</span>
        <kbd className="rounded-md border border-border-strong px-1.5 font-mono text-[11px]">{shortcut}</kbd>
      </button>
      <button type="button" onClick={onOpenPalette} aria-label={`Search or ask (${shortcut})`} className={`${iconButton} lg:hidden`}>
        <SearchIcon />
      </button>

      {/* Static on purpose: checking the models live (/api/health/llm) would spend LLM tokens on every page load. */}
      <span className="hidden shrink-0 items-center gap-2 text-xs text-muted lg:flex">
        <span className="anim-pulse h-2 w-2 rounded-full bg-cyan" aria-hidden />
        Agents ready
      </span>

      {onOpenTrace && (
        <button type="button" onClick={onOpenTrace} aria-label="Open agent trace" className={`${iconButton} xl:hidden`}>
          <TraceIcon />
        </button>
      )}
      <ThemeToggle />
    </header>
  );
}
