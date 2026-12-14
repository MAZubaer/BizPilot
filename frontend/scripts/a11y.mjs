// Accessibility checks of the running app (npm run a11y; needs `npm run dev` on port 3000, no backend):
//   1. axe-core (WCAG 2.2 A/AA + best practices) on the main screens, dark and light;
//   2. a keyboard-only walkthrough (home → palette → ask → chart → chips → approve → trace → replay,
//      plus both drawers), checking that every focus stop shows a focus ring;
//   3. reduced motion: nothing animates or tilts, count-ups show their final values at once;
//   4. layout shift (CLS) of the home and chat screens while they load, motion on.
// Every API call is answered from tests/fixtures (chat and approve as SSE streams): no LLM is called.
// Exit code 1 on any serious/critical axe issue, a focus stop without a ring, or a motion problem.

import AxeBuilder from "@axe-core/playwright";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const fixture = async (name) => JSON.parse(await readFile(new URL(`../tests/fixtures/${name}`, import.meta.url), "utf8"));
const CHAT = await fixture("conversation.json");
const TRACES = await fixture("traces.json");
const KPIS = await fixture("kpis.json");
const msg = (id) => CHAT.messages.find((m) => m.id === id);
const SAMPLES = CHAT.messages.filter((m) => m.role === "user").map((m) => m.text);

// ------------------------------------------------------------------ mocked API (no LLM)
const sse = (events) => events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join("");
const QUESTION = "Prepare a one-page sales review for management for Q3 2026.";
const APPROVAL = { ...msg("a5").approval };
delete APPROVAL.state; // the stream sends the report without the card's state
const ASK_DONE = msg("a5").done;
const APPROVE_DONE = {
  request_id: "5a6c2b7f4c9e4d1a3f8b0c2d4e6f7a8b", status: "done", total_tokens: 0, total_ms: 120,
  unverified_numbers: [], unverified_citations: [], report: { id: APPROVAL.report_id, title: APPROVAL.title, status: "approved" },
};
const ASK_STREAM = sse([
  ...TRACES.report.map((r) => ["trace", r]),
  ["token", { text: "Here is Q3 2026 revenue by region. The draft review is waiting for your approval." }],
  ["chart", msg("a1").charts[0]],
  ["sources", msg("a4").sources],
  ["approval", APPROVAL],
  ["done", ASK_DONE],
]);
const APPROVE_STREAM = sse([
  ...TRACES.reportResume.map((r) => ["trace", r]),
  ["token", { text: "The Q3 2026 sales review was approved and saved." }],
  ["done", APPROVE_DONE],
]);
const ROWS = { [ASK_DONE.request_id]: TRACES.report, [APPROVE_DONE.request_id]: TRACES.reportResume };
for (const m of CHAT.messages) if (m.done) ROWS[m.done.request_id] = m.traces;

async function newPage(browser, { width = 1440, theme = "dark", motion = "reduce", chat = false, touch = width < 1024 } = {}) {
  const context = await browser.newContext({
    viewport: { width, height: width >= 1024 ? 900 : 844 },
    reducedMotion: motion,
    colorScheme: theme,
    ...(touch ? { hasTouch: true, isMobile: true } : {}),
  });
  await context.addInitScript(
    ([t, saved]) => {
      try {
        localStorage.setItem("bizpilot.theme", t);
        if (!saved) return;
        localStorage.setItem("bizpilot.session_id", saved.sessionId);
        localStorage.setItem(`bizpilot.chat.${saved.sessionId}`, JSON.stringify(saved));
        localStorage.setItem("bizpilot.recent", JSON.stringify([{ id: saved.sessionId, title: saved.messages[0].text, updatedAt: Date.now() }]));
      } catch {}
    },
    [theme, chat ? CHAT : null],
  );
  const stream = (body) => (route) => route.fulfill({ status: 200, headers: { "content-type": "text/event-stream" }, body });
  await context.route(/\/api\/chat(\?|$)/, stream(ASK_STREAM));
  await context.route(/\/api\/approve(\?|$)/, stream(APPROVE_STREAM));
  await context.route(/\/api\/health/, (route) => route.abort());
  await context.route(/\/api\/kpis/, (route) => route.fulfill({ json: KPIS }));
  await context.route(/\/api\/samples/, (route) => route.fulfill({ json: { questions: SAMPLES } }));
  await context.route(/\/api\/traces/, (route) => {
    const id = new URL(route.request().url()).searchParams.get("request_id");
    return route.fulfill({ json: { request_id: id, traces: ROWS[id] ?? [] } });
  });
  const page = await context.newPage();
  await page.goto(BASE, { waitUntil: "networkidle" });
  await (chat ? page.getByRole("log").getByText(CHAT.messages[0].text) : page.getByText(/DATA AS OF/)).waitFor();
  return { context, page };
}

let failures = 0;
const fail = (text) => {
  failures++;
  console.log(`    ✗ ${text}`);
};

