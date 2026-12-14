// Number formatting for charts and the trace panel (Bangladeshi taka: lakh and crore).

const LAKH = 1e5;
const CRORE = 1e7;

/** Columns that hold taka amounts, e.g. revenue_bdt, amount_bdt, target_bdt, gap_bdt. */
export function isMoneyKey(key: string): boolean {
  return /bdt|taka|revenue|amount|cost|price|spend/i.test(key);
}

/** Columns that hold percentages, e.g. attainment_pct, change_pct. */
export function isPercentKey(key: string): boolean {
  return /pct|percent|share/i.test(key);
}

function trim(n: number, digits: number): string {
  return n.toFixed(digits).replace(/\.?0+$/, "");
}

/** BDT in lakh / crore. compact: "25.8 Cr", "4.5 L" (axes); full: "BDT 25.76 crore" (tooltips). */
export function formatBDT(value: number, compact = false): string {
  const sign = value < 0 ? "-" : "";
  const abs = Math.abs(value);
  if (abs >= CRORE) return `${sign}${compact ? "" : "BDT "}${trim(abs / CRORE, compact ? 1 : 2)} ${compact ? "Cr" : "crore"}`;
  if (abs >= LAKH) return `${sign}${compact ? "" : "BDT "}${trim(abs / LAKH, compact ? 1 : 2)} ${compact ? "L" : "lakh"}`;
  return `${sign}${compact ? "" : "BDT "}${formatNumber(abs)}`;
}

/** Indian digit grouping: 2,57,63,26,639. */
export function formatNumber(value: number, maxDigits = 2): string {
  return value.toLocaleString("en-IN", { maximumFractionDigits: maxDigits });
}

/** Format a chart value by its column name. */
export function formatValue(key: string, value: unknown, compact = false): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return value == null ? "–" : String(value);
  if (isMoneyKey(key)) return formatBDT(value, compact);
  if (isPercentKey(key)) return `${trim(value, compact ? 0 : 2)}%`;
  if (compact && Math.abs(value) >= LAKH) return formatBDT(value, true); // big counts: "12.5 L"
  return formatNumber(value);
}

/** "840 ms" or "7.9 s". */
export function formatMs(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${trim(ms / 1000, 1)} s`;
}

/** Column name for people: "revenue_bdt" -> "Revenue (BDT)". */
export function labelFor(key: string): string {
  const words = key.replace(/_bdt$/i, "").replace(/_pct$/i, "").replace(/_/g, " ").trim();
  const unit = isMoneyKey(key) ? " (BDT)" : isPercentKey(key) ? " (%)" : "";
  return words.charAt(0).toUpperCase() + words.slice(1) + unit;
}

/** Crore with Indian grouping and fixed decimals: 1044.66 -> "1,044.66", 257.6 -> "257.60". */
export function formatCrore(crore: number, digits = 2): string {
  return crore.toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2025-01" -> "Jan 2025". */
export function monthLabel(month: string): string {
  const [year, m] = month.split("-");
  return `${MONTHS[Number(m) - 1] ?? m} ${year}`;
}

/** "2026-11-30" -> "30 NOV 2026". */
export function asOfLabel(isoDate: string): string {
  const [year, m, day] = isoDate.split("-");
  return `${Number(day)} ${(MONTHS[Number(m) - 1] ?? m).toUpperCase()} ${year}`;
}

/** "-12.17" -> "−12.17%" with a real minus sign; "+1.49%" for growth. */
export function signedPct(value: number, digits = 2): string {
  const text = Math.abs(value).toFixed(digits);
  return `${value < 0 ? "\u2212" : "+"}${text}%`;
}
