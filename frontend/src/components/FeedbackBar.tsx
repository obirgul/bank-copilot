import { useState } from "react";
import type { Feedback, Rating } from "../types";
import { ThumbDownIcon, ThumbUpIcon } from "./icons";

interface Props {
  feedback: Feedback | null | undefined;
  disabled: boolean;
  /** rating null clears it. */
  onRate: (rating: Rating | null, comment?: string) => Promise<void>;
}

/**
 * Thumbs up / down under an assistant reply. Clicking the active thumb clears it; a thumbs
 * down offers an optional "what went wrong?" note (rated replies feed the evaluation set).
 */
export default function FeedbackBar({ feedback, disabled, onRate }: Props) {
  const [askComment, setAskComment] = useState(false);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const rating = feedback?.rating ?? null;

  async function rate(next: Rating | null, note?: string) {
    setBusy(true);
    try {
      await onRate(next, note);
    } finally {
      setBusy(false);
    }
  }

  async function click(clicked: Rating) {
    if (rating === clicked) {
      setAskComment(false);
      await rate(null);
      return;
    }
    await rate(clicked);
    setComment("");
    setAskComment(clicked === "down");
  }

  async function saveComment() {
    const note = comment.trim();
    setAskComment(false);
    if (note) await rate("down", note);
  }

  const off = disabled || busy;
  return (
    <div className={`feedback${rating ? " rated" : ""}`}>
      <div className="feedback-buttons">
        <button
          type="button"
          className={`thumb${rating === "up" ? " active" : ""}`}
          aria-label="Good reply"
          aria-pressed={rating === "up"}
          title="Good reply"
          disabled={off}
          onClick={() => void click("up")}
        >
          <ThumbUpIcon size={16} />
        </button>
        <button
          type="button"
          className={`thumb${rating === "down" ? " active down" : ""}`}
          aria-label="Bad reply"
          aria-pressed={rating === "down"}
          title="Bad reply"
          disabled={off}
          onClick={() => void click("down")}
        >
          <ThumbDownIcon size={16} />
        </button>
        {rating === "down" && feedback?.comment && !askComment && (
          <span className="feedback-comment" title={feedback.comment}>
            “{feedback.comment}”{feedback.source === "chat" && " (from the chat)"}
          </span>
        )}
      </div>
      {askComment && (
        <form
          className="feedback-form"
          onSubmit={(e) => {
            e.preventDefault();
            void saveComment();
          }}
        >
          <input
            className="feedback-input"
            autoFocus
            maxLength={500}
            placeholder="What went wrong? (optional)"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") setAskComment(false);
            }}
          />
          <button type="submit" className="button" disabled={off}>
            Save
          </button>
          <button
            type="button"
            className="button"
            disabled={off}
            onClick={() => setAskComment(false)}
          >
            Skip
          </button>
        </form>
      )}
    </div>
  );
}
