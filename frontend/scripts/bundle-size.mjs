// Production bundle size (npm run size, after npm run build). Reads the prerendered page
// (.next/server/app/index.html): the JS, CSS and fonts it loads first, raw and gzipped, and the
// chunks that load only later (html-to-image, imported when someone exports a PNG).

import { readFile, readdir } from "node:fs/promises";
import { gzipSync } from "node:zlib";

const NEXT = new URL("../.next/", import.meta.url);
const html = await readFile(new URL("server/app/index.html", NEXT), "utf8");
const first = new Set([...html.matchAll(/(?:src|href)="\/_next\/(static\/[^"?]+)/g)].map((m) => m[1]));

const kb = (n) => `${(n / 1024).toFixed(1)} KB`;
async function measure(path) {
  const bytes = await readFile(new URL(path, NEXT));
  return { path, raw: bytes.length, gzip: gzipSync(bytes).length, text: bytes.toString("latin1") };
}

const chunks = await Promise.all((await readdir(new URL("static/chunks/", NEXT))).map((f) => measure(`static/chunks/${f}`)));
const fonts = await Promise.all([...first].filter((p) => p.startsWith("static/media/")).map(measure));

const rows = [];
const total = { js: [0, 0], css: [0, 0], font: [0, 0], later: [0, 0] };
for (const c of [...chunks, ...fonts].sort((a, b) => b.raw - a.raw)) {
  const kind = c.path.endsWith(".css") ? "css" : c.path.startsWith("static/media/") ? "font" : "js";
  const loaded = first.has(c.path) ? "first load" : "later";
  const note = c.text.includes("fontEmbedCSS") ? "html-to-image (PNG export)" : c.text.includes("react-dom") ? "React DOM" : "";
  const bucket = loaded === "later" ? total.later : total[kind];
  bucket[0] += c.raw;
  bucket[1] += c.gzip;
  rows.push([c.path.split("/").at(-1), kind, loaded, kb(c.raw), kb(c.gzip), note]);
}

console.log(["file", "type", "loaded", "raw", "gzip", "note"].join("\t"));
for (const r of rows) console.log(r.join("\t"));
console.log("");
console.log(`First load JS : ${kb(total.js[0])} raw, ${kb(total.js[1])} gzip`);
console.log(`First load CSS: ${kb(total.css[0])} raw, ${kb(total.css[1])} gzip`);
console.log(`Fonts (preload): ${kb(total.font[0])} (woff2, already compressed)`);
console.log(`Loaded later  : ${kb(total.later[0])} raw, ${kb(total.later[1])} gzip`);
