// Home screen, command palette and recent chats. No backend: KPI data is a saved /api/kpis response.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { chainText } from "@/components/AgentTeam";
import CommandPalette from "@/components/CommandPalette";
import KpiCards, { KPI_QUESTIONS } from "@/components/KpiCards";
import RegionChart from "@/components/RegionChart";
import { toCsv } from "@/lib/exportChart";
import { asOfLabel, formatCrore, monthLabel, signedPct } from "@/lib/format";
import { listRecent, loadMessages, saveMessages } from "@/lib/storage";
import type { ChatMessage, Kpis } from "@/lib/types";
import kpisJson from "./fixtures/kpis.json";

const kpis = kpisJson as Kpis;

beforeAll(() => {
  // jsdom has no <dialog> modal or layout APIs; cmdk scrolls the selected item into view.
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.open = false;
    this.dispatchEvent(new Event("close"));
  };
  Element.prototype.scrollIntoView = () => {};
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});
afterEach(cleanup);

describe("format helpers", () => {
  it("formats crore, months, the as-of date and signed percentages", () => {
    expect(formatCrore(1044.66)).toBe("1,044.66");
    expect(formatCrore(257.6)).toBe("257.60");
    expect(monthLabel("2025-01")).toBe("Jan 2025");
    expect(asOfLabel("2026-11-30")).toBe("30 NOV 2026");
    expect(signedPct(-12.17)).toBe("−12.17%");
    expect(signedPct(1.49)).toBe("+1.49%");
  });

  it("builds CSV that a spreadsheet will not run as a formula", () => {
    expect(toCsv([{ a: "=SUM(1)", b: -12.17, c: 'say "hi", ok' }], ["a", "b", "c"])).toBe(
      'a,b,c\n\'=SUM(1),-12.17,"say ""hi"", ok"',
    );
  });
});

describe("KpiCards", () => {
  it("names each card by its visible text, with the final numbers and what a click does", () => {
    render(<KpiCards kpis={kpis} onAsk={() => {}} />);
    const names = [
      "Revenue, Jan – Nov 2026: 1,024 crore. 2025 full year: 1,045 crore. Ask how they compare.",
      "Target missed · 2026 Q3: 82.01% of target. Khulna · Building Materials, 4.04 crore short. Ask which region missed its target.",
      "Fastest growth: +1.49% / month, Consumer Goods, Jan 2025 → Nov 2026. Tiles falling: −12.17% (Jun → Nov 2026). Ask how fast Consumer Goods is growing.",
      "Policy breaches found: 5 purchase orders. 3 approval level · 2 quotations. Ask which orders broke the policy.",
    ];
    // jsdom joins inline parts without spaces (a browser spaces them), so compare without whitespace.
    const squash = (t: string) => t.replace(/\s+/g, "");
    for (const name of names) expect(screen.getByRole("button", { name: (n) => squash(n) === squash(name) })).toBeTruthy();
  });

  it("asks the card's question when clicked", async () => {
    const onAsk = vi.fn();
    render(<KpiCards kpis={kpis} onAsk={onAsk} />);
    const cards = screen.getAllByRole("button");
    await userEvent.click(cards[0]);
    await userEvent.click(cards[1]);
    await userEvent.click(cards[2]);
    await userEvent.click(cards[3]);
    expect(onAsk.mock.calls.map((c) => c[0])).toEqual([
      "How did total revenue for Jan–Nov 2026 compare with 2025?",
      KPI_QUESTIONS.target,
      "How fast are Consumer Goods sales growing per month?",
      KPI_QUESTIONS.policy,
    ]);
  });
});

