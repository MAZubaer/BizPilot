// Screenshots of the running app at 1440 and 390 px, dark and light, plus layout checks.
//
//   1. Start the backend (port 8000) and `npm run dev` (port 3000).
//   2. npm run screenshots              (or BASE_URL=http://localhost:3000 node scripts/screenshots.mjs)
//
// Writes PNGs to frontend/screenshots/ (git-ignored) and prints, per shot, any horizontal page
// overflow and any overlapping text. It never sends a chat: POSTs to /api/chat and /api/approve
// are blocked, so no LLM is called. Motion is reduced, so count-ups show their final values.

import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const OUT = new URL("../screenshots/", import.meta.url);
const WIDTHS = [1440, 390];
const THEMES = ["dark", "light"];

/** Runs in the page: elements sticking out to the right, and text boxes that overlap. */
function layoutProblems() {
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
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return s.visibility !== "hidden" && s.display !== "none" && Number(s.opacity) > 0 && r.width > 0 && r.height > 0;
  };
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ""} "${(el.textContent ?? "").trim().slice(0, 40)}"`;

  // Elements whose text has its own box (a direct, non-empty text node).
  const texts = [...document.querySelectorAll("body *")].filter(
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
  return problems.slice(0, 15);
}

async function shoot(browser, theme, width, { palette = false } = {}) {
  const context = await browser.newContext({
    viewport: { width, height: width >= 1024 ? 900 : 844 },
    deviceScaleFactor: 1,
    reducedMotion: "reduce",
    colorScheme: theme,
  });
  await context.addInitScript((t) => {
    try {
      localStorage.setItem("bizpilot.theme", t);
    } catch {}
  }, theme);
  // Never start a chat or a model call from a screenshot run.
  await context.route(/\/api\/(chat|approve|health\/llm)/, (route) => route.abort());
  const page = await context.newPage();
  await page.goto(BASE, { waitUntil: "networkidle" });
  await page.getByText(/DATA AS OF/).waitFor({ timeout: 15000 });

  // Grow the window to the content's height so one screenshot shows the whole page.
  const height = await page.evaluate(() => {
    const scroller = document.querySelector("main > div");
    const header = document.querySelector("header");
    return Math.ceil((header?.offsetHeight ?? 0) + (scroller?.scrollHeight ?? document.body.scrollHeight));
  });
  await page.setViewportSize({ width, height: Math.max(height, width >= 1024 ? 900 : 844) });

  let label = `home-${width}-${theme}`;
  if (palette) {
    await page.keyboard.press("Control+k");
    await page.getByRole("combobox").waitFor();
    await page.keyboard.type("target");
    label = `palette-${width}-${theme}`;
  }
  await page.screenshot({ path: new URL(`${label}.png`, OUT).pathname.replace(/^\/(\w:)/, "$1") });
  const problems = palette ? [] : await page.evaluate(layoutProblems);
  await context.close();
  return { label, problems };
}

await mkdir(OUT, { recursive: true });
const browser = await chromium.launch();
let failed = 0;
try {
  const runs = [];
  for (const theme of THEMES) for (const width of WIDTHS) runs.push([theme, width, {}]);
  runs.push(["dark", 1440, { palette: true }], ["light", 390, { palette: true }]);
  for (const [theme, width, opts] of runs) {
    const { label, problems } = await shoot(browser, theme, width, opts);
    console.log(`${problems.length ? "✗" : "✓"} ${label}.png${problems.length ? "" : "  (no overflow, no overlapping text)"}`);
    for (const p of problems) console.log(`    ${p}`);
    failed += problems.length ? 1 : 0;
  }
} finally {
  await browser.close();
}
console.log(`Screenshots in ${OUT.pathname}`);
process.exit(failed ? 1 : 0);
