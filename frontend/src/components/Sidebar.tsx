import { relativeTime } from "../format";
import type { Conversation } from "../types";

interface Props {
  open: boolean;
  customerId: string;
  conversations: Conversation[] | null;
  activeId: string | null;
  onNewChat: () => void;
  onSelect: (id: string) => void;
  onDelete: (conversation: Conversation) => void;
  onSwitchCustomer: () => void;
  onClose: () => void;
}

export default function Sidebar(props: Props) {
  const { conversations, activeId } = props;
  return (
    <>
      {props.open && <div className="backdrop" onClick={props.onClose} aria-hidden="true" />}
      <aside className={`sidebar${props.open ? " open" : ""}`}>
        <div className="sidebar-top">
          <span className="brand">bank-copilot</span>
          <button type="button" className="button primary" onClick={props.onNewChat}>
            New chat
          </button>
        </div>

        <nav className="conversation-list" aria-label="Conversations">
          {conversations === null && <p className="muted small pad">Loading…</p>}
          {conversations?.length === 0 && <p className="muted small pad">No conversations yet.</p>}
          {conversations?.map((c) => (
            <div key={c.id} className={`conversation${c.id === activeId ? " active" : ""}`}>
              <button
                type="button"
                className="conversation-open"
                onClick={() => props.onSelect(c.id)}
                aria-current={c.id === activeId ? "page" : undefined}
                title={c.title}
              >
                <span className="conversation-title">{c.title}</span>
                <span className="conversation-time">{relativeTime(c.updated_at)}</span>
              </button>
              <button
                type="button"
                className="icon-button"
                onClick={() => props.onDelete(c)}
                aria-label={`Delete "${c.title}"`}
                title="Delete"
              >
                ×
              </button>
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
