import { useEffect, useState } from "react";
import { api } from "../api/client";
import { customerLabel } from "../format";
import type { Customer } from "../types";
import ErrorBanner from "./ErrorBanner";

interface Props {
  notice: string | null;
  onSelect: (customerId: string) => void;
}

/** Stand-in for a login screen: pick one of the fictional customers (no names, no passwords). */
export default function CustomerPicker({ notice, onSelect }: Props) {
  const [customers, setCustomers] = useState<Customer[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    api.listCustomers().then(
      (list) => {
        if (!cancelled) setCustomers(list);
      },
      (e: unknown) => {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  function retry() {
    setError(null);
    setAttempt((n) => n + 1);
  }

  return (
    <main className="picker">
      <div className="picker-card">
        <h1>multi-agent-bank-assistant</h1>
        <p className="muted">
          Choose a demo customer to chat as. All data is fictional; customer names are not
          exposed to the UI.
        </p>
        {notice && <p className="notice">{notice}</p>}
        {error && <ErrorBanner message={error} onRetry={retry} />}
        {!customers && !error && <p className="muted">Loading customers…</p>}
        {customers && customers.length === 0 && <p className="muted">No customers found.</p>}
        {customers && customers.length > 0 && (
          <ul className="picker-list">
            {customers.map((c) => (
              <li key={c.id}>
                <button type="button" className="picker-item" onClick={() => onSelect(c.id)}>
                  {customerLabel(c)}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
