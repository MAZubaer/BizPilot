// Screenshots of the running app at 1440, 1024, 768 and 390 px, dark and light, plus layout checks.
// 768 and 390 are emulated as touch devices (tablet, phone) and also check tap targets (44 px).
// Shots: the home screen, a conversation (mocked chat from tests/fixtures/conversation.json with
// a 3D bar chart, a line chart, a donut, a table answer and a pending approval card, loaded the
// way a reload restores a saved chat), the command palette, and the agent graph of the table
// answer (doc → data with a fallback) finished and mid-run. Mid-run is Replay with GET /api/traces
// mocked and Playwright's fake clock stopped after two stages (data agent active).
// Graph shots keep motion on (the 3D tilt shows at 1440); at 390 they emulate a touch phone,
// where the graph is flat.
//
//   1. Start the backend (port 8000) and `npm run dev` (port 3000).
//   2. npm run screenshots              (or BASE_URL=http://localhost:3000 node scripts/screenshots.mjs)
//
// Writes PNGs to frontend/screenshots/ (git-ignored) and prints, per shot, any horizontal page
// overflow and any overlapping text. It never sends a chat: POSTs to /api/chat and /api/approve
// are blocked, so no LLM is called. Motion is reduced (except in graph shots), so count-ups show
// their final values.

import { mkdir, readFile } from "node:fs/promises";
import { chromium } from "playwright";

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const OUT = new URL("../screenshots/", import.meta.url);
const WIDTHS = [1440, 1024, 768, 390];
const HEIGHTS = { 1440: 900, 1024: 768, 768: 1024, 390: 844 };
const THEMES = ["dark", "light"];
const CHAT = JSON.parse(await readFile(new URL("../tests/fixtures/conversation.json", import.meta.url), "utf8"));
const TRACED = CHAT.messages.find((m) => m.id === "a4"); // the table answer: doc → data, data agent falls back
const STAGE_MS = 1200; // lib/useReplay.ts

/** Runs in the page: elements sticking out to the right, text boxes that overlap (inside `root`) and,
 *  on touch screens, controls smaller than 44 x 44 px (chart marks excepted: the Table view has them). */
