import type {
  Conversation,
  Customer,
  Feedback,
  Message,
  Rating,
  SendMessageResult,
} from "../types";

/** An HTTP error from the API (status 0 means the request never got a response). */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const BASE = "/api";

function feedbackPath(conversationId: string, messageId: string): string {
  return (
    `/conversations/${encodeURIComponent(conversationId)}` +
    `/messages/${encodeURIComponent(messageId)}/feedback`
  );
}

async function request<T>(
  path: string,
  options: { method?: string; body?: unknown; customerId?: string } = {},
): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  // Stand-in for authentication until the API has sessions.
  if (options.customerId) headers["X-Customer-Id"] = options.customerId;

  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError(0, "Cannot reach the API. Is the backend running?");
  }

  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Best-effort readable message from a FastAPI error body ({"detail": ...}). */
async function errorMessage(response: Response): Promise<string> {
  const fallback = `Request failed (${response.status} ${response.statusText})`.trim();
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "detail" in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === "string") return detail;
      return `${fallback}: ${JSON.stringify(detail)}`;
    }
  } catch {
    // Not JSON; use the status line.
  }
  return fallback;
}

export const api = {
  listCustomers: () => request<Customer[]>("/customers"),

  listConversations: (customerId: string) =>
    request<Conversation[]>("/conversations", { customerId }),

  createConversation: (customerId: string, title?: string) =>
    request<Conversation>("/conversations", {
      method: "POST",
      body: title ? { title } : {},
      customerId,
    }),

  renameConversation: (customerId: string, conversationId: string, title: string) =>
    request<Conversation>(`/conversations/${encodeURIComponent(conversationId)}`, {
      method: "PATCH",
      body: { title },
      customerId,
    }),

  deleteConversation: (customerId: string, conversationId: string) =>
    request<void>(`/conversations/${encodeURIComponent(conversationId)}`, {
      method: "DELETE",
      customerId,
    }),

  listMessages: (customerId: string, conversationId: string) =>
    request<Message[]>(`/conversations/${encodeURIComponent(conversationId)}/messages`, {
      customerId,
    }),

  setFeedback: (
    customerId: string,
    conversationId: string,
    messageId: string,
    rating: Rating,
    comment?: string,
  ) =>
    request<Feedback>(feedbackPath(conversationId, messageId), {
      method: "PUT",
      body: { rating, comment: comment ?? null },
      customerId,
    }),

  clearFeedback: (customerId: string, conversationId: string, messageId: string) =>
    request<void>(feedbackPath(conversationId, messageId), { method: "DELETE", customerId }),

  sendMessage: (customerId: string, conversationId: string, message: string, confirm = false) =>
    request<SendMessageResult>(
      `/conversations/${encodeURIComponent(conversationId)}/messages`,
      { method: "POST", body: { message, confirm }, customerId },
    ),
};
