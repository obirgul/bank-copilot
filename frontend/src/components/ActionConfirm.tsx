import type { PendingAction } from "../types";
import { SnowflakeIcon } from "./icons";

const CARD_KIND: Record<string, string> = { debit: "debit card", credit: "credit card" };

interface Props {
  action: PendingAction;
  state: "pending" | "cancelled" | "superseded";
  disabled: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** A state-changing action, spelled out, with an explicit confirm and cancel. */
export default function ActionConfirm({ action, state, disabled, onConfirm, onCancel }: Props) {
  const card = `${CARD_KIND[action.card_kind] ?? "card"} ending ${action.card_last4}`;
  return (
    <section className={`action action-${state}`} aria-label={`Freeze ${card}`}>
      <div className="action-head">
        <SnowflakeIcon size={18} />
        <h2 className="action-title">Freeze {card}</h2>
      </div>
      <p className="action-body">
        New payments and cash withdrawals with this card will be declined. Your accounts and
        other cards are not affected.
      </p>
      {state === "pending" && (
        <div className="action-buttons">
          <button type="button" className="button danger" disabled={disabled} onClick={onConfirm}>
            Freeze card
          </button>
          <button type="button" className="button" disabled={disabled} onClick={onCancel}>
            Cancel
          </button>
        </div>
      )}
      {state === "cancelled" && <p className="action-note">Cancelled. The card was not frozen.</p>}
      {state === "superseded" && <p className="action-note">Not confirmed.</p>}
    </section>
  );
}
