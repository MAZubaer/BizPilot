// Chart exports: CSV from the data (no library) and PNG of the rendered card (html-to-image,
// loaded only when someone clicks "PNG", so it is not in the first page load).

import type { Row } from "./types";

function download(href: string, filename: string): void {
  const a = document.createElement("a");
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/** "Textiles revenue by region" -> "textiles-revenue-by-region". */
export function fileName(title: string, fallback = "bizpilot-chart"): string {
  const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return slug || fallback;
}

function csvCell(value: unknown): string {
  const text = value == null ? "" : String(value);
  // Quote when needed; a leading = + - @ is prefixed so spreadsheets do not run it as a formula.
  const safe = /^[=+\-@]/.test(text) && Number.isNaN(Number(text)) ? `'${text}` : text;
  return /[",\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

export function toCsv(rows: Row[], columns: string[]): string {
  return [columns.map(csvCell).join(","), ...rows.map((r) => columns.map((c) => csvCell(r[c])).join(","))].join("\n");
}

export function downloadCsv(rows: Row[], columns: string[], title: string): void {
  const blob = new Blob([toCsv(rows, columns)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  download(url, `${fileName(title)}.csv`);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** PNG of a card. Parts marked data-export-skip (the toolbar buttons) are left out of the image. */
export async function downloadPng(node: HTMLElement, title: string): Promise<void> {
  const { toPng } = await import("html-to-image");
  const background = getComputedStyle(document.body).backgroundColor;
  const keep = (n: Node) => !(n instanceof HTMLElement && n.dataset.exportSkip !== undefined);
  const url = await toPng(node, { backgroundColor: background, pixelRatio: 2, cacheBust: true, filter: keep });
  download(url, `${fileName(title)}.png`);
}
