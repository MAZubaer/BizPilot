// Stage 3: hand-built charts (no chart library) and the restyled conversation.
// Data: tests/fixtures/conversation.json (the same mocked chat the screenshot script uses).
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import ChartCard from "@/components/ChartCard";
import MessageBubble from "@/components/MessageBubble";
import { splitNotChecked, verifiedLabel } from "@/lib/answer";
import { fitsColumns, niceTicks, pieSlices, shapeOf, viewsFor, xText } from "@/lib/chartData";
import type { ChartSpec, ChatMessage } from "@/lib/types";
import pkg from "../package.json";
import fixture from "./fixtures/conversation.json";

afterEach(cleanup);

const messages = fixture.messages as ChatMessage[];
const byId = (id: string) => messages.find((m) => m.id === id)!;
const barSpec = byId("a1").charts[0];
const lineSpec = byId("a2").charts[0];
const pieSpec = byId("a3").charts[0];
const noop = () => {};

describe("chart helpers", () => {
  it("offers only the views that fit the data", () => {
    expect(viewsFor(barSpec)).toEqual(["bar", "pie", "table"]); // regions: parts of a whole, no time axis
    expect(viewsFor(lineSpec)).toEqual(["bar", "line", "table"]); // months: no donut
    expect(viewsFor(pieSpec)).toEqual(["bar", "pie", "table"]);
    const pct: ChartSpec = { ...barSpec, series: [{ dataKey: "attainment_pct", name: "" }], data: [{ region: "Dhaka", attainment_pct: 101 }] } as ChartSpec;
    expect(viewsFor(pct)).toEqual(["bar", "table"]); // percentages are not parts of a whole
  });

  it("uses 3D columns only for one series, up to 8 categories and no negatives", () => {
    expect(fitsColumns(shapeOf(barSpec))).toBe(true);
    const many = { ...barSpec, data: Array.from({ length: 9 }, (_, i) => ({ region: `R${i}`, revenue_bdt: i + 1 })) } as ChartSpec;
    expect(fitsColumns(shapeOf(many))).toBe(false);
    const negative = { ...barSpec, data: [{ region: "A", revenue_bdt: -5 }] } as ChartSpec;
    expect(fitsColumns(shapeOf(negative))).toBe(false);
  });

  it("folds pie slices past 8 into Other, and picks round axis ticks", () => {
    const shape = shapeOf({ type: "pie", nameKey: "p", dataKey: "v", data: Array.from({ length: 10 }, (_, i) => ({ p: `P${i}`, v: 10 })) });
    const slices = pieSlices(shape);
    expect(slices).toHaveLength(8);
    expect(slices[7]).toMatchObject({ label: "Other", value: 30 });
    expect(niceTicks(0, 42.5)).toEqual([0, 10, 20, 30, 40, 50]);
    expect(xText("2026-03")).toBe("Mar 2026");
    expect(xText("2026-03", true)).toBe("Mar");
  });
});

