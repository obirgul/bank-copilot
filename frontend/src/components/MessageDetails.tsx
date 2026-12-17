import type { IntentSource, Message, Trace } from "../types";

/** Warnings worth noticing while developing the assistant. */
const HIGHLIGHTED_WARNINGS = new Set([
  "intent_llm_fallback",
  "account_llm_fallback",
  "possible_secret",
]);

const INTENT_SOURCES: Record<IntentSource, string> = {
  llm: "LLM",
  rules: "keyword rules (no LLM)",
  rules_fallback: "keyword rules (LLM failed)",
  safety: "safety screening (LLM not called)",
};

/** Short names for the LLM call purposes (output schemas). */
const PURPOSES: Record<string, string> = {
  IntentClassification: "classify",
  AgentStep: "account step",
  ReplyDraft: "write reply",
};

function seconds(ms: number): string {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

const STAGE_ORDER = ["classify", "account", "reply"];

function stageRank(name: string): number {
  const i = STAGE_ORDER.indexOf(name);
  return i === -1 ? STAGE_ORDER.length : i;
}

function tokens(n: number | null): string {
  return n === null ? "—" : String(n);
}

function TraceSection({ trace }: { trace: Trace }) {
  // Pipeline order (the stored JSON does not keep key order).
  const stages = Object.entries(trace.stages_ms).sort(
    ([a], [b]) => stageRank(a) - stageRank(b),
  );
  const totalIn = trace.llm_calls.reduce((sum, c) => sum + (c.input_tokens ?? 0), 0);
  const totalOut = trace.llm_calls.reduce((sum, c) => sum + (c.output_tokens ?? 0), 0);
  return (
    <>
      <dl className="details-grid">
        <dt>Model</dt>
        <dd>{trace.model ? <code>{trace.model}</code> : "none (rules only)"}</dd>
        <dt>Intent from</dt>
        <dd>
          <span className={`tag${trace.intent_source === "rules_fallback" ? " warn" : ""}`}>
            {INTENT_SOURCES[trace.intent_source] ?? trace.intent_source}
          </span>
        </dd>
        <dt>Time</dt>
        <dd>
          {seconds(trace.total_ms)}
          {stages.length > 0 &&
            ` (${stages.map(([name, ms]) => `${name} ${seconds(ms)}`).join(", ")})`}
        </dd>
        {trace.llm_calls.length > 0 && (
          <>
            <dt>Tokens</dt>
            <dd>
              {totalIn} in / {totalOut} out
            </dd>
          </>
        )}
        {trace.reply_uncovered && (
          <>
            <dt>Not covered</dt>
            <dd>{trace.reply_uncovered}</dd>
          </>
        )}
      </dl>
      {trace.rejected_reply && (
        <>
          <div className="details-label">Rejected LLM reply (template sent instead)</div>
          <pre className="rejected-reply">{trace.rejected_reply}</pre>
        </>
      )}
      {trace.llm_calls.length > 0 && (
        <>
          <div className="details-label">LLM calls ({trace.llm_calls.length})</div>
          <table className="trace-table">
            <thead>
              <tr>
                <th>step</th>
                <th className="num">time</th>
                <th className="num">in</th>
                <th className="num">out</th>
                <th>result</th>
              </tr>
            </thead>
            <tbody>
              {trace.llm_calls.map((call, i) => (
                <tr key={i} className={call.ok ? undefined : "failed"}>
                  <td>{PURPOSES[call.purpose] ?? call.purpose}</td>
                  <td className="num">{seconds(call.ms)}</td>
                  <td className="num">{tokens(call.input_tokens)}</td>
                  <td className="num">{tokens(call.output_tokens)}</td>
                  <td title={call.error ?? undefined}>{call.ok ? "ok" : "failed"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </>
  );
}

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

      {meta.trace && <TraceSection trace={meta.trace} />}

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
