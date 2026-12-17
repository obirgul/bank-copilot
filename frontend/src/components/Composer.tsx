import { useEffect, useRef, type FormEvent, type KeyboardEvent } from "react";

interface Props {
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
  onSend: () => void;
}

/** Enter sends, Shift+Enter inserts a newline. */
export default function Composer({ value, disabled, onChange, onSend }: Props) {
  const canSend = !disabled && value.trim().length > 0;
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Give focus back once the assistant has answered.
  useEffect(() => {
    if (!disabled) inputRef.current?.focus();
  }, [disabled]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (canSend) onSend();
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (canSend) onSend();
    }
  }

  return (
    <form className="composer" onSubmit={submit}>
      <textarea
        ref={inputRef}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder="Ask about your accounts, cards or spending…"
        rows={2}
        disabled={disabled}
        aria-label="Message"
      />
      <button type="submit" className="button primary" disabled={!canSend}>
        Send
      </button>
    </form>
  );
}
