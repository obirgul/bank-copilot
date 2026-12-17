import { useState } from "react";
import { clockTime } from "../format";
import type { Message, Rating } from "../types";
import ActionConfirm from "./ActionConfirm";
import FeedbackBar from "./FeedbackBar";
import MessageDetails from "./MessageDetails";
import ReplyBody from "./ReplyBody";

interface Props {
  message: Message;
  /** Only the latest pending confirmation can be confirmed. */
  canConfirm: boolean;
  confirmDisabled: boolean;
  onConfirm: () => void;
  onRate: (rating: Rating | null, comment?: string) => Promise<void>;
}

export default function MessageBubble({
  message,
  canConfirm,
  confirmDisabled,
  onConfirm,
  onRate,
}: Props) {
  const [cancelled, setCancelled] = useState(false);
  const time = clockTime(message.created_at);

  if (message.role === "user") {
    return (
      <div className="message user">
        <div className="bubble">{message.content}</div>
        <time className="message-time" dateTime={message.created_at}>
          {time}
        </time>
      </div>
    );
  }

  const { meta } = message;
  const confirmState = cancelled ? "cancelled" : canConfirm ? "pending" : "superseded";
  return (
    <div className="message assistant">
      <div className="bubble">
        <ReplyBody text={message.content} />
      </div>
      {meta.needs_confirmation &&
        (meta.action ? (
          <ActionConfirm
            action={meta.action}
            state={confirmState}
            disabled={confirmDisabled}
            onConfirm={onConfirm}
            onCancel={() => setCancelled(true)}
          />
        ) : (
          // Replies stored before actions were described: a plain confirm.
          canConfirm &&
          !cancelled && (
            <div className="action-buttons">
              <button
                type="button"
                className="button primary"
                onClick={onConfirm}
                disabled={confirmDisabled}
              >
                Confirm
              </button>
            </div>
          )
        ))}
      <div className="message-foot">
        <time className="message-time" dateTime={message.created_at}>
          {time}
        </time>
        <FeedbackBar feedback={message.feedback} disabled={confirmDisabled} onRate={onRate} />
      </div>
      <MessageDetails message={message} />
    </div>
  );
}
