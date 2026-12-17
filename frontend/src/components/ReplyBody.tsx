import { formatDate, formatMoney, localeOf } from "../format";
import { parseReply, type Row } from "../reply";

const STATUS_TEXT = {
  active: { "tr-TR": "Aktif", "en-GB": "Active" },
  frozen: { "tr-TR": "Dondurulmuş", "en-GB": "Frozen" },
  closed: { "tr-TR": "Kapalı", "en-GB": "Closed" },
} as const;

function RowItem({ row, locale }: { row: Row; locale: "tr-TR" | "en-GB" }) {
  const { value } = row;
  const negative = value.kind === "money" && value.amount.startsWith("-");
  return (
    <li className={`ledger-row${row.date ? " dated" : ""}`}>
      {row.date && (
        <time className="ledger-date" dateTime={row.date}>
          {formatDate(row.date, locale)}
        </time>
      )}
      <span className="ledger-label">
        <span>{row.label}</span>
        {row.reference && <span className="ledger-ref">{row.reference}</span>}
      </span>
      {value.kind === "money" && (
        <span className={`ledger-amount${negative ? " out" : ""}`}>
          {formatMoney(value.amount, value.currency, locale)}
        </span>
      )}
      {value.kind === "status" && (
        <span className={`status status-${value.status}`}>
          {STATUS_TEXT[value.status][locale]}
        </span>
      )}
    </li>
  );
}

/**
 * An assistant reply: plain paragraphs, with list lines that carry an amount or a card
 * status set as statement rows (label left, value right, tabular figures).
 */
export default function ReplyBody({ text }: { text: string }) {
  const locale = localeOf(text) as "tr-TR" | "en-GB";
  const blocks = parseReply(text);
  return (
    <div className="reply">
      {blocks.map((block, i) => {
        if (block.kind === "rows") {
          return (
            <ul key={i} className="ledger">
              {block.rows.map((row, j) => (
                <RowItem key={j} row={row} locale={locale} />
              ))}
            </ul>
          );
        }
        // A line ending in ":" right before rows is their caption ("Hesaplarınız:").
        const lines = block.text.split("\n");
        const lastLine = lines[lines.length - 1] ?? "";
        const caption = blocks[i + 1]?.kind === "rows" && lastLine.endsWith(":");
        const body = caption ? lines.slice(0, -1).join("\n").trim() : block.text;
        return (
          <div key={i} className="reply-text">
            {body && <p>{body}</p>}
            {caption && <p className="ledger-caption">{lastLine.slice(0, -1)}</p>}
          </div>
        );
      })}
    </div>
  );
}
