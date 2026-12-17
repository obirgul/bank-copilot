// Mirrors the API contract of the FastAPI backend (/api/*).

export interface Customer {
  id: string;
  segment: string;
  preferred_language: string;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ToolCall {
  name: string;
  arguments: Record<string, unknown>;
  result: unknown;
}

/** One LLM call of a turn; `purpose` is the output schema it produced. */
export interface LLMCallTrace {
  purpose: string;
  model: string;
  ms: number;
  ok: boolean;
  input_tokens: number | null;
  output_tokens: number | null;
  error: string | null;
}

export type IntentSource = "llm" | "rules" | "rules_fallback" | "safety";

/** How a reply was produced (model, timings, LLM calls). */
export interface Trace {
  intent_source: IntentSource;
  model: string | null;
  total_ms: number;
  stages_ms: Record<string, number>;
  llm_calls: LLMCallTrace[];
  reply_uncovered?: string | null;
  rejected_reply?: string | null;
}

/** A state-changing action waiting for the customer's confirmation. */
export interface PendingAction {
  kind: "freeze_card";
  card_kind: string;
  card_last4: string;
}

export interface MessageMeta {
  tool_calls?: ToolCall[];
  warnings?: string[];
  needs_confirmation?: boolean;
  handled_by?: string[];
  trace?: Trace;
  action?: PendingAction | null;
}

export type Rating = "up" | "down";

export interface Feedback {
  rating: Rating;
  comment: string | null;
  /** button: the thumbs; chat: a complaint / thank-you message after the reply. */
  source: "button" | "chat";
  updated_at: string;
}

export type Role = "user" | "assistant";

export interface Message {
  id: string;
  conversation_id: string;
  role: Role;
  content: string;
  intent: string | null;
  meta: MessageMeta;
  created_at: string;
  /** The customer's thumbs up / down on an assistant reply. */
  feedback?: Feedback | null;
}

export interface ChatResponse {
  reply: string;
  intent: string;
  handled_by: string[];
  tool_calls: ToolCall[];
  needs_confirmation: boolean;
  warnings: string[];
  trace?: Trace | null;
}

export interface SendMessageResult {
  user_message: Message;
  assistant_message: Message;
  response: ChatResponse;
  /** An earlier reply this message rated through the chat, if any. */
  rated_message_id: string | null;
}