describe("ChartCard", () => {
  it("draws 3D columns with full labels and switches to a table and a donut", async () => {
    render(<ChartCard spec={barSpec} />);
    expect(screen.queryByText(/recharts/i)).toBeNull();
    const chattogram = screen.getByRole("button", { name: /^Chattogram · BDT 257\.63 crore · 40\.2% of total$/ });
    expect(chattogram).toBeTruthy();

    await userEvent.click(screen.getByRole("button", { name: "Show as a table" }));
    const table = screen.getByRole("table");
    expect(within(table).getByRole("rowheader", { name: "Chattogram" })).toBeTruthy();
    expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["Region", "Revenue (BDT)", "Share"]);

    await userEvent.click(screen.getByRole("button", { name: "Show as a donut" }));
    // Named by its visible text plus the exact value (jsdom drops the spaces a browser adds between parts).
    const squash = (t: string) => t.replace(/\s+/g, "");
    const dhaka = "Dhaka: 204.2 Cr (BDT 204.21 crore), 31.8% of the total";
    expect(screen.getByRole("button", { name: (n) => squash(n) === squash(dhaka) })).toBeTruthy();
  });

  it("exports the chart data as CSV", async () => {
    const createObjectURL = vi.fn(() => "blob:test");
    Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<ChartCard spec={barSpec} />);
    await userEvent.click(screen.getByRole("button", { name: "Export Textiles revenue by region as CSV" }));
    const blob = (createObjectURL.mock.calls[0] as unknown as [Blob])[0];
    expect((await blob.text()).split("\n")[1]).toBe("Chattogram,2576326639");
    expect(click).toHaveBeenCalled();
    click.mockRestore();
  });

  it("reads line points with the arrow keys", () => {
    render(<ChartCard spec={lineSpec} />);
    const plot = screen.getByRole("group", { name: /line chart/ });
    fireEvent.focus(plot);
    expect(plot.textContent).toContain("Nov 2026: Revenue (BDT) BDT 25.92 crore");
    fireEvent.keyDown(plot, { key: "Home" });
    fireEvent.keyDown(plot, { key: "ArrowRight" });
    fireEvent.keyDown(plot, { key: "ArrowRight" });
    expect(plot.textContent).toContain("Mar 2026: Revenue (BDT) BDT 42.48 crore");
  });

  it("uses horizontal bars with written values for more than 8 categories", () => {
    const data = Array.from({ length: 12 }, (_, i) => ({ product: `Product ${i + 1}`, revenue_bdt: (i + 1) * 1e6 }));
    render(<ChartCard spec={{ type: "bar", title: "Revenue by product", xKey: "product", series: [{ dataKey: "revenue_bdt", name: "" }], data }} />);
    expect(screen.getByRole("button", { name: "Show as bars" })).toBeTruthy();
    const list = screen.getByRole("list", { name: "Revenue by product" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(12);
    expect(within(list).getByText("1.2 Cr")).toBeTruthy();
  });
});

describe("answers", () => {
  it("splits Not checked lines out of the answer, word for word", () => {
    const { body, notChecked } = splitNotChecked("Yes.\n\n- **Not checked:** vendor status - no data.\nDone.");
    expect(body).toBe("Yes.\n\nDone.");
    expect(notChecked).toEqual(["vendor status - no data."]);
  });

  it("shows ✓ only when nothing is unverified, naming citations when the answer cites sources", () => {
    expect(verifiedLabel(byId("a1"))).toBe("numbers verified");
    expect(verifiedLabel(byId("a4"))).toBe("numbers and citations verified");
    expect(verifiedLabel(byId("a3"))).toBeNull(); // "40%" was not verified
    expect(verifiedLabel({ ...byId("a1"), error: "Connection lost, try again." })).toBeNull();
  });

  it("renders a table answer with its Not checked box, chips and meta row", () => {
    render(<MessageBubble message={byId("a4")} busy={false} selected={false} onDecide={noop} onRetry={noop} onShowTrace={noop} />);
    expect(screen.getByRole("table").textContent).toContain("12,40,000");
    expect(screen.getByText(/vendor conflicts of interest/).textContent).toContain("Not checked:");
    expect(screen.getByText("✓ numbers and citations verified")).toBeTruthy();
    expect(screen.getByText("34,112 tokens")).toBeTruthy();
    expect(screen.getByText("Other sections searched (2)")).toBeTruthy();
  });

  it("shows the amber warning instead of a ✓ when a number was not verified", () => {
    render(<MessageBubble message={byId("a3")} busy={false} selected={false} onDecide={noop} onRetry={noop} onShowTrace={noop} />);
    expect(screen.queryByText(/✓/)).toBeNull();
    expect(screen.getByText(/Could not verify/).parentElement?.textContent).toContain("40%");
  });

  it("shows a pending report with its pulsing status and Approve / Reject", () => {
    render(<MessageBubble message={byId("a5")} busy={false} selected={false} onDecide={noop} onRetry={noop} onShowTrace={noop} />);
    expect(screen.getByRole("status").textContent).toBe("Awaiting your approval");
    expect(screen.getByText("rep_40240887a73f")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Approve" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reject" })).toBeTruthy();
  });
});

describe("dependencies", () => {
  it("has no chart library (charts are CSS and SVG)", () => {
    expect(Object.keys({ ...pkg.dependencies, ...pkg.devDependencies })).not.toContain("recharts");
  });
});
