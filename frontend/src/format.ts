const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["year", 365 * 24 * 3600],
  ["month", 30 * 24 * 3600],
  ["week", 7 * 24 * 3600],
  ["day", 24 * 3600],
  ["hour", 3600],
  ["minute", 60],
];

/** "just now", "5 minutes ago", "yesterday", ... */
export function relativeTime(iso: string, now: number = Date.now()): string {
  const seconds = (new Date(iso).getTime() - now) / 1000;
  if (Number.isNaN(seconds)) return "";
  if (Math.abs(seconds) < 45) return "just now";
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit);
  }
  return relative.format(Math.round(seconds / 60), "minute");
}

export function clockTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

export function customerLabel(c: { id: string; segment: string; preferred_language: string }) {
  return `${c.id} · ${c.segment} · ${c.preferred_language.toUpperCase()}`;
}

/** Turkish letters in a reply mean it is written in Turkish: format its numbers that way. */
export function localeOf(text: string): string {
  return /[çğıöşüÇĞİÖŞÜ]/.test(text) ? "tr-TR" : "en-GB";
}

/**
 * "-1450.25", "TRY" -> "−1.450,25 TRY" (tr-TR) / "−1,450.25 TRY" (en-GB). The currency code
 * stays visible; a true minus sign keeps columns of amounts aligned.
 */
export function formatMoney(amount: string, currency: string, locale: string): string {
  const value = Number(amount.replace(",", "."));
  if (!Number.isFinite(value)) return `${amount} ${currency}`;
  const digits = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Math.abs(value));
  return `${value < 0 ? "−" : ""}${digits} ${currency}`;
}

/** "2026-12-10" -> "10 Ara 2026" / "10 Dec 2026". */
export function formatDate(iso: string, locale: string): string {
  const date = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });
}
