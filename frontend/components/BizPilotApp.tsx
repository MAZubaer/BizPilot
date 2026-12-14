"use client";

// The whole app. An empty chat shows the home screen (KPIs, chart, agent team); a conversation
// shows the chat with the trace panel. The sidebar and the trace panel become drawers on small
// screens. Ctrl+K / ⌘K opens the command palette. Renders in the browser only (it reads localStorage).

import { use, useCallback, useEffect, useState } from "react";
import { browser } from "react-dom";
import { getKpis, getSamples } from "@/lib/api";
import { columnsOf } from "@/lib/chartData";
import { downloadCsv } from "@/lib/exportChart";
import { listRecent, loadMessages } from "@/lib/storage";
import { prefersStill } from "@/lib/motion";
import { getTheme, toggleTheme } from "@/lib/theme";
import type { Kpis } from "@/lib/types";
import { useChat } from "@/lib/useChat";
import AppHeader from "./AppHeader";
import ChatWindow from "./ChatWindow";
import CommandPalette, { type PaletteAction } from "./CommandPalette";
import Drawer from "./Drawer";
import Home from "./Home";
import Sidebar from "./Sidebar";
import TracePanel from "./TracePanel";

const WIDE = "(min-width: 1280px)"; // the trace panel is a column from Tailwind's xl breakpoint
const SIDEBAR = "(min-width: 1024px)"; // the sidebar is a column from lg

/** Every question asked in this browser's recent chats (for the palette's fuzzy search). */
function pastQuestions(): string[] {
  const texts = listRecent().flatMap((c) =>
    loadMessages(c.id).filter((m) => m.role === "user").map((m) => m.text.trim()),
  );
  // Approval decisions are shown as user messages too ("Approved: …"); they are not questions.
  return [...new Set(texts.filter((t) => t && !/^(Approved|Rejected): /.test(t)))].slice(0, 40);
}

