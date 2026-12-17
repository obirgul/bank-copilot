import { clockTime } from "../format";
import type { Message } from "../types";
import MessageDetails from "./MessageDetails";

interface Props {
  message: Message;
  /** Only the latest pending confirmation can be confirmed. */
  canConfirm: boolean;
  confirmDisabled: boolean;
  onConfirm: () => void;
}

export default function MessageBubble({ message, canConfirm, confirmDisabled, onConfirm }: Props) {
  const isUser = message.role === "user";
  return (
    <div className={`message ${message.role}`}>
      <div className="bubble">{message.content}</div>
      <div className="message-meta">{clockTime(message.created_at)}</div>
      {!isUser && message.meta.needs_confirmation && (
        <div className="confirm-row">
          {canConfirm ? (
            <button
              type="button"
              className="button primary"
              onClick={onConfirm}
              disabled={confirmDisabled}
            >
              Confirm
            </button>
          ) : (
            <span className="muted small">Confirmation was requested here.</span>
          )}
        </div>
      )}
      {!isUser && <MessageDetails message={message} />}
    </div>
  );
}