describe("RegionChart", () => {
  it("switches division, labels every column and has a table view", async () => {
    render(<RegionChart data={kpis.revenue_by_region} />);
    expect(screen.getByRole("heading", { name: "Textiles revenue by region" })).toBeTruthy();
    const chart = screen.getByRole("group", { name: /Textiles revenue by region, Jan 2025 – Nov 2026/ });
    const columns = within(chart).getAllByRole("button").map((b) => b.getAttribute("aria-label"));
    expect(columns[0]).toBe("Chattogram · 257.63 crore · 40.2% of Textiles revenue");
    expect(columns).toHaveLength(4);

    await userEvent.click(screen.getByRole("button", { name: "Consumer Goods" }));
    expect(screen.getByRole("heading", { name: "Consumer Goods revenue by region" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Consumer Goods" }).getAttribute("aria-pressed")).toBe("true");

    await userEvent.click(screen.getByRole("button", { name: "Show as a table" }));
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(5); // header + 4 regions
    expect(within(table).getByRole("rowheader", { name: "Dhaka" })).toBeTruthy();
  });
});

describe("AgentTeam", () => {
  it("describes the fallback chain by provider", () => {
    const chain = kpis.agents.team.find((a) => a.id === "data")!.chain;
    expect(chainText(chain)).toBe("Groq → Qwen → Cloudflare → Gemini"); // data: Cloudflare (same 120b) first
  });
});

describe("CommandPalette", () => {
  const samples = ["Which region missed its sales target last quarter, and by how much?", "Did any purchase orders break the procurement policy?"];

  function open(over: Partial<React.ComponentProps<typeof CommandPalette>> = {}) {
    const props = {
      open: true, onClose: vi.fn(), samples, pastQuestions: ["How fast are Consumer Goods sales growing per month?"],
      actions: [{ id: "new", label: "New chat", run: vi.fn() }], recent: [{ id: "s-abcdefgh12", title: "PO compliance check", updatedAt: 1 }],
      onAsk: vi.fn(), onOpenChat: vi.fn(), ...over,
    };
    render(<CommandPalette {...props} />);
    return props;
  }

  it("lists questions, actions and recent chats", () => {
    open();
    expect(screen.getByText(samples[0])).toBeTruthy();
    expect(screen.getByText("How fast are Consumer Goods sales growing per month?")).toBeTruthy(); // a past question
    expect(screen.getByText("New chat")).toBeTruthy();
    expect(screen.getByText("PO compliance check")).toBeTruthy();
  });

  it("sends a typed question with Enter", async () => {
    const props = open();
    const input = screen.getByRole("combobox");
    await userEvent.type(input, "What is the travel allowance in Sylhet?");
    await userEvent.keyboard("{Enter}");
    expect(props.onAsk).toHaveBeenCalledWith("What is the travel allowance in Sylhet?");
    expect(props.onClose).toHaveBeenCalled();
  });

  it("finds a sample by a word and runs it with the arrow keys", async () => {
    const props = open();
    await userEvent.type(screen.getByRole("combobox"), "target");
    await userEvent.keyboard("{ArrowDown}{Enter}"); // the first item is "Ask BizPilot: target"
    expect(props.onAsk).toHaveBeenCalledWith(samples[0]);
  });

  it("runs actions and opens recent chats", async () => {
    const props = open();
    await userEvent.click(screen.getByText("New chat"));
    expect(props.actions[0].run).toHaveBeenCalled();
    cleanup();
    const again = open();
    await userEvent.click(screen.getByText("PO compliance check"));
    expect(again.onOpenChat).toHaveBeenCalledWith("s-abcdefgh12");
  });
});

describe("recent chats in localStorage", () => {
  beforeEach(() => localStorage.clear());

  const msg = (role: ChatMessage["role"], text: string): ChatMessage => ({
    id: `m-${text}`, role, text, charts: [], sources: [], traces: [], pending: false,
  });

  it("keeps each chat's messages and lists chats newest first, at most 8", () => {
    for (let i = 1; i <= 9; i++) saveMessages(`s-chat000${i}`, [msg("user", `Question ${i}`), msg("assistant", `Answer ${i}`)]);
    const recent = listRecent();
    expect(recent).toHaveLength(8);
    expect(recent[0]).toMatchObject({ id: "s-chat0009", title: "Question 9" });
    expect(recent.at(-1)?.id).toBe("s-chat0002");
    expect(loadMessages("s-chat0005").map((m) => m.text)).toEqual(["Question 5", "Answer 5"]);
    expect(loadMessages("s-chat0001")).toEqual([]); // the oldest chat was forgotten
  });

  it("does not list an empty chat, and reads the older single-chat format", () => {
    saveMessages("s-emptychat", []);
    expect(listRecent()).toEqual([]);
    localStorage.setItem("bizpilot.messages", JSON.stringify({ sessionId: "s-oldchat01", messages: [msg("user", "Old")] }));
    expect(loadMessages("s-oldchat01").map((m) => m.text)).toEqual(["Old"]);
  });
});

describe("count-up and reduced motion", () => {
  it("renders the final number in the DOM (no JavaScript animation needed to read it)", () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q.includes("reduce"), addEventListener() {}, removeEventListener() {} }));
    render(<KpiCards kpis={kpis} onAsk={() => {}} />);
    expect(screen.getAllByText("1,024").length).toBeGreaterThan(0);
    expect(screen.getAllByText("82.01%").length).toBeGreaterThan(0);
    fireEvent.pointerMove(screen.getAllByRole("button")[0], { clientX: 10, clientY: 10 });
    expect(screen.getAllByRole("button")[0].style.getPropertyValue("--rx")).toBe(""); // no tilt under reduced motion
    vi.unstubAllGlobals();
  });
});
