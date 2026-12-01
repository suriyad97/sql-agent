import { useState, type FormEvent, type KeyboardEvent } from "react";

interface Props {
  running: boolean;
  onSend: (question: string) => void;
  onStop: () => void;
}

export function Composer({ running, onSend, onStop }: Props) {
  const [text, setText] = useState("");

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    const question = text.trim();
    if (!question || running) return;
    onSend(question);
    setText("");
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
  };

  return (
    <form className="composer" onSubmit={submit}>
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder="Ask a question about your data…  (Enter to send, Shift+Enter for a new line)"
        aria-label="Your question"
        rows={2}
      />
      {running ? (
        <button type="button" className="secondary" onClick={onStop}>
          Stop
        </button>
      ) : (
        <button type="submit" className="primary" disabled={!text.trim()}>
          Ask
        </button>
      )}
    </form>
  );
}
