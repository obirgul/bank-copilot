import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "../api/client";
import type { Conversation, Message, Rating } from "../types";
import Composer from "./Composer";
import ErrorBanner from "./ErrorBanner";
import { MenuIcon } from "./icons";
import MessageBubble from "./MessageBubble";
import Sidebar from "./Sidebar";

interface Props {
  customerId: string;
  onSwitchCustomer: () => void;
  onUnauthorized: () => void;
}

const EXAMPLES = [
  "What's my balance?",
  "How much did I spend by category?",
  "Show my last transactions",
  "I lost my card, freeze it",
];

export default function ChatScreen({ customerId, onSwitchCustomer, onUnauthorized }: Props) {
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [sending, setSending] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  // The conversation the user is looking at right now; late responses for others are ignored.
  const activeRef = useRef<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const pendingCounter = useRef(0);

  /** Shows an error inline; returns to the customer picker on 401. */
  const handleError = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) {
        onUnauthorized();
        return;
      }
      if (e instanceof ApiError && e.status === 404) {
        setError("That conversation no longer exists.");
        return;
      }
      setError(e instanceof Error ? e.message : String(e));
    },
    [onUnauthorized],
  );

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await api.listConversations(customerId));
    } catch (e) {
      handleError(e);
    }
  }, [customerId, handleError]);

  // Initial load of the sidebar.
  useEffect(() => {
    let cancelled = false;
    api.listConversations(customerId).then(
      (list) => {
        if (!cancelled) setConversations(list);
      },
      (e: unknown) => {
        if (!cancelled) handleError(e);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [customerId, handleError]);

  // Follow the thread only when a message is added or a conversation loads (the last id
  // changes) or a reply is on its way. In-place updates, like rating a reply, keep the
  // reader where they are.
  const lastMessageId = messages[messages.length - 1]?.id;
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [lastMessageId, sending]);

  function setActive(id: string | null) {
    activeRef.current = id;
    setActiveId(id);
  }

  async function selectConversation(id: string) {
    setSidebarOpen(false);
    if (id === activeId) return;
    setActive(id);
    setMessages([]);
    setError(null);
    setLoadingMessages(true);
    try {
      const loaded = await api.listMessages(customerId, id);
      if (activeRef.current === id) setMessages(loaded);
    } catch (e) {
      if (activeRef.current !== id) return;
      handleError(e);
      if (e instanceof ApiError && e.status === 404) {
        setActive(null);
        void refreshConversations();
      }
    } finally {
      if (activeRef.current === id) setLoadingMessages(false);
    }
  }

  /** The conversation itself is created lazily, on the first message. */
  function newChat() {
    setSidebarOpen(false);
    setActive(null);
    setMessages([]);
    setError(null);
    setLoadingMessages(false);
  }

  /** Renames a conversation; the list shows the server's (cleaned-up) title. */
  async function renameConversation(conversation: Conversation, title: string) {
    try {
      const renamed = await api.renameConversation(customerId, conversation.id, title);
      setConversations((prev) => prev?.map((c) => (c.id === renamed.id ? renamed : c)) ?? prev);
    } catch (e) {
      handleError(e);
    }
    void refreshConversations();
  }

  /** Thumbs up / down on a reply (null clears it); updates that message in place. */
  async function rateMessage(message: Message, rating: Rating | null, comment?: string) {
    const conversationId = message.conversation_id;
    try {
      const feedback =
        rating === null
          ? null
          : await api.setFeedback(customerId, conversationId, message.id, rating, comment);
      if (rating === null) await api.clearFeedback(customerId, conversationId, message.id);
      setMessages((prev) => prev.map((m) => (m.id === message.id ? { ...m, feedback } : m)));
    } catch (e) {
      handleError(e);
    }
  }

  async function deleteConversation(conversation: Conversation) {
    if (!window.confirm(`Delete "${conversation.title}"?`)) return;
    try {
      await api.deleteConversation(customerId, conversation.id);
      if (conversation.id === activeRef.current) newChat();
    } catch (e) {
      // Already gone (404) is fine: the refresh below drops it from the list.
      if (!(e instanceof ApiError && e.status === 404)) handleError(e);
    }
    void refreshConversations();
  }

  /** Sends a message, creating a conversation first if none is selected. */
  async function send(text: string, confirm = false): Promise<boolean> {
    setError(null);
    setSending(true);
    pendingCounter.current += 1;
    const pendingId = `pending-${pendingCounter.current}`;
    let conversationId = activeId;
    try {
      if (!conversationId) {
        const created = await api.createConversation(customerId);
        conversationId = created.id;
        setActive(created.id);
        setConversations((prev) => [created, ...(prev ?? [])]);
      }
      const pending: Message = {
        id: pendingId,
        conversation_id: conversationId,
        role: "user",
        content: text,
        intent: null,
        meta: {},
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, pending]);

      const result = await api.sendMessage(customerId, conversationId, text, confirm);
      if (activeRef.current === conversationId) {
        setMessages((prev) => [
          ...prev.filter((m) => m.id !== pendingId),
          result.user_message,
          result.assistant_message,
        ]);
        // A complaint / thank-you rated the previous reply: show that rating.
        if (result.rated_message_id) {
          const loaded = await api.listMessages(customerId, conversationId);
          if (activeRef.current === conversationId) setMessages(loaded);
        }
      }
      // The backend renames "New chat" after the first message and bumps updated_at.
      void refreshConversations();
      return true;
    } catch (e) {
      setMessages((prev) => prev.filter((m) => m.id !== pendingId));
      handleError(e);
      return false;
    } finally {
      setSending(false);
    }
  }

  async function sendDraft() {
    const text = draft.trim();
    if (!text) return;
    setDraft("");
    const ok = await send(text);
    if (!ok) setDraft((current) => current || text);
  }

  /** Re-sends the user message that triggered the confirmation request, with confirm=true. */
  function confirmAt(index: number) {
    const previousUser = messages
      .slice(0, index)
      .reverse()
      .find((m) => m.role === "user");
    if (previousUser) void send(previousUser.content, true);
  }

  const active = conversations?.find((c) => c.id === activeId);
  const lastIndex = messages.length - 1;

  return (
    <div className="layout">
      <Sidebar
        open={sidebarOpen}
        customerId={customerId}
        conversations={conversations}
        activeId={activeId}
        onNewChat={newChat}
        onSelect={(id) => void selectConversation(id)}
        onRename={(c, title) => void renameConversation(c, title)}
        onDelete={(c) => void deleteConversation(c)}
        onSwitchCustomer={onSwitchCustomer}
        onClose={() => setSidebarOpen(false)}
      />

      <main className="chat">
        <header className="chat-header">
          <button
            type="button"
            className="menu-button"
            onClick={() => setSidebarOpen(true)}
            aria-label="Show conversations"
          >
            <MenuIcon size={20} />
          </button>
          <h1 className="chat-title">{active?.title ?? "New chat"}</h1>
        </header>

        <div className="messages" aria-live="polite" aria-busy={loadingMessages || sending}>
          <div className="thread">
            {loadingMessages && <p className="thread-status">Loading this conversation…</p>}
            {!loadingMessages && messages.length === 0 && !sending && (
              <div className="empty">
                <h2 className="empty-title">What would you like to check?</h2>
                <p className="empty-text">
                  Balances, recent transactions, spending by category and your cards. Anything
                  that changes your account, like freezing a card, asks you first.
                </p>
                <ul className="examples" aria-label="Example questions">
                  {EXAMPLES.map((example) => (
                    <li key={example}>
                      <button type="button" className="example" onClick={() => setDraft(example)}>
                        {example}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {messages.map((m, i) => (
              <MessageBubble
                key={m.id}
                message={m}
                canConfirm={i === lastIndex}
                confirmDisabled={sending}
                onConfirm={() => confirmAt(i)}
                onRate={(rating, comment) => rateMessage(m, rating, comment)}
              />
            ))}
            {sending && (
              <div className="message assistant">
                <div className="bubble typing" role="status" aria-label="Looking this up">
                  <span />
                  <span />
                  <span />
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>
        </div>

        {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
        <Composer
          value={draft}
          disabled={sending}
          onChange={setDraft}
          onSend={() => void sendDraft()}
        />
      </main>
    </div>
  );
}
