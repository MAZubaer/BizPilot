"use client";

// The whole app: header, sidebar | chat | trace panel, footer. On small screens the sidebar
// and the trace panel become drawers. Renders in the browser only (it reads localStorage).

import { use, useEffect, useState } from "react";
import { browser } from "react-dom";
import { getSamples } from "@/lib/api";
import { useChat } from "@/lib/useChat";
import ChatWindow from "./ChatWindow";
import Drawer from "./Drawer";
import { LogoMark, MenuIcon, TraceIcon } from "./Icons";
import Sidebar from "./Sidebar";
import ThemeToggle from "./ThemeToggle";
import TracePanel from "./TracePanel";

const WIDE = "(min-width: 1280px)"; // the trace panel is a column from Tailwind's xl breakpoint

export default function BizPilotApp() {
  use(browser("The chat session and messages are kept in localStorage."));
  const chat = useChat();
  const [samples, setSamples] = useState<string[] | null>(null);
  const [samplesFailed, setSamplesFailed] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);

  useEffect(() => {
    getSamples()
      .then(setSamples)
      .catch(() => setSamplesFailed(true));
  }, []);

  function pick(question: string) {
    setMenuOpen(false);
    chat.send(question);
  }

  function showTrace(id: string) {
    chat.showTrace(id);
    if (!window.matchMedia(WIDE).matches) setTraceOpen(true);
  }

  const sidebar = (
    <Sidebar
      samples={samples}
      samplesFailed={samplesFailed}
      busy={chat.busy}
      onPick={pick}
      onNewChat={() => {
        setMenuOpen(false);
        chat.newChat();
      }}
    />
  );

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center gap-2 border-b border-border bg-surface px-3 py-2 sm:px-4">
        <button
          type="button"
          onClick={() => setMenuOpen(true)}
          aria-label="Open menu"
          className="rounded-lg p-2 text-muted hover:bg-surface-2 hover:text-fg lg:hidden"
        >
          <MenuIcon />
        </button>
        <LogoMark className="h-8 w-8 shrink-0" />
        <h1 className="min-w-0 truncate font-semibold text-fg">
          BizPilot<span className="hidden font-normal text-muted sm:inline"> · AI Copilot for Business</span>
        </h1>
        <span className="ml-auto hidden rounded-full border border-warn-border bg-warn-bg px-2.5 py-0.5 text-xs font-medium text-warn-fg md:inline">
          Demo data: Nobo Industries Ltd.
        </span>
        <span className="ml-auto rounded-full border border-warn-border bg-warn-bg px-2 py-0.5 text-xs font-medium text-warn-fg md:hidden">
          Demo data
        </span>
        <button
          type="button"
          onClick={() => setTraceOpen(true)}
          aria-label="Open agent trace"
          className="rounded-lg p-2 text-muted hover:bg-surface-2 hover:text-fg xl:hidden"
        >
          <TraceIcon />
        </button>
        <ThemeToggle />
      </header>

      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-72 shrink-0 border-r border-border bg-surface lg:block">{sidebar}</aside>
        <main className="min-w-0 flex-1">
          <ChatWindow
            messages={chat.messages}
            busy={chat.busy}
            status={chat.status}
            samples={samples}
            samplesFailed={samplesFailed}
            tracedId={chat.traced?.id}
            onSend={chat.send}
            onDecide={chat.decide}
            onShowTrace={showTrace}
          />
        </main>
        <aside aria-label="Agent trace" className="hidden w-80 shrink-0 border-l border-border bg-surface xl:block">
          <TracePanel message={chat.traced} />
        </aside>
      </div>

      <footer className="border-t border-border bg-surface px-4 py-1.5 text-center text-xs text-muted">
        Demo project with fictional data. Not affiliated with any company.
      </footer>

      <Drawer open={menuOpen} side="left" label="Menu" onClose={() => setMenuOpen(false)}>
        {sidebar}
      </Drawer>
      <Drawer open={traceOpen} side="right" label="Agent trace" onClose={() => setTraceOpen(false)}>
        <TracePanel message={chat.traced} />
      </Drawer>
    </div>
  );
}
