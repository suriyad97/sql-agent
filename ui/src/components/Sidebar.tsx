import type { ConversationSummary } from "../types";

interface Props {
  conversations: ConversationSummary[];
  activeId: string;
  open: boolean;
  error?: string;
  onOpen: (id: string) => void;
  onDelete: (conversation: ConversationSummary) => void;
  onClose: () => void;
}

/** Saved conversations, most recent first. On narrow screens it slides in over the page. */
export function Sidebar({ conversations, activeId, open, error, onOpen, onDelete, onClose }: Props) {
  return (
    <>
      {open && <div className="scrim" onClick={onClose} aria-hidden />}
      <aside className={`sidebar${open ? " open" : ""}`} aria-label="Saved conversations">
        <div className="sidebar-head">
          <h2>History</h2>
          <button type="button" className="ghost small close-history" onClick={onClose}>
            Close
          </button>
        </div>

        {error && <p className="banner bad small">{error}</p>}
        {!error && conversations.length === 0 && (
          <p className="muted small">Your conversations will be saved here.</p>
        )}

        <ul className="conv-list">
          {conversations.map((c) => (
            <li key={c.id} className={c.id === activeId ? "active" : undefined}>
              <button
                type="button"
                className="conv"
                onClick={() => onOpen(c.id)}
                aria-current={c.id === activeId ? "true" : undefined}
                title={c.title}
              >
                <span className="conv-title">{c.title}</span>
                <span className="muted small">
                  {when(c.updated_at)} · {c.turns} question{c.turns === 1 ? "" : "s"}
                </span>
              </button>
              <button
                type="button"
                className="icon"
                onClick={() => onDelete(c)}
                aria-label={`Delete conversation: ${c.title}`}
                title="Delete"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      </aside>
    </>
  );
}

/** "14:05" for today, "2 Dec" this year, "2 Dec 2025" before that. */
export function when(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  }
  const sameYear = d.getFullYear() === now.getFullYear();
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}
