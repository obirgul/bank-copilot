import { useState } from "react";
import { relativeTime } from "../format";
import type { Conversation } from "../types";
import { CloseIcon, PencilIcon } from "./icons";

const TITLE_MAX = 200;

interface Props {
  open: boolean;
  customerId: string;
  conversations: Conversation[] | null;
  activeId: string | null;
  onNewChat: () => void;
  onSelect: (id: string) => void;
  onRename: (conversation: Conversation, title: string) => void;
  onDelete: (conversation: Conversation) => void;
  onSwitchCustomer: () => void;
  onClose: () => void;
}

export default function Sidebar(props: Props) {
  const { conversations, activeId } = props;
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");

  function startEditing(c: Conversation) {
    setEditingId(c.id);
    setEditValue(c.title);
  }

  /** Saves on Enter or blur; an empty or unchanged title just closes the editor. */
  function finishEditing(c: Conversation) {
    if (editingId !== c.id) return; // already handled (Enter, then blur)
    setEditingId(null);
    const title = editValue.trim().replace(/\s+/g, " ");
    if (title && title !== c.title) props.onRename(c, title);
  }

  return (
    <>
      {props.open && <div className="backdrop" onClick={props.onClose} aria-hidden="true" />}
      <aside className={`sidebar${props.open ? " open" : ""}`}>
        <div className="sidebar-top">
          <span className="brand">multi-agent-bank-assistant</span>
          <button type="button" className="button primary" onClick={props.onNewChat}>
            New chat
          </button>
        </div>

        <nav className="conversation-list" aria-label="Conversations">
          {conversations === null && <p className="muted small pad">Loading…</p>}
          {conversations?.length === 0 && <p className="muted small pad">No conversations yet.</p>}
          {conversations?.map((c) => (
            <div key={c.id} className={`conversation${c.id === activeId ? " active" : ""}`}>
              {editingId === c.id ? (
                <input
                  className="conversation-rename"
                  aria-label="Conversation title"
                  value={editValue}
                  maxLength={TITLE_MAX}
                  autoFocus
                  onFocus={(e) => e.currentTarget.select()}
                  onChange={(e) => setEditValue(e.target.value)}
                  onBlur={() => finishEditing(c)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      finishEditing(c);
                    } else if (e.key === "Escape") {
                      e.preventDefault();
                      setEditingId(null);
                    }
                  }}
                />
              ) : (
                <>
                  <button
                    type="button"
                    className="conversation-open"
                    onClick={() => props.onSelect(c.id)}
                    onDoubleClick={() => startEditing(c)}
                    aria-current={c.id === activeId ? "page" : undefined}
                    title={`${c.title} (double-click to rename)`}
                  >
                    <span className="conversation-title">{c.title}</span>
                    <span className="conversation-time">{relativeTime(c.updated_at)}</span>
                  </button>
                  <button
                    type="button"
                    className="icon-button rename"
                    onClick={() => startEditing(c)}
                    aria-label={`Rename "${c.title}"`}
                    title="Rename"
                  >
                    <PencilIcon size={16} />
                  </button>
                  <button
                    type="button"
                    className="icon-button delete"
                    onClick={() => props.onDelete(c)}
                    aria-label={`Delete "${c.title}"`}
                    title="Delete"
                  >
                    <CloseIcon size={16} />
                  </button>
                </>
              )}
            </div>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <span className="small">
            Customer <strong>{props.customerId}</strong>
          </span>
          <button type="button" className="link-button" onClick={props.onSwitchCustomer}>
            Switch customer
          </button>
        </div>
      </aside>
    </>
  );
}
