// Turns a reply's text into blocks: paragraphs, and "statement" rows for list lines that
// carry a value ("- market: 1490.25 TRY", "- 2026-12-10  Rent: -9500.00 TRY",
// "- Debit card ending 4821: active"). Anything that does not match stays plain text, so
// a reply the model words differently still renders correctly.

export type RowValue =
  | { kind: "money"; amount: string; currency: string }
  | { kind: "status"; status: CardStatus; text: string }
  | { kind: "text"; text: string };

export type CardStatus = "active" | "frozen" | "closed";

export interface Row {
  date: string | null;
  label: string;
  /** Masked identifier in the label, e.g. "TR** **** **** **** **** 1011". */
  reference: string | null;
  value: RowValue;
}

export type Block = { kind: "text"; text: string } | { kind: "rows"; rows: Row[] };

const LIST_LINE = /^\s*[-•*]\s+(.+?):\s+(.+?)\s*$/;
const MONEY = /^([+\-−]?\d[\d.,]*)\s+([A-Z]{3})$/;
const DATE_PREFIX = /^(\d{4}-\d{2}-\d{2})\s+(.+)$/;
const REFERENCE = /^(.+?)\s*\(([^)]*\*[^)]*)\)$/;

const STATUSES: Record<string, CardStatus> = {
  active: "active",
  aktif: "active",
  frozen: "frozen",
  dondurulmuş: "frozen",
  closed: "closed",
  kapalı: "closed",
};

function parseValue(raw: string): RowValue {
  const [, amount, currency] = MONEY.exec(raw) ?? [];
  if (amount && currency) return { kind: "money", amount: amount.replace("−", "-"), currency };
  const status = STATUSES[raw.toLowerCase()];
  if (status) return { kind: "status", status, text: raw };
  return { kind: "text", text: raw };
}

export function parseRow(line: string): Row | null {
  const [, rawLabel, rawValue] = LIST_LINE.exec(line) ?? [];
  if (!rawLabel || !rawValue) return null;
  const value = parseValue(rawValue);
  if (value.kind === "text") return null; // ordinary bullet text, not a statement row
  let label = rawLabel;
  let date: string | null = null;
  const [, datePart, afterDate] = DATE_PREFIX.exec(label) ?? [];
  if (datePart && afterDate) [date, label] = [datePart, afterDate];
  let reference: string | null = null;
  const [, name, ref] = REFERENCE.exec(label) ?? [];
  if (name && ref) [label, reference] = [name, ref];
  return { date, label: label.trim(), reference, value };
}

export function parseReply(text: string): Block[] {
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    const body = paragraph.join("\n").trim();
    if (body) blocks.push({ kind: "text", text: body });
    paragraph = [];
  };
  for (const line of text.split("\n")) {
    const row = parseRow(line);
    if (row) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.kind === "rows") last.rows.push(row);
      else blocks.push({ kind: "rows", rows: [row] });
    } else {
      paragraph.push(line);
    }
  }
  flush();
  return blocks;
}
