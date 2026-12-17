import type { Message } from "../types";

/** Warnings worth noticing while developing the assistant. */
const HIGHLIGHTED_WARNINGS = new Set(["intent_llm_fallback", "possible_secret"]);

function pretty(value: unknown): string {
  if (value === undefined) return "—";
  return JSON.stringify(value, null, 2);
}

/** Developer panel: how the assistant arrived at this reply. */
export default function MessageDetails({ message }: { message: Message }) {
  const { meta } = message;
  const handledBy = meta.handled_by ?? [];
  const warnings = meta.warnings ?? [];
  const toolCalls = meta.tool_calls ?? [];

  return (
    <details className="details">
      <summary>
        Details
        {warnings.some((w) => HIGHLIGHTED_WARNINGS.has(w)) && (
          <span className="dot" aria-label="has warnings" />
        )}
      </summary>
      <dl className="details-grid">
        <dt>Intent</dt>
        <dd>
          <code>{message.intent ?? "—"}</code>
        </dd>
        <dt>Handled by</dt>
        <dd>{handledBy.length ? handledBy.join(" → ") : "—"}</dd>
        <dt>Confirmation</dt>
        <dd>{meta.needs_confirmation ? "required" : "not required"}</dd>
        <dt>Warnings</dt>
        <dd>
          {warnings.length === 0
            ? "none"
            : warnings.map((w) => (
                <span key={w} className={`tag${HIGHLIGHTED_WARNINGS.has(w) ? " warn" : ""}`}>
                  {w}
                </span>
              ))}
        </dd>
      </dl>

      <div className="tool-calls">
        <div className="details-label">Tool calls ({toolCalls.length})</div>
        {toolCalls.map((call, i) => (
          <div key={i} className="tool-call">
            <code className="tool-name">{call.name}</code>
            <div className="details-label">arguments</div>
            <pre>{pretty(call.arguments)}</pre>
            <div className="details-label">result</div>
            <pre>{pretty(call.result)}</pre>
          </div>
        ))}
      </div>
    </details>
  );
}