function layoutProblems([root, touch]) {
  const width = document.documentElement.clientWidth;
  const problems = [];
  if (document.documentElement.scrollWidth > width) problems.push(`page scrolls sideways (${document.documentElement.scrollWidth} > ${width})`);

  const scrollsX = (el) => {
    for (let p = el.parentElement; p; p = p.parentElement) {
      const o = getComputedStyle(p).overflowX;
      if (o === "auto" || o === "scroll" || o === "hidden" || o === "clip") return true;
    }
    return false;
  };
  const visible = (el) => {
    const closed = el.closest("details:not([open])"); // a closed <details> shows only its summary
    if (closed && !el.closest("summary")) return false;
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return s.visibility !== "hidden" && s.display !== "none" && Number(s.opacity) > 0 && r.width > 0 && r.height > 0;
  };
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ""} "${(el.textContent ?? "").trim().slice(0, 40)}"`;

  // Elements whose text has its own box (a direct, non-empty text node).
  const texts = [...document.querySelectorAll(`${root} *`)].filter(
    (el) => !el.closest("[aria-hidden=true] svg, svg") && visible(el) &&
      [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()),
  );
  for (const el of texts) {
    const r = el.getBoundingClientRect();
    if (r.right > width + 1 && !scrollsX(el)) problems.push(`off the right edge: ${name(el)}`);
  }
  for (let i = 0; i < texts.length; i++) {
    for (let j = i + 1; j < texts.length; j++) {
      const a = texts[i], b = texts[j];
      if (a.contains(b) || b.contains(a)) continue;
      const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
      const w = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left);
      const h = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
      if (w > 2 && h > 2) problems.push(`text overlaps: ${name(a)} / ${name(b)}`);
    }
  }
  if (touch) {
    const controls = document.querySelectorAll(
      `${root} :is(button, a[href], summary, input, textarea, select, [role=option], [tabindex]:not([tabindex="-1"]))`,
    );
    for (const el of controls) {
      if (!visible(el) || el.closest("[data-mark], .md, .sr-only")) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 43.5 || r.height < 43.5) problems.push(`tap target ${Math.round(r.width)}x${Math.round(r.height)}: ${name(el)}`);
    }
  }
  return problems.slice(0, 15);
}

async function shoot(browser, theme, width, mode = "home") {
  const graph = mode.startsWith("graph");
  const touch = width < 1024;
  const context = await browser.newContext({
    viewport: { width, height: HEIGHTS[width] },
    deviceScaleFactor: 1,
    reducedMotion: graph ? "no-preference" : "reduce",
    colorScheme: theme,
    ...(touch ? { hasTouch: true, isMobile: true } : {}), // phone or tablet: no tilt, flat graph
  });
  await context.addInitScript(
    ([t, chat]) => {
      try {
        localStorage.setItem("bizpilot.theme", t);
        if (!chat) return;
        // A saved chat, exactly as lib/storage.ts writes it (no request is made to show it).
        localStorage.setItem("bizpilot.session_id", chat.sessionId);
        localStorage.setItem(`bizpilot.chat.${chat.sessionId}`, JSON.stringify(chat));
        const title = chat.messages[0].text;
        localStorage.setItem("bizpilot.recent", JSON.stringify([{ id: chat.sessionId, title, updatedAt: Date.now() }]));
      } catch {}
    },
    [theme, mode === "home" || mode === "palette" ? null : CHAT],
  );
  // Never start a chat or a model call from a screenshot run. Saved traces come from the fixture.
  await context.route(/\/api\/(chat|approve|health\/llm)/, (route) => route.abort());
  await context.route(/\/api\/traces/, (route) =>
    route.fulfill({ json: { request_id: TRACED.done.request_id, traces: TRACED.traces } }),
  );
  const page = await context.newPage();
  if (graph) await page.clock.install(); // timers run normally until paused below
  await page.goto(BASE, { waitUntil: "networkidle" });
  const ready = mode === "home" || mode === "palette" ? page.getByText(/DATA AS OF/) : page.getByRole("log").getByText(CHAT.messages[0].text);
  await ready.waitFor({ timeout: 15000 });

  // Graph shots: open the table answer's trace (a drawer below 1280 px), wait for its finished state.
  const panel = width >= 1280 ? "aside[aria-label='Agent trace']" : "dialog[open]";
  if (graph) {
    await page.getByRole("button", { name: "View trace" }).nth(3).click();
    await page.locator(panel).getByText("Done · 30.9 s · all checks passed").waitFor();
    if (mode === "graph-run") {
      const now = await page.evaluate(() => Date.now());
      await page.clock.pauseAt(now + 1000);
      await page.locator(panel).getByRole("button", { name: "Replay" }).click();
      // One stage at a time: React sets the next stage's timer only after it re-renders.
      for (const node of ["supervisor", "doc", "data"]) {
        if (node !== "supervisor") await page.clock.runFor(STAGE_MS);
        await page.locator(`${panel} [data-node="${node}"][data-state="active"]`).waitFor();
      }
    }
  }

  // Grow the window by the hidden height of the scroller (main, or the trace panel) so one screenshot shows everything.
  const extra = await page.evaluate((scope) => {
    const scrollers = [...document.querySelectorAll(`${scope} *`)].filter(
      (el) => /auto|scroll/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight,
    );
    return Math.max(0, ...scrollers.map((el) => el.scrollHeight - el.clientHeight));
  }, graph ? panel : "main");
  const base = page.viewportSize().height;
  await page.setViewportSize({ width, height: base + Math.ceil(extra) });
  await page.waitForTimeout(graph ? 1200 : 400); // charts measure their new width; entrances finish

  const label = `${mode}-${width}-${theme}`;
  let note = "";
  if (mode === "palette") {
    await page.keyboard.press("Control+k");
    await page.getByRole("combobox").waitFor();
    await page.keyboard.type("target");
  }
  await page.screenshot({ path: new URL(`${label}.png`, OUT).pathname.replace(/^\/(\w:)/, "$1") });
  const root = mode === "palette" ? "dialog[open]" : graph ? panel : "body";
  const problems = await page.evaluate(layoutProblems, [root, touch]);
  if (graph) {
    // The platform's transform: tilted with a fine pointer, "none" (flat) on the touch phone.
    const tilt = await page.locator(`${panel} .graph-3d`).evaluate((el) => getComputedStyle(el).transform);
    note = tilt === "none" ? "  [flat graph]" : "  [3D graph]";
  }
  await context.close();
  return { label, note, problems };
}

await mkdir(OUT, { recursive: true });
const browser = await chromium.launch();
let failed = 0;
try {
  const runs = [];
  for (const mode of ["home", "palette", "chat", "graph-done"]) for (const theme of THEMES) for (const width of WIDTHS) runs.push([theme, width, mode]);
  for (const theme of THEMES) for (const width of [1440, 390]) runs.push([theme, width, "graph-run"]);
  for (const [theme, width, mode] of runs) {
    const { label, note, problems } = await shoot(browser, theme, width, mode);
    console.log(`${problems.length ? "✗" : "✓"} ${label}.png${note}${problems.length ? "" : "  (no overflow, no overlapping text)"}`);
    for (const p of problems) console.log(`    ${p}`);
    failed += problems.length ? 1 : 0;
  }
} finally {
  await browser.close();
}
console.log(`Screenshots in ${OUT.pathname}`);
process.exit(failed ? 1 : 0);
