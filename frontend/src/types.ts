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

export interface MessageMeta {
  tool_calls?: ToolCall[];
  warnings?: string[];
  needs_confirmation?: boolean;
  handled_by?: string[];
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
}

export interface ChatResponse {
  reply: string;
  intent: string;
  handled_by: string[];
  tool_calls: ToolCall[];
  needs_confirmation: boolean;
  warnings: string[];
}

export interface SendMessageResult {
  user_message: Message;
  assistant_message: Message;
  response: ChatResponse;
}