// ------------------------------------------------------------------ 1. axe
const SCREENS = [
  { name: "home", width: 1440 },
  { name: "home", width: 390 },
  { name: "palette", width: 1440, setup: async (p) => { await p.keyboard.press("Control+k"); await p.getByRole("combobox").waitFor(); } },
  { name: "chat + agent graph", width: 1440, chat: true },
  {
    name: "chat, charts as tables", width: 1440, chat: true,
    setup: async (p) => { for (const b of await p.getByRole("button", { name: "Show as a table" }).all()) await b.click(); },
  },
  { name: "chat", width: 768, chat: true },
  { name: "chat", width: 390, chat: true },
  { name: "trace drawer", width: 390, chat: true, setup: async (p) => { await p.getByRole("button", { name: "Open agent trace" }).click(); await p.locator("dialog[open]").waitFor(); } },
  { name: "menu drawer", width: 390, chat: true, setup: async (p) => { await p.getByRole("button", { name: "Open menu" }).click(); await p.locator("dialog[open]").waitFor(); } },
];
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

async function axe(browser) {
  console.log("1. axe-core (WCAG 2.2 A/AA + best practices)");
  for (const theme of ["dark", "light"]) {
    for (const screen of SCREENS) {
      const { context, page } = await newPage(browser, { width: screen.width, theme, chat: screen.chat });
      if (screen.setup) await screen.setup(page);
      const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
      const bad = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
      const minor = result.violations.filter((v) => !bad.includes(v));
      const label = `${screen.name} ${screen.width} ${theme}`;
      console.log(`  ${bad.length ? "✗" : "✓"} ${label}: ${result.passes.length} rules pass, ${bad.length} serious/critical, ${minor.length} minor, ${result.incomplete.length} need review`);
      for (const v of [...bad, ...minor]) {
        const line = `[${v.impact}] ${v.id}: ${v.help} (${v.nodes.length}×) e.g. ${v.nodes[0].target.join(" ")}`;
        if (bad.includes(v)) fail(line);
        else console.log(`    · ${line}`);
      }
      await context.close();
    }
  }
}

// ------------------------------------------------------------------ 2. keyboard walkthrough
/** The focused element's name and whether a focus ring shows on it (or on its box, up to 3 parents). */
function focused() {
  const el = document.activeElement;
  if (!el || el === document.body) return { name: "(nothing)", ring: false };
  const hasRing = (e) => {
    const s = getComputedStyle(e);
    return s.outlineStyle !== "none" && parseFloat(s.outlineWidth) >= 1;
  };
  let ring = false;
  for (let e = el, i = 0; e && i < 4; e = e.parentElement, i++) if (hasRing(e)) ring = true;
  const name = (el.getAttribute("aria-label") || el.labels?.[0]?.textContent || el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 60);
  return { name: `${el.tagName.toLowerCase()} "${name}"`, ring };
}

async function keyboard(browser) {
  console.log("\n2. Keyboard-only walkthrough (1440, dark)");
  const stops = [];
  const { context, page } = await newPage(browser, { width: 1440 });
  const press = async (key) => {
    await page.keyboard.press(key);
    const f = await page.evaluate(focused);
    stops.push(f);
    return f;
  };
  const tabTo = async (pattern, key = "Tab", max = 80) => {
    for (let i = 0; i < max; i++) {
      const f = await press(key);
      if (pattern.test(f.name)) return f;
    }
    throw new Error(`Never reached ${pattern} with ${key}`);
  };
  const step = (text) => console.log(`  ✓ ${text}`);

  const first = await press("Tab");
  if (!/Skip to content/.test(first.name)) fail(`first Tab stop is ${first.name}, expected the skip link`);
  else step("first Tab stop: Skip to content");
  await tabTo(/^textarea "Ask BizPilot"/); // every stop of the home screen, down to the question box
  step(`home: ${stops.length} Tab stops (header, sidebar, KPI cards, region chart, question box)`);

  await page.keyboard.press("Control+k");
  const inBox = await page
    .waitForFunction(() => document.activeElement?.getAttribute("role") === "combobox", null, { timeout: 3000 })
    .then(() => true, () => false);
  if (!inBox) fail("Ctrl+K did not focus the palette's search box");
  await page.keyboard.type(QUESTION);
  await page.keyboard.press("Enter");
  await page.getByText("Awaiting your approval").waitFor();
  const asked = await page.getByRole("log").getByText(QUESTION).count();
  if (!asked) fail("the typed question was not the one asked");
  step("palette: Ctrl+K, typed the question, Enter asked it (mocked stream: chart, sources, approval)");
  await page.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA");
  step("focus returned to the question box when the answer finished");

  await tabTo(/Show as a table/, "Shift+Tab");
  await page.keyboard.press("Enter");
  await page.getByRole("region", { name: /^Data for / }).waitFor();
  step("chart: Shift+Tab to “Show as a table”, Enter shows the table");

  await tabTo(/Procurement Policy · §3\.1/);
  await page.keyboard.press("Enter");
  await page.getByText(/^Procurement Policy, Section 3\.1/).waitFor();
  step("source chip: Enter opens the snippet");

  await tabTo(/^button "Approve"/);
  await page.keyboard.press("Enter");
  await page.getByRole("status").filter({ hasText: /^Approved$/ }).waitFor();
  step("approval: Tab to Approve, Enter approved the report (mocked stream)");
  await page.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA");

  await tabTo(/View trace/, "Shift+Tab");
  await page.keyboard.press("Enter");
  await tabTo(/^button "Replay"/);
  await page.keyboard.press("Enter");
  await page.getByText(/^Replay · /).waitFor();
  step("trace: View trace, then Tab to Replay in the panel, Enter replays the run");
  await context.close();

  // Drawers on a phone: open with Enter, close with Escape, focus goes back to the button.
  const phone = await newPage(browser, { width: 390, chat: true });
  for (const name of ["Open menu", "Open agent trace"]) {
    await phone.page.getByRole("button", { name }).focus();
    await phone.page.keyboard.press("Enter");
    await phone.page.locator("dialog[open]").waitFor();
    const inside = await phone.page.evaluate(() => Boolean(document.activeElement?.closest("dialog[open]")));
    await phone.page.keyboard.press("Escape");
    await phone.page.locator("dialog[open]").waitFor({ state: "detached" }).catch(() => {});
    const back = await phone.page.evaluate(() => document.activeElement?.getAttribute("aria-label"));
    if (!inside || back !== name) fail(`${name}: focus inside ${inside}, back on “${back}”`);
    else step(`${name} (390): Enter opens it with focus inside, Escape closes it, focus back on the button`);
  }
  await phone.context.close();

  const noRing = stops.filter((s) => !s.ring && s.name !== "(nothing)");
  console.log(`  ${noRing.length ? "✗" : "✓"} ${stops.length} focus stops, ${noRing.length} without a visible focus ring`);
  for (const s of [...new Set(noRing.map((s) => s.name))]) fail(`no focus ring: ${s}`);
}