export default function BizPilotApp() {
  use(browser("The chat session and messages are kept in localStorage."));
  const chat = useChat();
  const [samples, setSamples] = useState<string[] | null>(null);
  const [samplesFailed, setSamplesFailed] = useState(false);
  const [kpis, setKpis] = useState<Kpis | null>(null);
  const [kpisFailed, setKpisFailed] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [traceOpen, setTraceOpen] = useState(false);
  const [palette, setPalette] = useState<{ open: boolean; past: string[] }>({ open: false, past: [] });

  const fetchKpis = useCallback(() => {
    getKpis()
      .then(setKpis)
      .catch(() => setKpisFailed(true));
  }, []);

  useEffect(() => {
    getSamples()
      .then(setSamples)
      .catch(() => setSamplesFailed(true));
    fetchKpis();
  }, [fetchKpis]);

  function retryKpis() {
    setKpisFailed(false);
    fetchKpis();
  }

  // Ctrl+K / ⌘K anywhere opens (or closes) the palette.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => ({ open: !p.open, past: p.open ? p.past : pastQuestions() }));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // A drawer whose content is now shown inline (the window got wider) closes itself.
  useEffect(() => {
    if (!window.matchMedia) return;
    const wide = matchMedia(WIDE);
    const sidebar = matchMedia(SIDEBAR);
    const onWide = () => wide.matches && setTraceOpen(false);
    const onSidebar = () => sidebar.matches && setMenuOpen(false);
    wide.addEventListener("change", onWide);
    sidebar.addEventListener("change", onSidebar);
    return () => {
      wide.removeEventListener("change", onWide);
      sidebar.removeEventListener("change", onSidebar);
    };
  }, []);

  const openPalette = () => setPalette({ open: true, past: pastQuestions() });

  function ask(question: string) {
    setMenuOpen(false);
    chat.send(question);
  }

  function newChat() {
    setMenuOpen(false);
    chat.newChat();
  }

  function openChat(id: string) {
    setMenuOpen(false);
    chat.openChat(id);
  }

  function showTrace(id: string) {
    chat.showTrace(id);
    if (!window.matchMedia(WIDE).matches) setTraceOpen(true);
  }

  // Palette actions that make sense right now.
  const actions: PaletteAction[] = [
    { id: "new", label: "New chat", run: newChat },
    { id: "theme", label: getTheme() === "dark" ? "Switch to light theme" : "Switch to dark theme", run: toggleTheme },
  ];
  const pendingReport = chat.messages.find((m) => m.approval?.state === "pending")?.approval;
  if (pendingReport) {
    actions.push({
      id: "report",
      label: `Open pending report: ${pendingReport.title}`,
      run: () => {
        const card = document.getElementById(`report-${pendingReport.report_id}`);
        card?.scrollIntoView({ behavior: prefersStill() ? "auto" : "smooth", block: "center" });
        card?.focus({ preventScroll: true });
      },
    });
  }
  const lastAnswer = [...chat.messages].reverse().find((m) => m.role === "assistant" && (m.done || m.traces.length));
  if (lastAnswer) actions.push({ id: "trace", label: "View last agent trace", run: () => showTrace(lastAnswer.id) });
  const lastChart = [...chat.messages].reverse().flatMap((m) => m.charts).at(-1);
  if (lastChart) {
    actions.push({
      id: "export",
      label: "Export last chart (CSV)",
      run: () => downloadCsv(lastChart.data, columnsOf(lastChart), lastChart.title ?? "bizpilot-chart"),
    });
  }

  const inChat = chat.messages.length > 0;
  const chatTitle = chat.messages.find((m) => m.role === "user")?.text;

  const sidebar = (
    <Sidebar
      samples={samples}
      samplesFailed={samplesFailed}
      busy={chat.busy}
      recent={chat.recent}
      currentId={chat.sessionId}
      onPick={ask}
      onNewChat={newChat}
      onOpenChat={openChat}
    />
  );

  return (
    <div className="flex h-dvh flex-col">
      <a
        href="#main"
        className="sr-only z-50 rounded-btn bg-cyan px-4 py-3 font-semibold text-on-cyan focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        Skip to content
      </a>
      <AppHeader
        chatTitle={inChat ? chatTitle : undefined}
        onOpenMenu={() => setMenuOpen(true)}
        onOpenPalette={openPalette}
        onOpenTrace={inChat ? () => setTraceOpen(true) : undefined}
      />

      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-[272px] shrink-0 border-r border-border bg-panel-2 lg:block">{sidebar}</aside>
        <main id="main" tabIndex={-1} className="flex min-w-0 flex-1 flex-col outline-none">
          {inChat ? (
            <ChatWindow
              messages={chat.messages}
              busy={chat.busy}
              status={chat.status}
              tracedId={chat.traced?.id}
              onSend={chat.send}
              onDecide={chat.decide}
              onShowTrace={showTrace}
            />
          ) : (
            <Home kpis={kpis} kpisFailed={kpisFailed} busy={chat.busy} onAsk={ask} onRetryKpis={retryKpis} />
          )}
        </main>
        {inChat && (
          <aside aria-label="Agent trace" className="hidden w-[380px] shrink-0 border-l border-border bg-panel-2 xl:block">
            <TracePanel message={chat.traced} />
          </aside>
        )}
      </div>

      <Drawer open={menuOpen} side="left" label="Menu" onClose={() => setMenuOpen(false)}>
        {sidebar}
      </Drawer>
      <Drawer open={traceOpen} side="right" label="Agent trace" onClose={() => setTraceOpen(false)}>
        <TracePanel message={chat.traced} />
      </Drawer>
      <CommandPalette
        open={palette.open}
        onClose={() => setPalette((p) => ({ ...p, open: false }))}
        samples={samples ?? []}
        pastQuestions={palette.past}
        actions={actions}
        recent={chat.recent}
        onAsk={ask}
        onOpenChat={openChat}
      />
    </div>
  );
}