// ------------------------------------------------------------------ 3. reduced motion
async function reducedMotion(browser) {
  console.log("\n3. Reduced motion");
  for (const chat of [false, true]) {
    const { context, page } = await newPage(browser, { chat, width: 1440 });
    const card = chat ? page.locator("section[id^=report-]").first() : page.getByRole("button", { name: /^Revenue,/ });
    await card.hover({ position: { x: 40, y: 40 } });
    const report = await page.evaluate(() => {
      const transformOf = (sel) => [...document.querySelectorAll(sel)].map((e) => getComputedStyle(e).transform);
      const countUps = [...document.querySelectorAll(".inline-grid")].map((g) => [g.children[0]?.textContent, g.children[1]?.textContent]);
      return {
        animations: document.getAnimations().map((a) => a.animationName ?? a.constructor.name),
        tilted: [...transformOf(".tilt"), ...transformOf(".graph-3d"), ...transformOf(".graph-node")].filter((t) => t !== "none").length,
        countUpsNotFinal: countUps.filter(([final, shown]) => final !== shown).length,
        countUps: countUps.length,
      };
    });
    const screen = chat ? "chat + graph" : "home";
    const ok = !report.animations.length && !report.tilted && !report.countUpsNotFinal;
    console.log(
      `  ${ok ? "✓" : "✗"} ${screen}: ${report.animations.length} running animations, ${report.tilted} tilted elements under the pointer` +
        (chat ? "" : `, ${report.countUps - report.countUpsNotFinal}/${report.countUps} numbers final at once`),
    );
    if (!ok) fail(`${screen}: ${JSON.stringify(report)}`);
    await context.close();
  }
}

// ------------------------------------------------------------------ 4. layout shift
async function layoutShift(browser) {
  console.log("\n4. Layout shift while loading (motion on: count-ups, entrances, web fonts)");
  for (const chat of [false, true]) {
    const { context: ctx, page } = await newPage(browser, { chat, motion: "no-preference" });
    // buffered: also counts the shifts that happened before this line, from the first paint on.
    await page.evaluate(() => {
      window.__cls = 0;
      new PerformanceObserver((list) => {
        for (const e of list.getEntries()) if (!e.hadRecentInput) window.__cls += e.value;
      }).observe({ type: "layout-shift", buffered: true });
    });
    await page.waitForTimeout(2500); // count-ups (1.2 s) and entrances finish
    const cls = await page.evaluate(() => window.__cls);
    const ok = cls < 0.1; // web.dev "good"
    console.log(`  ${ok ? "✓" : "✗"} ${chat ? "chat" : "home"}: CLS ${cls.toFixed(4)} (good is below 0.1)`);
    if (!ok) fail(`CLS ${cls}`);
    await ctx.close();
  }
}

const browser = await chromium.launch();
try {
  await axe(browser);
  await keyboard(browser);
  await reducedMotion(browser);
  await layoutShift(browser);
} finally {
  await browser.close();
}
console.log(failures ? `\n${failures} problem(s).` : "\nNo problems found.");
process.exit(failures ? 1 : 0);
